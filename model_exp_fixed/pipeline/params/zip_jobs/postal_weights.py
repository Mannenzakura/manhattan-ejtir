"""Make source-only cell allocation weights without reading modeled employment."""
from pathlib import Path
import json,hashlib,csv
import numpy as np,pandas as pd
from shapely import STRtree,make_valid,from_wkt
from shapely.geometry import Point,shape
from shapely.ops import transform
from pyproj import Transformer
def make(source,destination,zone_definition):
    lots=json.loads((source/'pluto.json').read_bytes())
    gis=json.loads((source/'zcta.geojson').read_bytes())['features']
    pub=pd.read_csv(source/'zbp23totals.zip',dtype={'zip':str})
    pub=pub[(pub.stabbr=='NY') & (pub.cty_name.str.upper()=='NEW YORK')].set_index('zip')
    zone=pd.read_csv(zone_definition)
    ids=list(zone.zone_id)
    zcodes=[f['properties']['zcta5'] for f in gis if f['properties']['zcta5'] in pub.index]
    g=[make_valid(shape(f['geometry'])) for f in gis if f['properties']['zcta5'] in pub.index]
    c=[from_wkt(s) for s in zone.geometry_wkt];tg=STRtree(g);tc=STRtree(c)
    proj=Transformer.from_crs(4326,32618,always_xy=True).transform; gp=[transform(proj,x) for x in g];cp=[transform(proj,x) for x in c]
    area=np.zeros((len(g),len(c)));floor=np.zeros_like(area);total=np.zeros(len(g))
    for i,sh in enumerate(g):
        for j in tc.query(sh,predicate='intersects'): area[i,j]=gp[i].intersection(cp[j]).area
    for p in lots:
        if 'bldgarea' not in p or 'resarea' not in p:continue
        f=max(float(p['bldgarea'])-float(p['resarea']),0)
        if not f:continue
        pt=Point(float(p['longitude']),float(p['latitude'])); ix=tg.query(pt,predicate='within')
        if len(ix)!=1:continue
        i=ix[0];total[i]+=f
        j=tc.query(pt,predicate='within')
        if len(j)==1:floor[i,j[0]]+=f
    aw=area/np.array([p.area for p in gp])[:,None];fw=np.divide(floor,total[:,None],where=total[:,None]>0,out=aw.copy())
    assert max(aw.sum(1))<=1.00001 and max(fw.sum(1))<=1.00001
    co=area.sum(0)/np.array([p.area for p in cp]);assert co.max()<=1.0001
    rec=[]
    for i,code in enumerate(zcodes):
        for j,k in enumerate(ids):
            if aw[i,j]>0 or fw[i,j]>0:rec.append(dict(postal=code,zone_id=k,area_weight=aw[i,j],floor_weight=fw[i,j],geo_support=co[j]))
    pd.DataFrame(rec).to_csv(destination/'postal_weights.csv',index=False,float_format='%.12g')
    missing=pub.loc[~pub.index.isin(zcodes)];missing.to_csv(destination/'unmapped_zips.csv')
    ratios={'county_published_zips':len(pub),'with_area':len(g),'postal_employees':int(pub.emp.sum()),'employees_in_zips_with_geometry':int(pub.loc[zcodes].emp.sum()),'postal_job_coverage':float(pub.loc[zcodes].emp.sum()/pub.emp.sum()),'no_floor_fallback_zips':[zcodes[i] for i in range(len(zcodes)) if total[i]==0],'lots':len(lots),'cells_above_99pct_geometry':int((co>=.99).sum()),'cells_above_90pct_geometry':int((co>=.90).sum())}
    (destination/'postal_scope.json').write_text(json.dumps(ratios,indent=2))
    print(ratios)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--definition',type=Path,required=True);a=p.parse_args();make(a.source,a.output,a.definition)

