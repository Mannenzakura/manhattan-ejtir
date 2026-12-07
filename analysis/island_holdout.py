"""Independent station search without requiring preservation of LION v14 segment IDs."""
from validation import *
from urllib.parse import urlencode
import os,subprocess,hashlib
from shapely.strtree import STRtree
base=[r for r in rows(A/'site_admission_final.csv') if not r['source'].startswith('citywide2025 ')]
allgeom=[l for r,l in roads]; tree=STRtree(allgeom)
rawsegs=set();rawpoints=[]
for f in (B/'evidence/sources').glob('*.csv'):
 with f.open(encoding='utf-8-sig',errors='replace') as h:
  rd=csv.DictReader(h);cols=rd.fieldnames or []
  if 'segmentid' not in cols:continue
  for r in rd:
   rawsegs.add(str(r['segmentid']).zfill(7))
   if r.get('wktgeom','').startswith('POINT'):rawpoints.append(r['wktgeom'])
oldgeo=unary_union([transform(state,wkt.loads(q)) for q in set(rawpoints)])
speednames=set()
for b in [B,DEV]:
 for n in ['s3_2023_dotspeed','night_validation']:
  speednames.update(r['street'] for r in rows(b/'evidence'/n/'corridor_crosswalk.csv'))
q={'$select':'requestid,yr,m,d,segmentid,street,direction,wktgeom,count(*) as n,count(distinct hh*60+mm) as nclock,sum(vol) as total','$where':"boro='Manhattan' AND yr=2025 AND hh between 7 and 9",'$group':'requestid,yr,m,d,segmentid,street,direction,wktgeom','$order':'requestid,yr,m,d,segmentid,direction,wktgeom','$limit':50000}
url='https://data.cityofnewyork.us/resource/7ym2-wayt.csv?'+urlencode(q)
f=A/'all_manhattan_2025_days.csv'
args=['curl.exe','-fsSL','--retry','2','--max-time','90']
if os.environ.get('FETCH_PROXY'):args+=['-x',os.environ['FETCH_PROXY']]
subprocess.run(args+[url,'-o',str(f)],check=True)
(A/'all_manhattan_2025_source.json').write_text(json.dumps(dict(url=url,sha256=hashlib.sha256(f.read_bytes()).hexdigest()),indent=2))
rs=rows(f);assert len(rs)<50000
days=defaultdict(list)
for r in rs:
 if date(int(r['yr']),int(r['m']),int(r['d'])).weekday()<5:
  k=tuple(r[j] for j in ['street','segmentid','direction','requestid','wktgeom'])
  days.setdefault(k,[])
  if r['n']==r['nclock']=='12':days[k].append(float(r['total'])/3)
for (name,sg,di,req,geom),vs in days.items():
 pt=transform(state,wkt.loads(geom)) if geom.startswith('POINT') else None
 reason=('incomplete AM window' if not vs else 'source segment previously carried' if sg.zfill(7) in rawsegs else 'development corridor or training street' if name in speednames or name in ['WEST 23 STREET','WEST 34 STREET','WEST 42 STREET','EAST 23 STREET','EAST 34 STREET','EAST 42 STREET','LEXINGTON AVENUE','3 AVENUE','6 AVENUE'] else 'previous observation location within 50m' if pt is not None and min(pt.distance(panel),pt.distance(oldgeo))<=50 else '')
 match(name,sg.zfill(7),di,pt,reason,statistics.mean(vs) if vs else None,'citywide2025 '+req)
 rec=out[-1]
 # AADT exclusion is by physical section (full geometry plus buffer); speed exclusion also uses full street names.
 if not reason and rec['model_link'] and rec['prior_panel_distance_m']>50:rec['disposition']='eligible'
 base.append(rec)
save(A/'site_admission_final.csv',base)
print(len(rs),len(days),Counter(r['disposition'] for r in base))


