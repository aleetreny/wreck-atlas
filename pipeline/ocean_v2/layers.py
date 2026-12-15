"""Posterior surfaces, coherent parent draws and the two distinct dating populations."""

import numpy as np
import pandas as pd

from pipeline.ocean import check_level, summarize
from pipeline.spatial import context, models_lgcp
from pipeline.spatial.export_ocean_artifacts import rollup_coherent_h3

from . import models, composition
from .catalog import ERAS
from .io import report, save

GEO = [
    "h3_index",
    "h3_res",
    "lat",
    "lon",
    "ocean_area_km2",
    "basin_id",
    "nearest_iso3",
    "depth_mean_m",
    "depth_min_m",
    "dist_coast_km",
    "ww3_swh_p99",
    "tid26_direct_frac",
    "tid26_mbes_frac",
    "dcdb_mbes_km_all",
    *context.DETAILS,
]
R4_ONLY = [
    "h3_r3_parent",
    "h3_r2_parent",
    "tid19_direct_frac",
    "tid_new_direct_19_26_frac",
    "cliwoc_corridor_density",
    "icoads_nobs_hist_pre1946",
]
TRAFFIC = {
    "antiquity": [],
    "sail": ["log_cliwoc", "log_icoads_sail"],
    "steam_industrial": ["log_icoads_steam"],
    "wwi_wwii": ["log_icoads_ww"],
    "modern": ["log_icoads_postwar"],
    "ppw": ["log_icoads_steam", "log_icoads_ww", "log_icoads_postwar"],
}


def contribution(frame, model, coef, levels):
    output = {level: {} for level in levels}
    for label, scale in [("hazard", model.haz_scaler), ("effort", model.eff_scaler)]:
        means = (
            coef[coef.component.eq(label)].set_index("feature")["mean"].loc[scale.cols]
        )
        delta = scale.transform(frame) * means.to_numpy()
        for level in levels:
            if level < 4:
                # As in v1: area-average of terms, not a decomposition of log(sum).
                key = frame[f"h3_r{level}_parent"]
                area = frame.ocean_area_km2
                weighted = (
                    pd.DataFrame(delta * area.to_numpy()[:, None]).groupby(key).sum()
                )
                terms = weighted.div(area.groupby(key).sum(), axis=0)
                output[level][label] = pd.DataFrame(
                    summarize(terms.to_numpy(), scale.cols, label), index=terms.index
                )
            else:
                output[level][label] = pd.DataFrame(
                    summarize(delta, scale.cols, label), index=frame.h3_index
                )
    return {k: pd.concat(v.values(), axis=1) for k, v in output.items()}


def native(frame, level, pred):
    cols = GEO + (R4_ONLY if level == 4 else ["h3_r4_parent"])
    values = {k: v for k, v in pred.items() if not k.endswith("_draws") and k != "phi"}
    return pd.concat([frame[cols], pd.DataFrame(values)], axis=1)


def write_surface(surface, level, counts, explanation, ocean, core):
    d = surface.set_index("h3_index")
    d = (
        d.drop(columns=counts.columns, errors="ignore")
        .join(counts, validate="1:1")
        .join(explanation, validate="1:1")
    )
    d["blind_spot_score"] = (d.expected_unfound_q05.rank(pct=True) * 100).astype(
        "float32"
    )
    d.drop(columns=["blind_spot_tier"], errors="ignore", inplace=True)
    if len(d) != len(counts) or d[list(counts) + list(explanation)].isna().any().any():
        raise ValueError("Count or explanation mismatch")
    check_level(d, level)
    tag = "5_coastal" if level == 5 else str(level)
    save(ocean / f"ocean_h3_r{tag}_lgcp.parquet", d.reset_index())
    area = 1000.0 / d.ocean_area_km2
    out = pd.DataFrame(
        {
            "observed_count": d.n_obs_dedup,
            "observed_density": d.n_obs_dedup * area,
            "true_risk_lambda": d.lambda_true_per_1000km2_mean,
            "detect_prob": d.p_detect_mean,
            "blindspot_score": d.blind_spot_score,
            "uncertainty": (d.expected_true_q95 - d.expected_true_q05) * area,
            "ocean_area_km2": d.ocean_area_km2,
        }
    )
    out = out.join(d[list(explanation) + [k for k in counts if k != "n_obs_dedup"]])
    save(
        core / f"ocean_r{level}.parquet",
        out.rename_axis("h3").reset_index().sort_values("h3"),
    )


def thematic(frame, counts, edges, level, ocean, coefficients, base=None):
    """R2 documents broad sites only. R4 targets chart anchors only."""
    y_prefix = "n_sites_" if level == 2 else "n_era_"
    labels = list(ERAS) + (["ppw"] if level == 4 else [])
    rows = {"h3_index": frame.h3_index}
    summary = {}
    targets = [
        "expected_true_mean",
        "expected_true_q05",
        "expected_true_q95",
        "expected_obs_mean",
        "expected_unfound_mean",
        "p_detect_mean",
    ]
    for i, label in enumerate(labels):
        y = counts["n_ppw" if label == "ppw" else y_prefix + label].to_numpy(float)
        rows[label + "_obs"] = y.astype("int32")
        meta = {"n": int(y.sum()), "cells": int((y > 0).sum())}
        summary[label] = meta
        # No invented surface for periods with no usable or only isolated support.
        if meta["cells"] < 10:
            meta["status"] = "insufficient_support"
            for field in targets:
                rows[f"{label}_{field}"] = np.full(len(y), np.nan, dtype="float32")
            continue
        name = f"r{level}_{label}"
        print(name, meta, flush=True)
        hazard = [
            k
            for k in models.HAZARD
            if k in frame and not k.startswith(("log_icoads", "log_cliwoc"))
        ]
        hazard += TRAFFIC[label]
        effort = [(k, s) for k, s in models.EFFORT if k in frame]
        fit = models.thinned(
            frame,
            y,
            np.ones(len(y), bool),
            edges,
            name,
            ocean / "weights",
            3000 + level * 10 + i,
            1400,
            hazard,
            effort,
        )
        coefficients.append(fit.get_parameter_summary().assign(model=name))
        pred = fit.predict_posterior(frame, n_samples=100)
        for field in targets:
            rows[f"{label}_{field}"] = pred[field]
            if not np.isfinite(pred[field]).all():
                raise ValueError(f"Non-finite posterior for {name}")
        trace = np.asarray(fit.svi_trace_)
        if not np.isfinite(trace).all() or len(trace) < 20:
            raise ValueError("Missing SVI diagnostic")
        tail, previous = trace[-10:].mean(), trace[-20:-10].mean()
        meta.update(
            status="experimental_descriptive",
            svi_last_window=float(tail),
            svi_previous_window=float(previous),
            svi_relative_change=float(abs(tail - previous) / max(1e-12, abs(previous))),
            raw_expected_obs_sum=float(np.sum(pred["expected_obs_mean"], dtype=float)),
            raw_global_true_q05_q50_q95=np.quantile(
                pred["global_true_draws"], [0.05, 0.5, 0.95]
            ).tolist(),
        )
    composition.constrain(rows, summary, base, targets)
    for label, meta in summary.items():
        if meta["status"] == "insufficient_support":
            continue
        total = float(np.sum(rows[label + "_expected_obs_mean"], dtype=float))
        if not np.isclose(total, meta["n"], rtol=2e-6):
            raise ValueError("Inconsistent descriptive margin")
        meta["calibrated_obs_sum"] = total
    tag = "site_era_models_h3_r2" if level == 2 else "ocean_era_models_h3_r4"
    save(ocean / f"{tag}.parquet", pd.DataFrame(rows))
    return summary


def regional(frame, counts):
    # Deliberately lower spatial precision for archaeology. Cohort-specific
    # traffic is omitted altogether for antiquity.
    cols = [
        "log_dist_coast",
        "land_frac_k1",
        "frac_shoal_lt20m",
        "slope_mean_deg",
        "log_roughness",
        "ww3_swh_p99",
        "era5_wind10_p99_ms",
        "tid26_direct_frac",
        "tid26_mbes_frac",
        "log_dcdb_all",
        "log_depth_mean",
        "log_dist_port",
        *sorted(set().union(*TRAFFIC.values())),
    ]
    key = frame.h3_r2_parent
    area = frame.ocean_area_km2
    total = area.groupby(key).sum()
    region = frame[cols].mul(area, axis=0).groupby(key).sum().div(total, axis=0)
    region["ocean_area_km2"] = total
    if not region.index.equals(counts.index):
        raise ValueError("Regional coverage mismatch")
    return region.rename_axis("h3_index").reset_index()


def export(grid, detail, counts, edges, refs, ocean, core):
    y = grid.n_obs_dedup.to_numpy(float)
    fit = models.thinned(
        grid, y, np.ones(len(y), bool), edges, "full", ocean / "weights", 2026, 800
    )
    coef = fit.get_parameter_summary().assign(model="thinned_lgcp_full")
    explanation = contribution(grid, fit, coef, (2, 3, 4))
    explanation.update(contribution(detail, fit, coef, (5,)))
    pred = fit.predict_posterior(grid, n_samples=200, return_draws=True)
    refs["lgcp_expected_fitted"] = pred["expected_obs_mean"]
    refs["lgcp_presence_fitted"] = models.metrics.presence_prob(
        pred["expected_obs_mean"], fit.phi_
    )
    save(core / "observed_reference_r4.parquet", refs.sort_values("h3"))
    totals = {
        key: np.quantile(pred[f"global_{key}_draws"], [0.05, 0.5, 0.95]).tolist()
        for key in ("true", "obs", "unfound")
    }
    for level in (2, 3):
        parent = rollup_coherent_h3(
            grid,
            pred["expected_true_draws"],
            pred["expected_obs_draws"],
            pred["expected_unfound_draws"],
            level,
        )
        for key in ("true", "obs", "unfound"):
            field = f"expected_{key}_mean"
            if not np.isclose(parent[field].sum(), pred[field].sum(), rtol=2e-5):
                raise ValueError("Incoherent draw sums")
        write_surface(parent, level, counts[level], explanation[level], ocean, core)
    write_surface(native(grid, 4, pred), 4, counts[4], explanation[4], ocean, core)
    base = {k: a for k, a in pred.items() if not k.endswith("_draws")}
    del pred
    pred = fit.predict_posterior(detail, n_samples=120)
    write_surface(native(detail, 5, pred), 5, counts[5], explanation[5], ocean, core)
    del pred, explanation
    coefficients = [coef]
    reg = regional(grid, counts[2])
    coarse = thematic(
        reg,
        counts[2],
        models_lgcp.build_h3_edge_index(reg.h3_index.tolist()),
        2,
        ocean,
        coefficients,
    )
    fine = thematic(grid, counts[4], edges, 4, ocean, coefficients, base)
    save(
        ocean / "lgcp_coefficients.parquet", pd.concat(coefficients, ignore_index=True)
    )
    report(
        ocean / "scenarios.json",
        {
            "global_q05_q50_q95": totals,
            "sites_r2": coarse,
            "hydro_r4": fine,
            "posterior_draws": {"r2_r3_r4": 200, "r5": 120, "thematic": 100},
        },
    )
