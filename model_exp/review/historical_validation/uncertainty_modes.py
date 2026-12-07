"""County-stratified cluster bootstrap with complete historic household frame, including zero mapped trips."""
import argparse,tempfile,zipfile
from pathlib import Path
import numpy as np
import pandas as pd
import pyreadstat
from scipy.sparse import csr_matrix
from aggregate_history import MODES

def main(raw,cohort,city,out,draws=2000):
    with tempfile.TemporaryDirectory(dir=out) as tmp,zipfile.ZipFile(raw/'AnalysisFiles.zip') as z:
        df,_=pyreadstat.read_sav(z.extract('TRIP_6DR_PUD.sav',tmp),usecols=['sampno','mainmode','trpdphr','exp_f'])
        hh,_=pyreadstat.read_sav(z.extract('HH_4DR2.SAV',tmp),usecols=['SAMPNO','FIPSCODE'])
    c=pd.read_csv(cohort)
    sel=df.iloc[c.row0].copy()
    sel['mode']=sel.mainmode.map(MODES)
    sel['period']=sel.trpdphr.map(lambda h:'AM' if 7<=h<10 else 'MD' if 10<=h<16 else 'PM' if 16<=h<19 else 'NT')
    if hh.SAMPNO.duplicated().any(): raise ValueError('Household frame duplicate')
    h_ix=pd.Series(np.arange(len(hh)),index=hh.SAMPNO)
    strata=[np.asarray(i) for i in hh.groupby('FIPSCODE',sort=True).indices.values()]
    rng=np.random.default_rng(721403)
    tables=[('mode','od_daily_by_purpose_mode.csv'),('period','od_period.csv')]
    store={}; targets={}; uncertainty={}
    for group,table in tables:
        d=pd.read_csv(city/'model'/table).groupby(group).trips.sum().sort_index()
        target=(d/d.sum()).to_numpy()
        idx=sel[group].map(dict(zip(d.index,range(len(d)))))
        if idx.isna().any(): raise ValueError('Unexpected group')
        store[group]=csr_matrix((sel.exp_f, (sel.sampno.map(h_ix),idx)), shape=(len(hh),len(d)))
        targets[group]=target
        uncertainty[group]=[]
    for n in range(0,draws+1,50):
        size=min(50,draws+1-n)
        w=np.zeros((size,len(hh)),dtype=np.int16)
        for idx in strata:
            w[:,idx]=rng.multinomial(len(idx),np.full(len(idx),1/len(idx)),size=size)
        if n==0:w[0,:]=1
        for key,mat in store.items():
            t=np.asarray(w @ mat)
            t=t/t.sum(axis=1,keepdims=True)
            uncertainty[key].extend((abs(t-targets[key]).sum(axis=1)*.5).tolist())
    records=[]
    for k,vals in uncertainty.items():
        lo,med,hi=np.quantile(vals[1:],[.025,.5,.975])
        records.append(dict(quantity=k,metric='total_variation',value=vals[0],p025=lo,median=med,p975=hi,reps=draws,households=len(hh),strata=len(strata),seed=721403))
    pd.DataFrame(records).to_csv(out/'mode_period_household_uncertainty.csv',index=False,float_format='%.10g',lineterminator='\n')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('raw','cohort','city','out'):p.add_argument('--'+arg,required=True,type=Path)
    a=p.parse_args();main(a.raw,a.cohort,a.city,a.out)

