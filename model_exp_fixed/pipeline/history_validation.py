"""Re-materialize independent historical observations and register their comparison against this city."""
import argparse
import csv
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

SOURCE='nymtc_njtpa_1997_98_rthis'
SURVEY='https://www.nymtc.org/sites/default/files/rfp/AnalysisFiles.zip'
DIGEST='c43320aae74988e2bfbd145d7f2870921e9dc1dc92a99da750e0b4dec85e0dd1'
DATA='pipeline/params/historical_validation'
SURVEY_FILE='evidence/sources/c43320aae74988e2_1997_98_AnalysisFiles.zip'
SPECS={
    'mode_share':('island_market_mode.csv','l1_distance','od_daily_by_purpose_mode.csv','mode','trips'),
    'tod_factors':('island_market_period.csv','l1_distance','od_period.csv','period','trips'),
    'od_matrix':('island_parent_od.csv','cpc','od_period.csv','od','trips'),
    'trip_production':('island_productions.csv','normalised_mae','trip_generation.csv','zone_id','productions'),
    'trip_attraction':('island_attractions.csv','normalised_mae','trip_generation.csv','zone_id','attractions')
}
BASE='February 1997 to May 1998 NYMTC/NJTPA RT-HIS; observed linked all-purpose weekday trips; 2003 public-use file, Census-2000 expansion. No temporal rescaling.'
METHOD='14,077 retained linked trips from 2,938 households. Historical tract representatives clipped to the island, other endpoints assigned by the documented M1 market and crossing rule. '
CAUTION='Historical transfer only. The source was held out from model fitting. The 2010/11 RHTS diary and LODES remain model inputs. Public-use tract positions and gateway choices are approximations. Household frame excludes visitors from outside the 28-county region and commercial traffic. '

def rows(file):
    with file.open(encoding='utf-8-sig',newline='') as h:
        reader=csv.DictReader(h)
        return list(reader),reader.fieldnames

def write(file,data,columns):
    with file.open('w',encoding='utf-8',newline='') as h:
        w=csv.DictWriter(h,fieldnames=columns,lineterminator='\n',extrasaction='ignore')
        w.writeheader()
        w.writerows(data)

def calc(city,ob,tab,key,q,metric):
    frame=pd.read_csv(city/'model'/tab)
    if key=='od':
        defs=pd.read_csv(city/'model/zone_definition.csv').set_index('zone_id').parent_zone_id
        cols=['origin_zone_id','destination_zone_id']
        for c in cols:
            frame[c]=frame[c].map(defs)
            if frame[c].isna().any(): raise ValueError('Missing parent geography')
        a=ob.groupby(cols).observed_value.sum()
        m=frame.groupby(cols)[q].sum()
    elif key=='zone_id':
        a=ob.set_index('entity_id').observed_value
        m=frame.groupby(key)[q].sum().reindex(a.index)
        if a.index.has_duplicates or m.isna().any(): raise ValueError('Comparability of zone IDs failed')
        return float(abs(m-a).sum()/a.sum())
    else:
        a=ob.groupby('category').observed_value.sum()
        m=frame.groupby(key)[q].sum()
    pair=pd.concat([a/a.sum(),m/m.sum()],axis=1).fillna(0).to_numpy()
    if metric=='cpc': return float(np.min(pair,axis=1).sum())
    return float(np.abs(pair[:,0]-pair[:,1]).sum()/2)

def main(city):
    inputs=city/DATA
    settings=json.loads((inputs/'options.json').read_bytes())
    manifest_file=city/'connection_manifest.json'
    manifest=json.loads(manifest_file.read_bytes())
    receipt='evidence/receipts/'+SOURCE+'.json'
    layer=dict(source=SOURCE,layer='Independent historical regional household weekday person trips',source_family='travel_survey',acquisition_chain='team_acquired',
        license='NYMTC/NJTPA RT-HIS public-use data. The 1997/98 manual Appendix F, item 3 describes the public-use data as suitable for public domain and release only as necessary. Attribution: NYMTC, NJTPA, NuStats; no endorsement.',
        url=SURVEY,checksum=DIGEST,bytes=18905442,time_span='Travel days February 1997 to May 1998; 2003 public-use edition weighted against Census 2000.',
        spatial_extent='NY/NJ/CT metropolitan area, 28-county household frame. Study-area extract uses Manhattan Island and the M1 external travel markets.',
        redistribution='Publisher-deidentified Public Use analysis archive only for reproducibility. Raw and working restricted files were never used. Appendix F: https://www.nymtc.org/portals/0/Pdf/RHTS/UserManual.PDF',
        fetch_record=receipt)
    if settings['carry']:
        if hashlib.sha256((city/SURVEY_FILE).read_bytes()).hexdigest()!=DIGEST:
            raise ValueError('Wrong or missing publisher archive')
        layer['carried_as']=SURVEY_FILE
    else:
        layer['redistribution']='Public-use release recorded by original publisher URL and SHA-256; submitted tables contain only team-computed aggregate observations.'
    manifest['layers']=[r for r in manifest['layers'] if r['source']!=SOURCE]+[layer]
    manifest_file.write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    rpath=city/'RIGHTS_AND_LICENSES.csv'
    data,cols=rows(rpath)
    write(rpath,[r for r in data if r['source']!=SOURCE]+[dict(layer,packaged_reference=layer.get('carried_as',receipt))],cols)
    matrix_path=city/'evidence_matrix.csv'
    matrix,mc=rows(matrix_path)
    apath=city/'evidence/evidence_agreement.csv'
    agreements,ac=rows(apath)
    agreements=[r for r in agreements if r['evidence_source']!=SOURCE]
    if 'model_group_field' not in ac:
        ac.append('model_group_field')
    scores={}
    for q in settings['quantities']:
        file,metric,tab,key,column=SPECS[q]
        ob=pd.read_csv(inputs/file)
        path='evidence/historical_'+q+'.csv'
        shutil.copyfile(inputs/file,city/path)
        val=calc(city,ob,tab,key,column,metric)
        field='parent_zone_id' if key=='od' else ''
        granular=q in {'od_matrix','trip_production','trip_attraction'}
        note=CAUTION + ('The survey sampling plan targets county-level inference. Exploratory subcounty resolution exceeds its design precision; reported location sensitivity and sparse cells are material.' if granular else 'All modeled categories included. Physical scope is all reported household person trips within the modeled market, using the published final expansion weight.')
        agreement=dict(quantity=q,metric=metric,evidence_source=SOURCE,observed_file=path,observed_basis=BASE+' '+METHOD,note=note,value=format(val,'.15g'),model_group_field=field)
        agreements.append(agreement)
        row=next(r for r in matrix if r['quantity']==q)
        side='secondary' if q=='od_matrix' else 'primary'
        row[side+'_source']=SOURCE
        row[side+'_family']='travel_survey'
        row.update(observation_method=BASE+' '+METHOD,evidence_role='validation',held_out='True',acquisition_chain='team_acquired',derived='False',confidence='limited' if granular else 'medium',note=note+' Only the historical observation named in the agreement is held out; the remaining matrix source retains its original construction or contextual role.',corroboration='tested_historical_transfer')
        scores[q]=val
    write(matrix_path,matrix,mc)
    write(apath,agreements,ac)
    return scores

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--city','--bundle',dest='city',type=Path,required=True)
    print(json.dumps(main(parser.parse_args().city.resolve()),indent=2))

