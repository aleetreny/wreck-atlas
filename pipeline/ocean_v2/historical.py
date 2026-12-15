"""Dated covariates and UKHO sensor-detection hindcasts, never a future-total offset."""

import gzip
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import h3
import h3.api.basic_int as hi
import numpy as np
import pandas as pd
from scipy.io import netcdf_file

from pipeline import temporal
from pipeline.acquire import sha
from pipeline.redteam_spatial.campaigns import support
from pipeline.redteam_spatial.hindcast import PHYSICAL
from pipeline.spatial.build_h3_grid import add_dcdb_features, assign_spatial_blocks
from pipeline.spatial.models_lgcp import build_h3_edge_index

from . import models
from .io import report, save

TERRAIN = Path("data/raw/catalog/etopo1.grd.gz")
ARCHIVE = Path("data/raw/catalog/ukho.zip")
TRACKS = Path("data/raw/spatial/dcdb/dcdb_multibeam_surveys.parquet")
FEATURES = [
    "etopo_depth",
    "etopo_relief",
    "etopo_shelf",
    "etopo_land",
    "north",
    "east",
    "ecef_x",
]


def terrain(dest):
    """Rebuild the support from ETOPO1 alone, adapting v1 relief + independent hindcast."""
    if sha(TERRAIN) != json.loads(Path(str(TERRAIN) + ".meta").read_text())["sha256"]:
        raise ValueError("Changed ETOPO1 archive")
    cells = sorted(
        k for root in hi.get_res0_cells() for k in hi.cell_to_children(root, 4)
    )
    if len(cells) != hi.get_num_cells(4):
        raise ValueError("Incomplete global H3 enumeration")
    values = []
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        path = Path(tmp) / "terrain.nc"
        with gzip.open(TERRAIN, "rb") as src, path.open("wb") as target:
            shutil.copyfileobj(src, target, 1 << 20)
        with netcdf_file(path, "r", mmap=True) as data:
            for dim, n in [("x", 21600), ("y", 10800)]:
                if not np.allclose(
                    data.variables[dim][:],
                    (np.arange(n) + 0.5 - n / 2) / 60,
                    atol=1e-5,
                    rtol=0,
                ):
                    raise ValueError("Shifted ETOPO1 grid")
            for i in range(0, len(cells), 4096):
                sub = [hi.cell_to_children(k, 6) for k in cells[i : i + 4096]]
                n = np.array(list(map(len, sub)))
                start = n.cumsum() - n
                a, b = np.array(
                    [hi.cell_to_latlng(k) for group in sub for k in group]
                ).T
                z = data.variables["z"][
                    np.clip(((a + 90) * 60).astype(int), 0, 10799),
                    ((b + 180) * 60).astype(int) % 21600,
                ]
                if z.min() < -12000 or z.max() > 10000:
                    raise ValueError("Invalid ETOPO1 values")
                depth = np.maximum(0, -z.astype(float))
                wet = np.add.reduceat(depth > 0, start)
                mean = np.add.reduceat(depth, start) / np.maximum(wet, 1)
                relief = np.maximum.reduceat(depth, start) - np.minimum.reduceat(
                    depth, start
                )
                shelf = np.add.reduceat((depth > 0) & (depth <= 200), start) / n
                values.append(
                    np.column_stack(
                        [np.log1p(mean), np.log1p(relief), shelf, 1 - wet / n]
                    )
                )
    g = pd.DataFrame(np.concatenate(values), columns=FEATURES[:4])
    g["h3_index"] = [format(k, "x") for k in cells]
    g = g[g.etopo_land.lt(1)].reset_index(drop=True)
    g["lat"], g["lon"] = np.array([h3.cell_to_latlng(k) for k in g.h3_index]).T
    a, b = np.radians(g.lat), np.radians(g.lon)
    g["north"], g["east"], g["ecef_x"] = (
        np.sin(a),
        np.cos(a) * np.sin(b),
        np.cos(a) * np.cos(b),
    )
    g["ocean_area_km2"] = [h3.cell_area(c, "km^2") for c in g.h3_index]
    g["block"], g["fold"] = assign_spatial_blocks(g.h3_index.tolist())
    return add_dcdb_features(g, 4)[0]


def inputs(g, cut):
    # Neither the current ocean mask nor current survey fields are predictors.
    effort = [(f"log_dcdb_archived_{cut}", 1)]
    x = g[["h3_index", "ocean_area_km2", *FEATURES, effort[0][0]]].copy()
    if not np.isfinite(x.drop(columns="h3_index")).all().all():
        raise ValueError("Incomplete dated inputs")
    return x, effort


def eligible(d):
    c = d.loc[
        d.source.eq("UKHO"),
        [
            "rid",
            "source_id",
            "original_id",
            "wreck_id",
            "sensor",
            "year_sunk",
            "discovery_year",
            "h4",
        ],
    ].rename(columns={"wreck_id": "entity"})
    c = temporal.audit_dates(c)
    if not c.rid.is_unique or c.original_id.isna().any():
        raise ValueError("Unstable UKHO IDs")
    return c


def training(c, cut):
    # Do not use the present-day multi-source linkage or extraction to construct y.
    prior = c.loc[temporal.training(c, cut)]
    return prior.sort_values(["discovery_year", "rid"]).drop_duplicates("original_id")


def held_out(c, train, cut, end, previous):
    future = c[c.discovery_year.between(cut, end) & c.sensor.isin(PHYSICAL)]
    # An older row may fail the amendment filter for training and still show
    # that the object was already known. Veto these on the evaluation side.
    past = c[c.discovery_year.lt(cut)]
    exclude = (
        future.original_id.isin(past.original_id)
        | future.entity.isin(past.entity)
        | future.entity.isin(previous)
        | future.original_id.isin(previous)
    )
    future = (
        future[~exclude]
        .sort_values(["discovery_year", "rid"])
        .drop_duplicates("original_id")
        .drop_duplicates("entity")
    )
    for key in ("rid", "original_id", "entity"):
        if future[key].isin(train[key]).any():
            raise ValueError("Identity leak into holdout")
    return future, int(exclude.sum())


def outcomes(future, anchors, cut):
    """Use v2 loss dates only for an auxiliary response, never to assign discovery."""
    known = future.year_sunk.lt(cut)
    missing = future.year_sunk.isna()
    linked = future.entity.map(anchors.loss)
    extra = (
        missing
        & linked.lt(cut)
        & ~future.entity.map(anchors.year_origin).eq("conflicting")
    )
    extended = known | extra
    broad = known | (missing & ~linked.ge(cut))
    return {
        "structured": known,
        "with_linked_or_extracted": extended,
        "additional_only": extra,
        "extracted_only": extra
        & future.entity.map(anchors.year_origin).eq("extracted"),
        "unknown_included": broad,
    }


def evaluate(g, sample, scores, mask=None):
    if mask is None:
        mask = np.ones(len(g), bool)
    counts = (
        sample.h4.value_counts().reindex(g.h3_index, fill_value=0).to_numpy(float)[mask]
    )
    hit = int(counts.sum())
    result = {
        "events": hit,
        "occupied": int((counts > 0).sum()),
        "support": int(mask.sum()),
        "status": "scored" if hit else "not_estimable",
    }
    if not hit:
        return dict(result, methods=None, gain_vs_naive=None)
    logs, methods = {}, {}
    for name, raw in scores.items():
        methods[name], logs[name] = temporal.scoring(counts, raw[mask])
    delta = temporal.gain(
        counts, logs["lgcp_latent"] - logs["naive"], g.block.to_numpy()[mask]
    )
    return dict(result, methods=methods, gain_vs_naive=delta)


def score(g, train, cut, edges, ocean):
    x, effort = inputs(g, cut)
    y = train.h4.value_counts().reindex(x.h3_index, fill_value=0).to_numpy(float)
    seed = temporal.SEED + cut
    use = np.ones(len(g), bool)
    inner, diag = models.metrics.buffered_training(
        g, g.fold.eq(0).to_numpy(), radius_km=170
    )
    fitted, _, _, calibration = models.comparisons(
        x,
        y,
        use,
        g.fold.to_numpy(),
        inner,
        0,
        FEATURES,
        effort,
        seed,
        ocean / "weights" / f"dated_{cut}",
    )
    fit = models.thinned(
        x, y, use, edges, f"dated_{cut}", ocean / "weights", seed, 400, FEATURES, effort
    )
    pred = fit.predict_posterior(x, n_samples=96)
    scores = {k: v[0] for k, v in fitted.items()}
    scores.update(
        lgcp_latent=pred["expected_true_mean"],
        lgcp_observed=pred["expected_obs_mean"],
        lgcp_unfound=pred["expected_unfound_mean"],
    )
    save(
        ocean / f"hindcast_{cut}.parquet",
        pd.DataFrame(dict(h3=g.h3_index, n_train=y.astype("int32"), **scores)),
    )
    return scores, {
        "cut": cut,
        "n_train": int(y.sum()),
        "excluded_off_grid": len(train) - int(y.sum()),
        "latest_amendment": int(train.amended.max()),
        "columns": list(x.columns),
        "train_counts_sha256": hashlib.sha256(y.tobytes()).hexdigest(),
        "calibration": calibration,
        "calibration_gap_km": diag["min_km"],
    }


def run(d, a, ocean):
    print("Reconstructing historical support and archived DCDB effort", flush=True)
    g = terrain(ocean)
    c = eligible(d)
    edges = build_h3_edge_index(g.h3_index.tolist())
    previous = set()
    checks = []
    for cut in (2015, 2020):
        train = training(c, cut)
        replay = training(c[c.amended.lt(cut) & c.discovery_year.lt(cut)], cut)
        if not train.rid.equals(replay.rid):
            raise ValueError("Training changed after dropping future records")
        scores, meta = score(g, train, cut, edges, ocean)
        # From here onward all operations apply to evaluation labels and strata.
        end = cut + 4
        future, removed = held_out(c, train, cut, end, previous)
        previous.update(future.entity)
        previous.update(future.original_id)
        new = support(g, cut) & g.dcdb_mbes_first_year.le(end).to_numpy()
        first = future.h4.map(g.set_index("h3_index").dcdb_mbes_first_year)
        compatible = future.discovery_year.ge(first)
        tests = {}
        for label, mask in outcomes(future, a, cut).items():
            tests[label] = evaluate(g, future[mask], scores)
            tests["dcdb_" + label] = evaluate(g, future[mask & compatible], scores, new)
        # Discovery as recorded in MaSS is a different endpoint. Its
        # generalised positions never enter training or the UKHO sensor test.
        archaeology = d[
            d.source.isin(["MASS", "DARMC"]) & d.record_kind.eq("wreck_site")
        ]
        prior = d.loc[
            d.source.isin(["MASS", "DARMC", "UKHO"]) & d.discovery_year.lt(cut),
            "wreck_id",
        ]
        extra = archaeology[
            archaeology.discovery_year.between(cut, end)
            & ~archaeology.wreck_id.isin(prior)
        ]
        extra = extra.sort_values(["discovery_year", "rid"]).drop_duplicates("wreck_id")
        loss = extra.wreck_id.map(a.loss)
        dated = loss.lt(cut) | (
            loss.isna() & extra.year_max.lt(cut) & extra.year_min.le(extra.year_max)
        )
        dated &= extra.wreck_id.map(a.year_origin).ne("conflicting")
        tests["archaeology_approximate_known_prior"] = evaluate(g, extra[dated], scores)
        tests["archaeology_approximate_unknown_included"] = evaluate(
            g, extra[dated | (loss.isna() & ~extra.year_min.ge(cut))], scores
        )
        if cut == 2020:
            # Extra years have shorter reporting follow-up. Keep them out of
            # both five-year comparisons and score on the frozen 2020 fit.
            late, _ = held_out(c, train, 2025, 2026, previous)
            for label, mask in outcomes(late, a, cut).items():
                tests["censored_2025_26_" + label] = evaluate(g, late[mask], scores)
        checks.append(
            dict(
                meta,
                through=end,
                excluded_shared_id=removed,
                holdouts=tests,
                test_off_support=int((~future.h4.isin(g.h3_index)).sum()),
                training_replay_without_future=True,
                entity_overlap=0,
            )
        )
    report(
        ocean / "temporal.json",
        {
            "checks": checks,
            "cells": len(g),
            "sensor_list": PHYSICAL,
            "source_discovery_year_counts": d.groupby("source")
            .discovery_year.count()
            .to_dict(),
            "primary": "UKHO physical sensor, structured prior loss, disjoint five-year windows",
            "secondary": "linked/extracted loss evidence and a separate approximate MaSS/DARMC endpoint",
            "excluded": "LINZ SORDAT is a source date. Years 2025-26 scored separately with the 2020 fit and loss cutoff.",
            "limitations": "Retrospective surviving snapshot. ETOPO1 sampled negatives can include inland waters. DCDB lines do not identify discoverers.",
            "confirmed_new_mbes_campaign": "not_estimable",
        },
    )
