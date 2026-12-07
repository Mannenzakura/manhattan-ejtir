"""Independent vehicle-service check; the realtime archive is never used to generate modeled waits."""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import statistics
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DAY = dt.date(2024,10,9)
# Local clock on this specific October date is EDT (UTC-04); insulates replay from missing Windows tzdata.
BEGIN = int(dt.datetime(2024,10,9,8,tzinfo=dt.timezone(dt.timedelta(hours=-4))).timestamp())
END = BEGIN+3600


def scheduled_seconds(text):
    if not text:return None
    local=dt.datetime.fromisoformat(text)
    if local.date()!=DAY:raise ValueError(text)
    return BEGIN + (local.hour-8)*3600 + local.minute*60 + local.second


def waits(times):
    sequence=sorted(times)
    inside=[x for x in sequence if BEGIN<=x<END]
    follow=next((x for x in sequence if x>=END),None)
    if not inside or follow is None:return len(inside),None
    area=0
    start=BEGIN
    for dep in sorted(set(inside+[follow])):
        stop=min(dep,END)
        # Integral of (departure_time - passenger_arrival_time) over [start,stop).
        area+=(stop-start)*(dep-.5*(start+stop))
        start=stop
    return len(inside),area/(END-BEGIN)/60


def median_headway(times):
    # Consecutive departures both strictly inside the window; never cross the hour boundary.
    values=sorted(t for t in times if BEGIN<=t<END)
    return statistics.median(b-a for a,b in zip(values,values[1:]))/60 if len(values)>1 else None


def input_schedules(modal_inputs, schedule_bytes, replication):
    tab=pd.read_csv(modal_inputs/'timetable.csv.gz',dtype=str)
    maxbranch = tab.groupby(['route','direction','from_station']).departures_0800_0859.agg(lambda s:max(map(int,s))).to_dict()
    stations=pd.read_csv(modal_inputs/'stations.csv.gz',dtype=str).set_index('gtfs_parent_station')
    schedules=defaultdict(dict)
    trip_sequences = defaultdict(dict)
    with io.TextIOWrapper(io.BytesIO(schedule_bytes),encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            if replication:
                trip_sequences[r["train_id"]][int(r["stop_order"])]=r
            k=(r['trip_line'],r['direction'],r['gtfs_stop_id'])
            if k not in maxbranch or r['revenue_service']!='1':continue
            t=scheduled_seconds(r['departure_time'])
            if t is not None and BEGIN<=t<END+26*60:
                schedules[k][(r['train_id'],r['stop_order'])]=t
    if replication:
        counted=Counter()
        for trip,sequence in trip_sequences.items():
            for order,row in sequence.items():
                if row['revenue_service']!='1':continue
                time=scheduled_seconds(row['departure_time'])
                if time is None or not BEGIN<=time<END:continue
                key=(row['trip_line'],row['direction'],row['gtfs_stop_id'])
                if key not in maxbranch:continue
                j=order+1
                while j in sequence and sequence[j]['revenue_service']=='0':j+=1
                following=sequence.get(j)
                if not following or following['revenue_service']!='1':continue
                source=key[2];target=following['gtfs_stop_id']
                if source==target or target not in stations.index:continue
                if stations.at[source,'island']!='1' and stations.at[target,'island']!='1':continue
                arrival=scheduled_seconds(following['arrival_time'] or following['departure_time'])
                if arrival is None or arrival<time:continue
                counted[key,target]+=1
        maxbranch={k:max(n for (q,_),n in counted.items() if q==k) for k in {q for q,_ in counted}}
    return maxbranch,stations,schedules


def journal(path, support):
    with tarfile.open(path,mode='r:xz') as archive:
        def table(name):
            filename=f"subwaydatanyc_{DAY.isoformat()}_{name}.csv"
            with archive.extractfile(filename) as f:
                return list(csv.DictReader(io.TextIOWrapper(f,encoding='utf8')))
        trips={r['trip_uid']:r for r in table('trips')}
        stops=table('stop_times')
    batched=Counter((r['trip_uid'],r['marked_past']) for r in stops if r['marked_past'])
    result=defaultdict(lambda:defaultdict(list)); quality=Counter()
    for r in stops:
        tr=trips[r['trip_uid']]
        k=(tr['route_id'],r['stop_id'][-1:],r['stop_id'][:-1])
        if k not in support:continue
        if not r['marked_past'] or not r['departure_time']:continue
        t=int(r['marked_past']); predicted=int(r['departure_time'])
        if not (BEGIN-3600<t<END+3*3600):continue
        reason=None
        if tr['direction_id']!={'N':'0','S':'1'}[k[1]]:reason='direction_flag_disagreement'
        elif r['marked_past']==tr['marked_past']:reason='trip_removed'
        elif batched[(r['trip_uid'],r['marked_past'])]>1:reason='multiple_stops_removed_together'
        if reason:
            if BEGIN<=t<END:quality[reason]+=1
            continue
        if BEGIN<=t<END:quality['eligible_stop_passages']+=1
        result['main'][k].append(t)
        result['last_predicted'][k].append(predicted)
        if tr['num_schedule_changes']=='0' and tr['num_schedule_rewrites']=='0':
            result['clean_trips'][k].append(t)
    return result,quality


def metrics(rows):
    good=[r for r in rows if r['scheduled_wait_integrated_min'] is not None and r['rt_wait_integrated_min'] is not None]
    if not good:return {'keys':0}
    weights=np.array([r['max_branch_trains'] for r in good])
    result={'keys':len(good),'station_passages':sum(r['rt_train_count'] for r in good)}
    for name in ('baseline_half_frequency_min','union_half_frequency_min','scheduled_wait_integrated_min'):
        error=np.array([r[name]-r['rt_wait_integrated_min'] for r in good])
        result[name]={'MAE_min':float(np.mean(np.abs(error))),'bias_min':float(np.mean(error)),
                      'frequencyweighted_MAE_min':float(np.average(np.abs(error),weights=weights)),
                      'median_absolute_error_min':float(np.median(np.abs(error)))}
    ea=np.array([r['baseline_half_frequency_min']-r['rt_wait_integrated_min'] for r in good])
    ec=np.array([r['scheduled_wait_integrated_min']-r['rt_wait_integrated_min'] for r in good])
    result['integrated_abs_error_improved_keys']=int((np.abs(ec)<np.abs(ea)-1e-9).sum())
    result['integrated_abs_error_worse_keys']=int((np.abs(ec)>np.abs(ea)+1e-9).sum())
    frequency=[r['max_branch_trains']-r['rt_train_count'] for r in good]
    result['baseline_frequency_mae_trains_per_hour']=float(np.mean(np.abs(frequency)))
    result['baseline_frequency_signed_bias_per_hour']=float(np.mean(frequency))
    result['distinct_routes']=len({r['route'] for r in good});result['distinct_parent_stations']=len({r['station'] for r in good})
    return result


def validated(data, digest, description):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 does not match the source record for {description}")
    return data


def verify_report(observed, expected, label='comparison'):
    if isinstance(expected,dict) and isinstance(observed,dict):
        if observed.keys()!=expected.keys():
            raise ValueError(f'Different result fields in {label}')
        for key,value in expected.items():
            verify_report(observed[key],value,f'{label}.{key}')
    elif isinstance(expected,float) and isinstance(observed,(float,int)):
        if not math.isclose(observed,expected,abs_tol=1e-10,rel_tol=1e-12):
            raise ValueError(f'{label}: computed {observed}, reference {expected}')
    elif observed!=expected:
        raise ValueError(f'{label}: computed {observed}, reference {expected}')


def load_schedule(day, city, metadata):
    record=metadata['static_schedule'][day]
    if 'published_file' in record:
        path=city/record['published_file']
        return validated(path.read_bytes(),record['sha256'],path)
    pieces=[]
    expected_header=None
    count=0
    for page in record['pages']:
        path=HERE/'schedule_2024-10-16'/page['compressed_file']
        data=validated(gzip.decompress(path.read_bytes()),page['sha256'],path)
        header,body=data.split(b'\n',1)
        if expected_header is None:
            expected_header=header
        elif header!=expected_header:
            raise ValueError(f'Mismatched CSV header in {path}')
        n=sum(1 for _ in csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
        if n!=page['rows'] or len(data)!=page['bytes']:
            raise ValueError(f'Unexpected number of records or bytes in {path}')
        count+=n
        pieces.append(data if len(pieces)==0 else body)
    count_path=HERE/'schedule_2024-10-16'/'count.json'
    count_doc=validated(count_path.read_bytes(),record['count_receipt']['sha256'],count_path)
    if count!=int(json.loads(count_doc)[0]['count']) or count!=record['rows']:
        raise ValueError('Original agency count and the page totals disagree')
    return validated(b''.join(pieces),record['joined_sha256'],'joined MTA pages')


def main():
    global DAY,BEGIN,END
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--city-dir',type=Path,default=HERE.parents[1],help='Manhattan submission directory')
    ap.add_argument('--rt-dir',type=Path,required=True,help='Directory with the two original, independently downloaded realtime archives')
    ap.add_argument('--out',type=Path,required=True,help='Destination for this date only')
    ap.add_argument('--date',choices=['2024-10-09','2024-10-16'],required=True)
    ap.add_argument('--platform-details',action='store_true',help='Additionally export all platform-level comparison rows')
    opts=ap.parse_args()
    DAY=dt.date.fromisoformat(opts.date)
    BEGIN=int(dt.datetime.combine(DAY,dt.time(8),tzinfo=dt.timezone(dt.timedelta(hours=-4))).timestamp()); END=BEGIN+3600
    opts.out.mkdir(exist_ok=True,parents=True)
    sources=json.loads((HERE/'sources.json').read_text(encoding='utf-8'))
    modal_inputs=opts.city_dir/'pipeline/params/modal_inputs'
    for name,digest in sources['modal_input_hashes'].items():
        validated((modal_inputs/name).read_bytes(),digest,name)
    schedule_data=load_schedule(opts.date,opts.city_dir,sources)
    base,stations,sch=input_schedules(modal_inputs,schedule_data,opts.date=='2024-10-16')
    record=sources['realtime'][opts.date]
    rt_file=opts.rt_dir/record['archive_name']
    validated(rt_file.read_bytes(),record['sha256'],rt_file)
    subsets,quality=journal(rt_file,set(base))
    report={'model_boarding_keys':len(base),'core_island_keys':sum(stations.at[k[2],'island']=='1' for k in base),
            'journal_filter_counts':dict(quality),'subsets':{}}
    for variant,rt in subsets.items():
        rows=[]
        for (route,direction,stop),branch in sorted(base.items()):
            key=(route,direction,stop)
            nc,scheduled=waits(sch[key].values())
            nr,actual=waits(rt[key])
            obs_head=median_headway(rt[key]);sched_head=median_headway(sch[key].values())
            _,actual_common_halo=waits(t for t in rt[key] if t<=END+25*60)
            rows.append(dict(route=route,direction=direction,station=stop,island=int(stations.at[stop,'island']),max_branch_trains=branch,
               scheduled_train_count=nc,rt_train_count=nr,baseline_half_frequency_min=30/branch,
               scheduled_median_headway_min=sched_head,rt_median_headway_min=obs_head,rt_wait_same_halo_min=actual_common_halo,
               union_half_frequency_min=30/nc if nc else None,scheduled_wait_integrated_min=scheduled,rt_wait_integrated_min=actual))
        report['subsets'][variant]={'island':metrics([r for r in rows if r['island']]),'all':metrics(rows),
            'positive_feed_keys':sum(r['rt_train_count']>0 for r in rows),'positive_timetable_after_window':sum(r['scheduled_wait_integrated_min'] is not None for r in rows)}
        pairs=[r for r in rows if r['island'] and r['scheduled_median_headway_min'] is not None and r['rt_median_headway_min'] is not None]
        diffs=[r['scheduled_median_headway_min']-r['rt_median_headway_min'] for r in pairs]
        report['subsets'][variant]['island_headway']={'comparable_platform_keys':len(diffs),'median_of_scheduled_platform_medians_min':statistics.median(r['scheduled_median_headway_min'] for r in pairs),'median_of_rt_platform_medians_min':statistics.median(r['rt_median_headway_min'] for r in pairs),'platform_median_headway_MAE_min':float(np.abs(diffs).mean()),'platform_median_headway_bias_min':float(np.mean(diffs))}
        same_halo=metrics([dict(r,rt_wait_integrated_min=r['rt_wait_same_halo_min']) for r in rows if r['island']])
        report['subsets'][variant]['same_25min_halo']={k:same_halo[k] for k in ('keys','baseline_half_frequency_min','scheduled_wait_integrated_min')}
        if opts.platform_details:
            pd.DataFrame(rows).to_csv(opts.out/(variant+'_by_platform.csv'),index=False)
    (opts.out/'comparison.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps(report['subsets']['main']['island'],indent=2))
    verify_report(report,json.loads((HERE/'expected'/(opts.date+'.json')).read_text(encoding='utf8')))
    print(f'All summary fields agree with the reference for {opts.date}.')

if __name__=='__main__':main()
