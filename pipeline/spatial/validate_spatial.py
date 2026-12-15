"""Blocked spatial interpolation with a 100 km training exclusion zone.

LOBO and spatial folds evaluate expected observations, not latent risk.
Historical UKHO hindcasts use separate dated predictors and conditional scores.
All LGCP variants fit Poisson observations. NB2 is a predictive calibration.
"""

from __future__ import annotations

import json
import time
from typing import Any

import numpy as np
import pandas as pd
from scipy.special import gammaln
from scipy.stats import kstest, nbinom, poisson, spearmanr
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from pipeline.spatial import context
from pipeline.spatial.config import H3_PRIMARY_RES, INTERIM_DIR
from pipeline.spatial.models_lgcp import (
    EFFORT_ARCHIVAL_EXTRA,
    EFFORT_FEATURES_FULL_2026,
    HAZARD_FEATURES_CORE,
    ThinnedLGCP,
    ThinnedLGCPConfig,
    _fit_nb2_phi_1d,
    build_h3_edge_index,
    fit_predict_baselines,
)

# ---------------------------------------------------------------------------
# Proper Scoring Rules, Ranking Lift & Calibration Diagnostics
# ---------------------------------------------------------------------------


def poisson_loglik_per_cell(y: np.ndarray, mu: np.ndarray) -> float:
    mu_c = np.clip(mu, 1e-12, 1e9)
    return float(np.mean(y * np.log(mu_c) - mu_c - gammaln(y + 1.0)))


def poisson_deviance_per_cell(y: np.ndarray, mu: np.ndarray) -> float:
    mu_c = np.clip(mu, 1e-12, 1e9)
    term = np.where(y > 0, y * np.log(np.maximum(y, 1e-12) / mu_c) - (y - mu_c), mu_c)
    return float(2.0 * np.mean(term))


def nb2_loglik_per_cell(y: np.ndarray, mu: np.ndarray, phi: float) -> float:
    if np.all(np.isinf(phi)):
        return poisson_loglik_per_cell(y, mu)
    mu_c = np.clip(mu, 1e-12, 1e9)
    ll = (
        gammaln(y + phi)
        - gammaln(phi)
        - gammaln(y + 1.0)
        + phi * (np.log(phi) - np.log(phi + mu_c))
        + y * (np.log(mu_c) - np.log(phi + mu_c))
    )
    return float(np.mean(ll))


def presence_prob(mu: np.ndarray, phi: float = float("inf")) -> np.ndarray:
    mu_c = np.clip(mu, 1e-12, 1e9)
    if np.all(np.isfinite(phi)):
        p0 = np.power(phi / (phi + mu_c), phi)
    else:
        p0 = np.exp(-mu_c)
    return np.clip(1.0 - p0, 1e-7, 1.0 - 1e-7)


def expected_calibration_error(
    y_bin: np.ndarray, p_hat: np.ndarray, n_bins: int = 10
) -> tuple[float, list[dict]]:
    """Quantile-binned ECE on presence probability (well-suited to rare-event ocean grids)."""
    edges = np.unique(np.percentile(p_hat, np.linspace(0, 100, n_bins + 1)))
    if len(edges) < 3:
        return float(abs(y_bin.mean() - p_hat.mean())), []
    bins = np.clip(np.digitize(p_hat, edges[1:-1], right=True), 0, len(edges) - 2)
    ece = 0.0
    n = len(y_bin)
    table = []
    for b in range(len(edges) - 1):
        m = bins == b
        cnt = int(m.sum())
        if cnt == 0:
            continue
        emp = float(y_bin[m].mean())
        pred = float(p_hat[m].mean())
        ece += (cnt / n) * abs(emp - pred)
        table.append(
            {"bin": b, "n": cnt, "pred_p": round(pred, 5), "obs_p": round(emp, 5)}
        )
    return float(ece), table


def randomized_pit_metrics(
    y: np.ndarray, mu: np.ndarray, phi: float = float("inf"), seed: int = 42
) -> dict[str, float]:
    """Randomized PIT for discrete count distributions (Czado et al. 2009)."""
    rng = np.random.default_rng(seed)
    mu_c = np.clip(mu, 1e-10, 1e8)
    y_int = np.asarray(y, dtype=np.int64)
    if np.all(np.isfinite(phi)):
        p_nb = phi / (phi + mu_c)
        cdf_hi = nbinom.cdf(y_int, phi, p_nb)
        cdf_lo = np.where(y_int > 0, nbinom.cdf(y_int - 1, phi, p_nb), 0.0)
    else:
        cdf_hi = poisson.cdf(y_int, mu_c)
        cdf_lo = np.where(y_int > 0, poisson.cdf(y_int - 1, mu_c), 0.0)
    u = cdf_lo + rng.uniform(size=len(y_int)) * np.maximum(cdf_hi - cdf_lo, 0.0)
    # Focus also on occupied/non-trivial cells (mu >= 0.05) where PIT tests count dispersion sharply
    ks_all = float(kstest(u, "uniform").statistic)
    active = mu_c >= 0.05
    ks_act = (
        float(kstest(u[active], "uniform").statistic) if active.sum() >= 50 else ks_all
    )
    return {
        "pit_mean_all": round(float(u.mean()), 4),
        "pit_std_all": round(float(u.std()), 4),
        "pit_ks_all": round(ks_all, 4),
        "pit_mean_active": round(float(u[active].mean()), 4)
        if active.sum() >= 50
        else round(float(u.mean()), 4),
        "pit_std_active": round(float(u[active].std()), 4)
        if active.sum() >= 50
        else round(float(u.std()), 4),
        "pit_ks_active": round(ks_act, 4),
    }


def top_k_capture(
    y: np.ndarray,
    score: np.ndarray,
    fracs: tuple[float, ...] = (0.01, 0.05, 0.10, 0.20),
) -> dict[str, float]:
    tot = float(y.sum())
    if tot <= 0:
        return {f"capture_top_{int(f * 100)}pct": 0.0 for f in fracs}
    order = np.argsort(-score)
    y_ord = y[order]
    n = len(y)
    res = {}
    for f in fracs:
        k = max(1, int(round(f * n)))
        res[f"capture_top_{int(f * 100)}pct"] = round(float(y_ord[:k].sum() / tot), 4)
    return res


def evaluate_predictions(
    y: np.ndarray,
    pred_mu: np.ndarray,
    rank_score: np.ndarray | None = None,
    phi: float = float("inf"),
    prob_override: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute complete suite of count, ranking, and calibration metrics."""
    y = np.asarray(y, dtype=np.float64)
    mu = np.clip(np.asarray(pred_mu, dtype=np.float64), 1e-12, 1e9)
    sc = mu if rank_score is None else np.asarray(rank_score, dtype=np.float64)
    y_bin = (y > 0).astype(np.int32)

    p_hat = (
        presence_prob(mu, phi=phi)
        if prob_override is None
        else np.clip(prob_override, 1e-7, 1.0 - 1e-7)
    )
    has_both = (y_bin.sum() > 0) and (y_bin.sum() < len(y_bin))

    roc = float(roc_auc_score(y_bin, sc)) if has_both else float("nan")
    pr = float(average_precision_score(y_bin, sc)) if has_both else float("nan")
    brier = float(brier_score_loss(y_bin, p_hat)) if has_both else float("nan")
    ece, cal_bins = expected_calibration_error(y_bin, p_hat, n_bins=10)
    pit = randomized_pit_metrics(y, mu, phi=phi)
    cap = top_k_capture(y, sc)
    obs_sum = float(y.sum())
    pred_sum = float(mu.sum())
    ratio = pred_sum / max(obs_sum, 1.0)
    # Rescaled Poisson deviance (evaluates pure spatial shape independent of global intercept scale!)
    mu_scaled = mu * (obs_sum / max(pred_sum, 1e-12)) if obs_sum > 0 else mu
    scaled_ll = poisson_loglik_per_cell(y, mu_scaled)
    scaled_dev = poisson_deviance_per_cell(y, mu_scaled)

    rho = (
        float(spearmanr(y, sc).statistic) if (np.std(y) > 0 and np.std(sc) > 0) else 0.0
    )

    return {
        "n_cells": int(len(y)),
        "obs_total": round(obs_sum, 1),
        "pred_total": round(pred_sum, 1),
        "pred_obs_ratio": round(ratio, 4),
        "poisson_ll": round(poisson_loglik_per_cell(y, mu), 5),
        "poisson_dev": round(poisson_deviance_per_cell(y, mu), 5),
        "scaled_poisson_ll": round(scaled_ll, 5),
        "scaled_poisson_dev": round(scaled_dev, 5),
        "nb2_ll": round(nb2_loglik_per_cell(y, mu, phi=phi), 5),
        "roc_auc": round(roc, 4) if np.isfinite(roc) else None,
        "pr_auc": round(pr, 4) if np.isfinite(pr) else None,
        "brier": round(brier, 5) if np.isfinite(brier) else None,
        "ece_10bin": round(ece, 5),
        "spearman_r": round(rho, 4),
        **cap,
        **pit,
        "calibration_bins": cal_bins,
    }


def load_merged_r4() -> pd.DataFrame:
    cp = INTERIM_DIR / f"wreck_counts_h3_r{H3_PRIMARY_RES}.parquet"
    feat = context.features(4)
    cnt = pd.read_parquet(cp)
    df = feat.merge(cnt, on="h3_index", how="left", validate="1:1")
    count_cols = [c for c in cnt.columns if c.startswith("n_")]
    for c in count_cols:
        df[c] = df[c].fillna(0).astype(np.int32)
    return df


# ---------------------------------------------------------------------------
# 1. Spatial-Block Cross-Validation (5-fold H3 res-1 macro blocks)
# ---------------------------------------------------------------------------


def buffered_training(df, te, radius_km=100):
    from scipy.spatial import cKDTree

    from pipeline.basins import sphere

    xyz = sphere(df.lat.to_numpy(dtype=float), df.lon.to_numpy(dtype=float))
    nearest = cKDTree(xyz[te]).query(xyz)[0]
    distance = 12742.0176 * np.arcsin(np.clip(nearest / 2, 0, 1))
    tr = (~te) & (distance >= radius_km)
    return tr, dict(
        min_km=float(distance[tr].min()),
        n_train=int(tr.sum()),
        n_buffer=int((~(tr | te)).sum()),
        n_test=int(te.sum()),
    )


def train_dispersion(y, mean, mask):
    """Give all count models the same training-only NB2 likelihood option."""
    return _fit_nb2_phi_1d(np.asarray(y)[mask], np.asarray(mean)[mask])


def run_spatial_block_cv(
    df: pd.DataFrame,
    edges: tuple[np.ndarray, np.ndarray],
    target_col: str = "n_obs_dedup",
) -> dict:
    print(
        f"\n=== [CV] 5-Fold Spatial-Block CV on {target_col} (N={len(df):,}) ===",
        flush=True,
    )
    y = df[target_col].to_numpy(dtype=np.float64)
    folds = df["spatial_fold"].to_numpy()
    full_effort = EFFORT_FEATURES_FULL_2026 + EFFORT_ARCHIVAL_EXTRA

    oof_preds: dict[str, dict[str, np.ndarray]] = {}
    oof_phis: dict[str, list[float]] = {}

    def init_model(name: str):
        if name not in oof_preds:
            oof_preds[name] = {
                "pred_obs": np.zeros(len(df), dtype=np.float64),
                "pred_true": np.zeros(len(df), dtype=np.float64),
            }
            oof_phis[name] = []

    buffers = []
    prob_lr = np.full(len(df), np.nan)
    for fold in range(5):
        te = folds == fold
        tr, diag = buffered_training(df, te)
        diag["events_buffer"] = int(y[~(tr | te)].sum())
        buffers.append(diag)
        print(
            f"  -- Spatial fold {fold}/4: train={int(tr.sum()):,} ({int(y[tr].sum()):,} wrecks), test={int(te.sum()):,} ({int(y[te].sum()):,} wrecks)",
            flush=True,
        )

        # Baselines
        base = fit_predict_baselines(
            df, y, tr, HAZARD_FEATURES_CORE, full_effort, seed=42 + fold
        )
        for mname, res in base.items():
            init_model(mname)
            oof_preds[mname]["pred_obs"][te] = res["pred_obs"][te]
            oof_preds[mname]["pred_true"][te] = res["pred_true_score"][te]
            if "prob_presence" in res:
                prob_lr[te] = res["prob_presence"][te]
            oof_phis[mname].append(train_dispersion(y, res["pred_obs"], tr))

        # Proposed Thinned models
        configs = {
            "thinned_glm_phys": ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=EFFORT_FEATURES_FULL_2026,
                use_spatial_field=False,
                likelihood="poisson_lgcp",
                n_steps=450,
                seed=100 + fold,
            ),
            "thinned_lgcp_phys": ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=EFFORT_FEATURES_FULL_2026,
                use_spatial_field=True,
                likelihood="poisson_lgcp",
                n_steps=500,
                seed=200 + fold,
            ),
            "thinned_lgcp_full": ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=full_effort,
                use_spatial_field=True,
                likelihood="poisson_lgcp",
                n_steps=500,
                seed=300 + fold,
            ),
        }
        for mname, cfg in configs.items():
            init_model(mname)
            model = ThinnedLGCP(cfg).fit(df, y, train_mask=tr, edges=edges)
            pred = model.predict_posterior(
                df.loc[te], n_samples=80, use_spatial_field=cfg.use_spatial_field
            )
            oof_preds[mname]["pred_obs"][te] = pred["expected_obs_mean"]
            oof_preds[mname]["pred_true"][te] = pred["expected_true_mean"]
            oof_phis[mname].append(pred["phi"])

    summary = {}
    for mname, d in oof_preds.items():
        phi_med = float(np.median(oof_phis[mname]))
        dispersion = np.asarray(oof_phis[mname])[folds]
        p = prob_lr if mname == "maxent_logistic_naive" else None
        if p is not None and not np.isfinite(p).all():
            raise ValueError("Incomplete OOF presence")
        m = evaluate_predictions(
            y,
            d["pred_obs"],
            rank_score=d["pred_obs"] if p is None else p,
            phi=dispersion,
            prob_override=p,
        )
        m["training_phi"] = [
            float(v) if np.isfinite(v) else None for v in oof_phis[mname]
        ]
        m["folds"] = buffers
        m["phi_median"] = round(phi_med, 4) if np.isfinite(phi_med) else None
        # Also evaluate per-fold ROC-AUC & Poisson deviance mean +/- SD across the 5 spatial blocks
        fold_aucs, fold_devs = [], []
        for fold in range(5):
            te = folds == fold
            if (y[te] > 0).sum() > 0:
                fold_aucs.append(
                    float(
                        roc_auc_score(
                            (y[te] > 0).astype(int),
                            d["pred_obs"][te] if p is None else p[te],
                        )
                    )
                )
                fold_devs.append(poisson_deviance_per_cell(y[te], d["pred_obs"][te]))
        m["fold_roc_auc_mean"] = round(float(np.mean(fold_aucs)), 4)
        m["fold_roc_auc_sd"] = round(float(np.std(fold_aucs)), 4)
        m["fold_poisson_dev_mean"] = round(float(np.mean(fold_devs)), 5)
        m["fold_poisson_dev_sd"] = round(float(np.std(fold_devs)), 5)
        summary[mname] = m
        print(
            f"  [OOF {mname:22s}] ROC={m['roc_auc']:.4f} PR={m['pr_auc']:.4f} "
            f"PoisDev={m['poisson_dev']:.4f} NB2_LL={m['nb2_ll']:.4f} ECE={m['ece_10bin']:.5f} "
            f"PIT_KS_act={m['pit_ks_active']:.4f} Top10%={m['capture_top_10pct']:.4f}",
            flush=True,
        )
    return summary


# ---------------------------------------------------------------------------
# 2. Leave-One-Basin-Out (LOBO) Generalization
# ---------------------------------------------------------------------------


def run_leave_one_basin_out(
    df: pd.DataFrame,
    edges: tuple[np.ndarray, np.ndarray],
    target_col: str = "n_obs_dedup",
) -> dict:
    print(
        f"\n=== [LOBO] Leave-One-Basin-Out Generalization on {target_col} ===",
        flush=True,
    )
    y = df[target_col].to_numpy(dtype=np.float64)
    basins = sorted(df["basin_id"].unique())
    full_effort = EFFORT_FEATURES_FULL_2026 + EFFORT_ARCHIVAL_EXTRA
    results = {}

    for b in basins:
        te = (df["basin_id"] == b).to_numpy()
        tr, diag = buffered_training(df, te)
        diag["n_events"] = int(y[te].sum())
        if y[te].sum() < 50 or np.all(y[te] > 0):
            results[b] = {"support": diag, "excluded": "<50 events or no negatives"}
            continue
        print(
            f"  -- Holdout basin={b}: test_cells={int(te.sum()):,}, test_wrecks={int(y[te].sum()):,}",
            flush=True,
        )

        base = fit_predict_baselines(
            df, y, tr, HAZARD_FEATURES_CORE, full_effort, seed=77
        )
        lgcp_phys = ThinnedLGCP(
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=EFFORT_FEATURES_FULL_2026,
                use_spatial_field=True,
                likelihood="poisson_lgcp",
                n_steps=450,
                seed=77,
            )
        ).fit(df, y, train_mask=tr, edges=edges)
        pred_phys = lgcp_phys.predict_posterior(
            df.loc[te], n_samples=80, use_spatial_field=True
        )

        lgcp_full = ThinnedLGCP(
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=full_effort,
                use_spatial_field=True,
                likelihood="poisson_lgcp",
                n_steps=450,
                seed=78,
            )
        ).fit(df, y, train_mask=tr, edges=edges)
        pred_full = lgcp_full.predict_posterior(
            df.loc[te], n_samples=80, use_spatial_field=True
        )

        b_res = {}
        for mname in (
            "poisson_glm_naive",
            "maxent_logistic_naive",
            "xgb_poisson_naive",
            "xgb_effort_plugin",
        ):
            prob = base[mname].get("prob_presence")
            p = prob[te] if prob is not None else None
            phi = train_dispersion(y, base[mname]["pred_obs"], tr)
            b_res[mname] = evaluate_predictions(
                y[te],
                base[mname]["pred_obs"][te],
                rank_score=p,
                prob_override=p,
                phi=phi,
            )
            b_res[mname]["training_phi"] = phi
        b_res["thinned_lgcp_phys"] = evaluate_predictions(
            y[te], pred_phys["expected_obs_mean"], phi=pred_phys["phi"]
        )
        b_res["thinned_lgcp_full"] = evaluate_predictions(
            y[te], pred_full["expected_obs_mean"], phi=pred_full["phi"]
        )
        b_res["thinned_lgcp_phys"]["training_phi"] = pred_phys["phi"]
        b_res["thinned_lgcp_full"]["training_phi"] = pred_full["phi"]
        # Strip verbose calibration_bins from per-basin dict to keep JSON compact
        for k in b_res:
            b_res[k].pop("calibration_bins", None)
        results[b] = {**b_res, "support": diag}
        print(
            f"     [LOBO {b:20s}] NaiveGLM ROC={b_res['poisson_glm_naive']['roc_auc']:.4f} "
            f"| NaiveXGB ROC={b_res['xgb_poisson_naive']['roc_auc']:.4f} "
            f"| LGCP-Phys ROC={b_res['thinned_lgcp_phys']['roc_auc']:.4f} (Top10%={b_res['thinned_lgcp_phys']['capture_top_10pct']:.3f}) "
            f"| LGCP-Full ROC={b_res['thinned_lgcp_full']['roc_auc']:.4f} (Top10%={b_res['thinned_lgcp_full']['capture_top_10pct']:.3f})",
            flush=True,
        )
    return results


# ---------------------------------------------------------------------------
# Dated hindcasts


def hindcast():
    from pipeline import relief, temporal

    relief.compute()
    runs = {}
    for mode in [False, True]:
        temporal.run(mode)
        key = "holdout_relief" if mode else "holdout"
        runs[key] = json.loads((temporal.OUT / f"{key}.json").read_bytes())
    return runs


def run_sensitivity_audit(
    df: pd.DataFrame, edges: tuple[np.ndarray, np.ndarray]
) -> dict:
    print(
        "\n=== [SENSITIVITY] Identifiability Anchor, Likelihood, AIS & Dedup Audit ===",
        flush=True,
    )
    y_dedup = df["n_obs_dedup"].to_numpy(dtype=np.float64)
    y_raw = df["n_obs_raw"].to_numpy(dtype=np.float64)
    y_ukho = df["n_obs_ukho"].to_numpy(dtype=np.float64)
    full_effort = EFFORT_FEATURES_FULL_2026 + EFFORT_ARCHIVAL_EXTRA
    all_tr = np.ones(len(df), dtype=bool)

    variants = {
        "anchor_low_a0_-2.5": (
            y_dedup,
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=full_effort,
                prior_alpha0_mean=-2.5,
                n_steps=500,
                seed=502,
            ),
        ),
        "anchor_mid_a0_-1.5_base": (
            y_dedup,
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=full_effort,
                prior_alpha0_mean=-1.5,
                n_steps=500,
                seed=502,
            ),
        ),
        "anchor_high_a0_-0.5": (
            y_dedup,
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=full_effort,
                prior_alpha0_mean=-0.5,
                n_steps=500,
                seed=502,
            ),
        ),
        "poisson_strict_no_nb2": (
            y_dedup,
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=full_effort,
                likelihood="poisson_strict",
                prior_alpha0_mean=-1.5,
                n_steps=500,
                seed=502,
            ),
        ),
        "phys_effort_only": (
            y_dedup,
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=EFFORT_FEATURES_FULL_2026,
                prior_alpha0_mean=-1.5,
                n_steps=500,
                seed=502,
            ),
        ),
        "with_modern_ais_in_haz": (
            y_dedup,
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE + ["ais_log_density"],
                effort_spec=full_effort,
                prior_alpha0_mean=-1.5,
                n_steps=500,
                seed=502,
            ),
        ),
        "raw_undedup_points": (
            y_raw,
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=full_effort,
                prior_alpha0_mean=-1.5,
                n_steps=500,
                seed=502,
            ),
        ),
        "ukho_single_agency": (
            y_ukho,
            ThinnedLGCPConfig(
                hazard_cols=HAZARD_FEATURES_CORE,
                effort_spec=full_effort,
                prior_alpha0_mean=-1.5,
                n_steps=500,
                seed=502,
            ),
        ),
    }

    preds = {}
    summary = {}
    for name, (y_var, cfg) in variants.items():
        m = ThinnedLGCP(cfg).fit(df, y_var, train_mask=all_tr, edges=edges)
        p = m.predict_posterior(df, n_samples=100, use_spatial_field=True)
        preds[name] = p
        gt = p["global_true_draws"]
        gu = p["global_unfound_draws"]
        go = p["global_obs_draws"]
        ev = evaluate_predictions(y_var, p["expected_obs_mean"], phi=p["phi"])
        summary[name] = {
            "obs_total_actual": int(y_var.sum()),
            "pred_obs_mean": round(float(go.mean()), 1),
            "global_true_q05": round(float(np.percentile(gt, 5)), 0),
            "global_true_q50": round(float(np.percentile(gt, 50)), 0),
            "global_true_q95": round(float(np.percentile(gt, 95)), 0),
            "global_unfound_q05": round(float(np.percentile(gu, 5)), 0),
            "global_unfound_q50": round(float(np.percentile(gu, 50)), 0),
            "global_unfound_q95": round(float(np.percentile(gu, 95)), 0),
            "mean_p_detect_global": round(float(p["p_detect_mean"].mean()), 4),
            "mean_p_detect_occupied": round(
                float(p["p_detect_mean"][y_var > 0].mean()), 4
            ),
            "nb2_ll": ev["nb2_ll"],
            "poisson_dev": ev["poisson_dev"],
            "roc_auc": ev["roc_auc"],
            "ece_10bin": ev["ece_10bin"],
            "pit_ks_active": ev["pit_ks_active"],
            "phi": round(float(p["phi"]), 4) if np.isfinite(p["phi"]) else None,
        }

    # Rank-invariance correlation vs baseline anchor_mid_a0_-1.5_base
    ref_lam = preds["anchor_mid_a0_-1.5_base"]["lambda_true_per_1000km2_mean"]
    ref_unf = preds["anchor_mid_a0_-1.5_base"]["expected_unfound_mean"]
    for name, p in preds.items():
        summary[name]["spearman_lambda_vs_base"] = round(
            float(spearmanr(ref_lam, p["lambda_true_per_1000km2_mean"]).statistic), 4
        )
        summary[name]["spearman_unfound_vs_base"] = round(
            float(spearmanr(ref_unf, p["expected_unfound_mean"]).statistic), 4
        )
        print(
            f"  [{name:24s}] True_q50={summary[name]['global_true_q50']:9,.0f} "
            f"[{summary[name]['global_true_q05']:,.0f}, {summary[name]['global_true_q95']:,.0f}] "
            f"| p_det(occ)={summary[name]['mean_p_detect_occupied']:.3f} "
            f"| rho_lam={summary[name]['spearman_lambda_vs_base']:.4f} rho_unf={summary[name]['spearman_unfound_vs_base']:.4f}",
            flush=True,
        )
    return summary


# ---------------------------------------------------------------------------
# 5. Empirical GEBCO_2026 TID Sampling-Bias Signal Test (Week 1 Go/No-Go #3)
# ---------------------------------------------------------------------------


def run_tid_bias_signal_diagnostics(df: pd.DataFrame) -> dict:
    """Quantify observed wreck density across GEBCO_2026 TID strata & depth bands (descriptive association only)."""
    y = df["n_obs_dedup"].to_numpy(dtype=np.float64)
    area_k = df["ocean_area_km2"].to_numpy(dtype=np.float64) / 1000.0

    # Stratify by direct TID coverage fraction AND depth band (controlling for depth!)
    strata = []
    depth_bands = [
        ("0_40m", (df["depth_mean_m"] <= 40.0).to_numpy()),
        (
            "40_100m",
            ((df["depth_mean_m"] > 40.0) & (df["depth_mean_m"] <= 100.0)).to_numpy(),
        ),
        (
            "100_200m_shelf",
            ((df["depth_mean_m"] > 100.0) & (df["depth_mean_m"] <= 200.0)).to_numpy(),
        ),
        (
            "200_1000m_slope",
            ((df["depth_mean_m"] > 200.0) & (df["depth_mean_m"] <= 1000.0)).to_numpy(),
        ),
        ("gt1000m_deep", (df["depth_mean_m"] > 1000.0).to_numpy()),
    ]
    tid_bands = [
        ("indirect_lt10pct", (df["tid26_direct_frac"] < 0.10).to_numpy()),
        (
            "mixed_10_50pct",
            (
                (df["tid26_direct_frac"] >= 0.10) & (df["tid26_direct_frac"] < 0.50)
            ).to_numpy(),
        ),
        ("direct_ge50pct", (df["tid26_direct_frac"] >= 0.50).to_numpy()),
    ]
    for dname, dm in depth_bands:
        for tname, tm in tid_bands:
            m = dm & tm
            ak = float(area_k[m].sum())
            wk = float(y[m].sum())
            strata.append(
                {
                    "depth_band": dname,
                    "tid26_band": tname,
                    "n_cells": int(m.sum()),
                    "ocean_area_1000km2": round(ak, 2),
                    "n_wrecks_dedup": int(wk),
                    "density_per_1000km2": round(wk / max(ak, 1e-6), 4),
                }
            )

    # TID reclassification is not necessarily a survey or a discovery.
    y20 = df["n_obs_ukho_post2020_hist"].to_numpy(dtype=np.float64)
    new_m = (df["tid_new_direct_19_26_frac"] >= 0.10).to_numpy()
    unchanged_unmapped = (df["tid19_direct_frac"] < 0.10).to_numpy() & (
        df["tid_new_direct_19_26_frac"] < 0.05
    ).to_numpy()
    shock = {
        "increased_direct_tid_2019_2026_cells": int(new_m.sum()),
        "increased_direct_tid_post2020_wrecks": int(y20[new_m].sum()),
        "increased_direct_tid_post2020_rate_per_1000km2": round(
            float(y20[new_m].sum() / max(area_k[new_m].sum(), 1e-6)), 5
        ),
        "low_direct_tid_cells": int(unchanged_unmapped.sum()),
        "low_direct_tid_post2020_wrecks": int(y20[unchanged_unmapped].sum()),
        "low_direct_tid_post2020_rate_per_1000km2": round(
            float(
                y20[unchanged_unmapped].sum()
                / max(area_k[unchanged_unmapped].sum(), 1e-6)
            ),
            5,
        ),
    }
    return {"depth_x_tid_strata": strata, "tid_provenance_transition": shock}


def run_all_validations() -> dict:
    t0 = time.time()
    df = load_merged_r4()
    edges = build_h3_edge_index(df["h3_index"].tolist())

    results = {
        "n_cells_r4": int(len(df)),
        "total_wrecks_dedup": int(df["n_obs_dedup"].sum()),
        "total_wrecks_raw": int(df["n_obs_raw"].sum()),
        "tid_bias_diagnostics": run_tid_bias_signal_diagnostics(df),
        "spatial_block_cv": run_spatial_block_cv(df, edges, target_col="n_obs_dedup"),
        "leave_one_basin_out": run_leave_one_basin_out(
            df, edges, target_col="n_obs_dedup"
        ),
        "historical_hindcasts": hindcast(),
        "cv_protocol": {
            "minimum_training_distance_km": 100,
            "dispersion": "all count models, training fold only, NB2 MLE for fixed means. Uncalibrated Poisson also scored",
            "pr_auc": "average precision",
            "capture": "share of ranked cells",
            "target": "observed hydrographic anchor count",
            "intervals": "variational means, not realized counts",
        },
        "sensitivity_audit": run_sensitivity_audit(df, edges),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    from .integrity import fingerprint

    results["input_sha256"] = fingerprint()
    out_path = INTERIM_DIR / "validation_results.json"
    out_path.write_text(
        json.dumps(results, indent=2, allow_nan=False), encoding="utf-8"
    )
    print(
        f"\n[VALIDATION COMPLETE] Saved {out_path} in {results['elapsed_sec']}s",
        flush=True,
    )
    return results


if __name__ == "__main__":
    run_all_validations()
