"""One external EA campaign. Frozen inference only. No derived positions in reports."""

import argparse
import os
import pickle
import subprocess
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pyproj
import rasterio as rio
import torch
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject
from scipy import ndimage
from scipy.spatial import cKDTree

from pipeline.uk_survey import survey
from pipeline.uk_survey.ea import HERE, MBES, approved, read, require

# isort: split

from acquire import PRIVATE, save, sha
from continuity import component, summarize
from extension import context
from features import CHANNELS, RADIUS, SIDE, TEST_RADIUS, cluster, sample
from grid import METRES, REGIONS, SIZE, mapper
from seamless import PAD
from terrain import radial
from train import Net, froc, score

from pipeline import ssl_probe

OUT = Path("data/restricted/uk_survey")
REPORT = HERE / "external_metrics.json"
TRAIN = ["atlantic", "gulf", "ireland", "lakes", "pacific"]
SSL = sorted(TRAIN + ["fremantle", "sydney"])
WEIGHTS = {
    "all_terrain.pkl": "fe9f76579f9155a1c76f9537221136c4fe329f52a292aba5c2a0f3290722cbde",
    "all_ssl.pt": "7853715bbf2359307f0d5d33d68fc523206f047a3590276d04db5ee4f90cdbc2",
    "all_probe.pkl": "fb82b93978ad58a6fab72db7a0094ee860660f9931aa0a687ef8bc751aaa3bb9",
    "fit--1.pt": "49dc974e244c6a0673ac22cde04c137659447d7d2d14cadc0874a2a0798627c2",
    "evaluation/australia_terrain.pkl": "98443585dfd30d4af0ac3fa837cf0f23701b2fdd89c2b73da946837286ab5c5e",
    "evaluation/australia_context.pkl": "c1f06303bb47ae8c5bac4aff007a74b5fda70420266aa2ee814264254a787200",
}


def private_output():
    os.umask(0o077)
    require(
        OUT.resolve() == Path.cwd() / OUT
        and subprocess.run(
            ["git", "check-ignore", "-q", str(OUT / "trial.npz")], check=False
        ).returncode
        == 0
        and not subprocess.check_output(["git", "ls-files", "data/restricted/"]),
        "Restricted output must be local, untracked and ignored",
    )
    OUT.mkdir(exist_ok=True)


def check_splits(areas):
    """Check IDs and spatial separation, including unlabeled SSL grid footprints."""
    m = read(MBES / "metrics.json")
    fold = m["extension"]["folds"]["australia"]
    pilot = m["training"]["final"]
    root = ssl_probe.ROOT
    probe = read(root / "training.json")["all"]
    require(
        pilot["train"] == fold["train"] == probe["supervised"] == TRAIN
        and pilot["ssl_regions"] == read(root / "fit.json")["folds"] == SSL
        and pilot["weights_sha256"] == WEIGHTS["all_ssl.pt"]
        and probe["sha256"] == WEIGHTS["all_probe.pkl"]
        and m["benchmark"]["points_sha256"] == sha(survey.POINTS),
        "Training provenance changed",
    )
    manifest = read(PRIVATE / "manifest.json")
    for name, digest in WEIGHTS.items():
        file = (root if name == "fit--1.pt" else PRIVATE) / name
        require(
            sha(file) == digest == manifest.get(name, digest), "Checkpoint mismatch"
        )
    for kind in ("terrain", "context"):
        require(
            WEIGHTS[f"evaluation/australia_{kind}.pkl"]
            == fold[kind]["training"]["weights_sha256"],
            "Extension fold changed",
        )
    ids = {"UKHO/" + i for _, rows in areas.values() for i in rows.index}
    for name, regions in [("cells.json", SSL), ("extension.json", TRAIN)]:
        require(sha(PRIVATE / name) == manifest[name], "Grid list changed")
        tiles = [s[:-4].split("_") for s in read(PRIVATE / name)]
        for region in regions:
            cells = np.array([(int(c), int(r)) for k, c, r in tiles if k == region])
            require(len(cells), "Missing training grid")
            # Conservative exclusion around both complete EA extents, including halos.
            corners = []
            for i, j in [(0, 0), (1, 0), (0, 1), (1, 1)]:
                lon, lat = mapper(REGIONS[region], 4326).transform(
                    *((cells + [i, j]) * SIZE * METRES).T
                )
                corners.append((lon, lat))
            lon, lat = np.stack(corners, axis=2)
            require(
                np.isfinite(corners).all()
                and np.all(
                    (lon.max(1) < 0)
                    | (lon.min(1) > 4)
                    | (lat.max(1) < 50)
                    | (lat.min(1) > 55)
                ),
                "Training grid too close to EA",
            )
            key = ("" if name == "cells.json" else "evaluation/") + region + ".npz"
            require(sha(PRIVATE / key) == manifest[key], "Training cache changed")
            with np.load(PRIVATE / key) as cache:
                require(ids.isdisjoint(cache["ids"]), "UKHO ID leak")
    return {
        "supervised": TRAIN,
        "ssl": SSL,
        "shared_ids": 0,
        "training_tiles_in_exclusion_zone": 0,
    }


def aggregate(src):
    """Aligned 8x8 means over measured negative elevations only, no gap interpolation."""
    n = int(METRES / src.res[0])
    require(n == 8 and src.height % n == src.width % n == 0, "Incorrect model scale")
    z = np.full((src.height // n, src.width // n), np.nan, "f4")
    count = np.zeros(z.shape, "u1")
    native = 0
    for start in range(0, len(z), 64):
        h = min(64, len(z) - start)
        w = rio.windows.Window(0, start * n, src.width, h * n)
        a = src.read(1, window=w, masked=True).filled(np.nan)
        native += int(np.isfinite(a).sum())
        ok = np.isfinite(a) & (a < 0) & (a >= -11000)
        shape = h, n, z.shape[1], n
        k = ok.reshape(shape).sum((1, 3))
        total = np.where(ok, a, 0).reshape(shape).sum((1, 3), dtype="f8")
        count[start : start + h] = k
        np.divide(total, k, where=k > 0, out=z[start : start + h])
    return z, count, native


def check_scale(src, z):
    """Independent GDAL average over each aligned strip, including empty blocks."""
    for start in range(0, src.height, 1024):
        h = min(1024, src.height - start)
        win = rio.windows.Window(0, start, src.width, h)
        a = src.read(1, window=win)
        a[(a >= 0) | (a == src.nodata)] = np.nan
        expected = np.full((h // 8, src.width // 8), np.nan, "f4")
        reproject(
            a,
            expected,
            src_transform=src.window_transform(win),
            src_crs=src.crs,
            dst_transform=from_origin(
                src.bounds.left, src.bounds.top - start * 0.5, 4, 4
            ),
            dst_crs=src.crs,
            src_nodata=np.nan,
            dst_nodata=np.nan,
            resampling=Resampling.average,
        )
        require(
            np.allclose(
                z[start // 8 : (start + h) // 8],
                expected,
                rtol=0,
                atol=1e-6,
                equal_nan=True,
            ),
            "GDAL scale mismatch",
        )


def scan(src, rows, z):
    # Process an entire mosaic at once. Padding preserves the original edge rule.
    cube = np.full((3, z.shape[0] + 2 * PAD, z.shape[1] + 2 * PAD), np.nan, "f4")
    cube[0, PAD:-PAD, PAD:-PAD] = z
    valid, rc, patches = sample(cube, np.random.default_rng(0))
    mask = valid[PAD:-PAD, PAD:-PAD]
    support = np.isfinite(z).astype("f8")
    expected = (ndimage.uniform_filter(support, 24, mode="constant") >= 0.8) & (
        ndimage.minimum_filter(support, 3, mode="constant") > 0
    )
    require(np.array_equal(mask, expected), "Coverage mask mismatch")
    rc = rc - PAD
    # Discard the benchmark's random SSL background.
    patches = patches[: len(rc)].copy()
    require(
        not patches[:, 8:].any()
        and patches.shape[1:] == (12, 24, 24)
        and patches.dtype == np.float32,
        "Channel mismatch",
    )
    left, _, _, top = src.bounds
    xy = np.column_stack(
        (left + (rc[:, 1] + 0.5) * METRES, top - (rc[:, 0] + 0.5) * METRES)
    )
    coords = rows[["x", "y"]].to_numpy()
    keep = mask[
        ((top - coords[:, 1]) // METRES).astype(int),
        ((coords[:, 0] - left) // METRES).astype(int),
    ]
    summary = summarize({(0, 0): component(mask)})
    # Same centre-scale correction as LOBO, here in the British National Grid.
    proj = pyproj.Proj(src.crs)
    lon, lat = proj(*src.xy(src.height // 2, src.width // 2), inverse=True)
    scale = proj.get_factors(lon, lat).areal_scale
    summary.update(
        km2=summary["pixels"] * METRES**2 / 1e6 / scale,
        measured_4m=int(np.isfinite(z).sum()),
        public=len(rows),
        eligible=int(keep.sum()),
        proposals=len(xy),
    )
    return summary, xy, patches, coords[keep]


def rank(patches):
    x = torch.from_numpy(patches)
    a = radial(x)
    ranks = {"lrm": a[:, 0] * 2}
    for kind in ("terrain", "context"):
        models = pickle.loads(
            (PRIVATE / f"evaluation/australia_{kind}.pkl").read_bytes()
        )
        design = a if kind == "terrain" else np.column_stack([a, context(x)])
        ranks[kind] = np.mean([m.predict_proba(design)[:, 1] for m in models], axis=0)
    ranks["pilot_terrain"] = pickle.loads(
        (PRIVATE / "all_terrain.pkl").read_bytes()
    ).decision_function(a)
    ckpt = torch.load(PRIVATE / "all_ssl.pt", weights_only=True, map_location="cpu")
    require(
        ckpt["channels"] == CHANNELS and ckpt["report"]["train"] == TRAIN,
        "CNN schema mismatch",
    )
    cnn = Net()
    cnn.load_state_dict(ckpt["state"])
    ranks["pilot_ssl"] = score(cnn, x)
    probe = pickle.loads((PRIVATE / "all_probe.pkl").read_bytes())
    ranks["transfer"] = probe.decision_function(
        ssl_probe.features(ssl_probe.network(None), x)
    )
    require(
        all(np.isfinite(v).all() and len(v) == len(x) for v in ranks.values()),
        "Invalid ranks",
    )
    return ranks


def check_curve(d, scores, area, stats):
    """Independent check using direct distances. Here no peak can match two charts."""
    dist = np.linalg.norm(d["xy"][:, None] - d["chart"][None, :], axis=2)
    near = dist <= TEST_RADIUS
    require((near.sum(1) <= 1).all(), "Ambiguous chart links need one-to-one audit")
    require(near.any(0).sum() == stats["full_tp"], "Full recall mismatch")
    for pt in stats["curve"]:
        threshold = pt["threshold"]
        take = scores >= (np.inf if threshold is None else threshold)
        tp = int(near[take].any(0).sum())
        fp = int(take.sum()) - tp
        require(
            tp == pt["tp"]
            and fp == pt["fp"]
            and tp / len(d["chart"]) == pt["recall"]
            and fp * 1000 / area == pt["fp_per_1000"] <= pt["budget"],
            "FROC drift",
        )
        if not take.all():
            more = scores >= scores[~take].max()
            require(
                (more.sum() - near[more].any(0).sum()) * 1000 / area > pt["budget"],
                "FROC point below attainable recall",
            )


def evaluate(blocks, name, verify):
    areas, locations, patches, charts = zip(*blocks.values())
    area = sum(s["km2"] for s in areas)
    chart = np.vstack(charts)
    chart = chart[cluster(chart)]
    xy = np.vstack(locations)
    require(
        len(chart)
        and len(xy)
        and not cKDTree(chart).query_pairs(TEST_RADIUS)
        and len(np.unique(xy, axis=0)) == len(xy),
        "Invalid evaluation set",
    )
    d = {"chart": chart, "xy": xy}
    ranks = rank(np.vstack(patches))
    file = OUT / (name + ".npz")
    payload = dict(**d, **ranks, crs="EPSG:27700", status="unverified relief proposals")
    if verify:
        with np.load(file) as prior:
            require(
                set(payload) == set(prior.files)
                and all(np.array_equal(a, prior[k]) for k, a in payload.items()),
                "Private replay drift",
            )
    else:
        temp = file.with_suffix(".tmp.npz")
        np.savez_compressed(temp, **payload)
        temp.replace(file)
    result = {}
    for kind, scores in ranks.items():
        # Independent review cap, applied before looking at outcomes.
        selected = np.argsort(-scores, kind="stable")[: int(area * 100 / 1000)]
        stats, hits = froc(d, scores, area)
        check_curve(d, scores, area, stats)
        tp = int(hits[selected].sum())
        fp = len(selected) - tp
        stats["review100"] = {
            "tp": tp,
            "fp": fp,
            "recall": tp / len(chart),
            "fp_per_1000": fp * 1000 / area,
        }
        stats["tp_at_100_by_radius"] = {
            str(r): froc(d, scores, area, r)[0]["curve"][6]["tp"] for r in (35, 75, 150)
        }
        require(stats["full_tp"] + stats["full_fp"] == len(xy), "FROC mismatch")
        result[kind] = stats
    return {
        "mosaics": dict(zip(blocks, areas)),
        "km2": area,
        "n": len(chart),
        "proposals": len(xy),
        "models": result,
    }


def run(verify):
    private_output()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    areas = approved()
    require(
        (METRES, SIDE, TEST_RADIUS, RADIUS, PAD) == (4, 24, 75, 12, 40),
        "Protocol drift",
    )
    report = {
        "campaign": "EA PM_1531",
        "country": "GB",
        "splits": check_splits(areas),
        "weights_sha256": WEIGHTS,
        "snapshot_sha256": sha(HERE / "snapshot.json"),
        "mbes_metrics_sha256": sha(MBES / "metrics.json"),
        "environment": {
            k: version(k)
            for k in ("numpy", "pyproj", "rasterio", "scipy", "torch", "scikit-learn")
        },
    }
    report["coverage"] = {}
    scenarios = {"any_measured": {}, "min_52_of_64": {}}
    for region, (path, rows) in areas.items():
        with rio.open(path) as src:
            z, count, native = aggregate(src)
            if verify:
                check_scale(src, z)
            report["coverage"][region] = {
                "native": native,
                "negative": int(count.sum()),
            }
            scenarios["any_measured"][region] = scan(src, rows, z)
            scenarios["min_52_of_64"][region] = scan(
                src, rows, np.where(count >= 52, z, np.nan)
            )
    for name, blocks in scenarios.items():
        report[name] = evaluate(blocks, name, verify)
        a = report[name]
        print(name, a["km2"], a["n"], a["proposals"], flush=True)
    if verify:
        require(read(REPORT) == report, "Aggregate replay drift")
    else:
        save(REPORT, report)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--verify", action="store_true")
    with rio.Env(GDAL_CACHEMAX=128 * 1024**2):
        run(args.parse_args().verify)
