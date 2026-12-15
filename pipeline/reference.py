"""Freeze observed-catalogue baselines and reproduce held-out r4 reference scores."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.special import expit

from pipeline.acquire import atomic, sha
from pipeline.product import CORE, WORK, save
from pipeline.spatial import integrity
from pipeline.spatial.models_lgcp import (
    EFFORT_ARCHIVAL_EXTRA,
    EFFORT_FEATURES_FULL_2026,
    HAZARD_FEATURES_CORE,
    Standardizer,
    fit_predict_baselines,
)
from pipeline.spatial.validate_spatial import (
    buffered_training,
    evaluate_predictions,
    load_merged_r4,
    presence_prob,
    train_dispersion,
)

PATH = CORE / "observed_reference_r4.parquet"
MODELS = WORK / "spatial/weights/observed"
EFFORT = EFFORT_FEATURES_FULL_2026 + EFFORT_ARCHIVAL_EXTRA
KEYS = {"naive": "xgb_poisson_naive", "both": "xgb_effort_plugin"}


def serialize(state, path):
    path.mkdir(exist_ok=True, parents=True)
    header = dict(
        seed=state["seed"],
        null_rate=state["null_rate"],
        logistic_scale=state["logistic_scale"],
    )
    for key in ("hazard", "effort"):
        sc = state[key]
        header[key] = dict(names=sc.cols, mean=sc.mean_.tolist(), std=sc.std_.tolist())
    for key in ("glm", "logistic"):
        est = state[key]
        header[key] = dict(
            coef=est.coef_.ravel().tolist(),
            intercept=float(np.ravel(est.intercept_)[0]),
        )
    for key in KEYS:
        file = path / (key + ".ubj")
        atomic(file, bytes(state[key].save_raw(raw_format="ubj")))
        header[key] = sha(file)
    atomic(
        path / "model.json",
        json.dumps(header, allow_nan=False, sort_keys=True).encode(),
    )


def predict(d, path):
    """Reload numeric parameters only. The area offset is supplied at inference too."""
    model = json.loads((path / "model.json").read_bytes())

    def matrix(label):
        x = model[label]
        sc = Standardizer(x["names"])
        sc.mean_ = np.asarray(x["mean"])
        sc.std_ = np.asarray(x["std"])
        return sc.transform(d).astype(float)

    hazard = matrix("hazard")
    effort = matrix("effort")
    area = np.maximum(d.ocean_area_km2.to_numpy(dtype=float) / 1000, 1e-4)

    def eta(name):
        return hazard @ np.array(model[name]["coef"]) + model[name]["intercept"]

    prob = np.clip(expit(eta("logistic")), 1e-6, 1 - 1e-6)
    out = dict(
        null_homogeneous=np.maximum(area * model["null_rate"], 1e-9),
        poisson_glm_naive=np.maximum(np.exp(eta("glm")) * area, 1e-9),
        maxent_logistic_naive=-np.log(1 - prob) * model["logistic_scale"],
    )
    for key, label in KEYS.items():
        f = path / (key + ".ubj")
        if sha(f) != model[key]:
            raise ValueError("Boosted tree checksum mismatch")
        bst = xgb.Booster({"nthread": 4})
        bst.load_model(f)
        x = hazard if key == "naive" else np.hstack([hazard, effort])
        out[label] = np.maximum(
            bst.predict(xgb.DMatrix(x, base_margin=np.log(area))), 1e-9
        )
    return out


def build(grid, root, validation):
    y = grid.n_obs_dedup.to_numpy(dtype=float)
    folds = grid.spatial_fold.to_numpy()
    if set(folds) != set(range(5)):
        raise ValueError("Incomplete spatial partition")
    holdout = {k: np.full(len(y), np.nan) for k in KEYS}
    phi = {k: np.full(len(y), np.nan) for k in KEYS}
    for fold in (*range(5), None):
        if fold is None:
            tr = te = np.ones(len(y), dtype=bool)
            seed = 42
            path = root / "full"
        else:
            te = folds == fold
            tr, _ = buffered_training(grid, te)
            seed = 42 + fold
            path = root / f"fold_{fold}"
        state = {}
        result = fit_predict_baselines(
            grid,
            np.where(tr, y, 0.0),
            tr,
            HAZARD_FEATURES_CORE,
            EFFORT,
            seed=seed,
            state=state,
        )
        serialize(state, path)
        replay = predict(grid.loc[te], path)
        for k, v in replay.items():
            np.testing.assert_allclose(
                v, result[k]["pred_obs"][te], rtol=1e-10, atol=1e-10
            )
        if fold is not None:
            for key, label in KEYS.items():
                holdout[key][te] = replay[label]
                phi[key][te] = train_dispersion(y, result[label]["pred_obs"], tr)
        else:
            fitted = replay
    table = pd.DataFrame(
        dict(h3=grid.h3_index, fold=folds, observed_count=grid.n_obs_dedup)
    )
    for key, label in KEYS.items():
        stats = evaluate_predictions(y, holdout[key], phi=phi[key])
        expected = validation["spatial_block_cv"][label]
        for metric in (
            "n_cells",
            "obs_total",
            "pred_total",
            "roc_auc",
            "pr_auc",
            "poisson_ll",
            "nb2_ll",
            "brier",
        ):
            if stats[metric] != expected[metric]:
                raise ValueError(
                    f"Reference reproduction failed for {label} {metric}: {stats[metric]} vs {expected[metric]}"
                )
        table[key + "_expected_oof"] = holdout[key]
        table[key + "_presence_oof"] = presence_prob(holdout[key], phi[key])
        table[key + "_expected_fitted"] = fitted[label]
    return table


def verify():
    info = json.loads((MODELS / "receipt.json").read_bytes())
    if (
        info["reference"] != sha(PATH)
        or info["code"] != sha(Path(__file__))
        or info["validation"] != sha(WORK / "spatial/validation_results.json")
        or len(info["weights"]) != 18
        or any(sha(MODELS / name) != v for name, v in info["weights"].items())
    ):
        raise ValueError("Stale reference model or predictions")
    ref = pd.read_parquet(PATH)
    main = pd.read_parquet(CORE / "ocean_r4.parquet")
    if not ref.h3.is_unique or not ref.set_index(
        "h3"
    ).observed_count.sort_index().astype(int).equals(
        main.set_index("h3").observed_count.sort_index().astype(int)
    ):
        raise ValueError("Inconsistent observed grid")
    return info


def run():
    validation = integrity.current()
    table = build(load_merged_r4(), MODELS, validation)
    save(table, PATH)
    weights = {
        p.relative_to(MODELS).as_posix(): sha(p) for p in sorted(MODELS.glob("*/*"))
    }
    receipt = dict(
        reference=sha(PATH),
        code=sha(Path(__file__)),
        weights=weights,
        validation=sha(WORK / "spatial/validation_results.json"),
    )
    atomic(
        MODELS / "receipt.json", json.dumps(receipt, sort_keys=True, indent=2).encode()
    )
    verify()
    print(len(table), "cells, out-of-fold and fitted models reproduced")


if __name__ == "__main__":
    run()
