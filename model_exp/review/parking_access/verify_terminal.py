"""Read-only geometry and household through-routing diagnosis. Optional independent raw checks via --osm and --lion."""
from pathlib import Path
import sys,csv,json,hashlib,argparse,math
from shapely import from_wkt
from shapely.geometry import LineString,Point
from shapely.ops import transform
from pyproj import Transformer
a=Path(__file__).resolve().parent
def rd(p):
 with p.open(encoding='utf8',newline='') as f:return list(csv.DictReader(f))
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def validate(lion=None,pbf=None):
 osm=rd(a/'osm_way_36807208.csv')[0];lion_row=rd(a/'lion_0143811.csv')[0]
 if pbf:
  import osmium
  assert sha(pbf)=='918bcd164fb4f95c94ef9d647c4e02478ab4a65f6eb7d12c6f954fc222f6b933'
  found=[]
  for way in osmium.FileProcessor(str(pbf)).with_locations('flex_mem').with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.IdFilter([36807208])):
   found.append((dict(way.tags),LineString([(n.lon,n.lat) for n in way.nodes]).wkt))
  assert found==[(json.loads(osm['tags']),osm['geometry'])]
 if lion:
  import pyogrio.raw
  assert sha(lion)=='3b1863e5decca38391f97c67c1900a11db983ede0aa2eba48e7b4b4c10596fa1'
  md,_,_,values=pyogrio.raw.read('/vsizip/'+lion.resolve().as_posix()+'/lion/lion.gdb',layer='lion',columns=list(lion_row),where="SegmentID='0143811'",read_geometry=False)
  xx=[{k:str(v).strip() if v is not None else '' for k,v in zip(md['fields'],row)} for row in zip(*values)]
  assert xx==[lion_row]
 tags=json.loads(osm['tags']); assert tags['oneway']=='yes' and tags['access']=='no' and tags['motor_vehicle']=='customers' and tags['destination']=='Port Authority Bus Terminal Rooftop Parking'
 history=rd(a/'baseline_route_geometry.csv'); seg=next(x for x in history if x['link_id']=='7150')
 q=Transformer.from_crs(4326,32618,always_xy=True).transform
 line=transform(q,from_wkt(seg['geometry'])); way=transform(q,from_wkt(osm['geometry']))
 f,t=Point(line.coords[0]),Point(line.coords[-1])
 pct=line.intersection(way.buffer(3.)).length/line.length;d0=way.distance(f);d1=way.distance(t)
 progression=(way.project(t)-way.project(f))/line.length
 assert pct>.9999 and max(d0,d1)<1.5 and progression>.96
 paths=rd(a/'baseline_affected_paths.csv');sequence=[x['link_id'] for x in history];assert sequence==['9204','7150','31930','37104','39214','40834','10835']
 pairs=set();total=0
 for r in paths:
  xs=r['link_sequence'].split(';');i=xs.index(sequence[0]);assert xs[i:i+7]==sequence
  assert r['mode']=='auto' and r['period']=='AM'
  pairs.add((r['origin_zone_id'],r['destination_zone_id']));total+=float(r['flow_vph'])
 assert len(paths)==26 and len(pairs)==20 and math.isclose(total,433.1297546842522,abs_tol=1e-7)
 return dict(target=7150,osm=36807208,cover_3m=round(pct,6),from_m=round(d0,3),to_m=round(d1,3),along=round(progression,6),source_levels=[lion_row[k] for k in ['NodeLevelF','NodeLevelT']],pre_correction_AM_paths=len(paths),pre_correction_OD_pairs=len(pairs),pre_correction_AM_vph=total)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--lion',type=Path);p.add_argument('--osm',type=Path);args=p.parse_args();print(json.dumps(validate(args.lion,args.osm),indent=2))

