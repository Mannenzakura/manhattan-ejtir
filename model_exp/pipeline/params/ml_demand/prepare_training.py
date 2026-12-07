"""Recreate RHTS household-fold zonal marginal sufficient statistics without historical data."""
import csv
import gzip
import hashlib
import io
import json
import sys
import zipfile
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[3]
ROOT = BUILD.parent
sys.path.insert(0, str(BUILD))
import prepare_demand as survey_geo
from prepare_demand import s2cell

def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()

def load_zones(study):
    with (study/"manhattan_zone_definition.csv").open(encoding="utf-8-sig") as stream:
        return {r["zone_id"]:r for r in csv.DictReader(stream)}

def write_rows(name, header, rows):
    with (HERE/name).open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)

def main():
    city = HERE/"candidate/manhattan"
    city.parent.mkdir(exist_ok=True)
    archive_path = HERE.parents[2]/"sprint4/SZU_OpenCity_Manhattan_sprint4_final.zip"
    digest = sha(archive_path)
    assert digest=="4a1d395ea00b4b0eb3df68217f6a2d5810204ba63cea4208ae9ec50e3374a4a2"
    if not city.exists():
        with zipfile.ZipFile(archive_path) as archive:
            assert all(n.startswith("manhattan/") and ".." not in Path(n).parts for n in archive.namelist())
            archive.extractall(city.parent)
    study = ROOT/"official_kit/v4.0.3/OpenCity_Round2/docs/public/study_areas"
    zones = load_zones(study)
    boundary=study/"manhattan_boundary.geojson"
    polygons=json.loads(boundary.read_bytes())["geometry"]["coordinates"]
    gateway_source=study/"study_areas.json"
    gateways=json.loads(gateway_source.read_bytes())["cities"]["manhattan"]["gateways"]
    gateway_ids={g["zone_id"] for g in gateways}
    gaz=ROOT/"optimization/demand/raw/Gaz_tracts_national.zip"
    raw=ROOT/"household_survey/raw/CSV.zip"
    with zipfile.ZipFile(gaz) as z:
        rd=csv.DictReader(io.TextIOWrapper(z.open("Gaz_tracts_national.txt"),encoding="latin1"),delimiter="\t")
        rd.fieldnames=[k.strip() for k in rd.fieldnames]
        xy={r["GEOID"]:(float(r["INTPTLONG"]),float(r["INTPTLAT"])) for r in rd}
    @lru_cache(None)
    def local(tract):
        if tract not in xy or not tract.startswith("36061"):
            return None
        x,y=xy[tract]
        if not any(survey_geo.inside_ring(x,y,p[0]) and not any(survey_geo.inside_ring(x,y,h) for h in p[1:]) for p in polygons):
            return None
        zone="s2:L13:"+s2cell.lat_lon_to_token(y,x,13)
        return zone if zone in zones and zones[zone]["active_flag"]!="external" else None
    @lru_cache(None)
    def eligible_gateway(outer,inbound):
        if outer not in xy:
            return False
        side=survey_geo.market(outer[:5])
        forbidden="Willis Avenue Bridge" if inbound else "Third Avenue Bridge"
        return any(g["side"].split(" (")[0]==side and g["crossing"]!=forbidden for g in gateways)
    cnt=Counter()
    households=defaultdict(set)
    weight=0
    raw_rows=0
    with zipfile.ZipFile(raw) as z:
        for r in csv.DictReader(io.TextIOWrapper(z.open("CSV/LINKED_Public.csv"),encoding="cp1252")):
            if "36061" not in (r["OCOUNTY"].strip(),r["DCOUNTY"].strip()):
                continue
            w=float(r["WHT_FAC3"])
            if not w:
                continue
            o,d=(r[k].strip().zfill(11) for k in ("OTRACT","DTRACT"))
            oz,dz=local(o),local(d)
            if (not oz and not dz) or (not oz and not eligible_gateway(o,True)) or (not dz and not eligible_gateway(d,False)):
                continue
            h=r["SAMPN"].strip()
            assert h
            fold=int(hashlib.sha256(("20261129|"+h).encode()).hexdigest(),16)%5
            households[fold].add(h)
            weight+=w
            raw_rows+=1
            purpose,forward=survey_geo.purpose_and_direction(r)
            p,a=(oz,dz) if forward else (dz,oz)
            for side,zone in (("production",p),("attraction",a)):
                if zone and zone not in gateway_ids:
                    cnt[fold,purpose,side,zone]+=w
    assert len(set.union(*households.values()))==sum(map(len,households.values()))
    dairy=city/"pipeline/params/demand_diary_cells.csv.gz"
    reference=Counter()
    matched_rows=0
    matched_weight=0
    with gzip.open(dairy,"rt",encoding="utf8") as file:
        for r in csv.DictReader(file):
            v=float(r["weighted_persons"])
            matched_rows+=int(r["survey_rows"])
            matched_weight+=v
            for side in ("production","attraction"):
                zone=r[side+"_zone"]
                if zones[zone]["active_flag"]!="external" and zone not in gateway_ids:
                    reference[r["purpose"],side,zone]+=v
    assert matched_rows==raw_rows and abs(matched_weight-weight)<1e-5
    drift=max(abs(reference[k]-sum(cnt[f,*k] for f in range(5))) for k in reference)
    assert drift<1e-5
    write_rows("folds.csv",["fold","purpose","side","zone_id","trips"],((*k,v) for k,v in sorted(cnt.items())))
    pluto=city/"evidence/sources/pluto.json"
    floor=Counter()
    for r in json.loads(pluto.read_bytes()):
        if not r.get("latitude") or not r.get("longitude"):
            continue
        zone="s2:L13:"+s2cell.lat_lon_to_token(float(r["latitude"]),float(r["longitude"]),13)
        if zone in zones:
            gross=float(r.get("bldgarea") or 0)
            residential=float(r.get("resarea") or 0)
            floor[zone,"res"]+=residential
            floor[zone,"nonres"]+=max(gross-residential,0)
    zone_source=city/"model/zone.csv"
    attrs=("population","households","workers","employment_total")
    features=[]
    with zone_source.open(encoding="utf-8-sig") as stream:
        for r in csv.DictReader(stream):
            zone=r["zone_id"]
            flag="gateway" if zone in gateway_ids else r["active_flag"]
            features.append([zone,flag,r["parent_zone_id"],*[r[k] for k in attrs],floor[zone,"res"],floor[zone,"nonres"]])
    write_rows("features.csv",["zone_id","active_flag","parent",*attrs,"resarea","nonresarea"],features)
    cms=next((city/"evidence/sources").glob("*cms2024_trips.csv"))
    cms_touch=Counter()
    with cms.open(encoding="utf-8-sig") as stream:
        for r in csv.DictReader(stream):
            if r["unlinked_trip"]!="0" or r["day_is_complete"]!="1" or r["trip_survey_complete"]!="1" or r["depart_dow"] not in {"1","2","3","4","5"}:
                continue
            o,d=r["o_county"]=="36061",r["d_county"]=="36061"
            if not (o or d):
                continue
            val=float(r["trip_weight_citywide"] or 0)
            if val>0:
                cms_touch["within" if o and d else "incoming" if d else "outgoing"]+=val
    receipt={"sources":{str(f.relative_to(ROOT)):sha(f) for f in [raw,gaz,boundary,gateway_source,study/"manhattan_zone_definition.csv",zone_source,pluto,dairy,cms]},
             "baseline_zip_sha256":digest,"mapped_rhts_rows":raw_rows,"weighted_person_trips":weight,"max_margin_error_vs_frozen_preworkplace_controls":drift,
             "households_by_fold":{k:len(v) for k,v in households.items()},"eligible_zones":len(features),
             "cms_2024_linked_weekday_new_york_county_trips_by_direction_for_context":dict(cms_touch)}
    (HERE/"training_inputs.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf8")
    print(receipt)

if __name__=="__main__":
    main()
