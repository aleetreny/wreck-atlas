"""Reproducible acquisition of verified open-license North American shipwreck sources.

Downloads strictly to data/raw/extra_na/ (<= 1 GiB), isolating each source and license
in its own subdirectory with SHA-256 receipts (.meta.json) and primary license evidence.
Never fetches wrecksite.eu, GMWD, uboat.net, Wikipedia, or Wikimedia.
Screens individual HTML pages in memory before persisting; any page mentioning prohibited
or copyleft-secondary domains is excluded and recorded only as URL + SHA-256 + hits.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from pipeline.extra_na.common import (
    MAX_BYTES,
    RAW_ROOT,
    SOFT_404_RE,
    atomic_write,
    dir_bytes,
    download_cached,
    fetch_to_memory,
    make_session,
    save_with_receipt,
    scan_prohibited,
    sha256_bytes,
    sha256_file,
    utc_now,
)

PD_BOEM_URL = "https://www.boem.gov/regions/alaska-ocs-region/alaska-shipwrecks-1729-2000"
PD_NOAA_URL = "https://www.nauticalcharts.noaa.gov/data/data-licensing.html"
PD_NPS_URL = "https://www.nps.gov/aboutus/disclaimer.htm"
PD_DANFS_URL = "https://www.usa.gov/government-copyright"
OGL_CA_URL = "https://open.canada.ca/en/open-government-licence-canada"


def slug_from_url(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.strip("/") or "index"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", path)
    if not slug.endswith((".html", ".htm")):
        slug += ".html"
    return slug


def acquire_screened_html(
    sess,
    dest: Path,
    url: str,
    *,
    source: str,
    license_id: str,
    license_url: str,
    excluded_log: list[dict[str, Any]],
    pause: float = 0.15,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Fetch HTML to memory, reject soft-404 and prohibited-citation pages before writing."""
    meta_path = dest.with_name(dest.name + ".meta.json")
    if dest.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if sha256_file(dest) != meta.get("sha256"):
            raise ValueError(f"Cached SHA-256 mismatch for {dest}")
        return meta

    resp = fetch_to_memory(sess, url, pause=pause, timeout=(15, 45))
    data = resp.content
    digest = sha256_bytes(data)
    now = utc_now()
    if resp.status_code != 200:
        excluded_log.append(
            {
                "url": url,
                "final_url": resp.url,
                "http_status": resp.status_code,
                "retrieved_utc": now,
                "bytes": len(data),
                "sha256": digest,
                "reason": "http_error",
                "hits": [],
                **(extra or {}),
            }
        )
        return None

    text_raw = data.decode("utf-8", errors="replace")
    soup = BeautifulSoup(text_raw, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    body_txt = soup.get_text(" ", strip=True)
    if SOFT_404_RE.search(title) or (len(body_txt) < 1200 and SOFT_404_RE.search(body_txt)):
        excluded_log.append(
            {
                "url": url,
                "final_url": resp.url,
                "http_status": resp.status_code,
                "retrieved_utc": now,
                "bytes": len(data),
                "sha256": digest,
                "reason": "soft_404",
                "title": title[:120],
                "hits": [],
                **(extra or {}),
            }
        )
        return None

    # Screen visible text + hrefs inside the page for prohibited/copyleft-secondary citations.
    href_blob = " ".join(a.get("href", "") for a in soup.find_all("a", href=True))
    hits = scan_prohibited(body_txt + " " + href_blob)
    if hits:
        excluded_log.append(
            {
                "url": url,
                "final_url": resp.url,
                "http_status": resp.status_code,
                "retrieved_utc": now,
                "bytes": len(data),
                "sha256": digest,
                "reason": "prohibited_or_copyleft_citation",
                "title": title[:120],
                "hits": hits,
                **(extra or {}),
            }
        )
        return None

    return save_with_receipt(
        dest,
        data,
        source=source,
        url=url,
        final_url=resp.url,
        http_status=resp.status_code,
        content_type=resp.headers.get("Content-Type"),
        last_modified=resp.headers.get("Last-Modified"),
        etag=resp.headers.get("ETag"),
        license_id=license_id,
        license_url=license_url,
        role="data",
        extra={"title": title[:180], "prohibited_hits": [], **(extra or {})},
    )


def acquire_boem_alaska(sess) -> dict[str, Any]:
    """BOEM Alaska Shipwreck Table (1729-2000, updated 2011) — explicit PD-US."""
    src = "boem_alaska_pd"
    root = RAW_ROOT / src
    files = [
        (
            root / "license_landing_page.html",
            "https://www.boem.gov/regions/alaska-ocs-region/alaska-shipwrecks-1729-2000",
            "license_evidence",
            False,
        ),
        (
            root / "license_boem_copyright.html",
            "https://www.boem.gov/about-boem/copyright-restrictions-and-permissions",
            "license_evidence",
            False,
        ),
        (
            root / "license_doi_copyright.html",
            "https://www.doi.gov/copyright",
            "license_evidence",
            False,
        ),
        (
            root / "2011_Shipwreck.pdf",
            "https://www.boem.gov/sites/default/files/uploadedFiles/BOEM/About_BOEM/BOEM_Regions/Alaska_Region/Ships/2011_Shipwreck.pdf",
            "data",
            True,
        ),
        (
            root / "Shipwreck_Sources.pdf",
            "https://www.boem.gov/sites/default/files/uploadedFiles/BOEM/About_BOEM/BOEM_Regions/Alaska_Region/Ships/Shipwreck_Sources.pdf",
            "documentation",
            True,
        ),
    ]
    saved = []
    for dest, url, role, is_pdf in files:
        m = download_cached(
            sess,
            dest,
            url,
            source=src,
            license_id="PD-US",
            license_url=PD_BOEM_URL,
            role=role,
            expect_pdf=is_pdf,
            pause=0.2,
        )
        saved.append(m["local_path"])
        print(f"  [{src}] OK {dest.name} ({m['bytes']} B)", flush=True)
    return {
        "source": src,
        "license_id": "PD-US",
        "license_note": (
            "Explicit verbatim Public Domain statement on boem.gov landing page: "
            "'This database is publicly accessible, provided freely in the public domain.' "
            "Created by BOEM/MMS federal staff (17 U.S.C. § 105). Individual rows citing "
            "prohibited/copyleft domains are quarantined during verification."
        ),
        "saved_files": len(saved),
    }


def acquire_boem_vam(sess) -> dict[str, Any]:
    """BOEM Virtual Archaeology Museum & Gulf thematic shipwreck pages — PD-US."""
    src = "boem_vam_pd"
    root = RAW_ROOT / src
    excluded: list[dict[str, Any]] = []
    # Reuse/save BOEM copyright statement inside this self-contained directory
    download_cached(
        sess,
        root / "license_boem_copyright.html",
        "https://www.boem.gov/about-boem/copyright-restrictions-and-permissions",
        source=src,
        license_id="PD-US",
        license_url="https://www.boem.gov/about-boem/copyright-restrictions-and-permissions",
        role="license_evidence",
        pause=0.1,
    )
    pages = [
        "https://www.boem.gov/environment/virtual-archaeology-museum",
        "https://www.boem.gov/environment/deepwater-shipwrecks",
        "https://www.boem.gov/environment/civil-war-shipwrecks-1861-1865",
        "https://www.boem.gov/environment/world-war-ii-shipwrecks",
        "https://www.boem.gov/environment/historic-shipwrecks-gulf-america",
    ]
    saved = 0
    for u in pages:
        dest = root / "pages" / slug_from_url(u)
        m = acquire_screened_html(
            sess,
            dest,
            u,
            source=src,
            license_id="PD-US",
            license_url="https://www.boem.gov/about-boem/copyright-restrictions-and-permissions",
            excluded_log=excluded,
            pause=0.2,
        )
        if m:
            saved += 1
            print(f"  [{src}] OK {dest.name} ({m['bytes']} B)", flush=True)
    atomic_write(
        root / "screening_excluded.json",
        (json.dumps(excluded, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    return {"source": src, "license_id": "PD-US", "saved_pages": saved, "excluded_pages": len(excluded)}


def _extract_sitemap_locs(xml_bytes: bytes) -> list[str]:
    txt = xml_bytes.decode("utf-8", errors="replace")
    return sorted(set(re.findall(r"<loc>\s*([^<]+?)\s*</loc>", txt)))


def acquire_noaa_onms(sess) -> dict[str, Any]:
    """NOAA Office of National Marine Sanctuaries shipwreck pages (NA & Great Lakes) — PD-US."""
    src = "noaa_onms_pd"
    root = RAW_ROOT / src
    excluded: list[dict[str, Any]] = []

    # 1. Primary federal PD / NOAA licensing evidence
    for fname, url in [
        ("license_noaa_ocs_licensing.html", "https://www.nauticalcharts.noaa.gov/data/data-licensing.html"),
        ("license_nos_disclaimers.html", "https://oceanservice.noaa.gov/disclaimers.html"),
        ("license_onms_policies.html", "https://sanctuaries.noaa.gov/about/policies.html"),
        ("license_datagov_17usc105.html", "https://data.gov/privacy-policy/"),
        ("license_usagov_copyright.html", "https://www.usa.gov/government-copyright"),
    ]:
        download_cached(
            sess,
            root / fname,
            url,
            source=src,
            license_id="PD-US",
            license_url=PD_NOAA_URL,
            role="license_evidence",
            pause=0.1,
        )

    # 2. Fetch official sitemaps & indexes (continental US + Great Lakes only; Hawaii kept out of NA)
    sitemaps = {
        "thunderbay": "https://thunderbay.noaa.gov/sitemap.xml",
        "monitor": "https://monitor.noaa.gov/sitemap.xml",
        "floridakeys": "https://floridakeys.noaa.gov/sitemap.xml",
        "montereybay": "https://montereybay.noaa.gov/sitemap.xml",
        "farallones": "https://farallones.noaa.gov/sitemap.xml",
        "stellwagen": "https://stellwagen.noaa.gov/sitemap.xml",
        "sanctuaries_root": "https://sanctuaries.noaa.gov/sitemap.xml",
    }
    smap_locs: dict[str, list[str]] = {}
    for key, smap_url in sitemaps.items():
        dest = root / "sitemaps" / f"{key}_sitemap.xml"
        download_cached(
            sess,
            dest,
            smap_url,
            source=src,
            license_id="PD-US",
            license_url=PD_NOAA_URL,
            role="index",
            pause=0.1,
        )
        smap_locs[key] = _extract_sitemap_locs(dest.read_bytes())

    # Direct index pages where sitemap omits individual vessel links (Lake Ontario, Mallows Bay, Monterey losses)
    direct_indices = [
        ("lake_ontario_index.html", "https://sanctuaries.noaa.gov/lake-ontario/heritage/shipwrecks/"),
        ("mallows_potomac_index.html", "https://sanctuaries.noaa.gov/mallows-potomac/shipwrecks/"),
        ("montereybay_losses.html", "https://montereybay.noaa.gov/maritime/losses.html"),
        ("thunderbay_index.html", "https://thunderbay.noaa.gov/shipwrecks/"),
        ("monitor_index.html", "https://monitor.noaa.gov/shipwrecks/"),
        ("channelislands_index.html", "https://channelislands.noaa.gov/maritime/shipwrecks.html"),
        ("farallones_index.html", "https://farallones.noaa.gov/heritage/shipwrecks.html"),
    ]
    idx_bytes: dict[str, bytes] = {}
    for fname, url in direct_indices:
        dest = root / "indices" / fname
        download_cached(
            sess,
            dest,
            url,
            source=src,
            license_id="PD-US",
            license_url=PD_NOAA_URL,
            role="index",
            pause=0.15,
        )
        idx_bytes[fname] = dest.read_bytes()

    # Collect target vessel page URLs per sanctuary
    targets: dict[str, set[str]] = {
        "thunderbay": set(),
        "monitor": set(),
        "lake_ontario": set(),
        "floridakeys": set(),
        "montereybay": set(),
        "stellwagen": set(),
        "farallones": set(),
        "mallows_potomac": set(),
    }

    for u in smap_locs["thunderbay"]:
        if re.search(r"/shipwrecks/[^/]+\.html$", u, re.I):
            targets["thunderbay"].add(re.sub(r"(?<!:)//+", "/", u))
    for u in smap_locs["monitor"]:
        if re.search(r"/shipwrecks/[^/]+\.html$", u, re.I):
            targets["monitor"].add(re.sub(r"(?<!:)//+", "/", u))
    for u in smap_locs["floridakeys"]:
        if re.search(r"/shipwrecktrail/[^/]+\.html$", u, re.I):
            targets["floridakeys"].add(u)
    for u in smap_locs["montereybay"]:
        if re.search(r"/maritime/shipwrecks/[^/]+\.html$", u, re.I):
            targets["montereybay"].add(u)
    for u in smap_locs["stellwagen"]:
        if re.search(r"/maritime/[^/]+\.html$", u, re.I):
            targets["stellwagen"].add(u)
    for u in smap_locs["sanctuaries_root"]:
        if re.search(r"^https://sanctuaries\.noaa\.gov/shipwrecks/[a-z0-9-]+/?$", u, re.I):
            targets["farallones"].add(u)

    # Also harvest links directly from index pages for Lake Ontario, Thunder Bay, Monitor, Farallones
    def harvest(html_bytes: bytes, base: str, pattern: str) -> set[str]:
        soup = BeautifulSoup(html_bytes.decode("utf-8", errors="replace"), "html.parser")
        out = set()
        for a in soup.find_all("a", href=True):
            full = urljoin(base, a["href"]).split("#")[0].split("?")[0]
            full = re.sub(r"(?<!:)//+", "/", full)
            if re.search(pattern, full, re.I):
                out.add(full)
        return out

    targets["lake_ontario"].update(
        harvest(
            idx_bytes["lake_ontario_index.html"],
            "https://sanctuaries.noaa.gov/lake-ontario/heritage/shipwrecks/",
            r"^https://sanctuaries\.noaa\.gov/lake-ontario/heritage/shipwrecks/[^/]+\.html$",
        )
    )
    targets["thunderbay"].update(
        harvest(
            idx_bytes["thunderbay_index.html"],
            "https://thunderbay.noaa.gov/shipwrecks/",
            r"^https://thunderbay\.noaa\.gov/shipwrecks/[^/]+\.html$",
        )
    )
    targets["monitor"].update(
        harvest(
            idx_bytes["monitor_index.html"],
            "https://monitor.noaa.gov/shipwrecks/",
            r"^https://monitor\.noaa\.gov/shipwrecks/[^/]+\.html$",
        )
    )
    targets["farallones"].update(
        harvest(
            idx_bytes["farallones_index.html"],
            "https://farallones.noaa.gov/heritage/shipwrecks.html",
            r"^https://sanctuaries\.noaa\.gov/shipwrecks/[a-z0-9-]+/?$",
        )
    )
    targets["mallows_potomac"].update(
        harvest(
            idx_bytes["mallows_potomac_index.html"],
            "https://sanctuaries.noaa.gov/mallows-potomac/shipwrecks/",
            r"^https://sanctuaries\.noaa\.gov/mallows-potomac/shipwrecks/[^/]+\.html$",
        )
    )

    counts: dict[str, dict[str, int]] = {}
    for sanctuary, urls in targets.items():
        saved_n = 0
        excl_before = len(excluded)
        for u in sorted(urls):
            if u.rstrip("/").endswith(("/welcome.html", "/index.html")):
                continue
            dest = root / "pages" / sanctuary / slug_from_url(u)
            m = acquire_screened_html(
                sess,
                dest,
                u,
                source=src,
                license_id="PD-US",
                license_url=PD_NOAA_URL,
                excluded_log=excluded,
                pause=0.1,
                extra={"sanctuary": sanctuary},
            )
            if m:
                saved_n += 1
        counts[sanctuary] = {
            "discovered": len(urls),
            "saved_clean": saved_n,
            "excluded": len(excluded) - excl_before,
        }
        print(
            f"  [{src}] {sanctuary}: discovered={len(urls)} saved={saved_n} excl={len(excluded)-excl_before}",
            flush=True,
        )

    # 3. NOAA AGOL JSON items (verified PD, excluding 10c872aa81d547cdae938d8e557c4fcf Generative AI item)
    agol_items = [
        ("gfnms_tour_item.json", "https://www.arcgis.com/sharing/rest/content/items/83fb39636e48428f915237ec403e859a?f=json", "license_evidence"),
        (
            "gfnms_tour_features.json",
            "https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/ShipwreckTour/FeatureServer/0/query?where=1%3D1&outFields=objectid,name,description,ShipwreckYear,Attribution&returnGeometry=false&f=json",
            "data",
        ),
        ("ocnms_storymap_item.json", "https://www.arcgis.com/sharing/rest/content/items/2b5714fa27214da6b7cd854e9c5d9120?f=json", "license_evidence"),
        ("ocnms_storymap_data.json", "https://www.arcgis.com/sharing/rest/content/items/2b5714fa27214da6b7cd854e9c5d9120/data?f=json", "data"),
        ("gfnms_storymap_item.json", "https://www.arcgis.com/sharing/rest/content/items/d6d8e91c4e3b417fbd64638810188cb0?f=json", "license_evidence"),
        ("gfnms_storymap_data.json", "https://www.arcgis.com/sharing/rest/content/items/d6d8e91c4e3b417fbd64638810188cb0/data?f=json", "data"),
        ("fknms_storymap_item.json", "https://www.arcgis.com/sharing/rest/content/items/6d973f48422f4c83bc059769155c416e?f=json", "license_evidence"),
        ("fknms_storymap_data.json", "https://www.arcgis.com/sharing/rest/content/items/6d973f48422f4c83bc059769155c416e/data?f=json", "data"),
        # Save ONLY the metadata JSON of the excluded Thunder Bay AI item as forensic proof of exclusion
        ("excluded_tbnms_poi_ai_item_meta_only.json", "https://www.arcgis.com/sharing/rest/content/items/10c872aa81d547cdae938d8e557c4fcf?f=json", "exclusion_evidence"),
    ]
    for fname, url, role in agol_items:
        dest = root / "agol" / fname
        try:
            m = download_cached(
                sess,
                dest,
                url,
                source=src,
                license_id="PD-US",
                license_url=PD_NOAA_URL,
                role=role,
                expect_json=True,
                pause=0.15,
            )
            print(f"  [{src}] AGOL OK {fname} ({m['bytes']} B)", flush=True)
        except Exception as exc:
            excluded.append({"url": url, "reason": "agol_error", "detail": str(exc)[:200]})
            print(f"  [{src}] AGOL ERR {fname}: {exc}", flush=True)

    # Channel Islands brochure PDF (1.67 MB)
    try:
        m = download_cached(
            sess,
            root / "cinms_shipwreck_final.pdf",
            "https://sanctuaries.noaa.gov/shipwrecks/pdfs/shipwreck_final.pdf",
            source=src,
            license_id="PD-US",
            license_url=PD_NOAA_URL,
            role="data",
            expect_pdf=True,
            pause=0.15,
        )
        print(f"  [{src}] PDF OK cinms_shipwreck_final.pdf ({m['bytes']} B)", flush=True)
    except Exception as exc:
        excluded.append({"url": "https://sanctuaries.noaa.gov/shipwrecks/pdfs/shipwreck_final.pdf", "reason": "pdf_error", "detail": str(exc)[:200]})

    atomic_write(
        root / "screening_excluded.json",
        (json.dumps(excluded, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    return {
        "source": src,
        "license_id": "PD-US",
        "sanctuaries": counts,
        "total_excluded": len(excluded),
    }


def acquire_nps_shipwrecks(sess) -> dict[str, Any]:
    """National Park Service official park shipwreck pages — explicit PD-US (17 U.S.C. § 105)."""
    src = "nps_shipwrecks_pd"
    root = RAW_ROOT / src
    excluded: list[dict[str, Any]] = []

    download_cached(
        sess,
        root / "license_nps_disclaimer.htm",
        PD_NPS_URL,
        source=src,
        license_id="PD-US",
        license_url=PD_NPS_URL,
        role="license_evidence",
        pause=0.1,
    )

    seed_pages = {
        "isro": "https://www.nps.gov/isro/learn/historyculture/shipwrecks.htm",
        "bisc": "https://www.nps.gov/bisc/learn/historyculture/maritime-heritage-trail.htm",
        "slbe": "https://www.nps.gov/slbe/learn/historyculture/shipwrecks.htm",
        "piro": "https://www.nps.gov/piro/learn/historyculture/shipwrecks.htm",
        "caha": "https://www.nps.gov/caha/learn/historyculture/shipwrecks.htm",
        "caco": "https://www.nps.gov/caco/learn/historyculture/shipwrecks.htm",
    }
    saved = 0
    discovered_sub: dict[str, set[str]] = {k: set() for k in seed_pages}
    for park, url in seed_pages.items():
        dest = root / "pages" / park / slug_from_url(url)
        m = acquire_screened_html(
            sess,
            dest,
            url,
            source=src,
            license_id="PD-US",
            license_url=PD_NPS_URL,
            excluded_log=excluded,
            pause=0.2,
            extra={"park": park, "is_index": True},
        )
        if m:
            saved += 1
            soup = BeautifulSoup(dest.read_bytes().decode("utf-8", errors="replace"), "html.parser")
            main = soup.find("main") or soup.find(id="main") or soup.body
            if main:
                for a in main.find_all("a", href=True):
                    full = urljoin(url, a["href"]).split("#")[0].split("?")[0]
                    if re.search(rf"/{park}/learn/historyculture/[^/]+\.htm$", full, re.I):
                        if not re.search(r"/(?:index|shipwrecks|shipwrecks-sources|submerged_faq|maritime-heritage-trail|fowey-rocks-lighthouse)\.htm$", full, re.I):
                            discovered_sub[park].add(full)
                    elif re.search(r"/articles/000/[^/]*(?:wreck|ship|ss-|uss-)[^/]*\.htm$", full, re.I):
                        discovered_sub[park].add(full)

    # Fetch discovered individual vessel subpages (including ISRO 10 ships & BISC 5 ships)
    for park, urls in discovered_sub.items():
        for u in sorted(urls):
            dest = root / "pages" / park / slug_from_url(u)
            m = acquire_screened_html(
                sess,
                dest,
                u,
                source=src,
                license_id="PD-US",
                license_url=PD_NPS_URL,
                excluded_log=excluded,
                pause=0.2,
                extra={"park": park, "is_index": False},
            )
            if m:
                saved += 1
        print(f"  [{src}] {park}: subpages={len(urls)}", flush=True)

    atomic_write(
        root / "screening_excluded.json",
        (json.dumps(excluded, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    return {"source": src, "license_id": "PD-US", "saved_pages": saved, "excluded_pages": len(excluded)}


def acquire_ca_crhp(sess) -> dict[str, Any]:
    """Canadian Register of Historic Places (federal dataset) — explicit OGL-Canada (isolated)."""
    src = "ca_crhp_ogl"
    root = RAW_ROOT / src
    pkg_id = "e9385d68-ce65-46fa-a9fc-1b1f377f3f5d"
    pkg_meta = download_cached(
        sess,
        root / "license_open_canada_package.json",
        f"https://open.canada.ca/data/api/3/action/package_show?id={pkg_id}",
        source=src,
        license_id="OGL-Canada",
        license_url=OGL_CA_URL,
        role="license_evidence",
        expect_json=True,
    )
    pkg = json.loads(Path(pkg_meta["local_path"]).read_text(encoding="utf-8"))["result"]
    if pkg.get("license_id") != "ca-ogl-lgo":
        raise ValueError(f"Unexpected CRHP license_id: {pkg.get('license_id')}")
    download_cached(
        sess,
        root / "license_ogl_canada.html",
        OGL_CA_URL,
        source=src,
        license_id="OGL-Canada",
        license_url=OGL_CA_URL,
        role="license_evidence",
    )
    xlsx_url = (
        "https://open.canada.ca/data/dataset/e9385d68-ce65-46fa-a9fc-1b1f377f3f5d/"
        "resource/7e691189-5c74-4fb4-866c-5389d5abfa48/download/"
        "rclp-crhp-2026-12-12-donnees-federales-federal-data.xlsx"
    )
    m = download_cached(
        sess,
        root / "rclp-crhp-2026-12-12-donnees-federales-federal-data.xlsx",
        xlsx_url,
        source=src,
        license_id="OGL-Canada",
        license_url=OGL_CA_URL,
        role="data",
        expect_zip=True,
    )
    print(f"  [{src}] OK CRHP xlsx ({m['bytes']} B, license=ca-ogl-lgo)", flush=True)
    return {"source": src, "license_id": "OGL-Canada", "bytes": m["bytes"]}


def acquire_nhhc_danfs_gpo(sess) -> dict[str, Any]:
    """U.S. Navy DANFS Vols. I-VIII (1959-1981 U.S. G.P.O. print scans, OCR text) — PD-US.

    Note: live history.navy.mil returns HTTP 404 (awselb/2.0). Official U.S. Navy Dept. /
    U.S. G.P.O. volumes digitized by Univ. of Florida Smathers Libraries on Internet Archive
    (unrestricted public access) are U.S. Federal Government works under 17 U.S.C. § 105.
    """
    src = "nhhc_danfs_gpo_pd"
    root = RAW_ROOT / src
    download_cached(
        sess,
        root / "license_usagov_copyright.html",
        PD_DANFS_URL,
        source=src,
        license_id="PD-US",
        license_url=PD_DANFS_URL,
        role="license_evidence",
    )
    vols = [f"dictionaryofamer0{i}wash" for i in range(1, 9)]
    total_bytes = 0
    for vid in vols:
        meta_j = download_cached(
            sess,
            root / "volumes" / f"{vid}_ia_metadata.json",
            f"https://archive.org/metadata/{vid}",
            source=src,
            license_id="PD-US",
            license_url=PD_DANFS_URL,
            role="metadata",
            expect_json=True,
            pause=0.3,
        )
        mobj = json.loads(Path(meta_j["local_path"]).read_text(encoding="utf-8")).get("metadata", {})
        if mobj.get("access-restricted-item"):
            raise ValueError(f"IA volume {vid} is unexpectedly access-restricted")
        txt_m = download_cached(
            sess,
            root / "volumes" / f"{vid}_djvu.txt",
            f"https://archive.org/download/{vid}/{vid}_djvu.txt",
            source=src,
            license_id="PD-US",
            license_url=PD_DANFS_URL,
            role="data",
            pause=0.5,
            timeout=(20, 240),
        )
        total_bytes += txt_m["bytes"]
        print(f"  [{src}] OK {vid}_djvu.txt ({txt_m['bytes']} B, vol={mobj.get('volume')})", flush=True)
    return {"source": src, "license_id": "PD-US", "volumes": len(vols), "total_txt_bytes": total_bytes}


EXCLUDED_SOURCES = [
    {
        "region": "Canada (Nova Scotia)",
        "source": "On the Rocks: Shipwrecks of Nova Scotia / Marine Heritage Shipwrecks Database",
        "url": "https://maritimemuseum.novascotia.ca/shipwrecks-database",
        "status": "ALREADY_IN_CORE_NO_DUPLICATE",
        "license": "Open Government Licence - Nova Scotia",
        "reason": "Verified live: ArcGIS Experience eac46ae693a3468994ae0697a0c03f40 -> WebMap 96dd9aa43f904ec996dfa1ffae531679 -> sole layer CUL_NS_Shipwrecks_WM84_PROD/FeatureServer/0 (4,940 features, 0 attachments, 0 related tables). Identical to data/raw/regional/ca_ns_marine/ already ingested in Core. Socrata CSV rq3a-h5hk drops Story/Description/Remarks fields (0/0/4 non-empty vs 100/169/1,145 in ArcGIS).",
    },
    {
        "region": "Canada (Nova Scotia — Private)",
        "source": "Nova Scotia Shipwreck Mapping Project (nsshipwrecks.ca)",
        "url": "https://nsshipwrecks.ca/",
        "status": "EXCLUDED_NO_OPEN_LICENSE",
        "reason": "Private WordPress project with no explicit CC BY/CC0/OGL/PD license.",
    },
    {
        "region": "Canada (Federal — TSB)",
        "source": "Transportation Safety Board MARSIS Marine Occurrence Data (1995-present)",
        "url": "https://open.canada.ca/data/en/dataset/ad8d1b73-df09-4521-9bdb-61c529328218",
        "status": "BLOCKED_403_WAF",
        "license": "Open Government Licence - Canada (ca-ogl-lgo)",
        "reason": "Download host www.tsb.gc.ca returns HTTP 403 (Microsoft-Azure-Application-Gateway/v2) on both MARSISdb-dd.csv and occurrence/vessel CSVs; also covers modern 1995-present operational safety occurrences rather than historical shipwrecks.",
    },
    {
        "region": "Canada (Federal — LAC)",
        "source": "Library and Archives Canada — Shipwreck Investigations & Open Data",
        "url": "https://recherche-collection-search.bac-lac.gc.ca/eng/home/index",
        "status": "BLOCKED_403_502_NO_BULK_DATASET",
        "reason": "Open Canada organization lac-bac lists 69 datasets (all administrative, 0 shipwreck/marine datasets). Legacy bac-lac.gc.ca/library-archives.canada.ca returned HTTP 502; collection search returned HTTP 403.",
    },
    {
        "region": "Canada (Federal — Transport Canada)",
        "source": "Wrecked, Abandoned or Hazardous Vessels Act (WAHVA) Public Record",
        "url": "https://problem-vessels-public-record.tc.canada.ca",
        "status": "EXCLUDED_OUT_OF_SCOPE_MODERN_DERELICTS",
        "license": "Open Government Licence - Canada (ca-ogl-lgo)",
        "reason": "Modern regulatory notices for abandoned/problem vessels, not historical shipwreck narratives.",
    },
    {
        "region": "Canada (Federal — Parks Canada)",
        "source": "Parks Canada HMS Erebus / HMS Terror Survey Reports",
        "url": "https://open.canada.ca/data/en/dataset/00311a21-c6da-4b3d-98be-7cdea45af4bb",
        "status": "EXCLUDED_SITE_SPECIFIC_PDFS",
        "license": "Open Government Licence - Canada (ca-ogl-lgo)",
        "reason": "Only 2 vessels (6 annual archaeological PDFs); both vessels' official bilingual heritage narratives are already captured in ca_crhp_ogl (ID 19683).",
    },
    {
        "region": "Canada (British Columbia)",
        "source": "BC Data Catalogue — Shipwreck Point Locations",
        "url": "https://catalogue.data.gov.bc.ca/api/3/action/package_show?id=shipwreck-point-locations",
        "status": "EXCLUDED_LICENSE",
        "license": "Access Only (ID 22)",
        "reason": "Verified live: Access Only license prohibits copying/redistribution.",
    },
    {
        "region": "Canada (Quebec)",
        "source": "Données Québec / MCC (ISAQ & SPCL & RPCQ)",
        "url": "https://www.donneesquebec.ca/",
        "status": "NO_OPEN_SHIPWRECK_CATALOG",
        "license": "CC BY 4.0 (portal datasets)",
        "reason": "CKAN queries for epave/épave/naufrage return 0 datasets; spcl_xsl.csv and sad-site-archeologique.csv contain 0 shipwreck catalogs.",
    },
    {
        "region": "Canada (Ontario)",
        "source": "Ontario Data Catalogue — Ontario Hydro Network & Cultural Heritage Value",
        "url": "https://data.ontario.ca/",
        "status": "NO_NARRATIVE_OR_CLOSED",
        "reason": "Cultural heritage value is other-closed; Ontario Hydro Network (OGL-ON-1.0) is bare hydrographic geometry without historical shipwreck narratives; Borealis Lake Ontario (44 anonymous points) is already in data/raw/regional/gl_lake_ontario.",
    },
    {
        "region": "Canada (NL, NB, PEI, AB, SK, YT)",
        "source": "Provincial & territorial open data portals and MUN Maritime History Archive",
        "url": "https://open.canada.ca/",
        "status": "NO_OPEN_CATALOG_OR_UNAVAILABLE",
        "reason": "0 open shipwreck narrative datasets on open.canada.ca, NL, NB, PEI; Yukon/Alberta returned HTTP 403; Saskatchewan HTTP 502; mha.mun.ca timed out.",
    },
    {
        "region": "US (NOAA — AWOIS & ENC & RULET & FKNMS)",
        "source": "NOAA AWOIS, ENC Direct, FKNMS Trail points, and RULET 2013 PDFs",
        "url": "https://www.nauticalcharts.noaa.gov/data/wrecks-and-obstructions.html",
        "status": "ALREADY_IN_REPO_NO_DUPLICATE",
        "license": "PD-US",
        "reason": "AWOIS (6,191 admitted), ENC (18,876 admitted), FKNMS geometry (9 admitted) are already in Core; 38 clean RULET PDFs (of 89; 51 excluded) are already in data/raw/gold_search/rulet_pdfs/. MarineCadastre WreckAndObstruction.zip returned HTTP 404.",
    },
    {
        "region": "US (NOAA — Thunder Bay POI AGOL)",
        "source": "Points of Interest Thunder Bay (AGOL 10c872aa81d547cdae938d8e557c4fcf)",
        "url": "https://www.arcgis.com/home/item.html?id=10c872aa81d547cdae938d8e557c4fcf",
        "status": "EXCLUDED_GENERATIVE_AI_TEXT",
        "reason": "Official AGOL item licenseInfo explicitly discloses: 'This story's description and tags were created with the assistance of Generative AI.' Excluded to preserve real historical narratives only.",
    },
    {
        "region": "US (NOAA — Stellwagen Sites AGOL)",
        "source": "Stellwagen Shipwreck Sites 2020 (AGOL 8a5f384811db41aba608c256fc222ce9)",
        "url": "https://www.arcgis.com/home/item.html?id=8a5f384811db41aba608c256fc222ce9",
        "status": "EXCLUDED_NO_NARRATIVES",
        "reason": "11 rows containing only VesselName, Status, coordinates, and fathoms — 0 narrative text fields.",
    },
    {
        "region": "US (BOEM — Alaska 2024-011)",
        "source": "OCS Study BOEM 2024-011 (Gray & Pape, Inc., Contract 140M0121F0047)",
        "url": "https://espis.boem.gov/Final%20Reports/BOEM_2024-011.pdf",
        "status": "EXCLUDED_CONTRACTOR_RIGHTS_AND_NO_PUBLIC_TABLE",
        "reason": "Authored by private contractor (Gray & Pape, Inc. under federal contract, not federal employees under 17 U.S.C. § 105 directly); updated shipwreck geodatabase is not released in bulk (NHPA § 304).",
    },
    {
        "region": "US (BOEM — Atlantic / Gulf / Pacific OCS Databases)",
        "source": "BOEM Atlantic Shipwreck Database (ASD), Gulf & Pacific OCS Shipwreck Databases",
        "url": "https://www.boem.gov/environment/historic-shipwrecks-gulf-america",
        "status": "RESTRICTED_NO_BULK_PUBLIC_TABLE",
        "reason": "Underlying regional shipwreck tables/coordinates are withheld under NHPA § 304 and OCS archaeological protection rules; ESPIS reports are contractor-authored studies.",
    },
    {
        "region": "US (NHHC — Live Website)",
        "source": "Naval History and Heritage Command (history.navy.mil)",
        "url": "https://www.history.navy.mil/",
        "status": "UNAVAILABLE_404_AWSELB",
        "reason": "All live requests to www.history.navy.mil (including root '/') returned HTTP 404 from awselb/2.0. Official 1959-1981 U.S. Navy GPO print editions of DANFS were acquired instead in nhhc_danfs_gpo_pd/.",
    },
    {
        "region": "US (NPS — NRHP Excel & IRMA DataStore)",
        "source": "NPS National Register of Historic Places (listed XLSX) & IRMA DataStore",
        "url": "https://www.nps.gov/subjects/nationalregister/data-downloads.htm",
        "status": "NO_NARRATIVES_OR_502",
        "license": "PD-US",
        "reason": "NRHP Excel (100,866 rows; 217 shipwreck/wreck, 297 vessel-like; 130 restricted address) is an index with 0 narrative columns (already audited in GOLD_SEARCH.md). irma.nps.gov/DataStore returned HTTP 502; public-nps.opendata.arcgis.com returned HTTP 500.",
    },
    {
        "region": "US (USCG — Historian's Office & MISLE)",
        "source": "US Coast Guard Historian's Office & MISLE",
        "url": "https://www.history.uscg.mil/",
        "status": "BLOCKED_403",
        "reason": "history.uscg.mil returned HTTP 403 Access Denied (and homeport/dco MISLE previously failed 502/403 in GOLD_SEARCH.md).",
    },
    {
        "region": "US (Great Lakes Libraries — BGSU)",
        "source": "Bowling Green State University — Historical Collections of the Great Lakes",
        "url": "https://greatlakes.bgsu.edu/",
        "status": "EXCLUDED_NO_OPEN_LICENSE",
        "reason": "No explicit CC BY/CC0/OGL/PD license for database texts/compilations; robots.txt blocks automated/AI crawlers; institutional copyright & permission terms apply.",
    },
    {
        "region": "US (Great Lakes Libraries — Alpena)",
        "source": "Alpena County George N. Fletcher Public Library (greatlakeships.org)",
        "url": "https://greatlakeships.org/",
        "status": "BLOCKED_403_AND_NO_OPEN_LICENSE",
        "reason": "Returned HTTP 403 live; no explicit CC BY/CC0/OGL/PD bulk data license.",
    },
    {
        "region": "US (Great Lakes — Wisconsin Shipwrecks)",
        "source": "Wisconsin's Great Lakes Shipwrecks (WI Historical Society & UW Sea Grant)",
        "url": "https://www.wisconsinshipwrecks.org/",
        "status": "EXCLUDED_COPYRIGHT",
        "license": "© 2026 Wisconsin Sea Grant, Wisconsin Historical Society",
        "reason": "Explicit institutional copyright footer; not CC BY/CC0/OGL/PD.",
    },
    {
        "region": "Canada/US (Great Lakes — MHGL)",
        "source": "Maritime History of the Great Lakes (maritimehistoryofthegreatlakes.ca)",
        "url": "https://www.maritimehistoryofthegreatlakes.ca/",
        "status": "BLOCKED_403_AND_NO_OPEN_LICENSE",
        "reason": "Returned HTTP 403 live; no explicit CC BY/CC0/OGL/PD bulk data license.",
    },
    {
        "region": "US (Great Lakes — Swayze / Baillod)",
        "source": "David Swayze Great Lakes Shipwreck File",
        "url": "https://www.baillod.com/",
        "status": "EXCLUDED_COPYRIGHT",
        "license": "Copyright © 2010 by Brendon Baillod",
        "reason": "greatlakesshipwreckfile.org returned HTTP 502; baillod.com carries explicit copyright notice, no CC/PD license.",
    },
    {
        "region": "US/Canada (Great Lakes — Other Libraries & Museums)",
        "source": "UDM Dowling Collection, Milwaukee PL GLMC, UW-La Crosse, Toronto PL, GLSHS, MNHS, Save Ontario Shipwrecks",
        "url": "https://www.shipwreckmuseum.com/",
        "status": "EXCLUDED_COPYRIGHT_OR_UNAVAILABLE",
        "reason": "GLSHS ('© Copyright 2026 | All Rights Reserved') and MNHS ('© 2026') are copyrighted; Toronto PL HTTP 403; Save Ontario Shipwrecks HTTP 502; UDM/MPL/UW-La Crosse have no explicit CC BY/CC0/OGL/PD shipwreck narrative dataset.",
    },
    {
        "region": "US (Coastal States & Alaska Private Mirror)",
        "source": "CA State Lands Commission, FL Museums in the Sea / BAR, TX THC, VA DHR, MA BUAR, alaskashipwreck.com",
        "url": "https://www.slc.ca.gov/shipwrecks/",
        "status": "EXCLUDED_COPYRIGHT_OR_RESTRICTED",
        "reason": "CSLC ('Copyright © State of California'), FL Museums in the Sea ('©2026'), TX THC ('© 2026'), VA DHR ('Copyright © All Rights Reserved') lack explicit CC BY/CC0/OGL/PD; FL BAR, MA BUAR, and alaskashipwreck.com returned HTTP 403.",
    },
    {
        "region": "Mexico",
        "source": "datos.gob.mx (CKAN)",
        "url": "https://api.datos.gob.mx/",
        "status": "UNAVAILABLE_502_404",
        "reason": "Public CKAN API endpoints returned HTTP 502/404 live.",
    },
    {
        "region": "Global (Prohibited Secondary Sources)",
        "source": "wrecksite.eu, GMWD, uboat.net",
        "url": "PROHIBITED_NOT_ACCESSED",
        "status": "EXCLUDED_POLICY",
        "reason": "Explicitly forbidden by task mandate and repository protocol; zero requests sent (enforced in code via FORBIDDEN_HOST_RE).",
    },
]


def write_manifest() -> dict[str, Any]:
    entries = []
    sha_lines = []
    for p in sorted(RAW_ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(RAW_ROOT).as_posix()
        if rel in ("MANIFEST.json", "SHA256SUMS.txt", "VERIFICATION_SUMMARY.json"):
            continue
        if rel.endswith(".part"):
            continue
        size = p.stat().st_size
        digest = sha256_file(p)
        entries.append({"path": rel, "bytes": size, "sha256": digest})
        sha_lines.append(f"{digest}  {rel}")

    total_bytes = sum(e["bytes"] for e in entries)
    if total_bytes > MAX_BYTES:
        raise RuntimeError(f"Total extra_na bytes {total_bytes} exceeds 1 GiB ({MAX_BYTES})")

    manifest = {
        "generated_utc": utc_now(),
        "root": str(RAW_ROOT),
        "max_budget_bytes": MAX_BYTES,
        "total_bytes": total_bytes,
        "total_mib": round(total_bytes / (1024 * 1024), 3),
        "budget_pct": round(100.0 * total_bytes / MAX_BYTES, 3),
        "file_count": len(entries),
        "files": entries,
    }
    atomic_write(
        RAW_ROOT / "MANIFEST.json",
        (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    atomic_write(RAW_ROOT / "SHA256SUMS.txt", ("\n".join(sha_lines) + "\n").encode("utf-8"))
    return manifest


def run_acquire(only: set[str] | None = None) -> dict[str, Any]:
    RAW_ROOT.mkdir(parents=True, exist_ok=True)
    sess = make_session()
    jobs = [
        ("boem_alaska_pd", acquire_boem_alaska),
        ("boem_vam_pd", acquire_boem_vam),
        ("noaa_onms_pd", acquire_noaa_onms),
        ("nps_shipwrecks_pd", acquire_nps_shipwrecks),
        ("ca_crhp_ogl", acquire_ca_crhp),
        ("nhhc_danfs_gpo_pd", acquire_nhhc_danfs_gpo),
    ]
    results = {}
    for name, fn in jobs:
        if only and name not in only:
            continue
        print(f"=== Acquiring {name} ===", flush=True)
        results[name] = fn(sess)

    atomic_write(
        RAW_ROOT / "EXCLUDED_SOURCES.json",
        (json.dumps(EXCLUDED_SOURCES, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    atomic_write(
        RAW_ROOT / "ACQUIRE_REPORT.json",
        (json.dumps({"generated_utc": utc_now(), "results": results}, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    manifest = write_manifest()
    print(
        f"=== DONE: {manifest['file_count']} files, {manifest['total_mib']} MiB "
        f"({manifest['budget_pct']}% of 1 GiB) ===",
        flush=True,
    )
    return results
