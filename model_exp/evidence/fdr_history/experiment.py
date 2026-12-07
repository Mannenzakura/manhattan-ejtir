"""Train the historic corridor benchmark, then independently evaluate frozen predictions by date."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean, median
from urllib.parse import urlparse

from freeze_chains import check_polyline, deescape, read_rows, sha

HERE=Path(__file__).resolve().parent
RULES=('status0_positive','all_positive')


def write_csv(file,rows):
    with file.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)


def write_json(file,data):
    file.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def data_for_date(root,day,window,conf,chains):
    stem='fdr_'+day.replace('-','')+'_'+window
    path=root/'raw'/(stem+'.csv');record=json.loads((root/'raw'/(stem+'.receipt.json')).read_bytes())
    if (record['sha256']!=sha(path) or record['bytes']!=path.stat().st_size or record['local_date']!=day or record['window']!=window
        or record['timezone']!='America/New_York' or urlparse(record['url']).hostname!='data.cityofnewyork.us'
        or record['source_id']!='i4gi-tjb9' or record['http_status']!=200):raise ValueError('Bad receipt '+stem)
    start,end=conf['windows'][window]
    raw=Counter();valid=defaultdict(lambda:defaultdict(list));timestamps=set();statuses=Counter();all_slots=defaultdict(set)
    refs=chains['corridors']; cache=set()
    for r in read_rows(path):
        key=r['link_id'];t=datetime.fromisoformat(r['data_as_of']);status=int(r['status'])
        if (key not in refs or t.date().isoformat()!=day or not start<=t.hour<end
            or r['borough'].upper()!='MANHATTAN' or (key,t) in timestamps):raise ValueError('Wrong ID, timestamp, scope or duplicate')
        timestamps.add((key,t)); raw[key]+=1;statuses[key,status]+=1;slot=(t.hour-start)*60//5+t.minute//5;all_slots[key].add(slot)
        signature=(key,r['link_name'],r['link_points'],r['encoded_poly_line'],r['encoded_poly_line_lvls'])
        if signature not in cache:
            target=refs[key];line=deescape(r['encoded_poly_line']);check_polyline(line,r['encoded_poly_line_lvls'])
            if (r['link_name']!=target['link_name'] or line!=target['reference_encoded'] or r['link_points']!=target['reference_points']
                or r['encoded_poly_line_lvls']!=target['reference_levels']):raise ValueError('Geometry or direction changed: '+key+' '+day)
            cache.add(signature)
        speed,seconds=float(r['speed']),float(r['travel_time'])
        if not math.isfinite(speed) or not math.isfinite(seconds):raise ValueError('Nonfinite source value')
        if speed>0 and seconds>0:
            valid[key,'all_positive'][slot].append(seconds/60)
            if status==0:valid[key,'status0_positive'][slot].append(seconds/60)
    if len(timestamps)!=record['raw_rows']:raise ValueError('Raw count differs from independent publisher count')
    out=[]
    for key in refs:
        for quality in RULES:
            slots=valid[key,quality]
            accepted=len(slots)>=conf['minimum_eligible_slots']
            values=[fmean(v) for v in slots.values()]
            out.append(dict(date=day,window=window,link_id=key,link_name=refs[key]['link_name'],quality_rule=quality,
                            raw_rows=raw[key],raw_unique_slots=len(all_slots[key]),duplicate_slot_rows=raw[key]-len(all_slots[key]),
                            source_status_counts=','.join(f'{s}:{n}' for (k,s),n in sorted(statuses.items()) if k==key),
                            accepted_rows=sum(map(len,slots.values())),occupied_slots=len(slots),eligible=int(accepted),
                            observed_mean_min=fmean(values) if accepted else None,observed_median_min=median(values) if accepted else None,
                            geometry_checked=int(raw[key]>0)))
    return out,record['sha256']


def collect(root,split,conf,chains):
    records=[];hashes={}
    for day in conf[split]:
        for window in conf['windows']:
            day_rows,digest=data_for_date(root,day,window,conf,chains)
            for r in day_rows:r.update(split=split)
            records.extend(day_rows);hashes[day+'_'+window]=digest
    return records,hashes


def forecast(training,conf,chains):
    out=[]
    for key in chains['corridors']:
        for q in RULES:
            rows=sorted((r for r in training if r['window']=='am' and r['link_id']==key and r['quality_rule']==q and r['eligible']),key=lambda r:r['date'])
            dates=[r['date'] for r in rows]
            pred=median(r['observed_mean_min'] for r in rows) if dates==sorted(conf['calibration']) else None
            out.append(dict(link_id=key,quality_rule=q,eligible_calibration_days=len(rows),dates=dates,predicted_am_minutes=pred))
    return out


def check_config(conf):
    days=[d for split in ['calibration','diagnostic','test'] for d in conf[split]]
    if len(days)!=len(set(days)) or max(conf['calibration'])>=min(conf['test']):raise ValueError('Date split leakage')
    if any(datetime.fromisoformat(d).weekday()!=2 for d in days):raise ValueError('Non-Wednesday')


def train(root,out,conf,chains):
    rows,digests=collect(root,'calibration',conf,chains)
    payload={'protocol_sha256':sha(root/'protocol.json'),'frozen_chain_sha256':sha(root/'frozen_corridors.json'),
             'training_files':digests,'forecast':forecast(rows,conf,chains)}
    return payload


def apply(rows,pred,chains):
    by={(r['link_id'],r['quality_rule']):r for r in pred}
    for row in rows:
        c=chains['corridors'][row['link_id']];am=row['window']=='am'
        static=c['model_am_min' if am else 'model_free_min']; observed=row['observed_mean_min']
        estimated=by[row['link_id'],row['quality_rule']]['predicted_am_minutes'] if am else None
        row.update(static_nominal_min=static,historic_am_benchmark_min=estimated,
                   static_minus_observed_min=static-observed if observed is not None else None,
                   abs_static_error_min=abs(static-observed) if observed is not None else None,
                   historic_minus_observed_min=estimated-observed if observed is not None and estimated is not None else None,
                   abs_historic_error_min=abs(estimated-observed) if observed is not None and estimated is not None else None)


def summary(rows,quality,window):
    scope=[r for r in rows if r['quality_rule']==quality and r['window']==window and r['split']=='test']
    eligible=[r for r in scope if r['eligible']]
    both=[r for r in eligible if r['abs_historic_error_min'] is not None]
    def agg(rows,col):return fmean(r[col] for r in rows) if rows else None
    out=dict(quality_rule=quality,window=window,test_corridor_days=len(scope),eligible_days=len(eligible),paired_days=len(both),
             static_mae_all_eligible_min=agg(eligible,'abs_static_error_min'),static_mean_signed_error_all_eligible_min=agg(eligible,'static_minus_observed_min'),
             static_mae_paired_min=agg(both,'abs_static_error_min'),historical_mae_paired_min=agg(both,'abs_historic_error_min'),
             number_improved=sum(r['abs_historic_error_min']<r['abs_static_error_min'] for r in both))
    if both:
        out['paired_improvement_min']=out['static_mae_paired_min']-out['historical_mae_paired_min']
        out['absolute_error_reduction']=out['paired_improvement_min']/out['static_mae_paired_min'] if out['static_mae_paired_min'] else None
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('phase',choices=['train','evaluate'])
    p.add_argument('--root',type=Path,default=HERE);p.add_argument('--out',type=Path,default=HERE/'results')
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    conf=json.loads((a.root/'protocol.json').read_bytes()); chains=json.loads((a.root/'frozen_corridors.json').read_bytes());check_config(conf)
    frozen=a.out/'training_forecasts.json'
    prediction=train(a.root,a.out,conf,chains)
    if a.phase=='train':
        # No diagnostic or held-out files are opened by this command.
        if frozen.exists() and json.loads(frozen.read_bytes())!=prediction:raise ValueError('Previously frozen predictions differ')
        write_json(frozen,prediction);print('Forecast frozen',sha(frozen));return
    if not frozen.exists() or prediction!=json.loads(frozen.read_bytes()):raise ValueError('Re-run of the training-only estimate differs')
    combined=[];rawchecks={}
    for split in ['calibration','diagnostic','test']:
        rows,hashes=collect(a.root,split,conf,chains);combined.extend(rows);rawchecks.update(hashes)
    apply(combined,prediction['forecast'],chains)
    write_csv(a.out/'corridor_day_comparisons.csv',combined)
    scores=[summary(combined,quality,window) for quality in RULES for window in ('am','night')]
    write_json(a.out/'evaluation.json',{'frozen_forecast_sha256':sha(frozen),'raw_checksums':rawchecks,'results':scores})
    print(json.dumps(scores,indent=2))


if __name__=='__main__':main()
