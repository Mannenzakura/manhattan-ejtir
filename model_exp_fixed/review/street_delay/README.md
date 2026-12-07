# Can excess travel time transfer to a different Manhattan street?

At the same AM time of day, adding one empirically fitted allowance to v2's assigned block time reduced travel-time MAE from **33.16 to 19.20 seconds** on two streets and two Wednesdays excluded from training. This is a diagnostic estimate of street-block travel time. No official road parameter, path, flow, equilibrium certificate or formal validation score was changed.

| Held-out Wednesday | Street | Eligible blocks | Baseline MAE (s) | Fitted allowance MAE (s) | Fixed signal scenario MAE (s) |
|---|---|---:|---:|---:|---:|
| November 6 | 49th | 4 | 33.58 | 10.21 | 22.33 |
| November 6 | 57th | 11 | 44.31 | 34.54 | 38.10 |
| November 13 | 49th | 3 | 28.62 | 15.40 | 17.37 |
| November 13 | 57th | 11 | 26.13 | 16.65 | 19.32 |
| **Street/day equal weight** | | | **33.16** | **19.20** | **24.28** |

The aggregate improvement was 42.1%. Mean signed time error (prediction minus observation) changed from −33.07 to −4.57 seconds. Mean absolute speed error changed from 22.20 to 6.43 km/h; signed speed error changed from +22.05 to −2.35 km/h. Of 29 matched link-days, 22 individually improved. Two independent groupings (two streets and two dates) are too few to give a defensible citywide confidence interval.

## Calibration and evidence

Training used 23rd, 34th and 42nd Streets on October 2 and 16, 2024. Across 11 distinct links and 20 link-days, the three street medians for observed minus modeled time were 94.40, 11.72 and 28.49 seconds. Their median, 28.49 seconds, was frozen before download of the new November observations. No test street, link, reader or date appeared in training. Prior inspection of the v2 October 9 dataset, including readers on all five streets, had already shown general speed overestimation; the new dates provide a genuinely new test of the declared correction. V2's generic AM model is applied to each morning over 07:00–10:00 New York local time. Dates include the autumn daylight-saving transition.

The data source publishes rolling travel-time medians for tag-equipped vehicles. We verified all acquisition hashes, checked the independent publisher counts, retained the existing source geometry and recomputed unique directional one-block geometry matches. In each morning we selected 11 nonoverlapping 900-second windows. A reader must meet the three-tag condition and the earlier speed/time consistency checks in at least half of those windows and span all three clock hours. November 6 and 13 had 5,661 and 5,698 publisher rows. Of 37 reader pairs and 24 unique geometric matches on both days, 15 and 14, respectively, had enough observations. The two test days cover 15 unique modeled links. [NYC DOT E-ZPass Readers 2024](https://data.cityofnewyork.us/d/7ank-n7rd)

The prespecified 11.25 s scenario applies the expected stationary wait under a hypothetical 90-second cycle, half of it red, with independent uniform arrivals and no queue. Actual cycle lengths, offsets, queue lengths and green splits were unavailable. In the public accessible-pedestrian-signal inventory through 2023, the named downstream intersection lies within 12 m on five of the 11 training links and four of the 15 held-out links. The inventory has partial coverage. Even a dated signal location establishes presence only. Other sources of block delay include traffic that the private-auto assignment omits, turning, curb activity and the probe sample. The observed time is an equal-weight average of interval medians. No comparison to the arithmetic mean of all vehicle trips is possible without their individual times.

The official v4.0.3 standard BPR check reconstructs link time from length, free speed, flow and capacity. Empirical operating-time residuals are not evidence that a posted or free-flow speed is incorrect. An independently calibrated signal-control assignment would require data beyond these two test streets and a compatible, revalidated cost formulation.

## Offline reproduction

From this review directory CITY can be set to `../..`. Set CITY to the path of the extracted `manhattan` folder from `SZU_OpenCity_Manhattan_verified_v2.zip`. The comparison imports that release's geometry and quality checks and reads its model and original geometry sources. With Python 3.11 run the following in this directory.

```text
python -B blocked_delay.py train --city CITY
python -B blocked_delay.py test --city CITY
python -B audit.py --city CITY
```

All four original observations and publisher count responses with timestamped receipts are in `raw/`. To re-fetch exact publisher queries use `python -B fetch.py train` and `python -B fetch.py test` in a fresh copy without `raw/`. Each stored receipt includes a dated query and SHA-256. `results/test_group_results.csv` lists every reported group. The two reader-audit CSV files include all rejections. `protocol.md` records the selection rule, comparison metrics and acceptance condition. This research replay stands independently from the competition's Stage-1 scorer.

[Supplemental source crosswalk](sources.csv) records the four date-bound NYC DOT extracts, four original publisher count responses and the two previously carried data products used for position and geometry. Model-link geometry and the AM assignment come from this release's model tables.
