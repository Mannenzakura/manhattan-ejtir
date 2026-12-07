"""Standalone 2024 training-only calibration of Manhattan grid orientation-aware intersection delay.

Reads ONLY the two 2024 training Wednesdays (2024-10-02, 2024-10-16) on the six predeclared
training streets in pipeline/params/s3_speed_training_geometry.csv:
  - East-West crosstown training streets: 23rd, 34th, 42nd Street
  - North-South green-wave avenue training streets: Lexington, 3rd, 6th Avenue
Zero contact with any 2023 AM E-ZPass, 2024 Night E-ZPass, or 2024 NYSDOT AADT holdout data.
"""
import argparse, csv, json, math, statistics
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

TRAIN_DATES = ("2024-10-02", "2024-10-16")

def run(bundle: Path):
    bundle = bundle.resolve()
    tr_geom = list(csv.DictReader((bundle / "pipeline/params/s3_speed_training_geometry.csv").open(encoding="utf-8-sig")))
    tr_sid_street = {r["sid"]: r["street"] for r in tr_geom}

    train_files = [
        bundle / "review/street_delay/raw/train/2024-10-02.csv",
        bundle / "review/street_delay/raw/train/2024-10-16.csv",
        bundle / "evidence/sources/377738836039c661_nycdot_ezpass_five_wednesdays.csv",
    ]
    seen = set()
    by_class = {"crosstown": [], "avenue": []}
    for p in train_files:
        if not p.is_file():
            continue
        by_sd = defaultdict(list)
        with p.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                day = r["median_calculation_timestamp"][:10]
                if day not in TRAIN_DATES or r["sid"] not in tr_sid_street:
                    continue
                by_sd[(r["sid"], day)].append(r)
        for (sid, day), rows in sorted(by_sd.items()):
            if (sid, day) in seen:
                continue
            seen.add((sid, day))
            st = tr_sid_street[sid]
            meters = float(rows[0]["link_length_ft"]) * 0.3048
            rows_s = sorted(rows, key=lambda x: x["median_calculation_timestamp"])
            nxt = None
            sp = []
            for r in rows_s:
                t = datetime.fromisoformat(r["median_calculation_timestamp"])
                if nxt is not None and t < nxt:
                    continue
                if int(r["aggregation_period_sec"]) != 900 or int(r["n_samples"]) < 3:
                    continue
                sec = float(r["median_tt_sec"])
                if sec > 0:
                    kph = 3.6 * meters / sec
                    if 2.0 <= kph <= 130.0:
                        sp.append(kph)
                        nxt = t + timedelta(minutes=15)
            if len(sp) >= 3:
                cls = "avenue" if "Avenue" in st else "crosstown"
                by_class[cls].append(statistics.harmonic_mean(sp))

    sbo_geo = {r["original_link_id"]: r for r in csv.DictReader((bundle / "pipeline/params/network_inputs/sbo_intersections.csv").open(encoding="utf-8-sig"))}
    tr_ct_lens, tr_av_lens = [], []
    with (bundle / "model/link.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if str(r.get("is_connector", "0")) == "1":
                continue
            oid = str(r["original_link_id"])
            if oid not in sbo_geo:
                continue
            st = str(r.get("street", "") or "").upper()
            exp = float(sbo_geo[oid]["exposure"])
            km = float(r["length_km"])
            v0 = float(r["posted_or_imputed_mph"]) * 1.609344
            if any(k in st for k in ("23 STREET", "34 STREET", "42 STREET")):
                tr_ct_lens.append((km, exp, v0))
            elif any(k in st for k in ("LEXINGTON", "3 AVENUE", "AVENUE OF THE AMERICAS", "6 AVENUE")):
                tr_av_lens.append((km, exp, v0))

    def pred_kph(items, d):
        tot_km = sum(km for km, _, _ in items)
        tot_s = sum(3600.0 * km / max(1.0, round(v0)) + d * exp * min(1.0, 1000.0 * km / 120.0) for km, exp, v0 in items)
        return 3600.0 * tot_km / tot_s

    obs_ct = statistics.harmonic_mean(by_class["crosstown"])
    obs_av = statistics.harmonic_mean(by_class["avenue"])
    d_ct = min(range(0, 61), key=lambda d: abs(pred_kph(tr_ct_lens, d) - obs_ct))
    d_av = min(range(0, 61), key=lambda d: abs(pred_kph(tr_av_lens, d) - obs_av))
    return {
        "train_dates": list(TRAIN_DATES),
        "train_crosstown_n": len(by_class["crosstown"]),
        "train_crosstown_obs_harmonic_kph": round(obs_ct, 4),
        "d_crosstown_s": float(d_ct),
        "train_crosstown_pred_kph": round(pred_kph(tr_ct_lens, d_ct), 4),
        "train_avenue_n": len(by_class["avenue"]),
        "train_avenue_obs_harmonic_kph": round(obs_av, 4),
        "d_avenue_s": float(d_av),
        "train_avenue_pred_kph": round(pred_kph(tr_av_lens, d_av), 4),
    }

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", type=Path, required=True)
    print(json.dumps(run(ap.parse_args().bundle), indent=2))
