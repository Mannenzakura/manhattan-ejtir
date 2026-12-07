"""Extract the supplementary paths from the original LION delivery in the submitted city."""
import argparse, csv, hashlib, json
from collections import Counter
from pathlib import Path
import pandas as pd
from pyogrio.raw import read
import shapely
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import Transformer

FIELDS="SegmentID Street FeatureTyp RB_Layer SegmentTyp NonPed Status TrafDir RW_TYPE NodeIDFrom NodeIDTo NodeLevelF NodeLevelT BikeLane BIKE_TRAFDIR SHAPE_Length".split()
def extract(city,out):
    out.mkdir(exist_ok=True,parents=True)
    params=city/"pipeline/params/modal_inputs"
    layers={r["source"]:r for r in json.loads((city/"connection_manifest.json").read_bytes())["layers"]}
    info=layers["nyc_lion"]; src=city/info["carried_as"]
    with src.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=info["checksum"]:raise ValueError("LION source checksum failed")
    gdb="/vsizip/"+src.resolve().as_posix()+"/lion/lion.gdb"
    proj=Transformer.from_crs(4326,2263,always_xy=True)
    ll=Transformer.from_crs(2263,4326,always_xy=True)
    poly=transform(proj.transform,shape(json.loads((params/"island.json").read_bytes())["geometry"])).buffer(40)
    head,_,geo,v=read(gdb,layer="lion",columns=FIELDS,bbox=poly.bounds)
    df=pd.DataFrame(dict(zip(head["fields"],v)))
    for c in set(FIELDS)-{"SHAPE_Length"}:df[c]=df[c].fillna("").astype(str).str.strip()
    walk=pd.read_csv(params/"walk_links.csv.gz",dtype=str)
    existing=walk[["SegmentID","u","v"]].merge(df[["SegmentID","Street"]].drop_duplicates(),on="SegmentID",how="inner")
    same_street={(r.Street,k) for r in existing.itertuples() for k in [r.u,r.v]}
    path=(df.RB_Layer=="N")&(df.SegmentTyp=="U")&(df.TrafDir=="P")&(df.RW_TYPE=="6")&df.NonPed.isin(["","D"])
    # D explicitly permits walking; require the ground graph to continue along the same
    # named facility on both sides of the bridge, at the respective LION node grades.
    br=df.loc[(df.RW_TYPE=="3")&df.RB_Layer.isin(["B","R"])&df.NonPed.eq("D")&df.TrafDir.isin(["W","A","T"])]
    connected_bridge={row.Index for row in br.itertuples() if (row.Street,row.NodeIDFrom+"_"+row.NodeLevelF) in same_street
                      and (row.Street,row.NodeIDTo+"_"+row.NodeLevelT) in same_street}
    r=df.loc[(df.FeatureTyp=="0")&(df.Status=="2")&(path|df.index.isin(connected_bridge))&df.NodeLevelF.str.fullmatch("[A-Z]")&df.NodeLevelT.str.fullmatch("[A-Z]")].copy()
    r=r.loc[shapely.covered_by(shapely.from_wkb(geo[r.index]),poly)].copy()
    r["u"]=r.NodeIDFrom+"_"+r.NodeLevelF;r["v"]=r.NodeIDTo+"_"+r.NodeLevelT
    r=r[(r.u!=r.v)&(r.SHAPE_Length>0)].copy()
    r["pair"]=[tuple(sorted((i,j))) for i,j in zip(r.u,r.v)]
    r=r.drop_duplicates(["SegmentID","u","v","SHAPE_Length"])
    r=r.loc[~r.SegmentID.duplicated(keep=False)&~r.pair.duplicated(keep=False)]
    nodeinfo,_,ng,vals=read(gdb,layer="node",columns=["NODEID"])
    points=dict(zip([str(int(v)).zfill(7) for v in vals[0]],shapely.from_wkb(ng)))
    bike=pd.read_csv(params/"bicycle_links.csv.gz",dtype=str)
    # A DOT link whose position is already mapped to a different key has priority over LION.
    all_dot=json.loads((city/layers["nyc_bike_routes"]["carried_as"]).read_bytes())["features"]
    any_dot_ids={str(x["properties"]["segmentid"]).zfill(7) for x in all_dot if x["properties"].get("segmentid") is not None}
    # Preserve the existing dedicated and general street representations.
    represented_walk=set(walk.SegmentID);represented_walk_pairs={tuple(sorted((i,j))) for i,j in zip(walk.u,walk.v)}
    represented_bike=set(bike.segmentid.str.zfill(7))
    known=set(zip(bike.from_node_id,bike.to_node_id))
    rows=[];reasons=Counter(); emax=0.
    for a in r.sort_values("SegmentID").itertuples():
        start=points[a.NodeIDFrom];end=points[a.NodeIDTo]
        xy=shapely.get_coordinates(shapely.from_wkb(geo[a.Index]))
        err=max(shapely.distance(start,shapely.Point(xy[0])),shapely.distance(end,shapely.Point(xy[-1])))*1200/3937
        if err>5:
            reasons["endpoint_mismatch_gt_5m"]+=1;continue
        emax=max(emax,err)
        ux,uy=ll.transform(start.x,start.y);vx,vy=ll.transform(end.x,end.y)
        bike_named=any(k in a.Street for k in ["BIKE","BICYCLE","BIKEWAY"])
        foot=(a.SegmentID not in represented_walk and a.pair not in represented_walk_pairs and (not bike_named or "PED" in a.Street or "WALK" in a.Street))
        # Only accepted when both a positive facility marking and explicit legal direction are present.
        # Prefer the original NYC DOT inventory, even if that site's opening/geometry was unresolved.
        cycle=(a.RW_TYPE=="6" and a.BikeLane in ("1","2","3","4","11") and a.BIKE_TRAFDIR in ("FT","TF","TW") and a.SegmentID not in any_dot_ids|represented_bike and
               ("lion_"+a.u,"lion_"+a.v) not in known and ("lion_"+a.v,"lion_"+a.u) not in known)
        if not foot and not cycle:continue
        rows.append(dict(segment=a.SegmentID,street=a.Street,lion_rw_type=a.RW_TYPE,u=a.u,v=a.v,lon_from=ux,lat_from=uy,lon_to=vx,lat_to=vy,length_m=a.SHAPE_Length*1200/3937,
                         pedestrian=int(foot),bike_direction=a.BIKE_TRAFDIR if cycle else "",bike_lane=a.BikeLane if cycle else "",nonped=a.NonPed))
    with (out/"nonroadbed_paths.csv").open("w",newline="",encoding="utf8") as f:
        wr=csv.DictWriter(f,list(rows[0]),lineterminator="\n");wr.writeheader();wr.writerows(rows)
    summary=dict(lion_sha=info["checksum"],eligible_unique=len(r),endpoint_exclusions=dict(reasons),max_accepted_endpoint_offset_m=emax,
                 path_segments=len(rows),walk_segments=sum(x["pedestrian"] for x in rows),bike_segments=sum(bool(x["bike_direction"]) for x in rows),
                 walkable_bridges=sum(x["lion_rw_type"]=="3" for x in rows))
    (out/"derivation.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf8")
    print(summary)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--city",type=Path,required=True);a.add_argument("--out",type=Path,required=True)
    args=a.parse_args();extract(args.city,args.out)
