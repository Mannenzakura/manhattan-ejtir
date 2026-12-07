"""Compute the new-cohort empirical comparison from raw NYC DOT records. No model fitting."""
import csv,json,hashlib,sys,gzip
from collections import defaultdict
from statistics import harmonic_mean
from pathlib import Path
from datetime import datetime,timedelta
ID="nycdot_midtown_ezpass_dec24_sbo_holdout"
def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def write(p,rows):
    with p.open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)
def audit(city):
    from midtown_speeds import table,map_readers,evaluate
    E=city/"evidence";model=city/"model"
    layer=next(x for x in json.loads((city/"connection_manifest.json").read_bytes())["layers"] if x["source"]==ID)
    raw=city/layer["carried_as"];assert hashlib.sha256(raw.read_bytes()).hexdigest()==layer["checksum"]
    history=read(city/"review/street_delay/results/train_eligible.csv")
    m={r["link_id"]:r for r in table(model,"link_flow") if r["period"]=="AM"}
    rows=read(raw);aggregate=defaultdict(list);ledger=[];linkdays=[]
    assert len(rows)==len({(r["sid"],r["median_calculation_timestamp"]) for r in rows})
    dates=sorted({r["median_calculation_timestamp"][:10] for r in rows})
    assert dates==["2024-12-04","2024-12-11"]
    for date in dates:
        sel=[r for r in rows if r["median_calculation_timestamp"].startswith(date)]
        nxt=datetime.fromisoformat(date+"T07:15:00");clock=[]
        for t in sorted({datetime.fromisoformat(r["median_calculation_timestamp"]) for r in sel}):
            if t>=nxt:clock.append(t);nxt=t+timedelta(minutes=15)
        by=defaultdict(list)
        for r in sel:by[r["sid"]].append(r)
        eligible,checks=evaluate(map_readers(by,model),by,m,clock,15,3)
        ledger.extend(dict(date=date,**r) for r in checks)
        for r in eligible:
            l=r["link_id"];sid=r["reader_sid"];street=r["street"].split()[0];assert street in ("49th","57th")
            for k,val in (("link",l),("sid",sid),("street",street),("day",date)):assert val not in {t[k] for t in history}
            aggregate[l].append(float(r["observed_speed_kph"]));linkdays.append(dict(day=date,link=l,sid=sid,street=street,observed_kph=r["observed_speed_kph"]))
    assert len(aggregate)>=10
    observations=[dict(entity_id=k,observed_value=round(harmonic_mean(v),8)) for k,v in sorted(aggregate.items(),key=lambda kv:int(kv[0]))]
    dest=E/"sbo_holdout";dest.mkdir(exist_ok=True)
    for path,array in (("all_readers.csv",ledger),("eligible_link_days.csv",linkdays),("observed_speed.csv",observations)):write(dest/path,array)
    nmae=sum(abs(float(m[r["entity_id"]]["speed_kph"])-r["observed_value"]) for r in observations)/sum(r["observed_value"] for r in observations)
    matrix=read(city/"evidence_matrix.csv");row=next(r for r in matrix if r["quantity"]=="congestion_speed")
    row.update(primary_source=ID,observation_method="December 4 and 11, NYC Midtown independent held-out reader corridors and dates. Directed same-length single-link matches and nonoverlapping 15-minute windows. Equal-day harmonic average per link.",
               note=f"{len(observations)} eligible held-out directions on 49th and 57th streets. October training uses 23rd, 34th and 42nd streets. NYC DOT instruments and coverage limitations are common to the cohorts. TRMG2 supplies a separate, unfitted plan benchmark. Historical 33-link sample overlaps calibration and remains descriptive.")
    assert row["secondary_source"]=="trmg2_congested_speed";write(city/"evidence_matrix.csv",matrix)
    ag=read(E/"evidence_agreement.csv");row=next(r for r in ag if r["quantity"]=="congestion_speed");row.update(evidence_source=ID,observed_file="evidence/sbo_holdout/observed_speed.csv",value=round(nmae,8),observed_basis="NYC DOT AM reader travel-time medians, two December Wednesdays, directions and streets absent from training.",note="Entire prespecified qualifying sample retained; common agency, distinct training and test records. Signal timing and queueing causes are not separately observed.")
    write(E/"evidence_agreement.csv",ag)
    print(len(observations),nmae)
if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument("--bundle",type=Path,required=True);audit(ap.parse_args().bundle.resolve())

