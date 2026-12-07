"""Check lanes against NYSDOT, separately reproducing every candidate model lane count from NYC DCP LION 24D."""
from collections import defaultdict
from pathlib import Path
import gzip,csv,json,sys,math,shutil
from s6_storage import sha,data,read,write,put,promote_lanes
def gzrows(p):
    with gzip.open(p,'rt',encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def apply(city):
    city=Path(city);promote_lanes(city)
    p=city/'pipeline/params/s6_storage';rec=data(p/'lane_lineage_receipt.json');src=next(r for r in data(city/'connection_manifest.json')['layers'] if r['source']=='nyc_lion')
    assert sha(p/rec['extracted_file'])==rec['extracted_sha256'] and rec['raw_sha256']==src['checksum']
    native=defaultdict(set)
    for r in gzrows(p/rec['extracted_file']):native[r['source_id']].add((r['raw_traffic_direction'],int(r['raw_travel_lanes'])))
    members=defaultdict(list)
    for r in gzrows(city/'review/sprint6_network/all_arc_members.csv.gz'):members[r['macro_id']].append(r['source_id'])
    control={r['link_id']:r for r in gzrows(city/'pipeline/params/network_inputs/physical_links.csv.gz')}
    # Match official ONE-WAY inventory only to official ONE-WAY LION source lanes; leave imputed and two-way counts out.
    out=city/'evidence/s6_storage'; rows=[]; totals=defaultdict(int)
    osm=read(city/'evidence/evidence_agreement.csv');existing=next(r for r in osm if r['quantity']=='network_lanes' and r['evidence_source']!='nysdot_lhi')
    osm_ids={r['entity_id'] for r in read(city/existing['observed_file'])}
    for r in read(out/'state_lane_inventory.csv'):
        ids=members[r['link_id']];truth=[native[x] for x in ids]
        if any(len(t)!=1 for t in truth):totals['native_missing_or_bidir']+=1;continue
        native_counts={next(iter(t))[1] for t in truth}
        if len(native_counts)!=1:raise ValueError('Heterogeneous degree-2 corridor '+r['link_id'])
        value=next(iter(native_counts))
        for k in ids:
            item=control[k];ori,num=next(iter(native[k]))
            if item['direction']!=ori or item['source_traffic_direction']!=ori or int(item['segment_travel_lanes'])!=num or item['lanes_source']!='LION':raise ValueError('Input differs from official LION '+k)
        if value!=float(r['model_lanes']):raise ValueError('Submitted lane count different from raw LION '+r['link_id'])
        conditioned=[k for k in ids if control[k]['ris_objectid']]
        rows.append({**r,'source_member_ids':'|'.join(ids),'raw_dcp_lanes':value,'state_ris_capacity_prelink_count':len(conditioned),'overlap_formal_osm':int(r['link_id'] in osm_ids)})
    write(out/'heldout_lhi_lanes.csv',[dict(entity_id=r['link_id'],observed_value=r['state_lanes']) for r in rows])
    write(out/'heldout_lhi_trace.csv',rows)
    n=len(rows);same=sum(float(r['raw_dcp_lanes'])==float(r['state_lanes']) for r in rows);free=[r for r in rows if not r['state_ris_capacity_prelink_count']]
    prefiltered=sum(r['state_ris_capacity_prelink_count']>0 for r in rows)
    scope={'matched':n,'same':same,'agreement':same/n,'distinct_state_road_ids':len({r['state_road_id'] for r in rows}),
           'distinct_state_sections':len({(r['state_road_id'],r['from_milepoint'],r['to_milepoint']) for r in rows}),
           'osm_intersection':sum(r['overlap_formal_osm'] for r in rows),'full_members':sum(len(r['source_member_ids'].split('|')) for r in rows),
           'capacity_ris_prelinked':prefiltered,'outside_accepted_capacity_prelink_count':len(free),'outside_accepted_capacity_prelink_agreement':sum(float(r['raw_dcp_lanes'])==float(r['state_lanes']) for r in free)/len(free),**totals}
    put(out/'heldout_lhi_summary.json',scope)
    detail=f"NYSDOT 2025 Local Highway Inventory physical one-way lane count compared with NYC DCP LION 24D; every lane of every member in {n} matched macro directions is verified against the unmodified DCP field Number_Travel_Lanes. Match uses route interval, street, geometry, both sources' one-way declaration, and zero lane-count comparisons. {scope['distinct_state_sections']} state intervals; {prefiltered} directions shared RIS links with capacity preprocessing, while model lane counts came exclusively from LION. {scope['osm_intersection']} overlap the OSM lane check. Upstream city/state field reporting can overlap, and several directions share a single published state interval. Treat as an inventory cross-product check."
    rows2=[r for r in osm if not (r['quantity']=='network_lanes' and r['evidence_source']=='nysdot_lhi')];entry={k:'' for k in rows2[0]}
    entry.update(quantity='network_lanes',metric='agreement_rate',evidence_source='nysdot_lhi',observed_file='evidence/s6_storage/heldout_lhi_lanes.csv',observed_basis='Published lane count on unique one-way road inventory intervals',value=format(same/n,'.16g'),note=detail);rows2.append(entry)
    ag=city/'evidence/evidence_agreement.csv';write(ag,rows2);shutil.copyfile(ag,city/'evidence_agreement.csv')
    mat=read(city/'evidence_matrix.csv');r=next(r for r in mat if r['quantity']=='network_lanes');r['note']=detail;write(city/'evidence_matrix.csv',mat);return scope
if __name__=='__main__':print(apply(Path(sys.argv[1])))

