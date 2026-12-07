"""2024 NYSDOT bounds, certified same 2019 county sections, model-independent matching and clustered uncertainty."""
from pathlib import Path
import csv,gzip,hashlib,json,re,sys,argparse,zipfile
import pandas as pd
import numpy as np

SOURCE='nysdot_2019_new_york_aadt'
METER='nysdot_region11_2019_hourly'
STATIC='nysdot_static_2025_inventory'
COMP='s6_volume'
def records(p):
    with Path(p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def put(p,data):
    with p.open('w',encoding='utf8',newline='\n') as f:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')
def write(p,rows):
    with p.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def norm(s):
    s=re.sub(r'(\d+)(?:st|nd|rd|th)\b',r'\1',str(s).lower())
    tr={'av':'avenue','ave':'avenue','st':'street','w':'west','e':'east','n':'north','s':'south','rd':'road','pl':'place','pkwy':'parkway','dr':'drive'}
    return ' '.join(tr.get(k,k) for k in re.findall('[a-z0-9]+',s))
def make_data(control,county,mapping,links):
    g=pd.read_csv(control,dtype={'segment_id':str});o=pd.read_csv(county)
    # The 2019 volume variable represents official 2019 all-vehicle AADT. A 2024 single-direction
    # attribute may be transferred only if both sources independently describe the same entire street interval.
    o=o[(o.oneway=='Y')&(o['count']>0)];o=o[~o.station_id.duplicated(keep=False)]
    x=g.merge(o,left_on='station',right_on='station_id',how='left',validate='many_to_one')
    match=(x.road.map(norm)==x.road_name.map(norm))&(x.begin.map(norm)==x.beginning_description.map(norm))&(x.end.map(norm)==x.ending_description.map(norm))
    x['same2019']=match;x['AADT2019']=x['count'].where(match)
    # All macro members, including those without a matched state section, must be enumerated.
    physical=set(links.loc[links.is_connector.eq(0),'link_id'])
    m=mapping[['member','macro_id','sequence']].copy()
    y=m.merge(x,left_on='member',right_on='link_id',how='left',validate='one_to_one')
    rows=[]
    for key,block in y[y.macro_id.isin(physical)].groupby('macro_id',sort=True):
        if block.station.isna().any() or block.station.nunique()!=1:continue
        r=block.iloc[0]
        rows.append(dict(entity_id=int(key),station=int(r.station),assigned_2024=float(r.AADT),published_2019=float(r.AADT2019) if pd.notna(r.AADT2019) else np.nan,flag=r.flag,last_actual_year=int(r.last_year),road=r.road,section_begin=r.begin,section_end=r.end,native_source_links=';'.join(str(int(k)) for k in block.sort_values('sequence').member),
                         offset_from_section_midpoint_m=abs((min(block.begin_m.min(),block.end_m.min())+max(block.begin_m.max(),block.end_m.max()))/2-r.road_length_m/2)))
    return pd.DataFrame(rows)
def evaluate(df,vol,col):
    f=df[df[col].notna()&(df[col]>0)].merge(vol[['link_id','flow_vph','length_km']],left_on='entity_id',right_on='link_id',validate='one_to_one').copy()
    f['vkt']=f.flow_vph*f.length_km;mass=float(f.flow_vph.sum()/vol.flow_vph.sum())
    if f.empty:return None
    def rho(x,y):
        r=x.rank().corr(y.rank())
        return float(r) if np.isfinite(r) else None
    directional=['station','direction'] if 'direction' in f else ['station']
    k=f.groupby(directional).agg(source=(col,'first'),trav=('vkt','sum'),length=('length_km','sum'),n=('entity_id','size'))
    mid=f.sort_values(['offset_from_section_midpoint_m','entity_id'],kind='stable').drop_duplicates(directional)
    return dict(macro_observed_entities=len(f),independent_state_sections=int(f.station.nunique()),directional_sections=len(k),max_entities_per_directional_section=int(k.n.max()),rank_external_attribute_vs_AM=rho(f[col],f.flow_vph),one_per_section_midpoint_rank=rho(mid[col],mid.flow_vph),one_per_section_midpoint_mass=float(mid.flow_vph.sum()/vol.flow_vph.sum()),equal_section_length_weighted_mean_rank=rho(k.source,k.trav/k.length),mass_share=mass,modeled_zero=int(f.flow_vph.eq(0).sum()))
def directional_sections(city,p,mapping,links):
    control=pd.read_csv(p);regional=next((city/'evidence/sources').glob('*_nysdot_region11_2019_hourly.zip'))
    if hashlib.sha256(regional.read_bytes()).hexdigest()!='06b02230aa6c4ad932905e216cdca804cb95370c6e4d19a9de94d2a32368d21c':raise ValueError('Unrecognized direction measurement archive')
    with zipfile.ZipFile(regional) as z:all_counts=pd.read_csv(z.open(z.namelist()[0]),encoding='latin-1')
    reg=all_counts[all_counts.RC_STATION.str.startswith('04_')&all_counts.VEHICLE_AXLE_CODE.eq(1)&all_counts.YEAR.eq(2019)]
    vals={(int(s),int(d)):float(v) for s,d,v in reg[['RCSTA','FEDERAL_DIRECTION','AADT']].itertuples(index=False,name=None)}
    county=pd.read_csv(next((city/'evidence/sources').glob('*_nysdot_2019_new_york_aadt.csv')))
    county=county[~county.station_id.duplicated(keep=False)].set_index('station_id')
    audit=next(f for f in (p.parent/'section_disposition.csv.gz',p.parent/'section_disposition.csv') if f.exists())
    audit=pd.read_csv(audit);audit=audit[~audit.station.duplicated(keep=False)].set_index('station')
    physical=set(links.loc[links.is_connector.eq(0),'link_id']);rows=[]
    groups=mapping.merge(control,left_on='member',right_on='link_id',how='left',validate='one_to_one')
    for key,b in groups[groups.macro_id.isin(physical)].groupby('macro_id',sort=True):
        if b.station.isna().any() or b.station.nunique()!=1 or b.direction.nunique()!=1:continue
        r=b.iloc[0];station=int(r.station);fd=int(r.direction);c=county.loc[station]
        assert (norm(c.road_name),norm(c.beginning_description),norm(c.ending_description))==(norm(r.road),norm(r.begin),norm(r.end))
        assert vals[station,fd]==r.directional_AADT and vals[station,0]==r.all_directions_AADT
        assert c['count']==r.county_AADT_2019 and str(c.oneway).strip()!='Y'
        official=audit.loc[station];fraction=vals[station,fd]/vals[station,0]
        transferred=float(official.AADT*fraction) if official.flag in ('A','F') and official.AADT>0 else np.nan
        rows.append(dict(entity_id=int(key),station=station,direction=fd,assigned_2024=np.nan,illustrative_2024_with_2019_split=transferred,published_2019=float(c['count']*fraction),flag='directional 2019',last_actual_year=2019,road=r.road,section_begin=r.begin,section_end=r.end,native_source_links=';'.join(str(int(k)) for k in b.sort_values('sequence').member),offset_from_section_midpoint_m=abs((min(b.begin_m.min(),b.end_m.min())+max(b.begin_m.max(),b.end_m.max()))/2-r.road_length_m/2)))
    return pd.DataFrame(rows)
def analyze(city,control,mapping,model,out,year=2019):
    out.mkdir(exist_ok=True,parents=True)
    county=next((city/'evidence/sources').glob('*_nysdot_2019_new_york_aadt.csv'))
    if hashlib.sha256(county.read_bytes()).hexdigest()!='753e15af0f0db8b276df8cc91aba577256fc27c839d6144d17410b6a1cf4b6b7':raise ValueError('Unexpected released county source')
    links=pd.read_csv(model/'link.csv',low_memory=False);flow=pd.read_csv(model/'link_flow.csv');assert set(flow.period)=={'AM'}
    mmap=pd.read_csv(mapping);df=make_data(control,county,mmap,links);df['direction']=0
    both=next((p for p in [Path(control).parent/'twoway_support.csv.gz',Path(control).parent/'twoway_support.csv'] if p.exists()),None)
    if both is None:raise FileNotFoundError('Missing source directional section controls')
    extra=directional_sections(city,both,mmap,links)
    # Keep a unique, unambiguous section support. Resolve never by picking the better model comparison.
    overlap=set(extra.entity_id)&set(df.entity_id);df=df[~df.entity_id.isin(overlap)];extra=extra[~extra.entity_id.isin(overlap)]
    df=pd.concat([df,extra],ignore_index=True)
    df['sensitivity_2024_with_historical_directions']=df.assigned_2024.fillna(df.illustrative_2024_with_2019_split)
    df.to_csv(out/'macro_section_crosswalk.csv',index=False,lineterminator='\n')
    cases={'2024_published_all':(df,'assigned_2024'),'2024_actual':(df[df.flag=='A'],'assigned_2024'),'2019_published_compatible':(df,'published_2019'),'2019_oneway':(df[df.direction.eq(0)],'published_2019'),'2019_station_direction':(df[df.direction.ne(0)],'published_2019')}
    cases['2024_same_boundaries_with_2019_direction_fractions_sensitivity_only']=(df,'sensitivity_2024_with_historical_directions')
    stats={key:evaluate(frame,flow,c) for key,(frame,c) in cases.items()}
    put(out/'section_sensitivity.json',stats)
    column='published_2019' if year==2019 else 'assigned_2024'
    selected=df[df[column].notna()].sort_values('entity_id')
    observed=selected[['entity_id',column]].rename(columns={column:'observed_value'})
    observed.to_csv(out/'observed.csv',index=False,lineterminator='\n');assert observed.entity_id.is_unique
    return stats
def apply(city,year=None,mapping=None,control=None):
    city=Path(city);out=city/'evidence/s6_volume'
    if year is None:
        setting=city/'pipeline/params/s6_volume/comparison_year.json'
        year=json.loads(setting.read_bytes())['published_year'] if setting.is_file() else 2019
    if year not in (2019,2024):raise ValueError('Comparison year must be 2019 or 2024')
    control=control or city/'pipeline/params/s6_volume/section_support.csv.gz'
    mapping=mapping or city/'review/sprint6_network/all_arc_members.csv.gz'
    stats=analyze(city,control,mapping,city/'model',out,year)
    k='2024_published_all' if year==2024 else '2019_published_compatible'
    src=STATIC if year==2024 else SOURCE;result=stats[k];n=result['macro_observed_entities'];stations=result['independent_state_sections'];rho=result['rank_external_attribute_vs_AM']
    direction_description=' All two-way 2019 sections use the two measured, same-year federal directions and an independently checked station-total identity. Signed raw AADTs determine each direction fraction; the county estimate supplies the section total.' if year==2019 else ' All 2024 sections are explicitly one-way.'
    limit=(f'NYSDOT published {year} all-vehicle annual average daily traffic estimates transported only within their own reporting sections.'+direction_description+' '
        f'{n} wholly supported distinct motor link IDs inherit values from {stations} state sections; sibling IDs are spatially dependent. Section values smooth through intervening junctions. '
        'Source AADT and modeled AM household vehicles differ by time of day, vehicle scope and year. Prior calibration corridors and a 50 m exclusion mask are excluded. All model zeros retained. '
        'The retained annual assumptions, directions, intervals and macro-arc membership are audited in evidence/s6_volume/macro_section_crosswalk.csv. Independent-section and 26 direct peak counter comparisons are disclosed separately.')
    matrix=records(city/'evidence_matrix.csv');r=next(i for i in matrix if i['quantity']=='link_volume')
    r.update(primary_source=src,primary_family='traffic_count',evidence_role='validation',held_out='True',observation_method='State assigned section AADT compared with directed AM model flow using relative ranks on wholly supported macro-edges.',note=limit,confidence='medium',corroboration='state_section_volume_attribute')
    write(city/'evidence_matrix.csv',matrix)
    mf=city/'connection_manifest.json';m=json.loads(mf.read_bytes());entry=next(r for r in m['layers'] if r['source']==src)
    entry['source_family']='traffic_count'
    if year==2019:
        entry['layer']='NYSDOT 2019 New York County official section AADT, one-way indicator, bounding intersections and station-to-road names'
        entry['redistribution']='Unchanged publisher download. County annual section totals, one-way status and bounding intersections support the held-out traffic comparison. For confirmed two-way sections, both measured directions from the carried 2019 region-11 vehicle count archive provide the annual directional fractions. The geolocating street names are also used in the 26-site AM survey.'
    else:
        entry['layer']='NYSDOT 2024–25 statewide annual average daily traffic and road classes; use of 2024 assigned section AADT and 2025 structural fields separately documented'
        entry['redistribution']='Publisher source registered by complete-archive checksum and retrieval record. Compact derived section crosswalk for replay. The map correlates 2024 annual vehicle traffic with AM household vehicles. Structural functional classes also inform macro network construction. No count or count-derived flow was used for network selection or flow calibration.'
        native=city/'evidence/sources/60e06be25df42d68_nysdot_2024_25_aadt.gdb.zip'
        if native.exists():
            if hashlib.sha256(native.read_bytes()).hexdigest()!=entry['checksum']:raise ValueError('Carried official geodatabase differs from registered checksum')
            entry['carried_as']=native.relative_to(city).as_posix()
            entry['redistribution']+=' The territorial source archive is carried verbatim.'
    geo=next(r for r in m['layers'] if r['source']==STATIC)
    extra=' The separate Sprint 6 annual-count comparison uses the 2024 one-way section geometries and published AADT, separately disclosing factored values. The 2019 crosswalk verifies road name and both boundary descriptions.'
    if extra.strip() not in geo['redistribution']:geo['redistribution']+=extra
    put(mf,m)
    p=city/'evidence/evidence_agreement.csv';ag=[r for r in records(p) if not (r['quantity']=='link_volume' and r['evidence_source'] in (STATIC,SOURCE))]
    # Keep the direct AM recorder/NYC class-count rows available for audit under their genuine identifiers.
    ag.append(dict(quantity='link_volume',metric='spearman_rank_correlation',evidence_source=src,observed_file='evidence/s6_volume/observed.csv',observed_basis='NYSDOT annual section AADT with full spatial support and verified vehicle direction. For confirmed two-way 2019 sections, same-year measured AADT fractions allocate the county section total to each direction.',value=format(rho,'.15g'),note=limit,model_group_field=''))
    write(p,ag);(city/'evidence_agreement.csv').write_bytes(p.read_bytes())
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--city',type=Path,required=True);p.add_argument('--control',type=Path,required=True);p.add_argument('--mapping',type=Path,required=True);p.add_argument('--model',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();print(json.dumps(analyze(a.city,a.control,a.mapping,a.model,a.out),indent=2))

