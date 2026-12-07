"""Build Manhattan provenance, evidence, independent lane observations and checks.

Portable replay: python pipeline/build_evidence.py --bundle .
"""
import argparse
import csv
from datetime import date
from collections import Counter,defaultdict
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from statistics import mean
import sys

from evidence_observations import read,write,lane_checks,signal_checks,survey_check,geom,angle,bearing,distance,projection,osm_lane_map
from rhts_scope_control import extract as regional_counts, compare as regional_control

CENSUS="U.S. Census Bureau public-use statistical tabulations; Census DS027 copyright policy and product-specific terms"
NYC="NYC Open Data Terms of Use; City of New York / supplying agency attribution; no endorsement or warranty"
NYSDOT="NYSDOT public inventory; see NY.gov terms and agency limitations, acknowledge NYSDOT"
TRB="Transportation Research Board, National Academies; copyright retained, report obtained from publisher archive"
RHTS="NYMTC/NJTPA RHTS Data User's Manual p.2: noncommercial only, preserve copyright, credits and disclaimers; other use requires both publishers' written authorization"
OSM="ODbL 1.0, © OpenStreetMap contributors, https://www.openstreetmap.org/copyright"


def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def put(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def digest(path):
    with path.open("rb") as f:
        h=sha256()
        for chunk in iter(lambda:f.read(2**20),b""):h.update(chunk)
        return h.hexdigest()


def modeldata(bundle,name):
    p=bundle/"model"/(name+".csv")
    return read(p if p.is_file() else p.with_suffix(".csv.gz"))


def run(bundle):
    recipes=load(bundle/"pipeline/params/evidence_source_recipe.json")
    layers={r["source"]:r for r in recipes}
    ev=bundle/"evidence"
    def carried(id):return bundle/layers[id]["carried_as"]
    for r in recipes:
        if "carried_as" in r and digest(bundle/r["carried_as"])!=r["checksum"]:raise ValueError(r["source"])
        if "fetch_record" in r:
            receipt=load(bundle/r["fetch_record"])
            if (receipt.get("checksum") or receipt.get("sha256"))!=r["checksum"]:
                raise ValueError(r["source"])
    links=modeldata(bundle,"link")
    lanes=lane_checks(osm_lane_map((bundle/'pipeline/params/stable_geography/small.osm')),links,ev)
    signals=signal_checks(links,read(carried("nyc_aps")),ev)
    cms_rows=survey_check(read(carried("cms_cms2024_trips")),ev)
    regional_control(bundle/'pipeline/params/rhts_region_counts.csv',ev/'rhts_published_control.csv')
    # County controls bound covered blocks only: keep county/zone populations distinct.
    model_block=read(bundle/"pipeline/params/network_inputs/block_counts.csv.gz")
    represented=Counter()
    for r in model_block:represented[r["block_geoid"][:5]]+=int(r["population"])
    with carried("census_county").open(encoding="latin1",newline="") as f:
        controls=[dict(county=r["STATE"].zfill(2)+r["COUNTY"].zfill(3),county_name=r["CTYNAME"],county_estimatesbase2020=r["ESTIMATESBASE2020"],
                      represented_block_population=represented[r["STATE"].zfill(2)+r["COUNTY"].zfill(3)]) for r in csv.DictReader(f)
                  if r["STATE"].zfill(2)+r["COUNTY"].zfill(3) in represented]
    write(ev/"county_population_scope.csv",["county","county_name","county_estimatesbase2020","represented_block_population"],controls)
    observed=audit_atr(carried("atr_reserved"),links,ev)
    links_path=bundle/'model/link.csv'
    if not links_path.is_file():links_path=links_path.with_suffix('.csv.gz')
    subprocess.run([sys.executable,'-B',str(bundle/'pipeline/check_posted_speed.py'),'--osm',str((bundle/'pipeline/params/stable_geography/small.osm')),
                    '--links',str(links_path),'--out',str(ev)],check=True,stdout=subprocess.DEVNULL)
    posted=load(ev/'posted_speed_link_summary.json')
    posted.pop('road_sha256',None)
    posted['physical_input_fields']=['link_id','segment_id','street','geometry','free_speed_source','posted_or_imputed_mph','free_speed_kph']
    posted['model_fields_sha256']=sha256(json.dumps([[row.get(field,'') for field in posted['physical_input_fields']]
                   for row in sorted(links,key=lambda r:int(r['link_id']))],ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
    put(ev/'posted_speed_link_summary.json',posted)
    posted_inputs=bundle/'pipeline/params/posted_speed_versions'
    subprocess.run([sys.executable,'-B',str(bundle/'pipeline/classify_speed_provenance.py'),'--matches',str(ev/'posted_speed_link_matches.csv'),
                    '--origins',str(posted_inputs/'explicit_speed_edit_origins.csv'),'--sources',str(posted_inputs),'--out',str(ev)],check=True,stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable,'-B',str(bundle/'pipeline/check_probe_corridors.py'),'--model',str(bundle/'model'),
                    '--am',str(carried('nycdot_corridor_am')),'--night',str(carried('nycdot_corridor_night')),
                    '--out',str(ev/'traffic_speed_corridors.csv')],check=True,stdout=subprocess.DEVNULL)
    flow_rows=[row for row in modeldata(bundle,"link_flow") if row['period']=='AM']
    linkflows={r['link_id']:float(r['flow_vph']) for r in flow_rows}
    if len(linkflows)!=len(flow_rows):raise ValueError('Expected one morning assigned flow per directed link')
    compared=[dict(**r,modeled_household_private_auto_vph=linkflows[r['entity_id']]) for r in observed]
    write(ev/'atr_scope_comparison.csv',['entity_id','years','weekdays','observed_all_vehicle_vph','modeled_household_private_auto_vph'],compared)
    values=[];agreement=[]
    agree_fields=["quantity","metric","evidence_source","observed_file","observed_basis","value","note"]
    population_dir=bundle/'pipeline/params/population_external'
    raster_info=load(population_dir/'ghsl_retrieval.json')
    if digest(population_dir/'ghs_pop_2020_manhattan_crop.tif')!=raster_info['crop_sha256']:raise ValueError('GHSL crop changed')
    pixel={r['pixel']:float(r['people']) for r in read(population_dir/'ghsl_crop_cells.csv.gz')}
    covered=defaultdict(list)
    for r in read(population_dir/'ghsl_zone_pixel_fraction.csv.gz'):
        covered[r['zone_id']].append(pixel[r['pixel']]*float(r['fraction_of_pixel_area']))
    pop_obs={k:round(math.fsum(v),8) for k,v in sorted(covered.items())}
    pop_model={r['zone_id']:int(r['population']) for r in modeldata(bundle,'zone')}
    if set(pop_obs)!=set(pop_model):raise ValueError('GHSL coverage or model zones changed')
    write(ev/'observed_zone_population_ghsl.csv',['entity_id','observed_value'],[dict(entity_id=k,observed_value=v) for k,v in pop_obs.items()])
    nmae=sum(abs(v-pop_model[k]) for k,v in pop_obs.items())/sum(pop_obs.values())
    agreement.append(dict(zip(agree_fields,['zone_population','normalised_mae','jrc_ghs_pop_2020','evidence/observed_zone_population_ghsl.csv',
                       'Independent GHS-POP 2020 R2023A raster release; area-overlap sums on all frozen S2 polygons',nmae,
                       'Gridded population model using earlier census controls and built-up data. This diagnoses cross-product agreement, not an independent person enumeration.'])))
    if lanes:
        val=mean(r["model_lanes"]==r["observed_value"] for r in lanes)
        agreement.append(dict(zip(agree_fields,["network_lanes","agreement_rate","geofabrik_ny_261101","evidence/observed_directional_lanes.csv",
              "Mapped independent explicit OSM one-way lane counts in fixed Midtown bbox; 2026 transfer check",val,
              "All qualifying matched links retained. Single subarea; tags can lag/change and agency basemap ancestry cannot be excluded."])))
    def item(q,p,s,method,note,role="construction",held=False,corr="not_tested",derived=False):
        def fam(key):return layers[key]["source_family"] if key else ""
        values.append(dict(quantity=q,primary_source=p,primary_family=fam(p),secondary_source=s,secondary_family=fam(s),
            observation_method=method,evidence_role=role,held_out=held,acquisition_chain="team_acquired" if p else "derived_model",derived=derived,
            confidence="medium" if p else "low",note=note,corroboration=corr))
    item("zone_population","census_tigerweb_2020","jrc_ghs_pop_2020","2020 census blocks joined by internal points; held-out JRC gridded population estimates over all 90 polygons",
         "Census TIGERweb same-source control reproduces all 5,340 assigned block IDs and 90 zone totals from the Esri-distributed Census tables. Only JRC is held out. JRC uses earlier US census sources and is independently produced. County base supplies an additional geographic-scope check.",role='validation',held=True,corr='')
    item("zone_employment","ny_wac_S000_JT01_2024","lodes_od_main","LODES primary-job workplace counts allocated by block point, compared with geography of employment OD",
         "New York and New Jersey WAC are both in manifest. OD and WAC belong to the same producer; primary jobs exclude some employment.")
    item("trip_production","rhts_diary","cms_cms2024_trips","weighted linked trips by diary home/nonhome end; 2024 resident survey contextual check",
         "Annual vintage and resident populations differ; CMS county-direction profile is diagnostic, not an independent model score.")
    item("trip_attraction","rhts_diary","ny_wac_S000_JT01_2024","weighted diary attractions; workplace distribution anchors home-work purposes",
         "WAC measures primary jobs rather than observed all-purpose attractions. Unmapped trips and household endpoints disclosed.")
    item("od_matrix","lodes_od_main","rhts_diary","matched workplace/block destinations and regional diary directional support",
         "LODES and the travel survey construct the model. Supplemental out-of-state OD remains in the same LODES family. No held-out OD claim.")
    for q,description in [("mode_share","mode choice"),("tod_factors","period departure")]:
        item(q,"rhts_diary","cms_cms2024_trips","regional diary plus contextual NYC resident "+description+" profile",
            f"2024 CMS context contains {cms_rows} linked weekday rows. NYC-resident sampling, years and county mapping differ; both surveys share one family.")
    item("network_lanes","nyc_lion","geofabrik_ny_261101","construct from LION. Independently read held-out explicit OSM direction/lanes and match five geometry anchors",
         f"Only OSM is held out for this validation; {sum(x['observed_value']==x['model_lanes'] for x in lanes)}/{len(lanes)} qualifying one-way links agree. NJ geometry and default lanes excluded. There is no predeclared whole-network pass threshold.",
         role="validation",held=True,corr="")
    item("network_free_speed","nyc_lion","geofabrik_ny_261101","posted-limit proxy with inventory imputation; external mapped and source-traced posted-limit check",
         "Only 7/63 spatial matches qualify for independent input corroboration: 5 physical segments, 3 OSM ways, one 2016 changeset citing survey and imagery. All 7 match at 25 mph. Unknown or municipal-source edits were excluded. Legal-limit evidence does not measure operating free speeds; no per-link V.")
    item("network_capacity","nysdot_lhi","trb365","NYSDOT one-way lane inventory / road class and FHWA-based conditional default; independent TRB Table 55 scenario check",
         f"{len(signals)} RIS-matched one-lane street approaches end within 12 m of a documented accessible pedestrian signal on the same named street. TRB scenario assumes no exclusive left bay, 50% green and 25% turns; it is not an observed capacity.")
    item("link_volume","atr_reserved","","all-vehicle counts: complete weekday three-hour blocks, strict ID, direction and positional checks",
         f"{len(observed)} directed links. The model assigns survey private vehicle trips only; contextual all-vehicle totals are not scored as like-for-like absolute errors.",role="validation",held=True)
    item('congestion_speed','nycdot_corridor_am','','aggregate submitted BPR edge times over independently geometry-matched DOT FDR corridors; compare with AM probe travel times',
         'All four directed FDR corridors retained. Three have at least 18/36 valid AM reports; none have adequate night coverage. Vendor corridor IDs and submitted links have different spatial units. No per-link V. See evidence/traffic_speed_corridors.csv.',role='validation',held=True,corr='')
    item("transit_supply","mta_gtfs","mta_oct_schedule","MTA static-feed transfer minima and stations; archived train stop schedules, weekday morning",
         "Both sources are MTA. Filed schedules are planned service, not observed operations or ridership; direct GTFS snapshot is newer than 2024 service.")
    write(bundle/"evidence_matrix.csv",list(values[0]),values)
    write(ev/"evidence_agreement.csv",agree_fields,agreement)
    submission_ids=re.findall(r"^submission_id:\s*([\w.-]+)\s*$",(bundle/"city.yaml").read_text(encoding="utf-8"),flags=re.MULTILINE)
    if len(submission_ids)!=1: raise ValueError("Expected exactly one submission_id in city.yaml")
    put(bundle/"connection_manifest.json",dict(submission_id=submission_ids[0],team_id="SZU",kit_version="4.0.3",city="Manhattan",
         note="Frozen Manhattan S2 model; acquisition descriptions distinguish observed data from regional parameters. Inputs of the same origin never imply independent publishers.",layers=recipes))
    print(json.dumps(dict(observed_lanes=len(lanes),conditioned_capacity_approaches=len(signals),cms_linked_weekday_rows=cms_rows,atr_context_links=len(observed))))


def audit_atr(path,links,ev):
    # New York Long Island state plane (EPSG:2263), in US survey feet, GRS80. Model geometries in lon/lat.
    a=6378137.;flattening=1/298.257222101;e=math.sqrt(2*flattening-flattening**2)
    def mt(deg):
        phi=math.radians(deg);s=math.sin(phi)
        return math.cos(phi)/math.sqrt(1-e*e*s*s),math.tan(math.pi/4-phi/2)/((1-e*s)/(1+e*s))**(e/2)
    m1,t1=mt(40+40/60);m2,t2=mt(41+2/60);n=math.log(m1/m2)/math.log(t1/t2);f=m1/(n*t1**n)
    r0=a*f*mt(40+10/60)[1]**n
    def feet(coord):
        lon,lat=coord;rho=a*f*mt(lat)[1]**n;theta=n*math.radians(lon+74);usft=1200/3937
        return (300000+rho*math.sin(theta))/usft,(r0-rho*math.cos(theta))/usft
    head={"NB":0,"EB":90,"SB":180,"WB":270}
    groups=defaultdict(list)
    for r in read(path):
        day=date(int(r["yr"]),int(r["m"]),int(r["d"]))
        if day.weekday()>=5 or r["direction"] not in head:continue
        groups[(r["segmentid"].zfill(7),r["direction"],day,r["requestid"])].append(r)
    network=defaultdict(list)
    for r in links:
        if r["is_connector"]=="0" and r["segment_id"]:network[r["segment_id"].zfill(7)].append(r)
    daily=defaultdict(list)
    for (sid,ori,day,request),records in groups.items():
        cells={(int(r["hh"]),int(r["mm"])) for r in records}
        if len(records)!=12 or cells!={(h,m) for h in (7,8,9) for m in (0,15,30,45)}:continue
        if any(float(r["vol"])<0 for r in records):continue
        points={r["wktgeom"] for r in records}
        if not all(re.fullmatch(r"POINT\s*\(([0-9.]+) ([0-9.]+)\)",pt) for pt in points):continue
        points=[tuple(map(float,re.findall(r"[0-9.]+",pt))) for pt in points]
        ids=[]
        for link in network.get(sid,[]):
            coords=[feet(c) for c in geom(link)]
            if len(coords)<2 or angle(head[ori],bearing(coords[0],coords[-1]))>35:continue
            if max(min(projection(pt,a,b) for a,b in zip(coords,coords[1:])) for pt in points)>65.617:continue
            ids.append(link["link_id"])
        if len(ids)==1:daily[(ids[0],day)].append(sum(float(r["vol"]) for r in records)/3)
    years=defaultdict(list)
    for (key,day),values in daily.items():years[(key,day.year)].append(mean(values))
    vals=defaultdict(list)
    for (key,year),values in years.items():vals[key].append((year,len(values),mean(values)))
    field=["entity_id","observed_all_vehicle_vph","years","weekdays"]
    out=[dict(zip(field,[k,round(mean(x[2] for x in v),8),";".join(str(x[0]) for x in sorted(v)),sum(x[1] for x in v)])) for k,v in sorted(vals.items())]
    write(ev/"atr_all_vehicle_scope_check.csv",field,out)
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",type=Path,required=True)
    args=parser.parse_args();bundle=args.bundle.resolve()
    subprocess.run([sys.executable,'-B',str(bundle/'pipeline/static_geography.py'),'--city',str(bundle)],check=True)
    run(bundle)
    subprocess.run([sys.executable,'-B',str(bundle/'pipeline/check_survey_speed.py'),'--bundle',str(bundle),'--annotate'],check=True)
    subprocess.run([sys.executable,'-B',str(bundle/'pipeline/check_od_scope.py'),'--bundle',str(bundle),'--annotate'],check=True)
    subprocess.run([sys.executable,'-B',str(bundle/'pipeline/check_establishments.py'),'--bundle',str(bundle),'--annotate'],check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/midtown_speeds.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/capacity_transfer.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/extended_lane_validation.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/archive_lane_validation.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/replication_lane_validation.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/dated_lane_lineage.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/five_day_speeds.py'), '--bundle', str(bundle)], check=True)

    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/commute_and_clock.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/demand_controls.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/trmg2_speed.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/qmt_volume.py'), '--bundle', str(bundle)], check=True)

    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/tract_check.py'), '--bundle', str(bundle), '--annotate'], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/lodes_area.py'), '--bundle', str(bundle), '--annotate'], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/transit_prior.py'), '--bundle', str(bundle)], check=True)

    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/history_validation.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/sbo_observations.py'), '--bundle', str(bundle)], check=True)

    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/night_validation.py'), '--city', str(bundle), '--install'], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/s3_dotspeed.py'), '--bundle', str(bundle)], check=True)

    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/postal_evidence.py'), '--city', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/flow_validation.py'), '--bundle', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/sprint3_annotations.py'), str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/stable_lanes.py'), '--bundle', str(bundle)], check=True)
    # Ship identical manifest bytes when evidence is rebuilt on Windows or Unix.
    manifest_path = bundle / "connection_manifest.json"
    manifest_text = manifest_path.read_text(encoding="utf-8")
    manifest_path.write_text(manifest_text, encoding="utf-8", newline="\n")
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/land_evidence.py'), str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/s4_counts.py'), '--city', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/s4_crosscheck.py'), '--city', str(bundle)], check=True)
    subprocess.run([sys.executable, '-B', str(bundle/'pipeline/release_controls.py'), str(bundle)], check=True)
