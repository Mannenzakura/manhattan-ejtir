"""End-to-end portable evidence replay for SZU-Manhattan-sprint9-v2.

Usage:
    python pipeline/build_evidence.py --bundle .
"""
import argparse, csv, gzip, hashlib, json, math, subprocess, sys
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd

def sha256(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def read_csv(p: Path):
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def write_csv(p: Path, cols, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

def recompute_metric(metric, obs_arr, mod_arr):
    o = np.asarray(obs_arr, dtype=float)
    m = np.asarray(mod_arr, dtype=float)
    if metric == "normalised_mae":
        return float(np.mean(np.abs(o - m)) / np.mean(np.abs(o)))
    if metric == "agreement_rate":
        return float(np.mean(np.isclose(o, m, rtol=0, atol=0.5)))
    if metric == "spearman_rank_correlation":
        return float(pd.Series(o).corr(pd.Series(m), method="spearman"))
    if metric == "l1_distance":
        on = o / o.sum() if o.sum() > 0 else o
        mn = m / m.sum() if m.sum() > 0 else m
        return float(0.5 * np.sum(np.abs(on - mn)))
    if metric == "cpc":
        on = o / o.sum() if o.sum() > 0 else o
        mn = m / m.sum() if m.sum() > 0 else m
        return float(np.minimum(on, mn).sum())
    raise ValueError(f"Unsupported metric: {metric}")

def rebuild_ghsl(bundle: Path):
    pop_dir = bundle / "pipeline/params/population_external"
    raster_info = json.loads((pop_dir / "ghsl_retrieval.json").read_bytes())
    if sha256(pop_dir / "ghs_pop_2020_manhattan_crop.tif") != raster_info["crop_sha256"]:
        raise ValueError("GHSL crop checksum mismatch")
    with gzip.open(pop_dir / "ghsl_crop_cells.csv.gz", "rt", encoding="utf-8-sig", newline="") as f:
        pixel = {r["pixel"]: float(r["people"]) for r in csv.DictReader(f)}
    covered = defaultdict(list)
    with gzip.open(pop_dir / "ghsl_zone_pixel_fraction.csv.gz", "rt", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            covered[r["zone_id"]].append(pixel[r["pixel"]] * float(r["fraction_of_pixel_area"]))
    pop_obs = {k: round(math.fsum(v), 8) for k, v in sorted(covered.items())}
    write_csv(bundle / "evidence/observed_zone_population_ghsl.csv", ["entity_id", "observed_value"],
              [{"entity_id": k, "observed_value": v} for k, v in pop_obs.items()])

def eval_agreement_row(bundle: Path, r, tables):
    q = r["quantity"]; metric = r["metric"]
    obs_df = pd.read_csv(bundle / r["observed_file"])
    if q == "zone_population":
        mod = tables["zone"].set_index("zone_id")["population"]; obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    if q == "zone_employment":
        mod = tables["zone"].set_index("zone_id")["employment_total"]; obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    if q == "trip_production":
        mod = tables["tg"].groupby("zone_id")["productions"].sum(); obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    if q == "trip_attraction":
        mod = tables["tg"].groupby("zone_id")["attractions"].sum(); obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    if q == "od_matrix":
        odp = tables["odp"]
        gfield = (r.get("model_group_field") or "").strip()
        if gfield in ("parent_zone_id", "superzone_id"):
            zdef = tables["zdef"]
            pmap = dict(zip(zdef["zone_id"].astype(str), zdef["parent_zone_id"].astype(str)))
            odp = odp.assign(origin_zone_id=odp["origin_zone_id"].map(pmap), destination_zone_id=odp["destination_zone_id"].map(pmap))
        mod = odp.groupby(["origin_zone_id", "destination_zone_id"])["trips"].sum()
        obs = obs_df.groupby(["origin_zone_id", "destination_zone_id"])["observed_value"].sum()
        idx = obs.index.union(mod.index)
        return recompute_metric(metric, obs.reindex(idx, fill_value=0.0), mod.reindex(idx, fill_value=0.0))
    if q == "mode_share":
        mod = tables["odm"].groupby("mode")["trips"].sum(); obs = obs_df.groupby("category")["observed_value"].sum()
        cats = sorted(set(obs.index) | set(mod.index))
        return recompute_metric(metric, [obs.get(c, 0.0) for c in cats], [mod.get(c, 0.0) for c in cats])
    if q == "tod_factors":
        mod = tables["odp"].groupby("period")["trips"].sum(); obs = obs_df.groupby("category")["observed_value"].sum()
        cats = sorted(set(obs.index) | set(mod.index))
        return recompute_metric(metric, [obs.get(c, 0.0) for c in cats], [mod.get(c, 0.0) for c in cats])
    if q == "network_lanes":
        mod = tables["link"].set_index("link_id")["lanes"]; obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    if q == "network_capacity":
        mod = tables["link"].set_index("link_id")["capacity_vph"]; obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    if q == "network_free_speed":
        mod = tables["link"].set_index("link_id")["free_speed_kph"]; obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    if q == "link_volume":
        mod = tables["lflow"].set_index("link_id")["flow_vph"]; obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    if q == "congestion_speed":
        mod = tables["lflow"].set_index("link_id")["speed_kph"]; obs = obs_df.set_index("entity_id")["observed_value"]
        c = obs.index.intersection(mod.index); return recompute_metric(metric, obs.loc[c], mod.loc[c])
    raise ValueError(f"Unknown quantity: {q}")

def sync_metadata_notes(bundle: Path):
    """Synchronize `note`, `quality_limit` and the two scored `observed_basis` fields across
    evidence_matrix.csv and evidence_agreement.csv from the newly generated crosswalk
    sensitivity files (zero stale S6 text!).

    The congestion_speed `observation_method` is also rewritten here: the 2023 AM reader
    observations are 30 held-out corridors mapped onto 141 directed model links (13 model links meet the
    endpoint and length criteria), so a "single links only" method description contradicts the
    quantity's own note and the corridor sensitivity file. The counts are taken from
    corridor_sensitivity.json so the sentence regenerates with the evidence rather than
    being typed into the table.

    The link_volume and night network_free_speed `observed_basis` are regenerated for the
    same reason: the published AADT year is 2024, the one-way/two-way split is an
    assumption, and the night speed is one observation per corridor mapped onto several
    constituent links. Counts and years come from section_sensitivity.json and
    night_corridor_sensitivity.json.
    """
    lv_s = json.loads((bundle / "evidence/s6_volume/section_sensitivity.json").read_bytes())["2024_published_all_b2"]
    cs_s = json.loads((bundle / "evidence/s3_2023_dotspeed/corridor_sensitivity.json").read_bytes())
    fs_s = json.loads((bundle / "evidence/night_validation/night_corridor_sensitivity.json").read_bytes())

    lv_txt = (
        f"NYSDOT 2024 published all-vehicle AADT matched to {lv_s['macro_observed_entities']} directed B2 mainline links across "
        f"{lv_s['independent_state_sections']} Manhattan state sections ({lv_s['oneway_entities']} model links on sections marked Y receive the full value, {lv_s['twoway_entities']} links on sections not marked Y receive an assumed half share; "
        f"{100*lv_s['mass_share']:.2f}% of modeled AM flow). Entire raw RCSTA sections and model links intersecting the 50 m buffer of all 242 training primitives, "
        f"the training readers, both original southern FDR training paths, and full-length centerlines of the 6 training streets are excluded; ambiguous opposite-direction one-way sections are excluded. "
        f"Sibling links share section estimates; independent section sensitivity (midpoint rho={lv_s['one_per_section_midpoint_rank']:.3f}, "
        f"equal-section length-weighted rho={lv_s['equal_section_length_weighted_mean_rank']:.3f}) and disposition ledger are in evidence/s6_volume/."
    )
    cs_txt = (
        f"Held-out 2023 AM E-ZPass reader pairs (four 2023 Wednesdays, timestamps >=07:15 so trailing 15-min windows sit inside 07:00-10:00, non-overlapping, >=3 publisher samples per 15-min window, >=3 windows/day, >=2 days). "
        f"Matched {cs_s['constituent_directed_links']} directed B2 mainline links across {cs_s['held_out_corridors']} held-out corridors (>=50% deduplicated projected length coverage, 18 m tolerance). "
        f"Entire raw reader polylines and model links intersecting the 50 m buffer of all 242 training primitives, the training readers, both southern FDR training paths, and the full six training streets are excluded. "
        f"Constituent links share corridor harmonic speed; 1-per-corridor harmonic NMAE={cs_s['corridor_harmonic_mean_nmae']:.3f}, single-link subset (n={cs_s['single_link_subset_n']}) NMAE={cs_s['single_link_subset_nmae']:.3f}. "
        f"Audited in evidence/s3_2023_dotspeed/."
    )
    fs_nt_txt = (
        f"Overnight (02:15-05:00) 85th-percentile E-ZPass speeds strictly from qualifying nights (>=3 windows/night, >=2 nights, four Oct-Nov 2024 Wednesdays) "
        f"matched to {fs_s['constituent_directed_links']} directed B2 links across {fs_s['held_out_corridors']} held-out corridors (>=50% deduplicated projected coverage, 18 m tolerance). "
        f"Entire raw polylines and model links intersecting the 50 m buffer of all 242 training primitives, the training readers, both southern FDR training paths, and the full six training streets are excluded. "
        f"Constituent links share corridor P85 speed; 1-per-corridor NMAE={fs_s['corridor_harmonic_mean_nmae']:.3f}, single-link subset (n={fs_s['single_link_subset_n']}) NMAE={fs_s['single_link_subset_nmae']:.3f}. "
        f"Signals and night traffic affect probe speed."
    )
    lv_basis = (
        f"NYSDOT published 2024 all-vehicle AADT on {lv_s['independent_state_sections']:,} Manhattan state sections. "
        f"Sections marked Y in the source Oneway field take the full published value ({lv_s['oneway_entities']:,} directed model links); "
        f"sections not marked Y are treated as two-way for an assumed 0.5/0.5 directional split ({lv_s['twoway_entities']:,} directed model links), "
        "which is a modelling assumption rather than a measured directional count. "
        "Sibling model links share one section observation."
    )
    fs_basis = (
        "Overnight (02:15-05:00) 85th-percentile E-ZPass speeds from qualifying nights, observed once per reader corridor. "
        f"{fs_s['held_out_corridors']} held-out corridors map to {fs_s['constituent_directed_links']} directed model links; "
        "each constituent link receives its corridor's P85 speed, so those links share one observation. "
        f"The sensitivity subset contains {fs_s['single_link_subset_n']} links that individually satisfy the endpoint "
        "and length criteria: each link endpoint is within 20 m of the corresponding reader-path endpoint, and the "
        "link's geometric length is within 15% of the published path length. A qualifying link may belong to a "
        "corridor with other matched links."
    )
    cap_ql = (
        "111 matched one-lane directions on 20 NYSDOT inventory road IDs. Transferred North Carolina TRMG2 Urban LOS E planning lookup (shared NYSDOT road class with construction; "
        "TRMG2 table never used in fitting capacity). Compares planning assumptions rather than Manhattan field discharge measurements; capability capped at 0.60."
    )
    osm_ql = (
        "170 directed surface links in one Lower Manhattan statutory 20 mph slow zone (pinned Dec 17, 2024 OSM minute). Administrative regulatory-sign transfer postdating Oct 2024 model reference; "
        "spatially clustered policy rule, not a physical spot-speed survey; capability capped at 0.60."
    )

    em_p = bundle / "evidence_matrix.csv"
    with em_p.open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f); em_cols = rd.fieldnames; em_rows = list(rd)
    for r in em_rows:
        if r["quantity"] == "link_volume":
            r["note"] = lv_txt
            if "quality_limit" in r: r["quality_limit"] = lv_txt
        elif r["quantity"] == "congestion_speed":
            r["observation_method"] = (
                "NYC DOT weekday AM E-ZPass reader-pair travel times were observed on four "
                f"Wednesdays in 2023. The {cs_s['held_out_corridors']} held-out corridors map to "
                f"{cs_s['constituent_directed_links']} directed model links. Each constituent link "
                "is assigned its corridor's harmonic speed. The sensitivity subset contains "
                f"{cs_s['single_link_subset_n']} links that individually satisfy the endpoint and "
                "length criteria: each link endpoint is within 20 m of the corresponding "
                "reader-path endpoint, and the link's geometric length is within 15% of the "
                "published path length. A qualifying link may belong to a corridor with other "
                "matched links."
            )
            r["note"] = cs_txt
            if "quality_limit" in r: r["quality_limit"] = cs_txt
        elif r["quantity"] == "network_free_speed":
            comb = fs_nt_txt + " Combined alongside 170 directed Lower Manhattan OSM posted-limit checks (NMAE 0.250)."
            r["note"] = comb
            if "quality_limit" in r: r["quality_limit"] = comb
        elif r["quantity"] == "network_capacity":
            if "quality_limit" in r: r["quality_limit"] = cap_ql
    write_csv(em_p, em_cols, em_rows)

    ag_p = bundle / "evidence/evidence_agreement.csv"
    with ag_p.open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f); ag_cols = rd.fieldnames; ag_rows = list(rd)
    for r in ag_rows:
        if r["quantity"] == "link_volume" and "s6_volume" in r.get("observed_file", ""):
            r["note"] = lv_txt
            r["observed_basis"] = lv_basis
            if "quality_limit" in r: r["quality_limit"] = lv_txt
        elif r["quantity"] == "congestion_speed" and "s3_2023_dotspeed" in r.get("observed_file", ""):
            r["note"] = cs_txt
            if "quality_limit" in r: r["quality_limit"] = cs_txt
        elif r["quantity"] == "network_free_speed" and "night_validation" in r.get("observed_file", ""):
            r["note"] = fs_nt_txt
            r["observed_basis"] = fs_basis
            if "quality_limit" in r: r["quality_limit"] = fs_nt_txt
        elif r["quantity"] == "network_free_speed" and "s6_road" in r.get("observed_file", ""):
            if "quality_limit" in r: r["quality_limit"] = osm_ql
        elif r["quantity"] == "network_capacity" and "s6_road" in r.get("observed_file", ""):
            if "quality_limit" in r: r["quality_limit"] = cap_ql
    write_csv(ag_p, ag_cols, ag_rows)

def run(bundle: Path):
    bundle = bundle.resolve()
    man = json.loads((bundle / "connection_manifest.json").read_bytes())
    checked = 0
    for lyr in man["layers"]:
        ca = lyr.get("carried_as", "")
        if ca:
            if sha256(bundle / ca) != lyr["checksum"]:
                raise ValueError(f"Carried source digest mismatch: {lyr['source']}")
            checked += 1
        fr = lyr.get("fetch_record", "")
        if fr and (bundle / fr).is_file():
            rec = json.loads((bundle / fr).read_bytes())
            rhash = rec.get("checksum") or rec.get("sha256")
            if rhash and rhash != lyr["checksum"]:
                raise ValueError(f"Fetch receipt digest mismatch: {lyr['source']}")
    rebuild_ghsl(bundle)
    subprocess.run([sys.executable, "-B", str(bundle / "pipeline/apply_prior.py"), str(bundle)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, "-B", str(bundle / "pipeline/s8_v_evidence.py"), "--bundle", str(bundle)], check=True, stdout=subprocess.DEVNULL)

    # Sync BOTH note and quality_limit consistently across evidence_matrix.csv & evidence_agreement.csv
    sync_metadata_notes(bundle)

    # Recompute all 14 agreement statistics directly against model/*.csv
    tables = {
        "zone": pd.read_csv(bundle / "model/zone.csv"),
        "zdef": pd.read_csv(bundle / "model/zone_definition.csv"),
        "tg": pd.read_csv(bundle / "model/trip_generation.csv"),
        "odp": pd.read_csv(bundle / "model/od_period.csv"),
        "odm": pd.read_csv(bundle / "model/od_daily_by_purpose_mode.csv"),
        "link": pd.read_csv(bundle / "model/link.csv", low_memory=False),
        "lflow": pd.read_csv(bundle / "model/link_flow.csv"),
    }
    ag_p = bundle / "evidence/evidence_agreement.csv"
    with ag_p.open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f); ag_cols = rd.fieldnames; ag_rows = list(rd)
    for r in ag_rows:
        r["value"] = f"{eval_agreement_row(bundle, r, tables):.10g}"
    write_csv(ag_p, ag_cols, ag_rows)

    subprocess.run([sys.executable, "-B", str(bundle / "pipeline/sprint3_annotations.py"), str(bundle)], check=True)
    from release_controls import run as run_release_controls
    run_release_controls(bundle)
    print(json.dumps({"status": "OK", "carried_sources_verified": checked, "agreement_rows_recomputed": len(ag_rows)}, indent=2))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Portable end-to-end evidence replay for SZU-Manhattan-sprint9-v2.")
    ap.add_argument("--bundle", type=Path, required=True)
    run(ap.parse_args().bundle)
