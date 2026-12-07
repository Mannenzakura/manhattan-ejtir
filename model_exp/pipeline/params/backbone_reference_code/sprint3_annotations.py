"""Add the preregistered scope and household uncertainty to regenerated evidence rows."""
import csv,sys
from pathlib import Path
C=Path(sys.argv[1])
RANGES={'od_matrix':'L10 CPC 0.92972; household bootstrap percentiles [0.90597, 0.94240].','trip_production':'L13 production normalized MAE 0.37163; household bootstrap percentiles [0.35959, 0.43725].','trip_attraction':'L13 attraction normalized MAE 0.34811; household bootstrap percentiles [0.33235, 0.41620].'}
for path in (C/'evidence_matrix.csv',C/'evidence/evidence_agreement.csv'):
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);cols=reader.fieldnames;rs=list(reader)
    for r in rs:
        if r['quantity'] in RANGES and 'nymtc_njtpa_1997_98_rthis' in (r.get('primary_source'),r.get('secondary_source'),r.get('evidence_source')):
            key={'od_matrix':'parent_CPC_full_union','trip_production':'production_NMAE_sampled','trip_attraction':'attraction_NMAE_sampled'}[r['quantity']]
            with (C/'review/historical_validation/household_uncertainty.csv').open(encoding='utf-8-sig') as g:b=next(x for x in csv.DictReader(g) if x['scope']=='all_island_related' and x['metric']==key)
            if r.get('value'): assert abs(float(r['value'])-float(b['point_estimate']))<1e-6,(key,r['value'],b)
            msg=f' {key}: '+b['point_estimate']+'; household bootstrap percentiles ['+b['boot_p025']+', '+b['boot_p975']+']. 2,000 stratified household resamples condition on this diary and allocation. County sampling and historical transfer limit inference at finer scales.'
            # Prior-run intervals are only valid for identical demand and geography.
            if '2,000 stratified household' not in r['note']:r['note']+=msg
    with path.open('w',encoding='utf8',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=cols,lineterminator='\n');wr.writeheader();wr.writerows(rs)

