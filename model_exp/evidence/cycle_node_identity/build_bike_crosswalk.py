"""Resolve named fallback bike vertices from original DOT geometry, LION segment and LION node."""
import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from pyogrio.raw import read
from pyproj import Transformer
from shapely import from_wkb, get_coordinates


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def build(project, modal, output, tolerance=0.15, control=False):
    bike_file = project/"optimization/active_modes/bike_routes_boro1.geojson"
    lion_file = project/"atr_links/nyclion_24d.zip"
    network = pd.read_csv(modal/"bicycle_links.csv.gz", dtype={"segmentid":str,"bikeid":str})
    fallback = network[(network.from_node_id.str.startswith("bike_") | network.to_node_id.str.startswith("bike_"))]
    if control:
        eligible=network.loc[network.geometry_validated_lion_ends.eq(1)
                             & ~network.street.str.upper().isin(["PARK ROW","PEARL STREET"])].copy()
        # Select once by a hash of source segment IDs; outcomes and coordinates do not enter.
        eligible["sample_order"]=eligible.segmentid.map(lambda x:hashlib.sha256(x.encode()).hexdigest())
        fallback=eligible.sort_values(["sample_order","link_id"]).drop_duplicates("segmentid").head(256)
    segments=set(fallback.segmentid.str.zfill(7))
    raw=defaultdict(list)
    for feature in json.loads(bike_file.read_bytes())["features"]:
        p,lines=feature["properties"],feature["geometry"]["coordinates"]
        if p["segmentid"] in segments and len(lines)==1 and lines[0]:
            raw[p["segmentid"],str(p["bikeid"])].append((p["street"],np.asarray([lines[0][0],lines[0][-1]])))
    db="/vsizip/"+lion_file.as_posix()+"/lion/lion.gdb"
    fields="SegmentID Street NodeIDFrom NodeLevelF NodeIDTo NodeLevelT".split()
    meta,_,geom,values=read(db,layer="lion",columns=fields)
    geo=defaultdict(list)
    for row,geometry in zip(pd.DataFrame(dict(zip(meta["fields"],values))).itertuples(index=False),geom):
        if row.SegmentID not in segments:
            continue
        if any(not isinstance(level,str) or len(level.strip())!=1 or not level.strip().isalpha() for level in [row.NodeLevelF,row.NodeLevelT]):
            continue
        if not geometry:
            continue
        points=get_coordinates(from_wkb(geometry))
        ends=(row.NodeIDFrom.strip(),row.NodeIDTo.strip())
        levels=(row.NodeLevelF.strip(),row.NodeLevelT.strip())
        geo[row.SegmentID].append((row.Street.strip().upper(),ends,levels,points[[0,-1]]))
    _,_,pointgeom,nvals=read(db,layer="node",columns=["NODEID"])
    wanted={n for forms in geo.values() for _,ends,_,_ in forms for n in ends}
    nodes={str(int(v)).zfill(7):get_coordinates(from_wkb(w))[0] for v,w in zip(nvals[0],pointgeom) if str(int(v)).zfill(7) in wanted}
    to_ny=Transformer.from_crs(4326,2263,always_xy=True)
    to_ll=Transformer.from_crs(2263,4326,always_xy=True)
    all_rows=defaultdict(list)
    assessed=[]
    for row in fallback.itertuples():
        seg=row.segmentid.zfill(7)
        proofs={}
        for street,lonlat in raw[seg,row.bikeid]:
            if street.upper().strip()!=row.street.upper().strip():
                continue
            dot=np.column_stack(to_ny.transform(lonlat[:,0],lonlat[:,1]))
            for name,ends,levels,coordinates in geo[seg]:
                if name!=street.upper().strip() or ends[0]==ends[1] or not all(key in nodes for key in ends):
                    continue
                # Both original geodatabase endpoints and their separately registered nodes must agree.
                for ids,lv,coords in [(ends,levels,coordinates),(ends[::-1],levels[::-1],coordinates[::-1])]:
                    nodecoords=np.asarray([nodes[n] for n in ids])
                    errors=np.maximum(np.linalg.norm(dot-coords,axis=1),np.linalg.norm(dot-nodecoords,axis=1))*1200/3937
                    if errors.max()<=tolerance:
                        target=tuple("lion_"+n+"_"+level for n,level in zip(ids,lv))
                        proofs[target]=min(proofs.get(target,float("inf")),float(errors.max()))
        proof,err=next(iter(proofs.items())) if len(proofs)==1 else ((None,None),None)
        ordered=proof if row.direction=="FT" else proof[::-1]
        endpoints=(row.from_node_id,row.to_node_id)
        if control:
            assessed.append((row.link_id, row.street,all(x is not None for x in ordered),list(ordered)==list(endpoints)))
            continue
        if any(key.startswith("lion_") and key!=canonical for key,canonical in zip(endpoints,ordered)):
            ordered=(None,None)
        for key,canonical in zip(endpoints,ordered):
            if key.startswith("bike_"):
                all_rows[key].append((canonical,row.link_id,err))
    if control:
        return {"description":"Hold back 256 geographically distributed pre-existing segment endpoint keys. Predict each orientation directly from the two original geometries and the attributed LION node registry. Both Park Row and Pearl St are excluded. Undetermined matches are separately reported. The controls use the same official inventories, not an external survey.",
                "sample":len(assessed),"streets":len({r[1] for r in assessed}),
                "accepted":sum(r[2] for r in assessed),"both_keys_correct":sum(r[3] for r in assessed),
                "accepted_incorrect":sum(r[2] and not r[3] for r in assessed),"abstained":sum(not r[2] for r in assessed),
                "tolerance_m":tolerance}
    out=[]
    for key,rows in sorted(all_rows.items()):
        refs={r[0] for r in rows}
        if None in refs or len(refs)!=1:
            continue
        canonical=refs.pop(); _,nid,level=canonical.split("_")
        lon,lat=to_ll.transform(*nodes[nid])
        out.append((key,canonical,lon,lat,max(r[2] for r in rows),";".join(sorted(r[1] for r in rows))))
    frame=pd.DataFrame(out,columns=["fallback_node","canonical_node","lon","lat","max_error_m","incident_dot_links"])
    frame.to_csv(output,index=False,float_format="%.10f")
    metadata={"threshold_m":tolerance,"proof":"Both oriented original segment endpoints and both grade-tagged LION node coordinates must match. All incoming and outgoing DOT arcs at one fallback vertex must independently imply the same canonical node. Existing LION endpoints are never rewritten.",
              "fallback_nodes":len(all_rows),"accepted_aliases":len(frame),"sources":{p.name:digest(p) for p in [bike_file,lion_file,modal/"bicycle_links.csv.gz"]},"crosswalk_sha256":digest(output)}
    return metadata


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project",type=Path,required=True)
    parser.add_argument("--modal",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--tolerance",type=float,default=0.15)
    parser.add_argument("--control",action="store_true")
    args=parser.parse_args()
    out=build(args.project,args.modal,args.output,args.tolerance,args.control)
    args.output.with_suffix(".json").write_text(json.dumps(out,indent=2)+"\n",encoding="utf8")
    print(json.dumps(out,indent=2))
