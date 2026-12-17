#!/usr/bin/env python3
"""Build the sea-floor layers of the world atlas: depth, survey effort and the regional model.

Inputs (all public or derived, none from data/restricted/):
  * GEBCO 2026 elevation and type identifier (TID) grids, 15 arc-seconds, unzipped into the cache
    by build_world_coast.py (public domain, GEBCO terms of use: free use with attribution);
  * the atlas land mask cached by build_world_coast.py (land15_v2.u1), so that every layer stops
    at the coast that the map draws;
  * data/processed/analysis/ocean/ocean_h3_r3_lgcp.parquet, the regional model of the 1B delivery
    (descriptive scenarios; estimates carry their 90 % interval).

Outputs, owner-only, under web/data/sea/ (kept out of Git by the data/ rule):
  * index.js           tiles present per level, encodings and sources
  * p<z>_<bx>_<by>.js  packs of RGBA PNG tiles, 256 px, Web Mercator, levels 0..ZMAX
        R  depth code, 1 + 254 * sqrt(depth / 11000 m); under land the nearest water value is
           repeated so that isobaths do not bend into the coast (the page masks land itself)
        G  share of the water cells measured directly (GEBCO TID 10-17), in 16 steps
        B  share of the water cells taken from grids of unspecified source (TID 70-72), in 16 steps
        A  share of water cells, after the atlas land mask
  * model.js           the regional model as one Mercator texture (MODEL_N x MODEL_N, RGB PNG)
        R  log10 of the estimated unrecorded wrecks per 1,000 km2, [-2, 3] -> 1..255, 0 = no model
        G  log10(q95 / q05) of the same estimate, [0, 5] -> 0..255
        B  share measured directly (tid26_direct_frac), 0..255
      The surface is a Gaussian-weighted mean of the cell centres (great-circle distances), so the
      hexagonal cells of the model are never drawn; the cells themselves go to cells.js.
  * cells.js           the model cells themselves (centre, area, estimate and interval, chance of
                       detection, recorded count, measured share), read when the sea is sounded

Usage, from the repository root, after build_world_coast.py:
    python web/tools/build_sea_floor.py [--cache DIR] [--jobs N] [--zmax 6]
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import sys
import tempfile
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_world_coast as coast  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "web" / "data" / "sea"
MODEL = ROOT / "data" / "processed" / "analysis" / "ocean" / "ocean_h3_r3_lgcp.parquet"
NLON, NLAT = coast.NLON, coast.NLAT
TILE = 256
PACK_SHIFT = 2      # 4 x 4 tiles per pack, so a view never parses a large file for a few tiles
DEPTH_MAX = 11000.0
BLOCK = 3            # workers build every level from ZMAX up to BLOCK inside one tile of level BLOCK
MODEL_N = 2048

_G = {}


def _init(cache: str):
    z, tid = coast.open_grids(Path(cache))
    _G["z"], _G["tid"] = z, tid
    _G["land"] = np.memmap(Path(cache) / "land15_v2.u1", dtype="u1", mode="r", shape=(NLAT, NLON))


def leaf_sums(x, y, zmax):
    """Sums over the GEBCO cells inside each pixel of tile (zmax, x, y), rows from the north."""
    n = 1 << zmax
    lat_top, lat_bot = coast.tile_lat(y, zmax), coast.tile_lat(y + 1, zmax)
    edges = np.array([coast.tile_lat(y + k / TILE, zmax) for k in range(TILE + 1)])   # north -> south
    r0 = max(0, int(math.floor((lat_bot + 90) * 240)))
    r1 = min(NLAT, int(math.ceil((lat_top + 90) * 240)))
    lon0 = -180 + 360 * x / n
    c0 = int(round((lon0 + 180) * 240))
    c1 = int(round((lon0 + 360 / n + 180) * 240))
    out = np.zeros((5, TILE * TILE), np.float64)
    if r1 <= r0:
        return out.reshape(5, TILE, TILE)
    cols = np.arange(c0, c1) % NLON
    contiguous = cols[-1] - cols[0] + 1 == len(cols)
    sl = slice(cols[0], cols[-1] + 1) if contiguous else cols
    zz = np.asarray(_G["z"][r0:r1, sl], np.float32)
    tt = np.asarray(_G["tid"][r0:r1, sl])
    ll = np.asarray(_G["land"][r0:r1, sl])
    lat_c = -90 + (np.arange(r0, r1) + 0.5) / 240.0
    prow = np.searchsorted(-edges, -lat_c, side="right") - 1          # edges decrease
    prow = np.clip(prow, 0, TILE - 1)
    pcol = np.clip(((np.arange(c0, c1) - c0) * TILE) // (c1 - c0), 0, TILE - 1)
    lab = (prow[:, None] * TILE + pcol[None, :]).ravel()
    water = (ll == 0).ravel()
    depth = np.maximum(0.0, -zz.ravel())
    t = tt.ravel()
    direct = water & (t >= 10) & (t <= 17)
    unknown = water & (t >= 70)
    size = TILE * TILE
    out[0] = np.bincount(lab, minlength=size)
    out[1] = np.bincount(lab, weights=water, minlength=size)
    out[2] = np.bincount(lab, weights=np.where(water, depth, 0.0), minlength=size)
    out[3] = np.bincount(lab, weights=direct, minlength=size)
    out[4] = np.bincount(lab, weights=unknown, minlength=size)
    return out.reshape(5, TILE, TILE)


def down(children):
    """2 x 2 children sums (dict (i, j) -> array or None) into the parent tile's sums."""
    big = np.zeros((5, 2 * TILE, 2 * TILE), np.float64)
    for (i, j), a in children.items():
        if a is not None:
            big[:, j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE] = a
    return big.reshape(5, TILE, 2, TILE, 2).sum(axis=(2, 4))


def encode(s):
    """RGBA bytes of one tile from its sums, or None if it holds no water."""
    total, water, dsum, direct, unknown = s
    has = water > 0
    if not has.any():
        return None
    depth = np.zeros((TILE, TILE), np.float64)
    depth[has] = dsum[has] / water[has]
    if not has.all():
        idx = ndimage.distance_transform_edt(~has, return_distances=False, return_indices=True)
        depth = depth[idx[0], idx[1]]
    rgba = np.zeros((TILE, TILE, 4), np.uint8)
    rgba[..., 0] = np.clip(np.rint(1 + 254 * np.sqrt(np.clip(depth, 0, DEPTH_MAX) / DEPTH_MAX)), 1, 255)
    with np.errstate(invalid="ignore", divide="ignore"):
        # shares in sixteen steps: the page draws them as a density of dots
        rgba[..., 1] = np.where(has, 17 * np.rint(15 * direct / np.maximum(water, 1)), 0)
        rgba[..., 2] = np.where(has, 17 * np.rint(15 * unknown / np.maximum(water, 1)), 0)
        rgba[..., 3] = np.rint(255 * water / np.maximum(total, 1))
    return rgba


def png_b64(rgba):
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def block_job(args):
    """Every tile from ZMAX up to BLOCK inside the block tile (BLOCK, bx, by)."""
    bx, by, zmax, has_water = args
    out = {}
    sums = {}
    k = 1 << (zmax - BLOCK)
    for j in range(k):
        for i in range(k):
            x, y = bx * k + i, by * k + j
            if not has_water.get((zmax, x, y), True):
                continue
            s = leaf_sums(x, y, zmax)
            if s[1].sum() <= 0:
                continue
            sums[(x, y)] = s
            out[(zmax, x, y)] = png_b64(encode(s))
    for z in range(zmax - 1, BLOCK - 1, -1):
        kz = 1 << (z - BLOCK)
        parent = {}
        for j in range(kz):
            for i in range(kz):
                x, y = bx * kz + i, by * kz + j
                ch = {(a, b): sums.get((2 * x + a, 2 * y + b)) for a in (0, 1) for b in (0, 1)}
                if all(v is None for v in ch.values()):
                    continue
                s = down(ch)
                parent[(x, y)] = s
                rgba = encode(s)
                if rgba is not None:
                    out[(z, x, y)] = png_b64(rgba)
        sums = parent
    return bx, by, out, sums.get((bx, by))


def build_tiles(cache: Path, zmax: int, jobs: int):
    frac = np.load(cache / "land1m_v2.npy")
    states = {z: coast.tile_states(frac, z) for z in range(BLOCK, zmax + 1)}
    has_water = {}
    for z, st in states.items():
        for yy, xx in zip(*np.nonzero(st == 1)):
            has_water[(z, int(xx), int(yy))] = False
    nb = 1 << BLOCK
    todo = [(bx, by, zmax, {key: v for key, v in has_water.items() if key[0] == zmax
                             and key[1] >> (zmax - BLOCK) == bx and key[2] >> (zmax - BLOCK) == by})
            for by in range(nb) for bx in range(nb) if states[BLOCK][by, bx] != 1]
    tiles = {}
    block_sums = {}
    t0 = time.time()
    with Pool(jobs, initializer=_init, initargs=(str(cache),)) as pool:
        for n, (bx, by, out, s) in enumerate(pool.imap_unordered(block_job, todo)):
            tiles.update(out)
            block_sums[(bx, by)] = s
            print(f"\r  blocks {n + 1}/{len(todo)}  tiles {len(tiles)}  ({time.time() - t0:.0f}s)", end="", flush=True)
    print()
    sums = block_sums
    for z in range(BLOCK - 1, -1, -1):
        parent = {}
        n = 1 << z
        for y in range(n):
            for x in range(n):
                ch = {(a, b): sums.get((2 * x + a, 2 * y + b)) for a in (0, 1) for b in (0, 1)}
                if all(v is None for v in ch.values()):
                    continue
                s = down(ch)
                parent[(x, y)] = s
                rgba = encode(s)
                if rgba is not None:
                    tiles[(z, x, y)] = png_b64(rgba)
        sums = parent
    return tiles


# ---------------------------------------------------------------- the regional model
MODEL_LO, MODEL_HI, WIDTH_HI = -2.0, 3.0, 5.0
SMOOTH_KM = 70.0     # Gaussian weights between cell centres (an r3 cell is about 110 km across)


def build_model():
    """A smooth surface through the centres of the model cells, so no cell edge is ever drawn.

    The value at a point is the Gaussian-weighted mean, in log space, of the neighbouring cell
    centres (great-circle distance, SMOOTH_KM). Points farther than 2.5 cell radii from every
    centre stay empty, so the surface never runs inland or past the modelled sea.
    """
    import pyarrow.parquet as pq
    from scipy.spatial import cKDTree
    cols = ["h3_index", "lat", "lon", "ocean_area_km2", "basin_id", "depth_mean_m", "tid26_direct_frac",
            "p_detect_mean", "expected_unfound_mean", "expected_unfound_q05", "expected_unfound_q95",
            "blind_spot_score", "n_hydro"]
    rows = [r for r in pq.read_table(MODEL, columns=cols).to_pylist() if r["ocean_area_km2"]]
    rows.sort(key=lambda r: r["h3_index"])
    R = 6371.0

    def xyz(lat, lon):
        la, lo = np.radians(lat), np.radians(lon)
        return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)
    lat = np.array([r["lat"] for r in rows])
    lon = np.array([r["lon"] for r in rows])
    dens = np.array([r["expected_unfound_mean"] / r["ocean_area_km2"] * 1000 for r in rows])
    val = np.log10(np.maximum(dens, 10 ** MODEL_LO))
    wid = np.log10(np.maximum([r["expected_unfound_q95"] for r in rows], 1e-9) /
                   np.maximum([r["expected_unfound_q05"] for r in rows], 1e-9))
    meas = np.array([r["tid26_direct_frac"] for r in rows])
    tree = cKDTree(xyz(lat, lon))
    n = MODEL_N
    ys = (np.arange(n) + 0.5) / n
    lats = np.degrees(np.arctan(np.sinh(math.pi * (1 - 2 * ys))))
    lons = -180 + 360 * (np.arange(n) + 0.5) / n
    rgb = np.zeros((n, n, 3), np.uint8)
    reach = 2.5 * 62.0 / R          # 2.5 r3 radii from the nearest centre: reaches the coast, which the page masks
    t0 = time.time()
    for j in range(0, n, 64):
        la = np.repeat(lats[j:j + 64], n)
        lo = np.tile(lons, min(64, n - j))
        d, k = tree.query(xyz(la, lo), k=12, distance_upper_bound=4 * SMOOTH_KM / R)
        ok = d[:, 0] <= reach
        dkm = np.where(np.isfinite(d), d * R, np.inf)
        w = np.exp(-0.5 * (dkm / SMOOTH_KM) ** 2)
        k = np.where(np.isfinite(d), k, 0)
        ws = w.sum(1)
        ok &= ws > 0
        with np.errstate(invalid="ignore", divide="ignore"):
            v = (w * val[k]).sum(1) / ws
            wd = (w * wid[k]).sum(1) / ws
            ms = (w * meas[k]).sum(1) / ws
        block = np.zeros((len(la), 3), np.uint8)
        block[:, 0] = np.where(ok, np.clip(np.rint(1 + 254 * (np.clip(v, MODEL_LO, MODEL_HI) - MODEL_LO) / (MODEL_HI - MODEL_LO)), 1, 255), 0)
        block[:, 1] = np.where(ok, np.clip(np.rint(255 * np.clip(wd, 0, WIDTH_HI) / WIDTH_HI), 0, 255), 0)
        block[:, 2] = np.where(ok, np.clip(np.rint(255 * np.clip(ms, 0, 1)), 0, 255), 0)
        rgb[j:j + 64] = block.reshape(-1, n, 3)
        print(f"\r  model surface {min(1, (j + 64) / n):5.1%} ({time.time() - t0:.0f}s)", end="", flush=True)
    print()
    buf = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buf, "PNG", optimize=True)
    basins = sorted({r["basin_id"] or "" for r in rows})
    cells = []
    for r in rows:
        cells.append([round(r["lat"], 3), round(r["lon"], 3), round(r["ocean_area_km2"]),
                      round(r["expected_unfound_mean"], 3), round(r["expected_unfound_q05"], 3),
                      round(r["expected_unfound_q95"], 3), round(r["p_detect_mean"], 4),
                      round(r["tid26_direct_frac"], 4), int(r["n_hydro"]),
                      round(r["blind_spot_score"], 1),
                      None if r["depth_mean_m"] is None or not math.isfinite(r["depth_mean_m"]) else round(r["depth_mean_m"]),
                      basins.index(r["basin_id"] or "")])
    print(f"  model: {len(rows)} cells, log10 unrecorded per 1,000 km2 {val.min():.2f} .. {val.max():.2f}, "
          f"median {np.median(val):.2f}; drawn range {MODEL_LO} .. {MODEL_HI}")
    return base64.b64encode(buf.getvalue()).decode("ascii"), cells, basins


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", type=Path, default=Path(tempfile.gettempdir()) / "wreck-atlas-web-cache")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    ap.add_argument("--zmax", type=int, default=6)
    ap.add_argument("--skip-tiles", action="store_true", help="rebuild only the model files")
    args = ap.parse_args()
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    os.chmod(OUT.parent, 0o700)
    os.chmod(OUT, 0o700)

    def write(name, text):
        p = OUT / name
        tmp = p.with_suffix(".tmp")
        tmp.write_text(text)
        tmp.chmod(0o600)
        tmp.replace(p)
        return len(text)

    if not args.skip_tiles:
        print(f"· sea-floor tiles, levels 0..{args.zmax}")
        tiles = build_tiles(args.cache, args.zmax, args.jobs)
        for f in OUT.glob("p*.js"):
            f.unlink()
        packs = {}
        for (z, x, y) in tiles:
            s = max(0, min(PACK_SHIFT, z))
            packs.setdefault((z, x >> s, y >> s), []).append((x, y))
        total = 0
        keys = []
        for (z, bx, by), lst in sorted(packs.items()):
            key = f"{z}_{bx}_{by}"
            body = {f"{x},{y}": tiles[(z, x, y)] for (x, y) in sorted(lst)}
            total += write(f"p{key}.js", "WA_SEA_PACK(" + json.dumps(key) + "," + json.dumps(body, separators=(",", ":")) + ");\n")
            keys.append(key)
        present = []
        for z in range(args.zmax + 1):
            n = 1 << z
            bits = np.zeros(n * n, np.uint8)
            for (zz, x, y) in tiles:
                if zz == z:
                    bits[y * n + x] = 1
            present.append(base64.b64encode(np.packbits(bits, bitorder="little").tobytes()).decode("ascii"))
        index = {
            "zmax": args.zmax, "tile": TILE, "packShift": PACK_SHIFT, "packs": keys, "present": present,
            "depthMax": DEPTH_MAX,
            "source": "GEBCO Compilation Group (2026) GEBCO 2026 Grid and TID Grid, doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa",
        }
        write("index.js", "/* generated by web/tools/build_sea_floor.py — do not edit */\nwindow.WA_SEA_INDEX=" +
              json.dumps(index, separators=(",", ":")) + ";\n")
        print(f"  {len(tiles)} tiles in {len(keys)} packs, {total / 1e6:.1f} MB ({time.time() - t0:.0f}s)")

    print("· regional model")
    png, cells, basins = build_model()
    write("model.js", "/* generated by web/tools/build_sea_floor.py — do not edit */\nWA_SEA_MODEL(" +
          json.dumps({"n": MODEL_N, "png": png, "lo": MODEL_LO, "hi": MODEL_HI, "widthHi": WIDTH_HI,
                      "smoothKm": SMOOTH_KM}, separators=(",", ":")) + ");\n")
    keys = ["lat", "lon", "area", "unfound", "q05", "q95", "pDetect", "direct", "recorded", "blindRank", "depth", "basin"]
    write("cells.js", "/* generated by web/tools/build_sea_floor.py — do not edit */\nWA_SEA_CELLS(" +
          json.dumps({"keys": keys, "res": 3, "basins": basins, "rows": cells}, separators=(",", ":")) + ");\n")
    print(f"· done ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
