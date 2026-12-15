# `pipeline/reefs` — Independent Marine Reef Covariates (Wave 2 Descriptive Only)

Reproducible pipeline to download, verify, and aggregate global **CC BY 4.0** shallow marine reef polygons (**Allen Coral Atlas v2.0 — Reef Extent Consolidated + Mapped Regions**) onto the frozen H3 `r4` (`211,667` cells) and `r5` (`352,378` cells) ocean grids, without imputing values where coverage does not exist.

## Usage (CPU ≤ 2 threads, Disk ≤ 2 GiB)

```zsh
export PYTHONPATH="$PWD/_local/deps:$PWD"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2
export VECLIB_MAXIMUM_THREADS=2 NUMEXPR_NUM_THREADS=2 ARROW_NUM_THREADS=2

/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B -m pipeline.reefs.acquire
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B -m pipeline.reefs.build_grid
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B -m pipeline.reefs.verify
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B -m pipeline.reefs.check_signal
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B -m unittest pipeline.reefs.test_reefs
```

## Outputs

- `data/raw/reefs/` — Verified CC BY 4.0 / PD raw downloads + `download_manifest.json` (SHA-256 + 30-region area reconciliation).
- `data/interim/reefs/r4.parquet` — 211,667 rows, exact 1:1 key alignment with `data/interim/spatial/h3_r4_ocean_features.parquet`.
- `data/interim/reefs/r5.parquet` — 352,378 rows, exact 1:1 key alignment with `data/interim/spatial/h3_r5_coastal_features.parquet`.
- `data/interim/reefs/manifest.json` — SHA-256, schema, coverage limitations, credits, and model-use restrictions.
- `data/interim/reefs/verification_report.json` — Automated antimeridian, high-latitude, brute-force WGS84 geodesic, Lyons (2024), and Natural Earth cross-checks.
- `research/audits/REEFS.md` — Full licensing audit, verification report, and Wave 2 descriptive integration protocol.

## Restrictions

- **Descriptive models only:** Allen Coral Atlas v2.0 derives from 2018–2021 satellite imagery. **NEVER** use in pre-2015 or pre-2020 retrospective hindcasts.
- **Incomplete global coverage:** Covers shallow tropical/subtropical coral reefs (`-31.77°` to `+32.71°`, `<15–20 m`, clear water). Temperate rocky reefs, cold-water/deep reefs, and turbid tropical shelves are intentionally left `NaN` / `null` (zero imputation).
