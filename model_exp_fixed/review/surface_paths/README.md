# Restoring designated Manhattan walking and cycling paths

The v5 pedestrian builder screened the LION archive's B and R roadbed cartographic layers. The same original archive also contains designated paths in layer N. This addition retains the existing streets and travel speeds and adds 1,066 walking segments (2,132 directions) and five designated cycling segments (eight directions). A single segment can serve both modes. In total 1,067 distinct segments qualify. There is no inferred straight-line connection across a barrier.

## Source and replay

NYC Department of City Planning LION 24D and NYC DOT's bicycle inventory are both from the retained public data used to build the city. The [DCP field dictionary](https://www.nyc.gov/assets/planning/download/pdf/data-maps/open-data/lion_metadata.pdf) distinguishes the roadbed cartographic layer from physical travel permissions. A D in NonPed permits pedestrian access with a restriction for school routing. Source segment identity, terminal grades, permitted directions, street and length are retained in `pipeline/params/modal_inputs/nonroadbed_paths.csv.gz`. These files describe generalized centerlines and supply no field observation of accessibility, opening hours, curb cuts, elevator availability or realized trip times.

From an extracted city with the original LION archive available, run:

```sh
python review/surface_paths/prepare_paths.py --city . --out ../surface_controls
```

The two source files' exact digests are in the city connection manifest. If the LION archive is distributed by a recorded original, acquire its exact SHA-256 from the manifest first. The production pipeline uses the deterministic derived controls offline, and never calls the download service. The normal `pipeline/run.py` entry regenerates the full model. Existing modal node identifiers are stable and new walking nodes are appended. Existing zone access and egress connections remain byte-identical.

## Admission rules

* For previously omitted nonroadbed paths, require an active physical feature (Status=2, FeatureTyp=0), layer N, an undivided physical path, TrafDir=P, RW_TYPE=6 and marked terminal grade at both ends. Geometry must lie within the original 40 US survey foot shoreline tolerance. Reject nonpedestrian restrictions, ambiguous IDs or endpoint alternatives. Conservative foot admission excludes bicycle-only names without a pedestrian or walking designation.
* For cycling also require a marked LION facility and an explicit FT, TF or TW bicycle direction. Existing NYC DOT inventory segments take precedence, including entries for which a prior access or date question remained unresolved. Existing dedicated identification and endpoint-grade matching are preserved.
* Thirteen roadbed bridge segments carry an explicit NonPed=D permission. They connect the same named walkable street at both existing, grade-qualified ends. Tunnels, expressways and bridge carriageways lacking this specific walking and end-continuity evidence are outside this rule.
* Both LION line ends were checked against original LION survey nodes. The largest deviation among the retained input candidates was below 0.001 m. No street directions or capacities were changed.

## A/B

Official kit v4.0.3 kept D=20.00, N=17.66, E=14.61, Stage 1=52.27, and local V=2.55. The baseline alley-capacity warning remains. Both walking and cycling provide access to all 47 core cells and connect all 2,162 ordered pairs. Of the previously disconnected pedestrian vertices, 97 are now reachable in the main component. The weak-component share increases from 0.9839 to 0.9892; the cycling share remains 0.9832. Dijkstra paths improve for 672 pedestrian pairs and 47 cycling pairs. The largest modeled savings are 14.21 and 1.10 minutes respectively, with no longer paths in either mode. These are model path comparisons under the same assumed speeds. Applied to the full OD sample the mean savings are 0.586 and 0.004 minutes.

The original 10,998 walking and 10,820 cycling nodes are retained. The addition introduces 816 walking nodes. Of the 23 model output files only the walking nodes, walking links and cycling links change. Both disconnected graphs still contain physical streets and grade-separated or shoreline components; attaining 1.0 by deleting them would misstate the coverage.

The laboratory's detailed files are `all_core_od_comparison.csv`, `result.json`, and `direct_walk_alternatives.csv` beside the integration installer. After root integration, official tallies should be regenerated for the complete candidate.

