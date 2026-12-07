"""Re-fetch the exact public URLs in the release and compare bytes without retaining another dataset."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlsplit


def check(layer, proxy, timeout=90):
    expected = layer["bytes"]
    row = dict(source=layer["source"], expected_bytes=expected, expected_sha256=layer["checksum"],
               checked_utc=datetime.now(timezone.utc).isoformat(), status="", bytes_received=0,
               downloaded_sha256="", http_status="", detail="")
    try:
        handlers = [urllib.request.ProxyHandler({"https":proxy,"http":proxy})] if proxy else []
        request=urllib.request.Request(layer["url"],headers={"User-Agent":"OpenCity/1.0","Accept-Encoding":"identity"})
        if urlsplit(layer["url"]).scheme not in {"https","http"}:raise ValueError("non-HTTP source")
        with urllib.request.build_opener(*handlers).open(request,timeout=timeout) as response:
            row["http_status"]=response.status
            digest=hashlib.sha256()
            while chunk:=response.read(262144):
                row["bytes_received"]+=len(chunk)
                if row["bytes_received"]>expected+1048576:
                    row["status"]="length_limit"
                    return row
                digest.update(chunk)
            row["downloaded_sha256"]=digest.hexdigest()
            row["status"]="identical" if row["bytes_received"]==expected and row["downloaded_sha256"]==layer["checksum"] else "different"
    except Exception as exc:
        row["status"]="unavailable"
        row["http_status"]=getattr(exc,"code","")
        row["detail"]=str(exc)[:250]
    return row


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--proxy")
    parser.add_argument("--timeout",type=int,default=90,help="HTTP socket timeout in seconds (including waiting for a historical query)")
    parser.add_argument("--retry-unavailable",action="store_true")
    args=parser.parse_args()
    if args.timeout<=0:
        parser.error("--timeout must be positive")
    layers=json.loads(args.manifest.read_bytes())["layers"]
    previous={}
    if args.retry_unavailable:
        with args.output.open(encoding="utf-8") as f:previous={r["source"]:r for r in csv.DictReader(f)}
    def reusable(layer):
        row = previous.get(layer["source"], {})
        return (row.get("status") in {"identical", "different", "length_limit"}
                and row.get("expected_sha256") == layer["checksum"]
                and int(row["expected_bytes"]) == layer["bytes"])
    todo = [layer for layer in layers if not reusable(layer)]
    with ThreadPoolExecutor(max_workers=4) as executor:
        for row in executor.map(lambda r:check(r,args.proxy,args.timeout),todo):
            previous[row["source"]]=row
    args.output.parent.mkdir(parents=True,exist_ok=True)
    rows=[previous[r["source"]] for r in layers]
    with args.output.open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    from collections import Counter
    print(dict(Counter(r["status"] for r in rows)))


if __name__=="__main__":main()
