"""Replay local Stage 2 admission diagnostics with the official v4.0.3 validator."""
import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from math import fsum
from pathlib import Path


CITY = Path(__file__).resolve().parents[1]
AGREEMENT = "evidence/evidence_agreement.csv"
VALIDATOR = "validator/opencity_validate.py"
VALIDATOR_SHA256 = "a59ddd2ff480953e521f276011592542b2901d947d684ec799ab2d14bc82e363"
ZONE_DEFINITION = "docs/public/study_areas/manhattan_zone_definition.csv"
SPEED_INPUTS = {
    "AM": ("evidence/s3_2023_dotspeed/observed_speed.csv", "model/link_flow.csv", "speed_kph"),
    "night": ("evidence/night_validation/night_free_speed.csv", "model/link.csv", "free_speed_kph"),
}
WITHDRAW = ("lodes_od_aux", "nymtc_njtpa_1997_98_rthis", "nysdot_lhi", "trmg2_capacity")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def tree_fingerprint(directory):
    h = hashlib.sha256()
    paths = sorted((p for p in directory.rglob("*") if p.is_file() and "__pycache__" not in p.parts),
                   key=lambda p: p.relative_to(directory).as_posix())
    for path in paths:
        h.update((path.relative_to(directory).as_posix() + "\t" + digest(path) + "\n").encode("utf-8"))
    return {"file_count": len(paths), "sha256": h.hexdigest()}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, table):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=table[0], lineterminator="\n")
        w.writeheader()
        w.writerows(table)


def narrow_reader_evidence(copy, period, agreement):
    observation_path, model_path, speed_column = SPEED_INPUTS[period]
    obs = copy / observation_path
    crosswalk = read_csv(obs.parent / "corridor_crosswalk.csv")
    ids = {r["entity_id"] for r in crosswalk if r["single_link_match"] == "1"}
    kept = [r for r in read_csv(obs) if r["entity_id"] in ids]
    if not ids or len(kept) != len(ids) or {r["entity_id"] for r in kept} != ids:
        raise ValueError(f"Incomplete or repeated observations in {observation_path}")
    speeds = {r["link_id"]: float(r[speed_column]) for r in read_csv(copy / model_path)
              if period != "AM" or r["period"] == "AM"}
    denominator = fsum(float(r["observed_value"]) for r in kept)
    error = fsum(abs(speeds[r["entity_id"]] - float(r["observed_value"])) for r in kept)
    nmae = error / denominator
    declarations = [r for r in agreement if r["observed_file"] == observation_path]
    if len(declarations) != 1 or declarations[0]["metric"] != "normalised_mae":
        raise ValueError(f"Expected one normalized-MAE declaration for {observation_path}")
    declarations[0]["value"] = format(nmae, ".10g")
    write_csv(obs, kept)
    return {"endpoint_matched_edges": len(kept), "nmae": round(nmae, 10)}


def run_case(kit, output, name, periods=(), exclude=()):
    case = output / name
    case.mkdir()
    city = CITY
    filtered = {}
    if periods:
        city = case / "manhattan"
        shutil.copytree(CITY, city)
        agreement = read_csv(city / AGREEMENT)
        for period in periods:
            filtered[period] = narrow_reader_evidence(city, period, agreement)
        write_csv(city / AGREEMENT, agreement)
        shutil.copyfile(city / AGREEMENT, city / "evidence_agreement.csv")
    results = case / "official"
    command = [sys.executable, "-B", str(kit / VALIDATOR), "--model-dir", str(city / "model"),
               "--config", str(city / "pipeline/config.json"), "--manifest", str(city / "connection_manifest.json"),
               "--evidence", str(city / "evidence_matrix.csv"), "--agreement", str(city / AGREEMENT),
               "--frozen-definition", str(kit / ZONE_DEFINITION), "--output", str(results)]
    if exclude:
        command += ["--exclude-layers", ",".join(exclude)]
    with (case / "validator.log").open("wb") as log:
        proc = subprocess.run(command, cwd=case, stdout=log, stderr=subprocess.STDOUT, timeout=600)
    raw = json.loads((results / "validation.json").read_bytes())
    failed = raw["gates_failed"]
    if proc.returncode != (1 if failed else 0):
        raise RuntimeError(f"{name}: unexpected validator exit {proc.returncode}; inspect validator.log")
    score = raw["openscore"]
    return {"stage1_machine_component": score["computable_points"],
            "v_diagnostic": score["components"]["V_external_validation"]["points_diagnostic"],
            "gate_summary": raw["gate_summary"], "failed": failed, "warned": raw["gates_warned"],
            "refused_count": len(raw["external_validation"]["rows_refused"]),
            "filtered": filtered, "excluded_layers": list(exclude)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path, help="Path to the official OpenCity_Round2 directory")
    parser.add_argument("--output", required=True, type=Path, help="New directory outside the release and Kit")
    args = parser.parse_args()
    kit, output = args.kit.resolve(), args.output.resolve()
    if output.is_relative_to(CITY) or output.is_relative_to(kit) or output.exists():
        parser.error("Choose a new output directory outside the release and the Kit.")
    if not (kit / VALIDATOR).is_file() or digest(kit / VALIDATOR) != VALIDATOR_SHA256:
        parser.error("The validator must match the original Starter Kit v4.0.3.")
    output.mkdir(parents=True)
    files = ("connection_manifest.json", "evidence_matrix.csv", "pipeline/config.json")
    binding = {f: digest(CITY / f) for f in files}
    binding["model/"] = tree_fingerprint(CITY / "model")
    binding["evidence/"] = tree_fingerprint(CITY / "evidence")
    kit_binding = {"validator_file_sha256": VALIDATOR_SHA256,
                   "validator_tree": tree_fingerprint(kit / "validator"),
                   "frozen_zone_definition_sha256": digest(kit / ZONE_DEFINITION)}
    cases = [("baseline", (), ()), ("am_endpoint", ("AM",), ()),
             ("both_endpoint", ("AM", "night"), ())]
    cases.extend((f"without_{source}", (), (source,)) for source in WITHDRAW)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {name: pool.submit(run_case, kit, output, name, periods, exclude)
                for name, periods, exclude in cases}
        results = {name: job.result() for name, job in jobs.items()}
    receipt = {"scope": "Local validator diagnostics. Each exclusion is a separate counterfactual. "
                        "A failed gate makes an entry infeasible.", "kit": kit_binding,
               "inputs": binding, "cases": results}
    target = output / "admission_scenarios.json"
    target.write_bytes((json.dumps(receipt, indent=2) + "\n").encode("utf-8"))
    print(target)


if __name__ == "__main__":
    main()

