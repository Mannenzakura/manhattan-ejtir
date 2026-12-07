"""Copy only the four earlier geometry-matched chains and recompute their static model times."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
BUILD=HERE.parents[1]


def read_rows(file):
    function=gzip.open if file.suffix=='.gz' else open
    with function(file,'rt',encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def file_in(model,name):
    path=model/(name+'.csv')
    return path if path.exists() else model/(name+'.csv.gz')


def deescape(line):
    # Feed exports literal repeated escape characters in front of the Google polyline "|".
    # Restrict this transform to the four frozen FDR IDs and compare with a verified reference.
    return re.sub(r'\\+(?=\|)',lambda m:chr(92)*(len(m.group())%2),line)


def check_polyline(line,levels):
    ints=[];value=shift=0
    for c in line:
        n=ord(c)-63
        if not 0<=n<=63:raise ValueError('Invalid polyline character')
        value|=(n&31)<<shift
        if n&32:shift+=5;continue
        ints.append(~(value>>1) if value&1 else value>>1);value=shift=0
    if shift or len(ints)!=2*len(levels):raise ValueError('Invalid decoded coordinate count')
    lat=lon=0
    for dlat,dlon in zip(ints[::2],ints[1::2]):
        lat+=dlat;lon+=dlon
        if not 40.65<lat/1e5<40.85 or not -74.05<lon/1e5<-73.90:
            raise ValueError('Reference polyline outside Manhattan')


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--prior',type=Path,default=BUILD/'manhattan/evidence/traffic_speed_corridors.csv')
    a.add_argument('--oct9',type=Path,default=BUILD/'evidence_raw/traffic_hourly_manhattan_20241009_am.csv')
    a.add_argument('--model',type=Path,default=BUILD/'manhattan/model')
    a.add_argument('--out',type=Path,default=HERE/'frozen_corridors.json')
    args=a.parse_args()
    control=json.loads((HERE/'protocol.json').read_bytes())
    linkfile,flowfile=file_in(args.model,'link'),file_in(args.model,'link_flow')
    links={r['link_id']:r for r in read_rows(linkfile)}
    flow={r['link_id']:float(r['time_min']) for r in read_rows(flowfile)}
    reference={r['link_id']:r for r in read_rows(args.oct9)}
    corridor={}
    for row in read_rows(args.prior):
        key=row['link_id']
        if int(key) not in control['corridors']:continue
        if row['geometry_result']!='accepted':raise ValueError('Missing geographic reference')
        ids=row['directed_path'].split(';')
        fractions=[float(row['first_fraction'])]+[1.]*(len(ids)-2)+[float(row['last_fraction'])]
        if any(links[u]['to_node_id']!=links[v]['from_node_id'] for u,v in zip(ids,ids[1:])):
            raise ValueError('Frozen directed chain is discontinuous')
        model_am=sum(w*flow[edge] for w,edge in zip(fractions,ids))
        free=sum(w*60.*float(links[edge]['length_km'])/float(links[edge]['free_speed_kph']) for w,edge in zip(fractions,ids))
        if abs(model_am-float(row['model_am_min']))>1e-8 or abs(free-float(row['model_free_min']))>1e-8:
            raise ValueError('Model or archived route times changed')
        record=reference[key]
        line=deescape(record['encoded_poly_line'])
        check_polyline(line,record['encoded_poly_line_lvls'])
        corridor[key]={k:row[k] for k in ['link_name','directed_path','first_fraction','last_fraction','start_offset_m',
                                            'end_offset_m','max_trace_offset_m','path_length_km','shape_length_km']}
        corridor[key].update(model_am_min=model_am,model_free_min=free,reference_encoded=line,reference_levels=record['encoded_poly_line_lvls'],
                             reference_points=record['link_points'])
    if set(corridor)!={str(k) for k in control['corridors']}:raise ValueError('Missing reference corridor')
    payload={'input_sha256':{name:sha(path) for name,path in [('link',linkfile),('link_flow',flowfile),('oct9_reference',args.oct9),('prior',args.prior)]},
             'corridors':corridor}
    args.out.write_text(json.dumps(payload,indent=2)+'\n',encoding='utf-8')
    print('Verified directed route and static times of',len(corridor),'corridors')


if __name__=='__main__':main()
