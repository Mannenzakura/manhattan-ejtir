"""Render vector figures and 300 dpi previews using the archived comparison tables."""
from pathlib import Path
import csv,re,math,hashlib,json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.colors import SymLogNorm
from matplotlib.cm import ScalarMappable
from matplotlib.lines import Line2D
R=Path(__file__).resolve().parents[1];A=R/'analysis';P=R/'paper_materials';F=P/'figures';F.mkdir(exist_ok=True)
def rows(p):
 with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(fig,name):
 for ext in ('pdf','png'):fig.savefig(F/(name+'.'+ext),dpi=300,bbox_inches='tight',facecolor='white')
 plt.close(fig)
plt.rcParams.update({'font.size':9,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42})
blue,red='#235673','#AB502B'
aud=[rows(A/p) for p in ('gateway_connectivity_audit.csv','gateway_connectivity_fixed.csv')]
fig,ax=plt.subplots(figsize=(7,3.3),layout='constrained')
labels=['One external terminal','Every same-bank terminal'];ys=[1,0]
for j,data in enumerate(aud):
 values=[sum(int(r['full']) for r in data),sum(int(r['all_same_bank_external']) and int(r['core_count'])==47 for r in data)]
 dy=.17 if j==0 else -.17
 ax.barh([y+dy for y in ys],values,height=.30,color=[blue,red][j],label=['Baseline','Repaired'][j])
 for y,v in zip(ys,values):ax.text(v+.45,y+dy,str(v),va='center')
ax.set(yticks=ys,yticklabels=labels,xlim=(0,43),xlabel='Supported directional landings (40 total)',title='Core access plus a same-bank external connection');ax.legend(loc='lower right');save(fig,'01_gateway_reach')
rr=rows(A/'flow_changes.csv');roads=[];val=[]
for r in rr:
 if r['facility']=='connector':continue
 geom=[tuple(map(float,s.split())) for s in re.search(r'\(([^()]+)\)',r['geometry']).group(1).split(',')]
 roads.append(geom);val.append(float(r['delta']))
fig,ax=plt.subplots(figsize=(6,6),layout='constrained');ax.add_collection(LineCollection(roads,colors='#CBD5DA',linewidths=.27,rasterized=False))
mx=max(map(abs,val));norm=SymLogNorm(linthresh=10,vmin=-mx,vmax=mx);sel=sorted((i for i,v in enumerate(val) if abs(v)>=1),key=lambda i:abs(val[i]))
coll=LineCollection([roads[i] for i in sel],cmap='RdBu_r',norm=norm,linewidths=.85);coll.set_array([val[i] for i in sel]);ax.add_collection(coll);ax.autoscale();ax.set_aspect(1/math.cos(math.radians(40.75)));ax.set(xlabel='Longitude',ylabel='Latitude',title='AM reassignment on the physical network');ax.set_xticks([-74.025,-73.975,-73.925],labels=['74.025°W','73.975°W','73.925°W']);fig.colorbar(coll,ax=ax,shrink=.65,label='Fixed minus baseline (veh/h, symmetric log scale)');ax.text(0,-.12,'Grey: absolute change below 1 veh/h. Virtual connectors excluded.',transform=ax.transAxes,fontsize=8);save(fig,'02_flow_change')
ad=rows(A/'site_admission_final.csv')
groups=[[r for r in ad if r['source'].startswith(prefix) and r['model_link'] and r['observed_vph']] for prefix in [('MTA','NYC DOT ATR'),('NYC ATR request',)]]
fig,axs=plt.subplots(1,2,figsize=(7.5,3.5),layout='constrained')
for ax,ss,t in zip(axs,groups,['Historical points','2024 bridge counts']):
 mx=max(float(r[k]) for r in ss for k in ('observed_vph','fixed','baseline'))*1.05
 ax.plot([0,mx],[0,mx],color='#9FA9AF',ls='--',lw=.8)
 for r in ss:ax.plot([float(r['observed_vph'])]*2,[float(r[k]) for k in ('baseline','fixed')],color='#B9BEC3',lw=.9)
 for k,c,m in [('baseline',blue,'o'),('fixed',red,'x')]:ax.scatter([float(r['observed_vph']) for r in ss],[float(r[k]) for r in ss],label=k.capitalize(),color=c,marker=m,s=24)
 ax.set(title=f'{t} (n = {len(ss)})',xlabel='Count, all vehicles (veh/h)',xlim=(-mx*.03,mx),ylim=(-mx*.03,mx))
axs[0].set_ylabel('Assigned household cars (veh/h)');axs[1].legend();fig.suptitle('Diagnostic comparisons at previously exposed locations');save(fig,'03_diagnostic_agreement')
counts={r['metric']:r for r in rows(P/'ablation_comparison.csv')}
fig,axs=plt.subplots(1,3,figsize=(8,3.1),layout='constrained')
for ax,metric in zip(axs,['Spearman','NMAE','GEH_median']):
 for t,c,lab in [('historical_diagnostic',blue,'Historical'),('published_bridge_diagnostic',red,'Bridges')]:
  rec=counts[t+'_'+metric];ax.plot([0,1],[float(rec[k]) for k in ('baseline','fixed')],'o-',color=c,label=lab)
 ax.set(xticks=[0,1],xticklabels=['Base','Fixed'],xlim=(-.15,1.15),title=metric.replace('_',' '));ax.margins(y=.3)
axs[2].legend(fontsize=7);fig.suptitle('Sensitivity to the diagnostic sample');save(fig,'04_sample_sensitivity')
print('Rendered',len(list(F.glob('*.pdf'))),'vector figures')


cross=[k for k in counts if k.startswith('PM ') and 'BRIDGE' in k]
fig,ax=plt.subplots(figsize=(7,4.2),layout='constrained')
for i,k in enumerate(cross):
 name,direction=k[3:].rsplit(' ',1)
 for j,(period,key,col) in enumerate([('AM','landing_flow_'+name+'_'+direction,blue),('PM',k,red)]):
  ax.barh(i+(j-.5)*.34,float(counts[key]['delta']),height=.32,color=col,label=period if i==0 else None)
ax.axvline(0,color='grey',lw=.7);ax.set_yticks(range(len(cross)),[k[3:].title() for k in cross]);ax.set_xlabel('Repair minus baseline at the landing (veh/h)');ax.legend();save(fig,'05_am_pm_crossings')
