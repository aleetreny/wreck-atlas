"""Exploratory rotation-invariant terrain baseline using the same withheld regions."""

import json
import pickle

import numpy as np
import torch
from acquire import PRIVATE, WORK, save, sha
from grid import secure
from sklearn.ensemble import HistGradientBoostingClassifier
from train import EXCLUDE, RADIUS, SEED, froc, load, snap


def radial(patches):
    # Ring statistics distinguish local relief from the surrounding texture.
    y, x = np.mgrid[-RADIUS:RADIUS, -RADIUS:RADIUS]
    r = np.hypot(x, y)
    features = []
    for part in patches.split(1024):
        a = part.numpy()
        stats = [a[:, :6, RADIUS, RADIUS]]
        for lo, hi in [(0, 3), (3, 7), (7, 12)]:
            ring = a[:, :6, (lo <= r) & (r < hi)]
            stats.extend([ring.std(-1), ring.mean(-1), ring.min(-1), ring.max(-1)])
        z = a[:, 0]
        weight = np.maximum(0, z - z[:, RADIUS, RADIUS, None, None] * 0.4) * (r < 10)
        weight /= np.maximum(weight.sum((1, 2), keepdims=True), 1e-5)
        xx = (weight * x * x).sum((1, 2))
        yy = (weight * y * y).sum((1, 2))
        xy = (weight * x * y).sum((1, 2))
        stats.append(
            np.column_stack([xx + yy, np.hypot(xx - yy, 2 * xy) / (xx + yy + 0.01)])
        )
        features.append(np.hstack(stats))
    return np.vstack(features)


def run():
    secure()
    torch.set_num_threads(2)
    report = {}
    folds = json.loads((WORK / "folds.json").read_text())
    features = {}
    tests = {}
    for key in folds:
        d = load(key)
        ix, _ = snap(d)
        x = radial(d["x"])
        labels = np.zeros(len(x), int)
        labels[ix] = 1
        keep = (d["distance"] > EXCLUDE) | (labels == 1)
        features[key] = (x[keep], labels[keep])
        tests[key] = (x, {"chart": d["chart"], "xy": d["xy"]})
    for key in [*folds, "all"]:
        train = [b for b in folds if b != key]
        x, y = zip(*(features[b] for b in train))
        model = HistGradientBoostingClassifier(
            max_iter=125,
            max_leaf_nodes=12,
            min_samples_leaf=30,
            l2_regularization=3,
            class_weight="balanced",
            early_stopping=False,
            random_state=SEED,
        )
        model.fit(np.vstack(x), np.concatenate(y))
        path = PRIVATE / f"{key}_terrain.pkl"
        path.write_bytes(pickle.dumps(model, protocol=5))
        if key != "all":
            x, d = tests[key]
            score = model.decision_function(x)
            report[key], _ = froc(d, score, folds[key]["area"])
            report[key]["weights_sha256"] = sha(path)
            print(key, report[key]["curve"][6], flush=True)
    save(WORK / "terrain.json", report)


if __name__ == "__main__":
    run()
