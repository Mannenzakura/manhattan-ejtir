"""Conditional independent transfer of the TRMG2 local-bus factor to Manhattan M21."""
import argparse,csv,hashlib,json
from pathlib import Path
from statistics import mean
from capacity_transfer import csv_rows,data,put_csv,put_json
ID="trmg2_m21_bus_supply"
LOCAL="mta_m21_operated_sections"
def main(city):
    sources={r["source"]:r for r in data(city/"connection_manifest.json")["layers"]}
    prior=city/sources[ID]["carried_as"]
    if hashlib.sha256(prior.read_bytes()).hexdigest()!=sources[ID]["checksum"]:raise ValueError("Altered original planning model file")
    table=csv_rows(prior)
    surface={"Superstreet","MajorArterial","Arterial","MajorCollector","Collector","Local"}
    factors={float(r["lb_fac"]) for r in table if r["HCMType"] in surface and r["AreaType"] in ("Urban","Downtown")}
    if len(factors)!=1 or any(not surface.issubset({r["HCMType"] for r in table if r["AreaType"]==area}) for area in ("Urban","Downtown")):raise ValueError("Surface factor no longer invariant across classes")
    fac=factors.pop()
    c=data(city/"pipeline/params/m21_prior_controls.json")
    assert c["original_mta_sha256"]==sources[LOCAL]["checksum"]
    cars={r["link_id"]:float(r["speed_kph"]) for r in csv_rows(city/"model/link_flow.csv") if r["period"]=="AM"}
    rows=[]
    for s in c["sections"]:
        lengths=s["link_km"];n=s["section_traversals"]
        car=sum((m/cars[k] for k,m in lengths.items()))/sum(lengths.values())*s["shape_km"]*60 if lengths else None
        prediction=car/fac if s["included"] else None
        fields={k:v for k,v in s.items() if k!="link_km"}
        rows.append(dict(**fields,predicted_local_bus_min=prediction,observed_vehicle_hours=n*s["observed_section_mean_min"]/60,
            scheduled_vehicle_hours_at_same_traversals=n*s["schedule_min"]/60,predicted_vehicle_hours_at_same_traversals=n*prediction/60 if prediction else None))
    target=city/"evidence/m21_transit_prior";put_csv(target/"all_sections.csv",rows)
    metrics={}
    for m in sorted({r["month"] for r in rows}):
        population=[r for r in rows if r["month"]==m];ok=[r for r in population if r["included"]]
        metrics[str(m)]=dict(eligible_sections=len(ok),published_sections=len(population),section_traversals=sum(r["section_traversals"] for r in ok),
                         section_mae_min_external=mean(abs(r["predicted_local_bus_min"]-r["observed_section_mean_min"]) for r in ok),
                         section_mae_min_manhattan_schedule=mean(abs(r["schedule_min"]-r["observed_section_mean_min"]) for r in ok),
                         **{col:sum(r[col] for r in ok) for col in ("observed_vehicle_hours","scheduled_vehicle_hours_at_same_traversals","predicted_vehicle_hours_at_same_traversals")})
    put_json(target/"result.json",dict(local_bus_speed_fraction=fac,months=metrics))
    matrix=csv_rows(city/"evidence_matrix.csv");r=next(x for x in matrix if x["quantity"]=="transit_supply")
    if r["primary_source"]!="mta_gtfs" or r["secondary_source"] not in (ID,"mta_oct_schedule"):raise ValueError(r)
    r.update(secondary_source=ID,secondary_family="planning_model",observation_method="MTA routes, schedules and service delivery; independent TRMG2 local-bus operating-speed prior transferred to M21 section vehicle-hours",note="MTA constructs New York service. The Triangle model supplies a geographically transferred local-bus factor, applied to assigned Manhattan car speeds. Conditional vehicle-hours use common local traversal counts; tested against separate MTA section operations. No independent NYC route frequencies, ridership, subway speeds or V claim. Full sample and mismatches in evidence/m21_transit_prior.")
    put_csv(city/"evidence_matrix.csv",matrix)
    print(metrics)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--bundle",type=Path,required=True);main(a.parse_args().bundle.resolve())

