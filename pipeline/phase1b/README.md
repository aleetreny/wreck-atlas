# Reproducing GlobalWrecks 1B

The [data contract](../../docs/FRONTEND_DATA_CONTRACT.md) describes the installed package. The [final audit](../../research/audits/FINAL_COMPLETENESS_AUDIT.md) distinguishes product readiness from human validation. Run commands from the repository root. Verification requires no network listener or data publication.

## Environment and release checks

Exact reconstruction depends on the snapshots and receipts preserved under `data/`. Git holds the code and aggregate checks. Source APIs can change. The local environment uses CPython 3.12, [pinned dependencies](../requirements.txt), Poppler for PDFs and Node for consumer tests. Install the isolated test clients with `npm install --prefix _local/wasm @duckdb/duckdb-wasm@1.33.1-dev57.0 pmtiles@4.5.0`. The GIS dependencies include a reader for original archives. Do not run the legacy MLX reader.

```bash
umask 077
export PYTHON=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps:$PWD/pipeline/mbes"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO PYTHONDONTWRITEBYTECODE=1
bash pipeline/phase1b/tests.sh
"$PYTHON" -m pipeline.phase1b.receipts
"$PYTHON" -m pipeline.phase1b.corpus check
"$PYTHON" -m pipeline.phase1b.judge
"$PYTHON" -m pipeline.phase1b.coverage
"$PYTHON" -m pipeline.phase1b.verify
(cd data/processed && shasum -a 256 -c SHA256SUMS)
"$PYTHON" -m pipeline.phase1b.privacy --final
```

`verify` checks both catalogues, decoded tiles and geometries, crop provenance, all profiles, meshes and elevations, and the file manifest. The Node client opens native databases and Parquet files in DuckDB-WASM. Private validation compares anomaly locations against observations and ports along WGS84 geodesics. Never print private objects in error logs.

## Rebuild the inputs

1. Preserve the verified snapshot in `data/interim/phase1b/base_v1`. The [earlier workflow](../README.md) documents its origins. Reuse the source text index, catalogues, documentary controls, covariates and surfaces. The retrospective comparison reads archived 4B responses solely to measure differences.
2. See the [regional](../../research/audits/SOURCES_REGIONAL.md), [European](../../research/audits/EXTRA_EU.md), [North American](../../research/audits/EXTRA_NA.md) and [Unified](../../research/audits/UNIFIED.md) inventories for source filters. `python -m pipeline.unified.build --stage final` rebuilds the observation Parquet. `pipeline.phase1b.measurements` corrects polygon precision and separates LINZ source year from discovery year before linkage, packaging and spatial fitting.
3. `python -m pipeline.phase1b.entities train` fits Splink and generates comparisons without textual validation references. `python -m pipeline.phase1b.blind` prepares the [independent review](../../research/review_1b/README.md). Preserve any annotations in progress. Keep answer packs out of Git.
4. Prepare survey lists with the [survey index](../survey_v2/README.md), [additional index](../extra_survey_v2/README.md), `python -m pipeline.cloud.blue_jobs`, `python -m pipeline.phase1b.surveys` and `python -m pipeline.phase1b.bags`. Use `python -m pipeline.phase1b.expand blue` to add Unified references without generating SSL examples. Before the BAG pilot, `python -m pipeline.phase1b.contributors` cross-checks recovered BlueTopo measurements against the BAG archive. `python -m pipeline.phase1b.optional` prepares gallery-only campaigns. The [transfer protocol](../surface_check/PROTOCOL.md) freezes selection and evaluation code.
5. `bash pipeline/seafloor_v2/run.sh prepare` creates a labelled training set without identifiers or positions. Only four anonymous tensors enter the working volume. Proposal indexes and dossiers remain in restricted local storage.

## Paid computation

**The GPU cut-off has been reached.** These notes document the original runs. Checking the installed product starts no paid work. [compute.json](../../research/audits/metrics/v2/compute.json) records configurations, parameters and receipt hashes. The [ledger](../MODAL_BUDGET_LEDGER.md) counts both phases, including failed trials. Rebuilding files or changing job names never resets the balance.

The control environment used `modal==1.6.3` under `_local/modal-deps` with `MODAL_PROFILE=alejandrotreny100` and `PYTHONPATH="$PWD/_local/modal-deps:$PWD"`. The only billable Modal entry point is `python -m pipeline.cloud.runner STAGE SUFFIX SECONDS OPTIONS_JSON`. Each run reserves funds first and reconciles against the per-application report. After interruption, wait for container shutdown and use `python -m pipeline.cloud.runner --settle`. Never delete a pending reservation or repeat a full queue because a local download failed.

- The private volume held compressed queues in `/in/`, reader weights in `/qwen`, training tiles in `/ssl` and the anonymous supervised archive at `/supervised.npz`. Each task checks its input hash. Workers read and discard original rasters inside the container.
- The region was `us-east`. Separate pilots preceded measured batches. The USD 32.50 GPU cut-off and USD 35 project cap include reservations and protection against late charges.
- `weights` prepares the Qwen revision pinned in [worker.py](../cloud/worker.py). The pilot used `python -c 'from pipeline.cloud.language import pilot; pilot()'`. Form queues with `python -m pipeline.phase1b.queues MODE SUFFIX` and optionally `--limit N`. Modes are `base`, `complete`, `pairs` and `judge`. Judging requires all texts to be processed first. Retrieve reading, pair, review or survey outputs with `python -m pipeline.phase1b.queues fetch STAGE-SUFFIX`. Only complete JSON responses with the correct revision and schema qualify.
- Prepare the second field check with `python -m pipeline.phase1b.challenge revised` and compare using `python -m pipeline.phase1b.challenge score`. Keep synthetic controls separate from documentary cases.
- `blue`, `survey`, `bag` and `extra` return compact arrays and pixel receipts. `pipeline.phase1b.expand` limits retries to transient failures. For BAG, `bounded` checks each file’s inventoried length before accepting its hash and caps temporary downloads at 11 GiB. French and Dutch campaigns leave the transfer protocol unchanged.
- [Seafloor v2](../seafloor_v2/README.md) describes `ssl` and `fit`. Each pilot has a separate directory. Resume canonical training only with the original settings and corpus. Before releasing the Volume, retrieve `encoder.pt`, `detectors.pt`, `ssl_resume.pt`, `fit_resume.pt`, `ssl.json` and `fit.json` from `/seafloor_v2/` into `data/interim/seafloor_v2/` and verify their hashes.

## Private pretraining archive

Before retiring the Modal Volume, the project used SDK 1.6.3 and `MODAL_PROFILE=alejandrotreny100 python -m pipeline.phase1b.corpus fetch --pilot`, then the same command without `--pilot`. Only partitions declared by BlueTopo deliveries were read. Checks covered original NPZ hashes, the partition list against the GPU log and patch structure. Each local file starts with eight little-endian bytes giving the original length, followed by a Zstandard stream. The [aggregate receipt](../../research/audits/metrics/v2/corpus.json) relates both representations.

After closure, `python -m pipeline.phase1b.corpus check` verifies the local archive offline. `python -m pipeline.phase1b.corpus restore` reconstructs and verifies the original NPZ files under `data/restricted/seafloor_v2/ssl/`. Start restoration with at least 40 GiB free to maintain the disk reserve. Anonymous crops, weights and the supervised batch stay out of Git and consumer packages.

## Historical Daytona CPU runs

The [Daytona worker](daytona.py) uses the same surface reader as Modal and accepts two input classes. The British and Pacific queue contains seafloor only, without points or training. Dutch and French campaigns supply licensed context images at public positions, excluded from evaluation. Never transfer the full repository.

1. Following the Modal deliveries, `python -m pipeline.phase1b.expand survey --suffix remaining` created the continuation. This release used `python -m pipeline.phase1b.daytona split survey-remaining.gz coast 4 4` and `python -m pipeline.phase1b.daytona split extra-main.gz sea 3 4`. Both began with four-unit pilots. After European retrieval, `python -m pipeline.phase1b.expand extra --suffix more` and `python -m pipeline.phase1b.daytona split extra-more.gz finish 3 0` prepared the ten remaining units. Remaining batches did not overlap. [daytona.json](../../research/audits/metrics/v2/daytona.json) retains the input digests.
2. The temporary Frankfurt Linux environment used two cores, 8 GiB RAM, 16 GiB disk and a four-hour lifetime. Dependencies were `p7zip-full`, `libexpat1`, `libgomp1`, `libsqlite3-0`, Python 3.12, NumPy 2.2.6, rasterio 1.4.3, pyproj 3.8.0 and requests 2.34.2. BLAS and OpenMP used one thread with `GDAL_CACHEMAX=96`, `GDAL_PAM_ENABLED=NO` and `PROJ_NETWORK=OFF`. Transfer only `cloud` modules sea, blue_jobs, worker and language, both cloud adapters from survey_v2 and extra_survey_v2, package initialisers and this worker. Public queues go in `/work/in/`.
3. The British pilot used `python -Bu -m pipeline.phase1b.daytona work 600 1 survey-daytona-coast-00.gz`. TAR files contain receipts, configuration, processed tiles and compact arrays. Check SHA-256 against the worker output, retrieve to `_local/phase1b/` and run `python -m pipeline.phase1b.daytona install TAR_PATH` for each. Installation rejects unknown paths, links, hash mismatches and existing files.
4. Larger batches used the same interface with queue names and receipt limits. Defra returned HTTP 429 under initial concurrency. Replay serialises its queues. `python -m pipeline.phase1b.daytona backoff` prepares one spaced recovery in the same environment for the same URLs after the wait. It never retries 401, 403 or access failures. Dynamic ZIPs with invalid files are audited by member. The frozen evaluation set remains unchanged.
5. Delete the environment after transfers and verify removal. Record configuration, creation and verified removal in UTC without private identifiers in `data/interim/phase1b/daytona-sandbox.json`. `python -m pipeline.phase1b.daytona account` reconciles receipts and estimates machine lifetime at [published rates](https://www.daytona.io/pricing) without double-counting overlapping processes. This cost is separate from Modal.

## Local rebuild with existing receipts

```bash
"$PYTHON" -m pipeline.phase1b.fields
"$PYTHON" -m pipeline.phase1b.challenge score
"$PYTHON" -m pipeline.route_check_v2.audit --final
"$PYTHON" -m pipeline.phase1b.entities finish
"$PYTHON" -m pipeline.phase1b.judge
"$PYTHON" -m pipeline.language_check_v2.run
bash pipeline/ocean_v2/run.sh
"$PYTHON" -m pipeline.phase1b.spatial_audit
bash pipeline/seafloor_v2/run.sh evaluate
"$PYTHON" -m pipeline.phase1b.vision_report
bash pipeline/surface_check/run.sh evaluate
"$PYTHON" -m pipeline.phase1b.coverage
"$PYTHON" -m pipeline.phase1b.gallery
"$PYTHON" -m pipeline.phase1b.media
```

The documentary field test applies the same merge function twice, first masking structured values and then exposing them. Route checks work on observations. Count publishable voyages after entity resolution. The [ocean evaluation](../ocean_v2/README.md) requires the final catalogue for release. Gallery windows use charted positions only and exclude inferred centroids.

## Stage and replace a local build

Choose an unused staging directory such as `candidate-build`. These steps have no external publishing action.

```bash
"$PYTHON" -m pipeline.phase1b.package candidate-build
"$PYTHON" -m pipeline.phase1b.verify data/interim/phase1b/candidate-build
"$PYTHON" -m pipeline.phase1b.promote candidate-build
"$PYTHON" -m pipeline.phase1b.verify
"$PYTHON" -m pipeline.phase1b.contract
"$PYTHON" -m pipeline.phase1b.privacy --final
```

Promotion uses an atomic macOS directory exchange. The previous version remains in `data/interim/phase1b/archive-*`. Modified, identical and unverified releases are rejected. Recheck the installed copy before sign-off.

The historical backend sign-off command `python -B -m pipeline.phase1b.close` checks the installed manifest, generated contract and compute chain. It repeats seven test suites, spatial controls and private review, writing [completion.json](../../research/audits/metrics/v2/completion.json) only on success. This check requires the original backend-only revision (`5169fc3`). Its web-diff guard intentionally rejects later frontend work. The contract hash recorded there belongs to the original December 15 document. Check that `git status --porcelain` and `git ls-files data` are empty after closure.
