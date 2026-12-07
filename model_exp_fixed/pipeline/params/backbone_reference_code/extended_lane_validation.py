"""Rebuild the predeclared larger Midtown lane check from the preserved OSM response."""
import argparse,csv,hashlib,json,shutil,sys,tempfile
from collections import Counter
from pathlib import Path
import evidence_observations as ev

def load(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def save(p,obj):p.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
def summarize(rows):
 diffs=Counter(int(float(r['model_lanes']))-int(float(r['observed_value'])) for r in rows)
 return {'links':len(rows),'exact':diffs[0],'model_minus_osm':{str(k):v for k,v in sorted(diffs.items())},'unique_osm_way_versions':len({w for r in rows for w in r['osm_way_versions'].split(';')})}
def audit(bundle,osm,receipt_file):
 evidence=bundle/'evidence';base=ev.read(evidence/'observed_directional_lanes.csv')
 links_file=bundle/'model/link.csv'
 if not links_file.exists():links_file=links_file.with_suffix('.csv.gz')
 links=ev.read(links_file);receipt=load(receipt_file)
 if hashlib.sha256(osm.read_bytes()).hexdigest()!=receipt['checksum']:raise ValueError('Carried source hash mismatch')
 with tempfile.TemporaryDirectory() as tmp:
  doc=ev.osm_lane_map(osm)
  rows=ev.lane_checks(doc,links,Path(tmp))
  shutil.copyfile(Path(tmp)/'observed_directional_lanes.csv',evidence/'observed_directional_lanes_extended.csv')
 old={r['entity_id']:r for r in base};new={r['entity_id']:r for r in rows}
 missing=sorted(set(old)-set(new))
 if missing:raise ValueError('Original matched links no longer qualified: '+str(missing))
 changes=[k for k in old if int(float(old[k]['observed_value']))!=int(new[k]['observed_value'])]
 extra=[r for r in rows if r['entity_id'] not in old]
 source_kinds=Counter(r['lanes_source'] for r in links if r['link_id'] in new)
 summary={'original_midtown':summarize(base),'larger_midtown':summarize(rows),'new_links':summarize(extra),'old_entities_absent':missing,'old_entities_changed_observed_value':changes,'lane_construction_source_count':dict(source_kinds),'source_url':receipt['url'],'source_sha256':receipt['archive_checksum'],'crop_sha256':receipt['checksum'],'bbox_lonlat':[-73.994,40.743,-73.9757,40.7592],'sample_design':'Smallest rectangle containing both the original Midtown comparison area and the independently requested, southwest-shifted rectangle. All eligible links retained. Five retained spatial samples, <=10 m offset, <=20 degree match, one-way same-name ordinary roads with explicit mapped lanes and no listed municipal source.','scope':'2026 OSM transfer check of a 2024 Q4 NYC street inventory. OSM total motor lanes may include turn lanes; LION inventories travel lanes. These classifications can differ; OSM ways may share upstream imagery or unknown agency ancestry. Distinct way versions are not independent field surveys. No lane agreement threshold was used for inclusion.'}
 tag_by_way={str(x['id'])+'v'+str(x['version']):x['tags'] for x in doc['elements'] if x['type']=='way'}
 group={}
 for r in rows:
  ts=[tag_by_way[w] for w in r['osm_way_versions'].split(';')]
  turn=any(any(k=='turn:lanes' or k.startswith('turn:lanes:') for k in t) for t in ts)
  bus=any(any(k.startswith(('bus:lanes','psv:lanes','lanes:bus','lanes:psv','busway')) for k in t) for t in ts)
  laneref=all(t.get('source:lanes') for t in ts)
  for k in ('turn_tag_present' if turn else 'turn_tag_absent','bus_tag_present' if bus else 'bus_tag_absent','all_ways_explicit_lane_source' if laneref else 'incomplete_explicit_lane_source'):
   group.setdefault(k,[]).append(r)
 summary['tag_context']={k:summarize(v) for k,v in sorted(group.items())}
 summary['tag_context_limits']='Tags may be incomplete. A missing turn or bus tag does not establish absence of that facility. These grouped agreements are descriptive, and overlap across dimensions.'
 summary['definition_sources']=['https://s-media.nyc.gov/agencies/dcp/assets/files/pdf/data-tools/bytes/lion_metadata.pdf','https://wiki.openstreetmap.org/wiki/Key%3Alanes']
 save(evidence/'midtown_lane_scope.json',summary)
 share=summary['larger_midtown']['exact']/len(rows)
 for file in ['evidence_matrix.csv','evidence/evidence_agreement.csv']:
  path=bundle/file; entries=ev.read(path)
  matched=[r for r in entries if r['quantity']=='network_lanes']
  if len(matched)!=1:raise ValueError(file)
  r=matched[0]
  if file.startswith('evidence/'):
   r.update(evidence_source='geofabrik_ny_261101',observed_file='evidence/observed_directional_lanes_extended.csv',observed_basis='All explicit mapped lane counts on unambiguous directional matches in the fixed larger Midtown rectangle (2026 transfer check).',value=share,note='Original study rectangle included. All disagreements retained. Timestamp and lane definitions can differ. Mapped November 1, 2026 from a date-pinned publisher archive.')
  else:
   r.update(secondary_source='geofabrik_ny_261101',secondary_family='road_map',observation_method='Match held-out one-way OSM lane tags to independent inventory links on name, direction and five geometry checks in the fixed larger Midtown rectangle.',note=f"{summary['larger_midtown']['exact']}/{len(rows)} exactly agree, including the original {len(base)}. Count all disagreements. Named ordinary streets with explicit inventory and OSM tags only. See midtown_lane_scope.json for date, lane definition and shared-lineage limitations. Independent repeat retrieval of the full regional file is recorded.")
  ev.write(path,list(entries[0]),entries)
 print(json.dumps(summary,ensure_ascii=True))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--bundle',type=Path,required=True)
 args=p.parse_args();d=args.bundle.resolve();a=next(x for x in load(d/'connection_manifest.json')['layers'] if x['source']=='geofabrik_ny_261101');audit(d,d/'pipeline/params/stable_geography/extended.osm',d/'pipeline/params/stable_geography/extended_receipt.json')

