"""Replay frozen comparators, verify one-to-one FROC, write aggregate counts only."""

import json
import pickle
import sys
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .fit import FOLDS, matrices, original, predict
from .geography import audit
from .matching import BUDGETS, evaluate, suppress
from .scan import EA, METRICS, OLD, OUT, TRAIN, guard, read, sha

SEEDS = (2743, 10519, 77431)
DEST = Path(__file__).with_name("metrics.json")


def baseline(held, originals):
    if held == "uk":
        return originals[0]["context"], read(EA)["any_measured"]["models"]["context"]
    fold = read(METRICS)["extension"]["folds"][held]
    assert fold["train"] == [k for k in TRAIN if k != held]
    assert fold["test"] == FOLDS[held]
    path = OLD / "evaluation" / (held + "_context.pkl")
    assert sha(path) == fold["context"]["training"]["weights_sha256"]
    models = pickle.loads(path.read_bytes())
    X = np.vstack([np.hstack([d["radial"], d["context"]]) for d in originals])
    return predict(models, X).mean(0), fold["context"]


def predictions(held, data, replay):
    group = held if held in TRAIN else "external"
    all_scores = []
    for seed in SEEDS:
        meta = read(OUT / f"fit_{seed}.json")[group]
        assert meta["train"] == [k for k in TRAIN if k != held]
        assert set(meta["train"]).isdisjoint(FOLDS[held])
        path = OUT / f"{group}_{seed}.pkl"
        assert sha(path) == meta["weights"]
        if replay:
            models = pickle.loads(path.read_bytes())
        parts = []
        for k in FOLDS[held]:
            p = OUT / f"{k}_{seed}.npy"
            assert k in meta["test"] and sha(p) == meta["scores"][k]
            scores = np.load(p)
            if replay:
                assert np.array_equal(scores, predict(models, data[k]["X"]))
            parts.append(scores)
        all_scores.append(np.hstack(parts))
    return np.stack(all_scores)


def summarize(xy, chart, scores, area, detail=False):
    stats = evaluate(xy, chart, scores, area, verify=detail)
    if detail:
        greedy = evaluate(xy, chart, scores, area, optimal=False)
        stats["greedy"] = greedy
        stats["radii"] = {
            str(r): evaluate(xy, chart, scores, area, radius=r, verify=True)["curve"][
                6
            ]["tp"]
            for r in (35, 150)
        }
    return stats


def fold_result(held, data, replay):
    keys = FOLDS[held]
    # Offset only for pooling independent projected coordinate frames.
    parts = [data[k] for k in keys]
    originals = [original(k) for k in keys]
    area = sum(float(d["area"]) for d in parts)
    xy = np.vstack([d["xy"] + [i * 1e8, 0] for i, d in enumerate(parts)])
    chart = np.vstack([d["chart"] + [i * 1e8, 0] for i, d in enumerate(originals)])
    base = np.concatenate([d["base"] for d in parts])
    old, published = baseline(held, originals)
    context = summarize(xy[base], chart, old, area, True)
    greedy = context["greedy"]
    for a, b in zip(greedy["curve"], published["curve"], strict=True):
        assert all(a[k] == b[k] for k in ["budget", "tp", "fp"])
    for k in ["full_tp", "full_fp"]:
        assert greedy[k] == published[k]
    for k in ["tp", "fp"]:
        assert greedy["review100"][k] == published["review100"][k]

    scores = predictions(held, data, replay)
    rank = scores.mean(axis=(0, 1))
    results = {
        "context": context,
        "old_proposals": summarize(xy[base], chart, rank[base], area),
        "dense": summarize(xy, chart, rank, area, True),
    }
    for name, mask, s in [
        ("context_nms", base, old),
        ("old_proposals_nms", base, rank[base]),
        ("scout", slice(None), scores[:, 0].mean(0)),
        ("mined_boost", slice(None), scores[:, 1].mean(0)),
        ("mined_forest", slice(None), scores[:, 2].mean(0)),
        *[(str(seed), slice(None), pred.mean(0)) for seed, pred in zip(SEEDS, scores)],
        ("profiles", slice(None), rank),
    ]:
        sub = xy[mask]
        keep = suppress(sub, s)
        results[name] = summarize(sub[keep], chart, s[keep], area, name == "profiles")
    print(
        held,
        len(chart),
        {k: v["curve"][6]["tp"] for k, v in results.items()},
        "review",
        [results[k]["review100"]["tp"] for k in ["context", "profiles"]],
        flush=True,
    )
    return {
        "km2": area,
        "n": len(chart),
        "pixels": sum(int(p["pixels"]) for p in parts),
        "proposals": len(xy),
        "original": int(base.sum()),
        "models": results,
    }


def pooled(folds, names):
    rows = [folds[k] for k in names]
    total = {
        k: sum(d[k] for d in rows)
        for k in ["km2", "n", "pixels", "proposals", "original"]
    }
    out = {}
    for kind in rows[0]["models"]:
        points = [d["models"][kind] for d in rows]
        item = {}
        for key in ["full_tp", "full_fp"]:
            item[key] = sum(p[key] for p in points)
        item["curve"] = []
        for i, cap in enumerate(BUDGETS):
            tp, fp = [sum(p["curve"][i][k] for p in points) for k in ["tp", "fp"]]
            item["curve"].append(
                {
                    "budget": cap,
                    "tp": tp,
                    "fp": fp,
                    "recall": tp / total["n"],
                    "fp_per_1000": fp * 1000 / total["km2"],
                }
            )
        item["review100"] = {
            k: sum(p["review100"][k] for p in points) for k in ["tp", "fp"]
        }
        if "greedy" in points[0]:
            item["greedy_tp100"] = sum(p["greedy"]["curve"][6]["tp"] for p in points)
            item["greedy_full"] = sum(p["greedy"]["full_tp"] for p in points)
            item["radii"] = {
                r: sum(p["radii"][r] for p in points) for r in ["35", "150"]
            }
        out[kind] = item
    return dict(**total, models=out)


def run(replay=False):
    guard()
    geography = audit()
    data = matrices()
    folds = {k: fold_result(k, data, replay) for k in FOLDS}
    report = {
        "geography": geography,
        "folds": folds,
        "lobo": pooled(folds, TRAIN),
        "extension": pooled(folds, TRAIN + ["australia"]),
        "inputs": {
            "mbes": sha(METRICS),
            "ea": sha(EA),
            "manifest": sha(OLD / "manifest.json"),
            "features": read(OUT / "features.json"),
        },
        "replicas": {str(s): read(OUT / f"fit_{s}.json") for s in SEEDS},
        "versions": {
            k: version(k)
            for k in ("numpy", "scipy", "scikit-learn", "pyproj", "rasterio", "pandas")
        },
    }
    if replay:
        assert report == read(DEST)
    else:
        DEST.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print("LOBO", report["lobo"]["models"]["profiles"]["curve"][6], flush=True)


if __name__ == "__main__":
    run("--verify" in sys.argv)
