"""Re-fetch the original public-use survey and 1990 Census tract files and verify exact identity."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

SURVEY = 'https://www.nymtc.org/sites/default/files/rfp/AnalysisFiles.zip'
HASHES = {
    'AnalysisFiles.zip': 'c43320aae74988e2bfbd145d7f2870921e9dc1dc92a99da750e0b4dec85e0dd1',
    'tr09_d90_shp.zip': 'f418ac957b5766942402e5e26e2f1afd1570c85682050922ba03b2500aaf30fd',
    'tr34_d90_shp.zip': '90b202904f61a134ca24c2b653e13c64b64faedf0697e6ac363d0357957f8f15',
    'tr36_d90_shp.zip': '74b4ab0cc87ee519d90200885f029e101513432b6ec98013a234d8863a0d42f8',
    'tr42_d90_shp.zip': 'e717b9cda7915cb709dfdc3dfc93a5fe001f16fc04aef3bf11926d6498596dc1'
}

def fetch(target):
    target.mkdir(parents=True,exist_ok=True)
    receipts = {}
    for name, expected in HASHES.items():
        url = SURVEY if name.startswith('Analysis') else 'https://www2.census.gov/geo/tiger/PREVGENZ/tr/tr90shp/' + name
        with urlopen(Request(url,headers={'User-Agent':'OpenCity-SZU-historical-research/1.0', 'Accept-Encoding':'identity'}),timeout=65) as source:
            binary = source.read()
            status = source.status
        digest = hashlib.sha256(binary).hexdigest()
        if digest != expected:
            raise ValueError(f'Publisher bytes changed: {name}, expected {expected}, got {digest}')
        path = target / name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError(f'Existing file differs: {path}')
        if not path.exists():
            path.write_bytes(binary)
        receipts[name]={'url':url,'bytes':len(binary),'checksum':digest,'http_status':status,'fetched_utc':datetime.now(timezone.utc).isoformat(),'detail':'Independently fetched byte-complete original; SHA-256 verified against previous fetch.'}
        (target/'history_receipts.json').write_text(json.dumps(receipts,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--target',type=Path,required=True)
    fetch(parser.parse_args().target)

