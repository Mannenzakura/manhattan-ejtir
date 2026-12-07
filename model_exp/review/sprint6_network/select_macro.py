"""Reconstruct the directional arterial network from source classes and unweighted site identifiers."""
from pathlib import Path
import argparse,csv,collections,heapq,hashlib,json
import pandas as pd,numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

def run(city,inputs,out):
    out.mkdir(parents=True,exist_ok=True)
    src=city/'pipeline/params/network_inputs'
    old=pd.read_csv(inputs/'parent_directions.csv.gz').link_id.astype(int)
    protected=set(pd.read_csv(inputs/'protected_ids.csv.gz').link_id.astype(int))
    z=pd.read_csv(inputs/'parent_access.csv.gz')
    assert len(old)==15700 and z.zone_id.nunique()==90
    raw=pd.read_csv(src/'physical_links.csv.gz',usecols=['link_id','segment_id','from_node_id','to_node_id','length_m'],dtype=str).sort_values('link_id').reset_index(drop=True).rename(columns={'link_id':'raw_id'})
    raw['link_id']=np.arange(1,len(raw)+1)
    raw.segment_id=raw.segment_id.str.zfill(7)
    nodes=sorted(pd.read_csv(src/'physical_nodes.csv.gz',usecols=['node_id'],dtype=str).node_id)
    numeric={n:i for i,n in enumerate(nodes,1)}
    raw.from_node_id=raw.from_node_id.map(numeric)
    raw.to_node_id=raw.to_node_id.map(numeric)
    cls=pd.read_csv(city/'review/sprint5_backbone/function_by_segment.csv.gz',usecols=['segment_id','state_class','lion_road_type'],dtype=str,keep_default_na=False)
    frame=raw[raw.link_id.isin(old)].merge(cls,on='segment_id',validate='many_to_one')
    assert set(frame.link_id)==set(old) and protected<=set(old)
    state=set(frame[frame.state_class.isin(['11','12','14','16'])].link_id)
    facility=set(frame[frame.lion_road_type.map(lambda x:bool({'2','3','4','9'}.intersection(x.split('|'))))].link_id)
    core=state|facility|protected
    src_edges=list(frame[['link_id','from_node_id','to_node_id','length_m']].itertuples(index=False,name=None))
    coords={v:i for i,v in enumerate(sorted(set(frame.from_node_id)|set(frame.to_node_id)))}
    edges=[(int(k),int(u),int(v),max(1,round(float(m)*1000))) for k,u,v,m in src_edges]
    adj=collections.defaultdict(list);rev=collections.defaultdict(list)
    for k,u,v,m in edges:
        adj[u].append((v,k,m));rev[v].append((u,k,m))
    def largest(mask):
        pairs=[(coords[u],coords[v]) for k,u,v,m in edges if k in mask]
        a,b=zip(*pairs)
        mat=csr_matrix((np.ones(len(pairs)),(a,b)),shape=(len(coords),len(coords)))
        _,labels=connected_components(mat,directed=True,connection='strong')
        label=int(np.bincount(labels).argmax())
        return {v for v,i in coords.items() if labels[i]==label}
    seed=largest(core);parent=largest(set(old));assert seed<=parent
    def trees(graph):
        dist={n:(0,0) for n in seed};parent_ptr={};queue=[(0,0,n) for n in seed];heapq.heapify(queue)
        while queue:
            extra,d,u=heapq.heappop(queue)
            if (extra,d)!=dist[u]:continue
            for v,k,w in sorted(graph[u]):
                pair=(extra+(0 if k in core else w),d+w)
                if pair<dist.get(v,(np.inf,np.inf)):
                    parent_ptr[v]=(u,k);dist[v]=pair;heapq.heappush(queue,(*pair,v))
        return parent_ptr
    required=set(z.network_node_id)|{n for k,u,v,m in edges if k in core for n in (u,v)}
    selected=set(core)
    for graph in (adj,rev):
        pointers=trees(graph)
        for node in sorted(required):
            while node in pointers:
                node,k=pointers[node]
                selected.add(k)
    assert (required&parent)<=largest(selected)
    def reason(k):
        if k in state:return 'state principal/minor arterial'
        if k in facility:return 'city highway/bridge/tunnel/ramp'
        if k in protected:return 'protected directed evidence location'
        if k in selected:return 'directionally required access or continuity'
        return 'outside hierarchy and not required for access'
    frame['reason']=frame.link_id.map(reason)
    frame['retained']=frame.link_id.isin(selected).astype(int)
    frame.sort_values('link_id').to_csv(out/'inventory_disposition.csv',index=False)
    pd.DataFrame({'link_id':sorted(selected)}).to_csv(out/'retained_physical_links.csv',index=False,lineterminator='\n')
    metrics=dict(parent_edges=len(old),retained_edges=len(selected),state_arterial_directions=len(state),facility_directions=len(facility),mandatory_union=len(core),state_facility_union=len(state|facility),protected_directions=len(protected),access_or_continuity=len(selected-core),positive_state_local_retained=int(((frame.state_class=='19') & frame.retained.astype(bool)).sum()),positive_state_local_removed=int(((frame.state_class=='19') & ~frame.retained.astype(bool)).sum()),reason_counts=frame.reason.value_counts().to_dict())
    (out/'hierarchy.json').write_text(json.dumps(metrics,indent=2)+'\n',encoding='utf8')
    print(metrics)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--city',type=Path,required=True);p.add_argument('--inputs',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();run(a.city,a.inputs,a.out)

