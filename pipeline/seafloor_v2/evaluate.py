"""CPU-only inference. Reproduce all historical rows and compare on identical support."""

import argparse
import pickle
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.stats import rankdata

from pipeline.refine.fit import FOLDS, original, predict
from pipeline.refine.matching import evaluate, suppress
from pipeline.refine.profiles import PAD, scan
from pipeline.refine.report import SEEDS, pooled, predictions
from pipeline.refine.scan import OUT, TRAIN, read, sha

from .data import check_raster
from .local import (
    PRIVATE,
    REFINE,
    REFINE_SHA,
    SPAN,
    STEP,
    SUPERVISED,
    TRANSFER,
    WORK,
    extract,
    frozen,
    guard,
    save_summary,
    windows,
)
from .model import VERSION, Detector, physical


def load_weights():
    path = WORK / "detectors.pt"
    fit = read(WORK / "fit.json")
    ssl = read(WORK / "ssl.json")
    assert sha(path) == fit["weights_sha256"]
    bundle = torch.load(path, map_location="cpu", weights_only=True)
    cfg = bundle["config"]
    assert all(fit[k] == v for k, v in cfg.items())
    assert cfg["kind"] == "fit" and cfg["version"] == bundle["version"] == VERSION
    assert (
        cfg["input_sha256"]
        == sha(SUPERVISED)
        == read(WORK / "supervised.json")["sha256"]
    )
    assert (
        cfg["encoder_sha256"] == ssl["weights_sha256"]
        and cfg["ssl_steps"] == ssl["step"] > 0
    )
    assert bundle["step"] == fit["step"] > 0 and fit["folds"] == 6
    arms = ["ssl", "scratch"] if cfg["scratch"] else ["ssl"]
    assert set(bundle["models"]) == {f"{arm}_{i}" for arm in arms for i in range(6)}
    return bundle


class Scorer:
    """Batch callable for local 4 m proposal crops, never given reference coordinates."""

    def __init__(self, bundle, held, batch=96):
        if held not in TRAIN + ["external"] or batch <= 0:
            raise ValueError("Unknown fold or invalid batch")
        self.held = held
        index = TRAIN.index(held) if held in TRAIN else 5
        self.batch = batch
        self.models = {}
        for arm in ["ssl", "scratch"] if bundle["config"]["scratch"] else ["ssl"]:
            net = Detector()
            net.load_state_dict(bundle["models"][f"{arm}_{index}"])
            self.models[arm] = net.eval().to(memory_format=torch.channels_last)

    @torch.inference_mode()
    def __call__(self, z):
        r = np.full(len(z), STEP, "f4")
        check_raster(z, r, False)
        scores = {arm: np.empty(len(z), dtype="f4") for arm in self.models}
        for i in range(0, len(z), self.batch):
            sl = slice(i, i + self.batch)
            x = physical(
                torch.from_numpy(np.ascontiguousarray(z[sl])), torch.from_numpy(r[sl])
            )
            for arm, net in self.models.items():
                scores[arm][sl] = net(x).numpy()
        assert all(np.isfinite(v).all() for v in scores.values())
        return scores


def ensemble(profiles, neural):
    """Predeclared geometric fusion of empirical upper-tail ranks, ties averaged."""
    return -(2 * np.log(rankdata(-profiles)) + np.log(rankdata(-neural))) / 3


def profile_scores(X, held):
    """All nine frozen profile models on the unfiltered proposals of a new survey."""
    if held not in TRAIN + ["external"] or X.ndim != 2 or X.shape[1] != 311:
        raise ValueError("Unknown fold or incomplete physical descriptors")
    if not __debug__ or sha(REFINE) != REFINE_SHA:
        raise RuntimeError("Require pinned model manifest and active checks")
    if not len(X):
        return np.empty(0, dtype=float)
    parts = []
    for seed in SEEDS:
        path = OUT / f"{held}_{seed}.pkl"
        pin = read(REFINE)["replicas"][str(seed)][held]
        assert pin["train"] == [k for k in TRAIN if k != held]
        assert sha(path) == pin["weights"]
        models = pickle.loads(path.read_bytes())
        assert len(models) == 3 and models[-1].n_jobs == 1
        parts.append(predict(models, X))
    return np.stack(parts).mean((0, 1))


def _review(stats, n, area):
    review = stats["review100"]
    review.update(
        reviews=review["tp"] + review["fp"],
        recall=review["tp"] / n,
        fp_per_1000=review["fp"] * 1000 / area,
    )


def _stats(xy, chart, score, area):
    if len(chart) == 0:
        return {"curve": None, "review100": None, "full_tp": None, "full_fp": None}
    stats = evaluate(xy, chart, score, area, verify=True)
    _review(stats, len(chart), area)
    stats["radii"] = {}
    stats["review_radii"] = {}
    for radius in (35, 150):
        alt = evaluate(xy, chart, score, area, radius=radius, verify=True)
        stats["radii"][str(radius)] = alt["curve"][6]["tp"]
        stats["review_radii"][str(radius)] = alt["review100"]["tp"]
    return stats


def summarize(xy, chart, area, scores, largest=None):
    """In-memory score arrays are inputs. Return only aggregate measures."""
    if (
        area <= 0
        or not np.isfinite(area)
        or xy.shape != (len(xy), 2)
        or chart.shape != (len(chart), 2)
        or not np.isfinite(xy).all()
        or not np.isfinite(chart).all()
        or not scores
    ):
        raise ValueError("Invalid support")
    if not set(scores) <= {"profiles", "ssl", "scratch"}:
        raise ValueError("Unknown scoring method")
    if not all(v.shape == (len(xy),) and np.isfinite(v).all() for v in scores.values()):
        raise ValueError("Scores must cover every proposal")
    scores = dict(scores)
    if "ssl" in scores and "profiles" in scores:
        scores["ensemble"] = ensemble(scores["profiles"], scores["ssl"])
    result = {"km2": area, "n": len(chart), "proposals": len(xy), "models": {}}
    if largest is not None:
        sub, refs, km2 = largest
        result["largest"] = {
            "km2": km2,
            "n": int(refs.sum()),
            "proposals": int(sub.sum()),
            "models": {},
        }
    for arm, pred in scores.items():
        keep = suppress(xy, pred, radius=60)
        result["models"][arm] = _stats(xy[keep], chart, pred[keep], area)
        if largest is not None:
            sel = keep & sub
            result["largest"]["models"][arm] = _stats(
                xy[sel], chart[refs], pred[sel], km2
            )
    return result


def compare(stats, old, florida=False):
    for a, b in zip(stats["curve"], old["curve"], strict=True):
        assert all(a[k] == b[k] for k in ("budget", "tp", "fp"))
    for k in ("tp", "fp"):
        assert stats["review100"][k] == old["review100"][k]
        assert stats["full_" + k] == old["full_" + k]
    for r in ("35", "150"):
        if florida:
            assert stats["radii"][r] == old["sensitivity"][r]["froc100_tp"]
            assert stats["review_radii"][r] == old["sensitivity"][r]["review100_tp"]
        else:
            assert stats["radii"][r] == old["radii"][r]


def score_batches(scorer, batches, n):
    checked = np.zeros(n, bool)
    values = {k: np.empty(n, "f4") for k in scorer.models} if scorer else {}
    for idx, crops in batches:
        assert len(idx) == len(crops) and not checked[idx].any()
        checked[idx] = True
        if scorer is not None and len(crops):
            for arm, pred in scorer(crops).items():
                values[arm][idx] = pred
    assert checked.all()
    return values


def region(held, scorer, check_grids):
    assert scorer is None or scorer.held == (held if held in TRAIN else "external")
    keys = FOLDS[held]
    data = {k: frozen(k) for k in keys}
    old = read(REFINE)
    scores = {}
    # Offset only for separate Australian coordinate frames, as in refine.report.
    coords, refs = [], []
    area = sum(float(data[k]["area"]) for k in keys)
    for i, k in enumerate(keys):
        d = data[k]
        ref = original(k)
        assert np.array_equal(d["xy"][d["base"]], ref["xy"])
        coords.append(d["xy"] + [i * 1e8, 0])
        refs.append(ref["chart"] + [i * 1e8, 0])
        if scorer or check_grids:
            local = score_batches(scorer, windows(k, d["xy"]), len(d["xy"]))
            for name, values in local.items():
                scores.setdefault(name, []).append(values)
    for seed in SEEDS:
        assert read(OUT / f"fit_{seed}.json") == old["replicas"][str(seed)]
    arrays = {k: np.concatenate(v) for k, v in scores.items()}
    arrays["profiles"] = predictions(held, data, False).mean(axis=(0, 1))
    result = summarize(np.vstack(coords), np.vstack(refs), area, arrays)
    result["pixels"] = sum(int(d["pixels"]) for d in data.values())
    result["original"] = sum(int(d["base"].sum()) for d in data.values())
    historical = old["folds"][held]
    for field in ("km2", "n", "proposals", "pixels", "original"):
        assert result[field] == historical[field]
    compare(result["models"]["profiles"], historical["models"]["profiles"])
    return result


def florida(scorer):
    assert scorer is None or scorer.held == "external"
    # These legacy modules import their siblings by basename.
    legacy = str(Path("pipeline/mbes").resolve())
    if legacy not in sys.path:
        sys.path.append(legacy)
    from pipeline.transfer.common import MANIFEST, RAW
    from pipeline.transfer.common import PRIVATE as PRIOR_PRIVATE
    from pipeline.transfer.fetch import eligible
    from pipeline.transfer.surface import blocks, make_grid
    from pipeline.transfer.surface import windows as transfer_windows

    old = read(TRANSFER)
    cov = old["coverage"]
    assert (
        cov["shared_reference_keys"] == 0 and cov["negative_veto_min_projected_m"] > 500
    )
    cache = PRIOR_PRIVATE / "scores.npz"
    assert (
        sha(cache) == old["predictions_sha256"]
        and sha(MANIFEST) == old["inputs_sha256"]
    )
    with np.load(cache, allow_pickle=False) as f:
        locked = dict(f)
    manifest = read(MANIFEST)
    for name, rec in manifest["files"].items():
        assert sha(RAW / name) == rec["sha256"]
    allowed = eligible(manifest["eligible_pixels"])[0]
    cells = blocks(allowed)
    # Frozen cache contains only post-NMS scores. Rebuild all raw scores so that the
    # neural arm and fusion get the original support rather than a baseline shortlist.
    guard(len(cells) * (1536**2 * 4 + 1024))
    xy = locked["xy"]
    assert len(xy) == old["proposals"] and len(locked["chart"]) == cov["references"]
    matrices = []
    with TemporaryDirectory(dir=PRIVATE) as tmp:
        keys, measured = make_grid(cells, allowed, Path(tmp))
        assert len(keys) == cov["blocks"] and measured == cov["measured"]

        def batches():
            start = pixels = 0
            area = 0.0
            for (col, row), z, factor in transfer_windows(keys, Path(tmp)):
                n, part = scan(z)
                pixels += n
                area += n * factor
                if part is None:
                    continue
                y, x, _, X = part
                left, top = col * SPAN, (row + 1) * SPAN
                idx = np.arange(start, start + len(y))
                coords = np.column_stack(
                    (left + (x + 0.5) * STEP, top - (y + 0.5) * STEP)
                )
                assert np.array_equal(xy[idx], coords)
                matrices.append(X)
                yield idx, extract(z, coords, left, top, PAD)
                start += len(y)
            assert (
                start == len(xy)
                and pixels == cov["pixels"]
                and abs(area - cov["km2"]) < 1e-6
            )

        scores = score_batches(scorer, batches(), len(xy))
    X = np.vstack(matrices)
    matrices.clear()
    rank = profile_scores(X, "external")
    keep = suppress(xy, rank)
    assert np.array_equal(keep, locked["profiles_keep"])
    assert np.array_equal(rank[keep], locked["profiles_score"])
    scores["profiles"] = rank
    result = summarize(
        xy,
        locked["chart"],
        cov["km2"],
        scores,
        (locked["largest"], locked["chart_largest"], cov["largest_km2"]),
    )
    compare(result["models"]["profiles"], old["whole"]["profiles"], True)
    compare(result["largest"]["models"]["profiles"], old["largest"]["profiles"], True)
    return result


def run(baseline_only=False, check_grids=False, batch=96):
    guard()
    torch.set_num_threads(2)
    bundle = None if baseline_only else load_weights()
    external = Scorer(bundle, "external", batch) if bundle else None
    folds = {}
    for held in FOLDS:
        scorer = Scorer(bundle, held, batch) if bundle and held in TRAIN else external
        folds[held] = region(held, scorer, check_grids)
        print("Verified benchmark region", held, flush=True)
    lobo = pooled(folds, TRAIN)
    for method, stats in lobo["models"].items():
        for key in ("radii", "review_radii"):
            stats[key] = {
                r: sum(folds[k]["models"][method][key][r] for k in TRAIN)
                for r in ("35", "150")
            }
        _review(stats, lobo["n"], lobo["km2"])
    baseline = lobo["models"]["profiles"]
    assert lobo["n"] == 1242 and baseline["curve"][6]["tp"] == 237
    assert baseline["curve"][6]["fp"] == 598 and baseline["review100"]["tp"] == 174
    report = {
        "folds": folds,
        "lobo": lobo,
        "florida": florida(external),
        "refine_sha256": sha(REFINE),
        "transfer_sha256": sha(TRANSFER),
        "weights_sha256": sha(WORK / "detectors.pt") if bundle else None,
        "supervised_sha256": sha(SUPERVISED),
        "model_version": VERSION,
        "batch": batch,
        "weak_references": True,
        "academic_human_gold_certified": "pending_human_review",
    }
    if bundle:
        report.update(steps=bundle["step"], config=bundle["config"])
    guard()
    save_summary("baseline.json" if baseline_only else "metrics.json", report)
    print(
        "Verified historical curves, including Florida. Aggregate report written.",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--check-grids", action="store_true")
    parser.add_argument("--batch", type=int, default=96)
    run(**vars(parser.parse_args()))
