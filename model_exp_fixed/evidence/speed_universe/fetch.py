"""Retrieve the unmodified citywide five-date snapshot and an independent server count."""
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen, build_opener, ProxyHandler
import argparse,csv,hashlib,json,io,time,subprocess,shutil
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
DAYS=('2024-10-02','2024-10-09','2024-10-16','2024-11-06','2024-11-13')
WHERE="borough='Manhattan' AND ("+" OR ".join("(median_calculation_timestamp >= '"+d+"T07:00:00' AND median_calculation_timestamp < '"+d+"T10:00:00')" for d in DAYS)+")"
BASE="https://data.cityofnewyork.us/resource/7ank-n7rd"
def main():
    a=argparse.ArgumentParser();a.add_argument('--proxy');a.add_argument('--curl',action='store_true');args=a.parse_args()
    opener=build_opener(ProxyHandler({'https':args.proxy,'http':args.proxy})) if args.proxy else build_opener()
    for name,ext,more in [('count','json',{'$select':'count(*) as n'}),('all_readers','csv',{'$order':'median_calculation_timestamp,sid,link_name,median_tt_sec,n_samples','$limit':250000})]:
        path=HERE/(name+'.'+ext);u=BASE+'.'+ext+'?'+urlencode({'$where':WHERE,**more})
        if args.curl:
            command=[shutil.which('curl.exe') or 'curl','--fail','--silent','--show-error','--retry','2','--max-time','100']
            if args.proxy:command+=['--proxy',args.proxy]
            raw=subprocess.run(command+[u],check=True,stdout=subprocess.PIPE).stdout
        else:
            for attempt in range(2):
                try:
                    with opener.open(Request(u,headers={'User-Agent':'SZU OpenCity open-data research'}),timeout=80) as r:raw=r.read()
                    break
                except OSError:
                    if attempt:raise
                    time.sleep(1)
        sha=hashlib.sha256(raw).hexdigest()
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()!=sha:raise ValueError("Source bytes changed; preserve archived source")
        path.write_bytes(raw)
        info=dict(url=u,sha256=sha,bytes=len(raw),fetched_utc=datetime.now(timezone.utc).isoformat())
        receipt=path.with_suffix(path.suffix+'.receipt.json')
        if receipt.exists():receipt=path.with_suffix(path.suffix+'.refetch.json')
        receipt.write_text(json.dumps(info,indent=2)+'\n',encoding='utf8')
        print(name,len(raw),sha,flush=True)
    expected=int(json.loads((HERE/'count.json').read_bytes())[0]['n'])
    with (HERE/'all_readers.csv').open(encoding='utf-8-sig',newline='') as f:actual=sum(1 for _ in csv.DictReader(f))
    if actual!=expected or not 0<actual<250000:raise ValueError((actual,expected))
    print(actual,flush=True)
if __name__=='__main__':main()
