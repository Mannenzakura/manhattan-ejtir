from pathlib import Path
import sys, shutil,json,csv
R=Path(__file__).resolve().parents[1];P=R/'paper_materials'
sys.path.insert(0,str(R/'model_exp/pipeline'))
from assign_period import assign,table
import pandas as pd
vals={}
for tag in ('model_exp','model_exp_fixed'):
 src=R/tag;run=R/'analysis/pm'/tag
 for sub in ['model','pipeline']:(run/sub).mkdir(parents=True,exist_ok=True)
 for name in ['od_period','zone','link']:shutil.copyfile(src/'model'/f'{name}.csv',run/'model'/f'{name}.csv')
 cfg=json.loads((src/'pipeline/config.json').read_bytes());cfg['assignment']['period_assigned']='PM'
 (run/'pipeline/config.json').write_text(json.dumps(cfg));s=assign(run);(run/'stats.json').write_text(json.dumps(s))
 f=table(run/'model','link_flow').set_index('link_id');phys=f.loc[table(run/'model','link').query('is_connector==0').link_id]
 data={'solver_gap':s['relative_gap'],'demand_vph':s['demand_vph'],'VKT':sum(phys.flow_vph*phys.length_km),'VHT':sum(phys.flow_vph*phys.time_min)/60}
 for r in pd.read_csv(R/'analysis/gateway_connectivity_audit.csv').query('full==0').itertuples():data[r.name+' '+r.direction]=f.loc[int(r.link_id),'flow_vph']
 for k in [34380,43295,43298]:data[str(k)]=f.loc[k,'flow_vph']
 vals[tag]=data
p=P/'ablation_comparison.csv';df=pd.read_csv(p,keep_default_na=False);df=df[~df.metric.str.startswith('PM ')]
for k,b in vals['model_exp'].items():
 x=vals['model_exp_fixed'][k];df.loc[len(df)]=['PM '+k,b,x,x-b,{'solver_gap':'ratio','VKT':'veh-km/h','VHT':'veh-h/h'}.get(k,'veh/h'),'16–19 average hour']
for k in ['Spearman','NMAE','GEH']:df.loc[len(df)]=['PM observed '+k,'NA','NA','','statistic','archived public ATR extract restricted to AM']
df.to_csv(p,index=False);(P/'ablation_comparison.md').write_text('| '+' | '.join(df.columns)+' |\n'+'|'+ '---|'*6+'\n'+'\n'.join('| '+' | '.join(map(str,row))+' |' for row in df.itertuples(index=False,name=None)),encoding='utf8')
