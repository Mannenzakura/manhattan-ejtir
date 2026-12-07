"""Add the externally parameterized capacity and separately published posted-limit comparisons.

The build is deterministic and never reads a predicted value to decide which observed locations qualify.
"""
from pathlib import Path
from xml.etree import ElementTree as ET
import json,csv,math,hashlib,sys,shutil,gzip
from collections import Counter
from prior_screen import run as sign_match
def rd(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def wr(p,rows):
    if not rows:raise ValueError(p)
    with p.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n');w.writeheader();w.writerows(rows)
def put(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf8',newline='\n')
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def apply(city):
    city=Path(city)
    prm=city/'pipeline/params/s6_road';out=city/'evidence/s6_road';out.mkdir(exist_ok=True)
    manifest=city/'connection_manifest.json';data=json.loads(manifest.read_bytes())
    prev={r['source']:r for r in data['layers']}
    for r in json.loads((prm/'layers.json').read_bytes()):
        if r['source'] in prev:
            if prev[r['source']]['checksum']!=r['checksum']:raise ValueError('source drift '+r['source'])
        else:data['layers'].append(r)
    annual=prev['geofabrik_ny_250101']
    suffix=' The immutable 2025-01-01 road map supplies historical coordinates for the separately acquired December 2024 lower Manhattan statutory speed change. This crosswalk was not used in setting model speeds.'
    if suffix.strip() not in annual['redistribution']:annual['redistribution']+=suffix
    put(manifest,data)
    links={int(r['link_id']):r for r in rd(city/'model/link.csv') if r['is_connector']=='0'}
    cap_src='trmg2_capacity';ts=prev[cap_src];table=city/ts['carried_as']; assert digest(table)==ts['checksum']
    rates={(r['HCMType'],r['AreaType'],r['HCMMedian']):int(r['cape_phpl']) for r in rd(table)}
    cm=[];cobs=[];sobs=[]
    for row in rd(city/'evidence/trmg2_capacity_comparison.csv'):
        key=int(row['link_id']);m=links.get(key)
        if float(row['directional_lanes'])!=1 or m is None or m['segment_id']!=row['segment_id'] or float(m['lanes'])!=1:continue
        numer=float(m['capacity_vph'])
        urban=rates[row['trmg2_analogue'],'Urban',row['median']]; other=rates[row['trmg2_analogue'],'Downtown',row['median']]
        cm.append(dict(entity_id=key,nysdot_id=row['nysdot_id'],street=row['street'],urban_veh_per_hour_per_lane=urban,downtown_veh_per_hour_per_lane=other,model_veh_per_hour_per_lane=numer))
        cobs.append(dict(entity_id=key,observed_value=urban))
    wr(out/'capacity_geography.csv',cm);wr(out/'capacity_benchmark.csv',cobs)
    minute='osm_minute_6390502_sammyslaw_signs'
    recorded={r['source']:r for r in data['layers']}
    packed=city/recorded[minute]['carried_as'];assert digest(packed)==recorded[minute]['checksum']
    edited={int(w.get('id')):(int(w.get('version')),{t.get('k'):t.get('v') for t in w.findall('tag')}) for w in ET.fromstring(gzip.decompress(packed.read_bytes())).findall('.//way') if w.get('changeset')=='160312809'}
    assert len(edited)==332
    crop=prm/'policy_geometry.json.gz';geometry=json.load(gzip.open(crop,'rt',encoding='utf8'))
    for way in geometry:
        ver,t=edited[way['way']]
        if ver!=way['version'] or t['maxspeed']!='20 mph' or t['maxspeed']!=way['tags']['maxspeed']:raise ValueError('unverified tag or changed geometry version')
    sign_match(city,crop,out)
    allowed={x['way']:dict(changeset='160312809') for x in geometry}
    sm=[]; excluded=[]
    for r in rd(out/'signed_link_matches.csv'):
        keys=[int(x) for x in r['source_ways'].split('|')]
        if not all(x in allowed for x in keys):
            excluded.append(r);continue
        mph=round(float(r['observed_value'])/1.609344)
        val=math.floor(mph*1.609344+0.5)  # same 1 km/h resolution as released LION-based link table
        scope=','.join(sorted({allowed[k]['changeset'] for k in keys}))
        policy=any(a in scope.split(',') for a in ['159856843','160312809'])
        sm.append({**r,'mapped_mph':mph,'mapped_kph_model_precision':val,'origin_changesets':scope,'policy_derived':'yes' if policy else 'no','model_kph':links[int(r['entity_id'])]['free_speed_kph']})
        sobs.append(dict(entity_id=int(r['entity_id']),observed_value=val))
    wr(out/'speed_geography.csv',sm);wr(out/'posted_speed_benchmark.csv',sobs)
    if excluded:wr(out/'ambiguous_origin.csv',excluded)
    vcap=sum(abs(x['model_veh_per_hour_per_lane']-x['urban_veh_per_hour_per_lane']) for x in cm)/sum(x['urban_veh_per_hour_per_lane'] for x in cm)
    valt=sum(abs(x['model_veh_per_hour_per_lane']-x['downtown_veh_per_hour_per_lane']) for x in cm)/sum(x['downtown_veh_per_hour_per_lane'] for x in cm)
    vspeed=sum(abs(float(x['model_kph'])-x['mapped_kph_model_precision']) for x in sm)/sum(x['mapped_kph_model_precision'] for x in sm)
    policy=sum(x['policy_derived']=='yes' for x in sm);road_ids=len({x['nysdot_id'] for x in cm})
    cn=f"{len(cm)} matched one-lane directions on {road_ids} New York inventory road IDs. Cross-model transferred North Carolina Urban LOS E per-lane planning rates. NYSDOT class is shared with construction; the TRMG2 numerical parameter table was never used in fitting or generating capacity. Fields cover planning assumptions, not Manhattan field saturation flows. Nearby links share rates. A uniform urban crosswalk was fixed in advance; Downtown sensitivity NMAE {valt:.4f}. Admission of this proxy is subject to Stage 2 review."
    sn=f"{len(sm)} precisely matched surface directions in one Lower Manhattan statutory slow zone. A pinned December 17, 2024 OSM minute records the NYC DOT / Vision Zero 20 mph amendment. This is an administrative-map transfer, not a physical spot-speed survey. Its geographic sample is correlated and its December mapping date follows the October model reference; block-by-block installation dates in October are unavailable. Regulatory speeds are compared with model effective speeds at its published 1 km/h precision. No model capacity, volume or speed enters site eligibility. City legal source and OSM map publisher are both identified. The independent overnight sensor row is retained. See evidence/s6_road/speed_geography.csv."
    matrix=rd(city/'evidence_matrix.csv')
    next(r for r in matrix if r['quantity']=='network_capacity').update(evidence_role='validation',held_out='True',observation_method='NYSDOT construction class and LHI geometry; strictly held-out TRMG2 Urban LOS E published per-lane numerical benchmark on one-lane directions',note=cn)
    next(r for r in matrix if r['quantity']=='network_free_speed').update(primary_source=minute,primary_family='road_map',secondary_source='nycdot_midtown_ezpass_night4',secondary_family='probe_speed',evidence_role='validation',held_out='True',observation_method='Archived OSM regulatory map and independent overnight tag traversal speeds; LION remains the posted construction source.',note=sn)
    wr(city/'evidence_matrix.csv',matrix)
    agreement=city/'evidence/evidence_agreement.csv';rows=[r for r in rd(agreement) if not r['observed_file'].startswith('evidence/s6_road/')]
    for q,src,name,val,basis,limits in [('network_capacity',cap_src,'capacity_benchmark',vcap,'External urban LOS E planning lookup, vph/lane',cn),('network_free_speed',minute,'posted_speed_benchmark',vspeed,'December regulatory change from the dated OSM minute, mapped legal km/h',sn)]:
        r={k:'' for k in rows[0]};r.update(quantity=q,metric='normalised_mae',evidence_source=src,observed_file=f'evidence/s6_road/{name}.csv',observed_basis=basis,value=format(val,'.15g'),note=limits);rows.append(r)
    wr(agreement,rows);shutil.copyfile(agreement,city/'evidence_agreement.csv')
    put(out/'comparison.json',dict(capacity_n=len(cm),capacity_road_ids=road_ids,capacity_names=len({x['street'] for x in cm}),urban_NMAE=vcap,downtown_NMAE=valt,speed_n=len(sm),speed_ways=len({w for x in sm for w in x['source_ways'].split('|')}),speed_names=len({x['street'] for x in sm}),speed_policy=policy,speed_source_exclusions=len(excluded),sign_NMAE=vspeed,speed_identical_at_model_precision=sum(float(x['model_kph'])==x['mapped_kph_model_precision'] for x in sm)/len(sm),capacity_note=cn,speed_note=sn))
if __name__=='__main__':apply(Path(sys.argv[1]))

