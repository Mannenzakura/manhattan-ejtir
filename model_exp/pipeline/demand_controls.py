"""Rebuild aggregate demand controls and annotate only their two evidence rows."""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
import s2cell


def area_stats(values, exposure):
    x, y = np.asarray(values, dtype=float), np.asarray(exposure, dtype=float)
    return dict(cells=len(x), rank_rho=float(spearmanr(x, y).statistic),
                share_total_variation=float(np.abs(x / x.sum() - y / y.sum()).sum() / 2))


def source(bundle, layers, name):
    item = layers[name]
    path = bundle / item["carried_as"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != item["checksum"]:
        raise ValueError("Source checksum mismatch: " + name)
    return path


def replace_rows(bundle, summary):
    file = bundle / "evidence_matrix.csv"
    with file.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows, fields = list(reader), reader.fieldnames
    prod = summary["production_core"]
    attr = summary["attraction_core"]
    updates = {
        "trip_production": ("census_tigerweb_2020", "census",
            "RHTS regional reported household generation rates and diary weights; construction-stage residential-exposure cross-check of all frozen core home-based production cells.",
            f"RHTS Tables 1-1/1-4: all five published rates reproduced from original regional trips and households, including zero-trip households. Original diary under rhts_diary constructs local trips. Census population is an exposure proxy for {prod['core_home_fraction_of_productions']:.1%} of core productions (home-based); 47-cell rank rho {prod['rank_rho']:.3f}, share TV {prod['share_total_variation']:.3f}. Vintages differ; comparison is spatial, with no measured all-purpose zone-trip target."),
        "trip_attraction": ("nyc_dohmh_2024_inspected_active_cohort", "poi_register",
            "Publisher's observed regional destination patterns and the underlying RHTS diary; independent geolocated restaurants corroborate the distribution of core dining PA attractions.",
            f"Four published destination percentages reconstructed from the same regional diary. Diary and workplace controls reconstruct the 360 pre-smoothing attraction marginals; separate replay checks the submitted shrinkage-adjusted margins. Dining is {attr['coverage_fraction']:.2%} of pre-smoothing core attraction ends: {attr['diary_ends']} records against {attr['permits']} establishments, rho {attr['rank_rho']:.3f}, share TV {attr['share_total_variation']:.3f}. Counts and trips use different units and dates; workplace weights stay attributed to LODES. No held-out all-purpose validation.")
    }
    if sum(r["quantity"] in updates for r in rows) != len(updates):
        raise ValueError("Missing or duplicate demand matrix row")
    for row in rows:
        if row["quantity"] in updates:
            secondary, family, method, note = updates[row["quantity"]]
            row.update(primary_source="rhts_published_charts", primary_family="travel_survey",
                       secondary_source=secondary, secondary_family=family,
                       observation_method=method, evidence_role="construction", held_out="False",
                       acquisition_chain="team_acquired", derived="False", confidence="medium",
                       note=note, corroboration="not_tested")
    with file.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(bundle):
    folder = bundle / "review/demand_controls"
    layers = {r["source"]: r for r in json.loads((bundle / "connection_manifest.json").read_bytes())["layers"]}
    source(bundle, layers, "rhts_published_charts")
    reg = pd.read_csv(folder / "household_generation_rates.csv")
    actual = reg.expanded_trips / reg.expanded_households
    assert reg.household_size.tolist() == ["1", "2", "3", "4+", "all"]
    assert reg.iloc[-1].raw_households == 18965 and reg.iloc[-1].raw_trips == 143925
    np.testing.assert_allclose(actual.round(1), reg.published_trips_per_household)
    np.testing.assert_allclose(reg.iloc[:4][["expanded_trips","expanded_households"]].sum(),
                               reg.iloc[4][["expanded_trips","expanded_households"]].to_numpy(dtype=float))

    census = json.loads(source(bundle, layers, "census_tigerweb_2020").read_bytes())
    if census.get("exceededTransferLimit") or census.get("error"):
        raise ValueError("Incomplete Census extract")
    population, seen = Counter(), set()
    for feature in census["features"]:
        a = feature["attributes"]
        if a["GEOID"] in seen or a["POP100"] < 0:
            raise ValueError("Invalid Census block")
        seen.add(a["GEOID"])
        zone_id = "s2:L13:" + s2cell.lat_lon_to_token(float(a["INTPTLAT"]), float(a["INTPTLON"]), 13)
        population[zone_id] += a["POP100"]
    zones = pd.read_csv(bundle / "model/zone.csv").set_index("zone_id", verify_integrity=True)
    totals = pd.read_csv(bundle / "model/trip_generation.csv")
    assert not totals.duplicated(["zone_id","purpose"]).any()
    home = totals[totals.purpose.isin(["home_work","home_school","home_other"])]
    core = zones.loc[zones.active_flag.eq("core"), ["parent_zone_id","population"]].copy()
    assert len(core) == 47
    core["census_block_population"] = [population[k] for k in core.index]
    np.testing.assert_array_equal(core.population, core.census_block_population)
    core["home_productions"] = home.groupby("zone_id").productions.sum().reindex(core.index,fill_value=0)
    core["all_productions"] = totals.groupby("zone_id").productions.sum().reindex(core.index,fill_value=0)
    core.to_csv(folder / "home_productions_47_cells.csv", lineterminator="\n")
    prod = area_stats(core.home_productions, core.census_block_population)
    prod["core_home_fraction_of_productions"] = float(core.home_productions.sum() / core.all_productions.sum())
    prod["home_productions"] = float(core.home_productions.sum())
    prod["population"] = int(core.census_block_population.sum())
    parents = core.groupby("parent_zone_id").sum()
    prod["frozen_parent_sensitivity"] = area_stats(parents.home_productions, parents.census_block_population)

    dining = bundle / "review/dining_attractions"
    subprocess.run([sys.executable, "-B", str(dining / "replay_aggregate.py"), "--bundle", str(bundle)], check=True)
    a = pd.read_csv(dining / "dining_spatial_47_cells.csv").set_index("zone_id").loc[core.index]
    source(bundle, layers, "nyc_dohmh_2024_inspected_active_cohort")
    permit = pd.read_csv(bundle / layers["nyc_dohmh_2024_inspected_active_cohort"]["carried_as"], dtype={"camis":str})
    assert permit.camis.is_unique
    good = permit.loc[permit.longitude.between(-75,-73) & permit.latitude.between(40,41)]
    pzones = Counter("s2:L13:"+s2cell.lat_lon_to_token(lat,lon,13) for lat,lon in zip(good.latitude,good.longitude))
    np.testing.assert_array_equal([pzones[k] for k in a.index], a.permit_count)
    attr = area_stats(a.pa_weighted, a.permit_count)
    attr.update(coverage_fraction=float(a.pa_weighted.sum() / a.model_all_attractions.sum()),
                diary_ends=int(a.pa_records.sum()), permits=int(a.permit_count.sum()))
    result = dict(regional_trip_rates=dict(zip(reg.household_size,actual)), production_core=prod,
                  attraction_core=attr,regional_origin_destination_controls=4, attraction_model_marginals=360)
    (folder / "results.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    replace_rows(bundle, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    run(parser.parse_args().bundle.resolve())
