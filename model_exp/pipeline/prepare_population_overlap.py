"""Precompute geometric overlap and export unaltered census-independent JRC raster samples.

Requires the GIS stack used by compare_ghsl.py (rasterio, pyproj, shapely, numpy).
The public archive, exact GeoTIFF crop, cell mask and projected polygons can be independently
reprocessed. The online model rebuild uses the packaged cells and geometric overlaps.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path

import numpy as np
import rasterio
import shapely
from compare_ghsl import build_polygons, window_for_bounds


def write_gz(path,fields,rows):
    with path.open('wb') as raw, gzip.GzipFile(filename='', fileobj=raw, mode='wb', mtime=0) as target:
        with io.TextIOWrapper(target,encoding='utf8',newline='') as stream:
            writer=csv.writer(stream,lineterminator='\n')
            writer.writerow(fields)
            writer.writerows(rows)


def main(frozen,clip,out):
    out.mkdir(parents=True,exist_ok=True)
    zones=build_polygons(frozen)
    with rasterio.open(clip) as ds:
        values=ds.read(1)
        cells=[(r*ds.width+c,repr(float(v))) for (r,c),v in np.ndenumerate(values) if v!=ds.nodata]
        write_gz(out/'ghsl_crop_cells.csv.gz',['pixel','people'],cells)
        weights=[]
        for key,poly in sorted(zones.items()):
            w=window_for_bounds(ds,poly.bounds); tr=ds.window_transform(w)
            rr,cc=np.indices((int(w.height),int(w.width)))
            x=tr.c+tr.a*cc; y=tr.f+tr.e*rr
            cut=shapely.box(x,y+tr.e,x+tr.a,y)
            fraction=shapely.area(shapely.intersection(cut,poly))/abs(tr.a*tr.e)
            if abs(float(fraction.sum())*abs(tr.a*tr.e)/poly.area-1)>1e-8:
                raise ValueError(f'Area mismatch {key}')
            for (r,c),f in np.ndenumerate(fraction):
                if f<=0: continue
                row=int(w.row_off)+r; col=int(w.col_off)+c
                if values[row,col]==ds.nodata:raise ValueError(f'No data in observed cell {key}')
                weights.append((key,row*ds.width+col,repr(float(f))))
        write_gz(out/'ghsl_zone_pixel_fraction.csv.gz',['zone_id','pixel','fraction_of_pixel_area'],weights)
    hashes={name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in [('frozen',frozen),('clip',clip),('cells',out/'ghsl_crop_cells.csv.gz'),('overlaps',out/'ghsl_zone_pixel_fraction.csv.gz')]}
    print(json.dumps(dict(rows=len(weights),pixels=len(cells),zones=len(zones),sha256=hashes)))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--frozen',type=Path,required=True);p.add_argument('--clip',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();main(args.frozen,args.clip,args.output)
