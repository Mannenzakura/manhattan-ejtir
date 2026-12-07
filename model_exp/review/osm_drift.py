"""Compare a fresh HTTP response with shipped bytes, ignoring only the OSM root generator."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request
from xml.etree import ElementTree as ET


def compare(left, right):
    if left.lstrip().startswith(b"<"):
        a, b = ET.fromstring(left), ET.fromstring(right)
        if a.tag != "osm" or b.tag != "osm":
            raise ValueError("unexpected root")
        generators = [item.attrib.pop("generator", "") for item in (a, b)]
        same = ET.canonicalize(ET.tostring(a, encoding="unicode")) == ET.canonicalize(ET.tostring(b, encoding="unicode"))
    else:
        a, b = json.loads(left), json.loads(right)
        if not isinstance(a.get("elements"), list) or not isinstance(b.get("elements"), list):
            raise ValueError("missing elements array")
        generators = [item.pop("generator", "") for item in (a, b)]
        same = a == b
    return [*generators, same]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("refetch_csv", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--proxy")
    args = p.parse_args()
    city = Path(__file__).resolve().parents[1]
    layers = {r["source"]: r for r in json.loads((city/"connection_manifest.json").read_bytes())["layers"]}
    opener = build_opener(ProxyHandler({"https": args.proxy})) if args.proxy else build_opener()
    with args.refetch_csv.open(encoding="utf8") as f:
        changed = [r["source"] for r in csv.DictReader(f) if r["status"] == "different" and "api.openstreetmap.org/" in layers[r["source"]]["url"]]
    with args.output.open("w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(["source", "shipped_sha256", "fresh_sha256", "same_bytes", "shipped_generator", "fresh_generator", "same_after_removing_generator"])
        for key in changed:
            layer = layers[key]
            left = (city/layer["carried_as"]).read_bytes()
            digest = hashlib.sha256(left).hexdigest()
            if digest != layer["checksum"]:
                raise ValueError("frozen byte mismatch: " + key)
            with opener.open(Request(layer["url"], headers={"User-Agent":"OpenCity/1.0", "Accept-Encoding":"identity"}), timeout=30) as resp:
                right = resp.read()
            w.writerow([key,digest,hashlib.sha256(right).hexdigest(),left==right,*compare(left,right)])


if __name__ == "__main__":
    main()
