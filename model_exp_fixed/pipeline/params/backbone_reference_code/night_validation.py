"""Derive one nighttime effective-speed observation per eligible, unseen directed NYC street link."""
import argparse
import hashlib
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ID = 'nycdot_midtown_ezpass_night4'
SHA = '3cedbfba567d45a05f62f847a13fa134f9588d158a3eb4ddce33ef847e8dbf01'
RAW = 'evidence/sources/3cedbfba567d45a0_midtown_night4.csv'
DAYS = {'2024-10-23', '2024-10-30', '2024-11-06', '2024-11-13'}
TRAIN = {'23 ST', '34 ST', '42 ST'}

def run(city, raw, dest, install=False):
    sys.path.insert(0,str(city/'pipeline'))
    from capacity_transfer import csv_rows, put_json, put_csv, data
    from midtown_speeds import map_readers, onstreet
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=SHA:
        raise ValueError('Snapshot changed')
    rows=csv_rows(raw)
    if len(rows)!=68793:
        raise ValueError('Wrong archive row count')
    by_reader=defaultdict(list)
    ticks=defaultdict(set)
    for r in rows:
        t=datetime.fromisoformat(r['median_calculation_timestamp'])
        if t.date().isoformat() not in DAYS or not (2*60+15<=t.hour*60+t.minute<5*60) or r['borough']!='Manhattan':
            raise ValueError('Wrong observation window')
        by_reader[r['sid']].append(r)
        ticks[t.date()].add(t)
    times=set()
    for day, samples in ticks.items():
        next_sample=datetime.combine(day,datetime.min.time())+timedelta(hours=2,minutes=15)
        for t in sorted(samples):
            if t>=next_sample:
                times.add(t)
                next_sample=t+timedelta(minutes=15)
    stable={k:v for k,v in by_reader.items() if len({(r['link_name'],r['polyline'],r['link_length_ft']) for r in v})==1}
    mappings=map_readers(stable,city/'model')
    screened=[]
    for sid,m in sorted(mappings.items()):
        name=onstreet(m['name'])
        matches=[c for c in m['candidates'] if max(c['start_m'],c['end_m'],c['shape_m'])<=15]
        rec=dict(sid=sid,street=name,entity_id='',status='',n_windows=0,n_nights=0,n_tag_traversals=0,median_kph='',q85_kph='',q95_kph='',model_kph='')
        screened.append(rec)
        if name in TRAIN:
            rec['status']='Training corridor excluded'
            continue
        if len(matches)!=1:
            rec['status']='No unique single-link geometry'
            continue
        link=matches[0]['link']
        rec['entity_id']=int(link['link_id'])
        samples=defaultdict(list)
        for r in stable[sid]:
            t=datetime.fromisoformat(r['median_calculation_timestamp'])
            if t in times and int(r['n_samples'])>=3 and int(r['aggregation_period_sec'])==900 and float(r['median_tt_sec'])>0:
                samples[t].append((float(r['median_tt_sec']),int(r['n_samples'])))
        distinct={t:group[0] for t,group in samples.items() if len(group)==1}
        perday=Counter(t.date() for t in distinct)
        qualifying={d for d,n in perday.items() if n>=3}
        use=[x for t,x in distinct.items() if t.date() in qualifying]
        rec.update(n_nights=len(qualifying),n_windows=len(use),n_tag_traversals=sum(n for _,n in use))
        if len(qualifying)<2:
            rec['status']='Insufficient non-overlapping night samples'
            continue
        speeds=[3.6*m['meters']/sec for sec,_ in use]
        percentiles=statistics.quantiles(speeds,n=100,method='inclusive')
        rec.update(status='eligible',median_kph=round(statistics.median(speeds),7),q85_kph=round(percentiles[84],7),q95_kph=round(percentiles[94],7),model_kph=float(link['free_speed_kph']))
    overlaps=Counter(r['entity_id'] for r in screened if r['status']=='eligible')
    for r in screened:
        if r['status']=='eligible' and overlaps[r['entity_id']]!=1:
            r['status']='Multiple qualified reader pairs on one link'
    eligible=[r for r in screened if r['status']=='eligible']
    def nmae(field):
        return sum(abs(r[field]-r['model_kph']) for r in eligible)/sum(r[field] for r in eligible) if eligible else None
    summary={'source_rows':len(rows),'reader_pairs':len(by_reader),'unstable_geometry_reader_pairs':len(by_reader)-len(stable),
             'support':dict(Counter(r['status'] for r in screened)),'by_street':dict(Counter(r['street'] for r in eligible)),
             'unique_directed_links':len(eligible),'nmae':{key:nmae(key) for key in ('median_kph','q85_kph','q95_kph')},
             'source_sha256':SHA,'window_ends_per_night':{str(d):sum(t.date()==d for t in times) for d in sorted(ticks)}}
    dest.mkdir(exist_ok=True,parents=True)
    put_csv(dest/'night_reader_audit.csv',screened)
    if eligible:
        put_csv(dest/'night_free_speed.csv',[dict(entity_id=r['entity_id'],observed_value=r['q85_kph']) for r in sorted(eligible,key=lambda v:v['entity_id'])])
    put_json(dest/'night_summary.json',summary)
    if install:
        if len(eligible)<10:
            raise ValueError('Insufficient links to enter V')
        info=data(city/'pipeline/params/night_validation/source.json')
        man=data(city/'connection_manifest.json')
        man['layers']=[layer for layer in man['layers'] if layer['source']!=ID]+[info]
        put_json(city/'connection_manifest.json',man)
        matrix=csv_rows(city/'evidence_matrix.csv')
        row=next(x for x in matrix if x['quantity']=='network_free_speed')
        note=(f"Effective overnight operating speed on {len(eligible)} single-link E-ZPass readers. Upper operating proxy is the 85th percentile of nonoverlapping "
              "15-minute median traversal speeds (at least three tag traversals/window, three windows/night, two nights). Four Manhattan Wednesdays, 02:00-05:00 EDT/EST in Oct-Nov 2024; "
              "the entire 23rd/34th/42nd St SBO training geography is excluded. Signals, night demand and tag selection affect speed; this does not measure unimpeded cruise or the speed limit. "
              "Signed street geometry and length tolerances are 15 m and 10%. The old 2016 posted-limit audit remains available as supplementary context.")
        row.update(primary_source='nyc_lion',primary_family='roadway_inventory',secondary_source=ID,secondary_family='probe_speed',
                   evidence_role='validation',held_out='True',observation_method='Four-night upper-quantile observed travel speed per unique, directed, non-training reader link',
                   note=note,corroboration='not_tested')
        put_csv(city/'evidence_matrix.csv',matrix)
        ag=city/'evidence/evidence_agreement.csv'
        records=[r for r in csv_rows(ag) if r['quantity']!='network_free_speed']
        rec=dict.fromkeys(records[0],'')
        rec.update(quantity='network_free_speed',metric='normalised_mae',evidence_source=ID,observed_file='evidence/night_validation/night_free_speed.csv',observed_basis='Independent overnight traversal medians on single directed road links, upper quantile',value=summary['nmae']['q85_kph'],note=note)
        records.append(rec);put_csv(ag,records)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--city',type=Path,required=True)
    p.add_argument('--raw',type=Path)
    p.add_argument('--out',type=Path)
    p.add_argument('--install',action='store_true')
    a=p.parse_args()
    print(json.dumps(run(a.city,a.raw or a.city/RAW,a.out or a.city/'evidence/night_validation',a.install),indent=2))

