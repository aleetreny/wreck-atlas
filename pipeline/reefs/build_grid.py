"""Build antimeridian-safe, zero-imputation H3 r4 & r5 marine reef covariate tables.

Reads (read-only):
- data/interim/spatial/h3_r4_ocean_features.parquet  (frozen keys)
- data/interim/spatial/h3_r5_coastal_features.parquet (frozen keys)
- data/raw/reefs/aca_mapped_regions.geojson          (CC BY 4.0)
- data/raw/reefs/aca_reef_extent_consolidated.parquet (CC BY 4.0)

Writes (exclusively in data/interim/reefs/):
- data/interim/reefs/r4.parquet
- data/interim/reefs/r5.parquet
- data/interim/reefs/manifest.json
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Hard CPU thread cap <= 2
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
from scipy.spatial import cKDTree
from shapely import make_valid, prepare, wkb
from shapely.affinity import translate
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, box, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

from pipeline.reefs.config import (
    DOWNLOAD_MANIFEST_PATH,
    INTERIM_DIR,
    MAX_DISK_GIB,
    MAX_THREADS,
    OUT_MANIFEST_PATH,
    OUT_R4_PATH,
    OUT_R5_PATH,
    RAW_DIR,
    SOURCES,
    SPATIAL_R4_PATH,
    SPATIAL_R5_PATH,
    TROPICAL_CORAL_MAX_ABS_LAT,
    reefs_disk_usage_gib,
)

EARTH_RADIUS_KM = 6371.0088
GEOD = Geod(ellps="WGS84")

# Shallow tropical water threshold (m) below which unmapped tropical cells cannot
# safely be assumed reef-free (optical ACA limit is ~15-20 m; 50 m gives a conservative buffer).
SHALLOW_UNMAPPED_DEPTH_M = 50.0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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


def extract_polygons(geom) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if not geom.is_valid:
        geom = make_valid(geom)
    out: list[Polygon] = []
    if isinstance(geom, Polygon):
        if not geom.is_empty and geom.area > 0:
            out.append(geom)
    elif isinstance(geom, (MultiPolygon, GeometryCollection)):
        for sub in geom.geoms:
            out.extend(extract_polygons(sub))
    return out


def geodesic_area_km2(geom) -> float:
    if geom is None or geom.is_empty:
        return 0.0
    area_m2, _ = GEOD.geometry_area_perimeter(geom)
    return abs(area_m2) / 1e6


def h3_cell_polygons_antimeridian_safe(cell: str) -> list[Polygon]:
    """Return 1 or 2 valid WGS84 Polygons in [-180, 180] for an H3 cell, splitting across ±180°."""
    boundary = h3.cell_to_boundary(cell)
    lats = [pt[0] for pt in boundary]
    lons = [pt[1] for pt in boundary]
    if max(lons) - min(lons) > 180.0:
        shifted_lons = [x + 360.0 if x < 0.0 else x for x in lons]
        p_shift = Polygon(zip(shifted_lons, lats))
        if not p_shift.is_valid:
            p_shift = make_valid(p_shift)
        east = p_shift.intersection(box(0.0, -90.0, 180.0, 90.0))
        west_s = p_shift.intersection(box(180.0, -90.0, 360.0, 90.0))
        west = translate(west_s, xoff=-360.0) if not west_s.is_empty else west_s
        return extract_polygons(east) + extract_polygons(west)
    p = Polygon(zip(lons, lats))
    if not p.is_valid:
        p = make_valid(p)
    return extract_polygons(p)


def tile_large_polygon(poly: Polygon, max_vertices: int = 400, step_deg: float = 0.5) -> list[Polygon]:
    """Subdivide large complex polygons on an exact disjoint degree grid to accelerate intersection."""
    n_verts = len(poly.exterior.coords) + sum(len(r.coords) for r in poly.interiors)
    if n_verts <= max_vertices:
        return [poly]
    minx, miny, maxx, maxy = poly.bounds
    x0 = math.floor(minx / step_deg) * step_deg
    y0 = math.floor(miny / step_deg) * step_deg
    x1 = math.ceil(maxx / step_deg) * step_deg
    y1 = math.ceil(maxy / step_deg) * step_deg
    if (x1 - x0) <= step_deg and (y1 - y0) <= step_deg:
        return [poly]
    prepare(poly)
    out: list[Polygon] = []
    nx = int(round((x1 - x0) / step_deg))
    ny = int(round((y1 - y0) / step_deg))
    for ix in range(nx):
        xa = x0 + ix * step_deg
        xb = xa + step_deg
        for iy in range(ny):
            ya = y0 + iy * step_deg
            yb = ya + step_deg
            cell_box = box(xa, ya, xb, yb)
            if not poly.intersects(cell_box):
                continue
            if poly.contains(cell_box):
                out.append(cell_box)
            else:
                out.extend(extract_polygons(poly.intersection(cell_box)))
    return out


def sample_ring_points(
    coords: np.ndarray,
    min_step_deg: float = 0.0015,  # ~165 m at equator (thins 5m vertices)
    max_step_deg: float = 0.0045,  # ~500 m at equator (densifies long straight edges)
) -> np.ndarray:
    """Thin overly dense vertices and densify long segments so max spacing <= ~0.5 km."""
    if len(coords) == 0:
        return np.empty((0, 2), dtype=np.float64)
    if len(coords) == 1:
        return coords.astype(np.float64)

    # First pass: compute step lengths in degrees (fast exact bound since 1 deg <= 111.32 km)
    pts = np.asarray(coords, dtype=np.float64)[:, :2]
    kept_lon: list[float] = [float(pts[0, 0])]
    kept_lat: list[float] = [float(pts[0, 1])]
    last_x = float(pts[0, 0])
    last_y = float(pts[0, 1])

    for i in range(1, len(pts)):
        x = float(pts[i, 0])
        y = float(pts[i, 1])
        dx = x - last_x
        dy = y - last_y
        dist = math.hypot(dx, dy)
        if dist < min_step_deg and i < len(pts) - 1:
            continue
        if dist > max_step_deg:
            n_sub = int(math.ceil(dist / max_step_deg))
            for k in range(1, n_sub):
                t = k / n_sub
                kept_lon.append(last_x + t * dx)
                kept_lat.append(last_y + t * dy)
        kept_lon.append(x)
        kept_lat.append(y)
        last_x = x
        last_y = y

    return np.column_stack([kept_lon, kept_lat])


def build_boundary_ecef_tree(
    polygons: list[Polygon],
    min_step_deg: float = 0.0015,
    max_step_deg: float = 0.0045,
) -> tuple[cKDTree, int]:
    """Build an antimeridian-proof 3D ECEF cKDTree over polygon exterior + interior ring vertices."""
    chunks: list[np.ndarray] = []
    for poly in polygons:
        chunks.append(sample_ring_points(np.asarray(poly.exterior.coords), min_step_deg, max_step_deg))
        for ring in poly.interiors:
            chunks.append(sample_ring_points(np.asarray(ring.coords), min_step_deg, max_step_deg))
    all_xy = np.vstack(chunks) if chunks else np.empty((0, 2), dtype=np.float64)
    ecef = latlon_to_ecef_km(all_xy[:, 1], all_xy[:, 0])
    tree = cKDTree(ecef)
    return tree, len(all_xy)


def process_grid(
    grid_name: str,
    spatial_path: Path,
    out_path: Path,
    reg_tiles: list[Polygon],
    reg_tree: STRtree,
    reg_ecef_tree: cKDTree,
    reef_tiles: list[Polygon],
    reef_tree: STRtree,
    reef_ecef_tree: cKDTree,
) -> dict[str, Any]:
    t0 = time.time()
    print(f"\n=== Processing {grid_name} from {spatial_path.name} ===", flush=True)
    src_tbl = pq.read_table(
        spatial_path,
        columns=["h3_index", "lat", "lon", "cell_area_km2", "ocean_area_km2", "depth_min_m"],
    )
    h3_col = src_tbl["h3_index"]
    h3_list = h3_col.to_pylist()
    lat = src_tbl["lat"].to_numpy(zero_copy_only=False).astype(np.float64)
    lon = src_tbl["lon"].to_numpy(zero_copy_only=False).astype(np.float64)
    ocean_area_km2 = src_tbl["ocean_area_km2"].to_numpy(zero_copy_only=False).astype(np.float64)
    depth_min_m = src_tbl["depth_min_m"].to_numpy(zero_copy_only=False).astype(np.float64)
    n = len(h3_list)

    in_tropical_band = np.abs(lat) <= TROPICAL_CORAL_MAX_ABS_LAT

    # Outputs initialized conservatively (NaN / None where unmapped -> zero imputation!)
    aca_mapped_frac = np.zeros(n, dtype=np.float64)
    aca_mapped_area_km2 = np.zeros(n, dtype=np.float64)
    cell_geod_area_km2 = np.full(n, np.nan, dtype=np.float64)
    reef_area_raw_km2 = np.zeros(n, dtype=np.float64)

    # Only cells within |lat| <= 36° can physically intersect ACA polygons (max |lat| = 32.71°)
    cand_indices = np.where(np.abs(lat) <= 36.0)[0]
    print(f"  Total cells: {n:,}; candidate cells (|lat|<=36): {len(cand_indices):,}", flush=True)

    n_antimeridian_cand = 0
    chunk_size = 20000
    for start in range(0, len(cand_indices), chunk_size):
        chunk_idx = cand_indices[start : start + chunk_size]
        part_geoms: list[Polygon] = []
        part_owner: list[int] = []
        cell_parts_map: dict[int, list[Polygon]] = {}

        for i in chunk_idx:
            parts = h3_cell_polygons_antimeridian_safe(h3_list[i])
            if len(parts) > 1:
                n_antimeridian_cand += 1
            cell_parts_map[int(i)] = parts
            for p in parts:
                part_geoms.append(p)
                part_owner.append(int(i))

        # Vectorized C++ R-tree intersection queries for the whole chunk
        reg_pairs = reg_tree.query(part_geoms, predicate="intersects")
        reef_pairs = reef_tree.query(part_geoms, predicate="intersects")

        cell_reg_hits: dict[int, list[tuple[int, int]]] = {}
        for p_idx, t_idx in zip(reg_pairs[0].tolist(), reg_pairs[1].tolist()):
            ci = part_owner[p_idx]
            cell_reg_hits.setdefault(ci, []).append((p_idx, t_idx))

        cell_reef_hits: dict[int, list[tuple[int, int]]] = {}
        for p_idx, t_idx in zip(reef_pairs[0].tolist(), reef_pairs[1].tolist()):
            ci = part_owner[p_idx]
            cell_reef_hits.setdefault(ci, []).append((p_idx, t_idx))

        active_cells = set(cell_reg_hits.keys()) | set(cell_reef_hits.keys())
        for ci in active_cells:
            parts = cell_parts_map[ci]
            c_area = sum(geodesic_area_km2(p) for p in parts)
            cell_geod_area_km2[ci] = c_area

            rh_list = cell_reg_hits.get(ci)
            if rh_list:
                # Fast path: single-part cell completely contained inside one region tile
                if len(parts) == 1 and any(reg_tiles[t_idx].contains(parts[0]) for _, t_idx in rh_list):
                    aca_mapped_area_km2[ci] = c_area
                    aca_mapped_frac[ci] = 1.0
                else:
                    reg_pieces = []
                    for p_idx, t_idx in rh_list:
                        inter = reg_tiles[t_idx].intersection(part_geoms[p_idx])
                        if not inter.is_empty:
                            reg_pieces.append(inter)
                    if reg_pieces:
                        reg_union = unary_union(reg_pieces) if len(reg_pieces) > 1 else reg_pieces[0]
                        m_area = geodesic_area_km2(reg_union)
                        aca_mapped_area_km2[ci] = m_area
                        aca_mapped_frac[ci] = min(1.0, max(0.0, m_area / c_area)) if c_area > 0 else 0.0

            fh_list = cell_reef_hits.get(ci)
            if fh_list:
                reef_pieces = []
                for p_idx, t_idx in fh_list:
                    inter = reef_tiles[t_idx].intersection(part_geoms[p_idx])
                    if not inter.is_empty:
                        reef_pieces.append(inter)
                if reef_pieces:
                    reef_union = unary_union(reef_pieces) if len(reef_pieces) > 1 else reef_pieces[0]
                    reef_area_raw_km2[ci] = geodesic_area_km2(reef_union)

        print(
            f"    chunk {min(start+chunk_size, len(cand_indices)):,}/{len(cand_indices):,} "
            f"(active={len(active_cells):,}, {time.time()-t0:.1f}s)",
            flush=True,
        )

    print(
        f"  Intersections done in {time.time()-t0:.1f}s "
        f"(antimeridian split candidates: {n_antimeridian_cand}, "
        f"sum reef_area_km2={reef_area_raw_km2.sum():,.2f} km2)",
        flush=True,
    )

    # Audit any cells where reef polygon touched outside mapped region envelope
    reef_outside_mapped = (reef_area_raw_km2 > 0.0) & (aca_mapped_area_km2 == 0.0)
    n_reef_outside_mapped = int(reef_outside_mapped.sum())
    if n_reef_outside_mapped > 0:
        print(f"  [note] {n_reef_outside_mapped} cells had reef slivers outside Mapped Region bbox", flush=True)
        aca_mapped_area_km2 = np.where(reef_outside_mapped, reef_area_raw_km2, aca_mapped_area_km2)
        aca_mapped_frac = np.where(
            reef_outside_mapped & (cell_geod_area_km2 > 0),
            np.clip(reef_area_raw_km2 / cell_geod_area_km2, 0.0, 1.0),
            aca_mapped_frac,
        )

    aca_in_mapped = (aca_mapped_frac > 0.0) | (reef_area_raw_km2 > 0.0)
    full_mapped = aca_mapped_frac >= 0.99
    partial_mapped = aca_in_mapped & (~full_mapped)
    trop_shallow_unmapped = in_tropical_band & (~aca_in_mapped) & (depth_min_m <= SHALLOW_UNMAPPED_DEPTH_M)
    trop_deep_outside = in_tropical_band & (~aca_in_mapped) & (depth_min_m > SHALLOW_UNMAPPED_DEPTH_M)
    outside_trop = (~in_tropical_band) & (~aca_in_mapped)

    # Check zero leakage across |lat|>33
    assert int((~in_tropical_band & aca_in_mapped).sum()) == 0, "Unexpected ACA coverage outside |lat|<=33!"

    coverage_status = np.empty(n, dtype=object)
    coverage_status[full_mapped] = "full_mapped_region"
    coverage_status[partial_mapped] = "partial_mapped_region"
    coverage_status[trop_deep_outside] = "tropical_deep_outside_mapped_region"
    coverage_status[trop_shallow_unmapped] = "tropical_shallow_unmapped"
    coverage_status[outside_trop] = "outside_tropical_domain"

    # Compute exact spherical distances in 3D ECEF ONLY for tropical band cells (workers <= 2)
    dist_mapped_region_km = np.full(n, np.nan, dtype=np.float64)
    dist_reef_km = np.full(n, np.nan, dtype=np.float64)

    trop_idx = np.where(in_tropical_band)[0]
    pts_trop_ecef = latlon_to_ecef_km(lat[trop_idx], lon[trop_idx])

    chords_reg, _ = reg_ecef_tree.query(pts_trop_ecef, k=1, workers=MAX_THREADS)
    d_reg = chord_to_gc_km(chords_reg)
    d_reg = np.where(aca_in_mapped[trop_idx], 0.0, d_reg)
    dist_mapped_region_km[trop_idx] = d_reg

    # Valid distance mask: strictly NaN outside tropical domain AND strictly NaN in tropical_shallow_unmapped!
    dist_valid_mask = aca_in_mapped | trop_deep_outside
    valid_idx = np.where(dist_valid_mask)[0]
    pts_valid_ecef = latlon_to_ecef_km(lat[valid_idx], lon[valid_idx])
    chords_reef, _ = reef_ecef_tree.query(pts_valid_ecef, k=1, workers=MAX_THREADS)
    d_reef = chord_to_gc_km(chords_reef)
    d_reef = np.where(reef_area_raw_km2[valid_idx] > 0.0, 0.0, d_reef)
    dist_reef_km[valid_idx] = d_reef

    log_dist_reef = np.where(np.isfinite(dist_reef_km), np.log1p(dist_reef_km), np.nan)
    reef_prox_25 = np.where(np.isfinite(dist_reef_km), np.exp(-dist_reef_km / 25.0), np.nan)
    reef_prox_100 = np.where(np.isfinite(dist_reef_km), np.exp(-dist_reef_km / 100.0), np.nan)

    # Zero-imputation area & presence metrics
    reef_area_out = np.where(aca_in_mapped, reef_area_raw_km2, np.nan)
    eff_mapped_area = np.maximum(aca_mapped_area_km2, reef_area_raw_km2)
    reef_mapped_area_frac = np.where(
        aca_in_mapped & (eff_mapped_area > 0.0),
        np.clip(reef_area_raw_km2 / np.where(eff_mapped_area > 0.0, eff_mapped_area, 1.0), 0.0, 1.0),
        np.nan,
    )
    reef_area_frac = np.where(
        full_mapped & (cell_geod_area_km2 > 0.0),
        np.clip(reef_area_raw_km2 / np.where(cell_geod_area_km2 > 0.0, cell_geod_area_km2, 1.0), 0.0, 1.0),
        np.nan,
    )
    n_reef_gt_ocean = int((full_mapped & (ocean_area_km2 > 0.0) & (reef_area_raw_km2 > ocean_area_km2)).sum())
    reef_ocean_area_frac = np.where(
        full_mapped & (ocean_area_km2 > 0.0),
        np.clip(reef_area_raw_km2 / np.where(ocean_area_km2 > 0.0, ocean_area_km2, 1.0), 0.0, 1.0),
        np.nan,
    )

    # Nullable boolean has_mapped_reef: True if reef present, False ONLY if full_mapped & area==0, else None!
    has_reef_list: list[bool | None] = []
    for i in range(n):
        if reef_area_raw_km2[i] > 0.0:
            has_reef_list.append(True)
        elif full_mapped[i]:
            has_reef_list.append(False)
        else:
            has_reef_list.append(None)

    out_tbl = pa.table(
        {
            "h3_index": h3_col.cast(pa.large_string()),
            "aca_mapped_region_frac": pa.array(aca_mapped_frac.astype(np.float32), type=pa.float32()),
            "aca_in_mapped_region": pa.array(aca_in_mapped, type=pa.bool_()),
            "in_tropical_coral_band": pa.array(in_tropical_band, type=pa.bool_()),
            "reef_coverage_status": pa.array(coverage_status.tolist(), type=pa.large_string()),
            "dist_aca_mapped_region_km": pa.array(dist_mapped_region_km.astype(np.float32), type=pa.float32()),
            "dist_reef_km": pa.array(dist_reef_km.astype(np.float32), type=pa.float32()),
            "log_dist_reef": pa.array(log_dist_reef.astype(np.float32), type=pa.float32()),
            "reef_proximity_25km": pa.array(reef_prox_25.astype(np.float32), type=pa.float32()),
            "reef_proximity_100km": pa.array(reef_prox_100.astype(np.float32), type=pa.float32()),
            "reef_area_km2": pa.array(reef_area_out.astype(np.float32), type=pa.float32()),
            "reef_mapped_area_frac": pa.array(reef_mapped_area_frac.astype(np.float32), type=pa.float32()),
            "reef_area_frac": pa.array(reef_area_frac.astype(np.float32), type=pa.float32()),
            "reef_ocean_area_frac": pa.array(reef_ocean_area_frac.astype(np.float32), type=pa.float32()),
            "has_mapped_reef": pa.array(has_reef_list, type=pa.bool_()),
        }
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(out_tbl, out_path, compression="zstd", compression_level=6)

    status_counts = pd.Series(coverage_status).value_counts().to_dict()
    valid_d = dist_reef_km[np.isfinite(dist_reef_km)]
    stats = {
        "file": str(out_path.relative_to(out_path.parents[3])),
        "bytes": out_path.stat().st_size,
        "sha256": sha256_file(out_path),
        "rows": n,
        "source_spatial_file": str(spatial_path.relative_to(spatial_path.parents[3])),
        "source_spatial_sha256": sha256_file(spatial_path),
        "coverage_status_counts": {k: int(v) for k, v in sorted(status_counts.items())},
        "n_cells_with_reef": int((reef_area_raw_km2 > 0.0).sum()),
        "n_cells_has_mapped_reef_true": sum(1 for x in has_reef_list if x is True),
        "n_cells_has_mapped_reef_false": sum(1 for x in has_reef_list if x is False),
        "n_cells_has_mapped_reef_null": sum(1 for x in has_reef_list if x is None),
        "n_cells_dist_reef_valid": int(np.isfinite(dist_reef_km).sum()),
        "n_cells_dist_reef_null": int(np.isnan(dist_reef_km).sum()),
        "n_cells_reef_area_valid": int(np.isfinite(reef_area_out).sum()),
        "n_cells_reef_area_frac_valid": int(np.isfinite(reef_area_frac).sum()),
        "n_cells_reef_outside_mapped_sliver": n_reef_outside_mapped,
        "n_cells_full_mapped_reef_gt_gebco_ocean": n_reef_gt_ocean,
        "total_reef_area_km2_in_grid": round(float(reef_area_raw_km2.sum()), 3),
        "dist_reef_km_quantiles_valid": {
            "min": round(float(np.min(valid_d)), 4),
            "p10": round(float(np.percentile(valid_d, 10)), 3),
            "p50": round(float(np.percentile(valid_d, 50)), 3),
            "p90": round(float(np.percentile(valid_d, 90)), 3),
            "max": round(float(np.max(valid_d)), 3),
        },
        "elapsed_sec": round(time.time() - t0, 2),
    }
    print(f"  [done] {out_path.name}: {n:,} rows, {out_path.stat().st_size/1e6:.2f} MB, "
          f"cells_with_reef={stats['n_cells_with_reef']:,}, total_reef_km2={stats['total_reef_area_km2_in_grid']:,.2f}", flush=True)
    return stats


def main() -> None:
    t_start = time.time()
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Load ACA Mapped Regions (30 regions)
    reg_path = RAW_DIR / "aca_mapped_regions.geojson"
    reg_data = json.loads(reg_path.read_text(encoding="utf-8"))
    reg_polys_raw: list[Polygon] = []
    for feat in reg_data["features"]:
        reg_polys_raw.extend(extract_polygons(shape(feat["geometry"])))
    reg_tiles: list[Polygon] = []
    for p in reg_polys_raw:
        reg_tiles.extend(tile_large_polygon(p, max_vertices=400, step_deg=1.0))
    for p in reg_tiles:
        prepare(p)
    reg_tree = STRtree(reg_tiles)
    reg_ecef_tree, n_reg_pts = build_boundary_ecef_tree(reg_polys_raw, min_step_deg=0.003, max_step_deg=0.01)
    print(
        f"[load] ACA Mapped Regions: {len(reg_polys_raw)} polygons -> {len(reg_tiles)} tiles, "
        f"{n_reg_pts:,} boundary ECEF points ({time.time()-t_start:.1f}s)",
        flush=True,
    )

    # 2. Load ACA Reef Extent Consolidated polygons
    reef_parquet = RAW_DIR / "aca_reef_extent_consolidated.parquet"
    reef_tbl = pq.read_table(reef_parquet, columns=["geom_wkb"])
    reef_polys_raw: list[Polygon] = []
    for wb in reef_tbl["geom_wkb"].to_pylist():
        p = wkb.loads(wb)
        if not p.is_empty:
            reef_polys_raw.append(p)
    print(f"[load] ACA Reef Extent raw polygon parts: {len(reef_polys_raw):,}", flush=True)

    t1 = time.time()
    reef_tiles: list[Polygon] = []
    for p in reef_polys_raw:
        reef_tiles.extend(tile_large_polygon(p, max_vertices=400, step_deg=0.5))
    for p in reef_tiles:
        prepare(p)
    reef_tree = STRtree(reef_tiles)
    print(
        f"[tile] Tiled {len(reef_polys_raw):,} reef polygons -> {len(reef_tiles):,} exact tiles "
        f"in {time.time()-t1:.1f}s",
        flush=True,
    )

    t2 = time.time()
    reef_ecef_tree, n_reef_pts = build_boundary_ecef_tree(
        reef_polys_raw, min_step_deg=0.0015, max_step_deg=0.0045
    )
    print(
        f"[ecef] Built reef boundary cKDTree with {n_reef_pts:,} points in {time.time()-t2:.1f}s",
        flush=True,
    )

    # 3. Build r4 and r5 tables on frozen h3_index keys
    r4_stats = process_grid(
        "r4", SPATIAL_R4_PATH, OUT_R4_PATH,
        reg_tiles, reg_tree, reg_ecef_tree,
        reef_tiles, reef_tree, reef_ecef_tree,
    )
    gc.collect()
    r5_stats = process_grid(
        "r5", SPATIAL_R5_PATH, OUT_R5_PATH,
        reg_tiles, reg_tree, reg_ecef_tree,
        reef_tiles, reef_tree, reef_ecef_tree,
    )
    gc.collect()

    disk_gib = reefs_disk_usage_gib()
    assert disk_gib <= MAX_DISK_GIB, f"Disk cap exceeded: {disk_gib:.3f} GiB > {MAX_DISK_GIB} GiB"

    download_manifest = json.loads(DOWNLOAD_MANIFEST_PATH.read_text(encoding="utf-8"))

    manifest = {
        "schema": "wreck-atlas/reefs-h3/0.1",
        "built_utc": datetime.now(timezone.utc).isoformat(),
        "allowed_model_usage": {
            "descriptive_full_catalog_model": True,
            "retrospective_pre2015_hindcast": False,
            "retrospective_pre2020_hindcast": False,
            "reason": (
                "Allen Coral Atlas v2.0 is derived from 2018-2021 satellite imagery. "
                "Using it in pre-2015 or pre-2020 retrospective hindcasts would violate "
                "temporal predictor availability; restrict strictly to descriptive/contemporary modeling."
            ),
        },
        "coverage_limitations": {
            "domain": "Optically shallow tropical/subtropical coral reefs (<15-20 m clear water, 30 ACA provinces, -31.77° to +32.71° lat).",
            "incomplete_global_coverage": True,
            "excluded_reef_types": [
                "Temperate and polar rocky reefs (|lat| > 33°, e.g., UK, North Sea, Mediterranean, Pacific NW, Patagonia, NZ)",
                "Deep/mesophotic (>20 m) and cold-water biogenic coral reefs",
                "Shallow reefs in highly turbid coastal waters (e.g., river deltas, Amazon Reef) outside ACA Mapped Regions",
            ],
            "non_imputation_policy": {
                "reef_area_km2": "NaN everywhere outside ACA Mapped Regions (zero imputation).",
                "reef_mapped_area_frac": "reef_area_km2 / mapped_region_area_km2; NaN outside ACA Mapped Regions.",
                "reef_area_frac": "Whole-cell reef fraction ONLY where aca_mapped_region_frac >= 0.99; NaN on partial & unmapped cells.",
                "reef_ocean_area_frac": "Reef fraction of GEBCO water area ONLY where aca_mapped_region_frac >= 0.99; NaN elsewhere.",
                "has_mapped_reef": "Nullable boolean: True if reef present, False ONLY if aca_mapped_region_frac >= 0.99 and 0 reef, else null.",
                "dist_reef_km_and_proximities": (
                    "Populated inside ACA Mapped Regions and deep tropical ocean (|lat|<=33° & depth_min_m > 50 m); "
                    "strictly NaN outside |lat|<=33° (outside_tropical_domain) AND strictly NaN in unmapped shallow "
                    "tropical waters (tropical_shallow_unmapped: |lat|<=33° & depth_min_m <= 50 m)."
                ),
            },
        },
        "primary_source": {
            "name": SOURCES["aca_reef_extent_consolidated"]["name"],
            "license": "CC-BY-4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "credit": SOURCES["aca_reef_extent_consolidated"]["credit"],
            "aca_mapped_regions_sha256": download_manifest["files"]["aca_mapped_regions.geojson"]["sha256"],
            "aca_reef_extent_consolidated_parquet_sha256": download_manifest["files"]["aca_reef_extent_consolidated.parquet"]["sha256"],
            "raw_download_manifest": "data/raw/reefs/download_manifest.json",
            "reconciliation_summary": {
                k: v for k, v in download_manifest["reconciliation"].items() if k != "regions"
            },
        },
        "geometry_methods": {
            "area_ellipsoid": "WGS84 (pyproj.Geod)",
            "distance_sphere_radius_km": EARTH_RADIUS_KM,
            "antimeridian_handling": "Exact H3 cell boundary split at ±180° + 3D ECEF spherical cKDTree",
            "reef_boundary_ecef_points": n_reef_pts,
            "mapped_region_boundary_ecef_points": n_reg_pts,
            "h3_version": h3.__version__,
            "max_threads": MAX_THREADS,
        },
        "outputs": {
            "r4": r4_stats,
            "r5": r5_stats,
        },
        "disk_usage_gib": round(disk_gib, 4),
        "total_elapsed_sec": round(time.time() - t_start, 2),
    }

    OUT_MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\n[done] Wrote {OUT_MANIFEST_PATH} (disk={disk_gib:.4f} GiB, elapsed={time.time()-t_start:.1f}s)", flush=True)


if __name__ == "__main__":
    main()
