"""Expected waiting of a passenger arriving uniformly from 08:00 to 09:00 EDT.

The source contains a 25-minute look-ahead beyond the hour. If the first following
departure is absent, leave that state to the published frequency fallback.
"""
from collections import defaultdict
import csv
from datetime import datetime
import hashlib
from pathlib import Path

SCHEDULE_NAME="bd22ddb8f4116cc8_all_stops_2024-10-09.csv"
PIN="bd22ddb8f4116cc86706507d6a0bada179d7b319630c20116177aeae4896713a"
BEGIN=8*3600
END=9*3600


def expected_platform_waits(raw_path, keys):
    raw_path=Path(raw_path)
    with raw_path.open("rb") as source:
        if hashlib.file_digest(source,"sha256").hexdigest()!=PIN:
            raise ValueError("Unexpected historical MTA scheduled-stop archive")
    schedules=defaultdict(dict)
    with raw_path.open(encoding="utf-8-sig",newline="") as inp:
        for r in csv.DictReader(inp):
            k=(r["trip_line"],r["direction"],r["gtfs_stop_id"])
            if k not in keys or r["revenue_service"]!="1" or not r["departure_time"]:
                continue
            stamp=datetime.fromisoformat(r["departure_time"])
            if stamp.date().isoformat()!="2024-10-09":raise ValueError("Invalid schedule date")
            sec=stamp.hour*3600+stamp.minute*60+stamp.second
            if sec<BEGIN:continue
            schedules[k][r["train_id"],r["stop_order"]]=sec
    waits={}
    for k,states in schedules.items():
        times=sorted(set(states.values()))
        if not any(BEGIN<=x<END for x in times) or times[-1]<END:
            continue
        start=BEGIN
        area=0
        for dep in times:
            stop=min(END,dep)
            area+=(stop-start)*(dep-(start+stop)/2)
            start=stop
            if start==END:break
        waits[k]=area/(END-BEGIN)/60
    return waits
