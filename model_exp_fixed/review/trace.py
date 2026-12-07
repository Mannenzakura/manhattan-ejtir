"""Look up a release entity and its available evidence using only packaged files."""
import argparse
import csv
import json
from collections import defaultdict
from functools import lru_cache
from math import fsum
from pathlib import Path


CITY = Path(__file__).resolve().parents[1]
AGREEMENT = "evidence/evidence_agreement.csv"
READERS = {
    "AM": ("evidence/s3_2023_dotspeed", "corridor_disposition.csv", "observed_speed.csv",
           "nycdot_2023_manhattan_probe_four_wednesdays"),
    "night": ("evidence/night_validation", "night_corridor_disposition.csv", "night_free_speed.csv",
              "nycdot_midtown_ezpass_night4"),
}


def rows(path, **keys):
    with (CITY / path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if all(row[key] == value for key, value in keys.items()):
                yield row


@lru_cache(maxsize=1)
def manifest():
    layers = json.loads((CITY / "connection_manifest.json").read_bytes())["layers"]
    return {layer["source"]: layer for layer in layers}


def source_record(source):
    layer = manifest()[source]
    return {key: layer[key] for key in ("source", "source_family", "url", "checksum",
            "time_span", "spatial_extent", "license", "carried_as", "fetch_record") if key in layer}


def demand_sources():
    return {name: source_record(name) for name in ("rhts_diary", "lodes_od_main", "lodes_od_aux")}


def parent_od(pair, parent_of):
    origin, destination = pair["origin_zone_id"], pair["destination_zone_id"]
    matched = defaultdict(list)
    for row in rows("model/od_period.csv"):
        child = row["origin_zone_id"], row["destination_zone_id"]
        if parent_of[child[0]] == origin and parent_of[child[1]] == destination:
            matched[child].append(float(row["trips"]))
    child_pairs = [{"origin_zone_id": o, "destination_zone_id": d,
                    "rows": len(values), "trips": fsum(values)}
                   for (o, d), values in sorted(matched.items())]
    observed = next(rows("evidence/historical_od_matrix.csv", **pair), None)
    return {
        "level": "L10", "from_to": pair,
        "model_row_count": sum(r["rows"] for r in child_pairs),
        "child_pair_count": len(child_pairs),
        "model_trips": fsum(r["trips"] for r in child_pairs),
        "child_pairs": child_pairs, "historical_observation": observed,
        "historical_source": source_record("nymtc_njtpa_1997_98_rthis"), "demand_sources": demand_sources(),
        "model_lineage": "2010/11 RHTS; 2024 LODES workplace controls. Join both ends of "
                         "model/od_period.csv to model/zone.csv by zone_id, then sum trips "
                         "over all periods, purposes and modes by parent_zone_id.",
        "comparison": "evidence/historical_od_matrix.csv, keyed by origin_zone_id and destination_zone_id. "
                      "The 1997/98 survey gives weighted weekday person trips. survey_trips counts survey "
                      "records. CPC compares normalized full matrices; a single pair has no CPC score. "
                      "A null historical_observation indicates no published row for that pair. "
                      "See review/historical_validation/protocol.md for mapping and sampling limits.",
    }


def od_trace(ids):
    pair = dict(zip(("origin_zone_id", "destination_zone_id"), ids))
    parent_of = {r["zone_id"]: r["parent_zone_id"] for r in rows("model/zone.csv")}
    if set(ids) <= set(parent_of.values()):
        return parent_od(pair, parent_of)
    if not set(ids) <= parent_of.keys():
        raise ValueError("Supply two known L13 zones or two known L10 parents from model/zone.csv.")
    paths = [{k: r[k] for k in ("path_id", "flow_vph", "path_time_min", "path_probability")}
             for r in rows("model/path_flow.csv", **pair)]
    parents = {k: parent_of[v] for k, v in pair.items()}
    return {
        "level": "L13", "from_to": pair, "time_min": list(rows("model/od_time.csv", **pair)),
        "am_person_trips_by_purpose_mode": list(rows("model/od_period.csv", period="AM", **pair)),
        "assigned_paths": paths, "historical_comparison_parent_pair": parents, "demand_sources": demand_sources(),
        "interpretation": "Household diaries and LODES construct the model. The historical survey "
                          "comparison applies at parent-zone scale; it supplies no direct measurement "
                          "of this L13 pair's travel time or path flows. Empty arrays indicate no matching rows.",
    }


def reader_period(sid, period):
    directory, dispositions, observed_file, source = READERS[period]
    disposition = next(rows(f"{directory}/{dispositions}", sid=sid), None)
    if disposition is None:
        return None
    members = list(rows(f"{directory}/corridor_crosswalk.csv", reader_sid=sid))
    first = members[0] if members else None
    return {
        "status": disposition["status"], "reader_name": disposition["name"],
        "n_days": int(first["n_days"]) if first else None,
        "n_windows": int(first["n_windows"]) if first else None,
        "observed_speed_kph": float(first["observed_value"]) if first else None,
        "members": members, "member_count": len(members),
        "source": source_record(source), "source_filter": {"sid": sid},
        "disposition_file": f"{directory}/{dispositions}",
        "crosswalk": f"{directory}/corridor_crosswalk.csv",
        "scored_observation_file": f"{directory}/{observed_file}",
        "model_reference": ("model/link_flow.csv: period=AM, speed_kph by link_id" if period == "AM"
                            else "model/link.csv: free_speed_kph by link_id"),
        "speed_derivation": ("Convert each eligible 15-minute median travel time to speed using "
                             "the reader-path length. " +
                             ("Take the harmonic mean within day, then the equally weighted harmonic mean "
                              "across qualifying days." if period == "AM" else
                              "Take P85 of window speeds pooled across qualifying nights.")),
    }


def corridor_trace(sid, period):
    # NBE uses link_id; E-ZPass uses sid. The two current ID sets are disjoint.
    if period is None:
        legacy = next(rows("evidence/traffic_speed_corridors.csv", link_id=sid), None)
        if legacy is not None:
            return {"source": "NYC DOT Traffic Speeds", "trace": legacy,
                    "method": "evidence/fdr_history/README.md",
                    "interpretation": "Supplementary NBE corridor times. The geometry_result field "
                                      "records eligibility under this separate FDR protocol."}
    matches = {}
    for label in ([period] if period else READERS):
        result = reader_period(sid, label)
        if result is not None:
            matches[label] = result
    if not matches:
        raise ValueError("Corridor ID absent from the selected E-ZPass period(s)"
                         + ("" if period else " and the supplementary NBE corridor table"))
    return {
        "reader_sid": sid, "periods": matches,
        "interpretation": "A period appears if the raw reader has a disposition in that period. "
                          "An empty member array indicates no admitted edge for this reader; "
                          "window and speed fields are then null. Member entity_id joins the "
                          "model link_id. Eligible members share a corridor estimate. The single_link_match "
                          "flag is an endpoint and length test on each edge. Source paths and modeled links "
                          "clear the specified training-geometry exclusions. Candidate selection used an "
                          "earlier development panel; see review/sprint9_network/calibration_protocol.md.",
    }


def zone_trace(record):
    zid = record["zone_id"]
    return {
        "model": record, "diary_person_trips": list(rows("model/trip_generation.csv", zone_id=zid)),
        "independent_population_estimate_persons": list(rows("evidence/observed_zone_population_ghsl.csv", entity_id=zid)),
        "survey_dining_ends_and_restaurant_permits": list(rows("review/dining_attractions/dining_spatial_47_cells.csv", zone_id=zid)),
        "population_comparison_source": source_record("jrc_ghs_pop_2020"),
        "lineage": "Model population and area-weighted GHS-POP comparison both refer to 2020. "
                   "The Census delivery channels share an enumeration; JRC also uses historical census "
                   "inputs. The employment source in model/zone.csv refers to 2024 primary jobs.",
    }


def link_trace(record):
    lid = record["link_id"]
    compared = []
    for comparison in rows(AGREEMENT):
        if comparison["quantity"] in {"network_lanes", "network_free_speed", "network_capacity", "link_volume", "congestion_speed"}:
            observations = list(rows(comparison["observed_file"], entity_id=lid))
            if observations:
                source = comparison["evidence_source"]
                compared.append({"quantity": comparison["quantity"], "source": source,
                                 "table": comparison["observed_file"], "observations": observations,
                                 "source_record": source_record(source),
                                 "quality_limit": comparison["quality_limit"] or comparison["note"]})
    return {
        "model": record, "am_assignment": list(rows("model/link_flow.csv", link_id=lid, period="AM")),
        "submitted_observation_rows": compared,
        "state_aadt_sections": list(rows("evidence/s6_volume/macro_section_crosswalk.csv", entity_id=lid)),
        "evidence": {
            "mapped_directional_lanes": list(rows("evidence/observed_directional_lanes_extended.csv", entity_id=lid)),
            "immutable_lane_version_crosscheck": list(rows("evidence/observed_directional_lanes_static_block.csv", entity_id=lid)),
            "dated_2025_island_lanes": list(rows("evidence/archived_island_observed_lanes.csv", entity_id=lid)),
            "october9_reader_speed_kph": list(rows("evidence/midtown_ezpass_observed_link_speed.csv", entity_id=lid)),
            "posted_speed_screen": list(rows("evidence/posted_speed_link_matches.csv", link_id=lid)),
        },
        "interpretation": "submitted_observation_rows lists matches in the declared comparisons; "
                          "an empty list means there is no direct scored observation for this link. "
                          "The evidence object also contains supplementary and historical screens. "
                          "Posted limits, operating speeds, annual all-vehicle counts and assigned AM "
                          "household veh/h have distinct units or scopes. In the state AADT crosswalk, "
                          "a derived N represents a section not marked Y and split 0.5/0.5 by assumption.",
    }


def trace(kind, ids, period=None):
    if len(ids) != (2 if kind == "od" else 1):
        raise ValueError("Supply an origin and destination for od, or one ID for other lookups.")
    if period is not None and (kind != "corridor" or period not in READERS):
        raise ValueError("Use --period AM or night for E-ZPass corridor lookups.")
    if kind == "od":
        return od_trace(ids)
    if kind == "corridor":
        return corridor_trace(ids[0], period)
    table, key = {"zone": ("model/zone.csv", "zone_id"), "link": ("model/link.csv", "link_id")}[kind]
    record = next(rows(table, **{key: ids[0]}), None)
    if record is None:
        raise ValueError("ID not found in " + table)
    record.pop("geometry", None)
    return zone_trace(record) if kind == "zone" else link_trace(record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("zone", "link", "od", "corridor"))
    parser.add_argument("ids", nargs="+")
    parser.add_argument("--period", choices=tuple(READERS), help="Select an E-ZPass period.")
    args = parser.parse_args()
    try:
        print(json.dumps(trace(args.kind, args.ids, args.period), indent=2, ensure_ascii=False))
    except ValueError as exc:
        parser.error(str(exc))

