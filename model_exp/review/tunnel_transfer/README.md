# Can a historical tunnel profile transfer across locations and months?

At these two Manhattan portals, the same-direction October profile from the *other* tunnel predicted November toll-passage timing more closely than the frozen OD departure profile. Equal-weight mean absolute share error across four gateway directions was **9.84 percentage points for the frozen model, 4.84 for the fixed 50:50 mean, and 2.07 for transferred history**. Both alternatives had lower mean four-period error than the frozen model on each of the 50 eligible complete direction-days.

| November test portal | Direction | October days at other portal | November complete days | Frozen OD | 50:50 | Other portal history |
|---|---|---:|---:|---:|---:|---:|
| Queens–Midtown | Inbound | 12 | 17 | 8.77 | 4.17 | 1.41 |
| Queens–Midtown | Outbound | 5 | 17 | 9.67 | 4.62 | 2.25 |
| Hugh L. Carey | Inbound | 22 | 3 | 9.54 | 4.59 | 2.26 |
| Hugh L. Carey | Outbound | 22 | 13 | 11.39 | 5.99 | 2.37 |

All error entries are percentage points. For each test direction-day, normalize observed MTA two-axle passenger-car counts separately, compute the mean absolute error across AM (07–10), MD (10–16), PM (16–19), and NT (all remaining local hours), then average the daily errors within that direction. The primary number weights the four directions equally. This deliberately gives the three-day Carey inbound result the same weight as the seventeen-day Queens–Midtown inbound result.

The October training profile pools raw counts across complete weekdays before normalizing. The training facility always differs from the test facility, with both directions interpreted relative to Manhattan. The frozen model supplies its own test portal's OD shares. Both variants and the zero-hour shift were fixed before inspecting the November observations. November contributes only the evaluation targets. October 14 and November 5, 11, 28 and 29 are excluded with weekends; these are declared calendar exclusions. We require all 24 hourly rows separately for each facility-direction-date; absent records are not imputed. October retained 61/88 and November 50/68 eligible direction-days. Calendar selection and missing hours may affect the result.

This is a retrospective timing check of two toll facilities observed by one public system in adjacent months. The model measures auto-person departures tagged to a gateway, the toll feed measures vehicle passages. Trip exposure, timing, car occupancy and route choice can differ. The experiment tests share shape, not occupancy, total volume, full-city departure rates, causal effects or independent source families. The 50 direction-days involve 17 calendar dates; nearby directions/days can be correlated. We report directional variation and individual days without a significance claim. Counts of wins are descriptive. Extending the profile to unobserved corridors and full-year demand requires further data.

## Reproduction

From this directory inside an extracted city, run `python -B replay.py`. It finds the original October and November files in the city's source manifest, checks hashes, rechecks all 16 October period totals against the frozen no-shift table, and recreates the four diagnostic CSV files and summary.json. For standalone use run `python -B transfer.py --october OCT.csv --november NOV.csv --model-shares tunnel_period_shares.csv --output OUT`. The source receipt contains the exact November query, two matching HTTP responses and the SHA-256 hash. The October query and receipt belong to the existing tunnel period study. Neither month nor profile changes the submitted demand outputs, matrix or agreement table.

[Metropolitan Transportation Authority hourly crossing data](https://data.ny.gov/d/ebfx-2m7v) · [Open NY Terms of Use](https://data.ny.gov/dataset/OPEN-NY-Terms-Of-Use/77gx-ii52)
