# SZU OpenCity Manhattan weekday model

The unit of road assignment is an average hour of a weekday morning, 07:00–10:00 New York time. The release includes the organizer's ninety frozen cells, a purpose–mode–period person-trip model and four routable networks. See the [City Model Note](CITY_MODEL_NOTE.md) for coverage, source years and independent observations. The [evidence review guide](review/README.md) shows how to trace a link, a zone, an origin-destination pair or a speed corridor through the release.

## Rebuild

Use Python 3.11.9. Install the versions in requirements.txt before taking the machine offline. Unzip the archive, change into the manhattan directory and run

```sh
python pipeline/run.py --city-dir . --model-dir ../regenerated/model --config pipeline/config.json
```

Use an empty output directory for an independent reconstruction. The model inputs under pipeline/params contain aggregated travel diaries, Census-block counts, directed road geometries, station service intervals and modal networks' source attributes. The executable builds the network and person-trip tables, performs hourly auto path assignment and constructs the three other networks. The evidence tables separate training inputs, development comparisons and spatially isolated validation samples. The source manifest gives provenance and file digests. Free-speed, capacity and travel-survey limitations are documented in the City Model Note.

From the official v4.0.3 starter kit, run the following checks with paths adjusted to the extracted city. All scripts are the organizer's distributed versions.

```sh
python validator/check_contract.py --submission /path/to/manhattan
python validator/opencity_validate.py --model-dir /path/to/manhattan/model --config /path/to/manhattan/pipeline/config.json --evidence /path/to/manhattan/evidence_matrix.csv --agreement /path/to/manhattan/evidence/evidence_agreement.csv --manifest /path/to/manhattan/connection_manifest.json --frozen-definition docs/public/study_areas/manhattan_zone_definition.csv --output /path/to/validation
```

To repeat the source-to-evidence comparisons, make a disposable copy of the extracted city and run `python pipeline/build_evidence.py --bundle .` from that copy. The source receipts identify public originals documented separately for size or redistribution reasons. Some sources have shared upstream inputs. The evidence matrix identifies the role of each comparison. The supplementary FDR and subway checks have their own replay instructions. [Evidence index](evidence/README.md)

## Attribution and handling

Team SZU prepared this model with AI-assisted programming, source research and documentation. Code, underlying public data and the organizer's frozen geography retain their respective origins. The regional diary inputs to the model are aggregated to zone pairs. The NYC DOT public-use survey files retained for a separate comparison include the publisher's coded household, person, day and trip identifiers, survey times and coarse origin/destination areas. The comparisons use weighted groups. The release adds no individual GPS traces. Seven road-extension geometries and the independent lane-check observations contain OpenStreetMap data, © OpenStreetMap contributors, under the Open Database License. See the layer records for other publishers and terms. [OpenStreetMap attribution and licence](https://www.openstreetmap.org/copyright)

Numerical agreement with a held-out source applies to the stated sample, date, geography and vehicle class. Stage 1 is a local structural and evidence check. Stage 2 includes organizer review and behavioral tests.

## Review and policy scenarios

The commuter, trip-end and tunnel comparisons can be reproduced offline from the study directories indexed in review/README.md. The six-page technical report is CITY_MODEL_NOTE.pdf. See review/README.md for entity-level evidence, source re-fetch tests and supplemental exhibits, and pipeline/SCENARIOS.md for editable inputs and repeated intervention tests. RIGHTS_AND_LICENSES.csv indexes source-specific terms. Run python review/build_inventory.py --verify against the clean extracted bundle.

The complete Census interstate OD source is packaged. The state-resident OD source is recorded at its original URL; all original New York County workplace rows are packaged in a lossless geographic subset, with separate original and derived hashes. The 11 required top-level model tables are plain CSV so the official reproducibility checker compares every table. The ZIP compresses these members.

## External comparison table

The canonical table is evidence/evidence_agreement.csv. The city root also contains a byte-identical copy for software that resolves the filename at the root. Both require passing --agreement to the v4.0.3 validator. The archived prior Stage 1 platform run supplied zero rows. Local external-validation points are diagnostics until organizer review. The release includes entity-level quality limitations in the comparison and evidence rows.

[Dated state road inventory](review/static_ris/README.md) documents full-network matching, fallbacks, source hashes and the capacity/speed comparisons.

## Sprint 8/9 demand and road validation

A 5-fold cross-validation comparison on 2010–11 RHTS household folds selected Log-Poisson GLM spatial shrinkage (`lambda=5`, `blend=0.35`, `pipeline/params/ml_demand/model_lock.json`), reducing 4-purpose mean fold spatial-share L1 from `0.6913` to `0.6813` (`0.7281` to `0.7190` on the three deployed non-work purposes; `home_work` controls stayed fixed). Against the independent 1997/98 RT-HIS survey, production NMAE is `0.333` (2,000-replicate household bootstrap `[0.328, 0.405]`) and attraction NMAE is `0.325` (`[0.305, 0.389]`). Source and model inventories are verified with `python review/build_inventory.py --verify`, and all 14 external comparisons replay via `python pipeline/build_evidence.py --bundle .`.

## Motor-vehicle and modal networks (B2)

The released road model contains 7,965 physical road directions (5,882 nodes, 8,407 links including 442 connectors), representing 13,317 retained primitive directions after the motor-access filter. Two pedestrian bridges were excluded using LION 24D segment identity and footway/steps tags from the registered Geofabrik 2025-01-01 OSM extract. OSM lane counts do not set model lanes. The W 39th Street parking-customer entry ends at a dedicated terminal co-located with the original portal. Independent garage demand is outside this assignment. All 8,100 ordered zone pairs are reachable. Bicycle and pedestrian graphs retain their largest weakly connected Manhattan components (37 to 1 weak component; 275 disconnected bicycle and 186 disconnected pedestrian edges pruned; 2,209/2,209 core directed OD pairs unchanged). Transit's three modal tables are byte-identical to Sprint 6. See the [current motor-access certificate](review/motor_access/network_certificate.json), [AADT crosswalk](evidence/s6_volume/macro_section_crosswalk.csv), [2023 AM E-ZPass sensitivity](evidence/s3_2023_dotspeed/corridor_sensitivity.json), [2024 Night E-ZPass sensitivity](evidence/night_validation/night_corridor_sensitivity.json), and [six-page model note](CITY_MODEL_NOTE.pdf).


## Training and validation scope

The [delay protocol and development results](review/sprint9_network/calibration_protocol.md) distinguish training-only coefficient estimation from selection among delay/floor alternatives using an earlier validation panel. The 2023 AM and 2024 night source units are reader-to-reader paths. For each qualifying 15-minute window, we convert the publisher's median travel time to speed using the reader-path length. For AM, we take the harmonic mean of window speeds within each qualifying day, then the equally weighted harmonic mean across those days. At night, we use the 85th percentile of window speeds pooled across qualifying nights. Each matched model link receives its corridor's speed, so those links are not independent observations. The sensitivity subset contains 13 AM links and 15 nighttime links that individually satisfy the endpoint and length criteria: each link endpoint is within 20 m of the corresponding reader-path endpoint, and the link's geometric length is within 15% of the published path length. A qualifying link may belong to a corridor with other matched links. The historical single-link diagnostics archived beside that evidence (`evidence/night_validation/night_summary.json`, 23 links) are retained as history; the scored result is `night_corridor_sensitivity.json` (31 corridors, 134 links). NYSDOT source units are annual all-vehicle count sections: sections marked Y in the source Oneway field take the full published 2024 value. Sections not marked Y are treated as two-way for an assumed 0.5/0.5 directional split. See the [six-page note](CITY_MODEL_NOTE.md) for link-, corridor- and section-level sensitivity. The [historical SBO trial table](review/sprint9_network/historical_s7_sbo_trials.csv) documents all 39 evaluations of the previous lane-class model.

Source availability is tested independently on the frozen ZIP. Offline checks do not verify online access. A withdrawal can also trigger G7 for travel OD or capacity sources. Consult the current external receipt for this ZIP fingerprint.

## Offline rebuild timing

The demand refit can run alongside road preparation. After the zone table is ready, walking, cycling and transit can run alongside demand and assignment. The island access test batches the same geometric predicate. The model still performs the complete refit and traffic assignment for each run. The reported runtime is the median of three single-build runs under a four-logical-CPU affinity and a 16 GiB process-tree memory limit. Measurements, numerical equivalence checks and the hardware scope are recorded in [review/runtime_benchmark.json](review/runtime_benchmark.json).
