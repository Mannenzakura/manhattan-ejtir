"""Reproduce the separate city-ATR and state-counter families. One is eligible in the matrix."""
from pathlib import Path
from collections import Counter
import argparse,json,hashlib
from s4_counts import read,save,run,MODERN,HISTORY,stats
from state_diagnostics import main as state
STATE='nysdot_region11_2019_hourly'
AADT='nysdot_2019_new_york_aadt'
def dump(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False)+'\n',encoding='utf8')
def main(c):
    d=c/'evidence/s4_flow';params=c/'pipeline/params/s4_flow';ss={r['source']:c/r['carried_as'] for r in json.loads((c/'connection_manifest.json').read_bytes())['layers'] if r.get('carried_as')}
    formal=json.loads((params/'formal.json').read_bytes())['source']
    pol=json.loads((params/'policy.json').read_bytes()); proximity=json.loads((params/'site_only.json').read_bytes());pol['blocked_segments']=list(sorted(set(pol['blocked_segments'])|set(proximity['blocked_segments'])));dump(d/'corridor_and_50m_policy.json',pol)
    run(c,d/'site_holdout',ss,params/'site_only.json',False);run(c,d/'corridor_and_50m',ss,d/'corridor_and_50m_policy.json',False)
    reg=d/'regional';state(c,True,reg,ss[STATE],ss[AADT],params/'policy.json',params/'site_only.json')
    paths={MODERN:d/'corridor_and_50m'/(MODERN+'_sites.csv'), STATE:reg/'state2019_corridor_holdout.csv'}
    flows={r['link_id']:float(r['flow_vph']) for r in read(c/'model/link_flow.csv') if r['period']=='AM'}
    summary={}
    for key,pp in paths.items():
        rs=read(pp); assert len({r['entity_id'] for r in rs})==len(rs)==len({r['segment'] for r in rs})
        summary[key]=stats(rs,flows)
        save(d/('observed_'+key+'.csv'),[dict(entity_id=r['entity_id'],observed_value=r['observed_value']) for r in rs])
    summary['shared_model_links']=len(set(r['entity_id'] for r in read(paths[MODERN]))&set(r['entity_id'] for r in read(paths[STATE])))
    summary['formal']=formal;dump(d/'two_publisher_comparison.json',summary)
    age={}
    for r in read(paths[MODERN]):
        for y in r['years'].split('|'):age[y]=age.get(y,0)+1
    dump(d/'city_strict_year_coverage.json',age)
    mat=read(c/'evidence_matrix.csv');m=next(r for r in mat if r['quantity']=='link_volume'); m['primary_source']=formal
    m['observation_method']='NYC DOT ATR or NYSDOT directional weekday 07-10 actual vehicle counts. Calibrated corridors excluded; 50m exclusion around past measured cuts and fitted links. No adjustment to modeled flow.'
    m['note']=f"{summary[formal]['n']} one-direction real sites. All vehicles versus modeled household traffic. US workday AM profiles transferred across years. Both public programs, unscaled counts, absolute errors, and the previous 35 classified sites remain in evidence/s4_flow. No held-out observations fit the model."
    save(c/'evidence_matrix.csv',mat)
    ag=[r for r in read(c/'evidence/evidence_agreement.csv') if not(r['quantity']=='link_volume' and r['evidence_source'] in (MODERN,HISTORY,STATE))]
    r=dict.fromkeys(ag[0],'');r.update(quantity='link_volume',metric='spearman_rank_correlation',evidence_source=formal,observed_file='evidence/s4_flow/observed_'+formal+'.csv',observed_basis='Direction-specific observed 07-10 weekday all-vehicle mean vph. One reported direction per physical site. No cross-site multiplication.',value=summary[formal]['rho'],note='Prior-selection corridors and 50m site guard excluded. Rank compares relative use; absolute errors, all exclusions and inactive primary alternative are disclosed. Commercial vehicles, supply of through trips, and road sampling differ.')
    save(c/'evidence/evidence_agreement.csv',ag+[r]);print(summary)
    from s5_flow_address import main as update_s5_flow
    update_s5_flow(c)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--city',required=True,type=Path);main(ap.parse_args().city.resolve())
