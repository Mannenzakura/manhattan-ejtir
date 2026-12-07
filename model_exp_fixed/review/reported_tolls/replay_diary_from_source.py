"""Apply only explicit, geographically consistent household diary reports to gateway IDs.
Uses frozen public inputs and the original geographic rules; writes only aggregate outputs.
"""
from collections import Counter,defaultdict
import csv,gzip,hashlib,io,json,math,sys,zipfile
from pathlib import Path
from functools import lru_cache
from statistics import mean
import argparse

from gateway_geography import market,inside_ring,purpose_and_direction,mode_of,distance,write_gzip
import s2cell

NAMES={"BROOKLYN-BATTERY TUNNEL":"Hugh L. Carey Tunnel","BROOKLYN BATTERY TUNNEL":"Hugh L. Carey Tunnel","BATTERY TUNNEL":"Hugh L. Carey Tunnel","HUGH L. CAREY TUNNEL":"Hugh L. Carey Tunnel",
       "MIDTOWN TUNNEL":"Queens-Midtown Tunnel","QUEENS MIDTOWN TUNNEL":"Queens-Midtown Tunnel","QUEENS-MIDTOWN TUNNEL":"Queens-Midtown Tunnel",
       "GEORGE WASHINGTON BRIDGE":"George Washington Bridge","HENRY HUDSON BRIDGE":"Henry Hudson Bridge","LINCOLN TUNNEL":"Lincoln Tunnel","HOLLAND TUNNEL":"Holland Tunnel"}
def rows(path):
    with (gzip.open if path.suffix==".gz" else open)(path,"rt",encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def put(path,items):
    with path.open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(items[0]),lineterminator="\n");w.writeheader();w.writerows(items)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def main(city,out,survey,study):
    if out.resolve().is_relative_to(city.resolve()):raise ValueError("Use an output directory outside the city.")
    out.mkdir(exist_ok=True,parents=True);params=city/"pipeline/params"
    study=study.resolve()
    gates=json.loads((study/"study_areas.json").read_bytes())["cities"]["manhattan"]["gateways"]
    gmap={g["crossing"]:g for g in gates}
    zones={r["zone_id"]:r for r in rows(study/"manhattan_zone_definition.csv")}
    polygons=json.loads((study/"manhattan_boundary.geojson").read_bytes())["geometry"]["coordinates"]
    manifest=json.loads((city/"connection_manifest.json").read_bytes())["layers"]
    layers={r["source"]:r for r in manifest}
    diary=survey.resolve(); assert sha(diary)==layers["rhts_diary"]["checksum"]
    gaz=city/layers["rhts_gazetteer_us"]["carried_as"]
    assert sha(gaz)==layers["rhts_gazetteer_us"]["checksum"]
    with zipfile.ZipFile(gaz) as z:
        r=csv.DictReader(io.TextIOWrapper(z.open("Gaz_tracts_national.txt"),encoding="latin1"),delimiter="\t")
        r.fieldnames=[c.strip() for c in r.fieldnames]
        points={x["GEOID"]:(float(x["INTPTLONG"]),float(x["INTPTLAT"])) for x in r}
    @lru_cache(None)
    def local(t):
        if not t.startswith("36061") or t not in points:return None
        x,y=points[t]
        if not any(inside_ring(x,y,p[0]) and not any(inside_ring(x,y,h) for h in p[1:]) for p in polygons):return None
        key="s2:L13:"+s2cell.lat_lon_to_token(y,x,level=13)
        return key if key in zones and zones[key]["active_flag"]!="external" else None
    @lru_cache(None)
    def gateway(outer,inner,inbound):
        if outer not in points:return None
        side=market(outer[:5]); forbidden="Willis Avenue Bridge" if inbound else "Third Avenue Bridge"
        opts=[g for g in gates if g["side"].split(" (")[0]==side and g["crossing"]!=forbidden]
        if not opts:return None
        def cost(g):
            p=g["lon"],g["lat"]
            return distance(points[outer],p)+distance(p,points[inner]),g["crossing"]
        return min(opts,key=cost)["zone_id"]
    old=defaultdict(lambda:[0,0.,0.]);new=defaultdict(lambda:[0,0.,0.]);audit=Counter();group=defaultdict(lambda:[0,0.,set()]);matched=Counter()
    with zipfile.ZipFile(diary) as z:
        raw=csv.DictReader(io.TextIOWrapper(z.open("CSV/LINKED_Public.csv"),encoding="cp1252"))
        for r in raw:
            if "36061" not in (r["OCOUNTY"].strip(),r["DCOUNTY"].strip()):continue
            weight=float(r["WHT_FAC3"]); a,b=[r[k].strip().zfill(11) for k in ("OTRACT","DTRACT")]
            if weight<=0:continue
            oa,db=local(a),local(b)
            if not (oa or db):continue
            oz,dz=oa or gateway(a,b,True),db or gateway(b,a,False)
            if not oz or not dz:continue
            pu,forward=purpose_and_direction(r);mode,driver=mode_of(r)
            h=int(r["TRP_DEP_HR"])%24; period="AM" if 7<=h<10 else "MD" if 10<=h<16 else "PM" if 16<=h<19 else "NT"
            home_local,work_local=(oa,db) if forward else (db,oa); ht=a if forward else b
            marketgroup=zones[home_local]["parent_zone_id"] if pu=="home_work" and work_local and home_local else market(ht[:5]) if pu=="home_work" and work_local else "-"
            u,v=oz,dz
            if bool(oa)!=bool(db) and mode=="auto":
                audit["eligible_mapped_external_auto"]+=1
                reported={NAMES[r["TOPN"+str(i)].strip().upper()] for i in (1,2,3) if r["TLFC"+str(i)].strip()=="2" and r["TOPN"+str(i)].strip().upper() in NAMES}
                if len(reported)==1:
                    name=next(iter(reported)); g=gmap[name]
                    direction="inbound" if db else "outbound"; legacy=oz if db else dz
                    if market((a if db else b)[:5])==g["side"].split(" (")[0]:
                        audit["explicit_consistent"]+=1
                        if db:u=g["zone_id"]
                        else:v=g["zone_id"]
                        flag=legacy!=g["zone_id"]; audit["corrected" if flag else "confirmed"]+=1
                        key=(name,direction,period,flag)
                        group[key][0]+=1;group[key][1]+=weight;group[key][2].add(r["SAMPN"])
                        matched[(legacy,g["zone_id"])]+=1
                    else:audit["explicit_other_market"]+=1
                elif len(reported)>1:audit["more_than_one_named_manhattan_toll"]+=1
            for results,xy in [(old,(oz,dz)),(new,(u,v))]:
                pa,at=xy if forward else xy[::-1]
                v3=results[(pu,mode,period,int(forward),pa,at,marketgroup)]
                v3[0]+=1;v3[1]+=weight;v3[2]+=weight if driver else 0
    rawfile=params/"demand_diary_cells.csv.gz";hdr=["purpose","mode","period","forward","production_zone","attraction_zone","home_market","survey_rows","weighted_persons","weighted_drivers"]
    def wr(target,items):
        write_gzip(target,hdr,((*k,rec[0],format(rec[1],".15g"),format(rec[2],".15g")) for k,rec in sorted(items.items())))
    orig=out/"original_rebuilt.csv.gz";wr(orig,old)
    assert hashlib.sha256(gzip.decompress(orig.read_bytes())).hexdigest()=="9ccc0ad892eef5d8f7d47be719b196631304dc45a0ac0ba722c0205e9f2e7932", "Source-derived baseline does not match the frozen diary"
    corrected=out/"recomputed_corrected.csv.gz"
    wr(corrected,new)
    reference=gzip.decompress(rawfile.read_bytes()); result=gzip.decompress(corrected.read_bytes())
    if reference!=result: raise ValueError("Source-derived corrections do not reproduce the supplied model input")
    totals=lambda coll:tuple(sum(v[i] for v in coll.values()) for i in (0,1,2))
    assert all(math.isclose(x,y,rel_tol=1e-11) for x,y in zip(totals(old),totals(new)))
    put(out/"reported_gateway_audit.csv",[dict(crossing=k[0],direction=k[1],period=k[2],corrected=k[3],diary_rows=v[0],expanded_persons=v[1],households=len(v[2])) for k,v in sorted(group.items())])
    put(out/"gateway_transitions.csv",[dict(geometric_zone=k[0],reported_zone=k[1],rows=v) for k,v in sorted(matched.items())])
    (out/"summary.json").write_text(json.dumps(dict(rule=NAMES,counts=dict(audit),old_sha256=sha(orig),new_sha256=sha(corrected),matched_inputs={k:layers[k]["checksum"] for k in ("rhts_diary","rhts_gazetteer_us")},totals_before=totals(old),totals_after=totals(new)),indent=2)+"\n",encoding="utf8")
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ("bundle","survey","study-dir","out"):
        p.add_argument("--"+key,type=Path,required=True)
    a=p.parse_args(); main(a.bundle.resolve(),a.out.resolve(),a.survey.resolve(),a.study_dir.resolve())
