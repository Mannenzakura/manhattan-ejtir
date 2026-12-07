"""Optional two-way expansion with actual published direction codes and count-year conservation."""
from section_overlay import canonical,axis,aligned
import io,csv,sys,zipfile,json,re,argparse
from pathlib import Path
from collections import Counter,defaultdict
import numpy as np,pandas as pd,pyogrio as ogr
from shapely import STRtree,from_wkb,from_wkt,Point,line_merge
from shapely.ops import transform
from pyproj import Transformer
if (Path(__file__).parent/'count_evidence.py').is_file():
    from count_evidence import norm
else:
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'pipeline'))
    from s6_counts import norm
HEAD={1:0,3:90,5:180,7:270}
def main():
    p=argparse.ArgumentParser()
    for k in ['gdb','full','policy','regional','county','out']:p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    with zipfile.ZipFile(a.regional) as z:
        counts=pd.read_csv(z.open(z.namelist()[0]),encoding='latin-1')
    counts=counts[counts.RC_STATION.str.startswith('04_')&counts.VEHICLE_AXLE_CODE.eq(1)&counts.YEAR.eq(2019)]
    county=pd.read_csv(a.county);county=county[county['count'].gt(0)&~county.station_id.duplicated(keep=False)].set_index('station_id')
    md,_,w,v=ogr.raw.read(a.gdb,layer='AADT_2024',where="FIPS='061'");d=pd.DataFrame(dict(zip(md['fields'],v)));d['geom']=[line_merge(from_wkb(g)) if g else None for g in w];d=d[~d.RCSTA.duplicated(keep=False)]
    l=pd.read_csv(a.full,low_memory=False,dtype={'segment_id':str});l=l[l.is_connector.eq(0)].reset_index(drop=True);proj=Transformer.from_crs(4326,26918,always_xy=True).transform
    geom=[transform(proj,from_wkt(w)) for w in l.geometry];tree=STRtree(geom)
    pol=json.loads(a.policy.read_bytes());blocked={str(k).zfill(7) for k in pol['blocked_segments']};blocked_axes={axis(k) for k in pol['axes']};out=[];aud=[]
    for r in d.itertuples():
        st=int(r.RCSTA);groups=counts[counts.RCSTA.eq(st)];s=r.geom
        if st not in county.index or groups.empty:continue
        c=county.loc[st]
        if str(c.oneway).strip()=='Y' or str(r.Oneway).strip()=='Y':continue
        if s is None or s.geom_type!='LineString' or s.length<30:continue
        if (norm(c.road_name),norm(c.beginning_description),norm(c.ending_description))!=(norm(r.RdName),norm(r.BegDesc),norm(r.EndDesc)):continue
        if axis(r.RdName) in blocked_axes:continue
        if groups.COUNT_ID.nunique()!=1 or groups.FEDERAL_DIRECTION.duplicated().any():continue
        source=groups.set_index('FEDERAL_DIRECTION').AADT.to_dict();fds=set(source)-{0}
        if fds not in ({1,5},{3,7}) or 0 not in source or min(source.values())<=0:continue
        # The raw station's signed AADTs must independently sum to its own all-direction row.
        # County AADT has a distinct annualization. Use the observed, same-year direction fraction
        # for that published county value and disclose both original totals and their discrepancy.
        if abs(sum(source[k] for k in fds)-source[0])>2:continue
        records=[]
        for i in tree.query(s.buffer(12)):
            i=int(i);g=geom[i];names={axis(x) for x in str(l.street.iat[i]).split(' | ')}
            if l.segment_id.iat[i] in blocked or names&blocked_axes or axis(r.RdName) not in names or not aligned(g,s):continue
            headings=[]
            for t in (.15,.5,.85):
                u=g.interpolate(t-.01,normalized=True);v=g.interpolate(t+.01,normalized=True)
                headings.append(np.degrees(np.arctan2(v.x-u.x,v.y-u.y))%360)
            match=[fd for fd in fds if all(abs((h-HEAD[fd]+180)%360-180)<=35 for h in headings)]
            if len(match)!=1:continue
            fd=match[0];x=s.project(Point(g.coords[0]));y=s.project(Point(g.coords[-1]))
            records.append(dict(station=st,road=r.RdName,begin=r.BegDesc,end=r.EndDesc,link_id=int(l.link_id.iat[i]),original_link_id=l.original_link_id.iat[i],direction=fd,station_count_id=groups.COUNT_ID.iloc[0],county_AADT_2019=c['count'],all_directions_AADT=source[0],directional_AADT=source[fd],published_direction_share=source[fd]/source[0],road_length_m=s.length,begin_m=x,end_m=y))
        for fd in sorted(fds):
            b=sorted([v for v in records if v['direction']==fd],key=lambda v:min(v['begin_m'],v['end_m']))
            if any(min(y['begin_m'],y['end_m'])+8<max(x['begin_m'],x['end_m']) for x,y in zip(b,b[1:])):continue
            out.extend(b)
        aud.append(dict(station=st,federal_directions=','.join(str(k) for k in sorted(fds)),declared_2019_count=c['count'],actual_2019_total=source[0],candidate_member_directions=len(records)))
    use=Counter(v['link_id'] for v in out);out=[v for v in out if use[v['link_id']]==1];out.sort(key=lambda r:(r['station'],r['direction'],r['link_id']))
    pd.DataFrame(out).to_csv(a.out/'twoway_support.csv',index=False);pd.DataFrame(aud).to_csv(a.out/'twoway_stations.csv',index=False);print(len(out),len(aud),len(set(v['station'] for v in out)))
if __name__=='__main__':main()

