"""Cross-tile evaluation with a 160 m halo. No refitting on validation pixels."""

import json
import pickle
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio as rio
import torch
from acquire import POINTS, PRIVATE, WORK, save, sha
from continuity import component, summarize
from features import RADIUS, anchors, cluster, sample
from grid import GRID, METRES, REGIONS, SIZE, mapper, points, secure
from pyproj import Proj
from rasterio.windows import Window
from terrain import radial
from train import Net, froc, score

PAD = 40


def window(file, by_name, directory=GRID):
    basin, col, row = file[:-4].split("_")
    col, row = int(col), int(row)
    cube = np.full((3, SIZE + 2 * PAD, SIZE + 2 * PAD), np.nan, dtype="f4")
    # Each tuple gives neighbour offset, source start, destination start and stripe length.
    dims = [(-1, SIZE - PAD, 0, PAD), (0, 0, PAD, SIZE), (1, 0, PAD + SIZE, PAD)]
    for dc, x, i, w in dims:
        for dr, y, j, h in dims:
            neighbor = f"{basin}_{col + dc}_{row - dr}.tif"
            if neighbor in by_name:
                with rio.open(directory / neighbor) as src:
                    cube[:, j : j + h, i : i + w] = src.read(window=Window(x, y, w, h))
    valid, rc, patches = sample(cube, np.random.default_rng(0))
    own = ((rc >= PAD) & (rc < SIZE + PAD)).all(1)
    mask = valid[PAD:-PAD, PAD:-PAD].copy()
    return (col, row), mask, component(mask), rc[own] - PAD, patches[: len(rc)][own]


def rerank(key, d, area, fold, terrain):
    out = {}
    for kind in ["lrm", "terrain", "ssl", "scratch"]:
        if kind == "terrain":
            file = PRIVATE / f"{key}_terrain.pkl"
            assert sha(file) == terrain[key]["weights_sha256"]
            model = pickle.loads(file.read_bytes())
            logits = model.decision_function(radial(d["x"]))
        elif kind == "lrm":
            logits = d["x"][:, 0, RADIUS, RADIUS].numpy() * 2
        else:
            file = PRIVATE / f"{key}_{kind}.pt"
            assert sha(file) == fold[kind]["training"]["weights_sha256"]
            model = Net()
            model.load_state_dict(
                torch.load(file, map_location="cpu", weights_only=True)["state"]
            )
            logits = score(model, d["x"])
        out[kind], _ = froc(d, logits, area)
        out[kind]["tp_at_100_by_radius"] = {
            r: froc(d, logits, area, r)[0]["curve"][6]["tp"] for r in (35, 75, 150)
        }
        for scenario, keep in [
            ("zero", logits >= 0),
            ("zero_u1", (logits >= 0) & (d["x"][:, 8, RADIUS, RADIUS].numpy() <= 1)),
        ]:
            if keep.any():
                result, _ = froc(
                    {"xy": d["xy"][keep], "chart": d["chart"]}, logits[keep], area
                )
                out[kind][scenario] = [result["full_tp"], result["full_fp"]]
            else:
                out[kind][scenario] = [0, 0]
    return out


def run(evaluator=rerank, output_path=WORK / "seamless.json"):
    secure()
    torch.set_num_threads(3)
    torch.use_deterministic_algorithms(True)
    files = json.loads((PRIVATE / "cells.json").read_text())
    lookup = set(files)
    folds = json.loads((WORK / "folds.json").read_text())
    terrain = json.loads((WORK / "terrain.json").read_text())
    assert (
        sha(POINTS)
        == json.loads((WORK / "benchmark.json").read_text())["points_sha256"]
    )
    df = points()
    report = {}
    seen = set()
    for basin, fold in folds.items():
        entries = [f for f in files if f.startswith(basin + "_")]
        a, coords = anchors(basin, df)
        valid = np.zeros(len(coords), bool)
        parts = {}
        area = 0.0
        xy = []
        chunks = []
        projection = Proj(REGIONS[basin])
        with ThreadPoolExecutor(4) as pool:
            for start in range(0, len(entries), 16):
                batch = entries[start : start + 16]
                for cell, mask, part, rc, patches in pool.map(
                    lambda p: window(p, lookup), batch
                ):
                    parts[cell] = part
                    col, row = cell
                    left = col * SIZE * METRES
                    top = (row + 1) * SIZE * METRES
                    right = left + SIZE * METRES
                    bottom = top - SIZE * METRES
                    lon, lat = mapper(REGIONS[basin], 4326).transform(
                        (left + right) / 2, (bottom + top) / 2
                    )
                    area += (
                        float(mask.sum())
                        * METRES**2
                        / 1e6
                        / projection.get_factors(lon, lat).areal_scale
                    )
                    idx = np.flatnonzero(
                        (coords[:, 0] >= left)
                        & (coords[:, 0] < right)
                        & (coords[:, 1] > bottom)
                        & (coords[:, 1] <= top)
                    )
                    ix = ((coords[idx, 0] - left) // METRES).astype(int)
                    iy = ((top - coords[idx, 1]) // METRES).astype(int)
                    valid[idx] = mask[iy, ix]
                    xy.append(
                        np.column_stack(
                            (
                                left + (rc[:, 1] + 0.5) * METRES,
                                top - (rc[:, 0] + 0.5) * METRES,
                            )
                        )
                    )
                    chunks.append(patches)
        usable = np.flatnonzero(valid)
        usable = usable[cluster(coords[usable])]
        labels = a.iloc[usable]
        ids = set(labels.source + "/" + labels.source_id)
        assert not seen.intersection(ids)
        for other in fold["ssl"]["training"]["train"]:
            assert not ids.intersection(np.load(PRIVATE / f"{other}.npz")["ids"])
        seen.update(ids)
        data = {
            "chart": coords[usable],
            "xy": np.concatenate(xy),
            "x": torch.from_numpy(np.concatenate(chunks)),
        }
        summary = summarize(parts)
        summary.update(km2=area, n=len(usable), proposals=len(data["xy"]))
        print(basin, summary, flush=True)
        summary.update(evaluator(basin, data, area, fold, terrain))
        report[basin] = summary
    save(output_path, report)


if __name__ == "__main__":
    run()
