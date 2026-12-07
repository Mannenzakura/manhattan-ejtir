"""Audit model P-A activity ends by re-reading original source data; no individual records are exported."""
import argparse
from collections import Counter
import csv
from functools import lru_cache
import hashlib
import io
import json
from math import cos, hypot, radians
from pathlib import Path
import zipfile

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
import s2cell
from shapely import Point, prepare
from shapely.geometry import shape


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def side(county):
    if county in {"36047","36085"}: return "Brooklyn"
    if county in {"36081","36059","36103"}: return "Queens"
    if county.startswith(("34","42")) or county=="36087": return "New Jersey"
    if county.startswith("09") or county in {"36005","36119","36079","36027"}: return "Bronx"
    return None


def distance(a,b):
    return hypot((a[0]-b[0])*cos(radians((a[1]+b[1])/2)),a[1]-b[1])


def metrics(values, permits):
    a,b=np.asarray(values,float),np.asarray(permits,float)
    return {"positive_cells":int((a>0).sum()),"zones":len(a),"rank_rho":float(spearmanr(a,b).statistic),
            "total_variation":float(abs(a/a.sum()-b/b.sum()).sum()/2)}


def run(bundle, survey, study, output):
    output.mkdir(exist_ok=True,parents=True)
    layers={r["source"]:r for r in json.loads((bundle/"connection_manifest.json").read_bytes())["layers"]}
    def source(name):
        path=bundle/layers[name]["carried_as"]
        if sha(path)!=layers[name]["checksum"]: raise ValueError(name+" source checksum differs")
        return path
    if sha(survey)!=layers["rhts_diary"]["checksum"]: raise ValueError("Survey checksum differs")
    gaz=source("rhts_gazetteer_us")
    permit_raw=source("nyc_dohmh_2024_inspected_active_cohort")
    prep=bundle/"pipeline/params"
    with zipfile.ZipFile(gaz) as z:
        df=pd.read_csv(z.open("Gaz_tracts_national.txt"),sep="\t",encoding="latin1",dtype=str)
        df.columns=df.columns.str.strip()
        coords=dict(zip(df.GEOID,zip(df.INTPTLONG.astype(float),df.INTPTLAT.astype(float))))
    frozen=pd.read_csv(prep/"network_inputs/frozen_definition.csv").set_index("zone_id")
    core=frozen.index[frozen.active_flag=="core"]
    island=shape(json.loads((prep/"modal_inputs/island.json").read_bytes())["geometry"])
    prepare(island)
    gateways=json.loads(study.read_bytes())["cities"]["manhattan"]["gateways"]
    fingerprint=json.loads((prep/"demand_preparation.json").read_bytes())["input_fingerprints"]
    assert sha(study)==next(v for k,v in fingerprint.items() if k.endswith("/study_areas.json"))
    @lru_cache(None)
    def local(tract):
        if not tract.startswith("36061") or tract not in coords or not island.contains(Point(*coords[tract])): return None
        lon,lat=coords[tract]
        zone="s2:L13:"+s2cell.lat_lon_to_token(lat,lon,level=13)
        return zone if zone in frozen.index and frozen.at[zone,"active_flag"]!="external" else None
    @lru_cache(None)
    def gateway(outer,inner,inbound):
        if outer not in coords: return None
        opt=[g for g in gateways if g["side"].split(" (")[0]==side(outer[:5]) and g["crossing"]!=("Willis Avenue Bridge" if inbound else "Third Avenue Bridge")]
        if not opt: return None
        def travel(g):
            p=(g["lon"],g["lat"])
            return distance(coords[outer],p)+distance(p,coords[inner]),g["crossing"]
        return min(opt,key=travel)["zone_id"]

    diary=[]
    regional=Counter()
    chart_weights=Counter()
    with zipfile.ZipFile(survey) as z:
        f=csv.DictReader(io.TextIOWrapper(z.open("CSV/LINKED_Public.csv"),encoding="cp1252"))
        for r in f:
            work=int(r["WORKTRIP"])
            regional[work]+=1
            chart_weights[work,int(r["ADJ_COUNTY"])]+=float(r["WHT_FAC3"])
            if "36061" not in (r["OCOUNTY"].strip(),r["DCOUNTY"].strip()): continue
            w=float(r["WHT_FAC3"])
            if not w: continue
            o,d=(r[k].strip().zfill(11) for k in ("OTRACT","DTRACT"))
            a,b=local(o),local(d)
            if not(a or b): continue
            oz,dz=a or gateway(o,d,True),b or gateway(d,o,False)
            if not(oz and dz): continue
            # The same frozen, explicitly named and geographically consistent toll set as the diary configuration.
            if bool(a)!=bool(b) and int(r["PMODE"]) in (17,19):
                aliases={'BROOKLYN-BATTERY TUNNEL': 'Hugh L. Carey Tunnel', 'BROOKLYN BATTERY TUNNEL': 'Hugh L. Carey Tunnel', 'BATTERY TUNNEL': 'Hugh L. Carey Tunnel', 'HUGH L. CAREY TUNNEL': 'Hugh L. Carey Tunnel', 'MIDTOWN TUNNEL': 'Queens-Midtown Tunnel', 'QUEENS MIDTOWN TUNNEL': 'Queens-Midtown Tunnel', 'QUEENS-MIDTOWN TUNNEL': 'Queens-Midtown Tunnel', 'GEORGE WASHINGTON BRIDGE': 'George Washington Bridge', 'HENRY HUDSON BRIDGE': 'Henry Hudson Bridge', 'LINCOLN TUNNEL': 'Lincoln Tunnel', 'HOLLAND TUNNEL': 'Holland Tunnel'}
                reported={aliases[r["TOPN"+str(i)].strip().upper()] for i in (1,2,3) if r["TLFC"+str(i)].strip()=="2" and r["TOPN"+str(i)].strip().upper() in aliases}
                if len(reported)==1:
                    g=next(item for item in gateways if item["crossing"]==next(iter(reported)))
                    if side((o if b else d)[:5])==g["side"].split(" (")[0]:
                        if b:oz=g["zone_id"]
                        else:dz=g["zone_id"]
            p=int(r["ODTPURP"])
            purpose= "home_work" if p in (1,4) else "home_school" if p in (2,5) else "home_other" if p in (3,6) else "nonhome"
            forward=p not in (4,5,6)
            pa,attr=(oz,dz) if forward else (dz,oz)
            localhome,localwork=(a,b) if forward else (b,a)
            group=(frozen.at[localhome,"parent_zone_id"] if localhome else side((o if forward else d)[:5])) if (purpose=="home_work" and localwork) else "-"
            k="D" if forward else "O"
            eat=int(r[k+"TPURP"])==21
            assert eat==(int(r[k+"TPURP_AGG"])==7)
            diary.append((pa,attr,purpose,group,forward,eat,w,r["SAMPN"]))
    rows=pd.DataFrame(diary,columns=["prod","zone_id","purpose","home_market","forward","eat","weight","household"])
    assert not rows.home_market.isna().any()
    daily=pd.read_csv(bundle/"model/trip_generation.csv")
    raw=rows.groupby(["zone_id","purpose"]).weight.sum().reindex(pd.MultiIndex.from_frame(daily[["zone_id","purpose"]]),fill_value=0)
    pre_error=float(np.max(np.abs(raw.to_numpy()-daily.attractions_unbalanced.to_numpy())))
    assert pre_error<2e-6
    jobs=pd.read_csv(prep/"demand_lodes_workplace.csv.gz").rename(columns={"work_zone":"zone_id"})
    shared=(rows[rows.home_market!="-"].groupby(["home_market","zone_id"]).weight.sum().rename("observed").reset_index()
            .merge(jobs[jobs.primary_jobs_2024>0],on=["home_market","zone_id"]))
    by=shared.groupby("home_market")
    shared["calibration"]=by["observed"].transform("sum")*shared.primary_jobs_2024/by["primary_jobs_2024"].transform("sum")/shared["observed"]
    rows=rows.merge(shared[["home_market","zone_id","calibration"]],on=["home_market","zone_id"],how="left",validate="many_to_one")
    rows["expanded"]=rows.weight*rows.calibration.fillna(1)
    assert rows.loc[rows.eat,"calibration"].isna().all()
    rows["activity"]=np.select([rows.purpose.eq("home_work"),rows.purpose.eq("home_school"),rows.eat],
                                     ["home_work","home_school","dining"],default="remaining")
    audit=rows.groupby(["zone_id","purpose","activity"]).expanded.sum().unstack(fill_value=0).reset_index()
    summary=daily.merge(audit,on=["zone_id","purpose"],how="left").fillna(0)
    error=float(abs(summary[["home_work","home_school","dining","remaining"]].sum(axis=1)-summary.attractions).max())
    assert error<2e-6 and len(summary)==len(frozen)*4
    # Every diagnostic zone remains present, including those without sampled meal ends.
    members=rows[rows.zone_id.isin(core)].copy()
    permits=pd.read_csv(bundle/"evidence/restaurant_permits_sector72_core.csv").set_index("zone_id").loc[core,"restaurant_permits"]
    # Recompute published permit-to-core assignment directly from carried CAMIS lon/lat.
    po=pd.read_csv(permit_raw,dtype={"camis":str})
    assert po.camis.is_unique
    geocoded=po.loc[po.longitude.between(-75,-73)&po.latitude.between(40,41)].copy()
    geocoded["zone_id"]=["s2:L13:"+s2cell.lat_lon_to_token(y,x,level=13) for x,y in zip(geocoded.longitude,geocoded.latitude)]
    count=geocoded.groupby("zone_id").size().reindex(core,fill_value=0)
    assert (count==permits).all()
    eating=members[members.eat]
    areas=pd.DataFrame({"permit_count":permits})
    for key,select in {"pa":eating,"arrivals_only":eating[eating.forward],"return_home_legs":eating[~eating.forward],
                       "home_other":eating[eating.purpose=="home_other"],"nonhome":eating[eating.purpose=="nonhome"]}.items():
        areas[key+"_weighted"]=select.groupby("zone_id").expanded.sum().reindex(core,fill_value=0)
        areas[key+"_records"]=select.groupby("zone_id").size().reindex(core,fill_value=0)
    areas["model_all_attractions"]=members.groupby("zone_id").expanded.sum().reindex(core,fill_value=0)
    for col in ["pa_weighted","permit_count"]:
        areas[col+"_share"]=areas[col]/areas[col].sum()
    results={c:metrics(areas[c],permits) for c in ["pa_weighted","pa_records","arrivals_only_weighted","return_home_legs_weighted","home_other_weighted","nonhome_weighted"]}
    parent=areas.groupby(frozen.loc[core,"parent_zone_id"]).sum()
    results["frozen_L10_parents"]=metrics(parent.pa_weighted,parent.permit_count)
    looz=[metrics(areas.pa_weighted.drop(z),permits.drop(z)) for z in core]
    h=eating.pivot_table(index="household",columns="zone_id",values="expanded",aggfunc="sum",fill_value=0).reindex(columns=core,fill_value=0)
    looh=[metrics(areas.pa_weighted.to_numpy()-row,permits) for row in h.to_numpy()]
    include=lambda zs:{"rank_rho":[min(v["rank_rho"] for v in zs),max(v["rank_rho"] for v in zs)],
                       "total_variation":[min(v["total_variation"] for v in zs),max(v["total_variation"] for v in zs)]}
    result={"rows_raw_mapped":len(rows),"model_purpose_by_zone_checks":len(summary),"raw_to_unbalanced_max_absolute_error":pre_error,
            "activities_to_model_max_absolute_error":error,"full_model_attractions":float(daily.attractions.sum()),
            "core_attractions_by_disjoint_activity":members.groupby("activity").expanded.sum().to_dict(),
            "core_attractions_all":float(areas.model_all_attractions.sum()),"core_dining_pa_rows":len(eating),
            "distinct_dining_households":len(h),"core_dining_direct_arrival_rows":int(eating.forward.sum()),
            "core_dining_return_home_rows":int((~eating.forward).sum()),"core_dining_PA_by_purpose_rows":eating.purpose.value_counts().to_dict(),
            "core_dining_weight":float(eating.expanded.sum()),"core_dining_fraction_of_model_attractions":float(eating.expanded.sum()/areas.model_all_attractions.sum()),
            "core_permits":int(permits.sum()),"sensitivity":results,"range_leave_one_core_cell_out":include(looz),
            "range_leave_one_dining_household_out":include(looh),"source_sha256":{"RHTS":sha(survey),"gazetteer":sha(gaz),"DOHMH":sha(permit_raw),
            "model_trip_generation":sha(bundle/"model/trip_generation.csv"),"workplace_controls":sha(prep/"demand_lodes_workplace.csv.gz"),
            "island_shoreline":sha(prep/"modal_inputs/island.json"),"study_area_definitions":sha(study)}}
    areas.assign(parent_zone_id=frozen.loc[core,"parent_zone_id"]).to_csv(output/"dining_spatial_47_cells.csv")
    chart=[]
    for work, category, published in [(1,1,63),(1,3,7),(2,1,88),(2,3,2)]:
        denominator=sum(v for (w,_),v in chart_weights.items() if w==work)
        numerator=chart_weights[work,category]
        value=100*numerator/denominator
        assert round(value)==published
        chart.append(dict(worktrip=work,adj_county=category,regional_raw_linked_records=regional[work],
                          regional_expanded_total=denominator,expanded_category=numerator,
                          computed_percent=value,published_display_percent=published))
    pd.DataFrame(chart).to_csv(output/"published_regional_control.csv",index=False)
    summary.to_csv(output/"attraction_components_360_cells_purposes.csv",index=False)
    (output/"attraction_report.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("bundle","survey","study","output"): p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    run(a.bundle,a.survey,a.study,a.output)
