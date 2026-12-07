"""Post-freeze observation matching in metres; retain all rejected keys."""
from topology import R,rows,save
from pathlib import Path
from collections import defaultdict,Counter
from datetime import date
import csv,math,statistics,json
from shapely import wkt
from shapely.ops import transform,unary_union
from pyproj import Transformer
B=R/'model_exp';A=R/'analysis'
IT=Path('D:/Downloads/OpenCity_2026/manhattan_build/iteration4')
DEV=IT/'sprint9_probe/case_B_fitted_33_5_floor15'
old=IT/'sprint2/robust_delivery/withdrawal/extracted/manhattan/model/link.csv'
roads=rows(B/'model/link.csv');hist={r['link_id']:r for r in rows(old)}
project=Transformer.from_crs(4326,32618,always_xy=True).transform
state=Transformer.from_crs(2263,32618,always_xy=True).transform
def line(r):return transform(project,wkt.loads(r['geometry']))
panel=set();usedstreets=set()
for base in [DEV,B]:
 ids=set()
 for file in ['s6_volume/macro_section_crosswalk.csv','s3_2023_dotspeed/corridor_crosswalk.csv','night_validation/corridor_crosswalk.csv']:
  ids.update(r['entity_id'] for r in rows(base/'evidence'/file))
 if base==B:ids.update(r['link_id'] for r in rows(B/'pipeline/params/s8_training_exclusion_links.csv'))
 source=rows(base/'model/link.csv')
 panel.update(line(r) for r in source if r['link_id'] in ids)
 usedstreets.update(r['street'] for r in source if r['link_id'] in ids)
panel=unary_union(list(panel))
flow=[{r['link_id']:float(r['flow_vph']) for r in rows(R/b/'model/link_flow.csv')} for b in ('model_exp','model_exp_fixed')]
roads=[(r,line(r)) for r in roads if r['is_connector']=='0']
raw=rows(next((B/'evidence/sources').glob('67e42*')))
out=[]
def match(name,segment,di,pt,reason,val,src,oldid=''):
 vec={'NB':(0,1),'SB':(0,-1),'EB':(1,0),'WB':(-1,0)}.get(di,(0,0))
 cand=[]
 for r,l in roads:
  if r['street']!=name:continue
  x,y=l.coords[0];u,v=l.coords[-1]
  if (u-x)*vec[0]+(v-y)*vec[1]<=0:continue
  dist=pt.distance(l) if pt is not None else float('inf')
  if dist<=60:cand.append((r['segment_id']!=segment,dist,r,l))
 cand.sort(key=lambda c:(c[0],c[1],c[2]['link_id']))
 ok=cand and (len(cand)==1 or cand[0][0]<cand[1][0] or cand[1][1]-cand[0][1]>=10)
 k=cand[0][2]['link_id'] if ok else ''
 near=round(cand[0][3].distance(panel),2) if ok else None
 why=reason or ('geometry unresolved' if not ok else 'prior panel road or within 50 m' if name in usedstreets or near<=50 else 'eligible')
 out.append(dict(source=src,street=name,direction=di,source_segment=segment,old_id=oldid,model_link=k,offset_m=round(cand[0][1],2) if ok else None,prior_panel_distance_m=near,observed_vph=val,baseline=flow[0].get(k),fixed=flow[1].get(k),disposition=why))
for r in rows(B/'review/volume_holdout/heldout_both_tunnels_all_directions.csv'):
 pts=[transform(state,wkt.loads(x['wktgeom'])) for x in raw if str(x['segmentid']).zfill(7)==r['segment_id'] and x['direction']==r['direction'] and x['street']==r['street'] and x['wktgeom']]
 point=pts[len(pts)//2] if pts else None
 if point is None and r['entity_id'] in hist:
  h=hist[r['entity_id']]
  if h['street']==r['street'] and h['segment_id']==r['segment_id']:point=line(h).interpolate(.5,normalized=True)
 match(r['street'],r['segment_id'],r['direction'],point,'previously evaluated historical site',r['all_vehicle_obs_vph'],r['source'],r['entity_id'])
daily=defaultdict(list)
for r in rows(A/'public_bridge_2024.csv'):
 dt=date(*[int(r[k]) for k in ['yr','m','d']])
 if dt.weekday()<5:daily[tuple(r[k] for k in ['street','segmentid','direction','requestid','wktgeom']),dt].append(r)
sites=defaultdict(list)
for (k,dt),rs in daily.items():
 sites.setdefault(k,[])
 if len(rs)==12 and len({(r['hh'],r['mm']) for r in rs})==12:sites[k].append(sum(float(r['vol']) for r in rs)/3)
for (name,seg,di,req,geom),vs in sites.items():
 match(name,seg.zfill(7),di,transform(state,wkt.loads(geom)) if geom else None,'' if vs else 'incomplete AM window',statistics.mean(vs) if vs else None,'NYC ATR request '+req)
save(A/'site_admission.csv',out)
print(Counter(r['disposition'] for r in out))

