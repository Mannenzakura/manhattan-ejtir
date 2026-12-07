"""Extract 2025-01-01 reference coordinates for every static minute way tagged with the 20 mph legal change."""
from pathlib import Path
import json,gzip,csv
from xml.etree import ElementTree as ET
P=Path(__file__).parent
TYPES={'residential','primary','secondary','tertiary','living_street','unclassified','primary_link','secondary_link','tertiary_link','trunk','trunk_link'}
def select(raw,annual,out):
    edited={int(w.get('id')):(int(w.get('version')),{t.get('k'):t.get('v') for t in w.findall('tag')}) for w in ET.fromstring(gzip.decompress(raw)).findall('.//way') if w.get('changeset')=='160312809'}
    selected=[]
    for w in annual:
        if w['way'] not in edited:continue
        ver,t=edited[w['way']]
        if t.get('maxspeed')!='20 mph' or w['tags'].get('maxspeed')!=t['maxspeed'] or ver!=w['version']:continue
        if t.get('highway') not in TYPES or t.get('motor_vehicle') in ('no','private') or t.get('access') in ('no','private'):continue
        if t.get('maxspeed:conditional') or not t.get('name'):continue
        selected.append(w)
    with out.open('wb') as r,gzip.GzipFile(filename='',fileobj=r,mode='wb',mtime=0) as f:f.write(json.dumps(selected,sort_keys=True,separators=(',',':')).encode())
    return len(edited),len(selected)
if __name__=='__main__':
    src=next((P/'static').glob('*107507*'));print(select(src.read_bytes(),json.load(gzip.open(P/'all_speed_ways.json.gz')),P/'policy_geometry.json.gz'))

