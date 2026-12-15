"""Train on other regions only. Stored predictions are restricted and uncalibrated."""

import json
import pickle
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier

from .scan import AU, EPSG, METRICS, OLD, OUT, TRAIN, guard, read, sha

SEED = 2743
POINTS = Path("data/interim/public_points.parquet")
UK_CACHE = Path("data/restricted/uk_survey/any_measured.npz")
FOLDS = {k: [k] for k in TRAIN} | {"australia": AU, "uk": ["uk"]}


def original(k):
    path = OLD / "evaluation" / (k + ".npz")
    if k == "uk":
        path = UK_CACHE
        assert (
            sha(path)
            == "23046d1ac30e4f0a36354ed074842905cb4879d3866dded1c6fda9794c3e93c6"
        )
    else:
        assert sha(path) == read(METRICS)["regions_ext"]["cache_sha256"][k]
    return dict(np.load(path))


def matrices():
    data = {}
    pins = read(OUT / "features.json")
    for k in EPSG:
        path = OUT / (k + ".npz")
        assert sha(path) == pins[k]
        data[k] = dict(np.load(path))
        d = original(k)
        assert np.array_equal(data[k]["xy"][data[k]["base"]], d["xy"])
    return data


def train_labels(k, data):
    assert k in TRAIN
    ref = original(k)
    assert sha(POINTS) == read(METRICS)["coverage_ext"]["points_sha256"]
    points = pd.read_parquet(POINTS)
    sources = ["INFOMAR", "UKHO"] if k == "ireland" else ["ENC", "AWOIS", "UKHO"]
    points = points[points.source.isin(sources)]
    to_grid = Transformer.from_crs(4326, EPSG[k], always_xy=True)
    catalogue = np.column_stack(to_grid.transform(points.lon.values, points.lat.values))
    xy = data["xy"]
    distance = cKDTree(catalogue[np.isfinite(catalogue).all(1)]).query(xy)[0]
    assert np.allclose(distance[data["base"]], ref["distance"], rtol=0, atol=0.001)
    # Match only the training references. Prefer nearby, prominent relief.
    tree = cKDTree(xy)
    height = data["X"][:, 2].clip(0, 8)
    edges = []
    for j, center in enumerate(ref["chart"]):
        for i in tree.query_ball_point(center, 75):
            delta = np.linalg.norm(xy[i] - center)
            edges.append((delta - 12 * np.log1p(height[i]), i, j, delta))
    strength = np.zeros(len(xy))
    strength[distance > 500] = -1
    taken = set()
    for _, i, j, delta in sorted(edges):
        if j not in taken and strength[i] == 0:
            taken.add(j)
            strength[i] = 0.12 + 0.88 * np.exp(-0.5 * (delta / 20) ** 2)
    return strength


def booster(seed):
    return HistGradientBoostingClassifier(
        max_iter=105,
        learning_rate=0.08,
        max_leaf_nodes=10,
        min_samples_leaf=25,
        max_features=0.7,
        l2_regularization=4.0,
        early_stopping=False,
        random_state=seed,
    )


def weights(strength, positives, negatives):
    w = strength[positives]
    return np.r_[w * (0.25 * len(negatives) / w.sum()), np.ones(len(negatives))]


def train(X, strength, seed):
    rand = np.random.default_rng(seed)
    pos = np.flatnonzero(strength > 0)
    neg = np.flatnonzero(strength < 0)
    sample = rand.choice(neg, min(42000, len(neg)), replace=False)
    idx = np.r_[pos, sample]
    scout = booster(seed).fit(
        X[idx], strength[idx] > 0, sample_weight=weights(strength, pos, sample)
    )
    unseen = np.setdiff1d(neg, sample)
    # Mine fresh high scoring unlabelled peaks only among training regions.
    ranks = np.concatenate(
        [scout.decision_function(X[v]) for v in np.array_split(unseen, 8)]
    )
    hard = unseen[np.argsort(-ranks, kind="stable")[: len(unseen) // 40]]
    keep = np.r_[sample, hard]
    idx = np.r_[pos, keep]
    w = weights(strength, pos, keep)
    # Avoid making the training corpus predominantly difficult negatives.
    w[-len(hard) :] = 0.55
    second = booster(seed + 1)
    forest = ExtraTreesClassifier(
        n_estimators=180,
        max_features="sqrt",
        min_samples_leaf=3,
        n_jobs=1,
        random_state=seed,
    )
    for model in (second, forest):
        model.fit(X[idx], strength[idx] > 0, sample_weight=w)
    return [scout, second, forest], {
        "positive": len(pos),
        "negative_pool": len(neg),
        "sampled": len(sample),
        "hard": len(hard),
    }


def predict(models, X):
    return np.stack([m.predict_proba(X)[:, 1] for m in models])


def run(seed=SEED):
    guard()
    data = matrices()
    fold_stats = {}
    # Precompute labelled rows for supervised regions. No model receives any
    # rows from its test fold. No external region supplies any training data.
    labels = {k: train_labels(k, data[k]) for k in TRAIN}
    start = monotonic()
    for held in TRAIN + ["external"]:
        train_keys = [k for k in TRAIN if k != held]
        tests = [held] if held in TRAIN else AU + ["uk"]
        assert set(train_keys).isdisjoint(tests)
        X = np.vstack([data[k]["X"] for k in train_keys])
        y = np.concatenate([labels[k] for k in train_keys])
        models, counts = train(X, y, seed)
        path = OUT / f"{held}_{seed}.pkl"
        path.write_bytes(pickle.dumps(models, protocol=5))
        models = pickle.loads(path.read_bytes())
        stats = dict(
            train=train_keys, test=tests, **counts, weights=sha(path), scores={}
        )
        for k in tests:
            pred = predict(models, data[k]["X"])
            assert np.isfinite(pred).all()
            p = OUT / f"{k}_{seed}.npy"
            np.save(p, pred)
            stats["scores"][k] = sha(p)
        fold_stats[held] = stats
        print(held, counts, round(monotonic() - start, 1), flush=True)
    (OUT / f"fit_{seed}.json").write_text(json.dumps(fold_stats))


if __name__ == "__main__":
    import sys

    run(int(sys.argv[1]) if len(sys.argv) > 1 else SEED)
