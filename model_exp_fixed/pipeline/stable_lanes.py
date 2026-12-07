"""Rebuild the compact, pinned OSM lane comparison from surviving inputs after source withdrawal."""
import argparse,csv,gzip,hashlib,json,sys,xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from pyproj import Transformer
from shapely.geometry import shape,Point
from shapely.ops import transform
from shapely.prepared import prep
from archive_lane_validation import augmented
from evidence_observations import geom
MINUTE='osm_replication_minute_5714519'; ARCH='geofabrik_ny_250101';GEO='geofabrik_ny_250101'
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p,rows,fields=None):
    with p.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fields or list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(city):
    ps=city/'pipeline/params/archived_lanes';ev=city/'evidence'
    receipt=json.loads((ps/'archive_manifest.json').read_bytes())
    layers={m['source']:m for m in json.loads((city/'connection_manifest.json').read_bytes())['layers']}
    def source(id):
        p=city/layers[id]['carried_as'];assert digest(p)==layers[id]['checksum'];return p
    frozen=ps/'manhattan_lane_ways_250101.json.gz';assert digest(frozen)==receipt['extract_sha256'];assert receipt['checksum']==layers[GEO]['checksum']
    with gzip.open(frozen,'rt',encoding='utf8') as f:doc=json.load(f)
    ways={f"{w['id']}v{w['version']}":w for w in doc['elements'] if w['type']=='way'}
    borough_doc=json.loads(source('geography_nyc_boroughs').read_bytes())
    shape_geo=shape(next(x for x in borough_doc['features'] if x['properties']['boroname']=='Manhattan')['geometry'])
    project=Transformer.from_crs(4326,32618,always_xy=True).transform
    polygon=prep(max([transform(project,p) for p in shape_geo.geoms],key=lambda p:p.area).buffer(12.))
    links=read(city/'model/link.csv')
    allowed={r['link_id'] for r in links if r['facility_type']=='street' and r['lanes_source']=='LION' and all(polygon.covers(Point(*project(x,y))) for x,y in geom(r))}
    allrows=[r for r in augmented(doc,links) if r['entity_id'] in allowed]
    votes=Counter();hours=Counter()
    for r in allrows:
        t=[ways[k]['timestamp'] for k in r['osm_way_versions'].split(';')]
        ms={s[:16] for s in t};hs={s[:13] for s in t}
        if len(ms)==1:votes[ms.pop()]+=1
        if len(hs)==1:hours[hs.pop()]+=1
    minute,n=sorted(votes.items(),key=lambda x:(-x[1],x[0]))[0];hour,hn=sorted(hours.items(),key=lambda x:(-x[1],x[0]))[0]
    if minute!='2023-08-21T19:26' or hour!=minute[:13]:raise ValueError('Outside predeclared maximum-coverage block')
    actual={}
    with gzip.open(source(MINUTE),'rb') as f:
        for _,w in ET.iterparse(f,events=('end',)):
            if w.tag!='way':continue
            k=w.get('id')+'v'+w.get('version')
            if k in ways:
                tags={a.get('k'):a.get('v') for a in w.findall('tag')};arch=ways[k]
                assert [int(z.get('ref')) for z in w.findall('nd')]==arch['nodes']
                assert all(tags.get(j)==arch['tags'].get(j) for j in ('lanes','oneway','name','highway'))
                actual[k]=(tags,w.get('timestamp'),w.get('changeset'))
            w.clear()
    primary=[];rest=[];change=set();used=set()
    for r in allrows:
        keys=r['osm_way_versions'].split(';')
        if not all(k in actual and actual[k][1][:16]==minute for k in keys):
            rest.append(r);continue
        nums={int(actual[k][0]['lanes']) for k in keys};assert len(nums)==1
        s=dict(r,observed_value=nums.pop());primary.append(s);used.update(keys);change.update(actual[k][2] for k in keys)
    assert len(primary)==n and len(change)==1
    D=ev/'stable_lanes';D.mkdir(exist_ok=True)
    write(D/'minute.csv',primary);write(D/'other_dated_links.csv',rest)
    if (ev/'observed_lanes_2025_geofabrik.csv').is_file():
        # Descriptive full source has a slightly different polygon. Remove ONLY exact overlaps with the static cohort.
        broad=read(ev/'observed_lanes_2025_geofabrik.csv')
        def key(r):return (str(r['entity_id']),r['osm_way_versions'],int(r['observed_value']))
        consumed={key(r) for r in primary};remain=[r for r in broad if key(r) not in consumed]
        write(D/'geofabrik_complement.csv',remain)
    else:remain=None  # direct recomputation of minute is possible even with withdrawn originals absent
    avg=lambda rr:sum(int(r['observed_value'])==int(r['model_lanes']) for r in rr)/len(rr)
    matrix=read(city/'evidence_matrix.csv');r=next(r for r in matrix if r['quantity']=='network_lanes')
    assert r['primary_source']=='nyc_lion'
    r.update(secondary_source=MINUTE,secondary_family='road_map',observation_method='Compare LION construction with original OSM minute 5714519, using the maximum count of matched links over frozen way timestamps. Exact way versions and node IDs, Geofabrik historical geometry, NYC Manhattan largest land polygon. One-way LION links only.',note=f'{round(avg(primary)*n)}/{n} exact from {len(used)} ways in one repair of Russian name tags. Previously present lane values were inherited. This cohort gives limited transfer evidence; the broader 3,140-link dated result and later Midtown are separately documented. Maximum coverage was selected without agreement scores.')
    overlap='Walker Street link 954 was used for an October 2014 automatic-count selection check. The held-out manual Auto observations there are from 18–19 November 2025. Dropping this site gives rho 0.036 on 34 sites; the full 35-site value is 0.063. See review/sprint3/flow_holdout_overlap.json.'
    def disclose_overlap(row):
        if row['quantity']=='link_volume' and 'Walker Street link 954' not in row['note']:
            row['note']=row['note'].rstrip()+' '+overlap
    for m in matrix:
        disclose_overlap(m)
    write(city/'evidence_matrix.csv',matrix)
    agreements=read(ev/'evidence_agreement.csv');fields=list(agreements[0]);old=next(r for r in agreements if r['quantity']=='network_lanes' and r['evidence_source'] in (ARCH,MINUTE))
    line=dict(old,quantity='network_lanes',metric='agreement_rate',evidence_source=MINUTE,observed_file='evidence/stable_lanes/minute.csv',value=avg(primary),observed_basis='Frozen OSMChange raw way version, direction, lane tag and ordered nodes; dates assigned independently of lane agreement. Geofabrik snapshot supplies coordinates. Official borough polygon supplies island scope.',note='Selection by source-byte stability and maximum complete coverage. A single unrelated language-name fix touched all included ways. Coverage and percentages refer only to this cohort. Broad 2025 mapping and newer Midtown remain visible.')
    out=[r for r in agreements if r['quantity']!='network_lanes' or r['evidence_source'] not in (ARCH,MINUTE)]
    if remain is not None:
        extra=dict(old,quantity='network_lanes',metric='agreement_rate',evidence_source=ARCH,observed_file='evidence/stable_lanes/geofabrik_complement.csv',value=avg(remain),observed_basis='Original broad 2025-01-01 Geofabrik observed subset after removal of exact OSM link/way-version duplicates admitted from the static minute.',note='Additional observations from the same OSM database as the scored edit-minute cohort; these remaining links are outside the fixed-time cohort. Broader unpartitioned reference remains in observed_lanes_2025_geofabrik.csv.')
        out.extend([extra])
    out.append(line)
    for m in out:
        if 's3_flow/observed_auto.csv' in m.get('observed_file',''):
            disclose_overlap(m)
    write(ev/'evidence_agreement.csv',out,fields)
    j=dict(date_geometry=receipt['extract_sha256'],raw_sha=digest(source(MINUTE)),borough_sha=digest(source('geography_nyc_boroughs')),base_source='nyc_lion',spatial_scope='largest mainland polygon for Manhattan Borough with 12m tolerance; all countable lanes from LION',hour=hour,eligible_count=hn,minute=minute,matched=n,agreed=round(avg(primary)*n),ways=len(used),changesets=sorted(change),comparison_universe=len(allrows),complement_2025=len(remain) if remain is not None else None,complement_agree=round(avg(remain)*len(remain)) if remain is not None else None)
    (D/'audit.json').write_text(json.dumps(j,indent=2)+'\n',encoding='utf8');print(j)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--bundle',type=Path,required=True);run(a.parse_args().bundle.resolve())

