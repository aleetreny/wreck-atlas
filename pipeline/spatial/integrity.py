"""Bind validation reports to model code, input points, features and observation grids."""

import json
from pathlib import Path

from pipeline.acquire import sha

from .config import INTERIM_DIR as DATA

HERE = Path(__file__).parent


def grid_receipts():
    """Reject stale feature caches even if the user skips raw acquisition."""
    import h3

    from .acquire_covariates import is_cached_valid
    from .config import RAW_DIR, SOURCES

    stats = json.loads((DATA / "covariate_ingestion_stats.json").read_bytes())
    native = json.loads((DATA / "_native_v2_stats.json").read_bytes())
    if set(stats["sources_sha256"]) != set(SOURCES):
        raise ValueError("Different covariate source set")
    for key, spec in SOURCES.items():
        raw = RAW_DIR / spec["filename"]
        if not is_cached_valid(raw, spec["url"]):
            raise ValueError(f"Invalid spatial source {key}")
        if (
            json.loads(Path(str(raw) + ".meta.json").read_bytes())["sha256"]
            != stats["sources_sha256"][key]
        ):
            raise ValueError(f"Rebuild features for {key}")
    inputs = {
        k: v for k, v in stats["sources_sha256"].items() if k.startswith("gebco_")
    }
    inputs["h3"] = h3.__version__
    for name in ["native_grid.py", "build_h3_grid.py", "aggregate.cpp"]:
        inputs[name] = sha(HERE / name)
    if native["inputs"] != inputs:
        raise ValueError("Native feature builder changed")
    expected = {"h3_r4_ocean_features.parquet", "h3_r5_coastal_features.parquet"}
    if set(stats["features_sha256"]) != expected or any(
        sha(DATA / name) != stats["features_sha256"][name] for name in expected
    ):
        raise ValueError("Feature receipt mismatch")


def fingerprint():
    files = [p for p in sorted(HERE.iterdir()) if p.suffix in {".py", ".cpp"}]
    files.extend(HERE.parent / name for name in ["temporal.py", "relief.py"])
    files.extend(
        DATA / name
        for name in [
            "prepared_entities.parquet",
            "covariate_ingestion_stats.json",
            "_native_v2_stats.json",
            "h3_r4_ocean_features.parquet",
            "h3_r5_coastal_features.parquet",
            "wreck_counts_h3_r4.parquet",
            "wreck_counts_h3_r5.parquet",
        ]
    )
    files.extend(
        DATA.parent / "temporal" / name
        for name in [
            "etopo1_r4.parquet",
            "holdout.json",
            "holdout_relief.json",
        ]
    )
    files.extend(
        [
            DATA.parent / "model_points.parquet",
            DATA.parent / "linked.parquet",
            DATA.parents[1] / "raw/catalog/ukho.zip",
        ]
    )
    from . import context

    result = {f.name: sha(f) for f in files}
    if len(result) != len(files):
        raise ValueError("Duplicate fingerprint label")
    result.update({label: sha(f) for label, f in context.paths().items()})
    return result


def current(path=DATA / "validation_results.json"):
    data = json.loads(path.read_bytes())
    now = fingerprint()
    prior = data.get("input_sha256", {})
    if prior != now:
        changed = [k for k in set(now) | set(prior) if prior.get(k) != now.get(k)]
        raise ValueError(f"Outdated validation inputs {changed}")
    return data
