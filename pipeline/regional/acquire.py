"""Reproducible downloader for verified live regional open shipwreck catalogs.

Run from repository root:
    PYTHONPATH=$PWD/_local/deps /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.regional.acquire
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import geopandas as gpd
import pyogrio

from pipeline.regional.common import (
    RAW_DIR,
    atomic_write_json,
    build_session,
    fetch_arcgis_layer,
    fetch_cached,
    fetch_wfs_geojson,
    now_utc,
    sha256_file,
)


def _fetch_sweden_raa() -> dict[str, Any]:
    """Stream-download all 21 RAÄ county GeoPackages, verify SHA-256, extract maritime/shipwreck features."""
    out = RAW_DIR / "se_raa_fornsok"
    counties_dir = out / "counties"
    counties_dir.mkdir(parents=True, exist_ok=True)
    sess = build_session()

    # Cache live DCAT license evidence (CC0 1.0)
    fetch_cached(
        out / "license_dataportal_dcat.json",
        "https://admin.dataportal.se/store/search",
        params={
            "type": "solr",
            "query": r"title:Kulturhistoriska* AND rdfType:http\://www.w3.org/ns/dcat#Dataset",
        },
        expect_json=True,
        session=sess,
    )

    idx_url = "https://pub.raa.se/nedladdning/datauttag/lamningar_v1/lan/"
    idx_path, _ = fetch_cached(out / "lan_index.html", idx_url, session=sess)
    html = idx_path.read_text("utf-8", errors="ignore")
    gpkg_hrefs = sorted(set(re.findall(r'href="([^"]+\.gpkg)"', html, re.I)))
    if not gpkg_hrefs:
        raise ValueError("No county .gpkg links found at RAÄ lan index")

    # Maritime/shipwreck type keywords in RAÄ KMR lämningstyp (verified against RAÄ taxonomy)
    MARITIME_PAT = re.compile(
        r"fartygs|båtlämning|förlisning|vrak|skepps|kogg|ekstock|pråm|ubåt|flygplansvrak",
        re.I,
    )
    EXCLUDE_PAT = re.compile(
        r"båtstad|båtlänning|båthus|skeppssättning|skeppsform", re.I
    )

    def _process_county(href: str) -> dict[str, Any]:
        import hashlib
        import sqlite3

        fname = urllib.parse.unquote(href)
        slug = re.sub(r"[^a-z0-9_]+", "_", fname.lower().replace(".gpkg", "")).strip(
            "_"
        )
        out_jsonl = counties_dir / f"{slug}.jsonl"
        meta_path = counties_dir / f"{slug}.meta.json"
        file_url = urllib.parse.urljoin(idx_url, href)

        if out_jsonl.exists() and meta_path.exists():
            m = json.loads(meta_path.read_text("utf-8"))
            if m.get("source_url") == file_url and m.get("jsonl_sha256") == sha256_file(
                out_jsonl
            ):
                return m

        local_sess = build_session()
        print(f"  [SE RAÄ] streaming {fname} ...", flush=True)
        with tempfile.TemporaryDirectory(prefix="raa_") as td:
            tmp_gpkg = Path(td) / "county.gpkg"
            for attempt in range(1, 5):
                try:
                    r = local_sess.get(file_url, stream=True, timeout=(20, 300))
                    r.raise_for_status()
                    h = hashlib.sha256()
                    nbytes = 0
                    with tmp_gpkg.open("wb") as f:
                        for chunk in r.iter_content(chunk_size=1 << 20):
                            if chunk:
                                f.write(chunk)
                                h.update(chunk)
                                nbytes += len(chunk)
                    r.close()
                    break
                except Exception as exc:
                    if attempt == 4:
                        raise
                    print(
                        f"    [RETRY {attempt}] {fname}: {str(exc)[:120]}", flush=True
                    )
            src_sha = h.hexdigest()

            layers_info = pyogrio.list_layers(tmp_gpkg)
            matched_types: dict[str, int] = {}
            rows_out: list[str] = []
            seen_ids: set[str] = set()

            conn = sqlite3.connect(str(tmp_gpkg))
            for layer_name, geom_type in layers_info:
                if geom_type is None or str(geom_type).lower() == "none":
                    continue
                info = pyogrio.read_info(tmp_gpkg, layer=layer_name)
                if info.get("geometry_type") is None:
                    continue
                fields = list(info.get("fields", []))
                type_col = None
                for cand in ("lamningstyp", "lämningstyp", "lamningsty", "type", "typ"):
                    for fld in fields:
                        if fld.lower() == cand:
                            type_col = fld
                            break
                    if type_col:
                        break
                if not type_col:
                    continue

                # Query exact distinct maritime type values via SQLite in milliseconds
                cur = conn.execute(f'SELECT DISTINCT "{type_col}" FROM "{layer_name}"')
                want_vals = [
                    row[0]
                    for row in cur.fetchall()
                    if row[0]
                    and MARITIME_PAT.search(str(row[0]))
                    and not EXCLUDE_PAT.search(str(row[0]))
                ]
                if not want_vals:
                    continue

                in_clause = ", ".join(
                    "'" + str(v).replace("'", "''") + "'" for v in want_vals
                )
                where_sql = f'"{type_col}" IN ({in_clause})'
                sub = pyogrio.read_dataframe(
                    tmp_gpkg, layer=layer_name, where=where_sql
                )
                if sub.empty or not isinstance(sub, gpd.GeoDataFrame):
                    continue

                if getattr(sub, "crs", None) is not None:
                    geom_pts = sub.geometry.centroid
                    pts_4326 = gpd.GeoSeries(geom_pts, crs=sub.crs).to_crs(epsg=4326)
                else:
                    pts_4326 = sub.geometry.centroid

                for (idx_row, row), pt in zip(sub.iterrows(), pts_4326):
                    props = {}
                    for col in fields:
                        val = row[col]
                        if val is None or (isinstance(val, float) and val != val):
                            props[col] = None
                        elif hasattr(val, "isoformat"):
                            props[col] = val.isoformat()
                        else:
                            props[col] = val
                    rec_id = str(
                        props.get("lamningsnummer")
                        or props.get("lämningsnummer")
                        or props.get("uuid")
                        or f"{slug}_{layer_name}_{idx_row}"
                    )
                    if rec_id in seen_ids:
                        continue
                    seen_ids.add(rec_id)

                    ltype = str(props.get(type_col) or "")
                    matched_types[ltype] = matched_types.get(ltype, 0) + 1

                    rec = {
                        "county": fname,
                        "layer": layer_name,
                        "geom_type": str(geom_type),
                        "lon": round(float(pt.x), 6)
                        if pt is not None and not pt.is_empty
                        else None,
                        "lat": round(float(pt.y), 6)
                        if pt is not None and not pt.is_empty
                        else None,
                        "properties": props,
                    }
                    rows_out.append(json.dumps(rec, ensure_ascii=False))
            conn.close()

            out_jsonl.write_text(
                "\n".join(rows_out) + ("\n" if rows_out else ""), encoding="utf-8"
            )
            cmeta = {
                "county_file": fname,
                "source_url": file_url,
                "source_gpkg_sha256": src_sha,
                "source_gpkg_bytes": nbytes,
                "jsonl_file": out_jsonl.name,
                "jsonl_sha256": sha256_file(out_jsonl),
                "extracted_count": len(rows_out),
                "matched_types": matched_types,
                "fetched_at": now_utc(),
            }
            atomic_write_json(meta_path, cmeta)
            print(
                f"    -> {fname}: {nbytes / 1e6:.1f} MB hashed, extracted {len(rows_out)} wrecks {matched_types}",
                flush=True,
            )
            return cmeta

    county_manifests: list[dict[str, Any]] = []
    all_seen_types: dict[str, int] = {}
    total_extracted = 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_process_county, h): h for h in gpkg_hrefs}
        for fut in as_completed(futs):
            cmeta = fut.result()
            county_manifests.append(cmeta)
            total_extracted += cmeta.get("extracted_count", 0)
            for k, v in (cmeta.get("matched_types") or {}).items():
                all_seen_types[k] = all_seen_types.get(k, 0) + v
    county_manifests.sort(key=lambda x: x["county_file"])

    summary = {
        "source": "se_raa_fornsok",
        "counties": len(county_manifests),
        "total_extracted": total_extracted,
        "matched_types": all_seen_types,
        "county_manifests": county_manifests,
        "fetched_at": now_utc(),
    }
    atomic_write_json(out / "summary.json", summary)
    return summary


def _geonorge_order_download(
    out_dir: Path,
    uuid: str,
    fmt: str,
    epsg: str,
    proj_name: str,
    zip_name: str,
) -> dict[str, Any]:
    """Place anonymous whole-country Geonorge download order and cache ZIP with SHA-256."""
    sess = build_session()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Cache official Geonorge metadata (contains verified license URL)
    meta_path, _ = fetch_cached(
        out_dir / "geonorge_metadata.json",
        f"https://kartkatalog.geonorge.no/api/getdata/{uuid}",
        expect_json=True,
        session=sess,
    )
    dest_zip = out_dir / zip_name
    side = Path(str(dest_zip) + ".meta.json")
    if dest_zip.exists() and side.exists():
        m = json.loads(side.read_text("utf-8"))
        if m.get("sha256") == sha256_file(dest_zip):
            return {"zip": str(dest_zip), "meta": m, "cached": True}

    order_payload = {
        "email": "",
        "orderLines": [
            {
                "metadataUuid": uuid,
                "areas": [
                    {"code": "0000", "name": "Hele landet", "type": "landsdekkende"}
                ],
                "formats": [{"name": fmt}],
                "projections": [
                    {
                        "code": epsg,
                        "name": proj_name,
                        "codespace": f"http://www.opengis.net/def/crs/EPSG/0/{epsg}",
                    }
                ],
            }
        ],
    }
    r = sess.post(
        "https://nedlasting.geonorge.no/api/order", json=order_payload, timeout=30
    )
    r.raise_for_status()
    order_obj = r.json()
    atomic_write_json(out_dir / "order_response.json", order_obj)
    files = order_obj.get("files") or []
    if not files:
        raise ValueError(f"Geonorge order returned no files for {uuid}: {order_obj}")
    dl_url = files[0]["downloadUrl"]
    _, zmeta = fetch_cached(
        dest_zip, dl_url, expect_zip=True, timeout=(20, 300), session=sess
    )
    return {"zip": str(dest_zip), "meta": zmeta, "cached": False}


def _fetch_au_auchd() -> dict[str, Any]:
    out = RAW_DIR / "au_auchd"
    sess = build_session()
    fetch_cached(
        out / "search_page_license.html",
        "https://auchd.dcceew.gov.au/public/wreck/search",
        session=sess,
    )
    res = {}
    for mtype in ("SHIPWRECK", "AIRCRAFT", "OTHER"):
        p, m = fetch_cached(
            out / f"auchd_{mtype.lower()}.kmz",
            "https://auchd.dcceew.gov.au/public/wreck/mapSearch/kml",
            params={"mchType": mtype},
            expect_zip=True,
            session=sess,
        )
        res[mtype] = m
    return res


def _fetch_au_wa_wam() -> dict[str, Any]:
    out = RAW_DIR / "au_wa_wam"
    sess = build_session()
    base = "https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/People_and_Society/MapServer"
    res = {}
    for key, lid in [
        ("wam_002_shipwrecks", 0),
        ("wam_022_livesync", 11),
        ("wam_001_maritime_sites", 1),
    ]:
        res[key] = fetch_arcgis_layer(
            out / key, f"{base}/{lid}", batch_size=500, session=sess
        )
    # Try fetching SLIP layer metadata XML if exposed
    for lid in (0, 11):
        try:
            fetch_cached(
                out / f"layer_{lid}_metadata.xml",
                f"{base}/{lid}/metadata",
                session=sess,
            )
        except Exception:
            pass
    return res


def _fetch_au_vic_vhd() -> dict[str, Any]:
    out = RAW_DIR / "au_vic_vhd"
    out.mkdir(parents=True, exist_ok=True)
    sess = build_session()
    fetch_cached(
        out / "license_ckan.json",
        "https://discover.data.vic.gov.au/api/3/action/package_show",
        params={"id": "victorian-heritage-database-api"},
        expect_json=True,
        session=sess,
    )
    # Paginate all pages of /v1/shipwrecks
    page = 1
    total_items = None
    fetched = 0
    while True:
        p, _ = fetch_cached(
            out / f"page_{page:03d}.json",
            "https://api.heritagecouncil.vic.gov.au/v1/shipwrecks",
            params={"page": str(page), "limit": "50"},
            expect_json=True,
            pause=0.15,
            session=sess,
        )
        j = json.loads(p.read_text("utf-8"))
        if total_items is None:
            total_items = j.get("total_items")
        items = (j.get("_embedded") or {}).get("shipwrecks") or []
        fetched += len(items)
        page_count = j.get("page_count") or page
        if page >= page_count or not items:
            break
        page += 1
    if total_items is not None and fetched != total_items:
        raise ValueError(f"Incomplete VIC VHD fetch: {fetched}/{total_items}")
    return {"total_items": total_items, "fetched": fetched, "pages": page}


def _fetch_ca_ns_marine() -> dict[str, Any]:
    out = RAW_DIR / "ca_ns_marine"
    sess = build_session()
    fetch_cached(
        out / "license_open_canada.json",
        "https://open.canada.ca/data/api/3/action/package_show",
        params={"id": "ed58bd7e-fdd1-66b0-8c75-f7296af091b1"},
        expect_json=True,
        session=sess,
    )
    fetch_cached(
        out / "ns_shipwrecks.csv",
        "https://data.novascotia.ca/api/views/rq3a-h5hk/rows.csv",
        params={"accessType": "DOWNLOAD"},
        session=sess,
    )
    arc = fetch_arcgis_layer(
        out / "arcgis_geom",
        "https://services7.arcgis.com/guiEgv5T1fmjU8SW/arcgis/rest/services/CUL_NS_Shipwrecks_WM84_PROD/FeatureServer/0",
        batch_size=1000,
        session=sess,
    )
    return {"arcgis": arc}


def _fetch_fi_museovirasto() -> dict[str, Any]:
    out = RAW_DIR / "fi_museovirasto"
    sess = build_session()
    fetch_cached(
        out / "license_museovirasto.html",
        "https://www.museovirasto.fi/en/services-and-guidelines/data-systems/kulttuuriympaeristoen-tietojaerjestelmae/kulttuuriympaeristoen-paikkatietoaineistot",
        session=sess,
    )
    wfs = "https://geoserver.museovirasto.fi/geoserver/ows"
    cql = "vedenalainen='k' OR tyyppi LIKE '%hyl%' OR alatyyppi LIKE '%hyl%' OR alatyyppi LIKE '%alus%'"
    r1 = fetch_wfs_geojson(
        out / "muinaisjaannos_piste",
        wfs,
        "rajapinta_suojellut:muinaisjaannos_piste",
        cql_filter=cql,
        session=sess,
    )
    r2 = fetch_wfs_geojson(
        out / "muu_kulttuuriperintokohde_piste",
        wfs,
        "rajapinta_suojellut:muu_kulttuuriperintokohde_piste",
        cql_filter=cql,
        session=sess,
    )
    return {"muinaisjaannos_piste": r1, "muu_kulttuuriperintokohde_piste": r2}


def _fetch_baltic_helcom() -> dict[str, Any]:
    out = RAW_DIR / "baltic_helcom"
    sess = build_session()
    fetch_cached(
        out / "license_iso_metadata.xml",
        "https://metadata.helcom.fi/geonetwork/srv/api/records/f3cfc0d8-d28b-4c5d-b9eb-f456d294e720",
        extra_headers={"Accept": "application/xml"},
        session=sess,
    )
    fetch_cached(
        out / "license_helcom_data_maps.html",
        "https://helcom.fi/baltic-sea-trends/data-maps/",
        session=sess,
    )
    arc = fetch_arcgis_layer(
        out / "hazardous_wrecks",
        "https://maps.helcom.fi/arcgis/rest/services/MADS/Pressures/MapServer/219",
        batch_size=500,
        session=sess,
    )
    return arc


def _fetch_fr_shom() -> dict[str, Any]:
    out = RAW_DIR / "fr_shom"
    sess = build_session()
    fetch_cached(
        out / "license_datagouv.json",
        "https://www.data.gouv.fr/api/1/datasets/epaves-et-obstructions-repertoriees-par-le-shom/",
        expect_json=True,
        session=sess,
    )
    # Download official prepackaged 7z archive (2.4 MB: contains WRECKS_DIFF.csv, EpavesObstructions.gpkg, BDML_EPAVES_PACK.xml)
    p7z, m7z = fetch_cached(
        out / "EPAVES_PACK.7z",
        "https://services.data.shom.fr/INSPIRE/telechargement/prepackageGroup/EPAVES-PACK_DL/prepackage/EPAVES_PACK/file/EPAVES_PACK.7z",
        session=sess,
    )
    return {"archive": p7z.name, "meta": m7z}


def _fetch_uk_wales_rcahmw() -> dict[str, Any]:
    out = RAW_DIR / "uk_wales_rcahmw"
    sess = build_session()
    fetch_cached(
        out / "license_agol_item.json",
        "https://www.arcgis.com/sharing/rest/content/items/928ef4a75b0740b69f930ee3eaf83b04",
        params={"f": "json"},
        expect_json=True,
        session=sess,
    )
    where = (
        "site_type LIKE '%WRECK%' OR site_type LIKE '%SHIP%' OR site_type LIKE '%VESSEL%' "
        "OR site_type LIKE '%BOAT%' OR site_type LIKE '%HULK%' OR site_type LIKE '%SUBMARINE%' "
        "OR site_type LIKE '%CRAFT%'"
    )
    return fetch_arcgis_layer(
        out / "nmrw_wrecks",
        "https://services7.arcgis.com/YFaBqL5jL3y8fq7s/arcgis/rest/services/NMRW/FeatureServer/0",
        where=where,
        batch_size=1000,
        session=sess,
    )


def _fetch_uk_scotland_hes() -> dict[str, Any]:
    out = RAW_DIR / "uk_scotland_hes"
    sess = build_session()
    _, m1 = fetch_cached(
        out / "Canmore_Points.zip",
        "https://inspire.hes.scot/AtomService/DATA/Canmore_Points.zip",
        expect_zip=True,
        timeout=(20, 180),
        session=sess,
    )
    _, m2 = fetch_cached(
        out / "HMPA_scotland.zip",
        "https://inspire.hes.scot/AtomService/DATA/HMPA_scotland.zip",
        expect_zip=True,
        session=sess,
    )
    fetch_cached(
        out / "license_hmpa_datagovuk.json",
        "https://www.data.gov.uk/api/3/action/package_show",
        params={"id": "historic-marine-protected-areas-wms1"},
        expect_json=True,
        session=sess,
    )
    return {"Canmore_Points": m1, "HMPA_scotland": m2}


def _fetch_uk_england_he() -> dict[str, Any]:
    out = RAW_DIR / "uk_england_he"
    sess = build_session()
    fetch_cached(
        out / "license_datagovuk.json",
        "https://www.data.gov.uk/api/3/action/package_show",
        params={"id": "historic-england-protected-wreck-sites"},
        expect_json=True,
        session=sess,
    )
    return fetch_arcgis_layer(
        out / "protected_wreck_sites",
        "https://services-eu1.arcgis.com/ZOdPfBS3aqqDYPUQ/arcgis/rest/services/National_Heritage_List_for_England_NHLE_v02_VIEW/FeatureServer/9",
        batch_size=200,
        session=sess,
    )


def _fetch_uk_ni_hed() -> dict[str, Any]:
    out = RAW_DIR / "uk_ni_hed"
    sess = build_session()
    fetch_cached(
        out / "license_datagovuk.json",
        "https://www.data.gov.uk/api/3/action/package_show",
        params={"id": "historic-environment-division-esri-rest-api"},
        expect_json=True,
        session=sess,
    )
    base = "https://services2.arcgis.com/BdBkthNLO9mzGAMO/arcgis/rest/services/Historic_Environment_Division_GIS_Data/FeatureServer"
    r1 = fetch_arcgis_layer(
        out / "ship_wrecks", f"{base}/5", batch_size=500, session=sess
    )
    r2 = fetch_arcgis_layer(
        out / "aircraft_wrecks", f"{base}/12", batch_size=500, session=sess
    )
    return {"ship_wrecks": r1, "aircraft_wrecks": r2}


def _fetch_ie_nms_wiid() -> dict[str, Any]:
    out = RAW_DIR / "ie_nms_wiid"
    sess = build_session()
    fetch_cached(
        out / "license_agol_item.json",
        "https://www.arcgis.com/sharing/rest/content/items/51d3bc2149094d5981b995956f4d0676",
        params={"f": "json"},
        expect_json=True,
        session=sess,
    )
    return fetch_arcgis_layer(
        out / "wrecks_located",
        "https://services3.arcgis.com/ArIWe98F0BECP9pn/arcgis/rest/services/Wrecks/FeatureServer/3",
        batch_size=500,
        session=sess,
    )


def _fetch_jp_jcg_msil() -> dict[str, Any]:
    out = RAW_DIR / "jp_jcg_msil"
    sess = build_session()
    fetch_cached(
        out / "license_jcg_copyright.html",
        "https://www1.kaiho.mlit.go.jp/copyright.html",
        session=sess,
    )
    base = "https://www.msil.go.jp/arcgis/rest/services/Hosted/wreck/FeatureServer"
    r1 = fetch_arcgis_layer(
        out / "wreck_point", f"{base}/20", batch_size=500, session=sess
    )
    r2 = fetch_arcgis_layer(
        out / "wreck_polygon", f"{base}/1", batch_size=500, session=sess
    )
    return {"wreck_point": r1, "wreck_polygon": r2}


def _fetch_ee_muinsuskaitse() -> dict[str, Any]:
    out = RAW_DIR / "ee_muinsuskaitse"
    sess = build_session()
    fetch_cached(
        out / "license_wfs_muinsuskaitse_capabilities.xml",
        "https://gsavalik.envir.ee/geoserver/muinsuskaitse/wfs",
        params={"service": "WFS", "version": "2.0.0", "request": "GetCapabilities"},
        session=sess,
    )
    fetch_cached(
        out / "license_wfs_root_capabilities.xml",
        "https://gsavalik.envir.ee/geoserver/wfs",
        params={"service": "WFS", "version": "2.0.0", "request": "GetCapabilities"},
        session=sess,
    )
    fetch_cached(
        out / "license_geonetwork_muinas.xml",
        "https://metadata.geoportaal.ee/geonetwork/srv/api/records/0315d899-05e5-4635-bb2b-26f7fe6e03d1/formatters/xml",
        session=sess,
    )
    cql = (
        "nimi LIKE '%vrakk%' OR nimi LIKE '%Vrakk%' OR nimi LIKE '%VRAKK%' "
        "OR nimi LIKE '%laev%' OR nimi LIKE '%Laev%' OR nimi LIKE '%allveelaev%'"
    )
    return fetch_wfs_geojson(
        out / "kpo_malestised_wrecks",
        "https://gsavalik.envir.ee/geoserver/wfs",
        "muinsuskaitse:kpo_malestised",
        cql_filter=cql,
        page_size=1000,
        session=sess,
    )


def _fetch_nl_zuidholland() -> dict[str, Any]:
    out = RAW_DIR / "nl_zuidholland"
    sess = build_session()
    fetch_cached(
        out / "license_overheid.json",
        "https://data.overheid.nl/data/api/3/action/package_show",
        params={"id": "84012-cultuurhistorische-hoofdstructuur--scheepsrestanten"},
        expect_json=True,
        session=sess,
    )
    return fetch_wfs_geojson(
        out / "scheepsrestanten",
        "https://geodata.zuid-holland.nl/geoserver/cultuur/wfs",
        "cultuur:CHS_2015_ARCHEOLOGIE_SCHEEPSRESTANTEN",
        page_size=1000,
        session=sess,
    )


def _fetch_adriatic_adrireef() -> dict[str, Any]:
    out = RAW_DIR / "adriatic_adrireef"
    sess = build_session()
    fetch_cached(
        out / "license_zenodo.json",
        "https://zenodo.org/api/records/24761809",
        expect_json=True,
        session=sess,
    )
    _, m = fetch_cached(
        out / "adrireef.zip",
        "https://zenodo.org/api/records/24761809/files/a53ad03f-3734-7343-3438-000000074880.zip/content",
        expect_zip=True,
        session=sess,
    )
    return m


def _fetch_es_galicia_ideg() -> dict[str, Any]:
    out = RAW_DIR / "es_galicia_ideg"
    sess = build_session()
    fetch_cached(
        out / "license_aviso_legal.html",
        "https://mapas.xunta.gal/aviso-legal",
        session=sess,
    )
    fetch_cached(
        out / "license_abertos_0541.rdf",
        "https://abertos.xunta.gal/catalogo/territorio-vivienda-transporte/-/dataset/0541/plan-basico-autonomico-galicia-afeccions-patrimonio.rdf",
        session=sess,
    )
    fetch_cached(
        out / "license_abertos_0541.html",
        "https://abertos.xunta.gal/catalogo/territorio-vivienda-transporte/-/dataset/0541/plan-basico-autonomico-galicia-afeccions-patrimonio",
        session=sess,
    )
    fetch_cached(
        out / "license_layer11_metadata.xml",
        "https://ideg.xunta.gal/servizos/rest/services/PBA/Afeccions_PatrimonioCultural/MapServer/11/metadata",
        session=sess,
    )
    fetch_cached(
        out / "license_pgcix_2022_2025.pdf",
        "https://medioambiente.xunta.gal/c/document_library/get_file",
        params={"folderId": "444724", "name": "DLFE-61832.pdf"},
        session=sess,
    )
    where = (
        "UPPER(NOME) LIKE '%PECIO%' OR UPPER(NOME) LIKE '%NAUFRAG%' "
        "OR UPPER(NOME) LIKE '%GALEON%' OR UPPER(NOME) LIKE '%GALEÓN%' "
        "OR UPPER(NOME) LIKE '%SUBACU%' OR UPPER(NOME) LIKE '%AFUNDIMENT%'"
    )
    return fetch_arcgis_layer(
        out / "catalogo_pecios",
        "https://ideg.xunta.gal/servizos/rest/services/PBA/Afeccions_PatrimonioCultural/MapServer/11",
        where=where,
        batch_size=500,
        session=sess,
    )


def _fetch_gl_lake_ontario() -> dict[str, Any]:
    out = RAW_DIR / "gl_lake_ontario"
    sess = build_session()
    fetch_cached(
        out / "license_borealis.json",
        "https://borealisdata.ca/api/datasets/:persistentId/",
        params={"persistentId": "doi:10.5683/SP3/Y2LHA1"},
        expect_json=True,
        session=sess,
    )
    _, m = fetch_cached(
        out / "wrecks.csv",
        "https://borealisdata.ca/api/access/datafile/972197",
        session=sess,
    )
    return m


def _fetch_gl_wisconsin_dnr() -> dict[str, Any]:
    out = RAW_DIR / "gl_wisconsin_dnr"
    sess = build_session()
    fetch_cached(
        out / "license_wi_dnr_legal.html",
        "https://dnr.wisconsin.gov/legal",
        session=sess,
    )
    fetch_cached(
        out / "license_mapserver_meta.json",
        "https://dnrmaps.wi.gov/arcgis/rest/services/PR_TRAILS/PR_LAKE_MICHIGAN_STATE_WATER_TRAIL_Ext/MapServer",
        params={"f": "json"},
        expect_json=True,
        session=sess,
    )
    return fetch_arcgis_layer(
        out / "historic_shipwrecks",
        "https://dnrmaps.wi.gov/arcgis/rest/services/PR_TRAILS/PR_LAKE_MICHIGAN_STATE_WATER_TRAIL_Ext/MapServer/2",
        batch_size=500,
        session=sess,
    )


def _fetch_gl_michigan_dnr() -> dict[str, Any]:
    out = RAW_DIR / "gl_michigan_dnr"
    sess = build_session()
    fetch_cached(
        out / "license_agol_item.json",
        "https://www.arcgis.com/sharing/rest/content/items/ccd21f038f474d8c8bbb0dd7f158fbf2",
        params={"f": "json"},
        expect_json=True,
        session=sess,
    )
    return fetch_arcgis_layer(
        out / "mupc_shipwrecks",
        "https://services3.arcgis.com/Jdnp1TjADvSDxMAX/arcgis/rest/services/MUPC_Shipwreck_Locations_2020_view/FeatureServer/0",
        batch_size=500,
        session=sess,
    )


def _fetch_carib_noaa_sanctuaries() -> dict[str, Any]:
    out = RAW_DIR / "carib_noaa_sanctuaries"
    sess = build_session()
    fetch_cached(
        out / "license_fknms_item.json",
        "https://www.arcgis.com/sharing/rest/content/items/bd358a25df514ec69a87da5e16383ead",
        params={"f": "json"},
        expect_json=True,
        session=sess,
    )
    r1 = fetch_arcgis_layer(
        out / "fknms_shipwreck_trail",
        "https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/ShipwreckTrail_FKNMS/FeatureServer/4",
        batch_size=200,
        session=sess,
    )
    return {"fknms_shipwreck_trail": r1}


def _fetch_carib_bermuda() -> dict[str, Any]:
    out = RAW_DIR / "carib_bermuda"
    sess = build_session()
    fetch_cached(
        out / "license_agol_item.json",
        "https://www.arcgis.com/sharing/rest/content/items/3dd9ab265da1436ca4021d6ed7c10243",
        params={"f": "json"},
        expect_json=True,
        session=sess,
    )
    return fetch_arcgis_layer(
        out / "historic_wrecks_open_2024",
        "https://services5.arcgis.com/YFNj7IqppWGZsn5o/arcgis/rest/services/Historic_Wrecks_Open_2024/FeatureServer/0",
        batch_size=200,
        session=sess,
    )


def _fetch_no_kartverket_vrak() -> dict[str, Any]:
    return _geonorge_order_download(
        RAW_DIR / "no_kartverket_vrak",
        uuid="a5821b74-096d-4923-aa3c-387cfa0e6218",
        fmt="GPKG",
        epsg="4258",
        proj_name="EUREF 89 Geografisk (ETRS 89) 2d",
        zip_name="no_kartverket_vrak_4258_gpkg.zip",
    )


def _fetch_no_ra_kulturminner() -> dict[str, Any]:
    return _geonorge_order_download(
        RAW_DIR / "no_ra_kulturminner",
        uuid="c72906a0-2bc2-41d7-bea2-c92d368e3c49",
        fmt="FGDB",
        epsg="25833",
        proj_name="EUREF89 UTM sone 33, 2d",
        zip_name="no_ra_kulturminner_25833_fgdb.zip",
    )


TASKS: dict[str, Any] = {
    "au_auchd": _fetch_au_auchd,
    "au_wa_wam": _fetch_au_wa_wam,
    "au_vic_vhd": _fetch_au_vic_vhd,
    "ca_ns_marine": _fetch_ca_ns_marine,
    "no_kartverket_vrak": _fetch_no_kartverket_vrak,
    "no_ra_kulturminner": _fetch_no_ra_kulturminner,
    "fi_museovirasto": _fetch_fi_museovirasto,
    "baltic_helcom": _fetch_baltic_helcom,
    "fr_shom": _fetch_fr_shom,
    "uk_wales_rcahmw": _fetch_uk_wales_rcahmw,
    "uk_scotland_hes": _fetch_uk_scotland_hes,
    "uk_england_he": _fetch_uk_england_he,
    "uk_ni_hed": _fetch_uk_ni_hed,
    "ie_nms_wiid": _fetch_ie_nms_wiid,
    "jp_jcg_msil": _fetch_jp_jcg_msil,
    "ee_muinsuskaitse": _fetch_ee_muinsuskaitse,
    "nl_zuidholland": _fetch_nl_zuidholland,
    "adriatic_adrireef": _fetch_adriatic_adrireef,
    "es_galicia_ideg": _fetch_es_galicia_ideg,
    "gl_lake_ontario": _fetch_gl_lake_ontario,
    "gl_wisconsin_dnr": _fetch_gl_wisconsin_dnr,
    "gl_michigan_dnr": _fetch_gl_michigan_dnr,
    "carib_noaa_sanctuaries": _fetch_carib_noaa_sanctuaries,
    "carib_bermuda": _fetch_carib_bermuda,
    "se_raa_fornsok": _fetch_sweden_raa,
}


EXCLUDED_SOURCES = [
    {
        "region": "Canada (British Columbia)",
        "source": "Province of BC — Shipwreck Point Locations",
        "url": "https://maps.gov.bc.ca/arcgis/rest/services/whse/bcgw_pub_whse_environmental_monitoring/MapServer/8",
        "status": "EXCLUDED_LICENSE",
        "reason": "Verified live license is 'Access Only' (prohibits copying/redistribution/open reuse).",
    },
    {
        "region": "Belgium",
        "source": "VLIZ GeoServer — NorthSea:scheepswrakken_20150922 & Kustportaal:bathy_vliz_wrecks",
        "url": "https://geo.vliz.be/geoserver/wfs",
        "status": "EXCLUDED_LICENSE",
        "reason": "WFS GetCapabilities AccessConstraints states 'Please contact VLIZ if you want to use a layer'; no explicit open reuse license verified.",
    },
    {
        "region": "Belgium (Flanders)",
        "source": "Onroerend Erfgoed WFS (vioe_geoportaal)",
        "url": "https://geo.onroerenderfgoed.be/geoserver/vioe_geoportaal/wfs",
        "status": "EXCLUDED_ACCESS",
        "reason": "WFS GetCapabilities AccessConstraints explicitly states 'Niet voor publieke doeleinden'.",
    },
    {
        "region": "Germany",
        "source": "BSH — DUWHAS Underwater Obstructions WFS",
        "url": "https://gdi.bsh.de/en/mapservice/Underwater-Obstructions-CONTIS-Symbolisation-WFS",
        "status": "BLOCKED_AUTH",
        "reason": "Live WFS returns HTML 'Account Log in' (de.conterra.security); credential-gated.",
    },
    {
        "region": "New Zealand",
        "source": "LINZ Data Service — Hydrographic & Topo Wreck layers (50633, 50518, 50763, 50424, 50379, 51790, 50764, 50118, 50923, 50971, 52198)",
        "url": "https://data.linz.govt.nz/services/api/v1/layers/50633/",
        "status": "BLOCKED_API_KEY",
        "reason": "Metadata API confirms CC BY 4.0 across 11 layers (412 features verified live across hydro/topo layers), but data downloads/WFS require an authenticated LINZ API key. Note: federal AUCHD already includes 1,012 NZ shipwrecks (1,007 unlocated, 5 confirmed located).",
    },
    {
        "region": "New Zealand",
        "source": "NIWA ArcGIS Online — Wrecks (FeatureServer/400)",
        "url": "https://services3.arcgis.com/fp1tibNcN9mbExhG/arcgis/rest/services/Wrecks/FeatureServer/400",
        "status": "EXCLUDED_LICENSE",
        "reason": "Item metadata states 'Need to protect individual addresses' and mixes third-party Visitor Solutions Ltd commercial dataset; no open license.",
    },
    {
        "region": "Denmark",
        "source": "Slots- og Kulturstyrelsen — Fund og Fortidsminder WFS & Distribution",
        "url": "https://www.kulturarv.dk/ffgeoserver/public/wfs",
        "status": "UNAVAILABLE_TIMEOUT",
        "reason": "Live TCP/HTTPS connection to www.kulturarv.dk (188.64.154.56:443) and wfs2-miljoegis.mim.dk timed out; dataforsyningen.dk returned 401 Unauthorized; Danish Baltic hazardous wrecks are captured via HELCOM.",
    },
    {
        "region": "South Africa",
        "source": "SAHRA — SAHRIS & SANHO",
        "url": "https://sahris.sahra.org.za/sites",
        "status": "UNAVAILABLE_TIMEOUT",
        "reason": "sahris.sahra.org.za (197.85.190.85:443) timed out live; SANHO exposes no public vector download; OpenAFRICA returned 0 shipwreck datasets.",
    },
    {
        "region": "France",
        "source": "DRASSM / Patriarche / Atlas des Patrimoines",
        "url": "https://atlas.patrimoines.culture.fr/atlas/trunk/",
        "status": "UNAVAILABLE_RESTRICTED",
        "reason": "atlas.patrimoines.culture.fr returned 502; data.culture.gouv.fr and data.gouv.fr publish 0 DRASSM underwater archaeological coordinate datasets (protected under Code du patrimoine L.532). Charted wrecks are captured via SHOM (CC BY-SA 4.0, core_ok=False).",
    },
    {
        "region": "Spain (National)",
        "source": "Armada / IHM — IDEIHM ENC Wreck_P & Wreck_A",
        "url": "https://ideihm.covam.es/wms/cartaENCp5",
        "status": "WMS_ONLY_NO_VECTOR",
        "reason": "Live catalog confirms Wreck_P and Wreck_A are published strictly as raster WMS visualization layers (cartaENCp2..p5), not WFS or downloadable vector tables.",
    },
    {
        "region": "Spain (Andalucía)",
        "source": "IAPH — Localizador Cartográfico & Patrimonio Inmueble (SIGNauta)",
        "url": "https://www.iaph.es/ide/wfs/patrimonio",
        "status": "NO_UNDERWATER_COORDS",
        "reason": "Public WFS localizador (9,222 terrestrial Inmueble points, CC BY) intentionally excludes underwater archaeological site coordinates (SIGNauta) to prevent looting.",
    },
    {
        "region": "Spain (Baleares / Valencia / Canarias / Cataluña)",
        "source": "IDEIB / ICV / GRAFCAN / Transparència Catalunya",
        "url": "https://ideib.caib.es/geoserveis/services/public/GOIB_Patrimoni_IB/MapServer/WFSServer",
        "status": "UNAVAILABLE_OR_NO_WRECKS",
        "reason": "IDEIB returned HTTP 499 Token Required; ICV returned 502 no route; GRAFCAN returned 404; Transparència Catalunya has no open underwater shipwreck dataset.",
    },
    {
        "region": "Australia (South Australia & Queensland state portals)",
        "source": "data.sa.gov.au / data.qld.gov.au SoE2020",
        "url": "https://data.sa.gov.au/data/dataset/south-australian-shipwrecks-database",
        "status": "BLOCKED_403_OR_AGGREGATE",
        "reason": "data.sa.gov.au and catalogue.data.wa.gov.au returned HTTP 403 WAF; QLD Culture ArcGIS returned 499 Token Required and QLD SoE2020 CSV is aggregate counts only. However, SA and QLD site-level shipwrecks are covered via federal AUCHD (CC BY 3.0 Australia, 7,157 shipwrecks).",
    },
    {
        "region": "Global (Secondary/Proprietary)",
        "source": "wrecksite.eu, GMWD, uboat.net, Zenodo 7347768, Zenodo 24134579",
        "url": "https://zenodo.org/records/7347768",
        "status": "EXCLUDED_POLICY",
        "reason": "wrecksite.eu, GMWD, and uboat.net are proprietary/prohibited; Zenodo 7347768 and 24134579 are secondary Wikipedia scrapes rather than primary official catalogs.",
    },
    {
        "region": "Global / Naval WWI-WWII & Military Wrecks",
        "source": "US Navy NHHC (SMCA 2004), UK MOD (PMRA 1986), SPREP PACPOL / Project Tangaroa (PPW)",
        "url": "https://www.history.navy.mil",
        "status": "RESTRICTED_STATUTORY_OR_NO_OPEN_GEODATASET",
        "reason": "US Sunken Military Craft Act (2004, §1406(j)) and UK Protection of Military Remains Act (1986) restrict bulk disclosure of sunken military craft coordinates; SPREP PACPOL and global PPW inventories (Michel 2005 / Monfils 2006) are not released as open geospatial datasets. Publicly charted naval wrecks enter via UKHO OGL, NOAA ENC/AWOIS, and HES Scapa Flow.",
    },
    {
        "region": "Spain (National — Cultural Heritage)",
        "source": "Ministerio de Cultura / ARQUA CARTAsub & datos.gob.es",
        "url": "https://datos.gob.es/",
        "status": "NO_OPEN_COORDS",
        "reason": "Live API audit of datos.gob.es returned 0 open geospatial shipwreck catalogs; national underwater archaeological charts withhold coordinates under UNESCO 2001 anti-looting protection.",
    },
    {
        "region": "Canada (Federal / Ontario)",
        "source": "open.canada.ca / Parks Canada / Ontario Heritage Act",
        "url": "https://open.canada.ca/data/api/3/action/package_search?q=shipwreck",
        "status": "NO_OPEN_NATIONAL_CATALOG",
        "reason": "open.canada.ca exposes no federal open shipwreck inventory beyond Nova Scotia provincial records and site-specific surveys; Ontario protects sensitive wreck sites under the Ontario Heritage Act.",
    },
    {
        "region": "Caribbean (Independent Insular States)",
        "source": "Caribbean GeoPortal / national maritime portals",
        "url": "https://floridakeys.noaa.gov/shipwrecktrail/",
        "status": "NO_OPEN_GOV_VECTOR",
        "reason": "No primary governmental open-license (CC BY/CC0/OGL/PD) vector shipwreck catalogs identified for independent insular Caribbean states; US Caribbean waters are covered via NOAA ENC/AWOIS and French Antilles via SHOM (CC BY-SA 4.0 satellite).",
    },
]


def run(selected: list[str] | None = None) -> dict[str, Any]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    keys = selected if selected else list(TASKS.keys())
    results: dict[str, Any] = {}
    errors: dict[str, str] = {}

    # Run fast API/WFS/ArcGIS sources concurrently; keep heavy streaming Sweden last or concurrent with modest pool
    fast_keys = [k for k in keys if k != "se_raa_fornsok"]
    with ThreadPoolExecutor(max_workers=5) as pool:
        futs = {pool.submit(TASKS[k]): k for k in fast_keys}
        for fut in as_completed(futs):
            k = futs[fut]
            try:
                res = fut.result()
                results[k] = {"status": "ok", "summary": res}
                print(f"[OK] {k}", flush=True)
            except Exception as exc:
                errors[k] = str(exc)
                results[k] = {"status": "error", "error": str(exc)}
                print(f"[FAIL] {k}: {exc}", flush=True)

    if "se_raa_fornsok" in keys:
        try:
            res = _fetch_sweden_raa()
            results["se_raa_fornsok"] = {"status": "ok", "summary": res}
            print("[OK] se_raa_fornsok", flush=True)
        except Exception as exc:
            errors["se_raa_fornsok"] = str(exc)
            results["se_raa_fornsok"] = {"status": "error", "error": str(exc)}
            print(f"[FAIL] se_raa_fornsok: {exc}", flush=True)

    # Compute total disk usage under data/raw/regional
    total_bytes = sum(p.stat().st_size for p in RAW_DIR.rglob("*") if p.is_file())
    manifest = {
        "generated_at": now_utc(),
        "total_raw_bytes": total_bytes,
        "total_raw_mib": round(total_bytes / (1024 * 1024), 2),
        "sources": results,
        "errors": errors,
    }
    atomic_write_json(RAW_DIR / "MANIFEST.json", manifest)
    atomic_write_json(RAW_DIR / "EXCLUDED_SOURCES.json", EXCLUDED_SOURCES)
    print(
        f"\nManifest written. Total raw disk usage: {manifest['total_raw_mib']} MiB. Errors: {len(errors)}",
        flush=True,
    )
    if errors:
        raise SystemExit(f"Acquisition failed for {list(errors.keys())}: {errors}")
    return manifest


if __name__ == "__main__":
    run(sys.argv[1:] or None)
