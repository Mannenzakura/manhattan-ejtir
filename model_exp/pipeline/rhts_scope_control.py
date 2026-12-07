"""Reconcile weighted survey group totals with the publisher's 2014 charts.

Optionally pass the original public-use --archive to re-create the aggregated input table.
No household, person or trip records are written to the release.
"""
import argparse
from collections import defaultdict
import csv
import io
from pathlib import Path
from zipfile import ZipFile

from evidence_observations import read,write

GROUPS={'1':('Auto',66.8),'2':('Rail / ferry',7.4),'3':('Bus',6.8),
        '4':('Shared ride / taxi',1.0),'5':('Walk / nonmotorized',17.8)}


def extract(archive,path):
    region=defaultdict(float);inbound=defaultdict(float)
    with ZipFile(archive) as data, data.open('CSV/LINKED_Public.csv') as raw:
        for row in csv.DictReader(io.TextIOWrapper(raw,encoding='cp1252')):
            code=row['PMODE_R']; weight=float(row['WHT_FAC3'])
            region[code]+=weight
            if row['DCOUNTY'].strip()=='36061' and row['OCOUNTY'].strip() not in ('','36061'):
                inbound[code]+=weight
    write(path,['p_mode_r','regional_trips','inbound_ny_county_trips'],[
        dict(p_mode_r=k,regional_trips=region[k],inbound_ny_county_trips=inbound[k]) for k in sorted(region)])


def compare(aggregate,output):
    counts={r['p_mode_r']:(float(r['regional_trips']),float(r['inbound_ny_county_trips'])) for r in read(aggregate)}
    region=sum(r for r,_ in counts.values()); inbound=sum(i for _,i in counts.values())
    rows=[dict(scope='Region, 28 counties',item=name,published_percent=pub,diary_percent=counts[k][0]/region*100,
               published_figure='Fig 1-4, p. 7') for k,(name,pub) in GROUPS.items()]
    rows.append(dict(scope='New York County inbound from another known county',item='Rail / ferry',published_percent=66,
                     diary_percent=counts['2'][1]/inbound*100,published_figure='Fig 1-6, p. 9'))
    if any(round(r['diary_percent'],1 if i<5 else 0)!=r['published_percent'] for i,r in enumerate(rows)):
        raise ValueError('Public diary does not reproduce the published chart to its stated precision')
    write(output,['scope','item','published_percent','diary_percent','published_figure'],rows)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',type=Path);p.add_argument('--aggregate',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    if a.archive:extract(a.archive,a.aggregate)
    compare(a.aggregate,a.out)
