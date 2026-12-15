"""Local-only access to frozen benchmark inputs. Keep all individual rows private."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import rasterio as rio
from rasterio.windows import Window

from pipeline.refine.scan import (
    EA,
    EPSG,
    GRID,
    METRICS,
    OLD,
    OUT,
    SIZE,
    STEP,
    ea_grids,
    read,
    sha,
)

PRIVATE = Path("data/restricted/seafloor_v2")
WORK = Path("data/interim/seafloor_v2")
REFINE = Path("pipeline/refine/metrics.json")
REFINE_SHA = "1720cc7c8b89ca1bd8cd486714e67ef94c98919ac03e0b5c17f53f91c2adb512"
TRANSFER = Path("pipeline/transfer/metrics.json")
SUPERVISED = PRIVATE / "supervised.npz"
SPAN = SIZE * STEP
HALO = 32


def guard(extra=0):
    os.umask(0o077)
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    assert Path.cwd() == Path(__file__).resolve().parents[2]
    for dest in (PRIVATE, WORK):
        assert dest.resolve() == Path.cwd() / dest
        subprocess.run(["git", "check-ignore", "-q", str(dest / "probe")], check=True)
        dest.mkdir(exist_ok=True)
        assert not any(p.is_symlink() for p in dest.rglob("*"))
    assert not subprocess.check_output(["git", "ls-files", "data/restricted/"])
    for p in (PRIVATE, *PRIVATE.rglob("*")):
        assert p.stat().st_mode & 0o777 == (0o700 if p.is_dir() else 0o600)
    used = sum(
        p.stat().st_size for d in (PRIVATE, WORK) for p in d.rglob("*") if p.is_file()
    )
    assert (
        used + extra <= 5 * 2**30 and shutil.disk_usage(".").free >= 30 * 2**30 + extra
    )
    assert sha(REFINE) == REFINE_SHA
    assert (
        sha(TRANSFER)
        == "00794a9e005513cabe6cccd7476555b11681e96bef5a1b89b1bc9ff053bc540e"
    )
    meta = read(REFINE)
    assert (
        meta["geography"]["shared_ids"]
        == meta["geography"]["overlapping_spheres_between_grids"]
        == 0
    )
    pins = meta["inputs"]
    assert sha(METRICS) == pins["mbes"] and sha(EA) == pins["ea"]
    assert sha(OLD / "manifest.json") == pins["manifest"]
    assert sha(OLD / "extension.json") == read(OLD / "manifest.json")["extension.json"]


def save_summary(name, summary):
    text = json.dumps(summary, indent=2, sort_keys=True, allow_nan=False)
    with NamedTemporaryFile("w", dir=WORK, delete=False) as dest:
        dest.write(text + "\n")
    os.replace(dest.name, WORK / name)


def frozen(k, features=False):
    path = OUT / f"{k}.npz"
    assert sha(path) == read(REFINE)["inputs"]["features"][k]
    with np.load(path, allow_pickle=False) as f:
        return {key: f[key] for key in f.files if features or key != "X"}


def extract(z, xy, left, top, halo):
    """Center pixel [32,32]. Keep missing cells as NaN including true grid edges."""
    y = (top - xy[:, 1]) / STEP - 0.5
    x = (xy[:, 0] - left) / STEP - 0.5
    assert np.all(y == np.rint(y)) and np.all(x == np.rint(x))
    y, x = y.astype(int) + halo, x.astype(int) + halo
    assert (y >= HALO).all() and (x >= HALO).all()
    assert (y + HALO <= len(z)).all() and (x + HALO <= z.shape[1]).all()
    assert np.isfinite(z[y, x]).all()
    delta = np.arange(-HALO, HALO)
    return z[y[:, None, None] + delta[:, None], x[:, None, None] + delta]


def windows(k, xy):
    """Yield (ordered row indices, physical patches) by owner block, reading exact halos."""
    seen = np.zeros(len(xy), bool)
    if k == "uk":
        for _, z, _, left, top in ea_grids():
            idx = np.flatnonzero(
                (xy[:, 0] >= left)
                & (xy[:, 0] < left + z.shape[1] * STEP)
                & (xy[:, 1] <= top)
                & (xy[:, 1] > top - len(z) * STEP)
            )
            assert not seen[idx].any()
            seen[idx] = True
            yield (
                idx,
                extract(
                    np.pad(z, HALO, constant_values=np.nan), xy[idx], left, top, HALO
                ),
            )
    else:
        hashes = read(OLD / "manifest.json")
        files = set(read(OLD / "extension.json"))
        verified = set()
        cells, group = np.unique(
            np.floor(xy / SPAN).astype(int), axis=0, return_inverse=True
        )
        group = group.reshape(-1)
        dims = [
            (-1, SIZE - HALO, 0, HALO),
            (0, 0, HALO, SIZE),
            (1, 0, SIZE + HALO, HALO),
        ]
        for i, (col, row) in enumerate(cells):
            idx = np.flatnonzero(group == i)
            seen[idx] = True
            z = np.full((SIZE + 2 * HALO,) * 2, np.nan, "f4")
            for dc, x, a, w in dims:
                for dr, y, b, h in dims:
                    name = f"{k}_{col + dc}_{row - dr}.tif"
                    if name not in files:
                        continue
                    if name not in verified:
                        assert sha(GRID / name) == hashes["extension/" + name]
                        verified.add(name)
                    with rio.open(GRID / name) as src:
                        assert src.crs.to_epsg() == EPSG[k] and src.res == (STEP, STEP)
                        assert src.bounds.left == (col + dc) * SPAN
                        assert src.bounds.top == (row - dr + 1) * SPAN
                        z[b : b + h, a : a + w] = src.read(1, window=Window(x, y, w, h))
            yield idx, extract(z, xy[idx], col * SPAN, (row + 1) * SPAN, HALO)
    assert seen.all()
