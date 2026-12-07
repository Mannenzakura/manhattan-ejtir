"""Replay independent ZIP establishment employment to S2 from carried Census release and audited allocation."""
import argparse,csv,json,hashlib,zipfile
from pathlib import Path
import pandas as pd
ID='uscb_zbp2023_zip_jobs'
DIR='pipeline/params/zip_jobs'
RAW='evidence/sources/cbp_2023_zbp23totals.zip'
NOTE=('March 2023 ZIP Business Patterns counts workers at covered payroll establishments. The model uses 2024 LODES primary jobs. Private payroll scope, multi-job holding, timing and establishment geocoding differ; products share the Census publisher and some administrative infrastructure. ZBP was never used in construction or fitting. Frozen 2020 ZCTA geography and PLUTO 26v3 nonresidential floor shares interpolate ZIP totals. The comparisons are spatial estimates, not independent cell enumerations; postal ZIPs without matched polygons are not assigned. Only cells with at least 99% supported polygon area are admitted. Shared spatial errors and mixed employment coverage limit interpretation.')
def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        w=csv.DictReader(f);return w.fieldnames,list(w)
def dump(path,cols,rows):
    with path.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols,lineterminator='\n');w.writeheader();w.writerows(rows)
def main(city):
    params=city/DIR
    layer=json.loads((params/'source.json').read_bytes())
    raw=city/RAW
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=layer['checksum']:raise ValueError('Census raw SHA mismatch')
    jobs=pd.read_csv(raw,dtype={'zip':str}).set_index('zip')
    w=pd.read_csv(params/'postal_weights.csv',dtype={'postal':str})
    w['emp']=w.postal.map(jobs.emp)
    if w.emp.isna().any():raise ValueError('Unobserved ZIP')
    zones=pd.read_csv(city/'model/zone.csv').set_index('zone_id')
    s=w.groupby('zone_id').agg(support=('geo_support','first'))
    for col in ('floor','area'):s[col]=w.assign(v=w.emp*w[col+'_weight']).groupby('zone_id').v.sum()
    s['model']=zones.employment_total
    rec=[]
    for cutoff in (.90,.99):
        a=s[(s.support>=cutoff)&s.model.notna()]
        rec.append(dict(cutoff=cutoff,n=len(a),model_share=float(a.model.sum()/zones.employment_total.sum()),**{c+'_nmae':float((a.model-a[c]).abs().sum()/a[c].sum()) for c in ('floor','area')}))
    # Admission rules were fixed before viewing agreement. The diagnostic runs the full matched sample.
    assert len(a)>=10 and json.loads((params/'postal_scope.json').read_bytes())['postal_job_coverage']>=.95
    obs=a[['floor']].rename(columns={'floor':'observed_value'});obs.index.name='entity_id'
    output='evidence/postal_employment.csv';obs.to_csv(city/output,float_format='%.9f')
    (params/'comparison_summary.json').write_text(json.dumps(rec,indent=2)+'\n')
    man=city/'connection_manifest.json';d=json.loads(man.read_bytes());d['layers']=[r for r in d['layers'] if r['source']!=ID]+[layer];man.write_text(json.dumps(d,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    m=city/'evidence_matrix.csv';cols,rows=read(m);r=next(x for x in rows if x['quantity']=='zone_employment')
    assert r['secondary_family']=='poi_register'
    r.update(primary_source=ID,primary_family='employment',evidence_role='validation',held_out='True',confidence='limited',observation_method='Independent ZBP employer payroll counts spatially apportioned to cells with 99% postal polygon coverage.',note=NOTE+' NYC inspected restaurants provide separate sector-specific POI corroboration; LODES workplace records remain the model input.',corroboration='historical_cross_product');dump(m,cols,rows)
    ap=city/'evidence/evidence_agreement.csv';cols,rows=read(ap);rows=[r for r in rows if r['evidence_source']!=ID];r=dict.fromkeys(cols,'')
    r.update(quantity='zone_employment',metric='normalised_mae',evidence_source=ID,observed_file=output,observed_basis='Private payroll employment in Census ZIP Business Patterns, March 2023. Independent polygon and floor-area interpolation.',note=NOTE,value=round(rec[-1]['floor_nmae'],10));rows.append(r);dump(ap,cols,rows)
    print(rec)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--city',type=Path,required=True);main(p.parse_args().city)

