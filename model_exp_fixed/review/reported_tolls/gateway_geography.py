"""Source geographic, temporal and mode rules from the original Manhattan diary aggregation."""
import csv,gzip,io,math
def market(county):
    if county in {"36047", "36085"}:
        return "Brooklyn"
    if county in {"36081", "36059", "36103"}:
        return "Queens"
    if county.startswith(("34", "42")) or county == "36087":
        return "New Jersey"
    if county.startswith("09") or county in {"36005", "36119", "36079", "36027"}:
        return "Bronx"
    return None

def inside_ring(x, y, ring):
    result = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            result = not result
    return result

def write_gzip(path, header, rows):
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
        with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as out:
            wr = csv.writer(out, lineterminator="\n")
            wr.writerow(header)
            wr.writerows(rows)

def purpose_and_direction(row):
    code = int(row["ODTPURP"])
    if code in (1, 4):
        purpose = "home_work"
    elif code in (2, 5):
        purpose = "home_school"
    elif code in (3, 6):
        purpose = "home_other"
    else:
        purpose = "nonhome"
    return purpose, code not in (4, 5, 6)

def mode_of(row):
    code = int(row["PMODE"])
    if code in (17, 19):
        return "auto", code == 19
    if row["PMODE_R"] in ("2", "3"):
        return "transit", False
    if row["PMODE_R"] == "5":
        return "walk_bike", False
    if row["PMODE_R"] == "4":
        return "for_hire", False
    return "other", False

def distance(a, b):
    # Kilometre-equivalent equirectangular distance. Used only to rank entrances.
    dx = (a[0] - b[0]) * math.cos(math.radians((a[1] + b[1]) / 2))
    return 111.2 * math.hypot(dx, a[1] - b[1])
