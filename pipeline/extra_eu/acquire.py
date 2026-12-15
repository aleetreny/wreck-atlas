#!/usr/bin/env python3
"""Reproducible downloader for newly audited open European maritime heritage sources.

Downloads ONLY to ``data/raw/extra_eu/`` with SHA-256 ``.meta.json`` sidecars,
primary license-evidence receipts, strict per-record license gating (only
explicit CC BY / OGL v3.0 / CC0 / PDM — never mixing licenses inside a file),
and a hard 1 GiB disk budget. Does NOT touch production tables or pipelines.

Sources staged (when eligible under explicit license gate):
  1. ``uk_england_nmhr_unpathd`` — Historic England NMHR via Unpath'd Waters API
     (per-record OGL v3.0; quadtree-partitioned below the 10,000-hit ES cap).
  2. ``uk_ads_unpathd_ccby`` — Archaeology Data Service wreck records via
     Unpath'd Waters API (strictly CC BY 4.0 / CC BY 3.0 / CC0 / OGL v3.0).
  3. ``se_raa_ksamsok_offshore`` — Sweden RAÄ offshore/non-county
     ``Fartygs-/båtlämning`` (CC0 1.0) and segregated ``Fyndplats`` ``stockbåt``
     (CC0 1.0) via K-samsök API.
  4. ``nl_dans_scheepswrak`` — Netherlands DANS Data Station Archaeology
     dataset metadata ONLY (no binaries; strictly CC-BY-4.0 / CC0-1.0 separated).

Usage:
  python pipeline/extra_eu/acquire.py [--force] [--only evidence,se,nl,ads,nmhr]
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "raw" / "extra_eu"
EVIDENCE_DIR = OUT_DIR / "evidence"
MAX_TOTAL_BYTES = 1024 * 1024 * 1024  # 1 GiB hard cap

USER_AGENT = (
    "WreckAtlas/0.1 (historical maritime data research; "
    "github.com/aleetreny/wreck-atlas)"
)

UNPATHD_BASE = "https://unpathd.ads.ac.uk/api"
UNPATHD_HE_PARENT_ID = (
    "033cb2b68e0cfef8554c79347909d78632735f14183de517b7bab17269776429"
)
UNPATHD_PAGE_SIZE = 50
UNPATHD_LEAF_MAX = 7500  # safe margin below 10,000 (200 * 50)

KSAMSOK_URL = "https://kulturarvsdata.se/ksamsok/api"
KSAMSOK_CC0_URI = "http://kulturarvsdata.se/resurser/license#cc0"
KSAMSOK_QUERIES = {
    "offshore_fartygs_cc0": (
        'serviceOrganization="raä" AND itemName="Fartygs-/båtlämning" '
        f'AND NOT countyName=* AND itemLicense="{KSAMSOK_CC0_URI}"'
    ),
    "stockbat_fyndplats_cc0": (
        'serviceOrganization="raä" AND itemName="Fyndplats" '
        f'AND text="stockbåt" AND itemLicense="{KSAMSOK_CC0_URI}"'
    ),
}

DANS_BASE = "https://archaeology.datastations.nl/api"
DANS_QUERIES = ("scheepswrak", "scheepswrakken", "shipwreck", "wrak")
DANS_ALLOWED_LICENSES = {
    "CC-BY-4.0": ("CC-BY-4.0", "https://creativecommons.org/licenses/by/4.0/"),
    "CC0-1.0": ("CC0-1.0", "https://creativecommons.org/publicdomain/zero/1.0/"),
}

EVIDENCE_URLS: list[tuple[str, str, str]] = [
    # (filename, url, expected_kind: json|xml|html)
    (
        "dk_slks_rettigheder_til_data.html",
        "https://slks.dk/omraader/kulturarv/databaserne/rettigheder-til-data",
        "html",
    ),
    (
        "dk_slks_kulturarvskortet_migration.html",
        "https://slks.dk/omraader/kulturarv/kulturarvsdatabaser/"
        "fund-og-fortidsminder-og-fredede-og-bevaringsvaerdige-bygninger-"
        "bliver-til-kulturarvskortet/",
        "html",
    ),
    (
        "dk_data_europa_ff.json",
        "https://data.europa.eu/api/hub/search/datasets/"
        "https-geo-data-gov-dk-dataset-b3baf937-1660-41f4-b2d3-3006201b93d6",
        "json",
    ),
    (
        "dk_data_europa_alle_fortidsminder.json",
        "https://data.europa.eu/api/hub/search/datasets/"
        "urn-dmp-ds-fortidsminder-alle-punkt",
        "json",
    ),
    (
        "sc_hes_portal_terms.html",
        "https://portal.historicenvironment.scot/apex/f?p=PORTAL:termsandconditions",
        "html",
    ),
    (
        "sc_hes_atom_service.xml",
        "https://inspire.hes.scot/AtomService/HES_AtomService.atom.en.xml",
        "xml",
    ),
    (
        "sc_spatialhub_her.json",
        "https://data.spatialhub.scot/api/3/action/package_show"
        "?id=historic_environment_records-is",
        "json",
    ),
    (
        "sc_datagovuk_canmore.json",
        "https://www.data.gov.uk/api/3/action/package_show"
        "?id=a3ee515c-d093-4e92-86d2-4987db880236",
        "json",
    ),
    (
        "no_geonorge_oapi_47c7e832.json",
        "https://kartkatalog.geonorge.no/api/getdata/"
        "47c7e832-d52d-459d-8c87-d4e157476e75",
        "json",
    ),
    (
        "no_geonorge_wfs_247e750b.json",
        "https://kartkatalog.geonorge.no/api/getdata/"
        "247e750b-8cb5-477e-9bf0-7a3935ada10d",
        "json",
    ),
    (
        "no_geonorge_brukerminner_bb9d0ad5.json",
        "https://kartkatalog.geonorge.no/api/getdata/"
        "bb9d0ad5-aaac-48bb-9a4f-29e99d0bd32a",
        "json",
    ),
    (
        "no_ra_openapi_lokaliteter.json",
        "https://api.ra.no/LokaliteterEnkeltminnerOgSikringssoner/api?f=json",
        "json",
    ),
    (
        "no_ra_openapi_kulturminner.json",
        "https://api.ra.no/kulturminner/api?f=json",
        "json",
    ),
    (
        "no_ra_openapi_brukerminner.json",
        "https://api.ra.no/brukerminner/api?f=json",
        "json",
    ),
    (
        "no_kulturminnesok_om.html",
        "https://www.kulturminnesok.no/praktisk-informasjon/om-kulturminnesok/",
        "html",
    ),
    (
        "uk_datagovuk_nmhr.json",
        "https://www.data.gov.uk/api/3/action/package_show"
        "?id=national-marine-heritage-record-nmhr-of-england",
        "json",
    ),
    (
        "uk_medin_iso_nmhr_d6c7b0af.xml",
        "https://ckan.publishing.service.gov.uk/harvest/object/"
        "d6c7b0af-ca04-4669-87b8-a4abfbebe9e9",
        "xml",
    ),
    (
        "uk_ads_terms_of_use.html",
        "https://archaeologydataservice.ac.uk/about/policies/"
        "use-access-to-data/ads-terms-of-use-and-access/",
        "html",
    ),
    (
        "unpathd_he_parent_033cb2b6.json",
        f"{UNPATHD_BASE}/getRecord/{UNPATHD_HE_PARENT_ID}",
        "json",
    ),
    (
        "unpathd_global_aggregations.json",
        f"{UNPATHD_BASE}/getSearchAggregationData",
        "json",
    ),
    (
        "unpathd_wrecks_sites_aggregations.json",
        f"{UNPATHD_BASE}/getSearchAggregationData?derivedSubject=wrecks+(sites)",
        "json",
    ),
    (
        "se_ksamsok_offshore_license_facet.xml",
        f"{KSAMSOK_URL}?x-api=test&method=facet&index=itemLicense"
        "&query=serviceOrganization%3D%22ra%C3%A4%22+AND+"
        "itemName%3D%22Fartygs-%2Fb%C3%A5tl%C3%A4mning%22+AND+NOT+countyName%3D*",
        "xml",
    ),
    (
        "se_ksamsok_stockbat_license_facet.xml",
        f"{KSAMSOK_URL}?x-api=test&method=facet&index=itemLicense"
        "&query=serviceOrganization%3D%22ra%C3%A4%22+AND+"
        "itemName%3D%22Fyndplats%22+AND+text%3D%22stockb%C3%A5t%22",
        "xml",
    ),
]

_tls = threading.local()


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_session() -> requests.Session:
    s = getattr(_tls, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT})
        adapter = requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=16)
        s.mount("https://", adapter)
        s.mount("http://", adapter)
        _tls.session = s
    return s


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dir_size_bytes(root: Path) -> int:
    if not root.exists():
        return 0
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def check_budget(extra_bytes: int = 0) -> None:
    cur = dir_size_bytes(OUT_DIR)
    if cur + extra_bytes > MAX_TOTAL_BYTES:
        raise RuntimeError(
            f"1 GiB budget exceeded: current={cur:,}B + extra={extra_bytes:,}B "
            f"> {MAX_TOTAL_BYTES:,}B"
        )


def atomic_write_bytes(path: Path, data: bytes) -> None:
    check_budget(len(data))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def atomic_write_json(path: Path, obj: Any) -> None:
    atomic_write_bytes(
        path, (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )


def write_jsonl_gz(
    path: Path, records: list[dict[str, Any]], meta: dict[str, Any]
) -> dict[str, Any]:
    """Write deterministic gzip-compressed JSONL atomically with .meta.json sidecar."""
    check_budget(0)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with tmp.open("wb") as raw_f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0) as gz:
            for rec in records:
                line = json.dumps(rec, ensure_ascii=False, separators=(",", ":"))
                gz.write(line.encode("utf-8") + b"\n")
    nbytes = tmp.stat().st_size
    check_budget(nbytes)
    digest = sha256_file(tmp)
    tmp.replace(path)
    side = Path(str(path) + ".meta.json")
    full_meta = {
        **meta,
        "records": len(records),
        "bytes": nbytes,
        "sha256": digest,
        "written_at": now_utc(),
    }
    atomic_write_json(side, full_meta)
    return full_meta


def sidecar_valid(path: Path, expected_url: str | None = None) -> dict[str, Any] | None:
    side = Path(str(path) + ".meta.json")
    if not path.exists() or not side.exists():
        return None
    try:
        meta = json.loads(side.read_text("utf-8"))
    except Exception:
        return None
    if expected_url is not None and meta.get("url") != expected_url:
        return None
    if meta.get("sha256") != sha256_file(path):
        return None
    return meta


def http_get_retry(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: tuple[int, int] = (15, 60),
    retries: int = 5,
    pause: float = 0.0,
) -> requests.Response:
    sess = get_session()
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        if pause:
            time.sleep(pause)
        try:
            r = sess.get(url, params=params, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(
                    f"HTTP {r.status_code} for {r.url}", response=r
                )
            r.raise_for_status()
            return r
        except Exception as exc:
            last_err = exc
            if attempt == retries:
                raise
            wait = min(30.0, 1.5 * (2 ** (attempt - 1)))
            time.sleep(wait)
    assert last_err is not None
    raise last_err


def normalize_open_license(raw: Any) -> str | None:
    """Return canonical open-license code ONLY for explicit CC BY / OGL v3 / CC0 / PDM."""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    u = s.lower().rstrip("/")
    if u.startswith("http://"):
        u = "https://" + u[7:]
    u = u.replace("https://nationalarchives.gov.uk/", "https://www.nationalarchives.gov.uk/")
    exact = {
        "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3": "OGL-UK-3.0",
        "https://creativecommons.org/licenses/by/4.0": "CC-BY-4.0",
        "https://creativecommons.org/licenses/by/4.0/legalcode": "CC-BY-4.0",
        "https://creativecommons.org/licenses/by/3.0": "CC-BY-3.0",
        "https://creativecommons.org/licenses/by/3.0/legalcode": "CC-BY-3.0",
        "https://creativecommons.org/publicdomain/zero/1.0": "CC0-1.0",
        "https://creativecommons.org/publicdomain/mark/1.0": "PDM-1.0",
        "ogl-uk-3.0": "OGL-UK-3.0",
        "cc-by-4.0": "CC-BY-4.0",
        "cc by 4.0": "CC-BY-4.0",
        "cc-by-3.0": "CC-BY-3.0",
        "cc by 3.0": "CC-BY-3.0",
        "cc0-1.0": "CC0-1.0",
        "cc0 1.0": "CC0-1.0",
    }
    return exact.get(u)


def fetch_evidence(force: bool = False) -> dict[str, Any]:
    print("=== [1/5] Fetching primary license & restriction evidence ===")
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {}
    for fname, url, kind in EVIDENCE_URLS:
        dest = EVIDENCE_DIR / fname
        if not force:
            cached = sidecar_valid(dest, expected_url=url)
            if cached is not None:
                print(f"  [CACHE] {fname} ({cached['bytes']:,} B)")
                summary[fname] = cached
                continue
        r = http_get_retry(url, timeout=(15, 60), retries=4, pause=0.05)
        data = r.content
        if not data:
            raise ValueError(f"Empty body for {url}")
        if kind == "json":
            json.loads(data.decode("utf-8"))
        elif kind == "xml":
            ET.fromstring(data)
        atomic_write_bytes(dest, data)
        meta = {
            "url": url,
            "final_url": r.url,
            "status_code": r.status_code,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "content_type": r.headers.get("Content-Type"),
            "last_modified": r.headers.get("Last-Modified"),
            "etag": r.headers.get("ETag"),
            "fetched_at": now_utc(),
        }
        atomic_write_json(Path(str(dest) + ".meta.json"), meta)
        print(f"  [OK]    {fname} ({len(data):,} B, HTTP {r.status_code})")
        summary[fname] = meta
    return summary


# ---------------------------------------------------------------------------
# Sweden RAÄ — K-samsök (CC0 1.0)
# ---------------------------------------------------------------------------
def _parse_ksamsok_record(rec_el: ET.Element) -> dict[str, Any]:
    ns = {
        "pres": "http://kulturarvsdata.se/presentation#",
        "georss": "http://www.georss.org/georss",
        "gml": "http://www.opengis.net/gml",
    }
    item = rec_el.find("pres:item", ns)
    if item is None:
        return {}

    def txt(path: str) -> str | None:
        el = item.find(path, ns)
        return el.text.strip() if el is not None and el.text else None

    coords_raw = txt("georss:where/gml:Point/gml:coordinates")
    lon: float | None = None
    lat: float | None = None
    if coords_raw:
        parts = coords_raw.split(",")
        if len(parts) == 2:
            try:
                lon = float(parts[0])
                lat = float(parts[1])
            except ValueError:
                pass
    reps = {}
    for rep in item.findall("pres:representations/pres:representation", ns):
        fmt = rep.attrib.get("format")
        if fmt and rep.text:
            reps[fmt] = rep.text.strip()
    tags = [t.text.strip() for t in item.findall("pres:tag", ns) if t.text]
    return {
        "id": txt("pres:id"),
        "idLabel": txt("pres:idLabel"),
        "entityUri": txt("pres:entityUri"),
        "itemLabel": txt("pres:itemLabel"),
        "type": txt("pres:type"),
        "service": txt("pres:service"),
        "organization": txt("pres:organization"),
        "organizationShort": txt("pres:organizationShort"),
        "description": txt("pres:description"),
        "placeLabel": txt("pres:context/pres:placeLabel"),
        "event": txt("pres:context/pres:event"),
        "buildDate": txt("pres:buildDate"),
        "dataQuality": txt("pres:dataQuality"),
        "lon": lon,
        "lat": lat,
        "tags": tags,
        "representations": reps,
        "license": "CC0-1.0",
        "license_uri": KSAMSOK_CC0_URI,
        "raw_xml": ET.tostring(item, encoding="unicode"),
    }


def fetch_se_ksamsok(force: bool = False) -> dict[str, Any]:
    print("=== [2/5] Fetching Sweden RAÄ via K-samsök (CC0 1.0) ===")
    dest_dir = OUT_DIR / "se_raa_ksamsok_offshore"
    results: dict[str, Any] = {}
    hits_per_page = 100
    for key, query in KSAMSOK_QUERIES.items():
        out_path = dest_dir / f"{key}.jsonl.gz"
        if not force:
            cached = sidecar_valid(out_path)
            if cached is not None:
                print(
                    f"  [CACHE] {key}: {cached['records']} recs ({cached['bytes']:,} B)"
                )
                results[key] = cached
                continue

        records_by_id: dict[str, dict[str, Any]] = {}
        start = 1
        total_hits: int | None = None
        while True:
            r = http_get_retry(
                KSAMSOK_URL,
                params={
                    "x-api": "test",
                    "method": "search",
                    "recordSchema": "presentation",
                    "hitsPerPage": hits_per_page,
                    "startRecord": start,
                    "query": query,
                },
                timeout=(15, 60),
                pause=0.1,
            )
            root = ET.fromstring(r.content)
            th_el = root.find("totalHits")
            th = int(th_el.text) if th_el is not None and th_el.text else 0
            if total_hits is None:
                total_hits = th
            recs = root.findall("records/record")
            if not recs:
                break
            for rec_el in recs:
                parsed = _parse_ksamsok_record(rec_el)
                rid = parsed.get("id") or parsed.get("idLabel")
                if rid:
                    records_by_id[rid] = parsed
            start += len(recs)
            if start > th:
                break

        ordered = [records_by_id[k] for k in sorted(records_by_id)]
        meta = write_jsonl_gz(
            out_path,
            ordered,
            {
                "source": f"se_raa_ksamsok_{key}",
                "endpoint": KSAMSOK_URL,
                "query": query,
                "record_schema": "presentation",
                "license": "CC0-1.0",
                "license_uri": KSAMSOK_CC0_URI,
                "license_evidence": f"evidence/se_ksamsok_{key.split('_')[0]}_license_facet.xml",
                "api_total_hits": total_hits,
                "unique_ids": len(ordered),
                "complete_match": len(ordered) == total_hits,
            },
        )
        print(
            f"  [OK]    {key}: {len(ordered)}/{total_hits} recs "
            f"({meta['bytes']:,} B)"
        )
        results[key] = meta
    return results


# ---------------------------------------------------------------------------
# Netherlands — DANS Data Station Archaeology (metadata only, CC-BY-4.0 / CC0-1.0)
# ---------------------------------------------------------------------------
def _fetch_dans_dataset(pid: str) -> tuple[str, dict[str, Any]]:
    r = http_get_retry(
        f"{DANS_BASE}/datasets/:persistentId/",
        params={"persistentId": pid},
        timeout=(15, 60),
        retries=5,
        pause=0.05,
    )
    return pid, r.json()


def fetch_nl_dans(force: bool = False) -> dict[str, Any]:
    print("=== [3/5] Fetching Netherlands DANS Archaeology (metadata only) ===")
    dest_dir = OUT_DIR / "nl_dans_scheepswrak"
    summary_path = dest_dir / "summary.json"
    ccby_path = dest_dir / "dans_ccby4.jsonl.gz"
    cc0_path = dest_dir / "dans_cc0.jsonl.gz"

    if (
        not force
        and summary_path.exists()
        and sidecar_valid(ccby_path) is not None
        and sidecar_valid(cc0_path) is not None
    ):
        s = json.loads(summary_path.read_text("utf-8"))
        print(
            f"  [CACHE] DANS: CC-BY-4.0={s['accepted']['CC-BY-4.0']}, "
            f"CC0-1.0={s['accepted']['CC0-1.0']}"
        )
        return s

    query_facets: dict[str, Any] = {}
    search_items_by_pid: dict[str, dict[str, Any]] = {}
    search_queries_by_pid: dict[str, list[str]] = {}
    for q in DANS_QUERIES:
        # 1) Save full unfiltered license facet summary as evidence
        r0 = http_get_retry(
            f"{DANS_BASE}/search",
            params={
                "q": q,
                "type": "dataset",
                "per_page": 1,
                "start": 0,
                "show_facets": "true",
            },
            timeout=(15, 60),
            pause=0.05,
        ).json()
        d0 = r0["data"]
        lic_facet = {}
        for f in d0.get("facets", []):
            for k, v in f.items():
                if "licen" in k.lower():
                    lic_facet[k] = v.get("labels", [])
        query_facets[q] = {
            "total_count": d0["total_count"],
            "license_facets": lic_facet,
        }
        atomic_write_json(EVIDENCE_DIR / f"nl_dans_facets_{q}.json", query_facets[q])

        # 2) Paginate ALL datasets for this query filtered by allowed license facets
        #    (and also cross-verify latestVersion.license.name on each dataset record).
        for lic_name in DANS_ALLOWED_LICENSES:
            start = 0
            per_page = 100
            expected: int | None = None
            while True:
                r = http_get_retry(
                    f"{DANS_BASE}/search",
                    params={
                        "q": q,
                        "type": "dataset",
                        "per_page": per_page,
                        "start": start,
                        "fq": f'license:"{lic_name}"',
                    },
                    timeout=(15, 60),
                    pause=0.05,
                ).json()
                data = r["data"]
                if expected is None:
                    expected = data["total_count"]
                items = data.get("items", [])
                if not items:
                    break
                for it in items:
                    pid = it.get("global_id")
                    if not pid:
                        continue
                    search_items_by_pid.setdefault(pid, it)
                    search_queries_by_pid.setdefault(pid, [])
                    if q not in search_queries_by_pid[pid]:
                        search_queries_by_pid[pid].append(q)
                start += len(items)
                if start >= expected:
                    break

    pids = sorted(search_items_by_pid)
    print(f"  Fetching compact dataset metadata for {len(pids)} candidate DOIs...")

    accepted_ccby: list[dict[str, Any]] = []
    accepted_cc0: list[dict[str, Any]] = []
    rejected_licenses: Counter[str] = Counter()
    errors: list[dict[str, str]] = []

    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(_fetch_dans_dataset, pid): pid for pid in pids}
        for i, fut in enumerate(as_completed(futs), 1):
            pid = futs[fut]
            try:
                _, payload = fut.result()
            except Exception as exc:
                errors.append({"pid": pid, "error": str(exc)[:300]})
                continue
            ds = payload.get("data") or {}
            lv = ds.get("latestVersion") or {}
            lic_obj = lv.get("license") or {}
            lic_name = (lic_obj.get("name") or "").strip() if isinstance(lic_obj, dict) else ""
            if lic_name not in DANS_ALLOWED_LICENSES:
                rejected_licenses[lic_name or "<MISSING>"] += 1
                continue
            canon_lic, canon_uri = DANS_ALLOWED_LICENSES[lic_name]
            files = lv.get("files") or []
            si = search_items_by_pid[pid]
            compact = {
                "global_id": pid,
                "persistentUrl": ds.get("persistentUrl") or si.get("url"),
                "publisher": ds.get("publisher") or si.get("publisher"),
                "publicationDate": ds.get("publicationDate"),
                "matched_queries": sorted(search_queries_by_pid[pid]),
                "search_name": si.get("name"),
                "search_description": si.get("description"),
                "search_citation": si.get("citation"),
                "search_published_at": si.get("published_at"),
                "search_updated_at": si.get("updatedAt"),
                "search_authors": si.get("authors"),
                "versionNumber": lv.get("versionNumber"),
                "versionMinorNumber": lv.get("versionMinorNumber"),
                "versionState": lv.get("versionState"),
                "releaseTime": lv.get("releaseTime"),
                "lastUpdateTime": lv.get("lastUpdateTime"),
                "license": canon_lic,
                "license_uri": canon_uri,
                "license_raw": lic_obj,
                "termsOfUse": lv.get("termsOfUse"),
                "termsOfAccess": lv.get("termsOfAccess"),
                "fileAccessRequest": lv.get("fileAccessRequest"),
                "file_count": len(files),
                "metadataBlocks": lv.get("metadataBlocks") or {},
            }
            if canon_lic == "CC-BY-4.0":
                accepted_ccby.append(compact)
            else:
                accepted_cc0.append(compact)
            if i % 150 == 0 or i == len(pids):
                print(
                    f"    DANS progress: {i}/{len(pids)} "
                    f"(CC-BY-4.0={len(accepted_ccby)}, CC0-1.0={len(accepted_cc0)}, "
                    f"rej={sum(rejected_licenses.values())}, err={len(errors)})"
                )

    accepted_ccby.sort(key=lambda r: r["global_id"])
    accepted_cc0.sort(key=lambda r: r["global_id"])

    m_ccby = write_jsonl_gz(
        ccby_path,
        accepted_ccby,
        {
            "source": "nl_dans_scheepswrak_ccby4",
            "endpoint": f"{DANS_BASE}/datasets/:persistentId/",
            "queries": list(DANS_QUERIES),
            "license": "CC-BY-4.0",
            "license_uri": "https://creativecommons.org/licenses/by/4.0/",
            "binaries_downloaded": False,
        },
    )
    m_cc0 = write_jsonl_gz(
        cc0_path,
        accepted_cc0,
        {
            "source": "nl_dans_scheepswrak_cc0",
            "endpoint": f"{DANS_BASE}/datasets/:persistentId/",
            "queries": list(DANS_QUERIES),
            "license": "CC0-1.0",
            "license_uri": "https://creativecommons.org/publicdomain/zero/1.0/",
            "binaries_downloaded": False,
        },
    )
    summary = {
        "fetched_at": now_utc(),
        "queries": list(DANS_QUERIES),
        "query_facets": query_facets,
        "candidate_unique_pids": len(pids),
        "accepted": {"CC-BY-4.0": len(accepted_ccby), "CC0-1.0": len(accepted_cc0)},
        "rejected_post_fetch_licenses": dict(rejected_licenses),
        "errors": errors,
        "files": {"dans_ccby4.jsonl.gz": m_ccby, "dans_cc0.jsonl.gz": m_cc0},
    }
    atomic_write_json(summary_path, summary)
    print(
        f"  [OK]    DANS: CC-BY-4.0={len(accepted_ccby)} ({m_ccby['bytes']:,} B), "
        f"CC0-1.0={len(accepted_cc0)} ({m_cc0['bytes']:,} B), errors={len(errors)}"
    )
    return summary


# ---------------------------------------------------------------------------
# Unpath'd Waters helpers (ADS & Historic England NMHR)
# ---------------------------------------------------------------------------
def _unpathd_search(params: dict[str, Any]) -> dict[str, Any]:
    r = http_get_retry(
        f"{UNPATHD_BASE}/search",
        params=params,
        timeout=(15, 60),
        retries=6,
        pause=0.04,
    )
    obj = r.json()
    if isinstance(obj, dict) and "error" in obj:
        raise RuntimeError(f"Unpath'd API error for {params}: {obj['error']}")
    return obj


def _unpathd_total(obj: dict[str, Any]) -> int:
    t = obj.get("total")
    if isinstance(t, dict):
        return int(t.get("value", 0))
    return int(t or 0)


def _fetch_unpathd_query_all_pages(
    base_params: dict[str, Any], total: int, max_workers: int = 6
) -> dict[str, dict[str, Any]]:
    """Fetch pages 1..ceil(total/50) for a query with total <= 10,000."""
    npages = math.ceil(total / UNPATHD_PAGE_SIZE)
    if npages > 200:
        raise ValueError(f"Too many pages ({npages}) for {base_params}")
    if npages == 0:
        return {}
    found: dict[str, dict[str, Any]] = {}

    def get_page(p: int) -> list[dict[str, Any]]:
        obj = _unpathd_search(
            {**base_params, "size": UNPATHD_PAGE_SIZE, "page": p}
        )
        return obj.get("hits") or []

    if npages == 1:
        for h in get_page(1):
            found[h["id"]] = h
        return found

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(get_page, p) for p in range(1, npages + 1)]
        for fut in as_completed(futs):
            for h in fut.result():
                found[h["id"]] = h
    return found


def fetch_uk_ads(force: bool = False) -> dict[str, Any]:
    print("=== [4/5] Fetching UK ADS wreck records via Unpath'd Waters ===")
    dest_dir = OUT_DIR / "uk_ads_unpathd_ccby"
    summary_path = dest_dir / "summary.json"
    ccby4_path = dest_dir / "ads_wrecks_ccby4.jsonl.gz"

    if not force and summary_path.exists() and sidecar_valid(ccby4_path) is not None:
        s = json.loads(summary_path.read_text("utf-8"))
        print(f"  [CACHE] ADS: accepted={s['accepted_by_license']}")
        return s

    queries: list[tuple[str, dict[str, Any]]] = [
        (
            "derived_wrecks_sites",
            {"publisher": "Archaeology Data Service", "derivedSubject": "wrecks (sites)"},
        ),
        (
            "derived_wreck",
            {"publisher": "Archaeology Data Service", "derivedSubject": "wreck"},
        ),
        (
            "native_wreck",
            {"publisher": "Archaeology Data Service", "nativeSubject": "wreck"},
        ),
        (
            "q_shipwreck",
            {"publisher": "Archaeology Data Service", "q": "shipwreck"},
        ),
        (
            "q_wreck",
            {"publisher": "Archaeology Data Service", "q": "wreck"},
        ),
    ]
    all_hits: dict[str, dict[str, Any]] = {}
    matched_by_id: dict[str, list[str]] = {}
    query_totals: dict[str, int] = {}

    for label, qp in queries:
        probe = _unpathd_search({**qp, "size": 1, "page": 1})
        tot = _unpathd_total(probe)
        query_totals[label] = tot
        print(f"  ADS slice {label}: total={tot}")
        if tot == 0:
            continue
        if tot > 9500:
            raise RuntimeError(f"Unexpectedly large ADS slice {label}: {tot}")
        hits = _fetch_unpathd_query_all_pages(qp, tot, max_workers=6)
        for rid, h in hits.items():
            all_hits.setdefault(rid, h)
            matched_by_id.setdefault(rid, [])
            if label not in matched_by_id[rid]:
                matched_by_id[rid].append(label)

    buckets: dict[str, list[dict[str, Any]]] = {}
    rejected_rights: Counter[str] = Counter()
    policy_counts_accepted: Counter[str] = Counter()
    raw_rights_all: Counter[str] = Counter()

    for rid in sorted(all_hits):
        h = all_hits[rid]
        data = h.get("data") or {}
        raw_r = str(data.get("accessRights") or "<MISSING>").strip()
        raw_rights_all[raw_r] += 1
        canon = normalize_open_license(data.get("accessRights"))
        if canon is None:
            rejected_rights[raw_r] += 1
            continue
        pol = str(data.get("accessPolicy") or "<MISSING>").strip()
        policy_counts_accepted[pol] += 1
        buckets.setdefault(canon, []).append(
            {
                "id": rid,
                "canonical_license": canon,
                "matched_slices": sorted(matched_by_id[rid]),
                "data": data,
            }
        )

    slug_map = {
        "CC-BY-4.0": "ads_wrecks_ccby4.jsonl.gz",
        "CC-BY-3.0": "ads_wrecks_ccby3.jsonl.gz",
        "CC0-1.0": "ads_wrecks_cc0.jsonl.gz",
        "OGL-UK-3.0": "ads_wrecks_ogl3.jsonl.gz",
        "PDM-1.0": "ads_wrecks_pdm.jsonl.gz",
    }
    files_meta: dict[str, Any] = {}
    for canon, recs in sorted(buckets.items()):
        fname = slug_map[canon]
        m = write_jsonl_gz(
            dest_dir / fname,
            recs,
            {
                "source": f"uk_ads_unpathd_{canon.lower().replace('-', '_')}",
                "endpoint": f"{UNPATHD_BASE}/search",
                "license": canon,
                "license_evidence": "evidence/uk_ads_terms_of_use.html",
            },
        )
        files_meta[fname] = m

    summary = {
        "fetched_at": now_utc(),
        "query_totals": query_totals,
        "unique_candidate_ids": len(all_hits),
        "raw_access_rights_all_candidates": dict(raw_rights_all.most_common()),
        "accepted_by_license": {k: len(v) for k, v in sorted(buckets.items())},
        "accepted_access_policy_counts": dict(policy_counts_accepted.most_common()),
        "rejected_access_rights": dict(rejected_rights.most_common()),
        "files": files_meta,
    }
    atomic_write_json(summary_path, summary)
    print(
        f"  [OK]    ADS: unique_scanned={len(all_hits)}, "
        f"accepted={summary['accepted_by_license']}, "
        f"rejected={sum(rejected_rights.values())}"
    )
    return summary


def fetch_uk_nmhr(force: bool = False) -> dict[str, Any]:
    print("=== [5/5] Fetching UK Historic England NMHR via Unpath'd Waters ===")
    dest_dir = OUT_DIR / "uk_england_nmhr_unpathd"
    summary_path = dest_dir / "summary.json"
    ogl_path = dest_dir / "nmhr_ogl3.jsonl.gz"

    if not force and summary_path.exists() and sidecar_valid(ogl_path) is not None:
        s = json.loads(summary_path.read_text("utf-8"))
        print(
            f"  [CACHE] NMHR: unique_fetched={s['unique_fetched_in_bbox']}, "
            f"OGL-UK-3.0={s['accepted_by_license'].get('OGL-UK-3.0')}"
        )
        return s

    base = {"publisher": "Historic England"}
    global_total = _unpathd_total(_unpathd_search({**base, "size": 1, "page": 1}))
    root_bbox = (60.0, -10.0, 48.0, 5.0)  # north, west, south, east
    root_total = _unpathd_total(
        _unpathd_search(
            {
                **base,
                "size": 1,
                "page": 1,
                "bbox": f"{root_bbox[0]},{root_bbox[1]},{root_bbox[2]},{root_bbox[3]}",
            }
        )
    )
    print(
        f"  NMHR global_total={global_total}, bbox(60,-10,48,5)_total={root_total}"
    )

    # Adaptive binary spatial partition (bbox format: north,west,south,east)
    def fmt_bbox(b: tuple[float, float, float, float]) -> str:
        return f"{b[0]:.10f},{b[1]:.10f},{b[2]:.10f},{b[3]:.10f}"

    def split_bbox(
        b: tuple[float, float, float, float],
    ) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float]]:
        n, w, s, e = b
        if (n - s) >= (e - w):
            mid = (n + s) / 2.0
            return (n, w, mid, e), (mid, w, s, e)
        mid = (w + e) / 2.0
        return (n, w, s, mid), (n, mid, s, e)

    leaves: list[tuple[tuple[float, float, float, float], int]] = []
    stack: list[tuple[tuple[float, float, float, float], int, int]] = [
        (root_bbox, root_total, 0)
    ]
    while stack:
        b, tot, depth = stack.pop()
        if tot == 0:
            continue
        if tot <= UNPATHD_LEAF_MAX or depth >= 18:
            if tot > 9950:
                raise RuntimeError(
                    f"Leaf still exceeds 10k ES window at depth {depth}: {b} tot={tot}"
                )
            leaves.append((b, tot))
            continue
        b1, b2 = split_bbox(b)
        t1 = _unpathd_total(
            _unpathd_search({**base, "size": 1, "page": 1, "bbox": fmt_bbox(b1)})
        )
        t2 = _unpathd_total(
            _unpathd_search({**base, "size": 1, "page": 1, "bbox": fmt_bbox(b2)})
        )
        stack.append((b2, t2, depth + 1))
        stack.append((b1, t1, depth + 1))

    print(
        f"  Partitioned into {len(leaves)} leaf bboxes "
        f"(sum={sum(t for _, t in leaves)} vs root={root_total})"
    )

    all_hits: dict[str, dict[str, Any]] = {}
    leaf_logs: list[dict[str, Any]] = []
    mismatched_leaves: list[tuple[tuple[float, float, float, float], int, int]] = []

    for idx, (b, tot) in enumerate(leaves, 1):
        bstr = fmt_bbox(b)
        hits = _fetch_unpathd_query_all_pages(
            {**base, "bbox": bstr}, tot, max_workers=6
        )
        got = len(hits)
        # If ES pagination jitter drops any record, retry once and queue split if needed.
        if got < tot:
            hits2 = _fetch_unpathd_query_all_pages(
                {**base, "bbox": bstr}, tot, max_workers=4
            )
            hits.update(hits2)
            got = len(hits)
        all_hits.update(hits)
        leaf_logs.append({"leaf": idx, "bbox": bstr, "expected": tot, "fetched": got})
        if got != tot:
            mismatched_leaves.append((b, tot, got))
        print(
            f"    leaf {idx}/{len(leaves)}: fetched={got}/{tot} "
            f"(unique_so_far={len(all_hits)})"
        )

    # Sub-split any leaf that returned fewer unique IDs than expected (up to 4 extra depths)
    resplit_depth = 0
    while mismatched_leaves and resplit_depth < 4:
        resplit_depth += 1
        next_mm = []
        for b, tot, got in mismatched_leaves:
            if got >= tot:
                continue
            b1, b2 = split_bbox(b)
            for sub in (b1, b2):
                sstr = fmt_bbox(sub)
                st = _unpathd_total(
                    _unpathd_search({**base, "size": 1, "page": 1, "bbox": sstr})
                )
                if st == 0:
                    continue
                sh = _fetch_unpathd_query_all_pages(
                    {**base, "bbox": sstr}, st, max_workers=4
                )
                all_hits.update(sh)
                if len(sh) < st:
                    next_mm.append((sub, st, len(sh)))
        mismatched_leaves = next_mm

    # Strict per-record license gate
    buckets: dict[str, list[dict[str, Any]]] = {}
    rejected_rights: Counter[str] = Counter()
    policy_counts: Counter[str] = Counter()
    raw_rights_all: Counter[str] = Counter()
    parent_in_bbox = UNPATHD_HE_PARENT_ID in all_hits

    for rid in sorted(all_hits):
        h = all_hits[rid]
        data = h.get("data") or {}
        raw_r = str(data.get("accessRights") or "<MISSING>").strip()
        raw_rights_all[raw_r] += 1
        canon = normalize_open_license(data.get("accessRights"))
        if canon is None:
            rejected_rights[raw_r] += 1
            continue
        pol = str(data.get("accessPolicy") or "<MISSING>").strip()
        policy_counts[pol] += 1
        buckets.setdefault(canon, []).append(
            {"id": rid, "canonical_license": canon, "data": data}
        )

    files_meta: dict[str, Any] = {}
    for canon, recs in sorted(buckets.items()):
        fname = (
            "nmhr_ogl3.jsonl.gz"
            if canon == "OGL-UK-3.0"
            else f"nmhr_{canon.lower().replace('-', '_')}.jsonl.gz"
        )
        m = write_jsonl_gz(
            dest_dir / fname,
            recs,
            {
                "source": f"uk_england_nmhr_unpathd_{canon.lower().replace('-', '_')}",
                "endpoint": f"{UNPATHD_BASE}/search",
                "bbox_nwse": "60,-10,48,5",
                "license": canon,
                "license_uri": (
                    "https://www.nationalarchives.gov.uk/doc/"
                    "open-government-licence/version/3/"
                    if canon == "OGL-UK-3.0"
                    else None
                ),
                "license_caveat": (
                    "Per-record accessRights is OGL v3.0; parent collection "
                    f"{UNPATHD_HE_PARENT_ID} and data.gov.uk/MEDIN ISO 19139 "
                    "additionally reference Heritage Gateway terms URL "
                    "(HTTP 403 to this client). See research/audits/EXTRA_EU.md."
                ),
                "license_evidence": [
                    "evidence/unpathd_he_parent_033cb2b6.json",
                    "evidence/uk_datagovuk_nmhr.json",
                    "evidence/uk_medin_iso_nmhr_d6c7b0af.xml",
                    "evidence/uk_ads_terms_of_use.html",
                ],
            },
        )
        files_meta[fname] = m

    summary = {
        "fetched_at": now_utc(),
        "api_global_total": global_total,
        "api_bbox_total": root_total,
        "bbox_nwse": "60,-10,48,5",
        "parent_collection_id": UNPATHD_HE_PARENT_ID,
        "parent_in_bbox": parent_in_bbox,
        "unique_fetched_in_bbox": len(all_hits),
        "complete_match_bbox": len(all_hits) == root_total,
        "leaf_count": len(leaves),
        "leaf_sum_expected": sum(t for _, t in leaves),
        "leaves": leaf_logs,
        "remaining_mismatched_leaves": len(mismatched_leaves),
        "raw_access_rights_all": dict(raw_rights_all.most_common()),
        "accepted_by_license": {k: len(v) for k, v in sorted(buckets.items())},
        "accepted_access_policy_counts": dict(policy_counts.most_common()),
        "rejected_access_rights": dict(rejected_rights.most_common()),
        "files": files_meta,
    }
    atomic_write_json(summary_path, summary)
    print(
        f"  [OK]    NMHR: fetched={len(all_hits)}/{root_total} "
        f"(global={global_total}), accepted={summary['accepted_by_license']}, "
        f"rejected={sum(rejected_rights.values())}"
    )
    return summary


def write_manifest() -> dict[str, Any]:
    entries = []
    total_bytes = 0
    for p in sorted(OUT_DIR.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(OUT_DIR).as_posix()
        if rel in ("MANIFEST.json", "MANIFEST.json.part") or rel.endswith(".meta.json"):
            continue
        sz = p.stat().st_size
        total_bytes += sz
        entries.append(
            {
                "path": rel,
                "bytes": sz,
                "sha256": sha256_file(p),
            }
        )
    all_bytes_incl_meta = dir_size_bytes(OUT_DIR)
    manifest = {
        "generated_at": now_utc(),
        "staging_dir": "data/raw/extra_eu",
        "integrated_into_production": False,
        "budget_bytes": MAX_TOTAL_BYTES,
        "payload_bytes": total_bytes,
        "total_bytes_including_sidecars": all_bytes_incl_meta,
        "within_budget": all_bytes_incl_meta <= MAX_TOTAL_BYTES,
        "file_count": len(entries),
        "files": entries,
    }
    atomic_write_json(OUT_DIR / "MANIFEST.json", manifest)
    print(
        f"=== MANIFEST written: {len(entries)} files, "
        f"payload={total_bytes / (1024 * 1024):.2f} MiB, "
        f"total={all_bytes_incl_meta / (1024 * 1024):.2f} MiB / 1024 MiB ==="
    )
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="Re-download cached files.")
    ap.add_argument(
        "--only",
        default="evidence,se,nl,ads,nmhr",
        help="Comma-separated stages: evidence,se,nl,ads,nmhr",
    )
    args = ap.parse_args()
    stages = {s.strip() for s in args.only.split(",") if s.strip()}

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    if "evidence" in stages:
        fetch_evidence(force=args.force)
    if "se" in stages:
        fetch_se_ksamsok(force=args.force)
    if "nl" in stages:
        fetch_nl_dans(force=args.force)
    if "ads" in stages:
        fetch_uk_ads(force=args.force)
    if "nmhr" in stages:
        fetch_uk_nmhr(force=args.force)
    write_manifest()
    print(f"Done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
