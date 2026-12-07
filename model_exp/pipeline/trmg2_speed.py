"""Compare transferred TRMG2 speed parameters with all eligible NYC E-ZPass blocks."""
import argparse
import hashlib
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from capacity_transfer import AREAS, CLASSES, csv_rows, data, geometry_error, put_csv, put_json, street_name

ID = "trmg2_congested_speed"
MARK = " External planning-model comparison:"
MAX_CENTERLINE_M = 12

def canonical(value):
    # "49TH" in RIS/LHI and "49" in LION denote the same numbered street.
    return re.sub(r"\b(\d+)(?:TH|ST|ND|RD)\b", r"\1", street_name(value or ""))

def inventory_matches(records, attr, street, fc):
    # RIS often groups continuous, same-class local inventory subsegments.
    # Anchor first/last endpoints to published precision and require the chain
    # of two-decimal PDF mileposts to meet exactly at every interior boundary.
    start, end = attr["FROM_MEASURE"], attr["TO_MEASURE"]
    intervals = sorted((round(float(r["begin_mp"])*100), round(float(r["end_mp"])*100))
                       for r in records if r["fc"]==fc and canonical(r["street"])==canonical(street))
    reachable = set()
    for left, right in intervals:
        if right > left and (abs(left/100-start)<=0.02 or left in reachable):
            reachable.add(right)
    return any(abs(x/100-end)<=0.02 for x in reachable)

def speed(posted, v, capacity, row):
    free = (posted + float(row["ModifyPosted"])) * 1.609344
    if posted <= 0 or free <= 0 or v < 0 or capacity <= 0:
        raise ValueError("Invalid speed input")
    return free / (1 + float(row["Alpha"]) * (v/capacity) ** float(row["Beta"]))

def metrics(rows, field):
    obs = [r["ezpass_kph"] for r in rows]
    errors = [r[field]-o for r,o in zip(rows, obs)]
    return dict(n=len(rows), mean_kph=mean(r[field] for r in rows),
                mean_observed_kph=mean(obs), bias_kph=mean(errors),
                mae_kph=mean(map(abs, errors)), nmae=sum(map(abs,errors))/sum(obs),
                model_exceeds_observed=sum(e>0 for e in errors))

def run(bundle):
    ev=bundle/"evidence"
    sources={r["source"]:r for r in data(bundle/"connection_manifest.json")["layers"]}
    def source(key):
        if key == "nysdot_static_2025_inventory":
            record = sources[key]
            local = bundle / "pipeline/params/nysdot_static/inventory.json"
            proof = data(bundle / "pipeline/params/nysdot_static/receipt.json")
            if record["checksum"] != proof["checksum"] or hashlib.sha256(local.read_bytes()).hexdigest() != proof["crop_sha256"]:
                raise ValueError("State inventory digest differs")
            return local
        layer=sources[key]
        path=bundle/layer["carried_as"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != layer["checksum"]:
            raise ValueError("Changed raw data " + key)
        return path
    params={(r["HCMType"],r["AreaType"]):r for r in csv_rows(source(ID))}
    road=defaultdict(list)
    for feat in data(source("nysdot_static_2025_inventory"))["features"]:
        road[canonical(feat["attributes"]["Roadway_Name"])].append(feat)
    local_ids=defaultdict(list)
    for row in csv_rows(bundle/"pipeline/params/capacity_transfer/nyc_manhttn_2025_inventory.csv"):
        local_ids[row["dot_id"]].append(row)
    inv_sha=data(bundle/"pipeline/params/capacity_transfer/inventory_lineage.json")
    inv=bundle/"pipeline/params/capacity_transfer/nyc_manhttn_2025_inventory.csv"
    if (hashlib.sha256(inv.read_bytes()).hexdigest()!=inv_sha["extract_sha256"] or
        hashlib.sha256(source("nysdot_lhi").read_bytes()).hexdigest()!=inv_sha["raw_pdf_sha256"]):
        raise ValueError("Local tabular/geometry road inventory edition mismatch")
    def table(name):
        path=bundle/"model"/(name+".csv")
        return csv_rows(path if path.exists() else path.with_suffix(".csv.gz"))
    links={r["link_id"]:r for r in table("link")}
    flows={r["link_id"]:r for r in table("link_flow") if r["period"]=="AM"}
    represented=csv_rows(ev/"five_wednesday_observed_link_speed.csv")
    matched=[]
    ledger=[]
    for point in represented:
        lid=point["entity_id"]
        l=links[lid]
        candidates=[]
        if l["is_connector"]=="0" and l["free_speed_source"].startswith("LION_posted;"):
            for feat in road[canonical(l["street"])]:
                a=feat["attributes"]
                offset=geometry_error(l["geometry"],feat["geometry"]["paths"])
                candidates.append((offset,str(a["OBJECTID"]),a))
        candidates.sort(key=lambda tup:tup[:2])
        passed=[c for c in candidates if c[0]<=MAX_CENTERLINE_M]
        reason="no unique spatial match with observed posted limit"
        if len(passed)==1:
            dist,objectid,attr=passed[0]
            fc=str(attr["Functional_Class_Code"])
            rec=local_ids[str(attr["DOT_ID"])]
            if fc not in CLASSES:
                reason="unsupported local functional class"
            elif not inventory_matches(rec, attr, l["street"], fc):
                reason="state inventory/geometry record mismatch"
            else:
                reason="matched"
                f=flows[lid]
                v,cap=float(f["flow_vph"]),float(f["capacity_vph"])
                obs=float(point["observed_value"])
                row=dict(entity_id=lid,street=l["street"],ris_objectid=objectid,
                         nysdot_id=str(attr["DOT_ID"]),fc=fc,trmg2_analogue=CLASSES[fc],
                         max_centerline_offset_m=round(dist,4),posted_mph=float(l["posted_or_imputed_mph"]),
                         am_flow_veh_h=v,am_capacity_veh_h=cap,ezpass_kph=obs,submitted_kph=float(f["speed_kph"]))
                for area in AREAS:
                    pars=params[CLASSES[fc],area]
                    row[area.lower()+"_kph"]=speed(row["posted_mph"],v,cap,pars)
                    for key in ("ModifyPosted","Alpha","Beta"):
                        row[area.lower()+"_"+key]=float(pars[key])
                matched.append(row)
        ledger.append(dict(entity_id=lid,street=l["street"],named_candidates=len(candidates),
                          nearest_offset_m=round(candidates[0][0],4) if candidates else "",
                          next_offset_m=round(candidates[1][0],4) if len(candidates)>1 else "",
                          within_5m=sum(v[0]<=5 for v in candidates),within_12m=len(passed),
                          within_20m=sum(v[0]<=20 for v in candidates),decision=reason))
    if not matched or len({r["entity_id"] for r in matched})!=len(matched):
        raise ValueError("Empty/duplicated eligible link comparisons")
    out=ev/"conditional_speed"
    put_csv(out/"link_comparison.csv",matched)
    put_csv(out/"geometry_eligibility.csv",ledger)
    summary=dict(note="Transferred Research Triangle, North Carolina planning-model VDF; local NYC DOT signed limits and observed travel speeds, NYSDOT functional classes, common submitted local volume and capacity. Each eligible direction is counted once; no fitted parameters or independent NYC assignment are claimed.",
                 studied=len(represented),matched=len(matched),ris_objects=len(set(r["ris_objectid"] for r in matched)),
                 maximum_offset_m=max(r["max_centerline_offset_m"] for r in matched),
                 area_scenarios=list(AREAS),
                 analogue_counts=dict(Counter(r["trmg2_analogue"] for r in matched)),
                 unique_spatial_match_by_tolerance_m={str(n):sum(r["within_"+str(n)+"m"]==1 for r in ledger) for n in [5,12,20]},
                 within_scenario_span=sum(min(r["downtown_kph"],r["urban_kph"])<=r["ezpass_kph"]<=max(r["downtown_kph"],r["urban_kph"]) for r in matched),
                 metrics={c:metrics(matched,c+"_kph") for c in ("submitted","downtown","urban")})
    put_json(out/"summary.json",summary)
    matrix=csv_rows(bundle/"evidence_matrix.csv")
    sel=[r for r in matrix if r["quantity"]=="congestion_speed"]
    if len(sel)!=1 or sel[0]["primary_family"]!="probe_speed":
        raise ValueError("Unexpected original speed validation")
    row=sel[0]
    row.update(secondary_source=ID,secondary_family="planning_model")
    row["note"]=row["note"].split(MARK)[0]+MARK+f" The Triangle NC model supplies a road-class and area dependent speed adjustment and volume-delay curve; conditional external predictions were checked on {len(matched)} of {len(represented)} held-out NYC reader links. Urban/Downtown cases share NYC flow/capacity. See evidence/conditional_speed. Only NYC E-ZPass speeds enter observed agreement."
    put_csv(bundle/"evidence_matrix.csv",matrix)
    print(summary)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle",type=Path,required=True)
    run(p.parse_args().bundle.resolve())

