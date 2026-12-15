"""Self-contained Modal-ready bathymetry fetch & normalization adapter.

Zero dependency on local Mac files (only reads the `job` dict and writes inside
`scratch`). Designed for Linux Python 3.12 containers with <= 15 GiB scratch.

Base dependencies (required):
    rasterio (>=1.4 recommended so bundled GDAL supports LERC COGs for NZ),
    numpy, pyproj, requests.
    (scipy, shapely, pandas are NOT required at runtime by this module.)

Optional extra dependency:
    zipfile-deflate64>=0.2.0  (needed for INFOMAR/GSI ZIPs using Deflate64,
    compression method 9; falls back to `7z` or `unzip` CLI if present).

Primary contract:
    for tif_path in iter_rasters(job, scratch):
        ...  # `tif_path` is an absolute str path to a single-band float32,
             # north-up, tiled GeoTIFF in a projected metric CRS, holding
             # strictly SUBMERGED elevation in metres (negative down,
             # -11000 < z < 0), with explicit `nodata = NaN`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
import zipfile
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import unquote, urlparse

import numpy as np
import pyproj
import rasterio
from rasterio.crs import CRS
from rasterio.transform import Affine
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds
from rasterio.windows import Window, from_bounds
import requests

try:
    import zipfile_deflate64 as _zip_d64  # type: ignore
except ImportError:
    _zip_d64 = None

# Hard-blocked proprietary / paywall / authenticated-portal hosts (AGENTS.md §2, GOAL_SPEC_V2 §1.1).
BLOCKED_HOSTS = (
    "wrecksite.eu",
    "uboat.net",
    "seabed.admiralty.co.uk",
    "gmwd",
)

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,160}$")
SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9._-]+")
RES_TOKEN_RE = re.compile(r"(?<![0-9a-z])(\d+(?:[._]\d+)?)\s*(cm|m)(?![0-9a-z])", re.IGNORECASE)

NON_ELEVATION_WORDS_RE = re.compile(
    r"(?:^|[/_.-])(?:hs|bs|sr|bpi|tpi|tri|vrm|rgb|8bit|vis|count|mask|uncert|stddev)(?:[/_.-]|$)",
    re.IGNORECASE,
)

NON_ELEVATION_TOKENS = (
    "backscatter",
    "hillshade",
    "shaded_relief",
    "shadedrelief",
    "shaded",
    "sr_by_",
    "slope",
    "aspect",
    "rugosity",
    "roughness",
    "curvature",
    "uncertainty",
    "std_dev",
    "density",
    "sounding_count",
    "soundings_count",
    "coverage",
    "footprint",
    "preview",
    "thumbnail",
    "intensity",
    "mosaic_rgb",
    "imagery",
)

MIN_VALID_ELEV_M = -11000.0
MAX_VALID_ELEV_M = 0.0  # Strictly submerged: z < 0.0 m.
DEFAULT_MAX_SCRATCH_BYTES = 13 * 1024**3  # Reserve 2 GiB headroom inside 15 GiB Modal scratch.
DEFAULT_MAX_PIXELS = 4_000_000_000  # Safety guard against corrupt/huge unprojected extents.
CHUNK_BYTES = 4 * 1024 * 1024
STRIP_ROWS = 512
REPROJ_TILE = 2048

USER_AGENT = "WreckAtlas-SurveyV2/1.0 (open-science)"
OSTN15_URL = "https://cdn.proj.org/uk_os_OSTN15_NTv2_OSGBtoETRS.tif"
OSTN15_NAME = "uk_os_OSTN15_NTv2_OSGBtoETRS.tif"
# Verified from pipeline/uk_survey/snapshot.json (PROJ CDN BSD-2-Clause grid).
OSTN15_SHA256: str | None = "5d6ed64d2119952c4c559fa1fccbc594b6520fc3ec3ef2fc10be13202c4384fa"


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _safe_name(text: str, fallback: str = "item") -> str:
    out = SAFE_TOKEN_RE.sub("_", text).strip("_.-")
    return out[:120] or fallback


def _validate_job_id(job_id: Any) -> str:
    if not isinstance(job_id, str) or not SAFE_ID_RE.match(job_id) or job_id in {".", ".."}:
        raise ValueError(f"Unsafe or invalid job id: {job_id!r}")
    return job_id


def _check_url_allowed(url: str) -> urlparse:
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http", "file"}:
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme!r} ({url})")
    if parsed.scheme in {"https", "http"}:
        host = (parsed.hostname or "").lower()
        for bad in BLOCKED_HOSTS:
            if host == bad or host.endswith("." + bad) or bad in host and bad == "gmwd":
                raise PermissionError(f"Refusing blocked host: {host!r}")
    return parsed


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root, _, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def _check_space(job_dir: Path, needed_bytes: int, max_scratch_bytes: int, label: str) -> None:
    used = _dir_bytes(job_dir)
    if used + needed_bytes > max_scratch_bytes:
        raise OSError(
            f"Scratch budget exceeded for {label}: used={used:,} + need={needed_bytes:,} "
            f"> limit={max_scratch_bytes:,} bytes"
        )
    free = shutil.disk_usage(job_dir).free
    if needed_bytes > free - 256 * 1024**2:
        raise OSError(
            f"Insufficient filesystem free space for {label}: need={needed_bytes:,}, free={free:,}"
        )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK_BYTES), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_expected_sha256(job: dict) -> str | None:
    val = job.get("sha256") or job.get("checksum")
    if not val or not isinstance(val, str):
        return None
    val = val.strip().lower()
    # STAC file:checksum multihash for sha2-256 (0x12) length 32 bytes (0x20).
    if val.startswith("1220") and len(val) == 68 and all(c in "0123456789abcdef" for c in val):
        return val[4:]
    if len(val) == 64 and all(c in "0123456789abcdef" for c in val):
        return val
    return None


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _download_file(
    url: str,
    dest: Path,
    job_dir: Path,
    max_bytes: int,
    max_scratch_bytes: int,
    *,
    retry_404: bool = False,
    max_retries: int = 3,
    timeout: tuple[float, float] = (15.0, 180.0),
    expected_sha256: str | None = None,
) -> dict:
    """Stream-download URL to `dest` with strict size caps and zero 401/403 retry."""
    host = _check_url_allowed(url).hostname
    sess = requests.Session()
    sess.headers["User-Agent"] = USER_AGENT
    part = dest.with_suffix(dest.suffix + ".part")
    last_exc: Exception | None = None

    for attempt in range(1, max(1, max_retries) + 1):
        part.unlink(missing_ok=True)
        if host == "environment.data.gov.uk":
            time.sleep(float(os.getenv("DEFRA_PAUSE_SECONDS", "0")))
        t0 = time.monotonic()
        try:
            with sess.get(url, stream=True, timeout=timeout, allow_redirects=True) as resp:
                # Re-verify final redirect target against blocked hosts.
                _check_url_allowed(resp.url)
                status = resp.status_code
                if status in (401, 403):
                    raise PermissionError(f"HTTP {status} (no login/bypass attempted): {url}")
                if status == 404:
                    if retry_404 and attempt < max_retries:
                        time.sleep(min(2.0 * attempt, 10.0))
                        continue
                    resp.raise_for_status()
                if status == 429 or 500 <= status < 600:
                    if attempt < max_retries:
                        retry_after = resp.headers.get("Retry-After")
                        delay = float(retry_after) if retry_after and retry_after.isdigit() else 2.0**attempt
                        if retry_after and (not retry_after.isdigit() or delay > 120):
                            resp.raise_for_status()
                        time.sleep(max(60.0 if status == 429 else 0.0, delay))
                        continue
                    resp.raise_for_status()
                resp.raise_for_status()

                cl_raw = resp.headers.get("Content-Length")
                cl = int(cl_raw) if cl_raw and cl_raw.isdigit() else None
                if cl is not None:
                    if cl > max_bytes:
                        raise OSError(f"Remote file too large: {cl:,} > cap {max_bytes:,} bytes ({url})")
                    _check_space(job_dir, cl, max_scratch_bytes, f"download {dest.name}")

                h = hashlib.sha256()
                written = 0
                with part.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=CHUNK_BYTES):
                        if not chunk:
                            continue
                        written += len(chunk)
                        if written > max_bytes:
                            raise OSError(f"Download exceeded cap {max_bytes:,} bytes ({url})")
                        fh.write(chunk)
                        h.update(chunk)

                if written == 0:
                    raise OSError(f"Empty download: {url}")
                if cl is not None and not resp.headers.get("Content-Encoding") and written != cl:
                    raise OSError(f"Truncated download: got {written:,}, expected {cl:,} ({url})")
                digest = h.hexdigest()
                if expected_sha256 and digest != expected_sha256:
                    raise ValueError(f"SHA-256 mismatch: got {digest}, expected {expected_sha256}")
                part.replace(dest)
                return {
                    "url": url,
                    "final_url": resp.url,
                    "status": status,
                    "bytes": written,
                    "sha256": digest,
                    "content_type": resp.headers.get("Content-Type"),
                    "content_disposition": resp.headers.get("Content-Disposition"),
                    "attempts": attempt,
                    "elapsed_s": round(time.monotonic() - t0, 3),
                }
        except PermissionError:
            part.unlink(missing_ok=True)
            raise
        except (requests.RequestException, OSError, ValueError) as exc:
            part.unlink(missing_ok=True)
            last_exc = exc
            if isinstance(exc, OSError) and "too large" in str(exc).lower():
                raise
            if isinstance(exc, OSError) and "exceeded cap" in str(exc).lower():
                raise
            if isinstance(exc, OSError) and "scratch budget" in str(exc).lower():
                raise
            if isinstance(exc, requests.HTTPError):
                code = getattr(exc.response, "status_code", None)
                if ((code in (400, 401, 403, 404, 410, 429) or getattr(exc.response, "headers", {}).get("Retry-After"))
                        and not (code == 404 and retry_404)):
                    raise
            if attempt >= max_retries:
                raise
            time.sleep(min(2.0**attempt, 15.0))

    assert last_exc is not None
    raise last_exc


def ensure_ostn15(cache_dir: str, expected_sha256: str | None = OSTN15_SHA256) -> str:
    """Optional helper: fetch UK OSTN15 PROJ shift grid (~3 MB) for WGS84 <-> EPSG:27700.

    Not required by `iter_rasters` itself (UK EA rasters are yielded natively in
    EPSG:27700). Call this inside Modal before projecting WGS84 wreck points to
    EPSG:27700 if you want ~1 m rather than ~2-5 m Helmert accuracy.
    """
    cdir = Path(cache_dir).resolve()
    cdir.mkdir(parents=True, exist_ok=True)
    target = cdir / OSTN15_NAME
    if not target.is_file():
        _download_file(
            OSTN15_URL,
            target,
            cdir,
            max_bytes=20 * 1024**2,
            max_scratch_bytes=1024**3,
            expected_sha256=expected_sha256,
        )
    elif expected_sha256 and _sha256_file(target) != expected_sha256:
        raise ValueError("Cached OSTN15 grid checksum mismatch")
    pyproj.datadir.append_data_dir(str(cdir))
    return str(target)


def _horizontal_crs(crs: CRS) -> tuple[CRS, str | None]:
    pcrs = pyproj.CRS.from_user_input(crs)
    if pcrs.is_compound:
        horiz = CRS.from_wkt(pcrs.sub_crs_list[0].to_wkt())
        vert = pcrs.sub_crs_list[1].name if len(pcrs.sub_crs_list) > 1 else None
        return horiz, vert
    return CRS.from_wkt(pcrs.to_wkt()), None


def _is_metric_projected(crs: CRS) -> bool:
    if not crs.is_projected:
        return False
    pcrs = pyproj.CRS.from_wkt(crs.to_wkt())
    axes = pcrs.axis_info
    if not axes:
        return False
    return all(abs(float(a.unit_conversion_factor) - 1.0) < 1e-4 for a in axes[:2])


def _utm_crs_for_lonlat(lon: float, lat: float) -> CRS:
    lon = ((lon + 180.0) % 360.0) - 180.0
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    epsg = (32600 if lat >= 0.0 else 32700) + zone
    return CRS.from_epsg(epsg)


def _is_depth_down_metadata(src: rasterio.DatasetReader, job: dict) -> bool:
    vs = str(job.get("vertical_sign") or "elevation_up").lower()
    if vs == "depth_down":
        return True
    if vs == "elevation_up":
        return False
    # Auto check from metadata only (never guesses blindly on inland/coastal DEMs).
    tags = {k.lower(): str(v).lower() for k, v in (src.tags() or {}).items()}
    if "positive_down" in tags.values() or tags.get("positive") == "down":
        return True
    desc = " ".join((d or "").lower() for d in src.descriptions)
    if "positive down" in desc or "depth_down" in desc:
        return True
    if src.crs:
        pcrs = pyproj.CRS.from_user_input(src.crs)
        if pcrs.is_compound and len(pcrs.sub_crs_list) > 1:
            vaxes = pcrs.sub_crs_list[1].axis_info
            if vaxes and vaxes[0].direction.lower() == "down":
                return True
    if src.driver in {"HDF5", "HDF5Image"} and "s102" in str(src.name).lower():
        return True
    return False


class _RunningStats:
    """Exact count/min/max plus reservoir sample for approximate percentiles."""

    def __init__(self, cap: int = 200_000) -> None:
        self.cap = cap
        self.valid = 0
        self.masked_nonneg = 0
        self.masked_low = 0
        self.masked_sentinel = 0
        self.z_min = math.inf
        self.z_max = -math.inf
        self.z_sum = 0.0
        self._buf: list[np.ndarray] = []
        self._buf_len = 0
        self._rng = np.random.default_rng(20261215)

    def update_from_cleaned(
        self,
        raw: np.ndarray,
        nodata_mask: np.ndarray,
        cleaned: np.ndarray,
    ) -> None:
        non_nd = ~nodata_mask & np.isfinite(raw)
        if non_nd.any():
            vals_raw = raw[non_nd]
            self.masked_sentinel += int(np.count_nonzero(np.abs(vals_raw) >= 1e5))
            in_phys = np.abs(vals_raw) < 1e5
            if in_phys.any():
                vp = vals_raw[in_phys]
                self.masked_nonneg += int(np.count_nonzero(vp >= MAX_VALID_ELEV_M))
                self.masked_low += int(np.count_nonzero(vp < MIN_VALID_ELEV_M))
        ok = np.isfinite(cleaned)
        n = int(np.count_nonzero(ok))
        if n == 0:
            return
        v = cleaned[ok].astype(np.float64, copy=False)
        self.valid += n
        vmin = float(v.min())
        vmax = float(v.max())
        if vmin < self.z_min:
            self.z_min = vmin
        if vmax > self.z_max:
            self.z_max = vmax
        self.z_sum += float(v.sum())
        # Keep bounded random subsample per strip.
        take = min(n, 4096)
        sample = v if n <= take else self._rng.choice(v, size=take, replace=False)
        self._buf.append(sample.astype(np.float32))
        self._buf_len += len(sample)
        if self._buf_len > self.cap * 2:
            merged = np.concatenate(self._buf)
            keep = self._rng.choice(merged, size=self.cap, replace=False)
            self._buf = [keep]
            self._buf_len = len(keep)

    def summarize(self) -> dict[str, Any]:
        if self.valid == 0:
            return {
                "valid_pixels": 0,
                "masked_nonnegative_pixels": self.masked_nonneg,
                "masked_below_min_pixels": self.masked_low,
                "masked_sentinel_pixels": self.masked_sentinel,
                "z_min_m": None,
                "z_p05_m": None,
                "z_p50_m": None,
                "z_p95_m": None,
                "z_max_m": None,
                "z_mean_m": None,
            }
        merged = np.concatenate(self._buf) if self._buf else np.array([self.z_min], dtype=np.float32)
        p05, p50, p95 = [float(x) for x in np.percentile(merged, [5, 50, 95])]
        return {
            "valid_pixels": self.valid,
            "masked_nonnegative_pixels": self.masked_nonneg,
            "masked_below_min_pixels": self.masked_low,
            "masked_sentinel_pixels": self.masked_sentinel,
            "z_min_m": round(self.z_min, 4),
            "z_p05_m": round(p05, 4),
            "z_p50_m": round(p50, 4),
            "z_p95_m": round(p95, 4),
            "z_max_m": round(self.z_max, 4),
            "z_mean_m": round(self.z_sum / self.valid, 4),
        }


def _clean_elevation(
    arr_masked: np.ma.MaskedArray,
    *,
    src_nodata: float | None,
    negate: bool,
    stats: _RunningStats,
    extra_sentinels: tuple[float, ...] = (),
) -> np.ndarray:
    mask = np.ma.getmaskarray(arr_masked).copy()
    raw = np.asarray(arr_masked.data, dtype=np.float32)
    mask |= ~np.isfinite(raw)
    if src_nodata is None:
        mask |= (raw == -9999.0) | (raw == -99999.0)
    elif not math.isnan(float(src_nodata)):
        nd = float(src_nodata)
        if abs(nd) > 1e10:
            mask |= np.abs(raw) >= abs(nd) * 0.99
        else:
            mask |= raw == np.float32(nd)
    for sent in extra_sentinels:
        mask |= raw == np.float32(sent)
    mask |= np.abs(raw) >= 1e5  # Catches unflagged CARIS/BAG 1e6 / 3.4e38 sentinels.

    signed = np.where(mask, np.nan, -raw if negate else raw).astype(np.float32, copy=False)
    cleaned = signed.copy()
    cleaned[(cleaned >= MAX_VALID_ELEV_M) | (cleaned < MIN_VALID_ELEV_M)] = np.nan
    stats.update_from_cleaned(signed, mask, cleaned)
    return cleaned


def _build_meta(
    job: dict,
    out_path: Path,
    *,
    member: str,
    src_crs_str: str,
    dst_crs: CRS,
    transform: Affine,
    width: int,
    height: int,
    reprojected: bool,
    negate: bool,
    vertical_datum: str | None,
    stats_summary: dict[str, Any],
    source_res: tuple[float, float],
    source_driver: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    dx = abs(float(transform.a))
    dy = abs(float(transform.e))
    left = float(transform.c)
    top = float(transform.f)
    right = left + width * dx
    bottom = top - height * dy
    wgs84 = [round(float(v), 7) for v in transform_bounds(dst_crs, "EPSG:4326", left, bottom, right, top)]
    epsg = dst_crs.to_epsg()
    area_km2 = stats_summary["valid_pixels"] * dx * dy * 1e-6
    meta: dict[str, Any] = {
        "path": str(out_path.resolve()),
        "filename": out_path.name,
        "product": job["product"],
        "job_id": job["id"],
        "basin": job.get("basin"),
        "member": member,
        "source_url": job.get("url"),
        "source_driver": source_driver,
        "source_crs": src_crs_str,
        "source_res": [float(source_res[0]), float(source_res[1])],
        "crs": f"EPSG:{epsg}" if epsg else dst_crs.to_string(),
        "crs_is_projected": True,
        "crs_units": "m",
        "reprojected": reprojected,
        "res_m": [round(dx, 6), round(dy, 6)],
        "shape": [int(height), int(width)],
        "dtype": "float32",
        "count": 1,
        "nodata": "NaN",
        "bounds": [round(left, 3), round(bottom, 3), round(right, 3), round(top, 3)],
        "bounds_wgs84": wgs84,
        "vertical_sign": "elevation_up_negative_down",
        "negated_from_source": negate,
        "vertical_datum": vertical_datum or job.get("vertical_datum"),
        "source_kind": job.get("source_kind"),
        "license": job.get("license"),
        "credit": job.get("credit"),
        "area_km2_valid": round(area_km2, 6),
        "bytes": int(out_path.stat().st_size),
        "sha256": _sha256_file(out_path),
        **stats_summary,
    }
    if extra:
        meta.update(extra)
    return meta


def _write_tags(dst: rasterio.io.DatasetWriter, job: dict, member: str, src_crs_str: str, reprojected: bool, negate: bool, vertical_datum: str | None, stats: dict[str, Any], area_km2: float) -> None:
    tags = {
        "product": str(job.get("product", "")),
        "job_id": str(job.get("id", "")),
        "basin": str(job.get("basin", "")),
        "member": str(member),
        "source_url": str(job.get("url", "")),
        "source_crs": str(src_crs_str),
        "reprojected": "true" if reprojected else "false",
        "negated_from_source": "true" if negate else "false",
        "vertical_sign": "elevation_up_negative_down",
        "vertical_datum": str(vertical_datum or job.get("vertical_datum") or ""),
        "source_kind": str(job.get("source_kind", "")),
        "license": str(job.get("license", "")),
        "credit": str(job.get("credit", "")),
        "valid_pixels": str(stats["valid_pixels"]),
        "area_km2_valid": f"{area_km2:.6f}",
        "z_min_m": "" if stats["z_min_m"] is None else f"{stats['z_min_m']:.4f}",
        "z_max_m": "" if stats["z_max_m"] is None else f"{stats['z_max_m']:.4f}",
    }
    dst.update_tags(**tags)
    dst.set_band_description(1, "Submerged elevation (m, negative down)")
    dst.set_band_unit(1, "m")


def _normalize_gdal_raster(
    in_path: Path | str,
    out_path: Path,
    job: dict,
    *,
    member: str,
    job_dir: Path,
    max_scratch_bytes: int,
    threads: int = 2,
) -> tuple[dict[str, Any] | None, str | None]:
    """Normalize a single GDAL-readable raster to projected metric submerged float32 GeoTIFF.

    Returns (meta_dict, skip_reason). On skip, `out_path` is deleted.
    """
    tmp = out_path.with_suffix(".tif.tmp")
    tmp.unlink(missing_ok=True)
    extra_sentinels = (1_000_000.0,) if str(in_path).lower().endswith(".bag") else ()
    try:
        with rasterio.open(str(in_path)) as src:
            if src.count < 1:
                return None, "zero_bands"
            # Allow 1-band rasters, plus 2-band BAG/S-102 (elevation + uncertainty),
            # rejecting 3/4-band RGB hillshades unless explicitly requested.
            band_idx = int(job.get("elevation_band", 1))
            if src.count >= 3 and "elevation_band" not in job:
                return None, f"multiband_non_elevation_count={src.count}"
            dtype0 = src.dtypes[band_idx - 1]
            if dtype0 in {"uint8", "int8"}:
                return None, f"8bit_non_elevation_dtype={dtype0}"
            if band_idx > src.count:
                return None, f"elevation_band_out_of_range={band_idx}/{src.count}"

            raw_crs = src.crs
            vert_datum = None
            if raw_crs is None:
                default_crs = job.get("default_crs")
                if not default_crs:
                    return None, "missing_crs"
                horiz_crs = CRS.from_user_input(default_crs)
                src_crs_str = f"assigned:{default_crs}"
            else:
                horiz_crs, vert_datum = _horizontal_crs(raw_crs)
                src_crs_str = raw_crs.to_string()

            negate = _is_depth_down_metadata(src, job)
            is_north_up = (
                abs(src.transform.b) < 1e-12
                and abs(src.transform.d) < 1e-12
                and src.transform.a > 0
                and src.transform.e < 0
            )
            needs_reproj = (not _is_metric_projected(horiz_crs)) or (not is_north_up)
            # Also honour explicit target_crs if different.
            if job.get("target_crs"):
                req_crs = CRS.from_user_input(job["target_crs"])
                if req_crs != horiz_crs:
                    needs_reproj = True
            else:
                req_crs = None

            stats = _RunningStats()
            source_res = (float(src.res[0]), float(src.res[1]))
            source_driver = str(src.driver)

            if not needs_reproj:
                dst_crs = horiz_crs
                dst_transform = src.transform
                dst_w, dst_h = src.width, src.height
                if dst_w * dst_h > DEFAULT_MAX_PIXELS:
                    return None, f"raster_too_large_pixels={dst_w}x{dst_h}"
                profile = dict(
                    driver="GTiff",
                    width=dst_w,
                    height=dst_h,
                    count=1,
                    dtype="float32",
                    crs=dst_crs,
                    transform=dst_transform,
                    nodata=float("nan"),
                    tiled=True,
                    blockxsize=256,
                    blockysize=256,
                    compress="deflate",
                    zlevel=1,
                    predictor=3,
                    sparse_ok=True,
                    BIGTIFF="IF_SAFER",
                )
                with rasterio.open(tmp, "w", **profile) as dst:
                    for r0 in range(0, dst_h, STRIP_ROWS):
                        win = Window(0, r0, dst_w, min(STRIP_ROWS, dst_h - r0))
                        arr = src.read(band_idx, window=win, masked=True, out_dtype="float32")
                        cleaned = _clean_elevation(
                            arr,
                            src_nodata=src.nodata,
                            negate=negate,
                            stats=stats,
                            extra_sentinels=extra_sentinels,
                        )
                        if np.isfinite(cleaned).any():
                            dst.write(cleaned, 1, window=win)
                    summary = stats.summarize()
                    if summary["valid_pixels"] == 0:
                        return None, "no_submerged_pixels"
                    area_km2 = summary["valid_pixels"] * abs(dst_transform.a) * abs(dst_transform.e) * 1e-6
                    _write_tags(dst, job, member, src_crs_str, False, negate, vert_datum, summary, area_km2)
            else:
                # Choose metric projected destination CRS.
                w, s, e, n = transform_bounds(horiz_crs, "EPSG:4326", *src.bounds)
                clat = 0.5 * (s + n)
                clon = 0.5 * (w + e)
                dst_crs = req_crs or _utm_crs_for_lonlat(clon, clat)
                if not _is_metric_projected(dst_crs):
                    return None, f"target_crs_not_metric={dst_crs}"

                # Compute equal-area metric target resolution (avoids oversampling at high latitudes).
                if horiz_crs.is_geographic:
                    dx_m = abs(source_res[0]) * 111_320.0 * max(0.05, math.cos(math.radians(clat)))
                    dy_m = abs(source_res[1]) * 111_320.0
                    target_res = max(0.25, round(math.sqrt(dx_m * dy_m), 4))
                else:
                    target_res = None  # Let calculate_default_transform preserve native scale.

                dst_transform, dst_w, dst_h = calculate_default_transform(
                    horiz_crs,
                    dst_crs,
                    src.width,
                    src.height,
                    *src.bounds,
                    resolution=target_res,
                )
                if dst_w <= 0 or dst_h <= 0:
                    return None, "degenerate_reprojected_shape"
                if dst_w * dst_h > DEFAULT_MAX_PIXELS:
                    return None, f"reprojected_raster_too_large_pixels={dst_w}x{dst_h}"
                # Quick disk sanity check for compressed output (~2 B/px conservative upper bound for sparse float32).
                est_bytes = min(dst_w * dst_h * 2, max_scratch_bytes)
                _check_space(job_dir, min(est_bytes, 512 * 1024**2), max_scratch_bytes, f"reproject {member}")

                profile = dict(
                    driver="GTiff",
                    width=dst_w,
                    height=dst_h,
                    count=1,
                    dtype="float32",
                    crs=dst_crs,
                    transform=dst_transform,
                    nodata=float("nan"),
                    tiled=True,
                    blockxsize=256,
                    blockysize=256,
                    compress="deflate",
                    zlevel=1,
                    predictor=3,
                    sparse_ok=True,
                    BIGTIFF="IF_SAFER",
                )
                full_src_win = Window(0, 0, src.width, src.height)
                with rasterio.open(tmp, "w", **profile) as dst:
                    for r0 in range(0, dst_h, REPROJ_TILE):
                        th = min(REPROJ_TILE, dst_h - r0)
                        for c0 in range(0, dst_w, REPROJ_TILE):
                            tw = min(REPROJ_TILE, dst_w - c0)
                            dwin = Window(c0, r0, tw, th)
                            dtf = dst.window_transform(dwin)
                            dbounds = rasterio.windows.bounds(dwin, dst_transform)
                            try:
                                sbounds = transform_bounds(dst_crs, horiz_crs, *dbounds, densify_pts=8)
                                sw = from_bounds(*sbounds, transform=src.transform)
                            except Exception:
                                continue
                            sw = Window(
                                math.floor(sw.col_off) - 4,
                                math.floor(sw.row_off) - 4,
                                math.ceil(sw.width) + 9,
                                math.ceil(sw.height) + 9,
                            )
                            if not rasterio.windows.intersect(sw, full_src_win):
                                continue
                            sw = sw.intersection(full_src_win)
                            if sw.width < 1 or sw.height < 1:
                                continue
                            arr = src.read(band_idx, window=sw, masked=True, out_dtype="float32")
                            # Clean nodata/sentinels and apply sign BEFORE resampling so land does not bleed into nodata.
                            raw = np.asarray(arr.data, dtype=np.float32)
                            smask = np.ma.getmaskarray(arr).copy() | ~np.isfinite(raw) | (np.abs(raw) >= 1e5)
                            if src.nodata is None:
                                smask |= (raw == -9999.0) | (raw == -99999.0)
                            elif not math.isnan(float(src.nodata)):
                                nd = float(src.nodata)
                                smask |= (np.abs(raw) >= abs(nd) * 0.99) if abs(nd) > 1e10 else (raw == np.float32(nd))
                            for sent in extra_sentinels:
                                smask |= raw == np.float32(sent)
                            if smask.all():
                                continue
                            src_clean = np.where(smask, np.nan, -raw if negate else raw).astype(np.float32)
                            src_clean[(src_clean >= MAX_VALID_ELEV_M) | (src_clean < MIN_VALID_ELEV_M)] = np.nan
                            if not np.isfinite(src_clean).any():
                                continue

                            dest_arr = np.full((th, tw), np.nan, dtype=np.float32)
                            reproject(
                                source=src_clean,
                                destination=dest_arr,
                                src_transform=src.window_transform(sw),
                                src_crs=horiz_crs,
                                dst_transform=dtf,
                                dst_crs=dst_crs,
                                src_nodata=np.nan,
                                dst_nodata=np.nan,
                                resampling=Resampling.bilinear,
                                num_threads=max(1, threads),
                            )
                            # Re-clamp after interpolation to guarantee strict submerged range.
                            dmask = ~np.isfinite(dest_arr)
                            dest_clean = dest_arr.copy()
                            dest_clean[(dest_clean >= MAX_VALID_ELEV_M) | (dest_clean < MIN_VALID_ELEV_M)] = np.nan
                            stats.update_from_cleaned(dest_arr, dmask, dest_clean)
                            if np.isfinite(dest_clean).any():
                                dst.write(dest_clean, 1, window=dwin)
                    summary = stats.summarize()
                    if summary["valid_pixels"] == 0:
                        return None, "no_submerged_pixels"
                    area_km2 = summary["valid_pixels"] * abs(dst_transform.a) * abs(dst_transform.e) * 1e-6
                    _write_tags(dst, job, member, src_crs_str, True, negate, vert_datum, summary, area_km2)

        tmp.replace(out_path)
        meta = _build_meta(
            job,
            out_path,
            member=member,
            src_crs_str=src_crs_str,
            dst_crs=dst_crs,
            transform=dst_transform,
            width=dst_w,
            height=dst_h,
            reprojected=needs_reproj,
            negate=negate,
            vertical_datum=vert_datum,
            stats_summary=summary,
            source_res=source_res,
            source_driver=source_driver,
        )
        return meta, None
    finally:
        tmp.unlink(missing_ok=True)


def _open_zip(path: Path) -> zipfile.ZipFile:
    if _zip_d64 is not None:
        return _zip_d64.ZipFile(path, "r")
    return zipfile.ZipFile(path, "r")


def _extract_zip_member(
    zf: zipfile.ZipFile,
    archive_path: Path,
    info: zipfile.ZipInfo,
    dest: Path,
    job_dir: Path,
    max_scratch_bytes: int,
) -> None:
    _check_space(job_dir, int(info.file_size) + 64 * 1024**2, max_scratch_bytes, f"extract {info.filename}")
    try:
        with zf.open(info, "r") as src, dest.open("wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK_BYTES)
        return
    except NotImplementedError:
        # Likely Deflate64 (compress_type == 9) without zipfile-deflate64 installed.
        dest.unlink(missing_ok=True)
    seven_z = shutil.which("7z") or shutil.which("7zz")
    if seven_z:
        with dest.open("wb") as dst:
            proc = subprocess.run([seven_z, "e", "-so", str(archive_path), info.filename], stdout=dst, stderr=subprocess.PIPE, check=False)
        if proc.returncode == 0 and dest.stat().st_size > 0:
            return
        dest.unlink(missing_ok=True)
    unzip_bin = shutil.which("unzip")
    if unzip_bin:
        with dest.open("wb") as dst:
            proc = subprocess.run([unzip_bin, "-p", str(archive_path), info.filename], stdout=dst, stderr=subprocess.PIPE, check=False)
        if proc.returncode == 0 and dest.stat().st_size > 0:
            return
        dest.unlink(missing_ok=True)
    raise RuntimeError(
        f"Cannot extract ZIP member {info.filename!r} (compress_type={info.compress_type}). "
        "Install `zipfile-deflate64` (or `p7zip-full` / `unzip`) in the Modal image."
    )


def _parse_and_validate_aaigrid(data: bytes) -> tuple[dict[str, float] | None, np.ndarray | None, str | None]:
    """Validate an ESRI ASCII grid strictly (Defra ZIPs can pass CRC with torn rows)."""
    lines = data.splitlines()
    if len(lines) < 7:
        return None, None, "too_few_lines"
    hdr: dict[str, float] = {}
    body_start = 0
    for i, raw_line in enumerate(lines[:10]):
        parts = raw_line.split()
        if len(parts) == 2 and parts[0].replace(b"_", b"").isalpha():
            key = parts[0].decode("ascii", "replace").lower()
            if key in {"ncols", "nrows", "xllcorner", "yllcorner", "xllcenter", "yllcenter", "cellsize", "nodata_value"}:
                try:
                    hdr[key] = float(parts[1])
                except ValueError:
                    return None, None, f"bad_header_value_{key}"
                body_start = i + 1
                continue
        break
    if "ncols" not in hdr or "nrows" not in hdr or "cellsize" not in hdr:
        return None, None, "missing_header_keys"
    if not (("xllcorner" in hdr or "xllcenter" in hdr) and ("yllcorner" in hdr or "yllcenter" in hdr)):
        return None, None, "missing_origin_keys"
    ncols = int(round(hdr["ncols"]))
    nrows = int(round(hdr["nrows"]))
    cell = float(hdr["cellsize"])
    if ncols <= 0 or nrows <= 0 or ncols * nrows > 100_000_000 or cell <= 0:
        return None, None, f"invalid_dims_{ncols}x{nrows}_{cell}"
    body = [ln for ln in lines[body_start:] if ln.strip()]
    if len(body) != nrows:
        return None, None, f"row_count_mismatch_{len(body)}_vs_{nrows}"
    # Check per-row token count first to catch duplicate/truncated rows cleanly.
    for r_idx, ln in enumerate(body):
        if len(ln.split()) != ncols:
            return None, None, f"col_count_mismatch_row_{r_idx}"
    arr = np.fromstring(b" ".join(body).decode("ascii", "strict"), dtype=np.float32, sep=" ")
    if arr.size != nrows * ncols:
        return None, None, f"token_parse_mismatch_{arr.size}_vs_{nrows * ncols}"
    arr = arr.reshape((nrows, ncols))
    xll = hdr["xllcorner"] if "xllcorner" in hdr else hdr["xllcenter"] - 0.5 * cell
    yll = hdr["yllcorner"] if "yllcorner" in hdr else hdr["yllcenter"] - 0.5 * cell
    nd = float(hdr.get("nodata_value", -9999.0))
    meta_h = {"ncols": ncols, "nrows": nrows, "xll": xll, "yll": yll, "cell": cell, "nodata": nd}
    return meta_h, arr, None


def _process_uk_ea_zip(
    job: dict,
    job_dir: Path,
    *,
    max_scratch_bytes: int,
    max_retries: int,
    timeout: tuple[float, float],
    keep_raw: bool,
    receipt: dict,
) -> list[tuple[Path, dict]]:
    """Fetch & validate Defra EA multibeam ZIP (retrying damaged ASC members), mosaic per resolution."""
    url = job["url"]
    parsed = _check_url_allowed(url)
    valid_members: dict[str, dict] = {}
    rejected_all: list[dict] = []
    expected_files = set(str(x).lower() for x in (job.get("filenames") or []))
    attempts_meta: list[dict] = []
    n_attempts = 1 if parsed.scheme == "file" else max(1, max_retries)

    cache_dir = job_dir / "_ea_valid_asc"
    cache_dir.mkdir(exist_ok=True)
    raw_zip = job_dir / "ea_download.zip"

    try:
        for attempt in range(1, n_attempts + 1):
            if parsed.scheme == "file":
                local_zip = Path(unquote(parsed.path))
                if not local_zip.is_file():
                    raise FileNotFoundError(local_zip)
                raw_path = local_zip
                dl = {"url": url, "bytes": local_zip.stat().st_size, "sha256": _sha256_file(local_zip), "attempts": 1}
            else:
                raw_zip.unlink(missing_ok=True)
                dl = _download_file(
                    url,
                    raw_zip,
                    job_dir,
                    max_bytes=min(max_scratch_bytes // 2, 4 * 1024**3),
                    max_scratch_bytes=max_scratch_bytes,
                    retry_404=True,
                    max_retries=2,
                    timeout=timeout,
                )
                raw_path = raw_zip
            attempts_meta.append(dl)

            saw_bad = False
            try:
                with _open_zip(raw_path) as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        bname = Path(info.filename).name
                        low = bname.lower()
                        if "__macosx" in info.filename.lower() or low.startswith("."):
                            continue
                        # EA index has 22 records omitting `.asc` suffix; check content if `.asc` or no ext.
                        if not (low.endswith(".asc") or "." not in bname):
                            continue
                        if low in valid_members:
                            continue
                        if info.file_size > 200 * 1024**2:
                            rejected_all.append({"attempt": attempt, "member": bname, "reason": "member_too_large"})
                            continue
                        try:
                            data = zf.read(info)
                            digest = hashlib.sha256(data).hexdigest()
                            hdr, arr, err = _parse_and_validate_aaigrid(data)
                        except Exception as exc:
                            err = f"read_error_{type(exc).__name__}"
                            hdr, arr, digest = None, None, ""
                        if err or hdr is None or arr is None:
                            saw_bad = True
                            rejected_all.append({"attempt": attempt, "member": bname, "reason": err})
                            continue
                        # Store validated header + compressed npy inside scratch (tiny, ~1-5 MB).
                        npy_path = cache_dir / f"{_safe_name(low)}_{digest[:8]}.npy"
                        np.save(npy_path, arr)
                        valid_members[low] = {
                            "name": bname,
                            "sha256": digest,
                            "hdr": hdr,
                            "npy": str(npy_path),
                        }
            except zipfile.BadZipFile as exc:
                saw_bad = True
                rejected_all.append({"attempt": attempt, "member": raw_path.name, "reason": f"bad_zip:{exc}"})

            if not saw_bad:
                break
            if attempt < n_attempts:
                time.sleep(2.0 * attempt)

        receipt["downloads"] = attempts_meta
        receipt["rejected_members"].extend(rejected_all)
        receipt["ea_valid_asc_count"] = len(valid_members)
        if expected_files:
            receipt["ea_expected_asc_count"] = len(expected_files)
            receipt["ea_missing_expected"] = sorted(expected_files - set(valid_members.keys()))

        if not valid_members:
            return []

        # Group validated ASC grids by (cellsize, grid alignment remainder) so aligned tiles mosaic cleanly.
        groups: dict[tuple[float, float, float], list[dict]] = defaultdict(list)
        for key in sorted(valid_members):
            m = valid_members[key]
            h = m["hdr"]
            cell = h["cell"]
            rx = round(h["xll"] % cell, 6)
            ry = round(h["yll"] % cell, 6)
            groups[(cell, rx, ry)].append(m)

        dst_crs = CRS.from_user_input(job.get("default_crs") or "EPSG:27700")
        outputs: list[tuple[Path, dict]] = []
        for g_idx, ((cell, _, _), items) in enumerate(sorted(groups.items())):
            # Sort ascending by filename so newer survey end date wins in overlaps (matches pipeline/uk_survey/survey.py).
            items.sort(key=lambda m: m["name"].lower())
            left = min(m["hdr"]["xll"] for m in items)
            bottom = min(m["hdr"]["yll"] for m in items)
            right = max(m["hdr"]["xll"] + m["hdr"]["ncols"] * cell for m in items)
            top = max(m["hdr"]["yll"] + m["hdr"]["nrows"] * cell for m in items)
            width = int(round((right - left) / cell))
            height = int(round((top - bottom) / cell))
            if width <= 0 or height <= 0 or width * height > 400_000_000:
                receipt["skipped_members"].append({"member": f"group_{g_idx}", "reason": f"excessive_mosaic_{width}x{height}"})
                continue

            # Assemble in chunks/in-memory? At most 10000x10000 = 400 MB float32 (5 km @ 0.5 m).
            # If > 12000x12000, spill via individual member outputs instead of huge RAM.
            if width * height > 144_000_000:
                sub_batches = [[m] for m in items]
            else:
                sub_batches = [items]

            for b_idx, batch in enumerate(sub_batches):
                bl = min(m["hdr"]["xll"] for m in batch)
                bb = min(m["hdr"]["yll"] for m in batch)
                br = max(m["hdr"]["xll"] + m["hdr"]["ncols"] * cell for m in batch)
                bt = max(m["hdr"]["yll"] + m["hdr"]["nrows"] * cell for m in batch)
                bw = int(round((br - bl) / cell))
                bh = int(round((bt - bb) / cell))
                grid = np.full((bh, bw), np.nan, dtype=np.float32)
                overlaps = 0
                nonneg = 0
                low_cnt = 0
                for m in batch:
                    h = m["hdr"]
                    arr = np.load(m["npy"])
                    nd = h["nodata"]
                    ok = np.isfinite(arr) & (arr != np.float32(nd)) & (np.abs(arr) < 1000.0)
                    nonneg += int(np.count_nonzero(ok & (arr >= MAX_VALID_ELEV_M)))
                    low_cnt += int(np.count_nonzero(ok & (arr < MIN_VALID_ELEV_M)))
                    ok &= (arr < MAX_VALID_ELEV_M) & (arr >= MIN_VALID_ELEV_M)
                    if not ok.any():
                        continue
                    c0 = int(round((h["xll"] - bl) / cell))
                    r0 = int(round((bt - (h["yll"] + h["nrows"] * cell)) / cell))
                    sub = grid[r0 : r0 + h["nrows"], c0 : c0 + h["ncols"]]
                    overlaps += int(np.count_nonzero(ok & np.isfinite(sub)))
                    sub[ok] = arr[ok]

                valid_mask = np.isfinite(grid)
                n_valid = int(np.count_nonzero(valid_mask))
                if n_valid == 0:
                    receipt["skipped_members"].append({
                        "member": batch[0]["name"] if len(batch) == 1 else f"mosaic_g{g_idx}_b{b_idx}",
                        "reason": "no_submerged_pixels",
                        "masked_nonnegative_pixels": nonneg,
                    })
                    continue

                vals = grid[valid_mask]
                rng = np.random.default_rng(20261215)
                samp = vals if vals.size <= 200_000 else rng.choice(vals, size=200_000, replace=False)
                p05, p50, p95 = [float(x) for x in np.percentile(samp, [5, 50, 95])]
                summary = {
                    "valid_pixels": n_valid,
                    "masked_nonnegative_pixels": nonneg,
                    "masked_below_min_pixels": low_cnt,
                    "masked_sentinel_pixels": 0,
                    "z_min_m": round(float(vals.min()), 4),
                    "z_p05_m": round(p05, 4),
                    "z_p50_m": round(p50, 4),
                    "z_p95_m": round(p95, 4),
                    "z_max_m": round(float(vals.max()), 4),
                    "z_mean_m": round(float(vals.astype(np.float64).mean()), 4),
                }
                suffix = f"_{g_idx}_{b_idx}" if (len(groups) > 1 or len(sub_batches) > 1) else ""
                out_path = job_dir / f"{job['id']}{suffix}.tif"
                tf = Affine(cell, 0.0, bl, 0.0, -cell, bt)
                area_km2 = n_valid * cell * cell * 1e-6
                member_label = batch[0]["name"] if len(batch) == 1 else f"mosaic({len(batch)} asc)"
                with rasterio.open(
                    out_path,
                    "w",
                    driver="GTiff",
                    width=bw,
                    height=bh,
                    count=1,
                    dtype="float32",
                    crs=dst_crs,
                    transform=tf,
                    nodata=float("nan"),
                    tiled=True,
                    blockxsize=256,
                    blockysize=256,
                    compress="deflate",
                    zlevel=1,
                    predictor=3,
                    sparse_ok=True,
                    BIGTIFF="IF_SAFER",
                ) as dst:
                    dst.write(grid, 1)
                    _write_tags(dst, job, member_label, "assigned:EPSG:27700", False, False, "Ordnance Datum Newlyn", summary, area_km2)
                meta = _build_meta(
                    job,
                    out_path,
                    member=member_label,
                    src_crs_str="assigned:EPSG:27700",
                    dst_crs=dst_crs,
                    transform=tf,
                    width=bw,
                    height=bh,
                    reprojected=False,
                    negate=False,
                    vertical_datum="Ordnance Datum Newlyn",
                    stats_summary=summary,
                    source_res=(cell, cell),
                    source_driver="AAIGrid",
                    extra={
                        "asc_members": [m["name"] for m in batch],
                        "asc_sha256s": {m["name"]: m["sha256"] for m in batch},
                        "overlapping_cells_deduped": overlaps,
                    },
                )
                outputs.append((out_path, meta))
        return outputs
    finally:
        shutil.rmtree(cache_dir, ignore_errors=True)
        if not keep_raw:
            raw_zip.unlink(missing_ok=True)


def _is_non_elevation_name(name: str) -> bool:
    low = Path(name).name.lower()
    if NON_ELEVATION_WORDS_RE.search(low):
        return True
    for tok in NON_ELEVATION_TOKENS:
        if tok in low:
            return True
    return False


def _parse_min_res_from_name(name: str) -> float:
    vals = []
    for m in RES_TOKEN_RE.finditer(name.lower()):
        v = float(m.group(1).replace("_", "."))
        if m.group(2).lower() == "cm":
            v /= 100.0
        if 0.05 <= v <= 1000.0:
            vals.append(v)
    return min(vals) if vals else 9999.0


def _select_zip_members(infos: list[zipfile.ZipInfo], job: dict) -> tuple[list[zipfile.ZipInfo], list[dict]]:
    """Choose candidate elevation raster members inside a generic/INFOMAR/AusSeabed ZIP."""
    product = str(job.get("product") or "").upper()
    inc_re = re.compile(job["member_include"], re.I) if job.get("member_include") else None
    exc_re = re.compile(job["member_exclude"], re.I) if job.get("member_exclude") else None
    raster_exts = {".tif", ".tiff", ".bag", ".asc", ".h5"}
    candidates: list[zipfile.ZipInfo] = []
    skipped: list[dict] = []

    for info in infos:
        if info.is_dir():
            continue
        fn = info.filename
        low = fn.lower()
        base = Path(fn).name
        if "__macosx" in low or base.startswith("."):
            continue
        ext = Path(fn).suffix.lower()
        if ext not in raster_exts or low.endswith((".tif.ovr", ".tiff.ovr", ".tif.xml", ".aux.xml")):
            continue
        if inc_re and not inc_re.search(fn):
            skipped.append({"member": fn, "reason": "excluded_by_member_include"})
            continue
        if exc_re and exc_re.search(fn):
            skipped.append({"member": fn, "reason": "excluded_by_member_exclude"})
            continue
        if _is_non_elevation_name(fn):
            skipped.append({"member": fn, "reason": "non_elevation_derivative"})
            continue
        candidates.append(info)

    # Prefer TIFF/BAG over ASC if both exist.
    if any(Path(i.filename).suffix.lower() in {".tif", ".tiff", ".bag"} for i in candidates):
        kept, dropped = [], []
        for i in candidates:
            if Path(i.filename).suffix.lower() in {".tif", ".tiff", ".bag"}:
                kept.append(i)
            else:
                dropped.append({"member": i.filename, "reason": "superseded_by_tif_or_bag"})
        candidates = kept
        skipped.extend(dropped)

    # AusSeabed ZIPs frequently ship both a raw 32-bit TIFF and a canonical `*_cog.tif(f)` for each site.
    if product == "AUSSEABED" and len(candidates) > 1:
        cogs = [i for i in candidates if re.search(r"_cog\.tiff?$", i.filename, re.I)]
        if cogs:
            cog_names = {i.filename for i in cogs}
            for i in candidates:
                if i.filename not in cog_names:
                    skipped.append({"member": i.filename, "reason": "superseded_by_cog"})
            candidates = cogs
        # If multiple resolutions share the same site stem (after stripping resolution/year/cog), keep finest.
        if len(candidates) > 1:
            by_site: dict[str, list[zipfile.ZipInfo]] = defaultdict(list)
            for i in candidates:
                stem = Path(i.filename).stem.lower()
                site_key = re.sub(r"(_?\d+(?:[._]\d+)?(?:cm|m)\b|_cog$|_\d{4}$|_msl|_lat|_egm\d+|_a?hd)", "", stem)
                site_key = re.sub(r"[^a-z0-9]+", "_", site_key).strip("_")
                by_site[site_key].append(i)
            best: list[zipfile.ZipInfo] = []
            for _site_key, grp in sorted(by_site.items()):
                grp.sort(key=lambda i: (_parse_min_res_from_name(i.filename), -i.file_size, i.filename))
                best.append(grp[0])
                for extra in grp[1:]:
                    # Keep extra only if it is at the same finest resolution (e.g. split tiles).
                    if abs(_parse_min_res_from_name(extra.filename) - _parse_min_res_from_name(grp[0].filename)) < 1e-6:
                        best.append(extra)
                    else:
                        skipped.append({"member": extra.filename, "reason": f"coarser_duplicate_of_{Path(grp[0].filename).name}"})
            candidates = best

    candidates.sort(key=lambda i: (_parse_min_res_from_name(i.filename), i.filename.lower()))
    return candidates, skipped


def _extract_sidecars(zf: zipfile.ZipFile, archive_path: Path, info: zipfile.ZipInfo, extracted_path: Path, job_dir: Path, max_scratch_bytes: int) -> list[Path]:
    """Extract small matching `.tfw`/`.prj`/`.wld`/`.aux.xml` sidecars next to `extracted_path`."""
    created: list[Path] = []
    target_dir = Path(info.filename).parent.as_posix().lower()
    target_stem = Path(info.filename).stem.lower()
    target_name = Path(info.filename).name.lower()
    sidecar_exts = {".tfw", ".tifw", ".wld", ".prj"}
    for cand in zf.infolist():
        if cand.is_dir() or cand.file_size > 20 * 1024**2:
            continue
        if Path(cand.filename).parent.as_posix().lower() != target_dir:
            continue
        cname = Path(cand.filename).name.lower()
        cext = Path(cand.filename).suffix.lower()
        dst: Path | None = None
        if cext in sidecar_exts and Path(cand.filename).stem.lower() == target_stem:
            dst = extracted_path.with_suffix(cext)
        elif cname == target_name + ".aux.xml":
            dst = Path(str(extracted_path) + ".aux.xml")
        if dst is not None:
            try:
                _extract_zip_member(zf, archive_path, cand, dst, job_dir, max_scratch_bytes)
                created.append(dst)
            except Exception:
                dst.unlink(missing_ok=True)
    return created


def iter_rasters(
    job: dict,
    scratch: str,
    *,
    receipt_dir: str | None = None,
    receipt_out: dict | None = None,
    return_meta: bool = False,
    max_scratch_bytes: int = DEFAULT_MAX_SCRATCH_BYTES,
    cleanup_yielded: bool = True,
    keep_raw: bool = False,
    max_retries: int = 3,
    timeout: tuple[float, float] = (15.0, 180.0),
    threads: int | None = None,
) -> Iterator[Any]:
    """Download/open `job`, normalize into projected metric submerged float32 GeoTIFF(s), and yield paths.

    Args:
        job: Dict from `jobs.jsonl` containing at least `product`, `id`, `url`.
        scratch: Writable scratch directory (e.g. `/tmp/scratch`, max 15 GiB container).
        receipt_dir: Optional directory to write `<job_id>.receipt.json` atomically.
        receipt_out: Optional dict populated in-place with the final receipt.
        return_meta: If True, yield `(abs_path, meta_dict)` instead of `abs_path`.
        max_scratch_bytes: Safety cap inside `scratch` (default 13 GiB for 15 GiB container).
        cleanup_yielded: If True (default), delete each yielded GeoTIFF once caller advances.
        keep_raw: If True, keep downloaded raw archive/file in `scratch` (ignored for `file://`).
        max_retries: Retry count for transient network/5xx errors (never 401/403).
        timeout: `(connect_s, read_s)` tuple for `requests`.
        threads: GDAL/warp worker threads (default `min(2, os.cpu_count() or 1)`).

    Yields:
        Absolute `str` path to each normalized GeoTIFF (or `(str, dict)` if `return_meta=True`).
        While yielded, a sibling `<path>.meta.json` also exists alongside the GeoTIFF.
    """
    if job.get("product") in {"NL_RWS_BODEMHOOGTE_1M", "FR_SHOM_LITTO3D_1M"}:
        # A distinct image and stage for gallery-only data. These inputs never
        # enter the external evaluation or the frozen training corpus.
        from pipeline.extra_survey_v2 import iter_rasters as extra

        if job.get("evaluation") or job.get("ssl"):
            raise ValueError("Gallery only")
        yield from extra(
            job, scratch, receipt_dir=receipt_dir, receipt_out=receipt_out, return_meta=return_meta,
            max_scratch_bytes=max_scratch_bytes, cleanup_yielded=cleanup_yielded,
            keep_raw=keep_raw, max_retries=max_retries, timeout=timeout, threads=threads,
        )
        return
    job_id = _validate_job_id(job.get("id"))
    product = str(job.get("product") or "").strip()
    url = str(job.get("url") or "").strip()
    if not product or not url:
        raise ValueError("job must contain non-empty 'product', 'id', and 'url'")
    parsed = _check_url_allowed(url)

    n_threads = threads if threads is not None else int(os.environ.get("GDAL_NUM_THREADS") or min(2, os.cpu_count() or 1))
    n_threads = max(1, min(8, n_threads))

    job_dir = Path(scratch).resolve() / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.monotonic()

    receipt: dict[str, Any] = {
        "schema": "wreck_atlas.survey_v2.receipt.v1",
        "job_id": job_id,
        "product": product,
        "basin": job.get("basin"),
        "url": url,
        "started_utc": _utc_now(),
        "status": "running",
        "downloads": [],
        "rasters": [],
        "skipped_members": [],
        "rejected_members": [],
        "error": None,
        "elapsed_s": 0.0,
    }

    raw_downloaded: Path | None = None
    env_opts = {
        "GDAL_CACHEMAX": 256,
        "GDAL_NUM_THREADS": str(n_threads),
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "PROJ_NETWORK": os.environ.get("PROJ_NETWORK", "OFF"),
    }

    try:
        with rasterio.Env(**env_opts):
            # Special resilient path for UK EA Defra ZIPs of ESRI ASCII grids.
            if product.upper() in {"UK_EA_COASTAL", "UK_EA_RIVERINE"} and job.get("format", "zip") == "zip":
                ea_outputs = _process_uk_ea_zip(
                    job,
                    job_dir,
                    max_scratch_bytes=max_scratch_bytes,
                    max_retries=max_retries,
                    timeout=timeout,
                    keep_raw=keep_raw,
                    receipt=receipt,
                )
                for out_path, meta in ea_outputs:
                    receipt["rasters"].append(meta)
                    sidecar = Path(str(out_path) + ".meta.json")
                    _atomic_json(sidecar, meta)
                    try:
                        yield (str(out_path.resolve()), meta) if return_meta else str(out_path.resolve())
                    finally:
                        if cleanup_yielded:
                            out_path.unlink(missing_ok=True)
                            sidecar.unlink(missing_ok=True)
            else:
                # Acquire raw file (local file:// or HTTPS stream).
                expected_sha = _parse_expected_sha256(job)
                if parsed.scheme == "file":
                    local_path = Path(unquote(parsed.path)).resolve()
                    if not local_path.is_file():
                        raise FileNotFoundError(f"Local raster not found: {local_path}")
                    raw_path = local_path
                    receipt["downloads"].append({
                        "url": url,
                        "bytes": int(local_path.stat().st_size),
                        "sha256": job.get("sha256") or _sha256_file(local_path),
                        "attempts": 1,
                        "elapsed_s": 0.0,
                    })
                else:
                    fmt = str(job.get("format") or "").lower()
                    url_ext = Path(unquote(parsed.path)).suffix.lower()
                    if not url_ext and fmt:
                        url_ext = "." + fmt.lstrip(".")
                    if url_ext not in {".zip", ".tif", ".tiff", ".bag", ".asc", ".h5"}:
                        url_ext = ".zip" if product.upper().startswith("UK_EA") else ".bin"
                    raw_downloaded = job_dir / f"raw{url_ext}"
                    is_zip_hint = (url_ext == ".zip") or (fmt == "zip")
                    # Reserve extra headroom for unzipping when archive.
                    cap = min(int(max_scratch_bytes * (0.45 if is_zip_hint else 0.65)), 6 * 1024**3 if is_zip_hint else 9 * 1024**3)
                    dl = _download_file(
                        url,
                        raw_downloaded,
                        job_dir,
                        max_bytes=cap,
                        max_scratch_bytes=max_scratch_bytes,
                        retry_404=product.upper().startswith("UK_EA"),
                        max_retries=max_retries,
                        timeout=timeout,
                        expected_sha256=expected_sha,
                    )
                    receipt["downloads"].append(dl)
                    raw_path = raw_downloaded

                # Detect whether raw_path is a ZIP (by magic bytes, not only extension).
                with raw_path.open("rb") as fh:
                    magic = fh.read(4)
                is_zip = magic in {b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"}

                if is_zip:
                    with _open_zip(raw_path) as zf:
                        infos = zf.infolist()
                        receipt["zip_member_count"] = len(infos)
                        selected, skipped = _select_zip_members(infos, job)
                        receipt["skipped_members"].extend(skipped)

                        # Handle ZIP containing only ASCII grids (e.g. UKHO CHP ASCII ZIP).
                        for m_idx, info in enumerate(selected):
                            ext = Path(info.filename).suffix.lower()
                            extracted = job_dir / f"member_{m_idx:03d}{ext}"
                            sidecars: list[Path] = []
                            out_path = job_dir / f"{job_id}__{m_idx:03d}_{_safe_name(Path(info.filename).stem)[:48]}.tif"
                            sidecar_json = Path(str(out_path) + ".meta.json")
                            try:
                                need_ext = int(info.file_size) + 64 * 1024**2
                                use_vsizip = (
                                    info.compress_type in (0, 8)
                                    and ext in {".tif", ".tiff", ".bag", ".asc"}
                                    and (_dir_bytes(job_dir) + need_ext > max_scratch_bytes)
                                )
                                if use_vsizip:
                                    # Stream directly from ZIP without extracting (keep `str` so `//` is not collapsed by Path).
                                    vsi_src = f"/vsizip/{raw_path.resolve()}/{info.filename}"
                                    meta, skip_reason = _normalize_gdal_raster(
                                        vsi_src,
                                        out_path,
                                        job,
                                        member=info.filename,
                                        job_dir=job_dir,
                                        max_scratch_bytes=max_scratch_bytes,
                                        threads=n_threads,
                                    )
                                    if meta is not None:
                                        meta["streamed_via_vsizip"] = True
                                else:
                                    _extract_zip_member(zf, raw_path, info, extracted, job_dir, max_scratch_bytes)
                                    if ext == ".asc" and info.file_size <= 200 * 1024**2:
                                        data = extracted.read_bytes()
                                        _, _, err = _parse_and_validate_aaigrid(data)
                                        if err:
                                            receipt["rejected_members"].append({"member": info.filename, "reason": err})
                                            continue
                                    sidecars = _extract_sidecars(zf, raw_path, info, extracted, job_dir, max_scratch_bytes)
                                    meta, skip_reason = _normalize_gdal_raster(
                                        extracted,
                                        out_path,
                                        job,
                                        member=info.filename,
                                        job_dir=job_dir,
                                        max_scratch_bytes=max_scratch_bytes,
                                        threads=n_threads,
                                    )
                            finally:
                                extracted.unlink(missing_ok=True)
                                for sc in sidecars:
                                    sc.unlink(missing_ok=True)

                            if skip_reason or meta is None:
                                receipt["skipped_members"].append({"member": info.filename, "reason": skip_reason or "unknown"})
                                out_path.unlink(missing_ok=True)
                                continue
                            receipt["rasters"].append(meta)
                            _atomic_json(sidecar_json, meta)
                            try:
                                yield (str(out_path.resolve()), meta) if return_meta else str(out_path.resolve())
                            finally:
                                if cleanup_yielded:
                                    out_path.unlink(missing_ok=True)
                                    sidecar_json.unlink(missing_ok=True)
                else:
                    # Single direct raster (GeoTIFF / COG / BAG / ASC / H5).
                    out_path = job_dir / f"{job_id}.tif"
                    sidecar_json = Path(str(out_path) + ".meta.json")
                    member_name = Path(unquote(parsed.path)).name or raw_path.name
                    meta, skip_reason = _normalize_gdal_raster(
                        raw_path,
                        out_path,
                        job,
                        member=member_name,
                        job_dir=job_dir,
                        max_scratch_bytes=max_scratch_bytes,
                        threads=n_threads,
                    )
                    # Free raw download early before yielding so caller gets max scratch space!
                    if raw_downloaded is not None and not keep_raw:
                        raw_downloaded.unlink(missing_ok=True)
                        raw_downloaded = None
                    if skip_reason or meta is None:
                        receipt["skipped_members"].append({"member": member_name, "reason": skip_reason or "unknown"})
                        out_path.unlink(missing_ok=True)
                    else:
                        receipt["rasters"].append(meta)
                        _atomic_json(sidecar_json, meta)
                        try:
                            yield (str(out_path.resolve()), meta) if return_meta else str(out_path.resolve())
                        finally:
                            if cleanup_yielded:
                                out_path.unlink(missing_ok=True)
                                sidecar_json.unlink(missing_ok=True)

        receipt["status"] = "ok" if receipt["rasters"] else "empty_submerged"
    except BaseException as exc:
        receipt["status"] = "error"
        receipt["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if raw_downloaded is not None and not keep_raw:
            raw_downloaded.unlink(missing_ok=True)
        receipt["finished_utc"] = _utc_now()
        receipt["elapsed_s"] = round(time.monotonic() - t_start, 3)
        if receipt_out is not None:
            receipt_out.clear()
            receipt_out.update(receipt)
        if receipt_dir is not None:
            rpath = Path(receipt_dir).resolve() / f"{job_id}.receipt.json"
            try:
                _atomic_json(rpath, receipt)
            except Exception:
                pass
        if cleanup_yielded and not keep_raw:
            shutil.rmtree(job_dir, ignore_errors=True)


@contextmanager
def prepare_job(job: dict, scratch: str, **kwargs: Any) -> Iterator[tuple[list[tuple[str, dict]], dict]]:
    """Convenience context manager retaining all normalized rasters for `job` until exit."""
    receipt: dict[str, Any] = {}
    items = list(iter_rasters(job, scratch, cleanup_yielded=False, return_meta=True, receipt_out=receipt, **kwargs))
    job_dir = Path(scratch).resolve() / _validate_job_id(job["id"])
    try:
        yield items, receipt
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
