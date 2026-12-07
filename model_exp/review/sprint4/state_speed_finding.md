# NYSDOT 2024–25 speed-summary screen

**Decision.** Retain the existing 23-link night-observation validation of free speed. Neither year of the state geodatabase has a Manhattan location with a measured average, median or 85th percentile available. The two statewide layers are useful for checking roadway records. There are zero new matched speed observations for the official agreement file.

| Field or check | 2024 layer | 2025 layer |
|---|---:|---:|
| New York County records | 892 | 894 |
| Unique county station codes | 876 | 878 |
| Positive speed-count year in county | 24 | 24 |
| Positive posted limit in county | 694 | 698 |
| Positive mean / P50 / P85 in county | 0 / 0 / 0 | 0 / 0 / 0 |
| Positive P85 across all New York State | 3,079 | 3,973 |
| Any positive state speed summary on a geometry touching Manhattan borough | 0 | 0 |

The county selection by text FIPS 061 gives identical record IDs to the RC-station 04_ prefix in 2024 and numeric county FIPS 61 in 2025. A spatial check independently tests every statewide feature with at least one positive speed statistic against the full Manhattan borough polygon in EPSG:26918. P85 is null for all the borough's county rows.

The state field dictionary defines the speed-count year as the most recent year of a speed count and the limit as the posted speed at the counting site. The measured percentiles summarize passing vehicles at that specific count location. The layers contain no clock hour to identify uncongested observations. Both releases report 17 count-year flags from 2022, three from 2021, three from 2020 and one from 2017. All 17 2022 station IDs already occur in our original state 15-minute speed-bin review. That review found four surface-street directions fit for a descriptive point-speed interval check. At Queensboro, the coordinate candidate is a different bridge deck: the site says lower roadway and link 17978 is the upper entrance. The seven older years flagged in the new GDB likewise do not supply a published numeric speed in this release. [State field definitions](https://www.dot.ny.gov/divisions/engineering/technical-services/highway-data-services/hdsb/repository/Count_Statistics_Field_Definitions.pdf)

The state data's speed-limit fields overlap the information used to construct model speeds. Counting those posted values as held-out measured speeds would misstate independence. The existing NYC DOT overnight speed comparison has separate physical observations. No held-out state observation qualifies for a new V row, so replacing that source or modifying the evidence matrix would have no measurement basis. The packaged GDB has 52,681,556 bytes. Two downloads yielded SHA-256 60e06be25df42d681be5b42eac89040d2904cb95c79c301c7f795c2b3f2b3a2d. [NYSDOT source and downloads](https://www.dot.ny.gov/re/tdv)

For the counts, run `python -B inspect_county.py` and `python -B county_crosscheck.py` using the unpacked GDB under Sprint 4 provenance. The full county-year flags are in county_stations_year_only.csv and the independent statewide tests in county_crosscheck.json.

