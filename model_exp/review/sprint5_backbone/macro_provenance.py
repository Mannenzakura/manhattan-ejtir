"""Append Track B geographic-class usage to already registered sources. URLs and checksums stay pinned."""
import json,sys
from pathlib import Path
EXTRA={
    'nysdot_static_2025_inventory':{
        'time_span':' Track B additionally uses the 2025 structural functional classes for macro network selection.',
        'spatial_extent':' The Track B functional-class extraction covers the physical model envelope (NAD83 UTM 18N, metres: 581346, 4503516 to 591835, 4526001) across its New York county boundaries.',
        'redistribution':' Track B also carries a derived crosswalk of state functional classes and NYC road designations by original street segment. The registered state file is used here for class, road name, station ID and centerline only; the comparison did not use its AADT or measured-speed values to select roads.'},
    'nyc_lion':{
        'redistribution':' Track B also derives a city street designation crosswalk from RW_TYPE, Carto_Display_Level and TRUCK_ROUTE_TYPE for the original physical road IDs; the raw public reference and checksum remain in this manifest.'}
}
def apply(city):
    p=Path(city)/'connection_manifest.json';data=json.loads(p.read_bytes());seen=set()
    for r in data['layers']:
        if r['source'] not in EXTRA:continue
        seen.add(r['source'])
        for k,s in EXTRA[r['source']].items():
            if s.strip() not in r.get(k,''):r[k]=r.get(k,'').rstrip()+s
    assert seen==set(EXTRA)
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8',newline='\n')
if __name__=='__main__':apply(Path(sys.argv[1]))

