"""Shared helpers for isolated extra_na acquisition, hashing, provenance, and safety checks."""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

RAW_ROOT = Path("data/raw/extra_na")
MAX_BYTES = 1024 * 1024 * 1024  # 1 GiB strict ceiling
USER_AGENT = (
    "WreckAtlas/0.1 (historical data research; open-license verification; "
    "github.com/aleetreny/wreck-atlas)"
)

# Never send an HTTP request to prohibited/copyleft-secondary hosts.
FORBIDDEN_HOST_RE = re.compile(
    r"(?:^|\.)(?:wrecksite\.eu|uboat\.net|uboats\.net|uboatwaffe\.net|"
    r"gmwd|wikipedia\.org|wikimedia\.org|maritimefindings\.com)$",
    re.I,
)

# Text-level provenance screen aligned with pipeline/historical_check/acquire_rulet.py.
PROHIBITED_TEXT_RE = re.compile(
    r"wrecksite(?:\.eu)?|uboat(?:\.net|s\.net|waffe(?:\.net)?)?|gmwd|"
    r"wikipedia(?:\.org)?|wikimedia(?:\.org)?",
    re.I,
)

# Detects explicit geographic coordinates (DMS, DDM, or labeled decimal degrees) for audits.
COORD_RE = re.compile(
    r"(?:"
    r"\b\d{1,3}\s*[°º]\s*\d{1,2}(?:\.\d+)?\s*['′’]?\s*(?:\d{1,2}(?:\.\d+)?\s*[\"″”]?)?\s*[NSEW]\b"
    r"|[NSEW]\s*\d{1,3}\s*[°º]\s*\d{1,2}(?:\.\d+)?\s*['′’]?"
    r"|\b(?:lat(?:itude)?|lon(?:gitude)?|long)\s*[:.=]?\s*-?\d{1,3}\.\d{3,}\b"
    r"|\b\d{1,3}\.\d{3,}\s*°?\s*[NSEW]\b"
    r"|\(\s*-?\d{1,2}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}\s*\)"
    r")",
    re.I,
)

SOFT_404_RE = re.compile(
    r"page not found|information you requested was not found|"
    r"requested page could not be found|404\s*[-–—]\s*not found",
    re.I,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def dir_bytes(root: Path = RAW_ROOT) -> int:
    if not root.exists():
        return 0
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def clean_ws(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def scan_prohibited(text: str) -> list[str]:
    return sorted({m.lower() for m in PROHIBITED_TEXT_RE.findall(text or "")})


def check_url_allowed(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {url}")
    host = (parsed.hostname or "").lower()
    if FORBIDDEN_HOST_RE.search(host):
        raise ValueError(f"Forbidden host refused: {url}")


def make_session() -> requests.Session:
    sess = requests.Session()
    sess.headers.update({"User-Agent": USER_AGENT})
    retry = Retry(
        total=3,
        backoff_factor=1.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "HEAD"),
    )
    adapter = HTTPAdapter(max_retries=retry)
    sess.mount("https://", adapter)
    sess.mount("http://", adapter)
    return sess


def fetch_to_memory(
    sess: requests.Session,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: tuple[int, int] = (15, 120),
    pause: float = 0.0,
) -> requests.Response:
    check_url_allowed(url)
    if pause > 0:
        time.sleep(pause)
    resp = sess.get(url, params=params, timeout=timeout, allow_redirects=True)
    check_url_allowed(resp.url)
    return resp


def save_with_receipt(
    dest: Path,
    data: bytes,
    *,
    source: str,
    url: str,
    final_url: str,
    http_status: int,
    content_type: str | None,
    last_modified: str | None,
    etag: str | None,
    license_id: str,
    license_url: str,
    role: str = "data",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    existing_size = dest.stat().st_size if dest.is_file() else 0
    projected = dir_bytes() - existing_size + len(data)
    if projected > MAX_BYTES:
        raise RuntimeError(
            f"1 GiB budget exceeded: projected={projected} bytes > {MAX_BYTES} for {dest}"
        )
    digest = sha256_bytes(data)
    atomic_write(dest, data)
    meta: dict[str, Any] = {
        "source": source,
        "role": role,
        "local_path": str(dest),
        "url": url,
        "final_url": final_url,
        "http_status": http_status,
        "retrieved_utc": utc_now(),
        "bytes": len(data),
        "sha256": digest,
        "content_type": content_type,
        "last_modified": last_modified,
        "etag": etag,
        "license_id": license_id,
        "license_url": license_url,
    }
    if extra:
        meta.update(extra)
    meta_path = dest.with_name(dest.name + ".meta.json")
    atomic_write(
        meta_path, (json.dumps(meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )
    return meta


def download_cached(
    sess: requests.Session,
    dest: Path,
    url: str,
    *,
    source: str,
    license_id: str,
    license_url: str,
    role: str = "data",
    params: dict[str, Any] | None = None,
    pause: float = 0.0,
    expect_pdf: bool = False,
    expect_json: bool = False,
    expect_zip: bool = False,
    timeout: tuple[int, int] = (15, 180),
) -> dict[str, Any]:
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if sha256_file(dest) != meta.get("sha256"):
            raise ValueError(f"Cached SHA-256 mismatch for {dest}")
        return meta

    resp = fetch_to_memory(sess, url, params=params, timeout=timeout, pause=pause)
    resp.raise_for_status()
    data = resp.content
    if expect_pdf and not data.startswith(b"%PDF"):
        raise ValueError(f"Expected PDF from {url}, got {resp.headers.get('Content-Type')}")
    if expect_zip and not data.startswith(b"PK\x03\x04"):
        raise ValueError(f"Expected ZIP/XLSX from {url}")
    if expect_json:
        obj = json.loads(data.decode("utf-8"))
        if isinstance(obj, dict) and "error" in obj:
            raise ValueError(f"JSON API error from {url}: {str(obj['error'])[:200]}")

    req_url = requests.Request("GET", url, params=params).prepare().url or url
    return save_with_receipt(
        dest,
        data,
        source=source,
        url=req_url,
        final_url=resp.url,
        http_status=resp.status_code,
        content_type=resp.headers.get("Content-Type"),
        last_modified=resp.headers.get("Last-Modified"),
        etag=resp.headers.get("ETag"),
        license_id=license_id,
        license_url=license_url,
        role=role,
    )
