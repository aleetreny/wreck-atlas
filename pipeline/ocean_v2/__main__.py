"""Rebuild and verify the entire release before swapping it into export/."""

import argparse
import fcntl
import json
import platform
import shutil
import tempfile
from importlib.metadata import version
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from pipeline.acquire import sha
from pipeline.spatial import config, context

from . import catalog, historical
from .execution import build, resources
from .io import EXPORT, ROOT, hash_paths, report


def fingerprints(trial):
    here = Path("pipeline/ocean_v2")
    code = [
        *here.glob("*.py"),
        here / "run.sh",
        *[
            Path("pipeline") / f"{m}.py"
            for m in (
                "temporal",
                "ukho_dates",
                "ocean",
                "basins",
                "acquire",
                "redteam_spatial/campaigns",
                "redteam_spatial/hindcast",
                "spatial/state",
                "spatial/validate_spatial",
                "spatial/build_h3_grid",
                "spatial/config",
                "spatial/models_lgcp",
                "spatial/context",
                "spatial/export_ocean_artifacts",
            )
        ],
    ]
    stats = catalog.WORK / "spatial/covariate_ingestion_stats.json"
    info = json.loads(stats.read_bytes())
    base = [
        stats,
        historical.ARCHIVE,
        historical.TERRAIN,
        Path(str(historical.TERRAIN) + ".meta"),
        historical.TRACKS,
        *context.paths().values(),
        *catalog.input_paths(trial),
    ]
    for file, digest in info["features_sha256"].items():
        path = stats.parent / file
        if sha(path) != digest:
            raise ValueError("Rebuild stale feature inputs upstream")
        base.append(path)
    if sha(historical.TRACKS) != info["sources_sha256"]["dcdb_multibeam"]:
        raise ValueError("DCDB source changed")
    return hash_paths(base + code)


def verify(dest):
    ocean, core = dest / "ocean", dest / "core"
    points = json.loads((ocean / "populations.json").read_bytes())
    methods = json.loads((ocean / "validation_summary.json").read_bytes())
    temporal = json.loads((ocean / "temporal.json").read_bytes())
    if len(methods["folds"]) != 5 or len(temporal["checks"]) != 2:
        raise ValueError("Incomplete validation")
    for check in temporal["checks"]:
        if (
            check["latest_amendment"] >= check["cut"]
            or check["entity_overlap"]
            or not check["training_replay_without_future"]
        ):
            raise ValueError("Invalid dated training set")
    cube = pd.read_parquet(ocean / "causes.parquet")
    refs = pd.read_parquet(core / "observed_reference_r4.parquet").set_index("h3")
    summary = {}
    for r in (2, 3, 4, 5):
        grid = pd.read_parquet(core / f"ocean_r{r}.parquet").set_index("h3")
        if not grid.index.is_unique or grid.isna().any().any():
            raise ValueError("Incomplete core grid")
        sample = cube[cube.resolution.eq(r) & cube.population.eq("hydro")]
        n = sample.groupby("h3").n.sum().reindex(grid.index, fill_value=0)
        ppw = sample[sample.ppw_risk_proxy.isin(catalog.PPW)]
        flagged = ppw.groupby("h3").n.sum().reindex(grid.index, fill_value=0)
        if (
            not n.eq(grid.observed_count).all()
            or not flagged.eq(grid.n_ppw).all()
            or not grid.n_events.eq(grid.n_historical_event + grid.n_documentary).all()
            or not grid.n_sites.eq(
                grid.n_hydro + grid.n_approximate_site + grid.n_other_exact_site
            ).all()
            or n.sum() != points["hydro_included"][f"r{max(r, 4)}"]
            or (r == 4 and not n.eq(refs.observed_count).all())
        ):
            raise ValueError("Inconsistent exported labels")
        if r in (2, 4):
            name, prefix = (
                ("site_era_models_h3_r2", "n_sites_")
                if r == 2
                else ("ocean_era_models_h3_r4", "n_era_")
            )
            thematic = pd.read_parquet(ocean / f"{name}.parquet").set_index("h3_index")
            for era in catalog.ERAS:
                if not grid[prefix + era].eq(thematic[era + "_obs"]).all():
                    raise ValueError("Mismatched thematic support")
        summary[f"r{r}"] = {
            "cells": len(grid),
            "observed": int(n.sum()),
            "ppw": int(grid.n_ppw.sum()),
        }
    return summary


def manifest(dest, trial, inputs):
    summary = verify(dest)
    if inputs != fingerprints(trial):
        raise RuntimeError("Inputs or model code changed during training")
    files = {}
    for path in sorted(dest.rglob("*")):
        if path.is_file():
            entry = {"sha256": sha(path), "bytes": path.stat().st_size}
            if path.suffix == ".parquet":
                meta = pq.read_metadata(path)
                entry.update(rows=meta.num_rows, fields=pq.read_schema(path).names)
            files[str(path.relative_to(dest))] = entry
    libraries = [
        "numpy",
        "pandas",
        "pyarrow",
        "torch",
        "h3",
        "xgboost",
        "scipy",
        "scikit-learn",
    ]
    data = {
        "input_mode": "trial_v1_plus_unlinked_public" if trial else "phase1b",
        "ocean_backend_ready": not trial,
        "product_backend_ready": None,
        "academic_human_gold_certified": "pending_human_review",
        "spatial_interpretation": "descriptive_scenarios_only",
        "coordinates": "H3 cells and centres only",
        "outcome": "one exact official hydrographic anchor per entity",
        "hydrographic_sources": sorted(catalog.CHARTS),
        "era_upper_inclusive": dict(zip(catalog.ERAS, catalog.ERA_BOUNDS)),
        "trial_caveat": "V1 identity links and fields. New public rows are provisional singletons."
        if trial
        else None,
        "threads": 3,
        "device": "cpu",
        "python": platform.python_version(),
        "versions": {k: version(k) for k in libraries},
        "sources": config.SOURCES,
        "historical_terrain": {
            "name": "NOAA ETOPO1 Ice Surface, cell registered",
            "source": json.loads(Path(str(historical.TERRAIN) + ".meta").read_text())[
                "url"
            ],
            "support": "one or more negative ETOPO1 samples at r6 child centres, full r4 area offset",
        },
        "additional_covariates": context.provenance(),
        "inventory": "GlobalWrecks-Unified mixed permissions. Preserve source-level attribution.",
        "inputs_sha256": inputs,
        "summary": summary,
        "files": files,
    }
    report(dest / "ocean/MANIFEST.json", data)
    print(data["input_mode"], summary, flush=True)


def run(trial):
    ROOT.mkdir(exist_ok=True, parents=True)
    with (ROOT / ".run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if EXPORT.exists():
            prior = json.loads((EXPORT / "ocean/MANIFEST.json").read_bytes())
            if trial and prior["input_mode"] == "phase1b":
                raise ValueError("Refusing to replace final results with a trial")
            unmanaged = (
                {str(p.relative_to(EXPORT)) for p in EXPORT.rglob("*") if p.is_file()}
                - set(prior["files"])
                - {"ocean/MANIFEST.json"}
            )
            if unmanaged:
                raise ValueError(
                    "Unmanaged files in export. Preserve them before rebuilding."
                )
        if shutil.disk_usage(ROOT).free < 35 * 1024**3:
            raise RuntimeError("Insufficient space to preserve 30 GiB free")
        inputs = fingerprints(trial)
        resources()
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".staging-") as tmp:
            dest = Path(tmp) / "new"
            build(dest, trial)
            manifest(dest, trial, inputs)
            old = Path(tmp) / "old"
            if EXPORT.exists():
                EXPORT.rename(old)
            try:
                dest.rename(EXPORT)
            except BaseException:
                if old.exists():
                    old.rename(EXPORT)
                raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial-v1", action="store_true")
    run(parser.parse_args().trial_v1)
