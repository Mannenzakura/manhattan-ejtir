# Manhattan policy inputs and independently reproducible checks

The published input interface accepts changes to directional physical roads, zonal resident counts and modal access time. The neutral state reproduces the 2024 model from the archived source inputs. The public scenario views specify hypothetical departures from those inputs. For a scenario, edit a copy of the city, keeping the reference columns intact, and run its normal `pipeline/run.py`. Use a separate output directory.

| Policy input | Units and mechanism |
|---|---|
| `gmns/link.csv` | Stable positive link IDs reference physical roads. An edited `free_speed_kph` changes path costs; an edited `lanes` scales capacity at the reference service rate per lane. A separate `capacity_vph` change describes service capacity at the reference lane count, so simultaneous lane and service changes multiply. To close a direction, set `available=0`. Accounting connectors retain their access assumptions. |
| `city/population.csv` | Change the resident, household or worker scenario counts in the corresponding zone. The resident-population ratio scales only home-based travel produced there. Non-home productions, regional time splits and vehicle occupancy retain their survey basis. Household and worker counts are contextual covariates. Cases with growth from zero residents need added travel observations or an explicit transfer assumption. |
| `pipeline/config.json` | A change in `mode_choice.alternatives.transit.access_min` changes generalized transit access time. The nine-minute level and the 0.06 per-minute time coefficient are planning assumptions transferred from the official kit’s `grid2demand2/config.json`. The original survey mode shares anchor the level. This is a choice-cost intervention; physical station locations and vehicle timetables are unaffected. |

For each purpose and production–attraction pair, multiply observed mode weights by `exp(−theta × change in generalized minutes)` and rescale to the pair's trip total after demographic growth. Auto and for-hire travel use the change in the mean of directed free-flow network travel times between the pair, respecting centroid restrictions. Intrazonal road-time changes are set to zero. Other modal travel times enter through explicitly declared access changes. The model preserves the alternatives present in the diary. A novel mode without any baseline support, induced trips, worker-specific behavioral coefficients and long-term relocation require further evidence.

Routing and assignment respond to the edited link costs. Assignment recalculates paths, volumes and BPR delay. A closure that disconnects an OD requiring positive assigned flow requires an unmet-demand or network redesign scenario. Restricted availability is not represented by an arbitrary very high travel time. The base source records continue to identify the observed or assigned reference conditions in a scenario.

## Repeat the checks

With the kit's pinned environment, one can run its unmodified public tests as follows. `CITY` refers to a fresh extraction of this city's release, `KIT` to OpenCity_Round2, and `OUT` to a separate output directory.

```text
python KIT/validator/response_tests.py --submission CITY --city-dir CITY --output OUT/public
python CITY/pipeline/independent_behavior_checks.py --bundle CITY --out OUT/other
```

The additional test checks a 25% resident increase in the first core zone of at least 1,000 residents in sorted ID order, a three-minute transit access disbenefit, a single directed Lexington Avenue closure, and the hashes of every neutral model table. For the published capacity-only test, the selector chooses the largest input capacities rather than the busiest roads.

The public test results describe the modeled mechanism. Without a natural experiment they do not establish the magnitude of actual traveler response. The organizer chooses additional interventions, tests source retrieval and makes the Stage 2 award. In particular, the local reproducibility script and the published behavioral script cover different parts of that review.
