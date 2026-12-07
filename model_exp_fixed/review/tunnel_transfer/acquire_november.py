"""Refetch a sorted, public, original November hourly toll-count extract twice and verify its bytes."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
QUERY = {
    "$select":"date,facility_id,direction,hour,vehicle_class_description,sum(traffic_count) as vehicles",
    "$where":"date >= '2024-11-01T00:00:00' AND date < '2024-12-01T00:00:00' AND facility_id in ('27','28') AND vehicle_class=31",
    "$group":"date,facility_id,direction,hour,vehicle_class_description",
    "$order":"date,facility_id,direction,hour,vehicle_class_description",
    "$limit":"10000"
}
URL = "https://data.ny.gov/resource/ebfx-2m7v.csv?" + urlencode(QUERY)


def main():
    proxy = os.environ.get("OPENCITY_PUBLIC_PROXY")
    opener = build_opener(ProxyHandler({"https":proxy,"http":proxy})) if proxy else build_opener()
    def fetch():
        with opener.open(Request(URL,headers={"User-Agent":"SZU-OpenCity public data audit"}),timeout=40) as r:
            return r.read(),r.status
    first, status = fetch()
    second, check_status = fetch()
    assert first == second and status == check_status == 200
    rows = list(csv.DictReader(io.StringIO(first.decode("utf8"))))
    assert 0 < len(rows) < int(QUERY["$limit"])
    assert set(r["facility_id"] for r in rows) == {"27","28"}
    dest = ROOT / "mta_nov24_tunnel_hours.csv"
    if dest.is_file() and dest.read_bytes() != first:
        raise ValueError("Original changed; preserve prior snapshot and investigate before replacement")
    dest.write_bytes(first)
    receipt = dict(source="mta_nov24_tunnel_hours", url=URL, query=QUERY,
                   filename=dest.name,sha256=hashlib.sha256(first).hexdigest(), bytes=len(first), rows=len(rows),
                   checked_utc=datetime.now(timezone.utc).isoformat(),http_status=status,repeat_http_status=check_status,
                   identical_refetch=True, coverage="MTA facilities 27 and 28, November 2024; vehicle class 31, two-axle passenger car; local civil hour",
                   publisher="New York State Metropolitan Transportation Authority via NY Open Data",
                   license="Open NY Terms of Use; catalog has no dataset-specific license field",catalog_url="https://data.ny.gov/d/ebfx-2m7v",
                   terms_url="https://data.ny.gov/dataset/OPEN-NY-Terms-Of-Use/77gx-ii52")
    (ROOT/"mta_nov24_tunnel_hours_receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf8")
    print(receipt["rows"],receipt["sha256"],flush=True)


if __name__ == "__main__":
    main()
