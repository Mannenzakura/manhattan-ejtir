"""Directional out-of-time and across-tunnel transfer of four fixed period shares; offline standard library."""
import argparse
import calendar
import csv
from collections import defaultdict, Counter
from datetime import date
import hashlib
import json
from math import isclose
from pathlib import Path
from statistics import mean, median

PERIODS = ("AM", "MD", "PM", "NT")
DIRECTIONS = {("27","Westbound to Manhattan"):"inbound", ("27","Eastbound to Queens"):"outbound",
              ("28","Northbound to Manhattan"):"inbound", ("28","Southbound to Brooklyn"):"outbound"}
FACILITIES = ("27","28")
EXCLUDE = {10:{14},11:{5,11,28,29}}
MODELS = ("frozen_OD","half_history","other_tunnel_history")
ROOT = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def save(path,rows):
    with path.open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def period(hour):
    if 7<=hour<10: return "AM"
    if 10<=hour<16: return "MD"
    if 16<=hour<19: return "PM"
    return "NT"


def collect(path,month,expected,coverage):
    if sha(path)!=expected: raise ValueError("Unexpected source bytes: "+str(path))
    hours=defaultdict(dict)
    for r in load(path):
        day = date.fromisoformat(r["date"][:10])
        f=r["facility_id"]
        dr=DIRECTIONS[f,r["direction"]]
        h,n=int(r["hour"]),int(r["vehicles"])
        if (day.year,day.month)!=(2024,month) or r["vehicle_class_description"]!="2-axle passenger car":
            raise ValueError("Unexpected source type or month")
        group=hours[day,f,dr]
        if h in group or h not in range(24) or n<0:raise ValueError("Invalid hour/count")
        group[h]=n
    complete={}
    for i in range(1,calendar.monthrange(2024,month)[1]+1):
        day=date(2024,month,i)
        for f in FACILITIES:
            for dr in ("inbound","outbound"):
                r=hours[day,f,dr]
                reason=("weekend" if day.weekday()>=5 else "calendar_exclusion" if i in EXCLUDE[month] else
                        "incomplete_hours" if len(r)!=24 else "used")
                coverage.append(dict(date=str(day),facility_id=f,direction=dr,hours=len(r),status=reason))
                if reason!="used": continue
                cnt=Counter()
                for h,n in r.items():cnt[period(h)]+=n
                if sum(cnt.values())<=0: raise ValueError("No crossings on complete direction-day")
                complete[day,f,dr]=cnt
    return complete


def shares(count):
    return {p:count[p]/sum(count.values()) for p in PERIODS}


def run(october,november,model,out):
    out.mkdir(parents=True,exist_ok=True)
    coverage=[]
    train=collect(october,10,"af13420eeab46ba5c0b628fbaa47c13091fbe66c1b5bfbaa1094057fb2dcde05",coverage)
    test=collect(november,11,"c564bb4b3f24704875b7e88e437d955d8878461097ffd25966bf6fc1c37b26e5",coverage)
    fitted=defaultdict(Counter)
    source_days=Counter()
    for (_,f,dr),cnt in train.items():
        fitted[f,dr].update(cnt)
        source_days[f,dr]+=1
    base=defaultdict(dict)
    for r in load(model):
        if int(r["clock_shift_hours"])!=0:continue
        f,dr,p=r["facility_id"],r["direction"],r["period"]
        assert int(r["observed_two_axle_cars"])==fitted[f,dr][p]
        assert int(r["complete_weekdays"])==source_days[f,dr]
        if p in base[f,dr]:raise ValueError("Duplicate model period")
        base[f,dr][p]=float(r["model_share"])
    assert len(base)==4 and all(set(z)==set(PERIODS) and isclose(sum(z.values()),1) for z in base.values())

    day_rows,detail=[],[]
    for (day,f,dr),cnt in sorted(test.items()):
        source="27" if f=="28" else "28"
        hist=shares(fitted[source,dr])
        obs=shares(cnt)
        candidate=[base[f,dr],{p:(hist[p]+base[f,dr][p])/2 for p in PERIODS},hist]
        for name,pred in zip(MODELS,candidate):
            err=[100*abs(pred[p]-obs[p]) for p in PERIODS]
            day_rows.append(dict(date=str(day),test_facility=f,direction=dr,source_facility=source,variant=name,
                                 october_source_days=source_days[source,dr],test_crossings=sum(cnt.values()),period_MAE_pp=mean(err)))
            for p in PERIODS:
                detail.append(dict(date=str(day),test_facility=f,direction=dr,variant=name,period=p,
                                   observed_crossings=cnt[p],observed_share=obs[p],predicted_share=pred[p],
                                   signed_share_difference_pp=100*(pred[p]-obs[p])))
    directions=[]
    for f in FACILITIES:
        for dr in ("inbound","outbound"):
            group=[r for r in day_rows if r["test_facility"]==f and r["direction"]==dr]
            for name in MODELS:
                sub=[r for r in group if r["variant"]==name]
                if not sub:raise ValueError("No direction-days available")
                days=len(sub)
                directions.append(dict(test_facility=f,direction=dr,source_facility=sub[0]["source_facility"],
                                       variant=name,october_source_days=sub[0]["october_source_days"],november_test_days=days,
                                       mean_daily_period_MAE_pp=mean(r["period_MAE_pp"] for r in sub),
                                       median_daily_period_MAE_pp=median(r["period_MAE_pp"] for r in sub)))
    balanced={n:mean(r["mean_daily_period_MAE_pp"] for r in directions if r["variant"]==n) for n in MODELS}
    assert len(day_rows)==3*len(test) and len(detail)==12*len(test) and len(directions)==12
    wins={}
    for n in MODELS[1:]:
        win=0
        for ix in range(0,len(day_rows),3):
            group={r["variant"]:r["period_MAE_pp"] for r in day_rows[ix:ix+3]}
            win+=group[n]<group["frozen_OD"]
        wins[n]=win
    report=dict(protocol="Source is the other tunnel's same-direction October pooled counts; no clock shift, all test days separately normalized. MAE is mean of four absolute probability differences in percentage points; equal direction weights after mean over each direction's complete days.",
                october_dates_excluded=sorted(EXCLUDE[10]),november_dates_excluded=sorted(EXCLUDE[11]),
                eligible_october_directions=88,eligible_november_directions=68,
                used_october_directions=len(train),used_november_directions=len(test),test_calendar_dates=len({d for d,_,_ in test}),
                mean_daily_error_balanced_directions_pp=balanced,days_beating_same_day_frozen=wins,
                hash_october=sha(october),hash_november=sha(november),hash_model_input=sha(model))
    for month,expected in [(10,88),(11,68)]:
        assert sum(r["status"] in ("used","incomplete_hours") and int(r["date"][5:7])==month for r in coverage)==expected
    save(out/"calendar_coverage.csv",coverage)
    save(out/"day_errors.csv",day_rows)
    save(out/"day_period_predictions.csv",detail)
    save(out/"direction_errors.csv",directions)
    (out/"summary.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(json.dumps(report,indent=2))
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--october",required=True,type=Path)
    p.add_argument("--november",required=True,type=Path)
    p.add_argument("--model-shares",required=True,type=Path)
    p.add_argument("--output",type=Path,default=ROOT)
    args=p.parse_args()
    run(args.october,args.november,args.model_shares,args.output)
