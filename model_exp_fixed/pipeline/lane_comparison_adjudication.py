"""Offer all dated lane comparisons and reconcile repeated OSM way-version evidence."""
import csv
import gzip
import json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:
        return list(csv.DictReader(stream))

def write(path,rows):
    with path.open('w',encoding='utf8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)

def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def normalize(time):
    return time.replace('+00:00','Z')

def xml_times(path,compressed=False):
    times={}
    with (gzip.open if compressed else open)(path,'rb') as stream:
        for _,el in ElementTree.iterparse(stream,events=('end',)):
            if el.tag=='way':
                times[el.get('id')+'v'+el.get('version')]=normalize(el.get('timestamp'))
                el.clear()
    return times

def key(row,times):
    versions=sorted(row['osm_way_versions'].split(';'))
    return row['entity_id'],tuple((v,times[v]) for v in versions),int(row['observed_value'])

def summary(rows):
    return {'observations':len(rows),'agree':sum(int(r['model_lanes'])==int(r['observed_value']) for r in rows)}

def agreement_row(src,path,rows,basis,notes):
    s=summary(rows)
    return dict(quantity='network_lanes',metric='agreement_rate',evidence_source=src,observed_file='evidence/'+path,
                observed_basis=basis,value=s['agree']/s['observations'],note=notes)
