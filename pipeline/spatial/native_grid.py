"""Stream native GEBCO centres into H3, including dry pixels on both grids."""

from __future__ import annotations

import ctypes as ct
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import h3
import h3._cy.latlng as cy
import numpy as np
import pandas as pd
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

COLUMNS = """total_weight n_pix wet_weight n_ocean sum_depth sum_depth_sq min_depth_m
 max_depth_m sum_slope max_slope_deg sum_rough n_lt20 n_0_40 n_40_100 n_100_200 n_gt200
 tid26_direct tid26_mbes tid26_sbes tid26_enc tid26_lidar_sdb tid26_indirect
 tid26_pregen tid19_direct tid19_mbes tid19_indirect tid_new_direct_19_26
 tid_new_mbes_19_26""".split()
AGGREGATE = dict.fromkeys(COLUMNS, "sum") | {
    "min_depth_m": "min",
    "max_depth_m": "max",
    "max_slope_deg": "max",
}
STRIP = 480
STRUCTURE = np.ones((3, 3), dtype=bool)


def wet_components(grid, stride=STRIP):
    """8-connected subzero cells, with longitude wrap. Relabel per strip to bound RAM."""
    height, width = grid.shape
    edges, counts, offsets = [], [], []
    offset = 0
    previous = None

    def connect(a, b):
        valid = (a > 0) & (b > 0)
        links = np.column_stack([a[valid], b[valid]])
        if len(links):
            edges.append(np.unique(links, axis=0))

    for start in range(0, height, stride):
        local, count = ndimage.label(
            np.asarray(grid[start : start + stride]) < 0, STRUCTURE
        )
        offsets.append(offset)
        counts.extend(np.bincount(local.ravel())[1:])
        if offset:
            local[local > 0] += offset
        offset += count
        # Vertical seam, including the two wrap-around diagonals.
        if previous is not None:
            for i in (-1, 0, 1):
                connect(previous, np.roll(local[0], i))
        previous = local[-1].copy()
        connect(local[:, 0], local[:, -1])
        connect(local[1:, 0], local[:-1, -1])
        connect(local[:-1, 0], local[1:, -1])
    if not offset:
        raise ValueError("No water")
    src, dst = np.vstack(edges).T if edges else ([], [])
    graph = coo_matrix((np.ones(len(src)), (src, dst)), shape=(offset + 1, offset + 1))
    _, labels = connected_components(graph, directed=False)
    area = np.bincount(labels[1:], weights=counts)
    main = labels == area.argmax()
    main[0] = False
    print(
        "Connected subzero pixels",
        int(area.max()),
        "excluded",
        int(sum(counts) - area.max()),
        flush=True,
    )
    return [
        np.r_[False, main[lo + 1 : hi + 1]]
        for lo, hi in zip(offsets, offsets[1:] + [offset])
    ]


def load_kernel(directory):
    extension = Path(cy.__file__)
    path = Path(directory) / "aggregate.so"
    subprocess.run(
        [
            "c++",
            "-std=c++17",
            "-O3",
            "-fPIC",
            "-shared",
            "-I",
            str(extension.parent),
            str(Path(__file__).with_name("aggregate.cpp")),
            "-o",
            str(path),
        ],
        check=True,
    )
    index = ct.CDLL(str(extension)).latLngToCell
    fn = ct.CDLL(str(path)).aggregate
    ptr = np.ctypeslib.ndpointer
    fn.argtypes = (
        [ct.c_void_p, ct.c_int, ct.c_int]
        + [
            ptr(dtype=t, flags="C_CONTIGUOUS")
            for t in ("f8", "f8", "?", "i2", "i2", "i2", "f4", "f4")
        ]
        + [
            ct.c_int,
            ptr(dtype="u8", flags="C_CONTIGUOUS"),
            ptr(dtype="f8", flags="C_CONTIGUOUS"),
        ]
    )

    def run(args):
        lat, lon, *values = args
        if (
            len(lat) % 12
            or len(lon) % 12
            or any(v.shape != (len(lat), len(lon)) for v in values[:-1])
            or values[-1].shape != (len(lat) // 12, len(lon) // 12)
        ):
            raise ValueError("Unexpected native block shape")
        cap = 65536
        ids = np.empty(cap, "u8")
        moments = np.empty((cap, len(COLUMNS)), "f8")
        n = fn(
            index,
            len(lat),
            len(lon),
            np.radians(lat),
            np.radians(lon),
            *values,
            cap,
            ids,
            moments,
        )
        if n < 0 or moments[:n, 1].sum() != 2 * len(lat) * len(lon):
            raise ValueError(f"H3 native reduction failed ({n})")
        part = pd.DataFrame(moments[:n].copy(), index=ids[:n].copy(), columns=COLUMNS)
        part.loc[part.n_ocean.eq(0), "min_depth_m"] = np.inf
        return part

    return run


def disk_mask(z, keep):
    cells, n = ndimage.label(z < 0, STRUCTURE)
    if len(keep) != n + 1:
        raise ValueError("Changed component labels")
    return keep[cells]


def aggregate_strips(elev, tid26, tid19, lats, lons, flip26, flip19, tmp):
    def read_tid(v, flip):
        a = v[len(lats) - end : len(lats) - start][::-1] if flip else v[start:end]
        return np.ascontiguousarray(a, dtype="i2")

    reducer = load_kernel(tmp)
    masks = wet_components(elev)
    parts, coasts = [], []
    freq = [defaultdict(int), defaultdict(int)]
    with ThreadPoolExecutor(5) as pool:
        for idx, start in enumerate(range(0, len(lats), STRIP)):
            end = start + STRIP
            lat = lats[start:end]
            halo = np.asarray(
                elev[max(start - 1, 0) : min(end + 1, len(lats))], dtype="i2"
            )
            z = halo[int(start > 0) : int(start > 0) + STRIP]
            ok = disk_mask(z, masks[idx])
            t, u = read_tid(tid26, flip26), read_tid(tid19, flip19)
            for a, counts in zip([t, u], freq):
                hist = np.bincount(a[ok])
                for code in np.flatnonzero(hist):
                    counts[int(code)] += int(hist[code])
            # 15 arcsec derivatives in metres, with neighbouring rows at strip edges.
            dy = 6371008.8 * np.pi / (180 * 240)
            grad = np.gradient(halo.astype("f4"), dy, axis=0)[
                int(start > 0) : int(start > 0) + STRIP
            ]
            dx = 2 * dy * np.cos(np.deg2rad(lat.astype("f8")))[:, None]
            east = (
                np.roll(z, -1, axis=1).astype("f4") - np.roll(z, 1, axis=1)
            ) / dx.astype("f4")
            slope = np.degrees(np.hypot(east, grad)).astype("f4")

            def block(a):
                return a.reshape(STRIP // 12, 12, len(lons) // 12, 12)

            def total(a):
                return block(a).sum(axis=(1, 3), dtype="f8")

            count = total(ok)
            d = np.where(ok, z, 0).astype("f4")
            divisor = count.clip(1)
            rough = np.sqrt(
                (total(d * d) / divisor - (total(d) / divisor) ** 2).clip(0)
            ).astype("f4")
            mixed = (count > 0) & (count < 144)
            border = (count < 144) & ndimage.binary_dilation(count > 0)
            y, x = np.nonzero(mixed | border)
            coasts.append(
                np.column_stack(
                    [lat.reshape(-1, 12).mean(1)[y], lons.reshape(-1, 12).mean(1)[x]]
                )
            )
            # Keep a stable merge order, independently of CPU scheduling.
            batch = 48
            seq = [
                (
                    lat[i : i + batch],
                    lons,
                    ok[i : i + batch],
                    z[i : i + batch],
                    t[i : i + batch],
                    u[i : i + batch],
                    slope[i : i + batch],
                    rough[i // 12 : (i + batch) // 12],
                )
                for i in range(0, STRIP, batch)
            ]
            part = (
                pd.concat(pool.map(reducer, seq))
                .groupby(level=0, sort=True)
                .agg(AGGREGATE)
            )
            parts.append(part)
            print("Native GEBCO 15 arcsec", idx + 1, len(masks), flush=True)
    frame = pd.concat(parts).groupby(level=0, sort=True).agg(AGGREGATE)
    frame["h3_index"] = [h3.int_to_str(int(v)) for v in frame.index]
    levels = frame.h3_index.map(h3.get_resolution)
    grids = []
    for r in [4, 5]:
        g = frame[levels.eq(r)]
        if (
            g.n_pix.sum() != len(lats) * len(lons)
            or g.n_ocean.sum() != sum(freq[0].values())
            or len(g) != h3.get_num_cells(r)
        ):
            raise ValueError(f"Native r{r} coverage discrepancy")
        grids.append(g[g.n_ocean.gt(0)].reset_index(drop=True))
    return *grids, np.vstack(coasts), *freq
