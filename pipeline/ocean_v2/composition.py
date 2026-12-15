"""Descriptive poststratification. Never used during prediction or validation."""

import numpy as np


def allocate(capacity, raw, targets, tol=1e-8):
    """KL projection of positive composition weights onto cell and group margins.

    A residual column keeps undated/other material out of the named classes.
    """
    cap = np.asarray(capacity, dtype=float)
    expected = np.asarray(raw, dtype=float)
    targets = np.asarray(targets, dtype=float)
    if (
        expected.shape != (len(cap), len(targets))
        or np.any(cap <= 0)
        or np.any(expected < 0)
        or np.any(targets <= 0)
        or cap.sum() <= targets.sum()
        or not all(np.isfinite(x).all() for x in (cap, expected, targets))
    ):
        raise ValueError("Invalid margins")
    margin = np.r_[targets, cap.sum() - targets.sum()]
    prior = np.column_stack([np.maximum(expected, 1e-12), cap])
    for iteration in range(1, 301):
        prior *= margin / prior.sum(axis=0)
        prior *= (cap / prior.sum(axis=1))[:, None]
        error = float(np.abs(prior.sum(axis=0) / margin - 1).max())
        if error < tol:
            return prior[:, :-1] / cap[:, None], {
                "iterations": iteration,
                "max_relative_margin_error": error,
                "unallocated": float(margin[-1]),
            }
    raise RuntimeError("Theme projection did not converge")


def constrain(rows, summary, base, targets):
    # Distinct support populations. Coarse site counts include approximate
    # records, so they cannot borrow the narrower hydrographic ceiling.
    active = [k for k, m in summary.items() if m["status"] != "insufficient_support"]
    if base is None:
        for k in active:
            ratio = summary[k]["n"] / summary[k]["raw_expected_obs_sum"]
            for field in targets:
                if field.startswith("expected_"):
                    rows[k + "_" + field] = rows[k + "_" + field] * ratio
            summary[k].update(intercept_multiplier=ratio, calibration="site_total")
        return
    cap = np.asarray(base["expected_obs_mean"], dtype=float)
    for keys in ([k for k in active if k != "ppw"], [k for k in active if k == "ppw"]):
        if not keys:
            continue
        shares, stats = allocate(
            cap,
            np.column_stack([rows[k + "_expected_obs_mean"] for k in keys]),
            [summary[k]["n"] for k in keys],
        )
        for i, k in enumerate(keys):
            for field in targets:
                values = base[field]
                rows[k + "_" + field] = (
                    values if field == "p_detect_mean" else shares[:, i] * values
                )
            summary[k].update(calibration="conditional_hydro_share", projection=stats)
        for field in (
            "expected_obs_mean",
            "expected_true_mean",
            "expected_unfound_mean",
        ):
            if np.any(sum(rows[k + "_" + field] for k in keys) > base[field] + 1e-6):
                raise ValueError("Thematic total exceeds baseline")
