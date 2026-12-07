"""Recompute the public aggregate-only attraction diagnostic; no network access required."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr


def stats(a,b):
    return float(spearmanr(a,b).statistic),float(abs(a/a.sum()-b/b.sum()).sum()/2)


def replay(folder,bundle=None):
    a=pd.read_csv(folder/"dining_spatial_47_cells.csv").set_index("zone_id")
    r=json.loads((folder/"attraction_report.json").read_bytes())
    assert len(a)==47 and a.index.is_unique and a.permit_count.sum()==r["core_permits"]
    for col in ["weighted","records"]:
        for first,second in [("arrivals_only","return_home_legs"),("home_other","nonhome")]:
            np.testing.assert_allclose(a["pa_"+col],a[first+"_"+col]+a[second+"_"+col],rtol=0,atol=1e-8)
    assert a.pa_records.sum()==r["core_dining_pa_rows"]
    assert np.isclose(a.pa_weighted.sum(),r["core_dining_weight"])
    assert np.isclose(a.pa_weighted.sum()/a.model_all_attractions.sum(),r["core_dining_fraction_of_model_attractions"])
    for key,num in r["sensitivity"].items():
        if key=="frozen_L10_parents":
            ctx=a.groupby("parent_zone_id")[["pa_weighted","permit_count"]].sum()
            v=ctx.pa_weighted
        else:
            ctx=a
            v=a[key]
        np.testing.assert_allclose(stats(v,ctx.permit_count),[num["rank_rho"],num["total_variation"]],atol=1e-12)
    loo=np.array([stats(a.pa_weighted.drop(z),a.permit_count.drop(z)) for z in a.index])
    for i,name in enumerate(["rank_rho","total_variation"]):
        np.testing.assert_allclose([loo[:,i].min(),loo[:,i].max()],r["range_leave_one_core_cell_out"][name],atol=1e-12)
    act=pd.read_csv(folder/"attraction_components_360_cells_purposes.csv")
    original=act.set_index(["zone_id","purpose"]).attractions
    assert len(act)==360 and original.index.is_unique
    np.testing.assert_allclose(act[["dining","home_work","home_school","remaining"]].sum(axis=1),act.attractions,rtol=0,atol=1e-8)
    np.testing.assert_allclose(a.pa_weighted,act.groupby("zone_id").dining.sum().loc[a.index],rtol=0,atol=1e-8)
    if bundle is not None:
        submitted=pd.read_csv(bundle/"model/trip_generation.csv").set_index(["zone_id","purpose"])
        from dining_audit import verify_margins
        verify_margins(bundle,original,submitted.attractions)
        permits=pd.read_csv(bundle/"evidence/restaurant_permits_sector72_core.csv").set_index("zone_id").restaurant_permits
        np.testing.assert_array_equal(permits.loc[a.index],a.permit_count)
    pub=pd.read_csv(folder/"published_regional_control.csv")
    np.testing.assert_array_equal((100*pub.expanded_category/pub.regional_expanded_total).round().astype(int),pub.published_display_percent)
    print(json.dumps({"cells":len(a),"model_purpose_zone_checks":len(act),"trip_end_rows":int(a.pa_records.sum()),
                      "permits":int(a.permit_count.sum()),"dining_PA_share_of_core_attractions":r["core_dining_fraction_of_model_attractions"],
                      "rho":stats(a.pa_weighted,a.permit_count)[0],"tv":stats(a.pa_weighted,a.permit_count)[1],
                      "published_geographic_controls_checked":len(pub),"matched_to_supplied_bundle":bundle is not None},indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder",type=Path,default=Path(__file__).resolve().parent)
    p.add_argument("--bundle",type=Path)
    opt=p.parse_args()
    replay(opt.folder,opt.bundle)
