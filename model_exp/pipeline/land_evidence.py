"""Derive an S2 coverage decision using eligible land before reading modeled employment."""
from pathlib import Path
import csv, json, hashlib, sys
import pandas as pd
from postal_evidence import read,dump,ID,DIR,RAW
def main(city):
    p=city/'pipeline/params/land_jobs'
    support=pd.read_csv(p/'land_support.csv').set_index('zone_id')
    w=pd.read_csv(city/DIR/'postal_weights.csv',dtype={'postal':str})
    jobs=pd.read_csv(city/RAW,dtype={'zip':str}).set_index('zip').emp
    w['payroll']=w.postal.map(jobs)
    assert not w.payroll.isna().any() and support.index.is_unique
    for method in ('floor','area'):
        support[method]=(w.payroll*w[method+'_weight']).groupby(w.zone_id).sum()
    valid=(support.land_m2>=10000)&support.role.isin(['core','buffer'])&support.floor.notna()
    select=valid&(support.support>=.99)
    obs=support.loc[select,['floor']].rename(columns={'floor':'observed_value'})
    obs.index.name='entity_id';obs.to_csv(city/'evidence/postal_employment.csv',float_format='%.9f',lineterminator='\n')
    zone=pd.read_csv(city/'model/zone.csv').set_index('zone_id').employment_total
    support['model']=zone
    assert len(support)==len(zone)==90 and not support.model.isna().any()
    cases=[]
    for limit in (.90,.95,.99,.999):
        a=support[valid&(support.support>=limit)]
        cases.append(dict(threshold=limit,n=len(a),mass=a.model.sum()/zone.sum(),floor_nmae=(a.model-a.floor).abs().sum()/a.floor.sum(),area_nmae=(a.model-a.area).abs().sum()/a.area.sum()))
    rr=next(r for r in cases if r['threshold']==.99)
    note=('Independent March 2023 Census private establishment payroll versus 2024 LODES primary jobs. Frozen eligibility: core or buffer cell with at least one hectare of land, at least 99% of that land covered by supported New York County postal polygons. Water mask: six 2024 TIGER/Line area-water county files. 2020 ZCTAs and PLUTO 26v3 nonresidential floor area allocate ZIP counts. No model employment enters the geographic screen. ZIPs without polygons, nonpayroll workers, administrative overlap and correlated interpolation errors limit inference; units are not cell-level enumerations.')
    for path in [city/'evidence_matrix.csv',city/'evidence/evidence_agreement.csv']:
        cols,rows=read(path)
        matches=[r for r in rows if r['quantity']=='zone_employment' and (r.get('evidence_source',ID)==ID)]
        assert len(matches)==1
        r=matches[0];r['note']=note
        if 'value' in cols: r.update(value=round(rr['floor_nmae'],10),observed_basis='ZIP-level payroll counts allocated by external commercial floor shares; support measured over cell land.')
        else:r['observation_method']='Independent payroll by ZIP apportioned to eligible land-supported S2 cells.'
        dump(path,cols,rows)
    (p/'sensitivity.json').write_text(json.dumps(cases,indent=2)+'\n',encoding='utf-8',newline='\n')
    m=city/'connection_manifest.json';j=json.loads(m.read_bytes());layers=json.loads((p/'layers.json').read_bytes());ids={x['source'] for x in layers};j['layers']=[x for x in j['layers'] if x['source'] not in ids]+layers
    m.write_text(json.dumps(j,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps(cases))
if __name__=='__main__':main(Path(sys.argv[1]))

