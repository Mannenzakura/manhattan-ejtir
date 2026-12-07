"""Create the construction-only county inventory from the dated state GDB. Exclude traffic counts and measured speeds."""
import argparse,csv,hashlib,json,math
from pathlib import Path
from pyogrio.raw import read
from pyproj import Transformer
from shapely import from_wkb
from shapely.ops import transform
H='60e06be25df42d681be5b42eac89040d2904cb95c79c301c7f795c2b3f2b3a2d'
FIELDS='DOT_ID RdName Speed Oneway FIPS COU FirstOfBeg LastOfEnd_ FC_Text GIS_ID'.split()
def extract(gdb,out):
    convert=Transformer.from_crs(26918,4326,always_xy=True).transform
    meta,ids,geos,cols=read(gdb,layer='AADT_2025',columns=FIELDS,where='COU = 61',return_fids=True)
    items=[];seen=set();dups=0;n_geoless=0
    for idx,fid in enumerate(ids):
        if geos[idx] is None:n_geoless+=1;continue
        x={k:lst[idx] for k,lst in zip(meta['fields'],cols)}
        if int(x['COU'])!=61:raise ValueError('Wrong agency county')
        g=transform(convert,from_wkb(geos[idx]));lines=[g] if g.geom_type=='LineString' else g.geoms
        paths=[[[round(float(c[0]),7),round(float(c[1]),7)] for c in line.coords] for line in lines]
        def finite(k):
            q=float(x[k]);return q if math.isfinite(q) else None
        attrs=dict(OBJECTID=int(fid),ROUTE_ID=str(x['GIS_ID']).strip(),DOT_ID=str(int(x['DOT_ID'])),
            Roadway_Name=str(x['RdName']).strip(),FROM_MEASURE=finite('FirstOfBeg'),TO_MEASURE=finite('LastOfEnd_'),
            Functional_Class_Code=str(x['FC_Text']).strip(),One_Way='T' if x['Oneway']=='Y' else ('F' if str(x['Oneway']).strip()=='' else None),Posted_Speed_Limit_MPH=finite('Speed'))
        if attrs['Posted_Speed_Limit_MPH']==0:attrs['Posted_Speed_Limit_MPH']=None
        evidence=json.dumps([{k:v for k,v in attrs.items() if k!='OBJECTID'},paths],sort_keys=True)
        if evidence in seen:dups+=1;continue
        seen.add(evidence)
        items.append(dict(attributes=attrs,geometry={'paths':paths}))
    items.sort(key=lambda r:r['attributes']['OBJECTID'])
    ret=dict(edition='NYSDOT AADT 2024-2025 GDB; AADT_2025 static road sections with COU=61. OBJECTID here is the OGR feature ID; it is not a GIS service row identifier.',raw_sha256=H,selected_columns=FIELDS,rows=len(ids),no_geometry=n_geoless,duplicate_attribute_geometry_rows=dups,features=items)
    out.write_text(json.dumps(ret,separators=(',',':'),allow_nan=False)+'\n',encoding='utf8',newline='\n')
    print(len(ids),n_geoless,dups,len(items),hashlib.sha256(out.read_bytes()).hexdigest())
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--gdb',type=Path,required=True);a.add_argument('--out',type=Path,required=True)
    x=a.parse_args();extract(x.gdb,x.out)
