"""Reproduce survey selection independently from the official SPSS and historical geometry, then compare aggregates."""
import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path
import pandas as pd
import pyreadstat
import fetch_history
import aggregate_history
import map_diary

def spatial_values(raw,cohort,city,out):
    cross=pd.read_csv(cohort)
    d,_=pyreadstat.read_sav(str(raw/'TRIP_6DR_PUD.sav'),usecols=['tripurp1','exp_f'])
    d=d.iloc[cross.row0].reset_index(drop=True).join(cross)
    rev=d.tripurp1.between(11,17)
    if not d.tripurp1.isin([1,2,3,4,5,6,7,11,12,13,14,15,16,17,21,22,31]).all(): raise ValueError('Unexpected trip purpose')
    d['productions']=d.origin_zone.where(~rev,d.destination_zone)
    d['attractions']=d.destination_zone.where(~rev,d.origin_zone)
    for side in ('productions','attractions'):
        tab=d.groupby(side).exp_f.agg(['sum','size']).reset_index()
        tab.columns=['entity_id','observed_value','survey_trips']
        aggregate_history.write_table(tab,out/('island_'+side+'.csv'))
    z=pd.read_csv(city/'model/zone_definition.csv').set_index('zone_id').parent_zone_id
    for a,b in [('origin_zone','origin_zone_id'),('destination_zone','destination_zone_id')]:d[b]=d[a].map(z)
    if d[['origin_zone_id','destination_zone_id']].isna().any().any(): raise ValueError('Missing L10')
    od=d.groupby(['origin_zone_id','destination_zone_id']).exp_f.agg(['sum','size']).reset_index()
    od.columns=['origin_zone_id','destination_zone_id','observed_value','survey_trips']
    aggregate_history.write_table(od,out/'island_parent_od.csv')

def main(raw,kit,city,out):
    raw.mkdir(exist_ok=True,parents=True);out.mkdir(exist_ok=True,parents=True)
    missing=[k for k,v in fetch_history.HASHES.items() if not (raw/k).exists() or hashlib.sha256((raw/k).read_bytes()).hexdigest()!=v]
    if missing:fetch_history.fetch(raw)
    with zipfile.ZipFile(raw/'AnalysisFiles.zip') as z: z.extract('TRIP_6DR_PUD.sav',raw)
    geo=out/'geom';map_diary.main(raw,kit,geo)
    aggregate_history.aggregate(raw/'AnalysisFiles.zip',geo/'cohort.csv.gz',out)
    spatial_values(raw,geo/'cohort.csv.gz',city,out)
    checks={}
    for ref in (city/'pipeline/params/historical_validation').glob('*.csv'):
        observed=out/ref.name
        if not observed.exists():raise ValueError('Missing output '+ref.name)
        checks[ref.name]=hashlib.sha256(observed.read_bytes()).hexdigest()==hashlib.sha256(ref.read_bytes()).hexdigest()
    (out/'reproduction.json').write_text(json.dumps(checks,indent=2)+'\n',encoding='utf-8')
    if not all(checks.values()):raise ValueError(str(checks))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for k in ['raw','kit','city','out']:parser.add_argument('--'+k,type=Path,required=True)
    a=parser.parse_args();main(a.raw,a.kit,a.city,a.out)

