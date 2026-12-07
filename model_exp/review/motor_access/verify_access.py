"""Offline read-only replay of the mapped walking bridges and the RFK ramp control.
Usage: python -B verify_access.py
Optional independent raw snapshot check: add --lion path/to/nyclion_24d.zip --osm path/to/new-york-250101.osm.pbf (pyosmium 4.3.2 needed for the latter).
"""
import argparse,csv,hashlib,json
from pathlib import Path
from shapely.geometry import LineString,Point
from shapely import from_wkt
from shapely.ops import transform,unary_union
from pyproj import Transformer
HERE=Path(__file__).resolve().parent
SOURCES={
 'lion':('nyc_lion','3b1863e5decca38391f97c67c1900a11db983ede0aa2eba48e7b4b4c10596fa1'),
 'osm':('geofabrik_ny_250101','918bcd164fb4f95c94ef9d647c4e02478ab4a65f6eb7d12c6f954fc222f6b933')}
CHAINS={46198:[306771373],46199:[306771373],48038:[46593663,46593664,160061996,46593665],48039:[46593663,46593664,160061996,46593665],5528:[5669552]}
SIGNS=['Street','FeatureTyp','SegmentTyp','RB_Layer','RW_TYPE','TrafDir','Number_Travel_Lanes','Number_Total_Lanes','POSTED_SPEED','NonPed','Status']
TARGET_IDS={'0315141','0315144','0347161','0347164','0110979'}
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p): 
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def filter_lion(p):
 from pyogrio.raw import read as readg
 fields=['SegmentID',*SIGNS]
 src='/vsizip/'+p.resolve().as_posix()+'/lion/lion.gdb'
 pred='SegmentID IN ('+','.join("'"+x+"'" for x in sorted(TARGET_IDS))+')'
 md,_,_,vals=readg(src,layer='lion',where=pred,columns=fields,read_geometry=False)
 rows=[{k:(str(v).strip() if v is not None else '') for k,v in zip(md['fields'],row)} for row in zip(*vals)]
 assert set(v['SegmentID'] for v in rows)==TARGET_IDS
 return sorted(rows,key=lambda r:(r['SegmentID'],r['Street']))
def filter_osm(p):
 import osmium
 keys=set(k for v in CHAINS.values() for k in v)|{849465541}
 f=osmium.FileProcessor(str(p)).with_locations('flex_mem').with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.IdFilter(sorted(keys)))
 rows=[]
 for w in f:
  coords=[(n.lon,n.lat) for n in w.nodes]
  rows.append(dict(way_id=str(w.id),tags=json.dumps(dict(w.tags),ensure_ascii=True,sort_keys=True,separators=(',',':')),geometry=LineString(coords).wkt))
 assert {int(w['way_id']) for w in rows}==keys
 return sorted(rows,key=lambda r:int(r['way_id']))
def measure(rows,osm):
 proj=Transformer.from_crs(4326,32618,always_xy=True).transform
 data={int(q['way_id']):q for q in osm}
 out=[]
 for row in rows:
  lid=int(row['link_id']);poly=transform(proj,from_wkt(row['geometry']))
  ways=CHAINS[lid];gs=[transform(proj,from_wkt(data[i]['geometry'])) for i in ways]
  tags=[json.loads(data[i]['tags']) for i in ways]
  if len(gs)>1:
   for g,h in zip(gs,gs[1:]):
    assert {g.coords[0],g.coords[-1]}&{h.coords[0],h.coords[-1]},'disconnected way chain'
  both=unary_union(gs)
  coverage={str(t):round(poly.intersection(both.buffer(t)).length/poly.length,6) for t in [2,3,5,7,10]}
  if lid==5528:
   assert tags[0]['highway']=='motorway_link' and tags[0]['oneway']=='yes' and coverage['3']>.94
  else:
   assert any(t.get('bridge')=='yes' and t['highway']=='footway' for t in tags)
   assert all(t['highway'] in {'footway','steps'} and t.get('motorcar','') not in {'yes','designated','permissive'} and t.get('motor_vehicle','') not in {'yes','designated','permissive'} and t.get('vehicle','') not in {'yes','designated','permissive'} for t in tags)
   assert coverage['5']==1.
  out.append(dict(baseline_link_id=str(lid),street=row['street'],lion_members=row['source_member_ids'],osm_chain='|'.join(map(str,ways)),class_chain='|'.join(t['highway'] for t in tags),policy='retain_motor_ramp' if lid==5528 else 'exclude_from_ordinary_household_motor_assignment',**{'covered_share_'+k+'m':format(v,'.6f') for k,v in coverage.items()}))
 return sorted(out,key=lambda v:int(v['baseline_link_id']))
def main():
 p=argparse.ArgumentParser();p.add_argument('--lion',type=Path);p.add_argument('--osm',type=Path);a=p.parse_args()
 rows=read(HERE/'model_controls.csv');osm=read(HERE/'osm_selected.csv');lion=read(HERE/'lion_selected.csv')
 for k,fn,ref in [('lion',filter_lion,lion),('osm',filter_osm,osm)]:
  path=getattr(a,k)
  if path:
   assert sha(path)==SOURCES[k][1]
   assert fn(path)==ref,k+' upstream features disagree'
 assert measure(rows,osm)==read(HERE/'access_verdict.csv')
 assert {r['SegmentID'] for r in lion}==TARGET_IDS
 print('Verified four directed walking-bridge exclusions and one retained motor-ramp control.')
if __name__=='__main__':main()

