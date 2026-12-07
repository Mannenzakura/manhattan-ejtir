# Sprint 6 directional hierarchy and homogeneous macro links

The physical universe starts with 15,700 directed LION segments in the published Sprint 5 B envelope. Code 11/12/14/16 state routes and LION highway, bridge, tunnel or ramp categories require 11,737 directions before observation or access exceptions. The directional road hierarchy, measured location IDs and actual zone access preserve 15,223 source directions. Relative to the predecessor, 9 positively classified urban-local directions are excluded and 178 are required by these exceptions. Unmatched state classifications carry a separate unknown status. Neither lane values nor traffic volumes determine whether a source street is removed. The former Sprint 5 design files in review/sprint5_backbone document the parent geography.

The assignment representation has 9,521 directional road links. It consists of 7,581 single links and 1,940 aggregate links replacing 7,642 consecutive primitives. It preserves 3,969 protected directional IDs, their geometry and the intermediate-zone access restrictions. Only uninterrupted degree-two chains of the same road name, state function, LION facility, speed, capacity, lane quantity and provenance family are aggregated. All original geometry endpoints must coincide, and both directions must have compatible continuations. A change in cross-section or cost leaves a boundary vertex; no score or modal category is used to choose a chain. The maximum chain length is 45 primitive directions. All reduced and aggregate units have a complete crosswalk in all_arc_members.csv.gz, including the parent link ID, original LION ID, directed sequence, kilometres to each endpoint, fraction of length and primitive free-flow time.

For a pass-through chain with common free speed and directional service capacity, every member sees the same flow. For BPR the chain's free-flow time and congestion coefficient are additive. Exactly the same resistance function is obtained with summed length for any nonnegative load. At the actual common macro assignment, the maximum 90-by-90 directed shortest-path discrepancy between expanded and compact systems is 2.49e-14 minutes. In free flow it is 3.20e-14 minutes. All 8,100 zone pairs have finite costs with no intermediate zone centroids. The certified equilibrium gap is 0.00090960. Both configurations use the same 9 detailed pedestrian, bicycle and transit files. The official unweighted road-attribute distributions and compared-model-flow shares can change under new link units. A field counter or section remains one external source unit regardless of how many lineage records it touches. For data use, join observed primitive IDs only on singletons unless an aggregate observation has its own complete spatial and directional crosswalk.

To independently reconstruct the hierarchy from the state/NYC crosswalk, run from the city directory:

```sh
python -B review/sprint6_network/select_macro.py --city . --inputs review/sprint6_network/inputs --out test_hierarchy
```

The pipeline recomputes LION primitive attributes first, applies the deterministic retained-street mask, builds zone connectors, then applies series_mapping.csv.gz with per-member identity and cost checks. For an optional independent aggregation audit, rebuild the primitive model with the Sprint 5 build_network.py and the Sprint 6 retained-street mask, with its matching primitive GMNS overrides. With PATH_TO_PRIMITIVE_MODEL pointing to those neutral tables, run:

```sh
python -B review/sprint6_network/make_series.py PATH_TO_PRIMITIVE_MODEL review/sprint6_network/inputs review/sprint5_backbone/function_by_segment.csv.gz test_hierarchy
```

The published GMNS policy unit is the single road or compact homogeneous macro link. Its closure blocks the corresponding serial passage. Lane, speed and capacity interventions on an aggregate apply to the entire macro link. Component-specific policies at an interior location require returning to the provided primitive geometry. The model contains household demand and aggregate origin/destination zones; local turns and internal delivery or visitor circulation remain outside that demand scope.
