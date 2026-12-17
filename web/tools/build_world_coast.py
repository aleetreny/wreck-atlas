#!/usr/bin/env python3
"""Build the land-coverage tile pyramid of the world atlas from the GEBCO 2026 grids.

Inputs (public domain, GEBCO terms of use: free use with attribution):
  * data/raw/spatial/gebco_2026/GEBCO_2026.zip      15 arc-second elevation (ice surface)
  * data/raw/spatial/gebco_2026/gebco_2026_tid.zip  15 arc-second type identifier (TID)

Land and water. The TID grid codes every land cell 0 and every cell with a bathymetric
source (sea, and the lakes that GEBCO surveys, such as the Great Lakes, the Caspian or
Baikal) with a non-zero code. Water is therefore TID != 0, with two corrections:
  * south of 60 S, ice shelves whose surface stands above the sea are land, as on a chart;
  * water bodies cut off from the open ocean are kept only if they are large and either
    measured directly (TID 10-17, 70-72) or deep (median below -15 m). This drops the
    Dutch polders and similar low land that GEBCO fills with interpolated depths.

Output: web/data/coast/ (kept out of Git by the `data/` rule), owner-only.
  * index.js   per-level tile states (0 water, 1 land, 2 coast) for levels 0..LMAX
  * p<z>_<bx>_<by>.js   packs of 8-bit coverage PNG tiles (256 x 256, Web Mercator),
                        each pack defines window.WA_COAST_PACK(key, {"x,y": base64, ...})

Usage, from the repository root, with the project's analysis Python:
    python web/tools/build_world_coast.py [--cache DIR] [--jobs N]
The first run unzips the two grids into the cache (about 11 GB, outside the repository).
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
import zipfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
GEBCO_ZIP = ROOT / "data" / "raw" / "spatial" / "gebco_2026" / "GEBCO_2026.zip"
TID_ZIP = ROOT / "data" / "raw" / "spatial" / "gebco_2026" / "gebco_2026_tid.zip"
OUT = ROOT / "web" / "data" / "coast"

NLON, NLAT = 86400, 43200          # 15" grid, rows from the south
Z_HDR = 21596                      # HDF5 header of GEBCO_2026.nc before the lon array (checked below)
LMAX = 9                           # deepest level of the pyramid (z9: about 300 m per pixel at the equator)
TILE = 256
PACK_SHIFT = 4                     # a pack holds up to 16 x 16 tiles of one level
MERC_LAT = 85.0511287798066


def unzip_member(zpath: Path, member: str, cache: Path) -> Path:
    out = cache / member
    if out.exists():
        return out
    cache.mkdir(parents=True, exist_ok=True)
    print(f"  unzipping {member} into {cache}")
    with zipfile.ZipFile(zpath) as z, z.open(member) as src, open(out.with_suffix(".part"), "wb") as dst:
        while True:
            b = src.read(1 << 24)
            if not b:
                break
            dst.write(b)
    out.with_suffix(".part").rename(out)
    return out


def open_grids(cache: Path):
    zf = unzip_member(GEBCO_ZIP, "GEBCO_2026.nc", cache)
    tf = unzip_member(TID_ZIP, "GEBCO_2026_TID.nc", cache)
    raw = np.memmap(zf, dtype="u1", mode="r")
    if raw.shape[0] != Z_HDR + NLON * 8 + NLAT * 8 + NLON * NLAT * 2:
        raise SystemExit("Unexpected GEBCO_2026.nc size; refusing to guess offsets.")
    lon = np.frombuffer(raw[Z_HDR:Z_HDR + 16].tobytes(), "<f8")
    lat = np.frombuffer(raw[Z_HDR + NLON * 8:Z_HDR + NLON * 8 + 16].tobytes(), "<f8")
    if not (abs(lon[0] + 179.99791666) < 1e-6 and abs(lat[0] + 89.99791666) < 1e-6):
        raise SystemExit("Unexpected GEBCO layout; refusing to guess offsets.")
    z = np.memmap(zf, dtype="<i2", mode="r", offset=Z_HDR + NLON * 8 + NLAT * 8, shape=(NLAT, NLON))
    from scipy.io import netcdf_file
    nc = netcdf_file(tf, "r", mmap=True)
    tid = nc.variables["tid"]
    tlat = nc.variables["lat"]
    if tid.shape != (NLAT, NLON) or abs(float(tlat[0]) + 89.99791666) > 1e-6:
        raise SystemExit("Unexpected GEBCO TID layout.")
    return z, tid.data


# GEBCO fills the reclaimed land of the Netherlands with interpolated depths (TID 40-46, a few
# metres below sea level), which would draw the polders as a lace of small lakes. Inside this box,
# those cells are land; surveyed water (the IJsselmeer, the Wadden Sea, the estuaries) is kept.
POLDER_BOX = (51.2, 53.7, 3.2, 7.3)   # lat0, lat1, lon0, lon1


def polders(r0, r1, t, zz):
    la0, la1, lo0, lo1 = POLDER_BOX
    out = np.zeros(t.shape, bool)
    a0, a1 = max(r0, int((la0 + 90) * 240)), min(r1, int((la1 + 90) * 240))
    if a0 >= a1:
        return out
    c0, c1 = int((lo0 + 180) * 240), int((lo1 + 180) * 240)
    sub_t = t[a0 - r0:a1 - r0, c0:c1]
    sub_z = zz[a0 - r0:a1 - r0, c0:c1]
    out[a0 - r0:a1 - r0, c0:c1] = (sub_t >= 40) & (sub_t <= 46) & (sub_z > -8)
    return out


def build_land(cache: Path):
    """Full-resolution land mask (uint8 0/1, rows from the south), cached as a raw file."""
    land_path = cache / "land15_v2.u1"
    frac_path = cache / "land1m_v2.npy"
    if land_path.exists() and frac_path.exists():
        return np.memmap(land_path, dtype="u1", mode="r", shape=(NLAT, NLON)), np.load(frac_path)
    z, tid = open_grids(cache)
    t0 = time.time()
    # 1 · water candidates, and their share per 1' block (4 x 4 cells)
    B = 4
    nby, nbx = NLAT // B, NLON // B
    wfrac = np.zeros((nby, nbx), np.float32)
    direct = np.zeros((nby, nbx), np.float32)    # share of directly surveyed or pre-gridded water
    zmed = np.zeros((nby, nbx), np.float32)      # mean elevation of the block
    band = 2400
    for r0 in range(0, NLAT, band):
        r1 = min(NLAT, r0 + band)
        t = np.asarray(tid[r0:r1])
        zz = np.asarray(z[r0:r1])
        lat_r = -90 + (np.arange(r0, r1) + 0.5) / 240.0
        wat = t != 0
        shelf = (lat_r < -60)[:, None] & (zz > 0)
        wat &= ~shelf
        d = wat & (((t >= 10) & (t <= 17)) | (t >= 70))
        h = (r1 - r0) // B
        wfrac[r0 // B:r0 // B + h] = wat.reshape(h, B, nbx, B).mean(axis=(1, 3))
        direct[r0 // B:r0 // B + h] = d.reshape(h, B, nbx, B).mean(axis=(1, 3))
        zmed[r0 // B:r0 // B + h] = zz.reshape(h, B, nbx, B).mean(axis=(1, 3), dtype=np.float32)
        print(f"\r  water candidates {r1 / NLAT:5.1%}", end="", flush=True)
    print(f"  ({time.time() - t0:.0f}s)")

    # 2 · water bodies at 1': the open ocean, plus large enclosed bodies that are measured or deep
    wb = wfrac >= 0.5
    lab, n = ndimage.label(wb, structure=np.ones((3, 3), bool))
    # the grid wraps in longitude: join labels across the antimeridian
    pairs = np.unique(np.stack([lab[:, 0], lab[:, -1]], 1)[(lab[:, 0] > 0) & (lab[:, -1] > 0)], axis=0)
    parent = np.arange(n + 1)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for a, b in pairs:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    roots = np.array([find(i) for i in range(n + 1)])
    lab = roots[lab]
    ids = np.unique(lab[lab > 0])
    sizes = ndimage.sum(np.ones_like(wfrac), lab, ids)
    dshare = ndimage.mean(direct, lab, ids)
    zmean = ndimage.median(zmed, lab, ids)
    ocean = ids[np.argmax(sizes)]
    keep_ids = [ocean]
    dropped = 0
    for i, s, ds, zm in zip(ids, sizes, dshare, zmean):
        if i == ocean:
            continue
        if s >= 150 and (ds >= 0.3 or zm <= -15):
            keep_ids.append(i)
        elif s >= 150:
            dropped += 1
    keep = np.isin(lab, keep_ids)
    keep = ndimage.binary_dilation(keep, structure=np.ones((3, 3), bool))
    print(f"  water bodies {len(ids)}, kept {len(keep_ids)}, large ones dropped {dropped}")

    # 3 · full resolution land mask
    land = np.memmap(land_path.with_suffix(".part"), dtype="u1", mode="w+", shape=(NLAT, NLON))
    for r0 in range(0, NLAT, band):
        r1 = min(NLAT, r0 + band)
        t = np.asarray(tid[r0:r1])
        zz = np.asarray(z[r0:r1])
        lat_r = -90 + (np.arange(r0, r1) + 0.5) / 240.0
        wat = (t != 0) & ~((lat_r < -60)[:, None] & (zz > 0))
        wat &= ~polders(r0, r1, t, zz)
        k = np.repeat(np.repeat(keep[r0 // B:(r1 + B - 1) // B], B, axis=0), B, axis=1)[: r1 - r0]
        land[r0:r1] = (~(wat & k)).astype(np.uint8)
        print(f"\r  land mask {r1 / NLAT:5.1%}", end="", flush=True)
    land.flush()
    del land
    os.replace(land_path.with_suffix(".part"), land_path)
    land = np.memmap(land_path, dtype="u1", mode="r", shape=(NLAT, NLON))
    frac = np.zeros((nby, nbx), np.float32)
    for r0 in range(0, NLAT, band):
        r1 = min(NLAT, r0 + band)
        h = (r1 - r0) // B
        frac[r0 // B:r0 // B + h] = np.asarray(land[r0:r1]).reshape(h, B, nbx, B).mean(axis=(1, 3))
    np.save(frac_path, frac)
    print(f"  ({time.time() - t0:.0f}s)")
    return land, frac


# ---------------------------------------------------------------- Web Mercator
def tile_lat(y, z):
    """Latitude of the northern edge of tile row y (fractional allowed) at level z."""
    n = math.pi - 2 * math.pi * y / (1 << z)
    return math.degrees(math.atan(math.sinh(n)))


def tile_states(frac, z):
    """0 water, 1 land, 2 coast, from the 1' land shares (with one block of margin)."""
    n = 1 << z
    st = np.zeros((n, n), np.uint8)
    nby, nbx = frac.shape
    mixed = (frac > 0) & (frac < 1)
    landb = frac >= 1
    # summed-area tables for fast box tests
    def sat(a):
        s = np.zeros((a.shape[0] + 1, a.shape[1] + 1), np.int64)
        s[1:, 1:] = a.astype(np.int64).cumsum(0).cumsum(1)
        return s
    Sm, Sl = sat(mixed), sat(landb)

    def box(S, r0, r1, c0, c1):
        r0, r1 = max(0, r0), min(nby, r1)
        tot = 0
        # columns wrap
        segs = []
        if c1 - c0 >= nbx:
            segs += [(0, nbx)]
        elif c0 < 0:
            segs += [(c0 + nbx, nbx), (0, c1)]
        elif c1 > nbx:
            segs += [(c0, nbx), (0, c1 - nbx)]
        else:
            segs += [(c0, c1)]
        for a, b in segs:
            tot += S[r1, b] - S[r0, b] - S[r1, a] + S[r0, a]
        return tot, (r1 - r0) * sum(b - a for a, b in segs)

    for y in range(n):
        la0, la1 = tile_lat(y + 1, z), tile_lat(y, z)
        r0 = int(math.floor((la0 + 90) * 60)) - 1
        r1 = int(math.ceil((la1 + 90) * 60)) + 1
        for x in range(n):
            lo0 = -180 + 360 * x / n
            lo1 = lo0 + 360 / n
            c0 = int(math.floor((lo0 + 180) * 60)) - 1
            c1 = int(math.ceil((lo1 + 180) * 60)) + 1
            m, area = box(Sm, r0, r1, c0, c1)
            if m:
                st[y, x] = 2
                continue
            l, area = box(Sl, r0, r1, c0, c1)
            st[y, x] = 1 if l == area else (0 if l == 0 else 2)
    return st


_LAND = None


def _init(land_path):
    global _LAND
    _LAND = np.memmap(land_path, dtype="u1", mode="r", shape=(NLAT, NLON))


def leaf_tile(args):
    """Coverage of land (0..255) at the pixel centres of one tile of level LMAX, bilinear."""
    x, y = args
    z = LMAX
    n = 1 << z
    px = (np.arange(TILE) + 0.5) / TILE
    lon = -180 + 360 * (x + px) / n
    yy = y + px
    lat = np.degrees(np.arctan(np.sinh(math.pi - 2 * math.pi * yy / n)))
    col = (lon + 180) * 240 - 0.5
    row = (lat + 90) * 240 - 0.5
    r0 = int(math.floor(row.min())) - 1
    r1 = int(math.ceil(row.max())) + 2
    c0 = int(math.floor(col.min())) - 1
    c1 = int(math.ceil(col.max())) + 2
    rr = np.clip(np.arange(r0, r1), 0, NLAT - 1)
    cc = np.arange(c0, c1) % NLON
    win = _LAND[rr[0]:rr[-1] + 1][:, cc] if rr[-1] - rr[0] + 1 == len(rr) else _LAND[rr][:, cc]
    win = np.asarray(win, np.float32)
    R, C = np.meshgrid(row - r0, col - c0, indexing="ij")
    cov = ndimage.map_coordinates(win, [R, C], order=1, mode="nearest")
    return x, y, np.clip(np.rint(cov * 255), 0, 255).astype(np.uint8)


def png_b64(a):
    buf = io.BytesIO()
    Image.fromarray(a, "L").save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", type=Path, default=Path(tempfile.gettempdir()) / "wreck-atlas-web-cache")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    args = ap.parse_args()
    t0 = time.time()
    print("· land mask")
    land, frac = build_land(args.cache)
    land_path = args.cache / "land15_v2.u1"

    print("· tile states")
    states = {}
    for z in range(LMAX + 1):
        states[z] = tile_states(frac, z)
        print(f"  z{z}: coast tiles {(states[z] == 2).sum()}")

    print(f"· leaf tiles z{LMAX}")
    todo = [(int(x), int(y)) for y, x in zip(*np.nonzero(states[LMAX] == 2))]
    tiles = {LMAX: {}}
    with Pool(args.jobs, initializer=_init, initargs=(str(land_path),)) as pool:
        for i, (x, y, a) in enumerate(pool.imap_unordered(leaf_tile, todo, chunksize=64)):
            tiles[LMAX][(x, y)] = a
            if i % 2000 == 0:
                print(f"\r  {i}/{len(todo)}", end="", flush=True)
    print(f"\r  {len(todo)} tiles ({time.time() - t0:.0f}s)")

    # tiles whose coverage turned out constant are reclassified
    def settle(z):
        for (x, y), a in list(tiles[z].items()):
            if a.min() == 255:
                states[z][y, x] = 1
                del tiles[z][(x, y)]
            elif a.max() == 0:
                states[z][y, x] = 0
                del tiles[z][(x, y)]
    settle(LMAX)

    print("· parent levels")
    for z in range(LMAX - 1, -1, -1):
        tiles[z] = {}
        child = tiles[z + 1]
        cst = states[z + 1]
        n = 1 << z
        for y in range(n):
            for x in range(n):
                kids = [(2 * x + i, 2 * y + j) for j in (0, 1) for i in (0, 1)]
                ks = [cst[cy, cx] for cx, cy in kids]
                if all(k == 1 for k in ks):
                    states[z][y, x] = 1
                    continue
                if all(k == 0 for k in ks):
                    states[z][y, x] = 0
                    continue
                big = np.zeros((2 * TILE, 2 * TILE), np.float32)
                for (cx, cy), k in zip(kids, ks):
                    ox, oy = (cx - 2 * x) * TILE, (cy - 2 * y) * TILE
                    if k == 2:
                        big[oy:oy + TILE, ox:ox + TILE] = child[(cx, cy)]
                    elif k == 1:
                        big[oy:oy + TILE, ox:ox + TILE] = 255
                a = big.reshape(TILE, 2, TILE, 2).mean(axis=(1, 3))
                tiles[z][(x, y)] = np.clip(np.rint(a), 0, 255).astype(np.uint8)
                states[z][y, x] = 2
        settle(z)
        print(f"  z{z}: {len(tiles[z])} coast tiles")

    print("· packs")
    OUT.mkdir(parents=True, exist_ok=True)
    os.chmod(OUT.parent, 0o700)
    os.chmod(OUT, 0o700)
    for f in OUT.glob("*.js"):
        f.unlink()
    total = 0
    packs = {}
    for z in range(LMAX + 1):
        s = max(0, min(PACK_SHIFT, z))
        for (x, y) in tiles[z]:
            packs.setdefault((z, x >> s, y >> s), []).append((x, y))
    pack_list = []
    for (z, bx, by), lst in sorted(packs.items()):
        key = f"{z}_{bx}_{by}"
        body = {f"{x},{y}": png_b64(tiles[z][(x, y)]) for (x, y) in sorted(lst)}
        txt = "WA_COAST_PACK(" + json.dumps(key) + "," + json.dumps(body, separators=(",", ":")) + ");\n"
        p = OUT / f"p{key}.js"
        p.write_text(txt)
        p.chmod(0o600)
        total += len(txt)
        pack_list.append(key)
    # index: 2-bit states per tile, packed little-endian, base64 per level
    lv = []
    for z in range(LMAX + 1):
        a = states[z].ravel()
        pad = (-len(a)) % 4
        a = np.concatenate([a, np.zeros(pad, np.uint8)]).reshape(-1, 4)
        packed = (a[:, 0] | (a[:, 1] << 2) | (a[:, 2] << 4) | (a[:, 3] << 6)).astype(np.uint8)
        lv.append(base64.b64encode(packed.tobytes()).decode("ascii"))
    index = {"lmax": LMAX, "tile": TILE, "packShift": PACK_SHIFT, "states": lv, "packs": pack_list,
             "source": "GEBCO Compilation Group (2026) GEBCO 2026 Grid, doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa"}
    txt = "/* generated by web/tools/build_world_coast.py — do not edit */\nwindow.WA_COAST_INDEX=" + \
        json.dumps(index, separators=(",", ":")) + ";\n"
    (OUT / "index.js").write_text(txt)
    (OUT / "index.js").chmod(0o600)
    print(f"  {len(pack_list)} packs, {total / 1e6:.1f} MB, index {len(txt) / 1e3:.0f} kB  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
