"""Replay NYSDOT 2019 AM recorder observations against the current directed city model.
Run after model generation and Sprint 4 evidence replay with the working city directory."""
import argparse,hashlib,json,collections,math
from pathlib import Path
import numpy as np,pandas as pd
from scipy.stats import spearmanr
from pyproj import Transformer
from shapely import from_wkt,Point
from shapely.ops import transform
from state_diagnostics import regional_rows,HEAD,direction_heading,offset,norm
from s4_counts import axis
STATE='nysdot_region11_2019_hourly'
def sha(f):
    with f.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def main(city):
    city=Path(city); dest=city/'evidence/s5_flow_address';dest.mkdir(parents=True,exist_ok=True)
    root=city/'pipeline/params/network_inputs'
    ss={r['source']:r for r in json.loads((city/'connection_manifest.json').read_bytes())['layers']}
    files=[]
    for name in [STATE,'nysdot_2019_new_york_aadt']:
        r=ss[name];f=city/r['carried_as'];assert sha(f)==r['checksum'],f'Input mismatch {name}';files.append(f)
    g=json.loads((city/'pipeline/params/s5_flow_address/address_geography.json').read_bytes())
    assert ss['nysdot_static_2025_inventory']['checksum']==g['source_sha256']
    observations=regional_rows(*files);source=collections.defaultdict(list)
    for r in observations:
        direction=int(r['FederalDirection']);a=[r['AvgWeekdayInterval_'+str(i)] for i in (8,9,10)]
        if direction in HEAD and str(r['VehicleAxleCode'])=='1' and all(np.isfinite(v) and v>=0 for v in a):
            source[(int(r['RCSTA']),direction)].append((r,float(np.mean(a))))
    streets=pd.read_csv(root/'physical_links.csv.gz',dtype={'link_id':str,'segment_id':str},low_memory=False).set_index('link_id')
    street_at=collections.defaultdict(set)
    for road in streets.itertuples():
        tags={norm(s) for s in str(road.street).split(' | ')}
        street_at[road.from_node_id].update(tags);street_at[road.to_node_id].update(tags)
    proj=Transformer.from_crs(4326,26918,always_xy=True).transform
    rec=[]
    for q in g['frozen_published_coordinate_sites']:
        kk=(q['station'],q['direction']);values=source[kk]
        assert len(values)==1 and np.isfinite(values[0][0]['LATITUDE']+values[0][0]['LONGITUDE']),kk
        rec.append(dict(**q,cohort='published_coordinate',placement=values[0][0]['SpecificRecorderPlacement'],observed_value=values[0][1]))
    for (station,fd),values in sorted(source.items()):
        if len(values)!=1 or str(station) not in g['geography_only']:continue
        r,q=values[0]
        if np.isfinite(r['LONGITUDE']+r['LATITUDE']):continue
        dat=offset(r['SpecificRecorderPlacement'])
        if dat is None:continue
        metres,side,road=dat
        if not 15<=metres<=150:continue
        ssn=g['geography_only'][str(station)];route=ssn['route'];path=streets.loc[route]
        if axis(norm(str(r['RoadwayName'])))!=axis(norm(str(ssn['road']))):continue
        assert path.from_node_id.tolist()[1:]==path.to_node_id.tolist()[:-1],station
        nodes=[path.from_node_id.iloc[0],*path.to_node_id.tolist()]
        cross=[k for k,n in enumerate(nodes) if any(axis(norm(s))==axis(road) for s in street_at[n])]
        if len(cross)!=1:continue
        p=cross[0];lines=[transform(proj,from_wkt(w)) for w in path.geometry];cum=np.r_[0,np.cumsum([line.length for line in lines])]
        origin=Point(lines[0].coords[0] if p==0 else lines[p-1].coords[-1]);found=[]
        for sign in (-1,1):
            z=cum[p]+sign*metres
            if not 0<z<cum[-1]:continue
            k=np.searchsorted(cum,z)-1;line=lines[k];t=z-cum[k];pt=line.interpolate(t)
            dx,dy=pt.x-origin.x,pt.y-origin.y
            component=dy if side=='n' else dx if side=='e' else -dy if side=='s' else -dx
            if component<.70*metres or min(t,line.length-t)<8:continue
            a=line.interpolate(t-2);b=line.interpolate(t+2)
            if abs((direction_heading(a.coords[0],b.coords[0])-HEAD[fd]+180)%360-180)>35:continue
            found.append(route[k])
        if len(found)==1:rec.append(dict(station=station,direction=fd,original_link_id=found[0],cohort='published_offset',placement=r['SpecificRecorderPlacement'],observed_value=q))
    df=pd.DataFrame(rec)
    assert df.station.is_unique and df.original_link_id.is_unique
    assert df.original_link_id.str.rsplit('_',n=1).str[0].is_unique, 'Physical station segments overlap'
    assert df.groupby('cohort').size().to_dict()=={'published_coordinate':24,'published_offset':2},'Frozen geographic support changed'
    current=pd.read_csv(city/'model/link.csv',usecols=['link_id','original_link_id','is_connector'],dtype={'original_link_id':str})
    lookup=current[current.is_connector==0].set_index('original_link_id').link_id
    assert lookup.index.is_unique,'Duplicate original road identifier'
    df['entity_id']=df.original_link_id.map(lookup);assert df.entity_id.notna().all(),'Restore all held-out physically matched roads'
    df['entity_id']=df.entity_id.astype(int);assert df.entity_id.is_unique
    # No assigned volume or speed is accessed until cohort and physical links are fixed.
    obs_path=dest/'observed.csv'
    df[['entity_id','observed_value']].to_csv(obs_path,index=False,lineterminator='\n')
    df.to_csv(dest/'spatial_provenance.csv',index=False,lineterminator='\n')
    flows=pd.read_csv(city/'model/link_flow.csv').query("period=='AM'").set_index('link_id').flow_vph
    summary={}
    for name,group in [('all',df),*df.groupby('cohort')]:
        m=flows.loc[group.entity_id].to_numpy();o=group.observed_value.to_numpy()
        summary[name]=dict(n=len(group),rho=float(spearmanr(o,m).statistic) if np.ptp(m)>0 and np.ptp(o)>0 else None,model_mass_share=float(m.sum()/flows.sum()),model_zeros=int((m==0).sum()))
    (dest/'cohorts.json').write_text(json.dumps(summary,indent=2,allow_nan=False)+'\n',encoding='utf8')
    matrix_file=city/'evidence_matrix.csv';table=pd.read_csv(matrix_file,keep_default_na=False,dtype=str)
    ix=table.quantity=='link_volume';assert ix.sum()==1 and table.loc[ix,'primary_source'].iloc[0]==STATE
    table.loc[ix,'observation_method']='Average weekday AM (07-10), one direction per distinct NYSDOT recorder. Published coordinates or a uniquely resolvable signed intersection offset on an independent one-way state section. Calibration corridors and sites excluded.'
    table.loc[ix,'note']='26 separate sites. 24 have published coordinates and 2 have interpolated locations from recorder placement text. All-vehicle counts versus household-auto assignments; rank and both unscaled cohorts disclosed. Retain zero predicted flows.'
    table.to_csv(matrix_file,index=False,lineterminator='\n')
    agfile=city/'evidence/evidence_agreement.csv';ag=pd.read_csv(agfile,keep_default_na=False,dtype=str)
    mask=(ag.quantity=='link_volume')&(ag.evidence_source==STATE)
    assert mask.sum()==1
    ag.loc[mask,'value']=str(summary['all']['rho'])
    ag.loc[mask,'observed_file']='evidence/s5_flow_address/observed.csv'
    ag.loc[mask,'observed_basis']='2019 NYSDOT weekday all-vehicle mean vph, 07-10, one direction per physical station. 24 published coordinates plus 2 unique reported cross-street offsets. Group evidence in evidence/s5_flow_address.'
    ag.loc[mask,'note']='Non-household and commercial vehicles are included in the traffic count. Coordinates of the two offset-only observations are derived; zero assigned volumes are retained. No observed value was propagated to neighboring links or used to fit the model.'
    ag.to_csv(agfile,index=False,lineterminator='\n')
    (city/'evidence_agreement.csv').write_bytes(agfile.read_bytes())
    return summary
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--city',type=Path,required=True)
    print(json.dumps(main(p.parse_args().city),indent=2))

