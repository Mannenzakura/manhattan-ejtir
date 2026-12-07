"""Compare home-based work mode shares with ACS workers by residential tract."""
import argparse,csv,io,json,zipfile,hashlib
from collections import Counter,defaultdict
from pathlib import Path
from math import sqrt
import s2cell

GROUPS=("public_transit","walk_bike","remaining_modes")
LINES=((10,), (18,19), (2,16,17,20))


def skim(path):
    with path.open(encoding="utf8",newline="") as src:yield from csv.DictReader(src)


def write(path,rows):
    with path.open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)


def legacy(files):
    with files["acs2021_b08301_column_lookup"].open(encoding="latin1") as stream:
        header=next(row for row in csv.reader(stream) if row[1]=="B08301" and row[4].isdigit())
    assert int(header[2])==27 and header[5]=="21 CELLS"
    start=int(header[4])-1
    with files["acs2021_ny_tract_geography"].open(encoding="latin1") as stream:
        logrec={r[4]:r[48].split("US")[1] for r in csv.reader(stream) if r[2:4]==["140","00"] and r[9:11]==["36","061"]}
    out={}
    with zipfile.ZipFile(files["acs2021_ny_tract_commute"]) as z:
        for k in ("e","m"):
            mapped={}
            for r in csv.reader(io.TextIOWrapper(z.open(k+"20215ny0027000.txt"),encoding="latin1")):
                if r[5] not in logrec:continue
                assert r[4]=="0027"
                record={j+1:float(v) for j,v in enumerate(r[start:start+21])}
                if min(record.values())<0:raise ValueError("Invalid legacy estimate or MOE")
                mapped[logrec[r[5]]]=record
            assert len(mapped)==len(logrec)==310
            out[k]=mapped
    return out


def current(path):
    result=json.loads(path.read_bytes())["response"]
    assert result["objectId"]=="ACSDT5Y2024.B08301"
    header,*rows=result["data"]
    out={k:{} for k in ("e","m")}
    for vals in rows:
        row=dict(zip(header,vals));tract=row["GEO_ID"].split("US")[1]
        assert tract.startswith("36061")
        for k in ("e","m"):
            data={i:float(row["B08301_%03d%s"%(i,k.upper())]) for i in range(1,22)}
            if min(data.values())<0:raise ValueError("Suppressed unknown estimate")
            out[k][tract]=data
    return out


def token(lat,lon):return "s2:L13:"+s2cell.lat_lon_to_token(float(lat),float(lon),13)


def tv(a,b):
    if min(sum(a),sum(b))<=0:return None
    return sum(abs(x/sum(a)-y/sum(b)) for x,y in zip(a,b))/2


def study(city,output,annotate):
    output.mkdir(parents=True,exist_ok=True)
    recipe=json.loads((city/"pipeline/params/evidence_source_recipe.json").read_bytes())
    ids={"acs2021_ny_tract_commute","acs2021_ny_tract_geography","acs2021_b08301_column_lookup",
         "acs2024_nyc_tract_commute","tiger2020_nycounty_tract_controls","census_tigerweb_2020"}
    files={}
    for r in recipe:
        if r["source"] in ids:
            file=city/r["carried_as"];assert hashlib.sha256(file.read_bytes()).hexdigest()==r["checksum"]
            files[r["source"]]=file
    assert set(files)==ids
    core={r["zone_id"] for r in skim(city/"model/zone_definition.csv") if r["active_flag"]=="core"}
    assert len(core)==47
    model=defaultdict(Counter)
    for r in skim(city/"model/od_daily_by_purpose_mode.csv"):
        if r["purpose"]!="home_work" or r["origin_zone_id"] not in core:continue
        g={"walk_bike":"walk_bike","transit":"public_transit"}.get(r["mode"],"remaining_modes")
        model[r["origin_zone_id"]][g]+=float(r["trips"])
    sources={"2017-2021":legacy(files),"2020-2024":current(files["acs2024_nyc_tract_commute"])}
    tracts={f["attributes"]["GEOID"]:f["attributes"] for f in json.loads(files["tiger2020_nycounty_tract_controls"].read_bytes())["features"]}
    assert len(tracts)==310
    blocks=defaultdict(Counter)
    for f in json.loads(files["census_tigerweb_2020"].read_bytes())["features"]:
        a=f["attributes"]; tract=a["GEOID"][:11]
        if tract in tracts:blocks[tract][token(a["INTPTLAT"],a["INTPTLON"])]+=a["POP100"]
    spatial=[]
    for t,a in tracts.items():
        if sum(blocks[t].values())>a["POP100"]:raise ValueError("Block mass exceeds tract population")
        centre=token(a["INTPTLAT"],a["INTPTLON"])
        weights={z:n/a["POP100"] for z,n in blocks[t].items() if n>0 and z in core} if a["POP100"] else {z:1. for z in core if z==centre}
        for z in sorted(set(weights)|({centre} if centre in core else set())):
            spatial.append(dict(tract=t,zone_id=z,block_population_weight=weights.get(z,0.),
                                tract_internal_point_weight=int(z==centre),tract_population=a["POP100"]))
    write(output/"tract_core_crosswalk.csv",spatial)
    summaries=[];cells=[]; pooled=[]
    for vintage,data in sources.items():
        assert set(data["e"])==set(data["m"])==set(tracts)
        for method in ("block_population_weight","tract_internal_point_weight"):
            amounts=defaultdict(Counter);margins=defaultdict(Counter);totalweights=Counter(); details=defaultdict(set)
            for s in spatial:
                t,z,w=s["tract"],s["zone_id"],s[method]
                if w==0:continue
                totalweights[t]+=w;details[z].add(t)
                e,m=data["e"][t],data["m"][t]
                assert sum(e[i] for ii in LINES for i in ii)==e[1]-e[21]
                for g,ii in zip(GROUPS,LINES):
                    amounts[z][g]+=w*sum(e[i] for i in ii)
                    margins[z][g]+=w*w*sum(m[i]**2 for i in ii)
            assert max(totalweights.values())<1+1e-10
            for z in sorted(core):
                ac=[amounts[z][g] for g in GROUPS]; md=[model[z][g] for g in GROUPS]; err=tv(ac,md)
                for i,g in enumerate(GROUPS):
                    cells.append(dict(vintage=vintage,allocation=method,zone_id=z,mode_group=g,tracts=len(details[z]),
                        acs_workers_estimate=ac[i],acs_workers_approx_MOE90=sqrt(margins[z][g]),model_trip_ends=md[i],
                        acs_share=ac[i]/sum(ac) if sum(ac)>0 else "",model_share=md[i]/sum(md) if sum(md)>0 else "",
                        cell_tv=err if err is not None else ""))
            observed=[sum(r[g] for r in amounts.values()) for g in GROUPS]
            predicted=[sum(r[g] for r in model.values()) for g in GROUPS]
            werr,denom,matched=0.,0.,0
            for z in core:
                a=[amounts[z][g] for g in GROUPS];b=[model[z][g] for g in GROUPS];err=tv(a,b)
                if err is not None:werr+=sum(a)*err;denom+=sum(a);matched+=1
            summaries.append(dict(vintage=vintage,allocation=method,source_tracts=len(tracts),contributing_tracts=len(totalweights),core_cells=len(core),
                cells_with_two_positive_totals=matched,acs_workers_core=sum(observed),modeled_core_home_work_ends=sum(predicted),
                pooled_TV=tv(observed,predicted),worker_weighted_cell_TV=werr/denom,share_workers_in_comparable_cells=denom/sum(observed)))
            for g,n,mx,ii in zip(GROUPS,observed,predicted,LINES):
                pooled.append(dict(vintage=vintage,allocation=method,mode_group=g,acs_workers=n,model_home_work_ends=mx,
                      acs_share=n/sum(observed),model_share=mx/sum(predicted),
                      acs_workers_approx_MOE90=sqrt(sum(w*w*sum(data["m"][t][i]**2 for i in ii) for t,w in totalweights.items()))))
    write(output/"zone_modes.csv",cells);write(output/"comparison.csv",summaries);write(output/"pooled_groups.csv",pooled)
    if annotate:
        matrix=list(skim(city/"evidence_matrix.csv"));r=next(x for x in matrix if x["quantity"]=="mode_share")
        a,b=[x for x in summaries if x["allocation"]=="block_population_weight"]
        r.update(secondary_source="acs2021_ny_tract_commute",secondary_family="census",evidence_role="construction",
            held_out="False",corroboration="not_tested",observation_method="RHTS published modal controls and source diary; Census ACS B08301 commuters by residence tract allocated to 47 core cells with 2020 block population; spatial and pooled checks in two vintages.",
            note=f"RHTS diary models all-purpose trips. For the resident home-work subset, 2017-21 five-year ACS tract controls give pooled three-mode TV {a['pooled_TV']:.3f} and worker-weighted cell TV {a['worker_weighted_cell_TV']:.3f}; 2020-24 pooled TV {b['pooled_TV']:.3f}. Usual commuting workers and reported trip ends differ. Data periods overlap. 2024 single-year county check retained separately. No held-out all-purpose comparison.")
        write(city/"evidence_matrix.csv",matrix)
    print(json.dumps(summaries,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--bundle",required=True,type=Path);p.add_argument("--annotate",action="store_true")
    a=p.parse_args();c=a.bundle.resolve();study(c,c/"review/tract_mode",a.annotate)
