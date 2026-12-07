"""Prepare supply quantities and walking access for the entire M21 October 9 morning service."""
import csv,json,math,hashlib,argparse
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely import Point
from shapely.geometry import shape,LineString
from shapely.ops import transform
from prepare_bus import schedule
from walking import Walk,XY
P=Path(__file__).resolve().parent
B=P.parents[2]
def derive(city=None,entrances=None):
    city=city or B/"iteration4/release/manhattan"
    entrances=entrances or B/"iteration3/behavior/network_audit/mta_subway_entrances_2024.csv"
    params=city/"pipeline/params/modal_inputs"
    island=transform(XY,shape(json.loads((params/"island.json").read_bytes())["geometry"])).buffer(12)
    records=[]; excluded=[]; nodepos={}; tripsinfo={}; arrsnap=[]
    for dr,st,sc in schedule():
        excluded += [dict(direction=dr,stop_id=r.stop_id,offset_m=r.offset) for r in st.itertuples() if r.offset>30]
        st=st[st.offset<=30].copy().reset_index(drop=True)
        assert st.stop_id.is_unique and np.all(np.diff(st.chain)>0)
        st["order_local"]=np.arange(1,len(st)+1)
        refs=st[st.stop_sequence.notna()]
        assert all(refs.order_local==refs.stop_sequence) and refs.iloc[0].order_local==1 and refs.iloc[-1].order_local==len(st)
        assert len(st)==int(refs.iloc[-1].stop_sequence)
        assert all(st.boarding==1) and all(st.alighting==1)
        for r in st.itertuples():
            nodepos[str(r.stop_id)]=(r.longitude,r.latitude)
        stops=st.stop_id.astype(str).tolist(); chain=st.chain.to_numpy()
        anch=refs.chain.to_numpy()
        full=[]
        for block,runset in sc.groupby("block_id"):
            runset=runset.sort_values(["schedule_time","stop_sequence"])
            trips=(runset.stop_sequence.diff().fillna(-1)<=0).cumsum()
            for _,run in runset.groupby(trips):
                if list(run.stop_sequence)!=list(refs.stop_sequence):
                    if run.schedule_time.str.slice(11,13).isin(["07","08","09"]).any():raise ValueError(("incomplete run",block))
                    continue
                clock=pd.to_datetime(run.schedule_time)
                secs=np.array(clock.dt.hour*3600+clock.dt.minute*60+clock.dt.second,dtype=float)
                assert np.all(np.diff(secs)>0)
                full.append(np.interp(chain,anch,secs))
        t=np.array(full);tripsinfo[dr]=len(full)
        assert len(full)>4
        for i,id in enumerate(stops):
            arrivals=np.sort(t[:,i]);in_hour=(arrivals>=8*3600)&(arrivals<9*3600)
            arrsnap.append({"direction":dr,"stop_id":id,"reference":bool(not np.isnan(st.stop_sequence.iloc[i])),"scheduled_calls":int(in_hour.sum())})
            if i==len(stops)-1:continue
            deps=sorted(set(d for d in arrivals if d>=8*3600))
            assert sum(in_hour)>0 and deps[-1]>=9*3600
            a=8*3600; integral=0
            for d in deps:
                b=min(d,9*3600); integral+=(b-a)*(d-(a+b)/2);a=b
                if a>=9*3600:break
            ttime=t[:,i+1]-t[:,i]; msk=(t[:,i]>=8*3600)&(t[:,i]<9*3600)
            assert np.all(ttime[msk]>0)
            records.append(dict(direction=dr,start=id,end=stops[i+1],calls=int(msk.sum()),runtime_min=float(np.median(ttime[msk])/60),wait_min=integral/(3600*60)))
    assert len(records)==38
    walk=Walk(params)
    snapped={i:walk.snap(*xy) for i,xy in nodepos.items()}
    zdf=pd.read_csv(city/"model/zone.csv")
    zones=[]
    for z in zdf.itertuples():
        if not island.covers(Point(*XY(z.x_coord,z.y_coord))):continue
        candidates=[idx for idx,v in nodepos.items() if Point(*XY(*v)).distance(Point(*XY(z.x_coord,z.y_coord)))<=400]
        if not candidates:continue
        distances=list(walk.distances(walk.snap(z.x_coord,z.y_coord),[snapped[s] for s in candidates]))
        for m,idx in sorted(zip(distances,candidates)):
            if m<=400:
                zones.append(dict(zone=z.zone_id,centroid=z.centroid_node_id,stop=idx,walk_m=m))
    # Link stop platforms to known station entrances, with independent direction checks.
    station=pd.read_csv(params/"stations.csv.gz",dtype={"gtfs_parent_station":str}).set_index("gtfs_parent_station")
    e=pd.read_csv(entrances,dtype={"gtfs_stop_id":str})
    xfers=[]
    for sid,xy in nodepos.items():
        xy0=Point(*XY(*xy))
        eligible=[]
        for r in e.itertuples():
            ent=Point(*XY(r.entrance_longitude,r.entrance_latitude))
            if ent.distance(xy0)>250 or r.gtfs_stop_id not in station.index:continue
            s=station.loc[r.gtfs_stop_id]
            indoor=ent.distance(Point(*XY(s.longitude,s.latitude)))
            eligible.append((r,indoor,walk.snap(r.entrance_longitude,r.entrance_latitude)))
        if not eligible:continue
        routes=walk.distances(snapped[sid],[x[2] for x in eligible])
        best={}
        for (r,inside,_),m in zip(eligible,routes):
            if m>250:continue
            for direction,allow in [("in",r.entry_allowed),("out",r.exit_allowed)]:
                if allow!="YES":continue
                key=(r.gtfs_stop_id,direction); cost=m+inside
                if key not in best or cost<best[key][0]:best[key]=(cost,m,inside,r.entrance_longitude,r.entrance_latitude)
        for (rail,dr), (distance,outdoor,inter,x,y) in sorted(best.items()):
            xfers.append(dict(bus=sid,rail=rail,direction=dr,total_m=distance,walk_m=outdoor,indoor_proxy_m=inter,entrance_x=x,entrance_y=y))
    assert xfers and any(z["zone"]=="s2:L13:89c2597c" for z in zones)
    output=dict(positions=nodepos,segments=records,access=zones,transfers=xfers)
    (P/"m21_controls.json").write_text(json.dumps(output,sort_keys=True,indent=2)+"\n",encoding="utf8")
    summary=dict(segments=len(records),stops=len(nodepos),run_count=tripsinfo,excluded=excluded,access_links=len(zones),zones=len(set(z["zone"] for z in zones)),transfers=len(xfers),missing_zone=[z for z in zones if z["zone"]=="s2:L13:89c2597c"],calls=arrsnap)
    (P/"preparation.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf8")
    print({k:v for k,v in summary.items() if k!="calls"})
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--city",type=Path);parser.add_argument("--entrances",type=Path)
    args=parser.parse_args();derive(args.city,args.entrances)
