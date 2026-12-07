# When complete zone reachability conceals river-crossing access failures in Manhattan

## Abstract

A regional traffic assignment can connect every zone pair while providing no onward access to external demand at a specific bridge. We tested this possibility in a reproducible weekday Manhattan model. Eight of 40 supported crossing directions lacked access to a registered external terminal on the opposite bank. We added directional centroid connectors under a common spatial rule and assigned the existing morning and evening demands to both networks. All eight movements recovered external access. The outbound Madison Avenue landing gained approximately 124 vehicles per hour in the morning and 12 in the evening. The Willis Avenue span carried zero assigned traffic in both periods under both networks. Historical morning count comparisons yielded mixed results, and the available records furnished no independent test of predictive gain. The findings identify a directional check for infrastructure appraisal and quantify the limits of inference from structural repair alone.

## Introduction

Planners use metropolitan models to compare alternatives at bridges and tunnels. A zone-pair reachability test establishes that a trip can be assigned somewhere in the network. It gives little information about which facilities that trip can use. Where regional boundaries cut street approaches close to a crossing, a regional assignment can satisfy its aggregate connectivity requirements even if through traffic cannot leave the bridge landing (Friedrich & Galster, 2009; Qian & Zhang, 2012).

We examine three questions. Can a crossing-level audit detect failures missed by the aggregate check? Does the same access intervention redistribute traffic differently across the morning and evening peaks? Do observations support a claim of better prediction after the intervention? Distinguishing these questions matters when a planning agency has already used most locally available traffic observations to develop its model.

## Study area and reproducibility

The study network represents 47 core zones, 30 buffer zones and 13 external zones. A clean reconstruction reproduced all 23 archived model files byte for byte, including the morning link flows. The geometry audit covered 468 directed bridge and tunnel edges. A separate endpoint inventory identified 40 supported crossing movements, including approaches with ordinary road classifications. Two registered directions lacked supported endpoints and were excluded from the movement denominator. The external-access test therefore applies to the supported inventory.

The evening experiment reused the released auto demand table and both experimental networks. Interzonal vehicle demand was computed by summing person trips by origin and destination, dividing by the retained occupancy of 1.406797 persons per vehicle and by three hours. Each result represents an average hour of its peak period. Morning and evening travel times therefore do not describe the evolution of a queue within the three-hour window.

## Methods

Forward and reverse traversals treated centroids as terminals. For an outbound movement we required access from every core centroid to the core-side approach and onward access from the far landing to a registered external centroid in the bank region. For an inbound movement we reversed the directions. We repeated the test requiring access to every registered external centroid in that region. This alternative identifies dependence on the definition of external access.

At each deficient landing we connected the road node to the nearest same-region external centroid in the required direction. The eight virtual connectors ranged from 0.626 to 1.868 km. Their geometric lengths proxy access outside the retained network. We used road topology and the zone register to generate the plan. The same plan was applied in both periods. OD demand, route costs on existing links and the BPR specification were held constant between arms. The original equilibrium solver used a relative-gap target of 0.002 and a ceiling of 250 iterations (Sheffi, 1985; Boyce et al., 2004).

Physical vehicle-kilometres per hour equal the sum of link flow times length; vehicle-hours per hour use congested travel time in hours. These aggregates exclude virtual connectors. Bridge results refer to a single directed landing link. Flows along successive span links are inspected separately.

We matched historic count sites by road, direction and geometry and screened against prior development or calibration exposure. Public morning counts required complete weekday quarter-hours. The count programme records all vehicles, while the assignment represents household cars. We report rank correlation, normalised mean absolute error (sum of absolute errors divided by summed observations) and median GEH. These diagnostics describe differences across measurement scopes (Feldman, 2012).

## Results

All 8,100 ordered zone pairs, including diagonal entries, were reachable in each network. Movements meeting the one-terminal criterion increased from 32 to 40. Under the every-terminal criterion only six movements passed under each specification (Figure 1). Both morning networks passed all eight competition gates with zero warnings.

| Peak and network | Assigned veh/h | Relative gap | Physical veh-km/h | Physical veh-h/h |
|---|---:|---:|---:|---:|
| AM baseline | 54,516.94 | 0.001967 | 375,412.98 | 8,124.91 |
| AM repaired | 54,516.94 | 0.001911 | 374,983.67 | 8,107.22 |
| PM baseline | 64,797.89 | 0.001412 | 437,028.16 | 9,642.98 |
| PM repaired | 64,797.89 | 0.001389 | 436,452.00 | 9,622.04 |

Figure 2 locates morning reassignment on the physical network. Figure 5 shows the eight affected movements in both periods. Madison outbound flow rose from zero to 123.87 veh/h in the morning. In the evening the baseline already carried 944.56 veh/h there, rising to 956.64. On Washington Bridge both evening directions gained traffic, by 214.75 veh/h inbound and 170.40 outbound. Each of the three inspected Willis span links remained unused. Local access to a buffer-zone trip can produce baseline flow on a bridge even when it cannot serve an external destination.

Among ten previously examined morning directions, rank correlation fell from 0.705 to 0.608 while normalised error fell from 0.610 to 0.578. Across eight morning bridge directions the rank correlation remained 0.667 and normalised error rose from 0.642 to 0.669. Median bridge GEH increased from 24.92 to 28.18 (Figures 3 and 4). No morning sites passed the strict independent admission screen. The retained public bridge extract contains morning records only. Evening independent and bridge agreement statistics are unavailable.

## Discussion

The external-terminal criterion tests whether a crossing can serve a class of trips. The equilibrium assigns only those trips for which a route through the crossing competes with alternatives. The evening Madison result demonstrates why a disconnected external approach cannot be diagnosed solely by a zero count in the assignment. Conversely, the persistent Willis zero shows that restored access alone need not be sufficient to attract assigned flow. Attribution to demand geography or competing costs would require an additional intervention.

Reductions in network vehicle-hours describe equilibrium responses to virtual access under fixed demand. They do not measure observed traveller benefits. Straight-line connectors abstract from turns, local signals and the road system outside the boundary. The stricter accessibility definition remains sensitive to the aggregation of external terminals. Historical bridge directions share corridors and cannot support independent replication claims. A prospective directional passenger-car count and an independently measured bank-specific OD distribution would permit a stronger empirical test.

## Conclusion

A terminal-aware crossing audit found structural deficiencies in a network with complete zone-pair connectivity. A common repair restored access at eight landings and produced different flow responses across the two peaks. Mixed historical agreement and the lack of independent observations leave predictive improvement unresolved.

## Figure captions

1. Supported movements satisfying the one-terminal and every-terminal criteria. Source: directed endpoint audit.
2. Morning change in physical link flow, repaired minus baseline. Grey marks changes below one vehicle per hour in absolute value. Source: paired assignments.
3. Morning assigned household-car flows against all-vehicle counts at previously exposed locations. Source: historic site records and municipal traffic counts.
4. Sensitivity of morning agreement to the diagnostic sample. Source: paired matches in the admission ledger.
5. Morning and evening changes at all eight affected directional landings. Source: peak-specific assignments on identical physical links.

## References

Boyce, D., Ralevic-Dekic, B., & Bar-Gera, H. (2004). Convergence of traffic assignments: How much is enough? *Journal of Transportation Engineering*, 130(1), 49–55. https://doi.org/10.1061/(ASCE)0733-947X(2004)130:1(49)

Feldman, O. (2012). The GEH measure and quality of the highway assignment models. *Proceedings of the European Transport Conference*, Glasgow, United Kingdom.

Friedrich, M., & Galster, M. (2009). Methods for generating connectors in transport planning models. *Transportation Research Record*, 2132(1), 133–142. https://doi.org/10.3141/2132-15

Qian, Z. S., & Zhang, H. M. (2012). On centroid connectors in static traffic assignment: Their effects on flow patterns and how to optimize their selections. *Transportation Research Part B: Methodological*, 46(10), 1489–1503. https://doi.org/10.1016/j.trb.2012.07.006

Sheffi, Y. (1985). *Urban transportation networks: Equilibrium analysis with mathematical programming methods*. Prentice-Hall.
