"""Cross-check a dated raw Overpass CSV against a frozen Geofabrik spatial crosswalk."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path


def load_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def audit(csv_path, geometry_path, crosswalk_path):
    records = load_rows(csv_path)
    fields = ("lanes", "lanes:forward", "lanes:backward", "oneway")
    assert records and list(records[0]) == ["@id", "@version", *fields]
    observed = {int(row["@id"]): row for row in records}
    assert len(observed) == len(records) and all(row["lanes"] for row in records)
    with gzip.open(geometry_path, "rt", encoding="utf-8") as source:
        geometry = json.load(source)
    ways = {w["id"]: w for w in geometry["elements"] if w["type"] == "way"}
    crosswalk = load_rows(crosswalk_path)
    assert len({r["entity_id"] for r in crosswalk}) == len(crosswalk)
    used = set()
    directions = set()
    discrepancies = []
    for row in crosswalk:
        observed_lanes = int(row["observed_value"])
        for key in row["osm_way_versions"].split(";"):
            wid, version = (int(v) for v in key.split("v"))
            way = ways[wid]
            used.add(wid)
            if wid not in observed:
                discrepancies.append([row["entity_id"], key, "missing CSV way"])
                continue
            remote = observed[wid]
            if version != way["version"] or version != int(remote["@version"]):
                discrepancies.append([row["entity_id"], key, "version mismatch"])
            for field in fields:
                if remote[field] != way["tags"].get(field, ""):
                    discrepancies.append([row["entity_id"], key, field])
            directions.add(remote["oneway"])
            if remote["oneway"] != "yes" or int(remote["lanes"]) != observed_lanes:
                discrepancies.append([row["entity_id"], key, "observed value or direction mismatch"])
    result = {
        "historical_instant": geometry["replication_timestamp"],
        "raw_csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "raw_csv_bytes": csv_path.stat().st_size,
        "raw_way_records": len(observed),
        "geometry_extract_sha256": hashlib.sha256(geometry_path.read_bytes()).hexdigest(),
        "crosswalk_sha256": hashlib.sha256(crosswalk_path.read_bytes()).hexdigest(),
        "spatially_matched_links": len(crosswalk),
        "unique_way_versions_used": len(used),
        "observed_oneway_values_in_crosswalk": sorted(directions),
        "agreement_model_lanes": sum(int(r["observed_value"]) == int(r["model_lanes"]) for r in crosswalk),
        "detail_count": len(discrepancies),
        "first_issues": discrepancies[:8],
    }
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source_csv", "geometry_extract", "crosswalk"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    result = audit(a.source_csv, a.geometry_extract, a.crosswalk)
    print(json.dumps(result, indent=2))
    raise SystemExit(bool(result["detail_count"]))
