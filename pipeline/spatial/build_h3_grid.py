"""Build multi-resolution H3 ocean covariate feature store from verified real global data.

Produces:
- data/interim/spatial/h3_r4_ocean_features.parquet   (global ocean H3 res 4, ~205k cells)
- data/interim/spatial/h3_r5_coastal_features.parquet (global coastal/shelf H3 res 5, ~250k-400k cells)
- data/interim/spatial/covariate_ingestion_stats.json (exact coverage, TID audit, bounds)

Disk discipline:
- Extracts GEBCO_2026 / TID NetCDF archives into an ephemeral TemporaryDirectory, streams all
  43,200 x 86,400 (3.73 billion) native 15-arcsec pixels in 2-deg latitude strips, computes
  15-arcsec slope, roughness, shoal depth, and TID 2019->2026 counts, and immediately frees disk.
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import tempfile
import time
import zipfile
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import h3
import netCDF4 as nc
import numpy as np
import pandas as pd
import rasterio
import xarray as xr
from scipy.interpolate import RegularGridInterpolator
from scipy.spatial import cKDTree
from shapely import wkb

from pipeline.spatial.config import (
    H3_COASTAL_RES,
    H3_PRIMARY_RES,
    INTERIM_DIR,
    MAX_DISK_GIB,
    RAW_DIR,
    SOURCES,
    wave2_disk_usage_gib,
)

EARTH_RADIUS_KM = 6371.0088


def latlon_to_ecef_km(lat_deg: np.ndarray, lon_deg: np.ndarray) -> np.ndarray:
    lat = np.deg2rad(lat_deg)
    lon = np.deg2rad(lon_deg)
    clat = np.cos(lat)
    return (
        np.column_stack([clat * np.cos(lon), clat * np.sin(lon), np.sin(lat)])
        * EARTH_RADIUS_KM
    )


def chord_to_gc_km(chord_km: np.ndarray) -> np.ndarray:
    x = np.clip(chord_km / (2.0 * EARTH_RADIUS_KM), 0.0, 1.0)
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(x)


def assign_macro_basin(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """Assign deterministic oceanographic macro-basins for Leave-One-Basin-Out CV and regional reporting."""
    n = len(lat)
    out = np.full(n, "open_ocean_other", dtype=object)

    # Polar first
    out[lat >= 66.5] = "arctic"
    out[lat <= -55.0] = "southern_ocean"

    mid = (lat > -55.0) & (lat < 66.5)

    # Mediterranean & Black Sea
    med = mid & (lat >= 30.0) & (lat <= 47.5) & (lon >= -6.0) & (lon <= 42.0)
    out[med] = "mediterranean_black"

    # North Sea, English Channel, Irish Sea, Baltic
    nsb = mid & (lat >= 48.0) & (lat <= 66.5) & (lon >= -12.0) & (lon <= 31.0)
    out[nsb] = "north_sea_baltic"

    # Caribbean & Gulf of Mexico
    carib = mid & (lat >= 8.0) & (lat <= 31.0) & (lon >= -98.5) & (lon <= -58.0)
    out[carib] = "caribbean_gulf"

    # North Atlantic (excl. Med, North Sea/Baltic, Carib/Gulf)
    natl = (
        mid
        & (lat >= 0.0)
        & (lon >= -82.0)
        & (lon <= 10.0)
        & (out == "open_ocean_other")
    )
    out[natl] = "north_atlantic"

    # South Atlantic
    satl = (
        mid & (lat < 0.0) & (lon >= -70.0) & (lon <= 20.0) & (out == "open_ocean_other")
    )
    out[satl] = "south_atlantic"

    # Indian Ocean (incl. Red Sea, Persian Gulf, Bay of Bengal, Andaman; stops at Malacca/Sumatra ~103.5E north of equator, 120E south)
    ind = (
        mid
        & (lat <= 31.0)
        & (lon > 20.0)
        & (((lat >= 0.0) & (lon <= 103.5)) | ((lat < 0.0) & (lon <= 120.0)))
        & (out == "open_ocean_other")
    )
    out[ind] = "indian_ocean"

    # NW Pacific (South/East China Sea, Japan, Sea of Okhotsk, Philippines)
    nwp = (
        mid
        & (lat >= 0.0)
        & ((lon > 103.5) | (lon <= -160.0))
        & (out == "open_ocean_other")
    )
    out[nwp] = "nw_pacific"

    # SW Pacific & Oceania (Australia, NZ, Coral Sea, Polynesia)
    swp = (
        mid
        & (lat < 0.0)
        & ((lon > 120.0) | (lon <= -130.0))
        & (out == "open_ocean_other")
    )
    out[swp] = "sw_pacific_oceania"

    # NE Pacific (North America West Coast, Alaska, Hawaii)
    nep = (
        mid
        & (lat >= 0.0)
        & (lon > -160.0)
        & (lon < -77.0)
        & (out == "open_ocean_other")
    )
    out[nep] = "ne_pacific"

    # SE Pacific (South America West Coast)
    sep = (
        mid & (lat < 0.0) & (lon > -130.0) & (lon < -68.0) & (out == "open_ocean_other")
    )
    out[sep] = "se_pacific"

    return out


def assign_spatial_blocks(
    h3_r4: list[str], n_folds: int = 5
) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic coarse spatial blocks using H3 resolution-1 parent cells (~600k km2 each).

    Neighbours may touch across folds. Apply an explicit buffer when fitting.
    """
    r1_parents = [h3.cell_to_parent(c, 1) for c in h3_r4]
    uniq = sorted(
        c for root in h3.get_res0_cells() for c in h3.cell_to_children(root, 1)
    )
    # Interleave sorted H3 res-1 cells by longitude/latitude hash for balanced global fold coverage
    parent_to_fold = {}
    coords = [(h3.cell_to_latlng(p)[1], h3.cell_to_latlng(p)[0], p) for p in uniq]
    coords.sort()  # deterministic longitude-major ordering -> checkerboard stripes across all basins
    for idx, (_, _, p) in enumerate(coords):
        parent_to_fold[p] = idx % n_folds
    folds = np.array([parent_to_fold[p] for p in r1_parents], dtype=np.int16)
    return np.array(r1_parents, dtype=object), folds


def _open_gebco_nc_from_zip(zip_path: Path, tmp_dir: Path) -> Path:
    with zipfile.ZipFile(zip_path) as zf:
        nc_members = [m for m in zf.namelist() if m.lower().endswith(".nc")]
        if not nc_members:
            raise FileNotFoundError(f"No .nc member inside {zip_path}")
        member = nc_members[0]
        print(f"  Extracting {member} from {zip_path.name} -> temp dir...", flush=True)
        return Path(zf.extract(member, tmp_dir))


def process_gebco_and_tid() -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray, dict]:
    """Stream all 3.73B native 15-arcsec pixels of GEBCO_2026 + TID_2026 + TID_2019 into H3 res 4 & res 5."""
    t0 = time.time()
    z_elev = RAW_DIR / SOURCES["gebco_2026_grid"]["filename"]
    z_tid26 = RAW_DIR / SOURCES["gebco_2026_tid"]["filename"]
    z_tid19 = RAW_DIR / SOURCES["gebco_2019_tid"]["filename"]

    from .native_grid import aggregate_strips

    with tempfile.TemporaryDirectory(prefix="wreck_gebco_", dir=INTERIM_DIR) as td:
        tmp = Path(td)
        p_elev = _open_gebco_nc_from_zip(z_elev, tmp)
        p_tid26 = _open_gebco_nc_from_zip(z_tid26, tmp)
        p_tid19 = _open_gebco_nc_from_zip(z_tid19, tmp)

        with (
            nc.Dataset(p_elev, "r") as ds_e,
            nc.Dataset(p_tid26, "r") as ds_t26,
            nc.Dataset(p_tid19, "r") as ds_t19,
        ):
            lats = np.asarray(ds_e.variables["lat"][:], dtype=np.float64)
            lons = np.asarray(ds_e.variables["lon"][:], dtype=np.float64)
            t26_lats = np.asarray(ds_t26.variables["lat"][:], dtype=np.float64)
            t19_lats = np.asarray(ds_t19.variables["lat"][:], dtype=np.float64)

            assert len(lats) == 43200 and len(lons) == 86400, (
                f"Unexpected GEBCO shape: {len(lats)}x{len(lons)}"
            )
            flip_t26 = (t26_lats[0] > t26_lats[-1]) != (lats[0] > lats[-1])
            flip_t19 = (t19_lats[0] > t19_lats[-1]) != (lats[0] > lats[-1])
            print(
                f"[GEBCO] lat[0]={lats[0]:.4f}..{lats[-1]:.4f}, flip_t26={flip_t26}, flip_t19={flip_t19}",
                flush=True,
            )

            for product, reverse in [(ds_t26, flip_t26), (ds_t19, flip_t19)]:
                check_lat = np.asarray(product.variables["lat"][:])
                if not np.allclose(
                    check_lat[::-1] if reverse else check_lat, lats, rtol=0, atol=1e-5
                ) or not np.allclose(
                    product.variables["lon"][:], lons, rtol=0, atol=1e-5
                ):
                    raise ValueError("TID/elevation pixel grid mismatch")
            r4_parts, r5_parts, coastal, global_tid26_counts, global_tid19_counts = (
                aggregate_strips(
                    ds_e.variables["elevation"],
                    ds_t26.variables["tid"],
                    ds_t19.variables["tid"],
                    lats,
                    lons,
                    flip_t26,
                    flip_t19,
                    tmp,
                )
            )
    global_ocean_pixels = sum(global_tid26_counts.values())

    def finalize_h3_table(df: pd.DataFrame, res: int) -> pd.DataFrame:
        oc = df["wet_weight"].to_numpy(dtype=np.float64)
        tot = df["total_weight"].to_numpy(dtype=np.float64)
        ocean_frac = np.clip(oc / tot, 0.0, 1.0)
        land_frac = 1.0 - ocean_frac

        latlon = [h3.cell_to_latlng(c) for c in df["h3_index"]]
        cell_area = np.array(
            [h3.cell_area(c, unit="km^2") for c in df["h3_index"]], dtype=np.float32
        )

        depth_mean = df["sum_depth"].to_numpy(dtype=np.float64) / oc
        depth_var = np.maximum(
            df["sum_depth_sq"].to_numpy(dtype=np.float64) / oc - depth_mean**2, 0.0
        )
        depth_std = np.sqrt(depth_var)
        slope_mean = df["sum_slope"].to_numpy(dtype=np.float64) / oc
        rough_mean = df["sum_rough"].to_numpy(dtype=np.float64) / oc

        out = pd.DataFrame(
            {
                "h3_index": df["h3_index"].astype(str),
                "h3_res": np.int8(res),
                "lat": np.array([x[0] for x in latlon], dtype=np.float32),
                "lon": np.array([x[1] for x in latlon], dtype=np.float32),
                "cell_area_km2": cell_area,
                "ocean_frac": ocean_frac.astype(np.float32),
                "land_frac": land_frac.astype(np.float32),
                "ocean_area_km2": (cell_area * ocean_frac).astype(np.float32),
                "depth_mean_m": depth_mean.astype(np.float32),
                "depth_std_m": depth_std.astype(np.float32),
                "depth_min_m": df["min_depth_m"].to_numpy(dtype=np.float32),
                "depth_max_m": df["max_depth_m"].to_numpy(dtype=np.float32),
                "shoal_relief_m": np.maximum(
                    depth_mean - df["min_depth_m"].to_numpy(dtype=np.float64), 0.0
                ).astype(np.float32),
                "slope_mean_deg": slope_mean.astype(np.float32),
                "slope_max_deg": df["max_slope_deg"].to_numpy(dtype=np.float32),
                "roughness_m": rough_mean.astype(np.float32),
                "frac_shoal_lt20m": (
                    df["n_lt20"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "frac_depth_0_40m": (
                    df["n_0_40"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "frac_depth_40_100m": (
                    df["n_40_100"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "frac_depth_100_200m": (
                    df["n_100_200"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "frac_depth_gt200m": (
                    df["n_gt200"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid26_direct_frac": (
                    df["tid26_direct"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid26_mbes_frac": (
                    df["tid26_mbes"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid26_sbes_frac": (
                    df["tid26_sbes"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid26_enc_frac": (
                    df["tid26_enc"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid26_lidar_sdb_frac": (
                    df["tid26_lidar_sdb"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid26_indirect_frac": (
                    df["tid26_indirect"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid26_pregen_frac": (
                    df["tid26_pregen"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid19_direct_frac": (
                    df["tid19_direct"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid19_mbes_frac": (
                    df["tid19_mbes"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid19_indirect_frac": (
                    df["tid19_indirect"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid_new_direct_19_26_frac": (
                    df["tid_new_direct_19_26"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "tid_new_mbes_19_26_frac": (
                    df["tid_new_mbes_19_26"].to_numpy(dtype=np.float64) / oc
                ).astype(np.float32),
                "n_total_pixels": df["n_pix"].to_numpy(dtype=np.int64),
                "n_ocean_pixels": df["n_ocean"].to_numpy(dtype=np.int64),
            }
        )
        # Minimum connected-water support, in square kilometres.
        out = out.loc[out["ocean_area_km2"] >= 0.5].reset_index(drop=True)
        return out

    df_r4 = finalize_h3_table(r4_parts, H3_PRIMARY_RES)
    df_r5 = finalize_h3_table(r5_parts, H3_COASTAL_RES)
    del r4_parts, r5_parts
    gc.collect()

    coast_ecef = latlon_to_ecef_km(coastal[:, 0], coastal[:, 1])

    # Global TID audit summary (both raw 15-arcsec pixel % and spherical area-weighted %)
    t26_dir_tot = sum(v for k, v in global_tid26_counts.items() if 10 <= k <= 17)
    w_area = df_r4["ocean_area_km2"].to_numpy(dtype=np.float64)
    tot_ocean_area_km2 = float(w_area.sum())
    gebco_stats = {
        "grid_method": "native15-centres-connected8-cos-v1",
        "global_ocean_pixels_15arcsec": int(global_ocean_pixels),
        "global_ocean_area_km2": round(tot_ocean_area_km2, 1),
        "tid26_direct_ocean_pct_pixel": round(
            100.0 * t26_dir_tot / max(global_ocean_pixels, 1), 3
        ),
        "tid26_direct_ocean_pct_area_weighted": round(
            100.0
            * float(
                (df_r4["tid26_direct_frac"].to_numpy() * w_area).sum()
                / max(tot_ocean_area_km2, 1.0)
            ),
            3,
        ),
        "tid26_mbes_ocean_pct_area_weighted": round(
            100.0
            * float(
                (df_r4["tid26_mbes_frac"].to_numpy() * w_area).sum()
                / max(tot_ocean_area_km2, 1.0)
            ),
            3,
        ),
        "tid26_pregen_ocean_pct_area_weighted": round(
            100.0
            * float(
                (df_r4["tid26_pregen_frac"].to_numpy() * w_area).sum()
                / max(tot_ocean_area_km2, 1.0)
            ),
            3,
        ),
        "tid19_direct_ocean_pct_area_weighted": round(
            100.0
            * float(
                (df_r4["tid19_direct_frac"].to_numpy() * w_area).sum()
                / max(tot_ocean_area_km2, 1.0)
            ),
            3,
        ),
        "tid_new_direct_19_26_ocean_pct_area_weighted": round(
            100.0
            * float(
                (df_r4["tid_new_direct_19_26_frac"].to_numpy() * w_area).sum()
                / max(tot_ocean_area_km2, 1.0)
            ),
            3,
        ),
        "tid26_code_counts": {
            str(k): int(v) for k, v in sorted(global_tid26_counts.items())
        },
        "tid19_code_counts": {
            str(k): int(v) for k, v in sorted(global_tid19_counts.items())
        },
        "n_h3_r4_ocean_cells": int(len(df_r4)),
        "n_h3_r5_coastal_cells": int(len(df_r5)),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    print(
        "[GEBCO STATS]",
        json.dumps(
            {k: v for k, v in gebco_stats.items() if not k.endswith("counts")}, indent=2
        ),
        flush=True,
    )
    return df_r4, df_r5, coast_ecef, gebco_stats


def add_coast_and_chokepoint_features(
    df: pd.DataFrame,
    coast_ecef: np.ndarray,
    parent_land_map: dict[str, float] | None = None,
) -> pd.DataFrame:
    df = df.copy()
    tree = cKDTree(coast_ecef)
    pts_ecef = latlon_to_ecef_km(
        df["lat"].to_numpy(dtype=np.float64), df["lon"].to_numpy(dtype=np.float64)
    )
    chords, _ = tree.query(pts_ecef, k=1, workers=-1)
    dist_km = chord_to_gc_km(chords)
    dist_km = np.where(df["land_frac"].to_numpy() > 0.0, 0.0, dist_km)
    df["dist_coast_km"] = dist_km.astype(np.float32)

    # H3 neighborhood coastal complexity / strait-chokepoint index.
    # For global res-4, any missing neighbor is pure land (1.0).
    # For shelf-filtered res-5, fall back to parent res-4 land_frac so deep-ocean neighbors stay 0.0.
    land_map = dict(
        zip(
            df["h3_index"].tolist(), df["land_frac"].to_numpy(dtype=np.float32).tolist()
        )
    )

    def neighbor_land(n: str) -> float:
        v = land_map.get(n)
        if v is not None:
            return v
        if parent_land_map is not None:
            return parent_land_map.get(h3.cell_to_parent(n, H3_PRIMARY_RES), 1.0)
        return 1.0

    k1_land = np.zeros(len(df), dtype=np.float32)
    k2_land = np.zeros(len(df), dtype=np.float32)
    for idx, cell in enumerate(df["h3_index"].tolist()):
        d1 = h3.grid_disk(cell, 1)
        k1_land[idx] = sum(neighbor_land(n) for n in d1) / len(d1)
        d2 = h3.grid_disk(cell, 2)
        k2_land[idx] = sum(neighbor_land(n) for n in d2) / len(d2)

    df["land_frac_k1"] = k1_land
    df["land_frac_k2"] = k2_land
    # Chokepoint/strait index peaks when water is flanked by land (~0.2-0.75 land in 50-100 km ring)
    df["strait_complexity"] = (4.0 * k2_land * (1.0 - k2_land)).astype(np.float32)
    return df


def add_dcdb_features(df: pd.DataFrame, res: int) -> tuple[pd.DataFrame, dict]:
    """Densify all 3,697 IHO DCDB multibeam survey tracks and compute temporal effort splits."""
    p = RAW_DIR / SOURCES["dcdb_multibeam"]["filename"]
    dcdb = pd.read_parquet(p)
    valid_cells = set(df["h3_index"].tolist())

    # Step size in degrees (~5 km for res 4, ~3 km for res 5)
    step_deg = 0.05 if res == 4 else 0.03

    km_all = defaultdict(float)
    n_all = defaultdict(int)
    km_pre15 = defaultdict(float)
    km_post15 = defaultdict(float)
    km_pre20 = defaultdict(float)
    km_post20 = defaultdict(float)
    last_yr = defaultdict(int)
    first_yr = {}
    prior = {2015: defaultdict(float), 2020: defaultdict(float)}
    year = lambda ms: pd.to_datetime(ms, unit="ms", utc=True, errors="coerce").dt.year
    dcdb = dcdb.assign(
        entered=year(dcdb.entered_date_ms), finished=year(dcdb.end_time_ms)
    )

    n_valid_geom = 0
    for row in dcdb.itertuples(index=False):
        raw_wkb = row.geometry_wkb
        if raw_wkb is None:
            continue
        geom = wkb.loads(raw_wkb)
        lines = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
        yr = (
            int(row.survey_year)
            if pd.notna(row.survey_year) and 1960 <= float(row.survey_year) <= 2026
            else -1
        )
        n_valid_geom += 1

        cell_km_this_survey = defaultdict(float)
        for line in lines:
            coords = np.asarray(line.coords, dtype=np.float64)
            if len(coords) < 2:
                continue
            for i in range(len(coords) - 1):
                lon0, lat0 = coords[i, 0], coords[i, 1]
                lon1, lat1 = coords[i + 1, 0], coords[i + 1, 1]
                # Skip antimeridian wrap artifacts
                dlon = lon1 - lon0
                if abs(dlon) > 180.0:
                    continue
                dlat = lat1 - lat0
                deg_len = math.hypot(dlat, dlon)
                if deg_len < 1e-6:
                    continue
                # Great-circle approximation km
                mid_lat_rad = math.radians(0.5 * (lat0 + lat1))
                seg_km = math.hypot(
                    dlat * 111.195, dlon * 111.195 * max(math.cos(mid_lat_rad), 0.05)
                )
                n_sub = max(1, int(math.ceil(deg_len / step_deg)))
                seg_sub_km = seg_km / n_sub
                for k in range(n_sub):
                    frac = (k + 0.5) / n_sub
                    la = lat0 + frac * dlat
                    lo = lon0 + frac * dlon
                    if -85.0 <= la <= 85.0 and -180.0 <= lo <= 180.0:
                        c = h3.latlng_to_cell(la, lo, res)
                        if c in valid_cells:
                            cell_km_this_survey[c] += seg_sub_km

        for c, ckm in cell_km_this_survey.items():
            km_all[c] += ckm
            n_all[c] += 1
            if yr > 0:
                first_yr[c] = min(yr, first_yr.get(c, yr))
                for cut in prior:
                    if yr <= row.finished <= row.entered < cut:
                        prior[cut][c] += ckm
                if yr <= 2014:
                    km_pre15[c] += ckm
                else:
                    km_post15[c] += ckm
                if yr <= 2019:
                    km_pre20[c] += ckm
                else:
                    km_post20[c] += ckm
                if yr > last_yr[c]:
                    last_yr[c] = yr

    idx_list = df["h3_index"].tolist()
    df = df.copy()
    df["dcdb_mbes_km_all"] = np.array(
        [km_all.get(c, 0.0) for c in idx_list], dtype=np.float32
    )
    df["dcdb_mbes_n_all"] = np.array(
        [n_all.get(c, 0) for c in idx_list], dtype=np.int32
    )
    df["dcdb_mbes_km_pre2015"] = np.array(
        [km_pre15.get(c, 0.0) for c in idx_list], dtype=np.float32
    )
    df["dcdb_mbes_km_post2015"] = np.array(
        [km_post15.get(c, 0.0) for c in idx_list], dtype=np.float32
    )
    df["dcdb_mbes_km_pre2020"] = np.array(
        [km_pre20.get(c, 0.0) for c in idx_list], dtype=np.float32
    )
    df["dcdb_mbes_km_post2020"] = np.array(
        [km_post20.get(c, 0.0) for c in idx_list], dtype=np.float32
    )
    for cut, available in prior.items():
        df[f"dcdb_archived_km_{cut}"] = np.array(
            [available.get(c, 0) for c in idx_list], dtype="f4"
        )
        df[f"log_dcdb_archived_{cut}"] = np.log1p(df[f"dcdb_archived_km_{cut}"])
    df["dcdb_mbes_first_year"] = np.array(
        [first_yr.get(c, 0) for c in idx_list], dtype="i2"
    )
    df["dcdb_mbes_last_year"] = np.array(
        [last_yr.get(c, 0) for c in idx_list], dtype=np.int16
    )

    stats = {
        "dcdb_total_surveys": int(len(dcdb)),
        "dcdb_valid_geom": int(n_valid_geom),
        f"h3_r{res}_cells_with_dcdb_all": int((df["dcdb_mbes_km_all"] > 0).sum()),
        f"h3_r{res}_cells_with_dcdb_pre2015": int(
            (df["dcdb_mbes_km_pre2015"] > 0).sum()
        ),
        f"h3_r{res}_cells_with_dcdb_post2015": int(
            (df["dcdb_mbes_km_post2015"] > 0).sum()
        ),
        f"h3_r{res}_cells_new_post2015_only": int(
            (
                (df["dcdb_mbes_km_post2015"] > 0) & (df["dcdb_mbes_km_pre2015"] == 0)
            ).sum()
        ),
    }
    print(f"[DCDB r{res}]", stats, flush=True)
    return df, stats


def add_cliwoc_features(df: pd.DataFrame, res: int) -> tuple[pd.DataFrame, dict]:
    """Parse official CLIWOC 2.1 IMMA Core (1662-1855) and smooth across Age-of-Sail trade corridors."""
    zpath = RAW_DIR / SOURCES["cliwoc_21"]["filename"]
    counts_r4 = defaultdict(int)
    n_total = 0
    n_valid = 0
    with zipfile.ZipFile(zpath) as zf:
        txt_name = [m for m in zf.namelist() if m.lower().endswith(".txt")][0]
        with zf.open(txt_name) as f:
            for raw_line in f:
                n_total += 1
                line = raw_line.decode("latin1")
                if len(line) < 23:
                    continue
                lat_s = line[12:17].strip()
                lon_s = line[17:23].strip()
                if not lat_s or not lon_s:
                    continue
                try:
                    lat = int(lat_s) / 100.0
                    lon = int(lon_s) / 100.0
                except ValueError:
                    continue
                if lon > 180.0:
                    lon -= 360.0
                if -85.0 <= lat <= 85.0 and -180.0 <= lon <= 180.0:
                    n_valid += 1
                    counts_r4[h3.latlng_to_cell(lat, lon, H3_PRIMARY_RES)] += 1

    # Smooth on H3 res-4 graph (k=2 kernel weights: d=0 -> 1.0, d=1 -> 0.5, d=2 -> 0.2) to represent sailing corridors
    smooth_r4 = {}
    all_r4 = (
        set(df["h3_index"].tolist())
        if res == H3_PRIMARY_RES
        else {h3.cell_to_parent(c, H3_PRIMARY_RES) for c in df["h3_index"].tolist()}
    )
    for c in all_r4:
        val = float(counts_r4.get(c, 0))
        d1 = set(h3.grid_disk(c, 1)) - {c}
        d2 = set(h3.grid_disk(c, 2)) - d1 - {c}
        s1 = sum(counts_r4.get(n, 0) for n in d1)
        s2 = sum(counts_r4.get(n, 0) for n in d2)
        smooth_r4[c] = (val + 0.5 * s1 + 0.2 * s2) / (
            1.0 + 0.5 * len(d1) + 0.2 * len(d2)
        )

    df = df.copy()
    if res == H3_PRIMARY_RES:
        idx_list = df["h3_index"].tolist()
        df["cliwoc_obs_raw"] = np.array(
            [counts_r4.get(c, 0) for c in idx_list], dtype=np.int32
        )
        df["cliwoc_corridor_density"] = np.array(
            [smooth_r4.get(c, 0.0) for c in idx_list], dtype=np.float32
        )
    else:
        parents = [
            h3.cell_to_parent(c, H3_PRIMARY_RES) for c in df["h3_index"].tolist()
        ]
        df["cliwoc_obs_raw"] = np.array(
            [counts_r4.get(p, 0) for p in parents], dtype=np.int32
        )
        df["cliwoc_corridor_density"] = np.array(
            [smooth_r4.get(p, 0.0) for p in parents], dtype=np.float32
        )

    stats = {
        "cliwoc_total_records": int(n_total),
        "cliwoc_valid_geolocated": int(n_valid),
        "cliwoc_occupied_r4_cells": int(len(counts_r4)),
    }
    print(f"[CLIWOC r{res}]", stats, flush=True)
    return df, stats


def _interp_latlon_grid(
    grid_2d: np.ndarray,
    grid_lat: np.ndarray,
    grid_lon: np.ndarray,
    q_lat: np.ndarray,
    q_lon: np.ndarray,
    lon_0_360: bool = True,
) -> np.ndarray:
    """Bilinearly interpolate a global (lat, lon) grid with nearest-valid-ocean fallback for coastal cells."""
    g = np.asarray(grid_2d, dtype=np.float64)
    glat = np.asarray(grid_lat, dtype=np.float64)
    glon = np.asarray(grid_lon, dtype=np.float64)

    # Ensure strictly ascending lat & lon
    if glat[0] > glat[-1]:
        glat = glat[::-1]
        g = g[::-1, :]
    if glon[0] > glon[-1]:
        glon = glon[::-1]
        g = g[:, ::-1]

    # Wrap periodic longitude edges so interpolation never fails at 0/360 or -180/180
    if lon_0_360:
        qlon = np.mod(q_lon, 360.0)
        glon_ext = np.concatenate([[glon[-1] - 360.0], glon, [glon[0] + 360.0]])
    else:
        qlon = np.where(q_lon > 180.0, q_lon - 360.0, q_lon)
        glon_ext = np.concatenate([[glon[-1] - 360.0], glon, [glon[0] + 360.0]])
    g_ext = np.concatenate([g[:, -1:], g, g[:, :1]], axis=1)

    qlat = np.clip(q_lat, glat[0], glat[-1])
    interp = RegularGridInterpolator(
        (glat, glon_ext), g_ext, method="linear", bounds_error=False, fill_value=np.nan
    )
    vals = interp(np.column_stack([qlat, qlon]))

    # Fill any coastal NaNs (caused by coarse ocean grid land mask) from nearest valid ocean grid point on sphere
    bad = ~np.isfinite(vals)
    if bad.any():
        vy, vx = np.nonzero(np.isfinite(g))
        valid_lats = glat[vy]
        valid_lons = (
            np.where(glon[vx] > 180.0, glon[vx] - 360.0, glon[vx])
            if lon_0_360
            else glon[vx]
        )
        tree = cKDTree(latlon_to_ecef_km(valid_lats, valid_lons))
        q_ecef = latlon_to_ecef_km(q_lat[bad], q_lon[bad])
        _, nn = tree.query(q_ecef, k=1, workers=-1)
        vals[bad] = g[vy[nn], vx[nn]]
    return vals.astype(np.float32)


def add_icoads_features(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Ingest NOAA PSL ICOADS 2-deg Enhanced: era-stratified historical shipping + wind/storm/cloud climate."""
    df = df.copy()
    qlat = df["lat"].to_numpy(dtype=np.float64)
    qlon = df["lon"].to_numpy(dtype=np.float64)

    # 1. Era-stratified ship observation counts (wspd.nobs.nc, 1800-2026)
    p_nobs = RAW_DIR / SOURCES["icoads_wspd_nobs"]["filename"]
    with xr.open_dataset(p_nobs) as ds:
        canonical_years = ds["time"].dt.year.values
        glat = ds["lat"].values
        glon = ds["lon"].values
        arr = np.nan_to_num(ds["wspd"].values, nan=0.0)

        eras = {
            "icoads_nobs_sail_1800_1870": (canonical_years >= 1800)
            & (canonical_years <= 1870),
            "icoads_nobs_steam_1871_1913": (canonical_years >= 1871)
            & (canonical_years <= 1913),
            "icoads_nobs_ww_1914_1945": (canonical_years >= 1914)
            & (canonical_years <= 1945),
            "icoads_nobs_postwar_1946_1999": (canonical_years >= 1946)
            & (canonical_years <= 1999),
            "icoads_nobs_modern_2000_2026": (canonical_years >= 2000),
            "icoads_nobs_hist_pre1946": (canonical_years >= 1800)
            & (canonical_years <= 1945),
        }
        era_totals = {}
        for col, mask in eras.items():
            grid = arr[mask].sum(axis=0, dtype=np.float64)
            era_totals[col] = float(grid.sum())
            df[col] = np.maximum(
                _interp_latlon_grid(grid, glat, glon, qlat, qlon, lon_0_360=True), 0.0
            )

    # 2. Meteorological climatologies (1950-2020 robust multi-decade ocean mean).
    # Note: upstream NOAA PSL wspd3.mean.nc has shifted/corrupted coordinate arrays (lat/lon/time offset
    # inside the 176 MB upstream file), so we exclude wspd3.mean.nc and use the 4 verified pristine
    # 88.25 MB ICOADS climatology grids + derive physical wind-energy cube from verified wspd.mean.nc.
    clim_specs = [
        ("icoads_wspd_mean", "wspd", "icoads_wspd_mean_ms"),
        ("icoads_wspd_sextile5", "wspd", "icoads_wspd_p83_ms"),
        ("icoads_slp_stddev", "slp", "icoads_slp_std_hpa"),
        ("icoads_cldc_mean", "cldc", "icoads_cloud_octas"),
    ]
    for src_key, var_name, out_col in clim_specs:
        p = RAW_DIR / SOURCES[src_key]["filename"]
        with xr.open_dataset(p) as ds:
            years = ds["time"].dt.year.values
            mask = (years >= 1950) & (years <= 2020)
            glat = ds["lat"].values
            glon = ds["lon"].values
            v = var_name if var_name in ds.data_vars else list(ds.data_vars)[0]
            data = np.asarray(ds[v].values[mask], dtype=np.float32)
            data[~np.isfinite(data) | (np.abs(data) > 1e6)] = np.nan
            with np.errstate(all="ignore"):
                valid_cnt = np.sum(np.isfinite(data), axis=0)
                clim = np.nanmean(data, axis=0)
                clim[valid_cnt < 12] = (
                    np.nan
                )  # require >=12 monthly observations over 70 yrs
            df[out_col] = _interp_latlon_grid(
                clim, glat, glon, qlat, qlon, lon_0_360=True
            )
    df["icoads_wspd3_proxy_m3s3"] = np.power(
        np.maximum(df["icoads_wspd_mean_ms"].to_numpy(), 0.0), 3.0
    ).astype(np.float32)

    print("[ICOADS]", {k: int(v) for k, v in era_totals.items()}, flush=True)
    return df, {"icoads_era_total_obs": era_totals}


def add_wave_extremes_features(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Interpolate PacIOOS/NOAA WaveWatch III 0.5-deg global SWH extremes (2017-2026) onto H3 cells."""
    df = df.copy()
    p = RAW_DIR / SOURCES["pacioos_ww3_global"]["filename"]
    qlat = df["lat"].to_numpy(dtype=np.float64)
    qlon = df["lon"].to_numpy(dtype=np.float64)

    with nc.Dataset(p, "r") as ds:
        glat = np.asarray(ds.variables["latitude"][:], dtype=np.float64)
        glon = np.asarray(ds.variables["longitude"][:], dtype=np.float64)
        for vname in (
            "swh_mean",
            "swh_std",
            "swh_p90",
            "swh_p95",
            "swh_p99",
            "swh_max",
            "swh_gt4m_frac",
            "swh_gt6m_frac",
        ):
            arr = np.ma.filled(ds.variables[vname][:], np.nan)
            df[f"ww3_{vname}"] = np.maximum(
                _interp_latlon_grid(arr, glat, glon, qlat, qlon, lon_0_360=True), 0.0
            )
        n_snaps = int(getattr(ds, "n_snapshots", 0))

    stats = {
        "ww3_snapshots": n_snaps,
        "ww3_swh_p99_median_m": round(float(df["ww3_swh_p99"].median()), 3),
        "ww3_swh_p99_max_m": round(float(df["ww3_swh_p99"].max()), 3),
    }
    print("[WW3 WAVES]", stats, flush=True)
    return df, stats


def add_ibtracs_features(df: pd.DataFrame, res: int) -> tuple[pd.DataFrame, dict]:
    """Parse NOAA IBTrACS v04r01 (1842-2026) global tropical cyclone tracks onto H3 cells."""
    p = RAW_DIR / SOURCES["ibtracs_v04r01"]["filename"]
    usecols = ["SID", "ISO_TIME", "SEASON", "LAT", "LON", "WMO_WIND", "USA_WIND"]
    # Row 1 in IBTrACS CSV is units header -> skiprows=[1]
    ib = pd.read_csv(p, usecols=usecols, skiprows=[1], low_memory=False)
    ib["LAT"] = pd.to_numeric(ib["LAT"], errors="coerce")
    ib["LON"] = pd.to_numeric(ib["LON"], errors="coerce")
    ib["WMO_WIND"] = pd.to_numeric(ib["WMO_WIND"], errors="coerce")
    ib["USA_WIND"] = pd.to_numeric(ib["USA_WIND"], errors="coerce")
    ib["WIND"] = ib["USA_WIND"].fillna(ib["WMO_WIND"]).fillna(0.0)
    ib = ib.loc[ib["LAT"].between(-85, 85) & ib["LON"].between(-180, 360)].copy()
    ib.loc[ib["LON"] > 180.0, "LON"] -= 360.0

    # Allocate half each observed interval to each endpoint. Omit gaps > 6h.
    ib["time"] = pd.to_datetime(ib.ISO_TIME, utc=True, errors="raise")
    ib = ib.sort_values(["SID", "time"])
    dt = ib.groupby("SID").time.diff().dt.total_seconds() / 86400
    half = dt.where(dt.between(0, 0.25), 0) / 2
    ib["days"] = half + half.groupby(ib.SID).shift(-1, fill_value=0)
    if not np.isclose(ib.days.sum(), 2 * half.sum()):
        raise ValueError("Inconsistent storm durations")
    lats = ib["LAT"].to_numpy(dtype=np.float64)
    lons = ib["LON"].to_numpy(dtype=np.float64)
    winds = ib["WIND"].to_numpy(dtype=np.float32)
    sids = ib["SID"].astype(str).to_numpy()

    cyc_days = defaultdict(float)
    hurr_days = defaultdict(float)
    max_wind = defaultdict(float)
    storm_sets = defaultdict(set)

    for la, lo, w, sid, days in zip(lats, lons, winds, sids, ib.days):
        c = h3.latlng_to_cell(float(la), float(lo), H3_PRIMARY_RES)
        cyc_days[c] += days
        if w >= 64.0:
            hurr_days[c] += days
        if w > max_wind[c]:
            max_wind[c] = float(w)
        storm_sets[c].add(sid)

    # Smooth cyclone swath across k=1 disk (~50-75 km gale radius)
    all_r4 = (
        set(df["h3_index"].tolist())
        if res == H3_PRIMARY_RES
        else {h3.cell_to_parent(c, H3_PRIMARY_RES) for c in df["h3_index"].tolist()}
    )
    sm_cyc = {}
    sm_hurr = {}
    sm_wind = {}
    for c in all_r4:
        d1 = h3.grid_disk(c, 1)
        sm_cyc[c] = sum(cyc_days.get(n, 0.0) for n in d1) / len(d1)
        sm_hurr[c] = sum(hurr_days.get(n, 0.0) for n in d1) / len(d1)
        sm_wind[c] = max((max_wind.get(n, 0.0) for n in d1), default=0.0)

    df = df.copy()
    keys = (
        df["h3_index"].tolist()
        if res == H3_PRIMARY_RES
        else [h3.cell_to_parent(c, H3_PRIMARY_RES) for c in df["h3_index"].tolist()]
    )
    df["cyclone_days_smooth"] = np.array(
        [sm_cyc.get(k, 0.0) for k in keys], dtype=np.float32
    )
    df["cyclone_hurr_days_smooth"] = np.array(
        [sm_hurr.get(k, 0.0) for k in keys], dtype=np.float32
    )
    df["cyclone_max_wind_kt"] = np.array(
        [sm_wind.get(k, 0.0) for k in keys], dtype=np.float32
    )
    df["cyclone_unique_storms"] = np.array(
        [len(storm_sets.get(k, ())) for k in keys], dtype=np.int32
    )

    stats = {
        "ibtracs_days": float(ib.days.sum()),
        "gaps_gt6h": int((dt > 0.25).sum()),
        "ibtracs_fixes": int(len(ib)),
        "ibtracs_unique_storms": int(ib["SID"].nunique()),
        "ibtracs_occupied_r4": int(len(cyc_days)),
    }
    print(f"[IBTRACS r{res}]", stats, flush=True)
    return df, stats


def add_port_features(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Compute geodesic port distance and gravity-weighted maritime hub exposure from NGA World Port Index."""
    zpath = RAW_DIR / SOURCES["world_port_index"]["filename"]
    with tempfile.TemporaryDirectory(prefix="wreck_wpi_") as td:
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(td)
        shps = list(Path(td).rglob("*.shp"))
        if not shps:
            raise FileNotFoundError(f"No shapefile in {zpath}")
        gdf = gpd.read_file(shps[0])

    if gdf.crs is not None and gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(epsg=4326)
    plat = gdf.geometry.y.to_numpy(dtype=np.float64)
    plon = gdf.geometry.x.to_numpy(dtype=np.float64)
    valid = (
        np.isfinite(plat)
        & np.isfinite(plon)
        & (np.abs(plat) <= 90)
        & (np.abs(plon) <= 180)
    )
    gdf = gdf.loc[valid].reset_index(drop=True)
    plat, plon = plat[valid], plon[valid]

    # Weight ports by harbor size if column exists (L=4, M=2, S=1, V=0.5)
    size_col = next(
        (c for c in gdf.columns if "harborsize" in c.lower() or "size" in c.lower()),
        None,
    )
    size_map = {
        "L": 4.0,
        "M": 2.0,
        "S": 1.0,
        "V": 0.5,
        "Large": 4.0,
        "Medium": 2.0,
        "Small": 1.0,
        "Very Small": 0.5,
    }
    if size_col:
        weights = (
            gdf[size_col]
            .astype(str)
            .str.strip()
            .map(size_map)
            .fillna(1.0)
            .to_numpy(dtype=np.float64)
        )
    else:
        weights = np.ones(len(gdf), dtype=np.float64)

    port_ecef = latlon_to_ecef_km(plat, plon)
    tree = cKDTree(port_ecef)
    q_ecef = latlon_to_ecef_km(
        df["lat"].to_numpy(dtype=np.float64), df["lon"].to_numpy(dtype=np.float64)
    )

    k_nn = min(30, len(gdf))
    chords, idxs = tree.query(q_ecef, k=k_nn, workers=-1)
    dists_km = chord_to_gc_km(chords)
    w_nn = weights[idxs]

    # Gravity exposure: sum_j w_j / (d_ij + 25 km)^1.5
    port_gravity = np.sum(w_nn / np.power(dists_km + 25.0, 1.5), axis=1)
    dist_nearest = dists_km[:, 0]
    n_within_150 = np.sum(dists_km <= 150.0, axis=1)

    # Distance to nearest Large/Medium major port
    major_mask = weights >= 2.0
    if major_mask.any():
        tree_maj = cKDTree(port_ecef[major_mask])
        c_maj, _ = tree_maj.query(q_ecef, k=1, workers=-1)
        dist_major = chord_to_gc_km(c_maj)
    else:
        dist_major = dist_nearest

    df = df.copy()
    df["dist_port_km"] = dist_nearest.astype(np.float32)
    df["dist_major_port_km"] = dist_major.astype(np.float32)
    df["port_gravity"] = port_gravity.astype(np.float32)
    df["ports_within_150km"] = n_within_150.astype(np.int16)

    stats = {
        "wpi_ports_count": int(len(gdf)),
        "wpi_major_ports": int(major_mask.sum()),
        "size_col": str(size_col),
    }
    print("[WPI PORTS]", stats, flush=True)
    return df, stats


def add_ais_features(
    df_r4: pd.DataFrame, df_r5: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Stream World Bank / IMF Global AIS Shipping Traffic Density GeoTIFF directly via /vsizip/ (zero temp disk)."""
    zpath = RAW_DIR / SOURCES["wb_ais_shipdensity"]["filename"]
    with zipfile.ZipFile(zpath) as zf:
        tifs = [m for m in zf.namelist() if m.lower().endswith((".tif", ".tiff"))]
        if not tifs:
            raise FileNotFoundError(f"No GeoTIFF inside {zpath}")
        chosen = next(
            (t for t in tifs if "global" in t.lower() or "all" in t.lower()), tifs[0]
        )
    vsi_path = f"/vsizip/{zpath.resolve()}/{chosen}"
    print(f"[AIS] Streaming {vsi_path}...", flush=True)

    with rasterio.open(vsi_path) as src:
        H, W = src.height, src.width
        nodata = src.nodata
        print(
            f"[AIS] Raster shape={H}x{W}, crs={src.crs}, res={src.res}, dtype={src.dtypes[0]}",
            flush=True,
        )

        # Sample/block-pool in strips of 1000 rows with 10x10 block mean (~0.05 deg = ~5.5 km) assigned by block centre.
        B = 10
        strip_rows = 1000
        r4_sum = defaultdict(float)
        r4_cnt = defaultdict(int)
        r5_sum = defaultdict(float)
        r5_cnt = defaultdict(int)
        r4_valid = set(df_r4["h3_index"].tolist())
        r5_valid = set(df_r5["h3_index"].tolist())

        for r0 in range(0, H, strip_rows):
            r1 = min(H, r0 + strip_rows)
            h_eff = r1 - r0
            win = rasterio.windows.Window(0, r0, W, h_eff)
            raw_arr = src.read(1, window=win)
            bad = (raw_arr < 0) | (raw_arr >= 2_000_000_000)
            if nodata is not None and np.isfinite(nodata):
                bad |= (
                    (raw_arr == int(nodata))
                    if np.issubdtype(raw_arr.dtype, np.integer)
                    else (raw_arr == nodata)
                )
            bad |= ~np.isfinite(raw_arr)
            arr = np.where(bad, 0.0, raw_arr.astype(np.float32))

            pad = ((0, (-h_eff) % B), (0, (-W) % B))
            arr = np.pad(arr, pad, constant_values=0)
            bad = np.pad(bad, pad, constant_values=True)
            ny, nx = arr.shape[0] // B, arr.shape[1] // B
            blk_sum = arr.reshape(ny, B, nx, B).sum(axis=(1, 3), dtype="f8")
            valid = (~bad).reshape(ny, B, nx, B).sum(axis=(1, 3))
            nz_y, nz_x = np.nonzero(valid)
            if len(nz_y) == 0:
                continue

            row_c = r0 + nz_y * B + 0.5 * np.minimum(B, h_eff - nz_y * B) - 0.5
            col_c = nz_x * B + 0.5 * np.minimum(B, W - nz_x * B) - 0.5
            lons, lats = rasterio.transform.xy(src.transform, row_c, col_c)
            lons = np.asarray(lons, dtype=np.float64)
            lats = np.asarray(lats, dtype=np.float64)
            vals = blk_sum[nz_y, nz_x]

            for la, lo, v, count in zip(lats, lons, vals, valid[nz_y, nz_x]):
                if -85.0 <= la <= 85.0 and -180.0 <= lo <= 180.0:
                    c4 = h3.latlng_to_cell(float(la), float(lo), H3_PRIMARY_RES)
                    if c4 in r4_valid:
                        r4_sum[c4] += float(v)
                        r4_cnt[c4] += int(count)
                    c5 = h3.latlng_to_cell(float(la), float(lo), H3_COASTAL_RES)
                    if c5 in r5_valid:
                        r5_sum[c5] += float(v)
                        r5_cnt[c5] += int(count)

    def attach(df: pd.DataFrame, sdict: dict, cdict: dict) -> pd.DataFrame:
        df = df.copy()
        idx = df["h3_index"].tolist()
        mean_v = np.array(
            [sdict.get(c, 0.0) / max(cdict.get(c, 1), 1) for c in idx], dtype=np.float32
        )
        df["ais_valid_pixels"] = np.array([cdict.get(c, 0) for c in idx], dtype="i4")
        df["ais_density_mean"] = mean_v
        df["ais_log_density"] = np.log1p(mean_v).astype(np.float32)
        return df

    df_r4 = attach(df_r4, r4_sum, r4_cnt)
    df_r5 = attach(df_r5, r5_sum, r5_cnt)
    stats = {
        "ais_tif": chosen,
        "ais_raster_shape": [int(H), int(W)],
        "ais_r4_nonzero_cells": int(len(r4_sum)),
        "ais_r5_nonzero_cells": int(len(r5_sum)),
    }
    print("[AIS]", stats, flush=True)
    return df_r4, df_r5, stats


def add_sovereign_and_basin_features(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Attach nearest sovereign country income/hydrographic capacity proxy and macro ocean basin."""
    p = RAW_DIR / SOURCES["natural_earth_countries"]["filename"]
    gdf = gpd.read_file(p)

    # Sample coastline/boundary vertices for each country for accurate nearest-sovereign EEZ proxy
    sample_lats, sample_lons, sample_iso, sample_inc, sample_reg = [], [], [], [], []
    inc_map = {
        "1. High income: OECD": 5,
        "2. High income: nonOECD": 4,
        "3. Upper middle income": 3,
        "4. Lower middle income": 2,
        "5. Low income": 1,
    }
    for row in gdf.itertuples(index=False):
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        iso = getattr(row, "ISO_A3", None) or getattr(row, "ADM0_A3", "UNK")
        if iso == "-99":
            iso = getattr(row, "ADM0_A3", "UNK")
        inc_str = str(getattr(row, "INCOME_GRP", ""))
        inc_rank = inc_map.get(inc_str, 2)
        reg = str(getattr(row, "REGION_UN", "Other"))

        polys = (
            list(geom.geoms)
            if geom.geom_type == "MultiPolygon"
            else ([geom] if geom.geom_type == "Polygon" else [])
        )
        for poly in polys:
            coords = np.asarray(poly.exterior.coords, dtype=np.float64)
            # Subsample vertices to keep KDTree crisp (~150k coastal vertices globally)
            step = max(1, len(coords) // 250)
            sub = coords[::step]
            sample_lons.append(sub[:, 0])
            sample_lats.append(sub[:, 1])
            sample_iso.extend([iso] * len(sub))
            sample_inc.extend([inc_rank] * len(sub))
            sample_reg.extend([reg] * len(sub))

    s_lat = np.concatenate(sample_lats)
    s_lon = np.concatenate(sample_lons)
    s_iso = np.array(sample_iso, dtype=object)
    s_inc = np.array(sample_inc, dtype=np.int8)
    s_reg = np.array(sample_reg, dtype=object)

    tree = cKDTree(latlon_to_ecef_km(s_lat, s_lon))
    q_ecef = latlon_to_ecef_km(
        df["lat"].to_numpy(dtype=np.float64), df["lon"].to_numpy(dtype=np.float64)
    )
    chords, nn = tree.query(q_ecef, k=1, workers=-1)
    dist_sov_km = chord_to_gc_km(chords)

    # Core open-catalog archival jurisdictions represented directly in our public catalogs (UKHO/NOAA/EMODnet/INFOMAR)
    # Note: strictly a geographic/institutional metadata flag (zero target leakage); tested ONLY in LGCP-Full vs LGCP-Phys ablation!
    eu_uk_us_core = {
        "GBR",
        "IRL",
        "USA",
        "FRA",
        "NLD",
        "BEL",
        "DEU",
        "DNK",
        "NOR",
        "SWE",
        "FIN",
        "ESP",
        "PRT",
        "ITA",
        "GRC",
        "POL",
        "EST",
        "LVA",
        "LTU",
        "HRV",
        "MLT",
        "CYP",
        "PRI",
        "VIR",
        "GUM",
        "ASM",
        "MNP",
        "IMN",
        "JEY",
        "GGY",
        "FRO",
        "CAN",
        "AUS",
        "NZL",
    }
    nearest_iso = s_iso[nn]
    in_eez = dist_sov_km <= 370.4  # 200 nautical miles EEZ proxy

    df = df.copy()
    df["nearest_iso3"] = nearest_iso
    df["nearest_region_un"] = s_reg[nn]
    df["sovereign_income_rank"] = s_inc[nn]
    df["dist_sovereign_km"] = dist_sov_km.astype(np.float32)
    df["in_eez_200nm"] = in_eez.astype(np.int8)
    df["hydro_oecd_eez"] = ((s_inc[nn] >= 4) & in_eez).astype(np.int8)
    df["open_archive_core_eez"] = (
        np.isin(nearest_iso, list(eu_uk_us_core)) & in_eez
    ).astype(np.int8)

    # Macro ocean basin & spatial-block CV assignments
    df["basin_id"] = assign_macro_basin(df["lat"].to_numpy(), df["lon"].to_numpy())
    if int(df["h3_res"].iloc[0]) == H3_PRIMARY_RES:
        r1_parent, fold_id = assign_spatial_blocks(df["h3_index"].tolist(), n_folds=5)
    else:
        r4_parent = [
            h3.cell_to_parent(c, H3_PRIMARY_RES) for c in df["h3_index"].tolist()
        ]
        r1_parent, fold_id = assign_spatial_blocks(r4_parent, n_folds=5)
    df["h3_r1_block"] = r1_parent
    df["spatial_fold"] = fold_id

    stats = {
        "ne_countries_loaded": int(len(gdf)),
        "basin_cell_counts": {
            str(k): int(v) for k, v in df["basin_id"].value_counts().items()
        },
    }
    print(
        f"[GEO/BASINS r{int(df['h3_res'].iloc[0])}]",
        stats["basin_cell_counts"],
        flush=True,
    )
    return df, stats


def build_all() -> None:
    t0 = time.time()
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    from .acquire_covariates import is_cached_valid, sha256_file

    for key, spec in SOURCES.items():
        if not is_cached_valid(RAW_DIR / spec["filename"], spec["url"]):
            raise ValueError(f"Missing or inconsistent spatial receipt for {key}")

    def receipt(key):
        return json.loads(
            Path(str(RAW_DIR / SOURCES[key]["filename"]) + ".meta.json").read_bytes()
        )

    source_sha = {key: receipt(key)["sha256"] for key in SOURCES}
    all_stats = {"sources_sha256": source_sha}
    gebco_bindings = {k: v for k, v in source_sha.items() if k.startswith("gebco_")}
    for f in ["aggregate.cpp", "native_grid.py", "build_h3_grid.py"]:
        gebco_bindings[f] = sha256_file(Path(__file__).with_name(f))
    gebco_bindings["h3"] = h3.__version__
    gebco_cache_r4 = INTERIM_DIR / "_native_v2_base_r4.parquet"
    gebco_cache_r5 = INTERIM_DIR / "_native_v2_base_r5.parquet"
    gebco_cache_coast = INTERIM_DIR / "_native_v2_coast_ecef.npy"
    gebco_cache_stats = INTERIM_DIR / "_native_v2_stats.json"

    cached_files = [gebco_cache_r4, gebco_cache_r5, gebco_cache_coast]

    def cache_sha():
        return {p.name: sha256_file(p) for p in cached_files}

    stats = (
        json.loads(gebco_cache_stats.read_bytes())
        if gebco_cache_stats.is_file()
        else {}
    )
    if (
        all(p.is_file() for p in cached_files)
        and stats.get("inputs") == gebco_bindings
        and stats.get("cache") == cache_sha()
    ):
        print("[CACHE] Loading cached GEBCO+TID base H3 tables...", flush=True)
        df_r4 = pd.read_parquet(gebco_cache_r4)
        df_r5 = pd.read_parquet(gebco_cache_r5)
        coast_ecef = np.load(gebco_cache_coast)
        gebco_stats = json.loads(gebco_cache_stats.read_text(encoding="utf-8"))
    else:
        df_r4, df_r5, coast_ecef, gebco_stats = process_gebco_and_tid()
        df_r4.to_parquet(gebco_cache_r4, index=False, compression="zstd")
        df_r5.to_parquet(gebco_cache_r5, index=False, compression="zstd")
        np.save(gebco_cache_coast, coast_ecef)
        gebco_stats.update(inputs=gebco_bindings, cache=cache_sha())
        gebco_cache_stats.write_text(
            json.dumps(gebco_stats, indent=2), encoding="utf-8"
        )
    all_stats["gebco_tid"] = gebco_stats

    print("[STEP] Computing coastline distance & strait complexity...", flush=True)
    df_r4 = add_coast_and_chokepoint_features(df_r4, coast_ecef)
    r4_land_map = dict(
        zip(
            df_r4["h3_index"].tolist(),
            df_r4["land_frac"].to_numpy(dtype=np.float32).tolist(),
        )
    )
    # Exclude deep open ocean only after native assignment. A 60 km guard
    # band preserves the two-neighbourhood support of retained coastal cells.
    tree = cKDTree(coast_ecef)
    near = chord_to_gc_km(
        tree.query(latlon_to_ecef_km(df_r5.lat.values, df_r5.lon.values), workers=4)[0]
    )
    df_r5 = df_r5.loc[
        (near <= 210) | (df_r5.depth_min_m <= 500) | (df_r5.land_frac > 0)
    ].reset_index(drop=True)
    df_r5 = add_coast_and_chokepoint_features(
        df_r5, coast_ecef, parent_land_map=r4_land_map
    )
    # Keep res-5 strictly to global coastal/shelf band (dist_coast_km <= 150 or depth_min_m <= 500)
    df_r5 = df_r5.loc[
        (df_r5["dist_coast_km"] <= 150.0) | (df_r5["depth_min_m"] <= 500.0)
    ].reset_index(drop=True)
    print(f"[RES5] Filtered coastal/shelf cells: {len(df_r5):,}", flush=True)

    print("[STEP] Adding IHO DCDB multibeam survey effort...", flush=True)
    df_r4, s_dcdb4 = add_dcdb_features(df_r4, H3_PRIMARY_RES)
    df_r5, s_dcdb5 = add_dcdb_features(df_r5, H3_COASTAL_RES)
    all_stats["dcdb"] = {**s_dcdb4, **s_dcdb5}

    print("[STEP] Adding CLIWOC 2.1 sailing ship exposure...", flush=True)
    df_r4, s_cli4 = add_cliwoc_features(df_r4, H3_PRIMARY_RES)
    df_r5, s_cli5 = add_cliwoc_features(df_r5, H3_COASTAL_RES)
    all_stats["cliwoc"] = s_cli4

    print("[STEP] Adding ICOADS era shipping & marine meteorology...", flush=True)
    df_r4, s_ico4 = add_icoads_features(df_r4)
    df_r5, _ = add_icoads_features(df_r5)
    all_stats["icoads"] = s_ico4

    print(
        "[STEP] Adding PacIOOS/NOAA WaveWatch III global wave extremes...", flush=True
    )
    df_r4, s_ww3 = add_wave_extremes_features(df_r4)
    df_r5, _ = add_wave_extremes_features(df_r5)
    all_stats["ww3"] = s_ww3

    print("[STEP] Adding NOAA IBTrACS global tropical cyclones...", flush=True)
    df_r4, s_ib = add_ibtracs_features(df_r4, H3_PRIMARY_RES)
    df_r5, _ = add_ibtracs_features(df_r5, H3_COASTAL_RES)
    all_stats["ibtracs"] = s_ib

    print("[STEP] Adding NGA World Port Index distance & gravity...", flush=True)
    df_r4, s_wpi = add_port_features(df_r4)
    df_r5, _ = add_port_features(df_r5)
    all_stats["wpi"] = s_wpi

    print("[STEP] Adding World Bank/IMF global AIS density...", flush=True)
    df_r4, df_r5, s_ais = add_ais_features(df_r4, df_r5)
    all_stats["ais"] = s_ais

    print("[STEP] Adding sovereign capacity & ocean basins...", flush=True)
    df_r4, s_geo4 = add_sovereign_and_basin_features(df_r4)
    df_r5, s_geo5 = add_sovereign_and_basin_features(df_r5)
    all_stats["geo_r4"] = s_geo4
    all_stats["geo_r5"] = s_geo5

    # Derived physics interaction terms (explicitly documented, zero NaNs)
    for d in (df_r4, df_r5):
        # Shallow-water effective sonar resolution proxy: multibeam at 30m resolves wrecks far better than at 4000m!
        depth_atten = np.exp(
            -np.clip(d["depth_mean_m"].to_numpy(dtype=np.float32), 0.0, 6000.0) / 250.0
        )
        d["tid26_shallow_direct"] = (
            d["tid26_direct_frac"].to_numpy() * depth_atten
        ).astype(np.float32)
        d["tid19_shallow_direct"] = (
            d["tid19_direct_frac"].to_numpy() * depth_atten
        ).astype(np.float32)
        d["log_depth_mean"] = np.log1p(
            np.maximum(d["depth_mean_m"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_dist_coast"] = np.log1p(
            np.maximum(d["dist_coast_km"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_dist_port"] = np.log1p(
            np.maximum(d["dist_port_km"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_port_gravity"] = np.log1p(
            np.maximum(d["port_gravity"].to_numpy(), 0.0) * 100.0
        ).astype(np.float32)
        d["log_cliwoc"] = np.log1p(
            np.maximum(d["cliwoc_corridor_density"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_icoads_hist"] = np.log1p(
            np.maximum(d["icoads_nobs_hist_pre1946"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_icoads_sail"] = np.log1p(
            np.maximum(d["icoads_nobs_sail_1800_1870"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_icoads_steam"] = np.log1p(
            np.maximum(d["icoads_nobs_steam_1871_1913"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_icoads_ww"] = np.log1p(
            np.maximum(d["icoads_nobs_ww_1914_1945"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_icoads_postwar"] = np.log1p(
            np.maximum(d["icoads_nobs_postwar_1946_1999"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_dcdb_all"] = np.log1p(
            np.maximum(d["dcdb_mbes_km_all"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_dcdb_pre2015"] = np.log1p(
            np.maximum(d["dcdb_mbes_km_pre2015"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_dcdb_pre2020"] = np.log1p(
            np.maximum(d["dcdb_mbes_km_pre2020"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_shoal_relief"] = np.log1p(
            np.maximum(d["shoal_relief_m"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_roughness"] = np.log1p(
            np.maximum(d["roughness_m"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_cyclone_days"] = np.log1p(
            np.maximum(d["cyclone_days_smooth"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["log_hurr_days"] = np.log1p(
            np.maximum(d["cyclone_hurr_days_smooth"].to_numpy(), 0.0)
        ).astype(np.float32)
        d["has_shoal_lt20m"] = (d["depth_min_m"] <= 20.0).astype(np.int8)

        # Verify zero NaNs in numeric columns
        num_cols = d.select_dtypes(include=[np.number]).columns
        nan_counts = d[num_cols].isna().sum()
        bad_cols = nan_counts[nan_counts > 0]
        if len(bad_cols) > 0:
            raise ValueError(
                f"Unexpected NaNs in numeric feature columns: {bad_cols.to_dict()}"
            )

    p_r4 = INTERIM_DIR / f"h3_r{H3_PRIMARY_RES}_ocean_features.parquet"
    p_r5 = INTERIM_DIR / f"h3_r{H3_COASTAL_RES}_coastal_features.parquet"
    df_r4.to_parquet(p_r4, index=False, compression="zstd")
    df_r5.to_parquet(p_r5, index=False, compression="zstd")

    all_stats["features_sha256"] = {p.name: sha256_file(p) for p in [p_r4, p_r5]}
    all_stats["total_elapsed_sec"] = round(time.time() - t0, 1)
    all_stats["disk_usage_gib"] = round(wave2_disk_usage_gib(), 3)
    (INTERIM_DIR / "covariate_ingestion_stats.json").write_text(
        json.dumps(all_stats, indent=2), encoding="utf-8"
    )
    print(
        f"[DONE] Saved {p_r4.name} ({len(df_r4):,} rows, {p_r4.stat().st_size / 1e6:.1f} MB) and "
        f"{p_r5.name} ({len(df_r5):,} rows, {p_r5.stat().st_size / 1e6:.1f} MB) in {all_stats['total_elapsed_sec']}s "
        f"| disk={all_stats['disk_usage_gib']:.2f}/{MAX_DISK_GIB} GiB",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build global H3 ocean covariate feature stores."
    )
    parser.parse_args()
    build_all()


if __name__ == "__main__":
    main()
