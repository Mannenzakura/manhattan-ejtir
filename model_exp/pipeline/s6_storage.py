"""Read-only consumption of full-source-derived workplace slices; genuine NYSDOT lane corroboration."""
from collections import defaultdict
import csv, gzip, hashlib, json
from pathlib import Path

WAC={'ny_wac_S000_JT01_2024','nj_wac_S000_JT01_2024'}
def sha(f):
    with f.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def data(p):return json.loads(p.read_bytes())
def put(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n',encoding='utf8',newline='\n')
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p, rows):
    if not rows:raise ValueError('empty table '+str(p))
    with p.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def scoped_wac(city,meta):
    if 'carried_as' in meta:
        p=city/meta['carried_as']
        if sha(p)!=meta['checksum']:raise ValueError('WAC integrity')
        return p
    p=city/'pipeline/params/s6_storage'
    rec=data(p/'subsets.json')[meta['source']]
    if rec['original_sha256']!=meta['checksum'] or sha(p/rec['file'])!=rec['subset_sha256']:raise ValueError('WAC local scope integrity')
    return p/rec['file']
def promote_lanes(city):
    from capacity_transfer import street_name
    from pyproj import Transformer
    from shapely import from_wkt
    from shapely.geometry import LineString,Point
    from shapely.ops import transform
    from shapely.strtree import STRtree
    import math
    city=Path(city);src={r['source']:r for r in data(city/'connection_manifest.json')['layers']}
    d=city/'pipeline/params';meta=data(d/'capacity_transfer/inventory_lineage.json')
    raw=src['nysdot_lhi']; tab=d/'capacity_transfer/nyc_manhttn_2025_inventory.csv'
    if sha(city/raw['carried_as'])!=meta['raw_pdf_sha256'] or sha(tab)!=meta['extract_sha256']:raise ValueError('official LHI extraction invalid')
    geofile=d/'nysdot_static/inventory.json'; georec=data(d/'nysdot_static/receipt.json')
    assert sha(geofile)==georec['crop_sha256'] and src['nysdot_static_2025_inventory']['checksum']==georec['checksum']
    geom={str(f['attributes']['OBJECTID']):f for f in data(geofile)['features']}; local=defaultdict(list)
    for r in read(tab):local[r['dot_id']].append(r)
    xy=Transformer.from_crs(4326,32618,always_xy=True).transform
    fragments=[]; features=[]
    for g in geom.values():
        a=g['attributes']
        if a['One_Way']!='T':continue
        rows=[r for r in local[a['DOT_ID']] if r['one_way']=='Y' and r['lanes'].isdigit() and int(r['lanes'])>0 and r['fc']==a['Functional_Class_Code'] and abs(float(r['begin_mp'])-a['FROM_MEASURE'])<=.02 and abs(float(r['end_mp'])-a['TO_MEASURE'])<=.02 and street_name(r['street'])==street_name(a['Roadway_Name'])]
        paths=g['geometry']['paths']
        if len(rows)!=1 or len(paths)!=1:continue
        line=transform(xy,LineString(paths[0]))
        if line.length<5:continue
        fragments.append(line);features.append(rows[0])
    idx=STRtree(fragments)
    result=[]
    for m in read(city/'model/link.csv'):
        if m['is_connector']!='0' or m.get('lanes_source')!='LION':continue
        line=transform(xy,from_wkt(m['geometry'])); name=street_name(m['street'])
        n=max(1,math.ceil(line.length/10)); matched=[]
        for k in idx.query(line,predicate='dwithin',distance=12):
            r=features[k];g=fragments[k]
            if name!=street_name(r['street']):continue
            if abs(g.project(Point(line.coords[-1]))-g.project(Point(line.coords[0])))<.75*line.length:continue
            if all(g.distance(line.interpolate(i/n,normalized=True))<=12 for i in range(n+1)):matched.append(r)
        if len(matched)!=1:continue
        r=matched[0];result.append(dict(link_id=m['link_id'],street=m['street'],state_road_id=r['dot_id'],pdf_page=r['pdf_page'],from_milepoint=r['begin_mp'],to_milepoint=r['end_mp'],state_lanes=r['lanes'],model_lanes=m['lanes']))
    ev=city/'evidence/s6_storage';ev.mkdir(exist_ok=True);write(ev/'state_lane_inventory.csv',result)
    agree=sum(float(r['state_lanes'])==float(r['model_lanes']) for r in result)
    sources=len({r['state_road_id'] for r in result});mat=read(city/'evidence_matrix.csv');r=next(r for r in mat if r['quantity']=='network_lanes')
    r['primary_source']='nysdot_lhi';r['primary_family']='roadway_inventory'
    r['observation_method']='NYSDOT NY County 2025 Local Highway Inventory lane counts linked by route and section endpoints, street, one-way flag and geometry; the held-out OSM comparison remains a separate source. LION 24D constructed the model.'
    r['note']=f'{len(result)} modeled directions on {sources} state road IDs with a unique matching LHI interval. {agree} equal the published lane count. Matching excludes the lane value from selection. Some functional inventory information also supported the network design; this is auxiliary inventory corroboration. Only the independently tested OSM cohort supplies the scored lane-agreement observation.'
    write(city/'evidence_matrix.csv',mat)
    s={'matched_directions':len(result),'unique_state_road_ids':sources,'same_lane_count':agree,'raw_inventory_sha256':raw['checksum']};put(ev/'lane_method.json',s)
    return s
if __name__=='__main__':
    import sys
    print(promote_lanes(Path(sys.argv[1])))

