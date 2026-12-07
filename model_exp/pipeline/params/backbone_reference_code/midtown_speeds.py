"""Compare held-out NYC DOT E-ZPass median travel times with direction-matched single GMNS street links."""
import argparse
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median

from capacity_transfer import csv_rows, data, geometry_error, put_csv, put_json, street_name


ID = "nycdot_midtown_ezpass_20241009"
PRIMARY = (15,3)


def decode(encoded):
    result, point, index = [], [0,0], 0
    while index < len(encoded):
        for d in range(2):
            shift = total = 0
            while True:
                b = ord(encoded[index])-63
                index += 1
                total |= (b & 31) << shift
                if b<32:
                    break
                shift += 5
            point[d] += ~(total>>1) if total&1 else (total>>1)
        result.append((point[1]/1e5, point[0]/1e5))
    return result


def distance(a,b):
    lat = math.radians((a[1]+b[1])/2)
    return math.hypot((a[0]-b[0])*111320*math.cos(lat), (a[1]-b[1])*111200)


def onstreet(name):
    name = re.split(r"\s+[-–—]\s+",name)[0].upper()
    name = re.sub(r"(\d+)(ST|ND|RD|TH)\b",r"\1",name)
    name = street_name(name)
    name = re.sub(r"^[EW] (\d+ ST)$",r"\1",name)
    return {"AVE OF THE AMERICAS":"6 AVE"}.get(name,name)


def table(model,name):
    plain = model/(name+".csv")
    return csv_rows(plain if plain.exists() else model/(name+".csv.gz"))


def map_readers(readers, model):
    nodes = {n["node_id"]:(float(n["x_coord"]),float(n["y_coord"])) for n in table(model,"node")}
    edges = defaultdict(list)
    for link in table(model,"link"):
        if link["is_connector"]=="0":
            edges[onstreet(link["street"])].append(link)
    mappings = {}
    for sid, rows in readers.items():
        identity = {(r["link_name"],r["polyline"],r["link_length_ft"]) for r in rows}
        if len(identity)!=1:
            raise ValueError("Changing identity for reader " + sid)
        name, encoded, feet = identity.pop()
        geom, m = decode(encoded),float(feet)*0.3048
        candidates = []
        for link in edges.get(onstreet(name),[]):
            a,b = nodes[link["from_node_id"]],nodes[link["to_node_id"]]
            d1,d2 = distance(geom[0],a),distance(geom[-1],b)
            delta = abs(float(link["length_km"])*1000/m-1)
            if max(d1,d2) > min(20,0.10*m) or delta>0.10:
                continue
            haus = geometry_error(link["geometry"],[geom])
            if haus>20:
                continue
            candidates.append(dict(link=link, start_m=d1,end_m=d2,shape_m=haus,length_difference=delta))
        mappings[sid] = dict(name=name,meters=m,points=len(geom), candidates=candidates)
    return mappings


def choose_times(records):
    # Choose common, non-overlapping windows using timestamps alone. A reported
    # 900-second median at t represents (t-900s,t]; early windows cross 07:00.
    low = datetime(2024,10,9,7)
    nxt = low+timedelta(minutes=15)
    accepted = []
    for t in sorted({datetime.fromisoformat(r["median_calculation_timestamp"]) for r in records}):
        if t >= nxt:
            accepted.append(t)
            nxt=t+timedelta(minutes=15)
    return accepted


def speed_for(records, times, samples, meters):
    have = []
    counts = Counter()
    selected = set(times)
    for r in records:
        t = datetime.fromisoformat(r["median_calculation_timestamp"])
        if t not in selected:
            continue
        if int(r["aggregation_period_sec"])!=900 or int(r["n_samples"])<samples:
            continue
        s, sec = float(r["median_speed_fps"]),float(r["median_tt_sec"])
        if not (0<s*1.09728<=160 and sec>0 and abs(s-meters/0.3048/sec)<=0.011):
            continue
        if counts[t]:
            raise ValueError("Duplicated time for retained reader snapshot")
        counts[t]+=1
        have.append((t,sec,int(r["n_samples"])))
    hours = sorted({(t-timedelta(minutes=7.5)).hour for t,_,_ in have})
    valid = len(have)>=math.ceil(len(times)/2) and hours==[7,8,9]
    return dict(windows=len(have), covered_hours=",".join(map(str,hours)),tag_traversals=sum(x[2] for x in have),
                seconds=mean(x[1] for x in have) if have else None,
                speed_kph=meters*3.6/mean(x[1] for x in have) if have else None, valid=valid)


def evaluate(mappings,readers,flows,times,threshold,samples):
    out, audit = [], []
    mix = defaultdict(list)
    for sid,m in sorted(mappings.items(),key=lambda kv:int(kv[0])):
        eligible = [e for e in m["candidates"] if max(e['start_m'],e['end_m'],e['shape_m'])<=threshold]
        ob = speed_for(readers[sid],times,samples,m["meters"])
        row=dict(reader_sid=sid,street=m["name"],source_length_m=round(m["meters"],3),
                 source_geometry_vertices=m['points'],matches=len(eligible),link_id="",geometry_result="",
                 detector_windows=ob["windows"],hours_with_coverage=ob["covered_hours"],tag_traversals=ob["tag_traversals"],
                 source_to_from_node_m="",source_to_to_node_m="",centerline_max_m="",length_difference_fraction="",
                 observed_window_median_time_mean_s="",modeled_am_time_s="",observed_speed_kph="",modeled_am_speed_kph="")
        if len(eligible)==1:
            e=eligible[0]; k=e["link"]["link_id"]
            row.update(link_id=k, source_to_from_node_m=round(e["start_m"],4),source_to_to_node_m=round(e["end_m"],4),
                       centerline_max_m=round(e["shape_m"],4), length_difference_fraction=round(e["length_difference"],5))
            row["geometry_result"]="one matched link; insufficient time support"
            if ob["valid"]:
                q=flows[k]
                row.update(geometry_result="qualifies",observed_window_median_time_mean_s=round(ob["seconds"],7),
                           modeled_am_time_s=round(float(q["time_min"])*60,7),observed_speed_kph=ob["speed_kph"],
                           modeled_am_speed_kph=float(q["speed_kph"]))
                mix[k].append(row)
        else:
            row["geometry_result"]="no single-link match" if not eligible else "ambiguous single-link geometry"
        audit.append(row)
    for k,items in mix.items():
        if len(items)>1:
            for row in items: row["geometry_result"]="ambiguous duplicate reader geometry"
            continue
        out.append(items[0])
    return out,audit


def run(bundle):
    ev=bundle/"evidence"
    src=next(s for s in data(bundle/"connection_manifest.json")["layers"] if s["source"]==ID)
    raw=csv_rows(bundle/src["carried_as"])
    readers=defaultdict(list)
    for r in raw:
        readers[r["sid"]].append(r)
    times=choose_times(raw)
    flows={r["link_id"]:r for r in table(bundle/"model","link_flow") if r["period"]=="AM"}
    mappings=map_readers(readers,bundle/"model")
    analyses={}
    primary, audit=evaluate(mappings,readers,flows,times,*PRIMARY)
    if not primary:
        raise ValueError("No unequivocal one-to-one reader/link geometry with AM coverage")
    for threshold,samples in [(10,3),PRIMARY,(20,3),(15,2),(15,5)]:
        results=evaluate(mappings,readers,flows,times,threshold,samples)[0]
        analyses[f"{threshold}m_{samples}tags"]=summarize(results)
    put_csv(ev/"midtown_ezpass_reader_audit.csv",audit)
    observed=[{"entity_id":r["link_id"],"observed_value":r["observed_speed_kph"]}
              for r in sorted(primary,key=lambda row:int(row["link_id"]))]
    put_csv(ev/"midtown_ezpass_observed_link_speed.csv",observed)
    summary=dict(source_records=len(raw),source_reader_pairs=len(readers),primary_config=PRIMARY,geometry_candidates=sum(r["matches"]==1 for r in audit),
                 selection_status=dict(Counter(r["geometry_result"] for r in audit)), local_snapshot_times=[t.isoformat() for t in times],
                 configurations=analyses)
    put_json(ev/"midtown_ezpass_summary.json",summary)
    matrix=csv_rows(bundle/"evidence_matrix.csv")
    row=next(m for m in matrix if m["quantity"]=="congestion_speed")
    row.update(primary_source=ID,primary_family="probe_speed",secondary_source="",secondary_family="",evidence_role="validation",held_out="True",
               observation_method="Weekday AM vehicle tag median travel times from NYC DOT reader pairs matched one-to-one to directed GMNS street links; separate FDR multi-link diagnostic",
               note=f"{len(observed)} single directed links qualify under 15 m endpoint/shape and 10% length bounds with nonoverlapping time windows. Model exceeds the observed speed on {summarize(primary)['model_faster']} of these links. The comparison does not identify the cause. Separate FDR corridor observations remain in traffic_speed_corridors.csv.",corroboration="")
    put_csv(bundle/"evidence_matrix.csv",matrix)
    agreements=csv_rows(ev/"evidence_agreement.csv")
    agreements=[r for r in agreements if r["quantity"]!="congestion_speed"]
    agreements.append(dict(quantity="congestion_speed", metric="normalised_mae",evidence_source=ID,
                           observed_file="evidence/midtown_ezpass_observed_link_speed.csv",
                           observed_basis="NYC DOT 07:00-10:00 local Oct 9 2024. Published reader distance / mean of nonoverlapping 15-minute travel-time medians, converted to km/h. One pair per matched directed street link.",
                           value=summarize(primary)["normalised_mae"],note="Independent check; operating speed derived from reported electronic-tag traversals. Downtown/midtown street signals, single-date and probe sampling limit representativeness. All links retained, including zero-flow and large-error modeled links."))
    put_csv(ev/"evidence_agreement.csv",agreements)
    print(summary["configurations"]["15m_3tags"])


def summarize(rows):
    if not rows:return {"links":0}
    model=[r["modeled_am_speed_kph"] for r in rows]
    obs=[r["observed_speed_kph"] for r in rows]
    return dict(links=len(rows),mean_model_kph=mean(model),mean_observed_kph=mean(obs),
                median_model_kph=median(model),median_observed_kph=median(obs),
                normalised_mae=sum(abs(a-b) for a,b in zip(model,obs))/sum(obs),
                model_faster=sum(a>b for a,b in zip(model,obs)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",type=Path,required=True)
    run(parser.parse_args().bundle.resolve())
