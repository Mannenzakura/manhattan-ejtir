"""Fetch the frozen study's separate street/date blocks; retain exact source bytes and independent counts."""
import argparse,csv,hashlib,io,json
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import ProxyHandler,Request,build_opener
from time import sleep

HERE=Path(__file__).resolve().parent
SETS={"train":(["2024-10-02","2024-10-16"],["23rd","34th","42nd"]),
      "test":(["2024-11-06","2024-11-13"],["49th","57th"])}


def get(path,url,opener):
    receipt=path.with_suffix(path.suffix+".json")
    if receipt.is_file() and path.is_file():
        info=json.loads(receipt.read_bytes()); assert info["url"]==url and hashlib.sha256(path.read_bytes()).hexdigest()==info["sha256"]
        return path.read_bytes()
    for attempt in range(3):
        try:
            with opener.open(Request(url,headers={"User-Agent":"SZU OpenCity reproducible traffic research"}),timeout=32) as response:
                raw=response.read()
                meta={"url":url,"final_url":response.geturl(),"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"status":response.status,
                      "fetched_utc":datetime.now(timezone.utc).isoformat()}
            break
        except OSError:
            if attempt==2: raise
            sleep(1+attempt)
    path.write_bytes(raw);receipt.write_text(json.dumps(meta,indent=2)+"\n",encoding="utf8"); return raw


def fetch(role,opener):
    out=HERE/"raw"/role;out.mkdir(parents=True,exist_ok=True)
    days,streets=SETS[role]
    for day in days:
        street=" OR ".join("starts_with(link_name,'"+p+" ')" for p in streets)
        where=f"borough='Manhattan' AND ({street}) AND median_calculation_timestamp >= '{day}T07:00:00' AND median_calculation_timestamp < '{day}T10:00:00'"
        root="https://data.cityofnewyork.us/resource/7ank-n7rd"
        count=int(json.loads(get(out/(day+".count"),root+".json?"+urlencode({"$where":where,"$select":"count(*) as n"}),opener))[0]["n"])
        if not 0<count<50000: raise ValueError((day,count))
        data=get(out/(day+".csv"),root+".csv?"+urlencode({"$where":where,"$order":"median_calculation_timestamp,sid,link_name,median_tt_sec,n_samples","$limit":50000}),opener)
        n=sum(1 for _ in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        if n!=count:raise ValueError((day,n,count))
        print(day,n,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("role",choices=SETS);parser.add_argument("--proxy")
    args=parser.parse_args();fetch(args.role,build_opener(ProxyHandler({"https":args.proxy,"http":args.proxy})) if args.proxy else build_opener())
