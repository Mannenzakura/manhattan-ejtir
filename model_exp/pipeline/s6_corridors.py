"""Compare measured end-to-end times and audit uniform within-route allocation on matched network geometry."""
import argparse, csv, hashlib, json, re
from pathlib import Path
import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from shapely.ops import unary_union,substring
from shapely.geometry import Point,LineString
import sys
SRC='nycdot_nbe_11_routes_8_quarterly_am'
SOUTH={4616328,4616333}
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def calc(city,control,out,members=None):
    sys.path.insert(0,str(city/'pipeline'))
    from check_probe_corridors import decode_polyline
    out.mkdir(exist_ok=True,parents=True)
    paths=json.loads((control/'route_geometry.json').read_bytes())
    receipt=json.loads((control/'nbe_fixed.receipt.json').read_bytes())
    src=city/'evidence/sources'/('s6_'+SRC+'.csv')
    if not src.is_file():src=control/'nbe_fixed.csv'
    assert sha(src)==receipt['sha256']==receipt['second_sha256']
    obs=pd.read_csv(src);assert len(obs)==receipt['rows']
    link=pd.read_csv(city/'model/link.csv',low_memory=False).set_index('link_id')
    flow=pd.read_csv(city/'model/link_flow.csv').set_index('link_id')
    if members is not None:
        m=pd.read_csv(members).set_index('member');assert m.index.is_unique
    else:m=None
    project=Transformer.from_crs(4326,32618,always_xy=True).transform
    times=pd.to_datetime(obs.data_as_of)
    obs['day']=times.dt.strftime('%Y-%m-%d')
    obs['hour']=times.dt.hour;obs['slot']=times.dt.floor('5min')
    shape_cache={};records=[];slices=[];design={};profiles=[];accepted=[]
    for rid,grp in obs.groupby('link_id'):
        route=paths[str(rid)];orig=list(map(int,route['directed_path'].split(';')))
        segs=[]; weights={}
        for j,k in enumerate(orig):
            pct=route['first_fraction'] if j==0 else route['last_fraction'] if j==len(orig)-1 else 1.0
            if m is None:
                if k not in link.index:break
                nk=k;st=0.;segment_dist=float(link.at[nk,'length_km'])
            else:
                if k not in m.index:break
                o=m.loc[k];nk=int(o.macro_id);st=o.start_km;segment_dist=o.end_km-o.start_km
            if nk not in shape_cache:
                shape_cache[nk]=shapely.transform(shapely.from_wkt(link.at[nk,'geometry']),project,interleaved=False)
            full=float(link.at[nk,'length_km']);lo=st/full;hi=(st+segment_dist)/full
            if j==0:lo=hi-pct*segment_dist/full
            elif j==len(orig)-1:hi=lo+pct*segment_dist/full
            segs.append(substring(shape_cache[nk],max(0,min(1,lo)),max(0,min(1,hi)),normalized=True))
            weights[nk]=weights.get(nk,0)+pct*segment_dist/full
        full_path=len(segs)==len(orig)
        ok_geom=False;worst_trace=None
        if full_path:
            full_geom=unary_union(segs);worst_trace=0
            variants=grp.encoded_poly_line.unique()
            # The exporter repeats escapes before vertical bars over calendar time.
            # Use an actual published encoding only when every other symbol, the
            # independent coordinate string and the point count are unchanged.
            signature=lambda s:re.sub(re.escape(chr(92))+r'+(?=\|)',lambda _:chr(92),s)
            same=len({signature(v) for v in variants})==1 and len(grp[['link_points','encoded_poly_line_lvls']].drop_duplicates())==1
            published_shortest=min(variants,key=len)
            for day,g in grp.groupby('day'):
                shapes=g[['encoded_poly_line','encoded_poly_line_lvls','link_points']].drop_duplicates()
                offsets=[]
                for rr in shapes.itertuples(index=False):
                    try:
                        # Normalize known JSON exporter escapes and check the published independent prefix.
                        ss=pd.Series(dict(link_id=rid,encoded_poly_line=published_shortest if same else rr.encoded_poly_line,encoded_poly_line_lvls=rr.encoded_poly_line_lvls,link_points=rr.link_points))
                        coords=decode_polyline(ss)
                        line=shapely.transform(LineString(coords),project,interleaved=False)
                        along=np.linspace(0,line.length,max(3,int(line.length//30)+1))
                        offsets.append(max(max(full_geom.distance(line.interpolate(v)) for v in along),line.hausdorff_distance(full_geom)))
                    except (ValueError,IndexError):offsets.append(float('inf'))
                worst_trace=max(worst_trace,max(offsets))
            ok_geom=worst_trace<=50
        for day,g in grp.groupby('day'):
            obs_ok=g[(g.status==0)&(g.travel_time>0)&(g.speed>0)&~g.slot.duplicated(keep=False)]
            valid=len(obs_ok)>=18 and obs_ok.hour.nunique()==3
            records.append(dict(route=int(rid),date=day,all_rows=len(g),valid_slots=len(obs_ok),valid_hours=obs_ok.hour.nunique(),eligible=valid,mean_seconds=obs_ok.travel_time.mean() if valid else None))
        daily=[q['mean_seconds'] for q in records if q['route']==rid and q['eligible']]
        eligible=full_path and ok_geom and len(daily)>=2
        result=dict(route=int(rid),street=grp.link_name.iloc[0],source_members=len(orig),model_directions=len(weights),all_members=full_path,trace_at_m=worst_trace if worst_trace is not None and np.isfinite(worst_trace) else None,geometry_pass=ok_geom,valid_days=len(daily),observed_seconds=np.mean(daily) if daily else None,model_seconds=None,measured_route_kph=None,model_route_kph=None,heldout_by_geography=False,single_arc=False)
        if eligible:
            lkm=sum(link.at[k,'length_km']*w for k,w in weights.items());tmod=60*sum(flow.at[k,'time_min']*w for k,w in weights.items())
            result.update(model_seconds=tmod,model_route_kph=lkm*3600/tmod,measured_route_kph=3600*lkm/np.mean(daily))
            design[rid]=weights
        profiles.append(result)
    blocked=set(k for rid in SOUTH for k in paths[str(rid)]['directed_path'].split(';'))
    for r in profiles:
        rid=r['route']
        spec=r['geometry_pass'] and not set(paths[str(rid)]['directed_path'].split(';'))&blocked and r['model_route_kph'] is not None
        r['heldout_by_geography']=bool(spec)
        if not spec:continue
        weights=design[rid];r['single_arc']=len(weights)==1 and .90<=list(weights.values())[0]<=1.10
        accepted.append(r)
        for k,w in weights.items():slices.append(dict(route=rid,entity_id=k,matched_fraction=w,route_proxy_kph=r['measured_route_kph'],model_link_kph=flow.at[k,'speed_kph']))
    ids=sorted(set(k for r in accepted for k in design[r['route']]))
    A=np.array([[design[r['route']].get(k,0) for k in ids] for r in accepted])
    if len(accepted):
        _,ss,vt=np.linalg.svd(A,full_matrices=False);rank=int(np.linalg.matrix_rank(A))
        ident=int(np.sum(np.square(vt[:rank]).sum(axis=0)>1.-1e-9))
        observed=np.array([r['observed_seconds'] for r in accepted])
        pred=np.array([r['model_seconds'] for r in accepted]);error=np.abs(pred-observed).sum()/observed.sum()
    else:ident=rank=0;error=None
    summary=dict(source_sha256=receipt['sha256'],source_rows=len(obs),dates=len(receipt['dates']),routes=len(paths),geometry_complete=sum(r['geometry_pass'] for r in profiles),quality_two_days=sum(r['model_seconds'] is not None for r in profiles),strict_geographic_holdout_routes=len(accepted),unique_directions_in_holdout=len(ids),independent_travel_time_equations=rank,identified_individual_link_times=ident,native_single_arc=sum(r['single_arc'] for r in accepted),route_time_NMAE=error,model_scope='2024 weekday 7–10 AM in NYC; equal valid-date weight; direct speed is length divided by mean time. Held-out excludes all southern FDR calibration physical directions.',projection_scope='Each corridor constrains one length-weighted sum of traversal times. The constant-speed map is an explicitly assumed visualization and sensitivity check, with one spatial cluster per measured corridor.')
    pd.DataFrame(records).to_csv(out/'days.csv',index=False)
    pd.DataFrame(profiles).to_csv(out/'corridors.csv',index=False)
    pd.DataFrame(slices).to_csv(out/'constant_speed_projection.csv',index=False)
    (out/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf8')
    print(json.dumps(summary,default=float))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('city',type=Path);p.add_argument('controls',type=Path);p.add_argument('out',type=Path);p.add_argument('--members',type=Path);a=p.parse_args();calc(a.city.resolve(),a.controls.resolve(),a.out.resolve(),a.members)

