from topology import *
from collections import defaultdict
A=R/'analysis';B=R/'model_exp'
ad=rows(A/'site_admission_final.csv'); ids={r['source_segment'] for r in ad if r['source'].startswith('NYC ATR request') and r['model_link']}; proof=defaultdict(set)
for p in (B/'evidence/sources').glob('*.csv'):
 with p.open(encoding='utf-8-sig',errors='replace') as f:
  reader=csv.DictReader(f)
  if 'segmentid' not in (reader.fieldnames or []):continue
  for r in reader:
   k=r['segmentid'].zfill(7)
   if k in ids:proof[k].add(p.name)
save(A/'bridge_exposure.csv',[dict(street=r['street'],seg=r['source_segment'],model_link=r['model_link'],prior_files=';'.join(sorted(proof[r['source_segment']])),panel_distance_m=r['prior_panel_distance_m']) for r in ad if r['source'].startswith('NYC ATR request') and r['model_link']])
print([(k,len(v)) for k,v in proof.items()])

