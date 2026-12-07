"""Run the public validator with and without the JRC comparison, using the same frozen model."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys


def run(kit, city, output):
    output.mkdir(exist_ok=True, parents=True)
    agreement = city/"evidence/evidence_agreement.csv"
    reduced = output/"without_jrc.csv"
    with agreement.open(encoding="utf-8-sig",newline="") as src, reduced.open("w",encoding="utf8",newline="") as dest:
        reader = csv.DictReader(src)
        writer = csv.DictWriter(dest, fieldnames=reader.fieldnames)
        writer.writeheader()
        removed = 0
        for r in reader:
            if r["quantity"] == "zone_population" and r["evidence_source"] == "jrc_ghs_pop_2020":
                removed += 1
            else:
                writer.writerow(r)
        if removed != 1:
            raise ValueError("Expected one JRC population agreement row")
    with (city/"review/source_refetch.csv").open(encoding="utf8") as f:
        unstable = sorted(r["source"] for r in csv.DictReader(f) if r["status"] in ("different","failed"))
    values = {}
    for kind, observations, excluded in (("full",agreement,[]),("without_population",reduced,[]),
                                         ("excluding_all_byte_different_sources",agreement,unstable)):
        dest = output/kind
        dest.mkdir(exist_ok=True)
        cmd = [sys.executable,"-B",str(kit/"validator/opencity_validate.py"),
               "--model-dir",str(city/"model"),"--config",str(city/"pipeline/config.json"),
               "--evidence",str(city/"evidence_matrix.csv"),"--agreement",str(observations),
               "--manifest",str(city/"connection_manifest.json"),"--frozen-definition",
               str(kit/"docs/public/study_areas/manhattan_zone_definition.csv"),"--output",str(dest)]
        if excluded:
            cmd += ["--exclude-layers",",".join(excluded)]
        with (dest/"validator.log").open("wb") as log:
            subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
        report = json.loads((dest/"validation.json").read_bytes())
        score = report["openscore"]
        values[kind] = {"machine":score["computable_points"],"gates_failed":report["gates_failed"],
                        "D":score["components"]["D_demand_consistency"]["points"],
                        "N":score["components"]["N_network_quality"]["points"],
                        "E":score["components"]["E_evidence_completeness"]["points"],
                        "excluded_sources":excluded,
                        "V_diagnostic":score["components"]["V_external_validation"]["points_diagnostic"]}
    a,b = values["full"],values["without_population"]
    if a["gates_failed"] or b["gates_failed"] or a["machine"] != b["machine"] or a["V_diagnostic"] <= b["V_diagnostic"]:
        raise ValueError(values)
    (output/"withdrawal.json").write_text(json.dumps(values,indent=2)+"\n",encoding="utf8")
    print(json.dumps(values))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kit",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args = p.parse_args()
    city = Path(__file__).resolve().parents[1]
    if args.out.resolve().is_relative_to(city):
        p.error("Write output outside the frozen package")
    run(args.kit.resolve(),city,args.out.resolve())
