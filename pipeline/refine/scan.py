"""Read frozen grids, never modify them. python -B -m pipeline.refine.scan"""

import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio as rio
from pyproj import Proj
from rasterio.windows import Window

from .profiles import PAD, STEP, scan

OUT = Path("data/restricted/refine")
OLD = Path("data/restricted/mbes")
GRID = OLD / "extension"
METRICS = Path("pipeline/mbes/metrics.json")
EA = Path("pipeline/uk_survey/external_metrics.json")
SIZE = 1536
EPSG = {
    "atlantic": 32618,
    "gulf": 32616,
    "pacific": 32610,
    "lakes": 32617,
    "ireland": 32629,
    "fremantle": 32750,
    "sydney": 32756,
    "victoria": 32754,
    "uk": 27700,
}
TRAIN = ["atlantic", "gulf", "ireland", "lakes", "pacific"]
AU = ["fremantle", "sydney", "victoria"]


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def guard():
    os.umask(0o077)
    if OUT.resolve() != Path.cwd() / OUT or not __debug__:
        raise RuntimeError("Requires assertions and a local private tree")
    subprocess.run(["git", "check-ignore", "-q", str(OUT / "test")], check=True)
    assert not subprocess.check_output(["git", "ls-files", "data/restricted/"])
    OUT.mkdir(exist_ok=True)
    assert (
        sha(METRICS)
        == "227f9cabdcaa2f62cb0be672b83d53283dee355ce3c435b2c65d5e03de0dc915"
    )
    assert sha(EA) == "e8bfd26a7734b3f1941c2311dcf5fded8c58b8d9d15f745189a5efd618f3310c"
    assert (
        sha(OLD / "manifest.json")
        == "81c96fdd93875fdd3709f33fda5dbc70d0b1ab90b573da37e9fbf822f773e112"
    )
    assert sha(OLD / "extension.json") == read(OLD / "manifest.json")["extension.json"]


def process(name, files, hashes):
    assert sha(GRID / name) == hashes["extension/" + name]
    key, col, row = name[:-4].split("_")
    col, row = int(col), int(row)
    z = np.full((SIZE + PAD * 2,) * 2, np.nan, "f4")
    dims = [(-1, SIZE - PAD, 0, PAD), (0, 0, PAD, SIZE), (1, 0, PAD + SIZE, PAD)]
    for dc, x, i, w in dims:
        for dr, y, j, h in dims:
            f = f"{key}_{col + dc}_{row - dr}.tif"
            if f in files:
                with rio.open(GRID / f) as src:
                    assert src.crs.to_epsg() == EPSG[key] and src.res == (STEP, STEP)
                    assert src.bounds.left == (col + dc) * SIZE * STEP
                    assert src.bounds.top == (row - dr + 1) * SIZE * STEP
                    z[j : j + h, i : i + w] = src.read(1, window=Window(x, y, w, h))
    # Crop empty margins only. Keep full halo around all measured interior pixels.
    finite = np.isfinite(z[PAD:-PAD, PAD:-PAD])
    yy, xx = [np.flatnonzero(finite.any(i)) for i in (1, 0)]
    top = (row + 1) * SIZE * STEP
    left = col * SIZE * STEP
    proj = Proj(EPSG[key])
    lon, lat = proj(left + SIZE * 2, top - SIZE * 2, inverse=True)
    scale = proj.get_factors(lon, lat).areal_scale
    pixels, part = scan(z[yy[0] : yy[-1] + 1 + PAD * 2, xx[0] : xx[-1] + 1 + PAD * 2])
    return pixels, scale, left + xx[0] * STEP, top - yy[0] * STEP, part


def collect(key, blocks, target, verify):
    pixels, area = 0, 0.0
    coords, features, old = [], [], []
    for n, scale, left, top, part in blocks:
        pixels += n
        area += n * STEP**2 / 1e6 / scale
        if part is None:
            continue
        y, x, baseline, F = part
        coords.append(
            np.column_stack([left + (x + 0.5) * STEP, top - (y + 0.5) * STEP])
        )
        features.append(F)
        old.append(baseline)
    xy, X, base = np.vstack(coords), np.vstack(features), np.concatenate(old)
    print(key, pixels, round(area, 6), len(xy), int(base.sum()), flush=True)
    assert pixels == target["pixels"] and abs(area - target["km2"]) < 1e-6
    assert base.sum() == target["proposals"]
    assert len(np.unique(xy, axis=0)) == len(xy)
    path = OUT / (key + ".npz")
    if verify:
        assert sha(path) == read(OUT / "features.json")[key]
        with np.load(path) as cached:
            for name, value in (
                ("xy", xy),
                ("X", X),
                ("base", base),
                ("pixels", pixels),
                ("area", area),
            ):
                assert np.array_equal(cached[name], value)
    else:
        np.savez(path, xy=xy, X=X, base=base, pixels=pixels, area=area)


def ea_grids(minimum=1):
    # Same 8x8 blocking as EA. No chart access.
    pins = read(Path("pipeline/uk_survey/snapshot.json"))
    for key in ("north", "south"):
        path = Path("data/interim/uk_survey") / f"ea_PM_1531_{key}.tif"
        assert sha(path) == pins["rasters"][key]
        with rio.open(path) as src:
            assert src.crs.to_epsg() == EPSG["uk"] and src.res == (0.5, 0.5)
            z = np.full((src.height // 8, src.width // 8), np.nan, "f4")
            for i in range(0, len(z), 64):
                h = min(len(z) - i, 64)
                v = src.read(
                    1, window=Window(0, 8 * i, src.width, 8 * h), masked=True
                ).filled(np.nan)
                ok = np.isfinite(v) & (v < 0) & (v >= -11000)
                shape = (h, 8, z.shape[1], 8)
                count = ok.reshape(shape).sum((1, 3))
                total = np.where(ok, v, 0).reshape(shape).sum((1, 3), dtype="f8")
                np.divide(total, count, where=count >= minimum, out=z[i : i + h])
            proj = Proj(src.crs)
            lon, lat = proj(*src.xy(src.height // 2, src.width // 2), inverse=True)
            scale = proj.get_factors(lon, lat).areal_scale
            yield key, z, scale, src.bounds.left, src.bounds.top


def british():
    for key, z, scale, left, top in ea_grids():
        n, part = scan(np.pad(z, PAD, constant_values=np.nan))
        assert n == read(EA)["any_measured"]["mosaics"][key]["pixels"]
        yield n, scale, left, top, part


def run(verify=False):
    guard()
    regions = read(METRICS)["regions_ext"]["regions"]
    files = set(read(OLD / "extension.json"))
    assert len(files) == 963
    hashes = read(OLD / "manifest.json")
    with ThreadPoolExecutor(3) as pool:
        for k in TRAIN + AU:
            names = sorted(f for f in files if f.startswith(k + "_"))
            collect(
                k,
                pool.map(lambda s: process(s, files, hashes), names),
                regions[k],
                verify,
            )
    uk = read(EA)["any_measured"]
    collect(
        "uk",
        british(),
        dict(uk, pixels=sum(a["pixels"] for a in uk["mosaics"].values())),
        verify,
    )
    if not verify:
        (OUT / "features.json").write_text(
            json.dumps({k: sha(OUT / (k + ".npz")) for k in EPSG})
        )


if __name__ == "__main__":
    run("--verify" in sys.argv)
