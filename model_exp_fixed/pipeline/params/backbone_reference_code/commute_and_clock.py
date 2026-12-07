"""Offline, scope-limited comparisons of neutral model output with published independent inputs."""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from math import isclose
from pathlib import Path
from statistics import mean, median

PERIODS = ("AM", "MD", "PM", "NT")
DIRECTIONS = {"Westbound to Manhattan":"inbound","Eastbound to Queens":"outbound",
              "Northbound to Manhattan":"inbound","Southbound to Brooklyn":"outbound"}
TUNNELS = {"27":"Queens-Midtown Tunnel", "28":"Hugh L. Carey Tunnel"}
def read(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        yield from csv.DictReader(stream)
def save(path, rows):
    if not rows: raise ValueError("Empty comparison: "+str(path))
    with path.open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
def period(h):
    if 7<=h<10: return "AM"
    if 10<=h<16: return "MD"
    if 16<=h<19: return "PM"
    return "NT"
def run(city):
    sources={r["source"]:r for r in json.loads((city/"pipeline/params/evidence_source_recipe.json").read_bytes())}
    def carried(s):
        item=sources[s]; p=city/item["carried_as"]
        if hashlib.sha256(p.read_bytes()).hexdigest()!=item["checksum"]: raise ValueError(s)
        return p
    carried("rhts_published_charts")
    geom={r["zone_id"]:r["active_flag"] for r in read(city/"model/zone_definition.csv")}
    gateways=list(read(city/"review/commute_clock/study_gateways.csv"))
    gateway_zones={r["zone_id"] for r in gateways}
    local={z for z in geom if geom[z]!="external" and z not in gateway_zones}
    core={z for z in local if geom[z]=="core"}
    assert len(core)==47 and not any(geom[z]=="core" for z in gateway_zones)
    cohorts={"core_home_cells":core,"core_plus_nonportal_buffer":local}
    geo="05000US36061"; acs=json.loads(carried("acs2024_resident_commute").read_bytes())
    assert acs["release"]["id"]=="acs2024_1yr" and acs["tables"]["B08301"]["universe"]=="Workers 16 years and over"
    vals=acs["data"][geo]["B08301"]["estimate"]
    get=lambda i: vals["B08301"+str(i).zfill(3)]
    # Coarsen the residual to avoid an unsupported split between motorcycles, taxis and similar modes.
    counts={"public_transit":get(10),"walk_bike":get(18)+get(19),"remaining_modes":sum(get(i) for i in (2,16,17,20))}
    denom=sum(counts.values())
    assert denom==get(1)-get(21)
    made={name:Counter() for name in cohorts}
    lookup={"transit":"public_transit","walk_bike":"walk_bike","auto":"remaining_modes","for_hire":"remaining_modes","other":"remaining_modes"}
    for r in read(city/"model/od_daily_by_purpose_mode.csv"):
        if r["purpose"]!="home_work":continue
        for name,z in cohorts.items():
            if r["origin_zone_id"] in z:made[name][lookup[r["mode"]]]+=float(r["trips"])
    rows=[]; tv={}
    for name,z in cohorts.items():
        total=sum(made[name].values())
        assert total>0
        tv[name]=0.0
        for k,n in counts.items():
            modeled=made[name][k]/total; observed=n/denom
            tv[name]+=abs(modeled-observed)/2
            rows.append(dict(model_home_scope=name,n_cells=len(z),group=k,model_home_work_person_trip_ends=made[name][k],
                             acs_workers=n,acs_travelling_workers=denom,model_share=modeled,acs_share=observed,difference_pp=100*(modeled-observed)))
    save(city/"evidence/commute_mode_acs.csv",rows)
    matching={}
    for i,name in TUNNELS.items():
        gs=[r["zone_id"] for r in gateways if r["crossing"]==name]
        assert len(gs)==1 and geom[gs[0]]=="external" and sum(g["zone_id"]==gs[0] for g in gateways)==1
        matching[gs[0]]=i
    modeled=defaultdict(Counter); mix=defaultdict(Counter)
    for r in read(city/"model/od_period.csv"):
        per=r["period"];q=float(r["trips"])
        mix["home_work" if r["purpose"]=="home_work" else "all_other_purposes"][per]+=q
        if r["mode"]!="auto":continue
        a,b=r["origin_zone_id"],r["destination_zone_id"]
        if a in matching and b in local:modeled[matching[a],"inbound"][per]+=q
        if b in matching and a in local:modeled[matching[b],"outbound"][per]+=q
    report=[dict(scope=k,model_midday_share=sumv["MD"]/sum(sumv.values()),regional_rhts_published_midday_share=target,
                 publisher_definition=fig,interval_local="10:00-16:00") for k,target,fig in [
                     ("home_work",0.31,"work trips, RHTS Fig 1-8"),
                     ("all_other_purposes",0.42,"non-work trips, RHTS Fig 1-9")] for sumv in [mix[k]]]
    save(city/"evidence/period_regional_context.csv",report)
    hist=defaultdict(dict)
    for r in read(carried("mta_oct24_tunnel_hours")):
        d=date.fromisoformat(r["date"][:10]);fac=r["facility_id"];dr=DIRECTIONS[r["direction"]]
        assert d.year==2024 and d.month==10 and fac in TUNNELS and r["vehicle_class_description"]=="2-axle passenger car"
        h=int(r["hour"]); n=int(r["vehicles"])
        if h in hist[d,fac,dr] or not (0<=h<24 and n>=0):raise ValueError("Invalid/duplicated MTA observation")
        hist[d,fac,dr][h]=n
    summary=[]; coverage=[]; errors=defaultdict(list)
    for fac in TUNNELS:
        for dr in ("inbound","outbound"):
            modeled_total=sum(modeled[fac,dr].values())
            assert modeled_total>0
            obs=defaultdict(Counter); days=0
            for i in range(1,32):
                d=date(2024,10,i)
                if d.weekday()>=5 or d.day==14:continue
                hours=hist[d,fac,dr]; complete=set(hours)==set(range(24))
                coverage.append(dict(facility_id=fac,direction=dr,date_local=str(d),hours_present=len(hours),used=int(complete)))
                if not complete: continue
                days+=1
                for h,n in hours.items():
                    # +1 means an observed passage 08:00 is compared with departures at 07:00.
                    for lag in (-1,0,1):obs[lag][period((h-lag)%24)]+=n
            assert days>0
            for lag,c in sorted(obs.items()):
                volume=sum(c.values())
                for per in PERIODS:
                    a=modeled[fac,dr][per]/modeled_total; b=c[per]/volume
                    errors[lag].append(abs(a-b)*100)
                    summary.append(dict(facility_id=fac,facility=TUNNELS[fac],direction=dr,complete_weekdays=days,
                                   eligible_weekdays=22,clock_shift_hours=lag,period=per,model_auto_person_trips=modeled[fac,dr][per],
                                   observed_two_axle_cars=c[per],model_share=a,observed_share=b,difference_pp=100*(a-b)))
    assert len(coverage)==4*22 and len(summary)==48
    save(city/"evidence/tunnel_period_shares.csv",summary)
    save(city/"evidence/tunnel_day_coverage.csv",coverage)
    result=dict(commute_tv=tv,acs_workers=int(denom),gateway_period_mean_absolute_difference_pp={str(k):mean(v) for k,v in sorted(errors.items())},
                complete_direction_days=sum(r["used"] for r in coverage),eligible_direction_days=len(coverage),n_raw_tunnel_hours=sum(map(len,hist.values())))
    (city/"evidence/commute_clock_summary.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf8")
    matrix=list(read(city/"evidence_matrix.csv"))
    for row in matrix:
        q=row["quantity"]
        if q not in ("mode_share","tod_factors"):continue
        row.update(primary_source="rhts_published_charts",primary_family="travel_survey",held_out="False",evidence_role="construction",corroboration="not_tested")
        if q=="mode_share":
            row.update(secondary_source="acs2024_resident_commute",secondary_family="census",observation_method="RHTS weekday diary and published modal controls; ACS usual commuting mode by county of residence",
                       note=f"Diary constructs all-purpose demand. Its public Figs 1-4/1-6 reproduce regional modal marginals. In 47 core home cells, home-work trip-end shares versus {int(denom):,} ACS commuters give three-group TV {tv['core_home_cells']:.3f}. Geography, trip/worker units and survey vintages differ; ACS was previously examined. No all-purpose agreement claim.")
        else:
            row.update(secondary_source="mta_oct24_tunnel_hours",secondary_family="traffic_count",observation_method="RHTS diary departure periods, published midday controls and four-period crossing shares in October 2024 MTA passenger-car toll counts",
                       note=f"RHTS Figs 1-8/1-9 give 31%/42% regional midday work/non-work shares. Two external tunnel portals, {result['complete_direction_days']}/88 complete direction-weekdays; mean absolute four-period share gap {mean(errors[0]):.2f} pp. Counts are car passages; model auto person departures and assigned gateways have different scope. No citywide period agreement claim.")
    save(city/"evidence_matrix.csv",matrix)
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--bundle",type=Path,required=True)
    print(json.dumps(run(p.parse_args().bundle),sort_keys=True))
