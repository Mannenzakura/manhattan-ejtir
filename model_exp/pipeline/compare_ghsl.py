"""Compare previously frozen zone counts with the 2020 GHS-POP 100 m count grid."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.windows import Window
import shapely
from shapely.ops import transform

HERE = Path(__file__).resolve().parent
PRODUCT = 'GHS_POP_E2020_GLOBE_R2023A_54009_100_V1_0_R5_C12'
URL = 'https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_POP_GLOBE_R2023A/GHS_POP_E2020_GLOBE_R2023A_54009_100/V1-0/tiles/'+PRODUCT+'.zip'


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');out.writeheader();out.writerows(rows)


def build_polygons(frozen):
    project=Transformer.from_crs('EPSG:4326','ESRI:54009',always_xy=True).transform
    result={}
    for row in read_csv(frozen):
        key=row['zone_id']
        if key in result: raise ValueError(f'Duplicate zone {key}')
        # The official WKT boundaries are in lon/lat. Densify by <=0.0002 degrees
        # before nonlinear equal-area reprojection, about 20 m near Manhattan.
        xy=transform(project,shapely.segmentize(shapely.from_wkt(row['geometry_wkt']),0.0002))
        if not xy.is_valid or xy.area<=0:raise ValueError(f'Invalid frozen polygon {key}')
        result[key]=xy
    return result


def window_for_bounds(ds,bounds):
    w=rasterio.windows.from_bounds(*bounds,transform=ds.transform)
    left,top=math.floor(w.col_off),math.floor(w.row_off)
    right,bottom=math.ceil(w.col_off+w.width),math.ceil(w.row_off+w.height)
    if min(left,top)<0 or right>ds.width or bottom>ds.height:
        raise ValueError('Frozen zone crosses the available raster extent')
    return Window(left,top,right-left,bottom-top)


def export_clip(archive,clip,polys):
    member=PRODUCT+'.tif'
    with ZipFile(archive) as z:
        if z.namelist().count(member)!=1:raise ValueError('Wrong official tile for Manhattan')
    with rasterio.open('/vsizip/'+archive.resolve().as_posix()+'/'+member) as src:
        if src.crs.to_authority()!=('ESRI','54009') or src.res!=(100.0,100.0) or src.nodata!=-200:
            raise ValueError('Unexpected GHS-POP grid definition')
        minx,miny,maxx,maxy=shapely.union_all(list(polys.values())).bounds
        w=window_for_bounds(src,(minx-100,miny-100,maxx+100,maxy+100)); block=src.read(1,window=w)
        with rasterio.open(clip,'w',driver='GTiff',width=int(w.width),height=int(w.height),count=1,
                           dtype=src.dtypes[0],transform=src.window_transform(w),crs=src.crs,nodata=src.nodata,
                           compress='DEFLATE') as dst:
            dst.write(block,1)
        with rasterio.open(clip) as test:
            assert np.array_equal(test.read(1),block) and test.transform==src.window_transform(w) and test.crs==src.crs
    return {'source_url':URL,'archive_filename':archive.name,'archive_sha256':sha(archive),'archive_bytes':archive.stat().st_size,
            'crop_pixel_window_col_row_width_height':[int(w.col_off),int(w.row_off),int(w.width),int(w.height)],
            'crop_sha256':sha(clip),'crop_bytes':clip.stat().st_size,'crop_identical_to_original_grid_window':True}


def estimate(ds,geom):
    w=window_for_bounds(ds,geom.bounds); tf=ds.window_transform(w); vals=ds.read(1,window=w); rr,cc=np.indices(vals.shape)
    x=tf.c+tf.a*cc; y=tf.f+tf.e*rr
    pixel=shapely.box(x,y+tf.e,x+tf.a,y); area=shapely.area(shapely.intersection(pixel,geom)); covered=float(area.sum()); full=geom.area
    if abs(covered/full-1)>1e-8:raise ValueError('Area mismatch in pixel/zone overlay')
    valid=(vals!=ds.nodata)&np.isfinite(vals)
    if np.any(vals[valid]<0):raise ValueError('Negative count in valid GHS-POP pixels')
    valid_area=float(area[valid].sum()); known=float(np.sum(vals[valid]*area[valid]/abs(tf.a*tf.e),dtype=np.float64))
    return known,valid_area/full,full


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--frozen',type=Path,default=HERE.parents[1]/'manhattan/model/zone_definition.csv')
    a.add_argument('--model',type=Path,default=HERE.parents[1]/'manhattan/model/zone.csv')
    a.add_argument('--archive',type=Path,help='Optional published ZIP; checks and exports the bit-identical raster window')
    a.add_argument('--clip',type=Path,default=HERE/'ghs_pop_2020_manhattan_crop.tif')
    a.add_argument('--output',type=Path,default=HERE)
    args=a.parse_args(); args.output.mkdir(exist_ok=True,parents=True)
    polygons=build_polygons(args.frozen); model={r['zone_id']:r for r in read_csv(args.model)}
    if set(polygons)!=set(model):raise ValueError('Model and organizer zone keys differ')
    if args.archive:
        info=export_clip(args.archive,args.clip,polygons)
        (args.output/'ghsl_retrieval.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf-8')
    pairs=[]; observed=[]
    with rasterio.open(args.clip) as ds:
        for k in sorted(polygons):
            known,coverage,area=estimate(ds,polygons[k]); pop=int(model[k]['population']); eligible=coverage>=1-1e-8
            pairs.append(dict(entity_id=k,role=model[k]['active_flag'],population_census=pop,
                              ghsl_on_valid_area=round(known,8),zone_area_m2=round(area,4),
                              valid_area_share=round(coverage,12),complete=int(eligible)))
            if eligible:observed.append(dict(entity_id=k,observed_value=round(known,8)))
    write_csv(args.output/'zone_population_overlay.csv',pairs)
    if observed:write_csv(args.output/'observed_zone_population_ghsl.csv',observed)
    obs_sum=math.fsum(r['observed_value'] for r in observed)
    mod_sum=sum(int(model[r['entity_id']]['population']) for r in observed)
    err=math.fsum(abs(r['observed_value']-int(model[r['entity_id']]['population'])) for r in observed)
    summary={'zones_all':len(pairs),'zones_full_data':len(observed),'zones_with_missing_area':sum(1-r['complete'] for r in pairs),
             'coverage_policy':'all frozen zones with >=1-1e-8 valid footprint; no imputation or scaling of missing raster area',
             'eligible_projected_grid_total':obs_sum,'eligible_model_population':mod_sum,'census_population_all_zones':sum(int(r['population']) for r in model.values()),
             'eligible_share_of_model_population':mod_sum/sum(int(r['population']) for r in model.values()),
             'normalised_mae':err/obs_sum if obs_sum else None,'frozen_sha256':sha(args.frozen),'model_sha256':sha(args.model),'crop_sha256':sha(args.clip)}
    (args.output/'population_diagnostic.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
