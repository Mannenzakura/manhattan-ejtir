"""Match independent Queens-Midtown eastbound toll counts and travel-time regimes."""
import argparse
import calendar
import hashlib
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, date
from pathlib import Path
from statistics import mean, median
from capacity_transfer import csv_rows, data, put_csv, put_json

TOLLS="mta_qmt_eastbound_hourly_oct24"
RAW="nycdot_qmt_travel_oct24"
PROBE="nycdot_qmt_hourly_duration_oct24"
SLOW_S=300
MIN_SLOTS=9

def split(line):
    return [tuple(map(float,t.split())) for t in line.removeprefix("LINESTRING (").removesuffix(")").split(",")]

def cut_latitudes(points,lon):
    return [y1+(y2-y1)*(lon-x1)/(x2-x1) for (x1,y1),(x2,y2) in zip(points,points[1:]) if x1<=lon<x2]

def assess(hours,threshold,shift):
    ledger=[]
    for rec in hours:
        times=rec["slot_medians"]
        observed=rec["duration_counts"].get(threshold,0)
        missing=12-len(times)
        category=("insufficient" if len(times)<MIN_SLOTS else
                  "slow" if observed>=6 else "other" if observed+missing<6 else "ambiguous")
        n=rec["toll_counts"][shift]
        ledger.append(dict(day=rec["day"],hour=rec["hour"],period="train" if rec["day"]<="2024-10-15" else "test",
                           valid_slots=len(times),slow_slots=observed,regime=category,
                           total_crossings=n["all"],car_class_crossings=n["car"]))
    valid=[r for r in ledger if r["regime"] in {"slow","other"}]
    train=[r for r in valid if r["period"]=="train"]
    test=[r for r in valid if r["period"]=="test"]
    bounds={}
    for group in ("all","slow","other"):
        sample=[r["total_crossings"] for r in train if group=="all" or r["regime"]==group]
        if sample:bounds[group]=(min(sample),max(sample))
    scores={}
    for mode in ("conditional","unconditional"):
        chosen=[(r,bounds.get(r["regime"] if mode=="conditional" else "all")) for r in test]
        scored=[(r,b) for r,b in chosen if b]
        if scored:
            scores[mode]=dict(tested=len(scored),in_range=sum(lb<=r["total_crossings"]<=ub for r,(lb,ub) in scored),
                              mean_band_width_veh_h=mean(ub-lb for r,(lb,ub) in scored),
                              mean_band_center_mae_veh_h=mean(abs(r["total_crossings"]-(lb+ub)/2) for r,(lb,ub) in scored))
    for r in ledger:
        b=bounds.get(r["regime"]) if r["period"]=="test" else None
        r["test_low"]=b[0] if b else ""
        r["test_high"]=b[1] if b else ""
    return dict(available=len(valid),train=len(train),test=len(test),classes=dict(Counter(r["regime"] for r in ledger)),
                train_counts=dict(Counter(r["regime"] for r in train)),test_counts=dict(Counter(r["regime"] for r in test)),
                bounds_veh_h=bounds,scores=scores),ledger

def run(bundle):
    manifest={x["source"]:x for x in data(bundle/"connection_manifest.json")["layers"]}
    def source(key):
        rec=manifest[key]
        path=bundle/rec["carried_as"]
        if hashlib.sha256(path.read_bytes()).hexdigest()!=rec["checksum"]:raise ValueError("Input SHA-256 mismatch "+key)
        return csv_rows(path)
    speeds=source(RAW)
    published=source(PROBE)
    if {r["link_id"] for r in speeds}!={"4456511"} or {r["owner"] for r in speeds}!={"NYC_DOT_LIC"}:
        raise ValueError("Unexpected sensor or sensor owner")
    shapes={r["link_points"] for r in speeds}
    if len(shapes)!=1:raise ValueError("Time-varying sensor geometry requires remapping")
    corridor=[tuple(reversed([float(s) for s in p.split(",")])) for p in next(iter(shapes)).split()]
    middle=(corridor[0][0]+corridor[-1][0])/2
    if not (corridor[0][0]<middle<corridor[-1][0]):raise ValueError("Wrong corridor direction")
    def table(name):
        path=bundle/"model"/(name+".csv")
        return csv_rows(path if path.exists() else path.with_suffix(".csv.gz"))
    roads=[l for l in table("link") if l["street"]=="QUEENS MIDTOWN TUNNEL" and l["is_connector"]=="0" and l["facility_type"]=="tunnel"]
    flows={l["link_id"]:l for l in table("link_flow") if l["period"]=="AM"}
    screens=[]
    for decile in range(1,10):
        lon=corridor[0][0]+(corridor[-1][0]-corridor[0][0])*decile/10
        targets=cut_latitudes(corridor,lon)
        if len(targets)!=1:raise ValueError("Corridor has a nonunique eastbound cross-section")
        hits=[]
        for r in roads:
            ys=cut_latitudes(split(r["geometry"]),lon)
            for y in ys:
                hits.append((r,y))
        if len(hits)!=1:raise ValueError("No unique eastbound tunnel crossing")
        l,y=hits[0];sep=abs(y-targets[0])*111200
        screens.append(dict(longitude_decile=decile,longitude=lon,within_60m=sep<=60,observed_geometry_lat=targets[0],gmns_lat=y,
                            north_south_offset_m=sep,model_link=l["link_id"],eastbound_lanes=l["lanes"],
                            modeled_household_auto_vph=float(flows[l["link_id"]]["flow_vph"])))
    accepted=[s for s in screens if s["within_60m"]]
    if len(accepted)<2 or max(x["modeled_household_auto_vph"] for x in accepted)-min(x["modeled_household_auto_vph"] for x in accepted)>1e-6:
        raise ValueError("Toll-site comparison requires multiple consistent interior screenlines")
    # Use the last eligible interior decile, closest to the Queens toll plaza.
    selected_cut=accepted[-1]
    toll=source(TOLLS);counts=defaultdict(dict)
    for r in toll:
        if r["direction"]!="Eastbound to Queens":continue
        key=(r["date"][:10],int(r["hour"]));cls=r["vehicle_class_category"]
        if cls in counts[key]:raise ValueError("Duplicate toll hour/class")
        qty=int(r["crossings"])
        if qty<0:raise ValueError("Negative crossing count")
        counts[key][cls]=qty
    slots=defaultdict(lambda:defaultdict(list));seen=set()
    for r in speeds:
        t=datetime.fromisoformat(r["data_as_of"])
        if r["status"]!="0" or float(r["speed"])<=0 or float(r["travel_time"])<=0:continue
        if t in seen:raise ValueError("Duplicate valid probe timestamp")
        seen.add(t)
        slots[t.date().isoformat(),t.hour][t.minute//5].append(float(r["travel_time"]))
    aggregates={}
    if any(len(z)!=1 for hour in slots.values() for z in hour.values()):
        raise ValueError("Multiple valid readings in one five-minute slot; direct reading counts do not represent slots")
    timestamps=defaultdict(list)
    for t in seen: timestamps[t.date().isoformat(),t.hour].append(t)
    for r in published:
        if r["transcom_id"]!="4456511" or r["owner"]!="NYC_DOT_LIC" or r["link_name"]!="QMT E Manhattan Side - Toll Plaza":
            raise ValueError("Unrecognized public corridor identity")
        key=(r["date_trunc_ymd_data_as_of"][:10],int(r["date_extract_hh_data_as_of"]))
        if key in aggregates:raise ValueError("Repeated publisher hour")
        values=[z[0] for z in slots.get(key,{}).values()]
        hits={t:int(r[f"readings_at_least_{t}s"]) for t in [240,300,360]}
        if (len(values)!=int(r["valid_readings"]) or not values or
            abs(mean(values)-float(r["mean_travel_seconds"]))>1e-7 or
            any(hits[t]!=sum(v>=t for v in values) for t in hits) or
            datetime.fromisoformat(r["first_reading"])!=min(timestamps[key]) or
            datetime.fromisoformat(r["last_reading"])!=max(timestamps[key])):
            raise ValueError("Local reaggregation differs from the independent publisher hourly query")
        aggregates[key]=hits
    if set(aggregates)!=set(slots):raise ValueError("Publisher and local eligible-hour universe differ")
    hours=[]
    for n in range(1,32):
        d=date(2024,10,n)
        if d.weekday()>4:continue
        day=d.isoformat()
        for hour in [7,8,9]:
            scenarios={}
            for shift in (-1,0,1):
                cats=counts.get((day,hour+shift),{})
                if not cats or "Car" not in cats:raise ValueError("Missing toll hour or car class")
                scenarios[shift]=dict(all=sum(cats.values()),car=cats["Car"])
            hours.append(dict(day=day,hour=hour,toll_counts=scenarios,
                              duration_counts=aggregates.get((day,hour),{}),
                              slot_medians=[median(x) for x in slots[day,hour].values()]))
    if len(hours)!=69:raise ValueError("Incomplete October weekdays")
    summary,main=assess(hours,SLOW_S,0)
    by_day=defaultdict(list)
    for r in main:by_day[r["day"]].append(r)
    daily=[dict(day=d,weekday_am_hours=len(z),mean_all_vehicle_veh_h=mean(r["total_crossings"] for r in z),
                mean_toll_car_class_veh_h=mean(r["car_class_crossings"] for r in z)) for d,z in by_day.items()]
    summary.update(facility="Queens Midtown Tunnel, eastbound to Queens",toll_source="MTA Bridges and Tunnels, facility 27",
                   probe_source="NYC DOT, owner NYC_DOT_LIC, corridor 4456511",
                   eligible_weekdays=len(daily),eligible_hours=len(hours),primary_travel_time_cutoff_seconds=SLOW_S,
                   minimum_measured_slots=MIN_SLOTS,
                   total_flow_veh_h=mean(row["total_crossings"] for row in main),
                   car_class_veh_h=mean(row["car_class_crossings"] for row in main),
                   daily_full_am_all_vehicle_range=[min(x["mean_all_vehicle_veh_h"] for x in daily),max(x["mean_all_vehicle_veh_h"] for x in daily)],
                   model_household_auto_veh_h=selected_cut["modeled_household_auto_vph"], selected_gmns_link=selected_cut["model_link"], accepted_interior_deciles=len(accepted),
                   geometry=screens,source_corridor_transcom_id=4456511,
                   source_corridor_shape_length_km=sum(math.hypot((a[1]-b[1])*111.195,(a[0]-b[0])*111.195*math.cos(math.radians((a[1]+b[1])/2))) for a,b in zip(corridor,corridor[1:])),
                   publisher_vs_local_hour_rows=len(aggregates),source_valid_unique_slots=len(seen),
                   threshold_sensitivity={str(t):assess(hours,t,0)[0] for t in [240,360]},
                   toll_hour_label_sensitivity={str(t):assess(hours,SLOW_S,t)[0] for t in [-1,1]})
    dest=bundle/"evidence/qmt_volume"
    put_json(dest/"summary.json",summary)
    put_csv(dest/"directional_screenline.csv",screens)
    put_csv(dest/"hourly_counts_and_probe.csv",main)
    put_csv(dest/"daily_counts.csv",daily)
    material=csv_rows(bundle/"evidence_matrix.csv")
    selected=[r for r in material if r["quantity"]=="link_volume"]
    if len(selected)!=1:raise ValueError("Missing link_volume row")
    selected[0].update(primary_source=TOLLS,primary_family="traffic_count",secondary_source=PROBE,secondary_family="probe_speed",
                       observation_method="MTA reconciled hourly toll counts; independent NYC DOT corridor probe travel-time duration classes tested as conditions on empirical all-vehicle volume ranges, same eastbound Queens Midtown tunnel.",
                       evidence_role="validation",held_out="True",confidence="medium",corroboration="not_tested",
                       note="One eastbound screenline. October 1-15 provides historical count ranges, October 16-31 checks them by probe regime. See evidence/qmt_volume for all thresholds, unconditioned-range test and alternate toll-hour labeling. Household private auto is narrower than all toll classes; no point estimate or formal V. City DOT ATR retains a separate 20-link scope audit.")
    put_csv(bundle/"evidence_matrix.csv",material)
    print(summary["scores"],summary["geometry"],summary["total_flow_veh_h"],summary["car_class_veh_h"])
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--bundle",type=Path,required=True)
    run(p.parse_args().bundle.resolve())

