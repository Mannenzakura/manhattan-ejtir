"""Assemble the island and Hudson geometry from public regional snapshots and two immutable edits."""
from __future__ import annotations
import argparse,csv,gzip,json
from pathlib import Path
from xml.etree import ElementTree as ET
from shapely import wkt
from shapely.geometry import LineString,Point,shape,mapping
from shapely.ops import polygonize_full,unary_union,transform,substring
from pyproj import Transformer

WAYS={
    'gwb_inbound':[8028082,49032026],'gwb_outbound':[9702602,49036344],
    'holland_inbound':[22927390,415882710],'holland_outbound':[46613913,415877358],
    'lincoln_inbound':[22701977,8028096,60325668],'lincoln_outbound':[320888292,60325671,8028104],
    'lincoln_south_exit':[1201839361,1088327051,46492010,954552256,542256188]}
def assemble(city,save_modal):
    d=city/'pipeline/params/stable_geography'
    parts={}
    for key in ('nj261101','ny261101'):
        with gzip.open(d/(key+'.json.gz'),'rt',encoding='utf8') as stream:
            for e in json.load(stream)['elements']:parts[e['type'],e['id']]=e
    source={x['source']:x for x in json.loads((city/'pipeline/params/evidence_source_recipe.json').read_bytes())}
    patched=[]
    for entry in json.loads((d/'minute_targets.json').read_bytes()):
        targets={(kind,int(i),int(v)) for kind,i,v in entry['targets']}; found=set()
        raw=city/source['osm_geo_minute_'+str(entry['seq'])]['carried_as']
        with gzip.open(raw,'rb') as stream:
            for op in ET.parse(stream).getroot():
                for el in op:
                    kind,i,v=el.tag,int(el.get('id')),int(el.get('version'))
                    if (kind,i,v) not in targets:continue
                    if kind=='node':new=dict(type=kind,id=i,version=v,lon=float(el.get('lon')),lat=float(el.get('lat')))
                    elif kind=='way':new=dict(type=kind,id=i,version=v,nodes=[int(n.get('ref')) for n in el.findall('nd')],tags={a.get('k'):a.get('v') for a in el.findall('tag')})
                    else:raise ValueError(kind)
                    parts[kind,i]=new;found.add((kind,i,v))
        assert found==targets
        patched.extend(sorted(found))
    def xy(ref):
        n=parts['node',ref];return n['lon'],n['lat']
    rel=parts['relation',3954665]
    polygons={}
    for role in ('outer','inner'):
        lines=[LineString([xy(n) for n in parts['way',m['ref']]['nodes']]) for m in rel['members'] if m['role']==role and m['type']=='way']
        poly,c,dangle,invalid=polygonize_full(lines)
        assert c.is_empty and dangle.is_empty and invalid.is_empty
        polygons[role]=unary_union(poly.geoms)
    island=polygons['outer'].difference(polygons['inner'])
    assert island.is_valid
    project=Transformer.from_crs(4326,32618,always_xy=True).transform
    output=dict(reference_relation=rel['id'],relation_version=rel['version'],area_m2=transform(project,island).area,patched=patched,links=[])
    nodes_dir=city/'pipeline/params/network_inputs'
    with gzip.open(nodes_dir/'physical_nodes.csv.gz','rt',encoding='utf-8-sig') as stream:
        nodes={r['node_id']:r for r in csv.DictReader(stream)}
    def pt(n):
        row=nodes[n]
        return Point(*project(float(row['x_coord']),float(row['y_coord'])))
    with gzip.open(nodes_dir/'physical_links.csv.gz','rt',encoding='utf-8-sig') as stream:
        submitted={r['link_id']:r for r in csv.DictReader(stream) if r['link_id'].startswith('osm_nj_')}
    for name,ids in WAYS.items():
        k='osm_nj_'+name+'_W';row=submitted[k];left,right=row['from_node_id'],row['to_node_id']
        segment=[]
        for wid in ids:
            w=parts['way',wid];vs=w['nodes'];tags=w['tags'];assert tags.get('oneway')=='yes'
            if name!='lincoln_south_exit':
                assert int(tags['lanes'])==int(float(row['directional_lane_equivalent']))
                assert tags['maxspeed']==str(int(float(row['posted_speed_mph'])))+' mph'
            if segment:assert segment[-1]==vs[0]
            segment.extend(vs[1:] if segment else vs)
        line=LineString([project(*xy(n)) for n in segment])
        a,b=pt(left),pt(right)
        if name=='lincoln_south_exit':
            assert line.distance(a)<20 and line.distance(b)<5
            cut=substring(line,line.project(a),line.project(b))
            geom=LineString([a.coords[0],*cut.coords,b.coords[0]])
            for (kind,_),r in parts.items():
                if kind!='relation' or r['tags'].get('type')!='restriction':continue
                members={m['role']:m['ref'] for m in r['members']}
                for s,t in zip(ids,ids[1:]):
                    if s==members.get('from'):
                        rule=r['tags'].get('restriction','')
                        if rule.startswith('no_'):assert t!=members.get('to')
                        if rule.startswith('only_'):assert t==members.get('to')
        elif name.endswith('inbound'):
            assert left=='osm_'+str(segment[0]) and line.distance(b)<20
            cut=substring(line,0,line.project(b));geom=LineString([*cut.coords,b.coords[0]])
        else:
            assert right=='osm_'+str(segment[-1]) and line.distance(a)<20
            cut=substring(line,line.project(a),line.length);geom=LineString([a.coords[0],*cut.coords])
        model=transform(project,wkt.loads(row['geometry']))
        dist=model.hausdorff_distance(geom)
        assert dist<0.003 and abs(geom.length-float(row['length_m']))<0.002,(k,dist,geom.length,row['length_m'])
        output['links'].append(dict(id=k,way_ids=ids,length_m=geom.length,model_length_m=float(row['length_m']),hausdorff_m=dist))
    if save_modal:
        target=city/'pipeline/params/modal_inputs/island.json'
        doc=dict(source='Derived from dated Geofabrik archive, OpenStreetMap relation 3954665; original open ways assembled with inner holes.',licence='OpenStreetMap contributors, ODbL 1.0',geometry=mapping(island))
        target.write_text(json.dumps(doc,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8',newline='\n')
    return output
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--city',type=Path,required=True);p.add_argument('--install-island',action='store_true');a=p.parse_args()
    report=assemble(a.city,a.install_island)
    target=a.city/'evidence/static_geometry.json'
    target.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8',newline='\n')
    print(f"Verified {len(report['links'])} Hudson geometries and island relation v{report['relation_version']}")
