"""Train final multi-resolution & multi-era Thinned LGCP models and export frontend-ready artifacts.

Exports strictly to data/processed/ocean/:
- ocean_h3_r4_lgcp.parquet          (primary global ocean layer, ~205k H3 res-4 cells, ~26 km edge)
- ocean_h3_r3_lgcp.parquet          (exact MC-coherent rollup, ~29k H3 res-3 cells, ~69 km edge)
- ocean_h3_r2_lgcp.parquet          (exact MC-coherent rollup, ~4.2k H3 res-2 cells, ~182 km edge)
- ocean_h3_r5_coastal_lgcp.parquet  (coastal/shelf zoom, H3 res-5, ~9.9 km edge, parent-coherent)
- ocean_era_models_h3_r4.parquet    (era-stratified lambda_true(s, e): pre-1914, 1914-1945, 1946+)
- lgcp_coefficients.parquet / .json (posterior mean, SD, 90% CI for all beta & alpha terms)
- ocean_basin_summary.json          (macro ocean basin summary with 90% posterior CIs)
- ocean_top_blind_spots.json        (top macro H3 res-3 & res-4 historical blind-spot hexagons)
- validation_summary.json           (copied/distilled CV, LOBO, prospective & calibration metrics)
- MANIFEST.json                     (complete SHA-256 hashes, licenses, schemas, release controls)
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import h3
import numpy as np
import pandas as pd

from pipeline.spatial import context
from pipeline.spatial.config import (
    H3_COASTAL_RES,
    H3_PRIMARY_RES,
    INTERIM_DIR,
    PROCESSED_DIR,
    RAW_DIR,
    SOURCES,
    wave2_disk_usage_gib,
)
from pipeline.spatial.models_lgcp import (
    EFFORT_ARCHIVAL_EXTRA,
    EFFORT_FEATURES_FULL_2026,
    HAZARD_FEATURES_CORE,
    ThinnedLGCP,
    ThinnedLGCPConfig,
    build_h3_edge_index,
)
from pipeline.spatial.state import checkpoint
from pipeline.spatial.validate_spatial import load_merged_r4


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def assign_blind_spot_tier(
    unfound_q05: np.ndarray, p_det: np.ndarray, exp_true: np.ndarray
) -> np.ndarray:
    """Classify macro cells into interpretable blind-spot tiers for map visualization."""
    q95_u = (
        float(np.percentile(unfound_q05[unfound_q05 > 0], 95))
        if (unfound_q05 > 0).any()
        else 1.0
    )
    q80_u = (
        float(np.percentile(unfound_q05[unfound_q05 > 0], 80))
        if (unfound_q05 > 0).any()
        else 0.5
    )
    q50_u = (
        float(np.percentile(unfound_q05[unfound_q05 > 0], 50))
        if (unfound_q05 > 0).any()
        else 0.1
    )

    tiers = np.full(len(unfound_q05), "low_hazard", dtype=object)
    tiers[exp_true >= q50_u] = "moderate"
    tiers[(exp_true >= q50_u) & (p_det >= 0.45)] = "well_surveyed"
    tiers[(unfound_q05 >= q80_u) & (p_det < 0.45)] = "high_blind_spot"
    tiers[(unfound_q05 >= q95_u) & (p_det < 0.35)] = "critical_blind_spot"
    return tiers


def rollup_coherent_h3(
    df_r4: pd.DataFrame,
    true_draws: np.ndarray,
    obs_draws: np.ndarray,
    unf_draws: np.ndarray,
    target_res: int,
) -> pd.DataFrame:
    """Aggregate H3 res-4 posterior draws (S, N4) coherently into parent H3 res-3 or res-2 cells."""
    parents = [h3.cell_to_parent(c, target_res) for c in df_r4["h3_index"].tolist()]
    uniq_parents, inv = np.unique(parents, return_inverse=True)
    M = len(uniq_parents)
    S = true_draws.shape[0]

    # Sum posterior draws across child cells for each parent under the variational approximation.
    p_true = np.zeros((S, M), dtype=np.float64)
    p_obs = np.zeros((S, M), dtype=np.float64)
    p_unf = np.zeros((S, M), dtype=np.float64)
    for s in range(S):
        p_true[s] = np.bincount(inv, weights=true_draws[s], minlength=M)
        p_obs[s] = np.bincount(inv, weights=obs_draws[s], minlength=M)
        p_unf[s] = np.bincount(inv, weights=unf_draws[s], minlength=M)

    # Effective parent detection probability per draw: sum(obs) / sum(true)
    p_det = np.clip(p_obs / np.maximum(p_true, 1e-9), 0.0, 1.0)

    # Area-weighted covariate rollups
    area = df_r4["ocean_area_km2"].to_numpy(dtype=np.float64)
    p_area = np.bincount(inv, weights=area, minlength=M)
    p_area_k = np.maximum(p_area / 1000.0, 1e-4)

    def wavg(col: str) -> np.ndarray:
        return (
            np.bincount(
                inv, weights=df_r4[col].to_numpy(dtype=np.float64) * area, minlength=M
            )
            / np.maximum(p_area, 1e-6)
        ).astype(np.float32)

    def csum(col: str) -> np.ndarray:
        return np.bincount(
            inv, weights=df_r4[col].to_numpy(dtype=np.float64), minlength=M
        ).astype(np.int32)

    # Dominant basin per parent
    df_tmp = pd.DataFrame(
        {
            "p": parents,
            "basin": df_r4["basin_id"].to_numpy(),
            "iso3": df_r4["nearest_iso3"].to_numpy(),
            "a": area,
        }
    )
    dom_basin = (
        df_tmp.groupby(["p", "basin"], sort=False)["a"]
        .sum()
        .reset_index()
        .sort_values("a", ascending=False)
        .drop_duplicates("p")
        .set_index("p")["basin"]
    )
    dom_iso3 = (
        df_tmp.groupby(["p", "iso3"], sort=False)["a"]
        .sum()
        .reset_index()
        .sort_values("a", ascending=False)
        .drop_duplicates("p")
        .set_index("p")["iso3"]
    )

    latlon = [h3.cell_to_latlng(c) for c in uniq_parents]
    unf_q05 = np.percentile(p_unf, 5, axis=0).astype(np.float32)
    # Blind spot score in [0, 100]: percentile rank of conservative expected unfound count
    bs_rank = (100.0 * pd.Series(unf_q05).rank(pct=True).to_numpy()).astype(np.float32)

    out = pd.DataFrame(
        {
            "h3_index": uniq_parents.astype(str),
            "h3_res": np.int8(target_res),
            "lat": np.array([x[0] for x in latlon], dtype=np.float32),
            "lon": np.array([x[1] for x in latlon], dtype=np.float32),
            "ocean_area_km2": p_area.astype(np.float32),
            "n_r4_children": np.bincount(inv, minlength=M).astype(np.int16),
            "basin_id": [
                str(dom_basin.get(c, "open_ocean_other")) for c in uniq_parents
            ],
            "nearest_iso3": [str(dom_iso3.get(c, "UNK")) for c in uniq_parents],
            "n_obs_dedup": csum("n_obs_dedup"),
            "n_obs_raw": csum("n_obs_raw"),
            "n_obs_ukho": csum("n_obs_ukho"),
            "depth_mean_m": wavg("depth_mean_m"),
            "dist_coast_km": wavg("dist_coast_km"),
            "ww3_swh_p99": wavg("ww3_swh_p99"),
            "tid26_direct_frac": wavg("tid26_direct_frac"),
            "tid26_mbes_frac": wavg("tid26_mbes_frac"),
            "tid19_direct_frac": wavg("tid19_direct_frac"),
            "tid_new_direct_19_26_frac": wavg("tid_new_direct_19_26_frac"),
            "dcdb_mbes_km_all": np.bincount(
                inv,
                weights=df_r4["dcdb_mbes_km_all"].to_numpy(dtype=np.float64),
                minlength=M,
            ).astype(np.float32),
            "expected_true_mean": p_true.mean(axis=0).astype(np.float32),
            "expected_true_sd": p_true.std(axis=0).astype(np.float32),
            "expected_true_q05": np.percentile(p_true, 5, axis=0).astype(np.float32),
            "expected_true_q50": np.percentile(p_true, 50, axis=0).astype(np.float32),
            "expected_true_q95": np.percentile(p_true, 95, axis=0).astype(np.float32),
            "lambda_true_per_1000km2_mean": (p_true.mean(axis=0) / p_area_k).astype(
                np.float32
            ),
            "p_detect_mean": p_det.mean(axis=0).astype(np.float32),
            "p_detect_sd": p_det.std(axis=0).astype(np.float32),
            "p_detect_q05": np.percentile(p_det, 5, axis=0).astype(np.float32),
            "p_detect_q95": np.percentile(p_det, 95, axis=0).astype(np.float32),
            "expected_obs_mean": p_obs.mean(axis=0).astype(np.float32),
            "expected_unfound_mean": p_unf.mean(axis=0).astype(np.float32),
            "expected_unfound_sd": p_unf.std(axis=0).astype(np.float32),
            "expected_unfound_q05": unf_q05,
            "expected_unfound_q50": np.percentile(p_unf, 50, axis=0).astype(np.float32),
            "expected_unfound_q95": np.percentile(p_unf, 95, axis=0).astype(np.float32),
            "blind_spot_score": bs_rank,
            "blind_spot_tier": assign_blind_spot_tier(
                unf_q05, p_det.mean(axis=0), p_true.mean(axis=0)
            ),
        }
    )
    return out


def train_and_export_all() -> dict:
    from .integrity import current

    current()
    t0 = time.time()
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    df_r4 = load_merged_r4()
    edges_r4 = build_h3_edge_index(df_r4["h3_index"].tolist())
    y_dedup = df_r4["n_obs_dedup"].to_numpy(dtype=np.float64)
    all_tr = np.ones(len(df_r4), dtype=bool)
    full_effort = EFFORT_FEATURES_FULL_2026 + EFFORT_ARCHIVAL_EXTRA

    # 1. Fit flagship Thinned-LGCP-Full (high-precision 800 steps, 200 posterior draws)
    print(
        "\n=== [EXPORT] Fitting Flagship Thinned-LGCP-Full (H3 res 4 global) ===",
        flush=True,
    )
    cfg_full = ThinnedLGCPConfig(
        hazard_cols=HAZARD_FEATURES_CORE,
        effort_spec=full_effort,
        use_spatial_field=True,
        likelihood="poisson_lgcp",
        prior_alpha0_mean=-1.5,
        n_steps=800,
        mc_samples_train=2,
        mc_samples_predict=200,
        seed=2026,
    )
    model_full = ThinnedLGCP(cfg_full).fit(
        df_r4, y_dedup, train_mask=all_tr, edges=edges_r4
    )
    model_full = checkpoint(model_full, df_r4, "full")
    pred_full = model_full.predict_posterior(
        df_r4, n_samples=200, use_spatial_field=True, return_draws=True
    )

    # 2. Fit physical-effort-only counterpart Thinned-LGCP-Phys
    print(
        "\n=== [EXPORT] Fitting Thinned-LGCP-Phys (pure sonar/depth thinning) ===",
        flush=True,
    )
    cfg_phys = ThinnedLGCPConfig(
        hazard_cols=HAZARD_FEATURES_CORE,
        effort_spec=EFFORT_FEATURES_FULL_2026,
        use_spatial_field=True,
        likelihood="poisson_lgcp",
        prior_alpha0_mean=-1.5,
        n_steps=800,
        mc_samples_train=2,
        mc_samples_predict=200,
        seed=2027,
    )
    model_phys = ThinnedLGCP(cfg_phys).fit(
        df_r4, y_dedup, train_mask=all_tr, edges=edges_r4
    )
    model_phys = checkpoint(model_phys, df_r4, "phys")
    pred_phys = model_phys.predict_posterior(
        df_r4, n_samples=200, use_spatial_field=True, return_draws=False
    )

    # Save coefficient tables
    coef_full = model_full.get_parameter_summary()
    coef_full["model"] = "thinned_lgcp_full"
    coef_phys = model_phys.get_parameter_summary()
    coef_phys["model"] = "thinned_lgcp_phys"
    coefs = pd.concat([coef_full, coef_phys], ignore_index=True)
    coefs.to_parquet(
        PROCESSED_DIR / "lgcp_coefficients.parquet", index=False, compression="zstd"
    )
    (PROCESSED_DIR / "lgcp_coefficients.json").write_text(
        json.dumps(coefs.to_dict(orient="records"), indent=2), encoding="utf-8"
    )

    # Assemble primary H3 res-4 output table
    unf_q05 = pred_full["expected_unfound_q05"]
    bs_rank = (100.0 * pd.Series(unf_q05).rank(pct=True).to_numpy()).astype(np.float32)

    out_r4 = pd.DataFrame(
        {
            "h3_index": df_r4["h3_index"].astype(str),
            "h3_res": np.int8(H3_PRIMARY_RES),
            "h3_r3_parent": [
                h3.cell_to_parent(c, 3) for c in df_r4["h3_index"].tolist()
            ],
            "h3_r2_parent": [
                h3.cell_to_parent(c, 2) for c in df_r4["h3_index"].tolist()
            ],
            "lat": df_r4["lat"].astype(np.float32),
            "lon": df_r4["lon"].astype(np.float32),
            "ocean_area_km2": df_r4["ocean_area_km2"].astype(np.float32),
            "basin_id": df_r4["basin_id"].astype(str),
            "nearest_iso3": df_r4["nearest_iso3"].astype(str),
            "n_obs_dedup": df_r4["n_obs_dedup"].astype(np.int32),
            "n_obs_raw": df_r4["n_obs_raw"].astype(np.int32),
            "n_obs_ukho": df_r4["n_obs_ukho"].astype(np.int32),
            "n_era_sail_pre1850": df_r4["n_era_sail_pre1850"].astype(np.int32),
            "n_era_steam_1850_1913": df_r4["n_era_steam_1850_1913"].astype(np.int32),
            "n_era_ww_1914_1945": df_r4["n_era_ww_1914_1945"].astype(np.int32),
            "n_era_modern_1946p": df_r4["n_era_modern_1946p"].astype(np.int32),
            "depth_mean_m": df_r4["depth_mean_m"].astype(np.float32),
            "depth_min_m": df_r4["depth_min_m"].astype(np.float32),
            "dist_coast_km": df_r4["dist_coast_km"].astype(np.float32),
            "ww3_swh_p99": df_r4["ww3_swh_p99"].astype(np.float32),
            "tid26_direct_frac": df_r4["tid26_direct_frac"].astype(np.float32),
            "tid26_mbes_frac": df_r4["tid26_mbes_frac"].astype(np.float32),
            "tid19_direct_frac": df_r4["tid19_direct_frac"].astype(np.float32),
            "tid_new_direct_19_26_frac": df_r4["tid_new_direct_19_26_frac"].astype(
                np.float32
            ),
            "dcdb_mbes_km_all": df_r4["dcdb_mbes_km_all"].astype(np.float32),
            "cliwoc_corridor_density": df_r4["cliwoc_corridor_density"].astype(
                np.float32
            ),
            "icoads_nobs_hist_pre1946": df_r4["icoads_nobs_hist_pre1946"].astype(
                np.float32
            ),
            # Flagship LGCP-Full posterior summaries
            "lambda_true_per_1000km2_mean": pred_full["lambda_true_per_1000km2_mean"],
            "lambda_true_per_1000km2_q05": pred_full["lambda_true_per_1000km2_q05"],
            "lambda_true_per_1000km2_q95": pred_full["lambda_true_per_1000km2_q95"],
            "expected_true_mean": pred_full["expected_true_mean"],
            "expected_true_sd": pred_full["expected_true_sd"],
            "expected_true_q05": pred_full["expected_true_q05"],
            "expected_true_q50": pred_full["expected_true_q50"],
            "expected_true_q95": pred_full["expected_true_q95"],
            "expected_true_cov_mean": pred_full["expected_true_cov_mean"],
            "p_detect_mean": pred_full["p_detect_mean"],
            "p_detect_sd": pred_full["p_detect_sd"],
            "p_detect_q05": pred_full["p_detect_q05"],
            "p_detect_q95": pred_full["p_detect_q95"],
            "expected_obs_mean": pred_full["expected_obs_mean"],
            "expected_unfound_mean": pred_full["expected_unfound_mean"],
            "expected_unfound_sd": pred_full["expected_unfound_sd"],
            "expected_unfound_q05": unf_q05,
            "expected_unfound_q50": pred_full["expected_unfound_q50"],
            "expected_unfound_q95": pred_full["expected_unfound_q95"],
            "u_spatial_mean": pred_full["u_spatial_mean"],
            "u_spatial_sd": pred_full["u_spatial_sd"],
            "blind_spot_score": bs_rank,
            "blind_spot_tier": assign_blind_spot_tier(
                unf_q05, pred_full["p_detect_mean"], pred_full["expected_true_mean"]
            ),
            # Physical-effort-only LGCP-Phys comparison columns
            "phys_expected_true_mean": pred_phys["expected_true_mean"],
            "phys_p_detect_mean": pred_phys["p_detect_mean"],
            "phys_expected_unfound_mean": pred_phys["expected_unfound_mean"],
        }
    )
    out_r4[context.DETAILS] = df_r4[context.DETAILS]
    out_r4.to_parquet(
        PROCESSED_DIR / "ocean_h3_r4_lgcp.parquet", index=False, compression="zstd"
    )

    # 3. Exact coherent Monte Carlo rollups to H3 res 3 and H3 res 2
    print(
        "=== [EXPORT] Computing coherent Monte Carlo rollups (H3 res 3 & res 2) ===",
        flush=True,
    )
    out_r3 = rollup_coherent_h3(
        df_r4,
        pred_full["expected_true_draws"],
        pred_full["expected_obs_draws"],
        pred_full["expected_unfound_draws"],
        target_res=3,
    )
    out_r2 = rollup_coherent_h3(
        df_r4,
        pred_full["expected_true_draws"],
        pred_full["expected_obs_draws"],
        pred_full["expected_unfound_draws"],
        target_res=2,
    )
    out_r3.to_parquet(
        PROCESSED_DIR / "ocean_h3_r3_lgcp.parquet", index=False, compression="zstd"
    )
    out_r2.to_parquet(
        PROCESSED_DIR / "ocean_h3_r2_lgcp.parquet", index=False, compression="zstd"
    )

    # 4. Basin-level coherent posterior summary (exact sum over posterior draws by macro basin!)
    basin_rows = []
    basins_arr = df_r4["basin_id"].to_numpy()
    t_draws = pred_full["expected_true_draws"]
    o_draws = pred_full["expected_obs_draws"]
    u_draws = pred_full["expected_unfound_draws"]

    def summarize_subset(name: str, mask: np.ndarray) -> dict:
        td = t_draws[:, mask].sum(axis=1, dtype=np.float64)
        od = o_draws[:, mask].sum(axis=1, dtype=np.float64)
        ud = u_draws[:, mask].sum(axis=1, dtype=np.float64)
        pd_eff = np.clip(od / np.maximum(td, 1e-9), 0.0, 1.0)
        area_km2 = float(df_r4.loc[mask, "ocean_area_km2"].sum())
        area_w = df_r4.loc[mask, "ocean_area_km2"].to_numpy(dtype=np.float64)
        tid26_w = float(
            (df_r4.loc[mask, "tid26_direct_frac"].to_numpy() * area_w).sum()
            / max(area_km2, 1.0)
        )
        tid19_w = float(
            (df_r4.loc[mask, "tid19_direct_frac"].to_numpy() * area_w).sum()
            / max(area_km2, 1.0)
        )
        obs_actual = int(df_r4.loc[mask, "n_obs_dedup"].sum())
        return {
            "basin_id": name,
            "n_h3_r4_cells": int(mask.sum()),
            "ocean_area_1000km2": round(area_km2 / 1000.0, 2),
            "tid26_direct_pct": round(100.0 * tid26_w, 2),
            "tid19_direct_pct": round(100.0 * tid19_w, 2),
            "obs_wrecks_dedup": obs_actual,
            "pred_obs_mean": round(float(od.mean()), 1),
            "expected_true_q05": round(float(np.percentile(td, 5)), 0),
            "expected_true_q50": round(float(np.percentile(td, 50)), 0),
            "expected_true_q95": round(float(np.percentile(td, 95)), 0),
            "expected_unfound_q05": round(float(np.percentile(ud, 5)), 0),
            "expected_unfound_q50": round(float(np.percentile(ud, 50)), 0),
            "expected_unfound_q95": round(float(np.percentile(ud, 95)), 0),
            "effective_p_detect_q50": round(float(np.percentile(pd_eff, 50)), 4),
            "effective_p_detect_q05": round(float(np.percentile(pd_eff, 5)), 4),
            "effective_p_detect_q95": round(float(np.percentile(pd_eff, 95)), 4),
            "unfound_share_pct_q50": round(
                100.0 * float(np.percentile(ud / np.maximum(td, 1e-9), 50)), 1
            ),
        }

    for b in sorted(df_r4["basin_id"].unique()):
        basin_rows.append(summarize_subset(str(b), basins_arr == b))
    basin_rows.sort(key=lambda r: -r["expected_unfound_q50"])
    global_summary = summarize_subset(
        "GLOBAL_ALL_OCEANS", np.ones(len(df_r4), dtype=bool)
    )
    basin_payload = {"global": global_summary, "basins": basin_rows}
    (PROCESSED_DIR / "ocean_basin_summary.json").write_text(
        json.dumps(basin_payload, indent=2), encoding="utf-8"
    )
    print("[GLOBAL POSTERIOR]", json.dumps(global_summary, indent=2), flush=True)

    # 5. Coastal/shelf H3 res-5 evaluation (native res-5 bathymetry/TID/DCDB/ports + parent res-4 u + parent coherence)
    print(
        "=== [EXPORT] Evaluating Coastal/Shelf H3 res-5 (~9.9 km edge, cell aggregates) ===",
        flush=True,
    )
    feat_r5 = context.features(5)
    cnt_r5 = pd.read_parquet(INTERIM_DIR / f"wreck_counts_h3_r{H3_COASTAL_RES}.parquet")
    df_r5 = feat_r5.merge(cnt_r5, on="h3_index", how="left")
    for c in [c for c in cnt_r5.columns if c.startswith("n_")]:
        df_r5[c] = df_r5[c].fillna(0).astype(np.int32)

    has_parent = df_r5.h3_index.map(lambda c: h3.cell_to_parent(c, 4)).isin(
        df_r4.h3_index
    )
    omitted_r5 = dict(
        cells=int((~has_parent).sum()),
        events=int(df_r5.loc[~has_parent, "n_obs_dedup"].sum()),
    )
    df_r5 = df_r5[has_parent].reset_index(drop=True)
    pred_r5 = model_full.predict_posterior(
        df_r5, n_samples=100, use_spatial_field=True, return_draws=False
    )
    unf5_q05 = pred_r5["expected_unfound_q05"]
    bs5_rank = (100.0 * pd.Series(unf5_q05).rank(pct=True).to_numpy()).astype(
        np.float32
    )

    out_r5 = pd.DataFrame(
        {
            "h3_index": df_r5["h3_index"].astype(str),
            "h3_res": np.int8(H3_COASTAL_RES),
            "h3_r4_parent": [
                h3.cell_to_parent(c, 4) for c in df_r5["h3_index"].tolist()
            ],
            "lat": df_r5["lat"].astype(np.float32),
            "lon": df_r5["lon"].astype(np.float32),
            "ocean_area_km2": df_r5["ocean_area_km2"].astype(np.float32),
            "basin_id": df_r5["basin_id"].astype(str),
            "nearest_iso3": df_r5["nearest_iso3"].astype(str),
            "n_obs_dedup": df_r5["n_obs_dedup"].astype(np.int32),
            "depth_mean_m": df_r5["depth_mean_m"].astype(np.float32),
            "depth_min_m": df_r5["depth_min_m"].astype(np.float32),
            "dist_coast_km": df_r5["dist_coast_km"].astype(np.float32),
            "ww3_swh_p99": df_r5["ww3_swh_p99"].astype(np.float32),
            "tid26_direct_frac": df_r5["tid26_direct_frac"].astype(np.float32),
            "tid26_mbes_frac": df_r5["tid26_mbes_frac"].astype(np.float32),
            "dcdb_mbes_km_all": df_r5["dcdb_mbes_km_all"].astype(np.float32),
            "lambda_true_per_1000km2_mean": pred_r5["lambda_true_per_1000km2_mean"],
            "expected_true_mean": pred_r5["expected_true_mean"],
            "expected_true_q05": pred_r5["expected_true_q05"],
            "expected_true_q50": pred_r5["expected_true_q50"],
            "expected_true_q95": pred_r5["expected_true_q95"],
            "p_detect_mean": pred_r5["p_detect_mean"],
            "p_detect_q05": pred_r5["p_detect_q05"],
            "p_detect_q95": pred_r5["p_detect_q95"],
            "expected_obs_mean": pred_r5["expected_obs_mean"],
            "expected_unfound_mean": pred_r5["expected_unfound_mean"],
            "expected_unfound_q05": unf5_q05,
            "expected_unfound_q50": pred_r5["expected_unfound_q50"],
            "expected_unfound_q95": pred_r5["expected_unfound_q95"],
            "blind_spot_score": bs5_rank,
            "blind_spot_tier": assign_blind_spot_tier(
                unf5_q05, pred_r5["p_detect_mean"], pred_r5["expected_true_mean"]
            ),
        }
    )
    out_r5[context.DETAILS] = df_r5[context.DETAILS]
    out_r5.to_parquet(
        PROCESSED_DIR / "ocean_h3_r5_coastal_lgcp.parquet",
        index=False,
        compression="zstd",
    )

    # 6. Era-stratified Thinned LGCP models lambda_true(s, e) on H3 res 4
    print(
        "=== [EXPORT] Fitting Era-Stratified Thinned LGCPs lambda_true(s, e) ===",
        flush=True,
    )
    era_specs = {
        "pre1914_sail_steam": (
            (df_r4["n_era_sail_pre1850"] + df_r4["n_era_steam_1850_1913"]).to_numpy(
                dtype=np.float64
            ),
            [
                c
                for c in HAZARD_FEATURES_CORE
                if c not in ("log_icoads_ww", "log_icoads_postwar")
            ],
        ),
        "world_wars_1914_1945": (
            df_r4["n_era_ww_1914_1945"].to_numpy(dtype=np.float64),
            [c for c in HAZARD_FEATURES_CORE if c != "log_icoads_postwar"],
        ),
        "modern_1946_plus": (
            df_r4["n_era_modern_1946p"].to_numpy(dtype=np.float64),
            HAZARD_FEATURES_CORE,
        ),
    }
    era_df = pd.DataFrame({"h3_index": df_r4["h3_index"].astype(str)})
    era_meta = {}
    for ename, (y_e, h_cols) in era_specs.items():
        m_e = ThinnedLGCP(
            ThinnedLGCPConfig(
                hazard_cols=h_cols,
                effort_spec=full_effort,
                use_spatial_field=True,
                likelihood="poisson_lgcp",
                prior_alpha0_mean=-1.5,
                n_steps=500,
                mc_samples_train=2,
                mc_samples_predict=100,
                seed=3000 + len(era_meta),
            )
        ).fit(df_r4, y_e, train_mask=all_tr, edges=edges_r4)
        m_e = checkpoint(m_e, df_r4, ename)
        p_e = m_e.predict_posterior(df_r4, n_samples=100, use_spatial_field=True)
        era_df[f"{ename}_obs"] = y_e.astype(np.int32)
        era_df[f"{ename}_expected_true_mean"] = p_e["expected_true_mean"]
        era_df[f"{ename}_expected_unfound_mean"] = p_e["expected_unfound_mean"]
        era_df[f"{ename}_p_detect_mean"] = p_e["p_detect_mean"]
        era_meta[ename] = {
            "obs_dated_wrecks": int(y_e.sum()),
            "expected_true_q50": round(
                float(np.percentile(p_e["global_true_draws"], 50)), 0
            ),
            "expected_true_q05": round(
                float(np.percentile(p_e["global_true_draws"], 5)), 0
            ),
            "expected_true_q95": round(
                float(np.percentile(p_e["global_true_draws"], 95)), 0
            ),
            "expected_unfound_q50": round(
                float(np.percentile(p_e["global_unfound_draws"], 50)), 0
            ),
            "mean_p_detect_occupied": round(
                float(p_e["p_detect_mean"][y_e > 0].mean()), 4
            )
            if (y_e > 0).any()
            else None,
        }
    era_df.to_parquet(
        PROCESSED_DIR / "ocean_era_models_h3_r4.parquet",
        index=False,
        compression="zstd",
    )

    # 7. Top macro Historical Blind Spots JSON (strictly macro H3 res-3 & res-4, aggregate only)
    # Distinguish Type I (overall low-detectability blind spots, incl. deep-water kill zones)
    # and Type II (unsurveyed continental-shelf blind spots: TID_2026 direct < 25% and depth < 500 m).
    top_r3 = (
        out_r3.loc[out_r3["p_detect_mean"] < 0.35]
        .sort_values("expected_unfound_q05", ascending=False)
        .head(100)
    )
    top_r3_type2 = (
        out_r3.loc[
            (out_r3["tid26_direct_frac"] < 0.25) & (out_r3["depth_mean_m"] < 500.0)
        ]
        .sort_values("expected_unfound_q05", ascending=False)
        .head(100)
    )
    top_r4 = (
        out_r4.loc[out_r4["p_detect_mean"] < 0.35]
        .sort_values("expected_unfound_q05", ascending=False)
        .head(150)
    )
    top_r4_type2 = (
        out_r4.loc[
            (out_r4["tid26_direct_frac"] < 0.25) & (out_r4["depth_mean_m"] < 500.0)
        ]
        .sort_values("expected_unfound_q05", ascending=False)
        .head(150)
    )
    cols_bs = [
        "h3_index",
        "h3_res",
        "lat",
        "lon",
        "basin_id",
        "nearest_iso3",
        "ocean_area_km2",
        "depth_mean_m",
        "tid26_direct_frac",
        "n_obs_dedup",
        "expected_true_q50",
        "p_detect_mean",
        "expected_unfound_q05",
        "expected_unfound_q50",
        "expected_unfound_q95",
        "blind_spot_score",
        "blind_spot_tier",
    ]
    blind_spots_payload = {
        "policy_note": "Regional H3 aggregates only (resolutions 3 and 4). No uncharted point detections. Conditional model estimates, not validated site predictions.",
        "era_models_summary": era_meta,
        "top_100_h3_r3_blind_spots": json.loads(
            top_r3[cols_bs].to_json(orient="records")
        ),
        "top_100_type2_low_direct_shelf_r3_blind_spots": json.loads(
            top_r3_type2[cols_bs].to_json(orient="records")
        ),
        "top_150_h3_r4_blind_spots": json.loads(
            top_r4[cols_bs].to_json(orient="records")
        ),
        "top_150_type2_low_direct_shelf_r4_blind_spots": json.loads(
            top_r4_type2[cols_bs].to_json(orient="records")
        ),
    }
    (PROCESSED_DIR / "ocean_top_blind_spots.json").write_text(
        json.dumps(blind_spots_payload, indent=2), encoding="utf-8"
    )

    # 8. Copy/embed validation summary into data/processed/ocean/validation_summary.json
    val_src = INTERIM_DIR / "validation_results.json"
    current(val_src)
    (PROCESSED_DIR / "validation_summary.json").write_bytes(val_src.read_bytes())

    # 9. Build complete MANIFEST.json with SHA-256 of ALL exported & raw verified artifacts
    artifacts = []
    for p in sorted(PROCESSED_DIR.iterdir()):
        if p.name == "MANIFEST.json" or not p.is_file():
            continue
        info = {
            "filename": p.name,
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        }
        if p.suffix == ".parquet":
            pf = pd.read_parquet(p)
            info["rows"] = int(len(pf))
            info["columns"] = list(pf.columns)
        artifacts.append(info)

    raw_provenance = []
    for key, spec in SOURCES.items():
        rp = RAW_DIR / spec["filename"]
        meta_p = Path(str(rp) + ".meta.json")
        rec = {
            "key": key,
            "url": spec["url"],
            "license": spec["license"],
            "citation": spec["citation"],
            "role": spec["role"],
        }
        if meta_p.exists():
            m = json.loads(meta_p.read_text(encoding="utf-8"))
            rec["bytes"] = m.get("bytes")
            rec["sha256"] = m.get("sha256")
            rec["fetched_utc"] = m.get("fetched_utc")
        raw_provenance.append(rec)

    pts_summary_path = INTERIM_DIR / "prepared_points_summary.json"
    pts_summary = (
        json.loads(pts_summary_path.read_text(encoding="utf-8"))
        if pts_summary_path.exists()
        else {}
    )

    manifest = {
        "schema_version": "1.1.0",
        "interpretation": {
            "status": "research_only",
            "estimand": "intensity of chartable entities under a thinning model",
            "identifiability": "latent scale and detection probabilities depend on prior assumptions",
            "intervals": "5th and 95th quantiles of variational conditional means, excluding count noise",
            "survey_proxy": "TID reclassification and approximate track lengths are not survey footprints",
        },
        "wave": "wave_2_invisible_ocean_lgcp",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "release_scope": {
            "strictly_public_catalogs_only": True,
            "restricted_data_excluded": True,
            "minimum_export_resolution": "H3 res 5 (~9.9 km edge, ~253 km2 coastal) / H3 res 4 (~26 km edge, ~1,770 km2 global)",
            "no_point_level_uncharted_coordinates": True,
        },
        "input_points_summary": pts_summary,
        "global_posterior_summary": global_summary,
        "era_models_summary": era_meta,
        "wave2_disk_usage_gib": round(wave2_disk_usage_gib(), 3),
        "reproducible_rerun_command": (
            "PYTHONPATH=$PWD:$PWD/_local/deps DYLD_FALLBACK_LIBRARY_PATH=$PWD/_local/deps/torch/lib "
            "python -m pipeline.spatial.run_all "
            "--skip-download --skip-grid --points data/interim/model_points.parquet --already-deduplicated"
        ),
        "exported_artifacts": artifacts,
        "r5_omitted_missing_parent": omitted_r5,
        "verified_covariate_sources": raw_provenance + context.provenance(),
    }
    (PROCESSED_DIR / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )

    print(
        f"\n[EXPORT COMPLETE] {len(artifacts)} artifacts written to {PROCESSED_DIR} in {time.time() - t0:.1f}s "
        f"| total Wave 2 disk={manifest['wave2_disk_usage_gib']:.2f} GiB",
        flush=True,
    )
    return manifest


if __name__ == "__main__":
    train_and_export_all()
