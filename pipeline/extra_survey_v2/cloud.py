"""Self-contained Modal-ready bathymetry fetch & normalization adapter (§1.3.7).

Zero dependency on local Mac files (reads only the `job` dict and writes inside
`scratch`). Matches the `iter_rasters` contract consumed by
`pipeline.cloud.sea.external` (reference: `pipeline/survey_v2/cloud.py`).

Supported products (strictly anonymous, HTTPS-only with verified TLS, no keys):
    - `NL_RWS_BODEMHOOGTE_1M`: Rijkswaterstaat sparse tiled 1.0 m float32
      GeoTIFFs (`EPSG:28992`, CC0 1.0). Requires only base deps
      (`rasterio`, `numpy`, `pyproj`, `requests`).
    - `FR_SHOM_LITTO3D_1M`: SHOM/IGN Litto3D® 5 km `.7z` prepackages containing
      1 km × 1 km `1.0 m` AAIGrid `.asc` tiles (Licence Ouverte Etalab v1.0/v2.0).
      Requires one `.7z` extractor in the container (`7zz`/`7z` via `p7zip-full`,
      `bsdtar` via `libarchive-tools`, or `py7zr` via pip). Only required 1 km
      elevation `.asc` members are extracted (`.xyz`/`.laz` point clouds and
      `MNT5m` grids are skipped).

Privacy & security invariants:
    - Never disables TLS verification (`verify=False` is never used).
    - Never sends API keys, credentials, or login requests.
    - Never retries HTTP 401/403 (raises `PermissionError`).
    - Enforces strict official-host allowlist + blocked-host denylist across
      all redirects.
    - Never emits coordinates (`points`, `bbox`, `bounds_wgs84`) in receipts,
      meta dicts, logs, or exception messages.

Primary contract:
    for tif_path, meta in iter_rasters(
        job,
        scratch,
        return_meta=True,
        receipt_out=receipt,
        threads=1,
        timeout=(12.0, 65.0),
        max_retries=2,
    ):
        ...
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import stat
import subprocess
import time
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import unquote, urljoin, urlparse

import numpy as np
import rasterio
from pyproj import CRS, Transformer
from rasterio.transform import Affine, from_origin
from rasterio.windows import Window
import requests

try:
    import py7zr as _py7zr  # type: ignore
except ImportError:
    _py7zr = None

# Hard-blocked proprietary / paywall / authenticated-portal hosts.
BLOCKED_HOSTS = (
    "wrecksite.eu",
    "uboat.net",
    "seabed.admiralty.co.uk",
    "gmwd",
)

# Strict official HTTPS download hosts for §1.3.7 products.
ALLOWED_HOSTS = frozenset(
    {
        "downloads.rijkswaterstaatdata.nl",
        "services.data.shom.fr",
    }
)

SUPPORTED_PRODUCTS = frozenset(
    {
        "NL_RWS_BODEMHOOGTE_1M",
        "FR_SHOM_LITTO3D_1M",
    }
)

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,160}$")
SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9._-]+")
SHOM_TILE_KM_RE = re.compile(r"(?:^|[_-])(\d{3,4})_(\d{4,5})(?:[_.-]|$)")
BSDTAR_LIST_RE = re.compile(
    r"^([\-dlbcps][rwxstST\-]{9}[@+]?)\s+\d+\s+\S+\s+\S+\s+(\d+)\s+"
    r"(?:\S+\s+\d+\s+[\d:]+|\d{4}-\d{2}-\d{2}\s+[\d:]+)\s+(.*)$"
)

# SHOM Litto3D non-1m / non-elevation member exclusions (case-insensitive).
SHOM_EXCLUDE_RE = re.compile(
    r"(?:^|[/\\_-])(?:mnt5m?|mns(?:5m?)?|masque[_-]|dst|src|pts|semis|mtd|5m)(?:[/\\_. -]|$)",
    re.IGNORECASE,
)

# Horizontal CRS tokens embedded in official SHOM Litto3D .asc filenames.
SHOM_CRS_TOKENS: tuple[tuple[str, str], ...] = (
    ("RGF93_V2B_LAMB93", "EPSG:2154"),
    ("RGF93_LAMB93", "EPSG:2154"),
    ("LAMB93_RGF93", "EPSG:2154"),
    ("L93_RGF93", "EPSG:2154"),
    ("UTM20N_RGAF09", "EPSG:5490"),
    ("UTM20N_WGS84", "EPSG:32620"),
    ("UTM40S_RGR92", "EPSG:2975"),
    ("UTM38S_RGM04", "EPSG:4471"),
    ("UTM21N_RGSPM06", "EPSG:4467"),
    ("UTM21N_WGS84", "EPSG:32621"),
    ("UTM37S_WGS84", "EPSG:32737"),
    ("UTM38S_WGS84", "EPSG:32738"),
    ("UTM39S_WGS84", "EPSG:32739"),
    ("UTM40S_WGS84", "EPSG:32740"),
    ("UTM05S_RGPF", "EPSG:3296"),
    ("UTM05S_WGS84", "EPSG:32705"),
    ("UTM06S_RGPF", "EPSG:3297"),
    ("UTM06S_WGS84", "EPSG:32706"),
)

# Vertical datum tokens embedded in official SHOM Litto3D .asc filenames.
SHOM_VDATUM_TOKENS: tuple[tuple[str, str], ...] = (
    ("GUAD88SM", "GUAD88SM (Saint-Martin)"),
    ("GUAD88SB", "GUAD88SB (Saint-Barthelemy)"),
    ("GUAD88", "GUAD88 (Guadeloupe)"),
    ("MART87", "MART87 (Martinique)"),
    ("REUN89", "REUN89 (La Reunion)"),
    ("MAYO53", "MAYO53 (Mayotte)"),
    ("DANG06", "DANG06 (Saint-Pierre-et-Miquelon)"),
    ("IGN78", "NGF-IGN78 (Corse)"),
    ("IGN69", "NGF-IGN69"),
    ("ZRS", "ZRS (Zero de reference local)"),
    ("ZH", "ZH (Zero Hydrographique)"),
)

MIN_VALID_ELEV_M = -11000.0
MAX_VALID_ELEV_M = 0.0  # Strictly submerged: z < 0.0 m.
MIN_RES_M = 0.45
MAX_RES_M = 4.05  # Strict 0.5–4 m criterion (§1.3.7).
DEFAULT_MAX_SCRATCH_BYTES = 13 * 1024**3  # 2 GiB headroom inside 15 GiB Modal scratch.
DEFAULT_MAX_TIF_BYTES = 6 * 1024**3
DEFAULT_MAX_7Z_BYTES = 6 * 1024**3
DEFAULT_MAX_ASC_EXTRACT_BYTES = 2 * 1024**3  # Max uncompressed 1 km .asc bytes per job.
DEFAULT_MAX_CLUSTER_PIXELS = 400_000_000
CHUNK_BYTES = 4 * 1024 * 1024
RWS_CLUSTER_PAD_M = 256.0  # > sea.charts radius=96 px with 160 m margin.
RWS_STREAM_TILE = 2048
USER_AGENT = "WreckAtlas-ExtraSurveyV2/1.0 (open-science)"


@dataclass(frozen=True)
class ArchiveMember:
    path: str
    size: int
    is_dir: bool
    is_symlink: bool


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _safe_name(text: str, fallback: str = "item") -> str:
    out = SAFE_TOKEN_RE.sub("_", text).strip("_.-")
    return out[:120] or fallback


def _validate_job_id(job_id: Any) -> str:
    if not isinstance(job_id, str) or not SAFE_ID_RE.match(job_id) or job_id in {".", ".."}:
        raise ValueError("Unsafe or invalid job id")
    return job_id


def _normalize_timeout(timeout: tuple[float, float] | float | int) -> tuple[float, float]:
    if isinstance(timeout, (int, float)):
        t = max(1.0, float(timeout))
        return (min(15.0, t), t)
    if isinstance(timeout, (tuple, list)) and len(timeout) == 2:
        return (max(1.0, float(timeout[0])), max(1.0, float(timeout[1])))
    raise ValueError("timeout must be a number or (connect, read) pair")


def _check_url_allowed(url: str) -> Any:
    parsed = urlparse(url)
    if parsed.scheme == "file":
        if parsed.netloc not in {"", "localhost"}:
            raise PermissionError("Remote file:// URLs are forbidden")
        return parsed
    if parsed.scheme != "https":
        raise PermissionError(f"Only HTTPS official URLs are allowed (got {parsed.scheme!r})")
    if parsed.username or parsed.password:
        raise PermissionError("Embedded URL credentials are forbidden")
    host = (parsed.hostname or "").lower()
    for bad in BLOCKED_HOSTS:
        if host == bad or host.endswith("." + bad) or (bad == "gmwd" and bad in host):
            raise PermissionError(f"Refusing blocked host: {host!r}")
    if host not in ALLOWED_HOSTS:
        raise PermissionError(f"Refusing non-allowlisted host: {host!r}")
    return parsed


def _dir_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root, _, files in os.walk(path):
        for fn in files:
            try:
                total += os.lstat(os.path.join(root, fn)).st_size
            except OSError:
                pass
    return total


def _check_space(job_dir: Path, needed_bytes: int, max_scratch_bytes: int, label: str) -> None:
    used = _dir_bytes(job_dir)
    if needed_bytes < 0 or used + needed_bytes > max_scratch_bytes:
        raise OSError(
            f"Scratch budget exceeded for {label}: used={used} + need={needed_bytes} > limit={max_scratch_bytes}"
        )
    free = shutil.disk_usage(job_dir).free
    if needed_bytes > free - 256 * 1024**2:
        raise OSError(f"Insufficient free space for {label}: need={needed_bytes}, free={free}")


def _hash_file(path: Path) -> tuple[str, str]:
    h256 = hashlib.sha256()
    hmd5 = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK_BYTES), b""):
            h256.update(chunk)
            hmd5.update(chunk)
    return h256.hexdigest(), hmd5.hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK_BYTES), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_hex_digest(value: Any, length: int) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip().lower()
    if ":" in s:
        s = s.split(":", 1)[1].strip()
    if length == 64 and s.startswith("1220") and len(s) == 68:
        s = s[4:]
    if len(s) == length and all(c in "0123456789abcdef" for c in s):
        return s
    return None


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _rmtree_force(path: Path) -> None:
    if not path.exists():
        return

    def _onexc(func: Any, p: str, _exc: Any) -> None:
        try:
            os.chmod(p, stat.S_IRWXU)
            func(p)
        except OSError:
            pass

    shutil.rmtree(path, onexc=_onexc)


def _download_file(
    url: str,
    dest: Path,
    job_dir: Path,
    *,
    max_bytes: int,
    max_scratch_bytes: int,
    max_retries: int,
    timeout: tuple[float, float],
    expected_sha256: str | None = None,
    expected_md5: str | None = None,
) -> dict[str, Any]:
    """Stream-download HTTPS URL with verified TLS, strict size caps, and zero 401/403 retry."""
    _check_url_allowed(url)
    part = dest.with_suffix(dest.suffix + ".part")
    last_exc: Exception | None = None

    with requests.Session() as sess:
        sess.headers["User-Agent"] = USER_AGENT
        for attempt in range(1, max(1, max_retries) + 1):
            part.unlink(missing_ok=True)
            t0 = time.monotonic()
            try:
                # Follow redirects hop-by-hop so we never request a non-allowlisted host.
                # Default TLS verification (never pass verify=False).
                cur_url = url
                resp: requests.Response | None = None
                try:
                    for _hop in range(6):
                        _check_url_allowed(cur_url)
                        cand = sess.get(cur_url, stream=True, timeout=timeout, allow_redirects=False)
                        if cand.status_code in (301, 302, 303, 307, 308):
                            loc = cand.headers.get("Location")
                            cand.close()
                            if not loc:
                                raise ValueError(f"HTTP {cand.status_code} redirect missing Location")
                            next_url = urljoin(cur_url, loc)
                            _check_url_allowed(next_url)
                            cur_url = next_url
                            continue
                        resp = cand
                        break
                    if resp is None:
                        raise ValueError("Too many redirects (>5)")
                    _check_url_allowed(resp.url)
                    status = resp.status_code
                    if status in (401, 403):
                        raise PermissionError(f"HTTP {status} (no login/bypass attempted)")
                    if status == 429 or 500 <= status < 600:
                        if attempt < max_retries:
                            ra = resp.headers.get("Retry-After")
                            delay = float(ra) if ra and ra.isdigit() else 2.0**attempt
                            time.sleep(min(delay, 30.0))
                            continue
                        resp.raise_for_status()
                    resp.raise_for_status()

                    cl_raw = resp.headers.get("Content-Length")
                    cl = int(cl_raw) if cl_raw and cl_raw.isdigit() else None
                    if cl is not None:
                        if cl > max_bytes:
                            raise OSError(f"Remote file too large: {cl} > cap {max_bytes}")
                        _check_space(job_dir, cl, max_scratch_bytes, f"download {dest.name}")

                    h256 = hashlib.sha256()
                    hmd5 = hashlib.md5()
                    written = 0
                    with part.open("wb") as fh:
                        for chunk in resp.iter_content(chunk_size=CHUNK_BYTES):
                            if not chunk:
                                continue
                            written += len(chunk)
                            if written > max_bytes:
                                raise OSError(f"Download exceeded cap {max_bytes}")
                            fh.write(chunk)
                            h256.update(chunk)
                            hmd5.update(chunk)

                    if written == 0:
                        raise OSError("Empty download")
                    if cl is not None and not resp.headers.get("Content-Encoding") and written != cl:
                        raise OSError(f"Truncated download: got {written}, expected {cl}")

                    sha256_hex = h256.hexdigest()
                    md5_hex = hmd5.hexdigest()
                    if expected_sha256 and sha256_hex != expected_sha256:
                        raise ValueError("SHA-256 mismatch")
                    if expected_md5 and md5_hex != expected_md5:
                        raise ValueError("MD5 mismatch")

                    part.replace(dest)
                    return {
                        "url": url,
                        "final_url": resp.url,
                        "status": status,
                        "bytes": written,
                        "sha256": sha256_hex,
                        "md5": md5_hex,
                        "md5_verified": bool(expected_md5),
                        "sha256_verified": bool(expected_sha256),
                        "content_type": resp.headers.get("Content-Type"),
                        "etag": resp.headers.get("ETag"),
                        "last_modified": resp.headers.get("Last-Modified"),
                        "attempts": attempt,
                        "elapsed_s": round(time.monotonic() - t0, 3),
                    }
                finally:
                    if resp is not None:
                        resp.close()
            except PermissionError:
                part.unlink(missing_ok=True)
                raise
            except (requests.RequestException, OSError, ValueError) as exc:
                part.unlink(missing_ok=True)
                last_exc = exc
                if isinstance(exc, OSError) and any(
                    k in str(exc).lower() for k in ("too large", "exceeded cap", "scratch budget", "free space")
                ):
                    raise
                if isinstance(exc, requests.HTTPError):
                    code = getattr(exc.response, "status_code", None)
                    if code in (400, 401, 403, 404, 405, 410):
                        raise
                if isinstance(exc, ValueError) and ("mismatch" in str(exc).lower()):
                    if attempt >= max_retries:
                        raise
                    time.sleep(min(2.0**attempt, 10.0))
                    continue
                if attempt >= max_retries:
                    raise
                time.sleep(min(2.0**attempt, 15.0))

    assert last_exc is not None
    raise last_exc


class _RunningStats:
    """Bounded-memory elevation statistics accumulator (strictly submerged pixels)."""

    def __init__(self, sample_cap: int = 200_000) -> None:
        self.total_pixels = 0
        self.valid_pixels = 0
        self.masked_nonneg_pixels = 0
        self.masked_below_min_pixels = 0
        self.masked_nodata_pixels = 0
        self.z_min: float | None = None
        self.z_max: float | None = None
        self._sample_cap = sample_cap
        self._samples: list[np.ndarray] = []
        self._sample_count = 0

    def update(
        self,
        raw_valid_finite: np.ndarray,
        cleaned: np.ndarray,
        raw_values: np.ndarray | None = None,
    ) -> None:
        n = int(cleaned.size)
        self.total_pixels += n
        fin = np.isfinite(cleaned)
        nv = int(fin.sum())
        nr = int(raw_valid_finite.sum())
        self.valid_pixels += nv
        dropped = max(0, nr - nv)
        if dropped and raw_values is not None:
            rv_arr = np.asarray(raw_values, dtype=np.float32)
            dropped_mask = raw_valid_finite & ~fin
            n_nonneg = int((dropped_mask & (rv_arr >= MAX_VALID_ELEV_M)).sum())
            self.masked_nonneg_pixels += n_nonneg
            self.masked_below_min_pixels += max(0, dropped - n_nonneg)
        else:
            self.masked_nonneg_pixels += dropped
        self.masked_nodata_pixels += max(0, n - nr)
        if nv == 0:
            return
        vals = cleaned[fin]
        lo = float(vals.min())
        hi = float(vals.max())
        self.z_min = lo if self.z_min is None or lo < self.z_min else self.z_min
        self.z_max = hi if self.z_max is None or hi > self.z_max else self.z_max
        if self._sample_count < self._sample_cap:
            stride = max(1, nv // 8192)
            take = vals[::stride][: self._sample_cap - self._sample_count].copy()
            self._samples.append(take)
            self._sample_count += int(take.size)

    def summarize(self) -> dict[str, Any]:
        p50: float | None = None
        if self._samples:
            p50 = round(float(np.median(np.concatenate(self._samples))), 4)
        return {
            "total_pixels": self.total_pixels,
            "valid_pixels": self.valid_pixels,
            "masked_nonnegative_pixels": self.masked_nonneg_pixels,
            "masked_below_min_pixels": self.masked_below_min_pixels,
            "masked_land_or_oob_pixels": self.masked_nonneg_pixels + self.masked_below_min_pixels,
            "masked_nodata_pixels": self.masked_nodata_pixels,
            "z_min_m": None if self.z_min is None else round(self.z_min, 4),
            "z_p50_m": p50,
            "z_max_m": None if self.z_max is None else round(self.z_max, 4),
        }


def _clean_submerged(
    arr: np.ndarray,
    *,
    src_nodata: float | None,
    mask_in: np.ndarray | None = None,
    extra_sentinels: tuple[float, ...] = (-99999.0, -9999.0),
) -> tuple[np.ndarray, np.ndarray]:
    """Return (raw_finite_non_nodata_mask, cleaned_float32_submerged)."""
    raw = np.asarray(arr, dtype=np.float32)
    mask = ~np.isfinite(raw)
    if mask_in is not None:
        mask |= mask_in
    if src_nodata is not None and not math.isnan(float(src_nodata)):
        nd = float(src_nodata)
        if abs(nd) > 1e10:
            mask |= np.abs(raw) >= abs(nd) * 0.99
        else:
            mask |= raw == np.float32(nd)
    for sent in extra_sentinels:
        mask |= raw == np.float32(sent)
    mask |= np.abs(raw) >= 1e5
    raw_valid = ~mask
    cleaned = np.where(raw_valid, raw, np.nan).astype(np.float32, copy=False)
    cleaned[(cleaned >= MAX_VALID_ELEV_M) | (cleaned < MIN_VALID_ELEV_M)] = np.nan
    return raw_valid, cleaned


def _horiz_metric_crs(crs_in: Any) -> CRS:
    crs = CRS.from_user_input(crs_in)
    if crs.is_compound and crs.sub_crs_list:
        crs = crs.sub_crs_list[0]
    if not crs.is_projected or not crs.axis_info:
        raise ValueError("CRS must be projected metric")
    if abs(crs.axis_info[0].unit_conversion_factor - 1.0) > 0.001:
        raise ValueError("CRS horizontal unit must be metres")
    return crs


def _gtiff_profile(crs: CRS, transform: Affine, width: int, height: int) -> dict[str, Any]:
    return {
        "driver": "GTiff",
        "width": int(width),
        "height": int(height),
        "count": 1,
        "dtype": "float32",
        "crs": crs,
        "transform": transform,
        "nodata": float("nan"),
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
        "compress": "deflate",
        "zlevel": 1,
        "predictor": 3,
        "sparse_ok": True,
        "BIGTIFF": "IF_SAFER",
    }


def _build_meta(
    job: dict[str, Any],
    out_path: Path,
    *,
    member: str,
    crs: CRS,
    dx: float,
    dy: float,
    width: int,
    height: int,
    vertical_datum: str,
    stats_summary: dict[str, Any],
    source_driver: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build privacy-safe output metadata (zero coordinates or bounds)."""
    epsg = crs.to_epsg()
    crs_label = f"EPSG:{epsg}" if epsg else crs.to_string()
    area_km2 = stats_summary["valid_pixels"] * abs(dx) * abs(dy) * 1e-6
    meta: dict[str, Any] = {
        "path": str(out_path.resolve()),
        "filename": out_path.name,
        "product": str(job["product"]),
        "job_id": str(job["id"]),
        "basin": job.get("basin"),
        "member": member,
        "source_url": job.get("url"),
        "source_driver": source_driver,
        "source_crs": crs_label,
        "source_res": [float(dx), float(dy)],
        "crs": crs_label,
        "crs_is_projected": True,
        "crs_units": "m",
        "reprojected": False,
        "res_m": [round(float(dx), 6), round(float(dy), 6)],
        "shape": [int(height), int(width)],
        "dtype": "float32",
        "count": 1,
        "nodata": "NaN",
        "vertical_sign": "elevation_up_negative_down",
        "negated_from_source": False,
        "vertical_datum": vertical_datum,
        "source_kind": str(job.get("source_kind") or "multibeam"),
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


def _write_tags(
    dst: rasterio.io.DatasetWriter,
    job: dict[str, Any],
    member: str,
    vertical_datum: str,
    stats_summary: dict[str, Any],
    area_km2: float,
    src_crs_str: str = "",
) -> None:
    dst.update_tags(
        product=str(job.get("product", "")),
        job_id=str(job.get("id", "")),
        basin=str(job.get("basin", "")),
        member=str(member),
        source_url=str(job.get("url", "")),
        source_crs=str(src_crs_str or (dst.crs.to_string() if dst.crs else "")),
        reprojected="false",
        negated_from_source="false",
        vertical_sign="elevation_up_negative_down",
        vertical_datum=str(vertical_datum),
        source_kind=str(job.get("source_kind", "")),
        license=str(job.get("license", "")),
        credit=str(job.get("credit", "")),
        valid_pixels=str(stats_summary["valid_pixels"]),
        area_km2_valid=f"{area_km2:.6f}",
        z_min_m="" if stats_summary["z_min_m"] is None else f"{stats_summary['z_min_m']:.4f}",
        z_max_m="" if stats_summary["z_max_m"] is None else f"{stats_summary['z_max_m']:.4f}",
    )
    dst.set_band_description(1, "Submerged elevation (m, negative down)")
    dst.set_band_unit(1, "m")


def _parse_points(job: dict[str, Any]) -> list[tuple[str, float, float]]:
    pts_raw = job.get("points") or []
    out: list[tuple[str, float, float]] = []
    for item in pts_raw:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            raise ValueError("Each point must be [rid, lon, lat]")
        lon = float(item[1])
        lat = float(item[2])
        if not (math.isfinite(lon) and math.isfinite(lat) and -180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            raise ValueError("Invalid point coordinate range")
        out.append((str(item[0]), lon, lat))
    return out


def _merge_boxes(boxes: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    """Iteratively merge overlapping pixel-index rectangles (c0, r0, c1, r1) until pairwise disjoint."""
    cur = list(boxes)
    changed = True
    while changed and len(cur) > 1:
        changed = False
        nxt: list[tuple[int, int, int, int]] = []
        used = [False] * len(cur)
        for i in range(len(cur)):
            if used[i]:
                continue
            a0, b0, a1, b1 = cur[i]
            used[i] = True
            for j in range(i + 1, len(cur)):
                if used[j]:
                    continue
                c0, d0, c1, d1 = cur[j]
                if not (a1 < c0 or c1 < a0 or b1 < d0 or d1 < b0):
                    a0 = min(a0, c0)
                    b0 = min(b0, d0)
                    a1 = max(a1, c1)
                    b1 = max(b1, d1)
                    used[j] = True
                    changed = True
            nxt.append((a0, b0, a1, b1))
        cur = nxt
    cur.sort()
    return cur


def _split_if_oversize(
    boxes: list[tuple[int, int, int, int]],
    max_side: int = 8192,
) -> list[tuple[int, int, int, int]]:
    out: list[tuple[int, int, int, int]] = []
    for c0, r0, c1, r1 in boxes:
        if (c1 - c0) <= max_side and (r1 - r0) <= max_side:
            out.append((c0, r0, c1, r1))
            continue
        for rr in range(r0, r1, max_side):
            for cc in range(c0, c1, max_side):
                out.append((cc, rr, min(c1, cc + max_side), min(r1, rr + max_side)))
    return out


# ---------------------------------------------------------------------------
# Product 1: NL_RWS_BODEMHOOGTE_1M (sparse tiled 1 m float32 GeoTIFF)
# ---------------------------------------------------------------------------


def _iter_rws_geotiff(
    raw_path: Path,
    job: dict[str, Any],
    job_dir: Path,
    *,
    max_scratch_bytes: int,
) -> Iterator[tuple[Path, dict[str, Any]]]:
    """Yield normalized submerged float32 GeoTIFF cluster windows from a sparse RWS 1 m GeoTIFF."""
    points = _parse_points(job)
    vdatum = str(job.get("vertical_datum") or "NAP")

    with rasterio.open(raw_path) as src:
        if src.count < 1:
            return
        crs_src = src.crs or (CRS.from_user_input(job["default_crs"]) if job.get("default_crs") else None)
        if crs_src is None:
            raise ValueError("RWS GeoTIFF missing CRS")
        crs = _horiz_metric_crs(crs_src)
        tf = src.transform
        if tf.b or tf.d or tf.a <= 0 or tf.e >= 0:
            raise ValueError("RWS GeoTIFF must be north-up")
        dx, dy = abs(float(tf.a)), abs(float(tf.e))
        if not (MIN_RES_M <= dx <= MAX_RES_M and abs(dx - dy) <= 0.1):
            raise ValueError(f"Unsupported RWS resolution: {dx}x{dy}")

        windows_to_emit: list[tuple[str, int, int, int, int]] = []

        if points:
            mapper = Transformer.from_crs(4326, crs, always_xy=True)
            pad_c = int(math.ceil(RWS_CLUSTER_PAD_M / dx))
            pad_r = int(math.ceil(RWS_CLUSTER_PAD_M / dy))
            raw_boxes: list[tuple[int, int, int, int]] = []
            for _rid, lon, lat in points:
                x, y = mapper.transform(lon, lat)
                if not (src.bounds.left <= x < src.bounds.right and src.bounds.bottom < y <= src.bounds.top):
                    continue
                r_idx, c_idx = src.index(x, y)
                if not (0 <= r_idx < src.height and 0 <= c_idx < src.width):
                    continue
                # Quick 3x3 check so we never emit empty nodata cluster tiles.
                chk = Window(c_idx - 1, r_idx - 1, 3, 3)
                arr_chk = src.read(1, window=chk, boundless=True, masked=True, out_dtype="float32")
                _, cln_chk = _clean_submerged(arr_chk.data, src_nodata=src.nodata, mask_in=np.ma.getmaskarray(arr_chk))
                if not np.isfinite(cln_chk).any():
                    continue
                c0 = max(0, c_idx - pad_c)
                r0 = max(0, r_idx - pad_r)
                c1 = min(src.width, c_idx + pad_c + 1)
                r1 = min(src.height, r_idx + pad_r + 1)
                raw_boxes.append((c0, r0, c1, r1))

            merged = _split_if_oversize(_merge_boxes(raw_boxes), max_side=8192)
            for idx, (c0, r0, c1, r1) in enumerate(merged):
                windows_to_emit.append((f"cluster_{idx:04d}", c0, r0, c1, r1))
        else:
            # Background streaming mode: skip empty coarse blocks using lowest overview when present.
            ovrs = src.overviews(1)
            active_mask: np.ndarray | None = None
            ovr_scale_r = ovr_scale_c = 1.0
            if ovrs:
                fac = ovrs[-1]
                oh = max(1, src.height // fac)
                ow = max(1, src.width // fac)
                ov = src.read(1, out_shape=(oh, ow), masked=True, out_dtype="float32")
                _, ov_cln = _clean_submerged(ov.data, src_nodata=src.nodata, mask_in=np.ma.getmaskarray(ov))
                active_mask = np.isfinite(ov_cln)
                ovr_scale_r = oh / src.height
                ovr_scale_c = ow / src.width
            bidx = 0
            for r0 in range(0, src.height, RWS_STREAM_TILE):
                r1 = min(src.height, r0 + RWS_STREAM_TILE)
                for c0 in range(0, src.width, RWS_STREAM_TILE):
                    c1 = min(src.width, c0 + RWS_STREAM_TILE)
                    if active_mask is not None:
                        or0 = max(0, int(math.floor(r0 * ovr_scale_r)) - 1)
                        or1 = min(active_mask.shape[0], int(math.ceil(r1 * ovr_scale_r)) + 1)
                        oc0 = max(0, int(math.floor(c0 * ovr_scale_c)) - 1)
                        oc1 = min(active_mask.shape[1], int(math.ceil(c1 * ovr_scale_c)) + 1)
                        if not active_mask[or0:or1, oc0:oc1].any():
                            continue
                    windows_to_emit.append((f"block_{bidx:05d}", c0, r0, c1, r1))
                    bidx += 1

        job_id = str(job["id"])
        for member_label, c0, r0, c1, r1 in windows_to_emit:
            w = c1 - c0
            h = r1 - r0
            if w <= 0 or h <= 0 or w * h > DEFAULT_MAX_CLUSTER_PIXELS:
                continue
            est_bytes = min(w * h * 4, 256 * 1024**2)
            _check_space(job_dir, est_bytes, max_scratch_bytes, f"write {member_label}")
            win_full = Window(c0, r0, w, h)
            win_tf = src.window_transform(win_full)
            out_path = job_dir / f"{job_id}__{member_label}.tif"
            tmp_path = out_path.with_suffix(".tif.tmp")
            tmp_path.unlink(missing_ok=True)
            stats = _RunningStats()
            try:
                with rasterio.open(tmp_path, "w", **_gtiff_profile(crs, win_tf, w, h)) as dst:
                    for sr in range(0, h, RWS_STREAM_TILE):
                        sh = min(RWS_STREAM_TILE, h - sr)
                        for sc in range(0, w, RWS_STREAM_TILE):
                            sw = min(RWS_STREAM_TILE, w - sc)
                            sub_src_win = Window(c0 + sc, r0 + sr, sw, sh)
                            sub_dst_win = Window(sc, sr, sw, sh)
                            arr = src.read(1, window=sub_src_win, masked=True, out_dtype="float32")
                            rv, cln = _clean_submerged(
                                arr.data,
                                src_nodata=src.nodata,
                                mask_in=np.ma.getmaskarray(arr),
                            )
                            stats.update(rv, cln, arr.data)
                            if np.isfinite(cln).any():
                                dst.write(cln, 1, window=sub_dst_win)
                    summary = stats.summarize()
                    if summary["valid_pixels"] == 0:
                        continue
                    area_km2 = summary["valid_pixels"] * dx * dy * 1e-6
                    _write_tags(dst, job, member_label, vdatum, summary, area_km2)
                tmp_path.replace(out_path)
            finally:
                tmp_path.unlink(missing_ok=True)

            if not out_path.is_file():
                continue
            meta = _build_meta(
                job,
                out_path,
                member=member_label,
                crs=crs,
                dx=dx,
                dy=dy,
                width=w,
                height=h,
                vertical_datum=vdatum,
                stats_summary=summary,
                source_driver="GTiff",
            )
            yield out_path, meta


# ---------------------------------------------------------------------------
# Product 2: FR_SHOM_LITTO3D_1M (.7z prepackage of 1 km AAIGrid .asc tiles)
# ---------------------------------------------------------------------------


def _detect_7z_backend() -> str:
    for name in ("7zz", "7z", "bsdtar"):
        if shutil.which(name):
            return name
    if _py7zr is not None:
        return "py7zr"
    raise RuntimeError(
        "No .7z extractor available. Install `p7zip-full` (apt), `libarchive-tools` (apt), "
        "or `py7zr` (pip) in the Modal image to read FR_SHOM_LITTO3D_1M prepackages."
    )


def _is_safe_archive_path(member_path: str) -> bool:
    if not member_path or "\x00" in member_path:
        return False
    if any(ch in member_path for ch in ("*", "?", "[")):
        return False
    norm = member_path.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return False
    parts = norm.split("/")
    return all(p not in {"", ".", ".."} for p in parts)


def _list_7z_members(archive: Path, backend: str) -> list[ArchiveMember]:
    members: list[ArchiveMember] = []
    if backend in ("7zz", "7z"):
        proc = subprocess.run(
            [backend, "l", "-slt", "-ba", str(archive)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"{backend} list failed (rc={proc.returncode})")
        cur: dict[str, str] = {}

        def _flush() -> None:
            if not cur.get("Path"):
                return
            p = cur["Path"].replace("\\", "/")
            sz_s = cur.get("Size", "0").strip()
            sz = int(sz_s) if sz_s.isdigit() else 0
            is_dir = cur.get("Folder", "-") == "+" or p.endswith("/")
            attrs = cur.get("Attributes", "")
            mode_s = cur.get("Mode", "")
            is_sym = ("l" in mode_s[:1]) or ("L" in attrs.upper()) or bool(cur.get("Symbolic Link"))
            members.append(ArchiveMember(p.rstrip("/"), sz, is_dir, is_sym))
            cur.clear()

        for line in proc.stdout.splitlines():
            if not line.strip():
                _flush()
            elif " = " in line:
                k, v = line.split(" = ", 1)
                cur[k.strip()] = v.strip()
        _flush()
        return members

    if backend == "bsdtar":
        proc = subprocess.run(
            ["bsdtar", "-tvf", str(archive)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"bsdtar list failed (rc={proc.returncode})")
        for line in proc.stdout.splitlines():
            m = BSDTAR_LIST_RE.match(line)
            if not m:
                continue
            mode, sz_s, name = m.group(1), m.group(2), m.group(3)
            if " -> " in name and mode.startswith(("l", "h")):
                name = name.split(" -> ", 1)[0]
            members.append(
                ArchiveMember(
                    path=name.rstrip("/"),
                    size=int(sz_s),
                    is_dir=mode.startswith("d"),
                    is_symlink=mode.startswith(("l", "h", "b", "c", "p", "s")),
                )
            )
        return members

    assert _py7zr is not None
    with _py7zr.SevenZipFile(archive, mode="r") as zf:
        for info in zf.list():
            members.append(
                ArchiveMember(
                    path=info.filename.replace("\\", "/").rstrip("/"),
                    size=int(info.uncompressed or 0),
                    is_dir=bool(info.is_directory),
                    is_symlink=bool(getattr(info, "is_symlink", False)),
                )
            )
    return members


def _extract_7z_members(
    archive: Path,
    selected: list[ArchiveMember],
    dest_dir: Path,
    backend: str,
) -> list[tuple[ArchiveMember, Path]]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_root = dest_dir.resolve()
    targets = [m.path for m in selected]
    if not targets:
        return []

    if backend in ("7zz", "7z"):
        proc = subprocess.run(
            [backend, "x", "-y", "-bd", f"-o{dest_root}", str(archive), "--", *targets],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"{backend} extract failed (rc={proc.returncode})")
    elif backend == "bsdtar":
        proc = subprocess.run(
            ["bsdtar", "-xf", str(archive), "-C", str(dest_root), "--no-same-owner", "--", *targets],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"bsdtar extract failed (rc={proc.returncode})")
    else:
        assert _py7zr is not None
        with _py7zr.SevenZipFile(archive, mode="r") as zf:
            zf.extract(path=dest_root, targets=targets)

    out: list[tuple[ArchiveMember, Path]] = []
    for m in selected:
        fp = (dest_root / m.path).resolve()
        if dest_root not in fp.parents or not fp.exists() or fp.is_symlink() or not fp.is_file():
            raise PermissionError("Extracted archive member failed path containment check")
        out.append((m, fp))
    return out


def _parse_shom_crs(member_path: str, default_crs: str | None) -> str:
    up = member_path.upper()
    for tok, epsg in SHOM_CRS_TOKENS:
        if tok in up:
            return epsg
    if default_crs:
        return str(default_crs)
    raise ValueError("Unable to determine CRS for SHOM member")


def _parse_shom_vdatum(member_path: str, default_vdatum: str | None) -> str:
    up = member_path.upper()
    for tok, label in SHOM_VDATUM_TOKENS:
        if tok in up:
            return label
    return str(default_vdatum or "NGF-IGN69")


def _is_shom_1m_asc(member: ArchiveMember) -> bool:
    if member.is_dir:
        return False
    p = member.path
    if not p.lower().endswith(".asc"):
        return False
    if SHOM_EXCLUDE_RE.search(p):
        return False
    return True


def _select_shom_members(
    members: list[ArchiveMember],
    job: dict[str, Any],
    points: list[tuple[str, float, float]],
    receipt: dict[str, Any],
) -> list[ArchiveMember]:
    default_crs = job.get("default_crs")
    extract_all = bool(job.get("extract_all_1km") or job.get("evaluation") or not points)
    proj_cache: dict[str, list[tuple[float, float]]] = {}

    def _proj_pts(epsg_str: str) -> list[tuple[float, float]]:
        if epsg_str not in proj_cache:
            tr = Transformer.from_crs(4326, epsg_str, always_xy=True)
            proj_cache[epsg_str] = [tr.transform(lon, lat) for _rid, lon, lat in points]
        return proj_cache[epsg_str]

    selected: list[ArchiveMember] = []
    for m in members:
        if m.is_dir:
            continue
        if not _is_shom_1m_asc(m):
            continue
        if m.is_symlink or not _is_safe_archive_path(m.path):
            receipt["rejected_members"].append({"member": Path(m.path).name[:80], "reason": "unsafe_path_or_symlink"})
            continue
        if extract_all:
            selected.append(m)
            continue
        # Match 1 km XXXX_YYYY token from filename (top-left km corner in projected CRS).
        # Skip plausible year ranges (e.g. 2018_2021) or out-of-range eastings (> 1400 km).
        fname = Path(m.path).name
        km_pair: tuple[int, int] | None = None
        for tm in SHOM_TILE_KM_RE.finditer(fname):
            xk = int(tm.group(1))
            yk = int(tm.group(2))
            if 1990 <= xk <= 2099 and 1990 <= yk <= 2099:
                continue
            if not (0 <= xk <= 1400):
                continue
            km_pair = (xk, yk)
            break
        if km_pair is None:
            selected.append(m)
            continue
        x0 = km_pair[0] * 1000.0
        y1 = km_pair[1] * 1000.0
        y0 = y1 - 1000.0
        x1 = x0 + 1000.0
        try:
            crs_str = _parse_shom_crs(m.path, default_crs)
            ppts = _proj_pts(crs_str)
        except Exception:
            selected.append(m)
            continue
        # Include ±1 km neighbor tiles so 193x193 m windows near 1 km seams remain complete.
        if any((x0 - 1000.0) <= px <= (x1 + 1000.0) and (y0 - 1000.0) <= py <= (y1 + 1000.0) for px, py in ppts):
            selected.append(m)
        else:
            receipt["skipped_members"].append({"member": fname, "reason": "no_nearby_point"})

    selected.sort(key=lambda m: m.path)
    return selected


def _parse_aaigrid_strict(path: Path) -> tuple[dict[str, float], np.ndarray] | tuple[None, str]:
    """Read and strictly validate an ESRI ASCII grid (returns (header, float32 array) or (None, reason))."""
    with path.open("rb") as fh:
        raw_bytes = fh.read()
    lines = raw_bytes.splitlines()
    if len(lines) < 7:
        return None, "too_few_lines"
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
                    return None, f"bad_header_{key}"
                body_start = i + 1
                continue
        break
    if not {"ncols", "nrows", "cellsize"}.issubset(hdr):
        return None, "missing_header_keys"
    if not (("xllcorner" in hdr or "xllcenter" in hdr) and ("yllcorner" in hdr or "yllcenter" in hdr)):
        return None, "missing_origin_keys"
    ncols = int(round(hdr["ncols"]))
    nrows = int(round(hdr["nrows"]))
    cell = float(hdr["cellsize"])
    if ncols <= 0 or nrows <= 0 or ncols * nrows > 25_000_000 or cell <= 0:
        return None, f"invalid_dims_{ncols}x{nrows}_{cell}"
    if not (MIN_RES_M <= cell <= MAX_RES_M):
        return None, f"resolution_out_of_range_{cell}m"
    body = [ln for ln in lines[body_start:] if ln.strip()]
    if len(body) != nrows:
        return None, f"row_count_mismatch_{len(body)}_vs_{nrows}"
    for r_idx, ln in enumerate(body):
        if len(ln.split()) != ncols:
            return None, f"col_count_mismatch_row_{r_idx}"
    arr = np.fromstring(b" ".join(body).decode("ascii", "strict"), dtype=np.float32, sep=" ")
    if arr.size != nrows * ncols:
        return None, f"token_parse_mismatch_{arr.size}_vs_{nrows * ncols}"
    arr = arr.reshape((nrows, ncols))
    xll = hdr["xllcorner"] if "xllcorner" in hdr else hdr["xllcenter"] - 0.5 * cell
    yll = hdr["yllcorner"] if "yllcorner" in hdr else hdr["yllcenter"] - 0.5 * cell
    nd = float(hdr.get("nodata_value", -99999.0))
    return {"ncols": float(ncols), "nrows": float(nrows), "xll": xll, "yll": yll, "cell": cell, "nodata": nd}, arr


def _write_single_or_mosaic(
    items: list[tuple[str, dict[str, float], np.ndarray]],
    crs_str: str,
    vdatum: str,
    cell: float,
    job: dict[str, Any],
    job_dir: Path,
    group_idx: int,
    max_scratch_bytes: int,
) -> list[tuple[Path, dict[str, Any]]]:
    """Mosaic aligned AAIGrid tiles into one GeoTIFF (splitting unaligned lattices cleanly)."""
    crs = _horiz_metric_crs(crs_str)
    # Partition by subpixel lattice phase relative to cell size.
    lattices: list[list[tuple[str, dict[str, float], np.ndarray]]] = []
    for item in items:
        _, hdr, _ = item
        placed = False
        for grp in lattices:
            ref = grp[0][1]
            ox = (hdr["xll"] - ref["xll"]) / cell
            oy = (hdr["yll"] - ref["yll"]) / cell
            if abs(ox - round(ox)) < 1e-3 and abs(oy - round(oy)) < 1e-3:
                grp.append(item)
                placed = True
                break
        if not placed:
            lattices.append([item])

    outputs: list[tuple[Path, dict[str, Any]]] = []
    job_id = str(job["id"])
    epsg_tag = _safe_name(crs_str)

    for lat_idx, grp in enumerate(lattices):
        xmin = min(h["xll"] for _, h, _ in grp)
        ymin = min(h["yll"] for _, h, _ in grp)
        xmax = max(h["xll"] + int(round(h["ncols"])) * cell for _, h, _ in grp)
        ymax = max(h["yll"] + int(round(h["nrows"])) * cell for _, h, _ in grp)
        width = int(round((xmax - xmin) / cell))
        height = int(round((ymax - ymin) / cell))
        if width <= 0 or height <= 0 or width * height > 36_000_000:
            # Oversized sparse span (>6000x6000): emit individually instead of a giant canvas.
            for sub_i, (fname, hdr, arr) in enumerate(grp):
                w = int(round(hdr["ncols"]))
                h = int(round(hdr["nrows"]))
                tf = from_origin(hdr["xll"], hdr["yll"] + h * cell, cell, cell)
                rv, cln = _clean_submerged(arr, src_nodata=hdr["nodata"])
                stats = _RunningStats()
                stats.update(rv, cln, arr)
                summary = stats.summarize()
                if summary["valid_pixels"] == 0:
                    continue
                label = f"{epsg_tag}_g{group_idx}_s{sub_i}"
                out_path = job_dir / f"{job_id}__{label}.tif"
                tmp_path = out_path.with_suffix(".tif.tmp")
                _check_space(job_dir, w * h * 4, max_scratch_bytes, label)
                try:
                    with rasterio.open(tmp_path, "w", **_gtiff_profile(crs, tf, w, h)) as dst:
                        dst.write(cln, 1)
                        _write_tags(dst, job, fname, vdatum, summary, summary["valid_pixels"] * cell * cell * 1e-6)
                    tmp_path.replace(out_path)
                finally:
                    tmp_path.unlink(missing_ok=True)
                outputs.append(
                    (
                        out_path,
                        _build_meta(
                            job,
                            out_path,
                            member=fname,
                            crs=crs,
                            dx=cell,
                            dy=cell,
                            width=w,
                            height=h,
                            vertical_datum=vdatum,
                            stats_summary=summary,
                            source_driver="AAIGrid",
                            extra={"n_source_tiles": 1},
                        ),
                    )
                )
            continue

        canvas = np.full((height, width), np.nan, dtype=np.float32)
        raw_mask = np.zeros((height, width), dtype=bool)
        below_min_mask = np.zeros((height, width), dtype=bool)
        for _fname, hdr, arr in grp:
            w = int(round(hdr["ncols"]))
            h = int(round(hdr["nrows"]))
            c_off = int(round((hdr["xll"] - xmin) / cell))
            top_y = hdr["yll"] + h * cell
            r_off = int(round((ymax - top_y) / cell))
            rv, cln = _clean_submerged(arr, src_nodata=hdr["nodata"])
            raw_mask[r_off : r_off + h, c_off : c_off + w] |= rv
            sub_fin = np.isfinite(cln)
            if sub_fin.any():
                target = canvas[r_off : r_off + h, c_off : c_off + w]
                target[sub_fin] = cln[sub_fin]
                below_min_mask[r_off : r_off + h, c_off : c_off + w][sub_fin] = False
            sub_low = rv & ~sub_fin & (arr < MIN_VALID_ELEV_M)
            if sub_low.any():
                below_min_mask[r_off : r_off + h, c_off : c_off + w] |= sub_low

        stats = _RunningStats()
        stats.update(raw_mask, canvas)
        n_low = int((raw_mask & ~np.isfinite(canvas) & below_min_mask).sum())
        if n_low:
            stats.masked_below_min_pixels += n_low
            stats.masked_nonneg_pixels = max(0, stats.masked_nonneg_pixels - n_low)
        summary = stats.summarize()
        if summary["valid_pixels"] == 0:
            continue

        tf = from_origin(xmin, ymax, cell, cell)
        label = f"mosaic_{epsg_tag}_{group_idx}_{lat_idx}"
        out_path = job_dir / f"{job_id}__{label}.tif"
        tmp_path = out_path.with_suffix(".tif.tmp")
        _check_space(job_dir, min(width * height * 4, 256 * 1024**2), max_scratch_bytes, label)
        try:
            with rasterio.open(tmp_path, "w", **_gtiff_profile(crs, tf, width, height)) as dst:
                dst.write(canvas, 1)
                _write_tags(dst, job, label, vdatum, summary, summary["valid_pixels"] * cell * cell * 1e-6)
            tmp_path.replace(out_path)
        finally:
            tmp_path.unlink(missing_ok=True)
        outputs.append(
            (
                out_path,
                _build_meta(
                    job,
                    out_path,
                    member=label,
                    crs=crs,
                    dx=cell,
                    dy=cell,
                    width=width,
                    height=height,
                    vertical_datum=vdatum,
                    stats_summary=summary,
                    source_driver="AAIGrid",
                    extra={"n_source_tiles": len(grp)},
                ),
            )
        )
    return outputs


def _prepare_shom_7z(
    archive: Path,
    job: dict[str, Any],
    job_dir: Path,
    *,
    max_scratch_bytes: int,
    receipt: dict[str, Any],
    remove_archive_after_extract: bool,
) -> list[tuple[Path, dict[str, Any]]]:
    backend = _detect_7z_backend()
    receipt["archive_backend"] = backend
    members = _list_7z_members(archive, backend)
    receipt["archive_member_count"] = len(members)
    points = _parse_points(job)
    selected = _select_shom_members(members, job, points, receipt)
    receipt["archive_selected_count"] = len(selected)
    if not selected:
        if remove_archive_after_extract:
            archive.unlink(missing_ok=True)
        return []

    total_uncomp = sum(m.size for m in selected)
    if total_uncomp > DEFAULT_MAX_ASC_EXTRACT_BYTES:
        raise OSError(f"Selected uncompressed .asc size {total_uncomp} exceeds cap {DEFAULT_MAX_ASC_EXTRACT_BYTES}")
    _check_space(job_dir, total_uncomp + 64 * 1024**2, max_scratch_bytes, "extract shom .7z")

    ext_dir = job_dir / "_ext"
    try:
        extracted = _extract_7z_members(archive, selected, ext_dir, backend)
        if remove_archive_after_extract:
            archive.unlink(missing_ok=True)

        grouped: dict[tuple[str, float, str], list[tuple[str, dict[str, float], np.ndarray]]] = defaultdict(list)
        default_crs = job.get("default_crs")
        default_vdatum = job.get("vertical_datum")
        for member, fp in extracted:
            fname = Path(member.path).name
            try:
                parsed = _parse_aaigrid_strict(fp)
            except UnicodeDecodeError:
                parsed = (None, "non_ascii_body")
            finally:
                fp.unlink(missing_ok=True)
            if parsed[0] is None:
                reason = str(parsed[1])
                if reason.startswith("resolution_out_of_range"):
                    receipt["skipped_members"].append({"member": fname, "reason": reason})
                else:
                    receipt["rejected_members"].append({"member": fname, "reason": reason})
                continue
            hdr, arr = parsed
            crs_str = _parse_shom_crs(member.path, default_crs)
            vdatum = _parse_shom_vdatum(member.path, default_vdatum)
            grouped[(crs_str, round(hdr["cell"], 4), vdatum)].append((fname, hdr, arr))

        outputs: list[tuple[Path, dict[str, Any]]] = []
        for g_idx, ((crs_str, cell, vdatum), items) in enumerate(sorted(grouped.items())):
            outputs.extend(
                _write_single_or_mosaic(items, crs_str, vdatum, cell, job, job_dir, g_idx, max_scratch_bytes)
            )
        return outputs
    finally:
        _rmtree_force(ext_dir)


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------


def iter_rasters(
    job: dict[str, Any],
    scratch: str | os.PathLike[str],
    *,
    receipt_dir: str | os.PathLike[str] | None = None,
    receipt_out: dict[str, Any] | None = None,
    return_meta: bool = False,
    max_scratch_bytes: int = DEFAULT_MAX_SCRATCH_BYTES,
    cleanup_yielded: bool = True,
    keep_raw: bool = False,
    max_retries: int = 2,
    timeout: tuple[float, float] | float = (12.0, 65.0),
    threads: int | None = None,
) -> Iterator[Any]:
    """Download/open `job`, normalize into projected metric submerged float32 GeoTIFF(s), and yield.

    Compatible with `pipeline.cloud.sea.external`:
        iter_rasters(job, str(tmp), return_meta=True, receipt_out=receipt,
                     threads=1, timeout=(12.0, 65.0), max_retries=2)
    """
    job_id = _validate_job_id(job.get("id"))
    product = str(job.get("product") or "").strip().upper()
    url = str(job.get("url") or "").strip()
    if not url:
        raise ValueError("job must contain non-empty 'url'")
    parsed = _check_url_allowed(url)
    if product not in SUPPORTED_PRODUCTS:
        raise ValueError(f"Unsupported extra_survey_v2 product: {product!r}")
    timeout_pair = _normalize_timeout(timeout)

    n_threads = threads if threads is not None else int(os.environ.get("GDAL_NUM_THREADS") or 1)
    n_threads = max(1, min(8, int(n_threads)))

    job_dir = Path(scratch).resolve() / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.monotonic()

    receipt: dict[str, Any] = {
        "schema": "wreck_atlas.extra_survey_v2.receipt.v1",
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
        "GDAL_CACHEMAX": 128,
        "GDAL_NUM_THREADS": str(n_threads),
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "GDAL_PAM_ENABLED": "NO",
        "PROJ_NETWORK": os.environ.get("PROJ_NETWORK", "OFF"),
    }

    try:
        expected_sha256 = _parse_hex_digest(job.get("sha256"), 64)
        expected_md5 = _parse_hex_digest(job.get("md5"), 32)
        if expected_md5 is None and isinstance(job.get("checksum"), str) and job["checksum"].lower().startswith("md5:"):
            expected_md5 = _parse_hex_digest(job["checksum"], 32)
        if expected_sha256 is None and isinstance(job.get("checksum"), str) and not job["checksum"].lower().startswith("md5:"):
            expected_sha256 = _parse_hex_digest(job["checksum"], 64)

        is_7z_product = product == "FR_SHOM_LITTO3D_1M"
        if parsed.scheme == "file":
            local_path = Path(unquote(parsed.path)).resolve()
            if not local_path.is_file():
                raise FileNotFoundError("Local raster not found")
            sha256_hex, md5_hex = _hash_file(local_path)
            if expected_sha256 and sha256_hex != expected_sha256:
                raise ValueError("SHA-256 mismatch")
            if expected_md5 and md5_hex != expected_md5:
                raise ValueError("MD5 mismatch")
            receipt["downloads"].append(
                {
                    "url": url,
                    "bytes": int(local_path.stat().st_size),
                    "sha256": sha256_hex,
                    "md5": md5_hex,
                    "md5_verified": bool(expected_md5),
                    "sha256_verified": bool(expected_sha256),
                    "attempts": 1,
                    "elapsed_s": 0.0,
                }
            )
            raw_path = local_path
        else:
            ext = ".7z" if is_7z_product else ".tif"
            raw_downloaded = job_dir / f"raw{ext}"
            cap = min(
                int(max_scratch_bytes * (0.48 if is_7z_product else 0.55)),
                DEFAULT_MAX_7Z_BYTES if is_7z_product else DEFAULT_MAX_TIF_BYTES,
            )
            dl = _download_file(
                url,
                raw_downloaded,
                job_dir,
                max_bytes=cap,
                max_scratch_bytes=max_scratch_bytes,
                max_retries=max_retries,
                timeout=timeout_pair,
                expected_sha256=expected_sha256,
                expected_md5=expected_md5,
            )
            receipt["downloads"].append(dl)
            raw_path = raw_downloaded

        with rasterio.Env(**env_opts):
            if product == "NL_RWS_BODEMHOOGTE_1M":
                for out_path, meta in _iter_rws_geotiff(
                    raw_path, job, job_dir, max_scratch_bytes=max_scratch_bytes
                ):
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
                remove_early = raw_downloaded is not None and not keep_raw
                outputs = _prepare_shom_7z(
                    raw_path,
                    job,
                    job_dir,
                    max_scratch_bytes=max_scratch_bytes,
                    receipt=receipt,
                    remove_archive_after_extract=remove_early,
                )
                if remove_early:
                    raw_downloaded = None
                for out_path, meta in outputs:
                    receipt["rasters"].append(meta)
                    sidecar = Path(str(out_path) + ".meta.json")
                    _atomic_json(sidecar, meta)
                    try:
                        yield (str(out_path.resolve()), meta) if return_meta else str(out_path.resolve())
                    finally:
                        if cleanup_yielded:
                            out_path.unlink(missing_ok=True)
                            sidecar.unlink(missing_ok=True)

        receipt["status"] = "ok" if receipt["rasters"] else "empty_submerged"
    except BaseException as exc:
        receipt["status"] = "error"
        receipt["error"] = f"{type(exc).__name__}: {str(exc).splitlines()[0][:180]}"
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
            _rmtree_force(job_dir)


@contextmanager
def prepare_job(job: dict[str, Any], scratch: str | os.PathLike[str], **kwargs: Any) -> Iterator[tuple[list[tuple[str, dict[str, Any]]], dict[str, Any]]]:
    """Context manager retaining all normalized rasters for `job` until exit."""
    receipt: dict[str, Any] = {}
    items = list(
        iter_rasters(job, scratch, cleanup_yielded=False, return_meta=True, receipt_out=receipt, **kwargs)
    )
    job_dir = Path(scratch).resolve() / _validate_job_id(job["id"])
    try:
        yield items, receipt
    finally:
        _rmtree_force(job_dir)
