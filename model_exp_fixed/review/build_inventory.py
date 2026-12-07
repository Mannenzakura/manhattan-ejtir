"""Build and verify the release's source rights inventory and SHA-256 manifest."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

CITY = Path(__file__).resolve().parents[1]


def fingerprint(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def file_hashes():
    excluded = {"CHECKSUMS.sha256"}
    return {p.relative_to(CITY).as_posix():fingerprint(p) for p in sorted(CITY.rglob("*"))
            if p.is_file() and p.relative_to(CITY).as_posix() not in excluded
            and "__pycache__" not in p.parts and p.suffix.lower() not in (".pyo",".pyc")}


def rights():
    fields = ["source","layer","source_family","license","url","checksum","bytes","time_span","spatial_extent","redistribution","packaged_reference"]
    with (CITY/"RIGHTS_AND_LICENSES.csv").open("w",newline="",encoding="utf8") as f:
        w = csv.DictWriter(f,fieldnames=fields,extrasaction="ignore")
        w.writeheader()
        recorded = set()
        for r in json.loads((CITY/"connection_manifest.json").read_bytes())["layers"]:
            ref = r.get("carried_as") or r.get("fetch_record")
            if not ref or not (CITY/ref).is_file():
                raise ValueError("Missing source or receipt: " + r["source"])
            w.writerow({**r,"packaged_reference":ref})
            recorded.add((r["url"],r["checksum"]))
        with (CITY/"review/street_delay/sources.csv").open(encoding="utf-8-sig",newline="") as g:
            for r in csv.DictReader(g):
                if (r["url"],r["sha256"]) in recorded:
                    continue
                w.writerow(dict(source=r["source_file"],layer="Supplemental street delay: "+r["use"],source_family=r["publisher"],
                                license=r["license"],url=r["url"],checksum=r["sha256"],bytes=r["bytes"],time_span=r["time_span"],
                                spatial_extent=r["spatial_extent"],packaged_reference="review/street_delay/sources.csv"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify",action="store_true")
    args = p.parse_args()
    listing = CITY/"CHECKSUMS.sha256"
    if args.verify:
        expected = {line.split("  ",1)[1]:line[:64] for line in listing.read_text(encoding="utf8").splitlines()}
        actual = file_hashes()
        errors = sorted(k for k in set(expected)|set(actual) if expected.get(k)!=actual.get(k))
        if errors:
            raise SystemExit("Checksum mismatches: " + ", ".join(errors))
        print(f"Verified {len(actual)} files")
    else:
        rights()
        listing.write_bytes("".join(f"{v}  {k}\n" for k,v in file_hashes().items()).encode("utf8"))
