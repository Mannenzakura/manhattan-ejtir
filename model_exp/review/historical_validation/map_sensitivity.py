"""Report trip-end and paired endpoint sensitivity using the full predeclared primary cohort."""
import argparse,collections,csv,gzip,json
from pathlib import Path
import numpy as np,pandas as pd,pyreadstat
def main(src,out,city):
    d,meta=pyreadstat.read_sav(str(src/"TRIP_6DR_PUD.sav"),usecols=["exp_f","sampno","persno","placeno","tripurp1","day_end","weekday"])
    assert d.day_end.eq(1).all() and d.groupby("sampno").weekday.nunique().max()==1 and not d.duplicated(["sampno","persno","placeno"]).any()
    x=pd.read_csv(out/"alternatives.csv.gz",keep_default_na=False,dtype={"tract_o":str,"tract_d":str}).set_index("row0").join(d)
    zo=pd.read_csv(city/"model/zone.csv").set_index("zone_id")
    zone_to_parent=zo["parent_zone_id"].to_dict()
    model_gen=pd.read_csv(city/"model/trip_generation.csv").groupby("zone_id")[["productions","attractions"]].sum()
    od=pd.read_csv(city/"model/od_period.csv");od["p1"]=od.origin_zone_id.map(zone_to_parent);od["p2"]=od.destination_zone_id.map(zone_to_parent);m=od.groupby(["p1","p2"]).trips.sum()
    specs=[("inside","origin_zone","destination_zone"),("centroid","centroid_origin","centroid_destination"),("overlap","dominant_origin","dominant_destination")]
    table=[];ledger=[]; transitions=[]
    for label,o,dest in specs:
        sel=x[x[o].ne("")&x[dest].ne("")].copy();reverse=sel.tripurp1.between(11,17)
        assert sel.tripurp1.isin([1,2,3,4,5,6,7,11,12,13,14,15,16,17,21,22,31]).all()
        sel["P"]=np.where(reverse,sel[dest],sel[o]);sel["A"]=np.where(reverse,sel[o],sel[dest]);sel["p1"]=sel[o].map(zone_to_parent);sel["p2"]=sel[dest].map(zone_to_parent)
        xh=sel.groupby(["p1","p2"]).exp_f.sum();combo=pd.concat([m.rename("modeled"),xh.rename("measured")],axis=1).fillna(0);cg=combo.div(combo.sum())
        outrow=dict(assignment=label,survey_trips=len(sel),households=sel.sampno.nunique(),expanded_total=sel.exp_f.sum(),
                    parent_OD_pairs_observed=len(xh),parent_CPC_entire_universe=np.minimum(cg["modeled"],cg["measured"]).sum())
        for c,col in [("P","productions"),("A","attractions")]:
            measured=sel.groupby(c).exp_f.sum();comp=pd.concat([model_gen[col],measured.rename("measured")],axis=1).fillna(0)
            seen=comp[comp.measured.gt(0)]
            outrow[c+"_zones_obs"]=len(seen)
            outrow[c+"_NMAE_sampled_cells"]=(seen[col]-seen.measured).abs().sum()/seen.measured.sum()
            outrow[c+"_NMAE_full_zero_estimates"]=(comp[col]-comp.measured).abs().sum()/comp.measured.sum()
            outrow[c+"_model_mass_sampled_cells"]=seen[col].sum()/comp[col].sum()
            for z,row in comp.iterrows():ledger.append(dict(assignment=label,side=c,zone=z,model_value=row[col],expanded_count=row.measured,sample_supported=row.measured>0))
        table.append(outrow)
        if label!="inside":
            common=sel[sel.origin_zone.ne("") & sel.destination_zone.ne("")]
            transitions.append(dict(alternative=label,n_common=len(common),same_OD_L13=int((common[o].eq(common.origin_zone)&common[dest].eq(common.destination_zone)).sum()),
                same_OD_L10=int((common.p1.eq(common.origin_zone.map(zone_to_parent))&common.p2.eq(common.destination_zone.map(zone_to_parent))).sum())))
    pd.DataFrame(table).to_csv(out/"sensitivity.csv",index=False,lineterminator="\n",float_format="%.8f")
    pd.DataFrame(ledger).to_csv(out/"generation_sensitivity_by_zone.csv",index=False,lineterminator="\n",float_format="%.6f")
    pd.DataFrame(transitions).to_csv(out/"row_transitions.csv",index=False,lineterminator="\n");print(pd.DataFrame(table).to_string(index=False))
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--raw",required=True,type=Path);a.add_argument("--out",required=True,type=Path);a.add_argument("--city",required=True,type=Path);args=a.parse_args();main(args.raw,args.out,args.city)

