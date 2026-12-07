"""Create and certify the directed macro backbone from physical geometry and observation IDs only."""
from pathlib import Path
import argparse,collections,heapq,json,hashlib
import pandas as pd,numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(city,classfile,evidence,out,zone_access=None):
    out.mkdir(exist_ok=True,parents=True)
    # Recreate the complete source graph from model INPUTS, so this audit also
    # works in a shipped macro model whose OUTPUT graph is already pruned.
    physical=city/'pipeline/params/network_inputs'
    keys=sorted(pd.read_csv(physical/'physical_nodes.csv.gz',usecols=['node_id'],dtype=str).node_id)
    numeric={k:i for i,k in enumerate(keys,1)}
    rd=pd.read_csv(physical/'physical_links.csv.gz',usecols=['link_id','from_node_id','to_node_id','length_m','segment_id'],dtype=str).sort_values('link_id').reset_index(drop=True).rename(columns={'link_id':'original_link_id'})
    rd['link_id']=np.arange(1,len(rd)+1)
    rd['from_node_id']=rd.from_node_id.map(numeric);rd['to_node_id']=rd.to_node_id.map(numeric)
    rd['length_km']=rd.pop('length_m').astype(float)/1000
    rd.segment_id=rd.segment_id.str.zfill(7)
    assert rd.from_node_id.notna().all() and rd.to_node_id.notna().all() and rd.original_link_id.is_unique
    cl=pd.read_csv(classfile,dtype={'segment_id':str},keep_default_na=False);roads=rd.merge(cl,on='segment_id',how='left',validate='many_to_one');assert len(roads)==len(rd) and roads.basis.notna().all()
    zone_access=zone_access or (city/'model/zone_connector.csv')
    z=pd.read_csv(zone_access);assert z.zone_id.nunique()==90
    records=pd.read_csv(evidence,usecols=['link_id','original_link_id','from_node_id','to_node_id','evidence_rows'])
    rp=rd.set_index('link_id').loc[records.link_id];assert list(rp.original_link_id)==list(records.original_link_id)
    byseg=rd.groupby('segment_id').link_id.agg(set).to_dict();mapping=dict(zip(rd.link_id,rd.segment_id));e_rows={r.link_id:r.evidence_rows for r in records.itertuples()}
    chosen={r.link_id:r.basis for r in roads.itertuples() if r.keep_by_function}
    def add(k,reason):
        for n in byseg[mapping[k]]:
            if n not in chosen:chosen[n]=reason
    for k in sorted(e_rows):add(k,'observed segment and legal reverse')
    # The legacy manual counter matching reconstructs cross-street names at both junctions.
    # Retain its actual adjacent junction arms, independently of the measured levels.
    cuts=records[records.evidence_rows.str.contains('link_volume')]
    arms=set(cuts.from_node_id)|set(cuts.to_node_id)
    for k in rd[rd.from_node_id.isin(arms)|rd.to_node_id.isin(arms)].link_id:add(k,'counter cross-street identification')
    base_chosen=frozenset(chosen)
    ends=sorted(set(rd.from_node_id)|set(rd.to_node_id));ix={x:i for i,x in enumerate(ends)}
    edges=[(r.from_node_id,r.to_node_id,r.link_id,max(0.001,round(r.length_km*1000,3))) for r in rd.itertuples()];adj=collections.defaultdict(list);rev=collections.defaultdict(list)
    for u,v,k,m in edges:
        adj[u].append((v,k,m));rev[v].append((u,k,m))
    def scc(edges):
        seg=[(ix[u],ix[v]) for u,v in edges];a,b=zip(*seg);mat=csr_matrix((np.ones(len(seg)),(a,b)),shape=(len(ends),len(ends)))
        _,lab=connected_components(mat,directed=True,connection='strong')
        common=collections.Counter(lab).most_common(1)[0][0]
        return {n for i,n in enumerate(ends) if lab[i]==common}
    largest=scc([(u,v) for u,v,k,m in edges if k in chosen]);full_scc=scc([(u,v) for u,v,k,m in edges]);assert largest<=full_scc
    required= set(z.network_node_id)|{n for u,v,k,m in edges if k in chosen for n in (u,v)}
    access=set(z.network_node_id)
    def trees(graph):
        # Minimize extra retained physical meters, then total path meters. Multiple entrances
        # to the arterial SCC are treated equally; ties break deterministically on node IDs.
        distances={n:(0.,0.) for n in largest};q=[(0.,0.,n) for n in largest];heapq.heapify(q);prev={}
        while q:
            added,total,u=heapq.heappop(q)
            if (added,total)!=distances[u]:continue
            for v,k,met in graph[u]:
                c=(added+(0 if k in base_chosen else met),total+met)
                if c<distances.get(v,(float('inf'),float('inf'))):
                    distances[v]=c;prev[v]=(u,k);heapq.heappush(q,(*c,v))
        return distances,prev
    forward,source=trees(adj);backward,sink=trees(rev)
    for label,dist,tree in [('outward',forward,source),('inward',backward,sink)]:
        for n in sorted(required):
            while n in tree:
                old,k=tree[n];add(k,'shortest additional road length for directed interface access');n=old
    used=rd[rd.link_id.isin(chosen)];after=scc(list(zip(used.from_node_id,used.to_node_id)))
    cert=(required&full_scc)<=after
    assert cert and set(e_rows)<=set(chosen)
    def reach(graph,start,keep):
        seen=set(start);q=list(start)
        while q:
            n=q.pop()
            for v,k,_ in graph[n]:
                if k in keep and v not in seen:seen.add(v);q.append(v)
        return seen
    # Each pair uses origin's outbound and destination's inbound connectors without
    # any intermediate centroid node. The separate connectors are not edges of this graph.
    series=[]
    inz={o:set(h.network_node_id) for o,h in z[z.direction.eq('inbound')].groupby('zone_id')};outz={o:set(h.network_node_id) for o,h in z[z.direction.eq('outbound')].groupby('zone_id')}
    for o in sorted(outz):
        vis=reach(adj,outz[o],chosen)
        for d in sorted(inz):series.append((o,d,bool(inz[d]&vis)))
    assert sum(x[2] for x in series)==8100,len(series)
    pd.DataFrame(series,columns=['origin_zone_id','destination_zone_id','reachable_no_through_centroid']).to_csv(out/'zone_reachability.csv',index=False)
    base=roads.copy();base['retained']=base.link_id.isin(chosen).astype(int);base['reason']=base.link_id.map(chosen).fillna('outside functional hierarchy and unnecessary for access/protection')
    base.sort_values('link_id').to_csv(out/'road_disposition.csv',index=False,lineterminator='\n')
    keep=base[base.retained==1].sort_values('link_id')
    keep[['link_id']].to_csv(out/'retained_physical_links.csv',index=False,lineterminator='\n')
    keep[['link_id','original_link_id','segment_id','from_node_id','to_node_id','reason']].to_csv(out/'retained_design.csv',index=False,lineterminator='\n')
    record=dict(input_physical_directional=len(base),selected_directional=len(keep),removed=len(base)-len(keep),distinct_segments=int(keep.segment_id.nunique()),ordered_reason_counts=keep.reason.value_counts().to_dict(),state_class_all=roads.state_class.value_counts().to_dict(),state_class_retained=keep.state_class.value_counts().to_dict(),protected_directions=len(e_rows),protected_nodes=len(set(records.from_node_id)|set(records.to_node_id)),protected_all=bool(set(e_rows)<=set(chosen)),zones=len(inz),connectors=len(z),access_nodes=len(access),all_reachable_pairs=sum(int(x[2]) for x in series),original_largest_physical_SCC_nodes=len(full_scc),seed_backbone_SCC_nodes=len(largest),retained_largest_physical_SCC_nodes=len(after),selected_required_nodes_original_outside_SCC=sorted(required-full_scc),retained_required_in_baseline_SCC_all_strong=cert,gateway_access_nodes_original_outside_SCC=sorted(access-full_scc),fixed_definition='Observed and functional road segment directions retained together. Minimize added metric road length for access; never read lane attributes, observation magnitudes or assigned flow.',source_hashes=dict(evidence=sha(evidence),functional_crosswalk=sha(classfile),zone_access=sha(city/'model/zone_connector.csv')),selected_file_sha256=sha(out/'retained_physical_links.csv'))
    record['source_hashes']['zone_access']=sha(zone_access)
    (out/'macro_design.json').write_text(json.dumps(record,indent=2))
    print({k:v for k,v in record.items() if not isinstance(v,(list,dict))},flush=True)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--city',type=Path,required=True);a.add_argument('--classes',type=Path,required=True);a.add_argument('--evidence',type=Path,required=True);a.add_argument('--zone-access',type=Path);a.add_argument('--out',type=Path,required=True);x=a.parse_args();run(x.city,x.classes,x.evidence,x.out,x.zone_access)

