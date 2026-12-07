"""Merge only predeclared passive homogeneous through chains, after access nodes have been constructed."""
import csv,gzip,collections,math
def coordinates(row):
    s=row['geometry'].strip()
    if not s.startswith('LINESTRING (') or not s.endswith(')'):raise ValueError('Expected LION line geometry')
    return [tuple(map(float,x.strip().split())) for x in s[s.index('(')+1:-1].split(',')]
def apply(links,nodes,params,connectors,excluded=frozenset()):
    groups=collections.defaultdict(list)
    with gzip.open(params/'series_mapping.csv.gz','rt',encoding='utf8',newline='') as f:
        for r in csv.DictReader(f):
            groups[int(r['macro_id'])].append((int(r['sequence']),int(r['member'])))
    byid={int(r['link_id']):r for r in links};drop=set();new=[]
    access={int(c['network_node_id']) for c in connectors}
    for k,group in sorted(groups.items()):
        assert k not in byid
        seq=[i for _,i in sorted(group)]
        if excluded.intersection(seq):
            if not excluded.issuperset(seq):
                raise ValueError(f"Partial motor-access closure of series {k}")
            continue
        members=[byid[i] for i in seq]
        if drop.intersection(seq):raise ValueError('Overlapping chains')
        drop.update(seq)
        fields=['lanes','capacity_vph','free_speed_kph','facility_type','street','capacity_source','lanes_source','free_speed_source','directional_lane_equivalent','posted_or_imputed_mph']
        for field in fields:
            if len({str(x[field]) for x in members})!=1:raise ValueError((k,field))
        coords=coordinates(members[0])
        for x,y in zip(members,members[1:]):
            if x['to_node_id']!=y['from_node_id'] or int(x['to_node_id']) in access:raise ValueError('Nonpassive vertex or connector')
            g=coordinates(y)
            if coords[-1]!=g[0]:raise ValueError('Noncontiguous source geometry')
            coords.extend(g[1:])
        if members[0]['from_node_id']==members[-1]['to_node_id']:raise ValueError('Closed chain')
        r=dict(members[0]);r.update(link_id=k,to_node_id=members[-1]['to_node_id'],length_km=round(sum(float(a['length_km']) for a in members),9),geometry='LINESTRING ('+', '.join(f'{x:.8f} {y:.8f}' for x,y in coords)+')',original_link_id=f'SERIES_{k}',segment_id='',ris_objectid='',time_multiplier='',scenario_factor='')
        new.append(r)
    stable=[r for r in links if int(r['link_id']) not in drop]
    all_links=sorted(stable+new,key=lambda r:int(r['link_id']))
    used={int(r[n]) for r in all_links for n in ('from_node_id','to_node_id')}
    kept_nodes=[r for r in nodes if int(r['node_id']) in used]
    return all_links,kept_nodes

