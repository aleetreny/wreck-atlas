# `pipeline/survey_v2/` — Non-NOAA Open Bathymetry Index & Modal Adapter

Implements `docs/GOAL_SPEC_V2.md` §1.3 (excluding NOAA BlueTopo/NCEI/S-102, which remain on their own `us-east` path):
- **UK Environment Agency (EA)** multibeam (all 4,213 index features across 65 projects: 2,679 coastal + 1,534 riverine, OGL v3.0)
- **UK EA SurfZone DEM 2019** (2 m blended GeoTIFF, OGL v3.0 — only tiles whose `Multi-Beam SONAR` provenance polygons intersect wrecks, recovering NNRCMP/CCO regional coastal monitoring multibeam up to 2019 anonymously)
- **Ireland INFOMAR** (1–10 m, CC BY 4.0, including both multibeam and airborne bathymetric LiDAR tagged by `source_kind`)
- **Australia AusSeabed** (`≤ 5 m` + intersecting `≤ 10 m`, CC BY 4.0, `EMBARGO=No`, deduplicated by canonical archive URL and enriched via `MARINEDATAREGISTER_ACQUISITIONS_INDEX` `NEWGAID` join)
- **New Zealand LINZ `s3://nz-coastal`** (1 m & 2 m topobathymetric coastal DEM COGs, CC BY 4.0, `EPSG:2193`, `NZVD2016`, verified submerged down to −36.6 m)
- **UKHO CHP** optional 1-command offline drop-in hook (`data/raw/ukho_chp/ingest.sh`)

Full verified metrics and audit notes: [SURVEY_V2.md](../../research/audits/SURVEY_V2.md).

## Files

- `cloud.py` — self-contained Modal-ready fetch & normalization adapter exposing `iter_rasters(job, scratch, ...)`, `prepare_job(job, scratch, ...)`, and `ensure_ostn15(cache_dir)`. Zero dependency on Mac files.
- `build_index.py` — reproducible indexer reading cached metadata under `data/raw/survey_v2/`, `data/raw/uk_survey/`, and admitted wreck catalogs to emit `data/interim/survey_v2/{jobs.jsonl,excluded_jobs.jsonl,ea_4213_tile_audit.csv.gz,index_summary.json}`.
- `ukho_hook.py` — offline 1-command scanner for manually deposited UKHO CHP files in `data/raw/ukho_chp/`, matched read-only against `data/interim/mbes/uk_footprints.json`.
- `verify_local.py` — offline unit/schema tests plus live end-to-end verification on 1–2 small samples per provider (keeps only JSON receipts).

## Modal Linux Python 3.12 Usage

`cloud.py` is completely self-contained and only needs `jobs.jsonl` from the Mac.

### Image Dependencies

Required (already in your base image):
- `rasterio>=1.4` (standard manylinux wheel bundles GDAL with **LERC** support, required for NZ `s3://nz-coastal` COGs, plus `DEFLATE`/`ZSTD`/`BIGTIFF`)
- `numpy`, `pyproj`, `requests` (`scipy`, `shapely`, `pandas` are not imported by `cloud.py`)

Recommended extra:
- `zipfile-deflate64>=0.2.0` — required to unpack INFOMAR/GSI ZIP archives compressed with Deflate64 (compression method 9). On Linux, `pip install zipfile-deflate64` or `apt-get install -y p7zip-full` (or `unzip`) provides automatic fallback.
- If using `ensure_ostn15("/tmp/proj")` before projecting WGS84 wreck coordinates into `EPSG:27700`, it fetches the 3 MB BSD-2-Clause OSTN15 shift grid from `https://cdn.proj.org/uk_os_OSTN15_NTv2_OSGBtoETRS.tif` and checks its SHA-256 (`5d6ed64d...`).

### Example Worker Snippet (Modal CPU)

```python
import json
from pathlib import Path
from pipeline.survey_v2.cloud import iter_rasters, ensure_ostn15

# Optional (improves WGS84 -> EPSG:27700 point lookup from ~2-5 m Helmert to ~1 m):
ensure_ostn15("/tmp/proj_grids")

def process_job(job: dict) -> dict:
    receipt: dict = {}
    for tif_path in iter_rasters(
        job,
        scratch="/tmp/survey_scratch",   # <= 15 GiB container disk; 13 GiB soft cap
        receipt_dir="/vol/receipts",     # optional persistent JSON receipt
        receipt_out=receipt,             # populated in-place even on error
        max_scratch_bytes=13 * 1024**3,
        cleanup_yielded=True,            # deletes each GeoTIFF once loop advances
        threads=2,
    ):
        # tif_path is an absolute str path to a single-band float32, north-up,
        # tiled DEFLATE GeoTIFF in a projected metric CRS (metres), holding
        # strictly SUBMERGED elevation (negative down, -11000 < z < 0),
        # with explicit nodata=NaN and metadata in GDAL tags + `<tif_path>.meta.json`.
        run_gallery_and_ssl(tif_path, job)
    return receipt
```

Pass `return_meta=True` to receive `(tif_path, meta_dict)` directly from `iter_rasters`.

### Filtering `jobs.jsonl`

- `j["priority_tier"] == 1` — Pure multibeam (`≤ 5 m`) with net-new wreck entities beyond Wave 3 (290 jobs).
- `j["priority_tier"] <= 2` — Adds topobathymetric LiDAR / MBES+LiDAR with net-new wrecks (NZ Coastal 1 m/2 m, INFOMAR LiDAR, AusSeabed Geographe).
- `j["priority_tier"] <= 3` — Adds UK EA SurfZone 2019 (2 m blended, strictly `Multi-Beam SONAR` provenance polygons containing net-new wrecks).
- `j["priority_tier"] == 4` — 6–10 m net-new (12 jobs, mostly INFOMAR 10 m) plus repeat-epoch/overlapping units with `n_points > 0`.
- `j["priority_tier"] == 5` — Background continuous-seafloor (`n_points == 0`) for SSL pretraining and FROC evaluation (newest epoch per EA tile sorted first).

### Guardrails
- `cloud.py` refuses proprietary/login-gated hosts (`wrecksite.eu`, `uboat.net`, `seabed.admiralty.co.uk`, `gmwd`) with `PermissionError` before any network call.
- HTTP `401`/`403` never retry (raises `PermissionError`).
- **INFOMAR sparse TIFF expansion & Deflate64:** INFOMAR/GSI ZIPs often wrap uncompressed sparse float32 GeoTIFFs (e.g., `ie_GEO16_03.zip` is 18.2 MB compressed → 3.66 GB uncompressed, ~201×; `ie_GEO17_02.zip` is 21.7 MB → 2.51 GB). For stored/standard-Deflate members (method 0/8) that would exceed `max_scratch_bytes`, `cloud.py` automatically streams via `/vsizip/` without extracting to disk. For Deflate64 (method 9), extraction is required; if a rare Deflate64 member exceeds 13 GiB uncompressed, `cloud.py` raises `OSError("Scratch budget exceeded...")` cleanly before touching disk so you can retry only that job with larger Modal `ephemeral_disk`.
- **Geographic reprojection:** For `EPSG:4326` inputs (e.g. 4 INFOMAR WGS84 legs and older AusSeabed ZIPs), `cloud.py` auto-selects the WGS84 UTM zone from the raster centroid and uses equal-area geometric-mean spacing `sqrt(dx_m * dy_m)` (bilinear resampling, masking land `z >= 0` before resampling and clamping after) inside bounded 2048×2048 windows.
- **Defra EA quirks:** Defra EA ZIPs omit `Content-Length`, reject `HEAD` (`405`), and can occasionally emit torn ASCII rows with valid ZIP CRC; `cloud.py` validates every AAIGrid header and per-row token count, accepts the 22 `PM_1685` filenames lacking `.asc`, retries up to `max_retries` to recover damaged members, and mosaics aligned grids (latest filename/survey end date wins in overlaps).
