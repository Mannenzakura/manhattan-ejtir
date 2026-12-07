# Manhattan dining activity and restaurant locations

Across 47 core cells, the spatial rank correlation between weighted dining trip ends and inspected restaurant establishments is **0.822**. The total variation distance between their spatial shares is **0.225**, meaning 22.5% of the normalized mass would have to change cells to align the two distributions. Dining contributes **8.34%** of all modeled core attraction ends. The comparison supports the broad distribution of this activity while showing substantial differences in its concentration across cells.

## What is measured

The NYMTC/NJTPA 2010–2011 public linked-trip diary distinguishes restaurant/diner meal activity, code 21 at either end, also coded 7 in the aggregated purpose field. We reconstructed the submitted production–attraction convention. A non-home destination and the nonhome end of a home-based trip supply the attraction. For a meal followed by a return trip home, this is the reported origin. The 1,225 core records include 908 destination-direction meal ends and 317 meal-to-home return ends, reported by 697 distinct households. One outing can generate more than one PA end. The diary releases tract locations. Each endpoint uses the same 2010 Census tract internal point, frozen S2 cells, shoreline and gateway logic as the submission. A positive sample appears in 45 of 47 cells. All 47 enter every primary comparison. [Survey, manual and regional results](https://www.nymtc.org/20102011-regional-household-travel-survey)

NYC DOHMH's public inspection file yielded 6,001 unique restaurant/cafeteria permits in the same core cells. We independently geolocated those permits using the exact raw snapshot carried in the model. Coordinates represent establishments with inspections during 2024 that remained present in the extract in November 2026. A permit gives no number of customer visits or seats. The survey and licensing data are more than a decade apart, and a tract internal point may fall in a different S2 cell from the actual restaurant. [NYC DOHMH inspection registry](https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j/about_data)

| Activity and support | Spearman rank correlation | Total variation |
|---|---:|---:|
| All 47 cells, weighted dining PA ends | .822 | .225 |
| All 47 cells, unweighted dining records | .830 | .182 |
| Only dining destinations in physical travel direction | .810 | .237 |
| Only return-home legs with a dining origin | .765 | .307 |
| Home–other dining PA ends | .762 | .280 |
| Non-home dining PA ends | .819 | .253 |
| Five frozen L10 parents after aggregating the 47 core cells | .900 | .086 |

Omitting each core cell in turn gave rank correlations of .810–.841. Omitting each dining household in turn gave .798–.830. These ranges measure sensitivity to omitted observations. The sample and the spatial correlations do not establish a population confidence interval.

## Conservation and regional checks

The raw replay processed 17,499 source trip records and independently applied the declared workplace calibration. All 360 zone-by-purpose attraction totals, plus their pre-calibration counterparts, match the submission within 5 × 10⁻¹⁰ expanded trips. The 47 core cells contain 8,436,792.56 expanded PA attraction ends. Their disjoint components are 2,212,735.69 home–work, 384,748.27 home–school, 703,431.85 dining and 5,135,876.76 remaining ends. Each dining observation was outside the workplace reweighting. Only home–work and home–school denote the model's home-based purpose classes. The remainder contains other non-home activities, including some work and school destinations.

As a source-side check, the original 143,925 regional rows reproduce the publisher's four displayed work/non-work shares for within-county trips and trips to Manhattan, taken from Figures 1–2 and 1–3 of the executive summary, page 6. The Manhattan-bound shares round to 7% and 2%. The within-county shares round to 63% and 88%. These charts have a regional denominator and a county destination classification. The matched chart is a publication of the same survey and serves as a coding check.

## Reproduction and score scope

Run `python -B replay_aggregate.py` in this appendix to reproduce the spatial correlations, sensitivity by cell, chart percentages and component sums from public aggregate outputs. Add `--bundle CITY_DIR` to verify all 360 attraction figures and permit counts against an extracted model. To repeat the raw-data analysis, run `python -B attraction_study.py --bundle CITY_DIR --survey CSV.zip --study KIT/docs/public/study_areas/study_areas.json --output RESULTS` in the competition environment with pandas, NumPy, SciPy, Shapely and s2cell available. Re-fetch the original public-use diary from NYMTC under its license. Household identifiers are used only in memory for the source-level sensitivity check. Input checksums are recorded in `attraction_report.json`. [Original survey archive](https://www.nymtc.org/sites/default/files/rfp/CSV.zip)

Two isolated runs of the official 4.0.3 validator yielded E 11.25/15 and 48.91/55 computable points both with the existing evidence row and with an experimental row referencing RHTS and DOHMH. RHTS is recorded under its original publisher and the permit source is carried. The comparison therefore strengthens interpretation at a documented subset and adds zero automatic points. The released evidence matrix and V agreement table were preserved. This appendix does not supply measured all-purpose attraction volumes.
