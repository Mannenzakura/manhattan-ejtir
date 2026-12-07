"""Verify source overlaps, transportation units, equal-day aggregation, and the frozen one-date comparison."""
import argparse,csv,hashlib,json,math
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean

def read(p):
    with p.open(newline="",encoding="utf-8-sig") as f:return list(csv.DictReader(f))
def load(p):return json.loads(p.read_bytes())
def identical(a,b):
    if Counter(tuple(r.items()) for r in a)!=Counter(tuple(r.items()) for r in b):raise ValueError("Source filter mismatch")

def run(city):
    ev=city/"evidence";detail=ev/"speed_universe";arch=city/"review/street_delay"
    manifest=load(city/"connection_manifest.json")["layers"]
    raw=lambda k:city/next(i["carried_as"] for i in manifest if i["source"]==k)
    combined=read(raw("nycdot_midtown_ezpass_five_wednesdays_2024"))
    days=defaultdict(list)
    for r in combined:days[r["median_calculation_timestamp"][:10]].append(r)
    old=read(raw("nycdot_midtown_ezpass_20241009"))
    identical(old,days["2024-10-09"])
    size={"2024-10-09":len(old)}
    for role,streets in [("train",("23rd","34th","42nd")),("test",("49th","57th"))]:
        for p in (arch/"raw"/role).glob("*.csv"):
            prev=read(p)
            selection=[r for r in days[p.stem] if any(r["link_name"].startswith(k+" ") for k in streets)]
            identical(prev,selection);size[p.stem]=len(prev)
    if len(size)!=5:raise ValueError("Missing an original independently downloaded source slice")
    support=read(detail/"eligible_link_days.csv")
    choose={r["day"]:{datetime.fromisoformat(t) for t in r["selected_local_window_ends"].split(";")} for r in read(detail/"date_summary.csv")}
    history=defaultdict(list)
    for r in combined:
        dt=datetime.fromisoformat(r["median_calculation_timestamp"])
        d=dt.date().isoformat()
        if dt not in choose[d] or int(r["n_samples"])<3 or int(r["aggregation_period_sec"])!=900:continue
        sec=float(r["median_tt_sec"]);fps=float(r["median_speed_fps"]);feet=float(r["link_length_ft"])
        if sec<=0 or not 0<fps*1.09728<=160 or abs(fps-feet/sec)>0.011:continue
        history[d,r["sid"]].append((feet,sec))
    groups=defaultdict(list);oct9={}
    for r in support:
        h=history[r["day"],r["reader_sid"]]
        if len(h)!=int(r["detector_windows"]) or len({a for a,_ in h})!=1:raise ValueError("Window count or distance mismatch")
        meters=h[0][0]*0.3048
        speed=3.6*meters*len(h)/sum(t for _,t in h)
        if abs(speed-float(r["observed_speed_kph"]))>1e-10:raise ValueError("Unit error")
        groups[r["link_id"]].append(speed)
        if r["day"]=="2024-10-09":oct9[r["link_id"]]=speed
    reference={r["entity_id"]:float(r["observed_value"]) for r in read(ev/"midtown_ezpass_observed_link_speed.csv")}
    if set(reference)!=set(oct9) or max(abs(v-oct9[k]) for k,v in reference.items())>1e-10:raise ValueError("Oct 9 has changed")
    pairs=read(ev/"five_wednesday_observed_link_speed.csv")
    if len({r["entity_id"] for r in pairs})!=len(pairs) or len(pairs)!=len(groups):raise ValueError("Duplicate/missing official links")
    for r in pairs:
        x=groups[r["entity_id"]];calc=len(x)/sum(1/v for v in x)
        if abs(calc-float(r["observed_value"]))>1e-10:raise ValueError("Across-day pooling mismatch")
    result={"full_source_rows":len(combined),"previously_acquired_raw_rows_identical_by_date":dict(sorted(size.items())),
            "old_october_9_links_exactly_reproduced":len(oct9),"raw_independent_link_day_speed_recalculations":len(support),
            "independent_unique_link_harmonic_means":len(pairs),"max_allowed_numerical_error_kmh":1e-10}
    (detail/"independent_audit.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8");print(result)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--bundle",type=Path,required=True);run(a.parse_args().bundle.resolve())
