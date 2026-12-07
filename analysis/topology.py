"""Geometry-only design. Reads nodes, links, zones and the original endpoint register."""
from pathlib import Path
from collections import defaultdict
import gzip,csv,math,sys,json
R=Path(__file__).resolve().parents[1]
def rows(p):return list(csv.DictReader(p.open(encoding='utf-8-sig')))
def save(p,rr):
 with p.open('w',newline='',encoding='utf8') as f:
  w=csv.DictWriter(f,fieldnames=rr[0]);w.writeheader();w.writerows(rr)
def analyze(bundle,design=False):
 m=bundle/'model';edges=rows(m/'link.csv');zones=rows(m/'zone.csv');nodes=rows(m/'node.csv')
 byraw={n['original_node_id']:int(n['node_id']) for n in nodes if n['original_node_id']}
 register=rows(bundle/'pipeline/params/network_inputs/named_gateway_endpoints.csv')
 coord={int(n['node_id']):(float(n['x_coord']),float(n['y_coord'])) for n in nodes}
 zone={z['zone_id']:int(z['centroid_node_id']) for z in zones};core={zone[z['zone_id']] for z in zones if z['active_flag']=='core'}
 cent=set(zone.values());g=defaultdict(set);rev=defaultdict(set)
 for e in edges:
  a,b=map(int,[e['from_node_id'],e['to_node_id']]);g[a].add(b);rev[b].add(a)
 def reach(start,graph):
  seen={start};stack=[start]
  while stack:
   a=stack.pop()
   for b in graph[a]-seen:
    seen.add(b)
    if b not in cent:stack.append(b)
  return seen
 upstream=defaultdict(set);downstream=defaultdict(set);pairs=0
 for c in cent:
  seen=reach(c,g);pairs+=len(seen&cent)
  for n in seen:upstream[n].add(c)
  for n in reach(c,rev):downstream[n].add(c)
 ext=defaultdict(set)
 for r in register:
  if r['official_role']=='external':ext[r['region']].add(zone[r['official_zone_id']])
 rawedge={e['original_link_id']:e for e in edges}; audit=[];plan=[]
 inputs=bundle/'pipeline/params/network_inputs'
 with gzip.open(inputs/'physical_links.csv.gz','rt') as f:rawids={s:i for i,s in enumerate(sorted(r['link_id'] for r in csv.DictReader(f)),1)}
 with gzip.open(inputs/'series_mapping.csv.gz','rt') as f:merged={int(r['member']):r['macro_id'] for r in csv.DictReader(f)}
 model_ids={e['link_id']:e for e in edges}

 for r in register:
  if not r['node_id']:continue  # unsupported direction recorded in immutable endpoint register
  n=byraw[r['node_id']]; outbound=r['direction']=='outbound'
  e=rawedge.get(r['facility_link_id']) or model_ids.get(merged.get(rawids.get(r['facility_link_id']))); a=int(e['from_node_id']) if e else n;b=int(e['to_node_id']) if e else n
  # For a landing the terminal is reached AFTER the outbound crossing or BEFORE an inbound crossing.
  up,dn=upstream[a],downstream[b]
  cores=(up if outbound else dn)&core
  far=(downstream[n] if outbound else upstream[n])&ext[r['region']]
  audit.append(dict(name=r['gateway_name'],region=r['region'],direction=r['direction'],landing=n,link_id=e['link_id'] if e else '',core_count=len(cores),external_count=len(far),external_available=len(ext[r['region']]),external_ids=';'.join(str(i-90000000) for i in sorted(far)),all_same_bank_external=int(far==ext[r['region']]),full=int(cores==core and bool(far)),endpoint_proxy=int(e is None)))
  if not far and ext[r['region']]:
   x,y=coord[n]
   def dist(c):
    u,v=coord[c];return math.hypot((u-x)*84.3,(v-y)*111.2)
   c=min(ext[r['region']],key=lambda k:(dist(k),k))
   plan.append(dict(road=n,centroid=c,zone_id=next(k for k,v in zone.items() if v==c),direction='inbound' if outbound else 'outbound',km=round(dist(c),9),x=x,y=y,cx=coord[c][0],cy=coord[c][1]))
 tag='baseline' if design else 'fixed'
 save(R/'analysis'/('gateway_connectivity_audit.csv' if design else 'gateway_connectivity_fixed.csv'),audit)
 inventory=[dict(link_id=e['link_id'],street=e['street'],facility=e['facility_type'],upstream_core=len(upstream[int(e['from_node_id'])]&core),downstream_core=len(downstream[int(e['to_node_id'])]&core),upstream_external=len(upstream[int(e['from_node_id'])]&set.union(*ext.values())),downstream_external=len(downstream[int(e['to_node_id'])]&set.union(*ext.values()))) for e in edges if e['facility_type'] in ('bridge','tunnel')]
 save(R/'analysis'/('all_structure_edges_'+tag+'.csv'),inventory)
 if design:save(R/'analysis/connector_plan.csv',plan)
 (R/'analysis'/('graph_'+tag+'.json')).write_text(json.dumps(dict(pairs=pairs, zones=len(cent), supported=len(audit), inventory=len(inventory), unsupported=[(r['gateway_name'],r['direction']) for r in register if not r['node_id']]),indent=2))
 print(tag,len(audit),sum(a['full'] for a in audit),pairs,len(inventory),len(plan))
if __name__=='__main__':analyze(R/sys.argv[1],sys.argv[1]=='model_exp')



