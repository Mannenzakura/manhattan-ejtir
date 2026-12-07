"""Reproduce independent weekday Manhattan comparisons. Does not fit any parameters."""
from collections import defaultdict,Counter
from datetime import date
from pathlib import Path
import argparse,csv,gzip,hashlib,json,math,re,sys
import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pyproj import Transformer
from shapely.geometry import Point,LineString

MODERN="nycdot_atr_2015_24_am_sites"
HISTORY="nycdot_historical_atr_2015_21_am"
PLAN="trmg2_fc_count_validation"

def read(p):
    if not p.exists():p=p.with_suffix(p.suffix+".gz")
    fn=gzip.open if p.suffix==".gz" else open
    with fn(p,"rt",encoding="utf-8-sig",newline="") as f: return list(csv.DictReader(f))
def save(p,rs):
    if not rs:return
    with p.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rs[0]),lineterminator="\n");w.writeheader();w.writerows(rs)
def canonical(v):
    v=re.sub(r"(\d+)(?:st|nd|rd|th)\b",r"\1",v.lower())
    labels=dict(w="west",e="east",st="street",ave="avenue",av="avenue",rd="road",blvd="boulevard",ft="fort",dr="drive",
                first="1",second="2",third="3",fourth="4",fifth="5",sixth="6",seventh="7",eighth="8",ninth="9",tenth="10",
                pkwy="parkway",pl="place")
    s=" ".join(labels.get(k,k) for k in re.findall(r"[a-z0-9]+",v))
    return {"avenue of the americas":"6 avenue","fdr drive":"franklin d roosevelt drive"}.get(s,s)
def axis(s):
    return re.sub(r"^(?:east|west) (\d+ street)$",r"\1",canonical(s))

def collapse(days,years=None,exclude=()):
    data=defaultdict(lambda:defaultdict(dict))
    for r in days:
        yr=r["date"][:4]
        if (years and yr not in years) or r["axis"] in exclude:continue
        data[(r["segment"],r["direction"],r["entity_id"],r["axis"],r["street"],r["facility_type"])][yr].setdefault(r["date"],[]).append(r["obs"])
    bysite=defaultdict(list)
    for (seg,d,lk,ax,street,kind),yrs in sorted(data.items()):
        bysite[seg].append(dict(entity_id=lk,observed_value=round(float(np.mean([np.mean([np.mean(a) for a in ds.values()]) for ds in yrs.values()])),8),
                                segment=seg,direction=d,axis=ax,street=street,facility_type=kind,years="|".join(sorted(yrs)),n_days=sum(len(v) for v in yrs.values())))
    # Most distinct measured weekdays, then stable travel direction; zero or model values play no role.
    return [sorted(v,key=lambda r:(-r["n_days"],r["direction"],int(r["entity_id"])))[0] for k,v in sorted(bysite.items())]

def stats(rs,flows):
    if len(rs)<2:return dict(n=len(rs),rho=None,mass=0)
    y=pd.Series([r["observed_value"] for r in rs],dtype=float);x=pd.Series([flows[r["entity_id"]] for r in rs],dtype=float)
    rho=x.rank().corr(y.rank());m=x.sum()/sum(flows.values())
    return dict(n=len(rs),rho=round(float(rho),9) if np.isfinite(rho) else None,NMAE=round(float((x-y).abs().sum()/y.sum()),9) if y.sum() else None,
                GEH5=float(((2*(x-y).pow(2)/(x+y).replace(0,1))<25).mean()),mass=float(m),c=float(min(1,m/.2)),zero_model=int(x.eq(0).sum()))

def run(city,out,sources,policy,register):
    policy=json.loads(policy.read_bytes())
    data=read(city/"model/link.csv");flows={r["link_id"]:float(r["flow_vph"]) for r in read(city/"model/link_flow.csv") if r["period"]=="AM"}
    out.mkdir(parents=True,exist_ok=True); blocked={axis(k) for k in policy["axes"]};held=set(policy["blocked_segments"])
    holidays={d.date().isoformat() for d in USFederalHolidayCalendar().holidays(start="2015-01-01",end="2024-12-31")}
    forbidden=holidays|set(policy["dates"]); transform=Transformer.from_crs(4326,2263,always_xy=True)
    segs=defaultdict(list);adj=defaultdict(set);fac=Counter()
    for l in data:
        if l["is_connector"]!="0":continue
        seg=l["segment_id"].zfill(7);segs[seg].append(l)
        for n in ["from_node_id","to_node_id"]:adj[l[n]].add(canonical(l["street"]))
    directions={"NB":0,"EB":90,"SB":180,"WB":270}
    cache={}
    def match(st,sid,d,z,a,b):
        key=(st,sid,d,z,a,b)
        if key in cache:return cache[key]
        found=[]
        for l in segs.get(sid,[]):
            if canonical(st)!=canonical(l["street"]) or axis(l["street"]) in blocked:continue
            pts=[transform.transform(float(p[0]),float(p[1])) for p in re.findall(r"(-?\d+\.\d+)\s+(-?\d+\.\d+)",l["geometry"])]
            if len(pts)<2:continue
            h=math.degrees(math.atan2(pts[-1][0]-pts[0][0],pts[-1][1]-pts[0][1]))%360
            if abs((h-directions[d]+180)%360-180)>35:continue
            if z:
                pt=re.fullmatch(r"POINT\s*\(([\d.]+) ([\d.]+)\)",z)
                if not pt or LineString(pts).distance(Point(float(pt[1]),float(pt[2])))>65.617:continue
            else:
                u,v=canonical(a),canonical(b);n1,n2=adj[l["from_node_id"]],adj[l["to_node_id"]]
                if not u or not v or u==v or not ((u in n1 and v in n2) or (v in n1 and u in n2)):continue
            found.append(l)
        cache[key]=found[0] if len(found)==1 else None
        return cache[key]
    samples={};table={}
    for src,modern in [(MODERN,True),(HISTORY,False)]:
        ds=[]; audit=Counter(); duplicate=Counter()
        for r in read(sources[src]):
            audit["total"]+=1
            if not r["segmentid"]:continue
            sid=r["segmentid"].zfill(7);d=r["direction"];st=r["street"] if modern else r["roadway_name"]
            if sid not in segs:continue
            audit["model_segment"]+=1
            if sid in held or axis(st) in blocked or d not in directions:continue
            dt=date(int(r["yr"]),int(r["m"]),int(r["d"])) if modern else date.fromisoformat(r["date"][:10])
            if dt.weekday()>=5 or dt.isoformat() in forbidden:continue
            if modern:
                if not all(r[k]=="12" for k in ["n","n_clock","n_vol"]) or float(r["mn"])<0:continue
                y=float(r["total"])/3
                point=r["wktgeom"];a=r["fromst"];b=r["tost"]
            else:
                hours=[r[k] for k in ["_7_00_8_00am","_8_00_9_00am","_9_00_10_00am"]]
                if any(not h or float(h)<0 for h in hours):continue
                y=sum(map(float,hours))/3;point=None;a=r["from"];b=r["to"]
            l=match(st,sid,d,point,a,b)
            if not l:continue
            ds.append(dict(entity_id=l["link_id"],segment=sid,direction=d,axis=axis(st),street=l["street"],facility_type=l["facility_type"],date=dt.isoformat(),obs=y))
            duplicate[l['link_id'],dt.isoformat()]+=1
        # Multiple published rows at the same counter/direction/day can repeat the same request.
        # Discard conflicted/repeated dates rather than giving them additional weight.
        ds=[r for r in ds if duplicate[r['entity_id'],r['date']]==1]
        audit["admitted_station_days"]=len(ds);audit["duplicated_id_days_excluded"]=sum(n>1 for n in duplicate.values())
        samples[src]=ds;rs=collapse(ds)
        save(out/(src+"_days.csv"),ds);save(out/(src+"_sites.csv"),rs)
        masks={"all":rs,"reference_2024":collapse(ds,{"2024"}),"pre2020":collapse(ds,{str(y) for y in range(2015,2020)}),"2019_to_2021":collapse(ds,{"2019","2020","2021"}),"nonpandemic":collapse(ds,{str(i) for i in range(2015,2025) if i not in (2020,2021)})}
        masks.update({yr:collapse(ds,{yr}) for yr in sorted({r["date"][:4] for r in ds})})
        table[src]={k:stats(a,flows) for k,a in masks.items()};table[src]["screen"]=dict(audit)
        table[src]["by_facility"]={k:stats([r for r in rs if r["facility_type"]==k],flows) for k in sorted({r["facility_type"] for r in rs})}
        omitted=[stats([r for r in rs if r["axis"]!=k],flows)["rho"] for k in sorted({r["axis"] for r in rs})];stable=[v for v in omitted if v is not None]
        table[src]["leave_one_corridor_rho"]=[min(stable),max(stable)] if stable else []
    source=HISTORY if table[HISTORY]["all"]["n"]>=2*table[MODERN]["all"]["n"] and table[HISTORY]["2019_to_2021"]["n"]>=30 else MODERN
    selected=collapse(samples[source]);save(out/"observed.csv",[{"entity_id":r["entity_id"],"observed_value":r["observed_value"]} for r in selected])
    old=read(city/"evidence/s3_flow/observed_auto.csv");table["unchanged_35"]=stats(old,flows);table["chosen"]=source
    (out/"results.json").write_text(json.dumps(table,indent=2,allow_nan=False)+"\n")
    if register:
        mat=read(city/"evidence_matrix.csv");row=next(r for r in mat if r["quantity"]=="link_volume")
        row.update(primary_source=source,primary_family="traffic_count",secondary_source=PLAN,secondary_family="planning_model",
            observation_method="NYC DOT weekday measured 07-10 all-vehicle counts, directional physical cuts, strict whole-corridor exclusion. TRIANGLE planning class evidence is separate.",
            note=f"{len(selected)} distinct physical cuts after fixed site/time/geometry rules. Vehicle counters include commercial and nonhousehold traffic excluded by the assignment. Historical calendar transfer and nonrandom locations limit interpretation. Relative use; measured counts retained as observed. Both ATR archives, all 35 classified stations, and Carey/QMT checks remain disclosed. No scaling or fitted count.")
        save(city/"evidence_matrix.csv",mat)
        ag=read(city/"evidence/evidence_agreement.csv")
        # Retain old 35-site observations explicitly, even though no longer matrix-named.
        ag=[r for r in ag if not (r['quantity']=='link_volume' and r['evidence_source'] in (MODERN,HISTORY))]
        record=dict.fromkeys(ag[0],"")
        record.update(quantity="link_volume",evidence_source=source,metric="spearman_rank_correlation",
                      observed_file="evidence/s4_flow/observed.csv",value=table[source]["all"]["rho"],
                      observed_basis="One directional link per real physical station; complete weekday 07-10 city-published counts; no fit or extrapolation.",
                      note="All vehicles versus household modeled traffic, so absolute counts are descriptive only. All known training/selection corridors and prior dates excluded. Computed over both zeros and nonzeros.")
        save(city/"evidence/evidence_agreement.csv",ag+[record])
    print(json.dumps({k:table[k]["all"] for k in (MODERN,HISTORY)}),source,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--city",required=True,type=Path);a=p.parse_args();c=a.city.resolve()
    m={r["source"]:r for r in json.loads((c/"connection_manifest.json").read_bytes())["layers"]}
    sources={k:c/m[k]["carried_as"] for k in (MODERN,HISTORY)}
    for k,path in sources.items():assert hashlib.sha256(path.read_bytes()).hexdigest()==m[k]["checksum"]
    run(c,c/"evidence/s4_flow",sources,c/"pipeline/params/s4_flow/policy.json",True)

