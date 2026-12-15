"""Build disjoint 4 m evaluation cells. All projected coordinates stay private."""

import json
import math
import os
import subprocess
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio as rio
from acquire import POINTS, PRIVATE, RAW, WORK, save, sha
from blue import contributors
from pyproj import CRS, Transformer
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window, from_bounds

# Each region has a separate metric CRS and a single lattice, including overlapping surveys.
REGIONS = {
    "atlantic": 32618,
    "gulf": 32616,
    "pacific": 32610,
    "lakes": 32617,
    "ireland": 32629,
    "fremantle": 32750,
    "sydney": 32756,
    "victoria": 32754,
}
SIZE = 1536
METRES = 4
SOURCES = ("ENC", "AWOIS", "INFOMAR", "UKHO")
GRID = PRIVATE / "grid"
EXT_GRID = PRIVATE / "extension"
PILOT_TILES = set(json.loads(Path(__file__).with_name("pilot_tiles.json").read_bytes()))


def secure():
    if subprocess.run(
        ["git", "check-ignore", "-q", str(PRIVATE / "probe")], check=False
    ).returncode:
        raise RuntimeError("Restricted tree must be ignored")
    if subprocess.check_output(["git", "ls-files", "data/restricted/"]):
        raise RuntimeError("Restricted data already tracked")
    os.umask(0o077)
    GRID.mkdir(parents=True, exist_ok=True)


def horizontal(src):
    crs = CRS(src.crs)
    return crs.sub_crs_list[0] if crs.is_compound else crs


@lru_cache
def mapper(origin, dest):
    return Transformer.from_crs(origin, dest, always_xy=True)


def region(path, src):
    if path.name.startswith("ie_"):
        return "ireland"
    if path.name.startswith(("au_", "depth_")):
        if "Sydney" in path.name or "Shellharbour" in path.name:
            return "sydney"
        if "Fremantle" in path.name:
            return "fremantle"
        if path.name.startswith(("depth_Peterborough", "depth_Port_")):
            return "victoria"
        raise ValueError("Unassigned Australian survey")
    x, y = mapper(horizontal(src), 4326).transform(
        *src.xy(src.height // 2, src.width // 2)
    )
    if x < -110:
        return "pacific"
    if y < 32:
        return "gulf"
    if x < -77 and y > 41:
        return "lakes"
    return "atlantic"


def inputs(expanded=False):
    return (
        sorted(p for p in RAW.glob("BH*.tiff") if expanded or p.name in PILOT_TILES)
        + sorted(WORK.glob("ie_*.tif"))
        + sorted(
            p
            for p in WORK.glob("au_*_1.tif")
            if p.name.startswith(("au_Sydney", "au_Fremantle"))
        )
        + (sorted(WORK.glob("depth_*.tif")) if expanded else [])
    )


def points():
    df = pd.read_parquet(POINTS)
    df = df[
        df.source.isin(SOURCES) & df.lat.between(-90, 90) & df.lon.between(-180, 180)
    ].copy()
    if df.duplicated(["source", "source_id"]).any():
        raise ValueError("Duplicate public identifiers")
    return df


def eligibility(path):
    return {
        int(a["value"]): a["source_survey_id"]
        for a in contributors(path.with_suffix(".xml"))
    }


def read(src, window, allowed=None):
    z = src.read(1, window=window, masked=True).filled(np.nan)
    if allowed is not None:
        ids = src.read(3, window=window)
        z[~np.isin(ids, list(allowed))] = np.nan
    # NAVD88 is an elevation datum. A lake bottom can lie above sea level.
    ceiling = (
        250 if allowed is not None and region(Path(src.name), src) == "lakes" else 0
    )
    z[(z >= ceiling) | (z < -11000)] = np.nan
    return z


def warp(src, crs, box, affine, band=1, allowed=None):
    # An integer source window with halo keeps memory bounded even for sparse large surveys.
    w = from_bounds(
        *transform_bounds(crs, horizontal(src), *box), transform=src.transform
    )
    w = Window(
        math.floor(w.col_off) - 3,
        math.floor(w.row_off) - 3,
        math.ceil(w.width) + 7,
        math.ceil(w.height) + 7,
    )
    if not rio.windows.intersect(w, Window(0, 0, src.width, src.height)):
        return
    w = w.intersection(Window(0, 0, src.width, src.height))
    if band == 1:
        z = read(src, w, allowed)
    else:
        z = src.read(abs(band), window=w, masked=True).filled(np.nan)
    if not np.any(np.isfinite(z)):
        return
    dest = np.full((SIZE, SIZE), np.nan, dtype="f4")
    reproject(
        z,
        dest,
        src_transform=src.window_transform(w),
        src_crs=horizontal(src),
        dst_transform=affine,
        dst_crs=crs,
        src_nodata=np.nan,
        dst_nodata=np.nan,
        resampling=Resampling.average
        if src.name.endswith(".tif")
        else Resampling.nearest,
    )
    return dest


def build(expanded=False):
    secure()
    cells = defaultdict(list)
    size = SIZE * METRES
    sources = inputs(expanded)
    directory = EXT_GRID if expanded else GRID
    directory.mkdir(exist_ok=True)
    for p in sources:
        with rio.open(p) as src:
            basin = region(p, src)
            left, bottom, right, top = transform_bounds(
                horizontal(src), REGIONS[basin], *src.bounds
            )
            for col in range(math.floor(left / size), math.ceil(right / size)):
                for row in range(math.floor(bottom / size), math.ceil(top / size)):
                    cells[basin, col, row].append(p)
    paths = []
    summary = defaultdict(int)
    for (basin, col, row), files in sorted(cells.items()):
        crs = REGIONS[basin]
        box = (col * size, row * size, (col + 1) * size, (row + 1) * size)
        transform = from_origin(box[0], box[3], METRES, METRES)
        cube = np.full((3, SIZE, SIZE), np.nan, dtype="f4")
        for path in files:
            with rio.open(path) as src:
                blue = path.suffix == ".tiff"
                z = warp(
                    src,
                    crs,
                    box,
                    transform,
                    allowed=eligibility(path) if blue else None,
                )
                if z is None:
                    continue
                use = np.isfinite(z) & ~np.isfinite(cube[0])
                if not use.any():
                    continue
                cube[0, use] = z[use]
                if blue:
                    u = warp(src, crs, box, transform, band=2)
                    if u is not None:
                        cube[1, use] = u[use]
                elif basin == "ireland":
                    bs = WORK / path.name.replace("ie_", "bs_", 1)
                    if bs.exists():
                        with rio.open(bs) as bs_src:
                            b = warp(bs_src, crs, box, transform, band=-1)
                            if b is not None:
                                cube[2, use] = b[use]
        measured = np.isfinite(cube[0]).sum()
        if measured < 1000:
            continue
        summary[basin] += int(measured)
        out = directory / f"{basin}_{col}_{row}.tif"
        with rio.open(
            out,
            "w",
            driver="GTiff",
            crs=crs,
            transform=transform,
            count=3,
            width=SIZE,
            height=SIZE,
            tiled=True,
            dtype="float32",
            nodata=np.nan,
            compress="deflate",
            zlevel=1,
            predictor=3,
            sparse_ok=True,
        ) as ds:
            ds.write(cube)
        paths.append(out.name)
        if len(paths) % 50 == 0:
            print("cells", len(paths), dict(summary), flush=True)
    save(PRIVATE / ("extension.json" if expanded else "cells.json"), paths)
    save(
        WORK / ("coverage_ext.json" if expanded else "coverage.json"),
        {
            "cells": len(paths),
            "pixels": summary,
            "inputs": len(sources),
            "points_sha256": sha(POINTS),
        },
    )


if __name__ == "__main__":
    with rio.Env(GDAL_CACHEMAX=256 * 1024**2):
        import sys

        build("--expanded" in sys.argv)
