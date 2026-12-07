"""Controlled admission tests using the organizer's untouched kit and explicit layer IDs."""
import argparse,csv,json,subprocess,sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--kit',type=Path,required=True)
p.add_argument('--out',type=Path,required=True)
args=p.parse_args()
b=Path(__file__).resolve().parents[2]
kit=args.kit.resolve()
out=args.out.resolve()
if out.is_relative_to(b):
    p.error('Please write the comparison outside the submission directory.')
out.mkdir(parents=True,exist_ok=True)
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(p,rows):
 with p.open('w',encoding='utf8',newline='') as f:
  w=csv.DictWriter(f,list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
bad=sorted(r['source'] for r in read(b/'review/source_refetch.csv') if r['status']=='different')
# Review-only sensitivity lists both validation URLs for a single quantity, displacing the
# real LION construction slot. Never install this hypothetical matrix into the submission.
matrix=read(b/'evidence_matrix.csv');r=next(r for r in matrix if r['quantity']=='network_lanes')
r.update(primary_source='osm_overpass_lanes_20250101',primary_family='road_map',secondary_source='osm_midtown_extended',secondary_family='road_map',note='Hypothetical reviewer admission of both dated OSM comparisons; LION is the actual construction source. The production matrix retains LION.')
alternate=out/'sensitivity_both_validation_urls.csv';write(alternate,matrix)
def run(mode):
 variant=mode.startswith('both')
 mat=alternate if variant else b/'evidence_matrix.csv'
 folder=out/mode;folder.mkdir(exist_ok=True)
 cmd=[sys.executable,'-B',str(kit/'validator/opencity_validate.py'),'--model-dir',str(b/'model'),'--config',str(b/'pipeline/config.json'),'--evidence',str(mat),'--agreement',str(b/'evidence/evidence_agreement.csv'),'--manifest',str(b/'connection_manifest.json'),'--frozen-definition',str(kit/'docs/public/study_areas/manhattan_zone_definition.csv'),'--output',str(folder)]
 if mode.endswith('_excluded'):cmd+=['--exclude-layers',','.join(bad)]
 with (folder/'validator.log').open('w',encoding='utf8') as f:subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,check=True)
 j=json.loads((folder/'validation.json').read_text());c=j['openscore']['components']
 return mode,dict(gates=j['gate_summary'],stage1=j['openscore']['computable_points'],D=c['D_demand_consistency']['points'],N=c['N_network_quality']['points'],E=c['E_evidence_completeness']['points'],V=c['V_external_validation']['points_diagnostic'],rows=[{f:r.get(f) for f in ('evidence_source','n_compared','coverage','recomputed_value','scored','refused')} for r in j['external_validation']['rows'] if r['quantity']=='network_lanes'],withdrawn=bad if mode.endswith('_excluded') else [])
with ThreadPoolExecutor(max_workers=2) as ex:outcomes=dict(ex.map(run,['submitted','submitted_excluded','both','both_excluded']))
(out/'outcomes.json').write_text(json.dumps(outcomes,indent=2)+'\n',encoding='utf8')
for k,v in outcomes.items():print(k,v)
