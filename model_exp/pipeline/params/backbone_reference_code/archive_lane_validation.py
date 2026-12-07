"""Same-direction, five-anchor transfer check against a dated snapshot and island geometry.
Primary Metro per-link output is unchanged. This file writes a separate source vintage audit.
"""
from collections import Counter
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
import argparse,csv,gzip,hashlib,json,shutil
from pyproj import Transformer
from shapely.geometry import LineString,Point,shape
from shapely.ops import transform
from shapely.prepared import prep
import evidence_observations as e

def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for chunk in iter(lambda:f.read(2**20),b''):h.update(chunk)
 return h.hexdigest()
def count(rows):
 diffs=Counter(int(float(r['model_lanes']))-int(float(r['observed_value'])) for r in rows)
 return dict(n=len(rows),same=diffs[0],rate=diffs[0]/len(rows) if rows else None,model_lower=sum(v for k,v in diffs.items() if k<0),model_higher=sum(v for k,v in diffs.items() if k>0),unique_osm_way_versions=len({w for r in rows for w in r['osm_way_versions'].split(';')}))
def augmented(doc,links,margin=10,turn=20):
 from collections import defaultdict
 from math import hypot
 bounds=doc['bounds'];xy={q['id']:e.xy(q['lon'],q['lat']) for q in doc['elements'] if q['type']=='node'}
 byname=defaultdict(list);metadata={}
 for w in doc['elements']:
  if w['type']!='way':continue
  t=w['tags'];name=e.canon(t['name'])
  source_text=' '.join(t.get(k,'').lower() for k in ('source','source:lanes','source_ref','source:highway'))
  if any(s in source_text for s in ('lion','nycdot','nyc dot','nysdot','nyc dcp','nyc open data','nyc opendata')):continue
  if t.get('access') in ('no','private') or t.get('motor_vehicle') in ('no','private'):continue
  n=int(t['lanes']);wid=str(w['id'])+'v'+str(w['version']);metadata[wid]=t
  for a,b in zip(w['nodes'],w['nodes'][1:]):
   u,v=xy[a],xy[b]
   if e.distance(u,v)>=1:byname[name].append((u,v,e.bearing(u,v),n,wid))
 limit=Counter(r['segment_id'] for r in links if r['is_connector']=='0')
 res=[]
 for r in links:
  if r['lanes_source'] not in ('LION','NYSDOT_RIS') or r['facility_type']!='street' or limit[r['segment_id']]!=1 or float(r['length_km'])<.02:continue
  ll=e.geom(r)
  if len(ll)<2 or not all(bounds['minlon']<=x<=bounds['maxlon'] and bounds['minlat']<=y<=bounds['maxlat'] for x,y in ll):continue
  pp=list(e.samples([e.xy(x,y) for x,y in ll]));hits=[];parts=byname[e.canon(r['street'])]
  for pt,az in pp:
   cand=[]
   for a,b,h,n,w in parts:
    if e.angle(h,az)>turn:continue
    d=e.projection(pt,a,b)
    if d<=margin:cand.append((n,w,d))
   if not cand or len({n for n,_,_ in cand})>1:break
   hits.append(min(cand,key=lambda q:q[2]))
  if len(hits)!=5 or len({n for n,_,_ in hits})!=1:continue
  ids=sorted({w for _,w,_ in hits})
  source_keys=[metadata[w].get('source:lanes','') for w in ids]
  explicit_lane_sources=' | '.join(sorted(set(x for x in source_keys if x)))
  explicit_general=' | '.join(sorted({metadata[w]['source'] for w in ids if 'source' in metadata[w]}))
  y=mean(y for _,y in ll); band='below 40.735' if y<40.735 else '40.735-40.765' if y<40.765 else '40.765-40.800' if y<40.800 else '40.800 and above'
  res.append(dict(entity_id=r['link_id'],observed_value=hits[0][0],street=r['street'],original_link_id=r['original_link_id'],osm_way_versions=';'.join(ids),max_offset_m=round(max(d for _,_,d in hits),3),model_lanes=int(float(r['lanes'])),latitude_band=band,explicit_lane_source=explicit_lane_sources,all_matches_have_lane_source=all(source_keys),general_source=explicit_general))
 return res
def audit(bundle):
 ev=bundle/'evidence';p=bundle/'pipeline/params/archived_lanes';receive=load(p/'archive_manifest.json')
 extract=p/'manhattan_lane_ways_250101.json.gz'
 if sha(extract)!=receive['extract_sha256']:raise ValueError('Wrong portable extract')
 with gzip.open(extract,'rt',encoding='utf8') as f:doc=json.load(f)
 links_file=bundle/'model/link.csv'
 if not links_file.exists():links_file=links_file.with_suffix('.csv.gz')
 links=e.read(links_file); island=load(bundle/'pipeline/params/modal_inputs/island.json')
 transform_to_m=Transformer.from_crs(4326,32618,always_xy=True).transform
 polygon=prep(transform(transform_to_m,shape(island['geometry'])).buffer(12))
 vertices_covered={r['link_id'] for r in links if r['facility_type']=='street' and all(polygon.covers(Point(*transform_to_m(x,y))) for x,y in e.geom(r))}
 rows=[r for r in augmented(doc,links) if r['entity_id'] in vertices_covered]
 strict=[r for r in augmented(doc,links,margin=5,turn=10) if r['entity_id'] in vertices_covered]
 lookup={r['entity_id']:r for r in rows}
 prior=e.read(ev/'observed_directional_lanes.csv')
 extended=ev/'observed_directional_lanes_extended.csv'
 current=e.read(extended) if extended.exists() else prior
 overlap=[r for r in current if r['entity_id'] in lookup]
 band=sorted({r['latitude_band'] for r in rows})
 summary=dict(source_url=receive['url'],pbf_utc=doc['replication_timestamp'],manhattan_bounding_box=doc['bounds'],archived_island=count(rows),stricter_5m_10degrees=count(strict),latitude_bands={b:count([r for r in rows if r['latitude_band']==b]) for b in band},explicit_lane_source_all=count([r for r in rows if r['all_matches_have_lane_source']]),overlap_recent_n=len(overlap),same_observation_on_overlap=sum(int(r['observed_value'])==int(lookup[r['entity_id']]['observed_value']) for r in overlap),only_recent=len(current)-len(overlap),only_archive=len(rows)-len(overlap),input_sha256=receive['checksum'],extract_sha256=receive['extract_sha256'],caveat='Two OSM products share the same mapping community. Date updates, directional tags, coverage, turn lanes, tag ancestry, shared way versions and definitions limit the interpretation. Strictly matched eligible links include every disagreement. No overall road accuracy extrapolation.')
 common={r['entity_id']:r for r in strict if r['entity_id'] in lookup}
 summary['matching_rule_sensitivity']={'common_links':len(common),'same_observed_value_on_common':sum(int(r['observed_value'])==int(lookup[k]['observed_value']) for k,r in common.items()),'baseline_rule_common':count([lookup[k] for k in common]),'stricter_rule_common':count(list(common.values())),'baseline_rule_only':count([r for r in rows if r['entity_id'] not in common]),'stricter_rule_only':count([r for r in strict if r['entity_id'] not in common]),'interpretation':'Rerunning with narrower tolerances can remove conflicting nearby lane values and admit a previously ambiguous match. It can also drop a more distant match, so the matched sets need not be nested.'}
 e.write(ev/'archived_island_observed_lanes.csv',list(rows[0]),rows)
 (ev/'archived_island_lanes_summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf8')
 print(json.dumps(summary))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--bundle',required=True,type=Path)
 audit(p.parse_args().bundle)
