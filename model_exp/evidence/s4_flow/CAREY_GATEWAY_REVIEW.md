# Carey tunnel: what the crossing audit establishes

The household AM model substantially underestimates the Manhattan-to-Brooklyn flow through the Hugh L. Carey Tunnel. The crossing survey supports correction of some previously assigned gateways. It supplies no direct AM outbound diary records with which to calibrate the remaining discrepancy.

| Manhattan outbound cut | Model link; segment; nodes | Geographic landing, vph | Landing corrected from diary, vph | Observed passenger cars, vph | Observed all vehicles, vph |
|---|---|---:|---:|---:|---:|
| Carey, southbound toward Brooklyn | 14764; 0301365; 11994 → 6569 | 192.24 | 334.49 | 1,724.58 | 1,962.97 |
| Queens Midtown, eastbound toward Queens | 5361; 0106162; 2038 → 4484 | 1,471.32 | 1,661.40 | 1,723.25 | 1,951.03 |

The two MTA cut counts are observed means for 07:00–10:00 across 12 weekdays in October 16–31, 2024. One direction per facility is used. The reported passenger-car category still includes private travel outside the modeled resident-household survey. For Carey the corrected model represents 19.4% of the observed passenger-car flow, leaving a gap of 1,390.09 vehicles/hour against that comparator. The two cuts have very different errors. The Queens Midtown result does not validate all gateway assignments.

**Observed assignment mechanism.** For each eligible 2010/11 RHTS auto journey with precisely one Manhattan end, the initial rule assigns the external endpoint to a gateway using geography. The diary provides up to three toll names and types (TOPN1–3; TLFC1–3). An unambiguous name for one of six toll crossings that is compatible with the reported endpoint market overrides the geometric guess. This procedure processes 1,615 mapped external auto journeys. There are 351 compatible crossing reports, of which 232 confirm the original gateway and 119 change it. Among 31 accepted Carey reports, 18 change the older gateway. Of the ten Carey AM reports, all are inbound; five confirm and five change an earlier gateway. None provides an outbound AM route.

**Why an outbound flow can change anyway.** The correction changes aggregate gateway and purpose controls. The model transforms daily production–attraction controls into directional period OD and assigns that demand to the network. A directional link flow may therefore change in the absence of a matching direction-specific survey observation. In the paired frozen-network comparison, retaining the geographic gateways with either the neutral or the SBO signal parameters gives the same 192.24 Carey vph. Incorporating the diary-reported crossings gives 334.49 vph, a change of +142.25. The model does not receive the full surveyed path, and some crossings share a landing at the modeled zone resolution.

**What remains unidentified.** The audit establishes a sparse direction-specific survey and an observable error in earlier gateway coding. It cannot apportion the remaining gap among omitted nonhousehold travel, changes from 2010/11 to 2024, OD directional and period allocation, occupancy assumptions, and path choice. A same-direction/date-independent travel survey with both endpoints and named crossing, independent commercial/through-trip demand, and separate AM vehicle-occupancy or vehicle-OD data would distinguish several of these mechanisms. A multiplicative fit to the two comparison counters would reuse their answers. Both remain labeled development diagnostics and are excluded from the Sprint 4 city and state volume fits and their primary holdout panel.

## Files in the delivered city

- `review/reported_tolls/README.md`, `summary.json` and `reported_gateway_audit.csv` document eligibility, compatible facility names, direction, period and changed survey counts.
- `review/reported_tolls/paired_road_checks.json` records the neutral, SBO and diary-corrected runs on the same named comparison cuts.
- `review/volume_holdout/heldout_both_tunnels_all_directions.csv` preserves the twelve exact observed dates, travel directions and both MTA fleet definitions. Its model column is from the earlier comparison. Use the paired file for the corrected model values above.
- `model/link.csv` and `model/link_flow.csv` give the directed segment and assigned AM flow. After a new independent demand build, compare these same link IDs and times again before quoting model figures.
