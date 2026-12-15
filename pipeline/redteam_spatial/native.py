"""Check independent pixel membership around a random sample of mixed coastal cells.

The denominator uses every native centre within the cell. For the numerator,
reconstruct raw negative terrain and separately measure boundary-connected water
within a padded window. The true global component must lie between these bounds.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import h3
import netCDF4
import numpy as np
import pandas as pd
from scipy import ndimage

from pipeline.acquire import atomic, sha
from pipeline.spatial.build_h3_grid import _open_gebco_nc_from_zip
from pipeline.spatial.config import INTERIM_DIR, RAW_DIR, SOURCES


def check(grid, latitude, longitude, row):
    boundary = np.asarray(h3.cell_to_boundary(row.h3_index))
    a, b = boundary.min(0)
    c, d = boundary.max(0)
    lo = np.searchsorted(latitude, a) - 6
    hi = np.searchsorted(latitude, c) + 6
    left = np.searchsorted(longitude, b) - 6
    right = np.searchsorted(longitude, d) + 6
    z = np.asarray(grid[lo:hi, left:right])
    lat = latitude[lo:hi]
    lon = longitude[left:right]
    spatial = np.array(
        [
            [h3.latlng_to_cell(y, x, row.h3_res) == row.h3_index for x in lon]
            for y in lat
        ]
    )
    if spatial.sum() != row.n_total_pixels:
        raise ValueError("Dry/wet surface support differs")
    negative = z < 0
    labels, n = ndimage.label(negative, np.ones((3, 3)))
    border = np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]]
    sea = negative & np.isin(labels, border[border > 0])
    # Anything connected to the global ocean must reach the window boundary.
    if (sea & spatial).sum() < row.n_ocean_pixels:
        raise ValueError("Too many connected pixels")
    w = np.cos(np.radians(lat))[:, None]
    wet_share = (w * sea * spatial).sum() / (w * spatial).sum()
    if wet_share + 2e-7 < row.ocean_frac:
        raise ValueError("Water fraction exceeds local upper bound")
    return int((spatial & negative).sum() - row.n_ocean_pixels), abs(
        wet_share - row.ocean_frac
    )


def main():
    out = {}
    with TemporaryDirectory(dir=INTERIM_DIR) as folder:
        path = RAW_DIR / SOURCES["gebco_2026_grid"]["filename"]
        out["grid_sha256"] = sha(path)
        src = _open_gebco_nc_from_zip(path, Path(folder))
        with netCDF4.Dataset(src) as f:
            lat = np.asarray(f.variables["lat"][:])
            lon = np.asarray(f.variables["lon"][:])
            for level in (4, 5):
                file = INTERIM_DIR / f"_native_v2_base_r{level}.parquet"
                data = pd.read_parquet(file)
                mixed = data[
                    data.ocean_frac.between(0.02, 0.98)
                    & (data.lat.abs() < 75)
                    & (data.lon.abs() < 177)
                ]
                sample = mixed.sort_values("h3_index").sample(
                    n=128, random_state=2620 + level
                )
                excluded, err = np.array(
                    [
                        check(f.variables["elevation"], lat, lon, r)
                        for r in sample.itertuples()
                    ]
                ).T
                out[level] = dict(
                    sha256=sha(file),
                    sample=len(sample),
                    pixels_checked=int(sample.n_total_pixels.sum()),
                    wet_pixels=int(sample.n_ocean_pixels.sum()),
                    excluded_subzero=int(excluded.sum()),
                    agrees_with_local_mask=int((err <= 2e-7).sum()),
                    max_local_difference=float(err.max()),
                )
    dst = INTERIM_DIR.parent / "redteam_spatial" / "native.json"
    dst.parent.mkdir(exist_ok=True)
    atomic(dst, json.dumps(out, indent=2).encode())
    print(out)


if __name__ == "__main__":
    main()
