"""Reproduce geographically matched posted-sign proxies from an unthinned OSM map. No flow, capacity, or error threshold selects links."""
from collections import defaultdict
import csv,gzip,json,math,re,sys
from pathlib import Path
from shapely import from_wkt
from shapely.geometry import LineString
from shapely.ops import transform
from shapely.strtree import STRtree
from pyproj import Transformer
T=Transformer.from_crs(4326,32618,always_xy=True).transform
def name(s):
    s=re.sub(r'(?<=\d)(ST|ND|RD|TH)\b','',s.upper())
    return {'6 AVENUE':'AVENUE OF THE AMERICAS','SAINT NICHOLAS AVENUE':'ST NICHOLAS AVENUE'}.get(s,s)
def vector(line,d):
    a=line.interpolate(max(0,d-2));b=line.interpolate(min(line.length,d+2));x,y=b.x-a.x,b.y-a.y;norm=math.hypot(x,y)
    return (x/norm,y/norm) if norm else (0.,0.)
def write(path,rows):
    if not rows:return
    with path.open('w',encoding='utf8',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n');wr.writeheader();wr.writerows(rows)
def run(city,ways_file,out):
    out.mkdir(exist_ok=True,parents=True)
    raw=json.load(gzip.open(ways_file,'rt',encoding='utf8')); roads=[];geom=[]
    for w in raw:
        t=w['tags']; mph=re.fullmatch(r'(\d+(?:\.\d+)?) mph',t.get('maxspeed',''))
        if not mph or not t.get('name') or not t.get('highway'):continue
        if any(('conditional' in k or k in ('maxspeed:forward','maxspeed:backward','maxspeed:lanes')) for k in t):continue
        if t.get('layer','0')!='0' or any(t.get(k,'no') not in ('no','') for k in ('tunnel','bridge','covered')):continue
        if t.get('oneway','no') not in ('yes','1','true','-1','no','0','false'):continue
        roads.append((w,t,float(mph[1]),name(t['name'])));geom.append(transform(T,LineString(w['geom'])))
    tree=STRtree(geom)
    result=[]
    with (city/'model/link.csv').open(encoding='utf8') as f:
        for r in csv.DictReader(f):
            if r['is_connector']!='0' or r['facility_type']!='street':continue
            if r['free_speed_source'].startswith('registered_OSM'):continue
            s=name(r['street'])
            if re.search(r'\b(23|34|42) STREET\b',s):continue
            road=transform(T,from_wkt(r['geometry']))
            if road.length<15:continue
            near=[i for i in tree.query(road.buffer(6)) if roads[i][3]==s]
            if not near:continue
            n=math.ceil(road.length/5)+1;hits=[];ways=set();speeds=set()
            for j in range(n):
                d=road.length*j/(n-1);p=road.interpolate(d);vx,vy=vector(road,d);cand=[]
                for i in near:
                    other=geom[i];diff=p.distance(other)
                    if diff>6:continue
                    w,t,mph,nn=roads[i];wx,wy=vector(other,other.project(p));prod=vx*wx+vy*wy
                    o=t.get('oneway','no')
                    if o=='-1':prod=-prod
                    elif o in ('no','0','false'):prod=abs(prod)
                    if prod<math.cos(math.radians(25)):continue
                    cand.append((diff,i));speeds.add(mph)
                hits.append(bool(cand))
                if cand:ways.add(min(cand)[1])
            if not hits[0] or not hits[-1] or sum(hits)/n<0.9 or len(speeds)!=1:continue
            result.append(dict(entity_id=int(r['link_id']),street=s,observed_value=round(speeds.pop()*1.609344,1),source_ways='|'.join(str(roads[k][0]['way']) for k in sorted(ways)),geometry_fraction=round(sum(hits)/n,6),type_signs=sum(roads[k][1].get('maxspeed:type')=='sign' for k in ways),source_signs=sum(roads[k][1].get('source:maxspeed')=='sign' for k in ways)))
    write(out/'signed_link_matches.csv',result)
    print('matched',len(result),'segments',len(set(r['source_ways'] for r in result)))
if __name__=='__main__':run(*map(Path,sys.argv[1:4]))
