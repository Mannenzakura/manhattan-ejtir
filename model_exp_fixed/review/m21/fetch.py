from pathlib import Path
from urllib.request import ProxyHandler,build_opener,Request
from urllib.parse import urlencode
import os,csv,json,hashlib
from datetime import datetime,timezone
from io import StringIO
from concurrent.futures import ThreadPoolExecutor
D=Path(__file__).parent
proxy=os.environ.get("OPENCITY_PUBLIC_PROXY")
op=build_opener(ProxyHandler({"https":proxy,"http":proxy})) if proxy else build_opener()
def get(key,url):
    def fetch():
        with op.open(Request(url,headers={"User-Agent":"SZU OpenCity public data research"}),timeout=45) as r:return r.read()
    body=fetch();repeat=fetch()
    if body!=repeat:raise ValueError(key+" publisher responses differ")
    (D/key).write_bytes(body)
    m={"url":url,"sha256":hashlib.sha256(body).hexdigest(),"repeat_sha256":hashlib.sha256(repeat).hexdigest(),"bytes":len(body),"retrieved_utc":datetime.now(timezone.utc).isoformat()}
    (D/(key+".receipt.json")).write_text(json.dumps(m,indent=2)+"\n")
    return body
def query(key,table,q):
    return list(csv.DictReader(StringIO(get(key,"https://data.ny.gov/resource/"+table+".csv?"+urlencode(q)).decode("utf8"))))
if __name__=="__main__":
    sel="valid_from,valid_to,route_id,route_short_name,stop_id,stop_name,direction_id,direction,revenue_stop,timepoint,boarding,alighting,latitude,longitude,bundle"
    cond="bundle='2024Sep' AND latitude between 40.710 AND 40.730 AND longitude between -73.990 AND -73.964"
    rows=query("near_stops.csv","2ucp-7wg5",{"$select":sel,"$where":cond,"$order":"route_id,direction_id,stop_id,valid_from,valid_to","$limit":"10000"})
    counts=query("near_stops_count.csv","2ucp-7wg5",{"$select":"count(*) as n","$where":cond})
    assert int(counts[0]['n'])==len(rows)
    print(len(rows),rows[0])
