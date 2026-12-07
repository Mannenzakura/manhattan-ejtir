"""Regenerate independent observations and conditional diagnostics from packaged sources."""
from collections import Counter,defaultdict
import csv
from datetime import date
import gzip
import json
import math
from pathlib import Path
import re
from statistics import mean
from xml.etree import ElementTree


def read(path):
    with (gzip.open if path.suffix==".gz" else open)(path,"rt",encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def write(path,fields,items):
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields,lineterminator="\n",extrasaction="ignore")
        w.writeheader()
        w.writerows(items)


def xy(lon,lat):
    return ((float(lon)+74)*84280,(float(lat)-40.75)*111100)


def distance(a,b):
    return math.hypot(a[0]-b[0],a[1]-b[1])


def projection(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    scale=dx*dx+dy*dy
    t=min(1,max(0,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/scale)) if scale else 0
    return distance(p,(a[0]+t*dx,a[1]+t*dy))


def canon(s):
    s=re.sub(r"(\d+)(st|nd|rd|th)\b",r"\1",s.lower())
    return " ".join({"w":"west","e":"east","st":"street","av":"avenue","ave":"avenue","rd":"road",
                     "blvd":"boulevard","sixth":"6","fifth":"5","seventh":"7","eighth":"8","ninth":"9"}.get(k,k)
                    for k in re.findall(r"[a-z0-9]+",s))


def geom(link):
    coords=re.findall(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", link["geometry"])
    return [(float(a),float(b)) for a,b in coords]


def bearing(a,b):
    return math.degrees(math.atan2(b[0]-a[0],b[1]-a[1]))%360


def angle(a,b):
    return abs((a-b+180)%360-180)


def samples(line):
    pairs=[(a,b,distance(a,b)) for a,b in zip(line,line[1:]) if distance(a,b)>.01]
    length=sum(d for _,_,d in pairs)
    for frac in [.08,.25,.5,.75,.92]:
        left=frac*length
        for a,b,d in pairs:
            if left<=d:
                yield (a[0]+(b[0]-a[0])*left/d,a[1]+(b[1]-a[1])*left/d),bearing(a,b)
                break
            left-=d


def osm_lane_map(path):
    root=ElementTree.parse(path).getroot()
    b=root.find('bounds')
    bounds={key:float(b.attrib[key]) for key in ('minlon','minlat','maxlon','maxlat')}
    elements=[dict(type='node',id=int(n.attrib['id']),lon=float(n.attrib['lon']),lat=float(n.attrib['lat'])) for n in root.findall('node')]
    for way in root.findall('way'):
        elements.append(dict(type='way',id=int(way.attrib['id']),version=int(way.attrib['version']),
                             nodes=[int(nd.attrib['ref']) for nd in way.findall('nd')],
                             tags={t.attrib['k']:t.attrib['v'] for t in way.findall('tag')}))
    return dict(bounds=bounds,elements=elements)


def lane_checks(doc,links,ev):
    bounds=doc["bounds"]
    inside=lambda p:bounds["minlon"]<=p[0]<=bounds["maxlon"] and bounds["minlat"]<=p[1]<=bounds["maxlat"]
    nodes={e["id"]:xy(e["lon"],e["lat"]) for e in doc["elements"] if e["type"]=="node"}
    segments=defaultdict(list)
    for e in doc["elements"]:
        t=e.get("tags",{})
        if e["type"]!="way" or t.get("oneway")!="yes" or not t.get("lanes","").isdigit() or not t.get("name"): continue
        if t.get("highway") not in {"residential","tertiary","secondary","primary","trunk","unclassified"}:continue
        if any(w in str(t.get(k,"")).lower() for k in ("source:lanes","source") for w in ("lion","nycdot","nyc dot")):continue
        if t.get("access") in {"no","private"} or t.get("motor_vehicle") in {"no","private"}:continue
        if int(t["lanes"])<1:continue
        for na,nb in zip(e["nodes"],e["nodes"][1:]):
            if na not in nodes or nb not in nodes: continue
            a,b=nodes[na],nodes[nb]
            if distance(a,b)<1:continue
            segments[canon(t["name"])].append((a,b,bearing(a,b),int(t["lanes"]),e["id"],e["version"]))
    out=[]
    one_directions=Counter(r["segment_id"] for r in links if r["is_connector"]=="0")
    for r in links:
        if r["lanes_source"] not in {"LION","NYSDOT_RIS"} or r["facility_type"]!="street" or one_directions[r["segment_id"]]!=1: continue
        line=geom(r)
        if len(line)<2 or not all(inside(p) for p in line) or float(r["length_km"])<.02:continue
        seq=[xy(*p) for p in line]
        parts=segments.get(canon(r["street"]),[])
        hits=[]
        for pt,az in samples(seq):
            options=[(lanes,way,ver,projection(pt,a,b)) for a,b,d,lanes,way,ver in parts
                     if angle(d,az)<=20 and projection(pt,a,b)<=10]
            if not options or len({x[0] for x in options})!=1:break
            hits.append(min(options,key=lambda t:t[-1]))
        if len(hits)!=5 or len({h[0] for h in hits})!=1:continue
        out.append(dict(entity_id=r["link_id"],observed_value=hits[0][0],street=r["street"],
                   original_link_id=r["original_link_id"],osm_way_versions=";".join(sorted({f"{h[1]}v{h[2]}" for h in hits})),
                   max_offset_m=round(max(h[3] for h in hits),3),model_lanes=int(float(r["lanes"]))))
    write(ev/"observed_directional_lanes.csv",["entity_id","observed_value","street","original_link_id","osm_way_versions","max_offset_m","model_lanes"],out)
    return out


def signal_checks(links,aps,ev):
    points=[(canon(r["location"]),xy(r["point_x"],r["point_y"]),r["location"]) for r in aps if r["point_x"] and r["point_y"]]
    out=[]
    for r in links:
        if not r["ris_objectid"] or r["facility_type"]!="street" or float(r["directional_lane_equivalent"])!=1.0:continue
        g=geom(r)
        if len(g)<2:continue
        pt=xy(*g[-1])
        matches=[(distance(pt,loc),label) for name,loc,label in points if (" "+canon(r["street"])+" ") in (" "+name+" ") and distance(pt,loc)<=12]
        if not matches:continue
        gap,label=min(matches)
        out.append(dict(link_id=r["link_id"],ris_id=r["ris_objectid"],original_link_id=r["original_link_id"],aps_intersection=label,
             downstream_offset_m=round(gap,2),model_capacity_vph=r["capacity_vph"],nchrp365_table55_scenario_vph=550,
             condition="one through lane, no exclusive left bay, 50% green and 25% non-through turns; signal installation evidenced, phase/turn/bay assumptions"))
    write(ev/"conditional_signal_capacity.csv",["link_id","ris_id","original_link_id","aps_intersection","downstream_offset_m",
          "model_capacity_vph","nchrp365_table55_scenario_vph","condition"],out)
    return out


def survey_check(rows,ev):
    # Keep linked trips only. CMS identifies one linked summary by unlinked_trip == 0.
    by=defaultdict(float);n=Counter()
    for r in rows:
        if r["unlinked_trip"]!="0" or r["day_is_complete"]!="1" or r["trip_survey_complete"]!="1" or r["depart_dow"] not in set("12345"):continue
        if "36061" not in (r["o_county"],r["d_county"]):continue
        try:w=float(r["trip_weight_citywide"]);h=int(r["depart_hour"])
        except ValueError:continue
        if w<=0 or not 0<=h<24:continue
        origin=r["o_county"]=="36061";dest=r["d_county"]=="36061"
        market="internal" if origin and dest else "inbound" if dest else "outbound"
        period="AM" if 7<=h<10 else "MD" if 10<=h<16 else "PM" if 16<=h<19 else "NT"
        key=market,period,r["mode_type"]
        by[key]+=w;n[key]+=1
    fields=["county_od_direction","period_07_10_16_19","cms_mode_type","linked_rows","sum_trip_weight_citywide"]
    write(ev/"cms_resident_context.csv",fields,[dict(zip(fields,[*k,n[k],round(s,8)])) for k,s in sorted(by.items())])
    return sum(n.values())
