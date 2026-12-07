"""Prepare source-derived inputs, then rebuild Manhattan zones, physical roads and accounting connectors."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
IN_PACKAGE = HERE.name == 'pipeline'
DEFAULT_PARAMS = HERE/'params/network_inputs' if IN_PACKAGE else HERE/'manhattan/pipeline/params/network_inputs'
DEFAULT_MODEL = HERE.parent/'model' if IN_PACKAGE else HERE/'manhattan/model'
DEFAULT_AUDIT = HERE/'diagnostics/network' if IN_PACKAGE else HERE
FROZEN = 'OpenCity_Round2/docs/public/study_areas/manhattan_zone_definition.csv'
CENSUS_SHA = 'fc0ca19393ab35c4a2f3935690c78a6a2cef2db17e8cf9b0732ee9a392c6e747'
CENSUS_FILENAME = 'fc0ca19393ab35c4_tigerweb_census2020_blocks.pjson'
DEFAULT_CENSUS = (HERE.parent/'evidence/sources'/CENSUS_FILENAME if IN_PACKAGE else
                  HERE/'diagnostics/population_external/raw/tigerweb_census2020_blocks.pjson')


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def rows(path):
    path = Path(path)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path,'rt',newline='',encoding='utf-8-sig') as f:
        yield from csv.DictReader(f)


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    it = iter(data)
    first = next(it)
    with path.open('wb') as base:
        stream = gzip.GzipFile(filename='',fileobj=base,mode='wb',mtime=0) if path.suffix=='.gz' else base
        with io.TextIOWrapper(stream,encoding='utf-8',newline='') as f:
            writer = csv.DictWriter(f,fieldnames=list(first),lineterminator='\n')
            writer.writeheader(); writer.writerow(first); writer.writerows(it)


def cell(lat,lon):
    import s2cell
    return 's2:L13:'+s2cell.lat_lon_to_token(float(lat),float(lon),13)


def distance(x1,y1,x2,y2):
    a=math.sin(math.radians(y2-y1)*.5)**2 + math.cos(math.radians(y1))*math.cos(math.radians(y2))*math.sin(math.radians(x2-x1)*.5)**2
    return 12742.0176*math.asin(min(1,math.sqrt(a)))


def verified_blocks(root, raw, zones):
    locations = {}
    references = []
    for spec in json.loads((raw/'pl2020_source_manifest.json').read_text(encoding='utf-8')):
        p = raw/spec['file']
        if digest(p) != spec['sha256']:
            raise ValueError(f'Block page changed: {p}')
        references.append(spec)
        for f in json.loads(p.read_bytes())['features']:
            a=f['attributes']; geoid=a['GEOID']; lat,lon=float(a['INTPTLAT']),float(a['INTPTLON']); key=cell(lat,lon)
            if key in zones:
                if geoid in locations: raise ValueError('Duplicate population record: '+geoid)
                locations[geoid]=dict(block_geoid=geoid,zone_id=key,latitude=lat,longitude=lon,population=a['P0010001'],
                                      households=a['H0010002'],workers=0,employment_total=0)
    for state in ('ny','nj'):
        for typ,col,geo in [('wac','employment_total','w_geocode'),('rac','workers','h_geocode')]:
            folder=root/'commute_od/raw' if (state,typ)==('ny','wac') else raw
            name=f'{state}_{typ}_S000_JT01_2024.csv'
            path=folder/(name+'.gz'); check=folder/(name+'.sha256sum'); expected=check.read_text().split()[0]
            with gzip.open(path,'rb') as fp:
                actual=hashlib.file_digest(fp,'sha256').hexdigest()
            if expected!=actual: raise ValueError(f'Publisher checksum mismatch: {path}')
            url=f'https://lehd.ces.census.gov/data/lodes/LODES8/{state}/{typ}/{name}'
            references.append(dict(file=path.name,url=url+'.gz',sha256=digest(path),bytes=path.stat().st_size,
                                   uncompressed_sha256=expected,checksum_url=url+'.sha256sum',reference_year=2024))
            for r in rows(path):
                block=locations.get(r[geo])
                if block is not None: block[col]=int(r['C000'])
    return sorted(locations.values(),key=lambda x:x['block_geoid']),references


def geometries(root, road):
    import pyproj
    from pyogrio.raw import read
    import shapely
    from shapely.ops import transform
    path=root/'atr_links/nyclion_24d.zip'
    bounds=(-74.06,40.66,-73.89,40.899)
    proj=pyproj.Transformer.from_crs(4326,2263,always_xy=True)
    rev=pyproj.Transformer.from_crs(2263,4326,always_xy=True)
    attrs='SegmentID FeatureTyp RB_Layer TrafDir RW_TYPE Status SHAPE_Length'.split()
    md,_,wkbs,values=read('/vsizip/'+path.as_posix()+'/lion/lion.gdb',layer='lion',columns=attrs,bbox=proj.transform_bounds(*bounds))
    vals=dict(zip(md['fields'],values)); needed={r['segment_id'] for r in road}; segments={}
    for i in range(len(wkbs)):
        val=lambda k:str(vals[k][i]).strip()
        sid=val('SegmentID')
        if sid in segments or sid not in needed:continue
        if val('RB_Layer') not in ('R','B') or val('Status')!='2' or val('FeatureTyp') not in ('0','A','C') or val('TrafDir') not in ('T','W','A') or val('RW_TYPE') not in ('1','2','3','4','9','10','13'):continue
        g=shapely.from_wkb(wkbs[i]); g=shapely.line_merge(g) if g.geom_type=='MultiLineString' else g
        if g.geom_type!='LineString': raise ValueError(f'Multipart geospatial segment {sid}')
        segments[sid]=list(transform(rev.transform,g).coords)
    osm={f['properties']['link_id']:f['geometry']['coordinates'] for f in json.loads((root/'optimization/network/nj_landfall/extension_geometry.geojson').read_bytes())['features']}
    return segments,osm


def prepare(root, raw, params, kit):
    import shapely
    from shapely.geometry import shape
    model=root/'optimization/prekit_hamilton/recommended'; params.mkdir(parents=True,exist_ok=True)
    with ZipFile(kit) as archive:
        (params/'frozen_definition.csv').write_bytes(archive.read(FROZEN))
    zones={z['zone_id'] for z in rows(params/'frozen_definition.csv')}
    blocks,refs=verified_blocks(root,raw,zones); save(params/'block_counts.csv.gz',blocks)
    source_files=[model/n for n in ('nodes.csv','links.csv','parameters.csv','gateway_nodes.csv')]
    access=root/'optimization/assignment/mixed_calibrated/local_connectors.csv'
    gateway=root/'official_kit/transition_20261128/gateway_crosswalk_v403.csv'
    island_path=root/'optimization/network/island.geojson'
    source_files += [root/'atr_links/nyclion_24d.zip',root/'optimization/network/nj_landfall/extension_geometry.geojson',gateway,access,island_path,kit]
    island=shape(json.loads(island_path.read_bytes())['geometry'])
    nodes={r['node_id']:r for r in rows(model/'nodes.csv')}
    for r in nodes.values():
        x,y=float(r['x_coord']),float(r['y_coord']);r['zone_id']=cell(y,x)
        r['on_manhattan_island']=int(bool(shapely.intersects_xy(island,x,y)))
    save(params/'physical_nodes.csv.gz',sorted(nodes.values(),key=lambda x:x['node_id']))
    roads=list(rows(model/'links.csv')); pars={r['link_id']:r for r in rows(model/'parameters.csv')}
    segments,osm=geometries(root,roads)
    for r in roads:
        key=r['link_id']; par=pars[key]; points=osm.get(key)
        if points is None: points=segments[r['segment_id']]
        a=nodes[r['from_node_id']]; p0,p1=points[0],points[-1];x,y=float(a['x_coord']),float(a['y_coord'])
        if distance(x,y,*p0[:2])>distance(x,y,*p1[:2]):points=points[::-1]
        r['geometry']='LINESTRING ('+', '.join(f'{p[0]:.8f} {p[1]:.8f}' for p in points)+')'
        r.update(par)
    save(params/'physical_links.csv.gz',sorted(roads,key=lambda x:x['link_id']))
    shutil.copyfile(access,params/'legacy_access.csv');shutil.copyfile(gateway,params/'named_gateway_endpoints.csv')
    refs += [dict(path=str(p.relative_to(root)) if p.is_relative_to(root) else p.name,sha256=digest(p),bytes=p.stat().st_size) for p in source_files]
    (params/'network_input_provenance.json').write_text(json.dumps({'inputs':refs,'block_in_frozen':len(blocks)},indent=2)+'\n',encoding='utf-8')


def wkt_line(x1,y1,x2,y2):
    return f'LINESTRING ({x1:.8f} {y1:.8f}, {x2:.8f} {y2:.8f})'


def official_population(path):
    if digest(path) != CENSUS_SHA:
        raise ValueError(f'Unexpected 2020 Census TIGERweb source hash: {path}')
    reply = json.loads(path.read_bytes())
    if reply.get('exceededTransferLimit') or 'error' in reply:
        raise ValueError('Incomplete 2020 Census source')
    blocks = {}
    for feature in reply['features']:
        a = feature['attributes']
        key, pop = a['GEOID'], a['POP100']
        if key in blocks or not re.fullmatch(r'[0-9]{15}', key) or type(pop) is not int or pop < 0:
            raise ValueError(f'Invalid 2020 Census block or population: {key}')
        blocks[key] = (pop, float(a['INTPTLAT']), float(a['INTPTLON']))
    return blocks


def build(params, output, audit, speed_method, population_source=DEFAULT_CENSUS):
    audit.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(params/'frozen_definition.csv',output/'zone_definition.csv')
    definition=sorted(rows(params/'frozen_definition.csv'),key=lambda z:z['zone_id'])
    zone_set={z['zone_id'] for z in definition}
    raw_nodes={r['node_id']:r for r in rows(params/'physical_nodes.csv.gz')}
    numeric={k:i for i,k in enumerate(sorted(raw_nodes),1)}
    # Number the full source inventory before selection. Observation and policy IDs
    # continue to refer to the same physical segments on the macro and full networks.
    all_roads=sorted(rows(params/'physical_links.csv.gz'),key=lambda x:x['link_id'])
    retained=[int(r['link_id']) for r in rows(params/'retained_physical_links.csv')]
    ids=set(retained)
    if len(ids)!=len(retained) or not ids or min(ids)<1 or max(ids)>len(all_roads):
        raise ValueError("Invalid physical-link mask for the motor network")
    # NYCDCP LION segment identities for two named pedestrian crossings.
    # Apply motor access before graph construction, independently of modeled flow.
    pedestrian_crossings = {
        "0315141": "CENTRAL PARK BOW BRIDGE", "0315144": "CENTRAL PARK BOW BRIDGE",
        "0347161": "PEDESTRIAN OVERPASS", "0347164": "PEDESTRIAN OVERPASS",
    }
    excluded = set()
    road_items = []
    seen_directions = set()
    for i, row in enumerate(all_roads, 1):
        if i not in ids:
            continue
        segment = row["segment_id"]
        if segment in pedestrian_crossings:
            if row["street"] != pedestrian_crossings[segment] or row["facility_type"] != "bridge":
                raise ValueError(f"Unexpected source identity for pedestrian crossing {segment}")
            seen_directions.add(row["link_id"])
            excluded.add(i)
        else:
            road_items.append((i, row))
    expected = {segment + "_" + direction for segment in pedestrian_crossings for direction in ("A", "W")}
    if seen_directions != expected:
        raise ValueError("Incomplete pedestrian crossing source directions")
    raw_road=[r for _,r in road_items]
    active_nodes={r[k] for r in raw_road for k in ('from_node_id','to_node_id')}
    # Walk and bike rebuild later from the *complete* raw source; only the auto
    # network exports this reduced vertex inventory.
    raw_nodes={k:v for k,v in raw_nodes.items() if k in active_nodes}
    streets={r[k] for r in raw_road if r['facility_type'] in ('street','alley') for k in ('from_node_id','to_node_id')}
    nodes=[dict(node_id=numeric[k],x_coord=r['x_coord'],y_coord=r['y_coord'],original_node_id=k,node_type='road') for k,r in sorted(raw_nodes.items())]
    total=defaultdict(Counter)
    census = official_population(population_source)
    used = set()
    for r in rows(params/'block_counts.csv.gz'):
        key, zone = r['block_geoid'], r['zone_id']
        if key in used or zone not in zone_set:
            raise ValueError(f'Duplicate or unmapped model block: {key}')
        used.add(key)
        pop, lat, lon = census[key]
        if (pop, lat, lon) != (int(r['population']), float(r['latitude']), float(r['longitude'])):
            raise ValueError(f'Census counts or block location differ between publishers for {key}')
        total[zone]['population'] += pop
        for k in ['households','workers','employment_total']:total[zone][k]+=int(r[k])
    def rounded(v,step):return step*math.floor(v/step+.5)
    sbo_controls=json.loads((params/'sbo_controls.json').read_bytes())['parameters']
    sbo_geometry={j['original_link_id']:j for j in rows(params/'sbo_intersections.csv')}
    links=[]
    for i,r in road_items:
        km=float(r['length_m'])/1000
        src='FHWA_HPMS_App_N_conditional_with_NYSDOT_RIS_FC' if r['ris_objectid'] else 'FHWA_HPMS_base_times_team_facility_factor'
        if speed_method=='posted':
            free_speed=float(r['speed_mph'])*1.609344
            free_source=r['speed_source']+'; posted or class speed as free-flow proxy'
        else:
            free_speed=3600*km/float(r['effective_free_seconds'])
            free_source=r['speed_source']+' + declared network time multiplier'
        # Apply the shared physical-lane scenario before assignment and any closure/capacity policy.
        capacity=float(r['capacity_vph'])
        service_factor=r['scenario_factor']
        shared_alley_design=(r['facility_type']=='alley' and r['source_traffic_direction']=='T'
                             and r['segment_travel_lanes']=='1' and float(r['directional_lane_equivalent'])==0.5)
        if shared_alley_design:
            capacity=600.0*float(r['directional_lane_equivalent'])
            service_factor=capacity/(1900.0*0.92*float(r['directional_lane_equivalent']))
            src='team_planning_assumption_600_vph_shared_equal_directional_split'
        if speed_method=='posted' and r['link_id'] in sbo_geometry:
            g=sbo_geometry[r['link_id']]
            # Exogenous Manhattan grid orientation: N29E avenue axis (green-wave coordinated) vs E-W crosstown
            pts=[tuple(map(float,p.split())) for p in r['geometry'].split('(',1)[1].rstrip(')').split(',')]
            dx=(pts[-1][0]-pts[0][0])*math.cos(math.radians(40.75)); dy=(pts[-1][1]-pts[0][1])
            norm_g=math.hypot(dx,dy)
            align=abs((dx/norm_g)*0.48480962+(dy/norm_g)*0.87461971) if norm_g>1e-12 else 0.0
            is_avenue=(align>=0.70710678)
            delay=sbo_controls[1 if is_avenue else 0]*float(g['exposure'])*min(1,1000*km/120)
            base_seconds=3600*km/max(1,rounded(free_speed,1))
            free_speed=max(15.0,3600*km/(base_seconds+delay))
            if delay>0:
                free_source+='; NYC train-only orientation intersection time, Midtown surface approaches'
        link=dict(link_id=i,from_node_id=numeric[r['from_node_id']],to_node_id=numeric[r['to_node_id']],length_km=km,
                  lanes=max(1,rounded(float(r['directional_lane_equivalent']),1)),free_speed_kph=max(1,rounded(free_speed,1)),
                  facility_type=r['facility_type'],capacity_vph=max(10,rounded(capacity,10)),
                  lanes_source=r['lanes_source'],capacity_source=src,free_speed_source=free_source,
                  is_connector=0,original_link_id=r['link_id'],segment_id=r['segment_id'],street=r['street'],ris_objectid=r['ris_objectid'],
                  posted_or_imputed_mph=r['speed_mph'],directional_lane_equivalent=r['directional_lane_equivalent'],scenario_factor=service_factor,
                  time_multiplier=r['time_multiplier'],geometry=r['geometry'])
        links.append(link)
    gateway=defaultdict(list)
    for r in rows(params/'named_gateway_endpoints.csv'):
        if r['candidate_zone_id']:gateway[r['candidate_zone_id']].append(r)
    local=defaultdict(list)
    for r in rows(params/'legacy_access.csv'):
        key='s2:L13:'+r['s2_l13_token']
        if key in zone_set:local[key].append(r['node_id'])
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components
    compact={k:i for i,k in enumerate(sorted(active_nodes))}
    from_idx=[compact[r['from_node_id']] for r in raw_road]
    to_idx=[compact[r['to_node_id']] for r in raw_road]
    graph=csr_matrix(([1.0]*len(raw_road),(from_idx,to_idx)),shape=(len(compact),len(compact)))
    _,component=connected_components(graph,directed=True,connection="strong")
    largest=Counter(component).most_common(1)[0][0]
    ordinary=[k for k in streets if component[compact[k]]==largest and raw_nodes[k]['on_manhattan_island']=='1']
    if not ordinary:raise ValueError("No local-access streets in the macro network's largest directed component")
    zones=[];connectors=[];usage=Counter();road_link_count=len(links)
    for index,z in enumerate(definition,1):
        key=z['zone_id']; role=z['active_flag']; x,y=float(z['center_lon']),float(z['center_lat']); centroid=90000000+index
        nodes.append(dict(node_id=centroid,x_coord=x,y_coord=y,original_node_id='',node_type='zone_centroid'))
        zones.append(dict(zone_id=key,centroid_node_id=centroid,x_coord=x,y_coord=y,
                          **{k:total[key][k] for k in ['population','households','workers','employment_total']},
                          active_flag=role,parent_zone_id=z['parent_zone_id'],index_token=z['index_token'],solver_zone_id=index,
                          population_source='2020_Census_PL94_block_internal_point',employment_source='2024_LODES_JT01_WAC_block_internal_point'))
        selected={}
        def add(n,d,reason):
            if n not in raw_nodes: raise ValueError(f'Named/selected access node absent from retained roads: {n}')
            selected.setdefault((n,d),set()).add(reason)
        def dist(n):return distance(x,y,float(raw_nodes[n]['x_coord']),float(raw_nodes[n]['y_coord']))
        for g in gateway[key]:
            # For zone connectors outbound means from zone centroid TO the road. At an outside
            # Manhattan landing this connects to an INBOUND physical bridge road, and conversely.
            add(g['node_id'],'outbound' if g['direction']=='inbound' else 'inbound','official_named_gateway_'+g['gateway_name'])
        if role!='external':
            access=[n for n in local[key] if n in ordinary and raw_nodes[n]['zone_id']==key]
            if access: reason='existing_in_cell_street_access'
            else:
                access=sorted((n for n in ordinary if raw_nodes[n]['zone_id']==key),key=lambda n:(dist(n),n))[:4]
                reason='in_cell_street_access'
            if not access and not selected:
                access=sorted(ordinary,key=lambda n:(dist(n),n))[:1]; reason='nearest_manhattan_street_for_shoreline'
            for n in sorted(set(access), key=lambda n:(dist(n),n))[:4]:
                for direction in ('inbound','outbound'):add(n,direction,reason)
        if not selected:raise ValueError(f'No evidenced access for frozen zone {key}')
        rank=Counter()
        for (k,direction),reasons in sorted(selected.items(),key=lambda v:(v[0][1],dist(v[0][0]),v[0][0])):
            rank[direction]+=1; km=dist(k); nx,ny=float(raw_nodes[k]['x_coord']),float(raw_nodes[k]['y_coord'])
            if km<=0:raise ValueError('Coincident explicit connector')
            lid=80000001+len(connectors);a,b=(centroid,numeric[k]) if direction=='outbound' else (numeric[k],centroid)
            reason=' | '.join(sorted(reasons));usage.update(reasons)
            connectors.append(dict(zone_id=key,mode='auto',centroid_node_id=centroid,network_node_id=numeric[k],direction=direction,
                                   length_km=round(km,9),access='connector',connector_link_id=lid,rank=rank[direction],origin_of_connection=reason))
            geometry=wkt_line(x,y,nx,ny) if direction=='outbound' else wkt_line(nx,ny,x,y)
            links.append(dict(link_id=lid,from_node_id=a,to_node_id=b,length_km=round(km,9),lanes=1,free_speed_kph=20,
                              facility_type='connector',capacity_vph=99990,lanes_source='accounting_connector',capacity_source='accounting_connector',
                              free_speed_source='declared_virtual_access_speed',is_connector=1,original_link_id='',segment_id='',street='',ris_objectid='',
                              posted_or_imputed_mph='',directional_lane_equivalent='',scenario_factor='',time_multiplier='',geometry=geometry))
    from params.network_inputs.series_apply import apply
    links,nodes=apply(links,nodes,params,connectors,excluded)
    # The W 39 St public parking ramp admits garage customers. A parking
    # arrival ends here; the adjacent original portal stays in the road graph.
    # This household through-trip model has no separate garage demand layer.
    entry = next(link for link in links if link["original_link_id"] == "0143811_W")
    if (entry["segment_id"], entry["street"], int(entry["link_id"])) != (
        "0143811", "PATH BUS TRML ENTRANCE W 39 ST", 7150
    ):
        raise ValueError("Unexpected Port Authority customer parking ramp identity")
    portal = next(node for node in nodes if node["node_id"] == entry["to_node_id"])
    if portal["original_node_id"] != "0094413":
        raise ValueError("Customer garage entry no longer ends at the registered portal")
    parking_terminal = 70007150
    if any(node["node_id"] == parking_terminal for node in nodes):
        raise ValueError("Dedicated parking terminal node ID collides with an existing node")
    nodes.append(dict(node_id=parking_terminal, x_coord=portal["x_coord"],
                      y_coord=portal["y_coord"], original_node_id="", node_type="parking_terminal"))
    entry["to_node_id"] = parking_terminal
    # Counterfactual access connectors only. No registered physical road is reclassified.
    proto=next(e for e in links if int(e['is_connector']))
    for r in rows(params/'connector_plan.csv'):
        c,n=int(r['centroid']),int(r['road'])
        outbound=r['direction']=='outbound'
        a,b=(c,n) if outbound else (n,c)
        km=float(r['km']);lid=80000001+len(connectors)
        coords=[float(r[k]) for k in (('cx','cy','x','y') if outbound else ('x','y','cx','cy'))]
        links.append(dict(proto,link_id=lid,from_node_id=a,to_node_id=b,length_km=km,geometry=wkt_line(*coords)))
        rank=1+sum(v['zone_id']==r['zone_id'] and v['direction']==r['direction'] for v in connectors)
        connectors.append(dict(zone_id=r['zone_id'],mode='auto',centroid_node_id=c,network_node_id=n,direction=r['direction'],length_km=km,access='connector',connector_link_id=lid,rank=rank,origin_of_connection='counterfactual_nearest_same_bank_external'))
    road_link_count=sum(not int(r['is_connector']) for r in links)
    save(output/'zone.csv',zones);save(output/'node.csv.gz',nodes);save(output/'link.csv.gz',links);save(output/'zone_connector.csv',connectors)
    save(audit/'network_node_crosswalk.csv',({'original_node_id':x['original_node_id'],'node_id':x['node_id']} for x in nodes if x['original_node_id']))
    save(audit/'network_link_crosswalk.csv',({'original_link_id':x['original_link_id'],'link_id':x['link_id']} for x in links if x['original_link_id']))
    report={'speed_method':speed_method,'population_source_sha256':CENSUS_SHA,'population_blocks_used':len(used),'n_zones':len(zones),'n_physical_nodes':len(raw_nodes),'n_physical_links':road_link_count,'n_directed_connector_links':len(connectors),
            'role_counts':dict(Counter(z['active_flag'] for z in zones)),'total_population_employment_all_cells':{k:sum(z[k] for z in zones) for k in ('population','households','workers','employment_total')},
            'access_reasons':dict(usage),'max_access_km':max(c['length_km'] for c in connectors),'model_file_sha256':{n:digest(output/n) for n in ('zone_definition.csv','zone.csv','zone_connector.csv','node.csv.gz','link.csv.gz')}}
    report.update(full_source_physical_links=len(all_roads), retained_original_motor_ids=len(ids),
                  largest_macro_road_scc_nodes=int(sum(component==largest)),source_mask_sha256=digest(params/'retained_physical_links.csv'))
    (audit/'network_build_report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps(report,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare',action='store_true',help='Extract portable model inputs from the original team project and source data')
    parser.add_argument('--source-root',type=Path,default=ROOT)
    parser.add_argument('--raw',type=Path,default=HERE/'network_raw')
    parser.add_argument('--kit',type=Path,default=ROOT/'official_kit/OpenCity_StarterKit_4.0.3.zip')
    parser.add_argument('--params',type=Path,default=DEFAULT_PARAMS)
    parser.add_argument('--model-dir',type=Path,default=DEFAULT_MODEL)
    parser.add_argument('--population-source',type=Path,default=DEFAULT_CENSUS,help='Pinned 2020 US Census TIGERweb raw response containing block totals and internal points')
    parser.add_argument('--audit-dir',type=Path,default=DEFAULT_AUDIT)
    parser.add_argument('--speed-method',choices=['posted','calibrated'],default='posted',help='posted/class free-speed proxy or prior calibrated effective time')
    a=parser.parse_args()
    if a.prepare:prepare(a.source_root,a.raw,a.params,a.kit)
    build(a.params,a.model_dir,a.audit_dir,a.speed_method,a.population_source)
