# Multibeam bathymetry · Reproduction guide

[Wave 3 audit](../../research/audits/AUDIT_WAVE_3.md) · [Input inventory](inputs.json) · [Aggregate results](metrics.json)

Run from the repository root. The extended evaluation in `extension.py` keeps neighbouring windows in context through `seamless.py` and excludes Australia from all fitting. CNN results belong to the initial pilot. Replay requires no payment, server, data submission or account access.

## Reproduce the 15 December 2026 run

Use the shared interpreter, Wave 1 environment and the original `data/interim/public_points.parquet`. Check its SHA-256 at `metrics.json → benchmark → points_sha256` and library versions at `metrics.json → environment`. The catalogue must contain officially published points. The filter accepts only ENC, AWOIS, UKHO and INFOMAR. Length is in metres.

GSI ZIP files use Deflate64. The reader extension is local to the MBES workspace. To rebuild it on macOS, run the following.

```sh
p=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONPATH="$PWD/_local/deps:$PWD"
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 GDAL_NUM_THREADS=1
CFLAGS="-include stdio.h" uv pip install --no-cache --python "$p" \
  --target data/interim/mbes/deps zipfile-deflate64==0.2.0
```

The frozen inventory defines the sample. `--replay` prefers local copies and checks each file’s hash. If a dynamic index changes or a provider withdraws a file, retrieval against the original hash fails. Preserve originals for exact reproduction. Never substitute new inputs under old hashes. Start each new sample in a separate MBES data directory to prevent mixing cached files and windows.

```sh
set -e
d=pipeline/mbes
"$p" "$d/evidence.py" --replay
"$p" "$d/prepare.py"
"$p" "$d/evidence.py"
"$p" "$d/grid.py"
"$p" "$d/continuity.py"
"$p" "$d/features.py"
"$p" "$d/test_mbes.py"
"$p" "$d/train.py" --pilot
"$p" "$d/train.py"
"$p" "$d/terrain.py"
"$p" "$d/gallery.py"
"$p" "$d/seamless.py"
"$p" "$d/survey_screen.py"
"$p" "$d/grid.py" --expanded
"$p" "$d/extension.py"
"$p" "$d/check.py" --rescore
"$p" "$d/report.py"
```

For a new sample, `acquire.py` starts the metadata, BAG, S-102, Irish and Australian pilots. `blue.py pilot` gets the first NOAA tile, `blue.py blocks` uses predefined areas and `blue.py survey` selects by catalogue density. To reproduce all inputs use `evidence.py --replay`. Use `evidence.py --freeze` only when changing the sample, to rebuild the versioned inventory from local receipts. The working copy retains 823 originals with receipts. The verifier records workspace storage in `checks.total_bytes`. Only one temporary member is decompressed at a time.

## Extension and rescoring

- `pilot_tiles.json` fixes the BlueTopo pilot sample. Legacy training and `seamless.py` use only these tiles and pilot surveys. The gallery uses the expanded eligible NOAA and Irish sets.
- `expand.py` can rebuild the additional selection from complete local `data/interim/blue_inventory/{pilot,inventory}.json` and `data/raw/regional/au_auchd/` copies. It only reads those files. Standard replay uses `evidence.py --replay` with pinned hashes and no remote jobs. Four new AusSeabed deliveries are separated by product and licence. Australian public catalogues are evaluation-only.
- `survey_screen.py` distinguishes nominal coverage from measured pixels and never tries to unlock authenticated British downloads. `grid.py --expanded` rebuilds separate grids. `extension.py` extracts regional features into `data/restricted/mbes/evaluation/` and fits two terrain models per fold. Use `extension.py --evaluate` to refit from hash-verified local features. `check.py --rescore` reloads trusted models and reproduces the curves. Load weights only from the trusted local environment.
- In `metrics.json`, `extension.folds` gives regional results, `extension.summary.lobo` pools five regions and `extension.summary.with_external` adds Australia. Curves use descriptive test thresholds. Before label matching, `review100` retains at most 100 proposals per 1,000 km², rounded down per region.
- In `index.json`, `cog` and `cog_sha256` describe a native single-band float32 elevation grid with NaN outside coverage. Georeferencing applies only to the window centred on the official point’s cell. That window reproduces the image and profiles. The survey’s vertical datum is retained. Never use these data for navigation.

## What can be shared

- The gallery uses only official surfaces and published positions. Join `data/processed/gallery/index.json` on string keys `source` and `source_id`. PNG, JSON and COG paths are relative to the gallery directory. Profiles do not follow hull orientation. Always show both catalogue and raster credits. See the [audit](../../research/audits/AUDIT_WAVE_3.md) for height and coverage definitions.
- `data/interim/mbes/` holds aggregate receipts, recoded source grids, coverage checks and the manifest. `metrics.json` contains shareable aggregate results. `pooled_per_fold_budgets` pools regional budgets. The `seamless` curves include the observed threshold per budget, a fixed zero-threshold point, uncertainty filtering and sensitivity to matching radius.
- Keep derived coordinates, inference crops, internal review queues, regional weights, joint models and their manifest in `data/restricted/mbes/`. Load `.pt` weights on CPU using `weights_only=True`. Read `.pkl` only from the trusted local run. Exclude the private manifest and restricted files from public packages.
- Git must ignore the restricted directory and track no file under it. Run without `python -O` to keep consistency assertions enabled.

## GPU encoder transfer

Use the scientific environment from the repository root. `python -m pipeline.ssl_gpu prepare` rebuilds the background training package. `smoke` checks three local steps. Evaluation replay uses weights and receipts from `data/interim/seafloorssl` and never starts remote computation.

The historical remote procedure required a reservation in both ledgers, a unique run ID, the authorised profile and a convergent pilot. In the pinned Modal environment the pilot command was `python pipeline/ssl_gpu.py pilot wreck-atlas-ssl-pilot-ID`. Fitting replaced `pilot` with `fit` in both arguments after pilot reconciliation. The [ledger](../MODAL_BUDGET_LEDGER.md) now blocks further GPU launches.

```sh
export PYTHONPATH="$PWD/pipeline/mbes:$PWD/_local/deps:$PWD"
"$p" -m pipeline.ssl_probe train
"$p" -m pipeline.ssl_probe test
"$p" -m pipeline.ssl_probe report
```

The reader uses the initial snapshot reproducible via `pipeline.normalize.replay_pilot`. MBES uses only the four specified catalogues. All 70,029 consumed IDs and coordinates matched after the admission filters changed. Production spatial validation must use `model_points.parquet`, which incorporates later linkage.

To add Environment Agency windows and external evaluation, follow the [UK survey steps](../../research/audits/UK_SURVEY.md) after the base gallery. Its original SHA-256 covers just the first 2,030 records. The generator retains existing EA entries and the verifier also runs `python -m pipeline.uk_survey.previews --verify`. A base change requires a separate version.
