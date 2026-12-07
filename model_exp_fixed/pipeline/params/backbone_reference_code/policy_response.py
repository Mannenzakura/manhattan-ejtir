"""Counterfactual overrides for observed base-year demographics, road supply and modal costs."""
from collections import defaultdict
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra


def policy_changes(path, key, cols):
    table=pd.read_csv(path, dtype={key:str}, keep_default_na=False).set_index(key, verify_integrity=True)
    for col in cols:
        for name in (col, "reference_"+col):
            table[name]=pd.to_numeric(table[name], errors="raise")
            if not np.isfinite(table[name]).all() or (table[name]<0).any():
                raise ValueError(f"Invalid {name} in {path}")
    changed=table[[col for col in cols]].to_numpy()!=table[["reference_"+col for col in cols]].to_numpy()
    return table.loc[changed.any(axis=1)]


def time_matrix(links,zones):
    # Centroids can begin and end a trip; an arriving trip cannot return to the graph through one.
    nodes=sorted(set(links.from_node_id)|set(links.to_node_id))
    vertex={v:i for i,v in enumerate(nodes)}
    centroids=list(zones.centroid_node_id)
    sinks={v:i+len(nodes) for i,v in enumerate(centroids)}
    edge=pd.DataFrame({"u":links.from_node_id.map(vertex),"v":links.to_node_id.map(vertex|sinks),
                       "t":60*links.length_km/links.free_speed_kph})
    shortest=edge.groupby(["u","v"]).t.min().reset_index()
    size=len(nodes)+len(sinks)
    graph=csr_matrix((shortest.t,(shortest.u,shortest.v)),shape=(size,size))
    times=dijkstra(graph,indices=[vertex[v] for v in centroids], directed=True)
    result=times[:,[sinks[v] for v in centroids]]
    np.fill_diagonal(result,0.)
    return result


def inputs(city_root,model):
    """Apply populated override rows after rebuilding raw network/population from sources."""
    source=Path(city_root)
    files=(source/"gmns/link.csv",source/"city/population.csv")
    if not any(p.exists() for p in files): return {}
    if not all(p.exists() for p in files): raise ValueError("Incomplete policy input pair")
    road_cols=("lanes","free_speed_kph","capacity_vph")
    pop_cols=("population","households","workers")
    road=policy_changes(files[0],"link_id",(*road_cols,"available"))
    demo=policy_changes(files[1],"zone_id",pop_cols)
    if road.empty and demo.empty: return {}
    zone_path=model/"zone.csv"
    zone=pd.read_csv(zone_path, dtype={"zone_id":str},keep_default_na=False).set_index("zone_id",verify_integrity=True)
    changes={"home_factors":{},"road_time_change":{}}
    for i,row in demo.iterrows():
        for col in pop_cols:
            value=row[col]
            if value!=int(value):raise ValueError("Demographic scenario requires counts")
            if zone.at[i,col]!=row["reference_"+col]:raise ValueError(f"Demographic reference differs for {i}/{col}")
            zone.at[i,col]=int(value)
        if row.population != row.reference_population:
            if row.reference_population==0:raise ValueError("New population on unsupported reference requires travel data")
            changes["home_factors"][i]=row.population/row.reference_population
            zone.at[i,"population_source"]="Census base with declared scenario override"
    if not demo.empty:zone.to_csv(zone_path,lineterminator="\n",float_format="%.15g")
    if road.empty:return changes
    link_path=model/"link.csv.gz"
    links=pd.read_csv(link_path, dtype={"link_id":str,"original_link_id":str,"segment_id":str,"ris_objectid":str},
                      keep_default_na=False).set_index("link_id",verify_integrity=True)
    if not road.index.isin(links.index).all():raise ValueError("Unknown road override")
    ix=road.index
    for col in road_cols:
        values=road[col]
        if (values<=0).any() or (col=="lanes" and not np.equal(values,np.floor(values)).all()):
            raise ValueError(f"Invalid {col}; zero capacity requires an explicit closure")
        if not np.allclose(links.loc[ix,col],road["reference_"+col],rtol=0,atol=1e-8):
            raise ValueError(f"Road scenario reference no longer matches {col}")
    if not road.reference_available.eq(1).all() or not road.available.isin([0,1]).all():
        raise ValueError("available must be 1 (open) or 0 (closed against the open reference)")
    closed=road.index[road.available.eq(0)]
    speed_changes=road.free_speed_kph.ne(road.reference_free_speed_kph)
    before=time_matrix(links,zone) if speed_changes.any() or len(closed) else None
    # Concurrent lane/attribute changes update the independently supplied service capacity per lane.
    # A direct capacity-only change leaves the lane count untouched.
    links.loc[ix,"lanes"]=road.lanes
    links["free_speed_kph"]=links.free_speed_kph.astype(float)
    links["capacity_vph"]=links.capacity_vph.astype(float)
    links.loc[ix,"free_speed_kph"]=road.free_speed_kph
    links.loc[ix,"capacity_vph"]=road.capacity_vph*road.lanes/road.reference_lanes
    capacity_changes=road.capacity_vph.ne(road.reference_capacity_vph)|road.lanes.ne(road.reference_lanes)
    links.loc[ix[speed_changes],"free_speed_source"]="scenario intervention"
    links.loc[ix[capacity_changes],"capacity_source"]="scenario service capacity and lane quantity"
    links.loc[ix[road.lanes.ne(road.reference_lanes)],"lanes_source"]="scenario lane quantity"
    links=links.drop(index=closed)
    links.to_csv(link_path,lineterminator="\n",float_format="%.15g", compression={"method":"gzip","mtime":0})
    if before is not None:
        after=time_matrix(links,zone)
        idx=list(zone.index)
        for i,z in enumerate(idx):
            for j,d in enumerate(idx):
                # If a supported auto OD becomes unavailable, assignment rejects it; the
                # scenario needs an explicit unmet-demand model, not a made-up detour cost.
                directions=[after[a,b]-before[a,b] for a,b in ((i,j),(j,i))
                            if np.isfinite(before[a,b]) and np.isfinite(after[a,b])]
                if directions:changes["road_time_change"].setdefault(z,{})[d]=float(np.mean(directions))
    return changes


def demand(daily,persons,attractions,inputs,config):
    """Pivot observed trip-end mode odds by changes in time; preserve the OD total after growth."""
    modes=config.get("mode_choice",{})
    theta=float(modes.get("theta_per_min",.06))
    if not np.isfinite(theta) or theta<0:raise ValueError("theta_per_min must be nonnegative")
    access={}
    for name,row in modes.get("alternatives",{}).items():
        a,b=float(row["access_min"]),float(row["reference_access_min"])
        if not (np.isfinite(a) and np.isfinite(b) and min(a,b)>=0):raise ValueError("Invalid access time")
        if a!=b:access[name]=a-b
    home=inputs.get("home_factors",{})
    times=inputs.get("road_time_change",{})
    if not access and not home and not times:return
    by_pair=defaultdict(list)
    for (p,m,o,d),volume in daily.items():
        by_pair[p,o,d].append((m,volume))
    for (p,o,d),alternatives in by_pair.items():
        growth=home.get(o,1.) if p.startswith("home_") else 1.
        costs=np.array([access.get(m,0.)+(times.get(o,{}).get(d,0.) if m in ("auto","for_hire") else 0.) for m,_ in alternatives])
        if np.all(costs==costs[0]) or theta==0:
            for m,q in alternatives:daily[p,m,o,d]=q*growth
            continue
        quantities=np.array([q for _,q in alternatives])
        utility=-theta*costs
        weighted=quantities*np.exp(utility-utility.max())
        for (m,_),q in zip(alternatives,weighted/weighted.sum()*quantities.sum()*growth):
            daily[p,m,o,d]=float(q)
    # Maintain unbalanced attraction margins on their original survey basis, before LODES weights.
    if home:
        for r in persons:
            z=r["production_zone"]
            if r["purpose"].startswith("home_") and z in home:
                attractions[r["purpose"],r["attraction_zone"]]+=float(r["weighted_persons"])*(home[z]-1)
