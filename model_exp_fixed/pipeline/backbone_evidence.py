"""Rebuild all raw-source observation matches on the frozen survey geography; evaluate the submitted macro model on those matches."""
import argparse
import csv
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import numpy as np
import pandas as pd

ROAD={'network_lanes':('link','lanes'),'network_capacity':('link','capacity_vph'),'network_free_speed':('link','free_speed_kph'),
      'link_volume':('link_flow','flow_vph'),'congestion_speed':('link_flow','speed_kph')}
AUXILIARY={'conditional_signal_capacity.csv':'conditional local signal-capacity calculation',
           'trmg2_capacity_comparison.csv':'transferred NC capacity class assumptions',
           'survey_backed_posted_speed.csv':'regulatory signs',
           'atr_all_vehicle_scope_check.csv':'preliminary scope screen',
           'midtown_ezpass_observed_link_speed.csv':'early reader diagnostic',
           'five_wednesday_observed_link_speed.csv':'earlier reader calendar',
           's4_flow/regional/state2019_corridor_holdout.csv':'earlier independent state flow definitions',
           's4_flow/regional/state2019_spatial_holdout.csv':'earlier state point exclusion',
           'sbo_holdout/observed_speed.csv':'historical training exclusion diagnostic'}

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def csvrows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def write(path,rows):
    if not rows:raise ValueError(f'Empty published table {path}')
    with path.open('w',encoding='utf8',newline='') as f:
        out=csv.DictWriter(f,list(rows[0]),lineterminator='\n');out.writeheader();out.writerows(rows)

def stage(city,ref,metadata):
    # The original full-inventory pipeline and deterministic inputs define acquisition geography.
    # Raw source assets are ordinary copies; the reference rebuild cannot mutate the submission.
    for name in ('city','gmns','evidence','pipeline','review'):
        skip=shutil.ignore_patterns('backbone_reference_code','__pycache__','backbone_evidence') if name in ('pipeline','evidence') else None
        shutil.copytree(city/name,ref/name,ignore=skip)
    for entry in city.iterdir():
        if entry.is_file():
            shutil.copy2(entry,ref/entry.name)
    # Restore only the original publication metadata needed to reproduce the legacy
    # full-inventory comparison. Model and observation tables are still regenerated.
    for source in sorted((city/'pipeline/params/s6_reference_inputs').rglob('*')):
        if source.is_file():
            dest=ref/source.relative_to(city/'pipeline/params/s6_reference_inputs')
            dest.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(source,dest)
    for rel,expected in metadata['full_pipeline_sources'].items():
        src=city/'pipeline/params/backbone_reference_code'/rel
        assert sha(src)==expected,rel
        shutil.copy2(src,ref/'pipeline'/rel)
    # Deliberately start without the model or any of the final observation tables.
    # 'input' includes a few input snapshot files already used in the frozen pipeline.
    for row in metadata['frozen_observation_tables']:
        p=ref/row['observed_file']
        if p.exists():p.unlink()
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONUTF8':'1','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1'}
    for script,args in [('run.py',['--city-dir',str(ref),'--model-dir',str(ref/'model'),'--config',str(ref/'pipeline/config.json')]),
                        ('build_evidence.py',['--bundle',str(ref)])]:
        proc=subprocess.run([sys.executable,'-B',str(ref/'pipeline'/script),*args],cwd=ref,env=env,check=False)
        if proc.returncode:raise RuntimeError(f'Full-inventory reference failed: {script} exited {proc.returncode}')

def score(metric,obs,model):
    if metric=='agreement_rate':return float(np.mean(obs==model))
    if metric=='normalised_mae':return float(np.abs(obs-model).sum()/obs.sum())
    if metric=='spearman_rank_correlation':
        x=pd.Series(obs).rank();y=pd.Series(model).rank()
        return float(x.corr(y)) if x.nunique()>1 and y.nunique()>1 else 0.
    raise ValueError(metric)

def install(city,ref,metadata):
    out=city/'evidence/backbone_evidence'
    out.mkdir(exist_ok=True)
    # PA, OD, mode and TOD are external-validation dimensions too. Fail rather than silently reuse
    # their original declared agreement if their submitted numerical inputs were changed.
    for table in ('trip_generation.csv','od_daily_by_purpose_mode.csv','od_period.csv','zone.csv'):
        if sha(city/'model'/table)!=sha(ref/'model'/table):
            raise ValueError(f'Non-road model source changed: {table}; separately recompute before adopting this branch')
    links=pd.read_csv(city/'model/link.csv',dtype={'original_link_id':str}).set_index('link_id')
    flow=pd.read_csv(city/'model/link_flow.csv');assert set(flow.period)=={'AM'}
    flow=flow.set_index('link_id');assert links.index.is_unique and flow.index.is_unique
    retained=set(links.index[links.is_connector.eq(0)])
    original=pd.read_csv(ref/'model/link.csv',dtype={'original_link_id':str}).set_index('link_id')
    spec={r['observed_file']:r for r in metadata['frozen_observation_tables']}
    ag=csvrows(ref/'evidence/evidence_agreement.csv')
    assert len(ag)==len(spec) and {r['observed_file'] for r in ag}==set(spec)
    merged=[];summary=[]
    for r in ag:
        rel=r['observed_file'];p=ref/rel;s=spec[rel]
        assert (r['quantity'],r['evidence_source'])==(s['quantity'],s['source'])
        assert sha(p)==s['sha256'],f'Full-source reference replay changed {rel}'
        dest=city/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
        q=r['quantity']
        if q not in ROAD:continue
        frame=pd.read_csv(p);ids=frame.entity_id.astype(int);assert ids.is_unique
        if not set(ids)<=retained:raise ValueError(f'Missing protected model links in {rel}: {sorted(set(ids)-retained)[:12]}')
        for l in ('original_link_id','from_node_id','to_node_id','geometry'):
            if not links.loc[ids,l].equals(original.loc[ids,l]):raise ValueError(f'Changed physical support: {q} {l}')
        which,col=ROAD[q];pred=(flow if which=='link_flow' else links).loc[ids,col].to_numpy(dtype=float)
        obs=frame.observed_value.to_numpy(dtype=float);v=score(r['metric'],obs,pred)
        before=float(r['value']);r['value']=format(v,'.15g')
        r['note']+=' Observations were rematched on the fixed complete acquisition inventory. The comparison uses the actual retained macro-network direction for every observed value.'
        for i,x,y in zip(ids,obs,pred):
            merged.append(dict(quantity=q,source=r['evidence_source'],link_id=i,observed_value=x,backbone_model_value=y))
        row=dict(quantity=q,source=r['evidence_source'],pairs=len(frame),metric=r['metric'],full_reference=before,backbone=v,observed_sha256=sha(dest))
        if q=='link_volume':row['backbone_model_mass_share']=float(pred.sum()/flow.flow_vph.sum())
        summary.append(row)
    protected_ids=sorted({m['link_id'] for m in merged})
    end_nodes=sorted(set(links.loc[protected_ids,'from_node_id'])|set(links.loc[protected_ids,'to_node_id']))
    for coords in ('x_coord','y_coord'):
        baseline_nodes=pd.read_csv(ref/'model/node.csv').set_index('node_id')
        macro_nodes=pd.read_csv(city/'model/node.csv').set_index('node_id')
        np.testing.assert_array_equal(baseline_nodes.loc[end_nodes,coords],macro_nodes.loc[end_nodes,coords])
    with (out/'matched_quantities.json').open('w',encoding='utf8',newline='\n') as f:json.dump(summary,f,indent=2);f.write('\n')
    pd.DataFrame(merged).to_csv(out/'matched_road_values.csv',index=False,lineterminator='\n',float_format='%.10g')
    write(city/'evidence/evidence_agreement.csv',ag)
    shutil.copyfile(city/'evidence/evidence_agreement.csv',city/'evidence_agreement.csv')
    matrix=csvrows(ref/'evidence_matrix.csv')
    for r in matrix:
        if r['quantity'] in ROAD:
            r['note']='Fixed full-inventory acquisition scope. '+r['note']+' Matched external observations and model-specific comparisons for the macro network are in evidence/backbone_evidence/. Historical diagnostic fits and rate transfers elsewhere retain their complete-inventory scope.'
    write(city/'evidence_matrix.csv',matrix)
    # The public manifest and receipts are derived the same way as on the full inventory and share the current city id.
    shutil.copyfile(ref/'connection_manifest.json',city/'connection_manifest.json')
    shutil.copyfile(ref/'review/source_refetch.csv',city/'review/source_refetch.csv')
    subprocess.run([sys.executable,'-B',str(city/'review/sprint5_backbone/macro_provenance.py'),str(city)],check=True)
    extra=[]
    for rel,interpretation in AUXILIARY.items():
        p=ref/'evidence'/rel
        if not p.is_file():continue
        f=pd.read_csv(p);key=next((k for k in ('entity_id','link_id') if k in f),None)
        if key is None:continue
        allkeys=set(pd.to_numeric(f[key],errors='raise').astype(int))
        extra.append(dict(file='evidence/'+rel,description=interpretation,full_inventory_links=len(allkeys),backbone_retained=len(allkeys&retained),
                          backbone_omitted=len(allkeys-retained),usage='Supplementary full-inventory diagnostic; omitted links are outside the macro model.'))
    write(out/'supplementary_scope.csv',extra)
    scope=('The submitted road model is the macro network. Observation eligibility and link identity are replayed against the frozen full LION acquisition inventory before consulting any scored output. Every scored and alternative observed road is retained. '
           'The 7 original road comparisons are recomputed from 3,410 observation rows in matched_road_values.csv. The inventory and candidate-specific metrics are in matched_quantities.json. Inherited detailed road diagnostic files elsewhere describe the full-inventory reference; supplementary_scope.csv shows the macro overlap of the listed auxiliary checks. '
           'The complete reference model is generated temporarily from the original public controls solely to replay acquisition and give the comparison column. It is discarded. Official validation reads only the submitted model/.\n')
    (out/'README.md').write_text(scope,encoding='utf8',newline='\n')
    print('Macro evidence: %d road pairs, %d unique directions, %d agreement rows.'%(len(merged),len({m['link_id'] for m in merged}),len(ag)))

def main(city):
    city=Path(city).resolve()
    metadata=json.loads((city/'pipeline/params/backbone_reference_code/source_recipe.json').read_bytes())
    with tempfile.TemporaryDirectory(dir=city.parent,prefix='.raw-evidence-') as tmp:
        ref=Path(tmp)/'manhattan'
        stage(city,ref,metadata)
        install(city,ref,metadata)

