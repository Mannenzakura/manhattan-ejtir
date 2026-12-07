from topology import R,rows,save
from pathlib import Path
import hashlib,json,re,math,statistics
A=R/'analysis';P=R/'paper_materials';B=R/'model_exp';F=R/'model_exp_fixed'
src=Path('D:/Downloads/OpenCity_2026/manhattan_build/iteration4/SZU_FINAL/manhattan')
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
files=[p.relative_to(src/'model') for p in (src/'model').rglob('*') if p.is_file()]
assert set(files)=={p.relative_to(B/'model') for p in (B/'model').rglob('*') if p.is_file()}
save(A/'baseline_parity.csv',[dict(path=str(n),frozen=sha(src/'model'/n),replay=sha(B/'model'/n)) for n in files])
assert all(sha(src/'model'/n)==sha(B/'model'/n) for n in files)
read=lambda p:{r['link_id']:r for r in rows(p)}
links=[read(q/'model/link.csv') for q in (B,F)];flows=[read(q/'model/link_flow.csv') for q in (B,F)]
assert all(r['period']=='AM' for fs in flows for r in fs.values())
aud=[rows(A/f) for f in ('gateway_connectivity_audit.csv','gateway_connectivity_fixed.csv')]
out=[]
def add(metric,b,f,units,scope):out.append(dict(metric=metric,baseline=b,fixed=f,delta=f-b if isinstance(f,(float,int)) else '',unit=units,scope=scope))
for k,pred in [('gateway_any_external',lambda r:int(r['full'])),('gateway_every_external',lambda r:int(r['core_count'])==47 and int(r['all_same_bank_external']))]:
 vals=[sum(pred(r) for r in a)/len(a) for a in aud];add(k,*vals,'fraction','40 supported directional landings; core-side reach all 47')
add('zone_pairs',*[json.loads((A/('graph_'+tag+'.json')).read_text())['pairs'] for tag in ['baseline','fixed']],'pairs','including diagonal; terminals never traversed')
for q,k in [('solver_gap','relative_gap'),('AM_assigned','demand_vph')]:
 vals=[next(json.loads(l)[k] for l in (A/f).read_text(encoding='utf-8-sig').splitlines() if l.startswith('{"period":')) for f in ('baseline.log','fixed.log')];add(q,*vals,'ratio' if q=='solver_gap' else 'veh/h','UE assignment log')
for i,b in enumerate((B,F)):
 v=json.loads((A/('gates_'+b.name)/'validation.json').read_text());assert not v['gates_failed'] and not v['gates_warned']
add('gates_pass',8,8,'gates','official frozen geography; no warnings')
for scope in ('physical','all'):
 for field,mult,unit in [('length_km',1,'veh-km/h'),('time_min',1/60,'veh-h/h')]:
  vals=[sum(float(r['flow_vph'])*float(r[field])*mult for k,r in ff.items() if scope=='all' or ll[k]['is_connector']=='0') for ff,ll in zip(flows,links)]
  add(scope+'_'+field,*vals,unit,'AM average hour')
for r in aud[0]:
 k=r['link_id']
 if k:
  add('landing_flow_'+r['name']+'_'+r['direction'],*[float(ff[k]['flow_vph']) for ff in flows],'veh/h','one mapped landing edge '+k)
def flow(i,k):return float(flows[i].get(k,{}).get('flow_vph',0))
diff=[]
for k in sorted(set(links[0])|set(links[1]),key=int):
 r=links[1].get(k) or links[0][k];diff.append(dict(link_id=k,facility=r['facility_type'],baseline=flow(0,k),fixed=flow(1,k),delta=flow(1,k)-flow(0,k),geometry=r['geometry']))
save(A/'flow_changes.csv',diff)
for k in ['34380','43295','43298']:add('Willis_main_span_'+k,flow(0,k),flow(1,k),'veh/h','diagnostic only; series edges must not be summed')
adm=rows(A/'site_admission_final.csv')
from scipy.stats import spearmanr
def metrics(tag,ss):
 add(tag+'_sample',len(ss),len(ss),'directional matches','cross-section, not unique bridges')
 for metric in ['Spearman','NMAE','GEH_median','GEH_below_5','GEH_5_to_10','GEH_above_10']:
  vv=[]
  for model in ('baseline','fixed'):
   obs=[float(r['observed_vph']) for r in ss];sim=[float(r[model]) for r in ss]
   geh=[math.sqrt(2*(x-y)**2/(x+y)) if x+y else 0 for x,y in zip(obs,sim)]
   v=None if not ss else dict(Spearman=float(spearmanr(obs,sim).statistic),NMAE=sum(abs(x-y) for x,y in zip(obs,sim))/sum(obs),GEH_median=statistics.median(geh),GEH_below_5=sum(x<5 for x in geh),GEH_5_to_10=sum(5<=x<=10 for x in geh),GEH_above_10=sum(x>10 for x in geh))[metric]
   vv.append(v if v is not None else 'NA')
  add(tag+'_'+metric,*vv,'count' if metric.startswith('GEH_') and metric!='GEH_median' else 'statistic',tag)
metrics('strict_independent',[r for r in adm if r['disposition']=='eligible'])
metrics('historical_diagnostic',[r for r in adm if r['source'].startswith(('MTA','NYC DOT ATR')) and r['model_link']])
metrics('published_bridge_diagnostic',[r for r in adm if r['source'].startswith('NYC ATR request') and r['model_link'] and r['observed_vph']])
save(P/'ablation_comparison.csv',out)
md='| Metric | Baseline | Topology-fixed | Change | Scope |\n|---|---:|---:|---:|---|\n'
def fmt(v):return f'{v:,.6g}' if isinstance(v,(float,int)) else str(v)
(P/'ablation_comparison.md').write_text(md+''.join('| '+' | '.join(fmt(r[k]) for k in ['metric','baseline','fixed','delta','scope'])+' |\n' for r in out),encoding='utf8')
(P/'viz_diff.json').write_text(json.dumps(dict(units='AM veh/h',join='directed link_id on frozen geometry',scenario='same-bank external centroid access hypothesis',new_virtual_connectors='excluded',changes=[[int(r['link_id']),round(r['delta'],6)] for r in diff if r['facility']!='connector' and abs(r['delta'])>=.0000005]),separators=(',',':')))
print('\n'.join(str(r) for r in out if r['metric'] in ('gateway_every_external','physical_length_km','physical_time_min','Willis_main_span_43295','strict_independent_sample','published_bridge_diagnostic_NMAE')))


