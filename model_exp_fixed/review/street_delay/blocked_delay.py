"""Evaluate new reader dates, leaving whole streets out of calibration; offline after fetching."""
import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median

HERE=Path(__file__).resolve().parent
DEFAULT_CITY=HERE.parents[1]/"iteration2/candidate/manhattan"
from fetch import SETS


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path,value):
    path.write_text(json.dumps(value,indent=2,allow_nan=False)+"\n",encoding="utf8")


def write_rows(path,rows):
    with path.open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)


def bins(records,day):
    low=datetime.fromisoformat(day+"T07:00:00");nxt=low+timedelta(minutes=15);out=[]
    for t in sorted({datetime.fromisoformat(r["median_calculation_timestamp"]) for r in records}):
        if not low<=t<low+timedelta(hours=3):raise ValueError("Outside target period")
        if t>=nxt:out.append(t);nxt=t+timedelta(minutes=15)
    if not out:raise ValueError("No complete windows")
    return out


def collect(role,city):
    sys.path.insert(0,str(city/"pipeline"))
    from midtown_speeds import table,map_readers,evaluate
    model=city/"model"
    flow={r["link_id"]:r for r in table(model,"link_flow") if r["period"]=="AM"}
    lengths={r["link_id"]:float(r["length_km"])*1000 for r in table(model,"link") if r["is_connector"]=="0"}
    # Geometry only. Never read historical observation/aggregate travel times in the October 9 file.
    pinned=next((city/"evidence/sources").glob("*_midtown_ezpass_20241009_am.csv"))
    with pinned.open(encoding="utf-8-sig",newline="") as f:
        baseline=set((r["sid"],r["link_name"],r["polyline"],r["link_length_ft"]) for r in csv.DictReader(f))
    rows=[];audit=[];counts={}
    for day in SETS[role][0]:
        p=HERE/"raw"/role/(day+".csv")
        metadata=json.loads(p.with_suffix(".csv.json").read_bytes())
        assert sha(p)==metadata["sha256"]
        with p.open(encoding="utf-8-sig",newline="") as f:raw=list(csv.DictReader(f))
        cp=p.with_suffix(".count"); assert sha(cp)==json.loads(cp.with_suffix(".count.json").read_bytes())["sha256"]
        assert len(raw)==int(json.loads(cp.read_bytes())[0]["n"])
        pairs={(r["sid"],r["median_calculation_timestamp"]) for r in raw}
        assert len(raw)==len(pairs)
        readers=defaultdict(list)
        for r in raw:
            if not (r["borough"]=="Manhattan" and (r["sid"],r["link_name"],r["polyline"],r["link_length_ft"]) in baseline):
                raise ValueError("Reader identity/geometry changed; release requires review")
            readers[r["sid"]].append(r)
        times=bins(raw,day)
        mapping=map_readers(readers,model)
        retained,all_rows=evaluate(mapping,readers,flow,times,15,3)
        for r in all_rows:
            audit.append(dict(day=day,**r))
        for r in retained:
            street=r["street"].split(" ")[0]
            if street not in SETS[role][1]:raise ValueError(r["street"])
            rows.append(dict(day=day,street=street,sid=r["reader_sid"],link=r["link_id"],windows=r["detector_windows"],
                tags=r["tag_traversals"],observed_s=r["observed_window_median_time_mean_s"],base_s=r["modeled_am_time_s"],
                model_length_m=lengths[r["link_id"]],observed_kph=r["observed_speed_kph"],base_kph=r["modeled_am_speed_kph"]))
        counts[day]=dict(rows=len(raw),reader_ids=len(readers),unique_geometry=sum(r["matches"]==1 for r in all_rows),
                         eligible=len(retained),eligible_slots=len(times),sha256=metadata["sha256"])
    return rows,audit,counts


def fit(rows):
    link_residuals=defaultdict(list)
    for r in rows:
        link_residuals[(r["street"],r["link"])].append(r["observed_s"]-r["base_s"])
    streets=defaultdict(list)
    for (street,_),differences in link_residuals.items():streets[street].append(median(differences))
    if len(streets)!=len(SETS["train"][1]):raise ValueError("A fitting street has no usable observations")
    values={s:median(v) for s,v in sorted(streets.items())}
    return max(0,median(values.values())),values


def summary(rows,increment):
    d=[r["base_s"]+increment-r["observed_s"] for r in rows]
    dv=[3.6*r["model_length_m"]/(r["base_s"]+increment)-r["observed_kph"] for r in rows]
    return dict(n=len(d),time_mae_s=mean(abs(x) for x in d),time_bias_s=mean(d),
            speed_mae_kph=mean(abs(x) for x in dv),speed_bias_kph=mean(dv))


def execute(role,city):
    rows,audit,counts=collect(role,city)
    out=HERE/"results";out.mkdir(exist_ok=True)
    write_rows(out/(role+"_reader_audit.csv"),audit)
    if role=="train":
        inc,med=fit(rows)
        train=dict(sha256_protocol=sha(HERE/"protocol.md"),inputs=counts,streets=med,training_linkdays=len(rows),
                   training_links=sorted({r["link"] for r in rows}),fit_s=inc)
        write_rows(out/"train_eligible.csv",rows)
        write_json(out/"frozen_fit.json",train)
        print(json.dumps(train,indent=2));return
    frozen=json.loads((out/"frozen_fit.json").read_bytes())
    if sha(HERE/"protocol.md")!=frozen["sha256_protocol"]:raise ValueError("Protocol changed")
    if set(frozen["training_links"])&{r["link"] for r in rows}:raise ValueError("Spatial split overlap")
    if set(frozen["inputs"])&set(counts):raise ValueError("Date split overlap")
    inc=frozen["fit_s"];groups=defaultdict(list)
    for r in rows:
        r["fitted_time_s"]=r["base_s"]+inc;r["fixed_scenario_time_s"]=r["base_s"]+11.25
        r["fitted_speed_kph"]=3.6*r["model_length_m"]/r["fitted_time_s"]
        groups[r["day"],r["street"]].append(r)
    write_rows(out/"test_eligible.csv",rows)
    scores=[];methods=dict(baseline=0,fitted=inc,uniform_signal_scenario=11.25)
    for (day,street),links in sorted(groups.items()):
        for label,delta in methods.items():
            scores.append(dict(day=day,street=street,method=label,**summary(links,delta)))
    write_rows(out/"test_group_results.csv",scores)
    means={m:{k:mean(r[k] for r in scores if r["method"]==m) for k in ("time_mae_s","time_bias_s","speed_mae_kph","speed_bias_kph")} for m in methods}
    support=(len(groups)==4 and all(len(ls)>=2 and summary(ls,inc)["time_mae_s"]<summary(ls,0)["time_mae_s"] for ls in groups.values()))
    report=dict(test_inputs=counts,frozen_fit_sha256=sha(out/"frozen_fit.json"),heldout_linkdays=len(rows),heldout_unique_links=len({r["link"] for r in rows}),
                n_street_days=len(groups),fit_s=inc,balanced=means,primary_threshold_met=support)
    write_json(out/"test_summary.json",report)
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("role",choices=SETS);p.add_argument("--city",type=Path,default=DEFAULT_CITY)
    args=p.parse_args();execute(args.role,args.city.resolve())
