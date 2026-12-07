"""2019 NYSDOT geocoded AM cross-sections. Validate both station coordinates and signed offset text."""
import argparse,collections,hashlib,json,math,re
from pathlib import Path
import numpy as np
import pandas as pd
import csv,io,zipfile
from pyproj import Transformer
from shapely import from_wkb,from_wkt,STRtree
from shapely.geometry import Point,LineString
from s4_counts import read,save,stats,axis,canonical
P=Path(__file__).resolve().parent
HEAD={1:0,3:90,5:180,7:270}
def norm(s):return canonical(re.sub(r'(\d+)\s+(st|th|nd|rd)\b',r'\1',s or '',flags=re.I)).replace('saint nicholas','st nicholas').strip()
def axis_match(a,b):
    return axis(norm(a))==axis(norm(b))
def offset(text):
    t=text.lower().strip().replace('north of','n/o').replace('east of','e/o').replace('south of','s/o').replace('west of','w/o')
    m=re.match(r'^(\d+(?:\.\d+)?)\s*(?:ft\.?|feet)\s*([nesw])\s*/\s*o\s+(.+?)\W*$',t)
    if not m:return None
    return float(m[1])*.3048,m[2],norm(m[3])
def in_direction(d,dx,dy):
    return (dy if d=='n' else dx if d=='e' else -dy if d=='s' else -dx)>0
def direction_heading(a,b):
    return math.degrees(math.atan2(b[0]-a[0],b[1]-a[1]))%360
def regional_rows(path,road_file):
    name=collections.defaultdict(set)
    for row in read(road_file):name[row['station_id']].add(row['road_name'])
    with zipfile.ZipFile(path) as z:rs=list(csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]),encoding='latin-1')))
    rr=[]
    for r in rs:
        if not r['RC_STATION'].startswith('04_') or r['YEAR']!='2019':continue
        roads=name[str(int(r['RCSTA']))]
        d=dict(RCSTA=r['RCSTA'],RoadwayName=next(iter(roads)) if len(roads)==1 else '',SpecificRecorderPlacement=r['SPECIFIC_RECORDER_PLACEMENT'],AADT=float(r['AADT'] or 'nan'),FederalDirection=int(r['FEDERAL_DIRECTION']),VehicleAxleCode=r['VEHICLE_AXLE_CODE'],LATITUDE=float(r['LATITUDE'] or 'nan'),LONGITUDE=float(r['LONGITUDE'] or 'nan'))
        for i in (8,9,10):d['AvgWeekdayInterval_'+str(i)]=float(r['AVG_WKDAY_INTERVAL_'+str(i)] or 'nan')
        rr.append(d)
    return rr
def main(city,regional=False,root=None,raw=None,roads_file=None,policy_file=None,site_file=None):
    root=root or (P/'state_regional' if regional else P);root.mkdir(exist_ok=True)
    sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
    if regional:
        path=raw or (P/'../../../../optimization/prekit_hamilton/evidence/SC_Volume_AVGWD_R11_2019.zip').resolve()
        roads_file=roads_file or P/'nysdot_2019_new_york_aadt.csv'
        assert sha(path)=='06b02230aa6c4ad932905e216cdca804cb95370c6e4d19a9de94d2a32368d21c'
        assert sha(roads_file)=='753e15af0f0db8b276df8cc91aba577256fc27c839d6144d17410b6a1cf4b6b7'
        rows=regional_rows(path,roads_file);wk=[None]*len(rows)
    else:
        from pyogrio.raw import read as georead
        path=(P/'../speed/short2019.gdb.zip').resolve()
        assert sha(path)=='be1912b24a37544ab45aa80025dbc822c5df40d30d59b1f78dcb86b5ba5d3ed5'
        md,_,wk,data=georead('/vsizip/'+path.as_posix()+'/NYSDOT_TDV_ShortCount_2019.gdb',where="RC_ID='04' AND CountYear=2019")
        rows=[dict(zip(md['fields'],v)) for v in zip(*data)]
    proj=Transformer.from_crs(4326,26918,always_xy=True); nodes=collections.defaultdict(set); where={}; roads=[]; geoms=[]
    for r in read(city/'model/link.csv'):
        if r['is_connector']!='0':continue
        ln=LineString([proj.transform(*p) for p in from_wkt(r['geometry']).coords]);roads.append(r);geoms.append(ln)
        for k,xy in [(r['from_node_id'],ln.coords[0]),(r['to_node_id'],ln.coords[-1])]:nodes[k].add(norm(r['street']));where[k]=Point(xy)
    tree=STRtree(geoms); location=collections.defaultdict(list)
    for node,names in nodes.items():
        for s in names:location[s].append(node)
    flows={r['link_id']:float(r['flow_vph']) for r in read(city/'model/link_flow.csv') if r['period']=='AM'}
    pol=json.loads((policy_file or P/'policy.json').read_bytes()); banned={axis(s) for s in pol['axes']}; site=set(json.loads((site_file or P/'site_only/policy.json').read_bytes())['blocked_segments'])
    inventory=[];good=[];daily=[]
    for r,w in zip(rows,wk):
        fed=int(r['FederalDirection']); obs=[r['AvgWeekdayInterval_'+str(i)] for i in (8,9,10)]; sta=str(r['RCSTA'])
        if str(r['VehicleAxleCode'])!='1' or not all(np.isfinite(v) and v>=0 for v in obs):continue
        if fed==0 and np.isfinite(r['AADT']) and r['AADT']>0:
            daily.append(dict(station=sta,aadt=float(r['AADT']),AM3=sum(obs),am_fraction=sum(obs)/r['AADT']))
        if fed not in HEAD:continue
        street=norm(r['RoadwayName']); placement=r['SpecificRecorderPlacement'] or ''
        flag=dict(station=sta,direction=fed,road=street,placement=placement,lon=r['LONGITUDE'],lat=r['LATITUDE'],n_neighbors=0,entity_id='',segment='',nearest_line_m='',offset_mismatch_m='',entity_conflict='',reason='');inventory.append(flag)
        if not (np.isfinite(r['LONGITUDE']) and np.isfinite(r['LATITUDE'])):flag['reason']='missing publisher coordinates';continue
        if not street:flag['reason']='missing unique registered station road name';continue
        cl=Point(*proj.transform(r['LONGITUDE'],r['LATITUDE']));pt=cl if regional else from_wkb(w)
        if pt.distance(cl)>12:flag['reason']='coordinate columns versus GIS point mismatch';continue
        matches=[]
        for i in tree.query(pt,predicate='dwithin',distance=20):
            l=roads[i]; geom=geoms[i]
            if not axis_match(street,l['street']):continue
            if abs((direction_heading(geom.coords[0],geom.coords[-1])-HEAD[fed]+180)%360-180)>35:continue
            matches.append((geom.distance(pt),l,geom))
        flag['n_neighbors']=len(matches)
        if len(matches)!=1:flag['reason']='zero or multiple signed named model links within 20m';continue
        dist,l,geom=matches[0];flag.update(nearest_line_m=round(dist,2),entity_id=l['link_id'],segment=l['segment_id'].zfill(7))
        if min(pt.distance(Point(geom.coords[0])),pt.distance(Point(geom.coords[-1])))<10:flag['reason']='within 10m of junction';continue
        hint=offset(placement)
        if not hint:flag['reason']='recorder has no parsed cardinal offset and cross-street';continue
        metres,d,cross=hint
        named=set(location.get(cross,[]))
        if not named and re.fullmatch(r'\d+ street',cross):
            named={nd for k,v in location.items() if axis(k)==cross for nd in v}
        if not named:flag['reason']='unmatched named offset cross street';continue
        candidates=[where[k] for k in named if any(axis_match(street,v) for v in nodes[k]) and where[k].distance(pt)<=metres+20 and in_direction(d,pt.x-where[k].x,pt.y-where[k].y)]
        if not candidates:flag['reason']='named street intersection or offset side mismatch';continue
        err=min(abs(x.distance(pt)-metres) for x in candidates);flag['offset_mismatch_m']=round(err,2)
        if err>15:flag['reason']='surveyed offset disagrees with GIS position by >15m';continue
        flag['reason']='position and signed model match';good.append(dict(station=sta,direction=fed,entity_id=l['link_id'],segment=flag['segment'],axis=axis(l['street']),observed_value=float(np.mean(obs)),position_error_m=round(err,2)))
    unique=[]
    for sid,rr in pd.DataFrame(good).groupby('station') if good else []:
        rs=rr.to_dict('records');selected=sorted(rs,key=lambda r:(r['direction'],r['entity_id']))
        if len({r['segment'] for r in rs})==1 and len({(r['direction'],r['entity_id']) for r in rs})==len(rs):unique.append(selected[0])
    mult=collections.Counter(r['segment'] for r in unique); unique=[r for r in unique if mult[r['segment']]==1]
    rr={'all_diagnostic':unique,'spatial_holdout':[r for r in unique if r['segment'] not in site], 'corridor_holdout':[r for r in unique if r['segment'] not in site and r['axis'] not in banned]}
    summary={k:stats(v,flows) for k,v in rr.items()}
    for k in rr:save(root/('state2019_'+k+'.csv'),rr[k])
    save(root/'state2019_all_screened.csv',inventory);save(root/'state2019_aadt_am.csv',daily)
    vals=pd.DataFrame(daily).drop_duplicates('station')
    summary.update(source_sha256=sha(path),county_year_rows=len(rows),actual_directional_rows=len(inventory),unfiltered_unique_stations=len({r['station'] for r in inventory}),screen=dict(collections.Counter(r['reason'] for r in inventory)),aadt_am_sensitivity={'combined_unique_stations':len(vals),'AM3_to_AADT_quantiles_05_50_95':[float(v) for v in vals.am_fraction.quantile([.05,.5,.95])], 'rank_am_vs_aadt':float(vals.AM3.rank().corr(vals.aadt.rank()))})
    (root/'state2019_results.json').write_text(json.dumps(summary,indent=2,allow_nan=False));print(summary)
if __name__=='__main__':
    par=argparse.ArgumentParser();par.add_argument('--city',type=Path,required=True);par.add_argument('--regional',action='store_true');a=par.parse_args();main(a.city.resolve(),a.regional)
