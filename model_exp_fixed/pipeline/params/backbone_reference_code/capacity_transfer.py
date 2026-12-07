"""Reproduce an external planning-capacity comparison on matched Manhattan links."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median


ID = "trmg2_capacity"
CLASSES = {"14": "MajorArterial", "16": "Arterial", "17": "MajorCollector"}
AREAS = ("Downtown", "Urban")
SHORT = dict(STREET="ST", AVENUE="AVE", ROAD="RD", BOULEVARD="BLVD", PLACE="PL",
             EAST="E", WEST="W", NORTH="N", SOUTH="S", DRIVE="DR", LANE="LN", SQUARE="SQ")


def data(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def replace(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == contents:
        return
    temp = path.with_name(path.name + ".capacity.tmp")
    temp.write_bytes(contents)
    os.replace(temp, path)


def put_json(path, value):
    body = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    # The original builder emits the manifest in text mode using platform line
    # endings. Match it so an immediate package and a full replay agree bytewise.
    if path.name=="connection_manifest.json":
        body=body.replace("\n",os.linesep)
    replace(path,body.encode())


def csv_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def put_csv(path, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    replace(path, stream.getvalue().encode())


def street_name(value):
    return " ".join(SHORT.get(w, w) for w in re.findall(r"[A-Z0-9]+", value.upper()))


def geometry_error(model_wkt, paths):
    # Closest distance to all disjoint paths. Compare the entire submitted
    # centreline, including interpolated positions between its vertices.
    string = re.fullmatch(r"LINESTRING\s*\((.+)\)", model_wkt)
    if not string:
        return math.inf
    model = [tuple(map(float, pair.split())) for pair in string[1].split(",")]
    if len(model) < 2:
        return math.inf
    lon0, lat0 = model[0]
    def to_xy(pt):
        return ((pt[0]-lon0)*111320*math.cos(math.radians(lat0)), (pt[1]-lat0)*111200)
    segments = []
    for line in paths:
        pts = [to_xy(p) for p in line]
        for (x,y), (u,v) in zip(pts, pts[1:]):
            n = (u-x)**2 + (v-y)**2
            if n > 0:
                segments.append((x,y,u-x,v-y,n))
    if not segments:
        return math.inf
    model = [to_xy(p) for p in model]
    def closest(a,b):
        best = math.inf
        for x,y,dx,dy,n in segments:
            t = min(1, max(0, ((a-x)*dx+(b-y)*dy)/n))
            best = min(best, math.hypot(a-x-t*dx, b-y-t*dy))
        return best
    err = closest(*model[-1])
    for (x,y),(u,v) in zip(model,model[1:]):
        pieces = max(1, math.ceil(math.hypot(u-x,v-y)/10))
        for j in range(pieces):
            err = max(err, closest(x+(u-x)*j/pieces, y+(v-y)*j/pieces))
    return err


def run(bundle):
    manifest = data(bundle/"connection_manifest.json")
    sources = {s["source"]: s for s in manifest["layers"]}
    params = bundle/"pipeline/params"
    ev = bundle/"evidence"
    def source(key):
        if key == "nysdot_static_2025_inventory":
            record = sources[key]
            local = bundle / "pipeline/params/nysdot_static/inventory.json"
            proof = data(bundle / "pipeline/params/nysdot_static/receipt.json")
            if record["checksum"] != proof["checksum"] or hashlib.sha256(local.read_bytes()).hexdigest() != proof["crop_sha256"]:
                raise ValueError("State inventory digest differs")
            return local
        item = sources[key]
        p = bundle/item["carried_as"]
        if hashlib.sha256(p.read_bytes()).hexdigest() != item["checksum"]:
            raise ValueError("Source integrity mismatch for " + key)
        return p
    lookup = {(r["HCMType"], r["AreaType"], r["HCMMedian"]): r
              for r in csv_rows(source(ID))}
    geom = {str(f["attributes"]["OBJECTID"]): f for f in data(source("nysdot_static_2025_inventory"))["features"]}
    lhi_path = params/"capacity_transfer/nyc_manhttn_2025_inventory.csv"
    inventory_hash = data(params/"capacity_transfer/inventory_lineage.json")
    if hashlib.sha256(lhi_path.read_bytes()).hexdigest() != inventory_hash["extract_sha256"]:
        raise ValueError("NYSDOT tabular extraction was changed")
    source("nysdot_lhi")
    if sources["nysdot_lhi"]["checksum"] != inventory_hash["raw_pdf_sha256"]:
        raise ValueError("NYSDOT extracted inventory and publisher edition differ")
    inventory = defaultdict(list)
    for r in csv_rows(lhi_path):
        inventory[r["dot_id"]].append(r)
    road_path = bundle/"model/link.csv"
    if not road_path.exists():
        road_path = road_path.with_suffix(".csv.gz")
    matches, all_offsets = [], []
    counts = Counter()
    for link in csv_rows(road_path):
        counts["submitted"] += 1
        ris = geom.get(link["ris_objectid"])
        if link["is_connector"] != "0" or ris is None:
            continue
        counts["physical_prelinked_ris"] += 1
        g = ris["attributes"]
        rows = inventory[g["DOT_ID"]]
        if len(rows) != 1:
            continue
        counts["unique_lhi_row"] += 1
        i = rows[0]
        if not (i["fc"] in CLASSES and g["Functional_Class_Code"] == i["fc"] and
                i["median_type"] == "None" and i["one_way"] == "Y" and g["One_Way"] == "T" and
                i["lanes"].isdigit() and i["lanes"] != "0" and link["lanes_source"] == "LION" and
                float(link["directional_lane_equivalent"]) == int(i["lanes"]) and
                abs(float(i["begin_mp"])-g["FROM_MEASURE"]) <= 0.02 and
                abs(float(i["end_mp"])-g["TO_MEASURE"]) <= 0.02):
            continue
        counts["attributes_agree"] += 1
        if len(set(street_name(n) for n in [i["street"], g["Roadway_Name"], link["street"]])) != 1:
            continue
        counts["names_also_agree"] += 1
        offset = geometry_error(link["geometry"], ris["geometry"]["paths"])
        all_offsets.append(offset)
        if offset > 12:
            continue
        cls, n = CLASSES[i["fc"]], int(i["lanes"])
        c = float(link["capacity_vph"])
        row = {"link_id": link["link_id"], "street": link["street"], "segment_id": link["segment_id"],
               "ris_objectid": g["OBJECTID"], "nysdot_id": g["DOT_ID"], "inventory_pdf_page": i["pdf_page"],
               "nysdot_functional_class": i["fc"], "trmg2_analogue": cls, "median": i["median_type"],
               "max_centerline_distance_m": round(offset, 4), "directional_lanes": n,
               "model_capacity_veh_h": c, "model_capacity_veh_h_lane": round(c/n, 6)}
        for area in AREAS:
            val = lookup[cls, area, "None"]
            for los in ["d", "e"]:
                rate = int(val[f"cap{los}_phpl"])
                row[f"{area.lower()}_los_{los}_veh_h_lane"] = rate
                row[f"{area.lower()}_los_{los}_veh_h"] = n*rate
            row[f"model_to_{area.lower()}_los_e_ratio"] = round(c/(n*int(val["cape_phpl"])), 6)
        matches.append(row)
    if not matches:
        raise ValueError("No qualifying NYC links")
    matches.sort(key=lambda x: int(x["link_id"]))
    put_csv(ev/"trmg2_capacity_comparison.csv", matches)
    def describe(group):
        return dict(links=len(group), distinct_nysdot_roads=len({g["nysdot_id"] for g in group}),
                    median_model_veh_h_lane=median(g["model_capacity_veh_h_lane"] for g in group),
                    **{a.lower()+"_median_model_to_los_e": median(g["model_to_"+a.lower()+"_los_e_ratio"] for g in group) for a in AREAS},
                    below_both_los_e=sum(g["model_capacity_veh_h_lane"] < min(g[a.lower()+"_los_e_veh_h_lane"] for a in AREAS) for g in group),
                    above_both_los_e=sum(g["model_capacity_veh_h_lane"] > max(g[a.lower()+"_los_e_veh_h_lane"] for a in AREAS) for g in group))
    summary = dict(scope="Cross-region planning parameters. Distinct links on the same inventory road share road attributes.",
                   class_crosswalk=CLASSES, retained=describe(matches), stages=dict(counts),
                   area_scenarios=list(AREAS), median="explicit None", alternative_distance_threshold_m={
                       str(d):sum(v <= d for v in all_offsets) for d in [5,12,20]},
                   by_analogue={cl:describe([g for g in matches if g["trmg2_analogue"] == cl])
                                for cl in sorted(set(g["trmg2_analogue"] for g in matches))},
                   qualification="NYSDOT urban FC14/16/17 are mapped by hierarchy to the NC model's MajorArterial/Arterial/MajorCollector. Local demand, signal timing and adjustment factors can differ. LOS E provides the capacity comparison and LOS D is shown separately. Distinct NC rates are tested for both area classes. No model parameter was changed and no held-out capacity measurement is claimed.")
    put_json(ev/"trmg2_capacity_summary.json", summary)
    matrix = csv_rows(bundle/"evidence_matrix.csv")
    matched = [r for r in matrix if r["quantity"] == "network_capacity"]
    if len(matched)!=1:
        raise ValueError("Missing or duplicate network_capacity row")
    matched[0].update(primary_source="nysdot_lhi", primary_family="roadway_inventory",
                      secondary_source=ID, secondary_family="planning_model", evidence_role="construction",
                      held_out="False", confidence="medium", corroboration="not_tested",
                      observation_method="NYSDOT one-way class/lane/median inventory; external Triangle regional planning LOS E hourly per-lane lookup for two urban contexts",
                      note=f"Compared {len(matches)} geometry- and inventory-matched NYC road links against both Downtown and Urban benchmarks. Transfer of NC planning assumptions has limited applicability to NYC. See trmg2_capacity_comparison.csv, trmg2_capacity_summary.json and the separate NCHRP 365 conditional cross-check. No observed NYC saturation flow or V claim.")
    put_csv(bundle/"evidence_matrix.csv", matrix)
    print(json.dumps(summary["retained"],sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",type=Path,required=True)
    run(parser.parse_args().bundle.resolve())
