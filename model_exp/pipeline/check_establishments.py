"""Compare sector-specific job geography with a retrospective, survivor-biased restaurant permit cohort."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import correlation

import s2cell

SOURCE_ID='nyc_dohmh_2024_inspected_active_cohort'


def rows(path):
    op=gzip.open if path.suffix=='.gz' else open
    with op(path,'rt',encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def write(path,fieldnames,values):
    temp=path.with_name(path.name+'.tmp')
    with temp.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fieldnames,lineterminator='\n');w.writeheader();w.writerows(values)
    os.replace(temp,path)


def put(path,obj):
    temp=path.with_name(path.name+'.tmp')
    temp.write_text(json.dumps(obj,indent=2,allow_nan=False,ensure_ascii=False)+'\n',encoding='utf-8')
    os.replace(temp,path)


def ranks(values):
    groups=defaultdict(list)
    for i,v in enumerate(values):groups[v].append(i)
    result=[None]*len(values);before=0
    for key,members in sorted(groups.items()):
        mid=before+0.5*(len(members)+1)
        for i in members:result[i]=mid
        before+=len(members)
    return result


def perm_counts(source,roles):
    # Neither repeated citation rows nor multiple positions within the same S2 cell add a new permit.
    permits=defaultdict(set); issues=Counter();nrows=0
    for r in rows(source):
        nrows+=1
        key=(r['camis'] or '').strip()
        if not key.isdigit():raise ValueError('Invalid CAMIS')
        permits[key]
        try:lat,lon=float(r['latitude']),float(r['longitude'])
        except (ValueError,TypeError):issues['empty_or_invalid_position_rows']+=1;continue
        if not(-74.30<=lon<=-73.65 and 40.45<=lat<=40.95 and math.isfinite(lat+lon)):
            issues['zero_or_outside_NYC_bounds_rows']+=1;continue
        z='s2:L13:'+s2cell.lat_lon_to_token(lat,lon,13)
        permits[key].add(z)
    tallies=Counter();cell_counts=Counter()
    for options in permits.values():
        if not options:tallies['unlocated']+=1;continue
        if len(options)>1:tallies['ambiguous_multiple_S2']+=1;continue
        z=next(iter(options));cell_counts[z]+=1;tallies[roles.get(z,'outside_frozen')]+=1
    if sum(tallies.values())!=len(permits):raise ValueError('Unaccounted permits')
    return cell_counts,{'response_rows':nrows,'unique_permits':len(permits),'allocation':dict(tallies),'invalid_position_rows':dict(issues)}


def audit(bundle,source,receipt,output):
    obs=load(receipt)
    if digest(source)!=obs['checksum'] or source.stat().st_size!=obs['bytes'] or obs['dataset']!='43nn-pn8j':
        raise ValueError('DOHMH raw input verification failed')
    zones={r['zone_id']:r for r in rows(bundle/'model/zone.csv')}
    roles={k:r['active_flag'] for k,r in zones.items()}
    core=sorted(k for k in zones if roles[k]=='core')
    block_path=bundle/'pipeline/params/network_inputs/block_counts.csv.gz'
    blocks={r['block_geoid']:r['zone_id'] for r in rows(block_path)}
    if set(blocks.values())-set(zones):raise ValueError('Block assigned outside model')
    layers=load(bundle/'connection_manifest.json')['layers']
    wacfiles=[r for r in layers if r['source'] in ('ny_wac_S000_JT01_2024','nj_wac_S000_JT01_2024')]
    if len(wacfiles)!=2:raise ValueError('Missing NY/NJ WAC')
    locations,cohort=perm_counts(source,roles)
    if cohort['response_rows']!=obs['rows'] or cohort['unique_permits']!=obs['permits']:raise ValueError('Independent permit-count mismatch')
    totals=defaultdict(Counter);county=Counter();seen=set()
    for meta in wacfiles:
        from s6_storage import scoped_wac
        src=scoped_wac(bundle,meta)
        for r in rows(src):
            key=r['w_geocode']
            if key in seen:raise ValueError('Duplicate WAC block')
            seen.add(key)
            jobs=int(r['C000']);sector=int(r['CNS18'])
            if not 0<=sector<=jobs:raise ValueError('Unphysical WAC sector total')
            if key.startswith('36061'):
                county.update(total_primary_jobs=jobs,sector72_primary_jobs=sector,wac_positive_blocks=int(jobs>0))
            if key in blocks:
                t=totals[blocks[key]]
                t['all_primary_jobs']+=jobs;t['all_sector72_jobs']+=sector
                if key.startswith('36061'):
                    t['county_primary_jobs']+=jobs;t['county_sector72_jobs']+=sector;t['county_wac_blocks']+=1
    # Check model population of workplaces prior to projecting to the matched industry and county.
    for k,z in zones.items():
        if totals[k]['all_primary_jobs']!=int(z['employment_total']):raise ValueError('WAC jobs differ from original model at '+k)
    summary=[];total_permits=sum(locations[k] for k in core);total_sector=sum(totals[k]['county_sector72_jobs'] for k in core)
    if not total_permits or not total_sector:raise ValueError('Empty comparison')
    for k in core:
        t=totals[k]
        summary.append(dict(zone_id=k,restaurant_permits=locations[k],county_sector72_primary_jobs=t['county_sector72_jobs'],
                            county_all_primary_jobs=t['county_primary_jobs'],all_counties_sector72_jobs=t['all_sector72_jobs'],
                            model_all_counties_primary_jobs=t['all_primary_jobs'],county_wac_blocks=t['county_wac_blocks'],
                            percent_permits_in_core=100*locations[k]/total_permits,percent_sector_jobs_in_core=100*t['county_sector72_jobs']/total_sector))
    xx=[r['restaurant_permits'] for r in summary];yy=[r['county_sector72_primary_jobs'] for r in summary]
    stat=correlation(ranks(xx),ranks(yy))
    loo=[correlation(ranks(xx[:i]+xx[i+1:]),ranks(yy[:i]+yy[i+1:])) for i in range(len(core))]
    tv=sum(abs(v/total_permits-w/total_sector) for v,w in zip(xx,yy))/2
    diagnostic={'source_id':'43nn-pn8j','source_sha256':obs['checksum'],'wac_source_sha256':{r['source']:r['checksum'] for r in wacfiles},
                'census_block_map_sha256':digest(block_path),'core_cells':len(core),'all_frozen_zone_job_totals_reproduced':len(zones),
                'core_cohort_permits':total_permits,'core_county_sector72_primary_jobs':total_sector,
                'core_all_sector_primary_jobs_all_counties':sum(totals[k]['all_primary_jobs'] for k in core),
                'core_sector72_primary_jobs_outside_new_york_county':sum(totals[k]['all_sector72_jobs']-totals[k]['county_sector72_jobs'] for k in core),
                'core_permit_zero_cells':xx.count(0),'core_sector72_zero_cells':yy.count(0),'county_36061_wac':dict(county),
                'cohort':cohort,'spearman_rho_47_cells':stat,'spearman_after_omitting_one_cell_range':[min(loo),max(loo)],
                'total_variation_of_core_normalized_shares':tv,
                'observation_scope':'2024 inspections of establishments still active at dataset extraction; restaurant positions vs 2024 accommodation-and-food-services primary jobs. No direct validation of total jobs or travel demand.'}
    output.mkdir(exist_ok=True,parents=True)
    write(output/'restaurant_permits_sector72_core.csv',list(summary[0]),summary)
    put(output/'restaurant_permits_scope.json',diagnostic)
    return diagnostic


def annotate(bundle,stats):
    file=bundle/'evidence_matrix.csv';table=list(rows(file))
    matching=[r for r in table if r['quantity']=='zone_employment']
    if len(matching)!=1:raise ValueError('Missing or duplicate zone employment row')
    r=matching[0]
    if r['primary_source']!='ny_wac_S000_JT01_2024':raise ValueError('Primary job source changed')
    r.update(secondary_source=SOURCE_ID,secondary_family='poi_register',observation_method='Block-point WAC primary jobs; independent spatial comparison of 2024 NAICS72 primary jobs and surviving DOHMH restaurant workplaces over all frozen core cells.',
             evidence_role='construction',held_out='False',corroboration='not_tested',confidence='medium',
             note=f"NY/NJ WAC reproduce all {stats['all_frozen_zone_job_totals_reproduced']} zone employment totals. {stats['core_cells']} Manhattan core cells: rank correlation of Manhattan restaurant permit counts and sector 72 jobs {stats['spearman_rho_47_cells']:.3f}. Counts represent different units and sector coverage; the registry retains establishments active on the extraction date. Sector-pattern evidence, no numerical validation of all jobs.")
    write(file,list(table[0]),table)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',type=Path,required=True);p.add_argument('--source',type=Path);p.add_argument('--receipt',type=Path)
    p.add_argument('--out',type=Path);p.add_argument('--annotate',action='store_true')
    a=p.parse_args()
    source=a.source
    if source is None:
        registered=[r for r in load(a.bundle/'connection_manifest.json')['layers'] if r['source']==SOURCE_ID]
        if len(registered)!=1:raise ValueError('No registered DOHMH source')
        source=a.bundle/registered[0]['carried_as']
    stats=audit(a.bundle,source,a.receipt or a.bundle/'evidence/receipts/dohmh_2024_inspected_cohort.json',a.out or a.bundle/'evidence')
    if a.annotate:annotate(a.bundle,stats)
    print(json.dumps(stats,indent=2))
