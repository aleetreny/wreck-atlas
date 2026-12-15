"""Sharp bounds for unobserved dates on fixed temporal model predictions.

The reports contain counts and metrics only. See DATING.md for the estimand.
"""

import argparse
import json
import math
from itertools import combinations
from pathlib import Path

import h3
import numpy as np
import pandas as pd
from scipy.stats import rankdata

from pipeline import temporal
from pipeline.acquire import atomic, sha
from pipeline.redteam_spatial import campaigns, dating_check

PATH = temporal.WORK / "redteam_spatial/dating.json"
VALIDATION = Path("data/processed/ocean/validation_summary.json")
UKHO = Path("data/raw/catalog/ukho.zip")
LINKED = temporal.WORK / "linked.parquet"
SEASONS = (2015, 2020)
PREDS = ("lgcp_true", "xgb_poisson_naive")
MEASURED = {
    "acoustic sensor",
    "video sensor",
    "LIDAR",
    "diver sighting",
    "magnetic sensor",
}


def check(ok, label):
    if not ok:
        raise ValueError(label)


def block_bound(counts, blocks):
    """Smallest sum of squared block sizes for k events via marginal costs."""
    _, inv = np.unique(blocks, return_inverse=True)
    caps = np.bincount(inv, weights=counts).astype(int)
    costs = sorted(2 * i + 1 for n in caps for i in range(n))
    k = np.arange(1, len(costs) + 1)
    return k**2 / np.cumsum(costs)


def envelope(counts, blocks, lgcp, naive):
    """Positive cell membership fixes ranks. Within-cell counts weight log scores."""
    y = np.asarray(counts)
    n = len(y)
    check(y.ndim == 1 and y.dtype.kind in "iu" and (y >= 0).all(), "Invalid counts")
    check(
        n > 0 and all(np.shape(v) == (n,) for v in [blocks, lgcp, naive]),
        "Unaligned inputs",
    )
    cells = np.flatnonzero(y)
    check(
        len(cells) < n and len(cells) <= 16, "Reassess enumeration for changed support"
    )
    total = int(y.sum())
    if not total:
        return []
    scores = [np.maximum(np.asarray(v, dtype=float), 1e-12) for v in [lgcp, naive]]
    logp = [temporal.scoring(y, np.asarray(v))[1] for v in [lgcp, naive]]
    delta = logp[0] - logp[1]
    ranks = rankdata(scores[0], method="average") - rankdata(
        scores[1], method="average"
    )
    ceilings = block_bound(y[cells], np.asarray(blocks)[cells])
    rows = [
        {
            "events": k,
            "max_effective_blocks": float(ceilings[k - 1]),
            "min_auc": float("inf"),
            "max_auc": -float("inf"),
            "min_nats": float("inf"),
            "max_nats": -float("inf"),
            "possible_gain_both": False,
            "certain_gain_both": True,
        }
        for k in range(1, total + 1)
    ]
    for m in range(1, len(cells) + 1):
        for selected in combinations(cells, m):
            idx = list(selected)
            # Difference of rank sums. Both Mann–Whitney corrections are identical.
            auc = float(ranks[idx].sum() / (m * (n - m)))
            mandatory = delta[idx].tolist()
            costs = np.sort(np.repeat(delta[idx], y[idx] - 1))
            for extra in range(len(costs) + 1):
                # Use the same rounded sum for the unique full-capacity allocation.
                a = math.fsum(mandatory + costs[:extra].tolist())
                b = math.fsum(mandatory + costs[::-1][:extra].tolist())
                k = m + extra
                dst = rows[k - 1]
                dst["min_auc"] = min(dst["min_auc"], auc)
                dst["max_auc"] = max(dst["max_auc"], auc)
                dst["min_nats"] = min(dst["min_nats"], float(a / k))
                dst["max_nats"] = max(dst["max_nats"], float(b / k))
                dst["possible_gain_both"] |= bool(auc > 0 and b > 0)
                dst["certain_gain_both"] &= bool(auc > 0 and a > 0)
    check(all(r["min_nats"] <= r["max_nats"] for r in rows), "Inverted bounds")
    return rows


def selection(links, grid, cut):
    uk = temporal.audit_dates(
        links[links.source.eq("UKHO")].rename(columns={"wreck_id": "entity_id"})
    )
    train = temporal.training(uk, cut)
    h3s = pd.Series(
        [h3.latlng_to_cell(a, b, 4) for a, b in zip(uk.lat, uk.lon, strict=True)],
        index=uk.index,
    )
    support = campaigns.support(grid, cut)
    check(
        np.array_equal(
            support,
            grid[f"dcdb_mbes_km_post{cut}"].gt(0)
            & grid[f"dcdb_mbes_km_pre{cut}"].eq(0),
        ),
        "New undated campaigns",
    )
    first = h3s.map(grid.set_index("h3_index").dcdb_mbes_first_year)
    active = uk.sensor.isin(MEASURED) & uk.discovery_year.between(cut, 2026)
    prior = uk.year_sunk.lt(cut).fillna(False)
    shared = uk.original_id.isin(uk.original_id[train])
    recent = (
        active
        & ~shared
        & first.ge(cut)
        & uk.discovery_year.ge(first)
        & h3s.isin(grid.h3_index[support])
    )
    check(
        not (recent & prior).any(),
        "Dated outcomes now available. Reevaluate the unknown-date-only estimand.",
    )
    unknown = recent & uk.year_sunk.isna()
    target = uk[unknown].copy()
    check(
        not (train & unknown).any()
        and target.original_id.is_unique
        and target.entity_id.is_unique
        and not target.duplicated(["lat", "lon"]).any(),
        "Repeated event or temporal leakage",
    )
    ids = links.wreck_id.isin(target.entity_id) & links.source.ne("UKHO")
    extra = links[ids]
    reported = pd.read_csv(
        UKHO,
        sep="\t",
        usecols=["wreck_id", "reported_year"],
        dtype=str,
        keep_default_na=False,
    )
    selected = reported[reported.wreck_id.isin(target.original_id)]
    check(
        len(selected) == len(target) and selected.wreck_id.is_unique,
        "Unexpected report identity",
    )
    yrs = pd.to_numeric(selected.reported_year, errors="coerce")
    detected = selected.wreck_id.map(target.set_index("original_id").discovery_year)
    valid = yrs.between(1000, 2026)

    def counts(mask):
        return (
            h3s[mask]
            .value_counts()
            .reindex(grid.h3_index, fill_value=0)
            .to_numpy(dtype=int)
        )

    meta = {
        "cut": cut,
        "linked_other_rows": len(extra),
        "linked_other_with_loss": int(extra.year_sunk.notna().sum()),
        "earlier_report_year": int((valid & yrs.lt(detected)).sum()),
        "precut_report_year": int((valid & yrs.lt(cut)).sum()),
        "report_year_available": int(valid.sum()),
        "acoustic": int(target.sensor.eq("acoustic sensor").sum()),
        "support": int(support.sum()),
        "dates_unknown": len(target),
        "positive_cells": int(h3s[unknown].nunique()),
        "duplicate_entities": 0,
    }
    return counts(train), counts(unknown)[support], support, meta


def contrast(grid, cut, config, train, y, support, original):
    file = temporal.OUT / f"scores{config}_{cut}.parquet"
    pred = pd.read_parquet(file)
    check(
        pred.h3.is_unique
        and np.array_equal(pred.h3, grid.h3_index)
        and np.array_equal(pred.n_train, train),
        "Score ordering or training counts changed",
    )
    check(original["training_events"] == int(train.sum()), "Wrong training support")
    hold = original["holdouts"]
    strict = hold["dcdb_only_known_prior_loss"]
    check(
        strict["events"] == 0
        and all(v is None for m in strict["methods"].values() for v in m.values()),
        "Unexpected strict outcome",
    )
    ref = hold["dcdb_only_unknown_loss_included"]
    check(
        ref["events"] == int(y.sum())
        and ref["n_cells"] == len(y)
        and ref["positive_cells"] == int((y > 0).sum()),
        "Discrepant censoring support",
    )
    index = grid.h3_index[support]
    blocks = np.asarray([h3.cell_to_parent(h, 1) for h in index])
    for method, previous in ref["methods"].items():
        scored, _ = temporal.scoring(y, pred[method].to_numpy()[support])
        for k, v in previous.items():
            check(np.isclose(scored[k], v, rtol=0, atol=1e-12), "Score drift")
    rows = envelope(y, blocks, *(pred[m].to_numpy()[support] for m in PREDS))
    a, b = (ref["methods"][m] for m in PREDS)
    for field, metric in [("auc", "auc"), ("nats", "nats_per_detection")]:
        for end in ["min", "max"]:
            check(
                abs(rows[-1][end + "_" + field] - (a[metric] - b[metric])) < 1e-12,
                "All-positive endpoint mismatch",
            )
    return {
        "input_sha256": sha(file),
        "count_vectors_verified": dating_check.enumerate_cells(
            y, blocks, *(pred[m].to_numpy()[support] for m in PREDS), rows
        ),
        "blocks": len(np.unique(blocks[y > 0])),
        "effective_blocks_all": rows[-1]["max_effective_blocks"],
        "possible_gain_at": [r["events"] for r in rows if r["possible_gain_both"]],
        "certain_gain_at": [r["events"] for r in rows if r["certain_gain_both"]],
        "zero_events": {"auc": None, "nats_per_detection": None},
        "by_number_of_prior_losses": rows,
    }


def run(verify=False):
    validation = json.loads(VALIDATION.read_bytes())["historical_hindcasts"]
    grid = pd.read_parquet(temporal.INPUT)
    links = pd.read_parquet(
        LINKED,
        columns=[
            "source",
            "source_id",
            "rid",
            "original_id",
            "lat",
            "lon",
            "year_sunk",
            "discovery_year",
            "sensor",
            "wreck_id",
        ],
    )
    out = {
        "inputs": {
            f.name: sha(f)
            for f in [
                UKHO,
                LINKED,
                temporal.INPUT,
                VALIDATION,
                Path(__file__),
                Path(dating_check.__file__),
                Path(temporal.__file__),
                Path(campaigns.__file__),
                Path(__file__).with_name("DATING.md"),
            ]
        },
        "contrast": "LGCP latent minus XGBoost naive, sensitivity only",
        "checks": [],
    }
    for i, cut in enumerate(SEASONS):
        train, y, support, meta = selection(links, grid, cut)
        for mode in ("_relief", ""):
            key = "holdout" + mode
            src = validation[key]
            check(
                src["feature_hash"] == out["inputs"][temporal.INPUT.name]
                and src["checks"][i]["cut"] == cut,
                "Different hindcast",
            )
            meta[key] = contrast(grid, cut, mode, train, y, support, src["checks"][i])
        out["checks"].append(meta)
    raw = json.dumps(out, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n"
    if verify:
        check(PATH.read_bytes() == raw, "Outdated date sensitivity analysis")
    else:
        atomic(PATH, raw)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    for c in run(parser.parse_args().verify)["checks"]:
        print(
            c["cut"],
            c["dates_unknown"],
            c["positive_cells"],
            c["holdout_relief"]["blocks"],
        )
