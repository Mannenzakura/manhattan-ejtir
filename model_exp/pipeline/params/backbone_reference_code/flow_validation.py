"""Rebuild a physically deduplicated, independent Manhattan road-use comparison."""
import argparse
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean
import sys
import numpy as np
import pandas as pd

ATR = "nycdot_atr_2023_25_0710"
MAN = "nycdot_manual_classes_2023_25_0710"
PLAN = "trmg2_fc_count_validation"
FILES = (ATR, MAN, PLAN)

def read(path):
    from evidence_observations import read as csv_read
    return csv_read(path if path.exists() else path.with_suffix(".csv.gz"))

def save(path, rows):
    import csv
    if not rows:
        return
    with path.open("w",encoding="utf8",newline="") as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

def canon(s):
    from evidence_observations import canon as canonical
    s=canonical(s)
    # Convert standalone spelled avenue ordinals as well as conventional common abbreviations.
    words={"first":"1","second":"2","third":"3","fourth":"4","tenth":"10",
           "dr":"drive","pkwy":"parkway","pl":"place","pk":"park","ctr":"center"}
    return " ".join(words.get(x,x) for x in s.split())

def enough(rows):
    return len(rows)>=2 and len({r["observed_value"] for r in rows})>=2 and len({r["modeled"] for r in rows})>=2

def evaluate(rows,total):
    obs=np.asarray([r["observed_value"] for r in rows]); mod=np.asarray([r["modeled"] for r in rows])
    rho=float(pd.Series(obs).rank().corr(pd.Series(mod).rank())) if enough(rows) else None
    return dict(sites=len(rows),model_mass_share=float(mod.sum())/total,rho=rho,
                nmae=float(abs(obs-mod).sum()/obs.sum()) if len(obs) and obs.sum()>0 else None,
                geh_share_below_5=float(np.mean((2*(obs-mod)**2/np.maximum(obs+mod,1e-16))<25)) if len(obs) else None,
                modeled_zero=int(sum(mod==0)))

def collapsed(rows,field,flow,dedup=True):
    years=defaultdict(lambda:defaultdict(list))
    for r in rows:
        years[(r["entity_id"],r["segment_id"],r["street"])][r["date"][:4]].append(r[field])
    obs=[]
    for (link,seg,street),yrs in sorted(years.items(), key=lambda a:int(a[0][0])):
        obs.append(dict(entity_id=link,observed_value=round(mean(mean(v) for v in yrs.values()),8),
                        modeled=flow[link],segment_id=seg,street=street,years="|".join(sorted(yrs)),
                        weekdays=sum(map(len,yrs.values()))))
    if not dedup:return obs
    keep={}
    for r in obs:keep.setdefault(r["segment_id"],r)
    return list(keep.values())

def run(city,out,raw,policy,annotate):
    sys.path.insert(0,str(city/"pipeline"))
    from evidence_observations import geom,xy,angle,bearing
    from build_evidence import audit_atr
    from tempfile import TemporaryDirectory
    out.mkdir(exist_ok=True,parents=True)
    net=read(city/"model/link.csv")
    flows={r["link_id"]:float(r["flow_vph"]) for r in read(city/"model/link_flow.csv") if r["period"]=="AM"}
    mass=sum(flows.values())
    rules=json.loads(policy.read_bytes())
    blocked=set(rules["streets"])
    blocked_dates=set(rules["dates"])
    byseg=defaultdict(list);adj=defaultdict(set);byid={}
    for r in net:
        if r["is_connector"]!="0":continue
        seg=r["segment_id"].zfill(7);byseg[seg].append(r);byid[r["link_id"]]=r
        for n in (r["from_node_id"],r["to_node_id"]):adj[n].add(canon(r["street"]))
    ax={"NB":0,"EB":90,"SB":180,"WB":270}
    def keepstreet(s):
        name=canon(s)
        if name in blocked:return False
        return not re.fullmatch(r"(?:(?:east|west) )?(?:23|34|42) street",name)
    def excluded(day):return day.weekday()>=5 or day.isoformat() in blocked_dates
    audit=Counter();groups=defaultdict(list);rawrows=read(raw[MAN])
    hrs=("_7_00_8_00am","_8_00_9_00am","_9_00_10_00am")
    for r in rawrows:
        day=date.fromisoformat(r["date"][:10]);seg=r["segmentid"].zfill(7);d=r["direction"]
        if excluded(day) or seg not in byseg or d not in ax:continue
        groups[(seg,d,day,r["roadway_name"],r["from"],r["to"])].append(r)
    manual=[];seen=set()
    expected={"autos","commercial vehicle","heavy truck","medium truck","other bus","school bus","taxi"}
    for (seg,d,day,street,a,b),records in groups.items():
        if not keepstreet(street):continue
        classes={" ".join(r["veh_class_type"].lower().split()):r for r in records}
        if set(classes)!=expected or len(records)!=7:continue
        audit["manual_seven_classes"]+=1
        candidates=[]
        for v in byseg[seg]:
            if canon(v["street"])!=canon(street) or not keepstreet(v["street"]):continue
            coords=[xy(*p) for p in geom(v)]
            if len(coords)<2 or angle(ax[d],bearing(coords[0],coords[-1]))>35:continue
            n1,n2=adj[v["from_node_id"]],adj[v["to_node_id"]]
            u,w=canon(a),canon(b)
            if u==w or not ((u in n1 and w in n2) or (w in n1 and u in n2)):continue
            candidates.append(v)
        if len(candidates)!=1:continue
        v=candidates[0];link=v["link_id"];ck=(link,day)
        if ck in seen:raise ValueError("Repeated manual link/date "+str(ck))
        seen.add(ck)
        sums={cls:sum(float(r[h]) for h in hrs)/3 for cls,r in classes.items()}
        if any(float(r[h])<0 for r in classes.values() for h in hrs):continue
        manual.append(dict(entity_id=link,segment_id=seg,street=v["street"],direction=d,date=day.isoformat(),
                           autos=sums["autos"],all_vehicles=sum(sums.values()),taxi=sums["taxi"],
                           published_from=a,published_to=b))

    # Keep dated ATR evidence, using the team's existing geodesy/angle/distance tests.
    atrrows=read(raw[ATR]);valid=defaultdict(list)
    for r in atrrows:
        day=date(int(r["yr"]),int(r["m"]),int(r["d"]))
        if not excluded(day) and keepstreet(r["street"]):valid[day].append(r)
    atr=[]
    with TemporaryDirectory(dir=out) as tmp:
        temp=Path(tmp);source=temp/"day.csv"
        # Reuse identical spatial screening, limiting candidate links to the day's IDs for speed.
        for day,records in sorted(valid.items()):
            save(source,records)
            segset={r["segmentid"].zfill(7) for r in records}
            elig=[v for seg in segset for v in byseg[seg] if keepstreet(v["street"])]
            for a in audit_atr(source,elig,temp):
                l=a["entity_id"];r=byid[l]
                atr.append(dict(entity_id=l,segment_id=r["segment_id"].zfill(7),street=r["street"],
                                date=day.isoformat(),all_vehicles=float(a["observed_all_vehicle_vph"])))
    main=collapsed(manual,"autos",flows);atr_sites=collapsed(atr,"all_vehicles",flows)
    all_veh=collapsed(manual,"all_vehicles",flows)
    assert {r["entity_id"] for r in main}=={r["entity_id"] for r in all_veh}
    save(out/"manual_link_days.csv",manual);save(out/"atr_link_days.csv",atr)
    save(out/"atr_sites.csv",atr_sites);save(out/"manual_sites.csv",main)
    save(out/"observed_auto.csv",[dict(entity_id=r["entity_id"],observed_value=r["observed_value"]) for r in main])
    result={}
    for cohort,recs,col in [("manual_autos",manual,"autos"),("manual_all",manual,"all_vehicles"),("atr_all",atr,"all_vehicles")]:
        for yr in ("all","2023","2024","2025"):
            sample = [v for v in recs if yr=="all" or v["date"][:4]==yr]
            result[cohort+"_"+yr]=evaluate(collapsed(sample,col,flows),mass)
        result[cohort+"_both_directions"]=evaluate(collapsed(recs,col,flows,False),mass)
    result["manual_diagnostics"]=dict(audit)
    result["holdout"]=rules
    omit=[evaluate(main[:i]+main[i+1:],mass)["rho"] for i in range(len(main))]
    omit=[v for v in omit if v is not None]
    if omit:result["manual_leave_one_site_rho"]=[min(omit),max(omit)]
    same={(r["entity_id"],r["date"]):r for r in atr}
    pairs=[dict(entity_id=r["entity_id"],date=r["date"],manual_auto=r["autos"],manual_all=r["all_vehicles"],atr_all=same[(r["entity_id"],r["date"])]["all_vehicles"]) for r in manual if (r["entity_id"],r["date"]) in same]
    save(out/"manual_atr_same_day.csv",pairs)
    result["manual_atr_same_day_count"]=len(pairs)
    # This secondary regional benchmark transfers only the direction of functional-class differences.
    local=defaultdict(list)
    for r in read(city/"evidence/trmg2_capacity_comparison.csv"):
        if r["link_id"] in flows:local[r["trmg2_analogue"]].append(flows[r["link_id"]])
    classrows=[]
    for r in read(raw[PLAN]):
        k=r["HCMType"]
        if k in local:
            classrows.append(dict(road_class=k,triangle_count_sites=int(r["N"]),triangle_count_per_site=float(r["TotalCount"])/int(r["N"]),
                triangle_assigned_per_site=float(r["TotalVolume"])/int(r["N"]),manhattan_am_household_mean=mean(local[k]),manhattan_directed_links=len(local[k])))
    save(out/"planning_class_comparison.csv",classrows)
    result["planning_class_count"]=len(classrows)
    if classrows:
        result["triangle_order_high_first"]=[x["road_class"] for x in sorted(classrows,key=lambda x:-x["triangle_assigned_per_site"])]
        result["manhattan_order_high_first"]=[x["road_class"] for x in sorted(classrows,key=lambda x:-x["manhattan_am_household_mean"])]
    (out/"summary.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf8")
    if annotate:
        assert len(main)>=10 and len(classrows)>=2 and result["manual_autos_all"]["rho"] is not None
        ev=city/"evidence"; matrix=read(city/"evidence_matrix.csv"); row=next(r for r in matrix if r["quantity"]=="link_volume")
        row.update(primary_source=MAN,primary_family="traffic_count",secondary_source=PLAN,secondary_family="planning_model",
                   observation_method="NYC DOT classified automobile counts; registry-ID and direction matched, both named cross streets verified. Standalone TRMG2 North Carolina planning assignment and local road-class ranking reported separately.",
                   evidence_role="validation",held_out="True",note="One direction per physical site; 2023-25 complete weekday 07-10 counts, excluding volume and speed fit streets/dates. Auto excludes the separately counted taxi and goods classes, but includes non-household private use and some for-hire vehicles. North Carolina class ranking transfers neither traffic levels nor Manhattan measurements. ATR and MTA remain additional context.",
                   corroboration="tested_relative_usage")
        save(city/"evidence_matrix.csv",matrix)
        ag=[r for r in read(ev/"evidence_agreement.csv") if r["quantity"]!="link_volume"]
        ag.append(dict.fromkeys(ag[0],""))
        ag[-1].update(quantity="link_volume",metric="spearman_rank_correlation",evidence_source=MAN,observed_file="evidence/s3_flow/observed_auto.csv",
                      observed_basis="Independent NYC DOT manual automobile class, 07-10 complete weekday windows. Relative directional use at one link per site, disjoint training streets and dates, zero model values retained.",
                      value=round(result["manual_autos_all"]["rho"],8),note="Population omits identified taxis/buses/trucks but includes non-household and some for-hire vehicles. See manual-all and ATR sensitivities. No level fit, scaling or network expansion.")
        save(ev/"evidence_agreement.csv",ag)

def main():
    p=argparse.ArgumentParser();p.add_argument("--bundle",type=Path,required=True);p.add_argument("--diagnostic-dir",type=Path)
    args=p.parse_args();city=args.bundle.resolve()
    if args.diagnostic_dir:
        here=Path(__file__).resolve().parent
        run(city,args.diagnostic_dir.resolve(),{k:here/(k+".csv") for k in FILES},here/"holdout.json",False)
    else:
        regs={r["source"]:r for r in json.loads((city/"connection_manifest.json").read_bytes())["layers"]}
        raw={k:city/regs[k]["carried_as"] for k in FILES}
        for k,path in raw.items():assert sha256(path.read_bytes()).hexdigest()==regs[k]["checksum"]
        run(city,city/"evidence/s3_flow",raw,city/"pipeline/params/s3_flow/holdout.json",True)
if __name__=="__main__":main()

