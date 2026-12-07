"""Optionally reproduce the NYSDOT inventory CSV from the carried original PDF (PyMuPDF >=1.24)."""
import argparse
import bisect
import csv
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path


def extract(pdf_path, output):
    import pymupdf
    starts = [0,45,76,107,251,421,572,610,648,685,712,745,767,792,820,849,877,909,939,972]
    columns = ("dot_id state_route county_road street from_desc to_desc begin_mp end_mp length_mi "
               "divided lanes dir_code one_way pavement_type pavement_width shoulder_width median_type "
               "median_width fc nhs").split()
    rows = []
    with pymupdf.open(pdf_path) as doc:
        for index,page in enumerate(doc, 1):
            lines = defaultdict(list)
            for x,y,_,__,word,*_other in page.get_text("words"):
                lines[round(y,1)].append((x,word))
            for words in lines.values():
                if not any(x < 20 and re.fullmatch(r"\d{6}",word) for x,word in words):
                    continue
                fields = [[] for _ in columns]
                for x,word in sorted(words):
                    fields[bisect.bisect_right(starts,x)-1].append(word)
                row = {name:" ".join(values) for name,values in zip(columns,fields)}
                rows.append(dict(row,pdf_page=index))
        totals = doc[-1].get_text()
        if "497.40" not in totals or "1,167.13" not in totals:
            raise ValueError("Unsupported inventory edition")
    if (len(rows) != 2229 or sum(Decimal(r["length_mi"]) for r in rows) != Decimal("497.40")
            or sum(Decimal(r["length_mi"])*int(r["lanes"] or 0) for r in rows) != Decimal("1167.13")):
        raise ValueError("Inventory did not reproduce its published totals")
    with output.open("w",newline="",encoding="utf8") as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    extract(args.pdf,args.output)
