"""Stress-test new UKHO detections with dated predictors only and no test-total offset.

Restrict to the static contemporary H3 wet-cell support, using full H3 areas. The
catalogue is a snapshot, so this is a hindcast, not an archived prospective trial.
"""

import argparse
import json

import h3
import numpy as np
import pandas as pd
import torch
from sklearn.metrics import average_precision_score, roc_auc_score

from pipeline import relief
from pipeline.acquire import atomic, sha
from pipeline.normalize import WORK
from pipeline.spatial.models_lgcp import (
    ThinnedLGCP,
    ThinnedLGCPConfig,
    build_h3_edge_index,
    fit_predict_baselines,
)

OUT = WORK / "temporal"
INPUT = WORK / "spatial" / "h3_r4_ocean_features.parquet"
EXPOSURE = [
    "log_cliwoc",
    "log_icoads_sail",
    "log_icoads_steam",
    "log_icoads_ww",
    "log_icoads_postwar",
    "north",
    "east",
    "ecef_x",
]
SEED = 5122015


def scoring(y, raw):
    observed = y > 0
    if (raw < 0).any() or not np.isfinite(raw).all():
        raise ValueError("Invalid intensity")
    score = np.maximum(raw.astype(float), 1e-12)
    # Conditional distribution given an event, without using its location or
    # a future total to calibrate the prediction.
    logprob = np.log(score) - np.log(score.sum())
    ok = observed.any() and not observed.all()
    return dict(
        auc=float(roc_auc_score(observed, score)) if ok else None,
        average_precision=float(average_precision_score(observed, score))
        if ok
        else None,
        nats_per_detection=float((y @ logprob) / y.sum()) if y.sum() else None,
    ), logprob


def gain(y, diff, blocks):
    # Fixed model and evaluation support. Resample block totals, paired across
    # methods, with each event retaining its original normalized log score.
    if not y.sum():
        return None
    present = y > 0
    _, i = np.unique(blocks[present], return_inverse=True)
    n = np.bincount(i, weights=y[present])
    total = np.bincount(i, weights=(y * diff)[present])
    if len(n) < 10:
        return dict(
            blocks=len(n),
            effective_blocks=float(n.sum() ** 2 / (n @ n)),
            estimate=float(total.sum() / n.sum()),
            low=None,
            high=None,
        )
    rng = np.random.default_rng(SEED)
    means = []
    for _ in range(20):
        draws = rng.integers(0, len(n), size=(50, len(n)))
        means.extend(total[draws].sum(axis=1) / n[draws].sum(axis=1))
    lo, hi = np.quantile(means, [0.025, 0.975])
    return dict(
        blocks=len(n),
        effective_blocks=float(n.sum() ** 2 / (n @ n)),
        max_share=float(n.max() / n.sum()),
        estimate=float(total.sum() / n.sum()),
        low=float(lo),
        high=float(hi),
    )


def inputs(d, cut, terrain=False):
    # Use only lines whose surveys ended and entered the archive before cut.
    # Contemporary wet mask is fixed. TID changes are evaluation strata only.
    effort = [(f"log_dcdb_archived_{cut}", 1)]
    x = d[["h3_index", "lat", "lon", *EXPOSURE[:5], *(k for k, _ in effort)]].copy()
    a, b = np.radians(x.pop("lat")), np.radians(x.pop("lon"))
    x["north"], x["east"], x["ecef_x"] = (
        np.sin(a),
        np.cos(a) * np.sin(b),
        np.cos(a) * np.cos(b),
    )
    x["ocean_area_km2"] = [h3.cell_area(c, "km^2") for c in x.h3_index]
    if terrain:
        x = x.merge(
            pd.read_parquet(relief.PATH), on="h3_index", how="left", validate="1:1"
        )
        if x[relief.FEATURES].isna().any().any():
            raise ValueError("Incomplete relief")
    return x, effort


def audit_dates(c):
    raw = pd.read_csv(
        WORK.parent / "raw/catalog/ukho.zip",
        sep="\t",
        dtype=str,
        keep_default_na=False,
        usecols=["wreck_id", "last_amended_date", "last_detection_year"],
    )
    g = raw.groupby("wreck_id")
    raw["source_id"] = raw.wreck_id.where(
        g.wreck_id.transform("size").eq(1),
        raw.wreck_id + "." + (g.cumcount() + 1).astype(str),
    )
    raw["amended"] = pd.to_datetime(
        raw.last_amended_date, format="%Y%m%d", errors="coerce"
    ).dt.year
    raw["latest"] = pd.to_numeric(raw.last_detection_year, errors="coerce")
    m = c.merge(raw, on="source_id", how="left", validate="1:1")
    if m.wreck_id.isna().any() or not m.wreck_id.eq(m.original_id).all():
        raise ValueError("Missing UKHO detection date record")
    return m


def training(c, cut):
    year = c.discovery_year
    return (
        year.between(1500, cut - 1)
        & c.amended.between(year, cut - 1)
        & (c.last_detection_year.eq("") | c.latest.between(year, cut - 1))
        & (c.year_sunk.isna() | c.year_sunk.le(year))
    ).fillna(False)


def evaluate(d, catalog, cut, edges, blocks, terrain):
    features = EXPOSURE + (relief.FEATURES if terrain else [])
    tag = "relief_" if terrain else ""
    x, effort = inputs(d, cut, terrain)

    def counts(mask):
        return (
            catalog.loc[mask, "h3_index"]
            .value_counts()
            .reindex(x.h3_index, fill_value=0)
            .to_numpy(dtype=float)
        )

    train = training(catalog, cut)
    if (
        not training(catalog.loc[catalog.amended.lt(cut)], cut)
        .reindex(catalog.index, fill_value=False)
        .equals(train)
    ):
        raise ValueError("Training depends on post-cut amendments")
    y = counts(train)
    ok = np.ones(len(x), dtype=bool)
    model = ThinnedLGCP(
        ThinnedLGCPConfig(
            hazard_cols=features,
            effort_spec=effort,
            seed=SEED + cut,
            n_steps=400,
            prefer_mps=False,
        )
    )
    model.fit(x, y, train_mask=ok, edges=edges)
    from pipeline.spatial.state import checkpoint

    model = checkpoint(model, x, f"dated_{tag}{cut}", OUT / "weights")
    dist = model.predict_posterior(x, n_samples=96)
    baselines = fit_predict_baselines(x, y, ok, features, effort, seed=SEED + cut)
    scores = {
        k: v["pred_true_score"]
        for k, v in baselines.items()
        if k
        in {
            "null_homogeneous",
            "poisson_glm_naive",
            "xgb_poisson_naive",
            "maxent_logistic_naive",
        }
    }
    scores.update(
        lgcp_true=dist["expected_true_mean"],
        lgcp_unfound=dist["expected_unfound_mean"],
        lgcp_observed=dist["expected_obs_mean"],
    )
    pd.DataFrame(dict(h3=x.h3_index, n_train=y, **scores)).to_parquet(
        OUT / f"scores_{tag}{cut}.parquet", index=False
    )
    # Evaluation labels and survey deltas are introduced only after scoring.
    known = catalog.year_sunk.notna() & catalog.year_sunk.lt(cut)
    measured = catalog.sensor.isin(
        [
            "acoustic sensor",
            "video sensor",
            "LIDAR",
            "diver sighting",
            "magnetic sensor",
        ]
    )
    future = (
        catalog.discovery_year.between(cut, 2026)
        & measured
        & (known | catalog.year_sunk.isna())
    )
    shared = catalog.original_id.isin(catalog.loc[train, "original_id"])
    ambiguous = int((future & shared).sum())
    future &= ~shared
    if (train & future).any() or set(catalog.original_id[train]) & set(
        catalog.original_id[future]
    ):
        raise ValueError("Temporal overlap")
    new = (
        d[f"dcdb_mbes_km_post{cut}"].gt(0) & d[f"dcdb_mbes_km_pre{cut}"].eq(0)
    ).to_numpy()
    first = catalog.h3_index.map(d.set_index("h3_index").dcdb_mbes_first_year)
    after = future & first.ge(cut) & catalog.discovery_year.ge(first)
    period = future & catalog.discovery_year.le(cut + 4)
    tests = {}
    strata = [
        ("known_prior_loss", future & known, ok),
        ("unknown_loss_included", future, ok),
        ("five_year_known_loss", period & known, ok),
        ("five_year_unknown_included", period, ok),
        ("dcdb_only_known_prior_loss", after & known, new),
        ("dcdb_only_unknown_loss_included", after, new),
        ("cold_cells_unknown_loss_included", future, y == 0),
    ]
    if cut == 2020:
        change = (
            d.tid_new_mbes_19_26_frac.ge(0.05) & d.tid19_mbes_frac.lt(0.1)
        ).to_numpy()
        strata.extend(
            [
                ("tid11_change_known_loss", future & known, change),
                ("tid11_change_unknown_included", future, change),
            ]
        )
    for name, outcome, support in strata:
        target = counts(outcome)[support]
        metrics = {}
        lp = {}
        for method, score in scores.items():
            metrics[method], lp[method] = scoring(target, score[support])
        delta = gain(target, lp["lgcp_true"] - lp["xgb_poisson_naive"], blocks[support])
        tests[name] = dict(
            n_cells=int(support.sum()),
            events=int(target.sum()),
            positive_cells=int((target > 0).sum()),
            methods=metrics,
            paired_gain_vs_xgb=delta,
        )
    return dict(
        cut=cut,
        training_events=int(y.sum()),
        excluded_shared_id=ambiguous,
        inputs=list(x.columns),
        training_latest_amendment=int(catalog.amended[train].max()),
        training_rows=int(train.sum()),
        holdouts=tests,
    )


def run(terrain):
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(3)
    d = pd.read_parquet(INPUT)
    c = pd.read_parquet(
        WORK / "linked.parquet",
        columns=[
            "rid",
            "source_id",
            "original_id",
            "source",
            "lat",
            "lon",
            "year_sunk",
            "sensor",
            "discovery_year",
        ],
    )
    c = audit_dates(c[c.source.eq("UKHO")].copy())
    if not c.rid.is_unique:
        raise ValueError("Duplicate UKHO observation")
    c["h3_index"] = [h3.latlng_to_cell(a, b, 4) for a, b in zip(c.lat, c.lon)]
    edges = build_h3_edge_index(d.h3_index.tolist())
    blocks = np.asarray([h3.cell_to_parent(k, 1) for k in d.h3_index])
    result = {
        "feature_hash": sha(INPUT),
        "etopo1": sha(relief.PATH) if terrain else None,
        "catalogue": len(c),
        "off_support": int((~c.h3_index.isin(d.h3_index)).sum()),
        "checks": [evaluate(d, c, t, edges, blocks, terrain) for t in [2015, 2020]],
    }
    atomic(
        OUT / ("holdout_relief.json" if terrain else "holdout.json"),
        json.dumps(result, indent=2, allow_nan=False).encode(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--terrain", action="store_true")
    run(parser.parse_args().terrain)
