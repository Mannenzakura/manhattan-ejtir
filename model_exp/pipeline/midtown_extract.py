"""Create bounded Midtown road-tag crops directly from a dated New York PBF."""
import argparse,os,sys
from pathlib import Path
import xml.etree.ElementTree as ET
P=Path(__file__).resolve().parent; B=P.parents[2]
if __name__=='__main__' and (B/'iteration3/external/deps').is_dir():sys.path.insert(0,str(B/'iteration3/external/deps'))
import osmium

BOUNDS={'small':(-73.9888,40.7508,-73.9757,40.7592),'extended':(-73.994,40.743,-73.9757,40.7592)}
def extract(file,where):
    lo,la,hi,ha=BOUNDS['extended']
    interesting={key:[] for key in BOUNDS}
    points={}
    processor=osmium.FileProcessor(osmium.io.File(str(file),'pbf')).with_locations('flex_mem')
    processor=processor.with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter('highway')).with_filter(osmium.filter.KeyFilter('name'))
    for w in processor:
        if not (w.tags.get('lanes') or w.tags.get('maxspeed') or w.tags.get('maxspeed:forward') or w.tags.get('maxspeed:backward')):continue
        loc=[(n.ref,n.location.lon,n.location.lat) for n in w.nodes if n.location.valid()]
        for key,(xmin,ymin,xmax,ymax) in BOUNDS.items():
            if any(xmin<=x<=xmax and ymin<=y<=ymax for _,x,y in loc):
                for k,x,y in loc:points[k]=(x,y)
                interesting[key].append((w.id,w.version,w.timestamp.strftime('%Y-%m-%dT%H:%M:%SZ'),[k for k,x,y in loc],dict(w.tags)))
    where.mkdir(exist_ok=True,parents=True)
    for key,ways in interesting.items():
        root=ET.Element('osm',{'version':'0.6','generator':'SZU published-archive crop','copyright':'OpenStreetMap contributors','license':'ODbL 1.0'})
        ET.SubElement(root,'bounds',{k:str(v) for k,v in zip(('minlon','minlat','maxlon','maxlat'),BOUNDS[key])})
        for i in sorted({k for _,_,_,ids,_ in ways for k in ids}):
            x,y=points[i];ET.SubElement(root,'node',{'id':str(i),'lon':f'{x:.7f}','lat':f'{y:.7f}'})
        for i,v,ts,ids,tags in sorted(ways):
            el=ET.SubElement(root,'way',{'id':str(i),'version':str(v),'timestamp':ts})
            for nd in ids:ET.SubElement(el,'nd',{'ref':str(nd)})
            for k,t in sorted(tags.items()):ET.SubElement(el,'tag',{'k':k,'v':t})
        ET.ElementTree(root).write(where/(key+'.osm'),encoding='UTF-8',xml_declaration=True)
        print(key,len(ways),flush=True)
if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('pbf',type=Path);cli.add_argument('out',type=Path);x=cli.parse_args();extract(x.pbf,x.out)
