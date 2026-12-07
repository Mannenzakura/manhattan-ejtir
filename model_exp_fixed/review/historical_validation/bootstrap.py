"""County-stratified whole-household resampling with the published historical trip weights."""
import argparse,hashlib,io,json,zipfile
from pathlib import Path
import numpy as np,pandas as pd,pyreadstat
from scipy.sparse import coo_matrix,hstack
def main(src,out,city,reps=2000):
    # Use the surveyed household frame, including those with no diary trip that touches the island.
    with zipfile.ZipFile(src/"AnalysisFiles.zip") as z:
        import tempfile
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            hp=Path(tmp)/"h.sav";hp.write_bytes(z.read("HH_4DR2.SAV"))
            hh,_=pyreadstat.read_sav(str(hp),usecols=["SAMPNO","FIPSCODE"])
    assert hh.SAMPNO.is_unique and not hh.FIPSCODE.isna().any()
    ind={int(h):i for i,h in enumerate(hh.SAMPNO)}
    zd=pd.read_csv(city/"model/zone.csv").set_index("zone_id");zids=list(zd.index);pids=sorted(set(zd.parent_zone_id));znum={z:i for i,z in enumerate(zids)};pnum={z:i for i,z in enumerate(pids)}
    zcount,pcount=len(zids),len(pids)
    sg=pd.read_csv(city/"model/trip_generation.csv").groupby("zone_id")[["productions","attractions"]].sum().reindex(zids)
    sod=pd.read_csv(city/"model/od_period.csv")
    d,_=pyreadstat.read_sav(str(src/"TRIP_6DR_PUD.sav"),usecols=["exp_f","sampno","tripurp1"])
    cohort=pd.read_csv(out/"cohort.csv.gz").set_index("row0").join(d)
    internal=lambda a,b: a.map(zd.active_flag).ne("external") & b.map(zd.active_flag).ne("external")
    mapmat={};targets={};hs=[];sparse_summary=[]
    for scope in ("all_island_related","internal_to_internal"):
        df=cohort.copy();od=sod.copy()
        if scope=="internal_to_internal":
            df=df[internal(df.origin_zone,df.destination_zone)];od=od[internal(od.origin_zone_id,od.destination_zone_id)]
        hrow=df.sampno.map(ind).to_numpy();wt=df.exp_f.to_numpy()
        keys=(df.origin_zone.map(zd.parent_zone_id).map(pnum)*pcount+df.destination_zone.map(zd.parent_zone_id).map(pnum)).to_numpy()
        rev=df.tripurp1.between(11,17)
        pc=np.where(rev,df.destination_zone,df.origin_zone);ac=np.where(rev,df.origin_zone,df.destination_zone)
        def mat(k,n):
            return coo_matrix((wt,(hrow,k)),shape=(len(hh),n)).tocsr()
        sm={"parent_OD":mat(keys,pcount**2),"production":mat([znum[i] for i in pc],zcount),"attraction":mat([znum[i] for i in ac],zcount)}
        for typ,a in sm.items():
            nonempty=np.asarray((a>0).sum(axis=0)).ravel();values=np.asarray(a.sum(axis=0)).ravel()
            for i,n in enumerate(nonempty):
                if typ=="parent_OD":label=pids[i//pcount]+"|"+pids[i%pcount]
                else:label=zids[i]
                hs.append(dict(scope=scope,metric=typ,entity=label,distinct_households=int(n),expanded_trips=values[i]))
            seen=nonempty>0;sparse_summary.append(dict(scope=scope,metric=typ,observed_entities=int(seen.sum()),minimum_hh=int(nonempty[seen].min()),median_hh=float(np.median(nonempty[seen])),entities_lt30=int(((nonempty<30)&seen).sum()),fraction_lt30=float(((nonempty<30)&seen).sum()/seen.sum()),mass_lt30=float(values[nonempty<30].sum()/values.sum())))
        mo=np.zeros(pcount**2)
        mk=od.origin_zone_id.map(zd.parent_zone_id).map(pnum)*pcount+od.destination_zone_id.map(zd.parent_zone_id).map(pnum)
        np.add.at(mo,mk.values,od.trips.values)
        mapmat[scope]=hstack(list(sm.values()),format="csr")
        # Published production/attraction targets describe all markets; no separate internal-only P/A target.
        targets[scope]=(mo,sg,sm)
    strata=[np.asarray(j) for j in hh.groupby("FIPSCODE",sort=True).indices.values()]
    rng=np.random.default_rng(721403);rows=[];fullframes=[];boot_values={}
    for n in range(0,reps+1,40):
        block=min(40,reps+1-n)
        # The first row is the original weighted estimate; subsequent rows are county-stratified resamples.
        mult=np.zeros((block,len(hh)),dtype=float)
        for ix in strata:mult[:,ix]=rng.multinomial(len(ix),np.ones(len(ix))/len(ix),size=block)
        if n==0:mult[0]=1
        for scope,H in mapmat.items():
            values=(H.T@mult.T).T;mo,sm,est=targets[scope];obs=values[:,:pcount**2]
            measures=dict(expanded_volume=obs.sum(axis=1),parent_CPC_full_union=np.minimum(obs/obs.sum(axis=1)[:,None],mo/mo.sum()).sum(axis=1))
            if scope=="all_island_related":
                for k,c,sl in (("production","productions",slice(pcount**2,pcount**2+zcount)),("attraction","attractions",slice(pcount**2+zcount,None))):
                    observed=values[:,sl];mask=np.asarray(est[k].sum(axis=0)).ravel()>0
                    model=sm[c].to_numpy()
                    measures[k+"_NMAE_sampled"]=(abs(observed[:,mask]-model[mask]).sum(axis=1)/observed[:,mask].sum(axis=1))
            for meas,arr in measures.items():boot_values.setdefault((scope,meas),[]).extend(arr.tolist())
    for (scope,meas),vec in boot_values.items():
        q=np.quantile(vec[1:],[.025,.5,.975]);rows.append(dict(scope=scope,metric=meas,point_estimate=vec[0],boot_p025=q[0],boot_median=q[1],boot_p975=q[2]))
    pd.DataFrame(rows).to_csv(out/"household_uncertainty.csv",index=False,float_format="%.8f",lineterminator="\n")
    pd.DataFrame(hs).to_csv(out/"entity_households.csv",index=False,float_format="%.6f",lineterminator="\n")
    pd.DataFrame(sparse_summary).to_csv(out/"sparse_summary.csv",index=False,float_format="%.6f",lineterminator="\n")
    (out/"resample_design.json").write_text(json.dumps(dict(seed=721403,reps=reps,survey_households=len(hh),residence_counties=len(strata),
      scope="resample households within reported residence county, retain original final trip weights. Conditional resampling intervals, not official design-based confidence intervals. Original survey was designed for county-level estimation. A common index and imputed gateways are shared with the model; between-wave shifts, nonresponse, design calibration and within-tract allocation error are excluded."),indent=2)+"\n",encoding="utf8");print(pd.DataFrame(rows).to_string(index=False))
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--raw",type=Path,required=True);a.add_argument("--out",type=Path,required=True);a.add_argument("--city",type=Path,required=True);args=a.parse_args();main(args.raw,args.out,args.city)

