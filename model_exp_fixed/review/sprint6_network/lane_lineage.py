"""Recover independently verifiable original NYC DCP lane field via SegmentID, before testing the separate NYSDOT road count."""
from pathlib import Path
from collections import defaultdict,Counter
import gzip,csv,json,sys,io
from s6_storage import sha,data,read,put,write,promote_lanes
def grab(raw,city):
    from pyogrio.raw import read
    exp=next(r for r in data(city/'connection_manifest.json')['layers'] if r['source']=='nyc_lion')['checksum']; assert sha(raw)==exp
    uri='/vsizip/'+raw.resolve().as_posix()+'/lion/lion.gdb'
    fields=['SegmentID','TrafDir','Number_Travel_Lanes']
    metadata,_,_,columns=read(uri,layer='lion',columns=fields,read_geometry=False)
    arr=dict(zip(metadata['fields'],columns))
    full=defaultdict(set)
    for sid,d,n in zip(*(arr[k] for k in fields)):
        if n is None or str(n).strip()=='':continue
        full[str(sid).zfill(7)].add((str(d),str(n)))
    p=city/'pipeline/params/s6_storage';ids=defaultdict(list)
    with gzip.open(city/'review/sprint6_network/all_arc_members.csv.gz','rt',encoding='utf8',newline='') as f:
        for r in csv.DictReader(f):ids[r['macro_id']].append(r['source_id'])
    checks={k for a in ids.values() for k in a}; out=p/'original_lion_lanes.csv.gz'
    with out.open('wb') as b,gzip.GzipFile(filename='',mode='wb',fileobj=b,mtime=0) as z,io.TextIOWrapper(z,encoding='utf8',newline='') as f:
        wr=csv.writer(f,lineterminator='\n');wr.writerow(['source_id','raw_traffic_direction','raw_travel_lanes'])
        for key in sorted(checks):
            sid=key.split('_')[0]
            for ori,n in sorted(full[sid]):
                if ori not in ('W','A') or key!=sid+'_'+ori:continue
                wr.writerow([key,ori,n])
    put(p/'lane_lineage_receipt.json',dict(source='nyc_lion',edition='24D',raw_sha256=exp,extracted_file=out.name,extracted_sha256=sha(out),fields=fields,filter='Original retained SegmentID, original TrafDir A or W matching directed ID, nonempty Number_Travel_Lanes. Multiple distinct eligible original rows stay visible.'))
if __name__=='__main__':
    grab(Path(sys.argv[1]),Path(sys.argv[2]))

