from pathlib import Path
from urllib.parse import urlencode
import subprocess,json,hashlib
p=Path(__file__).resolve().parent
params={'$select':'requestid,yr,m,d,hh,mm,vol,segmentid,street,direction,wktgeom', '$where':"yr=2024 AND hh between 7 and 9 AND (boro='Manhattan' OR boro='Bronx') AND upper(street) like '%BRIDGE%'","$order":"requestid,yr,m,d,hh,mm,segmentid,direction,vol", "$limit":50000}
url='https://data.cityofnewyork.us/resource/7ym2-wayt.csv?'+urlencode(params)
out=p/'public_bridge_2024.csv'
res=subprocess.run(['curl.exe',*(['-x',__import__('os').environ['FETCH_PROXY']] if 'FETCH_PROXY' in __import__('os').environ else []),'-fLsS','--retry','2','--max-time','80',url,'-o',str(out)],capture_output=True)
(p/'public_source.json').write_text(json.dumps(dict(url=url,returncode=res.returncode,error=res.stderr.decode(errors='replace'),sha256=hashlib.sha256(out.read_bytes()).hexdigest() if out.exists() else None),indent=2))


