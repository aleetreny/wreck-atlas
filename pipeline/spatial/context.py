"""Aligned environmental covariates for the contemporary descriptive fits only."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.acquire import sha
from pipeline.spatial.config import INTERIM_DIR

REEFS = INTERIM_DIR.parent / "reefs"
ERA5 = INTERIM_DIR.parent / "era5"
REEF_FEATURES = ["aca_in_mapped_region", "reef_mapped_area_frac"]
REEF_DETAILS = REEF_FEATURES + ["aca_mapped_region_frac", "reef_coverage_status"]
WIND_FEATURES = ["era5_wind10_p99_ms", "era5_wind10_ge17p2_frac"]
DETAILS = REEF_DETAILS + WIND_FEATURES
NULLABLE = {"reef_mapped_area_frac"}


def wind_manifest():
    info = json.loads((ERA5 / "manifest.json").read_bytes())
    if (
        info["license"] != "CC-BY-4.0"
        or info["observations_per_node"] != 43828
        or not info["start_utc"].startswith("1981-01-01")
        or not info["end_utc"].startswith("2010-12-31")
    ):
        raise ValueError("Recheck ERA5 period and licence")
    code = Path(__file__).resolve().parents[1] / "era5"
    for name in ("build.py", "fetch.py", "check_native.py"):
        if sha(code / name) != info["builder_sha256"][name]:
            raise ValueError("Rebuild ERA5 after changes")
    return info


def provenance():
    meta = json.loads((REEFS / "manifest.json").read_bytes())
    wind = wind_manifest()
    source = meta["primary_source"]
    if source["license"] != "CC-BY-4.0":
        raise ValueError("Recheck reef licence")
    return [
        dict(
            key="aca_reef_extent_consolidated",
            citation=source["credit"],
            url="https://doi.org/10.5281/zenodo.3833242",
            license=source["license"],
            license_url=source["license_url"],
            levels={level: v["sha256"] for level, v in meta["outputs"].items()},
        ),
        dict(
            key="arco_era5_wind_1981_2010",
            citation=wind["credit"],
            url="https://doi.org/10.24381/cds.adbb2d47",
            license=wind["license"],
            license_url=wind["license_url"],
            levels={k.split(".")[0]: v["sha256"] for k, v in wind["outputs"].items()},
            changes="1981–2010, six-hourly 10 m wind speed, p99 and fraction >= 17.2 m/s on the 1.5 degree grid, bilinear interpolation to H3 centres",
        ),
    ]


def paths():
    return {
        f"{root.name}_{name}": root / name
        for root in (REEFS, ERA5)
        for name in ["manifest.json", "r4.parquet", "r5.parquet"]
    }


def features(level):
    if level not in (4, 5):
        raise ValueError("Unknown native level")
    suffix = "ocean" if level == 4 else "coastal"
    path = INTERIM_DIR / f"h3_r{level}_{suffix}_features.parquet"
    grid = pd.read_parquet(path)
    meta = json.loads((REEFS / "manifest.json").read_bytes())["outputs"][f"r{level}"]
    values = REEFS / f"r{level}.parquet"
    if sha(path) != meta["source_spatial_sha256"] or sha(values) != meta["sha256"]:
        raise ValueError("Mismatched reef grid")
    extra = pd.read_parquet(values, columns=["h3_index", *REEF_DETAILS])
    if not grid.h3_index.is_unique or grid.h3_index.tolist() != extra.h3_index.tolist():
        raise ValueError("Misaligned reef keys")
    climate = ERA5 / f"r{level}.parquet"
    if sha(climate) != wind_manifest()["outputs"][climate.name]["sha256"]:
        raise ValueError("Mismatched ERA5 grid")
    wind = pd.read_parquet(climate)
    if not grid.h3_index.tolist() == wind.h3_index.tolist():
        raise ValueError("Misaligned ERA5 keys")
    out = pd.concat([grid, extra[REEF_DETAILS], wind[WIND_FEATURES]], axis=1)
    validate(out)
    return out


def validate(frame):
    validate_wind(frame)
    frac = frame.reef_mapped_area_frac
    mask = frame.aca_in_mapped_region
    if (
        mask.isna().any()
        or not frac.notna().eq(mask).all()
        or not frac[mask].between(0, 1).all()
    ):
        raise ValueError("Invalid reef coverage indicator")
    if (
        not np.isfinite(frame.aca_mapped_region_frac).all()
        or not frame.reef_coverage_status.isin(
            [
                "full_mapped_region",
                "partial_mapped_region",
                "outside_tropical_domain",
                "tropical_deep_outside_mapped_region",
                "tropical_shallow_unmapped",
            ]
        ).all()
    ):
        raise ValueError("Unknown coverage status")


def validate_wind(frame):
    if (
        not np.isfinite(frame[WIND_FEATURES].to_numpy()).all()
        or not frame.era5_wind10_ge17p2_frac.between(0, 1).all()
        or (frame.era5_wind10_p99_ms < 0).any()
    ):
        raise ValueError("Invalid ERA5 wind data")
