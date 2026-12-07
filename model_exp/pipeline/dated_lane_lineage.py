"""Report mapped lane observations, counting identical source way versions only once."""
import argparse,gzip,json
from collections import Counter
from pathlib import Path
from lane_comparison_adjudication import read,write,xml_times,key,summary,agreement_row
JAN='geofabrik_ny_250101'
NOV='geofabrik_ny_261101'
MINUTE='osm_replication_minute_5714519'
def audit(city):
    e=city/'evidence';g=city/'pipeline/params/stable_geography'
    layers={r['source']:r for r in json.loads((city/'connection_manifest.json').read_bytes())['layers']}
    raw=city/'pipeline/params/archived_lanes/manhattan_lane_ways_250101.json.gz'
    with gzip.open(raw,'rt',encoding='utf8') as f:
        ways={str(w['id'])+'v'+str(w['version']):w for w in json.load(f)['elements'] if w['type']=='way'}
    times={k:w['timestamp'].replace('+00:00','Z') for k,w in ways.items()}
    dated=read(e/'archived_island_observed_lanes.csv')
    for r in dated:
        assert all(int(ways[k]['tags']['lanes'])==int(r['observed_value']) for k in r['osm_way_versions'].split(';'))
    write(e/'observed_lanes_2025_geofabrik.csv',dated)
    by_id={r['entity_id']:r for r in dated}
    groups=[(JAN,'January 2025 archive',dated,times),
            (NOV,'November 2026 extended',read(e/'observed_directional_lanes_extended.csv'),xml_times(g/'extended.osm')),
            (MINUTE,'August 2023 versions',read(e/'observed_directional_lanes_static_block.csv'),xml_times(city/layers[MINUTE]['carried_as'],True)),
            (NOV,'November 2026 original',read(e/'observed_directional_lanes.csv'),xml_times(g/'small.osm'))]
    ledger=[];seen={};counts={};later=[];pairs=[];deltas=Counter()
    for src,label,rows,t in groups:
        assert len(rows)==len({r['entity_id'] for r in rows})
        unique=[]
        for r in rows:
            k=key(r,t);origin=seen.get(k);flag=''
            if origin is None:seen[k]=src;unique.append(r)
            if label=='November 2026 extended':
                previous=by_id.get(r['entity_id'])
                flag='new_link' if previous is None else ('exact_same_version_and_value' if origin else ('new_way_version_same_value' if k[2]==int(previous['observed_value']) else 'new_way_version_changed_value'))
                deltas[flag]+=1
                pairs.append(dict(entity_id=r['entity_id'],observed_2025=previous['observed_value'] if previous else '',observed_2026=k[2],model_lanes=r['model_lanes'],way_versions_2025=previous['osm_way_versions'] if previous else '',way_versions_2026=r['osm_way_versions'],relation=flag))
            ledger.append(dict(source=src,cohort=label,entity_id=r['entity_id'],observed_value=k[2],way_versions_and_edit_times=';'.join(w+'@'+t for w,t in k[1]),first_source=origin or src,exact_duplicate=int(origin is not None),temporal_relation=flag))
        counts[label]={'source':src,'all':summary(rows),'unique':summary(unique)}
        if label=='November 2026 extended':later=unique
    assert counts[groups[2][1]]['unique']['observations']==counts[groups[3][1]]['unique']['observations']==0
    write(e/'lane_observation_lineage.csv',ledger);write(e/'lane_2025_2026_transfer_pairs.csv',pairs)
    if later:write(e/'observed_lanes_2026_new_versions.csv',later)
    meta=dict(identity='Link plus OSM way versions, edit times and directional lane count',cohorts=counts,unique_versioned_observations=len(seen),distinct_model_links=len({k[0] for k in seen}),transfer_conditions=dict(deltas),caveat='November 1 is an archive date. An updated version may represent an unrelated tag change. All map acquisitions share OSM lineage.')
    (e/'lane_observation_lineage_summary.json').write_text(json.dumps(meta,indent=2)+'\n',encoding='utf8',newline='\n')
    rows=read(e/'evidence_agreement.csv')
    if later:rows.append(agreement_row(NOV,'observed_lanes_2026_new_versions.csv',later,'November 1 Geofabrik archive for Midtown; explicit lane-tag versions not already represented on that link in January 2025.','Date transfer only; same OSM lineage. Original publisher file is referenced and the two study-area crops are included.'))
    write(e/'evidence_agreement.csv',rows)
    print('Lane audit mapped',len(dated),'historical links and',len(pairs),'Midtown transfers')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--bundle',type=Path,required=True);audit(a.parse_args().bundle)
