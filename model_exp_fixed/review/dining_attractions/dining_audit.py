"""Reconcile frozen pre-shrinkage dining controls and post-shrinkage model margins independently."""
import csv
import gzip
from collections import Counter

import numpy as np
import pandas as pd

def verify_margins(bundle,expected_before,submitted):
    params=bundle/"pipeline/params"
    with gzip.open(params/"demand_diary_cells.csv.gz","rt",encoding="utf8") as f:
        raw=Counter()
        for r in csv.DictReader(f):
            if r["purpose"]!="home_work":
                raw[r["purpose"],r["mode"],r["production_zone"],r["attraction_zone"]]+=float(r["weighted_persons"])
    with (params/"ml_demand/features.csv").open(encoding="utf8") as f:
        parent={r["zone_id"]:r["zone_id"] if r["active_flag"] in {"gateway","external"} else r["parent"] for r in csv.DictReader(f)}
    with (params/"ml_demand/ml_factors.csv").open(encoding="utf8") as f:
        multipliers={(r["purpose"],r["side"],r["zone_id"]):float(r["factor"]) for r in csv.DictReader(f)}
    before,fine_after=Counter(),Counter()
    weighted=Counter()
    for (p,m,o,d),v in raw.items():
        qty=v*multipliers.get((p,"production",o),1)*multipliers.get((p,"attraction",d),1)
        before[p,m,parent[o],parent[d]]+=v
        weighted[p,m,parent[o],parent[d]]+=qty
        fine_after[p,m,o,d]=qty
    pre,post=Counter(),Counter()
    for (p,m,o,d),v in raw.items():
        key=p,m,parent[o],parent[d]
        pre[d,p]+=v
        post[d,p]+=fine_after[p,m,o,d]*before[key]/weighted[key]
    pred=[];reconstructed=[]
    for (z,p),v in expected_before.items():
        pred.append(v if p=="home_work" else post[z,p])
        reconstructed.append(v if p=="home_work" else pre[z,p])
    np.testing.assert_allclose(expected_before,reconstructed,rtol=0,atol=1e-8)
    np.testing.assert_allclose(submitted.reindex(expected_before.index),pred,rtol=0,atol=1e-8)

