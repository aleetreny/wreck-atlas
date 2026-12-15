"""Full-grid proposal pass, weak training labels and independent test anchors."""

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio as rio
from acquire import POINTS, PRIVATE, WORK, save, sha
from grid import GRID, METRES, REGIONS, mapper, points, secure
from pyproj import Proj
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

CHANNELS = [
    "lrm",
    "tpi10",
    "tpi30",
    "tpi100",
    "slope",
    "laplacian",
    "shade_NE",
    "shade_NW",
    "uncertainty",
    "backscatter",
    "uncertainty_present",
    "backscatter_present",
]
SIDE = 24
RADIUS = SIDE // 2
PATCHES = PRIVATE / "patches"
TEST_RADIUS = 75.0
SNAP_RADIUS = 150.0
EXCLUDE = 500.0


def relief(z):
    finite = np.isfinite(z)
    x = np.where(finite, z, 0)
    mask = finite.astype("f4")

    def mean(radius):
        size = 2 * round(radius / METRES) + 1
        den = ndi.uniform_filter(mask, size, mode="constant")
        return ndi.uniform_filter(x, size, mode="constant") / np.maximum(den, 1e-4)

    trend = mean(60)
    lrm = np.where(finite, z - trend, 0)
    valid = finite & (ndi.uniform_filter(mask, SIDE, mode="constant") >= 0.80)
    valid &= ndi.minimum_filter(mask, 3, mode="constant") > 0
    valid[:RADIUS] = valid[-RADIUS:] = False
    valid[:, :RADIUS] = valid[:, -RADIUS:] = False
    return mean, lrm, valid


def sample(cube, rng):
    z, unc, bs = cube
    mean, lrm, valid = relief(z)
    # All maxima enter scoring before any label lookup. One physical threshold for all basins.
    peaks = valid & (lrm >= 0.6) & (lrm == ndi.maximum_filter(lrm, 21))
    rc = np.argwhere(peaks)
    eligible = np.flatnonzero(valid)
    background = rng.choice(eligible, min(12, len(eligible)), replace=False)
    y, x = np.vstack((rc, np.column_stack(np.unravel_index(background, z.shape)))).T
    offsets = np.arange(-RADIUS, RADIUS)
    index = (
        y[:, None, None] + offsets[None, :, None],
        x[:, None, None] + offsets[None, None, :],
    )
    patches = np.empty((len(y), len(CHANNELS), SIDE, SIDE), dtype=np.float32)
    patches[:, 0] = lrm[index] / 2
    for i, radius in enumerate((10, 30, 100), 1):
        patches[:, i] = np.nan_to_num(z[index] - mean(radius)[index]) / 2
    smooth = np.where(np.isfinite(z), z, mean(10))
    gy, gx = (a[index] for a in np.gradient(smooth, METRES))
    norm = np.sqrt(1 + gx * gx + gy * gy)
    patches[:, 4] = np.hypot(gx, gy) * 5
    patches[:, 5] = ndi.laplace(smooth)[index] / METRES**2 * 10
    for i, sign in enumerate((1, -1), 6):
        patches[:, i] = ((0.7071 + 0.5 * (gy - sign * gx)) / norm - 0.7071) * 8
    patches[:, 8] = np.nan_to_num(unc[index])
    patches[:, 9] = np.nan_to_num((bs[index] + 30) / 10)
    patches[:, 10] = np.isfinite(unc[index])
    patches[:, 11] = np.isfinite(bs[index])
    patches.clip(-5, 5, out=patches)
    assert np.isfinite(patches).all()
    return valid, rc, patches


def anchors(basin, df):
    # Avoid duplicate chart locations across ENC/AWOIS and INFOMAR/UKHO.
    subsets = {"ireland": ["INFOMAR", "UKHO"], "fremantle": [], "sydney": []}
    sources = subsets.get(basin, ["ENC", "AWOIS", "UKHO"])
    a = df[df.source.isin(sources)].copy()
    a["order"] = a.source.map({s: i for i, s in enumerate(sources)})
    a = a.sort_values(["order", "source_id"])
    coords = np.column_stack(
        mapper(4326, REGIONS[basin]).transform(a.lon.values, a.lat.values)
    )
    good = np.isfinite(coords).all(axis=1)
    return a[good].reset_index(drop=True), coords[good]


def cluster(coords):
    if not len(coords):
        return np.array([], dtype=int)
    tree = cKDTree(coords)
    keep = np.ones(len(coords), bool)
    for i, j in sorted(tree.query_pairs(TEST_RADIUS)):
        if keep[i]:
            keep[j] = False
    return np.flatnonzero(keep)


def process_file(item):
    path, seed = item
    with rio.open(path) as src:
        cube = src.read()
        valid, rc, patches = sample(cube, np.random.default_rng(seed))
        return (
            valid,
            rc,
            patches,
            int(np.isfinite(cube[0]).sum()),
            int((valid & np.isfinite(cube[1])).sum()),
            int((valid & np.isfinite(cube[2])).sum()),
        )


def extract():
    secure()
    PATCHES.mkdir(exist_ok=True)
    df = points()
    groups = defaultdict(list)
    for file in json.loads((PRIVATE / "cells.json").read_text()):
        groups[file.split("_")[0]].append(GRID / file)
    reports = {}
    rng = np.random.default_rng(20261215)
    stored = 0
    for basin, files in groups.items():
        a, coords = anchors(basin, df)
        projection = Proj(REGIONS[basin])
        visible = np.zeros(len(coords), bool)
        prop = []
        area = 0.0
        ssl_count = raw_pixels = bs_pixels = unc_pixels = 0
        slices = []
        for start in range(0, len(files), 12):
            batch = files[start : start + 12]
            with ThreadPoolExecutor(3) as pool:
                for path, result in zip(
                    batch,
                    pool.map(
                        process_file, zip(batch, rng.integers(2**32, size=len(batch)))
                    ),
                ):
                    with rio.open(path) as src:
                        valid, rc, patches, measured, unc, bs = result
                        raw_pixels += measured
                        unc_pixels += unc
                        bs_pixels += bs
                        if not valid.any():
                            continue
                        left, bottom, right, top = src.bounds
                        lon, lat = mapper(REGIONS[basin], 4326).transform(
                            (left + right) / 2, (bottom + top) / 2
                        )
                        area += (
                            float(valid.sum())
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
                        if len(idx):
                            row, col = rio.transform.rowcol(
                                src.transform, *coords[idx].T
                            )
                            visible[idx] = valid[row, col]
                        xy = np.column_stack(
                            (
                                left + (rc[:, 1] + 0.5) * METRES,
                                top - (rc[:, 0] + 0.5) * METRES,
                            )
                        )
                        prop.append(xy)
                        stored += patches.nbytes
                        if stored > 9 * 1024**3:
                            raise OSError("Patch storage budget")
                        np.save(
                            PATCHES / (path.stem + ".npy"), patches, allow_pickle=False
                        )
                        slices.append([path.stem, len(rc), len(patches) - len(rc)])
                        ssl_count += len(patches) - len(rc)
        xy = np.concatenate(prop)
        usable = np.flatnonzero(visible)
        usable = usable[cluster(coords[usable])]
        chart = coords[usable]
        labels = a.iloc[usable]
        lengths = labels.length_m.to_numpy(dtype=float)
        distance = cKDTree(coords).query(xy)[0]
        save(PRIVATE / f"{basin}_slices.json", slices)
        ids = np.array((labels.source + "/" + labels.source_id).tolist(), dtype=str)
        np.savez(
            PRIVATE / f"{basin}.npz",
            xy=xy,
            chart=chart,
            distance=distance,
            ids=ids,
            lengths=lengths,
        )
        reports[basin] = {
            "km2": area,
            "cells": len(files),
            "anchors": len(chart),
            "before_grouping": int(visible.sum()),
            "maxima": len(xy),
            "ssl_random": ssl_count,
            "pixels": raw_pixels,
            "uncertainty_pixels": unc_pixels,
            "backscatter_pixels": bs_pixels,
        }
        print(basin, reports[basin], flush=True)
    save(
        WORK / "benchmark.json",
        {
            "basins": reports,
            "channels": CHANNELS,
            "points_sha256": sha(POINTS),
            "patch_bytes": stored,
        },
    )


if __name__ == "__main__":
    extract()
