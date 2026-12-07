# Spatial demand shrinkage used in this release

The released demand adjustment uses an L2-regularized **Log-Poisson GLM (`lambda = 5.0`, `blend = 0.35`, 12 spatial covariates)** selected by 5-fold household cross-validation on the 2010/11 NYMTC/NJTPA RHTS (`pipeline/params/ml_demand/fit_demand.py`, locked in `model_lock.json`). Six base `log1p` covariates (2020 Census population and households, 2024 LODES workers and workplace jobs, PLUTO 26v3 residential and nonresidential floor area) are augmented with six structural ratios/indicators (`res_share`, `log1p_emp_per_pop`, `workers_per_hh`, `log1p_tot_area`, `is_core`, `landuse_mix_idx`).

The five folds hold entire original households together. The independent validation survey (1997/98 RT-HIS), its 2,000-replicate bootstrap table, traffic counts, and probe speeds are strictly excluded from fitting. Across all 4 purposes (8 purpose-side models), 5-fold mean withheld spatial-share L1 improved from `0.691283` (Direct_ZeroBlend) to `0.681299` (`LogPoisson_GLM_5`, `blend = 0.35`); on the three deployed non-work purposes, L1 improved from `0.728127` to `0.718980`.

Each `purpose x mode x origin market x destination market` total is preserved, each named gateway remains a separate market, and zero fine-OD support is preserved. The `home_work` cohort retains its exact LODES-anchored workplace distribution; only the three non-work purposes (`home_other`, `home_school`, `nonhome`) apply the learned shrinkage multipliers (`ml_factors.csv`, coefficients exported by `fit_coefficients.py` to `coefficients.csv`).

Historical note: `protocol.md` and `fixed_rule_cv.json` are preserved verbatim as archived predecessor Ridge records. The lock preserves the hash of protocol.md. Active model selection and CV results reside in `fit_demand.py`, `cv.csv`, and `model_lock.json`.

Offline training replay: copy this parameter folder to a scratch directory and run `python -B fit_demand.py` followed by `python -B fit_coefficients.py`. The first rebuilds ml_factors.csv, cv.csv and model_lock.json. The second exports coefficients.csv.
