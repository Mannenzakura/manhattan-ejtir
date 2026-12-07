"""Qualify independently supported land in each cell before comparing employment."""
import concurrent.futures as cf
import csv,hashlib,json,sys,time,urllib.request as u,zipfile
from pathlib import Path
import numpy as np, pandas as pd
import pyogrio.raw as ogr
from pyproj import Transformer
from shapely import from_wkb,from_wkt,make_valid,union_all,STRtree
from shapely.ops import transform
from shapely.geometry import shape
P=Path(__file__).resolve().parent
S=P.parents[2]/'evidence/sources'
C=P.parents[2]
COUNTIES=('36061','36005','36047','36081','34017','34003')
def main():
    zones=pd.read_csv(C/'model/zone_definition.csv')
    cells=[from_wkt(v) for v in zones.geometry_wkt]
    extent=union_all(cells).bounds
    proj=Transformer.from_crs(4326,32618,always_xy=True).transform
    cp=[transform(proj,c) for c in cells]
    water=[]
    for f in COUNTIES:
        zp=str(S/f'tl_2024_{f}_areawater.zip')
        md,ids,geoms,attrs=ogr.read(zp,columns=[],bbox=extent)
        trans=Transformer.from_crs(md['crs'],32618,always_xy=True).transform
        water.extend(transform(trans,make_valid(from_wkb(b))) for b in geoms)
    poly=union_all(water);print('water pieces',len(water),flush=True)
    pub=pd.read_csv(S/'cbp_2023_zbp23totals.zip',dtype={'zip':str});pub=set(pub[(pub.stabbr=='NY')&(pub.cty_name.str.upper()=='NEW YORK')].zip)
    zips=json.loads((S/'zcta.geojson').read_bytes())['features']
    cover=union_all([transform(proj,make_valid(shape(g['geometry']))) for g in zips if g['properties']['zcta5'] in pub])
    rows=[]
    for k,c in enumerate(cp):
        land=c.difference(poly);sup=land.intersection(cover).area
        rows.append(dict(zone_id=zones.zone_id[k],role=zones.active_flag[k],cell_m2=c.area,land_m2=land.area,supported_land_m2=sup,support=sup/land.area if land.area>0 else 0))
    df=pd.DataFrame(rows)
    from io import StringIO
    buf=StringIO();df.to_csv(buf,index=False,float_format='%.12g',lineterminator='\n')
    assert buf.getvalue().splitlines()==(P/'land_support.csv').read_text().splitlines(), 'land mask drift'
    print(df.groupby('role').size(),df[df.support>=.99].groupby('role').size())
if __name__=='__main__':main()

