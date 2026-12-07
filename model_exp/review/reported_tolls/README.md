# Reported Manhattan toll crossings

The public 2010/11 NYMTC/NJTPA RHTS linked-trip file includes up to three self-reported toll facility names (TOPN1–3) and facility types (TLFC1–3). We use the six explicitly named Manhattan toll facilities documented in summary.json when the endpoint county's candidate market agrees, the RHTS mode is private auto, exactly one Manhattan toll facility was unambiguously identified and exactly one end lies within the frozen Manhattan market. We preserve the baseline landing for all other diary records. The correction is a source-based input revision. Neither federal traffic counts, MTA toll counts nor the held-out historical household survey determined these assignments.

Of 1,615 eligible mapped external auto records, 351 reported compatible crossings. The reports confirmed 232 original landings and changed 119. The total across all modes remains 17,499 records (9,917,123 expanded weekday person trips). The 31 accepted Carey reports include 18 changes; no accepted Carey observation was an outbound morning-peak departure. The assigned southbound AM change therefore depends on the model's purpose-specific P-A to O-D and period redistribution. The 2024 counter observed a broader traffic population. An identified landing does not identify every road or a reporter's full path; merging some landings at S2 resolution further limits precision.

## Source replay

Use the reference 4.0.3 environment. Pass the original registered RHTS CSV.zip (SHA-256 in summary.json), the official study_areas folder, a complete corrected city directory and an empty output directory. The tool rebuilds both the original geographic and corrected aggregate controls, restricts reporting to aggregate groups, and verifies the entire corrected decompressed CSV against the supplied frozen model input.

```
python -B review/reported_tolls/replay_diary_from_source.py --bundle . --survey PATH/TO/CSV.zip --study-dir STARTER_KIT/docs/public/study_areas --out PATH/TO/NEW_REPLAY
```

For the default offline city reproduction the published aggregate controls are already included. The diary is used for model construction. Both the classified NYC DOT comparison and the separate historical 1997/98 household comparisons are independent of these names. Received records provide partial coverage and may contain recall error.

