# Manhattan subway service check

For a hypothetical passenger arriving uniformly between 08:00 and 09:00 New York time, the integrated timetable reduced the Manhattan Island mean absolute error against a vehicle-passage journal on both Wednesdays. Each observation unit is one station, route and direction. The reported counts include repeated passages of the same train at different stations.

| Day in October 2024 | Comparable units | Vehicle passages | Previous frequency rule MAE | Timetable rule MAE |
|---|---:|---:|---:|---:|
| Wed 9 | 546 | 5,349 | 1.138 min | 0.994 min |
| Wed 16 | 538 | 5,223 | 1.950 min | 1.802 min |

The previous rule uses 30 divided by the maximum hourly outgoing branch count. The timetable rule integrates the wait until the next scheduled train, including the departure after 09:00. The October 16 baseline likewise uses the October 16 schedule within the original geographic scope. Per-date reports include alternate clocks, filtering, frequency weighting and a common 09:25 cutoff. The entries are supplementary diagnostics and enter no gate, scored evidence declaration, or model-fitting step. [Comparison design](comparison_design.md) · [Full October 9 results](expected/2024-10-09.json) · [Full October 16 results](expected/2024-10-16.json)

## Reproduce

Download the two original **daily CSV archives** below to one directory and retain the filenames shown. The comparison verifies SHA-256 before parsing either file. The local October 9 timetable and station/frequency tables come directly from the packaged city. The six compressed October 16 responses are under `schedule_2024-10-16/`. Decompression returns the original state-published page bytes. The comparison validates each digest, joins pages in increasing offset, retains a single header, checks the agency count and validates the combined digest. [Download instructions](https://subwaydata.nyc/programmatic-access) · [Exact URLs, hashes and page receipts](sources.json)

| Local filename | Retrieve |
|---|---|
| `subwaydatanyc_2024-10-09_csv.tar.xz` | [October 9 immutable archive](https://data.subwaydata.nyc/2024-10/subwaydatanyc_2024-10-09_csv_3a9a05519549.tar.xz) |
| `subwaydatanyc_2024-10-16_csv.tar.xz` | [October 16 immutable archive](https://data.subwaydata.nyc/2024-10/subwaydatanyc_2024-10-16_csv_a22340065b16.tar.xz) |

From the city root, in the Python environment used to run the submitted model, replace `PATH_TO_ARCHIVES` and `PATH_TO_OUTPUT` with local directories. The two runs use distinct output directories.

```text
python evidence/transit_service_audit/compare_service.py --city-dir . --rt-dir "PATH_TO_ARCHIVES" --date 2024-10-09 --out "PATH_TO_OUTPUT/2024-10-09"
python evidence/transit_service_audit/compare_service.py --city-dir . --rt-dir "PATH_TO_ARCHIVES" --date 2024-10-16 --out "PATH_TO_OUTPUT/2024-10-16"
```

Each invocation compares all output metrics with the packaged reference, reports agreement and exits with an error on any mismatched field. Add `--platform-details` to generate three platform-level CSV files locally. These optional files contain train service summaries only.

## Provenance and interpretation

The MTA publishes the static and supplementary schedule in the New York State Open Data catalog. The October 16 pages are reader-verifiable copies, credited to the MTA. The Open NY terms permit reuse subject to applicable laws, other applicable terms and the preservation of proprietary notices. Attribution here identifies the data provider. State and transit agency endorsement is not implied. [MTA catalog](https://data.ny.gov/d/ebrw-j62c) · [Open NY Terms of Use](https://data.ny.gov/download/77gx-ii52/application/pdf)

Subway Data NYC independently archives the MTA's GTFS-realtime feed. The two archive links, source credits and checksums are retained here. The publisher asks public projects to cite the archive; an explicit redistribution license for its derived CSV archives was not identified. The raw archives are obtained directly by the reader. The schedule and live feed share an upstream agency. The measurement is the feed update on which a train's stop disappears, subject to gaps, rerouting, polling lag and passage filters. The check supports vehicle service and uniform-arrival waiting time for these two dates. Individual passenger waits, passenger counts and year-round reliability require additional evidence. [Archive project](https://subwaydata.nyc/) · [Journal method](https://subwaydata.nyc/how-it-works) · [Data schema](https://subwaydata.nyc/data-schema)
