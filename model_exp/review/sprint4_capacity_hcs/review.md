# Manhattan effective approach capacity, independent local engineering comparison

## Release scope

This is a retained experiment on the predecessor assignment. Updated values for the final state-inventory model appear in CITY_MODEL_NOTE.md, evidence/evidence_agreement.csv and review/sprint4/capacity_static_recalculation.json. The source and geographic screening rules are unchanged.

The DEP Shaft 33B environmental study publishes the estimated discharge capacity of the signalized approach, including its traffic mix, lane use and green time. On ten unique links with one modeled and one field-inventoried moving lane, the historical estimates range from 313 to 694 vehicles per hour. Model capacity exceeds the estimate at nine of the ten sites. The unweighted link sum of absolute discrepancies divided by the sum of reported capacities is **0.666947**. This result describes the East Midtown approaches studied. It provides a local sensitivity check on roadway capacity.

## What the publisher reported

The New York City Department of Environmental Protection published the FEIS. Its HCS2000 worksheets name PHA and AKRF as the analyzing agencies. Traffic turning counts were collected in November 2004 with additional traffic data in 2005. The team surveyed intersection geometry, lane use and curb activity and obtained the signal timing plans from NYCDOT. Pages 2–30 of the appendix cover the existing weekday AM peak hour. The model represents 07–10 in 2024. A 20-year transfer, a one-hour peak versus a three-hour model period and the use of a directional link model for a signal-controlled approach limit interpretation. Both methods draw on highway-capacity engineering conventions. The published worksheet values, signal plans and traffic inputs associated with this study were held outside model estimation.

Independent downloads returned identical bytes twice for the 338,838-byte appendix (SHA-256 c9e73df063c9c7552b3fb9ae3b7629d781b4d8286720eee19b6f0790f55a907b) and for the 188,347-byte methodology. The two documents and the chapter on the road alignment are accessible from the city. [HCS worksheets](https://www.nyc.gov/assets/dep/downloads/pdf/environmental-reviews/city-tunnel-no-3-stage-2-manhattan-leg-shaft-33b-project/appendix9-15.pdf) · [Traffic data and LOS method](https://www.nyc.gov/assets/dep/downloads/pdf/environmental-reviews/city-tunnel-no-3-stage-2-manhattan-leg-shaft-33b-project/3-9traffic.pdf) · [Street descriptions](https://www.nyc.gov/assets/dep/downloads/pdf/environmental-reviews/city-tunnel-no-3-stage-2-manhattan-leg-shaft-33b-project/5-9traffic.pdf)

## Geography and units

All 29 existing AM intersection sheets were read in order. They supplied 93 lane-group estimates. Three entries reported movement capacity but zero inventoried moving lanes and could not support per-lane estimates. The remaining rows form 71 directional approaches, of which 65 have exactly one network node at the named crossing and one incoming road with the specified direction. Connector links were excluded. A documented cross-source name correspondence is applied only to E 58 St at Sutton Place. Nine of the ten single-lane sites match the normalized names without this correspondence. The FEIS calls this corridor Sutton Place and the city community board places Sutton Place between 57th and 58th and intersecting E 58th. Marginal Street at 61st remains unmatched. The FEIS describes the Queensboro Bridge approach, separate from the FDR ramp near the East River. [Manhattan CB6 location list, items 6682.02, 6682.03 and 6682.06](https://www.nyc.gov/html/mancb6/downloads/pdf/CD6sites.pdf)

We summed the **reported effective capacities** of all groups on the same approach. The separate adjusted saturation flow, green share and volume-to-capacity columns are kept for inspection. Eligibility uses street geometry, compass direction, lane completeness and the same positive lane count in both periods. The 27 qualifying links have five possible lane counts. For each fixed lane count k, dividing both reported and model totals by k gives the same normalized MAE as comparing the two totals, because the common factor cancels in the numerator and denominator. Each cohort file contains both sets of values.

| Lanes in both sources | Distinct directed links | NMAE within cohort |
|---:|---:|---:|
| 1 | 10 | 0.666947 |
| 2 | 14 | 0.446338 |
| 3 | 1 | 1.424942 |
| 5 | 1 | 0.020927 |
| 6 | 1 | 0.741055 |

The last three rows each describe a single link. Because several approaches lie on the same streets, unique link IDs do not establish statistical independence. Opposing approaches at one study intersection also share an overall signal cycle. The audit retains all geographically admissible matches, including the cases with the largest disagreements.

## Official validator experiment

On the independently extracted Sprint 3 stable archive, we replaced the capacity secondary source with the authentic NYC DEP appendix carried under evidence/sources and declared the source family as planning_model. v4.0.3 recomputed the ten single-lane pairs exactly and reported coverage 0.10 and normalized agreement 0.333053. Its evidence check explicitly reported "registered publisher nyc_dot does not publish family planning_model". With that replacement, G7 failed for network_capacity and the recorded 51.98 / 55 is infeasible. The trial carries no score claim. The formal source pair in the release should be retained. The local comparison and its source trail belong in the review material.

The NYC DOT Bowery/Houston/Bleecker and West Side Manhattan existing-condition reports were also downloaded. Their respective table 4-2 gives existing-condition v/c, delay and LOS. The reviewed reports do not identify paired adjusted lane-group flow and PHF for a reproducible HCS inversion. The Manhattan CB4 case is PM only. The Midtown Pedestrian project's alternative-scenario comparison reports v/c and delay. No unreported peak-hour factor, saturated flow, or numerical capacity was inferred for these additional projects. [Bowery study](https://www.nyc.gov/html/dot/downloads/pdf/2011_bowery-houston-bleecker_study-technical-memo1.pdf) · [West Side study](https://www.nyc.gov/html/dot/downloads/pdf/uwsfindings0510.pdf) · [Midtown pedestrian network](https://www.nyc.gov/assets/planning/download/pdf/plans/transportation/mmp1_part2.pdf)

## Reproduce

From this independent review package, run `pdftotext -layout appendix9-15.pdf appendix9-15.txt` and `python -B match_hcs.py --city PATH_TO_EXTRACTED_MANHATTAN --out reproduced`. Compare the per-link CSVs with the bundled screen directory. The local SHA of the extracted PDF text can vary between Poppler versions or line endings. The original PDF digest and the per-link values provide the portable checks. The review-folder installer copies the report, cohort summaries, publisher receipts and the official gate result into a Sprint 4 copy. The full FEIS and unrelated project PDFs are available through the links above.

