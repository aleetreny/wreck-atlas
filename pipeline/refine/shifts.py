"""Post-inference negative control. No shifted point is used by the detector."""

import json
import sys

import numpy as np
import rasterio as rio
from scipy.spatial import cKDTree

from .matching import match, suppress
from .report import DEST, FOLDS, baseline, matrices, original, predictions
from .scan import GRID, OLD, SIZE, STEP, TRAIN, ea_grids, guard, read

TARGET = DEST.with_name("shifts.json")


def admissible(z, rows, cols):
    # Direct integer counts, independent of the float filters in the main scan.
    offset = np.arange(-12, 12)
    result = []
    for start in range(0, len(rows), 1024):
        y = rows[start : start + 1024, None, None] + offset[None, :, None]
        x = cols[start : start + 1024, None, None] + offset[None, None, :]
        patch = np.isfinite(z[y, x])
        result.append((patch.sum((1, 2)) >= 461) & patch[:, 11:14, 11:14].all((1, 2)))
    return np.concatenate(result)


def supported(key, points):
    xy = points.reshape(-1, 2)
    ok = np.zeros(len(xy), bool)
    if key == "uk":
        for _, z, _, left, top in ea_grids():
            x, y = np.floor((xy - [left, top]) / [STEP, -STEP]).astype(int).T
            ix = np.flatnonzero(
                (x >= 0) & (y >= 0) & (x < z.shape[1]) & (y < z.shape[0])
            )
            if len(ix):
                ok[ix] = admissible(
                    np.pad(z, 12, constant_values=np.nan), y[ix] + 12, x[ix] + 12
                )
    else:
        files = set(read(OLD / "extension.json"))
        cx = np.floor(xy[:, 0] / (SIZE * STEP)).astype(int)
        cy = np.ceil(xy[:, 1] / (SIZE * STEP)).astype(int) - 1
        for col, row in sorted(set(zip(cx, cy))):
            f = f"{key}_{col}_{row}.tif"
            if f not in files:
                continue
            sel = np.flatnonzero((cx == col) & (cy == row))
            x = (xy[sel, 0] // STEP).astype(int) - col * SIZE
            y = (((row + 1) * SIZE * STEP - xy[sel, 1]) // STEP).astype(int)
            z = np.full((SIZE + 24, SIZE + 24), np.nan, "f4")
            dims = [(-1, SIZE - 12, 0, 12), (0, 0, 12, SIZE), (1, 0, 12 + SIZE, 12)]
            for dc, a, i, w in dims:
                for dr, b, j, h in dims:
                    name = f"{key}_{col + dc}_{row - dr}.tif"
                    if name in files:
                        with rio.open(GRID / name) as src:
                            z[j : j + h, i : i + w] = src.read(
                                1, window=rio.windows.Window(a, b, w, h)
                            )
            ok[sel] = admissible(z, y + 12, x + 12)
    return ok.reshape(points.shape[:-1])


def count(tree, chart):
    # Reverse the graph, which preserves maximum cardinality.
    links = {i: row for i, row in enumerate(tree.query_ball_point(chart, 75)) if row}
    return int(match(links, len(chart), True)[-1])


def experiment(held, data):
    keys = FOLDS[held]
    refs = [original(k) for k in keys]
    old, _ = baseline(held, refs)
    scores = predictions(held, data, False).mean((0, 1))
    xy = np.vstack([data[k]["xy"] + [j * 1e8, 0] for j, k in enumerate(keys)])
    base = np.concatenate([data[k]["base"] for k in keys])
    keep = suppress(xy, scores)
    cap = int(sum(float(data[k]["area"]) for k in keys) * 100 / 1000)
    grids = {
        "original": xy[base],
        "dense": xy,
        "profiles": xy[keep],
        "context_review": xy[base][np.argsort(-old, kind="stable")[:cap]],
        "profiles_review": xy[keep][np.argsort(-scores[keep], kind="stable")[:cap]],
    }
    trees = {k: cKDTree(v) for k, v in grids.items()}
    angle = np.arange(32) * np.pi / 16
    offsets = np.vstack(
        [[0.0, 0.0], 300 * np.column_stack([np.cos(angle), np.sin(angle)])]
    )
    charts, valid = [], []
    for i, (k, d) in enumerate(zip(keys, refs)):
        points = d["chart"][None] + offsets[:, None]
        valid.append(supported(k, points))
        charts.append(points + [i * 1e8, 0])
    points = np.concatenate(charts, axis=1)
    masks = np.concatenate(valid, axis=1)
    assert masks[0].all()
    rows = []
    for shifted, mask in zip(points[1:], masks[1:]):
        row = [int(mask.sum())]
        for tree in trees.values():
            row += [count(tree, points[0, mask]), count(tree, shifted[mask])]
        rows.append(row)
    return np.array(rows), list(trees)


def totals(rows, names):
    n = int(rows[:, 0].sum())
    result = {"paired": n, "directions": len(rows)}
    for i, name in enumerate(names):
        hits = rows[:, 1 + 2 * i : 3 + 2 * i].sum(0)
        result[name] = {
            "observed": int(hits[0]),
            "shifted": int(hits[1]),
            "observed_fraction": hits[0] / n,
            "shifted_fraction": hits[1] / n,
        }
    return result


def run():
    guard()
    data = matrices()
    rows = {}
    for held in FOLDS:
        rows[held], names = experiment(held, data)
    rows["lobo"] = sum(rows[k] for k in TRAIN)
    result = {k: totals(v, names) for k, v in rows.items()}
    if "--verify" in sys.argv:
        assert read(TARGET) == result
    else:
        TARGET.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(result["lobo"])


if __name__ == "__main__":
    run()
