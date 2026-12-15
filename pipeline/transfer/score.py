"""Chart-free extraction and frozen scoring on the shared seabed."""

import pickle

import numpy as np
import torch
from extension import context
from features import sample
from terrain import radial

from pipeline.refine.fit import predict
from pipeline.refine.matching import suppress
from pipeline.refine.profiles import PAD, scan
from pipeline.refine.report import SEEDS
from pipeline.refine.scan import METRICS, OLD, OUT, TRAIN

from .audit import REFINE
from .common import read, sha


def features(z, mask):
    n, part = scan(z)
    assert n == mask.sum()
    if part is None:
        return
    y, x, base, X = part
    assert mask[y, x].all()
    # The historical descriptors read only channels 0:6, all derived from
    # elevation. Other bands in the generic patch function are discarded.
    legacy = None
    if base.any():
        cube = np.full((3, *z.shape), np.nan, dtype="f4")
        cube[0] = z
        valid, rc, patches = sample(cube, np.random.default_rng(0))
        assert np.array_equal(mask, valid[PAD:-PAD, PAD:-PAD])
        own = ((rc >= PAD) & (rc < len(z) - PAD)).all(axis=1)
        assert np.array_equal(rc[own] - PAD, np.column_stack((y[base], x[base])))
        batch = torch.from_numpy(patches[: len(rc)][own])
        legacy = np.hstack([radial(batch), context(batch)])
    return y, x, base, X, legacy


def score(xy, X, base, legacy):
    metrics = read(REFINE)
    scores = []
    for seed in SEEDS:
        info = metrics["replicas"][str(seed)]["external"]
        path = OUT / f"external_{seed}.pkl"
        assert info["train"] == TRAIN and sha(path) == info["weights"]
        models = pickle.loads(path.read_bytes())
        assert len(models) == 3 and models[-1].n_jobs == 1
        scores.append(predict(models, X))
    rank = np.stack(scores).mean((0, 1))
    assert np.isfinite(rank).all()
    keep = suppress(xy, rank)
    old = read(METRICS)["extension"]["folds"]["australia"]
    path = OLD / "evaluation/australia_context.pkl"
    assert (
        old["train"] == TRAIN
        and sha(path) == old["context"]["training"]["weights_sha256"]
    )
    baseline = pickle.loads(path.read_bytes())
    assert len(baseline) == 2 and baseline[-1].n_jobs == 1
    assert len(legacy) == base.sum()
    context_rank = predict(baseline, legacy).mean(0)
    assert np.isfinite(context_rank).all()
    return {"profiles": (keep, rank[keep]), "context": (base, context_rank)}
