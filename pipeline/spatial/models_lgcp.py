"""Thinned Log-Gaussian Cox Process (Two-Stage MAP -> SVI-LGCP) with H3 GMRF + Baselines.

Mathematical formulation:
    Y_i | lambda_true_i, p_detect_i ~ Poisson( A_i * lambda_true_i * p_detect_i )
    log lambda_true_i = beta_0 + x_haz_i^T beta + u_i
    p_detect_i        = sigmoid( alpha_0 + z_obs_i^T alpha )

Training uses Poisson likelihood. Optional NB2 dispersion is fitted on training
residuals for predictive scoring only. The prior on detection and the penalty on
correlation of the field with effort constrain a non-identifiable decomposition.
The estimated totals need not match observed totals. The variational posterior
factorizes between global coefficients and cells, with a full Cholesky factor
only for the global parameters.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

import h3
import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
import xgboost as xgb
from scipy.optimize import minimize_scalar
from scipy.special import expit, gammaln
from sklearn.linear_model import LogisticRegression, PoissonRegressor

# ---------------------------------------------------------------------------
# Feature sets (strictly separated: Hazard/Exposure vs Observation Effort)
# ---------------------------------------------------------------------------
from pipeline.spatial.context import NULLABLE, REEF_FEATURES, WIND_FEATURES

HAZARD_FEATURES_CORE = [
    *REEF_FEATURES,
    # Geomorphological grounding & navigation hazard
    "log_dist_coast",
    "strait_complexity",
    "land_frac_k1",
    "has_shoal_lt20m",
    "frac_shoal_lt20m",
    "log_shoal_relief",
    "slope_mean_deg",
    "slope_max_deg",
    "log_roughness",
    # Extreme wave & marine meteorology
    *WIND_FEATURES,
    "ww3_swh_p99",
    "ww3_swh_mean",
    "ww3_swh_gt6m_frac",
    "icoads_wspd_p83_ms",
    "icoads_slp_std_hpa",
    "icoads_cloud_octas",
    "log_cyclone_days",
    "log_hurr_days",
    # Historical maritime traffic & hub exposure (strictly pre-modern / historical gravity)
    "log_cliwoc",
    "log_icoads_sail",
    "log_icoads_steam",
    "log_icoads_ww",
    "log_icoads_postwar",
    "log_port_gravity",
]

# Bounded [0, 1] fractional/binary columns: never divide by tiny std (<0.5) so rare layers
# (ENC, LiDAR, shoals) keep interpretable unit-scale log-odds effects without 30x z-amplification.
BOUNDED_UNIT_COLS = {
    *REEF_FEATURES,
    "has_shoal_lt20m",
    "frac_shoal_lt20m",
    "strait_complexity",
    "land_frac_k1",
    "ww3_swh_gt6m_frac",
    "tid26_direct_frac",
    "era5_wind10_ge17p2_frac",
    "tid26_mbes_frac",
    "tid26_enc_frac",
    "tid26_lidar_sdb_frac",
    "tid26_shallow_direct",
    "tid26_pregen_frac",
    "tid19_direct_frac",
    "tid19_mbes_frac",
    "tid19_shallow_direct",
    "frac_depth_0_40m",
    "frac_depth_40_100m",
    "hydro_oecd_eez",
    "open_archive_core_eez",
}

# Physical observation-effort covariates with explicit physical sign:
# +1 => higher value increases detection probability p_detect
# -1 => higher value decreases detection probability p_detect
#  0 => unconstrained
EFFORT_FEATURES_FULL_2026: list[tuple[str, int]] = [
    ("tid26_direct_frac", +1),
    ("tid26_mbes_frac", +1),
    ("tid26_enc_frac", +1),
    ("tid26_lidar_sdb_frac", +1),
    ("tid26_shallow_direct", +1),
    ("tid26_pregen_frac", 0),
    ("log_dcdb_all", +1),
    ("frac_depth_0_40m", +1),
    ("frac_depth_40_100m", +1),
    ("log_depth_mean", -1),
    ("log_dist_port", -1),
]

EFFORT_ARCHIVAL_EXTRA: list[tuple[str, int]] = [
    ("hydro_oecd_eez", +1),
    ("open_archive_core_eez", +1),
    ("sovereign_income_rank", +1),
]

# Effort proxies by cutoff. Depth, geography and exposure still include modern measurements.
# 1) 2015+ holdout: ZERO GEBCO_2026_TID, ZERO GEBCO_2019_TID, ZERO post-2014 DCDB!
EFFORT_FEATURES_PRE2015_PHYS: list[tuple[str, int]] = [
    ("log_dcdb_pre2015", +1),
    ("frac_depth_0_40m", +1),
    ("frac_depth_40_100m", +1),
    ("log_depth_mean", -1),
    ("log_dist_port", -1),
]

# 2) 2020+ Seabed 2030 holdout: strictly GEBCO_2019_TID + pre-2020 DCDB (ZERO 2026 TID!)
EFFORT_FEATURES_PRE2020_PHYS: list[tuple[str, int]] = [
    ("tid19_direct_frac", +1),
    ("tid19_mbes_frac", +1),
    ("tid19_shallow_direct", +1),
    ("log_dcdb_pre2020", +1),
    ("frac_depth_0_40m", +1),
    ("frac_depth_40_100m", +1),
    ("log_depth_mean", -1),
    ("log_dist_port", -1),
]


def get_device(prefer_mps: bool = True) -> torch.device:
    if prefer_mps and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def build_h3_edge_index(h3_indices: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Build undirected H3 ring-1 adjacency list (src, dst) with src < dst for the H3 GMRF."""
    id_map = {c: i for i, c in enumerate(h3_indices)}
    src_list = []
    dst_list = []
    for i, cell in enumerate(h3_indices):
        for nb in h3.grid_disk(cell, 1):
            j = id_map.get(nb)
            if j is not None and j > i:
                src_list.append(i)
                dst_list.append(j)
    return np.asarray(src_list, dtype=np.int64), np.asarray(dst_list, dtype=np.int64)


class Standardizer:
    """Fit standardization strictly on training rows; preserve natural scale for bounded [0,1] cols."""

    def __init__(self, cols: list[str]):
        self.cols = list(cols)
        self.mean_: np.ndarray | None = None
        self.std_: np.ndarray | None = None

    def fit(self, df: pd.DataFrame, mask: np.ndarray | None = None) -> "Standardizer":
        sub = df.loc[mask, self.cols] if mask is not None else df[self.cols]
        arr = sub.to_numpy(dtype=np.float64)
        mean = np.zeros(len(self.cols))
        std = np.ones(len(self.cols))
        for j, c in enumerate(self.cols):
            v = arr[:, j]
            if c in NULLABLE:
                v = v[~np.isnan(v)]
            if not len(v) or not np.isfinite(v).all():
                raise ValueError(f"Invalid training support for {c}")
            mean[j], std[j] = v.mean(), v.std()
            if c in BOUNDED_UNIT_COLS:
                # Keep [0, 1] fractions/indicators centered near 0 with scale >= 0.5 (no 30x explosion!)
                std[j] = max(std[j], 0.5)
            elif std[j] < 1e-6:
                std[j] = 1.0
        self.mean_ = mean
        self.std_ = std
        return self

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        arr = df[self.cols].to_numpy(dtype=np.float64)
        z = (arr - self.mean_) / self.std_
        for j, c in enumerate(self.cols):
            if c in NULLABLE:
                if "aca_in_mapped_region" not in self.cols:
                    raise ValueError("Missing reef availability term")
                measured = df.aca_in_mapped_region.to_numpy(dtype=bool)
                if not np.array_equal(measured, ~np.isnan(arr[:, j])):
                    raise ValueError("Covariate coverage mismatch")
                # Off domain, only the coverage indicator applies. No fake measurement.
                z[~measured, j] = 0
        if not np.isfinite(z).all():
            raise ValueError("Non-finite feature")
        return np.clip(z, -6.0, 6.0).astype(np.float32)


def _signed_transform(raw: torch.Tensor, signs: torch.Tensor) -> torch.Tensor:
    """Apply physical sign constraints: +1 -> softplus, -1 -> -softplus, 0 -> identity."""
    pos = F.softplus(raw)
    return torch.where(signs > 0, pos, torch.where(signs < 0, -pos, raw))


def _fit_nb2_phi_1d(y: np.ndarray, mu: np.ndarray) -> float:
    """Estimate calibrated NB2 predictive dispersion phi via exact 1D MLE holding mu fixed."""
    y_f = np.asarray(y, dtype=np.float64)
    mu_c = np.clip(np.asarray(mu, dtype=np.float64), 1e-9, 1e7)
    lg_y1 = gammaln(y_f + 1.0)

    def neg_ll(log_phi: float) -> float:
        phi = math.exp(log_phi)
        ll = (
            gammaln(y_f + phi)
            - gammaln(phi)
            - lg_y1
            + phi * (log_phi - np.log(phi + mu_c))
            + y_f * (np.log(mu_c) - np.log(phi + mu_c))
        )
        return -float(np.mean(ll))

    res = minimize_scalar(neg_ll, bounds=(-3.0, 6.0), method="bounded")
    return float(math.exp(res.x))


@dataclass
class ThinnedLGCPConfig:
    hazard_cols: list[str] = field(default_factory=lambda: list(HAZARD_FEATURES_CORE))
    effort_spec: list[tuple[str, int]] = field(
        default_factory=lambda: list(EFFORT_FEATURES_FULL_2026)
    )
    use_spatial_field: bool = True
    likelihood: str = "poisson_lgcp"  # "poisson_lgcp" (Poisson LGCP + calibrated NB2 predictive phi) or "poisson_strict"
    prior_beta_sd: float = 1.0
    prior_alpha_sd: float = 1.2
    prior_alpha0_mean: float = (
        -1.5
    )  # Weakly informative anchor: baseline global ocean detection at mean effort ~0.18
    prior_alpha0_sd: float = 1.2
    gmrf_tau: float = 4.0  # Spatial smoothness precision on H3 graph Laplacian (prevents single-cell overfitting)
    gmrf_kappa2: float = 0.12  # Marginal ridge precision -> correlation range ~3-4 H3 rings (~100-180 km)
    ortho_weight: float = (
        150.0  # Restricted Spatial Regression penalty keeping u orthogonal to Z_obs
    )
    n_steps: int = 550  # Split automatically: 60% deterministic MAP -> 40% SVI posterior covariance
    lr: float = 0.03
    mc_samples_train: int = 4
    mc_samples_predict: int = 200
    seed: int = 42
    prefer_mps: bool = True


class ThinnedLGCP:
    """Two-Stage MAP -> Variational Thinned LGCP with H3 GMRF & full-Cholesky parameter posterior."""

    def __init__(self, cfg: ThinnedLGCPConfig):
        self.cfg = cfg
        self.haz_scaler = Standardizer(cfg.hazard_cols)
        self.eff_cols = [c for c, _ in cfg.effort_spec]
        self.eff_signs = np.array([s for _, s in cfg.effort_spec], dtype=np.float32)
        self.eff_scaler = Standardizer(self.eff_cols)

        self.theta_mean_: np.ndarray | None = None
        self.theta_chol_: np.ndarray | None = None
        self.u_mean_: np.ndarray | None = None
        self.u_sd_: np.ndarray | None = None
        self.phi_: float = float("inf")
        self.history_: list[dict[str, float]] = []
        self.h3_index_to_pos_: dict[str, int] = {}

    def _unpack_theta(self, theta: torch.Tensor, signs_t: torch.Tensor):
        px = len(self.cfg.hazard_cols)
        pz = len(self.eff_cols)
        beta0 = theta[..., 0]
        beta = theta[..., 1 : 1 + px]
        alpha0 = theta[..., 1 + px]
        raw_alpha = theta[..., 2 + px : 2 + px + pz]
        alpha = _signed_transform(raw_alpha, signs_t)
        return beta0, beta, alpha0, alpha, raw_alpha

    def fit(
        self,
        df: pd.DataFrame,
        y: np.ndarray,
        train_mask: np.ndarray | None = None,
        edges: tuple[np.ndarray, np.ndarray] | None = None,
    ) -> "ThinnedLGCP":
        t0 = time.time()
        torch.manual_seed(self.cfg.seed)
        np.random.seed(self.cfg.seed)
        device = get_device(self.cfg.prefer_mps)

        N = len(df)
        if train_mask is None:
            train_mask = np.ones(N, dtype=bool)
        train_mask = np.asarray(train_mask, dtype=bool)
        self.h3_index_to_pos_ = {c: i for i, c in enumerate(df["h3_index"].tolist())}

        # Fit scalers strictly on training rows
        self.haz_scaler.fit(df, mask=train_mask)
        self.eff_scaler.fit(df, mask=train_mask)

        X_np = self.haz_scaler.transform(df)
        Z_np = self.eff_scaler.transform(df)
        area_k = np.maximum(
            df["ocean_area_km2"].to_numpy(dtype=np.float32) / 1000.0, 1e-4
        )
        log_area_np = np.log(area_k).astype(np.float32)
        y_np = np.asarray(y, dtype=np.float32)

        px = X_np.shape[1]
        pz = Z_np.shape[1]
        d_theta = 1 + px + 1 + pz

        X_t = torch.tensor(X_np, dtype=torch.float32, device=device)
        Z_t = torch.tensor(Z_np, dtype=torch.float32, device=device)
        log_area_t = torch.tensor(log_area_np, dtype=torch.float32, device=device)
        y_t = torch.tensor(y_np, dtype=torch.float32, device=device)
        tr_idx = torch.tensor(
            np.nonzero(train_mask)[0], dtype=torch.long, device=device
        )
        signs_t = torch.tensor(self.eff_signs, dtype=torch.float32, device=device)

        # Orthonormal basis of [1, Z_obs] on training subset for Restricted Spatial Regression orthogonality
        Z_aug = np.column_stack(
            [
                np.ones(int(train_mask.sum()), dtype=np.float64),
                Z_np[train_mask].astype(np.float64),
            ]
        )
        Q_z, _ = np.linalg.qr(Z_aug)
        Q_z_t = torch.tensor(Q_z.astype(np.float32), dtype=torch.float32, device=device)

        if self.cfg.use_spatial_field:
            if edges is None:
                edges = build_h3_edge_index(df["h3_index"].tolist())
            edge_src = torch.tensor(edges[0], dtype=torch.long, device=device)
            edge_dst = torch.tensor(edges[1], dtype=torch.long, device=device)
        else:
            edge_src = edge_dst = None

        emp_rate = float(
            np.sum(y_np[train_mask]) / max(np.sum(area_k[train_mask]), 1.0)
        )
        init_beta0 = math.log(max(emp_rate / 0.20, 1e-4))

        theta_mu = torch.zeros(d_theta, dtype=torch.float32, device=device)
        theta_mu[0] = init_beta0
        theta_mu[1 + px] = self.cfg.prior_alpha0_mean
        theta_mu[2 + px :] = torch.where(
            signs_t != 0,
            torch.full((pz,), -1.2, device=device),
            torch.zeros(pz, device=device),
        )
        theta_mu = torch.nn.Parameter(theta_mu)

        # Prior mean and variance vectors for theta
        prior_mean = torch.zeros(d_theta, dtype=torch.float32, device=device)
        prior_mean[0] = init_beta0
        prior_mean[1 + px] = self.cfg.prior_alpha0_mean
        prior_sd = torch.full(
            (d_theta,), self.cfg.prior_beta_sd, dtype=torch.float32, device=device
        )
        prior_sd[0] = 3.0
        prior_sd[1 + px] = self.cfg.prior_alpha0_sd
        prior_sd[2 + px :] = self.cfg.prior_alpha_sd
        prior_var = prior_sd**2

        if self.cfg.use_spatial_field:
            u_mu = torch.nn.Parameter(
                torch.zeros(N, dtype=torch.float32, device=device)
            )
        else:
            u_mu = None

        y_tr = y_t[tr_idx]
        X_tr = X_t[tr_idx]
        Z_tr = Z_t[tr_idx]
        log_area_tr = log_area_t[tr_idx]
        n_tr = float(len(tr_idx))
        lgamma_y1 = torch.lgamma(y_tr + 1.0)

        # ---- STAGE 1: Deterministic Penalized Poisson-LGCP MAP (penalized fit) ----
        map_steps = max(120, int(0.60 * self.cfg.n_steps))
        map_params = [theta_mu] + ([u_mu] if self.cfg.use_spatial_field else [])
        opt_map = torch.optim.Adam(map_params, lr=self.cfg.lr)
        sched_map = torch.optim.lr_scheduler.CosineAnnealingLR(
            opt_map, T_max=map_steps, eta_min=self.cfg.lr * 0.05
        )

        self.history_ = []
        for step in range(1, map_steps + 1):
            opt_map.zero_grad()
            beta0, beta, alpha0, alpha, _ = self._unpack_theta(theta_mu, signs_t)
            eta_haz = beta0 + torch.matmul(X_tr, beta)
            if self.cfg.use_spatial_field:
                eta_haz = eta_haz + u_mu[tr_idx]
            eta_det = torch.clamp(alpha0 + torch.matmul(Z_tr, alpha), -10.0, 10.0)
            log_p_det = F.logsigmoid(eta_det)
            log_mu = torch.clamp(log_area_tr + eta_haz + log_p_det, -16.0, 9.5)
            mu = torch.exp(log_mu)

            ll = torch.sum(y_tr * log_mu - mu - lgamma_y1)
            pen_theta = 0.5 * torch.sum(((theta_mu - prior_mean) ** 2) / prior_var)
            if self.cfg.use_spatial_field:
                diff_mu = u_mu[edge_src] - u_mu[edge_dst]
                pen_u = (
                    0.5
                    * self.cfg.gmrf_tau
                    * (
                        torch.sum(diff_mu * diff_mu)
                        + self.cfg.gmrf_kappa2 * torch.sum(u_mu * u_mu)
                    )
                )
                proj = torch.matmul(Q_z_t.t(), u_mu[tr_idx])
                ortho_pen = self.cfg.ortho_weight * torch.sum(proj * proj)
            else:
                pen_u = torch.tensor(0.0, device=device)
                ortho_pen = torch.tensor(0.0, device=device)

            loss = (-ll + pen_theta + pen_u + ortho_pen) / n_tr
            loss.backward()
            torch.nn.utils.clip_grad_norm_(map_params, max_norm=5.0)
            opt_map.step()
            sched_map.step()

            if step == 1 or step % 100 == 0 or step == map_steps:
                self.history_.append(
                    {
                        "stage": "map",
                        "step": step,
                        "loss_per_cell": float(loss.detach().cpu().item()),
                        "ll_per_cell": float((ll / n_tr).detach().cpu().item()),
                        "pred_sum": float(mu.sum().detach().cpu().item()),
                    }
                )

        # ---- STAGE 2: SVI Posterior Uncertainty Quantification around MAP ----
        # Initialize Cholesky q(theta) and per-cell q(u_i) tightly around MAP, then optimize a stochastic bound.
        # Note: exact Poisson ELBO expectation E_q[exp(log_mu)] = exp(mu_log_mu + 0.5 * var_u) is
        # computed analytically for u_i (ZERO Monte Carlo variance on the 213k-dim spatial field!!),
        # and via mc_samples_train draws only for the low-dim global parameter vector theta!
        svi_steps = max(80, self.cfg.n_steps - map_steps)
        tril_mask = torch.tril(
            torch.ones(d_theta, d_theta, dtype=torch.float32, device=device),
            diagonal=-1,
        )
        theta_L_raw = torch.nn.Parameter(
            torch.diag(torch.full((d_theta,), -3.0, dtype=torch.float32, device=device))
        )

        # Prior conditional sd of GMRF node i: ~ 1 / sqrt(tau * (6 + kappa2))
        init_u_sd = 1.0 / math.sqrt(self.cfg.gmrf_tau * (6.0 + self.cfg.gmrf_kappa2))
        init_u_raw = math.log(max(math.exp(init_u_sd) - 1.0, 1e-4))

        if self.cfg.use_spatial_field:
            u_log_sd = torch.nn.Parameter(
                torch.full((N,), init_u_raw, dtype=torch.float32, device=device)
            )
            svi_params = [
                {"params": [theta_mu, u_mu], "lr": self.cfg.lr * 0.15},
                {"params": [theta_L_raw, u_log_sd], "lr": self.cfg.lr * 0.8},
            ]
        else:
            u_log_sd = None
            svi_params = [
                {"params": [theta_mu], "lr": self.cfg.lr * 0.15},
                {"params": [theta_L_raw], "lr": self.cfg.lr * 0.8},
            ]

        opt_svi = torch.optim.Adam(svi_params)
        sched_svi = torch.optim.lr_scheduler.CosineAnnealingLR(
            opt_svi, T_max=svi_steps, eta_min=self.cfg.lr * 0.02
        )

        self.svi_trace_ = []
        for step in range(1, svi_steps + 1):
            opt_svi.zero_grad()

            diag_L = torch.clamp(
                F.softplus(torch.diagonal(theta_L_raw)) + 1e-4, max=0.6
            )
            L = torch.clamp(theta_L_raw * tril_mask, -0.5, 0.5) + torch.diag(diag_L)

            cov_diag = torch.sum(L * L, dim=1)
            kl_theta = 0.5 * torch.sum(
                (cov_diag + (theta_mu - prior_mean) ** 2) / prior_var
                - 1.0
                + torch.log(prior_var)
                - 2.0 * torch.log(diag_L)
            )

            if self.cfg.use_spatial_field:
                u_sd = torch.clamp(F.softplus(u_log_sd) + 1e-3, max=1.0)
                u_var_tr = u_sd[tr_idx] ** 2
                diff_mu = u_mu[edge_src] - u_mu[edge_dst]
                quad_edges = torch.sum(
                    diff_mu * diff_mu + u_sd[edge_src] ** 2 + u_sd[edge_dst] ** 2
                )
                quad_diag = torch.sum(u_mu * u_mu + u_sd * u_sd)
                kl_u = 0.5 * self.cfg.gmrf_tau * (
                    quad_edges + self.cfg.gmrf_kappa2 * quad_diag
                ) - torch.sum(torch.log(u_sd))
                proj = torch.matmul(Q_z_t.t(), u_mu[tr_idx])
                ortho_pen = self.cfg.ortho_weight * torch.sum(proj * proj)
            else:
                u_var_tr = torch.zeros(len(tr_idx), dtype=torch.float32, device=device)
                kl_u = torch.tensor(0.0, device=device)
                ortho_pen = torch.tensor(0.0, device=device)

            # Analytical Rao-Blackwellized expectation over u_i:
            # E_{q(u)}[ y*(eta + u) - exp(eta + u) ] = y*(eta + u_mu) - exp(eta + u_mu + 0.5 * u_sd^2)
            # Zero Monte Carlo noise over the 213k-dim spatial field!
            ll_accum = torch.tensor(0.0, device=device)
            for _ in range(self.cfg.mc_samples_train):
                th = theta_mu + torch.matmul(L, torch.randn(d_theta, device=device))
                beta0, beta, alpha0, alpha, _ = self._unpack_theta(th, signs_t)
                eta_haz = beta0 + torch.matmul(X_tr, beta)
                if self.cfg.use_spatial_field:
                    eta_haz = eta_haz + u_mu[tr_idx]
                eta_det = torch.clamp(alpha0 + torch.matmul(Z_tr, alpha), -10.0, 10.0)
                log_p_det = F.logsigmoid(eta_det)
                log_mu_lin = torch.clamp(log_area_tr + eta_haz + log_p_det, -16.0, 9.5)
                expected_mu = torch.exp(
                    torch.clamp(log_mu_lin + 0.5 * u_var_tr, -16.0, 10.0)
                )
                ll = torch.sum(y_tr * log_mu_lin - expected_mu - lgamma_y1)
                ll_accum = ll_accum + ll

            exp_ll = ll_accum / float(self.cfg.mc_samples_train)
            neg_elbo = (-exp_ll + kl_theta + kl_u + ortho_pen) / n_tr
            neg_elbo.backward()
            torch.nn.utils.clip_grad_norm_(
                [theta_mu, theta_L_raw]
                + ([u_mu, u_log_sd] if self.cfg.use_spatial_field else []),
                max_norm=5.0,
            )
            opt_svi.step()
            sched_svi.step()

            if step % 5 == 0 or step == svi_steps:
                self.svi_trace_.append(float(neg_elbo.detach().cpu().item()))
            if step == svi_steps:
                self.history_.append(
                    {
                        "stage": "svi",
                        "step": map_steps + step,
                        "neg_elbo_per_cell": float(neg_elbo.detach().cpu().item()),
                        "ll_per_cell": float((exp_ll / n_tr).detach().cpu().item()),
                        "kl_theta": float(kl_theta.detach().cpu().item()),
                    }
                )

        # Store final CPU NumPy variational parameters
        with torch.no_grad():
            diag_L = torch.clamp(
                F.softplus(torch.diagonal(theta_L_raw)) + 1e-4, max=0.6
            )
            L_final = (
                (torch.clamp(theta_L_raw * tril_mask, -0.5, 0.5) + torch.diag(diag_L))
                .detach()
                .cpu()
                .numpy()
                .astype(np.float64)
            )
            self.theta_mean_ = theta_mu.detach().cpu().numpy().astype(np.float64)
            self.theta_chol_ = L_final
            if self.cfg.use_spatial_field:
                self.u_mean_ = u_mu.detach().cpu().numpy().astype(np.float64)
                self.u_sd_ = (
                    torch.clamp(F.softplus(u_log_sd) + 1e-3, max=1.0)
                    .detach()
                    .cpu()
                    .numpy()
                    .astype(np.float64)
                )
            else:
                self.u_mean_ = np.zeros(N, dtype=np.float64)
                self.u_sd_ = np.zeros(N, dtype=np.float64)

        # ---- STAGE 3: Estimate calibrated NB2 predictive dispersion phi on training predictions ----
        if self.cfg.likelihood == "poisson_strict":
            self.phi_ = float("inf")
        else:
            tr_pred = self.predict_posterior(
                df.loc[train_mask],
                n_samples=40,
                use_spatial_field=self.cfg.use_spatial_field,
                seed_offset=7,
            )
            self.phi_ = _fit_nb2_phi_1d(y_np[train_mask], tr_pred["expected_obs_mean"])

        print(
            f"[LGCP fit] N={N:,} (train={int(train_mask.sum()):,}), u={self.cfg.use_spatial_field}, "
            f"lik={self.cfg.likelihood}, device={device}, elapsed={time.time() - t0:.1f}s, "
            f"ll/cell={self.history_[-1]['ll_per_cell']:.4f}, pred_sum_map={self.history_[-2]['pred_sum']:.0f}/{y_np[train_mask].sum():.0f}, "
            f"phi={self.phi_:.3f}",
            flush=True,
        )
        return self

    def get_parameter_summary(self) -> pd.DataFrame:
        rng = np.random.default_rng(self.cfg.seed + 999)
        S = 2000
        draws = (
            self.theta_mean_[None, :]
            + rng.standard_normal((S, len(self.theta_mean_))) @ self.theta_chol_.T
        )

        px = len(self.cfg.hazard_cols)
        rows = []
        b0 = draws[:, 0]
        rows.append(
            (
                "hazard",
                "intercept_beta0",
                0,
                b0.mean(),
                b0.std(),
                np.percentile(b0, 5),
                np.percentile(b0, 95),
            )
        )
        for j, col in enumerate(self.cfg.hazard_cols):
            v = draws[:, 1 + j]
            rows.append(
                (
                    "hazard",
                    col,
                    0,
                    v.mean(),
                    v.std(),
                    np.percentile(v, 5),
                    np.percentile(v, 95),
                )
            )
        a0 = draws[:, 1 + px]
        rows.append(
            (
                "effort",
                "intercept_alpha0",
                0,
                a0.mean(),
                a0.std(),
                np.percentile(a0, 5),
                np.percentile(a0, 95),
            )
        )
        for j, (col, sgn) in enumerate(self.cfg.effort_spec):
            raw = draws[:, 2 + px + j]
            sp = np.log1p(np.exp(np.clip(raw, -30, 30)))
            v = sp if sgn > 0 else (-sp if sgn < 0 else raw)
            rows.append(
                (
                    "effort",
                    col,
                    sgn,
                    v.mean(),
                    v.std(),
                    np.percentile(v, 5),
                    np.percentile(v, 95),
                )
            )

        return pd.DataFrame(
            rows,
            columns=[
                "component",
                "feature",
                "sign_constraint",
                "mean",
                "sd",
                "q05",
                "q95",
            ],
        )

    def predict_posterior(
        self,
        df: pd.DataFrame,
        n_samples: int | None = None,
        use_spatial_field: bool = True,
        return_draws: bool = False,
        seed_offset: int = 123,
    ) -> dict[str, Any]:
        S = n_samples or self.cfg.mc_samples_predict
        rng = np.random.default_rng(self.cfg.seed + seed_offset)

        X = self.haz_scaler.transform(df).astype(np.float64)
        Z = self.eff_scaler.transform(df).astype(np.float64)
        area_k = np.maximum(
            df["ocean_area_km2"].to_numpy(dtype=np.float64) / 1000.0, 1e-4
        )
        N = len(df)
        px = len(self.cfg.hazard_cols)
        pz = len(self.eff_cols)

        field_index = np.arange(N)
        u_m = np.zeros(N, dtype=np.float64)
        u_s = np.zeros(N, dtype=np.float64)
        if (
            use_spatial_field
            and self.cfg.use_spatial_field
            and self.u_mean_ is not None
        ):
            parent_ids = []
            for i, cell in enumerate(df["h3_index"].tolist()):
                pos = self.h3_index_to_pos_.get(cell)
                if pos is None and h3.get_resolution(cell) > 4:
                    pos = self.h3_index_to_pos_.get(h3.cell_to_parent(cell, 4))
                if pos is None:
                    raise ValueError("Missing spatial parent")
                parent_ids.append(pos)
                if pos is not None:
                    u_m[i] = self.u_mean_[pos]
                    u_s[i] = self.u_sd_[pos]

            _, field_index = np.unique(parent_ids, return_inverse=True)
        n_fields = int(field_index.max()) + 1
        th_draws = (
            self.theta_mean_[None, :]
            + rng.standard_normal((S, len(self.theta_mean_))) @ self.theta_chol_.T
        )

        lt_all = np.empty((S, N), dtype=np.float32)
        lt_cov_all = np.empty((S, N), dtype=np.float32)
        pd_all = np.empty((S, N), dtype=np.float32)
        ob_all = np.empty((S, N), dtype=np.float32)
        uf_all = np.empty((S, N), dtype=np.float32)

        for s in range(S):
            th = th_draws[s]
            b0 = th[0]
            b = th[1 : 1 + px]
            a0 = th[1 + px]
            raw_a = th[2 + px : 2 + px + pz]
            sp = np.log1p(np.exp(np.clip(raw_a, -30, 30)))
            a = np.where(
                self.eff_signs > 0, sp, np.where(self.eff_signs < 0, -sp, raw_a)
            )

            eta_cov = b0 + X @ b
            u_draw = (
                u_m + u_s * rng.standard_normal(n_fields)[field_index]
                if (use_spatial_field and self.cfg.use_spatial_field)
                else 0.0
            )
            log_lam_cov = np.clip(eta_cov, -16.0, 9.5)
            log_lam = np.clip(eta_cov + u_draw, -16.0, 9.5)
            p_det = expit(np.clip(a0 + Z @ a, -10.0, 10.0))

            exp_true = area_k * np.exp(log_lam)
            exp_obs = exp_true * p_det
            exp_unf = exp_true * (1.0 - p_det)

            lt_all[s] = exp_true.astype(np.float32)
            lt_cov_all[s] = (area_k * np.exp(log_lam_cov)).astype(np.float32)
            pd_all[s] = p_det.astype(np.float32)
            ob_all[s] = exp_obs.astype(np.float32)
            uf_all[s] = exp_unf.astype(np.float32)

        res: dict[str, Any] = {
            "expected_true_mean": lt_all.mean(axis=0),
            "expected_true_sd": lt_all.std(axis=0),
            "expected_true_q05": np.percentile(lt_all, 5, axis=0).astype(np.float32),
            "expected_true_q50": np.percentile(lt_all, 50, axis=0).astype(np.float32),
            "expected_true_q95": np.percentile(lt_all, 95, axis=0).astype(np.float32),
            "expected_true_cov_mean": lt_cov_all.mean(axis=0),
            "lambda_true_per_1000km2_mean": (lt_all.mean(axis=0) / area_k).astype(
                np.float32
            ),
            "lambda_true_per_1000km2_q05": (
                np.percentile(lt_all, 5, axis=0) / area_k
            ).astype(np.float32),
            "lambda_true_per_1000km2_q95": (
                np.percentile(lt_all, 95, axis=0) / area_k
            ).astype(np.float32),
            "p_detect_mean": pd_all.mean(axis=0),
            "p_detect_sd": pd_all.std(axis=0),
            "p_detect_q05": np.percentile(pd_all, 5, axis=0).astype(np.float32),
            "p_detect_q95": np.percentile(pd_all, 95, axis=0).astype(np.float32),
            "expected_obs_mean": ob_all.mean(axis=0),
            "expected_obs_sd": ob_all.std(axis=0),
            "expected_unfound_mean": uf_all.mean(axis=0),
            "expected_unfound_sd": uf_all.std(axis=0),
            "expected_unfound_q05": np.percentile(uf_all, 5, axis=0).astype(np.float32),
            "expected_unfound_q50": np.percentile(uf_all, 50, axis=0).astype(
                np.float32
            ),
            "expected_unfound_q95": np.percentile(uf_all, 95, axis=0).astype(
                np.float32
            ),
            "u_spatial_mean": u_m.astype(np.float32),
            "u_spatial_sd": u_s.astype(np.float32),
            "phi": float(self.phi_),
            "global_true_draws": lt_all.sum(axis=1, dtype=np.float64),
            "global_obs_draws": ob_all.sum(axis=1, dtype=np.float64),
            "global_unfound_draws": uf_all.sum(axis=1, dtype=np.float64),
        }
        if return_draws:
            res["expected_true_draws"] = lt_all
            res["expected_obs_draws"] = ob_all
            res["expected_unfound_draws"] = uf_all
            res["p_detect_draws"] = pd_all
        return res


# ---------------------------------------------------------------------------
# Fair Baseline Models (identical train/test feature discipline)
# ---------------------------------------------------------------------------


def fit_predict_baselines(
    df: pd.DataFrame,
    y: np.ndarray,
    train_mask: np.ndarray,
    hazard_cols: list[str],
    effort_spec: list[tuple[str, int]],
    seed: int = 42,
    *,
    state: dict | None = None,
) -> dict[str, dict[str, np.ndarray]]:
    """Train and predict all fair baselines on df[train_mask], returning dict of predictions for all rows."""
    area_k = np.maximum(df["ocean_area_km2"].to_numpy(dtype=np.float64) / 1000.0, 1e-4)
    y_f = np.asarray(y, dtype=np.float64)
    tr = np.asarray(train_mask, dtype=bool)
    out: dict[str, dict[str, np.ndarray]] = {}

    # 0. Homogeneous Null (Area-Proportional Poisson)
    null_rate = float(y_f[tr].sum() / max(area_k[tr].sum(), 1.0))
    mu_null = np.maximum(area_k * null_rate, 1e-9)
    out["null_homogeneous"] = {"pred_obs": mu_null, "pred_true_score": mu_null}

    # Standardize hazard and effort strictly on training set
    sc_haz = Standardizer(hazard_cols).fit(df, mask=tr)
    X_haz = sc_haz.transform(df).astype(np.float64)

    eff_cols = [c for c, _ in effort_spec]
    sc_eff = Standardizer(eff_cols).fit(df, mask=tr)
    X_eff = sc_eff.transform(df).astype(np.float64)

    # 1. Naive Uncorrected Poisson GLM (MaxEnt-equivalent IPP on hazard covariates only)
    rate_tr = y_f[tr] / area_k[tr]
    p_glm = PoissonRegressor(alpha=1e-2, max_iter=500)
    p_glm.fit(X_haz[tr], rate_tr, sample_weight=area_k[tr])
    mu_pglm = np.maximum(p_glm.predict(X_haz) * area_k, 1e-9)
    out["poisson_glm_naive"] = {"pred_obs": mu_pglm, "pred_true_score": mu_pglm}

    # 2. MaxEnt-Style Presence/Background Logistic Regression (Conolly & Robertson 2025 analog)
    y_bin_tr = (y_f[tr] > 0).astype(np.int32)
    lr_clf = LogisticRegression(C=1.0, max_iter=500)
    lr_clf.fit(X_haz[tr], y_bin_tr)
    prob_lr = np.clip(lr_clf.predict_proba(X_haz)[:, 1], 1e-6, 1.0 - 1e-6)
    raw_lam = -np.log(1.0 - prob_lr)
    scale_lr = float(y_f[tr].sum() / max(raw_lam[tr].sum(), 1e-9))
    out["maxent_logistic_naive"] = {
        "pred_obs": raw_lam * scale_lr,
        "pred_true_score": raw_lam * scale_lr,
        "prob_presence": prob_lr,
    }

    # 3. Naive Uncorrected XGBoost Poisson (hazard covariates only, area offset via base_margin)
    dtrain_haz = xgb.DMatrix(X_haz[tr], label=y_f[tr], base_margin=np.log(area_k[tr]))
    dall_haz = xgb.DMatrix(X_haz, base_margin=np.log(area_k))
    xgb_params = {
        "objective": "count:poisson",
        "max_depth": 5,
        "eta": 0.05,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "min_child_weight": 5.0,
        "reg_lambda": 5.0,
        "seed": seed,
        "tree_method": "hist",
        "nthread": 4,
    }
    bst_haz = xgb.train(xgb_params, dtrain_haz, num_boost_round=250, verbose_eval=False)
    mu_xgb_naive = np.maximum(bst_haz.predict(dall_haz), 1e-9)
    out["xgb_poisson_naive"] = {
        "pred_obs": mu_xgb_naive,
        "pred_true_score": mu_xgb_naive,
    }

    # 4. Effort-Included XGBoost with Max-Effort Plug-in
    X_both = np.hstack([X_haz, X_eff])
    dtrain_both = xgb.DMatrix(X_both[tr], label=y_f[tr], base_margin=np.log(area_k[tr]))
    dall_both = xgb.DMatrix(X_both, base_margin=np.log(area_k))
    bst_both = xgb.train(
        xgb_params, dtrain_both, num_boost_round=250, verbose_eval=False
    )
    mu_xgb_obs = np.maximum(bst_both.predict(dall_both), 1e-9)

    X_eff_max = np.empty_like(X_eff)
    for j, (_, sgn) in enumerate(effort_spec):
        q = 95.0 if sgn >= 0 else 5.0
        X_eff_max[:, j] = np.percentile(X_eff[tr, j], q)
    dall_cf = xgb.DMatrix(np.hstack([X_haz, X_eff_max]), base_margin=np.log(area_k))
    mu_xgb_cf = np.maximum(bst_both.predict(dall_cf), 1e-9)
    out["xgb_effort_plugin"] = {"pred_obs": mu_xgb_obs, "pred_true_score": mu_xgb_cf}

    if state is not None:
        state.update(
            seed=seed,
            hazard=sc_haz,
            effort=sc_eff,
            null_rate=null_rate,
            glm=p_glm,
            logistic=lr_clf,
            logistic_scale=scale_lr,
            naive=bst_haz,
            both=bst_both,
        )
    return out
