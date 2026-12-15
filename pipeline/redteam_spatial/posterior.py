"""Synthetic graph and draws. No trained state or public outputs required."""
from pathlib import Path

import h3
import numpy as np
import pandas as pd
import torch

from pipeline.redteam_spatial.coverage import digest, write
from pipeline.spatial import models_lgcp as models
from pipeline.spatial import validate_spatial as metrics


def run():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    files = [Path(f) for f in [__file__, models.__file__, metrics.__file__]]
    hashes = {str(k): digest(k) for k in files}
    origin = h3.cell_to_center_child(h3.get_res0_cells()[1], 4)
    adjacent = h3.grid_ring(origin, 1)[0]
    cfg = models.ThinnedLGCPConfig(hazard_cols=["a"], effort_spec=[("b", 0)], prefer_mps=False)
    model = models.ThinnedLGCP(cfg)
    children = h3.cell_to_children(origin, 5)[:2] + [h3.cell_to_center_child(adjacent, 5)]
    df = pd.DataFrame(dict(h3_index=children, a=0., b=0., ocean_area_km2=1000.))
    model.haz_scaler.fit(df)
    model.eff_scaler.fit(df)
    model.h3_index_to_pos_ = {origin: 0}
    model.u_mean_ = np.array([0.])
    model.u_sd_ = np.array([.3])
    model.theta_mean_ = np.zeros(4)
    model.theta_chol_ = np.zeros((4, 4))
    try:
        model.predict_posterior(df,n_samples=20)
    except ValueError as exc:
        assert "Missing spatial parent" in str(exc)
    else:
        raise AssertionError("Orphan given an artificial zero-variance prediction")
    p = model.predict_posterior(df.iloc[:2], n_samples=4096, return_draws=True)
    simulated = p["expected_true_draws"]
    y = np.array([0., 3., 9.])
    # The scale in the historical "prospective" metrics is picked from held-out y.
    counts = np.array([3., 6., 9.])
    adjusted = [metrics.evaluate_predictions(y, s * (y.sum() / s.sum())) for s in [counts, counts * 100]]
    assert adjusted[0] == adjusted[1]
    assert np.allclose(p["expected_true_mean"], p["expected_obs_mean"] + p["expected_unfound_mean"])
    out = {
        "identical_siblings_draw_correlation": float(np.corrcoef(simulated[:, :2].T)[0, 1]),
        "sibling_draws_equal": bool(np.array_equal(simulated[:, 0], simulated[:, 1])),
        "orphan_rejected":True,
        "test_scaled_metrics_equal_at_100x": adjusted[0] == adjusted[1],
        "scaled_pred_obs_ratio": adjusted[0]["pred_obs_ratio"],
    }
    assert out["sibling_draws_equal"]
    write("posterior_corrected.json",out,hashes)


if __name__ == "__main__":
    run()
