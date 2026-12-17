# The Invisible Ocean v2 · Integration guide

Once both Phase 1B Parquet inputs are final and closed, run from the repository root.

```sh
bash pipeline/ocean_v2/run.sh
```

The command runs unit tests before training. It uses the shared scientific Python interpreter, `_local/deps` and three CPU threads. Add `--test` to run tests alone. The `--trial-v1` option uses legacy links and extractions with `data/interim/unified/observations.parquet`. New trial observations become provisional singletons that may repeat across sources and scales. The final run expects linked observations.

## Read-only inputs

- `data/interim/phase1b/linked.parquet` supplies one row per `rid` and one `is_anchor` per `wreck_id`. The `anchor` field contains that anchor’s `rid`. Required columns are listed in `catalog.KEYS` and `catalog.BASE`. Optional `year_min`, `year_max` and `regional_kind` classify periods and separate topography from hydrography.
- `data/interim/phase1b/fields.parquet` needs the same set of `rid` values and nullable `year_sunk`, `cause_primary` and `ppw_risk_proxy`. Missing inputs fail the final run. There is no v1 fallback.
- Contemporary grids come from `data/interim/spatial/h3_r4_ocean_features.parquet` and `h3_r5_coastal_features.parquet`, with receipts for native reconstruction, reefs and ERA5. The run reads no v1 counts, predictions or weights.
- Historical cut-offs use `data/raw/catalog/ukho.zip`, `data/raw/catalog/etopo1.grd.gz` and its `.meta`, and `data/raw/spatial/dcdb/dcdb_multibeam_surveys.parquet`. Terrain is unpacked temporarily in the workspace. Historical predictors bypass the 2026 GEBCO mask.

## Delivery contract

Integrate only **`data/interim/ocean_v2/export/`** after a zero exit status. The build stages files in a temporary sibling directory and promotes them after validating models and tables. The previous version may remain visible during a run. A trial cannot replace a Phase 1B export.

Before copying, require `input_mode="phase1b"` and `ocean_backend_ready=true` in `ocean/MANIFEST.json`. Check both input Parquets against `inputs_sha256`. Paths in `files` are relative to `export/` and include SHA-256, sizes, rows and columns for exported files except the manifest itself. Keep source credits alongside the manifest. The joint fit uses multiple licence regimes. Filtering counts by licence leaves the joint model unchanged.

| Relative path | Contents |
|---|---|
| `core/ocean_r{2,3,4,5}.parquet` | Hexadecimal string key `h3`, lightweight v1 fields, contributions and additional counts. |
| `core/observed_reference_r4.parquet` | Validation counts and predictions, joined one-to-one to r4 by `h3`. |
| `ocean/ocean_h3_r{2,3,4}_lgcp.parquet`, `ocean/ocean_h3_r5_coastal_lgcp.parquet` | `h3_index`, H3 centres, area, covariates, quantiles and explanatory terms. |
| `ocean/site_era_models_h3_r2.parquet` | Five regional site inventory fits, including approximate positions. |
| `ocean/ocean_era_models_h3_r4.parquet` | Hydrographic anchor fits by era and for potentially polluting wreck (PPW) indicators. Unsupported estimates stay null. |
| `ocean/causes.parquet` | Long table of `n` by `resolution`, `h3`, `population`, `era`, `cause_primary`, `ppw_risk_proxy`, anchor licence and strict entity eligibility. Select resolution and population before summing. |
| `ocean/lgcp_coefficients.parquet`, `ocean/scenarios.json` | Coefficients, training counts, support and aggregate quantiles. |
| `ocean/populations.json` | Source reconciliation, coverage losses, events, documents and sites, including unlocated records. |
| `ocean/validation_summary.json` | Overall and per-fold out-of-sample metrics, distances and calibration. |
| `ocean/temporal.json`, `ocean/hindcast_{2015,2020}.parquet` | Temporal tests and reconstructed scores on an independent historical domain. |
| `ocean/weights/` | Numerical fit state for reproduction. Static queries need no inference. |

## Interpretation

1. Resolutions 2 and 3 aggregate eligible r4 children. Resolution 5 uses native coastal cells, local bathymetry and the parent spatial effect. Coverage is partial. Never add resolutions together. The H3 centre is a graphical reference.
2. `observed_count` counts one eligible official hydrographic anchor per entity. `observed_density` and `true_risk_lambda` are per 1,000 km² of water. The latter is a latent intensity conditional on assumptions. `uncertainty` is its q95 minus q05. `detect_prob` depends on the prior and observation covariates. `blindspot_score` ranks the lower q05 estimate of the remaining latent count within a resolution on a 0–100 percentile scale. It gives neither discovery probability nor navigational risk or verified inventory.
3. `hazard_feature` and `effort_feature` identify the largest absolute standardised fixed term in log intensity and detection logit respectively. Contributions retain their sign. At r2 and r3 each term is area-weighted before selection.
4. `n_sites` comprises `n_hydro`, `n_other_exact_site` and `n_approximate_site`. `n_events` combines `n_documentary` and `n_historical_event`. `n_named_location` and `n_chart_polygon` are subsets. `n_hulk` is separate. Approximate or archival positions indicate documentation only. Points without an eligible cell are never moved to the coast. `n_obs_raw` counts eligible hydrographic observations associated with hydrographic anchors. `n_obs_strict` counts anchors whose entire group passes the strict filter.
5. `n_era_*` counts hydrographic anchors. `n_sites_*` and `n_events_*` count the descriptive populations. Loss-year bands are `antiquity` through 500, `sail` from 501 to 1849, `steam_industrial` from 1850 to 1913, `wwi_wwii` from 1914 to 1945 and `modern` from 1946 to 2026. Missing or ambiguous dates remain `unknown`. Editorial periods imply no technology or cause.
6. `n_ppw` includes accepted explicit indicators or a tonnage and propulsion proxy. `n_oil` is the cargo, tanker or fuel subset. Unknown status cannot rule out pollution. At r4 each era’s descriptive composition is calibrated to its total, with an undated remainder. PPW is calibrated separately and overlaps eras. Means are bounded by the cell’s hydrographic total. Intervals condition on estimated composition without propagating its error. Unsupported predictions are null. At r2 each era is normalised to its site total. `scenarios.json` summarises raw diagnostics and optimisation. Test results receive no recalibration against evaluation totals.
7. Use r4 `*_expected_oof` and `*_presence_oof` for comparisons. Prefixes are `naive` for environmental XGBoost, `both` for XGBoost with effort, `bayes` for Bayesian counts with calibrated presence and `lgcp` for observed counts from the thinned process. `*_fitted` uses all anchors and cannot support evaluation. Never join historical maps by row position.

Spatial readiness applies only to this module’s artefacts. The integrator determines `product_backend_ready` for the full product. The status of `academic_human_gold_certified` remains `pending_human_review`.
