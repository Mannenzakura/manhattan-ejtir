"""County census of state-designated 2024 AADT sections matched without loading assigned traffic."""
from pathlib import Path
from collections import Counter,defaultdict
import hashlib,json,re,csv,sys,argparse
import numpy as np,pandas as pd
from shapely import STRtree,from_wkb,from_wkt,Point,line_merge
from shapely.ops import transform
from pyproj import Transformer
import pyogrio as ogr

def canonical(name):
    name=re.sub(r'(\d+)(?:st|nd|rd|th)\b',r'\1',str(name).lower())
    terms={'w':'west','e':'east','st':'street','ave':'avenue','av':'avenue','rd':'road','blvd':'boulevard','ft':'fort','dr':'drive','pkwy':'parkway','pl':'place','first':'1','second':'2','third':'3','fourth':'4','fifth':'5','sixth':'6','seventh':'7','eighth':'8','ninth':'9','tenth':'10'}
    s=' '.join(terms.get(w,w) for w in re.findall('[a-z0-9]+',name))
    return {'avenue of the americas':'6 avenue','fdr drive':'franklin d roosevelt drive'}.get(s,s)
def axis(name):
    return re.sub(r'^(?:east|west) (\d+ street)$',r'\1',canonical(name))
def aligned(g,s):
    # The entire line lies inside the publisher buffer; projected length and three local tangent tests prevent cross-street matches.
    if not s.buffer(12).covers(g):return False
    pts=[g.interpolate(q,normalized=True) for q in [0,.14,.16,.49,.51,.84,.86,1]]
    chain=np.array([s.project(p) for p in pts])
    if abs(chain[-1]-chain[0])<.91*g.length:return False
    for i,j in [(1,2),(3,4),(5,6)]:
        x,y=pts[i],pts[j]; a,b=s.interpolate(chain[i]),s.interpolate(chain[j])
        v=np.array([x.x-y.x,x.y-y.y]);u=np.array([a.x-b.x,a.y-b.y])
        if float(u@v)<.9659*np.linalg.norm(u)*np.linalg.norm(v) or np.linalg.norm(u)<.002: return False
    return True
def main():
    p=argparse.ArgumentParser();p.add_argument('--gdb',type=Path,required=True);p.add_argument('--full',type=Path,required=True);p.add_argument('--policy',type=Path,required=True);p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    out=args.out;out.mkdir(exist_ok=True,parents=True)
    m,_,w,vals=ogr.raw.read(args.gdb,layer='AADT_2024',where="FIPS='061'");d=pd.DataFrame(dict(zip(m['fields'],vals)));d['shape']=[line_merge(from_wkb(a)) if a else None for a in w]
    l=pd.read_csv(args.full,low_memory=False,dtype={'segment_id':str});l=l[l.is_connector==0].reset_index(drop=True);freq=Counter(l.segment_id);proj=Transformer.from_crs(4326,26918,always_xy=True).transform
    geo=[transform(proj,from_wkt(g)) for g in l.geometry];tree=STRtree(geo)
    pol=json.loads(args.policy.read_bytes());blocked=set(str(k).zfill(7) for k in pol['blocked_segments']);skip={axis(a) for a in pol['axes']}
    cnt=Counter(d.RCSTA); candidates=[];audit=[]
    for r in d.itertuples():
        station=int(r.RCSTA)
        b=dict(station=station,road=str(r.RdName),begin=str(r.BegDesc),end=str(r.EndDesc),flag=str(r.AE_FLAG).strip(),last_year=int(r.YEAR_LAST_ACT or 0),AADT=float(r.AADT or 0))
        s=r.shape
        def reject(why):audit.append({**b,'reason':why})
        if cnt[r.RCSTA]!=1:reject('duplicate state station');continue
        if str(r.Oneway).strip()!='Y':reject('all-direction AADT on unresolved/two-way section');continue
        if b['flag'] not in ('A','F') or not b['AADT']>0:reject('missing assigned 2024 AADT');continue
        if s is None or s.geom_type!='LineString' or s.length<30:reject('geometry is incomplete');continue
        is_code=bool(re.search(r'\b(exit|at|ramp|interchange)\b',b['road'],re.I))
        if axis(b['road']) in skip:reject('calibration corridor');continue
        matches=[]
        for i in tree.query(s.buffer(12)):
            i=int(i);g=geo[i];sid=l.segment_id.iat[i];names={axis(a) for a in str(l.street.iat[i]).split(' | ')}
            if sid in blocked or names&skip or freq[sid]!=1:continue
            if is_code:
                if not s.buffer(4).covers(g):continue
            elif axis(b['road']) not in names:continue
            if not aligned(g,s):continue
            a=s.project(Point(g.coords[0]));z=s.project(Point(g.coords[-1]))
            matches.append(dict(**b,link_id=int(l.link_id.iat[i]),original_link_id=l.original_link_id.iat[i],segment_id=sid,from_node=int(l.from_node_id.iat[i]),to_node=int(l.to_node_id.iat[i]),road_length_m=s.length,begin_m=a,end_m=z,model_length_m=g.length,kind='bounded route-coded geometry' if is_code else 'street names and bounded geometry'))
        if not matches:reject('no fully supported independent one-way LION directions');continue
        if len(set(np.sign(v['end_m']-v['begin_m']) for v in matches))!=1:reject('mixed orientations');continue
        ordered=sorted(matches,key=lambda v:min(v['begin_m'],v['end_m']))
        if any(min(y['begin_m'],y['end_m'])+8<max(x['begin_m'],x['end_m']) for x,y in zip(ordered,ordered[1:])):reject('parallel overlapping same-station spans');continue
        candidates+=matches;reject('geometrically matched')
    used=Counter(r['link_id'] for r in candidates);outrows=[r for r in candidates if used[r['link_id']]==1];outrows.sort(key=lambda r:(r['station'],r['link_id']))
    pd.DataFrame(outrows).to_csv(out/'section_support.csv',index=False);pd.DataFrame(audit).to_csv(out/'section_disposition.csv',index=False)
    print('state inventory',len(audit),'individually covered unambiguous directions',len(outrows),'unique sections',len({r['station'] for r in outrows}),flush=True)
if __name__=='__main__':main()

