"""Matched negative-sampling ablation with fixed first-stage predictions."""

import json
import pickle
import sys

import numpy as np
from sklearn.base import clone

from .fit import matrices, predict, train_labels, weights
from .scan import OUT, TRAIN, guard, read, sha


def run(seed):
    guard()
    data = matrices()
    labels = {k: train_labels(k, data[k]) for k in TRAIN}
    meta = read(OUT / f"fit_{seed}.json")
    output = {}
    for group, item in meta.items():
        rand = np.random.default_rng(seed)
        keys = item["train"]
        assert set(keys).isdisjoint(item["test"]) and set(keys) <= set(TRAIN)
        X = np.vstack([data[k]["X"] for k in keys])
        strength = np.concatenate([labels[k] for k in keys])
        pos = np.flatnonzero(strength > 0)
        neg = np.flatnonzero(strength < 0)
        sample = rand.choice(neg, item["sampled"], replace=False)
        unseen = np.setdiff1d(neg, sample)
        random_extra = rand.choice(unseen, item["hard"], replace=False)
        keep = np.r_[sample, random_extra]
        idx = np.r_[pos, keep]
        w = weights(strength, pos, keep)
        w[-len(random_extra) :] = 0.55
        old = OUT / f"{group}_{seed}.pkl"
        assert sha(old) == item["weights"]
        models = [clone(m) for m in pickle.loads(old.read_bytes())[1:]]
        for model in models:
            model.fit(X[idx], strength[idx] > 0, sample_weight=w)
        path = OUT / f"control_{group}_{seed}.pkl"
        path.write_bytes(pickle.dumps(models, protocol=5))
        scores = {}
        for k in item["test"]:
            p = OUT / f"control_{k}_{seed}.npy"
            np.save(p, predict(models, data[k]["X"]))
            scores[k] = sha(p)
        output[group] = {"weights": sha(path), "scores": scores}
        print(group, seed, flush=True)
    (OUT / f"control_{seed}.json").write_text(json.dumps(output))


if __name__ == "__main__":
    run(int(sys.argv[1]))
