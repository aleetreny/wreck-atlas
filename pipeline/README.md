# Reproducing the backend

**Use the [Phase 1B guide](phase1b/README.md) for the current release.** This page records the historical Phase 1A workflow. Its MLX reader, fitting and packaging steps are superseded. Do not run these commands against the installed 1B product.

Run from the repository root. These scripts do not publish anything. See the [audits](../research/audits/) for scientific results and limitations, and the [data contract](../docs/FRONTEND_DATA_CONTRACT.md) for the read interface. Exact reproduction requires local snapshots and pinned models. Portals change, and Git excludes data copies, rasters, weights and sensitive material.

## Local environment

The NOAA comparison and Alaska transcription require Poppler’s `pdftotext`, tested with 26.12.0. The reference platform was Apple Silicon macOS with CPython 3.12.14. Direct dependencies are pinned. A separate installation directory keeps the shared scientific environment intact. On a prepared machine only the environment variables are needed.

```sh
set -e
p=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps:$PWD/_local/pdfdeps"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
export OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=2
export NODE_PATH="$PWD/_local/wasm/node_modules"
export HF_HOME="$PWD/_local/hf"
git check-ignore -q data/restricted/test
mkdir -p data/raw data/interim data/processed
mkdir -p -m 700 data/restricted
umask 077
```

On a fresh machine, use an isolated environment for the listed requirements. The legacy MLX reader runs in its own environment and process. The [MBES guide](mbes/README.md) covers the extra Deflate64 decoder.

```sh
uv pip install --python "$p" --target _local/deps -r pipeline/requirements.txt
uv pip install --python "$p" --target _local/pdfdeps pdfplumber==0.11.11 pdfminer.six==20260107
uv venv --python "$p" _local/llm
uv pip install --python _local/llm/bin/python -r pipeline/requirements-mlx.txt
npm install --prefix "$PWD/_local/wasm" --ignore-scripts --no-fund --no-audit @duckdb/duckdb-wasm@1.33.1-dev57.0 pmtiles@4.5.0
env -u PYTHONPATH HF_HOME="$PWD/_local/hf" _local/llm/bin/python -m pipeline.llm download
```

## Acquisition and linkage

MaSS and AUCHD take several hours because of pauses between requests. Receipts record SHA-256, source URL and date. AUCHD retains selected historical fields plus hashes of the HTML and reduced object. Repeat a command to resume. The two services can run concurrently with one reader per service. The Swedish workflow handles one county at a time and retains the extraction and hashes of both layers. Review changes to versions or licences before publication.

```sh
"$p" -m pipeline.acquire
"$p" -m pipeline.wiid
"$p" -m pipeline.extra_na.run --acquire-only
"$p" -m pipeline.gazetteer
"$p" -m pipeline.historic_ports
"$p" -m pipeline.regional.run
"$p" -m pipeline.extra_eu.acquire
"$p" -m pipeline.acquire mass_details
"$p" -m pipeline.australia
```

Alaska uses a pinned PDF. The first normalisation reconstructs physical cell boundaries using pdfplumber and checks the grid hash. Subsequent runs reuse `data/interim/alaska/grid.json`. Poppler extracts words on every run.

Use `python -m pipeline.regional.run --normalize-only` for the regional cache alone. Exclusions remain in the internal table. The first build checks and fixes the vision benchmark’s reference points independently of the final public catalogue. Never substitute a different point set under the same weights and metrics.

```sh
"$p" -m pipeline.normalize
"$p" -m pipeline.llm prepare
for attempt in first retry; do
  if [ "$attempt" = first ]; then
    env -u PYTHONPATH HF_HUB_OFFLINE=1 _local/llm/bin/python -m pipeline.llm run --batch 32
  else
    env -u PYTHONPATH HF_HUB_OFFLINE=1 _local/llm/bin/python -m pipeline.llm run --retry-rejected --batch 24
  fi
done
for step in link extract product hydro validation; do
  "$p" -m "pipeline.$step"
done
```

After the reader finishes, check every queue entry and the historical comparison. The first pass collects the historical register, metadata and official PDFs screened for provenance. Add `--offline` to the last command for later offline runs.

```sh
"$p" -m pipeline.extra_na.run --verify-only
"$p" -m pipeline.extra_eu.audit
"$p" -m pipeline.documentary
"$p" -m pipeline.documentary --verify
"$p" -m pipeline.reader_audit
"$p" -m pipeline.link_transfer
"$p" -m pipeline.link_transfer --verify
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 "$p" -m pipeline.historical_check.run_all
```

Qwen results are keyed by text hash, model and prompt version. Schema failures are rejected. Structured fields and patterns remain available. Null output conveys missing evidence. See the [blind review guide](../research/audits/REVIEW_PROTOCOL.md) for human annotation.

## Surfaces, temporal validation and vision

Prepare the [ERA5 environment](../research/audits/ERA5.md) with its three local decompression packages. Each block has a hash. Allow temporary storage beyond the cache. Reproject ERA5 and reef data when cell keys change.

```sh
"$p" -m pipeline.spatial.acquire_covariates
"$p" -m pipeline.spatial.build_h3_grid
"$p" -m pipeline.redteam_spatial.native
for step in acquire build_grid verify; do
  OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 "$p" -m "pipeline.reefs.$step"
done
for step in fetch check_native build; do
  "$p" -m "pipeline.era5.$step"
done
"$p" -m pipeline.spatial.run_all --points data/interim/model_points.parquet --already-deduplicated --skip-download --skip-grid
"$p" -m pipeline.ocean
"$p" -m pipeline.reference
"$p" -m pipeline.redteam_spatial.distance
"$p" -m pipeline.redteam_spatial.campaigns
"$p" -m pipeline.redteam_spatial.dating
"$p" -m pipeline.redteam_spatial.dating --verify
```

The [missing-date analysis](redteam_spatial/DATING.md) combines saved predictions with dated DCDB tracks. It writes aggregate bounds to `data/interim/redteam_spatial/dating.json` and checks both extremes by direct enumeration. The `--verify` option requires byte-for-byte reproduction. The release audit repeats the check and stores its hash in `metrics/gates.json`. Documented earlier losses on the strict sample halt the analysis for review of that sample’s definition.

`run_all` verifies hashes before reusing the grid. Repeat the [reef join](reefs/README.md) after any grid change. Validation invokes `relief` and both `temporal` configurations internally. Native aggregation requires C++17 and the pinned H3 API. The temporal relief control deliberately uses the earlier ETOPO1 edition. Parts of PyTorch can run on Metal during spatial fitting. Compare numerical tolerances across platforms. Parameters in `data/interim/spatial/weights/` and `data/interim/temporal/weights/` are reloaded without pickle and sample predictions repeated before export.

The [campaign protocol](redteam_spatial/CAMPAIGNS.md) defines the additional geographical check. [environment.json](../research/audits/metrics/environment.json) records an exploratory comparison of three earlier fits. Run `python -m pipeline.redteam_spatial.environment base.json arrecifes.json arrecifes_viento.json` with validation summaries for the same population. The comparison rejects changes to grids or regional coverage.

For vision, install the MBES dependencies, then run the [base benchmark and extension](mbes/README.md), [British test and gallery extension](../research/audits/UK_SURVEY.md) and [profile refinement](../research/audits/MBES_REFINEMENT.md), in that order. Store inference-derived material only under `data/restricted/`. Load only local weights and caches of verified provenance.

The independent Florida evaluation follows the [frozen protocol](transfer/PROTOCOL.md). Run the full sequence before assembly.

```sh
for step in fetch trial test gallery verify; do
  pipeline/transfer/run.sh "$step"
done
"$p" -m pipeline.uk_survey.previews --verify
PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO "$p" -B -m pipeline.extra_charts
PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO "$p" -B -m pipeline.extra_charts --verify
```

Repeat the British gallery step whenever the base gallery changes. The assembler accepts only the three reviewed indexes and copies the official Florida and additional windows into separate directories. The [dossier check](../research/audits/DOSSIERS.md) needs the final catalogue and retains results privately.

The supplementary self-supervised experiment can be rescored with the existing weights.

```sh
for stage in train test report; do
  PYTHONPATH="$PWD/pipeline/mbes:$PYTHONPATH" "$p" -m pipeline.ssl_probe "$stage"
done
```

Local replay launches no Modal jobs. The [budget ledger](MODAL_BUDGET_LEDGER.md) records the original inventory and pretraining. Historically each remote job required a balance check, a specific `pipeline.budget reserve` entry and reconciliation against application billing, including later revisions. An open reservation blocks the next launch. The absolute cap is USD 35. Phase 1A used a USD 32 GPU cut-off. The active 1B GPU cut-off of USD 32.50 has already been reached.

## Private review queue

Once the catalogue is frozen, follow the [private procedure](../research/audits/DOSSIERS.md) with an isolated destination and no symlink traversal. Verification needs a matching queue. Retain previous versions inside the restricted perimeter if the catalogue changes. Repeat verification with the final artefacts and Git index ready. Exclude the queue from distributions.

## Assembly and consumer tests

```sh
for step in source_audit tiles abyss bundle verify contract; do
  "$p" -m "pipeline.$step"
done
"$p" -m pipeline.contract --check
"$p" -m unittest discover -s pipeline/tests
"$p" pipeline/mbes/test_mbes.py
"$p" -m unittest pipeline.refine.test_refine pipeline.refine.test_dossiers
"$p" -m unittest pipeline.reefs.test_reefs pipeline.era5.test_era5
node pipeline/tests/consumer.cjs
"$p" -m pipeline.audit_release
PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO "$p" -B -m pipeline.refine.dossiers --verify
git diff --check
git status --short
```

Integrity checks read all tiles, match each point to its source and verify hashes, training correspondence and database indexes. The [final audit](../research/audits/FINAL_COMPLETENESS_AUDIT.md) sets the limits on scientific claims. Format checks alone cannot validate a model.
