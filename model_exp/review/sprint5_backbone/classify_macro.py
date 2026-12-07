"""Geometry/official attributes only. These fields exclude lane count, speed, capacity, modeled flows and observed volumes."""
from pathlib import Path
import argparse,hashlib,json,sys,collections,gzip
import numpy as np,pandas as pd,pyogrio,shapely as sh
from shapely.ops import transform
from pyproj import Transformer
P=Path(__file__).resolve().parent
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(city,lion,state,out):
    out.mkdir(parents=True,exist_ok=True);sys.path.insert(0,str(city/'pipeline'))
    from s4_counts import canonical
    src={m['source']:m for m in json.loads((city/'connection_manifest.json').read_bytes())['layers']}
    for name,path in [('nyc_lion',lion),('nysdot_static_2025_inventory',state)]:assert sha(path)==src[name]['checksum'],name
    physical=city/'pipeline/params/network_inputs/physical_links.csv.gz';net=pd.read_csv(physical,usecols=['link_id','segment_id','geometry','street'],dtype={'segment_id':str});net.segment_id=net.segment_id.str.zfill(7)
    # State and city coding refer to physical centerlines. Use one deterministic directional representative per segment.
    rep=net.sort_values('link_id').drop_duplicates('segment_id').reset_index(drop=True)
    cols=['SegmentID','RW_TYPE','Status','RB_Layer','FCC','Carto_Display_Level','TRUCK_ROUTE_TYPE','FeatureTyp']
    meta,_,_,v=pyogrio.raw.read('/vsizip/{'+lion.resolve().as_posix()+'}/lion/lion.gdb',layer='lion',columns=cols,read_geometry=False)
    ld=pd.DataFrame(dict(zip(meta['fields'],v))).fillna('').map(lambda x:str(x).strip())
    ld=ld[ld.SegmentID.isin(set(rep.segment_id)) & ld.Status.eq('2') & ld.FeatureTyp.isin(['0','A','C']) & ld.RB_Layer.isin(['R','B'])]
    def terms(v):return '|'.join(sorted(set(x for x in v if x)))
    ld=ld.groupby('SegmentID').agg({k:terms for k in ['RW_TYPE','FCC','TRUCK_ROUTE_TYPE','Carto_Display_Level']})
    proj=Transformer.from_crs(4326,26918,always_xy=True).transform
    geo=np.array([transform(proj,sh.from_wkt(w)) for w in rep.geometry]);box=sh.total_bounds(geo)+[-30,-30,30,30]
    path='/vsizip/{'+state.resolve().as_posix()+'}/AADT_2024-2025.gdb'
    meta,_,wk,v=pyogrio.raw.read(path,layer='AADT_2025',columns=['FC_Text','RdName','RCSTA'],bbox=tuple(box))
    fields=pd.DataFrame(dict(zip(meta['fields'],v))); name=[]; fc=[];rc=[];sg=[]
    for j,xx in enumerate(wk):
        if not xx:continue
        g=sh.from_wkb(xx);code=str(fields.FC_Text.iat[j]).strip()
        if code not in {'11','12','14','16','17','18','19'}:continue
        pn=canonical(str(fields.RdName.iat[j]));station=str(fields.RCSTA.iat[j])
        for part in (g.geoms if g.geom_type=='MultiLineString' else (g,)):
            if part.length>0:sg.append(part);name.append(pn);fc.append(code);rc.append(station)
    state_geo=np.array(sg);tree=sh.STRtree(state_geo)
    pp,qq=tree.query(geo,predicate='dwithin',distance=12);g=geo[pp];h=state_geo[qq]
    gl=sh.length(g);hl=sh.length(h)
    maxd=np.zeros(len(pp));worst_cos=np.ones(len(pp))
    for fraction in (.15,.5,.85):
        t=fraction*gl;a=sh.line_interpolate_point(g,t);z=sh.line_locate_point(h,a);maxd=np.maximum(maxd,sh.distance(a,h))
        x=sh.line_interpolate_point(g,np.maximum(0,t-2));y=sh.line_interpolate_point(g,np.minimum(gl,t+2))
        u=sh.line_interpolate_point(h,np.maximum(0,z-2));v=sh.line_interpolate_point(h,np.minimum(hl,z+2))
        dx=sh.get_x(y)-sh.get_x(x);dy=sh.get_y(y)-sh.get_y(x);du=sh.get_x(v)-sh.get_x(u);dv=sh.get_y(v)-sh.get_y(u)
        scale=np.hypot(dx,dy)*np.hypot(du,dv)
        cos=np.abs(dx*du+dy*dv)/np.maximum(scale,1e-12);worst_cos=np.minimum(worst_cos,cos)
    matches=collections.defaultdict(list)
    names=[{canonical(s) for s in str(n).split(' | ')} for n in rep.street]
    for p,q,d,a in zip(pp,qq,maxd,worst_cos):
        if a<.965926:continue # within 15 degrees at three points
        agreed=name[q] in names[p]
        if agreed and d<=12 or d<=4:matches[int(p)].append((bool(agreed),fc[q],rc[q]))
    outrows=[]
    for i,r in rep.iterrows():
        matched=matches[i];named=[m for m in matched if m[0]];chosen=named or matched
        codes={m[1] for m in chosen};states='|'.join(sorted(codes));cert='named_geometry' if named else 'tight_geometry' if matched else 'unmatched'
        if len(codes)>1:cert='conflicting_state_class'
        code=next(iter(codes)) if len(codes)==1 else ''
        ls=ld.loc[r.segment_id] if r.segment_id in ld.index else pd.Series(dtype=str)
        rw=ls.get('RW_TYPE','');cart=ls.get('Carto_Display_Level','');tr=ls.get('TRUCK_ROUTE_TYPE','');rawsource=ls.get('FCC','')
        rwset=set(rw.split('|'));cartset=set(cart.split('|'));trset=set(tr.split('|'))
        if rwset&{'2','3','4','9'}:basis='LION highway, bridge, tunnel or ramp'
        elif code in {'11','12','14','16'}:basis='NYSDOT principal or minor arterial'
        elif code in {'17','18'}:basis='excluded collector pending access'
        elif code=='19':basis='excluded state local pending access'
        elif cartset&{'10','20'}:basis='LION city or borough major-road display'
        elif '3' in trset:basis='LION designated through-truck corridor'
        elif '30' in cartset and '2' in trset:basis='LION neighborhood major-road display and local truck route'
        else:basis='no positive arterial designation'
        keep=basis.startswith(('LION','NYSDOT'))
        outrows.append(dict(segment_id=r.segment_id,state_class=code,state_candidates=states,match_rule=cert,state_station='|'.join(sorted({m[2] for m in chosen})),lion_road_type=rw,lion_carto=cart,lion_truck=tr,lion_fcc=rawsource,keep_by_function=int(keep),basis=basis))
    outframe=pd.DataFrame(outrows).sort_values('segment_id');outframe.to_csv(out/'function_by_segment.csv',index=False,lineterminator='\n')
    json.dump(dict(nysdot=src['nysdot_static_2025_inventory']['checksum'],lion=src['nyc_lion']['checksum'],state_features=len(fields),state_parts=len(sg),link_rows=len(net),distinct_physical_segments=len(rep),state_bbox_26918=box.tolist(),fc_categories=outframe.state_class.value_counts().to_dict(),source_fields=cols+['FC_Text','RdName','RCSTA'],rules='stable centeredline geometric and signed DOT road hierarchy; no lane field or output read',date_semantics='NYCDCP LION 24D, NYSDOT AADT_2025 structural class only (raw 2024/25 fixed GDB)'),(out/'class_receipt.json').open('w'),indent=2)
    print(outframe.basis.value_counts().to_dict(),flush=True)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--city',type=Path,required=True);a.add_argument('--lion',type=Path,required=True);a.add_argument('--state',type=Path,required=True);a.add_argument('--out',type=Path,required=True);n=a.parse_args();run(n.city.resolve(),n.lion,n.state,n.out)

