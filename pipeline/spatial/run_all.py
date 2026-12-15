"""Single reproducible CLI orchestrator for Wave 2 (Global Bias-Corrected Thinned LGCP).

Examples:
  # Full end-to-end run from scratch:
  PYTHONPATH=$PWD:$PWD/_local/deps DYLD_FALLBACK_LIBRARY_PATH=$PWD/_local/deps/torch/lib \
    /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.spatial.run_all

  # Fast re-run on updated / Splink-deduplicated catalog (reusing downloaded covariates & H3 grid):
  PYTHONPATH=$PWD:$PWD/_local/deps DYLD_FALLBACK_LIBRARY_PATH=$PWD/_local/deps/torch/lib \
    /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.spatial.run_all \
    --skip-download --skip-grid --points data/interim/model_points.parquet --already-deduplicated
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from pipeline.spatial.acquire_covariates import acquire_all
from pipeline.spatial.build_h3_grid import build_all as build_h3_grid
from pipeline.spatial.config import DEFAULT_POINTS_PATH
from pipeline.spatial.export_ocean_artifacts import train_and_export_all
from pipeline.spatial.integrity import grid_receipts
from pipeline.spatial.prepare_points import prepare_points
from pipeline.spatial.validate_spatial import run_all_validations


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Wave 2 reproducible spatial LGCP pipeline."
    )
    parser.add_argument(
        "--points",
        type=Path,
        default=DEFAULT_POINTS_PATH,
        help="Public points parquet path",
    )
    parser.add_argument(
        "--radius-m",
        type=float,
        default=250.0,
        help="Cross-source spatial dedup radius (m)",
    )
    parser.add_argument(
        "--already-deduplicated",
        action="store_true",
        help="Skip proximity dedup (e.g., Splink catalog)",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Reuse cached raw covariates in data/raw/spatial",
    )
    parser.add_argument(
        "--skip-grid",
        action="store_true",
        help="Reuse built H3 feature parquets in data/interim/spatial",
    )
    parser.add_argument(
        "--skip-validation",
        action="store_true",
        help="Skip CV/LOBO/retrospective validation suite",
    )
    args = parser.parse_args()

    if args.points.resolve() != DEFAULT_POINTS_PATH.resolve():
        parser.error(
            "Release validation requires pipeline.product model_points.parquet. Use prepare_points for a pilot."
        )
    args.already_deduplicated = True
    t0 = time.time()
    if not args.skip_download:
        print("\n>>> [1/5] Acquiring verified global spatial covariates...", flush=True)
        acquire_all()

    if not args.skip_grid:
        print(
            "\n>>> [2/5] Building multi-resolution H3 ocean feature stores...",
            flush=True,
        )
        build_h3_grid()
    else:
        grid_receipts()

    print(
        f"\n>>> [3/5] Preparing public shipwreck points from {args.points}...",
        flush=True,
    )
    prepare_points(
        args.points,
        radius_m=args.radius_m,
        already_deduplicated=args.already_deduplicated,
    )

    if not args.skip_validation:
        print(
            "\n>>> [4/5] Running spatial-block CV, LOBO, retrospective & calibration validations...",
            flush=True,
        )
        run_all_validations()

    print(
        "\n>>> [5/5] Training flagship & multi-era LGCPs and exporting frontend-ready ocean artifacts...",
        flush=True,
    )
    train_and_export_all()

    print(
        f"\n[WAVE 2 PIPELINE COMPLETE] Total elapsed: {time.time() - t0:.1f}s",
        flush=True,
    )


if __name__ == "__main__":
    main()
