# Manhattan weekday travel model | Team SZU

## 1. Study area and evidence guide

The Manhattan study area was selected by the organizer for comparison across teams. This 2024 model follows regional household trips with at least one located end on Manhattan Island. It includes all 47 core cells, 30 buffer cells and 13 external cells in the frozen level-13 S2 definition. The buffer and gateway cells carry trips across the rivers. Entire boundary cells can include people living on the neighboring bank.

The reference year depends on what is measured. We locate residents from the 2020 Census, estimate travel from the 2010–11 regional household diary and distribute supported work journeys using 2024 primary jobs. The city road inventory and October 2024 transit service describe the supply available to those journeys. Visitors outside the survey region, trucks and empty for-hire vehicles lie outside the household demand estimate.

### Where the model resolves movements

On 14th Street, local access and turn restrictions depend on the direction of entry. The AM network omits two northbound exits. Across 13 origin-destination pairs, 15 assigned paths carrying 871 household vehicles per hour continue past the signed exit and another available right turn. This limits block-level policy comparisons on that corridor. These are assigned flows; individual stops and exemptions are unobserved.

### Trace a trip, zone or road

From the extracted city directory, run [review/trace.py](review/trace.py) with a key below. The worked examples use link 50537 (page 4) and AM corridor 193055 (page 6).

| Object | Lookup key | Inspect in the release |
|---|---|---|
| Road direction | link ID | Road attributes, AM assignment and matched observations |
| Zone | L13 zone ID | Census population, primary jobs, trip ends and GHSL estimate |
| OD pair | Two L13 or two L10 IDs | Native trips and paths, or parent-zone historical comparison |
| Speed corridor | Reader ID and period | Directional path, eligible windows and constituent model edges |

Read [evidence_matrix.csv](evidence_matrix.csv) for the source role and limitations of each quantity. Use the source ID in [connection_manifest.json](connection_manifest.json) to locate its archive or receipt, publisher URL and checksum. The source and its license are indexed together in [RIGHTS_AND_LICENSES.csv](RIGHTS_AND_LICENSES.csv).

<div style="break-after:page"></div>

## 2. Residents, employment and trip generation

We assign each Census block's population and occupied households to the zone containing its Census internal point. Across the 90 zones, the model contains 2,065,998 residents, 959,667 occupied households and 2,485,422 workplace primary jobs. The core alone has 1,509,552 residents and 2,204,219 jobs, which helps explain the importance of inbound work travel.

### Population in one core cell

Zone `s2:L13:89c258bc` has 72,187 residents from the 2020 Census. An area-weighted sum of the JRC GHS-POP 100 m raster gives 70,467 people in the same cell, also for 2020. Compare `zone_id` in [model/zone.csv](model/zone.csv) with `entity_id` in [evidence/observed_zone_population_ghsl.csv](evidence/observed_zone_population_ghsl.csv). The cell's 20,355 workplace primary jobs refer to 2024.

GHS-POP is an independent source for the gridded population comparison. It uses earlier census inputs. Block internal points and raster area weights also allocate boundary populations differently. Across all cells the sum of absolute population differences is 8.89% of the external total. Two delivery channels for the same Census enumeration agree on all 5,340 included blocks. That check verifies delivery and aggregation only.

LODES workplace blocks locate primary jobs. The March 2023 ZIP Business Patterns comparison allocates private payroll jobs using nonresidential floor space. The 50 eligible cells contain 87.01% of modeled jobs. Their normalized mean absolute error (NMAE) is 0.199. Private payroll and primary-job counts have different coverage. See [pipeline/params/land_jobs/README.md](pipeline/params/land_jobs/README.md).

Home-based productions attach to the home end. Other productions attach to departure locations. Of 19,999 diary records touching New York County, 17,499 have positive weights and two usable ends. They represent 9.92 million weekday trips. A log-Poisson model with shrinkage adjusts three non-work purposes within fixed parent-pair and mode controls. Five-fold cross-validation used only the 2010–11 diary. The fitted penalty is 5 and the blend with the baseline is 0.35. The 1997/98 survey supplies the historical comparison on page 3 and contributed no training labels. See [pipeline/params/ml_demand/model_lock.json](pipeline/params/ml_demand/model_lock.json).

<div style="break-after:page"></div>

## 3. Trip origins, destinations and time of day

The diary supplies four trip purposes, five mode groups and the household travel totals. Within supported home markets, 2024 primary jobs redistribute work destinations. Direction and departure time determine period and reversal factors. Local periods are 07–10, 10–16, 16–19 and 19–07. AM auto occupancy is 1.4068 persons per vehicle. Road assignment covers 54,516.94 household vehicles per hour on 1,188 interzonal pairs.

### From a modeled journey to a survey comparison

For the L13 pair `89c25844` to `89c25be4`, modeled AM travel time is 17.30697 min. Paths 120 and 121 carry 20.65677 and 19.66786 vehicles/h. Native identifiers include the prefix `s2:L13:`. Query these two IDs with the od command to inspect [model/od_time.csv](model/od_time.csv) and [model/path_flow.csv](model/path_flow.csv).

Historical survey support is coarser. Join both ends of [model/od_period.csv](model/od_period.csv) to `parent_zone_id` in [model/zone.csv](model/zone.csv). For `s2:L10:89c259` to `s2:L10:89c25b`, 1,988 rows across 177 native pairs sum to 632,633.41 person-trips. The 1997/98 survey estimates 646,059.56 for that parent pair. See [evidence/historical_od_matrix.csv](evidence/historical_od_matrix.csv). To repeat the aggregation, run `python -B review/trace.py od s2:L10:89c259 s2:L10:89c25b`. The comparison concerns spatial shares after normalization. It supplies no measured travel time for the native pair.

Across the full union of L10 pairs, the common part of commuters (CPC) is 0.930. A stratified household bootstrap with 2,000 replicates gives an interval of 0.906–0.943. It conditions on the historical mapping. Eighteen of 39 observed parent pairs have fewer than 30 households. Production and attraction NMAEs are 0.333 and 0.325. See [review/historical_validation/household_uncertainty.csv](review/historical_validation/household_uncertainty.csv).

For three pooled commute modes, total variation from 2020–24 ACS shares is 0.043. The worker-weighted local difference in 44 comparable core cells reaches 0.195. ACS counts usual commuters, while the model counts home–work trip ends. Local errors can cancel when pooled. See [review/tract_mode/README.md](review/tract_mode/README.md). Scenario mode odds respond to changes in travel time at the kit reference sensitivity of 0.06 per minute. The behavioral check tests the direction of response. Its magnitude requires local elasticity data.

<div style="break-after:page"></div>

## 4. Road assignment and the FDR count

LION and state functional classes define the backbone, supplemented by gateways, legacy monitoring sites and connectivity repairs. LION 24D and January 2025 OSM footway/steps tags identify two pedestrian bridges excluded from car routing. The remaining 13,317 primitive directions form 7,965 motor edges. OSM lane counts serve only as comparisons. The West 39th Street parking ramp ends at the garage. This removes a shortcut that previously carried 433 modeled vehicles per AM hour through the garage to the Lincoln Tunnel. All 8,100 zone pairs remain reachable with through-centroids blocked. The official equilibrium relative gap is 0.00178034. Posted limits or road-class defaults approximate free-flow speed. Directional lanes, saturation flow, street control and peak-hour factors set capacity. BPR volume–capacity costs determine congested travel times.

### How to read link 50537

| Quantity | Value | Meaning |
|---|---|---|
| Assigned AM flow | 4,461.30 veh/h | Household vehicles in the modeled peak hour |
| Capacity and speed | 5,240 veh/h and 59.35 km/h | Modeled capacity and AM operating speed |
| Source section 40907 | 164,930 veh/day | Published 2024 annual average daily traffic, all vehicles |
| Directional comparison | 82,465 veh/day | Half the section total under the model's split assumption |

Join [model/link.csv](model/link.csv) and [model/link_flow.csv](model/link_flow.csv) by `link_id`. Find 50537 as `entity_id` in [evidence/s6_volume/macro_section_crosswalk.csv](evidence/s6_volume/macro_section_crosswalk.csv). In the state AADT archive (source `nysdot_static_2025_inventory`), `rcsta` 40907 has a blank one-way flag. We treat sections without a Y flag as two-way and split them equally. Eighteen model edges share this section estimate.

For 288 sections mapped to 2,681 edges, 126 sections marked Y supply full values to 801 edges. We compare ranks across edges because the populations and time units differ. Spearman correlation is 0.615 per edge, 0.531 using one midpoint edge per section and 0.572 using length-weighted section means.

The scored OSM lane sample agrees with LION on 267 of 340 directions. For 111 one-lane links, the North Carolina TRMG2 planning-capacity benchmark gives NMAE 0.206. It compares planning assumptions. Local saturation discharge remains unmeasured.

<div style="break-after:page"></div>

## 5. Walking, cycling and scheduled transit

The pedestrian and bicycle graphs retain their largest connected components. Each preserves all 2,209 ordered core-zone pairs. Transit reaches all 47 core zones. The availability of a mode in the household diary alone gives no information about the service or paths available to a traveler.

| Network | Travel and access rules |
|---|---|
| Walk | LION streets and paths, 1.2 m/s, including 13 explicitly walkable bridges |
| Bicycle | Directed NYC DOT facilities and eligible local streets at 15 km/h |
| Subway | October service with pedestrian access capped at 800 m |
| Bus | Both M21 directions with pedestrian access capped at 400 m |

### A bus connection in the model

On October 9, 2024, the M21 schedule and dated route shapes identify 21 eastbound and 19 westbound stops. One core cell connects to the eastbound stop at East Houston Street and Baruch Drive via a 182 m walk. We interpolate stop times between scheduled control points by distance along each directional shape. Access and egress follow permitted entrances, with a horizontal proxy for time inside stations. Other surface routes fall outside the transit graph. See [review/m21/README.md](review/m21/README.md).

At 582 of 605 subway boarding states, waits are computed for uniformly arriving travelers from 08:00 to 09:00 using the next scheduled departure. The other 23 states use half the representative headway. Removing 37 of 74 route 1 trains and their stops increased mean wait across 68 platform directions from 2.453 to 5.257 minutes. See [evidence/transit_service_audit/README.md](evidence/transit_service_audit/README.md).

Across 180 matched M21 segment traversals, observed service totaled 16.72 vehicle-hours, versus 14.25 on the local schedule. The comparison shares the MTA upstream source. Vehicle-hours, station entries and boardings have different denominators from linked household person-trips. An independent, comparable passenger-demand breakdown is missing. The transit supply agreement is left unscored.

<div style="break-after:page"></div>

## 6. Validation and limits of inference

Reader 193055 covers southbound Second Avenue. At least three observations per 15-minute window, three non-overlapping windows per date and two qualifying dates are required. This reader contributes 44 windows over four qualifying days. Convert each window's median travel time to speed, take the harmonic mean within day and then the equally weighted harmonic mean across days. All 15 matched edges receive the resulting corridor speed, 34.8755 km/h. Query [evidence/s3_2023_dotspeed/corridor_crosswalk.csv](evidence/s3_2023_dotspeed/corridor_crosswalk.csv) by `reader_sid`. The 2023 AM sample contains 141 edges on 30 reader paths. NMAE is 0.199 by edge and 0.235 by corridor. At night, pooled window speeds across qualifying nights supply the 85th percentile for 134 edges on 31 paths.

| Speed comparisons included in the diagnostic | Local V / 20 |
|---|---|
| Full submitted comparison set | 13.25 |
| Restrict AM to 13 endpoint-matched edges | 12.43 |
| Also restrict night to 15 endpoint-matched edges | 12.08 |

Each qualifying edge has both endpoints within 20 m of the corresponding reader endpoints and a length within 15% of the published path. Fixed-model tests and source withdrawals are recorded in [review/admission_scenarios.json](review/admission_scenarios.json). Stage 2 reviewers decide which observations to admit.

Whole source paths and edges clear 50 m training buffers. Two October 2024 training days yield effective delays of 33 s across and 5 s along avenues. Comparisons of delay functions and a 15 km/h speed floor used an earlier development panel. Of the submitted observations, 30/30 AM paths, 31/31 night paths and 285/288 state count sections in the release appeared on that panel. These comparisons measure agreement after model selection. An untouched test panel would be needed to estimate performance on previously unseen corridors and sections. See [review/sprint9_network/calibration_protocol.md](review/sprint9_network/calibration_protocol.md).

Withdrawing any one of `lodes_od_aux`, `nymtc_njtpa_1997_98_rthis`, `nysdot_lhi` or `trmg2_capacity` fails gate G7. These dependencies matter when publisher retrieval fails. Team SZU used AI for implementation, research, verification and editing under team supervision. Credits, reuse terms and survey privacy are documented in [CONTRIBUTORS.yaml](CONTRIBUTORS.yaml), [RIGHTS_AND_LICENSES.csv](RIGHTS_AND_LICENSES.csv) and [ORIGINALITY_AND_PRIVACY.md](ORIGINALITY_AND_PRIVACY.md).

