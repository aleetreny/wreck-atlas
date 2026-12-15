"""Build a shuffled, strictly allowlisted supervised tensor file, without training."""

import argparse
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from scipy.spatial import cKDTree

from pipeline.refine.fit import original, train_labels
from pipeline.refine.scan import STEP, TRAIN, sha

from .local import PRIVATE, REFINE, SUPERVISED, frozen, guard, save_summary, windows


def select(data, strength, rng):
    # Per-region subsampling is invariant to the choice of held-out region.
    pos = np.flatnonzero(strength > 0)
    neg = np.flatnonzero(strength < 0)
    rng.shuffle(neg)
    cut = int(0.16 * len(neg))
    random, rest = neg[:cut], neg[cut:]
    # Strong relief at two scales. No fitted predictor, held-out ranks or charts.
    x = data["X"]
    relief = np.maximum(x[rest, 1], 0.58 * x[rest, 2])
    hard = rest[np.argsort(-relief, kind="stable")[: len(rest) // 40]]
    idx = np.r_[pos, random, hard]
    y = np.r_[
        1 + (strength[pos] >= 0.5), np.zeros(len(random)), -np.ones(len(hard))
    ].astype("i1")
    assert len(np.unique(idx)) == len(idx) and np.all(strength[idx[y <= 0]] < 0)
    return idx, y


def prepare(verify=False):
    guard(2**31)
    rng = np.random.default_rng(2743)
    rows = []
    counts = {}
    for k in TRAIN:
        data = frozen(k, features=True)
        ref = original(k)
        assert np.array_equal(ref["xy"], data["xy"][data["base"]])
        strength = train_labels(k, data)
        idx, y = select(data, strength, rng)
        xy = data["xy"][idx]
        # Invert the exact distance weight in refine.fit.train_labels. A matched
        # chart need not be the nearest chart when two peaks compete.
        ratio = (strength[idx[y > 0]] - 0.12) / 0.88
        snap = 20 * np.sqrt(-2 * np.log(np.minimum(ratio, 1)))
        nearest = cKDTree(ref["chart"]).query(xy[y > 0])[0]
        assert (nearest <= snap + 1e-5).all() and snap.max() <= 75 + 1e-5
        counts[k] = {
            "positive": int((y > 0).sum()),
            "random": int((y == 0).sum()),
            "hard": int((y < 0).sum()),
            "reference_count": len(ref["chart"]),
            "nearest_chart_m_p50_p95": np.percentile(nearest, [50, 95]).tolist(),
            "matched_snap_m_p50_p95": np.percentile(snap, [50, 95]).tolist(),
        }
        rows.append((k, xy, y))
        del data, ref, strength
    n = sum(len(y) for _, _, y in rows)
    assert n * 64 * 64 * 4 < 2**31
    order = rng.permutation(n)
    z = np.empty((n, 64, 64), "f4")
    fold = np.empty(n, "u1")
    labels = np.empty(n, "i1")
    start = 0
    for i, (k, xy, y) in enumerate(rows):
        take = order[start : start + len(y)]
        start += len(y)
        fold[take] = i
        labels[take] = y
        for idx, patches in windows(k, xy):
            z[take[idx]] = patches
        print("Prepared training partition", i + 1, flush=True)
    assert np.isfinite(z[:, 32, 32]).all()
    owners = {}
    for code, patch in zip(fold, z, strict=True):
        token = hashlib.sha256(patch).digest()
        assert owners.setdefault(token, code) == code, "Identical patches across folds"
    with NamedTemporaryFile(dir=PRIVATE, delete=False) as dest:
        np.savez_compressed(dest, z=z, res=np.full(n, STEP, "f4"), fold=fold, y=labels)
    if verify:
        try:
            assert sha(Path(dest.name)) == sha(SUPERVISED)
        finally:
            Path(dest.name).unlink()
    else:
        os.replace(dest.name, SUPERVISED)
    with np.load(SUPERVISED, allow_pickle=False) as check:
        assert set(check.files) == {"z", "res", "fold", "y"}
        assert np.array_equal(check["fold"], fold) and np.array_equal(
            check["y"], labels
        )
        assert np.array_equal(check["z"], z, equal_nan=True)
    guard()
    save_summary(
        "supervised.json",
        {
            "rows": n,
            "counts": counts,
            "bytes": SUPERVISED.stat().st_size,
            "sha256": sha(SUPERVISED),
            "refine_sha256": sha(REFINE),
            "seed": 2743,
            "unique_patch_bytes": len(owners),
            "shared_patch_bytes_between_training_folds": 0,
        },
    )
    print("Verified supervised archive", n, "training rows", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    prepare(**vars(parser.parse_args()))
