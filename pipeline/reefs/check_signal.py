"""Read-only descriptive signal sanity check of reef covariates vs tropical catalog counts.

Strictly descriptive diagnostic (NOT a model fit, modifies ZERO spatial artifacts).
Writes ONLY data/interim/reefs/descriptive_signal_check.json.
"""

from __future__ import annotations

import json
import os

for _env in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "ARROW_NUM_THREADS",
):
    os.environ.setdefault(_env, "2")

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from pipeline.reefs.config import (
    INTERIM_DIR,
    OUT_R4_PATH,
    OUT_R5_PATH,
    ROOT,
    SPATIAL_R4_PATH,
    SPATIAL_R5_PATH,
)


def analyze(name: str, reef_path, spatial_path, counts_path) -> dict:
    r = pq.read_table(reef_path).to_pandas()
    s = pq.read_table(
        spatial_path,
        columns=["h3_index", "lat", "ocean_area_km2", "depth_min_m", "dist_coast_km", "has_shoal_lt20m", "tid26_direct_frac"],
    ).to_pandas()
    c = pq.read_table(counts_path, columns=["h3_index", "n_obs_dedup"]).to_pandas()
    df = s.merge(r, on="h3_index", how="inner", validate="1:1").merge(c, on="h3_index", how="left")
    df["n_obs_dedup"] = df["n_obs_dedup"].fillna(0).astype(int)

    out = {"rows": len(df), "total_wrecks": int(df["n_obs_dedup"].sum())}

    # Breakdown by reef_coverage_status
    by_status = {}
    for st, grp in df.groupby("reef_coverage_status"):
        area = float(grp["ocean_area_km2"].sum())
        wr = int(grp["n_obs_dedup"].sum())
        by_status[str(st)] = {
            "cells": int(len(grp)),
            "wrecks": wr,
            "ocean_area_km2": round(area, 1),
            "wrecks_per_1000km2": round(wr / max(area / 1000.0, 1e-6), 4),
        }
    out["by_coverage_status"] = by_status

    # Within valid tropical cells (dist_reef_km notna), compare reef-bearing vs near vs far
    trop = df[df["dist_reef_km"].notna()].copy()
    bins = [
        ("on_reef_0km", trop["dist_reef_km"] == 0.0),
        ("near_0_25km", (trop["dist_reef_km"] > 0.0) & (trop["dist_reef_km"] <= 25.0)),
        ("mid_25_100km", (trop["dist_reef_km"] > 25.0) & (trop["dist_reef_km"] <= 100.0)),
        ("far_gt100km", trop["dist_reef_km"] > 100.0),
    ]
    by_dist = {}
    for lbl, m in bins:
        g = trop[m]
        area = float(g["ocean_area_km2"].sum())
        wr = int(g["n_obs_dedup"].sum())
        by_dist[lbl] = {
            "cells": int(len(g)),
            "wrecks": wr,
            "wrecks_per_1000km2": round(wr / max(area / 1000.0, 1e-6), 4),
            "mean_tid26_direct": round(float(g["tid26_direct_frac"].mean()), 4),
            "frac_gebco_shoal_lt20m": round(float(g["has_shoal_lt20m"].mean()), 4),
        }
    out["tropical_valid_by_dist_reef"] = by_dist

    # Check independence from GEBCO shoals + gradient within ACA Mapped Regions
    mapped = df[df["aca_in_mapped_region"]].copy()
    reef_pos = mapped[mapped["reef_area_km2"] > 0]
    grad = {}
    for lbl, sub in [
        ("mapped_zero_reef", mapped[mapped["reef_area_km2"] == 0]),
        ("mapped_reef_gt0_lt1pct", mapped[(mapped["reef_mapped_area_frac"] > 0) & (mapped["reef_mapped_area_frac"] < 0.01)]),
        ("mapped_reef_1_10pct", mapped[(mapped["reef_mapped_area_frac"] >= 0.01) & (mapped["reef_mapped_area_frac"] < 0.10)]),
        ("mapped_reef_ge10pct", mapped[mapped["reef_mapped_area_frac"] >= 0.10]),
    ]:
        area = float(sub["ocean_area_km2"].sum())
        wr = int(sub["n_obs_dedup"].sum())
        grad[lbl] = {
            "cells": int(len(sub)),
            "wrecks": wr,
            "wrecks_per_1000km2": round(wr / max(area / 1000.0, 1e-6), 4),
            "frac_gebco_shoal_lt20m": round(float(sub["has_shoal_lt20m"].mean()), 4) if len(sub) else None,
        }
    out["mapped_region_gradient"] = grad
    out["independence_vs_gebco_shoals"] = {
        "n_cells_with_aca_reef": int(len(reef_pos)),
        "frac_aca_reef_cells_without_gebco_shoal_lt20m": round(
            float((reef_pos["has_shoal_lt20m"] == 0).mean()), 4
        ) if len(reef_pos) else None,
        "corr_reef_mapped_frac_vs_has_shoal": round(
            float(mapped[["reef_mapped_area_frac", "has_shoal_lt20m"]].corr().iloc[0, 1]), 4
        ) if len(mapped) else None,
    }
    return out


def main() -> None:
    res = {
        "r4": analyze("r4", OUT_R4_PATH, SPATIAL_R4_PATH, ROOT / "data/interim/spatial/wreck_counts_h3_r4.parquet"),
        "r5": analyze("r5", OUT_R5_PATH, SPATIAL_R5_PATH, ROOT / "data/interim/spatial/wreck_counts_h3_r5.parquet"),
    }
    out_p = INTERIM_DIR / "descriptive_signal_check.json"
    out_p.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
