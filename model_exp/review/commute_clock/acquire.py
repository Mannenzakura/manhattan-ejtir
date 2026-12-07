"""Fetch two public count/commute controls twice. Preserve the original response and URL."""
import csv
import hashlib
import io
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler
import os
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
ACS = "https://api.censusreporter.org/1.0/data/show/acs2024_1yr?table_ids=B08301&geo_ids=05000US36061"
query = {
    "$select": "date,facility_id,direction,hour,vehicle_class_description,sum(traffic_count) as vehicles",
    "$where": "date >= '2024-10-01T00:00:00' AND date < '2024-11-01T00:00:00' AND facility_id in ('27','28') AND vehicle_class=31",
    "$group": "date,facility_id,direction,hour,vehicle_class_description",
    "$order": "date,facility_id,direction,hour,vehicle_class_description",
    "$limit": "10000"
}
MTA = "https://data.ny.gov/resource/ebfx-2m7v.csv?" + urlencode(query)
def fetch(url):
    proxy=os.environ.get("OPENCITY_PUBLIC_PROXY")
    opener=build_opener(ProxyHandler({"https":proxy,"http":proxy})) if proxy else build_opener()
    with opener.open(Request(url,headers={"User-Agent":"SZU-OpenCity public data audit"}),timeout=35) as response:
        return response.read(),response.status
def main():
    for sid,name,url in [("acs2024_resident_commute","acs2024_commute.json",ACS),("mta_oct24_tunnel_hours","mta_oct24_tunnel_hours.csv",MTA)]:
        path=HERE/name
        if not path.is_file():
            cached=HERE.parents[1]/"iteration2/demand/acs2024_commute.json"
            if sid.startswith("acs") and cached.is_file():
                data=cached.read_bytes()
            else:
                data,_=fetch(url)
            if sid.startswith("acs"):
                assert json.loads(data)["release"]["id"]=="acs2024_1yr"
            else:
                rows=list(csv.DictReader(io.StringIO(data.decode())))
                assert 0<len(rows)<=31*2*2*24 and {r["facility_id"] for r in rows}=={"27","28"}
            path.write_bytes(data)
        data=path.read_bytes()
        check,status=fetch(url)
        sha=lambda d:hashlib.sha256(d).hexdigest()
        if check!=data:raise ValueError("Source refetch differs: "+sid)
        info={"source":sid,"filename":name,"url":url,"sha256":sha(data),"bytes":len(data),"checked_utc":datetime.now(timezone.utc).isoformat(),"http_status":status}
        (HERE/(sid+"_receipt.json")).write_text(json.dumps(info,indent=2)+"\n",encoding="utf8")
        print(sid,len(data),sha(data),flush=True)
if __name__=="__main__":
    main()
