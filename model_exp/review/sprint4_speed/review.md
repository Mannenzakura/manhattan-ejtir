# Manhattan speed validation, independent recheck

## Release scope

This is a retained experiment on the predecessor assignment. Updated values for the final state-inventory model appear in CITY_MODEL_NOTE.md, evidence/evidence_agreement.csv and review/sprint4/capacity_static_recalculation.json. The source and geographic screening rules are unchanged.

The retained traffic assignment and 20-link speed agreement are unchanged. Its official normalized MAE is 0.452645. A separately validated model-year alternative covers 22 links and has normalized MAE 0.503801. Both models score 53.27 at Stage 1 and 9.11 on the external-validation diagnostic, with all eight gates passing and zero warnings. Weights, sample units and rounding are applied by the original validator. The agreement component before quantity weighting is 0.0547 for 20 links and 0.0546 for 22.

## City traffic readers

Each complete annual E-ZPass product from 2021 to 2025 was queried for every Manhattan-tagged local street reader in three prespecified months. Before comparing speeds, we removed calibration street axes, sensor IDs and link IDs. The five archives yield 19, 21, 19, 17 and 22 matched directions. The 2021 February request returned no rows. The annual products use the same monitoring system; repeated streets do not create independent geographic support.

The model-year alternative includes the second Wednesday of each month in 2024. Two GETs of the ordered publisher response and a separate row count establish 330,480 records for 180 readers. There are 165 qualifying link-days on 22 different matched directions on 49th and 57th Streets. All 22 occur in the union of two previously examined comparison sets. Excluding the three dates previously examined in 2024 leaves 22 directions over nine dates and increases normalized MAE to 0.548776. The 2025 three-month panel contributes one previously unseen direction and substantially larger error. See ez_year_comparison.csv and ez_monthly_overlap.csv. The grade uses direct reader-to-link matches only.

## Highway and surface arterial demand

All 26 Manhattan-coded NBE directions on six May/November Wednesdays during 2022–24 were examined. The broader citywide register has 130 corridor IDs. Geometry demonstrates intersection with Manhattan for 35, including nine coded to other boroughs. Another 52 have incomplete or undecodable published traces and remain unresolved. The model geometry matches 11 complete named facilities, four on FDR Drive and seven on the West Side, from 14 to 110 links per corridor. The raw travel-time reports require positive speed and time, status zero, three hour bands, and at least 18 distinct five-minute slots. Only three West Side corridors have eligible 2023–24 validation data; their collective normalized time error is 0.790. The count of physical observations is three. No constituent road obtained a separate measurement. See nbe_universe.csv, citywide_scope.csv and heldout_corridor_pairs.csv.

Four deterministic FDR mainline free-speed factors (1.00, 0.90, 0.80 and 0.70) were tested using the original user-equilibrium solver and declared demand/BPR parameters. The training objective minimizes the 2022 southern FDR corridor time error plus twice any deterioration in training traffic-count error. The two northern FDR holds share no directed link with training; the West Side is a separate facility. A 0.80 factor changes training time error from 0.16114 to 0.15983, while increasing count NMAE from 0.65569 to 0.75265. The original factor minimizes the joint objective. Its 2023–24 southern time-transfer error is 0.3935 and northern error is 0.4560. All four assignments pass the official G5 test and have relative gap below 0.002. The two FDR directions in each group are too few to support a stable rank estimate.

## State speed bins and map provenance

NYSDOT recorded 127,700 regional 15-minute lane rows in 2022. All 17 New York County sites are urban functional classes 14, 16 or 17. The 2019 state traffic-station point geodatabase matches 14 IDs using county RCSTA, across 46 historic records. Eleven stations have contemporary 2022 coordinates. None of the six remaining sites gains a confirmed 2022 location through identical recorder-placement text. The live station-header query timed out on both the small lookup and targeted county/station requests; the 2019 original archive supplied 18,982,527 bytes with identical hashes on two GETs. NYSDOT's raw bins and geographic inventories measure different quantities and come from different years.

After full counted-lane coverage, 1–5 vehicles, nonholiday weekday and 00–05 filters, the region has 414 qualifying New York County intervals, with 1,183 vehicles and 724 in the 0–20 mph bin. Only four directions pass all remaining geometry, road-name, direction, contemporary coordinates and three-night requirements. The four are surface streets. The spot-speed median bins on Madison Avenue and Downing Street are 0–20 mph; on Morningside Avenue both directions are 20.1–25 mph. Unobserved signal phase, headway and midblock sampling prevent interpreting these as measured complete-link free-flow speeds. No additional operating-speed validation entity qualifies. See state_spot_speed_only.csv and station_join.csv.

OSM replication hour 35137 independently records a 2016 posted regulatory limit on three ways. Seven directed LION-built links (five physical sections) can be matched; all seven have 25 mph in both inventories. The model used LION-posted speeds on these seven. A posted maximum is not a measurement of effective free flow, signal delay or congested speed. OSM remains a documented independent check on a proxy. The distinct nightly observed free-speed agreement remains in place.

All publisher observations and reference dates are in reference_receipts.csv. Controlled assessments use source-normalized sample units, never individual vehicles or base-network links inferred from long-corridor averages.

