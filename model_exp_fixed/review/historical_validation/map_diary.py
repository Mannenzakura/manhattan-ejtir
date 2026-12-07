"""Independently map the earlier survey's 1990 tracts to the frozen 90 Manhattan cells."""
import argparse,collections,csv,gzip,hashlib,io,json,math
from functools import lru_cache
from pathlib import Path
import numpy as np,pyogrio.raw,pyreadstat,s2cell
from pyproj import Transformer
from shapely import from_wkb,from_wkt,make_valid,union_all
from shapely.geometry import Point,shape
from shapely.ops import transform
def market(c):
    if c in {"36047","36085"}:return "Brooklyn"
    if c in {"36081","36059","36103"}:return "Queens"
    if c.startswith(("34","42")) or c=="36087":return "New Jersey"
    if c.startswith("09") or c in {"36005","36119","36079","36027"}:return "Bronx"
def distance(a,b):
    return 111.2*math.hypot((a[0]-b[0])*math.cos(math.radians((a[1]+b[1])/2)),a[1]-b[1])
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def csvout(path,rows):
    with path.open("wb") as file,gzip.GzipFile(filename="",mode="wb",mtime=0,fileobj=file) as z,io.TextIOWrapper(z,encoding="utf8",newline="") as t:
        writer=csv.DictWriter(t,fieldnames=list(rows[0]),lineterminator="\n");writer.writeheader();writer.writerows(rows)
def main(src,kit,out):
    out.mkdir(exist_ok=True,parents=True)
    study=kit/"docs/public/study_areas";zones={r["zone_id"]:r for r in csv.DictReader((study/"manhattan_zone_definition.csv").open(encoding="utf-8-sig"))}
    shoreline=shape(json.loads((study/"manhattan_boundary.geojson").read_bytes())["geometry"])
    gates=json.loads((study/"study_areas.json").read_bytes())["cities"]["manhattan"]["gateways"]
    sub=src/"TRIP_6DR_PUD.sav"
    cols=["tctrc_o","tctrc_d","day_end","weekday","exp_f","sampno","persno","placeno","tripurp1","timedepa"]
    df,m=pyreadstat.read_sav(str(sub),usecols=cols);df.index.name="row0"
    for col in ("tctrc_o","tctrc_d"):df[col]=df[col].str.strip()
    needed=set(df.tctrc_o)|set(df.tctrc_d)
    pointdata=collections.defaultdict(list);files=[sub]
    for state in ("09","34","36","42"):
        p=src/f"tr{state}_d90_shp.zip";files.append(p)
        meta,_,geom,fields=pyogrio.raw.read("/vsizip/"+p.resolve().as_posix(),columns=["ST","CO","TRACTBASE","TRACTSUF"])
        for rec,g in zip(zip(*fields),geom):
            r=dict(zip(meta["fields"],rec))
            if not all(r[k] for k in ("ST","CO","TRACTBASE")): continue
            name=r["ST"]+r["CO"]+r["TRACTBASE"]+(r["TRACTSUF"] or "")
            if name in needed and g is not None:pointdata[name].append(from_wkb(g))
    proj=Transformer.from_crs(4326,32618,always_xy=True).transform
    inv=Transformer.from_crs(32618,4326,always_xy=True).transform
    poly={k:transform(proj,from_wkt(r["geometry_wkt"])) for k,r in zones.items() if r["active_flag"]!="external"}
    island_proj=transform(proj,shoreline); reps={}; diag=[];alloc=[]
    # Use an interior point of the largest land component; the centroid is the comparison.
    for name,parts in sorted(pointdata.items()):
        gp=union_all([make_valid(transform(proj,x)) for x in parts]);cp=gp.centroid
        comps=[s for s in getattr(gp,"geoms",[gp]) if s.geom_type in ("Polygon","MultiPolygon")]
        if not comps:continue
        ip=max(comps,key=lambda x:x.area).representative_point()
        coords=[inv(ip.x,ip.y),inv(cp.x,cp.y)]
        areas={}
        if name.startswith("36061"):
            land=gp.intersection(island_proj)
            for z,gz in poly.items():
                area=land.intersection(gz).area
                if area>1:areas[z]=area/gp.area
            for z,share in areas.items():alloc.append(dict(tract=name,zone_id=z,tract_area_fraction=share))
        # Dominant cell on island only if at least half the tract overlaps the modeled island.
        dominant=max(areas,key=lambda k:(areas[k],k)) if sum(areas.values())>=.5 else ""
        reps[name]=(coords,dominant)
        diag.append(dict(tract=name,inside_lon=coords[0][0],inside_lat=coords[0][1],centroid_lon=coords[1][0],centroid_lat=coords[1][1],dominant_zone=dominant or "",island_covered_fraction=sum(areas.values()),dominant_fraction=areas.get(dominant,0),cells_intersected=len(areas)))
    @lru_cache(None)
    def local(t,alt):
        if t not in reps or not t.startswith("36061"):return None
        pts,dominant=reps[t]
        if alt==2:return dominant or None
        x,y=pts[alt];zone="s2:L13:"+s2cell.lat_lon_to_token(y,x,level=13)
        if shoreline.contains(Point(x,y)) and zone in poly:return zone
    @lru_cache(None)
    def outer(t,i,inbound,alt):
        if t not in reps or i not in reps:return None
        side=market(t[:5]);opts=[g for g in gates if g["side"].split(" (")[0]==side and g["crossing"]!=("Willis Avenue Bridge" if inbound else "Third Avenue Bridge")]
        if not opts:return None
        s=min(alt,1);a,b=reps[t][0][s],reps[i][0][s]
        return min(opts,key=lambda g:(distance(a,(g["lon"],g["lat"]))+distance((g["lon"],g["lat"]),b),g["crossing"]))["zone_id"]
    counts=[collections.Counter() for _ in range(3)];weights=[collections.Counter() for _ in range(3)]
    def assign(o,d,alt):
        if o[:5]!="36061" and d[:5]!="36061":return "no_ny_county_endpoint","",""
        oz,dz=local(o,alt),local(d,alt)
        if not (oz or dz):return "no_located_island_endpoint","",""
        oz=oz or outer(o,d,True,alt);dz=dz or outer(d,o,False,alt)
        if not oz or not dz:
            return ("tract_unlocated" if o not in reps or d not in reps else "off_island_county_or_unsupported_market"),"",""
        return "mapped",oz,dz
    cohort=[]; comparison=[]; excl=collections.Counter();hh=set()
    for r in df.itertuples():
        wt=r.exp_f
        if r.day_end!=1 or not math.isfinite(wt) or wt<=0:
            excl["weekend_or_missing_day" if r.day_end!=1 else "nonpositive_or_missing_weight"]+=1;continue
        results=[assign(r.tctrc_o,r.tctrc_d,alt) for alt in range(3)]
        for i,(reason,_,__) in enumerate(results):counts[i][reason]+=1;weights[i][reason]+=wt
        if any(a[0]=="mapped" for a in results):
            comparison.append(dict(row0=r.Index,tract_o=r.tctrc_o,tract_d=r.tctrc_d,origin_zone=results[0][1],destination_zone=results[0][2],centroid_origin=results[1][1],centroid_destination=results[1][2],dominant_origin=results[2][1],dominant_destination=results[2][2]))
        if results[0][0]=="mapped":
            cohort.append(dict(row0=r.Index,origin_zone=results[0][1],destination_zone=results[0][2]));hh.add(r.sampno)
    csvout(out/"cohort.csv.gz",cohort);csvout(out/"alternatives.csv.gz",comparison);csvout(out/"tract_points.csv.gz",diag);csvout(out/"tract_local_area_weights.csv.gz",alloc)
    sums=dict(survey_rows=len(df),mapped_hhs=len(hh),nonempty_tract_codes=len(needed-{""}),shapefile_matched=len(reps),unmatched_tracts=sorted(needed-set(reps)-{""}),filter_counts=excl,rows_by_assignment=counts,weights_by_assignment=weights,coordinate_rule_labels=["largest component inside point","area centroid","dominant S2 when at least half of tract in covered island; centroid to gateway"],distinct_parents=len({zones[r["origin_zone"]]["parent_zone_id"] for r in cohort}|{zones[r["destination_zone"]]["parent_zone_id"] for r in cohort}),input_sha256={p.name:sha(p) for p in files+[study/"manhattan_zone_definition.csv",study/"study_areas.json",study/"manhattan_boundary.geojson"]})
    (out/"summary.json").write_text(json.dumps(sums,indent=2)+"\n",encoding="utf8");print(len(cohort),sums["mapped_hhs"],len(reps),sums["distinct_parents"])
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--raw",required=True,type=Path);a.add_argument("--kit",required=True,type=Path);a.add_argument("--out",required=True,type=Path);args=a.parse_args();main(args.raw,args.kit,args.out)

