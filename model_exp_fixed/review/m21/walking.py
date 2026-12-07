import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely import LineString,Point,STRtree
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
XY=Transformer.from_crs(4326,32618,always_xy=True).transform
class Walk:
    def __init__(self,params):
        nodes=pd.read_csv(params/"walk_nodes.csv.gz").set_index("key")
        nodes["i"]=np.arange(len(nodes))
        edges=pd.read_csv(params/"walk_links.csv.gz")
        x,y=XY(nodes.lon.values,nodes.lat.values)
        self.uv=np.array([nodes.loc[edges[k],"i"].to_numpy() for k in ("u","v")]).T
        self.length=edges.length_m.to_numpy()
        self.lines=[LineString([(x[a],y[a]),(x[b],y[b])]) for a,b in self.uv]
        self.tree=STRtree(self.lines)
        a,b=self.uv.T
        dedup=pd.DataFrame({"a":np.minimum(a,b),"b":np.maximum(a,b),"length":self.length}).groupby(["a","b"],as_index=False).length.min()
        base=csr_matrix((dedup.length,(dedup.a,dedup.b)),shape=(len(nodes),len(nodes)))
        self.graph=base.maximum(base.T)
    def snap(self,lon,lat):
        xy=Point(*XY(lon,lat)); i=int(self.tree.nearest(xy)); line=self.lines[i]
        f=line.project(xy,normalized=True); dx=xy.distance(line); a,b=self.uv[i]
        return i,f,dx,int(a),int(b)
    def distances(self,start,targets):
        i,f,dx,a,b=start
        c=dijkstra(self.graph,indices=[a,b])+np.array([[dx+f*self.length[i]],[dx+(1-f)*self.length[i]]])
        m=c.min(axis=0)
        for j,g,dy,u,v in targets:
            out=min(m[u]+dy+g*self.length[j],m[v]+dy+(1-g)*self.length[j])
            if i==j:out=min(out,dx+dy+abs(f-g)*self.length[i])
            yield out
