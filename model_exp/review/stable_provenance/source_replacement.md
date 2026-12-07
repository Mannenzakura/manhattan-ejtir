# Rebuilding Manhattan map evidence from publisher archives

The one-way Hudson carriageways and Manhattan Island outline use the Geofabrik New York and New Jersey files dated 2026-11-01. The two state extracts contain complementary end segments. OpenStreetMap replication minute 7380135 supplies four modified bridge ways. Minute 7385261 supplies eight revised bridge vertices. Each complete publisher file was downloaded twice and SHA-256 matched. The raw publisher files and traceable crops share the OSM contributor database. Monthly files may rotate from the Geofabrik download server. The full input hashes and dated retrieval records identify the editions used.

The island polygon uses relation 3954665 version 70, its outer and inner way chains and their vertices. The six fixed bridge and tunnel directions retain all tagged one-way, lane and posted-speed values used by the road model, together with the independent Port Authority speed table. The seventh link follows the fixed Lincoln south-bore exit ramp and checks published turn restrictions. The geometry builder projects with EPSG:32618, clips to the original modeled seam, then recomputes each length and its Hausdorff distance to the submitted polyline. The model lengths have millimetre formatting and saved geographic vertices have eight decimals. The full seven-link geometry results are in `evidence/static_geometry.json`.

The original modal clipping polygon had been simplified by a Nominatim response. The submitted modes now use the directly assembled source ring. The symmetric difference in EPSG:32618 was 24.397 m², and independent replay generated the same nine surface/transit node, link and zone connector files byte-for-byte. The official frozen S2 geography remains separately supplied. The NYC borough polygon and NJ clipped municipal land are separate documented administrative products.

The January 2025 island lane comparison now reads all its attributes from the original Geofabrik snapshot and matches them to the predeclared source geometry. The static scored edit minute remains independent of LION construction and preserves the earlier source-cohort rule. The November 1 Midtown transfer uses a small and extended clip on the New York archive. All 166 large-clip directions and all 53 small-clip directions were retained, with 85 and 33 exact agreements respectively. New way versions can reflect edits to unrelated attributes; the per-way lineage ledger retains these differences. Geofabrik and OSM map sources share underlying community contributions. The older request-based raw Overpass and map-snapshot inputs have been retired from this build.

## Independent replay

The regional PBF inputs are referenced at their publisher URLs. Two unchanged original gzip minute files, the derived regional crops and XML clips are packaged. `pipeline/params/stable_geography/crop_sha256.json` lists canonical crop hashes. OpenStreetMap data are licensed under ODbL 1.0. Run these optional commands from the city directory with Python, pyosmium 4.3.2, Shapely and pyproj available. The ordinary offline model replay uses the packaged compact crops.

```text
python pipeline/extract_geometry.py --pbf new-york-261101.osm.pbf --out ny261101.json.gz
python pipeline/extract_geometry.py --pbf new-jersey-261101.osm.pbf --out nj261101.json.gz
python pipeline/midtown_extract.py new-york-261101.osm.pbf midtown_output
python pipeline/static_geography.py --city .
python pipeline/build_evidence.py --bundle .
```

A separate road-inventory reconstruction replaced the prior live state service with the official two-vintage state GDB. The county crop, source receipts, all-road matching rules and coverage comparison are documented in [State road inventory](../static_ris/README.md).
