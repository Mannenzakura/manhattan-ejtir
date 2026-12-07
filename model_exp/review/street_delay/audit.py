"""Audit true geometry, dates, held-out outputs and whether downstream locations have known signal installations."""
import argparse,csv,hashlib,json
from collections import defaultdict
from math import isclose
from pathlib import Path
from statistics import mean,median
import sys

from blocked_delay import DEFAULT_CITY,HERE,write_json,write_rows


def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))


def main(city):
    sys.path.insert(0,str(city/"pipeline"))
    from midtown_speeds import distance,table
    from evidence_observations import canon,geom
    results=HERE/"results"
    fit=read(results/"train_eligible.csv");test=read(results/"test_eligible.csv")
    assert not set(r["link"] for r in fit)&set(r["link"] for r in test)
    assert not set(r["sid"] for r in fit)&set(r["sid"] for r in test)
    assert not set(r["street"] for r in fit)&set(r["street"] for r in test)
    assert not set(r["day"] for r in fit)&set(r["day"] for r in test)
    links={r["link_id"]:r for r in table(city/"model","link")}
    aps=next((city/"evidence/sources").glob("*_aps_2023.csv"))
    stations=read(aps)
    assert max(x["date_insta"] for x in stations if x["date_insta"])<"2024-10-01"
    # Same 12 m and same on-street name used in the v2 inventory check. The APS
    # inventory covers an intervention subset. Absence does not imply no signal.
    info=[]
    for role,subset in [("train",fit),("test",test)]:
        for k in sorted({r["link"] for r in subset},key=int):
            link=links[k];pt=geom(link)[-1];name=canon(link["street"])
            matches=[(distance(pt,(float(s["point_x"]),float(s["point_y"]))),s) for s in stations
                     if s["point_x"] and s["point_y"] and s["date_insta"] and " "+name+" " in " "+canon(s["location"])+" "]
            found=sorted([(gap,s) for gap,s in matches if gap<=12],key=lambda v:v[0])
            gap,s=found[0] if found else (None,{})
            info.append(dict(split=role,link=k,street=link["street"],longitude=pt[0],latitude=pt[1],
                recorded_downstream_aps=bool(found),distance_m=round(gap,3) if found else "",installation_date=s.get("date_insta",""),
                registered_location=s.get("location","")))
    write_rows(results/"downstream_signal_inventory.csv",info)
    by=defaultdict(lambda:defaultdict(list))
    for r in fit:by[r["street"]][r["link"]].append(float(r["observed_s"])-float(r["base_s"]))
    delay=max(0,median(median(median(ds) for ds in streets.values()) for streets in by.values()))
    assert isclose(delay,json.loads((results/"frozen_fit.json").read_bytes())["fit_s"])
    values=defaultdict(list);better=0
    for r in test:
        pred0=float(r["base_s"]);actual=float(r["observed_s"]);k=(r["day"],r["street"])
        assert isclose(pred0+delay,float(r["fitted_time_s"]))
        values[k].append([abs(pred0-actual),abs(pred0+delay-actual)]);better+=abs(pred0+delay-actual)<abs(pred0-actual)
    summary=json.loads((results/"test_summary.json").read_bytes())["balanced"]
    for i,name in enumerate(["baseline","fitted"]):
        mae=mean(mean(p[i] for p in v) for v in values.values())
        assert isclose(mae,summary[name]["time_mae_s"],abs_tol=1e-9)
    check=dict(train_test_streets_disjoint=True,dates_disjoint=True,links_disjoint=True,readers_disjoint=True,
               independent_mae_recalculation=True,improved_test_linkdays=better,test_linkdays=len(test),
               downstream_aps={s:sum(p["recorded_downstream_aps"] for p in info if p["split"]==s) for s in ("train","test")},
               aps_sha256=hashlib.sha256(aps.read_bytes()).hexdigest())
    write_json(results/"audit.json",check);print(json.dumps(check))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--city",type=Path,default=DEFAULT_CITY)
    main(p.parse_args().city.resolve())
