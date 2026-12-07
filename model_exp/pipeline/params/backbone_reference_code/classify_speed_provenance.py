"""Keep matched links only when every matched way has a traceable survey-backed speed edit."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE/'source_versions'


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:
        return list(csv.DictReader(stream))


def classify(way,sources):
    cs=way['changeset']
    if 'data.cityofnewyork.us' in way['changeset_comment']:
        return 'municipal_data'
    if (way['inherited_at_creation'] == 'False' and 'maxspeed' in way['changeset_comment'].lower()
        and 'survey' in way['changeset_source'].lower() and 'mapillary' in way['changeset_source'].lower()):
        change=json.loads((sources/f'changeset_{cs}.json').read_bytes())['changeset']
        if change['tags']['source'] != way['changeset_source'] or change['tags']['comment'] != way['changeset_comment']:
            raise ValueError(f"Uncorroborated survey source on changeset {cs}")
        return 'survey_imagery_speed_edit'
    return 'undetermined_or_inherited'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--matches',type=Path,default=HERE/'posted_speed_link_matches.csv')
    parser.add_argument('--origins',type=Path,default=HERE/'explicit_speed_edit_origins.csv')
    parser.add_argument('--sources',type=Path,default=SOURCES)
    parser.add_argument('--out',type=Path,default=HERE)
    args=parser.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    origins={r['way']:r for r in read_csv(args.origins)}
    links=[r for r in read_csv(args.matches) if r['result']=='static_explicit_match']
    retained=[]; reported=Counter(); checked=set()
    for row in links:
        ways=row['osm_way_ids'].split(';')
        provenance={classify(origins[way],args.sources) for way in ways}
        reported['|'.join(sorted(provenance))]+=1
        if provenance != {'survey_imagery_speed_edit'}:continue
        for wid in ways:
            if wid in checked:continue
            origin=origins[wid]; ver=int(origin['since_version'])
            before=json.loads((args.sources/f'way_{wid}_{ver-1}.json').read_bytes())['elements'][0]
            after=json.loads((args.sources/f'way_{wid}_{ver}.json').read_bytes())['elements'][0]
            if (str(after['id'])!=wid or str(before['id'])!=wid or before['version']+1!=after['version']
                or 'maxspeed' in before.get('tags',{}) or after['tags'].get('maxspeed')!=origin['frozen_maxspeed']
                or str(after['changeset'])!=origin['changeset']):
                raise ValueError(f'Raw source does not confirm an observed speed-tag addition for {wid}')
            checked.add(wid)
        retained.append(dict(link_id=row['link_id'],segment_id=row['segment_id'],name=row['name'],
                             lion_posted_mph=row['model_posted_mph'],osm_maxspeed_mph=row['osm_posted_mph'],
                             osm_way_ids=row['osm_way_ids'],changesets=';'.join(sorted({origins[w]['changeset'] for w in ways})),
                             cover=row['coverage'],max_separation_m=row['max_separation_m'],max_heading_diff_deg=row['max_heading_diff_deg']))
    if not retained:raise ValueError('No fully corroborated posted-speed matches')
    with (args.out/'survey_backed_posted_speed.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(retained[0]),lineterminator='\n');writer.writeheader();writer.writerows(retained)
    summary={'all_matched_explicit_limit_links':len(links),'provenance_combinations':dict(reported),
             'links_all_survey_backed':len(retained),'all_survey_backed_ids':[r['link_id'] for r in retained],
             'unique_model_segments':len(set(r['segment_id'] for r in retained)),
             'unique_osm_ways':sorted(checked),'unique_street_names':sorted(set(r['name'] for r in retained)),
             'unique_survey_changesets':sorted(set(r['changesets'] for r in retained)),
             'all_equal_at_reported_mph':all(float(r['lion_posted_mph'])==float(r['osm_maxspeed_mph']) for r in retained)}
    (args.out/'survey_backed_posted_speed_summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
