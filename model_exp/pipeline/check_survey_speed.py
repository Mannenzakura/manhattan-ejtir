"""Test each of seven prospectively fixed directed links against the 2016 survey edit and geometry."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET
from pyproj import Transformer
from shapely import from_wkt
from shapely.geometry import LineString
from shapely.ops import transform
from check_posted_speed import vector_at,standard_name

TARGET={"2070":167922070,"2262":5672036,"2555":5672036,"14609":5672991,"14610":5672991,"14611":5672991,"14612":5672991}
SOURCE_ID="osm_hour_35137_speed_survey"

def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def write(path,records):
    with path.open("w",encoding="utf8",newline="") as f:
        wr=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n");wr.writeheader();wr.writerows(records)
def run(city,out,raw=None):
    layers={r["source"]:r for r in json.loads((city/"connection_manifest.json").read_bytes())["layers"]}
    data=raw or city/"pipeline/params/posted_speed_versions/dated_survey"
    selection=data/"selection.json"
    edit=raw/"replication_35137.osc.gz" if raw else city/layers[SOURCE_ID]["carried_as"]
    replica="f26ee66d2016aa2dfc536ca87be1f0d208c8ad757a3c4ca37de8076e3fa39094"
    if digest(edit)!=replica:raise ValueError("Changed static history archive")
    params=city/"pipeline/params/posted_speed_versions"
    selected=json.loads(selection.read_bytes())
    xy={};wk={};ids={}
    for r in json.loads((data/"portable_node_receipts.json").read_bytes()):
        path=data/r["name"]
        if digest(path)!=r["sha256"] or r["repeat_sha256"]!=r["sha256"]:raise ValueError("Historical node checksum mismatch")
        node=json.loads(path.read_bytes())["elements"][0]
        nk=(str(node["id"]),int(node["version"]));xy[nk]=node
        ids[nk]=r
    with gzip.open(edit,"rb") as stream:xml=ET.parse(stream).getroot()
    if xml.tag!="osmChange":raise ValueError("Expected original OSM change file")
    meta=json.loads((params/"changeset_42166412.json").read_bytes())["changeset"]
    if meta["open"] or "survey" not in meta["tags"]["source"].lower() or "mapillary" not in meta["tags"]["source"].lower() or "maxspeed" not in meta["tags"]["comment"].lower():
        raise ValueError("No closed changeset with explicit survey source")
    project=Transformer.from_crs(4326,32618,always_xy=True).transform
    for wid,info in selected["ways"].items():
        w=xml.findall('.//way[@id="'+wid+'"][@changeset="42166412"]')
        if len(w)!=1:raise ValueError("Missing or repeated target historical way")
        w=w[0];v=info["version"];ts=w.get("timestamp")
        if w.get("version")!=str(v) or ts!=info["timestamp"] or w.get("changeset")!="42166412":raise ValueError("Way version mismatch")
        after=json.loads((params/f"way_{wid}_{v}.json").read_bytes())["elements"][0]
        before=json.loads((params/f"way_{wid}_{v-1}.json").read_bytes())["elements"][0]
        ref=[n.get("ref") for n in w.findall("nd")]
        tags={t.get("k"):t.get("v") for t in w.findall("tag")}
        if after["id"]!=int(wid) or after["version"]!=v or after["changeset"]!=42166412 or [str(n) for n in after["nodes"]]!=ref or tags!=after["tags"] or before["id"]!=int(wid) or "maxspeed" in before.get("tags",{}):raise ValueError("Historical way/change disagreement")
        if tags.get("maxspeed")!="25 mph" or any(t.startswith(("maxspeed:conditional","maxspeed:forward","maxspeed:backward","maxspeed:lanes")) for t in tags):raise ValueError("Speed or directional/conditional restriction changed")
        points=[]
        for n in ref:
            version=selected["selected_node_versions"][n+"@"+ts];node=xy[n,version]
            status=ids[n,version]
            if node["timestamp"]>ts or not node.get("visible",True) or status["next_status"] not in [200,404] or (status["next_status"]==200 and str(status["next_time"])[:19]<=ts[:19]):raise ValueError("Node version not valid at street survey edit")
            points.append((node["lon"],node["lat"]))
        wk[int(wid)]=(tags,v,transform(project,LineString(points)))
    link=city/"model/link.csv";op=open
    if not link.exists():link=link.with_suffix(".csv.gz");op=gzip.open
    with op(link,"rt",encoding="utf-8-sig",newline="") as f:
        roads={r["link_id"]:r for r in csv.DictReader(f) if r["link_id"] in TARGET}
    if roads.keys()!=TARGET.keys():raise ValueError("Candidate link identifiers changed")
    records=[]
    for lid,wid in TARGET.items():
        r=roads[lid];t,ver,line=wk[wid];geom=transform(project,from_wkt(r["geometry"]))
        if not r["free_speed_source"].startswith("LION_posted;") or standard_name(r["street"])!=standard_name(t["name"]):raise ValueError("Unmatched model posted street")
        n=math.ceil(geom.length/5)+1;dist=[];angles=[]
        for i in range(n):
            d=i*geom.length/(n-1);pt=geom.interpolate(d);dist.append(pt.distance(line))
            ax,ay=vector_at(geom,d);bx,by=vector_at(line,line.project(pt));cos=ax*bx+ay*by
            if t.get("oneway","no")=="-1":cos=-cos
            elif t.get("oneway","no")=="no":cos=abs(cos)
            angles.append(math.degrees(math.acos(max(-1.,min(1.,cos)))))
        good=[d<=6 and a<=25 for d,a in zip(dist,angles)];coverage=sum(good)/len(good)
        passed=coverage>=.9 and good[0] and good[-1]
        records.append(dict(link_id=lid,segment_id=r["segment_id"],street=r["street"],way=wid,way_version=ver,
            points=n,coverage=coverage,both_ends_pass=bool(good[0] and good[-1]),max_separation_m=max(dist),max_heading_deg=max(angles),
            osm_posted_mph=25,lion_posted_mph=float(r["posted_or_imputed_mph"]),historical_geometry_pass=passed))
    out.mkdir(exist_ok=True,parents=True);write(out/"survey_2016_posted_limits.csv",records)
    keep=[r for r in records if r["historical_geometry_pass"]]
    stats={"fixed_links":len(records),"historical_geometry_supported_links":len(keep),"historical_geometry_supported_segments":len({r["segment_id"] for r in keep}),"historical_geometry_supported_ways":len({r["way"] for r in keep}),"node_versions_in_2016_trace":len(xy),"hourly_sequence":35137,"survey_changeset_42166412_ways_in_hour":len(xml.findall('.//way[@changeset="42166412"]')),"matching_limit_supported_links":sum(r["lion_posted_mph"]==r["osm_posted_mph"] for r in keep),"all_fixed_results":{r["link_id"]:r["historical_geometry_pass"] for r in records},"survey_utc":list(sorted({i["timestamp"] for i in selected["ways"].values()})),"hourly_archive_sha256":replica,"limits":"Historical 2016 posted limits as input-proxy evidence; seven prospectively fixed matches from prior snapshot. Operating free speed and current legal limits are unmeasured."}
    (out/"survey_2016_posted_limits.json").write_text(json.dumps(stats,indent=2,sort_keys=True)+"\n",encoding="utf8",newline="\n")
    return stats

def annotate(city,stats):
    path=city/"evidence_matrix.csv";tab=read(path);row=[r for r in tab if r["quantity"]=="network_free_speed"]
    if len(row)!=1 or row[0]["primary_source"]!="nyc_lion":raise ValueError("Unexpected speed evidence setup")
    n=stats["historical_geometry_supported_links"];s=stats["historical_geometry_supported_segments"]
    if n==0:raise ValueError("No independently supported geometry; do not register")
    row[0].update(secondary_source=SOURCE_ID,secondary_family="road_map",held_out="False",evidence_role="construction",corroboration="not_tested",observation_method="Posted-limit inventory proxy. Independent historical OSM survey edit and versioned nodes compared with the same directed model streets.",
      note=f"Of 7 previously selected directed links (5 physical segments), {n} have matching geometry in the original 2016 survey edit, representing {s} physical segments. {stats['matching_limit_supported_links']} agree at 25 mph. The closed changeset and versioned geometry are separately reproducible. Legal limits are contextual evidence for the model input; no operating-speed V.")
    write(path,tab)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--bundle",type=Path,required=True);p.add_argument("--raw",type=Path);p.add_argument("--out",type=Path);p.add_argument("--annotate",action="store_true")
    a=p.parse_args();v=run(a.bundle,a.out or a.bundle/"evidence",a.raw)
    if a.annotate:annotate(a.bundle,v)
    print(json.dumps(v))
