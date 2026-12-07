"""Create contiguous homogeneous arterial chains. The map includes all original inventory units."""
from pathlib import Path
import collections,csv,gzip,json,sys
import numpy as np,pandas as pd
from series_apply import coordinates
H=Path(__file__).resolve().parent
def build(model,inputs,classes,out):
    df=pd.read_csv(model/'link.csv',keep_default_na=False,low_memory=False,dtype={'segment_id':str,'original_link_id':str})
    roads={int(r['link_id']):r for r in df[df.is_connector.eq(0)].to_dict('records')}
    cls=pd.read_csv(classes,usecols=['segment_id','state_class','lion_road_type'],dtype=str,keep_default_na=False).set_index('segment_id').to_dict('index')
    protect=set(pd.read_csv(inputs/'protected_ids.csv.gz').link_id)
    block=set(pd.read_csv(model/'zone_connector.csv').network_node_id)
    for k in protect:
        row=roads[k];block.update((row['from_node_id'],row['to_node_id']))
    adj=collections.defaultdict(set);ins=collections.defaultdict(lambda:collections.defaultdict(list));outs=collections.defaultdict(lambda:collections.defaultdict(list))
    points={k:coordinates(r) for k,r in roads.items()}
    for k,r in roads.items():
        u,v=r['from_node_id'],r['to_node_id']
        adj[u].add(v);adj[v].add(u);ins[v][u].append(k);outs[u][v].append(k)
    same=('facility_type','lanes','free_speed_kph','capacity_vph','lanes_source','capacity_source','free_speed_source','street','posted_or_imputed_mph','directional_lane_equivalent')
    def comparable(k,h):
        a,b=roads[k],roads[h]
        return all(a[c]==b[c] for c in same) and str(a['street']).strip() and cls[a['segment_id']]==cls[b['segment_id']] and points[k][-1]==points[h][0]
    succ={};pred={}
    corridor_nodes=0
    for n,near in sorted(adj.items()):
        if n in block or len(near)!=2:continue
        a,b=sorted(near)
        arcs=[(ins[n].get(x,[]),outs[n].get(y,[])) for x,y in [(a,b),(b,a)]]
        if any(len(x)!=len(y) or len(x)>1 for x,y in arcs):continue
        pairs=[(x[0],y[0]) for x,y in arcs if x]
        if not pairs or not all(comparable(k,h) for k,h in pairs):continue
        corridor_nodes+=1
        for k,h in pairs:succ[k]=h;pred[h]=k
    groups={};visited=set()
    for k in sorted(roads):
        if k in pred:continue
        chain=[k];v=k
        while v in succ:
            v=succ[v];assert v not in chain;chain.append(v)
        if len(chain)>1 and roads[k]['from_node_id']!=roads[chain[-1]]['to_node_id']:
            groups[30000+min(chain)]=chain;visited.update(chain)
    rec=[]
    for k,chain in sorted(groups.items()):
        start=0.;tot=sum(roads[h]['length_km'] for h in chain)
        for i,h in enumerate(chain,1):
            q=roads[h];l=q['length_km'];rec.append(dict(macro_id=k,sequence=i,member=h,source_id=q['original_link_id'],start_km=round(start,9),end_km=round(start+l,9),length_share=l/tot,member_free_min=60*l/q['free_speed_kph'],capacity_vph=q['capacity_vph'],lanes=q['lanes']))
            start+=l
    for h,r in sorted(roads.items()):
        if h in visited:continue
        l=r['length_km'];rec.append(dict(macro_id=h,sequence=1,member=h,source_id=r['original_link_id'],start_km=0.,end_km=l,length_share=1.,member_free_min=60*l/r['free_speed_kph'],capacity_vph=r['capacity_vph'],lanes=r['lanes']))
    rows=pd.DataFrame(rec);assert rows.member.is_unique and len(rows)==len(roads)
    assert set(rows.loc[rows.member.isin(protect),'macro_id'])==protect
    opts={'method':'gzip','mtime':0}
    rows.to_csv(out/'all_arc_members.csv.gz',index=False,compression=opts,lineterminator='\n')
    g=rows[rows.macro_id>=30000]
    g[['macro_id','sequence','member']].to_csv(out/'series_mapping.csv.gz',index=False,compression=opts,lineterminator='\n')
    met=dict(source_directional_roads=len(roads),series_count=len(groups),contracted_member_directions=len(visited),homogeneous_passive_nodes=corridor_nodes,total_macro_directions=rows.macro_id.nunique(),observed_raw_directions=len(protect),retained_singletons=len(roads)-len(visited),longest_chain=max(map(len,groups.values())),protected_locations_all_uncontracted=True)
    (out/'series_inventory.json').write_text(json.dumps(met,indent=2));print(met)
if __name__=='__main__':
    if len(sys.argv)>1:
        build(*map(Path,sys.argv[1:]))
    else:
        model=Path((H/'output_segments/latest.txt').read_text(encoding='utf8'))
        build(model,H/'inputs',H/'staged/manhattan/review/sprint5_backbone/function_by_segment.csv.gz',H/'trial')

