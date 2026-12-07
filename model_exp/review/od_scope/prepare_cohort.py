"""Recover broad resident cohorts before gateway aggregation; no respondent records are exported."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import zipfile
from collections import Counter
from functools import lru_cache
from pathlib import Path
import s2cell

FIPS = {"36005", "36047", "36061", "36081", "36085"}
ADULT = {"19-24 years", "25-34 years", "35-54 years", "55-64 years", "65 years or older"}
AMBIGUOUS = {"16-18 years", "Age not provided"}

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def market(code):
    if code in {"36047", "36085"}: return "Brooklyn"
    if code in {"36081", "36059", "36103"}: return "Queens"
    if code.startswith(("34","42")) or code == "36087": return "New Jersey"
    if code.startswith("09") or code in {"36005","36119","36079","36027"}: return "Bronx"
    return None

def inside(x, y, ring):
    value = False
    for a, b in zip(ring, ring[1:]):
        if (a[1] > y) != (b[1] > y) and x < a[0] + (y-a[1])*(b[0]-a[0])/(b[1]-a[1]):
            value = not value
    return value

def collect(bundle, survey, shoreline, out):
    params = bundle/"pipeline/params"
    frozen = json.loads((params/"demand_preparation.json").read_bytes())["input_fingerprints"]
    gaz = next((bundle/"evidence/sources").glob("*_Gaz_tracts_national.zip"))
    for path, tail in [(survey,"household_survey/raw/CSV.zip"),(shoreline,"manhattan_boundary.geojson"),(gaz,"Gaz_tracts_national.zip")]:
        expected = [v for k,v in frozen.items() if k.endswith(tail)]
        if expected != [sha(path)]: raise ValueError("Different original acquisition: " + path.name)
    with zipfile.ZipFile(gaz) as z:
        tab = csv.DictReader(io.TextIOWrapper(z.open("Gaz_tracts_national.txt"), encoding="latin1"),delimiter="\t")
        tab.fieldnames = [c.strip() for c in tab.fieldnames]
        points = {r["GEOID"]:(float(r["INTPTLONG"]),float(r["INTPTLAT"])) for r in tab}
    with (bundle/"model/zone_definition.csv").open(encoding="utf-8-sig") as f:
        zones = {r["zone_id"]:r for r in csv.DictReader(f)}
    polygons = json.loads(shoreline.read_bytes())["geometry"]["coordinates"]
    @lru_cache(None)
    def local(tract):
        if not tract.startswith("36061") or tract not in points: return None
        x,y = points[tract]
        if not any(inside(x,y,p[0]) and not any(inside(x,y,h) for h in p[1:]) for p in polygons): return None
        cell = "s2:L13:" + s2cell.lat_lon_to_token(y,x,level=13)
        if cell in zones and zones[cell]["active_flag"] != "external": return cell
        return None
    cnt, weights, sample_n, ages = Counter(), Counter(), Counter(), Counter()
    stages = Counter()
    with zipfile.ZipFile(survey) as z:
        def table(n): return csv.DictReader(io.TextIOWrapper(z.open("CSV/"+n+"_Public.csv"),encoding="cp1252"))
        age = {(r["SAMPN"],r["PERNO"]):r["AGE_R"].strip() for r in table("PER")}
        for r in table("LINKED"):
            code = r["ODTPURP"].strip()
            if code not in {"1","4"}: continue
            w = float(r["WHT_FAC3"])
            if w <= 0: continue
            home, work = ("O","D") if code == "1" else ("D","O")
            if r[work+"COUNTY"].strip() != "36061": continue
            housecounty, homecounty = r["HCOUNTY"].strip(), r[home+"COUNTY"].strip()
            home_tract,work_tract = [r[end+"TRACT"].strip().zfill(11) for end in (home,work)]
            work_cell = local(work_tract)
            home_cell = local(home_tract)
            group = zones[home_cell]["parent_zone_id"] if home_cell else market(home_tract[:5])
            if work_cell is None or home_tract not in points or group is None: continue
            cnt[group,work_cell] += w
            stages["workplace_island_record"] += 1
            if housecounty not in FIPS or housecounty != homecounty: continue
            label = age[r["SAMPN"],r["PERNO"]]
            if label in ADULT: bucket="adult19"
            elif label in AMBIGUOUS: bucket="ambiguous"
            elif label == "Younger than 16 years": bucket="under16"
            else: raise ValueError("Unrecognized survey age class "+repr(label))
            ages[label] += 1
            weights[homecounty,bucket,group,work_cell] += w
            sample_n[homecounty,bucket] += 1
    with gzip.open(params/"demand_diary_cells.csv.gz","rt",encoding="utf8") as f:
        pre = Counter()
        for r in csv.DictReader(f):
            if r["home_market"] != "-": pre[r["home_market"],r["attraction_zone"]] += float(r["weighted_persons"])
    if pre.keys() != cnt.keys() or any(not math.isclose(pre[k],cnt[k],rel_tol=1e-10,abs_tol=1e-7) for k in pre): raise ValueError("Market/work-cell decomposition differs from source controls")
    with gzip.open(params/"demand_lodes_workplace.csv.gz","rt",encoding="utf8") as f:
        jobs = {(r["home_market"],r["work_zone"]):int(r["primary_jobs_2024"]) for r in csv.DictReader(f)}
    support = {k for k in pre if jobs.get(k,0)>0}
    nt, nj = Counter(), Counter()
    for key in sorted(support):
        nt[key[0]] += pre[key]; nj[key[0]] += jobs[key]
    def factor(k):
        return nt[k[0]]*jobs[k]/nj[k[0]]/pre[k] if k in support else 1.
    total, by_cell = Counter(), Counter()
    for (home,bucket,group,work_cell),value in weights.items(): total[home,bucket]+=value*factor((group,work_cell))
    for key,value in cnt.items(): by_cell[key[1]]+=value*factor(key)
    out.mkdir(parents=True,exist_ok=True)
    def write(name,cols,rows):
        with (out/name).open("w",newline="",encoding="utf8") as f:
            wr=csv.writer(f,lineterminator="\n");wr.writerow(cols);wr.writerows(rows)
    write("od_scope_cohorts.csv",["home_county","age_group","rhts_trip_records","model_pa_trips"], ((c,g,sample_n[c,g],format(total[c,g],".15g")) for c in sorted(FIPS) for g in ["adult19","ambiguous","under16"]))
    write("od_scope_mass.csv",["work_zone","recovered_all_markets_pa"],((k,format(by_cell[k],".15g")) for k in sorted(by_cell)))
    source={"source_rhts_sha256":sha(survey),"gaz_sha256":sha(gaz),"shoreline_sha256":sha(shoreline),"matching_market_workplace_pairs":len(pre),"adjusted_common_pairs":len(support),"matching_input_control_max_diff":max(abs(pre[k]-cnt[k]) for k in pre),"age_categories":dict(sorted(ages.items())),"all_eligible_records":stages["workplace_island_record"],"frozen_inputs":{n:sha(params/n) for n in ("demand_diary_cells.csv.gz","demand_lodes_workplace.csv.gz")}}
    (out/"od_scope_cohort_receipt.json").write_text(json.dumps(source,indent=2,sort_keys=True)+"\n",encoding="utf8",newline="\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--bundle",type=Path,required=True);p.add_argument("--survey",type=Path,required=True);p.add_argument("--shoreline",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();collect(a.bundle,a.survey,a.shoreline,a.out)
