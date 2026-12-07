"""Replay NYC DOT end-to-end travel-time comparisons with their original spatial support."""
from pathlib import Path
import json
from s6_corridors import calc

def apply(city):
    city=Path(city).resolve()
    ctrl=city/'pipeline/params/s6_speed'
    src='nycdot_nbe_11_routes_8_quarterly_am'
    rec=json.loads((ctrl/'nbe_fixed.receipt.json').read_bytes())
    manifest=city/'connection_manifest.json'
    data=json.loads(manifest.read_bytes())
    entry=dict(source=src,layer='NYC DOT end-to-end weekday morning times, 11 directional corridors',source_family='probe_speed',acquisition_chain='team_acquired',
        url=rec['url'],checksum=rec['sha256'],bytes=rec['bytes'],license='NYC Open Data terms; acknowledge NYC DOT. No warranty or endorsement.',
        time_span=', '.join(rec['dates'])+'; 07:00 to 10:00 New York local time',
        spatial_extent='Eleven Manhattan, FDR, West Side and bridge approach paths in the published NYC DOT geometry.',
        redistribution='Exact NYC Open Data historical CSV. Six held-out corridor travel times and the separately labelled uniform-within-corridor sensitivity appear in evidence/s6_speed.',
        carried_as='evidence/sources/s6_'+src+'.csv',fetch_record='evidence/receipts/'+src+'.json')
    data['layers']=[r for r in data['layers'] if r['source']!=src]+[entry]
    manifest.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8',newline='\n')
    calc(city,ctrl,city/'evidence/s6_speed',city/'review/sprint6_network/all_arc_members.csv.gz')

