"""Deterministic, standalone replay of strictly spatially-isolated held-out V evidence crosswalks
(link_volume AADT_2024, congestion_speed 2023 AM E-ZPass, network_free_speed 2024 Night P85 E-ZPass)
from carried raw archives under evidence/sources/.

Strict spatial isolation rule (EPSG:32618, 50.0 m unified exclusion buffer):
  1. All 242 original training primitives (restored directly from physical_links.csv.gz, incl. 11 non-B2 links).
  2. All distinct shapes of training E-ZPass readers and both raw south FDR training paths.
  3. All full-length centerlines of the 6 training streets (23rd, 34th, 42nd, Lexington, 3rd, 6th / Ave of Americas).
Excludes ENTIRE raw NYSDOT AADT sections (union per RCSTA), ENTIRE raw E-ZPass reader polylines,
and any candidate model link intersecting the 50 m exclusion buffer.
"""
import argparse, csv, gzip, json, math, re, statistics, zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
import pandas as pd
import pyogrio.raw as praw
import pyproj
import shapely
from shapely import STRtree
from shapely.geometry import LineString
from shapely.ops import transform
from scipy.stats import spearmanr

BLOCKED_STREETS_AADT = {
    "23 ST", "E 23 ST", "W 23 ST", "34 ST", "E 34 ST", "W 34 ST",
    "42 ST", "E 42 ST", "W 42 ST", "LEXINGTON AVE", "3 AVE", "6 AVE"
}
BLOCKED_STREETS_SPEED = {"23 ST", "34 ST", "42 ST", "LEXINGTON AVE", "3 AVE", "6 AVE"}

def norm_aadt(s):
    s = (s or "").upper().split("|")[0].strip()
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    reps = [
        (r"\bFRANKLIN D ROOSEVELT\b", "FDR"),
        (r"\bFDR DRIVE VIADUCT\b", "FDR DR"),
        (r"\bDRIVE\b|\bDR\b", "DR"),
        (r"\bAVENUE OF THE AMERICAS\b", "6 AVE"),
        (r"\bAVE OF THE AMERICAS\b", "6 AVE"),
        (r"\bAVENUE\b|\bAVE\b", "AVE"),
        (r"\bSTREET\b|\bST\b", "ST"),
        (r"\bPARKWAY\b|\bPKWY\b|\bPK\b", "PKWY"),
        (r"\bBOULEVARD\b|\bBLVD\b", "BLVD"),
        (r"\bBRIDGE\b|\bBRG\b|\bBRDGE\b|\bBR\b", "BR"),
        (r"\bTUNNEL\b|\bTUN\b", "TUN"),
        (r"\bHIGHWAY\b|\bHWY\b", "HWY"),
        (r"\bEAST\b", "E"), (r"\bWEST\b", "W"), (r"\bNORTH\b", "N"), (r"\bSOUTH\b", "S"),
        (r"\b([0-9]+)(ST|ND|RD|TH)\b", r"\1"),
        (r"\bROBERT F KENNE[DY]*\b|\bRFK TRIBOROUG[H]*\b|\bTRIBOROUG[H]*\b", "RFK"),
        (r"\bQBORO\b|\bED KOCH QUEENSBORO\b", "QUEENSBORO"),
        (r"\bWILLIAMSBRG\b", "WILLIAMSBURG"),
        (r"\bALEXANDER HAMIL[TON]*\b", "ALEXANDER HAMILTON"),
        (r"\bMACOMBS DM\b", "MACOMBS DAM"),
        (r"\bADAM CLAYTON POWELL JR\b", "7 AVE"),
        (r"\bFREDERICK DOUGLASS\b", "8 AVE"),
        (r"\bMALCOLM X\b", "LENOX"),
        (r"\bJOE DIMAGGIO HWY\b", "NY9A"),
    ]
    for pat, rep in reps:
        s = re.sub(pat, rep, s)
    return " ".join(s.split())

def norm_speed(s):
    s = re.split(r"\s+[-–—]\s+", str(s or ""))[0].upper()
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    reps = [
        (r"\bAVENUE OF THE AMERICAS\b", "6 AVE"),
        (r"\bAVE OF THE AMERICAS\b", "6 AVE"),
        (r"\bAVENUE\b|\bAVE\b", "AVE"),
        (r"\bSTREET\b|\bST\b", "ST"),
        (r"\b([0-9]+)(ST|ND|RD|TH)\b", r"\1"),
        (r"\bEAST\b|\bWEST\b|\bE\b|\bW\b", ""),
    ]
    for pat, rep in reps:
        s = re.sub(pat, rep, s)
    return " ".join(s.split())

def decode_poly(encoded):
    result, point, index = [], [0, 0], 0
    while index < len(encoded):
        for d in range(2):
            shift = total = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                total |= (b & 31) << shift
                if b < 32:
                    break
                shift += 5
            point[d] += ~(total >> 1) if total & 1 else (total >> 1)
        result.append((point[1] / 1e5, point[0] / 1e5))
    return result

def heading_vec(geom):
    c0, c1 = geom.coords[0], geom.coords[-1]
    dx, dy = c1[0] - c0[0], c1[1] - c0[1]
    L = math.hypot(dx, dy)
    return (dx / L, dy / L) if L > 1e-6 else (0.0, 0.0)

def local_tangent(line_geom, pt):
    pos = line_geom.project(pt)
    p0 = line_geom.interpolate(max(0.0, pos - 15.0))
    p1 = line_geom.interpolate(min(line_geom.length, pos + 15.0))
    dx, dy = p1.x - p0.x, p1.y - p0.y
    L = math.hypot(dx, dy)
    return (dx / L, dy / L) if L > 1e-6 else (0.0, 0.0)

def merged_projected_coverage(corr_geom, link_geoms):
    """Exact deduplicated projected length fraction along raw corridor polyline."""
    if corr_geom.length <= 1e-6:
        return 0.0
    intervals = []
    for g in link_geoms:
        p0 = corr_geom.project(shapely.Point(g.coords[0]))
        p1 = corr_geom.project(shapely.Point(g.coords[-1]))
        a, b = min(p0, p1), max(p0, p1)
        if b > a:
            intervals.append((a, b))
    if not intervals:
        return 0.0
    intervals.sort()
    merged = [list(intervals[0])]
    for a, b in intervals[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    cov = sum(b - a for a, b in merged)
    return cov / corr_geom.length

def build_strict_exclusion_union(bundle: Path, to_m):
    """Build complete 50 m exclusion buffer in EPSG:32618 from:
      1) all 242 original training primitive IDs (restored from physical_links.csv.gz),
      2) all full-length centerlines of the 6 training streets in physical_links.csv.gz,
      3) all 20 training E-ZPass reader polylines.
    """
    excl_lids = set()
    with (bundle / "pipeline/params/s8_training_exclusion_links.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            excl_lids.add(int(r["link_id"]))
    with (bundle / "review/street_delay/results/train_eligible.csv").open(encoding="utf-8-sig") as f:
        eligible_rows = list(csv.DictReader(f))
    tr_sids = {r["sid"] for r in eligible_rows}
    if not {int(r["link"]) for r in eligible_rows}.issubset(excl_lids):
        raise ValueError("Eligible training link absent from frozen four-source inventory")
    with (bundle / "pipeline/params/s3_speed_training_geometry.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            tr_sids.add(r["sid"])
            for k in r["links"].split("|"):
                if k.strip():
                    excl_lids.add(int(k))

    # Restore ALL 242 original primitive geometries + ALL full-length 6-training-street centerlines
    pl_path = bundle / "pipeline/params/network_inputs/physical_links.csv.gz"
    with gzip.open(pl_path, "rt", encoding="utf-8-sig", newline="") as f:
        plinks = sorted(csv.DictReader(f), key=lambda r: r["link_id"])
    excl_geoms = []
    n_orig_prim = 0
    n_six_st = 0
    for idx1, r in enumerate(plinks, 1):
        nst_spd = norm_speed(r.get("street", ""))
        nst_aadt = norm_aadt(r.get("street", ""))
        in_prim = idx1 in excl_lids
        in_six = (nst_spd in BLOCKED_STREETS_SPEED) or (nst_aadt in BLOCKED_STREETS_AADT)
        if in_prim or in_six:
            if in_prim: n_orig_prim += 1
            if in_six: n_six_st += 1
            g = transform(to_m, shapely.from_wkt(r["geometry"]))
            excl_geoms.append(g)

    if n_orig_prim != len(excl_lids) or n_orig_prim != 242 or n_six_st != 644:
        raise ValueError(f"Incomplete primitive or training-street geometry: {n_orig_prim}, {n_six_st}")
    train_geometries = set()
    for rel in (
        "review/street_delay/raw/train/2024-10-02.csv",
        "review/street_delay/raw/train/2024-10-16.csv",
        "evidence/sources/377738836039c661_nycdot_ezpass_five_wednesdays.csv",
        "evidence/sources/2ceca68c0b92ae9b_nycdot_2023_four_am.csv",
        "evidence/sources/3cedbfba567d45a0_midtown_night4.csv",
    ):
        with (bundle / rel).open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["sid"] in tr_sids and r["polyline"]:
                    train_geometries.add((r["sid"], r["polyline"]))
    if len(tr_sids) != 20 or {sid for sid, line in train_geometries} != tr_sids:
        raise ValueError("Incomplete E-ZPass training-reader geometry")
    for sid, enc in sorted(train_geometries):
        excl_geoms.append(transform(to_m, LineString(decode_poly(enc))))
    fdr_sids = {"4616328", "4616333"}
    fdr = set()
    with (bundle / "evidence/sources/s6_nycdot_nbe_11_routes_8_quarterly_am.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["link_id"] in fdr_sids and r["link_points"]:
                fdr.add((r["link_id"], r["link_points"]))
    if {sid for sid, _ in fdr} != fdr_sids:
        raise ValueError("Incomplete south FDR training path")
    for sid, text in sorted(fdr):
        coords = [tuple(map(float, token.split(","))) for token in text.split()]
        excl_geoms.append(transform(to_m, LineString([(lon, lat) for lat, lon in coords])))
    tree = STRtree(excl_geoms)
    def in_training_buffer(geom):
        return len(tree.query(geom, predicate="dwithin", distance=50.0)) != 0
    return excl_lids, tr_sids, in_training_buffer, {
        "original_training_primitives_buffered": n_orig_prim,
        "six_training_streets_full_primitives_buffered": n_six_st,
        "training_reader_polylines_buffered": len(train_geometries),
        "south_fdr_raw_paths_buffered": len(fdr),
        "buffer_m": 50.0,
        "crs": "EPSG:32618",
    }

def run(bundle: Path):
    bundle = bundle.resolve()
    to_m = pyproj.Transformer.from_crs(4326, 32618, always_xy=True).transform
    with (bundle / "model/link.csv").open(encoding="utf-8-sig") as f:
        road_links = [r for r in csv.DictReader(f) if str(r.get("is_connector", "0")) != "1"]
    with (bundle / "model/link_flow.csv").open(encoding="utf-8-sig") as f:
        lflow = {int(r["link_id"]): r for r in csv.DictReader(f)}

    node_pairs = {(int(r["from_node_id"]), int(r["to_node_id"])) for r in road_links}
    link_geoms_m = {int(r["link_id"]): transform(to_m, shapely.from_wkt(r["geometry"])) for r in road_links}
    link_meta = {}
    for r in road_links:
        lid = int(r["link_id"])
        g = link_geoms_m[lid]
        link_meta[lid] = {
            "street": str(r.get("street", "") or ""),
            "norm_aadt": norm_aadt(r.get("street", "")),
            "norm_spd": norm_speed(r.get("street", "")),
            "ft": str(r.get("facility_type", "") or ""),
            "len_m": g.length,
            "is_twoway": (int(r["to_node_id"]), int(r["from_node_id"])) in node_pairs,
            "free_kph": float(r["free_speed_kph"]),
            "am_kph": float(lflow[lid]["speed_kph"]),
            "am_flow": float(lflow[lid]["flow_vph"]),
        }
    tot_flow = sum(float(v["flow_vph"]) for v in lflow.values())
    excl_lids, tr_sids, in_training_buffer, excl_meta = build_strict_exclusion_union(bundle, to_m)

    summary = {"spatial_exclusion_rule": excl_meta}

    # ------------------------------------------------------------------
    # 1. link_volume: NYSDOT AADT_2024 (strict whole-RCSTA + full-6-street 50m exclusion
    #    + principled opposite-direction one-way conflict filter!)
    # ------------------------------------------------------------------
    gdb_zip = bundle / "evidence/sources/60e06be25df42d68_nysdot_2024_25_aadt.gdb.zip"
    with zipfile.ZipFile(gdb_zip) as zf:
        gdb_prefix = sorted({n.split("/")[0] for n in zf.namelist() if ".gdb" in n})[0]
    vsi = f"/vsizip/{gdb_zip.as_posix()}/{gdb_prefix}"
    md, _, wkbs, vals = praw.read(vsi, layer="AADT_2024", columns=["RdName", "FIPS", "Oneway", "AADT", "AE_FLAG", "RCSTA"])
    d = dict(zip(md["fields"], vals))
    to_m_gdb = pyproj.Transformer.from_crs(md["crs"], 32618, always_xy=True).transform

    # Group raw GIS features by RCSTA first so the ENTIRE raw RCSTA union is checked against excl_union!
    rcsta_groups = defaultdict(list)
    raw_support = defaultdict(list)
    for i in range(len(wkbs)):
        if str(d["FIPS"][i]).strip() not in ("061", "61", "36061"):
            continue
        aadt = d["AADT"][i]
        g = shapely.from_wkb(wkbs[i])
        if g is None or g.is_empty:
            continue
        gm = transform(to_m_gdb, g)
        raw_support[str(d["RCSTA"][i] or "").strip()].append(gm)
        if aadt is None or not math.isfinite(float(aadt)) or float(aadt) <= 0:
            continue
        parts = list(gm.geoms) if gm.geom_type == "MultiLineString" else [gm]
        parts = [p for p in parts if p.length >= 10.0]
        if not parts:
            continue
        rc = str(d["RCSTA"][i] or "").strip()
        rcsta_groups[rc].append({
            "rcsta": rc,
            "rdname": str(d["RdName"][i] or "").strip(),
            "norm": norm_aadt(str(d["RdName"][i] or "")),
            "oneway": str(d["Oneway"][i] or "").strip().upper() == "Y",
            "ae": str(d["AE_FLAG"][i] or "").strip().upper(),
            "aadt": float(aadt),
            "geom": gm,
            "parts": parts,
        })

    secs = []
    sec_disp = []
    for rc, items in sorted(rcsta_groups.items()):
        rdnames = sorted({x["rdname"] for x in items})
        norms = {x["norm"] for x in items}
        attributes = {(x["oneway"], x["aadt"], x["ae"]) for x in items}
        reason = None
        if any(n in BLOCKED_STREETS_AADT for n in norms):
            reason = "excluded_training_street_name"
        elif any(in_training_buffer(geom) for geom in raw_support[rc]):
            reason = "excluded_whole_rcsta_intersects_50m_training_buffer"
        elif len(attributes) != 1:
            reason = "excluded_conflicting_section_attributes"
        if reason:
            sec_disp.append({"rcsta": rc, "road": "; ".join(rdnames), "status": reason})
        for x in items:
            x["eligible"] = reason is None
            x["buf"] = x["geom"].buffer(15.0)
            secs.append(x)

    tree_a = STRtree([s["buf"] for s in secs])
    by_rc_matches = defaultdict(list)
    for lid, info in sorted(link_meta.items()):
        if lid in excl_lids or info["ft"] in ("ramp", "alley", "u_turn"):
            continue
        if not info["norm_aadt"] or info["norm_aadt"] in BLOCKED_STREETS_AADT:
            continue
        gm = link_geoms_m[lid]
        if gm.length < 5.0 or in_training_buffer(gm):
            continue
        mid = gm.interpolate(0.5, normalized=True)
        lv = heading_vec(gm)
        cands = []
        for idx in tree_a.query(gm):
            s = secs[idx]
            if s["norm"] != info["norm_aadt"]:
                continue
            if gm.intersection(s["buf"]).length / gm.length < 0.90:
                continue
            best_p = min(s["parts"], key=lambda p: mid.distance(p))
            sv = local_tangent(best_p, mid)
            if abs(lv[0] * sv[0] + lv[1] * sv[1]) < 0.93:
                continue
            if s["oneway"] and info["is_twoway"]:
                continue
            cands.append((mid.distance(best_p), s, best_p, lv))
        # Unique RCSTA match (allow same RCSTA multi-feature, reject multi-RCSTA ambiguity)
        rc_set = {c[1]["rcsta"] for c in cands}
        if len(rc_set) == 1:
            _, s, best_p, lv = min(cands, key=lambda c: c[0])
            if s["eligible"]:
                by_rc_matches[s["rcsta"]].append((lid, s, best_p, lv, mid))

    # Conservative opposing-heading filter after the whole-section training exclusion.
    aadt_rows = []
    for rc, items in sorted(by_rc_matches.items()):
        s0 = items[0][1]
        if s0["oneway"] and len(items) >= 2:
            vecs = [it[3] for it in items]
            has_opp = any(
                vecs[i][0] * vecs[j][0] + vecs[i][1] * vecs[j][1] < -0.5
                for i in range(len(vecs)) for j in range(i + 1, len(vecs))
            )
            if has_opp:
                sec_disp.append({"rcsta": rc, "road": s0["rdname"], "status": "excluded_oneway_opposite_direction_parallel_conflict"})
                continue
        sec_disp.append({"rcsta": rc, "road": s0["rdname"], "status": f"accepted ({len(items)} links)"})
        for lid, s, best_p, _, mid in items:
            info = link_meta[lid]
            obs_v = s["aadt"] if s["oneway"] else 0.5 * s["aadt"]
            aadt_rows.append({
                "entity_id": lid,
                "rcsta": s["rcsta"],
                "road": s["rdname"],
                "oneway": "Y" if s["oneway"] else "N",
                "ae_flag": s["ae"],
                "published_2024_aadt": s["aadt"],
                "observed_value": round(obs_v, 4),
                "direction_allocation": "1.0_oneway" if s["oneway"] else "0.5_symmetric_twoway",
                "modeled_am_flow_vph": round(info["am_flow"], 6),
                "length_m": round(info["len_m"], 3),
                "offset_from_section_midpoint_m": round(mid.distance(best_p.interpolate(0.5, normalized=True)), 3),
            })

    df_a = pd.DataFrame(aadt_rows).sort_values("entity_id")
    out_v = bundle / "evidence/s6_volume"
    out_v.mkdir(parents=True, exist_ok=True)
    df_a[["entity_id", "observed_value"]].to_csv(out_v / "observed.csv", index=False, lineterminator="\n")
    df_a.to_csv(out_v / "macro_section_crosswalk.csv", index=False, lineterminator="\n")
    pd.DataFrame(sec_disp).sort_values(["status", "rcsta"]).to_csv(out_v / "section_disposition.csv", index=False, lineterminator="\n")

    def aadt_stats(sub):
        mass = float(sub["modeled_am_flow_vph"].sum() / tot_flow)
        rho = float(spearmanr(sub["observed_value"], sub["modeled_am_flow_vph"]).statistic)
        mid1 = sub.sort_values(["offset_from_section_midpoint_m", "entity_id"]).drop_duplicates(["rcsta"])
        rho_mid = float(spearmanr(mid1["observed_value"], mid1["modeled_am_flow_vph"]).statistic)
        sec_g = sub.groupby("rcsta").apply(lambda g: pd.Series({
            "obs": g["observed_value"].iloc[0],
            "mod": float((g["modeled_am_flow_vph"] * g["length_m"]).sum() / g["length_m"].sum())
        }), include_groups=False)
        rho_sec = float(spearmanr(sec_g["obs"], sec_g["mod"]).statistic)
        return {
            "macro_observed_entities": int(len(sub)),
            "independent_state_sections": int(sub["rcsta"].nunique()),
            "oneway_entities": int((sub["oneway"] == "Y").sum()),
            "twoway_entities": int((sub["oneway"] == "N").sum()),
            "rank_external_attribute_vs_AM": round(rho, 8),
            "one_per_section_midpoint_rank": round(rho_mid, 8),
            "equal_section_length_weighted_mean_rank": round(rho_sec, 8),
            "mass_share": round(mass, 8),
            "modeled_zero": int((sub["modeled_am_flow_vph"] == 0).sum()),
        }
    v_sens = {
        "2024_published_all_b2": aadt_stats(df_a),
        "2024_actual_only_ae_A": aadt_stats(df_a[df_a["ae_flag"] == "A"]),
        "2024_oneway_only": aadt_stats(df_a[df_a["oneway"] == "Y"]),
    }
    (out_v / "section_sensitivity.json").write_text(json.dumps(v_sens, indent=2) + "\n", encoding="utf-8")
    summary["link_volume"] = v_sens["2024_published_all_b2"]

    # ------------------------------------------------------------------
    # 2 & 3. E-ZPass held-out corridors: strict whole-polyline 50m exclusion,
    #        AM >=07:15:00 strictly, qualifying-day-only windows & Night P85,
    #        deduplicated projected >=50% corridor length coverage!
    # ------------------------------------------------------------------
    def build_ezpass(csv_path, mode):
        by_sid = defaultdict(list)
        with csv_path.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("borough", "Manhattan") != "Manhattan":
                    continue
                by_sid[r["sid"]].append(r)

        valid_sids = []
        geometry_only = []
        disp = []
        for sid, rows in sorted(by_sid.items(), key=lambda kv: int(kv[0])):
            ident = {(r["link_name"], r["polyline"], r["link_length_ft"]) for r in rows}
            if len(ident) != 1:
                disp.append({"sid": sid, "name": rows[0].get("link_name", ""), "status": "excluded_unstable_geometry"})
                continue
            name, enc, feet = ident.pop()
            if sid in tr_sids:
                disp.append({"sid": sid, "name": name, "status": "excluded_training_sid"})
                continue
            nst = norm_speed(name)
            if nst in BLOCKED_STREETS_SPEED:
                disp.append({"sid": sid, "name": name, "status": "excluded_training_street_name"})
                continue
            pts = decode_poly(enc)
            if len(pts) < 2:
                disp.append({"sid": sid, "name": name, "status": "excluded_invalid_polyline"})
                continue
            gm = transform(to_m, LineString(pts))
            if in_training_buffer(gm):
                geometry_only.append({"sid": sid, "norm": nst, "geom": gm, "buf": gm.buffer(18.0)})
                disp.append({"sid": sid, "name": name, "status": "excluded_whole_corridor_intersects_50m_training_buffer"})
                continue
            meters = float(feet) * 0.3048
            by_day = defaultdict(list)
            for r in rows:
                by_day[r["median_calculation_timestamp"][:10]].append(r)
            qual_speeds, daily_hm = [], []
            for day, drows in sorted(by_day.items()):
                drows_s = sorted(drows, key=lambda x: x["median_calculation_timestamp"])
                nxt = None
                day_sp = []
                for r in drows_s:
                    t = datetime.fromisoformat(r["median_calculation_timestamp"])
                    # Strict trailing 15-min window boundary: AM >= 07:15:00 so [t-15m, t] lies 100% inside 07:00-10:00!
                    seconds = 3600*t.hour + 60*t.minute + t.second + t.microsecond / 1e6
                    window_start, window_end = (7*3600, 10*3600) if mode == "am" else (2*3600, 5*3600)
                    if seconds < window_start + 900 or seconds > window_end:
                        continue
                    if nxt is not None and t < nxt:
                        continue
                    if int(r["aggregation_period_sec"]) != 900 or int(r["n_samples"]) < 3:
                        continue
                    sec = float(r["median_tt_sec"])
                    if sec <= 0:
                        continue
                    kph = 3.6 * meters / sec
                    if 2.0 <= kph <= 130.0:
                        day_sp.append(kph)
                        nxt = t + timedelta(minutes=15)
                # STRICT: only qualifying days (>=3 windows) contribute to BOTH daily_hm AND qual_speeds (Night P85 & n_win)!
                if len(day_sp) >= 3:
                    daily_hm.append(statistics.harmonic_mean(day_sp))
                    qual_speeds.extend(day_sp)
            if len(daily_hm) < 2 or len(qual_speeds) < 6:
                disp.append({"sid": sid, "name": name, "status": "excluded_insufficient_qualifying_days"})
                continue
            q = statistics.quantiles(qual_speeds, n=100, method="inclusive")
            obs_kph = statistics.harmonic_mean(daily_hm) if mode == "am" else q[84]
            valid_sids.append({
                "sid": sid, "name": name, "norm": nst, "geom": gm,
                "buf": gm.buffer(18.0), "len_m": meters,
                "obs_kph": obs_kph, "n_days": len(daily_hm), "n_win": len(qual_speeds),
            })

        # A rival corridor cannot become unique just because its reader crossed a training buffer.
        candidates_all = valid_sids + geometry_only
        tree_s = STRtree([s["buf"] for s in candidates_all])
        corr_links = defaultdict(list)
        for lid, info in sorted(link_meta.items()):
            if lid in excl_lids or info["norm_spd"] in BLOCKED_STREETS_SPEED:
                continue
            if info["ft"] in ("ramp", "alley", "u_turn"):
                continue
            gm = link_geoms_m[lid]
            if gm.length < 5.0 or in_training_buffer(gm):
                continue
            mid = gm.interpolate(0.5, normalized=True)
            lv = heading_vec(gm)
            cands = []
            for idx in tree_s.query(gm):
                s = candidates_all[idx]
                if s["norm"] != info["norm_spd"]:
                    continue
                if gm.intersection(s["buf"]).length / gm.length < 0.90:
                    continue
                sv = local_tangent(s["geom"], mid)
                if lv[0] * sv[0] + lv[1] * sv[1] < 0.90:
                    continue
                cands.append((mid.distance(s["geom"]), s))
            if len(cands) == 1 and "obs_kph" in cands[0][1]:
                corr_links[cands[0][1]["sid"]].append((lid, cands[0][1]))

        rows_out = []
        c_obs, c_mod = [], []
        single_obs, single_mod = [], []
        field = "am_kph" if mode == "am" else "free_kph"
        kept_corrs = 0
        matched_sids = set(corr_links.keys())
        for s in valid_sids:
            if s["sid"] not in matched_sids:
                disp.append({"sid": s["sid"], "name": s["name"], "status": "excluded_no_matched_b2_links"})

        for sid, items in sorted(corr_links.items(), key=lambda kv: int(kv[0])):
            s = items[0][1]
            tot_l = sum(link_meta[lid]["len_m"] for lid, _ in items)
            proj_cov = merged_projected_coverage(s["geom"], [link_geoms_m[lid] for lid, _ in items])
            if proj_cov < 0.50 or proj_cov * s["geom"].length < 0.50 * s["len_m"]:
                disp.append({"sid": sid, "name": s["name"], "status": f"excluded_below_50pct_coverage ({100*proj_cov:.1f}%)"})
                continue
            kept_corrs += 1
            disp.append({"sid": sid, "name": s["name"], "status": f"accepted ({len(items)} links, {100*proj_cov:.1f}% proj_cov)"})
            tot_t = sum(link_meta[lid]["len_m"] / link_meta[lid][field] for lid, _ in items)
            c_obs.append(s["obs_kph"])
            c_mod.append(tot_l / tot_t)
            for lid, _ in items:
                gm = link_geoms_m[lid]
                d0 = shapely.Point(gm.coords[0]).distance(shapely.Point(s["geom"].coords[0]))
                d1 = shapely.Point(gm.coords[-1]).distance(shapely.Point(s["geom"].coords[-1]))
                is_single = (max(d0, d1) <= 20.0 and abs(gm.length / s["len_m"] - 1.0) <= 0.15)
                if is_single:
                    single_obs.append(s["obs_kph"])
                    single_mod.append(link_meta[lid][field])
                rows_out.append({
                    "entity_id": lid,
                    "reader_sid": sid,
                    "reader_name": s["name"],
                    "street": link_meta[lid]["street"],
                    "reader_length_m": round(s["len_m"], 2),
                    "matched_corridor_len_m": round(tot_l, 2),
                    "dedup_projected_coverage": round(proj_cov, 5),
                    "n_days": s["n_days"],
                    "n_windows": s["n_win"],
                    "single_link_match": int(is_single),
                    "observed_value": round(s["obs_kph"], 8),
                    "modeled_speed_kph": round(link_meta[lid][field], 8),
                })
        df_s = pd.DataFrame(rows_out).sort_values("entity_id")
        o_arr = df_s["observed_value"].to_numpy(float)
        m_arr = df_s["modeled_speed_kph"].to_numpy(float)
        link_nmae = float(np.mean(np.abs(o_arr - m_arr)) / np.mean(o_arr))
        corr_nmae = float(np.mean(np.abs(np.array(c_obs) - np.array(c_mod))) / np.mean(c_obs))
        single_nmae = float(np.mean(np.abs(np.array(single_obs) - np.array(single_mod))) / np.mean(single_obs)) if single_obs else None
        sens = {
            "held_out_corridors": kept_corrs,
            "constituent_directed_links": int(len(df_s)),
            "link_level_nmae": round(link_nmae, 8),
            "corridor_harmonic_mean_nmae": round(corr_nmae, 8),
            "single_link_subset_n": len(single_obs),
            "single_link_subset_nmae": round(single_nmae, 8) if single_nmae is not None else None,
            "mean_observed_corridor_kph": round(float(np.mean(c_obs)), 4),
            "mean_modeled_corridor_kph": round(float(np.mean(c_mod)), 4),
        }
        return df_s, sens, pd.DataFrame(disp).sort_values(["status", "sid"])

    df_am, sens_am, disp_am = build_ezpass(bundle / "evidence/sources/2ceca68c0b92ae9b_nycdot_2023_four_am.csv", "am")
    out_am = bundle / "evidence/s3_2023_dotspeed"
    out_am.mkdir(parents=True, exist_ok=True)
    df_am[["entity_id", "observed_value"]].to_csv(out_am / "observed_speed.csv", index=False, lineterminator="\n")
    df_am.to_csv(out_am / "corridor_crosswalk.csv", index=False, lineterminator="\n")
    disp_am.to_csv(out_am / "corridor_disposition.csv", index=False, lineterminator="\n")
    (out_am / "corridor_sensitivity.json").write_text(json.dumps(sens_am, indent=2) + "\n", encoding="utf-8")
    summary["congestion_speed"] = sens_am

    df_nt, sens_nt, disp_nt = build_ezpass(bundle / "evidence/sources/3cedbfba567d45a0_midtown_night4.csv", "night")
    out_nt = bundle / "evidence/night_validation"
    out_nt.mkdir(parents=True, exist_ok=True)
    df_nt[["entity_id", "observed_value"]].to_csv(out_nt / "night_free_speed.csv", index=False, lineterminator="\n")
    df_nt.to_csv(out_nt / "corridor_crosswalk.csv", index=False, lineterminator="\n")
    disp_nt.to_csv(out_nt / "night_corridor_disposition.csv", index=False, lineterminator="\n")
    (out_nt / "night_corridor_sensitivity.json").write_text(json.dumps(sens_nt, indent=2) + "\n", encoding="utf-8")
    summary["network_free_speed"] = sens_nt
    return summary

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", type=Path, required=True)
    res = run(ap.parse_args().bundle)
    print(json.dumps(res, indent=2))
