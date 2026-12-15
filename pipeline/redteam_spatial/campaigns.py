"""Geographic transfer to recent DCDB cells. Protocol frozen in CAMPAIGNS.md."""

import json
from pathlib import Path

import h3
import numpy as np
import pandas as pd
import torch
from sklearn.neighbors import BallTree

from pipeline import relief, temporal
from pipeline.acquire import atomic, sha
from pipeline.spatial.models_lgcp import (
    ThinnedLGCP,
    ThinnedLGCPConfig,
    build_h3_edge_index,
    fit_predict_baselines,
)
from pipeline.spatial.state import checkpoint
from pipeline.spatial.validate_spatial import buffered_training

DATA = temporal.INPUT.parent
OUT = temporal.OUT
PATH = Path("research/audits/metrics/campaigns.json")
FILES = [
    temporal.INPUT,
    relief.PATH,
    DATA / "prepared_entities.parquet",
    DATA / "wreck_counts_h3_r4.parquet",
    Path(__file__),
    Path(__file__).with_name("CAMPAIGNS.md"),
    Path(temporal.__file__),
    Path(temporal.__file__).parent / "spatial/models_lgcp.py",
    Path(temporal.__file__).parent / "spatial/validate_spatial.py",
]


def signature():
    return {p.name: sha(p) for p in FILES}


def support(grid, cut):
    recent = grid[f"dcdb_mbes_km_post{cut}"]
    return (
        (recent > 0)
        & grid[f"dcdb_mbes_km_pre{cut}"].eq(0)
        & grid.dcdb_mbes_first_year.ge(cut)
        & np.isclose(grid.dcdb_mbes_km_all, recent, atol=0, rtol=1e-5)
    ).to_numpy()


def split(d, cut):
    te = support(d, cut)
    # The compact feature table stores float32 centres. Reconstitute native
    # H3 coordinates before comparing great-circle and chord distances.
    centres = pd.DataFrame(
        d.h3_index.map(h3.cell_to_latlng).tolist(), columns=["lat", "lon"]
    )
    tr, info = buffered_training(centres, te, radius_km=100)
    rad = np.radians(centres.to_numpy())
    closest = BallTree(rad[tr], metric="haversine").query(rad[te])[0].min() * 6371.0088
    if (tr & te).any() or closest < 100 or abs(closest - info["min_km"]) > 1e-5:
        raise ValueError("Campaign isolation failed")
    return tr, te, dict(info, haversine_km=float(closest))


def diagnose(outcome, scores, blocks):
    metric, lp = {}, {}
    for name, raw in scores.items():
        metric[name], lp[name] = temporal.scoring(outcome, raw)
    interval = temporal.gain(outcome, lp["lgcp_true"] - lp["xgb_poisson_naive"], blocks)
    auc_x, auc_l = metric["xgb_poisson_naive"]["auc"], metric["lgcp_true"]["auc"]
    return dict(
        events=int(outcome.sum()),
        positive_cells=int((outcome > 0).sum()),
        methods=metric,
        paired_gain_vs_xgb=interval,
        passes=bool(
            auc_l is not None
            and auc_l > auc_x
            and interval
            and interval["effective_blocks"] >= 10
            and interval.get("low") is not None
            and interval["low"] > 0
        ),
    )


def run_cut(grid, cut, counts, entities, edges):
    tr, te, distances = split(grid, cut)
    x, effort = temporal.inputs(grid, cut, terrain=True)
    features = temporal.EXPOSURE + relief.FEATURES
    if set(x.columns) != set(
        features + ["h3_index", "ocean_area_km2", f"log_dcdb_archived_{cut}"]
    ):
        raise ValueError("Undeclared feature")
    if not np.array_equal(x.h3_index, grid.h3_index):
        raise ValueError("Reordered geography")
    y = np.zeros(len(x), dtype=float)
    y[tr] = counts[tr]
    seed = temporal.SEED + cut
    model = ThinnedLGCP(
        ThinnedLGCPConfig(
            hazard_cols=features,
            effort_spec=effort,
            seed=seed,
            n_steps=400,
            prefer_mps=False,
        )
    )
    model.fit(x, y, train_mask=tr, edges=edges)
    model = checkpoint(model, x, f"campaigns_{cut}", OUT / "weights")
    post = model.predict_posterior(x, n_samples=96)
    baselines = fit_predict_baselines(x, y, tr, features, effort, seed=seed)
    scores = {
        k: baselines[k]["pred_true_score"][te]
        for k in ("xgb_poisson_naive", "poisson_glm_naive", "maxent_logistic_naive")
    }
    scores.update(
        lgcp_true=post["expected_true_mean"][te],
        lgcp_observed=post["expected_obs_mean"][te],
    )
    blocks = np.array([h3.cell_to_parent(h, 1) for h in x.h3_index[te]])
    dated = (
        entities[entities.year_sunk.lt(cut)]
        .h3_r4.value_counts()
        .reindex(x.h3_index[te], fill_value=0)
        .to_numpy(dtype=float)
    )
    if (dated > counts[te]).any():
        raise ValueError("More dated records than references")
    return dict(
        cut=cut,
        support=distances,
        training_events=int(y.sum()),
        main=diagnose(counts[te], scores, blocks),
        known_loss=diagnose(dated, scores, blocks),
    )


def run():
    torch.set_num_threads(3)
    before = signature()
    d = pd.read_parquet(temporal.INPUT)
    ent = pd.read_parquet(
        DATA / "prepared_entities.parquet", columns=["h3_r4", "year_sunk", "entity_id"]
    )
    cnt = pd.read_parquet(DATA / "wreck_counts_h3_r4.parquet").set_index("h3_index")
    y = cnt.n_obs_dedup.reindex(d.h3_index, fill_value=0).to_numpy(dtype=float)
    if not ent.entity_id.is_unique or not np.array_equal(
        y, ent.h3_r4.value_counts().reindex(d.h3_index, fill_value=0)
    ):
        raise ValueError("Inconsistent reference population")
    edges = build_h3_edge_index(d.h3_index.tolist())
    result = dict(
        scope="Contemporary geographic transfer, not discovery",
        inputs_sha256=before,
        checks=[run_cut(d, t, y, ent, edges) for t in (2015, 2020)],
    )
    if before != signature():
        raise ValueError("Concurrent model input change")
    atomic(PATH, json.dumps(result, sort_keys=True, indent=2, allow_nan=False).encode())
    print(
        [(c["cut"], c["main"]["events"], c["main"]["passes"]) for c in result["checks"]]
    )


if __name__ == "__main__":
    run()
