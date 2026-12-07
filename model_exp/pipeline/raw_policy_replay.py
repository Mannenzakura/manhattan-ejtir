"""Optional raw ODbL GIS replay; compare hash of output to the supplied portable coordinate crop."""
import sys,gzip,json,hashlib
from pathlib import Path
from xml.etree import ElementTree as ET
from policy_geo import select
def main(pbf,minute,target):
    import osmium
    with pbf.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()=='918bcd164fb4f95c94ef9d647c4e02478ab4a65f6eb7d12c6f954fc222f6b933'
    raw=minute.read_bytes();assert hashlib.sha256(raw).hexdigest()=='c9322a7c0009276c824c9152a6d3b05cebe91a34de0ee7f1457e45371dfc948d'
    ids={int(w.get('id')) for w in ET.fromstring(gzip.decompress(raw)).findall('.//way') if w.get('changeset')=='160312809'}
    proc=osmium.FileProcessor(str(pbf)).with_locations('flex_mem').with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter('maxspeed'))
    a=[]
    for w in proc:
        if w.id not in ids:continue
        pts=[(n.lon,n.lat) for n in w.nodes if n.location.valid()]
        if len(pts)!=len(w.nodes) or not any(-74.04<=x<=-73.88 and 40.67<=y<=40.9 for x,y in pts):continue
        a.append(dict(way=w.id,version=w.version,changeset=w.changeset,tags=dict(w.tags),geom=pts))
    print('Original way edits and identified geometry counts:',select(raw,a,target))
    print(hashlib.sha256(target.read_bytes()).hexdigest())
if __name__=='__main__':main(*map(Path,sys.argv[1:4]))

