"""Preserve every original NY-resident OD record for workplaces in New York County.
The official statewide gzip stays available under its original Census checksum.
"""
import argparse
import csv
import gzip
import lzma
import hashlib
import json
from collections import Counter
from pathlib import Path

def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def subset(main, outdir, source):
    if sha(main)!=source["checksum"]: raise ValueError("Invalid Census NY main file")
    outdir.mkdir(exist_ok=True,parents=True); out=outdir/"ny_main_work36061.csv.xz"
    n=0; raw_sha=hashlib.sha256()
    with gzip.open(main,"rb") as f, lzma.open(out,"wb",preset=6) as dest:
        header=next(f)
        if not header.startswith(b"w_geocode,h_geocode,S000,"):raise ValueError("Unexpected Census schema")
        dest.write(header);raw_sha.update(header)
        for line in f:
            if line.startswith(b"36061"):
                dest.write(line);raw_sha.update(line);n+=1
    rec=dict(original=source["url"],source_sha256=source["checksum"],predicate="w_geocode begins with 36061; all rows, fields, order and original line endings preserved",rows=n,
             uncompressed_subset_sha256=raw_sha.hexdigest(),derived_file=out.name,derived_sha256=sha(out))
    (outdir/"subset.json").write_text(json.dumps(rec,indent=2)+"\n",encoding="utf8")
    return rec

def audit(city, annotate):
    reg={x["source"]:x for x in json.loads((city/"pipeline/params/evidence_source_recipe.json").read_bytes())}
    base=city/"pipeline/params/ny_work_od"; rec=json.loads((base/"subset.json").read_bytes())
    if rec["source_sha256"]!=reg["lodes_od_main"]["checksum"] or sha(base/rec["derived_file"])!=rec["derived_sha256"]:raise ValueError("NY source provenance mismatch")
    jobs=Counter(); by_block=Counter(); counts=Counter()
    for part,path in [("main",base/rec["derived_file"]),("aux",city/reg["lodes_od_aux"]["carried_as"])]:
        if part=="aux" and sha(path)!=reg["lodes_od_aux"]["checksum"]:raise ValueError("Original interstate source differs")
        with (lzma.open if path.suffix==".xz" else gzip.open)(path,"rb") as f:
            col=next(f).strip().split(b",")
            if col[:3]!=[b"w_geocode",b"h_geocode",b"S000"]:raise ValueError("OD column order")
            for line in f:
                if not line.startswith(b"36061"):continue
                w,h,j=line.split(b",",3)[:3];n=int(j)
                if (h[:2]==b"36") != (part=="main") or n<1:raise ValueError("Home state / primary jobs")
                jobs[part,h[:2].decode()]+=n;by_block[w]+=n;counts[part]+=1
    if counts["main"]!=rec["rows"]:raise ValueError("Subset rows")
    from s6_storage import scoped_wac
    wp=scoped_wac(city,reg["ny_wac_S000_JT01_2024"]); actual={}
    with gzip.open(wp,"rt",encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["w_geocode"].startswith("36061"):actual[r["w_geocode"].encode()]=int(r["C000"])
    if by_block!=Counter(actual): raise ValueError("Full Census workplace marginal differs")
    result={"in_state_rows":counts["main"],"out_of_state_rows":counts["aux"],"in_state_jobs":sum(n for (k,_),n in jobs.items() if k=="main"),
            "out_of_state_jobs":sum(n for (k,_),n in jobs.items() if k=="aux"),"work_blocks_checked":len(by_block),"unmatched_workplace_jobs":0}
    (city/"evidence/lodes_county_support.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    with (city/"evidence/lodes_home_state_support.csv").open("w",newline="",encoding="utf8") as f:
        w=csv.writer(f,lineterminator="\n");w.writerow(["source_part","home_state_fips","jobs_with_workplace_in_new_york_county"]);w.writerows((*k,v) for k,v in sorted(jobs.items()))
    if annotate:
        p=city/"evidence_matrix.csv"
        with p.open(encoding="utf8",newline="") as f:rows=list(csv.DictReader(f))
        row=next(x for x in rows if x["quantity"]=="od_matrix")
        if row["primary_source"] not in ("lodes_od_main","lodes_od_aux"):raise ValueError("OD source changed")
        row.update(primary_source="lodes_od_aux",primary_family="employment_od",observation_method="NY LODES primary-job OD, both residence components; matched RHTS diary calibration and separate CMS commuter comparison.",
                   note=f"Carried US Census interstate component: {result['out_of_state_jobs']:,} jobs. Recorded NY-resident main: {result['in_state_jobs']:,} jobs; every original row with a New York County workplace is preserved as a labelled extract. Combined totals match all {len(by_block):,} WAC workplace blocks. CMS comparator covers five NYC home counties, a different subset. LODES is a construction input. No all-purpose observed OD score.")
        with p.open("w",newline="",encoding="utf8") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)
    return result
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--bundle",type=Path,required=True);ap.add_argument("--original-main",type=Path);ap.add_argument("--output",type=Path);ap.add_argument("--annotate",action="store_true");a=ap.parse_args();c=a.bundle.resolve()
    if a.original_main:
        regs=json.loads((c/"pipeline/params/evidence_source_recipe.json").read_bytes())
        print(subset(a.original_main,a.output or c/"pipeline/params/ny_work_od",next(s for s in regs if s["source"]=="lodes_od_main")))
    else:print(audit(c,a.annotate))
