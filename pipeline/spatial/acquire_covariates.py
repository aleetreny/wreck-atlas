"""Resumable, SHA-256-verified acquisition of all Wave 2 global spatial covariates.

Strict guarantees:
- Zero credentials, zero paywalls, zero paid cloud APIs.
- Atomic writes + SHA-256 sidecar metadata (.meta.json) with license & citation provenance.
- Enforces <= 40 GiB disk budget across data/raw/spatial, data/interim/spatial, data/processed/ocean.
- Streams PacIOOS/NOAA WaveWatch III global 0.5-deg SWH (2017-2026) directly into a compact
  multi-year extremes NetCDF (swh_mean, swh_std, swh_p90, swh_p95, swh_p99, swh_max).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import netCDF4 as nc
import numpy as np
import pandas as pd
import requests
from shapely.geometry import LineString, MultiLineString

from pipeline.spatial.config import (
    MAX_DISK_GIB,
    RAW_DIR,
    SOURCES,
    USER_AGENT,
    wave2_disk_usage_gib,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_meta(path: Path, meta: dict) -> None:
    side = Path(str(path) + ".meta.json")
    tmp = Path(str(side) + ".part")
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(side)


def is_cached_valid(path: Path, expected_url: str | None = None) -> bool:
    side = Path(str(path) + ".meta.json")
    if not path.exists() or not side.exists():
        return False
    try:
        info = json.loads(side.read_text(encoding="utf-8"))
        if expected_url and info.get("url") != expected_url:
            return False
        if info.get("key") == "pacioos_ww3_global":
            years = info.get("periods", {})
            if set(years) != set(map(str, range(2017, 2027))):
                return False
            for year, stats in years.items():
                cp = path.parent / "years" / f"ww3_{year}.nc"
                if not is_cached_valid(cp, stats["url"]) or stats[
                    "sha256"
                ] != sha256_file(cp):
                    return False
        if path.stat().st_size != info.get("bytes") or sha256_file(path) != info.get(
            "sha256"
        ):
            return False
        return True
    except Exception:
        return False


def check_disk_budget(extra_gib: float = 0.0) -> None:
    used = wave2_disk_usage_gib()
    if used + extra_gib > MAX_DISK_GIB:
        raise RuntimeError(
            f"Disk budget exceeded: current={used:.2f} GiB + planned={extra_gib:.2f} GiB > {MAX_DISK_GIB} GiB"
        )


def download_file(key: str, force: bool = False) -> Path:
    spec = SOURCES[key]
    url = spec["url"]
    dest = RAW_DIR / spec["filename"]
    dest.parent.mkdir(parents=True, exist_ok=True)

    if not force and is_cached_valid(dest, url):
        print(
            f"[SKIP] {key}: already cached ({dest.stat().st_size / 1e6:.2f} MB)",
            flush=True,
        )
        return dest

    check_disk_budget(extra_gib=0.5)
    part = Path(str(dest) + ".part")
    headers = {"User-Agent": USER_AGENT}

    for attempt in range(1, 6):
        resume_pos = part.stat().st_size if part.exists() else 0
        req_headers = dict(headers)
        if resume_pos > 0:
            req_headers["Range"] = f"bytes={resume_pos}-"
        try:
            with requests.get(
                url,
                headers=req_headers,
                stream=True,
                timeout=(20, 180),
                allow_redirects=True,
            ) as r:
                if r.status_code == 416 and resume_pos > 0:
                    # Already complete or range mismatch; restart cleanly
                    part.unlink(missing_ok=True)
                    resume_pos = 0
                    continue
                r.raise_for_status()
                is_partial = r.status_code == 206
                mode = "ab" if is_partial else "wb"
                if not is_partial:
                    resume_pos = 0
                cl = r.headers.get("Content-Length")
                total = (int(cl) + resume_pos) if (cl and cl.isdigit()) else None
                if total is not None:
                    check_disk_budget(
                        extra_gib=max(0.0, (total - resume_pos) / (1024**3))
                    )

                t0 = time.time()
                written = resume_pos
                last_log = t0
                with part.open(mode) as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        if not chunk:
                            continue
                        f.write(chunk)
                        written += len(chunk)
                        now = time.time()
                        if now - last_log >= 15.0:
                            pct = f" ({100.0 * written / total:.1f}%)" if total else ""
                            mb_s = (written - resume_pos) / max(now - t0, 1e-3) / 1e6
                            print(
                                f"  [{key}] {written / 1e6:.1f} MB{pct} @ {mb_s:.1f} MB/s",
                                flush=True,
                            )
                            last_log = now

                if total is not None and written < total:
                    raise IOError(f"Truncated download: {written}/{total} bytes")

                # Basic integrity check before atomic swap
                if dest.suffix == ".zip" and not zipfile.is_zipfile(part):
                    raise ValueError(
                        f"{key} downloaded file is not a valid zip archive"
                    )
                if (
                    dest.suffix in (".csv", ".geojson", ".nc")
                    and part.stat().st_size < 100
                ):
                    raise ValueError(
                        f"{key} downloaded file suspiciously small ({part.stat().st_size} B)"
                    )

                part.replace(dest)
                digest = sha256_file(dest)
                meta = {
                    "key": key,
                    "url": url,
                    "final_url": r.url,
                    "license": spec["license"],
                    "citation": spec["citation"],
                    "role": spec["role"],
                    "bytes": dest.stat().st_size,
                    "sha256": digest,
                    "etag": r.headers.get("ETag"),
                    "last_modified": r.headers.get("Last-Modified"),
                    "fetched_utc": datetime.now(timezone.utc).isoformat(),
                    "attempts": attempt,
                }
                write_meta(dest, meta)
                print(
                    f"[OK] {key}: {dest.stat().st_size / 1e6:.2f} MB | sha256={digest[:12]}...",
                    flush=True,
                )
                return dest
        except Exception as exc:
            print(f"[RETRY {attempt}/5] {key}: {exc}", flush=True)
            if attempt == 5:
                raise
            time.sleep(min(30, 3 * attempt))
    raise RuntimeError(f"Failed downloading {key}")


def download_dcdb_multibeam(force: bool = False) -> Path:
    """Download all global IHO DCDB / NOAA NCEI multibeam survey footprints + years."""
    key = "dcdb_multibeam"
    spec = SOURCES[key]
    base_url = spec["url"]
    dest = RAW_DIR / spec["filename"]
    dest.parent.mkdir(parents=True, exist_ok=True)

    if not force and is_cached_valid(dest, base_url):
        print(
            f"[SKIP] {key}: already cached ({dest.stat().st_size / 1e6:.2f} MB)",
            flush=True,
        )
        return dest

    sess = requests.Session()
    sess.headers.update({"User-Agent": USER_AGENT})

    # 1. Fetch all OBJECTIDs
    r = sess.get(
        f"{base_url}/query",
        params={"where": "1=1", "returnIdsOnly": "true", "f": "json"},
        timeout=60,
    )
    r.raise_for_status()
    id_payload = r.json()
    oid_field = id_payload["objectIdFieldName"]
    all_ids = sorted(id_payload["objectIds"])
    print(f"[DCDB] Total multibeam surveys to fetch: {len(all_ids)}", flush=True)

    out_fields = ",".join(
        [
            "OBJECTID",
            "SURVEY_ID",
            "PLATFORM",
            "SURVEY_YEAR",
            "SOURCE",
            "INSTRUMENT",
            "TRACK_LENGTH",
            "BATHY_BEAMS",
            "START_TIME",
            "END_TIME",
            "ENTERED_DATE",
        ]
    )

    rows = []
    batch_size = (
        40  # moderate batches because multibeam polylines can have many vertices
    )
    for i in range(0, len(all_ids), batch_size):
        batch = all_ids[i : i + batch_size]
        params = {
            "objectIds": ",".join(str(x) for x in batch),
            "outFields": out_fields,
            "returnGeometry": "true",
            "outSR": "4326",
            "maxAllowableOffset": "0.02",  # ~2 km simplification. Track lengths and cell intersections are approximate.
            "f": "json",
        }
        for attempt in range(1, 5):
            try:
                rb = sess.get(f"{base_url}/query", params=params, timeout=(20, 120))
                rb.raise_for_status()
                data = rb.json()
                if "error" in data:
                    raise ValueError(str(data["error"]))
                new_rows = []
                for feat in data.get("features", []):
                    attr = feat.get("attributes", {})
                    geom = feat.get("geometry") or {}
                    paths = geom.get("paths") or []
                    wkb = None
                    n_pts = 0
                    if paths:
                        valid_lines = [p for p in paths if len(p) >= 2]
                        if valid_lines:
                            n_pts = sum(len(p) for p in valid_lines)
                            shp = (
                                LineString(valid_lines[0])
                                if len(valid_lines) == 1
                                else MultiLineString(valid_lines)
                            )
                            wkb = shp.wkb
                    new_rows.append(
                        {
                            "objectid": attr.get(oid_field),
                            "survey_id": attr.get("SURVEY_ID"),
                            "platform": attr.get("PLATFORM"),
                            "survey_year": attr.get("SURVEY_YEAR"),
                            "source": attr.get("SOURCE"),
                            "instrument": attr.get("INSTRUMENT"),
                            "track_length_km": attr.get("TRACK_LENGTH"),
                            "bathy_beams": attr.get("BATHY_BEAMS"),
                            "start_time_ms": attr.get("START_TIME"),
                            "end_time_ms": attr.get("END_TIME"),
                            "entered_date_ms": attr.get("ENTERED_DATE"),
                            "n_vertices": n_pts,
                            "geometry_wkb": wkb,
                        }
                    )
                if sorted(row["objectid"] for row in new_rows) != sorted(batch):
                    raise ValueError("Incomplete DCDB batch")
                rows.extend(new_rows)
                break
            except Exception as exc:
                print(f"  [DCDB retry {attempt}/4 batch {i}] {exc}", flush=True)
                if attempt == 4:
                    raise
                time.sleep(3 * attempt)
        if (i // batch_size) % 15 == 0 or i + batch_size >= len(all_ids):
            print(f"  [DCDB] fetched {len(rows)}/{len(all_ids)} surveys", flush=True)

    df = pd.DataFrame(rows)
    if not df.objectid.is_unique or sorted(df.objectid) != all_ids:
        raise ValueError("DCDB ID set differs from request")

    part = Path(str(dest) + ".part")
    df.to_parquet(part, index=False, compression="zstd")
    part.replace(dest)
    digest = sha256_file(dest)
    write_meta(
        dest,
        {
            "key": key,
            "url": base_url,
            "license": spec["license"],
            "citation": spec["citation"],
            "role": spec["role"],
            "rows": int(len(df)),
            "expected_ids": int(len(all_ids)),
            "max_allowable_offset_deg": 0.02,
            "bytes": dest.stat().st_size,
            "sha256": digest,
            "fetched_utc": datetime.now(timezone.utc).isoformat(),
        },
    )
    print(
        f"[OK] {key}: {len(df)} surveys ({dest.stat().st_size / 1e6:.2f} MB) | sha256={digest[:12]}...",
        flush=True,
    )
    return dest


def download_pacioos_ww3_climatology(force: bool = False) -> Path:
    """Stream PacIOOS/NOAA WaveWatch III 0.5-deg global SWH (2017-2026) and compute global extremes NetCDF."""
    key = "pacioos_ww3_global"
    spec = SOURCES[key]
    base_url = spec["url"]
    dest = RAW_DIR / spec["filename"]
    dest.parent.mkdir(parents=True, exist_ok=True)

    if not force and is_cached_valid(dest, base_url):
        print(
            f"[SKIP] {key}: already cached ({dest.stat().st_size / 1e6:.2f} MB)",
            flush=True,
        )
        return dest

    # 72 time indices. Verify timestamps and counts before combining.
    cache_dir = dest.parent / "years"
    cache_dir.mkdir(parents=True, exist_ok=True)
    import threading

    read_lock = threading.Lock()
    periods = []
    for yr in range(2017, 2027):
        t0 = "2017-01-02T00:00:00Z" if yr == 2017 else f"{yr}-01-01T00:00:00Z"
        t1 = f"{yr}-12-10T18:00:00Z" if yr == 2026 else f"{yr}-12-31T18:00:00Z"
        periods.append((yr, t0, t1))

    def fetch_year(item: tuple[int, str, str]):
        yr, t_start, t_end = item
        cp = cache_dir / f"ww3_{yr}.nc"
        query = f"{base_url}.nc?Thgt[({t_start}):72:({t_end})][(0.0):1:(0.0)][(-77.5):2:(77.5)][(0.0):2:(359.5)]"
        for attempt in range(1, 5):
            try:
                if not is_cached_valid(cp, query):
                    r = requests.get(
                        query, headers={"User-Agent": USER_AGENT}, timeout=(25, 240)
                    )
                    r.raise_for_status()
                    staged = cp.with_suffix(".part")
                    staged.write_bytes(r.content)
                else:
                    staged = cp
                with read_lock, nc.Dataset(staged, "r") as ds:
                    lat_v = np.array(ds.variables["latitude"][:], dtype=np.float32)
                    lon_v = np.array(ds.variables["longitude"][:], dtype=np.float32)
                    times = ds.variables["time"]
                    dates = nc.num2date(times[:], times.units)
                    if not 95 <= len(dates) <= 124 or any(x.year != yr for x in dates):
                        raise ValueError(f"WW3 {yr} invalid period")
                    hours = np.asarray(
                        [
                            (b - a).total_seconds() / 3600
                            for a, b in zip(dates, dates[1:])
                        ]
                    )
                    if (hours <= 0).any() or np.median(hours) != 72:
                        raise ValueError("Unexpected WW3 time step")
                    arr = np.ma.filled(ds.variables["Thgt"][:], np.nan).astype(
                        np.float32
                    )
                    if arr.ndim == 4:
                        arr = arr[:, 0, :, :]
                    if arr.shape != (len(dates), len(lat_v), len(lon_v)):
                        raise ValueError("Invalid WW3 dimensions")
                    arr[(arr < 0) | (arr > 35)] = np.nan
                if staged != cp:
                    staged.replace(cp)
                stats = {
                    "url": query,
                    "bytes": cp.stat().st_size,
                    "sha256": sha256_file(cp),
                    "start": str(dates[0]),
                    "end": str(dates[-1]),
                    "count": len(dates),
                    "min_hours": float(hours.min()),
                    "max_hours": float(hours.max()),
                    "irregular": int((hours != 72).sum()),
                }
                write_meta(cp, stats)
                print("WW3", yr, len(dates), stats["irregular"], flush=True)
                return yr, lat_v, lon_v, arr, stats
            except Exception as exc:
                print(f"  [WW3 retry {attempt}/4 {yr}] {exc}", flush=True)
                time.sleep(5 * attempt)
        raise ValueError(f"WW3 {yr} unavailable")

    lat = None
    lon = None
    chunks = []
    n_steps_total = 0
    receipts = {}

    with ThreadPoolExecutor(max_workers=2) as pool:
        for yr, la, lo, arr, stats in sorted(
            pool.map(fetch_year, periods), key=lambda x: x[0]
        ):
            if arr is not None:
                if lat is None:
                    lat, lon = la, lo
                if not np.array_equal(lat, la) or not np.array_equal(lon, lo):
                    raise ValueError("WW3 grid mismatch")
                receipts[str(yr)] = stats
                chunks.append(arr)
                n_steps_total += arr.shape[0]

    if len(chunks) != len(periods):
        raise RuntimeError(f"Insufficient WW3 slices collected: {n_steps_total}")

    print(
        f"[WW3] Computing global wave extremes across {n_steps_total} synoptic snapshots...",
        flush=True,
    )
    stack = np.concatenate(chunks, axis=0)  # (T, 311, 720) float32
    del chunks

    valid_n = np.sum(np.isfinite(stack), axis=0).astype(np.int32)
    with np.errstate(all="ignore"):
        swh_mean = np.nanmean(stack, axis=0).astype(np.float32)
        swh_std = np.nanstd(stack, axis=0).astype(np.float32)
        swh_max = np.nanmax(stack, axis=0).astype(np.float32)
        ny, nx = stack.shape[1], stack.shape[2]
        swh_p90 = np.full((ny, nx), np.nan, dtype=np.float32)
        swh_p95 = np.full((ny, nx), np.nan, dtype=np.float32)
        swh_p99 = np.full((ny, nx), np.nan, dtype=np.float32)
        swh_gt4m_frac = ((stack >= 4.0).sum(axis=0) / valid_n).astype(np.float32)
        swh_gt6m_frac = ((stack >= 6.0).sum(axis=0) / valid_n).astype(np.float32)
        for j0 in range(0, ny, 32):
            j1 = min(ny, j0 + 32)
            qs = np.nanpercentile(stack[:, j0:j1, :], [90.0, 95.0, 99.0], axis=0)
            swh_p90[j0:j1, :] = qs[0]
            swh_p95[j0:j1, :] = qs[1]
            swh_p99[j0:j1, :] = qs[2]

    mask_bad = valid_n < 100
    for arr in (
        swh_mean,
        swh_std,
        swh_max,
        swh_p90,
        swh_p95,
        swh_p99,
        swh_gt4m_frac,
        swh_gt6m_frac,
    ):
        arr[mask_bad] = np.nan

    part = Path(str(dest) + ".part")
    with nc.Dataset(part, "w", format="NETCDF4") as out:
        out.title = "Global Significant Wave Height Extremes Climatology (2017-2026, nominal 72h sampling, 1.0 deg)"
        out.source = base_url
        out.license = spec["license"]
        out.n_snapshots = int(n_steps_total)
        out.created_utc = datetime.now(timezone.utc).isoformat()
        out.createDimension("latitude", len(lat))
        out.createDimension("longitude", len(lon))
        vlat = out.createVariable("latitude", "f4", ("latitude",))
        vlon = out.createVariable("longitude", "f4", ("longitude",))
        vlat[:] = lat
        vlon[:] = lon
        for yr, block in zip(
            receipts,
            np.split(stack, np.cumsum([r["count"] for r in receipts.values()])[:-1]),
            strict=True,
        ):
            out.createVariable(
                "valid_" + yr, "i2", ("latitude", "longitude"), zlib=True
            )[:] = np.isfinite(block).sum(axis=0)
        for name, data, long_name in [
            ("swh_mean", swh_mean, "Mean significant wave height (m)"),
            ("swh_std", swh_std, "Std dev significant wave height (m)"),
            ("swh_p90", swh_p90, "90th percentile significant wave height (m)"),
            ("swh_p95", swh_p95, "95th percentile significant wave height (m)"),
            ("swh_p99", swh_p99, "99th percentile significant wave height (m)"),
            ("swh_max", swh_max, "Maximum significant wave height (m)"),
            ("swh_gt4m_frac", swh_gt4m_frac, "Fraction of snapshots with SWH >= 4m"),
            ("swh_gt6m_frac", swh_gt6m_frac, "Fraction of snapshots with SWH >= 6m"),
            ("valid_n", valid_n, "Valid snapshot count"),
        ]:
            dtype = "i4" if name == "valid_n" else "f4"
            v = out.createVariable(
                name, dtype, ("latitude", "longitude"), zlib=True, complevel=4
            )
            v.long_name = long_name
            v[:] = data

    part.replace(dest)
    digest = sha256_file(dest)
    write_meta(
        dest,
        {
            "key": key,
            "url": base_url,
            "license": spec["license"],
            "citation": spec["citation"],
            "role": spec["role"],
            "n_snapshots": int(n_steps_total),
            "periods": receipts,
            "stride_hours": 72,
            "spatial_deg": 1.0,
            "period": "2017-01 to 2026-12",
            "grid_shape": [int(len(lat)), int(len(lon))],
            "bytes": dest.stat().st_size,
            "sha256": digest,
            "fetched_utc": datetime.now(timezone.utc).isoformat(),
        },
    )
    print(
        f"[OK] {key}: {n_steps_total} snapshots -> {dest.stat().st_size / 1e6:.2f} MB | sha256={digest[:12]}...",
        flush=True,
    )
    return dest


def acquire_all(only: list[str] | None = None, force: bool = False) -> dict[str, str]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    selected = list(SOURCES.keys()) if not only else only

    special = {"dcdb_multibeam", "pacioos_ww3_global"}
    http_keys = [k for k in selected if k not in special]

    results = {}
    errors = {}

    # Download HTTP files with controlled concurrency (max 3 concurrent so we don't overload hosts)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = {pool.submit(download_file, k, force): k for k in http_keys}
        if "dcdb_multibeam" in selected:
            futs[pool.submit(download_dcdb_multibeam, force)] = "dcdb_multibeam"
        if "pacioos_ww3_global" in selected:
            futs[pool.submit(download_pacioos_ww3_climatology, force)] = (
                "pacioos_ww3_global"
            )

        for fut in as_completed(futs):
            k = futs[fut]
            try:
                p = fut.result()
                results[k] = str(p)
            except Exception as exc:
                errors[k] = str(exc)
                print(f"[ERROR] {k}: {exc}", flush=True)

    print(
        f"\n[DISK] Wave 2 total disk usage: {wave2_disk_usage_gib():.2f} / {MAX_DISK_GIB:.1f} GiB",
        flush=True,
    )
    if errors:
        print("[ERRORS]", json.dumps(errors, indent=2), flush=True)
        raise SystemExit(1)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download and verify all Wave 2 spatial covariates."
    )
    parser.add_argument("--only", nargs="*", help="Subset of source keys to fetch")
    parser.add_argument(
        "--force", action="store_true", help="Re-download even if cached"
    )
    args = parser.parse_args()
    acquire_all(only=args.only, force=args.force)


if __name__ == "__main__":
    main()
