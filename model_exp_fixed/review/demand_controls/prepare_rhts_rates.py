"""Recompute publisher trip rates from the two original RHTS tables, including zero-trip households."""
import argparse
import hashlib
from pathlib import Path
import zipfile

import pandas as pd

RHTS_SHA = "f87c5e3953030fb66d539e2f4e36d44bd23da2b1249a6bcb9c7957a6fa9ccee4"


def prepare(archive, destination):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != RHTS_SHA:
        raise ValueError("Unexpected public-use diary archive")
    with zipfile.ZipFile(archive) as survey:
        households = pd.read_csv(survey.open("CSV/HH_Public.csv"), usecols=["SAMPN", "HHSIZ", "HH_WHT2"])
        trips = pd.read_csv(survey.open("CSV/LINKED_Public.csv"), usecols=["SAMPN", "HHSIZE", "WHT_FAC3"])
    lookup = households.set_index("SAMPN", verify_integrity=True).HHSIZ
    if not trips.SAMPN.map(lookup).eq(trips.HHSIZE).all():
        raise ValueError("Household size mismatch")
    if (trips.WHT_FAC3 < 0).any() or (households.HH_WHT2 <= 0).any():
        raise ValueError("Unexpected expansion weights")
    rows = []
    for size, published in zip([1, 2, 3, 4, None], [4.8, 8.2, 11.4, 17.1, 10.1]):
        hh = households if size is None else households[households.HHSIZ.clip(upper=4) == size]
        trip = trips if size is None else trips[trips.HHSIZE.clip(upper=4) == size]
        rows.append(dict(household_size={None:"all", 4:"4+"}.get(size,str(size)), raw_households=len(hh),
                         raw_trips=len(trip), expanded_households=hh.HH_WHT2.sum(), expanded_trips=trip.WHT_FAC3.sum(),
                         published_trips_per_household=published))
    pd.DataFrame(rows).to_csv(destination, index=False, lineterminator="\n")


if __name__ == "__main__":
    ps = argparse.ArgumentParser(description=__doc__)
    ps.add_argument("--survey", required=True, type=Path)
    ps.add_argument("--output", required=True, type=Path)
    args = ps.parse_args()
    prepare(args.survey, args.output)
