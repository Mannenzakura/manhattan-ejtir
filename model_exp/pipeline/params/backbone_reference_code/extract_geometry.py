"""Create a small OSM geometry extract from either state PBF (pyosmium 4.3.2).

python pipeline/extract_geometry.py --pbf new-york-261101.osm.pbf --out ny261101.json.gz
"""
from pathlib import Path
import argparse,gzip,json
import osmium
from static_geography import WAYS
def extract(pbf,out):
    wanted=set(sum(WAYS.values(),[]));all_ways=wanted.copy();points={};ways={};rels={};refs=set()
    def records(bit):return osmium.FileProcessor(osmium.io.File(str(pbf),'pbf'),bit)
    for r in records(osmium.osm.RELATION):
        if r.id==3954665 or (r.tags.get('type')=='restriction' and any(m.type=='w' and m.ref in wanted for m in r.members)):
            mem=[{'type':{'w':'way','n':'node','r':'relation'}[m.type],'ref':m.ref,'role':m.role} for m in r.members]
            rels[r.id]=dict(type='relation',id=r.id,version=r.version,members=mem,tags=dict(r.tags))
            if r.id==3954665:all_ways.update(m['ref'] for m in mem if m['type']=='way')
    for w in records(osmium.osm.WAY).with_filter(osmium.filter.IdFilter(all_ways)):
        if w.id not in all_ways:continue
        nodes=[n.ref for n in w.nodes]
        ways[w.id]=dict(type='way',id=w.id,version=w.version,nodes=nodes,tags=dict(w.tags));refs.update(nodes)
    for n in records(osmium.osm.NODE).with_filter(osmium.filter.IdFilter(refs)):
        if n.id in refs:points[n.id]=dict(type='node',id=n.id,lon=n.location.lon,lat=n.location.lat)
    result=(json.dumps({'elements':[*points.values(),*ways.values(),*rels.values()]},separators=(',',':'))+'\n').encode('utf8')
    with out.open('wb') as f:
        with gzip.GzipFile(filename='',mode='wb',fileobj=f,mtime=0) as gz:gz.write(result)
if __name__=='__main__':
    ad=argparse.ArgumentParser();ad.add_argument('--pbf',type=Path,required=True);ad.add_argument('--out',type=Path,required=True)
    a=ad.parse_args();extract(a.pbf,a.out)
