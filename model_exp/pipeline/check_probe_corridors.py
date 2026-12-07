"""Match named, single-facility FDR corridors using geography alone, then compare measured travel times."""
import argparse
import csv
import re
from collections import defaultdict
from heapq import heappush, heappop
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely import from_wkt
from shapely.geometry import LineString, Point
from shapely.ops import transform

METRES=Transformer.from_crs(4326,32618,always_xy=True).transform
WINDOWS=('am','night')
FDR={4616328,4616329,4616332,4616333}  # all four solely on FDR proper in this feed


def decode_polyline(row):
    # Some literal backslashes are doubled in the archive. The levels field provides
    # a point count, and link_points retains an independent human-readable prefix.
    xys=[(float(lon),float(lat)) for lat,lon in re.findall(r'(40\.\d+),(-7[34]\.\d{3,})',row.link_points)]
    points=len(row.encoded_poly_line_lvls)
    for encoded in (row.encoded_poly_line,row.encoded_poly_line.replace(chr(92)*2+'|','|')):
        vals=[];acc=shift=0
        for char in encoded:
            byte=ord(char)-63
            acc|=(byte&31)<<shift
            if byte&32: shift+=5;continue
            vals.append(~(acc>>1) if acc&1 else acc>>1);acc=shift=0
        if shift or len(vals)!=points*2: continue
        arr=np.cumsum(np.array(vals).reshape(-1,2),axis=0)[:,::-1]/100000
        if len(xys)<3: continue
        ref=LineString(arr)
        if not all(Point(p).distance(ref)<.00010 for p in xys[:-1]): continue
        along=[ref.project(Point(p)) for p in xys[:-1]]
        if any(b<a-.00002 for a,b in zip(along,along[1:])): continue
        return arr
    raise ValueError(f'cannot verify geometry for {row.link_id}')


def load_table(model,name):
    path=model/(name+'.csv')
    return pd.read_csv(path if path.exists() else model/(name+'.csv.gz'),low_memory=False)


def shortest(graph,start):
    dist={start:0.0}; parent={}; pq=[(0.,start)]
    while pq:
        cost,u=heappop(pq)
        if cost!=dist[u]: continue
        for v,w,edge in graph[u]:
            value=cost+w
            if value<dist.get(v,float('inf')):
                dist[v]=value;parent[v]=u,edge;heappush(pq,(value,v))
    return dist,parent


def match(edges,line):
    start=Point(line.coords[0]);end=Point(line.coords[-1])
    graph=defaultdict(list);orig=[];dest=[]
    for edge,(u,v,shape,length,minutes,free_min) in edges.items():
        m=shape.interpolate(.5,normalized=True)
        a=Point(shape.coords[0]);b=Point(shape.coords[-1])
        if line.distance(m)>100 or line.project(b)-line.project(a)<.15*shape.length: continue
        graph[u].append((v,length,edge))
        for anchor,rows in [(start,orig),(end,dest)]:
            gap=anchor.distance(shape)
            if gap<=75:
                fraction=shape.project(anchor,normalized=True)
                rows.append((gap,edge,fraction))
    best=None
    for d0,e0,f0 in orig:
        u0,v0,_,l0,*_=edges[e0]
        dist,parent=shortest(graph,v0)
        for d1,e1,f1 in dest:
            u1,v1,_,l1,*_=edges[e1]
            if e1==e0 or u1 not in dist: continue
            length=(1-f0)*l0+dist[u1]+f1*l1
            if not .90<=length/line.length<=1.10: continue
            rev=[];n=u1
            while n!=v0:
                n,e=parent[n];rev.append(e)
            path=[(e0,1-f0)]+[(edge,1.) for edge in reversed(rev)]+[(e1,f1)]
            cost=d0+d1+abs(length-line.length)*.1
            choice=(cost,d0,d1,length,path)
            if best is None or choice[0]<best[0]: best=choice
    if best is None: return {}
    _,d0,d1,length,path=best
    # Corridor support in the direction of travel checked at 100 m intervals.
    from shapely.ops import unary_union, substring
    shapes=[substring(edges[e][2],1-w,1,normalized=True) if i==0 else substring(edges[e][2],0,w,normalized=True) if i==len(path)-1 else edges[e][2] for i,(e,w) in enumerate(path)]
    road=unary_union(shapes)
    near=[road.distance(line.interpolate(s)) for s in np.linspace(0,line.length,int(line.length/100)+2)]
    if max(near)>100: return {}
    return dict(start_offset_m=round(d0,2),end_offset_m=round(d1,2),max_trace_offset_m=round(max(near),2),
      path_length_km=length/1000, shape_length_km=line.length/1000,
      model_am_min=sum(edges[e][4]*w for e,w in path),model_free_min=sum(edges[e][5]*w for e,w in path),
      directed_path=';'.join(str(e) for e,w in path),first_fraction=path[0][1],last_fraction=path[-1][1])


def run():
    parser=argparse.ArgumentParser();parser.add_argument('--model',type=Path,required=True);parser.add_argument('--am',type=Path,required=True);parser.add_argument('--night',type=Path,required=True);parser.add_argument('--out',type=Path,required=True);a=parser.parse_args()
    links=load_table(a.model,'link');times=load_table(a.model,'link_flow')
    links=links[links.street.eq('FRANKLIN D ROOSEVELT DRIVE')|links.street.eq('FDR DRIVE VIADUCT')]
    links=links.merge(times[['link_id','time_min']],on='link_id',validate='one_to_one')
    edges={r.link_id:(r.from_node_id,r.to_node_id,transform(METRES,from_wkt(r.geometry)),r.length_km*1000,r.time_min,60*r.length_km/r.free_speed_kph) for r in links.itertuples()}
    obs={w:pd.read_csv(getattr(a,w)) for w in WINDOWS}
    results=[]
    for key,rows in obs['am'].groupby('link_id'):
        item=dict(link_id=int(key),link_name=rows.link_name.iloc[0])
        ok=rows.link_points.nunique()==1
        if key in FDR and ok:
            coords=decode_polyline(next(rows.itertuples()))
            line=transform(METRES,LineString(coords)); matched=match(edges,line)
            item.update(matched);item['geometry_result']='accepted' if matched else 'unresolved'
        else: item['geometry_result']='outside single-facility FDR protocol'
        for w,data in obs.items():
            g=data[data.link_id.eq(key)]
            if not g.data_as_of.is_unique: raise ValueError(f'duplicate interval {key} {w}')
            usable=g[g.status.eq(0)&g.speed.gt(0)&g.travel_time.gt(0)]
            item[w+'_frames']=len(usable)
            positive=g[g.speed.gt(0)&g.travel_time.gt(0)]
            item[w+'_positive_all_status_frames']=len(positive)
            if len(positive)>=18:
                item[w+'_all_status_mean_min']=positive.travel_time.mean()/60
            # At least half of the 36 five-minute slots is required for comparison.
            if len(usable)>=18:
                item[w+'_obs_mean_min']=usable.travel_time.mean()/60
                item[w+'_obs_median_min']=usable.travel_time.median()/60
        results.append(item)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    tab=pd.DataFrame(results);tab.to_csv(a.out,index=False)
    print(tab[tab.link_id.isin(FDR)].drop(columns=['directed_path'],errors='ignore').to_string(index=False))
if __name__=='__main__': run()

