"""One common 4 m lattice and four-neighbour components across block boundaries."""

from collections import defaultdict
from functools import lru_cache
from math import ceil, floor

import numpy as np
import rasterio as rio
from continuity import summarize
from grid import horizontal, warp
from pyproj import Proj, Transformer
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds
from scipy import ndimage as ndi
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from pipeline.refine.geography import envelopes
from pipeline.refine.profiles import PAD, STEP
from pipeline.refine.scan import SIZE

from .common import RAW

EPSG = 32617
SPAN = SIZE * STEP


def blocks(allowed):
    cells = defaultdict(list)
    for tile in sorted(allowed):
        if not allowed[tile]:
            continue
        with rio.open(RAW / (tile + ".tiff")) as src:
            crs = horizontal(src)
            assert src.res == (STEP, STEP) and crs.to_epsg() in (26917, EPSG)
            left, bottom, right, top = transform_bounds(crs, EPSG, *src.bounds)
            for col in range(floor(left / SPAN), ceil(right / SPAN)):
                for row in range(floor(bottom / SPAN), ceil(top / SPAN)):
                    cells[col, row].append(tile)
    return cells


def separation(cells):
    # Check even empty bounding blocks of incoming tiles against old padded grids.
    points = (np.array(sorted(cells)) + 0.5) * SPAN
    transform = Transformer.from_crs(EPSG, 4978, always_xy=True)

    def ecef(xy):
        return np.column_stack(transform.transform(*xy.T, np.zeros(len(xy))))

    center = ecef(points)
    half = SPAN / 2 + PAD * STEP
    radius = 2 * np.sqrt(2) * half
    for dx in (-1, 1):
        for dy in (-1, 1):
            corners = ecef(points + np.array([dx, dy]) * half)
            assert np.linalg.norm(center - corners, axis=1).max() < radius
    tree = cKDTree(center)
    gap = min(
        tree.query(old)[0].min() - radius - bound for old, bound in envelopes().values()
    )
    assert gap > 1000
    return float(gap / 1000)


def make_grid(cells, allowed, scratch):
    measured = 0
    keys = []
    for col, row in sorted(cells):
        box = (col * SPAN, row * SPAN, (col + 1) * SPAN, (row + 1) * SPAN)
        affine = from_origin(box[0], box[3], STEP, STEP)
        z = np.full((SIZE, SIZE), np.nan, "f4")
        for tile in cells[col, row]:
            with rio.open(RAW / (tile + ".tiff")) as src:
                part = warp(src, EPSG, box, affine, allowed=allowed[tile])
            if part is not None:
                use = np.isfinite(part) & ~np.isfinite(z)
                z[use] = part[use]
        n = int(np.isfinite(z).sum())
        if n >= 1000:
            measured += n
            keys.append((col, row))
            # Temporary only. At most four bytes per lattice cell plus array headers.
            np.save(scratch / f"{col}_{row}.npy", z)
    return keys, measured


def windows(keys, scratch):
    @lru_cache(maxsize=24)
    def load(col, row):
        return np.load(scratch / f"{col}_{row}.npy", mmap_mode="r")

    proj = Proj(EPSG)
    known = set(keys)
    dims = [(-1, SIZE - PAD, 0, PAD), (0, 0, PAD, SIZE), (1, 0, PAD + SIZE, PAD)]
    for col, row in keys:
        z = np.full((SIZE + 2 * PAD,) * 2, np.nan, "f4")
        for dc, x, i, w in dims:
            for dr, y, j, h in dims:
                if (col + dc, row - dr) in known:
                    z[j : j + h, i : i + w] = load(col + dc, row - dr)[
                        y : y + h, x : x + w
                    ]
        lon, lat = proj((col + 0.5) * SPAN, (row + 0.5) * SPAN, inverse=True)
        factor = STEP**2 / 1e6 / proj.get_factors(lon, lat).areal_scale
        yield (col, row), z, factor
    load.cache_clear()


class Components:
    """Label locally, connect only touching edges, and weight each pixel once."""

    def __init__(self):
        self.parts = {}
        self.areas = [0.0]
        self.counts = [0]
        self.edges = {}
        self.joins = []

    def add(self, key, mask, factor):
        labels, n = ndi.label(mask)
        counts = np.bincount(labels.ravel(), minlength=n + 1)
        counts[0] = 0
        local = [x.copy() for x in (labels[0], labels[:, -1], labels[-1], labels[:, 0])]
        self.parts[key] = counts, local
        labels[labels > 0] += len(self.areas) - 1
        self.areas.extend(counts[1:] * factor)
        self.counts.extend(counts[1:])
        edges = [x.copy() for x in (labels[0], labels[:, -1], labels[-1], labels[:, 0])]
        col, row = key
        for side, neighbor in enumerate(
            ((col, row + 1), (col + 1, row), (col, row - 1), (col - 1, row))
        ):
            if neighbor in self.edges:
                a, b = edges[side], self.edges[neighbor][(side + 2) % 4]
                both = (a != 0) & (b != 0)
                self.joins.extend(set(zip(a[both], b[both])))
        self.edges[key] = edges
        return labels

    def finish(self):
        n = len(self.areas)
        a, b = np.array(self.joins, dtype=int).reshape(-1, 2).T
        graph = coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n))
        total, groups = connected_components(graph, directed=False)
        sizes = np.bincount(groups, weights=self.counts)
        areas = np.bincount(groups, weights=self.areas)
        # Independent prior union-find check on projected pixel counts.
        check = summarize(self.parts)
        assert sizes.max() * STEP**2 / 1e6 == check["largest_4_connected_projected_km2"]
        assert sizes.sum() == check["pixels"]
        largest = np.argmax(areas)
        result = {
            "km2": float(areas.sum()),
            "pixels": int(sizes.sum()),
            "components": int(total - 1),
            "largest_km2": float(areas[largest]),
            "largest_pixels": int(sizes[largest]),
            "largest_projected_km2": float(sizes[largest] * STEP**2 / 1e6),
        }
        return groups == largest, result
