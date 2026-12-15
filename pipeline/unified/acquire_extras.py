"""Polite, license-isolated acquisition of compatible extras from EXCLUDED_SOURCES review.

Writes strictly under ``data/raw/unified/`` with one folder per source/license, SHA-256
sidecars (``.meta.json``), and a root ``MANIFEST.json``. Never touches prohibited hosts,
never bypasses 401/403/429/CAPTCHA/WAF, uses at most 1-2 requests in flight, and enforces
a hard 256 MiB cap (well under the 2 GiB local budget).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.unified.policy import FORBIDDEN_HOST_RE, RAW_UNIFIED_DIR

UA = "WreckAtlas-Research/2.0 (open maritime heritage research; respects robots.txt)"
MAX_BYTES = 256 * 1024 * 1024

PL_DATASET_URL = "https://api.dane.gov.pl/1.4/datasets/592"
PL_RESOURCES_URL = "https://api.dane.gov.pl/1.4/datasets/592,wykaz-wrakow-statkow-morskich/resources"
PL_XLSX = [
    ("gdynia_over_50m.xlsx", "https://api.dane.gov.pl/resources/50401,wsporzedne-geograficzne-wrakow-statkow-udostepnionych-do-petwonurkowania-gdynia-gebokosc-powyzej-50-m/file"),
    ("gdynia_under_50m.xlsx", "https://api.dane.gov.pl/resources/52241,wsporzedne-geograficzne-wrakow-statkow-udostepnionych-do-petwonurkowania-gdynia-gebokosc-do-50-metrow/file"),
    ("gdynia_prohibited.xlsx", "https://api.dane.gov.pl/resources/52242,wsporzedne-geograficzne-wrakow-statkow-objetych-zakazem-petwonurkowania-gdynia/file"),
    ("szczecin_open.xlsx", "https://api.dane.gov.pl/resources/2420,wspolrzedne-geograficzne-wrakow-udostepnionych-do-pletwonurkowania-szczecin/file"),
    ("szczecin_prohibited.xlsx", "https://api.dane.gov.pl/resources/2410,wspolrzedne-geograficzne-wrakow-zabronionych-do-pletwonurkowania-szczecin/file"),
]

SBNMS_ITEM_URL = "https://www.arcgis.com/sharing/rest/content/items/8a5f384811db41aba608c256fc222ce9?f=json"
SBNMS_LAYER_META_URL = "https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/Stellwagen_Shipwreck_Sites_2020/FeatureServer/0?f=json"
SBNMS_QUERY_URL = "https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/Stellwagen_Shipwreck_Sites_2020/FeatureServer/0/query?where=1%3D1&outFields=*&outSR=4326&f=geojson"

VLIZ_CAPS_URL = "https://geo.vliz.be/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities&sections=ServiceIdentification"
VLIZ_WRECKS_URL = "https://geo.vliz.be/geoserver/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=NorthSea:scheepswrakken_20150922&srsName=EPSG:4326&outputFormat=application/json"

NO_BRUK_BASE = "https://api.ra.no/brukerminner/collections/brukerminner/items"
NO_BRUK_OPENAPI = "https://api.ra.no/brukerminner"
NO_WRECK_RE = re.compile(r"\b(?:skips?vrak|båtvrak|vrak(?:et|rester)?|skipsfunn|båtfunn|forlis\w*|forlist|senket|grunnstøt\w*|skutevrak)\b", re.I)

FL_MITS_SLUGS = [
    "city-of-hawkinsville",
    "georges-valentine",
    "half-moon",
    "regina",
    "san-pedro",
    "ss-copenhagen",
    "lofthus",
    "ss-tarpon",
    "urca-de-lima",
    "uss-massachusetts",
    "uss-narcissus",
    "vamar",
]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _check_budget(extra: int = 0) -> None:
    total = extra
    if RAW_UNIFIED_DIR.exists():
        for p in RAW_UNIFIED_DIR.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
    if total > MAX_BYTES:
        raise RuntimeError(f"data/raw/unified budget exceeded: {total} > {MAX_BYTES}")


def fetch_bytes(url: str, timeout: int = 20) -> tuple[bytes, int, str, str]:
    if FORBIDDEN_HOST_RE.search(url):
        raise ValueError(f"Refusing to access forbidden host: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            return data, int(r.status), r.geturl(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        if e.code in {401, 403, 429}:
            raise RuntimeError(f"Access control / rate limit HTTP {e.code} on {url} — stopping without bypass") from e
        raise


def download_cached(dest: Path, url: str, license_id: str, license_url: str, delay: float = 0.25) -> dict[str, Any]:
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_bytes())
        if _sha256_bytes(dest.read_bytes()) == meta["sha256"] and meta["url"] == url:
            return meta
    if delay > 0:
        time.sleep(delay)
    data, status, final_url, ct = fetch_bytes(url)
    _check_budget(len(data))
    _atomic_write(dest, data)
    meta = {
        "url": url,
        "final_url": final_url,
        "http_status": status,
        "content_type": ct,
        "bytes": len(data),
        "sha256": _sha256_bytes(data),
        "license_id": license_id,
        "license_url": license_url,
        "retrieved_utc": datetime.now(timezone.utc).isoformat(),
    }
    _atomic_write(meta_path, (json.dumps(meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return meta


def acquire_poland() -> dict[str, Any]:
    d = RAW_UNIFIED_DIR / "pl_gdynia_cc0"
    lic_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    ds = download_cached(d / "dataset_592.json", PL_DATASET_URL, "CC0-1.0", lic_url)
    res = download_cached(d / "resources_592.json", PL_RESOURCES_URL, "CC0-1.0", lic_url)
    files = {}
    for fname, url in PL_XLSX:
        files[fname] = download_cached(d / fname, url, "CC0-1.0", lic_url)
    return {"dataset": ds["sha256"], "resources": res["sha256"], "files": {k: v["bytes"] for k, v in files.items()}}


def acquire_sbnms() -> dict[str, Any]:
    d = RAW_UNIFIED_DIR / "noaa_sbnms_pd"
    lic_url = "https://www.fisheries.noaa.gov/resource/map/stellwagen-bank-national-marine-sanctuary-shipwreck-sites-0"
    it = download_cached(d / "item_meta.json", SBNMS_ITEM_URL, "PD-US", lic_url)
    lm = download_cached(d / "layer0_meta.json", SBNMS_LAYER_META_URL, "PD-US", lic_url)
    gj = download_cached(d / "sites.geojson", SBNMS_QUERY_URL, "PD-US", lic_url)
    return {"item_bytes": it["bytes"], "layer_bytes": lm["bytes"], "geojson_bytes": gj["bytes"]}


def acquire_vliz() -> dict[str, Any]:
    d = RAW_UNIFIED_DIR / "be_vliz_unlabeled"
    lic_url = "https://geo.vliz.be/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities"
    caps = download_cached(d / "service_identification.xml", VLIZ_CAPS_URL, "UNLABELED_VLIZ_CONTACT", lic_url)
    gj = download_cached(d / "scheepswrakken_20150922.geojson", VLIZ_WRECKS_URL, "UNLABELED_VLIZ_CONTACT", lic_url)
    return {"caps_bytes": caps["bytes"], "geojson_bytes": gj["bytes"]}


def acquire_brukerminner() -> dict[str, Any]:
    """Stream OGC API Features pages from api.ra.no/brukerminner and keep only vessel-matching records."""
    d = RAW_UNIFIED_DIR / "no_brukerminner_ccby4"
    lic_url = "https://creativecommons.org/licenses/by/4.0/"
    out_gz = d / "brukerminner_wrecks_ccby4.jsonl.gz"
    meta_path = out_gz.with_name(out_gz.name + ".meta.json")
    if out_gz.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_bytes())
        if _sha256_bytes(out_gz.read_bytes()) == meta["sha256"]:
            return meta
    d.mkdir(parents=True, exist_ok=True)
    # Check landing metadata
    try:
        download_cached(d / "landing.json", NO_BRUK_OPENAPI + "?f=json", "CC-BY-4.0", lic_url, delay=0.1)
    except Exception:
        pass

    matched: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    total_scanned = 0
    pages = 0
    next_url: str | None = f"{NO_BRUK_BASE}?f=json&limit=1000"
    while next_url and pages < 60:
        time.sleep(0.15)
        data, status, final_url, _ = fetch_bytes(next_url, timeout=25)
        payload = json.loads(data)
        feats = payload.get("features") or []
        pages += 1
        total_scanned += len(feats)
        if not feats:
            break
        for feat in feats:
            fid = str(feat.get("id") or "")
            if not fid or fid in seen_ids:
                continue
            pr = feat.get("properties") or {}
            blob = " ".join(
                str(pr.get(k) or "")
                for k in ("tittel", "beskrivelse", "kortBeskrivelse", "navn", "kategori", "emneord", "tagger")
            )
            if NO_WRECK_RE.search(blob):
                seen_ids.add(fid)
                matched.append(feat)
        next_url = None
        for lk in payload.get("links") or []:
            if lk.get("rel") == "next" and lk.get("href"):
                next_url = lk["href"]
                break

    raw_bytes = ("\n".join(json.dumps(f, ensure_ascii=False) for f in matched) + "\n").encode("utf-8")
    gz_bytes = gzip.compress(raw_bytes, compresslevel=6)
    _check_budget(len(gz_bytes))
    _atomic_write(out_gz, gz_bytes)
    meta = {
        "url": NO_BRUK_BASE,
        "pages": pages,
        "total_scanned": total_scanned,
        "matched_records": len(matched),
        "bytes": len(gz_bytes),
        "sha256": _sha256_bytes(gz_bytes),
        "license_id": "CC-BY-4.0",
        "license_url": lic_url,
        "retrieved_utc": datetime.now(timezone.utc).isoformat(),
    }
    _atomic_write(meta_path, (json.dumps(meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return meta


def acquire_fl_mits() -> dict[str, Any]:
    d = RAW_UNIFIED_DIR / "fl_mits_unlabeled"
    lic_url = "https://museumsinthesea.fpan.us/"
    pages = {}
    for slug in FL_MITS_SLUGS:
        url = f"https://museumsinthesea.fpan.us/preserves/{slug}/"
        meta = download_cached(d / f"{slug}.html", url, "UNLABELED_FPAN_STATE", lic_url, delay=0.2)
        pages[slug] = meta["bytes"]
    return {"pages": len(pages), "total_bytes": sum(pages.values())}


def write_raw_manifest() -> dict[str, Any]:
    entries = []
    total_bytes = 0
    for p in sorted(RAW_UNIFIED_DIR.rglob("*")):
        if not p.is_file() or p.name in {"MANIFEST.json", "SHA256SUMS.txt"}:
            continue
        rel = p.relative_to(RAW_UNIFIED_DIR).as_posix()
        data = p.read_bytes()
        total_bytes += len(data)
        entries.append({"path": rel, "bytes": len(data), "sha256": _sha256_bytes(data)})
    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "root": "data/raw/unified",
        "file_count": len(entries),
        "total_bytes": total_bytes,
        "files": entries,
    }
    _atomic_write(RAW_UNIFIED_DIR / "MANIFEST.json", (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return manifest


def main() -> None:
    report: dict[str, Any] = {}
    for name, fn in [
        ("pl_gdynia_cc0", acquire_poland),
        ("noaa_sbnms_pd", acquire_sbnms),
        ("be_vliz_unlabeled", acquire_vliz),
        ("fl_mits_unlabeled", acquire_fl_mits),
        ("no_brukerminner_ccby4", acquire_brukerminner),
    ]:
        print(f"Acquiring {name}...", flush=True)
        try:
            report[name] = fn()
            print(f"  OK: {report[name]}", flush=True)
        except Exception as e:
            report[name] = {"error": f"{type(e).__name__}: {e}"}
            print(f"  ERR: {report[name]}", flush=True)
    m = write_raw_manifest()
    print(f"Manifest written: {m['file_count']} files, {m['total_bytes']} bytes", flush=True)


if __name__ == "__main__":
    main()
