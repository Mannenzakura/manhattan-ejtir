"""Assess overlap of concurrent measurements on contiguous same-direction FDR corridors."""
import argparse
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
from statistics import fmean

from experiment import HERE, RULES, read_rows, sha, write_csv, write_json

DIRECTION={'north':('4616328','4616329'),'south':('4616332','4616333')}


def collect(root,conf):
    records=[]
    for split in ('calibration','diagnostic','test'):
        for day in conf[split]:
            for window in conf['windows']:
                filename='fdr_'+day.replace('-','')+'_'+window+'.csv'
                path=root/'raw'/filename
                receipt=json.loads(path.with_suffix('.receipt.json').read_bytes())
                if sha(path)!=receipt['sha256']:raise ValueError('Source hash differs')
                streams=defaultdict(lambda:defaultdict(list))
                for r in read_rows(path):
                    if float(r['speed'])<=0 or float(r['travel_time'])<=0:continue
                    time=datetime.fromisoformat(r['data_as_of'])
                    slot=time.hour*12+time.minute//5
                    for q in RULES:
                        if q=='status0_positive' and int(r['status'])!=0:continue
                        streams[q,r['link_id']][slot].append(float(r['speed']))
                for q in RULES:
                    for direction,(a,b) in DIRECTION.items():
                        x,y=streams[q,a],streams[q,b]
                        slots=x.keys() & y.keys()
                        identical=sum(abs(fmean(x[t])-fmean(y[t]))<1e-8 for t in slots)
                        records.append(dict(split=split,date=day,window=window,quality_rule=q,direction=direction,
                                            link_1=a,link_2=b,concurrent_slots=len(slots),equal_reported_speed_slots=identical))
    return records


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=HERE);p.add_argument('--out',type=Path,default=HERE/'results')
    a=p.parse_args();conf=json.loads((a.root/'protocol.json').read_bytes())
    comparisons=collect(a.root,conf);write_csv(a.out/'shared_speed_diagnostics.csv',comparisons)
    groups=defaultdict(list)
    for row in read_rows(a.out/'corridor_day_comparisons.csv'):
        if row['split']!='test' or row['window']!='am' or not row['abs_historic_error_min']:continue
        direction=next(key for key,ids in DIRECTION.items() if row['link_id'] in ids)
        groups[row['quality_rule'],row['date'],direction].append(row)
    out=[]
    for quality in RULES:
        bucket=[data for key,data in groups.items() if key[0]==quality]
        static=fmean(fmean(float(row['abs_static_error_min']) for row in group) for group in bucket)
        benchmark=fmean(fmean(float(row['abs_historic_error_min']) for row in group) for group in bucket)
        out.append(dict(quality_rule=quality,available_day_direction_groups=len(bucket),static_mae_min=static,
                        historic_mae_min=benchmark,relative_reduction=1-benchmark/static))
    write_json(a.out/'direction_balanced_sensitivity.json',out)
    print(json.dumps(out,indent=2))
