"""Reconstruct M21 08:00-09:00 local supply from frozen October 2024 public MTA tables."""
from pathlib import Path
import json
import pandas as pd
import numpy as np
from shapely import from_wkt,Point
from shapely.ops import transform,linemerge
from walking import XY
D=Path(__file__).resolve().parent
def schedule(debug=False):
    stops=pd.read_csv(D/"stops_m21.csv")
    shapes=pd.read_csv(D/"shapes_m21.csv")
    clock=pd.read_csv(D/"clock_m21.csv")
    result=[]
    for (direction,shapeid),sched in clock.groupby(["direction","shape_id"]):
        active=shapes[(shapes.shape_id==shapeid)&(shapes.valid_from<="2024-10-09")&(shapes.valid_to>="2024-10-09")]
        assert len(active)==1 and active.iloc[0].direction==direction
        shape=active.iloc[0]
        line=linemerge(transform(XY,from_wkt(shape.geometry)))
        st=stops[(stops.valid_from<="2024-10-09") & (stops.valid_to>="2024-10-09") & (stops.revenue_stop==1) & (stops.direction==direction)].copy()
        st["chain"]=[line.project(Point(*XY(x,y))) for x,y in zip(st.longitude,st.latitude)]
        st["offset"]=[line.distance(Point(*XY(x,y))) for x,y in zip(st.longitude,st.latitude)]
        st=st.sort_values("chain").reset_index(drop=True)
        st["order_local"]=np.arange(1,len(st)+1)
        sample=sched[["stop_id","stop_sequence"]].drop_duplicates()
        st=st.merge(sample,on="stop_id",how="left")
        if debug: print(direction,len(st),len(sched),"max offset",st.offset.max(),st[["stop_id","order_local","stop_sequence","chain","offset"]].to_string(index=False))
        result.append((direction,st,sched))
    return result
if __name__=="__main__":schedule(True)
