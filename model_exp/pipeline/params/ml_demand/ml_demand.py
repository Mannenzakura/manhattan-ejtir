"""Impose the frozen spatial shrinkage within purpose, mode and parent-market pair."""
import csv
from collections import Counter

def apply(daily_mode,params):
    with (params/"ml_demand/ml_factors.csv").open(encoding="utf8") as f:
        ratios={(r["purpose"],r["side"],r["zone_id"]):float(r["factor"]) for r in csv.DictReader(f)}
    with (params/"ml_demand/features.csv").open(encoding="utf8") as f:
        parent={r["zone_id"]:(r["zone_id"] if r["active_flag"] in ("gateway","external") else r["parent"]) for r in csv.DictReader(f)}
    old_totals,new_totals=Counter(),Counter()
    for (p,m,o,d),value in daily_mode.items():
        if p=="home_work":
            continue
        group=(p,m,parent[o],parent[d])
        old_totals[group]+=value
        value*=ratios.get((p,"production",o),1.0)*ratios.get((p,"attraction",d),1.0)
        daily_mode[p,m,o,d]=value
        new_totals[group]+=value
    for p,m,o,d in daily_mode:
        if p=="home_work":
            continue
        group=(p,m,parent[o],parent[d])
        if new_totals[group]:
            daily_mode[p,m,o,d]*=old_totals[group]/new_totals[group]

