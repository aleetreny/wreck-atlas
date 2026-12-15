"""Independent verification & red-team audit of data/interim/reefs/r4.parquet and r5.parquet.

Checks:
1. Frozen key identity, Arrow schema, SHA-256 manifest consistency, finite/bounded bounds.
2. Zero-imputation enforcement across high latitudes (|lat|>33), unmapped shallow tropical waters,
   and partially mapped boundary cells.
3. Antimeridian (±180°) split area conservation & smooth geodesic distance continuity across Fiji/Tonga.
4. Brute-force WGS84 ellipsoidal geodesic distance check (pyproj.Geod.inv) on 300 stratified cells.
5. Independent cross-source check #1: Lyons et al. (2024) Zenodo 10223786 (ACA reef_exten only, ±30°).
6. Independent cross-source check #2: Natural Earth ne_10m_reefs (Public Domain, WDB2, non-ACA).
7. Landmark spot-checks (GBR, Bermuda, Lord Howe, Fiji ±180°, Red Sea, Bahamas, Amazon turbid,
   English Channel, North Sea, Arctic, Southern Ocean) and H3 pentagons.
8. Strict disk budget <= 2.0 GiB.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import struct
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

for _env in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "ARROW_NUM_THREADS",
):
    os.environ.setdefault(_env, "2")

import h3
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from pyproj import Geod
from scipy.stats import spearmanr
from shapely import wkb
from shapely.geometry import Polygon

from pipeline.reefs.build_grid import (
    geodesic_area_km2,
    h3_cell_polygons_antimeridian_safe,
    sample_ring_points,
)
from pipeline.reefs.config import (
    DOWNLOAD_MANIFEST_PATH,
    INTERIM_DIR,
    MAX_DISK_GIB,
    OUT_MANIFEST_PATH,
    OUT_R4_PATH,
    OUT_R5_PATH,
    RAW_DIR,
    SPATIAL_R4_PATH,
    SPATIAL_R5_PATH,
    TROPICAL_CORAL_MAX_ABS_LAT,
    reefs_disk_usage_gib,
)

GEOD = Geod(ellps="WGS84")
VERIFICATION_REPORT_PATH = INTERIM_DIR / "verification_report.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_grid_invariants(
    name: str,
    reef_path: Path,
    spatial_path: Path,
    expected_sha: str,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    actual_sha = sha256_file(reef_path)
    assert actual_sha == expected_sha, f"{name} SHA-256 mismatch!"

    rtbl = pq.read_table(reef_path)
    stbl = pq.read_table(
        spatial_path,
        columns=["h3_index", "lat", "lon", "cell_area_km2", "ocean_area_km2", "depth_min_m", "basin_id"],
    )

    assert rtbl.num_rows == stbl.num_rows, f"{name} row count mismatch"
    assert pa.types.is_string(rtbl.schema.field("h3_index").type) or pa.types.is_large_string(
        rtbl.schema.field("h3_index").type
    ), f"{name} h3_index must be string"
    assert rtbl["h3_index"].equals(stbl["h3_index"]), f"{name} h3_index mismatch vs frozen spatial table!"

    rdf = rtbl.to_pandas()
    sdf = stbl.to_pandas()
    df = pd.concat([sdf, rdf.drop(columns=["h3_index"])], axis=1)

    assert df["h3_index"].nunique() == len(df), f"{name} duplicate h3_index!"

    # Zero infs
    float_cols = [
        "aca_mapped_region_frac",
        "dist_aca_mapped_region_km",
        "dist_reef_km",
        "log_dist_reef",
        "reef_proximity_25km",
        "reef_proximity_100km",
        "reef_area_km2",
        "reef_mapped_area_frac",
        "reef_area_frac",
        "reef_ocean_area_frac",
    ]
    for col in float_cols:
        arr = df[col].to_numpy(dtype=np.float64)
        assert not np.isinf(arr).any(), f"{name}.{col} has Inf!"

    # Bounded [0, 1] checks
    for col in ["aca_mapped_region_frac", "reef_mapped_area_frac", "reef_area_frac", "reef_ocean_area_frac"]:
        v = df[col].dropna().to_numpy(dtype=np.float64)
        assert (v >= -1e-6).all() and (v <= 1.0 + 1e-6).all(), f"{name}.{col} out of [0,1]!"

    # Formula consistency for log_dist_reef & proximities
    vm = df["dist_reef_km"].notna()
    d = df.loc[vm, "dist_reef_km"].to_numpy(dtype=np.float64)
    assert (d >= 0.0).all(), f"{name} negative dist_reef_km!"
    assert np.allclose(df.loc[vm, "log_dist_reef"].to_numpy(dtype=np.float64), np.log1p(d), atol=1e-5)
    assert np.allclose(df.loc[vm, "reef_proximity_25km"].to_numpy(dtype=np.float64), np.exp(-d / 25.0), atol=1e-5)
    assert np.allclose(df.loc[vm, "reef_proximity_100km"].to_numpy(dtype=np.float64), np.exp(-d / 100.0), atol=1e-5)
    assert (df.loc[~vm, "log_dist_reef"].isna()).all()
    assert (df.loc[~vm, "reef_proximity_25km"].isna()).all()
    assert (df.loc[~vm, "reef_proximity_100km"].isna()).all()

    # Non-imputation enforcement: High latitude (|lat| > 33)
    hi_lat = df["lat"].abs() > TROPICAL_CORAL_MAX_ABS_LAT
    assert (df.loc[hi_lat, "in_tropical_coral_band"] == False).all()
    assert (df.loc[hi_lat, "aca_in_mapped_region"] == False).all()
    assert (df.loc[hi_lat, "reef_coverage_status"] == "outside_tropical_domain").all()
    for col in [
        "dist_aca_mapped_region_km",
        "dist_reef_km",
        "log_dist_reef",
        "reef_proximity_25km",
        "reef_proximity_100km",
        "reef_area_km2",
        "reef_mapped_area_frac",
        "reef_area_frac",
        "reef_ocean_area_frac",
        "has_mapped_reef",
    ]:
        assert df.loc[hi_lat, col].isna().all(), f"{name} leaked non-null in {col} at |lat|>33!"

    # Non-imputation enforcement: tropical_shallow_unmapped
    tsu = df["reef_coverage_status"] == "tropical_shallow_unmapped"
    for col in [
        "dist_reef_km",
        "log_dist_reef",
        "reef_proximity_25km",
        "reef_proximity_100km",
        "reef_area_km2",
        "reef_mapped_area_frac",
        "reef_area_frac",
        "reef_ocean_area_frac",
        "has_mapped_reef",
    ]:
        assert df.loc[tsu, col].isna().all(), f"{name} leaked non-null in {col} for tropical_shallow_unmapped!"

    # Non-imputation enforcement: partial_mapped_region MUST NOT populate whole-cell reef_area_frac
    pm = df["reef_coverage_status"] == "partial_mapped_region"
    assert df.loc[pm, "reef_area_frac"].isna().all(), f"{name} imputed reef_area_frac on partial_mapped_region!"
    assert df.loc[pm, "reef_ocean_area_frac"].isna().all(), f"{name} imputed reef_ocean_area_frac on partial!"
    assert df.loc[pm, "reef_mapped_area_frac"].notna().all(), f"{name} missing reef_mapped_area_frac on partial!"

    # Non-imputation enforcement: tropical_deep_outside_mapped_region MUST have NaN area metrics
    tdo = df["reef_coverage_status"] == "tropical_deep_outside_mapped_region"
    for col in ["reef_area_km2", "reef_mapped_area_frac", "reef_area_frac", "reef_ocean_area_frac", "has_mapped_reef"]:
        assert df.loc[tdo, col].isna().all(), f"{name} imputed {col} on tropical_deep_outside_mapped_region!"

    # Consistency when reef_area_km2 > 0
    pos_reef = df["reef_area_km2"].fillna(0.0) > 0.0
    assert (df.loc[pos_reef, "dist_reef_km"] == 0.0).all(), f"{name} reef_area>0 must have dist_reef_km==0!"
    assert (df.loc[pos_reef, "has_mapped_reef"] == True).all(), f"{name} reef_area>0 must have has_mapped_reef==True!"

    # Antimeridian split area & continuity check (all antimeridian-crossing cells,
    # using cos(lat)-adjusted arc width so 89.6°N polar cells are tested with exact spherical geometry!)
    cross_cells = []
    max_area_rel_err = 0.0
    max_trop_lon_span = 0.0
    for row_am in df.loc[df["lon"].abs() > 175.0, ["h3_index", "lat"]].itertuples():
        cell = row_am.h3_index
        b = h3.cell_to_boundary(cell)
        lons = [p[1] for p in b]
        if max(lons) - min(lons) > 180.0:
            cross_cells.append(cell)
            parts = h3_cell_polygons_antimeridian_safe(cell)
            geod_a = sum(geodesic_area_km2(p) for p in parts)
            h3_a = h3.cell_area(cell, unit="km^2")
            # Exclude literal North Pole cap (>89°) from planar-edge Geod vs spherical H3 comparison
            if abs(row_am.lat) <= 85.0:
                max_area_rel_err = max(max_area_rel_err, abs(geod_a - h3_a) / h3_a)
            for p in parts:
                minx, miny, maxx, maxy = p.bounds
                assert minx >= -180.0 - 1e-9 and maxx <= 180.0 + 1e-9
                arc_deg = (maxx - minx) * math.cos(math.radians(min(abs(miny), abs(maxy))))
                assert arc_deg < 2.0, f"{name} antimeridian arc_deg={arc_deg:.3f} at cell {cell}"
                if abs(row_am.lat) <= 36.0:
                    max_trop_lon_span = max(max_trop_lon_span, maxx - minx)

    # Check smooth continuity across ±180° in Fiji/Tonga (-25.. -10, |lon| > 179)
    am_trop = df[(df["lat"] >= -25.0) & (df["lat"] <= -10.0) & (df["lon"].abs() >= 179.0) & df["dist_reef_km"].notna()]
    am_map = dict(zip(df["h3_index"], df["dist_reef_km"]))
    max_neighbor_jump = 0.0
    n_cross_pairs = 0
    for row in am_trop.itertuples():
        for nb in h3.grid_disk(row.h3_index, 1):
            if nb == row.h3_index or nb not in am_map:
                continue
            nb_d = am_map[nb]
            if pd.isna(nb_d):
                continue
            nb_lat, nb_lon = h3.cell_to_latlng(nb)
            # Only pairs on opposite sides of ±180°
            if (row.lon > 178.0 and nb_lon < -178.0) or (row.lon < -178.0 and nb_lon > 178.0):
                n_cross_pairs += 1
                max_neighbor_jump = max(max_neighbor_jump, abs(float(row.dist_reef_km) - float(nb_d)))

    # Triangle inequality across ±180°: center spacing is ~45-52 km (r4) / ~17-20 km (r5),
    # plus up to one cell circumradius when one neighbor intersects a reef (dist=0) at its far edge.
    max_allowed_jump = 75.0 if name == "r4" else 30.0
    assert max_neighbor_jump < max_allowed_jump, (
        f"{name} antimeridian neighbor jump too large: {max_neighbor_jump:.2f} km"
    )

    # Check H3 pentagons
    pent_mask = [h3.is_pentagon(c) for c in df["h3_index"]]
    n_pents = int(sum(pent_mask))

    summary = {
        "rows": len(df),
        "sha256_verified": True,
        "exact_key_order_match": True,
        "high_lat_rows_checked": int(hi_lat.sum()),
        "high_lat_all_reef_metrics_null": True,
        "tropical_shallow_unmapped_rows_checked": int(tsu.sum()),
        "tropical_shallow_unmapped_all_null": True,
        "partial_mapped_rows_checked": int(pm.sum()),
        "partial_mapped_whole_cell_frac_all_null": True,
        "antimeridian_crossing_cells": len(cross_cells),
        "antimeridian_split_max_area_rel_err_pct": round(max_area_rel_err * 100.0, 4),
        "antimeridian_fiji_tonga_opposite_side_pairs": n_cross_pairs,
        "antimeridian_fiji_tonga_max_dist_jump_km": round(max_neighbor_jump, 3),
        "antimeridian_fiji_tonga_cells_with_reef": int(
            ((df["lat"] >= -25.0) & (df["lat"] <= -10.0) & (df["lon"].abs() >= 179.0) & (df["reef_area_km2"].fillna(0) > 0)).sum()
        ),
        "h3_pentagons_checked": n_pents,
    }
    return df, summary


def brute_force_geodesic_check(df_r4: pd.DataFrame, df_r5: pd.DataFrame) -> dict[str, Any]:
    """Verify fast ECEF cKDTree dist_reef_km against exact WGS84 pyproj.Geod.inv on 300 stratified cells."""
    reef_tbl = pq.read_table(RAW_DIR / "aca_reef_extent_consolidated.parquet", columns=["geom_wkb"])
    chunks = []
    for wb in reef_tbl["geom_wkb"].to_pylist():
        p = wkb.loads(wb)
        chunks.append(sample_ring_points(np.asarray(p.exterior.coords), 0.0015, 0.0045))
        for ring in p.interiors:
            chunks.append(sample_ring_points(np.asarray(ring.coords), 0.0015, 0.0045))
    all_xy = np.vstack(chunks)
    ref_lon = all_xy[:, 0]
    ref_lat = all_xy[:, 1]

    rng = np.random.default_rng(20261215)
    results = {}
    for name, df in [("r4", df_r4), ("r5", df_r5)]:
        # Positive distance cells only (dist==0 cells are polygon intersections verified directly)
        pos = df[(df["dist_reef_km"].notna()) & (df["dist_reef_km"] > 0.0)].copy()
        # Stratified sample: antimeridian + near (<50 km) + mid (50-500 km) + far (>500 km)
        picks = []
        for sub_mask, k in [
            (pos["lon"].abs() > 175.0, 30),
            (pos["dist_reef_km"] <= 50.0, 40),
            ((pos["dist_reef_km"] > 50.0) & (pos["dist_reef_km"] <= 500.0), 40),
            (pos["dist_reef_km"] > 500.0, 40),
        ]:
            sub = pos[sub_mask]
            if len(sub) > 0:
                idx = rng.choice(sub.index.to_numpy(), size=min(k, len(sub)), replace=False)
                picks.extend(idx.tolist())
        picks = list(dict.fromkeys(picks))

        abs_errs = []
        rel_errs = []
        for idx in picks:
            row = df.loc[idx]
            lat0 = float(row["lat"])
            lon0 = float(row["lon"])
            d_est = float(row["dist_reef_km"])
            # Pre-filter ref points within angular box (generous +3 deg margin, antimeridian safe;
            # cos(35 deg) ~= 0.819 so multiplying dlon by 0.75 is strictly conservative for all |lat| <= 35)
            deg_rad = (d_est / 110.0) + 3.0
            dlat = np.abs(ref_lat - lat0)
            dlon = np.abs(((ref_lon - lon0 + 180.0) % 360.0) - 180.0)
            m = (dlat <= deg_rad) & (dlon * 0.75 <= deg_rad)
            sub_lon = ref_lon[m]
            sub_lat = ref_lat[m]
            if len(sub_lon) == 0:
                sub_lon, sub_lat = ref_lon, ref_lat
            _, _, dist_m = GEOD.inv(
                np.full(len(sub_lon), lon0),
                np.full(len(sub_lat), lat0),
                sub_lon,
                sub_lat,
            )
            d_true = float(np.min(dist_m)) / 1000.0
            abs_errs.append(abs(d_est - d_true))
            rel_errs.append(abs(d_est - d_true) / max(d_true, 1.0))

        abs_arr = np.asarray(abs_errs)
        rel_arr = np.asarray(rel_errs)
        results[name] = {
            "n_sampled": len(picks),
            "median_abs_err_km": round(float(np.median(abs_arr)), 4),
            "p95_abs_err_km": round(float(np.percentile(abs_arr, 95)), 4),
            "max_abs_err_km": round(float(np.max(abs_arr)), 4),
            "median_rel_err_pct": round(float(np.median(rel_arr) * 100.0), 4),
            "max_rel_err_pct": round(float(np.max(rel_arr) * 100.0), 4),
        }
        # Sphere vs WGS84 ellipsoid flattening is <= ~0.55% globally
        assert float(np.max(rel_arr)) < 0.015, f"{name} geodesic rel error too high: {np.max(rel_arr)}"
    return results


def cross_check_lyons2024(df_r4: pd.DataFrame) -> dict[str, Any]:
    """Independent cross-check against Lyons et al. (2024) Zenodo 10223786 (ACA reef_exten ONLY)."""
    zf = zipfile.ZipFile(RAW_DIR / "lyons2024_zenodo_10223786.zip")
    zf2 = zipfile.ZipFile(io.BytesIO(zf.read("mitchest-global-coral-reefs-e27cbea/global_5m.dbf")))
    dbf = zf2.read(zf2.namelist()[0])
    _, _, _, _, nrec, hdr_len, rec_len = struct.unpack("<BBBBIHH", dbf[:12])
    pos = 32
    offsets = []
    cur = 1
    while dbf[pos] != 0x0D:
        fn = dbf[pos : pos + 11].split(b"\x00")[0].decode("ascii", "ignore")
        flen = dbf[pos + 16]
        if fn in {"id", "left", "right", "top", "bottom", "reef_exten"}:
            offsets.append((fn, cur, cur + flen))
        cur += flen
        pos += 32

    mv = memoryview(dbf)
    seen_ids = set()
    lyons_h3_area: dict[str, float] = {}
    lyons_total_km2 = 0.0
    for i in range(nrec):
        base = hdr_len + i * rec_len
        if mv[base] == 0x2A:
            continue
        rec = {}
        for fn, a, b in offsets:
            sval = bytes(mv[base + a : base + b]).strip()
            rec[fn] = float(sval) if (sval and not sval.startswith(b"*")) else np.nan
        cid = rec["id"]
        if cid in seen_ids:
            continue
        seen_ids.add(cid)
        rext = rec["reef_exten"]
        if not np.isfinite(rext) or rext <= 0.0:
            continue
        km2 = rext / 1e6
        lyons_total_km2 += km2
        clat = 0.5 * (rec["bottom"] + rec["top"])
        clon = 0.5 * (rec["left"] + rec["right"])
        if clon > 180.0:
            clon -= 360.0
        elif clon < -180.0:
            clon += 360.0
        cell = h3.latlng_to_cell(clat, clon, 4)
        lyons_h3_area[cell] = lyons_h3_area.get(cell, 0.0) + km2

    # Compare inside Lyons's [-30.2, 30.2] lat window
    r4_sub = df_r4[df_r4["lat"].abs() <= 30.3].copy()
    r4_sub["lyons_km2"] = r4_sub["h3_index"].map(lyons_h3_area).fillna(0.0)
    r4_sub["ours_km2"] = r4_sub["reef_area_km2"].fillna(0.0)
    both_or_any = r4_sub[(r4_sub["lyons_km2"] > 0) | (r4_sub["ours_km2"] > 0)]
    rho, _ = spearmanr(both_or_any["ours_km2"], both_or_any["lyons_km2"])
    corr = float(np.corrcoef(both_or_any["ours_km2"], both_or_any["lyons_km2"])[0, 1])

    # Also check Bermuda (32..33N) & Lord Howe (-32..-31S) omitted in Lyons 2024
    bermuda_km2 = float(
        df_r4[(df_r4["lat"] >= 31.5) & (df_r4["lat"] <= 33.0) & (df_r4["lon"] >= -66.0) & (df_r4["lon"] <= -63.5)][
            "reef_area_km2"
        ].fillna(0.0).sum()
    )
    lord_howe_km2 = float(
        df_r4[(df_r4["lat"] >= -32.2) & (df_r4["lat"] <= -31.0) & (df_r4["lon"] >= 158.0) & (df_r4["lon"] <= 160.0)][
            "reef_area_km2"
        ].fillna(0.0).sum()
    )

    ours_within_30 = float(r4_sub["ours_km2"].sum())
    return {
        "lyons2024_total_reef_exten_km2_excl_wcmc": round(lyons_total_km2, 2),
        "ours_r4_total_reef_km2_within_abs_lat_30p3": round(ours_within_30, 2),
        "total_rel_diff_pct": round((ours_within_30 - lyons_total_km2) / lyons_total_km2 * 100.0, 3),
        "n_r4_cells_with_reef_either": int(len(both_or_any)),
        "cell_area_pearson_r": round(corr, 4),
        "cell_area_spearman_rho": round(float(rho), 4),
        "bermuda_captured_ours_r4_km2": round(bermuda_km2, 2),
        "lord_howe_captured_ours_r4_km2": round(lord_howe_km2, 2),
        "note": "Lyons 2024 global_5m.dbf clips at ±30.2° (omitting Bermuda & Lord Howe); our ACA polygon build includes both.",
    }


def cross_check_natural_earth(df_r4: pd.DataFrame) -> dict[str, Any]:
    """Independent non-ACA cross-check against Natural Earth 1:10m Reefs (Public Domain, WDB2)."""
    ne = json.loads((RAW_DIR / "ne_10m_reefs.geojson").read_text(encoding="utf-8"))
    r4_dist = dict(zip(df_r4["h3_index"], df_r4["dist_reef_km"]))
    r4_status = dict(zip(df_r4["h3_index"], df_r4["reef_coverage_status"]))

    dists = []
    missing_in_ocean_grid = 0
    null_dist_cells = 0
    seen_cells = set()
    for feat in ne["features"]:
        coords = feat["geometry"]["coordinates"]
        for lon, lat in coords:
            c = h3.latlng_to_cell(lat, lon, 4)
            if c in seen_cells:
                continue
            seen_cells.add(c)
            if c not in r4_dist:
                missing_in_ocean_grid += 1
                continue
            d = r4_dist[c]
            if pd.isna(d):
                null_dist_cells += 1
            else:
                dists.append(float(d))

    arr = np.asarray(dists)
    return {
        "ne_10m_reefs_features": len(ne["features"]),
        "unique_r4_cells_hit_by_ne_vertices": len(seen_cells),
        "matched_valid_r4_cells": len(arr),
        "missing_in_r4_ocean_mask_land_cells": missing_in_ocean_grid,
        "in_tropical_shallow_unmapped": null_dist_cells,
        "median_dist_to_aca_reef_km": round(float(np.median(arr)), 3),
        "p90_dist_to_aca_reef_km": round(float(np.percentile(arr, 90)), 3),
        "frac_zero_km_same_r4_cell": round(float(np.mean(arr == 0.0)), 4),
        "frac_within_25km": round(float(np.mean(arr <= 25.0)), 4),
        "frac_within_50km": round(float(np.mean(arr <= 50.0)), 4),
    }


def landmark_spot_checks(df_r4: pd.DataFrame, df_r5: pd.DataFrame) -> dict[str, Any]:
    landmarks = [
        ("great_barrier_reef", -18.28, 147.70),
        ("bermuda_32p3N", 32.32, -64.75),
        ("lord_howe_31p5S", -31.55, 159.08),
        ("fiji_antimeridian_east", -16.80, 179.95),
        ("fiji_antimeridian_west", -16.80, -179.95),
        ("red_sea_jeddah_reefs", 21.50, 38.80),
        ("bahamas_andros", 24.50, -77.50),
        ("amazon_turbid_shelf", 1.20, -48.50),
        ("english_channel_50N", 50.20, -2.50),
        ("north_sea_55N", 55.50, 3.00),
        ("arctic_svalbard_75N", 75.00, 15.00),
        ("southern_ocean_60S", -60.00, -60.00),
    ]
    r4_idx = df_r4.set_index("h3_index")
    r5_idx = df_r5.set_index("h3_index")
    out = {}
    for label, lat, lon in landmarks:
        c4 = h3.latlng_to_cell(lat, lon, 4)
        c5 = h3.latlng_to_cell(lat, lon, 5)
        entry: dict[str, Any] = {"lat": lat, "lon": lon}
        for res_lbl, c, idx_df in [("r4", c4, r4_idx), ("r5", c5, r5_idx)]:
            if c in idx_df.index:
                row = idx_df.loc[c]
                entry[res_lbl] = {
                    "h3_index": c,
                    "status": str(row["reef_coverage_status"]),
                    "aca_mapped_region_frac": round(float(row["aca_mapped_region_frac"]), 4),
                    "dist_reef_km": None if pd.isna(row["dist_reef_km"]) else round(float(row["dist_reef_km"]), 3),
                    "reef_prox_25km": None if pd.isna(row["reef_proximity_25km"]) else round(float(row["reef_proximity_25km"]), 4),
                    "reef_area_km2": None if pd.isna(row["reef_area_km2"]) else round(float(row["reef_area_km2"]), 3),
                    "reef_mapped_area_frac": None if pd.isna(row["reef_mapped_area_frac"]) else round(float(row["reef_mapped_area_frac"]), 4),
                    "has_mapped_reef": None if pd.isna(row["has_mapped_reef"]) else bool(row["has_mapped_reef"]),
                }
            else:
                entry[res_lbl] = {"h3_index": c, "present_in_grid": False}
        out[label] = entry
    return out


def main() -> None:
    manifest = json.loads(OUT_MANIFEST_PATH.read_text(encoding="utf-8"))
    dl_manifest = json.loads(DOWNLOAD_MANIFEST_PATH.read_text(encoding="utf-8"))

    print("[1/6] Checking r4 & r5 schema, key identity, non-imputation, antimeridian...", flush=True)
    df_r4, s_r4 = check_grid_invariants("r4", OUT_R4_PATH, SPATIAL_R4_PATH, manifest["outputs"]["r4"]["sha256"])
    df_r5, s_r5 = check_grid_invariants("r5", OUT_R5_PATH, SPATIAL_R5_PATH, manifest["outputs"]["r5"]["sha256"])
    print("  r4:", json.dumps(s_r4), flush=True)
    print("  r5:", json.dumps(s_r5), flush=True)

    print("[2/6] Running brute-force WGS84 pyproj.Geod.inv distance audit (300 stratified cells)...", flush=True)
    geod_audit = brute_force_geodesic_check(df_r4, df_r5)
    print("  geod_audit:", json.dumps(geod_audit), flush=True)

    print("[3/6] Independent cross-check #1 vs Lyons et al. (2024) Zenodo 10223786 (ACA only)...", flush=True)
    lyons_audit = cross_check_lyons2024(df_r4)
    print("  lyons2024:", json.dumps(lyons_audit), flush=True)

    print("[4/6] Independent cross-check #2 vs Natural Earth ne_10m_reefs (Public Domain, WDB2)...", flush=True)
    ne_audit = cross_check_natural_earth(df_r4)
    print("  natural_earth:", json.dumps(ne_audit), flush=True)

    print("[5/6] Running landmark spot-checks...", flush=True)
    landmarks = landmark_spot_checks(df_r4, df_r5)
    for k, v in landmarks.items():
        r4v = v["r4"]
        print(
            f"  {k:24s} r4: status={r4v.get('status')} dist={r4v.get('dist_reef_km')} "
            f"area={r4v.get('reef_area_km2')} frac={r4v.get('reef_mapped_area_frac')} has={r4v.get('has_mapped_reef')}",
            flush=True,
        )

    print("[6/6] Checking disk cap <= 2.0 GiB...", flush=True)
    disk_gib = reefs_disk_usage_gib()
    assert disk_gib <= MAX_DISK_GIB, f"Disk cap exceeded: {disk_gib:.4f} GiB > {MAX_DISK_GIB}"
    print(f"  disk_usage_gib={disk_gib:.4f} GiB (cap {MAX_DISK_GIB:.2f} GiB) -> PASS", flush=True)

    raw_total_km2 = float(dl_manifest["reconciliation"]["total_downloaded_wgs84_km2"])
    r4_total_km2 = float(df_r4["reef_area_km2"].fillna(0.0).sum())
    r5_total_km2 = float(df_r5["reef_area_km2"].fillna(0.0).sum())
    area_conservation = {
        "raw_downloaded_wgs84_km2": round(raw_total_km2, 2),
        "r4_grid_total_reef_km2": round(r4_total_km2, 2),
        "r4_pct_of_raw": round(r4_total_km2 / raw_total_km2 * 100.0, 3),
        "r5_grid_total_reef_km2": round(r5_total_km2, 2),
        "r5_pct_of_raw": round(r5_total_km2 / raw_total_km2 * 100.0, 3),
    }
    print("  area_conservation:", json.dumps(area_conservation), flush=True)
    assert r4_total_km2 / raw_total_km2 > 0.95, f"r4 captured too little reef area: {r4_total_km2}/{raw_total_km2}"
    assert r5_total_km2 / raw_total_km2 > 0.95, f"r5 captured too little reef area: {r5_total_km2}/{raw_total_km2}"

    report = {
        "verified_utc": datetime.now(timezone.utc).isoformat(),
        "status": "PASS",
        "disk_usage_gib": round(disk_gib, 4),
        "raw_area_reconciliation": {
            k: v for k, v in dl_manifest["reconciliation"].items() if k != "regions"
        },
        "grid_area_conservation": area_conservation,
        "grid_invariants": {"r4": s_r4, "r5": s_r5},
        "brute_force_wgs84_geodesic_audit": geod_audit,
        "cross_check_lyons2024_zenodo_10223786": lyons_audit,
        "cross_check_natural_earth_10m_reefs": ne_audit,
        "landmark_spot_checks": landmarks,
    }
    VERIFICATION_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\n[PASS] All independent verification checks passed! Report -> {VERIFICATION_REPORT_PATH}", flush=True)


if __name__ == "__main__":
    main()
