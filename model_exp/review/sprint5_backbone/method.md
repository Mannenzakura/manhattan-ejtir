# Manhattan motor-vehicle backbone

Track B represents interzonal household motor travel on a 2024 NYC LION road graph. Road selection uses NYSDOT functional class, NYC road designations, existing observation locations and directed topology. Inputs for pedestrian, cycling and transit networks retain their full resolution.

## Official hierarchy and spatial matching

The state input is the frozen NYSDOT 2024–25 GDB, layer AADT_2025. Only functional class, road name, station ID and centerline geometry are read for this assignment. The model envelope with a 30 m margin intersects 1,685 state features or 1,700 nonempty line parts in UTM zone 18N (NAD83). Length, road ID and geometry come from the physical LION controls. The matching program samples 15%, 50%, and 85% of each candidate segment's length. At all three samples road axes must agree to within 15 degrees. A matching published street name permits up to 12 m separation; geometric matches without matching names require at most 4 m. Named matches take precedence when available. Disagreeing state classes leave the class unresolved. NYC's FCC field is unimplemented in this LION edition; its blank values never imply a local roadway.

The selection keeps state urban 11 (interstate), 12 (other freeway/expressway), 14 (other principal arterial) and 16 (minor arterial). Classes 17 and 18 designate collectors and 19 signifies local; their independent access and protection selections are recorded separately. LION highway, bridge, tunnel and ramp types are retained. For unresolved or unmatched state class, limited substitutes are LION's city/borough major-road display, through truck route, or the combination of a neighborhood major-road designation and a local truck route. The latter two are planning proxies. Of 20,776 original directions, 8,457 had no accepted geometry match and 62 had conflicting class codes. The release retains 4,754 and 46 of those respective directions. The designation of the remaining 457 positively matched urban-local directions is distinct from either unresolved category. All 9,581 directions positively matched to classes 11, 12, 14 or 16 are retained, together with 1,132 of 2,219 collector directions and 187 of 457 confirmed local directions.

## Topology, protection and scope

The functional selection is followed by three explicit exceptions. One exception preserves all 3,207 distinct observed road directions and legal reverse directions of the same physical segment. Another preserves adjacent intersections used to identify count sites. The last restores access along the smallest additional road length for each required directional connection to the original arterial strong component, using total path length to break ties. The union of these minimum-cost paths is a heuristic. The protocol preserves every previously feasible connection between required main-component road nodes. Some one-way branches and buffer-edge fragments already lay outside the original main strong component. There is no claim that every physical road node in the clipped study area is mutually accessible.

The resulting 15,700 physical directions span 13,424 segments, down from 20,776 directions. After overlapping priorities are assigned once, 12,362 directions enter by function, 1,390 for observation protection, 93 for counter cross-street identification and 1,855 for access. The principal weak component contains 11,466 of 11,472 incident physical network nodes. The initial design tests all 612 Track A centroid connections across 323 access nodes; the final independent B rebuild produced 606 directional connectors. All 8,100 directed zone pairs are reachable in both checks without through-centroid shortcuts, covering all 47 core, 13 gateway and 30 buffer zones. The post-selection modal physical lane share is 0.3809. The design code does not read lanes, traffic flows or observed levels.

## Reproduction

The release pipeline applies a deterministic retained-link list. Independently rederive that list from the included functional crosswalk, eligible station identifiers and Track A access table with the following command from the city root. The scoring pipeline does not require a GIS reader.

```sh
python -B review/sprint5_backbone/choose_backbone.py --city . --classes review/sprint5_backbone/function_by_segment.csv.gz --evidence review/sprint5_backbone/protected_links.csv.gz --zone-access review/sprint5_backbone/reference_zone_access.csv.gz --out audit_backbone
```

The SHA-256 of the resulting retained_physical_links.csv must be 87d07c5b23d58a437d21924c3a5c5a887343b171d172105d0e4d56733969035e. For an optional independent GIS audit, supply the two immutable archives in the connection manifest, install pyogrio and invoke the command below. Its output function_by_segment.csv must exactly match the uncompressed release crosswalk.

```sh
python -B review/sprint5_backbone/classify_macro.py --city . --lion /path/to/nyclion_24d.zip --state /path/to/GDB_Shapefile_AADT_2024-2025.gdb.zip --out audit_state
```

Official definitions and source documentation: [NYSDOT functional classifications](https://www.dot.ny.gov/gisapps/functional-class-maps) and [NYC DCP LION metadata](https://s-media.nyc.gov/agencies/dcp/assets/files/pdf/data-tools/bytes/lion_metadata.pdf).
