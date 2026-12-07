"""Rebuild attributed surface routes and a frequency-based morning subway network."""
import argparse
import json
from pathlib import Path
from m21 import add_service
from shared_streets import ordinary_directions
from platform_wait import SCHEDULE_NAME, expected_platform_waits

from shapely import points, covers, prepare

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import Point, LineString, shape
from shapely.ops import transform

PROJECT=Path(__file__).resolve().parents[1]
P=PROJECT/"pipeline/params/modal_inputs"
MODEL=PROJECT/"model"
XY=Transformer.from_crs(4326,32618,always_xy=True).transform
WALK_SPEED=4.32  # 1.2 m/s, consistent with the team's surface-walk study
BIKE_SPEED=15.0  # scenario speed in km/h


def source(name,**kwargs):
    return pd.read_csv(P/(name+".csv.gz"),keep_default_na=False,**kwargs)


def select_access(ordered, candidates, xy, land, usable):
    """Nearest visible endpoint, with an optional short walk to a bidirectionally usable access."""
    fallback = None
    for j in ordered:
        key, nx, ny = candidates[j]
        distance = float(np.hypot(nx - xy[0], ny - xy[1]))
        if fallback is not None and distance > fallback[1] + 120.0:
            break
        if not land.covers(LineString([xy, (nx, ny)])):
            continue
        if fallback is None:
            fallback = (key, distance)
        if usable is None or key in usable:
            return key, distance
    return fallback


def network(mode,vertices,arcs,access_ids,zones,island,threshold,cycle_access="usable",vertex_order=None,bus_access=()):
    usable = None
    if mode == "bicycle" and cycle_access == "usable":
        has_in = {arc[1] for arc in arcs if arc[0] != arc[1]}
        has_out = {arc[0] for arc in arcs if arc[0] != arc[1]}
        usable = has_in & has_out
    # Unique ID namespace for each mode, separate from zone centroids.
    base={"pedestrian":20000000,"bicycle":30000000,"transit":40000000}[mode]
    nodes={key:(base+i,lon,lat) for i,(key,(lon,lat)) in enumerate(vertex_order if vertex_order is not None else sorted(vertices.items()),1)}
    link_rows=[]
    def add(u,v,minutes,kind,src,route="",service="",wait=0.):
        if not np.isfinite(minutes) or minutes < 0:
            raise ValueError("invalid modal time")
        link_rows.append((len(link_rows)+1,u,v,minutes,kind,src,route,service,wait))
    additional_links=[]
    for u,v,minutes,kind,src,route,service,wait in arcs:
        row=(nodes[u][0],nodes[v][0],minutes,kind,src,route,service,wait)
        if bus_access and (u[0].startswith("zzbus") or v[0].startswith("zzbus")):
            additional_links.append(row)
        else:
            add(*row)
    node_rows=list(nodes.values())
    xy_access=[(k,*XY(*vertices[k])) for k in sorted(access_ids)]
    # Restrict the candidate points AND the straight connector to physical island land;
    # the allowance of 12 m reflects shoreline cartography, not an across-river link.
    land=island.buffer(12)
    # The buffered shoreline is identical for every endpoint in this call.
    # GEOS prepares it once; the vector predicate retains candidate order.
    prepare(land)
    coords = np.array([(x, y) for _, x, y in xy_access], dtype=float).reshape((-1, 2))
    inside = covers(land, points(coords))
    candidates = [row for row, keep in zip(xy_access, inside) if keep]
    if not candidates:
        raise ValueError(f"{mode} has no eligible island access points")
    tree=cKDTree([(x,y) for _,x,y in candidates]); attachments=[]
    for z in zones.itertuples():
        x,y=XY(z.x_coord,z.y_coord)
        if not land.covers(Point(x,y)):
            continue
        nearby=tree.query_ball_point((x,y),threshold)
        ordered=sorted(nearby,key=lambda j:((candidates[j][1]-x)**2+(candidates[j][2]-y)**2,candidates[j][0]))
        selected=select_access(ordered,candidates,(x,y),land,usable)
        if selected is None:
            continue
        k,distance=selected
        minutes=distance/1000/WALK_SPEED*60
        centroid=int(z.centroid_node_id); target=nodes[k][0]
        node_rows.append((centroid,z.x_coord,z.y_coord))
        add(centroid,target,minutes,"access","zone access connector")
        add(target,centroid,minutes,"egress","zone access connector")
        attachments.append((z.zone_id,centroid,target,distance,mode))
    if bus_access:
        for row in additional_links:
            add(*row)
        recorded={n[0] for n in node_rows}
        zone_info={z.zone_id:z for z in zones.itertuples()}
        for row in bus_access:
            z=zone_info[row["zone"]]; c=int(z.centroid_node_id); assert c==row["centroid"]
            k=("zzbus",row["stop"]); distance=row["walk_m"]
            if not 0<=distance<=400:raise ValueError("Invalid M21 walking access")
            if c not in recorded:node_rows.append((c,z.x_coord,z.y_coord)); recorded.add(c)
            target=nodes[k][0]; minutes=distance/1000/WALK_SPEED*60
            add(c,target,minutes,"access","LION foot network to M21 stop")
            add(target,c,minutes,"egress","LION foot network from M21 stop")
            attachments.append((z.zone_id,c,target,distance,mode))
    out=MODEL/"modes"/mode;out.mkdir(exist_ok=True,parents=True)
    for name,rows,cols in [
            ("node",node_rows,["node_id","x_coord","y_coord"]),
            ("link",link_rows,["link_id","from_node_id","to_node_id","travel_time_min","link_type","source","route_id","service_id","wait_time_min"]),
            ("zone_connector",attachments,["zone_id","centroid_node_id","network_node_id","length_m","mode"])]:
        pd.DataFrame(rows,columns=cols).to_csv(out/(name+".csv.gz"),index=False,compression={"method":"gzip","mtime":0})
    return {"nodes":len(node_rows),"links":len(link_rows),"connected_zones":len({item[0] for item in attachments}),
            "distance_limit_m":threshold,"max_connector_m":round(max((a[3] for a in attachments),default=0.),2)}



def certified_bicycle_vertices(nodes, links, registry):
    """Restore topology where original DOT segment endpoints and signed LION node grades agree."""
    aliases = pd.read_csv(registry)
    if aliases.fallback_node.duplicated().any():
        raise ValueError("Ambiguous NYC bicycle vertex identity")
    verified = aliases.set_index("fallback_node").canonical_node.to_dict()
    known = set(nodes.key)
    if not set(verified) <= known:
        raise ValueError("Bicycle vertex crosswalk differs from the frozen input")
    for row in aliases.itertuples():
        incident = links.loc[(links.from_node_id == row.fallback_node)
                             | (links.to_node_id == row.fallback_node), "link_id"]
        if set(incident) != set(row.incident_dot_links.split(";")):
            raise ValueError(f"Stale NYC bicycle directions for {row.fallback_node}")
    translated = links.copy()
    for col in ("from_node_id", "to_node_id"):
        translated[col] = links[col].replace(verified)
    if ((translated.from_node_id == translated.to_node_id) &
            (links.from_node_id != links.to_node_id)).any():
        raise ValueError("Unexpected source arc collapse")
    old = nodes.loc[~nodes.key.isin(verified), ["key", "lon", "lat"]]
    introduced = aliases.loc[~aliases.canonical_node.isin(old.key),
                             ["canonical_node", "lon", "lat"]].drop_duplicates("canonical_node")
    return pd.concat([old, introduced.rename(columns={"canonical_node":"key"})]), translated


def supplement_paths(mode, vertices, arcs):
    """Add explicit, dated LION paths outside the roadbed cartographic layer."""
    paths=source("nonroadbed_paths",dtype={"segment":str})
    for r in paths.itertuples():
        if mode=="pedestrian" and not r.pedestrian:continue
        if mode=="bicycle" and not r.bike_direction:continue
        a,b=(r.u,r.v) if mode=="pedestrian" else ("lion_"+r.u,"lion_"+r.v)
        vertices.setdefault(a,(r.lon_from,r.lat_from));vertices.setdefault(b,(r.lon_to,r.lat_to))
        cost=60*r.length_m/1000/(WALK_SPEED if mode=="pedestrian" else BIKE_SPEED)
        kind="pedestrian corridor" if mode=="pedestrian" else "bikeway"
        for tail,head,d in [(a,b,"FT"),(b,a,"TF")]:
            if mode=="bicycle" and r.bike_direction not in ("TW",d):continue
            arcs.append((tail,head,cost,kind,"NYC LION designated path "+r.segment,"","",0.))





def largest_weak_component(vertices, arcs):
    """Retain only the largest undirected connected component of the surface modal graph."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components
    keys = sorted(vertices.keys())
    idx = {k: i for i, k in enumerate(keys)}
    u, v = [], []
    for a in arcs:
        if a[0] in idx and a[1] in idx:
            u.append(idx[a[0]])
            v.append(idx[a[1]])
    g = csr_matrix(([1.0] * len(u), (u, v)), shape=(len(keys), len(keys)))
    _, labels = connected_components(g, directed=False)
    counts = np.bincount(labels)
    best = int(np.argmax(counts))
    kept = {keys[i] for i, lbl in enumerate(labels) if lbl == best}
    v_new = {k: xy for k, xy in vertices.items() if k in kept}
    a_new = [a for a in arcs if a[0] in kept and a[1] in kept]
    return v_new, a_new

def surface(mode,zones,island,dedicated_only=False,cycle_access="usable"):
    if mode=="bicycle":
        n=source("bicycle_nodes").rename(columns={"node_id":"key"})
        e=source("bicycle_links")
        n,e=certified_bicycle_vertices(n,e,P/"bike_endpoint_crosswalk.csv")
        arcs=[(str(r.from_node_id),str(r.to_node_id),r.length_m/1000/BIKE_SPEED*60,"bikeway",
               "NYC DOT facility "+str(r.bikeid),"","",0.) for r in e.itertuples()]
        vertices={str(r.key):(r.lon,r.lat) for r in n.itertuples()}
        if not dedicated_only:
            # NYC DOT permits riding on ordinary local/arterial streets, subject to
            # signed restrictions and traffic direction. A dedicated facility from
            # the DOT register takes precedence on every segment it represents.
            dedicated=set(e.segmentid.astype(str).str.lstrip("0"))
            local=source("walk_links",dtype={"SegmentID":str,"RW_TYPE":str,"TrafDir":str})
            opposite = ordinary_directions(e, local, P.parent/"network_inputs/physical_links.csv.gz")
            coords={r.key:(r.lon,r.lat) for r in source("walk_nodes").itertuples()}
            for r in local.itertuples():
                if r.RW_TYPE!="1" or r.TrafDir not in {"A","W","T"}:
                    continue
                for u,v,direction in [(r.u,r.v,"W"),(r.v,r.u,"A")]:
                    if r.TrafDir not in {direction,"T"}:
                        continue
                    a,b="lion_"+u,"lion_"+v
                    if r.SegmentID.lstrip("0") in dedicated and opposite.get(r.SegmentID) != (a,b):
                        continue
                    vertices.setdefault(a,coords[u]);vertices.setdefault(b,coords[v])
                    arcs.append((a,b,r.length_m/1000/BIKE_SPEED*60,"local street cycling","NYC LION street "+r.SegmentID,"","",0.))
        access_limit=600
    else:
        n=source("walk_nodes"); e=source("walk_links")
        arcs=[(u,v,r.length_m/1000/WALK_SPEED*60,"pedestrian corridor","NYC LION segment "+str(r.SegmentID),"","",0.)
              for r in e.itertuples() for u,v in [(r.u,r.v),(r.v,r.u)]]
        access_limit=450
        vertices={str(r.key):(r.lon,r.lat) for r in n.itertuples()}
    # Keep the original access policy and existing public node IDs after adding through paths.
    access_ids=set(vertices)
    originals=sorted(vertices.items())
    if not (mode=="bicycle" and dedicated_only):
        supplement_paths(mode,vertices,arcs)
    vertices, arcs = largest_weak_component(vertices, arcs)
    access_ids = access_ids & set(vertices)
    originals = [(k, xy) for k, xy in originals if k in vertices]
    extra = sorted((k, xy) for k, xy in vertices.items() if k not in access_ids)
    return network(mode, vertices, arcs, access_ids, zones, island, access_limit, cycle_access, originals + extra)


def rail(zones,island,scheduled_stops,boarding_rule):
    stations=source("stations",dtype={"gtfs_parent_station":str})
    timetable=source("timetable",dtype={"from_station":str,"to_station":str,"direction":str,"route":str})
    xy={str(r.gtfs_parent_station):(float(r.longitude),float(r.latitude)) for r in stations.itertuples()}
    vertices={("stop",s):v for s,v in xy.items()}
    arcs=[]; boarding={}; service="MTA_2024-10-09_0800-0859"
    for r in timetable.itertuples():
        a,b=r.from_station,r.to_station
        up=("service",r.route,r.direction,a);down=("service",r.route,r.direction,b)
        vertices[up]=xy[a];vertices[down]=xy[b]
        arcs.append((up,down,r.runtime_median_seconds/60,"in_vehicle","MTA historical scheduled stop intervals",r.route,service,0.))
        # Branches share a route label. Use the largest observed single branch
        # frequency, so common trains cannot be counted twice at a stop.
        boarding[up]=max(boarding.get(up,0),int(r.departures_0800_0859))
    present={(route,direction,s) for _,route,direction,s in boarding}
    waits=expected_platform_waits(scheduled_stops,present) if boarding_rule=="timetable" else {}
    for state in sorted(k for k in vertices if k[0]=="service"):
        _,route,direction,s=state
        arcs.append((state,("stop",s),0.,"alighting","same platform circulation",route,service,0.))
        if state in boarding:
            key=(route,direction,s)
            wait=waits.get(key,30/boarding[state])
            origin=("time-average wait from 08:00-09:00 scheduled departures" if key in waits
                    else "half representative hourly scheduled headway")
            arcs.append((("stop",s),state,wait,"boarding",origin,route,service,wait))
    transfers=source("transfers",dtype=str)
    for r in transfers.itertuples():
        if r.from_stop_id!=r.to_stop_id and r.from_stop_id in xy and r.to_stop_id in xy and r.transfer_type=="2":
            arcs.append((("stop",r.from_stop_id),("stop",r.to_stop_id),float(r.min_transfer_time)/60,"transfer","MTA GTFS stated transfer minimum","","",0.))
    platforms={("stop",s) for s in xy}
    bus_access=add_service(P, vertices, arcs, platforms)
    return network("transit",vertices,arcs,platforms,zones,island,800,bus_access=bus_access)


def run(cycle_access="usable",scheduled_stops=None,boarding_rule="timetable"):
    scheduled_stops=scheduled_stops or PROJECT/"evidence/sources"/SCHEDULE_NAME
    z=MODEL/"zone.csv"
    zones=pd.read_csv(z if z.exists() else MODEL/"zone.csv.gz",dtype={"zone_id":str})
    island=transform(XY,shape(json.loads((P/"island.json").read_bytes())["geometry"]))
    results={m:surface(m,zones,island,cycle_access=cycle_access) for m in ("pedestrian","bicycle")}
    results["transit"]=rail(zones,island,scheduled_stops,boarding_rule)
    print(json.dumps(results,indent=2))
    return results


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycle-access", choices=("nearest","usable"), default="usable",
                        help="prefer a bicycle endpoint with legal incoming and outgoing arcs within 120 m additional walk")
    parser.add_argument("--scheduled-stops",type=Path,help="pinned October 9 public MTA scheduled stops")
    parser.add_argument("--boarding-rule",choices=("timetable","half-frequency"),default="timetable")
    args=parser.parse_args()
    run(args.cycle_access,args.scheduled_stops,args.boarding_rule)
