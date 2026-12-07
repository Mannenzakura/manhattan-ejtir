"""Publish caveats beside each validator-native evidence row and preserve the kit's note fields."""
import csv
from pathlib import Path
def apply(city):
    city=Path(city)
    pairs={}
    for rel in ['evidence_matrix.csv','evidence/evidence_agreement.csv']:
        f=city/rel
        with f.open(encoding='utf-8-sig',newline='') as fp:
            rows=list(csv.DictReader(fp))
        assert rows
        for row in rows:
            note=row['note']
            if row['quantity']=='congestion_speed':
                scope='Six held-out NBE corridor means constrain 250 component-link travel times. The uniform within-corridor projection is supplied in evidence/s6_speed. The direct reader comparison uses only source-supported link measurements.'
                if scope not in note:note=note.rstrip()+' '+scope
            row['quality_limit']=note
        if rel=='evidence_matrix.csv':
            pairs={r['quantity']:{r['primary_source'],r['secondary_source']} for r in rows}
        else:
            historical=[r for r in rows if r['evidence_source'] not in pairs[r['quantity']]]
            supplement=city/'review/sprint6_historical_comparisons.csv'
            if historical:
                with supplement.open('w',encoding='utf8',newline='') as fp:
                    w=csv.DictWriter(fp,[*rows[0],'disposition'],lineterminator='\n')
                    w.writeheader()
                    w.writerows({**r,'disposition':'Supplementary comparison on the submitted model. The source is outside the two named on this quantity in the evidence matrix.'} for r in historical)
            rows=[r for r in rows if r['evidence_source'] in pairs[r['quantity']]]
        with f.open('w',encoding='utf8',newline='') as fp:
            writer=csv.DictWriter(fp,rows[0].keys(),lineterminator='\n');writer.writeheader();writer.writerows(rows)

