"""Compare explicit OSM speed-limit tags with observed LION posted limits on matching directed roads."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from pyproj import Transformer
from shapely import from_wkt
from shapely.geometry import LineString, box
from shapely.ops import transform

HERE = Path(__file__).resolve().parent
MODEL = HERE.parents[1]/'manhattan/model'
MAP = HERE.parents[1]/'evidence_raw/osm_midtown_tag_check.osm'
MAX_DISTANCE = 6.0
MIN_COS = math.cos(math.radians(25))
ROAD_TYPES = {'primary','secondary','tertiary','unclassified','residential','living_street','primary_link','secondary_link','tertiary_link'}
FIELDS = ['link_id','segment_id','name','length_m','free_speed_source','model_posted_mph','model_free_speed_kph','result','coverage','n_samples',
          'osm_posted_mph','osm_way_ids','osm_way_versions','osm_explicit_sign_type','osm_conditional','max_separation_m','max_heading_diff_deg']


def standard_name(value):
    text = re.sub(r'(?<=\d)(ST|ND|RD|TH)\b', '', (value or '').upper())
    text = ' '.join(text.split())
    return {'6 AVENUE':'AVENUE OF THE AMERICAS'}.get(text, text)


def vector_at(path, at):
    left = path.interpolate(max(0,at-2))
    right = path.interpolate(min(path.length,at+2))
    dx, dy = right.x-left.x, right.y-left.y
    n = math.hypot(dx,dy)
    return (dx/n,dy/n) if n else (0.,0.)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def osm_ways(path, project):
    xml = ET.parse(path).getroot()
    extent = xml.find('bounds').attrib
    bbox = box(*(float(extent[key]) for key in ('minlon','minlat','maxlon','maxlat')))
    nodes = {n.get('id'):(float(n.get('lon')),float(n.get('lat'))) for n in xml.findall('node')}
    ways = defaultdict(list)
    tally = Counter()
    for w in xml.findall('way'):
        t = {elem.get('k'):elem.get('v') for elem in w.findall('tag')}
        if 'highway' not in t: continue
        tally['highway_ways'] += 1
        mph = re.fullmatch(r'([0-9]+(?:\.[0-9]+)?) mph',t.get('maxspeed',''),re.I)
        if not mph: continue
        tally['explicit_numeric_mph'] += 1
        if t.get('maxspeed:type') == 'sign': tally['explicit_sign_type'] += 1
        if t['highway'] not in ROAD_TYPES or not t.get('name'):continue
        if t.get('maxspeed:type','') not in ('','sign'):continue
        if t.get('layer','0') != '0' or any(t.get(k,'no') not in ('','no') for k in ('tunnel','bridge','covered')):continue
        if any(k.startswith(('maxspeed:forward','maxspeed:backward','maxspeed:lanes')) for k in t):continue
        if t.get('oneway','no') not in ('yes','1','true','no','0','false','-1'):continue
        nd = [n.get('ref') for n in w.findall('nd')]
        geom = transform(project, LineString([nodes[k] for k in nd]))
        if geom.length == 0:continue
        direction = t.get('oneway','no')
        ways[standard_name(t['name'])].append((w.get('id'),w.get('version'),geom,direction,float(mph[1]),
                                              t.get('maxspeed:type',''),t.get('maxspeed:conditional','')))
        tally['eligible_named_ways_in_snapshot']+=1
    return bbox,ways,tally


def compare(osmfile, roadfile):
    project = Transformer.from_crs(4326,32618,always_xy=True).transform
    bbox, by_name, tally = osm_ways(osmfile, project)
    op = gzip.open if roadfile.suffix == '.gz' else open
    result=[]
    with op(roadfile,'rt',encoding='utf-8-sig',newline='') as f:
        for road in csv.DictReader(f):
            if road['is_connector']!='0':continue
            geo = from_wkt(road['geometry'])
            if not bbox.covers(geo):continue
            geom = transform(project,geo)
            name = standard_name(road['street'])
            row = dict.fromkeys(FIELDS,'')
            row.update(link_id=road['link_id'], segment_id=road['segment_id'],name=name,length_m=round(geom.length,3),
                       free_speed_source=road['free_speed_source'], model_posted_mph=road['posted_or_imputed_mph'],model_free_speed_kph=road['free_speed_kph'])
            row['result']='unmatched'
            result.append(row)
            if geom.length<15:
                row['result']='short_link_under_15m'
                continue
            supported=[]; pairs=set(); ds=[]; ds_heading=[]; conflict=False
            n=math.ceil(geom.length/5.0)+1
            for i in range(n):
                d = i*geom.length/(n-1)
                sample = geom.interpolate(d)
                dx,dy = vector_at(geom,d)
                candidates=[]
                for wid,version,way,direction,speed,stype,cond in by_name.get(name,[]):
                    sep = way.distance(sample)
                    if sep>MAX_DISTANCE:continue
                    wx,wy=vector_at(way,way.project(sample))
                    cs=wx*dx+wy*dy
                    cs=-cs if direction=='-1' else cs if direction in ('yes','true','1') else abs(cs)
                    if cs<MIN_COS:continue
                    candidates.append((sep,wid,version,speed,stype,cond,cs))
                if len({(k[3],k[5]) for k in candidates})>1:
                    conflict=True
                if candidates:
                    sep,wid,version,speed,stype,cond,cs=min(candidates)
                    pairs.add((wid,version,speed,stype,cond))
                    ds.append(sep);ds_heading.append(math.degrees(math.acos(min(1.,cs))))
                supported.append(bool(candidates))
            score=sum(supported)/n
            row.update(coverage=round(score,6),n_samples=n)
            if score<0.9 or not supported[0] or not supported[-1]:continue
            if len({(q[2],q[4]) for q in pairs})!=1 or conflict:
                row['result']='conflicting_speed_or_conditions'
                continue
            pairs=sorted(pairs,key=lambda q:int(q[0]))
            row.update(osm_posted_mph=pairs[0][2],osm_conditional=pairs[0][4],osm_way_ids=';'.join(q[0] for q in pairs),
                       osm_way_versions=';'.join(q[1] for q in pairs),osm_explicit_sign_type=int(all(q[3]=='sign' for q in pairs)),
                       max_separation_m=round(max(ds),3), max_heading_diff_deg=round(max(ds_heading),3))
            if pairs[0][4]:row['result']='conditional_base_only'
            elif not road['free_speed_source'].startswith('LION_posted;'):row['result']='model_speed_imputed'
            else:row['result']='static_explicit_match'
    keep=[r for r in result if r['result']=='static_explicit_match']
    error=[abs(float(r['osm_posted_mph'])-float(r['model_posted_mph'])) for r in keep]
    summary={'osm_sha256':sha(osmfile),'road_sha256':sha(roadfile),**tally,'complete_link_bbox':len(result),'results':dict(Counter(r['result'] for r in result)),
             'matched_segments':len(set(r['segment_id'] for r in keep)),'matched_street_names':sorted(set(r['name'] for r in keep)),
             'matched_osm_ways':len(set(w for r in keep for w in r['osm_way_ids'].split(';'))),'identical_posted_mph':error.count(0.0),
             'mean_absolute_posted_difference_mph':sum(error)/len(error) if error else None,
             'matched_speed_pairs_mph':dict(Counter(f"{r['model_posted_mph']}/{r['osm_posted_mph']}" for r in keep)),
             'matched_with_explicit_sign_source_tag':sum(r['osm_explicit_sign_type'] for r in keep)}
    return result,summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--osm',type=Path,default=MAP)
    parser.add_argument('--links',type=Path,default=MODEL/'link.csv.gz')
    parser.add_argument('--out',type=Path,default=HERE)
    a=parser.parse_args(); a.out.mkdir(exist_ok=True,parents=True)
    records,summary=compare(a.osm,a.links)
    with (a.out/'posted_speed_link_matches.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS,lineterminator='\n')
        writer.writeheader();writer.writerows(records)
    (a.out/'posted_speed_link_summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))
