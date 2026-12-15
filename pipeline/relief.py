"""Pre-cutoff terrain features using the historical NOAA ETOPO1 (not ETOPO 2022)."""

import gzip
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import h3.api.basic_int as h3
import netCDF4
import numpy as np
import pandas as pd
from scipy.ndimage import binary_erosion
from scipy.spatial import cKDTree

from pipeline.acquire import fetch
from pipeline.basins import sphere
from pipeline.normalize import WORK
from pipeline.product import save

URL = "https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO1/data/ice_surface/cell_registered/netcdf/ETOPO1_Ice_c_gmt4.grd.gz"
PATH = WORK / "temporal" / "etopo1_r4.parquet"
FEATURES = [
    "etopo_coast",
    "etopo_log_depth",
    "etopo_log_relief",
    "etopo_shallow",
    "etopo_land",
]


def elevation(path):
    with TemporaryDirectory(dir=WORK) as tmp:
        file = Path(tmp) / "relief.nc"
        with gzip.open(path, "rb") as src, file.open("wb") as dest:
            shutil.copyfileobj(src, dest, 1024**2)
        with netCDF4.Dataset(file) as ds:
            z = ds.variables["z"]
            x, y = [np.array(ds.variables[dim][:]) for dim in z.dimensions[::-1]]
            if (
                z.shape != (10800, 21600)
                or not np.isclose(abs(y[1] - y[0]), 1 / 60, atol=1e-5)
                or not np.isclose(x[0], -180 + 1 / 120)
            ):
                raise ValueError("Unexpected ETOPO1 grid")
            if not np.isclose(abs(y[0]), 90 - 1 / 120):
                raise ValueError("Shifted latitude")
            arr = np.asarray(z[:], dtype=np.int16)
            if arr.min() < -12000 or arr.max() > 10000:
                raise ValueError("ETOPO1 nodata")
            return arr if y[1] > y[0] else arr[::-1]


def compute():
    src = fetch("etopo1.grd.gz", URL)
    z = elevation(src)
    ocean = z < 0
    # Border water cells supply a historical proxy for the coastline.
    interior = binary_erosion(ocean, border_value=1)
    a, b = np.nonzero(ocean & ~interior)
    del interior, ocean
    tree = cKDTree(sphere((a + 0.5) / 60 - 90, (b + 0.5) / 60 - 180))
    d = pd.read_parquet(
        WORK / "spatial/h3_r4_ocean_features.parquet",
        columns=["h3_index", "lat", "lon"],
    )
    km = 12742.0176 * np.arcsin(np.clip(tree.query(sphere(d.lat, d.lon))[0] / 2, 0, 1))
    d["etopo_coast"] = np.log1p(km)
    results = []
    for i in range(0, len(d), 4096):
        cells = d.h3_index.iloc[i : i + 4096]
        # Deterministic equal-child sample. A pentagon has fewer children.
        sets = [h3.cell_to_children(int(c, 16), 6) for c in cells]
        n = np.array(list(map(len, sets)))
        starts = np.cumsum(n) - n
        lat, lon = np.array([h3.cell_to_latlng(v) for values in sets for v in values]).T
        values = z[
            np.clip(((lat + 90) * 60).astype(int), 0, 10799),
            ((lon + 180) * 60).astype(int) % 21600,
        ]
        depth = np.maximum(0, -values)
        count = np.add.reduceat(values < 0, starts)
        mean = np.add.reduceat(depth, starts) / np.maximum(count, 1)
        relief = np.maximum.reduceat(depth, starts) - np.minimum.reduceat(depth, starts)
        shallow = np.add.reduceat((depth > 0) & (depth <= 30), starts) / n
        results.append(
            np.column_stack([np.log1p(mean), np.log1p(relief), shallow, 1 - count / n])
        )
    d[FEATURES[1:]] = np.concatenate(results)
    if not np.isfinite(d[FEATURES]).all().all():
        raise ValueError("Invalid ETOPO covariates")
    save(d[["h3_index", *FEATURES]], PATH)
    print(len(d), d[FEATURES].mean().round(3).to_dict())


if __name__ == "__main__":
    compute()
