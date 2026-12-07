"""Generate Manhattan daily person P-A, mode choice and time-of-day O-D from frozen survey controls."""
import argparse
import csv
import gzip
import io
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

PERIOD_HOURS = {"AM": 3, "MD": 6, "PM": 3, "NT": 12}


def write_rows(path, fields, rows):
    if path.suffix == ".gz":
        with path.open("wb") as raw, gzip.GzipFile(filename="",mode="wb",fileobj=raw,mtime=0) as compressed:
            with io.TextIOWrapper(compressed,encoding="utf-8",newline="") as out:
                writer = csv.writer(out, lineterminator="\n")
                writer.writerow(fields)
                writer.writerows(rows)
    else:
        with path.open("w",encoding="utf-8",newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(fields)
            writer.writerows(rows)


def read_controls(params, filename):
    with gzip.open(params/filename, "rt", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def run(submission, config_out, diagnostics):
    model = submission/"model"
    model.mkdir(exist_ok=True, parents=True)
    params = submission/"pipeline/params"
    persons = read_controls(params, "demand_diary_cells.csv.gz")
    jobs = {(r["home_market"],r["work_zone"]): int(r["primary_jobs_2024"])
            for r in read_controls(params, "demand_lodes_workplace.csv.gz")}

    observed = Counter()
    before_attraction = Counter()
    before_production = Counter()
    for r in persons:
        w = float(r["weighted_persons"])
        before_attraction[r["purpose"],r["attraction_zone"]] += w
        before_production[r["purpose"],r["production_zone"]] += w
        if r["home_market"] != "-":
            observed[r["home_market"],r["attraction_zone"]] += w

    # Within each observed home market, replace its conditional workplace distribution on
    # shared support. Keep unmatched survey support and each market's total person trips.
    common = sorted(key for key in observed if jobs.get(key,0) > 0)
    survey_totals, job_totals = Counter(), Counter()
    for group, work in common:
        survey_totals[group] += observed[group,work]
        job_totals[group] += jobs[group,work]
    factors = {(g,w): survey_totals[g] * jobs[g,w] / job_totals[g] / observed[g,w] for g,w in common}

    # Household diaries give empirical home/work/school end-pairs, primary modes and departure
    # periods. For non-home trips the observed departure end defines production (forward only).
    daily_mode, sample_period, forward_period = Counter(), Counter(), Counter()
    auto_period, drivers_by_period = Counter(), Counter()
    totals, raw_by_period = Counter(), Counter()
    for r in persons:
        purpose, mode, period = r["purpose"], r["mode"], r["period"]
        a, b, group = r["production_zone"], r["attraction_zone"], r["home_market"]
        factor = factors.get((group,b),1)
        weighted = float(r["weighted_persons"]) * factor
        daily_mode[purpose,mode,a,b] += weighted
        sample_period[purpose,period] += weighted
        forward_period[purpose,period] += weighted*int(r["forward"])
        raw_by_period[period] += float(r["weighted_persons"])
        totals[purpose] += weighted
        if mode == "auto":
            auto_period[period] += weighted
            drivers_by_period[period] += factor*float(r["weighted_drivers"])

    coeffs = {p:{h:sample_period[p,h]/totals[p] for h in PERIOD_HOURS} for p in sorted(totals)}
    direction = {p:{h:(forward_period[p,h]/sample_period[p,h] if sample_period[p,h] else 0.5)
                    for h in PERIOD_HOURS} for p in sorted(totals)}
    daily, productions, attractions, tod = Counter(), Counter(), Counter(), Counter()
    from ml_demand import apply as apply_spatial_shrinkage
    apply_spatial_shrinkage(daily_mode,params)
    policy_file = diagnostics/"policy_response.json"
    cfg = submission/"pipeline/config.json"
    policy=json.loads(policy_file.read_bytes()) if policy_file.exists() else {}
    home_factors=policy.get("home_factors",{})
    added_home_trips=sum(q*(home_factors.get(o,1.)-1.) for (p,m,o,d),q in daily_mode.items() if p.startswith("home_"))
    if home_factors:
        for (p,m,o,d),q in daily_mode.items():
            if p.startswith("home_") and o in home_factors:
                totals[p]+=q*(home_factors[o]-1.)
    observed_total=sum(before_attraction.values())
    from policy_response import demand as respond_to_policy
    respond_to_policy(daily_mode,persons,before_attraction,policy,json.loads(cfg.read_bytes()) if cfg.is_file() else {})
    for (purpose,mode,origin,dest), trips in daily_mode.items():
        daily[purpose,origin,dest] += trips
        productions[purpose,origin] += trips
        attractions[purpose,dest] += trips
        for h in PERIOD_HOURS:
            portion = trips * coeffs[purpose][h]
            fw = direction[purpose][h]
            if fw>0:
                tod[h,purpose,mode,origin,dest] += portion*fw
            if fw<1:
                tod[h,purpose,mode,dest,origin] += portion*(1-fw)

    def conserved(x,y):
        return math.isclose(x,y,abs_tol=1e-4,rel_tol=1e-10)
    if not conserved(sum(daily.values()),observed_total+added_home_trips):
        raise ValueError("Workplace adjustment changed total person trips")
    if not conserved(sum(tod.values()),sum(daily.values())):
        raise ValueError("Directional time conversion does not conserve daily trips")
    for p in totals:
        assert conserved(sum(v for (purp,_) ,v in attractions.items() if purp==p),totals[p])
        assert conserved(sum(v for (purp,_) ,v in productions.items() if purp==p),totals[p])
        assert conserved(sum(coeffs[p].values()),1.0)

    def tab(path, fields, counter):
        write_rows(model/path, fields, ((*k, format(v,".15g")) for k,v in sorted(counter.items()) if v>0))
    tab("od_daily_by_purpose.csv.gz", ("purpose","origin_zone_id","destination_zone_id","trips"),daily)
    tab("od_daily_by_purpose_mode.csv.gz", ("purpose","mode","origin_zone_id","destination_zone_id","trips"),daily_mode)
    tab("od_period.csv.gz", ("period","purpose","mode","origin_zone_id","destination_zone_id","trips"),tod)
    zone_file = model/"zone_definition.csv"
    if not zone_file.exists():
        zone_file = params/"demand_zone_ids.csv"
    with zone_file.open(encoding="utf-8-sig") as f:
        zones = sorted(row["zone_id"] for row in csv.DictReader(f))
    if len(zones) != len(set(zones)) or not set(a for _,a in attractions|productions).issubset(zones):
        raise ValueError("Demand uses unknown or duplicate zone ids")
    write_rows(model/"trip_generation.csv",("zone_id","purpose","productions","attractions","attractions_unbalanced"),
               ((z,p,format(productions[p,z],".15g"),format(attractions[p,z],".15g"),format(before_attraction[p,z],".15g"))
                for z in zones for p in sorted(totals)))

    occupancy = auto_period["AM"]/drivers_by_period["AM"]
    config = {"periods":list(PERIOD_HOURS), "period_hours":PERIOD_HOURS, "period_clock":{"AM":"07:00-10:00","MD":"10:00-16:00","PM":"16:00-19:00","NT":"19:00-07:00"},
              "pa_to_od":{"alpha":coeffs,"pa_fac":direction},
              "assignment":{"period_assigned":"AM","mode_assigned":"auto","vehicle_occupancy":occupancy}}
    config_out.parent.mkdir(parents=True,exist_ok=True)
    config_out.write_text(json.dumps(config,indent=2)+"\n",encoding="utf-8")
    am_pairs = Counter()
    am_same = 0.0
    for (h,_,mode,a,b),v in tod.items():
        if h=="AM" and mode=="auto":
            if a==b:
                am_same += v
            else:
                am_pairs[a,b] += v
    diagnostics.mkdir(parents=True,exist_ok=True)
    write_rows(diagnostics/"auto_assignment_am.csv",("origin_zone_id","destination_zone_id","period","vehicle_flow_vph"),
               ((a,b,"AM",format(v/(occupancy*3),".15g")) for (a,b),v in sorted(am_pairs.items())))
    summary = {"survey_vintage":"2010/2011 RHTS weekday households; 2024 LODES conditional workplace mix",
               "person_trips_day":sum(daily.values()), "person_trips_by_purpose":dict(totals),
               "retained_survey_purpose_mode_pairs":len(daily_mode), "period_rows":len(tod),
               "AM_observed_weighted_auto_persons":auto_period["AM"],"AM_observed_weighted_drivers":drivers_by_period["AM"],
               "AM_declared_occupancy":occupancy,"AM_modeled_intrazonal_auto_persons_retained":am_same,
               "AM_assigned_interzonal_pairs":len(am_pairs),"AM_interzonal_auto_vehicles_per_hour":sum(am_pairs.values())/(3*occupancy),
               "employment_shared_market_cells":len(common),"calibrated_home_work_person_trips":sum(survey_totals.values()),
               "employment_conditional_job_support":sum(job_totals.values()),"workplace_mass_all_eligible_markets":sum(jobs.values()),
               "largest_factor":max(factors.values()),"smallest_factor":min(factors.values()),
               "survey_expanded_persons_raw_by_period":dict(raw_by_period),
               "generation_rows":len(zones)*len(totals), "day_rows":len(daily),"mode_rows":len(daily_mode)}
    (diagnostics/"demand_audit.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    default_submission = here.parent if here.name=="pipeline" else here/"manhattan"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submission",type=Path,default=default_submission)
    parser.add_argument("--config-out",type=Path)
    parser.add_argument("--diagnostics",type=Path)
    args=parser.parse_args()
    run(args.submission,args.config_out or args.submission.parent/"demand_config.json",args.diagnostics or args.submission.parent/"diagnostics")
