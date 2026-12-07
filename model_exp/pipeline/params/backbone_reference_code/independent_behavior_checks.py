"""Neutral-release byte replay, a smaller population intervention and a transit disbenefit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import pandas as pd


def fingerprint(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()


def build(source,city,model,cfg):
    result=subprocess.run([sys.executable,"-B",str(source/"pipeline/run.py"),"--city-dir",str(city),"--model-dir",str(model),"--config",str(cfg)],
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env={**os.environ,"PYTHONUTF8":"1","PYTHONDONTWRITEBYTECODE":"1"})
    if result.returncode:
        raise RuntimeError(result.stdout[-3200:].decode("utf8",errors="replace"))


def test(source,out):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="independent_",dir=out) as t:
        tmp=Path(t); model=tmp/"model"; config=source/"pipeline/config.json"
        build(source,source,model,config)
        hashes={p.relative_to(model).as_posix():fingerprint(p) for p in model.rglob("*") if p.is_file()}
        submitted={p.relative_to(source/"model").as_posix():fingerprint(p) for p in (source/"model").rglob("*") if p.is_file()}
        if hashes!=submitted:raise RuntimeError(f"Neutral rebuild differs: {[k for k in hashes if hashes[k]!=submitted.get(k)]}")
        tests={"identical_model_tables":len(hashes)}
        city=tmp/"city"
        for folder in ["city","gmns","pipeline/params"]:
            shutil.copytree(source/folder,city/folder)
        inputs=city/"evidence/sources";inputs.mkdir(parents=True)
        for pattern in ["*tigerweb_census2020_blocks.pjson","*all_stops_2024-10-09.csv"]:
            src,=list((source/"evidence/sources").glob(pattern));shutil.copyfile(src,inputs/src.name)
        demo=pd.read_csv(city/"city/population.csv").set_index("zone_id")
        # The first eligible core in geographic ID order, without filtering on a measured response.
        baseline_zone=pd.read_csv(model/"zone.csv").set_index("zone_id")
        chosen=sorted(baseline_zone[(baseline_zone.active_flag=="core")&(baseline_zone.population>=1000)].index)[0]
        demo.loc[chosen,"population"]=round(1.25*demo.at[chosen,"population"])
        ratio=demo.at[chosen,"population"]/demo.at[chosen,"reference_population"]
        demo.to_csv(city/"city/population.csv")
        build(source,city,tmp/"growth",config)
        def counts(path):
            return pd.read_csv(path/"trip_generation.csv").set_index(["zone_id","purpose"]).productions.sort_index()
        base=counts(model); future=counts(tmp/"growth")
        mask=(base.index.get_level_values(0)==chosen)&base.index.get_level_values(1).str.startswith("home_")
        assert ((future[mask]-base[mask]*ratio).abs()<1e-6).all()
        assert ((future[~mask]-base[~mask]).abs()<1e-6).all()
        tests["population"]={"zone":chosen,"population_ratio":ratio,"home_trip_ratio":future[mask].sum()/base[mask].sum(),
                             "other_trip_production_rows_checked":int((~mask).sum())}
        cfg=json.loads(config.read_bytes());cfg["mode_choice"]["alternatives"]["transit"]["access_min"]+=3.
        cfgpath=tmp/"slower_transit.json";cfgpath.write_text(json.dumps(cfg),encoding="utf8")
        build(source,source,tmp/"slower",cfgpath)
        def od(path):
            return pd.read_csv(path/"od_daily_by_purpose_mode.csv").set_index(["purpose","origin_zone_id","destination_zone_id","mode"]).trips.sort_index()
        a,b=od(model),od(tmp/"slower")
        assert a.index.equals(b.index)
        assert ((a-b).groupby(level=[0,1,2]).sum().abs()<1.e-6).all()
        tr=a.index.get_level_values("mode")=="transit"
        pre,post=a[tr].sum()/a.sum(),b[tr].sum()/b.sum()
        assert post<pre
        tests["access_plus_three_min"]={"base_transit_share":pre,"scenario_transit_share":post,
                                        "preserved_mode_support_rows":len(b),"max_od_mass_diff":float((a-b).groupby(level=[0,1,2]).sum().abs().max())}
        road=pd.read_csv(city/"gmns/link.csv").set_index("link_id")
        inventory=pd.read_csv(model/"link.csv",low_memory=False)
        link=int(inventory.loc[inventory.original_link_id=="0034133_A","link_id"].item())
        shutil.copyfile(source/"city/population.csv",city/"city/population.csv")
        road.loc[link,"available"]=0
        road.to_csv(city/"gmns/link.csv")
        build(source,city,tmp/"closed",config)
        loads0=pd.read_csv(model/"link_flow.csv").set_index("link_id").flow_vph
        loads1=pd.read_csv(tmp/"closed/link_flow.csv").set_index("link_id").flow_vph
        assert loads0[link]>1 and link not in loads1 and (set(loads0.index)-set(loads1.index))=={link}
        affected=(loads0.reindex(loads1.index)-loads1).abs()>1
        assert affected.sum()>1
        tests["closure"]={"source_segment":"0034133_A","link":link,"original_vph":loads0[link],
                          "other_links_differing_by_over_one_vph":int(affected.sum())}
        (out/"independent_checks.json").write_text(json.dumps(tests,indent=2)+"\n",encoding="utf8")
        return tests


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    args=parser.parse_args()
    print(json.dumps(test(args.bundle.resolve(),args.out.resolve()),indent=2))
