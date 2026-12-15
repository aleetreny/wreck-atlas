"""Continuous LOBO with a frozen Australian external test. No output coordinates outside PRIVATE."""

import argparse
import json
import pickle
import xml.etree.ElementTree as ET
from collections import defaultdict
from itertools import combinations
from zipfile import ZipFile

import numpy as np
import pandas as pd
import rasterio as rio
import torch
from acquire import POINTS, PRIVATE, RAW, WORK, save, sha
from continuity import summarize
from features import EXCLUDE, RADIUS, TEST_RADIUS, anchors, cluster
from grid import (
    EXT_GRID,
    METRES,
    REGIONS,
    SIZE,
    eligibility,
    inputs,
    mapper,
    points,
    region,
    secure,
)
from pyproj import Proj
from scipy.spatial import cKDTree
from seamless import window
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from terrain import radial
from train import SEED, froc, snap

AU = {"sydney", "fremantle", "victoria"}
MODELS = ("lrm", "terrain", "context")
CACHE = PRIVATE / "evaluation"


def regional():
    """Only the publicly served federal shipwreck layer. Never write its positions to the gallery."""
    with ZipFile(RAW / "auchd.kmz") as archive:
        tree = ET.fromstring(archive.read("shipwreck-location.kml"))
    rows = []
    for mark in tree.findall(".//{*}Placemark"):
        key = mark.find(".//{*}Data[@name='shipwreckId']/{*}value").text
        xy = mark.find("{*}Point/{*}coordinates").text.split(",")
        rows.append((key, float(xy[0]), float(xy[1])))
    df = pd.DataFrame(rows, columns=["source_id", "lon", "lat"])
    if df.source_id.duplicated().any() or df.source_id.isna().any():
        raise ValueError("Invalid shipwreck id")
    return df.assign(source="AUCHD").sort_values("source_id").reset_index(drop=True)


def native_support(au):
    from gallery import charts

    output = {}
    ids = set()
    for path in inputs(True):
        if not path.name.startswith(("depth_", "au_")):
            continue
        with rio.open(path) as src:
            entries = list(charts(src, None, au))
            good = 0
            for point, r, c in entries:
                z = src.read(1, window=rio.windows.Window(c, r, 1, 1), masked=True)
                if z.count() and np.isfinite(z[0, 0]) and -11000 < z[0, 0] < 0:
                    good += 1
                    ids.add(point.source_id)
            output[path.stem] = {"in_extent": len(entries), "measured_center": good}
    return output, ids


def context(patches):
    """Contrast, texture and axial coherence relative to the local seabed. No metadata."""
    y, x = np.mgrid[-RADIUS:RADIUS, -RADIUS:RADIUS].astype("f4")
    r = np.hypot(x, y)
    result = []
    for batch in patches.split(512):
        a = batch.numpy()[:, :6]
        stats = []
        for i, j in [(3, 7), (5, 9)]:
            core = a[:, :, r <= i]
            rim = a[:, :, (r >= j) & (r < 12)]
            scale = rim.std(-1) + 0.015
            stats.extend(
                [
                    (core.mean(-1) - rim.mean(-1)) / scale,
                    core.std(-1) / scale,
                    (core.max(-1) - rim.max(-1)) / scale,
                    (core.min(-1) - rim.min(-1)) / scale,
                ]
            )
        for v in [a[:, 0], a[:, 1], a[:, 2], a[:, 4]]:
            for level in (0.2, 0.6):
                w = np.maximum(v - level * v[:, RADIUS, RADIUS, None, None], 0) * (
                    r < 11
                )
                mass = w.sum((1, 2))
                w /= np.maximum(mass[:, None, None], 1e-6)
                cx, cy = [(w * b).sum((1, 2)) for b in (x, y)]
                xx = (w * x * x).sum((1, 2)) - cx * cx
                yy = (w * y * y).sum((1, 2)) - cy * cy
                xy = (w * x * y).sum((1, 2)) - cx * cy
                trace = xx + yy
                stats.append(
                    np.column_stack(
                        [
                            mass,
                            np.hypot(cx, cy),
                            trace,
                            np.hypot(xx - yy, 2 * xy) / (trace + 0.01),
                            (w * w).sum((1, 2)),
                        ]
                    )
                )
        result.append(np.hstack(stats))
    return np.vstack(result)


def extract(key, files, au, df):
    if key in AU:
        _, observed = native_support(au)
        a = au[au.source_id.isin(observed)]
        coords = np.column_stack(
            mapper(4326, REGIONS[key]).transform(a.lon.values, a.lat.values)
        )
        finite = np.isfinite(coords).all(1)
        a, coords = a[finite].reset_index(drop=True), coords[finite]
    else:
        a, coords = anchors(key, df)
    valid = np.zeros(len(coords), bool)
    projection = Proj(REGIONS[key])
    parts = {}
    area = 0.0
    xy = []
    features = []
    extra = []
    for file in sorted(files):
        (col, row), mask, part, rc, patches = window(file, files, EXT_GRID)
        parts[col, row] = part
        left = col * SIZE * METRES
        top = (row + 1) * SIZE * METRES
        lon, lat = mapper(REGIONS[key], 4326).transform(
            left + SIZE * METRES / 2, top - SIZE * METRES / 2
        )
        area += (
            float(mask.sum())
            * METRES**2
            / 1e6
            / projection.get_factors(lon, lat).areal_scale
        )
        inside = np.flatnonzero(
            (coords[:, 0] >= left)
            & (coords[:, 0] < left + SIZE * METRES)
            & (coords[:, 1] <= top)
            & (coords[:, 1] > top - SIZE * METRES)
        )
        valid[inside] = mask[
            ((top - coords[inside, 1]) // METRES).astype(int),
            ((coords[inside, 0] - left) // METRES).astype(int),
        ]
        if not len(rc):
            continue
        xy.append(
            np.column_stack(
                [left + (rc[:, 1] + 0.5) * METRES, top - (rc[:, 0] + 0.5) * METRES]
            )
        )
        x = torch.from_numpy(patches)
        features.append(radial(x))
        extra.append(context(x))
    usable = np.flatnonzero(valid)
    idx = usable[cluster(coords[usable])]
    ids = (a.iloc[idx].source + "/" + a.iloc[idx].source_id).to_numpy(dtype=str)
    summary = summarize(parts)
    locations = np.concatenate(xy)
    summary.update(
        km2=area, n=len(ids), proposals=len(locations), before_grouping=len(usable)
    )
    print(key, summary, flush=True)
    np.savez(
        CACHE / (key + ".npz"),
        xy=locations,
        chart=coords[idx],
        ids=ids,
        distance=cKDTree(coords).query(locations)[0],
        radial=np.vstack(features),
        context=np.vstack(extra),
    )
    return summary


def surveys():
    contributors = defaultdict(set)
    for path in inputs(True):
        if path.suffix == ".tiff":
            with rio.open(path) as src:
                contributors[region(path, src)].update(eligibility(path).values())
    for a, b in combinations(contributors.values(), 2):
        assert not a.intersection(b)
    return {k: len(v) for k, v in contributors.items()}


def prepare():
    groups = defaultdict(set)
    for f in json.loads((PRIVATE / "extension.json").read_bytes()):
        groups[f.split("_")[0]].add(f)
    assert set(groups) == set(REGIONS)
    au = regional()
    df = points()
    meta = json.loads((WORK / "coverage_ext.json").read_bytes())
    assert meta["points_sha256"] == sha(POINTS) and meta["inputs"] == len(inputs(True))
    summary = {k: extract(k, files, au, df) for k, files in sorted(groups.items())}
    save(
        WORK / "regions_ext.json",
        {
            "regions": summary,
            "auchd": len(au),
            "auchd_sha256": sha(RAW / "auchd.kmz"),
            "blue_distinct_sources": surveys(),
            "coverage_sha256": sha(WORK / "coverage_ext.json"),
            "cache_sha256": {k: sha(CACHE / (k + ".npz")) for k in summary},
        },
    )


def budgeted(d, scores, area, cap=100):
    # Pre-constrain total review volume, never select a threshold using withheld labels.
    n = int(np.floor(area * cap / 1000))
    order = np.argsort(-scores, kind="stable")[:n]
    if not len(order):
        return {"tp": 0, "fp": 0}
    result, _ = froc({"xy": d["xy"][order], "chart": d["chart"]}, scores[order], area)
    return {"tp": result["full_tp"], "fp": result["full_fp"]}


def fit(train, data, context_model):
    X = []
    Y = []
    for key in train:
        v = data[key]
        indices, _ = snap(v, height=v["radial"][:, 0] * 2)
        y = np.zeros(len(v["xy"]), dtype=int)
        y[indices] = 1
        keep = (v["distance"] > EXCLUDE) | (y == 1)
        X.append(design(v, context_model)[keep])
        Y.append(y[keep])
    x, y = np.vstack(X), np.concatenate(Y)
    models = [
        HistGradientBoostingClassifier(
            max_iter=125,
            max_leaf_nodes=12,
            min_samples_leaf=30,
            l2_regularization=3,
            class_weight="balanced",
            early_stopping=False,
            random_state=SEED,
        )
    ]
    if context_model:
        models.append(
            ExtraTreesClassifier(
                n_estimators=180,
                min_samples_leaf=5,
                class_weight="balanced",
                n_jobs=1,
                random_state=SEED,
            )
        )
    return [m.fit(x, y) for m in models], {
        "weak_positive": int(y.sum()),
        "weak_negative": int(len(y) - y.sum()),
    }


def design(d, augmented):
    return np.hstack([d["radial"], d["context"]]) if augmented else d["radial"]


def evaluate(replay=False):
    prior = json.loads((WORK / "extension.json").read_bytes()) if replay else None
    meta = json.loads((WORK / "regions_ext.json").read_bytes())
    assert (
        sha(WORK / "coverage_ext.json") == meta["coverage_sha256"]
        and sha(RAW / "auchd.kmz") == meta["auchd_sha256"]
    )
    regions = meta["regions"]
    data = {}
    positions = {}
    for k in regions:
        p = CACHE / (k + ".npz")
        assert sha(p) == meta["cache_sha256"][k]
        d = data[k] = dict(np.load(p))
        assert len(d["ids"]) == regions[k]["n"]
        assert not cKDTree(d["chart"]).query_pairs(TEST_RADIUS)
        if len(d["ids"]):
            positions[k] = np.column_stack(
                mapper(REGIONS[k], 4978).transform(
                    *d["chart"].T, np.zeros(len(d["ids"]))
                )
            )
    for a, b in combinations(data, 2):
        assert not set(data[a]["ids"]).intersection(data[b]["ids"])
    minimum = min(
        cKDTree(positions[a]).query(positions[b])[0].min()
        for a, b in combinations(positions, 2)
    )
    assert minimum > 1000
    # Australian zones have separate projections. Reserve the whole country together.
    # Keep grids disjoint when pooling the official reference sets.
    folds = {}
    others = sorted(set(regions) - AU)
    for key in [*others, "australia"]:
        train = [b for b in others if b != key]
        test = sorted(AU) if key == "australia" else [key]
        assert not set(train) & set(test)
        area = sum(regions[k]["km2"] for k in test)
        # Separate coordinate spaces without changing distances within any one grid.
        d = {
            name: np.concatenate(
                [data[b][name] + [i * 1e8, 0] for i, b in enumerate(test)]
            )
            for name in ("chart", "xy")
        }
        assert len(d["chart"])
        fold = {
            "train": train,
            "test": test,
            "km2": area,
            "n": len(d["chart"]),
            "proposals": len(d["xy"]),
        }
        for kind in MODELS:
            training = {}
            if kind == "lrm":
                ranks = np.concatenate([data[b]["radial"][:, 0] * 2 for b in test])
            else:
                augmented = kind == "context"
                file = CACHE / (key + "_" + kind + ".pkl")
                if replay:
                    training = prior["folds"][key][kind]["training"]
                    assert sha(file) == training["weights_sha256"]
                else:
                    model, training = fit(train, data, augmented)
                    file.write_bytes(pickle.dumps(model, protocol=5))
                    training["weights_sha256"] = sha(file)
                model = pickle.loads(file.read_bytes())
                x = np.vstack([design(data[b], augmented) for b in test])
                ranks = np.mean([m.predict_proba(x)[:, 1] for m in model], axis=0)
            assert np.isfinite(ranks).all()
            result, _ = froc(d, ranks, area)
            result["training"] = training
            result["review100"] = budgeted(d, ranks, area)
            result["sensitivity"] = {
                str(r): froc(d, ranks, area, r)[0]["curve"][6]["tp"] for r in (35, 150)
            }
            fold[kind] = result
        print(key, fold["n"], [fold[m]["curve"][6]["tp"] for m in MODELS], flush=True)
        folds[key] = fold
    result = {
        "min_chord_km": float(minimum / 1000),
        "folds": folds,
        "meta_sha256": sha(WORK / "regions_ext.json"),
    }
    if replay:
        assert prior == result
    else:
        save(WORK / "extension.json", result)


if __name__ == "__main__":
    secure()
    torch.set_num_threads(1)
    CACHE.mkdir(exist_ok=True)
    args = argparse.ArgumentParser()
    args.add_argument("--evaluate", action="store_true")
    if not args.parse_args().evaluate:
        prepare()
    evaluate()
