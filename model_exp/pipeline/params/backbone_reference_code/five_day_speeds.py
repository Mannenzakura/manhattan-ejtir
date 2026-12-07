"""Derive a typical weekday AM speed per directed link from raw NYC DOT tag travel times."""
import argparse
import csv
import hashlib
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean

from capacity_transfer import csv_rows, data, put_csv, put_json
from midtown_speeds import evaluate, map_readers, table

ID = "nycdot_midtown_ezpass_five_wednesdays_2024"
DAYS = ("2024-10-02", "2024-10-09", "2024-10-16", "2024-11-06", "2024-11-13")

def nonoverlapping(day, stamps):
    start = datetime.fromisoformat(day + "T07:00:00")
    end = start + timedelta(hours=3)
    next_end = start + timedelta(minutes=15)
    chosen = []
    for t in sorted(stamps):
        if not start <= t < end:
            raise ValueError(("outside reference AM", t))
        if t >= next_end:
            chosen.append(t)
            next_end = t + timedelta(minutes=15)
    if not chosen or any((b-a).total_seconds()<900 for a,b in zip(chosen,chosen[1:])):raise ValueError(day)
    return chosen

def run(bundle):
    ev = bundle / "evidence"
    dest = ev / "speed_universe"
    layer = next(x for x in data(bundle/"connection_manifest.json")["layers"] if x["source"]==ID)
    raw = bundle / layer["carried_as"]
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=layer["checksum"]:raise ValueError("Raw checksum mismatch")
    expected=int(data(dest/"count.json")[0]["n"])
    rows = csv_rows(raw)
    if not len(rows)==expected<250000:raise ValueError("Truncated or wrong source")
    days = defaultdict(lambda: defaultdict(list))
    stamps = defaultdict(set)
    for row in rows:
        dt=datetime.fromisoformat(row["median_calculation_timestamp"])
        day=dt.date().isoformat()
        if day not in DAYS or dt.weekday()!=2 or row["borough"]!="Manhattan":raise ValueError("Source slice mismatch")
        days[day][row["sid"]].append(row)
        stamps[day].add(dt)
    if sorted(days)!=list(DAYS):raise ValueError("Missing study date")
    flows={r["link_id"]:r for r in table(bundle/"model","link_flow") if r["period"]=="AM"}
    ledger=[]
    audit=[]
    daily_summary=[]
    for day, readers in sorted(days.items()):
        times=nonoverlapping(day,stamps[day])
        maps=map_readers(readers,bundle/"model")
        eligible, reviewed=evaluate(maps,readers,flows,times,15,3)
        for r in reviewed:audit.append({"day":day,**r})
        for r in eligible:ledger.append({"day":day,**r})
        daily_summary.append({"day":day,"raw_rows":sum(map(len,readers.values())),"readers":len(readers),
                              "qualifying_reader_links":len(eligible),"nonoverlapping_epochs":len(times),
                              "selected_local_window_ends":";".join(t.isoformat() for t in times)})
    linksets=defaultdict(set)
    for r in ledger:linksets[r["reader_sid"]].add(r["link_id"])
    excluded=sorted(s for s,links in linksets.items() if len(links)>1)
    entities=defaultdict(list)
    for r in ledger:
        if r["reader_sid"] not in excluded:entities[r["link_id"]].append(r)
    speed_rows=[]
    for link, support in sorted(entities.items(),key=lambda kv:int(kv[0])):
        date_list=[r["day"] for r in support]
        if len(set(date_list))!=len(support):raise ValueError(("duplicate entity/date",link))
        observed=1/mean(1/r["observed_speed_kph"] for r in support)
        speed_rows.append(dict(entity_id=link,observed_value=observed,model_value=float(flows[link]["speed_kph"]),
                           support_days=len(support),dates=";".join(date_list),
                           readers=";".join(sorted({r["reader_sid"] for r in support})),
                           total_retained_15min_windows=sum(r["detector_windows"] for r in support),
                           total_within_window_tag_traversals=sum(r["tag_traversals"] for r in support)))
    if not speed_rows:raise ValueError("No matched links")
    sensitivity=[]
    for n in range(1,len(DAYS)+1):
        sub=[r for r in speed_rows if r["support_days"]>=n]
        if not sub:continue
        o=[r["observed_value"] for r in sub]
        dif=[r["model_value"]-r["observed_value"] for r in sub]
        sensitivity.append(dict(min_days=n,links=len(sub),observed_mean_kph=mean(o),bias_kph=mean(dif),
                                mae_kph=mean(abs(x) for x in dif),normalised_mae=sum(abs(x) for x in dif)/sum(o),
                                model_faster=sum(x>0 for x in dif)))
    chains=data(ev/"fdr_history/frozen_corridors.json")["corridors"]
    fdr=[dict(corridor_id=k,name=v["link_name"],directed_model_links=len(v["directed_path"].split(";")),
              first_fraction=v["first_fraction"],last_fraction=v["last_fraction"]) for k,v in chains.items()]
    if any(r["directed_model_links"]<2 for r in fdr):raise ValueError("Re-examine FDR source for single-link eligibility")
    put_csv(dest/"fdr_link_counts.csv",fdr)
    put_csv(dest/"reader_date_audit.csv",audit)
    put_csv(dest/"eligible_link_days.csv",ledger)
    put_csv(dest/"date_summary.csv",daily_summary)
    put_csv(dest/"link_support.csv",speed_rows)
    put_csv(dest/"support_sensitivity.csv",sensitivity)
    put_csv(ev/"five_wednesday_observed_link_speed.csv",[{"entity_id":r["entity_id"],"observed_value":r["observed_value"]} for r in speed_rows])
    info=dict(source_rows=len(rows),raw_reader_days=len(audit),eligible_link_days=len(ledger),
              qualifying_unique_links=len(speed_rows),stable_link_days=sum(r["support_days"] for r in speed_rows),
              excluded_reader_identity_changes=excluded,covered_hours="07:00 to 10:00, New York local",
              day_coverage=dict(sorted(Counter(r["support_days"] for r in speed_rows).items())),sensitivity=sensitivity)
    put_json(dest/"summary.json",info)
    ag=csv_rows(ev/"evidence_agreement.csv")
    row=next(r for r in ag if r["quantity"]=="congestion_speed")
    row.update(evidence_source=ID,observed_file="evidence/five_wednesday_observed_link_speed.csv",
               observed_basis="NYC DOT E-ZPass block lengths and raw 15-minute median traverse times, five Wednesdays in 2024, 07:00 to 10:00 New York time. Convert equal-day mean time per km to km/h for each unique direction-matched model link.",
               value=sensitivity[0]["normalised_mae"],note="All eligible single-link reader matches retained. Subscriber sampling, local-street coverage and missing reader-days limit generalisation. Untimed household trips and through or commercial vehicles have different population coverage.")
    put_csv(ev/"evidence_agreement.csv",ag)
    mat=csv_rows(bundle/"evidence_matrix.csv")
    r=next(m for m in mat if m["quantity"]=="congestion_speed")
    r.update(primary_source=ID,observation_method="NYC DOT E-ZPass reader pairs, raw segment lengths and nonoverlapping AM median traversal times on five 2024 Wednesdays, one observed speed per directed GMNS link.",
             note=f"{len(speed_rows)} physical links; {info['stable_link_days']} eligible link-days. All eligible links are included. FDR observations span multiple network links; see separate corridor diagnostics.")
    put_csv(bundle/"evidence_matrix.csv",mat)
    print(info,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--bundle",type=Path,required=True)
    run(p.parse_args().bundle.resolve())
