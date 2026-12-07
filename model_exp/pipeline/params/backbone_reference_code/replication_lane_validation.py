"""Reconstruct the complete date-block OSM lane cohort and disclose its language-edit sampling bias."""
import argparse,csv,gzip,hashlib,json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as E

def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p,r):
 with p.open('w',encoding='utf8',newline='') as f:
  w=csv.DictWriter(f,list(r[0]),lineterminator='\n');w.writeheader();w.writerows(r)
def summarize(rows):
 return dict(links=len(rows),agree=sum(int(r['model_lanes'])==int(r['observed_value']) for r in rows),ways=len({w for r in rows for w in r['osm_way_versions'].split(';')}))
def audit(b):
 ev=b/'evidence';meta=b/'pipeline/params/archived_lanes'
 lane_src=next(r for r in load(b/'connection_manifest.json')['layers'] if r['source']=='osm_replication_minute_5714519')
 src=b/lane_src['carried_as']
 if hashlib.sha256(src.read_bytes()).hexdigest()!=lane_src['checksum']:raise ValueError('Wrong OSM replication bytes')
 original=read(ev/'archived_island_observed_lanes.csv')
 with gzip.open(meta/'manhattan_lane_ways_250101.json.gz','rt') as f:
  ways={f"{w['id']}v{w['version']}":w for w in json.load(f)['elements'] if w['type']=='way'}
 # Selection has no access to the two lane counts or to the match outcome.
 votes=Counter(); per_hour=Counter()
 for r in original:
  ts=[ways[k]['timestamp'] for k in r['osm_way_versions'].split(';')]
  mm={t[:16] for t in ts};hh={t[:13] for t in ts}
  if len(mm)==1:votes[mm.pop()]+=1
  if len(hh)==1:per_hour[hh.pop()]+=1
 minute,n=min(votes.items(),key=lambda kv:(-kv[1],kv[0]))
 hour,hn=min(per_hour.items(),key=lambda kv:(-kv[1],kv[0]))
 if minute!='2023-08-21T19:26' or hour!=minute[:13]:raise ValueError('Frozen cohort no longer leads coverage ranking')
 actual={};changesets=Counter();authors=Counter()
 with gzip.open(src,'rb') as f:
  for _,w in E.iterparse(f,events=('end',)):
   if w.tag!='way':continue
   k=w.get('id')+'v'+w.get('version')
   if k in ways:
    tags={t.get('k'):t.get('v') for t in w.findall('tag')}
    arch=ways[k]
    if [int(x.get('ref')) for x in w.findall('nd')]!=arch['nodes']:raise ValueError(('nodes',k))
    if any(tags.get(s)!=arch['tags'].get(s) for s in ('lanes','name','highway','oneway')):raise ValueError(('way tags',k))
    actual[k]=(tags,w.get('changeset'),w.get('user'),w.get('timestamp'))
   w.clear()
 outcome=[]
 for r in original:
  ids=r['osm_way_versions'].split(';')
  if any(i not in actual or actual[i][3][:16]!=minute for i in ids):continue
  observed={int(actual[i][0]['lanes']) for i in ids}
  if len(observed)!=1:raise ValueError(('ambiguous raw tags',r))
  z=dict(r);z['observed_value']=observed.pop();z['replication_sequence']='5714519';outcome.append(z)
 if n!=len(outcome):raise ValueError(('raw does not include all eligible links',n,len(outcome)))
 used={v for r in outcome for v in r['osm_way_versions'].split(';')}
 for v in used:
  changesets[actual[v][1]]+=1;authors[actual[v][2]]+=1
 agreement=summarize(outcome); a=agreement['agree'];nn=agreement['links']
 ctx=load(meta/'replication_changeset_140197766.json')['changeset']
 prev=load(meta/'replication_lane_tag_lineage.json')
 info=dict(regular_matching='Same all-island five-anchor, 10 m / 20 degree test and source exclusions used for full dated archive.',selection_rule='Maximal complete-link coverage among fixed UTC version hours, earliest time on ties. Maximal minute is the same cohort; a minute file is carried because the hour archive exceeds packaging budget. Counts used to rank are independent of lane agreement.',hour=hour,hour_link_count=hn,minute=minute,minute_link_count=n,source_url=lane_src['url'],source_sha256=lane_src['checksum'],snapshot_time=load(ev/'archived_island_lanes_summary.json')['pbf_utc'],included=agreement,source_changesets_by_way=dict(changesets),unique_editors=len(authors),changeset_comment=ctx['tags']['comment'],prior_lane_tag_audit=prev,latitude_bands={area:summarize([r for r in outcome if r['latitude_band']==area]) for area in sorted(set(r['latitude_band'] for r in outcome))},full_island=summarize(original),extended_midtown=summarize(read(ev/'observed_directional_lanes_extended.csv')),limits='Every underlying way had a Russian alternative name restored in the same mapping operation. All 209 lane counts were inherited unchanged. The edit documents exact values and versions but constitutes no new street inspection. The citywide slice and Midtown transfer are also reported. These checks come from the same OSM contributor database; they cannot establish three independent sources or network-wide lane accuracy.')
 write(ev/'observed_directional_lanes_static_block.csv',outcome); (ev/'static_block_lanes_summary.json').write_text(json.dumps(info,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
 for f in ['evidence_matrix.csv','evidence/evidence_agreement.csv']:
  path=b/f;rows=read(path);match=[r for r in rows if r['quantity']=='network_lanes']
  if len(match)!=1:raise ValueError('Expected single lane evidence row')
  r=match[0]
  if f.startswith('evidence/'):
   r.update(evidence_source=lane_src['source'],observed_file='evidence/observed_directional_lanes_static_block.csv',observed_basis='Published immutable OSM minute 5714519; full versions/tags/vertex references also match the held-out 2025-01-01 Manhattan geography.',value=a/nn,note='Predeclared maximum-coverage version-time cohort. All links retained, all chosen ways share a Russian-language name repair which did not alter any lane tag. Full fixed-date island and current Midtown comparisons use the same upstream OSM community and are reported in static_block_lanes_summary.json.')
  else:
   r.update(secondary_source=lane_src['source'],secondary_family='road_map',observation_method='OSM clear one-way tags, geometry and direction checks of five points; complete links belonging to the highest-coverage version-time block, selected without lane values.',note=f'{a}/{nn} exact. One contributor restored language names on 209 mapped ways. The lane tags all existed in preceding versions. Detectable temporal/language selection limits representativeness. Full island and Midtown comparisons and all disagreements are disclosed.')
  write(path,rows)
 print(json.dumps(info,ensure_ascii=True))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--bundle',required=True,type=Path);audit(p.parse_args().bundle.resolve())
