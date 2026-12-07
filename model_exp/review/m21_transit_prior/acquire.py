"""Retrieve unmodified publisher bytes twice, with the scorer's HTTP identity."""
import csv,datetime,hashlib,io,json,os,sys,urllib.parse,urllib.request
from pathlib import Path
P=Path(__file__).resolve().parent
pin="dcf9a5af2e25bf90243b5f6d03f81a3574e280b3"
urls={"bus_speeds.csv":f"https://github.com/Triangle-Modeling-and-Analytics/TRMG2/raw/{pin}/master/networks/bus_speeds.csv"}
cols="year,month,day_of_week,hour_of_day,route_id,direction,route_type,stop_order,timepoint_stop_id,next_timepoint_stop_id,road_distance,average_travel_time,average_road_speed,bus_trip_count"
where="route_id='M21' AND year=2024 AND month in (10,11) AND day_of_week='Wednesday' AND hour_of_day=8"
api="https://data.ny.gov/resource/58t6-89vi.csv?"
urls["mta_period.csv"]=api+urllib.parse.urlencode({"$select":cols,"$where":where,"$order":"month,direction,stop_order,timepoint_stop_id,next_timepoint_stop_id,route_type","$limit":10000})
urls["mta_count.csv"]=api+urllib.parse.urlencode({"$select":"count(*) as n","$where":where})
def fetch(url):
    op=urllib.request.build_opener()
    req=urllib.request.Request(url,headers={"User-Agent":"OpenCity/1.0"})
    with op.open(req,timeout=50) as f:return f.read(),f.geturl()
def main(out):
    out.mkdir(exist_ok=True,parents=True)
    receipt={}
    for name,url in urls.items():
        b,u=fetch(url);t=datetime.datetime.now(datetime.timezone.utc).isoformat();c,v=fetch(url);assert b==c and u==v
        (out/name).write_bytes(b)
        receipt[name]=dict(url=url,final_url=u,sha256=hashlib.sha256(b).hexdigest(),repeat_sha256=hashlib.sha256(c).hexdigest(),bytes=len(b),fetched_utc=t,repeat_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    rows=list(csv.DictReader((out/'mta_period.csv').open(encoding='utf8')))
    assert len(rows)==int(next(csv.DictReader((out/'mta_count.csv').open(encoding='utf8')))['n']) and rows
    (out/'receipts.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    print({n:(v['bytes'],v['sha256']) for n,v in receipt.items()})
if __name__=='__main__':main(Path(sys.argv[1]) if len(sys.argv)>1 else P/'raw')

