# Lane counts on matched directional links

LION supplies the model lane counts for the one-way streets evaluated here. The model fits no parameters to the held-out OSM lane tags. The model year is 2024. Dates in the following table identify map versions.

| Source and scope | Distinct directions | Exact agreement | Role |
| --- | ---: | ---: | --- |
| Entire dated January 2025 island overlap | 3,140 | 2,207 (70.29%) | Reference population for the two rows below |
| Static OSM minute 5,714,519, exact versions present in January 2025 | 340 | 267 (78.53%) | Registered secondary source and admitted lane comparison |
| Remaining dated Geofabrik links | 2,800 | 1,940 (69.29%) | Additional unscored rows in the referenced statewide archive |
| November 2026 Midtown map | 166 | 85 (51.20%) | Separate disclosed comparison on later map versions |
| Smaller November 2026 rectangle | 53 | 33 | All observations also occur in the larger rectangle |

## Selection and interpretation

Of eligible historic hour blocks, the most complete covered 340 links. All 340 are in the same minute, which fits the remaining allowance for carrying compressed publisher bytes for a raw publisher file; ties are broken chronologically. The rule uses link coverage, timestamp and publisher-file size before checking lane agreement. One edit to Russian-language names, changeset 140197766, accounts for all 209 ways on 21 August 2023 at 19:26 UTC. The edit preserved the prior lane values. These are correlated map records. The higher agreement of this subset cannot characterize the other 2,800 directions or the wider city. Relative to January 2025, the 2026 set contributes eleven additional directions and 155 later versions (141 with the same count, 14 changed). Editing a map object does not establish a fresh field survey.

## Source dependencies and reconstruction

The minute is a 2,219,202-byte OSMChange file supplied by the [original OSM publisher](https://planet.openstreetmap.org/replication/minute/005/714/519.osc.gz). Two separate downloads returned HTTP 200 and identical SHA-256, recorded in minute_refetch.json. The posted statewide Geofabrik file provides map geometry and versioned way tags. The packaged extract records its hash and crop recipe. The script checks ordered node IDs and lane, direction, highway and street-name tags against the raw minute. The largest UTM-area component of the NYC borough polygon defines the Manhattan mainland. Only LION-coded streets within a 12 m footprint tolerance can match. Five anchors, a 10 m offset limit and a 20-degree direction tolerance control spatial matching.

The statewide publisher file, registered as an external source, is 458,548,655 bytes. Its own lane attributes and spatial crosswalk now rebuild the complete January cohort. LION and the static minute occupy the two evidence slots. The validator does not admit the other two lane rows. Historical admission sensitivity files predate this partition. The earlier source-order lineage ledger counts the same 3,306 unique versioned observations across 3,151 model links; only attribution of the 340 exactly duplicated observations has changed. An isolated reconstruction with the documented static dependencies reproduced the admitted row bytes without the measured failed sources (withdrawal_replay.json). The admitted row still requires the Geofabrik crosswalk, official borough geometry, and minute. A failure of those dependencies must be disclosed.

The data are available in evidence/stable_lanes/minute.csv and geofabrik_complement.csv. The unsplit reference is evidence/observed_lanes_2025_geofabrik.csv and the later sample is evidence/observed_lanes_2026_new_versions.csv. Historical audit files in this folder retain their original sample and source ordering.
