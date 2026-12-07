"""Recover the ordinary traffic direction opposite a one-direction shared bicycle marking."""
from collections import defaultdict
import re

import pandas as pd


def ordinary_directions(bike, walk, vehicle_path):
    vehicle = pd.read_csv(vehicle_path, dtype=str, keep_default_na=False)
    inventory = defaultdict(set)
    for row in vehicle.itertuples():
        if row.facility_type == "street" and row.source_traffic_direction == "T":
            inventory[row.segment_id].add((row.from_node_id, row.to_node_id))
    markings = {}
    for key, rows in bike.groupby("segmentid"):
        if not rows.bike_facility.eq("Shared").all() or not rows.geometry_validated_lion_ends.eq(1).all():
            continue
        streets = set(rows.street)
        if len(streets) != 1 or re.search(r"\b(BRIDGE|DRIVE|DR|RAMP|HIGHWAY|EXPRESSWAY|PARKWAY|TUNNEL|PLAZA)\b", next(iter(streets)), re.I):
            continue
        pairs = set(zip(rows.from_node_id, rows.to_node_id))
        if len(pairs) == 1:
            markings[str(key).lstrip("0")] = pairs.pop()
    accepted = {}
    for row in walk.loc[~walk.SegmentID.duplicated(keep=False)].itertuples():
        marked = markings.get(row.SegmentID.lstrip("0"))
        if marked is None or row.RW_TYPE != "1" or row.TrafDir != "T" or row.NonPed:
            continue
        ends = ("lion_" + row.u, "lion_" + row.v)
        if row.u == row.v or not all(x.endswith("_M") for x in ends) or set(marked) != set(ends):
            continue
        tail, head = row.u.split("_")[0], row.v.split("_")[0]
        if {(tail, head), (head, tail)} != inventory[row.SegmentID]:
            continue
        accepted[row.SegmentID] = marked[::-1]
    return accepted
