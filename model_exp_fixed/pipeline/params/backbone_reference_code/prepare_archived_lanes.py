"""Make a deterministic portable ODbL lane-tag extract from the annual Geofabrik PBF.
Optional raw replay requires osmium 4.3.2. Base model reproduction does not.
"""
import argparse, gzip, hashlib, json
from pathlib import Path
import osmium

BBOX=(-74.025,40.695,-73.90,40.886)
def sha(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for part in iter(lambda:f.read(2**20),b''): h.update(part)
 return h.hexdigest()

def extract(pbf,output):
 lo,la,hi,ha=BBOX
 proc=osmium.FileProcessor(str(pbf)).with_locations("flex_mem")
 stamp=proc.header.get('osmosis_replication_timestamp')
 proc=proc.with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.TagFilter(('oneway','yes'))).with_filter(osmium.filter.KeyFilter('lanes')).with_filter(osmium.filter.KeyFilter('name'))
 ways=[]
 nodes={}
 for w in proc:
  tags=dict(w.tags)
  if tags.get('highway') not in {'residential','tertiary','secondary','primary','trunk','unclassified'}:continue
  if not tags['lanes'].isdigit() or int(tags['lanes'])<1:continue
  pts=[(n.ref,n.lon,n.lat) for n in w.nodes if n.location.valid()]
  if len(pts)!=len(w.nodes) or not any(lo<=x<=hi and la<=y<=ha for _,x,y in pts):continue
  ways.append(dict(type='way',id=w.id,version=w.version,timestamp=w.timestamp.isoformat(),changeset=w.changeset,nodes=[n for n,_,_ in pts],tags=tags))
  for n,x,y in pts:nodes[n]=[x,y]
 elements=[dict(type='node',id=n,lon=p[0],lat=p[1]) for n,p in sorted(nodes.items())]+sorted(ways,key=lambda w:w['id'])
 body=dict(source='Geofabrik annual New York OpenStreetMap extract; © OpenStreetMap contributors, ODbL',replication_timestamp=stamp,bounds=dict(zip(('minlon','minlat','maxlon','maxlat'),BBOX)),elements=elements)
 with output.open('wb') as raw,gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0,compresslevel=9) as target:
  target.write((json.dumps(body,ensure_ascii=True,sort_keys=True,separators=(',',':'))+'\n').encode())
 print(dict(snapshot=stamp,input_sha256=sha(pbf),nodes=len(nodes),ways=len(ways),crop_bytes=output.stat().st_size,crop_sha256=sha(output)),flush=True)
if __name__=='__main__':
 a=argparse.ArgumentParser(description=__doc__)
 a.add_argument('pbf',type=Path);a.add_argument('output',type=Path)
 p=a.parse_args();extract(p.pbf,p.output)
