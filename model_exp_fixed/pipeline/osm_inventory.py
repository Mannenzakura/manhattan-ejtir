"""Audit all speed-tagged OSM directions in the physical study envelope, without model values."""
import sys,math,gzip,json
from pathlib import Path
from collections import Counter
import osmium
P=Path(__file__).resolve().parent
bbox=(-74.04,40.67,-73.88,40.9)
def run(src):
    catalog=[]
    proc=osmium.FileProcessor(str(src)).with_locations("flex_mem").with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter("maxspeed","maxspeed:forward","maxspeed:backward"))
    for w in proc:
        tags=dict(w.tags)
        if 'highway' not in tags:continue
        pts=[(n.lon,n.lat) for n in w.nodes if n.location.valid()]
        if len(pts)!=len(w.nodes) or not any(bbox[0]<=x<=bbox[2] and bbox[1]<=y<=bbox[3] for x,y in pts):continue
        catalog.append(dict(way=w.id,version=w.version,changeset=w.changeset,geom=pts,tags=tags))
    with gzip.GzipFile(str(P/'all_speed_ways.json.gz'),'wb',mtime=0) as f:f.write(json.dumps(catalog,sort_keys=True,separators=(',',':')).encode())
    print(len(catalog))
    for field in ('source:maxspeed','maxspeed:source','maxspeed:type','source','traffic_sign','check_date:maxspeed'):
        print(field,Counter(w['tags'].get(field) for w in catalog).most_common(40))
if __name__=='__main__':run(Path(sys.argv[1]))
