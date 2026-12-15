"""Shared utilities for reproducible regional catalog acquisition and normalization."""

from __future__ import annotations

import hashlib
import json
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "regional"
INTERIM_DIR = ROOT / "data" / "interim" / "regional"
AGENT = "WreckAtlas/0.1 (historical maritime data research; github.com/aleetreny/wreck-atlas)"

# Only these canonical license families qualify for core_ok=True when verified with live evidence.
CORE_OK_LICENSE_FAMILIES = frozenset(
    {
        "CC0 1.0",
        "Public Domain",
        "Public Domain Mark 1.0",
        "CC BY 4.0",
        "CC BY 3.0",
        "CC BY 3.0 Australia",
        "CC BY",
        "Open Government Licence v3.0",
        "Open Government Licence - Canada",
        "Open Government Licence - Nova Scotia",
    }
)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def atomic_write_json(path: Path, obj: Any) -> None:
    atomic_write_bytes(
        path,
        json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8"),
    )


def build_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": AGENT})
    return s


def fetch_cached(
    dest: Path,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
    expect_json: bool = False,
    expect_zip: bool = False,
    pause: float = 0.0,
    timeout: tuple[int, int] = (15, 180),
    retries: int = 4,
    session: requests.Session | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Download URL atomically with SHA-256 .meta.json sidecar cache."""
    side = Path(str(dest) + ".meta.json")
    req_url = requests.Request("GET", url, params=params).prepare().url
    assert req_url is not None

    if dest.exists() and side.exists():
        meta = json.loads(side.read_text("utf-8"))
        if meta.get("url") == req_url and meta.get("sha256") == sha256_file(dest):
            return dest, meta

    sess = session or build_session()
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        if pause:
            time.sleep(pause)
        try:
            r = sess.get(req_url, headers=extra_headers, timeout=timeout, stream=True)
            r.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".part")
            h = hashlib.sha256()
            nbytes = 0
            head = b""
            with tmp.open("wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 18):
                    if not chunk:
                        continue
                    if len(head) < 1024:
                        head += chunk[: 1024 - len(head)]
                    f.write(chunk)
                    h.update(chunk)
                    nbytes += len(chunk)
            r.close()
            if nbytes == 0:
                tmp.unlink(missing_ok=True)
                raise ValueError("Empty response body")
            if expect_json:
                raw_text = tmp.read_text("utf-8")
                obj = json.loads(raw_text)
                if isinstance(obj, dict) and "error" in obj:
                    tmp.unlink(missing_ok=True)
                    raise ValueError(f"API error: {str(obj['error'])[:250]}")
            elif expect_zip:
                if not zipfile.is_zipfile(tmp):
                    tmp.unlink(missing_ok=True)
                    raise ValueError(f"Not a valid ZIP archive (head={head[:120]!r})")
            elif b"<html" in head[:400].lower() and not dest.suffix.lower() in (
                ".html",
                ".htm",
            ):
                tmp.unlink(missing_ok=True)
                raise ValueError(f"Unexpected HTML response (head={head[:160]!r})")

            tmp.replace(dest)
            meta = {
                "url": req_url,
                "final_url": r.url.split("?", 1)[0],
                "sha256": h.hexdigest(),
                "bytes": nbytes,
                "content_type": r.headers.get("Content-Type"),
                "last_modified": r.headers.get("Last-Modified"),
                "etag": r.headers.get("ETag"),
                "fetched_at": now_utc(),
                "attempts": attempt,
            }
            atomic_write_json(side, meta)
            return dest, meta
        except Exception as exc:
            last_err = exc
            if attempt == retries:
                raise
            wait = min(30, 3**attempt)
            print(
                f"  [RETRY {attempt}/{retries}] {dest.name}: {str(exc)[:180]} (sleep {wait}s)",
                flush=True,
            )
            time.sleep(wait)
    assert last_err is not None
    raise last_err


def fetch_arcgis_layer(
    out_dir: Path,
    layer_url: str,
    *,
    where: str = "1=1",
    out_sr: int = 4326,
    batch_size: int = 500,
    pause: float = 0.15,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Download every feature of an ArcGIS FeatureServer/MapServer layer with completeness check."""
    sess = session or build_session()
    out_dir.mkdir(parents=True, exist_ok=True)

    meta_path, _ = fetch_cached(
        out_dir / "layer_meta.json",
        layer_url,
        params={"f": "json"},
        expect_json=True,
        session=sess,
    )
    layer_meta = json.loads(meta_path.read_text("utf-8"))

    # Fetch objectIds (with fallback to offset pagination if returnIdsOnly is unsupported)
    ids_path, _ = fetch_cached(
        out_dir / "object_ids.json",
        f"{layer_url}/query",
        params={"where": where, "returnIdsOnly": "true", "f": "json"},
        expect_json=True,
        session=sess,
    )
    ids_obj = json.loads(ids_path.read_text("utf-8"))
    oid_field = ids_obj.get("objectIdFieldName") or "OBJECTID"
    all_ids = sorted(set(ids_obj.get("objectIds") or []))

    count_path, _ = fetch_cached(
        out_dir / "count.json",
        f"{layer_url}/query",
        params={"where": where, "returnCountOnly": "true", "f": "json"},
        expect_json=True,
        session=sess,
    )
    expected_count = json.loads(count_path.read_text("utf-8")).get("count")

    # Respect server maxRecordCount; keep objectIds URLs safely under 2 KB
    srv_max = layer_meta.get("maxRecordCount") or batch_size
    use_range_where = where.strip() == "1=1"
    if use_range_where:
        step = max(50, min(batch_size, int(srv_max)))
    else:
        step = max(50, min(120, batch_size, int(srv_max)))

    seen_ids: list[Any] = []
    batch_files: list[dict[str, Any]] = []

    if all_ids:
        for i in range(0, len(all_ids), step):
            chunk = all_ids[i : i + step]
            bpath = out_dir / f"batch_{i:06d}.json"
            if use_range_where:
                q_params = {
                    "where": f"{oid_field} >= {chunk[0]} AND {oid_field} <= {chunk[-1]}",
                    "outFields": "*",
                    "outSR": str(out_sr),
                    "returnGeometry": "true",
                    "f": "json",
                }
            else:
                q_params = {
                    "objectIds": ",".join(str(x) for x in chunk),
                    "outFields": "*",
                    "outSR": str(out_sr),
                    "returnGeometry": "true",
                    "f": "json",
                }
            _, bmeta = fetch_cached(
                bpath,
                f"{layer_url}/query",
                params=q_params,
                expect_json=True,
                pause=pause,
                session=sess,
            )
            bdata = json.loads(bpath.read_text("utf-8"))
            feats = bdata.get("features") or []
            for ft in feats:
                attrs = ft.get("attributes") or {}
                oid = attrs.get(oid_field)
                if oid is None:
                    # case-insensitive lookup
                    for k, v in attrs.items():
                        if k.lower() == oid_field.lower():
                            oid = v
                            break
                seen_ids.append(oid)
            batch_files.append(
                {
                    "file": bpath.name,
                    "sha256": bmeta["sha256"],
                    "bytes": bmeta["bytes"],
                    "features": len(feats),
                }
            )
        if len(seen_ids) != len(all_ids):
            raise ValueError(
                f"Incomplete ArcGIS fetch for {layer_url}: got {len(seen_ids)}/{len(all_ids)} features"
            )
    elif expected_count and expected_count > 0:
        # Fallback to resultOffset pagination
        offset = 0
        while offset < expected_count:
            bpath = out_dir / f"batch_{offset:06d}.json"
            _, bmeta = fetch_cached(
                bpath,
                f"{layer_url}/query",
                params={
                    "where": where,
                    "outFields": "*",
                    "outSR": str(out_sr),
                    "returnGeometry": "true",
                    "resultOffset": str(offset),
                    "resultRecordCount": str(step),
                    "f": "json",
                },
                expect_json=True,
                pause=pause,
                session=sess,
            )
            bdata = json.loads(bpath.read_text("utf-8"))
            feats = bdata.get("features") or []
            seen_ids.extend(range(offset, offset + len(feats)))
            batch_files.append(
                {
                    "file": bpath.name,
                    "sha256": bmeta["sha256"],
                    "bytes": bmeta["bytes"],
                    "features": len(feats),
                }
            )
            if not feats:
                break
            offset += len(feats)

    summary = {
        "layer_url": layer_url,
        "where": where,
        "oid_field": oid_field,
        "expected_count": expected_count,
        "downloaded_count": len(seen_ids),
        "batches": batch_files,
        "fetched_at": now_utc(),
    }
    atomic_write_json(out_dir / "fetch_summary.json", summary)
    return summary


def fetch_wfs_geojson(
    out_dir: Path,
    wfs_url: str,
    type_name: str,
    *,
    cql_filter: str | None = None,
    srs_name: str = "EPSG:4326",
    page_size: int = 5000,
    pause: float = 0.2,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Download a WFS 2.0.0 layer as paginated GeoJSON with exact numberMatched verification."""
    sess = session or build_session()
    out_dir.mkdir(parents=True, exist_ok=True)

    hits_params: dict[str, Any] = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": type_name,
        "resultType": "hits",
    }
    if cql_filter:
        hits_params["CQL_FILTER"] = cql_filter

    hits_path, _ = fetch_cached(
        out_dir / "hits.xml", wfs_url, params=hits_params, session=sess
    )
    hits_xml = hits_path.read_text("utf-8", errors="ignore")
    m = re.search(r'numberMatched="(\d+)"', hits_xml)
    expected = int(m.group(1)) if m else None

    start = 0
    total = 0
    seen_fids: set[str] = set()
    pages: list[dict[str, Any]] = []

    while True:
        params: dict[str, Any] = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": type_name,
            "outputFormat": "application/json",
            "srsName": srs_name,
            "count": str(page_size),
            "startIndex": str(start),
        }
        if cql_filter:
            params["CQL_FILTER"] = cql_filter

        ppath = out_dir / f"page_{start:06d}.geojson"
        _, pmeta = fetch_cached(
            ppath,
            wfs_url,
            params=params,
            expect_json=True,
            pause=pause,
            session=sess,
        )
        obj = json.loads(ppath.read_text("utf-8"))
        feats = obj.get("features") or []
        if expected is None and obj.get("numberMatched") is not None:
            try:
                expected = int(obj["numberMatched"])
            except (TypeError, ValueError):
                pass
        for idx, ft in enumerate(feats):
            fid = str(ft.get("id") or f"{start}_{idx}")
            seen_fids.add(fid)
        pages.append(
            {
                "file": ppath.name,
                "sha256": pmeta["sha256"],
                "bytes": pmeta["bytes"],
                "features": len(feats),
            }
        )
        total += len(feats)
        if not feats or len(feats) < page_size:
            break
        if expected is not None and total >= expected:
            break
        start += len(feats)

    if expected is not None and total != expected:
        raise ValueError(
            f"Incomplete WFS fetch for {type_name}: got {total}/{expected}"
        )

    summary = {
        "wfs_url": wfs_url,
        "type_name": type_name,
        "cql_filter": cql_filter,
        "expected_count": expected,
        "downloaded_count": total,
        "unique_fids": len(seen_fids),
        "pages": pages,
        "fetched_at": now_utc(),
    }
    atomic_write_json(out_dir / "fetch_summary.json", summary)
    return summary


def clean_str(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("null", "none", "nan", "n/a", "na", "unknown", "-"):
        return None
    s = re.sub(r"\s+", " ", s)
    return s


def parse_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if val != val:  # NaN
            return None
        return float(val)
    s = str(val).strip()
    if not s:
        return None
    m = re.search(r"-?\d+(?:[.,]\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", "."))
    except ValueError:
        return None


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, int):
        return val if 1 <= val <= 2026 else None
    if isinstance(val, float):
        if val != val:
            return None
        iv = int(val)
        return iv if 1 <= iv <= 2026 else None
    s = str(val).strip()
    if not s:
        return None
    # Match 4-digit year 1000..2026 first
    m = re.search(r"\b(1\d{3}|20[0-2]\d)\b", s)
    if m:
        yr = int(m.group(1))
        if 1000 <= yr <= 2026:
            return yr
    return None


def valid_lat_lon(lat: Any, lon: Any) -> tuple[float | None, float | None]:
    la = parse_float(lat)
    lo = parse_float(lon)
    if la is None or lo is None:
        return None, None
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        return None, None
    if abs(la) < 1e-6 and abs(lo) < 1e-6:
        return None, None
    return round(la, 6), round(lo, 6)
