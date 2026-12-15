"""Surface analysis basins from NOAA WOA23 Appendix 1. Never move an input point."""

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from pipeline.acquire import RAW

BASINS = {
    1: "Atlantic Ocean",
    2: "Pacific Ocean",
    3: "Indian Ocean",
    4: "Mediterranean Sea",
    5: "Baltic Sea",
    6: "Black Sea",
    7: "Red Sea",
    8: "Persian Gulf",
    9: "Hudson Bay",
    10: "Southern Ocean",
    11: "Arctic Ocean",
    12: "Sea of Japan",
    53: "Caspian Sea",
    56: "Bay of Bengal",
    59: "Chiloe",
}


def sphere(lat, lon):
    a, b = np.radians(lat), np.radians(lon)
    return np.column_stack([np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)])


def surface(core, grid=None):
    if grid is None:
        grid = pd.read_csv(RAW / "basinmask_04.msk", skiprows=1, usecols=[0, 1, 2])
    wet = grid[grid.Basin_0m.gt(0)]
    if not set(wet.Basin_0m).issubset(BASINS):
        raise ValueError("Unknown WOA basin")
    tree = cKDTree(sphere(wet.Latitude, wet.Longitude))
    chord, ix = tree.query(sphere(core.lat, core.lon))
    km = 2 * 6371.0088 * np.arcsin(np.clip(chord / 2, 0, 1))
    ids = wet.Basin_0m.to_numpy()[ix]
    # Preserve unresolved inland cases. 25 km is a classification cutoff,
    # not an assertion that a wreck is in water or at the WOA grid center.
    core["woa_basin_id"] = pd.array(np.where(km <= 25, ids, np.nan), dtype="UInt8")
    core["woa_distance_km"] = np.where(km <= 25, km, np.nan).astype("float32")
    core["basin"] = core.woa_basin_id.map(BASINS)
