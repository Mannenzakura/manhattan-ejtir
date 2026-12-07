# Observed AM street speeds on five Wednesdays

Across 33 direction-matched Manhattan blocks, the mean observed speed was 17.788 km/h. The private-vehicle assignment predicted a higher operating speed on all 33, with mean absolute error 22.208 km/h. Sampling was limited to streets with city E-ZPass readers, to tagged traversals and to five autumn Wednesdays. Differences can reflect intersection control, demand scope or sampling, and the observations do not isolate an individual cause.

| Model-year 2024 date | Reader records | Reader pairs | Eligible blocks |
|---|---:|---:|---:|
| October 2 | 27,540 | 180 | 27 |
| October 9 | 27,540 | 180 | 27 |
| October 16 | 27,720 | 180 | 23 |
| November 6 | 27,540 | 180 | 22 |
| November 13 | 27,720 | 180 | 21 |

An independent query counted 138,060 raw records. Two retrievals of the complete ordered data returned identical bytes. The 120 eligible link-days give 33 unique physical links. Five links have one qualifying date, three have two, six have three, four have four and fifteen have five. Daily source eligibility and rejection reasons are in `reader_date_audit.csv`. `eligible_link_days.csv` links raw reader IDs to model IDs. `link_support.csv` maps each final model ID to all contributing dates. `date_summary.csv` lists every selected reporting timestamp in New York local time.

The official comparison uses every eligible link. Equal daily weights are applied to travel time per kilometre before converting back to speed. The official kit recomputed normalised MAE of 1.248490 with coverage 33/200 = 0.165. The one-minus agreement scale clips at zero, so these pairs add zero validation credit. For the 15 links usable on all five dates, NMAE is 0.894904; the complete sensitivity table is provided in `support_sensitivity.csv`. A single-date sample for October 9 is preserved for provenance and its 27 comparisons reproduce exactly. All five source dates enter the formal comparison only through the single citywide data product. Dates, fitted delay allowances and the earlier street-restricted queries have no separate weight in the agreement table.

The four frozen FDR travel-time corridors span 68, 72, 70 and 68 directed model links. A corridor traversal supplies one travel time across the chain. Dividing it among links would require unobserved within-corridor speeds. The FDR audit remains available as a corridor diagnostic. [NYC DOT Traffic Speeds](https://data.cityofnewyork.us/Transportation/DOT-Traffic-Speeds/i4gi-tjb9)

Run `python -B pipeline/five_day_speeds.py --bundle .` in the submission directory to reproduce the formal observation file and all detail tables. Run `python -B evidence/speed_universe/audit_speed_universe.py --bundle .` to independently check every original retained window speed, all five older source extracts and every unique link mean. Data redistribution is under NYC Open Data terms. The frozen query, timestamps, byte counts and checksums for the complete original CSV and a separate count query are stored in the receipts here and in the source manifest. [NYC DOT Midtown in Motion source](https://data.cityofnewyork.us/d/7ank-n7rd) · [NYC Open Data terms](https://opendata.cityofnewyork.us/overview/#termsofuse)
