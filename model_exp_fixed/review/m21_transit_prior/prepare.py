"""Make the map-matching and operating-time controls from original MTA bytes and a built city."""
import argparse,csv,hashlib,json,math
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
from pyproj import Transformer
from shapely import from_wkt,STRtree,Point
from shapely.ops import transform,linemerge

def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def load(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def unit(line,s):
    a,b=(line.interpolate(x) for x in (max(0,s-2),min(line.length,s+2)))
    length=a.distance(b);return ((b.x-a.x)/length,(b.y-a.y)/length) if length>0 else (0,0)
def main(c,raw,shape,clock,out):
    assert sha(shape)==load(c/"evidence/receipts/m21_2024sep_shapes.json")["sha256"]
    assert sha(clock)==load(c/"evidence/receipts/m21_20241009_service.json")["sha256"]
    selected={(r["direction"],r["shape_id"]) for r in read(clock)}
    receipt=load(raw/"receipts.json")
    assert sha(raw/"mta_period.csv")==receipt["mta_period.csv"]["sha256"] and sha(raw/"mta_count.csv")==receipt["mta_count.csv"]["sha256"]
    obs=read(raw/"mta_period.csv");assert len(obs)==int(read(raw/"mta_count.csv")[0]["n"])
    ctrl=load(c/"pipeline/params/modal_inputs/m21_controls.json")
    xy=ctrl["positions"];seg=ctrl["segments"]
    proj=Transformer.from_crs(4326,32618,always_xy=True).transform
    shapes={};point=lambda s:Point(*proj(*xy[s]))
    for r in read(shape):
        if (r["direction"],r["shape_id"]) not in selected: continue
        if r["valid_from"]>"2024-10-09" or r["valid_to"]<"2024-10-09":continue
        line=linemerge(transform(proj,from_wkt(r["geometry"])))
        if line.geom_type!="LineString":raise ValueError("M21 shape disconnected")
        dr=r["direction"]; up=next(s["start"] for s in seg if s["direction"]==dr)
        if line.interpolate(0).distance(point(up))>line.interpolate(line.length).distance(point(up)):line=line.reverse()
        if dr in shapes and not shapes[dr].equals_exact(line,.001):raise ValueError("Ambiguous October route shape")
        shapes[dr]=line
    rows=read(c/"model/link.csv")
    eligible=[r for r in rows if r["is_connector"]=="0" and r["facility_type"]=="street" and r["geometry"].startswith("LINESTRING")]
    # Before projecting, restrict to the rectangular search extent of the M21 corridor.
    subset=[];geoms=[];bounds=(-74.02,40.70,-73.96,40.75)
    for r in eligible:
        line=from_wkt(r["geometry"]);x,y,X,Y=line.bounds
        if X<bounds[0] or x>bounds[2] or Y<bounds[1] or y>bounds[3]:continue
        subset.append(int(r["link_id"]));geoms.append(transform(proj,line))
    tree=STRtree(geoms); geometries={}
    for r in obs:
        a,b,dr=r["timepoint_stop_id"],r["next_timepoint_stop_id"],r["direction"]
        key=(dr,a,b)
        if key in geometries:continue
        dists=defaultdict(float);line=shapes[dr];start=line.project(point(a));end=line.project(point(b))
        assert end>start
        n=math.ceil((end-start)/10);step=(end-start)/n
        for i in range(n):
            off=start+(i+.5)*step;pt=line.interpolate(off);v=unit(line,off);hits=[]
            for j in tree.query(pt.buffer(18)):
                g=geoms[j];d=pt.distance(g)
                if d>18:continue
                u=unit(g,g.project(pt))
                if v[0]*u[0]+v[1]*u[1]>=math.cos(math.pi/4):hits.append((d,j))
            hits.sort()
            if not hits or len(hits)>1 and hits[1][0]-hits[0][0]<1:continue
            dists[subset[hits[0][1]]]+=step
        links={str(k):round(v/1000,8) for k,v in sorted(dists.items())}
        frac=sum(dists.values())/(end-start)
        route=[s for s in seg if s["direction"]==dr]
        aa=next(i for i,s in enumerate(route) if s["start"]==a)
        bb=next(i for i,s in enumerate(route) if s["end"]==b)
        assert bb>=aa
        geometries[key]=dict(shape_km=round((end-start)/1000,8),mapped_fraction=round(frac,7),link_km=links,
                            schedule_min=sum(s["runtime_min"] for s in route[aa:bb+1]))
    sections=[]
    for r in obs:
        dr,a,b=r["direction"],r["timepoint_stop_id"],r["next_timepoint_stop_id"];g=geometries[dr,a,b]
        assert r["route_type"]=="Local" and int(r["bus_trip_count"])>0
        ratio=g["shape_km"]/(float(r["road_distance"])*1.609344)
        sections.append(dict(month=int(r["month"]),direction=dr,start=a,end=b,observed_section_mean_min=float(r["average_travel_time"]),
                             section_traversals=int(r["bus_trip_count"]),publisher_distance_km=float(r["road_distance"])*1.609344,
                             included=(0.85<=ratio<=1.15 and g["mapped_fraction"]>=.85),**g))
    h=hashlib.sha256()
    for r in sorted(eligible,key=lambda r:int(r["link_id"])):
        h.update((r["link_id"]+" "+r["geometry"]+"\n").encode())
    doc=dict(original_mta_sha256=sha(raw/"mta_period.csv"),original_shape_sha256=sha(shape),eligible_street_geometries_sha256=h.hexdigest(),sections=sections)
    out.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf8");print(len(sections),sum(r["included"] for r in sections))
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--city",type=Path,required=True);a.add_argument("--raw",type=Path,required=True);a.add_argument("--shape",type=Path,required=True);a.add_argument("--out",type=Path,required=True)
    a.add_argument("--clock",type=Path,required=True)
    p=a.parse_args();main(p.city,p.raw,p.shape,p.clock,p.out)

