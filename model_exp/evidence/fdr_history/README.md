# FDR Drive travel time on held-out Wednesdays

On two later Wednesdays, a history-only benchmark gave lower average absolute morning travel-time error than the frozen Manhattan assignment on each of six comparable corridor-days. When each date and direction receives equal weight, the error changes from **2.986 to 1.490 minutes** across four date-direction groups. It is a supplemental prediction for three FDR corridors with enough calibration data. It does not change the route assignment, OD flows, congestion equation, or competition score.

## Design and observations

The training dates were 2 and 16 October 2024. The test dates were 23 and 30 October. The 9 October data were retained exclusively for the earlier geometric matching and a separate diagnostic. On each date the four preselected FDR IDs were queried for 07:00–10:00 and 02:00–05:00 in New York local time, end exclusive. The ten original CSV responses contain 1,428 source rows. Each has a pinned request, independent server count, retrieval timestamp and SHA-256 receipt. The published dataset title is **DOT Traffic Speeds**, reference `i4gi-tjb9`; the longer free-text alias in the originally frozen protocol is imprecise. All retrievals use the same correct dataset identifier. [NYC Open Data](https://data.cityofnewyork.us/Transportation/DOT-Traffic-Speeds/i4gi-tjb9) · [DOT field metadata](https://www.nyc.gov/html/dot/downloads/pdf/metadata-trafficspeeds.pdf)

The target is the mean reported corridor traversal time in minutes across distinct five-minute clock slots. A window must have at least 18 eligible slots out of 36. The primary analysis uses positive speed, positive time and `status=0`. The sensitivity analysis uses all positive speeds and times. DOT describes the status field as a system artifact. The restriction is a team screening choice. A complete four-corridor window normally has 144 rows; 30 October AM delivered 132. Each corridor had 33 source slots that morning.

The four directional chains came from the earlier FDR-only geometric check. Their component links still connect in order and the fractional first and last links replicate the published AM assignment and uncongested travel times. The script checks every distinct source polyline against the frozen reference across all ten windows, including coordinate count, declared name, direction and the separate human-readable geometry. The historical benchmark for a corridor averages its two eligible calibration-day AM means (the two-observation median). Both calibration dates must qualify. The prediction file was written before test data were acquired (SHA-256 `3ec7503f71852b9f7782cccf5e0c94279d1e6cf92c2e5c38eb62d887cb6dd1c7`).

## Primary morning comparison

Times are minutes. Parentheses in the observation columns give eligible five-minute slots. A dash means a required window did not meet the predeclared count.

| NYC corridor | Static AM | Frozen history | Oct 23 observed | Oct 30 observed |
|---|---:|---:|---:|---:|
| 4616328 north, Catherine Slip to 25th | 4.229 | 7.966 | 7.337 (36) | 8.485 (33) |
| 4616329 north, 25th to 63rd | 2.919 | 5.480 | 4.925 (36) | 5.695 (33) |
| 4616332 south, 63rd to 25th | 2.940 | — | 4.219 (35) | — (10) |
| 4616333 south, 25th to Catherine Slip | 4.222 | 4.657 | 6.286 (35) | 8.030 (31) |

The static assignment underestimated all seven eligible observed corridor-days. Its mean absolute error was 2.757 minutes across these seven. On the six pairs for which the frozen historical predictor was available, the corresponding MAEs were 3.003 and 1.153 minutes (61.6% lower for the history benchmark). Corridor 4616332 had only nine eligible morning slots on the first calibration date and did not receive a primary forecast. When the status filter was removed, all eight test observations and forecasts qualified. Matched MAEs then were 2.755 and 1.068 minutes.

Adjacent northbound corridors reported precisely the same speed in all 69 simultaneous nonmissing morning slots across the two test dates. The two southbound corridors did so in all 35 simultaneous slots on 23 October and one of eight on 30 October. Shared reporting precludes treating the four sensors as independent replications. The direction-balanced sensitivity first averages absolute errors over the available matched corridors for each date/direction and then gives those four groups equal weight. The 50.1% improvement under that convention is descriptive. Two October Wednesdays cannot establish seasonal, network-wide or statistical generalization.

## Night check

Only the two northbound corridors on 30 October met the primary night screen, yielding static uncongested MAE 0.469 minutes. Under the positive-only policy, five corridor-days qualified and the MAE rose to 26.392 minutes. On 23 October the northbound positive-only means were 78.818 and 59.135 minutes; each had just four `status=0` slots. The data give no unambiguous explanation for these exceptional values. These night periods do not validate the entire network's free-flow parameters.

## Offline reproduction

Python 3.11 or newer; standard library only. The frozen chains and model times suffice to rerun all date comparisons. For an optional fresh recomputation of the geometry-chain reference, pass the original Manhattan model and October 9 source to `freeze_chains.py`.

```text
python -B experiment.py train
python -B experiment.py evaluate
python -B shared_streams.py
python -B test_fdr.py -v
```

The test suite reproduces the frozen predictor with the test and diagnostic files physically absent. It also checks the 17/18-slot boundary, duplicate rows, aggregation within a slot, data masks, original file hashes and rejection of changed geometry or overlapping dates. `results/corridor_day_comparisons.csv` contains every date, corridor, window and quality rule, including the excluded windows. `results/evaluation.json` contains source hashes and the paired and unpaired MAEs. `results/shared_speed_diagnostics.csv` and `results/direction_balanced_sensitivity.json` record simultaneous speeds and sensitivity to directional weighting.
