"""Regenerate the submitted Manhattan model from its frozen source-derived controls.

    python pipeline/run.py --city-dir . --model-dir model --config pipeline/config.json

A city directory may be the Manhattan release, its pipeline, or its params directory.
The release carries the pinned Census block source under evidence/sources/.
--model-dir receives model tables only. The supplied config is always read-only.
"""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
from build_network import CENSUS_FILENAME

HERE = Path(__file__).resolve().parent
SUB = HERE.parent
STAGES = ("build_network.py", "build_demand.py", "assign_period.py", "equilibrium.py", "build_modes.py", "platform_wait.py", "m21.py", "shared_streets.py", "policy_response.py", "ml_demand.py")


def city_inputs(city):
    for candidate in (city / "pipeline" / "params", city / "params", city):
        if ((candidate / "network_inputs" / "frozen_definition.csv").is_file()
                and (candidate / "demand_diary_cells.csv.gz").is_file()
                and (candidate / "modal_inputs").is_dir()):
            return candidate
    raise ValueError(f"{city} does not contain the Manhattan source controls. Use the release directory containing pipeline/params.")


def canonical_model(source, destination):
    """Export plain, byte-preserving top-level CSVs and the actual ordered path/edge incidence."""
    destination.mkdir(parents=True, exist_ok=True)
    for item in source.rglob("*"):
        if not item.is_file():
            continue
        name = item.relative_to(source)
        target = destination / name
        target.parent.mkdir(exist_ok=True, parents=True)
        if len(name.parts) == 1 and name.name.endswith(".csv.gz"):
            with gzip.open(item, "rb") as original, target.with_suffix("").open("xb") as plain:
                shutil.copyfileobj(original, plain)
        else:
            shutil.copyfile(item, target)
    with (destination / "path_flow.csv").open(encoding="utf-8-sig", newline="") as paths, (destination / "path_link.csv").open("x", encoding="utf-8", newline="") as edges:
        writer = csv.writer(edges, lineterminator="\n")
        writer.writerow(("path_id", "sequence", "link_id"))
        for path in csv.DictReader(paths):
            for sequence, link in enumerate(path["link_sequence"].split(";"), 1):
                writer.writerow((int(path["path_id"]), sequence, int(link)))


def publish(source, target):
    # Only replace files emitted by this run. No output table is read during regeneration.
    target.mkdir(exist_ok=True, parents=True)
    for item in sorted(source.rglob("*")):
        if item.is_file():
            out = target / item.relative_to(source)
            out.parent.mkdir(exist_ok=True, parents=True)
            os.replace(item, out)


def run(city, target, config, population_source=None, scheduled_stops=None):
    started = time.perf_counter()
    params = city_inputs(city)
    if scheduled_stops is None:
        scheduled_stops = params.parents[1] / "evidence/sources/bd22ddb8f4116cc8_all_stops_2024-10-09.csv"
    if population_source is None:
        population_source = params.parents[1] / "evidence" / "sources" / CENSUS_FILENAME
    if not population_source.is_file():
        raise FileNotFoundError(f"Missing the pinned Census input {population_source}; use the complete Manhattan release or --population-source.")
    declared = json.loads(config.read_bytes())
    if declared.get("city") != "Manhattan":
        raise ValueError("This release supports the frozen Manhattan study area.")
    target.parent.mkdir(parents=True, exist_ok=True)
    # The development copy uses gzip. Clean directories and the shipping release use
    # the plain filenames accepted by every official component, including R1.
    legacy_layout = (target / "link.csv.gz").exists()
    if legacy_layout and any((target / name).exists() for name in ("link.csv", "path_link.csv", "node.csv")):
        raise ValueError(f"Mixed plain/gzip model signatures in {target}; use a clean destination.")
    if target == params or target in params.parents or params in target.parents or target in HERE.parents or target == HERE:
        raise ValueError(f"The model output must be separate from the release code and input tables: {target}")
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".manhattan-replay-") as work:
        work = Path(work)
        pipeline = work / "pipeline"
        pipeline.mkdir()
        for name in STAGES:
            shutil.copyfile(HERE / name, pipeline / name)
        shutil.copytree(params, pipeline / "params")
        shutil.copyfile(config, pipeline / "config.json")
        audit = work / "audit"
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE":"1", "PYTHONUTF8":"1",
               "OPENBLAS_NUM_THREADS":"1", "MKL_NUM_THREADS":"1", "OMP_NUM_THREADS":"1"}

        def stage(name, *args):
            subprocess.run([sys.executable, "-B", str(pipeline / name), *map(str, args)],
                           cwd=work, env=env, check=True)

        # The ML refit changes only temporary demand factors. Network inventory and policy
        # rebuild their own files. Once the zone table is ready, surface + transit modes
        # read it and write only model/modes, independently of demand and road assignment.
        with ThreadPoolExecutor(max_workers=1) as independent:
            fit = independent.submit(stage, "params/ml_demand/retrain_in_staging.py")
            from state_params import rebuild as build_inventory
            build_inventory(pipeline / "params")
            stage("build_network.py", "--speed-method", "posted", "--audit-dir", audit, "--population-source", population_source)
            from policy_response import inputs as apply_policy
            policy = apply_policy(params.parents[1],work/"model")
            (audit/"policy_response.json").write_text(json.dumps(policy,allow_nan=False),encoding="utf8")
            fit.result()
            modes = independent.submit(stage, "build_modes.py", "--scheduled-stops", scheduled_stops)
            stage("build_demand.py", "--submission", work, "--config-out", audit / "estimated_config.json",
                  "--diagnostics", audit)
            estimated = json.loads((audit / "estimated_config.json").read_bytes())
            for name in ("periods", "period_hours", "period_clock", "pa_to_od"):
                if estimated[name] != declared[name]:
                    raise ValueError(f"Supplied {name} disagrees with the survey-derived demand controls.")
            stage("assign_period.py")
            modes.result()
        model = work / "model"
        if not legacy_layout:
            canonical_model(model, work / "canonical")
            model = work / "canonical"
        publish(model, target)
    print(f"Model written to {target} in {time.perf_counter()-started:.2f} s.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city-dir", type=Path, default=SUB, help="Manhattan city release or its source-derived params")
    parser.add_argument("--model-dir", type=Path, default=SUB / "model", help="output directory for model tables")
    parser.add_argument("--config", type=Path, default=HERE / "config.json", help="frozen demand and assignment configuration")
    parser.add_argument("--population-source", type=Path, help="explicit path to the identical pinned Census block file for a standalone params directory")
    parser.add_argument("--scheduled-stops", type=Path, help="explicit path to the pinned original MTA schedule if using standalone params")
    args = parser.parse_args()
    run(args.city_dir.resolve(), args.model_dir.resolve(), args.config.resolve(),
        args.population_source.resolve() if args.population_source else None,
        args.scheduled_stops.resolve() if args.scheduled_stops else None)


if __name__ == "__main__":
    main()
