"""Derive all NYSDOT-dependent road factors from a dated publisher GDB and the 2025 inventory PDF extraction."""
import argparse,csv,gzip,io,hashlib,json,math,re
from collections import Counter,defaultdict
from pathlib import Path
from shapely.geometry import Point,LineString
RATIO={'14':.55,'16':.45,'17':.40,'18':.40}
def rd(p):
    with (gzip.open if p.suffix=='.gz' else open)(p,'rt',encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def xy(lon,lat):return ((float(lon)+74)*111195*math.cos(math.radians(40.77)),(float(lat)-40.77)*111195)
def canonical(value):
    aliases={'AVENUE':'AVE','STREET':'ST','EAST':'E','WEST':'W','NORTH':'N','SOUTH':'S','BOULEVARD':'BLVD','PLACE':'PL'}
    return ' '.join(aliases.get(w,w) for w in re.findall(r'[A-Z0-9]+',re.sub(r'(\d+)(ST|ND|RD|TH)\b',r'\1',value.upper())))
def rebuild(par):
    district=par/'nysdot_static';gdb=district/'inventory.json';meta=json.loads((district/'receipt.json').read_bytes())
    assert digest(gdb)==meta['crop_sha256'];geo=json.loads(gdb.read_bytes());assert geo['raw_sha256']==meta['checksum']
    inventory=par/'capacity_transfer/nyc_manhttn_2025_inventory.csv'
    assert digest(inventory)==json.loads((par/'capacity_transfer/inventory_lineage.json').read_bytes())['extract_sha256']
    bydot=defaultdict(list)
    for f in geo['features']:bydot[f['attributes']['DOT_ID']].append(f)
    groups=defaultdict(list)
    for row in rd(inventory):
        if row['one_way']!='Y' or row['fc'] not in RATIO or not row['lanes'].isdigit() or int(row['lanes'])<1 or float(row['length_mi'])<=0:continue
        lo,hi=float(row['begin_mp']),float(row['end_mp'])
        hits=[f['attributes']['OBJECTID'] for f in bydot[row['dot_id']] if f['attributes']['Functional_Class_Code']==row['fc'] and f['attributes']['One_Way']=='T'
                and f['attributes']['Roadway_Name'].strip().upper()==row['street'].strip().upper() and f['attributes']['FROM_MEASURE'] is not None
                and f['attributes']['TO_MEASURE'] is not None and f['attributes']['FROM_MEASURE']<=lo<hi<=f['attributes']['TO_MEASURE']]
        if len(hits)==1:groups[hits[0]].append(row)
    byname=defaultdict(list)
    for f in geo['features']:
        a=f['attributes'];rows=groups[a['OBJECTID']]
        if not rows or len({(s['lanes'],s['fc']) for s in rows})!=1 or len(f['geometry']['paths'])!=1:continue
        bounds=sorted((float(s['begin_mp']),float(s['end_mp'])) for s in rows);end=a['FROM_MEASURE']
        if abs(bounds[0][0]-end)>.0051:continue
        contiguous=True
        for begin,stop in bounds:
            if begin>end+.0051:contiguous=False;break
            end=max(end,stop)
        if not contiguous or abs(end-a['TO_MEASURE'])>.0051:continue
        road=LineString([xy(*q[:2]) for q in f['geometry']['paths'][0]])
        byname[canonical(a['Roadway_Name'])].append((road,a['OBJECTID'],rows[0]))
    inputs=par/'network_inputs';raw=inputs/'physical_links.csv.gz'
    if not (district/'lion_streets.csv.gz').is_file():raise ValueError('Missing clean LION inputs')
    base={r['link_id']:r for r in rd(district/'lion_streets.csv.gz')}
    nd={r['node_id']:r for r in rd(inputs/'physical_nodes.csv.gz')};out=rd(raw)
    def coord(k):
        n=nd[k];return Point(xy(n['x_coord'],n['y_coord']))
    results=[];counts=Counter()
    for r in out:
        if r['link_id'] not in base:continue
        data=base[r['link_id']];fac=data['facility_type'];two=data['source_traffic_direction']=='T'
        assert fac=='street' and not two and float(data['segment_travel_lanes'])>0
        take=[];u,v=coord(data['from_node_id']),coord(data['to_node_id']);chord=LineString([u,v]);l=chord.length
        lane=float(data['segment_travel_lanes'])
        if l>=15 and float(data['length_m'])<=1.15*l:
            for way,i,info in byname[canonical(data['street'])]:
                if lane!=int(info['lanes']):continue
                if max(u.distance(way),v.distance(way),chord.interpolate(.5,normalized=True).distance(way))>12:continue
                if abs(way.project(u)-way.project(v))>=.85*l:take.append((i,info))
        oid,fc,ratio='','',.45
        if len(take)==1:
            idx,info=take[0];oid=str(idx);fc=info['fc'];ratio=RATIO[fc]
        counts['considered']+=1;counts['matched' if oid else 'default']+=1
        # Never read formerly derived fields when deciding matches, fallbacks or values.
        cap=1900*.92*lane*ratio
        r.update(ris_objectid=oid,ris_functional_class=fc,scenario_factor=str(ratio),capacity_vph=str(cap))
        results.append(dict(link_id=r['link_id'],gdb_fid=oid,fc=fc,capacity=cap))
    assert len(base)==counts['considered'] and not any(r['ris_objectid'] for r in out if r['link_id'] not in base)
    with raw.open('wb') as outer,gzip.GzipFile(filename='',mode='wb',fileobj=outer,mtime=0) as packed,io.TextIOWrapper(packed,encoding='utf8',newline='') as text:
        w=csv.DictWriter(text,list(out[0]),lineterminator='\n');w.writeheader();w.writerows(out)
    return dict(counts,unique_fid=len({r['gdb_fid'] for r in results if r['gdb_fid']}),candidate_geometries=sum(map(len,byname.values())))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--params',required=True,type=Path);print(rebuild(a.parse_args().params))
