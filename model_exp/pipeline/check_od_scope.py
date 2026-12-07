"""Replay a narrowly matched home–work county distribution from the unmodified submitted model and NYC DOT diary."""
import argparse
import csv
import gzip
import lzma
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

NAMES={"36005":"Bronx","36047":"Brooklyn","36061":"Manhattan","36081":"Queens","36085":"Staten Island"}
CMS_ID="cms_cms2024_trips"

def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def rows(path):
    opener=gzip.open if path.suffix==".gz" else open
    with opener(path,"rt",encoding="utf-8-sig",newline="") as f: yield from csv.DictReader(f)

def dump_csv(path,values):
    with path.open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(values[0]),lineterminator="\n");writer.writeheader();writer.writerows(values)

def source_files(city):
    required={CMS_ID,"cms_cms2024_days","cms_household_2024_residence","lodes_od_main"}
    layers=json.loads((city/"connection_manifest.json").read_bytes())["layers"]
    selected={r["source"]:r for r in layers if r["source"] in required}
    if set(selected)!=required: raise ValueError("Missing observation source registration")
    files={}
    for k,v in selected.items():
        if "carried_as" in v:
            path=city/v["carried_as"];expected=v["checksum"]
        elif k=="lodes_od_main":
            folder=city/"pipeline/params/ny_work_od";rec=json.loads((folder/"subset.json").read_bytes())
            if rec["source_sha256"]!=v["checksum"]:raise ValueError("Incorrect in-state lineage")
            path=folder/rec["derived_file"];expected=rec["derived_sha256"]
        else:raise ValueError("Missing observation source "+k)
        if sha(path)!=expected:raise ValueError("Source file mismatch "+k)
        files[k]=path
    return files,selected

def cms(trips,days,households):
    resident={}
    for r in rows(households):
        if r["hh_id"] in resident:raise ValueError("Duplicate CMS residence row")
        resident[r["hh_id"]]=r["home_county"]
    all_weight=Counter(); weekday=Counter(); eligible={}; seen=set(); stages=Counter()
    for r in rows(days):
        day=r["travel_date"][:10]; dow=int(r["travel_dow"]); key=r["day_id"]
        if key in seen or date.fromisoformat(day).isoweekday()!=dow:raise ValueError("Invalid CMS day")
        seen.add(key)
        for tag in ["citywide","zonal"]:
            w=float(r["day_weight_"+tag]);all_weight[tag]+=w
            if dow<=5 and day not in {"2024-05-27","2024-06-19"}: weekday[dow,tag]+=w;eligible[key]=(r["person_id"],day,dow)
    groups=defaultdict(list); trips_seen=set()
    for r in rows(trips):
        if r["trip_id"] in trips_seen:raise ValueError("Duplicate source trip leg")
        trips_seen.add(r["trip_id"])
        groups[r["person_id"],r["linked_trip_id"]].append(r)
    mass=Counter(); n=Counter(); people=defaultdict(set); hhs=defaultdict(set); hh_weight=defaultdict(Counter)
    for (person,linked),legs in groups.items():
        legs.sort(key=lambda r:int(r["leg_num"]));first,last=legs[0],legs[-1];m=len(legs)
        if not linked or [int(r["leg_num"]) for r in legs]!=list(range(1,m+1)) or any(int(r["n_legs"])!=m for r in legs):
            stages["incomplete_chain"]+=1;continue
        if any(r["day_is_complete"]!="1" or r["hh_id"]!=first["hh_id"] or r["day_id"]!=first["day_id"] for r in legs):
            stages["incomplete_or_mixed_survey_day"]+=1;continue
        key=first["day_id"]
        if key not in eligible: continue
        respondent,day,dow=eligible[key]
        if respondent!=person:raise ValueError("Day and trip person IDs differ")
        if first["depart_date"][:10]!=day:continue
        classes=(first["o_purpose_category"],last["d_purpose_category"])
        if classes==("1","2"): home,work=first["o_county"],last["d_county"]
        elif classes==("2","1"): home,work=last["d_county"],first["o_county"]
        else:continue
        if home not in NAMES or work!="36061": continue
        if any(float(first["trip_weight_"+tag])<=0 for tag in ["citywide","zonal"]):continue
        if first["hh_id"] not in resident:raise ValueError("Missing CMS residence row")
        if resident[first["hh_id"]]!=home:
            stages["excluded_reported_home_differs_from_household_county"]+=1;continue
        stages["included_complete_journeys"]+=1
        if m>1:stages["included_multileg"]+=1
        if len({r["trip_weight_zonal"] for r in legs})>1:stages["included_differing_zonal_leg_weights"]+=1
        n[home]+=1;people[home].add(person);hhs[home].add(first["hh_id"])
        for tag in ["zonal","citywide"]:
            def expansion(r):return float(r["trip_weight_"+tag])*all_weight[tag]/(5*weekday[dow,tag])
            w=expansion(first);mass[home,tag]+=w
            if tag=="zonal":
                mass[home,"last_leg"]+=expansion(last);hh_weight[home][first["hh_id"]]+=w
                if m==1:mass[home,"single_leg"]+=w
    return mass,n,people,hhs,hh_weight,stages

def check(city,params,out):
    src,manifest=source_files(city)
    frozen=json.loads((params/"od_scope_cohort_receipt.json").read_bytes())
    for label,value in frozen["frozen_inputs"].items():
        if sha(city/"pipeline/params"/label)!=value: raise ValueError("Stale model cohort controls: "+label)
    zones={r["zone_id"]:r["active_flag"] for r in rows(city/"model/zone_definition.csv")}
    model_all=Counter()
    for r in rows(city/"model/od_daily_by_purpose.csv"):
        k=r["destination_zone_id"]
        if r["purpose"]=="home_work": model_all[k]+=float(r["trips"])
    off_island=Counter()
    for r in rows(city/"pipeline/params/demand_diary_cells.csv.gz"):
        if r["purpose"]=="home_work" and r["home_market"]=="-":
            off_island[r["attraction_zone"]]+=float(r["weighted_persons"])
    known={r["work_zone"]:float(r["recovered_all_markets_pa"]) for r in rows(params/"od_scope_mass.csv")}
    if set(model_all)!=set(known)|set(off_island) or any(not math.isclose(model_all[k],known.get(k,0)+off_island[k],rel_tol=1e-10,abs_tol=2e-6) for k in model_all):
        raise ValueError("Frozen home/work PA workplace totals differ from island and gateway decomposition")
    model={k:model_all[k]-off_island[k] for k in known}
    modeled={(r["home_county"],r["age_group"]):float(r["model_pa_trips"]) for r in rows(params/"od_scope_cohorts.csv")}
    mass,n,people,hh,hhw,stages=cms(src[CMS_ID],src["cms_cms2024_days"],src["cms_household_2024_residence"])
    jobs=Counter()
    with (lzma.open if src["lodes_od_main"].suffix==".xz" else gzip.open)(src["lodes_od_main"],"rt",encoding="utf8") as f:
        header=next(f).rstrip().split(",");order=[header.index(k) for k in ("w_geocode","h_geocode","S000")]
        for line in f:
            data=line.rstrip().split(",");w,h,num=(data[k] for k in order)
            if w[:5]=="36061" and h[:5] in NAMES:jobs[h[:5]]+=int(num)
    tot={tag:sum(mass[c,tag] for c in NAMES) for tag in ["citywide","zonal","single_leg","last_leg"]}
    amt={g:sum(modeled[c,g] for c in NAMES) for g in ["adult19","ambiguous","under16"]}
    result=[];tv=0
    for c,name in NAMES.items():
        adult=modeled[c,"adult19"];amb=modeled[c,"ambiguous"];kids=modeled[c,"under16"]
        known_share=adult/amt["adult19"];obs=mass[c,"zonal"]/tot["zonal"]
        tv+=abs(known_share-obs)/2
        result.append(dict(home_county=c,borough=name,cms_journeys=n[c],cms_persons=len(people[c]),cms_households=len(hh[c]),
            cms_household_kish_ess=sum(hhw[c].values())**2/sum(v*v for v in hhw[c].values()) if hhw[c] else 0,
            cms_estimated_weekday_trips_zonal=mass[c,"zonal"],cms_share_zonal=obs,cms_share_citywide=mass[c,"citywide"]/tot["citywide"],
            cms_share_last_leg_zonal=mass[c,"last_leg"]/tot["last_leg"],cms_share_single_leg_zonal=mass[c,"single_leg"]/tot["single_leg"],
            model_known_19plus_trips=adult,model_known_19plus_share=known_share,model_minus_cms_pp=100*(known_share-obs),
            model_possible_18plus_share_min=adult/(amt["adult19"]+amt["ambiguous"]-amb),
            model_possible_18plus_share_max=(adult+amb)/(amt["adult19"]+amb),model_all_ages_share=(adult+amb+kids)/sum(amt.values()),
            lodes_primary_jobs=jobs[c],lodes_primary_job_share=jobs[c]/sum(jobs.values())))
    out.mkdir(parents=True,exist_ok=True);dump_csv(out/"od_scope_counties.csv",result)
    summary={"counties":len(NAMES),"cms_complete_journeys":sum(n.values()),"cms_people":len(set.union(*people.values())),"cms_households":len(set.union(*hh.values())),
        "cms_trip_weight_allocation":"One expansion weight per reconstructed linked journey; zonal and citywide sensitivities shown. Balance non-holiday weekdays with corresponding day-table weights. Last-leg and single-leg sensitivities shown.",
        "diagnostic_cms_stages":dict(stages),"model_known_19plus_pa":amt["adult19"],"model_ambiguous_age_pa":amt["ambiguous"],
        "model_reconciled_workplace_cells":len(model),"model_reconciled_pa_all_regional_homes":sum(model.values()),"max_abs_reconciliation_error_trips":max(abs(known[k]-model[k]) for k in model),
        "all_model_positive_hbw_workplace_cells_checked":len(model_all),"nonexternal_cells_used_for_outside_workplaces":sum(zones[k]!="external" for k in off_island),"outside_workplace_pa_in_nonexternal_gateway_cells":sum(v for k,v in off_island.items() if zones[k]!="external"),
        "diagnostic_tv_borough_origin_shares":tv,"modeled_weighted_rhts_workplace_groups_matched":frozen["matching_market_workplace_pairs"],
        "lodes_2024_nyc_to_nyc_county_primary_jobs":sum(jobs.values()),"source_checksums":{k:v["checksum"] for k,v in manifest.items()},
        "scope":"Five borough home counties, weekday home/work person trips, all modes, both directions in PA orientation. Model workplace on island, CMS work endpoint in New York County. Model 19+ compared to CMS 18+, with age and linked-trip sensitivities. No full-purpose model OD agreement metric, independent OD coverage score or estimated all-OD accuracy."}
    (out/"od_scope_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf8",newline="\n")
    return summary

def annotate(city,stats):
    path=city/"evidence_matrix.csv";info=list(rows(path))
    dest=[r for r in info if r["quantity"]=="od_matrix"]
    if len(dest)!=1 or dest[0]["primary_source"]!="lodes_od_main":raise ValueError("Unexpected origin OD evidence")
    dest[0].update(secondary_source=CMS_ID,secondary_family="travel_survey",held_out="False",evidence_role="construction",corroboration="not_tested",
        observation_method="LODES workplace calibration on NYMTC RHTS linked trips. Independent NYC DOT 2024 diary: five NYC home counties conditional on Manhattan workplace, both home-work directions.",
        note=f"RHTS supplies all-purpose PA construction. Reconciled {stats['model_reconciled_workplace_cells']} island work cells; {stats['cms_complete_journeys']} complete CMS journeys across five home counties. Origin-share TV {stats['diagnostic_tv_borough_origin_shares']:.3f} conditional on the commuter subset. County/shoreline and 18+/known 19+ definitions differ; no all-purpose OD agreement score.")
    dump_csv(path,info)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--bundle",type=Path,required=True);p.add_argument("--params",type=Path);p.add_argument("--out",type=Path);p.add_argument("--annotate",action="store_true")
    a=p.parse_args();s=check(a.bundle,a.params or a.bundle/"pipeline/params",a.out or a.bundle/"evidence")
    if a.annotate:annotate(a.bundle,s)
    print(json.dumps(s,sort_keys=True))
