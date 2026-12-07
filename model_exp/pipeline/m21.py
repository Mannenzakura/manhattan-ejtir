"""Add scheduled M21 stop states and physically checked transfers to the October AM network."""
import json
def add_service(params,vertices,arcs,drive_stops):
    route=json.loads((params/"m21_controls.json").read_bytes())
    for sid,xy in sorted(route["positions"].items()):
        vertices["zzbus",sid]=xy
    kind="MTA_2024-10-09_0800-0859"
    for seg in route["segments"]:
        dr=seg["direction"];a=seg["start"];b=seg["end"]
        start=("zzbusservice",dr,a);end=("zzbusservice",dr,b)
        vertices[start]=route["positions"][a];vertices[end]=route["positions"][b]
        arcs.append((start,end,seg["runtime_min"],"in_vehicle","MTA M21 scheduled timepoints, ordinary calls interpolated by directed shape distance","M21",kind,0.))
        arcs.append((("zzbus",a),start,seg["wait_min"],"boarding","time-average wait 08-09 with following scheduled M21 call","M21",kind,seg["wait_min"]))
    for k in sorted(vertices):
        if k[0]=="zzbusservice":
            arcs.append((k,("zzbus",k[2]),0.,"alighting","same scheduled M21 stop","M21",kind,0.))
    for t in route["transfers"]:
        b=("zzbus",t["bus"]); s=("stop",t["rail"])
        if s not in drive_stops:continue
        u,v=(b,s) if t["direction"]=="in" else (s,b)
        arcs.append((u,v,t["total_m"]/72.,"transfer","MTA entrance; LION walking route plus entrance-to-platform horizontal-distance proxy","","",0.))
    return route["access"]
