"""Load the declared interzonal auto period and export the actual equilibrium paths."""
import csv
import gzip
import io
import json
import os
from collections import defaultdict
from pathlib import Path

for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np
import pandas as pd
from equilibrium import Routes, solve


def table(model, name):
    path = model / (name + ".csv.gz")
    return pd.read_csv(path if path.exists() else model / (name + ".csv"), low_memory=False)


def assign(submission):
    model = submission / "model"
    cfg = json.loads((submission / "pipeline/config.json").read_bytes())
    spec = cfg["assignment"]
    mode, period = spec["mode_assigned"], spec["period_assigned"]
    vdf = spec["vdf"]
    if vdf["family"] != "bpr":
        raise ValueError("Only a declared BPR curve is supported")
    demand = table(model,"od_period")
    selected = demand[(demand.period == period) & (demand["mode"] == mode)]
    od = selected.groupby(["origin_zone_id","destination_zone_id"]).trips.sum().sort_index()
    od = od[[i != j and q > 0 for (i,j),q in od.items()]]
    q = od.to_numpy() / spec["vehicle_occupancy"] / cfg["period_hours"][period]
    zone = table(model, "zone").set_index("zone_id").centroid_node_id
    if not zone.is_unique:
        raise ValueError("Separate zone centroids are required by the interzonal assignment")
    links = table(model,"link").sort_values("link_id").reset_index(drop=True)
    node_ids = sorted(set(links.from_node_id) | set(links.to_node_id))
    idx = {n:i for i,n in enumerate(node_ids)}
    # Duplicate each centroid into an outbound source and an inbound sink.
    # This forbids shortcuts through unrelated centroids without removing any OD access.
    sinks = {n:len(node_ids)+i for i,n in enumerate(sorted(zone.to_list()))}
    u = np.array([idx[n] for n in links.from_node_id]); v = np.array([sinks[n] if n in sinks else idx[n] for n in links.to_node_id])
    origin = [idx[zone[i]] for i,j in od.index]; dest = [sinks[zone[j]] for i,j in od.index]
    routes = Routes(len(node_ids)+len(sinks), u, v, origin, dest, q)
    free = (60*links.length_km/links.free_speed_kph).to_numpy()
    cap = links.capacity_vph.to_numpy()
    if not (len(q) and np.all(cap>0) and np.all(np.isfinite(q))):
        raise ValueError("Empty demand or invalid declared parameters")
    flow,time,history,weights,costs = solve(routes,free,cap,target=0.002,iterations=250,alpha=float(vdf["alpha"]),beta=float(vdf["beta"]))
    if history[-1]["relative_gap"] > 0.01:
        raise RuntimeError(f"Unconverged user equilibrium: {history[-1]}")
    paths = [defaultdict(float) for _ in q]
    for cost,weight in zip(costs,weights):
        if weight <= 0:
            continue
        _,prev,winner = routes.shortest(cost)
        backward = [[] for _ in q]
        for rows,edges in routes.walk(prev,winner):
            for row,e in zip(rows.tolist(),edges.tolist()):
                backward[row].append(e)
        for i,p in enumerate(backward):
            paths[i][tuple(reversed(p))] += weight
    load = np.zeros(len(links))
    labels = links.link_id.astype(str).to_list()
    skims = []
    count = 0
    with (model/"path_flow.csv.gz").open("wb") as raw, gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as compressed, io.TextIOWrapper(compressed,encoding="utf8",newline="") as f:
        w = csv.writer(f)
        w.writerow(["path_id","origin_zone_id","destination_zone_id","period","mode","flow_vph","path_probability","path_time_min","link_sequence"])
        for i,((o,d),pool) in enumerate(zip(od.index,paths)):
            if abs(sum(pool.values())-1)>1e-9:
                raise ArithmeticError("Lost probability mass")
            skim = 0.
            for path,share in pool.items():
                es = np.asarray(path)
                if not (u[es[0]]==origin[i] and v[es[-1]]==dest[i] and np.all(v[es[:-1]]==u[es[1:]])):
                    raise ArithmeticError("Disconnected path or wrong endpoint")
                mass = q[i]*share
                np.add.at(load,es,mass)
                minutes = time[es].sum()
                skim += share*minutes
                count += 1
                w.writerow([count,o,d,period,mode,mass,share,minutes,";".join(labels[e] for e in path)])
            skims.append((o,d,period,skim))
    if not np.allclose(load,flow,rtol=1e-10,atol=1e-7):
        raise ArithmeticError("Exported path loads disagree with solver")
    frame=links[["link_id","from_node_id","to_node_id","length_km","free_speed_kph","capacity_vph"]].copy()
    frame["period"]=period
    frame["flow_vph"]=load
    frame["volume_capacity"]=load/cap
    frame["time_min"]=time
    frame["speed_kph"]=60*links.length_km/time
    frame.to_csv(model/"link_flow.csv.gz",index=False,compression={"method":"gzip","mtime":0})
    pd.DataFrame(skims,columns=["origin_zone_id","destination_zone_id","period","time_min"]).to_csv(model/"od_time.csv.gz",index=False,compression={"method":"gzip","mtime":0})
    pd.DataFrame({"node_id":sorted(sinks)}).to_csv(model/"no_through_nodes.csv",index=False)
    stats=dict(period=period,occupancy=spec["vehicle_occupancy"],hours=cfg["period_hours"][period],non_intra_od=len(od),
               paths=count,demand_vph=float(q.sum()),relative_gap=history[-1]["relative_gap"],iterations=history[-1]["iteration"],
               max_path_to_link_error=float(np.max(np.abs(load-flow))))
    print(json.dumps(stats),flush=True)
    return stats


if __name__ == "__main__":
    assign(Path(__file__).resolve().parents[1])
