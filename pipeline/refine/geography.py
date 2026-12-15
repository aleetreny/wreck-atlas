"""Audit disjoint envelopes, normalized survey IDs and catalogue keys off-line."""

import re
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio as rio
from pyproj import Transformer
from scipy.spatial import cKDTree

from .fit import FOLDS, POINTS, original
from .scan import AU, EPSG, OLD, OUT, SIZE, STEP, TRAIN, guard, read


def envelopes():
    centers = {}
    files = read(OLD / "extension.json")
    assert len(files) == len(set(files)) == 963
    for k in TRAIN + AU:
        blocks = [
            list(map(int, f[:-4].split("_")[1:]))
            for f in files
            if f.startswith(k + "_")
        ]
        xy = (np.array(blocks) + 0.5) * SIZE * STEP
        # Only broad envelopes of the existing coastal selection, not marine polygons.
        if k in TRAIN:
            lon, lat = Transformer.from_crs(EPSG[k], 4326, always_xy=True).transform(
                *xy.T
            )
            inside = {
                "atlantic": (lon >= -77) & (lon < -60) & (lat >= 32) & (lat < 45),
                "gulf": (lon < -82) & (lon > -100) & (lat < 32) & (lat > 24),
                "lakes": (lon < -76) & (lon > -91.5) & (lat > 41),
                "pacific": lon < -110,
                "ireland": (lon > -20) & (lon < 0),
            }
            assert inside[k].all()
        centers[k] = (xy, np.full_like(xy, SIZE * STEP / 2))
    bounds = []
    for path in sorted(Path("data/interim/uk_survey").glob("ea_PM_1531_*.tif")):
        with rio.open(path) as src:
            bounds.append(src.bounds)
    assert len(bounds) == 2
    a, b = np.split(np.array(bounds), 2, axis=1)
    centers["uk"] = ((a + b) / 2, (b - a) / 2)
    spheres = {}
    for k, (xy, half) in centers.items():
        project = Transformer.from_crs(EPSG[k], 4978, always_xy=True)

        def ecef(points, project=project):
            return np.column_stack(project.transform(*points.T, np.zeros(len(points))))

        mid = ecef(xy)
        # Check every corner, then enclose each full block (including halos)
        # with a deliberately conservative radius of twice the half diagonal.
        radii = 2 * np.linalg.norm(half + 160, axis=1)
        for dx in (-1, 1):
            for dy in (-1, 1):
                corner = ecef(xy + [dx, dy] * (half + 160))
                assert np.all(np.linalg.norm(mid - corner, axis=1) < radii)
        spheres[k] = (mid, radii.max())
    return spheres


def campaigns():
    # Read-only helper functions. No requests or grid construction.
    sys.path.insert(0, str(Path("pipeline/mbes").resolve()))
    from grid import eligibility, inputs, region

    all_ids = {}
    for path in inputs(True):
        if path.suffix == ".tiff":
            with rio.open(path) as src:
                k = region(path, src)
            all_ids.setdefault(k, set()).update(eligibility(path).values())
    codes = {}
    for k, names in all_ids.items():
        codes[k] = {s.upper().split("_MB_")[0] for s in names}
    for a, b in combinations(codes, 2):
        assert all_ids[a].isdisjoint(all_ids[b]) and codes[a].isdisjoint(codes[b])
    return {
        k: {
            "strings": len(all_ids[k]),
            "prefixes": len(codes[k]),
            "standard": sum(bool(re.fullmatch("[A-Z]+[0-9]{5}", s)) for s in codes[k]),
        }
        for k in sorted(codes)
    }


def audit():
    guard()
    spheres = envelopes()
    ids = {}
    points = {}
    for k in EPSG:
        d = original(k)
        if k == "uk":
            from pipeline.uk_survey.ea import approved

            areas = approved()
            ids[k] = {"UKHO/" + key for _, rows in areas.values() for key in rows.index}
            centers = np.vstack(
                [rows[["x", "y"]].to_numpy() for _, rows in areas.values()]
            )
            assert cKDTree(centers).query(d["chart"])[0].max() < 1e-5
        else:
            ids[k] = set(d["ids"])
        assert len(d["chart"]) == len(ids[k]) and not cKDTree(d["chart"]).query_pairs(
            75
        )
        points[k] = np.column_stack(
            Transformer.from_crs(EPSG[k], 4978, always_xy=True).transform(
                *d["chart"].T, np.zeros(len(ids[k]))
            )
        )
    # Training uses a 500 m exclusion around the full public catalogue.
    # Removing all foreign reference IDs must leave every negative mask unchanged.
    public = pd.read_parquet(POINTS)
    names = public.source + "/" + public.source_id
    for k in TRAIN:
        foreign = set.union(*(ids[b] for b in EPSG if b != k))
        other = public[names.isin(foreign)]
        x, y = Transformer.from_crs(4326, EPSG[k], always_xy=True).transform(
            other.lon.values, other.lat.values
        )
        xy = np.column_stack([x, y])
        with np.load(OUT / (k + ".npz")) as data:
            dist = cKDTree(data["xy"]).query(xy[np.isfinite(xy).all(1)])[0]
            assert dist.min() > 500
    separations = []
    for a, b in combinations(EPSG, 2):
        assert not ids[a] & ids[b]
        m1, r1 = spheres[a]
        m2, r2 = spheres[b]
        minimum = cKDTree(m1).query(m2)[0].min()
        assert minimum - r1 - r2 > 1000
        if a in AU and b in AU:
            continue
        d = None
        if ids[a] and ids[b]:
            d = cKDTree(points[a]).query(points[b])[0].min() / 1000
        separations.append(
            {
                "groups": [a, b],
                "centers_km": minimum / 1000,
                "conservative_gap_km": (minimum - r1 - r2) / 1000,
                "reference_km": d,
            }
        )
    for held, test in FOLDS.items():
        train = set(TRAIN) - {held}
        assert train.isdisjoint(test)
    return {
        "shared_ids": 0,
        "overlapping_spheres_between_grids": 0,
        "pairs": separations,
        "blue": campaigns(),
    }


if __name__ == "__main__":
    result = audit()
    print(result["blue"])
    print(min(result["pairs"], key=lambda r: r["conservative_gap_km"]))
