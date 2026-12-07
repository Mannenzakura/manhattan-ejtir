"""Select prospectively by geometry and source exposure, before reading candidate counts."""
from validation import *
from urllib.parse import urlencode
from concurrent.futures import ThreadPoolExecutor
import subprocess,hashlib,os
known=set(usedstreets);segs=set()
for f in (B/'evidence/sources').glob('*.csv'):
 with f.open(encoding='utf-8-sig',errors='replace') as fh:
  rr=csv.DictReader(fh);cols=rr.fieldnames or []
  if 'segmentid' not in cols or not ('vol' in cols or 'street' in cols or '_7_00_8_00am' in cols):continue
  for x in rr:
   segs.add(str(x.get('segmentid','')).zfill(7));known.add((x.get('street') or x.get('roadway_name') or '').upper())
eligible=sorted({int(r['segment_id']) for r,l in roads if r['segment_id'].isdigit() and r['segment_id'] not in segs and r['street'] not in usedstreets and l.distance(panel)>50})
# A 2014–2026 holdout on streets and segments outside the carried inventories; check every eligible segment. Totals represent equal-weight complete station-days.
def pull(i):
 ids=eligible[i:i+120];q={'$select':'requestid,yr,m,d,hh,mm,vol,segmentid,street,direction,wktgeom','$where':"boro='Manhattan' and yr between 2014 and 2026 and hh between 7 and 9 and segmentid in ("+','.join(map(str,ids))+")",'$order':'segmentid,requestid,yr,m,d,hh,mm,direction,vol','$limit':50000}
 u='https://data.cityofnewyork.us/resource/7ym2-wayt.csv?'+urlencode(q)
 path=A/f'fresh_{i}.csv'
 args=['curl.exe','-fsSL','--retry','2','--max-time','45']
 if os.environ.get('FETCH_PROXY'):args+=['-x',os.environ['FETCH_PROXY']]
 res=subprocess.run(args+[u,'-o',str(path)],capture_output=True)
 return dict(url=u,exit=res.returncode,file=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest() if res.returncode==0 else '')
receipts=list(ThreadPoolExecutor(3).map(pull,range(0,len(eligible),120)))
(A/'fresh_receipts.json').write_text(json.dumps(receipts,indent=2))
groups=defaultdict(list)
for rec in receipts:
 if rec['exit']:continue
 rs=rows(A/rec['file']);assert len(rs)<50000
 for r in rs:
  dt=date(*[int(r[k]) for k in ['yr','m','d']])
  if dt.weekday()<5:groups[tuple(r[k] for k in ['street','segmentid','direction','requestid','wktgeom']),dt].append(r)
tot=defaultdict(list)
for (key,dt),rs in groups.items():
 tot.setdefault(key,[])
 if len(rs)==12 and len({(r['hh'],r['mm']) for r in rs})==12:tot[key].append(sum(float(r['vol']) for r in rs)/3)
for (st,sg,di,req,geom),v in tot.items():
 match(st,sg.zfill(7),di,transform(state,wkt.loads(geom)) if geom else None,'' if v else 'incomplete AM window',statistics.mean(v) if v else None,'fresh ATR '+req)
for r in out:
 if r['disposition']=='eligible' and (not r['source'].startswith('fresh') or r['street'] in usedstreets or r['source_segment'] in segs):r['disposition']='previous inventory or historical bridge sampling'
save(A/'site_admission_final.csv',out)
print(len(eligible),len(receipts),Counter(r['disposition'] for r in out))



