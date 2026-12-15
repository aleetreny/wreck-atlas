"""Training and scoring for the observed point process. All fits are CPU-only."""

import json

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.optimize import minimize
from scipy.special import expit

from pipeline.spatial import models_lgcp as lgcp
from pipeline.spatial import validate_spatial as metrics
from pipeline.spatial.state import checkpoint

HAZARD = lgcp.HAZARD_FEATURES_CORE
EFFORT = lgcp.EFFORT_FEATURES_FULL_2026 + lgcp.EFFORT_ARCHIVAL_EXTRA
NAMES = ("naive", "both", "bayes", "lgcp")


def thinned(
    frame, y, mask, edges, name, dest, seed, steps, hazard=HAZARD, effort=EFFORT
):
    cfg = lgcp.ThinnedLGCPConfig(
        hazard_cols=hazard,
        effort_spec=effort,
        seed=seed,
        n_steps=steps,
        mc_samples_train=2,
        prefer_mps=False,
    )
    model = lgcp.ThinnedLGCP(cfg).fit(frame, np.where(mask, y, 0.0), mask, edges)
    restored = checkpoint(model, frame, name, dest)
    restored.svi_trace_ = model.svi_trace_
    return restored


def regression(x, y, offset, logistic=False):
    """Gaussian priors. Return the MAP and inverse observed information."""
    prior = np.ones(x.shape[1])
    prior[0] = 1 / 25

    def objective(beta):
        z = x @ beta + offset
        if logistic:
            cumulant, prediction = np.logaddexp(0, z), expit(z)
        else:
            # Use a differentiable linear tail during optimization only.
            prediction = np.exp(np.minimum(z, 35))
            cumulant = prediction * (1 + np.maximum(z - 35, 0))
        loss = (cumulant - y * z).sum() + 0.5 * (prior * beta) @ beta
        return loss, x.T @ (prediction - y) + prior * beta

    fit = minimize(
        objective,
        np.zeros(x.shape[1]),
        jac=True,
        method="BFGS",
        options={"maxiter": 600, "gtol": 1e-4},
    )
    z = x @ fit.x + offset
    if not logistic and z.max() >= 35:
        raise ValueError("Extreme Poisson fit")
    weight = expit(z) * expit(-z) if logistic else np.exp(z)
    info = x.T @ (weight[:, None] * x) + np.diag(prior)
    cov = np.linalg.inv(info)
    # For large weighted counts a line search can exhaust floating-point
    # precision. Check the Newton step in posterior standard-deviation units.
    decrement = float(fit.jac @ cov @ fit.jac)
    if not np.isfinite(decrement) or decrement > 1e-6:
        raise ValueError(f"MAP convergence failed ({decrement}): {fit.message}")
    return fit.x, cov


def laplace(frame, y, train, names, offset):
    """Log-linear count posterior with area offset. Integrate over beta."""
    sc = lgcp.Standardizer(names).fit(frame, train)
    x = np.column_stack([np.ones(len(frame)), sc.transform(frame)]).astype(float)
    beta, cov = regression(x[train], y[train], offset[train])
    eta = x @ beta + offset
    var = np.maximum(((x @ cov) * x).sum(axis=1), 0)
    state = {
        "names": names,
        "mean": sc.mean_.tolist(),
        "std": sc.std_.tolist(),
        "beta": beta.tolist(),
        "covariance": cov.tolist(),
    }
    return eta, var, state


def bayesian(frame, y, train, inner, cal, names, offset, directory):
    """Fit calibration on an inner held-out region, then refit counts on outer training."""
    if (
        (inner & cal).any()
        or ((inner | cal) & ~train).any()
        or not inner.any()
        or not cal.any()
    ):
        raise ValueError("Invalid calibration split")
    eta, var, _ = laplace(frame, y, inner, names, offset)
    scores = np.column_stack([np.ones(cal.sum()), eta[cal] + var[cal] / 2])
    intercept, uncertainty = regression(
        scores, (y[cal] > 0).astype(float), 0.0, logistic=True
    )
    eta, var, state = laplace(frame, y, train, names, offset)
    logmean = eta + var / 2
    # A nonnegative count necessarily satisfies P(N>=1) <= E[N].
    p = np.minimum(np.exp(logmean), expit(intercept[0] + intercept[1] * logmean))
    state.update(platt=intercept.tolist(), platt_covariance=uncertainty.tolist())
    if directory:
        (directory / "bayes.json").write_text(json.dumps(state, allow_nan=False))
    delta = 1.644854 * np.sqrt(var)
    return np.exp(logmean), p, np.exp(eta - delta), np.exp(eta + delta), intercept


def trees(frame, y, train, hazard, effort, offset, seed, directory):
    """v1 Poisson XGBoost baselines, with a three-thread cap on DMatrix and training."""
    for name, cols in (("naive", hazard), ("both", hazard + effort)):
        scale = lgcp.Standardizer(cols).fit(frame, train)
        x = scale.transform(frame)
        matrix = xgb.DMatrix(
            x[train], label=y[train], base_margin=offset[train], nthread=3
        )
        all_cells = xgb.DMatrix(x, base_margin=offset, nthread=3)
        cfg = {
            "objective": "count:poisson",
            "max_depth": 5,
            "eta": 0.05,
            "subsample": 0.8,
            "colsample_bytree": 0.8,
            "min_child_weight": 5.0,
            "reg_lambda": 5.0,
            "seed": seed,
            "tree_method": "hist",
            "nthread": 3,
            "device": "cpu",
        }
        tree = xgb.train(cfg, matrix, num_boost_round=250, verbose_eval=False)
        mu = np.maximum(tree.predict(all_cells).astype(float), 1e-9)
        if directory:
            path = directory / f"{name}.ubj"
            tree.save_model(path)
            meta = {
                "names": cols,
                "mean": scale.mean_.tolist(),
                "std": scale.std_.tolist(),
                "base_margin": "log(ocean_area_km2/1000)",
            }
            path.with_suffix(".json").write_text(json.dumps(meta, allow_nan=False))
            replay = xgb.Booster(params={"nthread": 3})
            replay.load_model(path)
            if not np.array_equal(
                mu, np.maximum(replay.predict(all_cells).astype(float), 1e-9)
            ):
                raise ValueError("Tree checkpoint mismatch")
        yield name, mu


def comparisons(
    frame, y, train, folds, inner_ok, cal_fold, hazard, effort, seed, directory=None
):
    """Held-out labels are unavailable even to the inner calibration procedure."""
    y = np.where(train, y, 0.0).astype(float)
    cal = train & (folds == cal_fold)
    inner = train & inner_ok
    names = [k for k, _ in effort]
    offset = np.log(frame.ocean_area_km2.to_numpy(dtype=float) / 1000)
    if directory:
        directory.mkdir(exist_ok=True, parents=True)
    result = {}
    for name, mu in trees(frame, y, train, hazard, names, offset, seed, directory):
        phi = metrics.train_dispersion(y, mu, train)
        result[name] = (mu, metrics.presence_prob(mu, phi), phi)
    mu, p, low, high, params = bayesian(
        frame, y, train, inner, cal, hazard + names, offset, directory
    )
    result["bayes"] = (mu, p, metrics.train_dispersion(y, mu, train))
    return (
        result,
        low,
        high,
        {
            "inner_count": int(inner.sum()),
            "calibration_count": int(cal.sum()),
            "calibration_fold": int(cal_fold),
            "platt": params.tolist(),
        },
    )


def summary(y, mu, p, phi):
    if (
        not all(np.isfinite(x).all() for x in (mu, p, phi))
        or (mu < 0).any()
        or not ((p >= 0) & (p <= 1)).all()
    ):
        raise ValueError("Invalid predictive output")
    # v1 also returns test-total-rescaled diagnostics. Never use them as held-out scores.
    result = metrics.evaluate_predictions(y, mu, phi=phi, prob_override=p)
    result.pop("scaled_poisson_ll")
    result.pop("scaled_poisson_dev")
    result["average_precision"] = result.pop("pr_auc")
    result["probability_ranges"] = []
    for k in range(10):
        selected = (p >= k / 10) & ((p < (k + 1) / 10) if k < 9 else (p <= 1))
        result["probability_ranges"].append(
            dict(
                lower=k / 10,
                n=int(selected.sum()),
                observed=float((y[selected] > 0).mean()) if selected.any() else None,
                predicted=float(p[selected].mean()) if selected.any() else None,
            )
        )
    return result


def spatial(frame, y, edges, dest):
    folds = frame.spatial_fold.to_numpy(int)
    if (
        set(folds) != set(range(5))
        or frame.groupby("h3_r1_block").spatial_fold.nunique().max() != 1
    ):
        raise ValueError("Unexpected H3 block split")
    result = pd.DataFrame(
        {
            "h3": frame.h3_index,
            "fold": folds.astype("int16"),
            "observed_count": y.astype("int32"),
        }
    )
    predictions = {name: np.full((3, len(y)), np.nan) for name in NAMES}
    bounds = np.full((2, len(y)), np.nan)
    splits = [
        metrics.buffered_training(frame, folds == i, radius_km=170) for i in range(5)
    ]
    details = []
    for fold, (train, info) in enumerate(splits):
        print("Spatial block", fold, info, flush=True)
        test = folds == fold
        cal_fold = (fold + 1) % 5
        score, lo, hi, inner = comparisons(
            frame,
            y,
            train,
            folds,
            splits[cal_fold][0],
            cal_fold,
            HAZARD,
            EFFORT,
            42 + fold,
        )
        fit = thinned(frame, y, train, edges, f"block_{fold}", dest, 300 + fold, 500)
        mu = fit.predict_posterior(frame[test], n_samples=100)[
            "expected_obs_mean"
        ].astype(float)
        score["lgcp"] = (mu, metrics.presence_prob(mu, fit.phi_), fit.phi_)
        bounds[:, test] = (lo[test], hi[test])
        info.update(
            fold=fold,
            train_anchors=int(y[train].sum()),
            test_anchors=int(y[test].sum()),
            calibration=inner,
            methods={},
        )
        for name, (mu, p, phi) in score.items():
            if name != "lgcp":
                mu, p = mu[test], p[test]
            predictions[name][0, test] = mu
            predictions[name][1, test] = p
            predictions[name][2, test] = phi
            info["methods"][name] = dict(phi=phi, **summary(y[test], mu, p, phi))
        details.append(info)
    result["bayes_q05_oof"], result["bayes_q95_oof"] = bounds
    trained, lo, hi, inner = comparisons(
        frame,
        y,
        np.ones(len(y), bool),
        folds,
        splits[0][0],
        0,
        HAZARD,
        EFFORT,
        42,
        dest / "observed",
    )
    result["bayes_q05_fitted"], result["bayes_q95_fitted"] = lo, hi
    aggregate = {}
    for name, (mu, p, phi) in predictions.items():
        result[name + "_expected_oof"] = mu
        result[name + "_presence_oof"] = p
        result[name + "_phi_oof"] = phi
        aggregate[name] = summary(y, mu, p, phi)
    for name, (mu, p, _) in trained.items():
        result[name + "_expected_fitted"] = mu
        result[name + "_presence_fitted"] = p
    if not np.isfinite(result.select_dtypes("number")).all().all():
        raise ValueError("Incomplete OOF coverage")
    return result, {
        "target": "observed hydrographic anchors per r4 wet cell",
        "buffer_km": 170,
        "folds": details,
        "methods": aggregate,
        "full_calibration": inner,
        "presence": "bayes: inner buffered Platt capped at posterior count mean. Others: training NB2.",
        "ranking": "expected count",
        "calibration_target": "at least one observed anchor",
    }
