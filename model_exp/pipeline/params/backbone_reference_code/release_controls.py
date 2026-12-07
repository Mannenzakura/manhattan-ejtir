"""Maintain one comparison table, an exact compatibility copy, and a source-receipt ledger."""
from pathlib import Path
import json,csv,sys,hashlib
def run(c):
    m=c/'connection_manifest.json';d=json.loads(m.read_bytes())
    city_id=next(x.partition(':')[2].strip() for x in (c/'city.yaml').read_text(encoding='utf-8').splitlines() if x.startswith('submission_id:'))
    d['submission_id']=city_id
    m.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8',newline='\n')
    nested=c/'evidence/evidence_agreement.csv';(c/'evidence_agreement.csv').write_bytes(nested.read_bytes())
    ss=c/'review/source_refetch.csv'
    with ss.open(encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f);cols=rd.fieldnames;hist={x['source']:x for x in rd}
    rows=[]
    for r in d['layers']:
        key=r['source'];a=hist.get(key,{})
        if a.get('expected_sha256')==r['checksum'] and str(a.get('expected_bytes'))==str(r['bytes']):
            rows.append(a);continue
        f=c/str(r.get('fetch_record',''))
        rec=json.loads(f.read_bytes()) if f.is_file() and f.suffix=='.json' else {}
        # Never fabricate a 200 response or verification time for missing receipts.
        status=rec.get('status',rec.get('http_status',''));h=rec.get('checksum',rec.get('sha256',''));b=rec.get('bytes','');utc=rec.get('utc',rec.get('checked_utc',''))
        rows.append(dict(source=key,expected_bytes=r['bytes'],expected_sha256=r['checksum'],checked_utc=utc,status='identical' if h==r['checksum'] and b==r['bytes'] and str(status)=='200' else 'see_source_receipt',bytes_received=b,downloaded_sha256=h,http_status=status,detail=('Source receipt '+str(r.get('fetch_record',''))).strip()))
    assert len(set(x['source'] for x in rows))==len(rows)
    with ss.open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=cols,lineterminator='\n');w.writeheader();w.writerows(rows)
if __name__=='__main__':run(Path(sys.argv[1]))

