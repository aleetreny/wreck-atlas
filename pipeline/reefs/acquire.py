"""Reproducible acquisition of CC BY 4.0 Allen Coral Atlas reef polygons & independent cross-checks.

Downloads:
1. Allen Coral Atlas - Mapped Regions & Statistics (CC BY 4.0, 30 regions, ~323 KB)
2. Allen Coral Atlas - Reef Extent - Consolidated (CC BY 4.0, Polygon + MultiPolygon + GeometryCollection)
   via adaptive longitude strips with zero truncation and exact per-region area reconciliation.
3. Independent cross-checks:
   - Lyons et al. (2024) Zenodo 10.5281/zenodo.10223786 (CC BY 4.0, 7.3 MB, ACA columns only)
   - Natural Earth 1:10m Reefs (Public Domain, 460 KB, WDB2)

Outputs in data/raw/reefs/:
- aca_mapped_regions.geojson
- aca_mapped_regions.jsonld.json
- aca_reef_extent_jsonld.json
- aca_reef_extent_polygons_single.geojson.gz
- aca_reef_extent_geomcoll.geojson
- aca_reef_extent_consolidated.parquet   (canonical deduplicated WKB polygon parts, zstd)
- lyons2024_zenodo_10223786.zip
- ne_10m_reefs.geojson
- download_manifest.json                 (URLs, timestamps, byte counts, SHA-256, licenses, reconciliation)
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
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

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from pyproj import Geod
from shapely import make_valid, wkb
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, shape

from pipeline.reefs.config import (
    DOWNLOAD_MANIFEST_PATH,
    MAX_DISK_GIB,
    RAW_DIR,
    SOURCES,
    USER_AGENT,
    reefs_disk_usage_gib,
)

GEOD = Geod(ellps="WGS84")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_with_retry(
    session: requests.Session,
    url: str,
    params: dict[str, Any] | None = None,
    timeout: int = 120,
    retries: int = 3,
) -> requests.Response:
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            r = session.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r
            last_err = RuntimeError(f"HTTP {r.status_code} for {r.url}: {r.text[:200]}")
        except Exception as e:
            last_err = e
        if attempt < retries:
            time.sleep(2.0 * attempt)
    raise RuntimeError(f"Failed after {retries} attempts ({url}): {last_err}")


def extract_polygons(geom) -> list[Polygon]:
    """Extract valid non-empty Polygon parts from any Shapely geometry."""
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


def geodesic_area_km2(poly: Polygon) -> float:
    area_m2, _ = GEOD.geometry_area_perimeter(poly)
    return abs(area_m2) / 1e6


def fetch_multipolygon_adaptive(
    session: requests.Session,
    base_url: str,
    collection_id: str,
    lon_min: float,
    lon_max: float,
    lat_min: float = -35.0,
    lat_max: float = 35.0,
    limit: int = 5000,
    min_width: float = 1.5,
    seen_ids: set[Any] | None = None,
    strip_logs: list[dict[str, Any]] | None = None,
    collected_features: list[dict[str, Any]] | None = None,
) -> None:
    """Recursively download MultiPolygon features across longitude strips without truncation."""
    assert seen_ids is not None and strip_logs is not None and collected_features is not None
    bbox_str = f"{lon_min},{lat_min},{lon_max},{lat_max}"
    url = f"{base_url}/{collection_id}/items"
    t0 = time.time()
    try:
        r = fetch_with_retry(
            session,
            url,
            params={"bbox": bbox_str, "limit": limit},
            timeout=120,
            retries=3,
        )
        raw = r.content
        payload = json.loads(raw)
        feats = payload.get("features", [])
        dt = time.time() - t0
    except Exception as e:
        width = lon_max - lon_min
        if width > min_width:
            mid = 0.5 * (lon_min + lon_max)
            print(
                f"  [split on error] ({lon_min:.2f}, {lon_max:.2f}) -> mid={mid:.2f}: {e}",
                flush=True,
            )
            fetch_multipolygon_adaptive(
                session, base_url, collection_id, lon_min, mid, lat_min, lat_max,
                limit, min_width, seen_ids, strip_logs, collected_features,
            )
            fetch_multipolygon_adaptive(
                session, base_url, collection_id, mid, lon_max, lat_min, lat_max,
                limit, min_width, seen_ids, strip_logs, collected_features,
            )
            return
        raise

    # Guard against silent server-side truncation
    if len(feats) >= int(limit * 0.9) and (lon_max - lon_min) > min_width:
        mid = 0.5 * (lon_min + lon_max)
        print(
            f"  [split near limit n={len(feats)}] ({lon_min:.2f}, {lon_max:.2f}) -> mid={mid:.2f}",
            flush=True,
        )
        fetch_multipolygon_adaptive(
            session, base_url, collection_id, lon_min, mid, lat_min, lat_max,
            limit, min_width, seen_ids, strip_logs, collected_features,
        )
        fetch_multipolygon_adaptive(
            session, base_url, collection_id, mid, lon_max, lat_min, lat_max,
            limit, min_width, seen_ids, strip_logs, collected_features,
        )
        return

    added = 0
    for feat in feats:
        # NOTE: HubOcean odp-ktable assigns per-response sequential IDs (0..n-1), NOT global IDs!
        # Deduplicate strictly by canonical feature content hash (properties + geometry).
        props = feat.get("properties") or {}
        geom_raw = feat.get("geometry")
        key_bytes = json.dumps(
            {"p": props, "g": geom_raw}, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        fkey = hashlib.sha256(key_bytes).hexdigest()
        if fkey not in seen_ids:
            seen_ids.add(fkey)
            feat["_content_sha256"] = fkey
            collected_features.append(feat)
            added += 1

    strip_logs.append(
        {
            "bbox": [lon_min, lat_min, lon_max, lat_max],
            "url": r.url,
            "http_status": r.status_code,
            "fetched_utc": datetime.now(timezone.utc).isoformat(),
            "n_returned": len(feats),
            "n_new_unique": added,
            "raw_bytes": len(raw),
            "raw_sha256": sha256_bytes(raw),
            "elapsed_sec": round(dt, 2),
        }
    )
    print(
        f"  strip [{lon_min:6.1f}, {lon_max:6.1f}]: n={len(feats):4d} (+{added:4d} new), "
        f"{len(raw)/1e6:6.2f} MB in {dt:5.1f}s",
        flush=True,
    )


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    manifest: dict[str, Any] = {
        "schema": "wreck-atlas/reefs-raw/0.1",
        "acquired_utc": datetime.now(timezone.utc).isoformat(),
        "sources": SOURCES,
        "files": {},
        "multipolygon_strips": [],
        "reconciliation": {},
    }

    # 1. JSON-LD metadata snapshots (live proof of CC BY 4.0 catalog terms)
    for key, fname in [
        ("aca_mapped_regions", "aca_mapped_regions.jsonld.json"),
        ("aca_reef_extent_consolidated", "aca_reef_extent_jsonld.json"),
    ]:
        url = SOURCES[key]["jsonld_url"]
        r = fetch_with_retry(session, url, timeout=30)
        out_p = RAW_DIR / fname
        out_p.write_bytes(r.content)
        meta = json.loads(r.content)
        assert meta.get("license") == "https://creativecommons.org/licenses/by/4.0/", (
            f"Unexpected license in {url}: {meta.get('license')}"
        )
        manifest["files"][fname] = {
            "url": r.url,
            "bytes": len(r.content),
            "sha256": sha256_bytes(r.content),
            "license_verified": meta.get("license"),
        }
        print(f"[ok] {fname}: {len(r.content):,} bytes, license={meta.get('license')}", flush=True)

    # 2. ACA Mapped Regions & Statistics (30 regions)
    r_reg = fetch_with_retry(session, SOURCES["aca_mapped_regions"]["url"], timeout=60)
    reg_path = RAW_DIR / "aca_mapped_regions.geojson"
    reg_path.write_bytes(r_reg.content)
    reg_data = json.loads(r_reg.content)
    official_region_km2: dict[str, float] = {}
    for feat in reg_data.get("features", []):
        props = feat.get("properties", {})
        official_region_km2[props["region"]] = float(props.get("reefextent.Reef.cover_sqkm") or 0.0)
    manifest["files"]["aca_mapped_regions.geojson"] = {
        "url": r_reg.url,
        "bytes": len(r_reg.content),
        "sha256": sha256_bytes(r_reg.content),
        "n_regions": len(official_region_km2),
        "official_total_reef_extent_km2": round(sum(official_region_km2.values()), 4),
    }
    print(
        f"[ok] aca_mapped_regions.geojson: {len(official_region_km2)} regions, "
        f"official total={sum(official_region_km2.values()):,.2f} km2",
        flush=True,
    )

    # 3. Independent cross-checks: Lyons 2024 Zenodo 10223786 + Natural Earth ne_10m_reefs
    r_ly = fetch_with_retry(session, SOURCES["lyons2024_zenodo_10223786"]["url"], timeout=120)
    ly_path = RAW_DIR / "lyons2024_zenodo_10223786.zip"
    ly_path.write_bytes(r_ly.content)
    ly_md5 = md5_bytes(r_ly.content)
    expected_md5 = SOURCES["lyons2024_zenodo_10223786"]["expected_md5"]
    assert ly_md5 == expected_md5, f"Zenodo MD5 mismatch: {ly_md5} != {expected_md5}"
    manifest["files"]["lyons2024_zenodo_10223786.zip"] = {
        "url": r_ly.url,
        "bytes": len(r_ly.content),
        "sha256": sha256_bytes(r_ly.content),
        "md5": ly_md5,
        "md5_matches_zenodo": True,
    }
    print(f"[ok] lyons2024_zenodo_10223786.zip: {len(r_ly.content):,} bytes, MD5 verified", flush=True)

    r_ne = fetch_with_retry(session, SOURCES["natural_earth_10m_reefs"]["url"], timeout=60)
    ne_path = RAW_DIR / "ne_10m_reefs.geojson"
    ne_path.write_bytes(r_ne.content)
    manifest["files"]["ne_10m_reefs.geojson"] = {
        "url": r_ne.url,
        "bytes": len(r_ne.content),
        "sha256": sha256_bytes(r_ne.content),
    }
    print(f"[ok] ne_10m_reefs.geojson: {len(r_ne.content):,} bytes", flush=True)

    # 4. ACA Reef Extent Consolidated: Polygon + GeometryCollection
    base_url = SOURCES["aca_reef_extent_consolidated"]["base_url"]
    cols = SOURCES["aca_reef_extent_consolidated"]["collections"]

    all_records: list[tuple[str, Any, str, str, Polygon]] = []

    # 4a. Polygon collection
    r_poly = fetch_with_retry(
        session, f"{base_url}/{cols['Polygon']}/items", params={"limit": 10000}, timeout=120
    )
    poly_raw = r_poly.content
    poly_gz_path = RAW_DIR / "aca_reef_extent_polygons_single.geojson.gz"
    with gzip.open(poly_gz_path, "wb", compresslevel=6) as gz:
        gz.write(poly_raw)
    poly_json = json.loads(poly_raw)
    poly_feats = poly_json.get("features", [])
    assert len(poly_feats) < 9000, f"Polygon limit risk: {len(poly_feats)}"
    manifest["files"]["aca_reef_extent_polygons_single.geojson.gz"] = {
        "url": r_poly.url,
        "raw_bytes": len(poly_raw),
        "raw_sha256": sha256_bytes(poly_raw),
        "gzip_bytes": poly_gz_path.stat().st_size,
        "gzip_sha256": sha256_file(poly_gz_path),
        "n_features": len(poly_feats),
    }
    print(f"[ok] Polygon collection: {len(poly_feats)} features ({len(poly_raw)/1e6:.2f} MB raw)", flush=True)
    for feat in poly_feats:
        props = feat.get("properties") or {}
        for p in extract_polygons(shape(feat["geometry"])):
            all_records.append(("Polygon", feat.get("id"), props.get("region", ""), props.get("class", ""), p))

    # 4b. GeometryCollection
    r_gc = fetch_with_retry(
        session, f"{base_url}/{cols['GeometryCollection']}/items", params={"limit": 1000}, timeout=60
    )
    gc_path = RAW_DIR / "aca_reef_extent_geomcoll.geojson"
    gc_path.write_bytes(r_gc.content)
    gc_feats = json.loads(r_gc.content).get("features", [])
    assert len(gc_feats) < 900, f"GeometryCollection limit risk: {len(gc_feats)}"
    manifest["files"]["aca_reef_extent_geomcoll.geojson"] = {
        "url": r_gc.url,
        "bytes": len(r_gc.content),
        "sha256": sha256_bytes(r_gc.content),
        "n_features": len(gc_feats),
    }
    print(f"[ok] GeometryCollection: {len(gc_feats)} features ({len(r_gc.content)/1e3:.1f} KB)", flush=True)
    for feat in gc_feats:
        props = feat.get("properties") or {}
        for p in extract_polygons(shape(feat["geometry"])):
            all_records.append(("GeometryCollection", feat.get("id"), props.get("region", ""), props.get("class", ""), p))

    # 4c. MultiPolygon via adaptive 15-deg longitude strips across [-180, +180]
    print("[start] Downloading MultiPolygon collection in adaptive 15-deg strips...", flush=True)
    seen_mp_ids: set[Any] = set()
    strip_logs: list[dict[str, Any]] = []
    mp_feats: list[dict[str, Any]] = []
    lon_edges = list(range(-180, 181, 15))
    for a, b in zip(lon_edges[:-1], lon_edges[1:]):
        fetch_multipolygon_adaptive(
            session,
            base_url,
            cols["MultiPolygon"],
            float(a),
            float(b),
            lat_min=-35.0,
            lat_max=35.0,
            limit=5000,
            min_width=1.5,
            seen_ids=seen_mp_ids,
            strip_logs=strip_logs,
            collected_features=mp_feats,
        )
    manifest["multipolygon_strips"] = strip_logs
    print(f"[ok] MultiPolygon unique features downloaded: {len(mp_feats):,}", flush=True)

    # Extract individual Polygon parts and audit antimeridian wrapping
    wrapped_parts = 0
    for feat in mp_feats:
        props = feat.get("properties") or {}
        fid = feat.get("_content_sha256", str(feat.get("id")))[:16]
        for p in extract_polygons(shape(feat["geometry"])):
            minx, miny, maxx, maxy = p.bounds
            if (maxx - minx) > 180.0:
                wrapped_parts += 1
            all_records.append(("MultiPolygon", fid, props.get("region", ""), props.get("class", ""), p))

    # Deduplicate any identical polygon parts by (region, WKB sha256)
    dedup_records: list[tuple[str, Any, str, str, Polygon]] = []
    seen_wkb: set[tuple[str, str]] = set()
    n_wkb_dupes = 0
    for rec in all_records:
        scol, fid, reg, rcls, poly = rec
        wk = (reg, sha256_bytes(wkb.dumps(poly)))
        if wk in seen_wkb:
            n_wkb_dupes += 1
            continue
        seen_wkb.add(wk)
        dedup_records.append(rec)
    all_records = dedup_records

    print(
        f"[audit] Total extracted unique Polygon parts: {len(all_records):,} "
        f"(dropped {n_wkb_dupes} exact WKB dupes), wrapped parts (maxx-minx > 180): {wrapped_parts}",
        flush=True,
    )

    # Compute exact WGS84 ellipsoidal area per polygon part & write canonical GeoParquet/WKB archive
    src_col_arr = []
    fid_arr = []
    part_arr = []
    reg_arr = []
    cls_arr = []
    minx_arr = []
    miny_arr = []
    maxx_arr = []
    maxy_arr = []
    area_arr = []
    wkb_arr = []

    region_area_sum: dict[str, float] = {}
    region_part_cnt: dict[str, int] = {}

    for idx, (scol, fid, reg, rcls, poly) in enumerate(all_records):
        b = poly.bounds
        a_km2 = geodesic_area_km2(poly)
        src_col_arr.append(scol)
        fid_arr.append(str(fid))
        part_arr.append(idx)
        reg_arr.append(reg)
        cls_arr.append(rcls)
        minx_arr.append(b[0])
        miny_arr.append(b[1])
        maxx_arr.append(b[2])
        maxy_arr.append(b[3])
        area_arr.append(a_km2)
        wkb_arr.append(wkb.dumps(poly))
        region_area_sum[reg] = region_area_sum.get(reg, 0.0) + a_km2
        region_part_cnt[reg] = region_part_cnt.get(reg, 0) + 1

    tbl = pa.table(
        {
            "source_collection": pa.array(src_col_arr, type=pa.large_string()),
            "feature_id": pa.array(fid_arr, type=pa.large_string()),
            "part_idx": pa.array(part_arr, type=pa.int32()),
            "region": pa.array(reg_arr, type=pa.large_string()),
            "reef_class": pa.array(cls_arr, type=pa.large_string()),
            "minx": pa.array(minx_arr, type=pa.float64()),
            "miny": pa.array(miny_arr, type=pa.float64()),
            "maxx": pa.array(maxx_arr, type=pa.float64()),
            "maxy": pa.array(maxy_arr, type=pa.float64()),
            "area_km2": pa.array(area_arr, type=pa.float64()),
            "geom_wkb": pa.array(wkb_arr, type=pa.large_binary()),
        }
    )
    out_parquet = RAW_DIR / "aca_reef_extent_consolidated.parquet"
    pq.write_table(tbl, out_parquet, compression="zstd", compression_level=9)

    manifest["files"]["aca_reef_extent_consolidated.parquet"] = {
        "bytes": out_parquet.stat().st_size,
        "sha256": sha256_file(out_parquet),
        "n_polygon_parts": len(all_records),
        "n_unique_multipolygon_features": len(mp_feats),
        "n_unique_polygon_features": len(poly_feats),
        "n_unique_geomcoll_features": len(gc_feats),
        "wrapped_parts_gt180deg": wrapped_parts,
    }

    # Per-region reconciliation against official ACA Mapped Regions stats
    reconcil_rows = {}
    tot_official = 0.0
    tot_computed = 0.0
    max_rel_diff = 0.0
    print("\n=== Per-Region Area Reconciliation (Downloaded Polygons vs Official ACA Stats) ===", flush=True)
    for reg in sorted(set(official_region_km2) | set(region_area_sum)):
        off = official_region_km2.get(reg, 0.0)
        comp = region_area_sum.get(reg, 0.0)
        rel = (comp - off) / off if off > 0 else float("nan")
        tot_official += off
        tot_computed += comp
        if off > 0:
            max_rel_diff = max(max_rel_diff, abs(rel))
        reconcil_rows[reg] = {
            "official_km2": round(off, 4),
            "downloaded_wgs84_km2": round(comp, 4),
            "rel_diff_pct": round(rel * 100.0, 3) if off > 0 else None,
            "n_polygon_parts": region_part_cnt.get(reg, 0),
        }
        print(
            f"  {reg:42s} off={off:10.2f}  got={comp:10.2f}  diff={rel*100:+6.2f}%  parts={region_part_cnt.get(reg, 0):6d}",
            flush=True,
        )

    tot_rel = (tot_computed - tot_official) / tot_official
    print(
        f"TOTAL: official={tot_official:,.2f} km2, downloaded={tot_computed:,.2f} km2 "
        f"(diff={tot_rel*100:+.3f}%, max_region_abs_diff={max_rel_diff*100:.2f}%)",
        flush=True,
    )

    manifest["reconciliation"] = {
        "total_official_km2": round(tot_official, 4),
        "total_downloaded_wgs84_km2": round(tot_computed, 4),
        "total_rel_diff_pct": round(tot_rel * 100.0, 4),
        "max_region_abs_rel_diff_pct": round(max_rel_diff * 100.0, 4),
        "regions": reconcil_rows,
    }

    disk_gib = reefs_disk_usage_gib()
    manifest["disk_usage_gib"] = round(disk_gib, 4)
    DOWNLOAD_MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"\n[done] Wrote {DOWNLOAD_MANIFEST_PATH}", flush=True)
    print(f"[disk] Total reefs disk usage: {disk_gib:.4f} GiB (cap: {MAX_DISK_GIB:.2f} GiB)", flush=True)
    assert disk_gib <= MAX_DISK_GIB, f"Disk cap exceeded: {disk_gib:.3f} GiB > {MAX_DISK_GIB} GiB"


if __name__ == "__main__":
    main()
