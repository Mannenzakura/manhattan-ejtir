"""Recreate city-registered NYC DOT observations and official V inputs from the carried four-date extract."""
import argparse,csv,datetime as dt,hashlib,json,statistics
from collections import defaultdict
from pathlib import Path
from midtown_speeds import evaluate,map_readers,table
ID='nycdot_2023_manhattan_probe_four_wednesdays'
DATES=('2023-04-12','2023-05-10','2023-09-13','2023-10-11')
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p,rows):
    if not rows:raise ValueError('empty output '+str(p))
    with p.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def audit(city):
    src=next(x for x in json.loads((city/'connection_manifest.json').read_bytes())['layers'] if x['source']==ID)
    raw=city/src['carried_as']
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=src['checksum']:raise ValueError('raw receipt mismatch')
    rows=read(raw);by=defaultdict(list);byday=defaultdict(list);indices=set()
    for r in rows:
        ix=(r['sid'],r['median_calculation_timestamp'])
        if ix in indices:raise ValueError('duplicate reader-time')
        indices.add(ix);by[r['sid']].append(r);byday[ix[1][:10]].append(r)
    if tuple(sorted(byday))!=DATES:raise ValueError('wrong cohort dates')
    tr=read(city/'pipeline/params/s3_speed_training_geometry.csv')
    blocked_sid={r['sid'] for r in tr};blocked_links={k for r in tr for k in r['links'].split('|')}
    blocked_streets=('23rd ','34th ','42nd ','lexington avenue','3rd avenue','6th avenue')
    if set(DATES)&{r['date'] for r in tr}:raise ValueError('training overlap')
    model=city/'model';flows={r['link_id']:r for r in table(model,'link_flow') if r['period']=='AM'}
    mappings=map_readers(by,model);valid=defaultdict(list);det=[]
    for d in DATES:
        groups=defaultdict(list)
        for r in byday[d]:groups[r['sid']].append(r)
        clock=[];nxt=dt.datetime.fromisoformat(d+'T07:15:00')
        for t in sorted({dt.datetime.fromisoformat(r['median_calculation_timestamp']) for r in byday[d]}):
            if t>=nxt:clock.append(t);nxt=t+dt.timedelta(minutes=15)
        obs,_=evaluate({k:mappings[k] for k in groups},groups,flows,clock,15,3)
        for r in obs:
            k=r['link_id'];sid=r['reader_sid'];street=r['street'].lower()
            if k in blocked_links or sid in blocked_sid or street.startswith(blocked_streets):continue
            valid[k].append(r['observed_speed_kph']);det.append(dict(day=d,sid=sid,street=r['street'],link_id=k,kph=r['observed_speed_kph'],windows=r['detector_windows'],tags=r['tag_traversals']))
    obs=[dict(entity_id=k,observed_value=round(statistics.harmonic_mean(v),8)) for k,v in sorted(valid.items(),key=lambda kv:int(kv[0]))]
    if len(obs)<10:raise ValueError('insufficient single-link support')
    ev=city/'evidence';p=ev/'s3_2023_dotspeed';p.mkdir(exist_ok=True)
    write(p/'observed_speed.csv',obs);write(p/'eligible_link_days.csv',det)
    nmae=sum(abs(float(flows[r['entity_id']]['speed_kph'])-r['observed_value']) for r in obs)/sum(r['observed_value'] for r in obs)
    m=read(city/'evidence_matrix.csv');r=next(r for r in m if r['quantity']=='congestion_speed')
    if r['secondary_source']!='trmg2_congested_speed':raise ValueError('check planning-prior source')
    r.update(primary_source=ID,primary_family='probe_speed',observation_method='Directed NYC DOT electronic-tag reader-pair travel times on Manhattan streets, weekday AM in four 2023 cohorts. Single links only; NYC DOT data were measured before the 2024 model reference date.',note=f'{len(obs)} unique directed 49th/57th St links; 15m geometry and 10% length tolerances, 3+ tags and three clock hours, equal qualifying daily harmonic mean. Calibration streets/edge IDs/reader IDs and dates excluded; one agency and two streets limit transfer. Unfitted TRMG2 is external planning context.')
    write(city/'evidence_matrix.csv',m)
    ag=read(ev/'evidence_agreement.csv');r=next(r for r in ag if r['quantity']=='congestion_speed')
    r.update(metric='normalised_mae',evidence_source=ID,observed_file='evidence/s3_2023_dotspeed/observed_speed.csv',value=round(nmae,8),observed_basis='Publisher travel distance divided by mean non-overlapping 15-minute window median time, four 2023 Wednesdays 07:00-10:00 NYC. Equal date weight; same 2024 model AM.',note='Predeclared geographic and temporal holdout. Two Midtown crosstown streets, transponder traffic only. Across years and detectors coverage is uneven; corridor readings were not copied to constituent links.')
    write(ev/'evidence_agreement.csv',ag)
    print(f'{len(obs)} unique directed edges, NMAE {nmae:.9f}')
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--bundle',type=Path,required=True);audit(ap.parse_args().bundle.resolve())

