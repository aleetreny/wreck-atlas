# `pipeline/extra_survey_v2/` — Optional §1.3.7 High-Resolution Bathymetry (1 m) & Modal Adapter

Completes the optional open-bathymetry sweep in `docs/GOAL_SPEC_V2.md` §1.3.7 (strictly anonymous, HTTPS-only with verified TLS, native resolution `≤ 4.05 m`, `0` overlap with `data/interim/survey_v2/jobs.jsonl`):

- **`NL_RWS_BODEMHOOGTE_1M`** — Netherlands Rijkswaterstaat 1.0 m pure multibeam GeoTIFFs (`EPSG:28992`, `NAP` and `LAT`, `CC0-1.0`, `core_strict_open=true`). 23 active files (`10.014 GB` total; **12** core Tier 1 files = `8.169 GB` covering **158/158** verified `z < 0` m `rid`s = 158 `linked` entities / 154 clusters at 100 m).
- **`FR_SHOM_LITTO3D_1M`** — France SHOM/IGN Litto3D® 5 km `.7z` prepackages containing 1 km `1.0 m` AAIGrid `.asc` tiles (`Etalab-2.0` / `Licence Ouverte 2.0` for 17/21 hit groups; `SHOM-INSPIRE-open` `presumed_open_unlabeled` pending XML check for 4 `L3D_LIDAR_*` Rance/Polynésie groups). **575** active jobs (**554** with WMS-R opaque center hit = `425.783 GB`, **21** near-only = `18.575 GB`). **Note:** only the greedy high-yield knee is recommended in Phase 1B (**282** tiles / `29.560 GB` cover **2,090 / 3,264** eligible `rid`s = **793 / 1,260** 100 m clusters, 100% `Etalab-2.0`).

Deferred/excluded optional §1.3.7 sources (Norway Kartverket/MAREANO/Høydedata/NGU, Canada CHS NONNA-10/OGSL, SHOM 5 m `MNS` & `MNT_COTIER_5m`, RWS 10–100 m WCS, Germany BSH, Scotland Marine Data, EMODnet 115 m DTM) are documented in [EXTRA_SURVEY_V2.md](../../research/audits/EXTRA_SURVEY_V2.md).

## Files

- `cloud.py` — Self-contained Modal-ready fetch & normalization adapter exposing `iter_rasters(job, scratch, ...)`, `prepare_job(job, scratch, ...)`, and `SUPPORTED_PRODUCTS`. Zero dependency on local Mac files; drop-in compatible with `pipeline/survey_v2/cloud.py` and `pipeline/cloud/sea.py`.
- `build_index.py` — Deterministic, zero-network indexer reading cached metadata under `data/raw/extra_survey_v2/` plus read-only public/unified catalogs to emit:
  - `data/interim/extra_survey_v2/jobs.jsonl` (combined, 598 rows)
  - `data/interim/extra_survey_v2/jobs_nl_rws_bodemhoogte_1m.jsonl` (23 rows)
  - `data/interim/extra_survey_v2/jobs_fr_shom_litto3d_1m.jsonl` (575 rows)
  - `data/interim/extra_survey_v2/excluded_jobs.jsonl` (300 rows)
  - `data/interim/extra_survey_v2/index_summary.json` (stats, yield curve, Modal estimates, SHA-256s)
- `verify_local.py` — Offline unit/security/schema suite (11 checks, `--offline-only`) plus 8 live end-to-end tests (~122 MB transient, `0` MB raw retained; writes receipts to `data/interim/extra_survey_v2/verify_receipts/` and `verify_summary.json`).

## Local Commands (≤ 2 threads, no bytecode)

```sh
# Rebuild indices offline from cached metadata:
PYTHONPATH="$PWD/_local/deps:$PWD" PYTHONDONTWRITEBYTECODE=1 \
  OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2 GDAL_NUM_THREADS=2 \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.extra_survey_v2.build_index

# Offline unit + schema tests only (< 2 s):
PYTHONPATH="$PWD/_local/deps:$PWD" PYTHONDONTWRITEBYTECODE=1 \
  OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2 GDAL_NUM_THREADS=2 \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.extra_survey_v2.verify_local --offline-only

# Full offline + live verification (~122 MB transient download, 0 MB raw retained):
PYTHONPATH="$PWD/_local/deps:$PWD" PYTHONDONTWRITEBYTECODE=1 \
  OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2 GDAL_NUM_THREADS=2 \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -u -m pipeline.extra_survey_v2.verify_local
```

## Orchestrator Integration (`pipeline/cloud/sea.py` & `runner.py`)

This package was prepared without modifying `pipeline/cloud/`. To execute on Modal from the orchestrator:

1. **Dependencies (`pipeline/cloud/runner.py`):**
   - `NL_RWS_BODEMHOOGTE_1M`: requires **only** existing `survey` base packages (`rasterio`, `numpy`, `pyproj`, `requests`) plus `.add_local_python_source("pipeline.extra_survey_v2")`.
   - `FR_SHOM_LITTO3D_1M`: additionally install **one** `.7z` extractor — `.apt_install("p7zip-full")` (preferred, `7z`) or `.apt_install("libarchive-tools")` (`bsdtar`) or `.pip_install("py7zr")`.
2. **Dispatch (`pipeline/cloud/sea.py` `external()`):**
   ```python
   if job["product"] in {"NL_RWS_BODEMHOOGTE_1M", "FR_SHOM_LITTO3D_1M"}:
       from pipeline.extra_survey_v2.cloud import iter_rasters
   else:
       from pipeline.survey_v2.cloud import iter_rasters
   ```
   Call signature is identical:
   ```python
   iter_rasters(
       job, str(tmp),
       return_meta=True, receipt_out=receipt,
       threads=1, timeout=(12.0, 65.0), max_retries=2,
   )
   ```
   *(For large multi-GB SHOM `.7z` tiles over transatlantic links, prefer `timeout=(15.0, 180.0)`.)*
3. **CRITICAL — `sea.py` `transfer_windows()` CRS guard:**
   `pipeline/cloud/sea.py` (`transfer_windows`, lines 190–198) maps unknown `product` values to **`EPSG:3577` (Australian Albers)**. Keep **`job["evaluation"] = False`** (matches `evaluation_default: false` in `jobs.jsonl`) unless you explicitly add metric EPSG routing for `NL_RWS_BODEMHOOGTE_1M` (`28992`) and `FR_SHOM_LITTO3D_1M` (per-region CRS, e.g. `2154` for mainland/Corsica, or from `job["default_crs"]`).
4. **Queue construction:** Attach `job["points"] = [[rid, lon, lat], ...]` dynamically from `data/interim/unified/observations.parquet` using `job["bbox_wgs84"]` (same pattern as `pipeline/phase1b/surveys.py`). Individual coordinates are never stored in `jobs.jsonl`, receipts, or yielded `.meta.json`.
5. **Recommended wave slicing:**
   - `j["recommended_wave"] == "wave1_rws_core"` — 12 RWS files, `8.169 GB`, 158 verified submerged `rid`s (`~$0.09–$0.28` compute).
   - `j["recommended_wave"] == "wave2_shom_30gb"` — 282 SHOM tiles, `29.560 GB`, 2,090 `rid`s / 793 clusters (`~$0.30–$0.83` compute; run a `< $0.25` pilot of 4–6 small tiles first to measure real `.7z` solid-block decompression speed in `us-east`).
   - `j["recommended_wave"] == "wave3_shom_100gb"` — optional 113 SHOM tiles, `69.478 GB`, +727 `rid`s / +267 clusters (`~$0.57–$1.82` compute).
   - `wave4_shom_heavy_tail_optional` (`300.0 GB`, 1.49 `rid`s/GB), `wave5_repeat_or_near_only` (`45.5 GB`, 0 marginal), and `wave6_background_ssl_froc` (10 RWS files, `1.707 GB`, 0 exact submerged hits) are optional / not recommended in Phase 1B.

## Output GeoTIFF Contract (`iter_rasters`)

- Yields absolute `str` path (or `(str, meta_dict)` when `return_meta=True`) to a single-band `float32`, north-up, tiled 256×256, `DEFLATE` (`predictor=3`, `sparse_ok=True`, `BIGTIFF=IF_SAFER`) GeoTIFF in a projected metric CRS (metres, never reprojected), holding strictly **submerged** elevation (`-11000.0 <= z < 0.0`, negative down) with explicit `nodata=NaN`.
- Sibling `<tif_path>.meta.json` and GDAL dataset tags carry provenance (`product`, `job_id`, `basin`, `member`, `source_url`, `source_crs`, `reprojected`, `negated_from_source`, `vertical_sign`, `vertical_datum`, `source_kind`, `license`, `credit`, `valid_pixels`, `area_km2_valid`, `sha256`, `masked_nonnegative_pixels`, `masked_below_min_pixels`).
- **Privacy & security invariants:** Strict HTTPS allowlist (`downloads.rijkswaterstaatdata.nl`, `services.data.shom.fr`) + blocked-host denylist (`wrecksite.eu`, `uboat.net`, `seabed.admiralty.co.uk`, `gmwd`) enforced hop-by-hop on redirects (`allow_redirects=False`); verified TLS (never `verify=False`); zero retries on HTTP `401`/`403` (`PermissionError`); 6 GiB scratch cap; path-traversal/symlink/wildcard rejection for `.7z` members; **zero** coordinates or bounds in `meta`, receipts, or exception messages.
