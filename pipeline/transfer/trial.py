"""Run a locked single-region inference or fully reproduce it from original inputs."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from pipeline.refine.matching import evaluate
from pipeline.refine.profiles import mask_and_relief

from .audit import positions, references
from .common import (
    HERE,
    LOCK,
    MANIFEST,
    PRIVATE,
    RAW,
    WORK,
    guard,
    read,
    save_once,
    sha,
)
from .fetch import check, eligible
from .surface import (
    PAD,
    SIZE,
    SPAN,
    STEP,
    Components,
    blocks,
    make_grid,
    separation,
    windows,
)

AGGREGATE = HERE / "metrics.json"
PREDICTIONS = PRIVATE / "scores.npz"


def lookup(key, xy, components, labels):
    col, row = key
    left, top = col * SPAN, (row + 1) * SPAN
    inside = np.flatnonzero(
        (xy[:, 0] >= left)
        & (xy[:, 0] < left + SPAN)
        & (xy[:, 1] <= top)
        & (xy[:, 1] > top - SPAN)
    )
    y = ((top - xy[inside, 1]) // STEP).astype(int)
    x = ((xy[inside, 0] - left) // STEP).astype(int)
    labels[inside] = components[y, x]


def extract(keys, scratch, survey_only):
    charts, locations = positions()
    ref_labels = np.zeros(len(charts), int)
    connected = Components()
    coords, classes, base, X, legacy = [], [], [], [], []
    if not survey_only:
        from .score import features
    for key, z, factor in windows(keys, scratch):
        mask = mask_and_relief(z)[0][PAD:-PAD, PAD:-PAD]
        labels = connected.add(key, mask, factor)
        lookup(key, locations, labels, ref_labels)
        if survey_only:
            continue
        part = features(z, mask)
        if part is None:
            continue
        y, x, original, descriptors, old = part
        col, row = key
        coords.append(
            np.column_stack(
                (col * SPAN + (x + 0.5) * STEP, (row + 1) * SPAN - (y + 0.5) * STEP)
            )
        )
        classes.append(labels[y, x])
        base.append(original)
        X.append(descriptors)
        if old is not None:
            legacy.append(old)
    membership, summary = connected.finish()
    chart, chart_mask, details = references(charts, locations, ref_labels, membership)
    summary.update(details, largest_references=int(chart_mask.sum()))
    if survey_only:
        return summary, None
    xy = np.vstack(coords)
    assert len(xy) == len(np.unique(xy, axis=0))
    return summary, (
        chart,
        chart_mask,
        xy,
        membership[np.concatenate(classes)],
        np.vstack(X),
        np.concatenate(base),
        np.vstack(legacy),
    )


def metrics(xy, chart, scores, area):
    # Freeze the actual review list first. No test labels enter its ordering.
    n = min(len(scores), int(area * 100 / 1000))
    top = np.argsort(-scores, kind="stable")[:n]
    if not len(chart):
        return {
            "n": 0,
            "review100": {"reviews": n, "tp": 0, "fp": n, "recall": None},
            "curve": None,
        }
    stats = evaluate(xy, chart, scores, area, verify=True)
    stats["review100"].update(
        reviews=n,
        recall=stats["review100"]["tp"] / len(chart),
        fp_per_1000=stats["review100"]["fp"] * 1000 / area,
    )
    stats["sensitivity"] = {}
    for r in (35, 75, 150):
        fixed = evaluate(xy[top], chart, scores[top], area, radius=r, verify=True)
        if r == 75:
            assert fixed["full_tp"] == stats["review100"]["tp"]
        else:
            curve = evaluate(xy, chart, scores, area, radius=r, verify=True)["curve"]
            stats["sensitivity"][str(r)] = {
                "review100_tp": fixed["full_tp"],
                "froc100_tp": next(v["tp"] for v in curve if v["budget"] == 100),
            }
    return stats


def infer(summary, arrays, verify):
    from .score import score

    chart, chart_mask, xy, mask, X, base, legacy = arrays
    models = score(xy, X, base, legacy)
    private = {"xy": xy, "largest": mask, "chart": chart, "chart_largest": chart_mask}
    result = {"proposals": len(xy), "whole": {}, "largest": {}}
    for name, (keep, scores) in models.items():
        private[name + "_keep"] = keep
        private[name + "_score"] = scores
        sel = mask[keep]
        result["whole"][name] = metrics(xy[keep], chart, scores, summary["km2"])
        result["largest"][name] = metrics(
            xy[keep][sel], chart[chart_mask], scores[sel], summary["largest_km2"]
        )
    if not verify and not PREDICTIONS.exists():
        with PREDICTIONS.open("xb") as f:
            np.savez(f, **private)
    with np.load(PREDICTIONS) as cached:
        assert set(cached.files) == private.keys()
        for key, values in private.items():
            assert np.array_equal(cached[key], values)
    return result


def run(verify=False, survey_only=False):
    guard()
    if verify:
        assert PREDICTIONS.exists() and AGGREGATE.exists()
    allowed = check()
    cells = blocks(allowed)
    gap = separation(cells)
    _, old, new = eligible(read(MANIFEST)["eligible_pixels"])
    peak_bytes = sum(
        f.stat().st_size
        for root in (RAW, WORK, PRIVATE, HERE)
        for f in root.rglob("*")
        if f.is_file()
    ) + len(cells) * (SIZE**2 * 4 + 256)
    assert peak_bytes < 5.5 * 2**30
    with TemporaryDirectory(dir=PRIVATE) as tmp:
        keys, measured = make_grid(cells, allowed, Path(tmp))
        print(
            "Grid built", len(keys), "blocks", measured, "measured pixels", flush=True
        )
        surface, values = extract(keys, Path(tmp), survey_only)
    surface.update(
        blocks=len(keys),
        measured=measured,
        gap_km=gap,
        prior_prefixes=old,
        new_prefixes=new,
    )
    print(
        "Evaluable area, largest component, references",
        round(surface["km2"], 2),
        round(surface["largest_km2"], 2),
        surface["references"],
        flush=True,
    )
    save_once(WORK / "coverage.json", surface)
    if not survey_only:
        freeze = read(HERE / "before_inference.json")
        assert surface == freeze["coverage"]
        assert all(sha(Path(p)) == digest for p, digest in freeze["sha256"].items())
    if survey_only:
        return
    result = infer(surface, values, verify)
    result.update(
        coverage=surface,
        before_inference_sha256=sha(HERE / "before_inference.json"),
        lock_sha256=sha(LOCK),
        inputs_sha256=sha(MANIFEST),
        predictions_sha256=sha(PREDICTIONS),
    )
    guard()
    save_once(AGGREGATE, result)
    print("Reproduced" if verify else "Completed", sha(AGGREGATE), flush=True)


if __name__ == "__main__":
    run(survey_only="--coverage" in sys.argv)
