"""Tabulate independent RT-HIS household diary aggregates. Historical controls must never be passed to model fitting."""
import argparse
import csv
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path
import pandas as pd
import pyreadstat

RAW = 'c43320aae74988e2bfbd145d7f2870921e9dc1dc92a99da750e0b4dec85e0dd1'
MODES = {k: ('transit' if (1<=k<=7 or 9<=k<=13) else 'for_hire' if 14<=k<=17 else
             'auto' if k in (20,21) else 'walk_bike' if k in (22,23,24,26) else 'other') for k in range(1,27)}

def write_table(frame,path):
    frame.to_csv(path,index=False,lineterminator='\n',float_format='%.15g')

def aggregate(raw, cohort, output):
    output.mkdir(parents=True,exist_ok=True)
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=RAW:
        raise ValueError('Incorrect survey archive')
    cols=['day_end','weekday','exp_f','mainmode','trpdphr','fips_o','fips_d']
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        with zipfile.ZipFile(raw) as zf:
            source=zf.extract('TRIP_6DR_PUD.sav',tmp)
        d,meta=pyreadstat.read_sav(source,usecols=cols)
    if len(d)!=88188 or d[['day_end','weekday','exp_f','trpdphr']].isna().any().any() or not d.day_end.eq(1).all() or not d.weekday.between(2,6).all():
        raise ValueError('Changed, missing or weekend observations')
    if d.exp_f.lt(0).any() or not d.trpdphr.isin(range(24)).all() or not d.mainmode.dropna().isin(MODES).all():
        raise ValueError('Invalid survey codes or weights')
    d['mode']=d.mainmode.map(MODES)
    d['period']=d.trpdphr.map(lambda h:'AM' if 7<=h<10 else 'MD' if 10<=h<16 else 'PM' if 16<=h<19 else 'NT')
    county=d[d.fips_o.eq(36061)|d.fips_d.eq(36061)]
    selections={'county_scope_diagnostic':county}
    if cohort is not None:
        c=pd.read_csv(cohort)
        if c.row0.duplicated().any() or not set(c.row0)<=set(county.index):
            raise ValueError('Cohort is not an unambiguous source-row selection')
        selections['island_market']=d.iloc[c.row0].copy()
    info={}
    for scope, sample in selections.items():
        if sample['mode'].isna().any(): raise ValueError('Missing mode in retained sample')
        if min(sample.exp_f)<=0:
            raise ValueError('Check nonpositive published weight')
        info[scope]={'trip_rows':len(sample),'weighted_trips':float(sample.exp_f.sum()),'sample_mode_support':sample['mode'].value_counts().to_dict(),'sample_hour_support':sample.trpdphr.value_counts().sort_index().to_dict()}
        for key in ('mode','period'):
            tab=sample.groupby(key).exp_f.agg(['sum','size']).reset_index()
            tab.columns=['category','observed_value','diary_trips']
            write_table(tab,output/(scope+'_'+key+'.csv'))
        alt=sample.copy()
        alt.loc[alt.mainmode.eq(18),'mode']='for_hire'
        alt.loc[alt.mainmode.eq(8),'mode']='transit'
        tab=alt.groupby('mode',as_index=False).exp_f.sum()
        tab.columns=['category','observed_value']
        write_table(tab,output/(scope+'_mode_mapping_sensitivity.csv'))
    info['original']={'records':len(d),'weighted_trips':float(d.exp_f.sum()),'source_sha256':RAW}
    (output/'mode_clock_audit.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf-8')
    labels=meta.variable_value_labels['mainmode']
    write_table(pd.DataFrame([(code,labels[code],name) for code,name in MODES.items()],columns=['rthis_code','publisher_label','m1_category']),output/'mode_crosswalk.csv')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--raw',type=Path,required=True)
    parser.add_argument('--cohort',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    aggregate(args.raw,args.cohort,args.out)

