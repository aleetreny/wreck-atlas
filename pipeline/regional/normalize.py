"""Normalize all downloaded regional open shipwreck catalogs into data/interim/regional/records.parquet.

Run from repository root:
    PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.regional.normalize
"""

from __future__ import annotations

import csv
import json
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pyogrio
from shapely.geometry import shape

from pipeline.regional.common import (
    CORE_OK_LICENSE_FAMILIES,
    INTERIM_DIR,
    RAW_DIR,
    atomic_write_json,
    clean_str,
    now_utc,
    parse_float,
    parse_year,
    sha256_file,
    valid_lat_lon,
)

FT_TO_M = 0.3048

REQUIRED_COLS = [
    "source",
    "source_id",
    "name",
    "lat",
    "lon",
    "depth_m",
    "length_m",
    "year_sunk",
    "narrative",
    "ship_type",
    "flag",
    "cargo",
    "tonnage",
    "license",
    "source_url",
    "core_ok",
]

EXTRA_COLS = [
    "official_deaths",
    "official_city",
    "official_owner",
    "engine_hint",
    "country_region",
    "license_url",
    "coord_generalized",
    "coord_precision",
    "status",
    "year_built",
    "origin_port",
    "destination_port",
    "cause_loss",
    "raw_category",
    "retrieved_at",
]

ALL_COLS = REQUIRED_COLS + EXTRA_COLS


def _parse_measure_m(
    val: Any, *, default_unit: str = "m", max_val: float = 12000.0
) -> float | None:
    """Parse scalar or range (e.g. '10-15m', '5-15ft', '251ft') into positive meters."""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if val != val:
            return None
        v = float(val)
        if v <= 0:
            return None
        m = v * FT_TO_M if default_unit == "ft" else v
        return round(m, 2) if 0 < m <= max_val else None

    s = str(val).strip().lower()
    if not s or s in ("unknown", "no data", "n/a", "na", "none", "-", "0", "0.0"):
        return None
    unit = default_unit
    if "ft" in s or "feet" in s or "'" in s:
        unit = "ft"
    elif "fathom" in s or "fm" in s:
        unit = "fm"
    elif "m" in s:
        unit = "m"

    nums = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", s)]
    if not nums:
        return None
    # Range like '5-15ft' or '10 - 15 m'
    if len(nums) >= 2 and ("-" in s or "to" in s or "–" in s):
        v = (nums[0] + nums[1]) / 2.0
    else:
        v = nums[0]
    if v <= 0:
        return None
    if unit == "ft":
        v *= FT_TO_M
    elif unit == "fm":
        v *= 1.8288
    return round(v, 2) if 0 < v <= max_val else None


def _meta_fetched_at(path: Path) -> str:
    meta = Path(str(path) + ".meta.json")
    if meta.exists():
        try:
            return json.loads(meta.read_text("utf-8")).get("fetched_at") or now_utc()
        except Exception:
            pass
    if path.is_dir():
        fs = path / "fetch_summary.json"
        if fs.exists():
            try:
                return json.loads(fs.read_text("utf-8")).get("fetched_at") or now_utc()
            except Exception:
                pass
    return now_utc()


def _arcgis_geom_latlon(
    geom: dict[str, Any] | None,
) -> tuple[float | None, float | None, bool]:
    """Extract (lat, lon, is_polygon_centroid) from ArcGIS JSON geometry in EPSG:4326."""
    if not geom:
        return None, None, False
    if "x" in geom and "y" in geom:
        la, lo = valid_lat_lon(geom.get("y"), geom.get("x"))
        return la, lo, False
    if "rings" in geom and geom["rings"]:
        xs = [pt[0] for ring in geom["rings"] for pt in ring if len(pt) >= 2]
        ys = [pt[1] for ring in geom["rings"] for pt in ring if len(pt) >= 2]
        if xs and ys:
            la, lo = valid_lat_lon(sum(ys) / len(ys), sum(xs) / len(xs))
            return la, lo, True
    if "points" in geom and geom["points"]:
        xs = [pt[0] for pt in geom["points"] if len(pt) >= 2]
        ys = [pt[1] for pt in geom["points"] if len(pt) >= 2]
        if xs and ys:
            la, lo = valid_lat_lon(sum(ys) / len(ys), sum(xs) / len(xs))
            return la, lo, True
    return None, None, False


def _geojson_geom_latlon(
    geom: dict[str, Any] | None,
) -> tuple[float | None, float | None, bool]:
    if not geom:
        return None, None, False
    gtype = (geom.get("type") or "").lower()
    if gtype == "point":
        coords = geom.get("coordinates") or []
        if len(coords) >= 2:
            la, lo = valid_lat_lon(coords[1], coords[0])
            return la, lo, False
    try:
        shp = shape(geom)
        if not shp.is_empty:
            c = shp.centroid
            la, lo = valid_lat_lon(c.y, c.x)
            return la, lo, gtype != "point"
    except Exception:
        pass
    return None, None, False


def _load_arcgis_batches(folder: Path) -> list[dict[str, Any]]:
    feats: list[dict[str, Any]] = []
    for p in sorted(folder.glob("batch_*.json")):
        if p.name.endswith(".meta.json"):
            continue
        obj = json.loads(p.read_text("utf-8"))
        feats.extend(obj.get("features") or [])
    return feats


def _load_wfs_pages(folder: Path) -> list[dict[str, Any]]:
    feats: list[dict[str, Any]] = []
    for p in sorted(folder.glob("page_*.geojson")):
        obj = json.loads(p.read_text("utf-8"))
        feats.extend(obj.get("features") or [])
    return feats


def _join_narrative(*parts: Any) -> str | None:
    out = []
    for p in parts:
        s = clean_str(p)
        if s and s not in out:
            out.append(s)
    return " | ".join(out) if out else None


def _make_record(**kw: Any) -> dict[str, Any]:
    rec = {c: None for c in ALL_COLS}
    rec["coord_generalized"] = False
    rec.update(kw)
    return rec


_SECONDARY_PROVENANCE_PAT = re.compile(
    r"wrecksite|gmwd|uboat\.net|uboats\.net", re.I
)
_HELCOM_TONNAGE_PAT = re.compile(r"\d|\b(?:brt|dwt|dvt|grt|gt|ton|tons)\b", re.I)
_ADRI_AIRCRAFT_PAT = re.compile(
    r"\b(?:bomber|aircraft|airplane|aeroplane|plane|air force|flying fortress|b-17|b-24|c-47)\b",
    re.I,
)


def _clean_helcom_flag(val: Any) -> str | None:
    s = clean_str(val)
    if not s:
        return None
    if s.lower() in ("teadmata", "unknown", "okänd", "unbekannt"):
        return None
    if _HELCOM_TONNAGE_PAT.search(s):
        return None
    return s


def _clean_wam_url(val: Any) -> str:
    default_url = "https://museum.wa.gov.au/maritime-archaeology-db/wrecks"
    s = clean_str(val)
    if not s:
        return default_url
    tokens = [t.strip() for t in s.split() if t.strip().startswith(("http://", "https://"))]
    for pref in ("museum.wa.gov.au", "wamuseum.com.au", "inherit.stateheritage.wa.gov.au"):
        for tok in tokens:
            if pref in tok.lower():
                return tok
    return default_url


# ---------------------------------------------------------------------------
# Per-source normalizers
# ---------------------------------------------------------------------------


def norm_se_raa_fornsok() -> list[dict[str, Any]]:
    d = RAW_DIR / "se_raa_fornsok" / "counties"
    if not d.exists():
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "CC0 1.0"
    lic_url = "http://creativecommons.org/publicdomain/zero/1.0/"

    for p in sorted(d.glob("*.jsonl")):
        meta_p = p.with_name(p.stem + ".meta.json")
        ret = (
            json.loads(meta_p.read_text("utf-8")).get("fetched_at")
            if meta_p.exists()
            else now_utc()
        )
        for line in p.read_text("utf-8").splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            pr = obj.get("properties") or {}
            sid = clean_str(pr.get("lamningsnummer") or pr.get("uuid"))
            if not sid or sid in seen:
                continue
            seen.add(sid)
            la, lo = valid_lat_lon(obj.get("lat"), obj.get("lon"))
            name = clean_str(pr.get("lamningsnamn"))
            ltype = clean_str(pr.get("lamningstyp"))
            beskr = clean_str(pr.get("beskrivning"))
            # Drop boilerplate disclaimer when it is the only text
            if beskr and beskr.startswith("Beskrivningen är inte kvalitetssäkrad."):
                beskr_clean = None
            else:
                beskr_clean = beskr
            narr = _join_narrative(
                beskr_clean,
                f"Tradition: {pr['tradition']}"
                if clean_str(pr.get("tradition"))
                else None,
                f"County: {pr['lan']}, Municipality: {pr['kommun']}"
                if clean_str(pr.get("lan"))
                else None,
                f"Placement: {pr['placering']}"
                if clean_str(pr.get("placering"))
                else None,
            )
            url = (
                clean_str(pr.get("url"))
                or "https://pub.raa.se/nedladdning/datauttag/lamningar_v1/"
            )
            is_area = (
                "polygon" in str(obj.get("geom_type", "")).lower()
                or "område" in (ltype or "").lower()
            )
            rows.append(
                _make_record(
                    source="se_raa_fornsok",
                    source_id=sid,
                    name=name,
                    lat=la,
                    lon=lo,
                    year_sunk=None,
                    narrative=narr,
                    ship_type=ltype,
                    license=lic,
                    license_url=lic_url,
                    source_url=url,
                    core_ok=True,
                    country_region="Sweden",
                    coord_generalized=is_area,
                    coord_precision="polygon_centroid"
                    if is_area
                    else "point_sweref99tm",
                    status=_join_narrative(
                        pr.get("antikvariskbedomning"), pr.get("aktualitetstatus")
                    ),
                    raw_category=ltype,
                    retrieved_at=ret,
                )
            )
    return rows


def norm_au_auchd() -> list[dict[str, Any]]:
    d = RAW_DIR / "au_auchd"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "CC BY 3.0 Australia"
    lic_url = "https://creativecommons.org/licenses/by/3.0/au/"

    for mtype, fname in [
        ("SHIPWRECK", "auchd_shipwreck.kmz"),
        ("AIRCRAFT", "auchd_aircraft.kmz"),
        ("OTHER", "auchd_other.kmz"),
    ]:
        zp = d / fname
        if not zp.exists():
            continue
        ret = _meta_fetched_at(zp)
        with zipfile.ZipFile(zp) as z:
            kml_name = next(n for n in z.namelist() if n.lower().endswith(".kml"))
            root = ET.fromstring(z.read(kml_name))
        for pm in root.iter():
            if pm.tag.split("}")[-1] != "Placemark":
                continue
            raw_name = None
            sid_val = None
            coord_text = None
            for el in pm.iter():
                tag = el.tag.split("}")[-1]
                if tag == "name" and raw_name is None:
                    raw_name = el.text
                elif tag == "Data" and el.attrib.get("name") in (
                    "shipwreckId",
                    "aircraftId",
                    "id",
                    "wreckId",
                ):
                    val_el = next(
                        (c for c in el if c.tag.split("}")[-1] == "value"), None
                    )
                    if val_el is not None:
                        sid_val = clean_str(val_el.text)
                elif tag == "coordinates":
                    coord_text = el.text
            if not coord_text:
                continue
            parts = coord_text.strip().split(",")
            if len(parts) < 2:
                continue
            la, lo = valid_lat_lon(parts[1], parts[0])
            name = clean_str(re.sub(r"^Name:\s*", "", raw_name or "", flags=re.I))
            sid = (
                f"{mtype.lower()}:{sid_val}"
                if sid_val
                else f"{mtype.lower()}:{len(rows) + 1}"
            )
            if sid in seen:
                continue
            seen.add(sid)
            rec_url = (
                f"https://auchd.dcceew.gov.au/public/wreck/wreck?key={sid_val}"
                if (mtype == "SHIPWRECK" and sid_val)
                else f"https://auchd.dcceew.gov.au/public/wreck/mapSearch?mchType={mtype}"
            )
            rows.append(
                _make_record(
                    source="au_auchd",
                    source_id=sid,
                    name=name,
                    lat=la,
                    lon=lo,
                    ship_type="Shipwreck"
                    if mtype == "SHIPWRECK"
                    else (
                        "Aircraft"
                        if mtype == "AIRCRAFT"
                        else "Underwater Cultural Heritage"
                    ),
                    license=lic,
                    license_url=lic_url,
                    source_url=rec_url,
                    core_ok=True,
                    country_region="Australia / Oceania (AUCHD)",
                    coord_generalized=False,
                    coord_precision="public_kml",
                    raw_category=mtype,
                    retrieved_at=ret,
                )
            )
    return rows


def norm_au_wa_wam() -> list[dict[str, Any]]:
    d = RAW_DIR / "au_wa_wam"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Verified live inside data/raw/regional/au_wa_wam/layer_11_metadata.xml:
    # "License: Creative Commons Attribution 4.0"
    lic = "CC BY 4.0"
    lic_url = "https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/People_and_Society/MapServer/11/metadata"

    # Prefer live sync WAM-022 first, then supplement any missing unique records from WAM-002
    for sub, id_key, raw_cat in [
        ("wam_022_livesync", "unique_n", "WAM-022"),
        ("wam_002_shipwrecks", "unique_num", "WAM-002"),
    ]:
        folder = d / sub
        if not folder.exists():
            continue
        ret = _meta_fetched_at(folder)
        for ft in _load_arcgis_batches(folder):
            a = ft.get("attributes") or {}
            uid = clean_str(a.get(id_key) or a.get("objectid") or a.get("oid"))
            if not uid or uid in seen:
                continue
            seen.add(uid)
            la, lo, is_poly = _arcgis_geom_latlon(ft.get("geometry"))
            if la is None or lo is None:
                la, lo = valid_lat_lon(a.get("lat"), a.get("long"))
            dmin = _parse_measure_m(a.get("min_depth"), default_unit="m")
            dmax = _parse_measure_m(a.get("max_depth"), default_unit="m")
            depth_m = (
                round((dmin + dmax) / 2.0, 2) if (dmin and dmax) else (dmin or dmax)
            )
            length_m = _parse_measure_m(
                a.get("length"), default_unit="m", max_val=500.0
            )
            ton = parse_float(a.get("tona")) or parse_float(a.get("tonb"))
            if ton is not None and ton <= 0:
                ton = None
            raw_sources = clean_str(a.get("sources")) or ""
            is_secondary_ref = bool(_SECONDARY_PROVENANCE_PAT.search(raw_sources))
            ys = parse_year(a.get("when_lost"))
            yb = parse_year(a.get("when_built"))
            if yb is not None and yb < 1500:
                yb = None
            # Reject impossible Western Australia dates (e.g. Mac Excel 1904 serials '1166'/'1207'
            # or contradictory loss year predating construction year).
            if ys is not None and (ys < 1600 or (yb is not None and ys < yb)):
                ys = None
            # Omit raw bibliographic `sources` from narrative to avoid third-party URLs
            # and spurious newspaper/book citation regex matches downstream.
            narr = _join_narrative(
                f"Where lost: {a['where_lost']}"
                if clean_str(a.get("where_lost"))
                else None,
                f"Region: {a['region']}" if clean_str(a.get("region")) else None,
                f"Sinking: {a['sinking']}" if clean_str(a.get("sinking")) else None,
                f"Built: {a.get('port_built') or ''} ({a.get('country_bu') or ''})"
                if clean_str(a.get("port_built")) or clean_str(a.get("country_bu"))
                else None,
                f"Deaths: {a['deaths']}" if clean_str(a.get("deaths")) else None,
            )
            url = _clean_wam_url(a.get("url"))
            site_type = clean_str(a.get("type_of_si")) or "Shipwreck"
            rcat = (
                f"{raw_cat}:Secondary_Source_Wrecksite"
                if is_secondary_ref
                else f"{raw_cat}:{site_type}"
            )
            rows.append(
                _make_record(
                    source="au_wa_wam",
                    source_id=uid,
                    name=clean_str(a.get("name")),
                    lat=la,
                    lon=lo,
                    depth_m=depth_m,
                    length_m=length_m,
                    year_sunk=ys,
                    narrative=narr,
                    ship_type=_join_narrative(a.get("type_of_si"), a.get("rig")),
                    official_city=clean_str(a.get("port_built")),
                    official_owner=clean_str(a.get("owner")),
                    official_deaths=clean_str(a.get("deaths")),
                    engine_hint=clean_str(a.get("engine")),
                    tonnage=ton,
                    license=lic,
                    license_url=lic_url,
                    source_url=url,
                    core_ok=True,
                    country_region="Australia (Western Australia)",
                    coord_generalized=is_poly,
                    coord_precision=clean_str(a.get("position"))
                    or clean_str(a.get("position_i")),
                    status=clean_str(a.get("protected")),
                    year_built=yb,
                    origin_port=clean_str(a.get("port_from")),
                    destination_port=clean_str(a.get("port_to")),
                    cause_loss=clean_str(a.get("sinking")),
                    raw_category=rcat,
                    retrieved_at=ret,
                )
            )
    return rows


def norm_au_vic_vhd() -> list[dict[str, Any]]:
    d = RAW_DIR / "au_vic_vhd"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "CC BY 4.0"
    lic_url = "https://creativecommons.org/licenses/by/4.0/"
    for p in sorted(d.glob("page_*.json")):
        ret = _meta_fetched_at(p)
        j = json.loads(p.read_text("utf-8"))
        for it in (j.get("_embedded") or {}).get("shipwrecks") or []:
            sid = clean_str(it.get("id"))
            if not sid or sid in seen:
                continue
            seen.add(sid)
            url = (
                clean_str(it.get("url"))
                or f"https://vhd.heritagecouncil.vic.gov.au/ships/{sid}"
            )
            rows.append(
                _make_record(
                    source="au_vic_vhd",
                    source_id=sid,
                    name=clean_str(it.get("name")),
                    lat=None,  # API v1 list omits lat/lon; never invent coordinates
                    lon=None,
                    narrative=_join_narrative(
                        it.get("sw_location"),
                        f"VHR: {it['vhr_number']}"
                        if clean_str(it.get("vhr_number"))
                        else None,
                        it.get("heritage_authority_name"),
                    ),
                    ship_type="Shipwreck",
                    license=lic,
                    license_url=lic_url,
                    source_url=url,
                    core_ok=True,
                    country_region="Australia (Victoria)",
                    coord_generalized=True,
                    coord_precision="text_location_only_no_coords",
                    status=clean_str(it.get("heritage_authority_name")),
                    raw_category="VHD_shipwreck",
                    retrieved_at=ret,
                )
            )
    return rows


def norm_ca_ns_marine() -> list[dict[str, Any]]:
    folder = RAW_DIR / "ca_ns_marine" / "arcgis_geom"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "Open Government Licence - Nova Scotia"
    lic_url = "https://novascotia.ca/opendata/licence.asp"
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        sid = clean_str(a.get("OBJECTID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo, is_poly = _arcgis_geom_latlon(ft.get("geometry"))
        if la is None or lo is None:
            la, lo = valid_lat_lon(a.get("Latitude"), a.get("Longitude"))
        name_raw = clean_str(a.get("Vessel_Name"))
        # Strip trailing " - YYYY" suffix if duplicated in name while preserving year fallback
        name_year = parse_year(name_raw)
        name = re.sub(r"\s*-\s*\d{4}\s*$", "", name_raw).strip() if name_raw else None
        length_m = _parse_measure_m(
            a.get("Length_FT"), default_unit="ft", max_val=500.0
        )
        # Note: Depth_FT in NS Marine Heritage is hull Depth of Hold (paired with Length_FT & Breadth_FT), NOT seabed water depth.
        ton = parse_float(a.get("Tonage"))
        if ton is not None and ton <= 0:
            ton = None
        narr = _join_narrative(
            a.get("Story"),
            a.get("Description"),
            a.get("Details"),
            a.get("Remarks"),
            f"Location: {a['Location_of_wreck']}"
            if clean_str(a.get("Location_of_wreck"))
            else None,
            f"Lives lost: {a['Lives_Lost']}"
            if clean_str(a.get("Lives_Lost"))
            else None,
            f"Built at: {a['Built_At']}" if clean_str(a.get("Built_At")) else None,
        )
        rows.append(
            _make_record(
                source="ca_ns_marine",
                source_id=sid,
                name=name or name_raw,
                lat=la,
                lon=lo,
                depth_m=None,
                length_m=length_m,
                year_sunk=parse_year(a.get("Date_of_Wreck")) or name_year,
                narrative=narr,
                ship_type=_join_narrative(
                    a.get("Vessel_Type"), a.get("Rig"), a.get("Propulsion")
                ),
                cargo=clean_str(a.get("Cargo")),
                tonnage=ton,
                license=lic,
                license_url=lic_url,
                source_url="https://data.novascotia.ca/datasets/rq3a-h5hk",
                core_ok=True,
                country_region="Canada (Nova Scotia)",
                coord_generalized=True,  # Nova Scotia Marine Heritage specifies approximate wreck locations
                coord_precision="approximate_historical",
                status=clean_str(a.get("Type_of_Event")),
                year_built=parse_year(a.get("Construction_Date")),
                official_deaths=clean_str(a.get("Lives_Lost")),
                official_city=clean_str(a.get("Built_At")),
                engine_hint=clean_str(a.get("Propulsion")),
                origin_port=clean_str(a.get("Voyage_from")),
                destination_port=clean_str(a.get("Voyage_To")),
                cause_loss=_join_narrative(
                    a.get("Event"), a.get("Nature_of_Event"), a.get("Cause_of_Event")
                ),
                raw_category=clean_str(a.get("Vessel_Type")) or "Shipwreck",
                retrieved_at=ret,
            )
        )
    return rows


def norm_no_kartverket_vrak() -> list[dict[str, Any]]:
    zp = RAW_DIR / "no_kartverket_vrak" / "no_kartverket_vrak_4258_gpkg.zip"
    if not zp.exists():
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    ret = _meta_fetched_at(zp)
    lic = "CC BY 4.0"
    lic_url = "https://creativecommons.org/licenses/by/4.0/"

    with tempfile.TemporaryDirectory(prefix="no_vrak_") as td:
        with zipfile.ZipFile(zp) as z:
            z.extractall(td)
        gpkg = next(Path(td).rglob("*.gpkg"))
        # Only actual wreck layers (vrak_posisjon + vrak_omrade), excluding non-wreck foul bottom (hefteurenbunn_posisjon)
        for lyr in ("vrak_posisjon", "vrak_omrade"):
            gdf = pyogrio.read_dataframe(gpkg, layer=lyr)
            if gdf.empty:
                continue
            pts = gdf.geometry.representative_point()
            if gdf.crs is not None:
                pts = gpd.GeoSeries(pts, crs=gdf.crs).to_crs(epsg=4326)
            for (_, row), pt in zip(gdf.iterrows(), pts):
                sid = clean_str(row.get("lokalid"))
                if not sid or sid in seen:
                    continue
                seen.add(sid)
                la, lo = (
                    valid_lat_lon(pt.y, pt.x)
                    if pt is not None and not pt.is_empty
                    else (None, None)
                )
                name = clean_str(row.get("objektnavnnorsk")) or clean_str(
                    row.get("objektnavnengelsk")
                )
                depth = parse_float(row.get("dybde"))
                depth_m = round(depth, 2) if depth is not None and depth > 0 else None
                vraktype = clean_str(row.get("vraktype"))
                acc = clean_str(row.get("noyaktighet"))
                rows.append(
                    _make_record(
                        source="no_kartverket_vrak",
                        source_id=sid,
                        name=name,
                        lat=la,
                        lon=lo,
                        depth_m=depth_m,
                        narrative=_join_narrative(
                            f"Charted wreck type: {vraktype}" if vraktype else None,
                            f"Survey method: {row.get('malemetode')}"
                            if clean_str(row.get("malemetode"))
                            else None,
                            f"Vertical datum: {row.get('vertikaldatum')}"
                            if clean_str(row.get("vertikaldatum"))
                            else None,
                        ),
                        ship_type=vraktype,
                        license=lic,
                        license_url=lic_url,
                        source_url="https://kartkatalog.geonorge.no/metadata/vrak-og-hefter-i-sjoekart/a5821b74-096d-4923-aa3c-387cfa0e6218",
                        core_ok=True,
                        country_region="Norway",
                        coord_generalized=(lyr == "vrak_omrade"),
                        coord_precision=f"{acc} cm"
                        if acc
                        else (
                            "polygon_representative_point"
                            if lyr == "vrak_omrade"
                            else "hydrographic_chart"
                        ),
                        status=vraktype,
                        raw_category=lyr,
                        retrieved_at=ret,
                    )
                )
    return rows


def norm_no_ra_kulturminner() -> list[dict[str, Any]]:
    zp = RAW_DIR / "no_ra_kulturminner" / "no_ra_kulturminner_25833_fgdb.zip"
    if not zp.exists():
        return []
    rows: list[dict[str, Any]] = []
    seen_lok: set[str] = set()
    seen_ids: set[str] = set()
    ret = _meta_fetched_at(zp)
    # Verified live from Geonorge metadata: NLOD 1.0 (Norwegian Open Government Data Licence;
    # Sec 9 lists OGL 1.0 / CC BY / ODC-BY compatibility, but we set core_ok=False under strict OGL/PD/CC0/CC BY rule).
    lic = "NLOD 1.0"
    lic_url = "http://data.norge.no/nlod/no/1.0"

    with tempfile.TemporaryDirectory(prefix="no_km_") as td:
        with zipfile.ZipFile(zp) as z:
            z.extractall(td)
        gdb = next(Path(td).rglob("*.gdb"))

        # 1) Lokalitet art == 20168 (Skipsfunn / shipwreck localities)
        gdf_l = pyogrio.read_dataframe(
            gdb, layer="lokalitet", where="lokalitetsart = 20168"
        )
        if not gdf_l.empty:
            pts = gpd.GeoSeries(gdf_l.geometry.centroid, crs=gdf_l.crs).to_crs(
                epsg=4326
            )
            for (_, row), pt in zip(gdf_l.iterrows(), pts):
                kid = clean_str(row.get("kulturminneid")) or clean_str(
                    row.get("lokalid")
                )
                if not kid or kid in seen_ids:
                    continue
                seen_ids.add(kid)
                seen_lok.add(kid)
                la, lo = (
                    valid_lat_lon(pt.y, pt.x)
                    if pt is not None and not pt.is_empty
                    else (None, None)
                )
                info = clean_str(row.get("informasjon"))
                url = (
                    clean_str(row.get("linkkulturminnesok"))
                    or clean_str(row.get("linkaskeladden"))
                    or "https://www.kulturminnesok.no/"
                )
                rows.append(
                    _make_record(
                        source="no_ra_kulturminner",
                        source_id=f"lok:{kid}",
                        name=clean_str(row.get("navn")),
                        lat=la,
                        lon=lo,
                        year_sunk=None,  # Free-text informasjon dates are survey/find/report mentions, not structured loss years
                        narrative=info,
                        ship_type="Skipsfunn (Lokalitet)",
                        license=lic,
                        license_url=lic_url,
                        source_url=url,
                        core_ok=False,
                        country_region="Norway",
                        coord_generalized=True,
                        coord_precision="polygon_centroid_utm33",
                        status=clean_str(row.get("vernetype")),
                        raw_category="lokalitet:20168",
                        retrieved_at=ret,
                    )
                )

        # 2) Enkeltminne art == 2042 (Skipsfunn single monuments) not already represented by a 20168 lokalitet
        gdf_e = pyogrio.read_dataframe(
            gdb, layer="enkeltminne", where="enkeltminneart = 2042"
        )
        if not gdf_e.empty:
            pts = gpd.GeoSeries(gdf_e.geometry.centroid, crs=gdf_e.crs).to_crs(
                epsg=4326
            )
            for (_, row), pt in zip(gdf_e.iterrows(), pts):
                lid = clean_str(row.get("lokalitetid"))
                if lid and lid in seen_lok:
                    continue
                kid = clean_str(row.get("kulturminneid")) or clean_str(
                    row.get("lokalid")
                )
                sid = f"enk:{kid}"
                if not kid or sid in seen_ids:
                    continue
                seen_ids.add(sid)
                la, lo = (
                    valid_lat_lon(pt.y, pt.x)
                    if pt is not None and not pt.is_empty
                    else (None, None)
                )
                info = clean_str(row.get("informasjon"))
                dat = clean_str(row.get("datering"))
                url = (
                    clean_str(row.get("linkkulturminnesok"))
                    or clean_str(row.get("linkaskeladden"))
                    or "https://www.kulturminnesok.no/"
                )
                rows.append(
                    _make_record(
                        source="no_ra_kulturminner",
                        source_id=sid,
                        name=clean_str(row.get("navn")),
                        lat=la,
                        lon=lo,
                        year_sunk=None,  # Free-text informasjon/datering codes are not structured loss years
                        narrative=_join_narrative(
                            info,
                            f"Dating: {dat}" if dat else None,
                            f"Material: {row.get('hovedmateriale')}"
                            if clean_str(row.get("hovedmateriale"))
                            else None,
                        ),
                        ship_type="Skipsfunn (Enkeltminne)",
                        license=lic,
                        license_url=lic_url,
                        source_url=url,
                        core_ok=False,
                        country_region="Norway",
                        coord_generalized=True,
                        coord_precision="polygon_centroid_utm33",
                        status=clean_str(row.get("vernetype")),
                        raw_category="enkeltminne:2042",
                        retrieved_at=ret,
                    )
                )
    return rows


def norm_fi_museovirasto() -> list[dict[str, Any]]:
    d = RAW_DIR / "fi_museovirasto"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "CC BY 4.0"
    lic_url = "https://www.museovirasto.fi/en/services-and-guidelines/data-systems/kulttuuriympaeristoen-tietojaerjestelmae/kulttuuriympaeristoen-paikkatietoaineistot"

    for sub in ("muinaisjaannos_piste", "muu_kulttuuriperintokohde_piste"):
        folder = d / sub
        if not folder.exists():
            continue
        ret = _meta_fetched_at(folder)
        for ft in _load_wfs_pages(folder):
            pr = ft.get("properties") or {}
            tyyppi = (clean_str(pr.get("tyyppi")) or "").lower()
            alatyyppi = (clean_str(pr.get("alatyyppi")) or "").lower()
            # Filter strictly to actual shipwrecks / shipwreck sites (exclude fishing weirs, piers, mills)
            if not (
                "alusten hylyt" in tyyppi
                or "hylyt" in alatyyppi
                or "haaksirikkopaikat" in alatyyppi
            ):
                continue
            sid = clean_str(pr.get("mjtunnus") or pr.get("OBJECTID"))
            if not sid or sid in seen:
                continue
            seen.add(sid)
            la, lo, is_poly = _geojson_geom_latlon(ft.get("geometry"))
            url = (
                clean_str(pr.get("url")) or f"https://www.kyppi.fi/to.aspx?id=112.{sid}"
            )
            rows.append(
                _make_record(
                    source="fi_museovirasto",
                    source_id=sid,
                    name=clean_str(pr.get("kohdenimi")),
                    lat=la,
                    lon=lo,
                    year_sunk=None,
                    narrative=_join_narrative(
                        pr.get("selite"),
                        f"Municipality: {pr['kunta']}"
                        if clean_str(pr.get("kunta"))
                        else None,
                        f"Dating: {pr['ajoitus']}"
                        if clean_str(pr.get("ajoitus"))
                        else None,
                    ),
                    ship_type=_join_narrative(pr.get("tyyppi"), pr.get("alatyyppi")),
                    license=lic,
                    license_url=lic_url,
                    source_url=url,
                    core_ok=True,
                    country_region="Finland",
                    coord_generalized=is_poly,
                    coord_precision=clean_str(
                        pr.get("paikannustarkkuus") or pr.get("paikannustapa")
                    ),
                    status=clean_str(pr.get("Laji")),
                    raw_category=f"{sub}:{clean_str(pr.get('alatyyppi')) or clean_str(pr.get('tyyppi'))}",
                    retrieved_at=ret,
                )
            )
    return rows


def norm_baltic_helcom() -> list[dict[str, Any]]:
    folder = RAW_DIR / "baltic_helcom" / "hazardous_wrecks"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "CC BY"
    lic_url = "https://helcom.fi/baltic-sea-trends/data-maps/"
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        sid = clean_str(a.get("OBJECTID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo, is_poly = _arcgis_geom_latlon(ft.get("geometry"))
        if la is None or lo is None:
            la, lo = valid_lat_lon(a.get("LAT"), a.get("LONG"))
        ton = parse_float(a.get("TONS"))
        if ton is not None and ton <= 0:
            ton = None
        rows.append(
            _make_record(
                source="baltic_helcom",
                source_id=sid,
                name=clean_str(a.get("NAME")),
                lat=la,
                lon=lo,
                depth_m=_parse_measure_m(a.get("DEPTH"), default_unit="m"),
                length_m=_parse_measure_m(
                    a.get("LENGTH"), default_unit="m", max_val=500.0
                ),
                year_sunk=parse_year(a.get("SUNKEN")),
                narrative=clean_str(a.get("REMARKS")),
                ship_type=clean_str(a.get("TYPE")),
                flag=_clean_helcom_flag(a.get("NATIONALIT")),
                cargo=clean_str(a.get("CARGO")),
                tonnage=ton,
                license=lic,
                license_url=lic_url,
                source_url="https://metadata.helcom.fi/geonetwork/srv/eng/catalog.search#/metadata/f3cfc0d8-d28b-4c5d-b9eb-f456d294e720",
                core_ok=True,
                country_region="Baltic Sea (HELCOM — 8 states, Germany withheld)",
                coord_generalized=is_poly,
                coord_precision="hydrographic_helcom",
                status="Baltic wreck",
                cause_loss=clean_str(a.get("CAUSE")),
                raw_category="HELCOM_hazardous_wreck",
                retrieved_at=ret,
            )
        )
    return rows


def norm_fr_shom() -> list[dict[str, Any]]:
    p7z = RAW_DIR / "fr_shom" / "EPAVES_PACK.7z"
    if not p7z.exists():
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    ret = _meta_fetched_at(p7z)
    # Verified verbatim in BDML_EPAVES_PACK.xml & data.gouv.fr API: CC BY-SA 4.0 -> core_ok=False (share-alike!)
    lic = "CC BY-SA 4.0"
    lic_url = "https://dx.doi.org/10.17183/EPAVES_OBSTRUCTIONS"

    with tempfile.TemporaryDirectory(prefix="shom_") as td:
        subprocess.run(["tar", "-xf", str(p7z), "-C", td], check=True)
        csvp = next(Path(td).rglob("WRECKS_DIFF.csv"))
        with csvp.open("r", encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.DictReader(f, delimiter="|")
            for idx, r in enumerate(reader, 1):
                sid = clean_str(r.get("inspireid")) or str(idx)
                if sid in seen:
                    continue
                seen.add(sid)
                la, lo = valid_lat_lon(r.get("latitude"), r.get("longitude"))
                depth_m = _parse_measure_m(r.get("brassiage"), default_unit="m")
                length_m = _parse_measure_m(
                    r.get("long_obj"), default_unit="m", max_val=500.0
                )
                narr = _join_narrative(
                    r.get("circ_nauf"), r.get("caract_bat"), r.get("caract_obj")
                )
                rows.append(
                    _make_record(
                        source="fr_shom",
                        source_id=sid,
                        name=clean_str(r.get("nom")),
                        lat=la,
                        lon=lo,
                        depth_m=depth_m,
                        length_m=length_m,
                        year_sunk=None,
                        narrative=narr,
                        ship_type=clean_str(r.get("type_obj")),
                        license=lic,
                        license_url=lic_url,
                        source_url="https://www.data.gouv.fr/fr/datasets/epaves-et-obstructions-repertoriees-par-le-shom/",
                        core_ok=False,  # CC BY-SA 4.0 share-alike -> strictly excluded from core_ok
                        country_region="France (Metropolitan & Overseas EEZ)",
                        coord_generalized=False,
                        coord_precision=f"{r['precis_loc']} m"
                        if clean_str(r.get("precis_loc"))
                        else None,
                        status=clean_str(r.get("precis_bra")),
                        raw_category=clean_str(r.get("type_obj")) or "WRECKS",
                        retrieved_at=ret,
                    )
                )
    return rows


def norm_uk_wales_rcahmw() -> list[dict[str, Any]]:
    folder = RAW_DIR / "uk_wales_rcahmw" / "nmrw_wrecks"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "Open Government Licence v3.0"
    lic_url = (
        "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
    )
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        st = (clean_str(a.get("site_type")) or "").upper()
        # Keep strictly shipwrecks (exclude boat houses, lifeboat stations, shipyards, aircraft factories, places of worship)
        if "WRECK" not in st:
            continue
        sid = clean_str(a.get("nprn") or a.get("FID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo, is_poly = _arcgis_geom_latlon(ft.get("geometry"))
        if la is None or lo is None:
            la, lo = valid_lat_lon(a.get("lat"), a.get("long"))
        evid = clean_str(a.get("evidence"))
        gen = (evid or "").lower() == "documents"
        url = clean_str(a.get("url")) or f"https://coflein.gov.uk/en/site/{sid}"
        rows.append(
            _make_record(
                source="uk_wales_rcahmw",
                source_id=sid,
                name=clean_str(a.get("name")),
                lat=la,
                lon=lo,
                narrative=_join_narrative(
                    f"Period: {a['period']}" if clean_str(a.get("period")) else None,
                    f"Evidence: {evid}" if evid else None,
                    a.get("location"),
                    f"County: {a['old_county']}"
                    if clean_str(a.get("old_county"))
                    else None,
                ),
                ship_type=clean_str(a.get("site_type")),
                license=lic,
                license_url=lic_url,
                source_url=url,
                core_ok=True,
                country_region="UK (Wales)",
                coord_generalized=gen or is_poly,
                coord_precision=clean_str(a.get("location")),
                status=evid,
                raw_category=f"{st}:{evid or ''}",
                retrieved_at=ret,
            )
        )
    return rows


def norm_uk_scotland_hes() -> list[dict[str, Any]]:
    d = RAW_DIR / "uk_scotland_hes"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "Open Government Licence v3.0"
    lic_url = (
        "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
    )

    # 1) Canmore_Maritime.shp (verified LICENCE='Open Government Licence' on every row)
    zp = d / "Canmore_Points.zip"
    if zp.exists():
        ret = _meta_fetched_at(zp)
        with tempfile.TemporaryDirectory(prefix="hes_") as td:
            with zipfile.ZipFile(zp) as z:
                for fn in z.namelist():
                    if fn.startswith("Canmore_Maritime."):
                        z.extract(fn, td)
            gdf = pyogrio.read_dataframe(Path(td) / "Canmore_Maritime.shp")
            # Keep WRK (located wrecks), CAS (historical casualties), and MARITIME CRAFT excluding OBS (generic obstructions)
            form_s = gdf["FORM"].fillna("").astype(str).str.upper()
            bc_s = gdf["BROADCLASS"].fillna("").astype(str).str.upper()
            mask = form_s.isin(["WRK", "CAS"]) | (
                bc_s.str.contains("MARITIME CRAFT") & (form_s != "OBS")
            )
            sub = gdf.loc[mask].copy()
            pts = gpd.GeoSeries(sub.geometry.centroid, crs=sub.crs).to_crs(epsg=4326)
            for (_, row), pt in zip(sub.iterrows(), pts):
                cid = clean_str(row.get("CANMOREID"))
                if not cid:
                    continue
                sid = f"canmore:{cid}"
                if sid in seen:
                    continue
                seen.add(sid)
                la, lo = (
                    valid_lat_lon(pt.y, pt.x)
                    if pt is not None and not pt.is_empty
                    else (None, None)
                )
                stype = clean_str(row.get("SITETYPE"))
                form = clean_str(row.get("FORM"))
                # Extract 4-digit year from SITETYPE like "DUTCH EAST INDIAMAN (17TH CENTURY)-(1664)"
                yr = parse_year(stype)
                name = clean_str(row.get("NMRSNAME"))
                alt = clean_str(row.get("ALTNAME"))
                rows.append(
                    _make_record(
                        source="uk_scotland_hes",
                        source_id=sid,
                        name=name,
                        lat=la,
                        lon=lo,
                        year_sunk=yr,
                        narrative=_join_narrative(
                            f"Alt names: {alt}" if alt else None,
                            f"Site type: {stype}" if stype else None,
                            f"Parish/Council: {row.get('PARISH') or ''} / {row.get('COUNCIL') or ''}"
                            if clean_str(row.get("COUNCIL"))
                            else None,
                        ),
                        ship_type=stype or clean_str(row.get("BROADCLASS")),
                        license=lic,
                        license_url=lic_url,
                        source_url=clean_str(row.get("URL"))
                        or f"https://www.trove.scot/place/{cid}",
                        core_ok=True,
                        country_region="UK (Scotland)",
                        coord_generalized=(form == "CAS"),
                        coord_precision=clean_str(row.get("ACCURACY")),
                        status=form,
                        raw_category=f"Canmore_Maritime:{form or 'CRAFT'}",
                        retrieved_at=ret,
                    )
                )

    # 2) Historic Marine Protected Areas (HMPA_scotland.zip)
    zp2 = d / "HMPA_scotland.zip"
    if zp2.exists():
        ret2 = _meta_fetched_at(zp2)
        with tempfile.TemporaryDirectory(prefix="hmpa_") as td:
            with zipfile.ZipFile(zp2) as z:
                z.extractall(td)
            shp = next(Path(td).rglob("*.shp"))
            gdf = pyogrio.read_dataframe(shp)
            for _, row in gdf.iterrows():
                ent_ref = clean_str(row.get("ENT_REF"))
                des_ref = clean_str(row.get("DES_REF"))
                ref = ent_ref or des_ref
                sid = f"hmpa:{ref}"
                if not ref or sid in seen:
                    continue
                seen.add(sid)
                la, lo = valid_lat_lon(row.get("LAT"), row.get("LON"))
                rows.append(
                    _make_record(
                        source="uk_scotland_hes",
                        source_id=sid,
                        name=clean_str(row.get("ENT_TITLE"))
                        or clean_str(row.get("DES_TITLE")),
                        lat=la,
                        lon=lo,
                        narrative=_join_narrative(
                            row.get("DES_TITLE"),
                            f"Designation: {des_ref}" if des_ref else None,
                            row.get("ACCURACY"),
                        ),
                        ship_type="Historic Marine Protected Area (Wreck)",
                        license=lic,
                        license_url=lic_url,
                        source_url=clean_str(row.get("LINK"))
                        or "https://portal.historicenvironment.scot/downloads",
                        core_ok=True,
                        country_region="UK (Scotland)",
                        coord_generalized=True,
                        coord_precision=clean_str(row.get("PRECISION")),
                        status=f"Designated HMPA ({des_ref})"
                        if des_ref
                        else "Designated HMPA",
                        raw_category="HMPA",
                        retrieved_at=ret2,
                    )
                )
    return rows


def norm_uk_england_he() -> list[dict[str, Any]]:
    folder = RAW_DIR / "uk_england_he" / "protected_wreck_sites"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "Open Government Licence v3.0"
    lic_url = (
        "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
    )
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        sid = clean_str(a.get("ListEntry") or a.get("OBJECTID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo = valid_lat_lon(a.get("Latitude"), a.get("Longitude"))
        if la is None or lo is None:
            la, lo, _ = _arcgis_geom_latlon(ft.get("geometry"))
        rows.append(
            _make_record(
                source="uk_england_he",
                source_id=sid,
                name=clean_str(a.get("Name")),
                lat=la,
                lon=lo,
                narrative=f"Protected Wreck Site (NHLE List Entry {sid}, area {round(float(a['area_ha']), 2)} ha)"
                if a.get("area_ha")
                else f"Protected Wreck Site (NHLE {sid})",
                ship_type="Protected Wreck Site",
                license=lic,
                license_url=lic_url,
                source_url=clean_str(a.get("hyperlink"))
                or f"https://historicengland.org.uk/listing/the-list/list-entry/{sid}",
                core_ok=True,
                country_region="UK (England)",
                coord_generalized=True,
                coord_precision=clean_str(a.get("CaptureScale")),
                status="Protected Wreck Site (PWA 1973)",
                raw_category="NHLE_Protected_Wreck",
                retrieved_at=ret,
            )
        )
    return rows


def norm_uk_ni_hed() -> list[dict[str, Any]]:
    d = RAW_DIR / "uk_ni_hed"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "Open Government Licence v3.0"
    lic_url = (
        "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
    )

    for sub, cat in [("ship_wrecks", "Shipwreck"), ("aircraft_wrecks", "Aircraft")]:
        folder = d / sub
        if not folder.exists():
            continue
        ret = _meta_fetched_at(folder)
        for ft in _load_arcgis_batches(folder):
            a = ft.get("attributes") or {}
            sid = clean_str(a.get("record_id") or f"{sub}_{a.get('OBJECTID')}")
            if not sid or sid in seen:
                continue
            seen.add(sid)
            la, lo = valid_lat_lon(a.get("latitude"), a.get("longitude"))
            if la is None or lo is None:
                la, lo, _ = _arcgis_geom_latlon(ft.get("geometry"))
            posq = clean_str(a.get("position_q"))
            rows.append(
                _make_record(
                    source="uk_ni_hed",
                    source_id=sid,
                    name=clean_str(a.get("name")),
                    lat=la,
                    lon=lo,
                    depth_m=_parse_measure_m(a.get("depth"), default_unit="m"),
                    year_sunk=parse_year(a.get("year_lost") or a.get("date_lost")),
                    narrative=_join_narrative(
                        a.get("condition"),
                        f"Designation: {a['designatio']}"
                        if clean_str(a.get("designatio"))
                        else None,
                        f"UKHO no: {a['ukho_no']}"
                        if clean_str(a.get("ukho_no"))
                        else None,
                    ),
                    ship_type=clean_str(a.get("type")) or cat,
                    flag=clean_str(a.get("flag")),
                    cargo=clean_str(a.get("cargo")),
                    license=lic,
                    license_url=lic_url,
                    source_url="https://www.data.gov.uk/dataset/historic-environment-division-esri-rest-api",
                    core_ok=True,
                    country_region="UK (Northern Ireland)",
                    coord_generalized=(posq or "").lower()
                    in ("approximate", "poor", "unknown"),
                    coord_precision=posq,
                    status=_join_narrative(a.get("historic_s"), a.get("designatio")),
                    raw_category=cat,
                    retrieved_at=ret,
                )
            )
    return rows


def norm_ie_nms_wiid() -> list[dict[str, Any]]:
    folder = RAW_DIR / "ie_nms_wiid" / "wrecks_located"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "CC BY 4.0"
    lic_url = "https://creativecommons.org/licenses/by/4.0/"
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        sid = clean_str(a.get("Wreck_No")) or clean_str(a.get("OBJECTID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo = valid_lat_lon(a.get("DD_Lat"), a.get("DD_Long"))
        if la is None or lo is None:
            la, lo, _ = _arcgis_geom_latlon(ft.get("geometry"))
        coord_src = clean_str(a.get("Source_of_Co_ordinate")) or ""
        rec_src = clean_str(a.get("Record_Source")) or ""
        desc = clean_str(a.get("Description")) or ""
        sec_coord = bool(_SECONDARY_PROVENANCE_PAT.search(coord_src))
        sec_text = bool(
            _SECONDARY_PROVENANCE_PAT.search(rec_src)
            or _SECONDARY_PROVENANCE_PAT.search(desc)
        )
        is_secondary = sec_coord or sec_text
        sec_tags = sorted(
            {
                m.group(0).lower().replace("uboats.net", "uboat.net")
                for m in _SECONDARY_PROVENANCE_PAT.finditer(
                    f"{coord_src} {rec_src} {desc}"
                )
            }
        )
        rows.append(
            _make_record(
                source="ie_nms_wiid",
                source_id=sid,
                name=clean_str(a.get("Wreck_Name")),
                lat=la,
                lon=lo,
                year_sunk=parse_year(
                    a.get("Date_of_Loss_Year_Only") or a.get("Date_of_Loss")
                ),
                narrative=_join_narrative(
                    a.get("Description"),
                    f"Place of loss: {a['Place_of_Loss']}"
                    if clean_str(a.get("Place_of_Loss"))
                    else None,
                    f"Sources: {a['Record_Source']}"
                    if clean_str(a.get("Record_Source"))
                    else None,
                ),
                ship_type=clean_str(a.get("Classification")),
                license=lic,
                license_url=lic_url,
                source_url="https://dahg.maps.arcgis.com/apps/webappviewer/index.html?id=89e50518e5f4437abfa6284ff39fd640",
                core_ok=not is_secondary,
                country_region="Ireland",
                coord_generalized=False,
                coord_precision=clean_str(a.get("Source_of_Co_ordinate")),
                status=f"Secondary provenance ({', '.join(sec_tags)})"
                if is_secondary
                else "Primary provenance",
                raw_category=(
                    "WIID_Secondary_Provenance_Coord"
                    if sec_coord
                    else (
                        "WIID_Secondary_Provenance_Text"
                        if sec_text
                        else "WIID_Located"
                    )
                ),
                retrieved_at=ret,
            )
        )
    return rows


def norm_jp_jcg_msil() -> list[dict[str, Any]]:
    d = RAW_DIR / "jp_jcg_msil"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Govt of Japan Standard Terms v2.0 WITH Hydrographic Activities Act Art. 25 caveat on ENC chart products -> core_ok=False
    lic = "Japan Govt Standard Terms v2.0 (subject to Hydrographic Activities Act Art. 25)"
    lic_url = "https://www1.kaiho.mlit.go.jp/copyright.html"

    for sub, prefix in [("wreck_point", "pt"), ("wreck_polygon", "poly")]:
        folder = d / sub
        if not folder.exists():
            continue
        ret = _meta_fetched_at(folder)
        for ft in _load_arcgis_batches(folder):
            a = ft.get("attributes") or {}
            oid = clean_str(a.get("objectid") or a.get("OBJECTID"))
            sid = f"{prefix}:{oid}"
            if not oid or sid in seen:
                continue
            seen.add(sid)
            la, lo, is_poly = _arcgis_geom_latlon(ft.get("geometry"))
            rows.append(
                _make_record(
                    source="jp_jcg_msil",
                    source_id=sid,
                    name=None,  # JCG MSIL charted wreck layer provides ENC source/date, no vessel name
                    lat=la,
                    lon=lo,
                    narrative=_join_narrative(
                        f"ENC cell: {a['dsnm']}" if clean_str(a.get("dsnm")) else None,
                        f"Source indicator: {a['sorind']}"
                        if clean_str(a.get("sorind"))
                        else None,
                        f"Source date: {a['sordat']}"
                        if clean_str(a.get("sordat"))
                        else None,
                    ),
                    ship_type="Charted Wreck (ENC)",
                    license=lic,
                    license_url=lic_url,
                    source_url="https://www.msil.go.jp/arcgis/rest/services/Hosted/wreck/FeatureServer",
                    core_ok=False,  # Art. 25 Hydrographic Activities Act caveat
                    country_region="Japan (JCG MSIL ENC)",
                    coord_generalized=is_poly,
                    coord_precision="polygon_centroid_enc"
                    if is_poly
                    else "enc_chart_point",
                    raw_category=sub,
                    retrieved_at=ret,
                )
            )
    return rows


def norm_ee_muinsuskaitse() -> list[dict[str, Any]]:
    folder = RAW_DIR / "ee_muinsuskaitse" / "kpo_malestised_wrecks"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Verified live in primary WFS GetCapabilities XML (gsavalik.envir.ee/geoserver/muinsuskaitse/wfs
    # & root /wfs: Fees=puudub/NONE, AccessConstraints=puudub/NONE, CC-BY 4.0) and INSPIRE GeoNetwork
    # record 0315d899-05e5-4635-bb2b-26f7fe6e03d1 (noLimitations / tingimusi ei rakendata).
    lic = "CC BY 4.0"
    lic_url = "https://creativecommons.org/licenses/by/4.0/"
    ret = _meta_fetched_at(folder)

    for ft in _load_wfs_pages(folder):
        pr = ft.get("properties") or {}
        nimi = clean_str(pr.get("nimi")) or ""
        tyyp_nimi = clean_str(pr.get("tyyp_nimi")) or ""
        tyyp_code = clean_str(pr.get("tyyp")) or "KPO_LIIK_ARHEOLOOGIAMALESTIS"
        # Strictly exclude terrestrial shipyard buildings (ehitismälestis) and non-wreck names.
        if "ehitismälestis" in tyyp_nimi.lower():
            continue
        nimi_l = nimi.lower()
        # Include official spelling typo 'Laevavarakk' (monument 27871) alongside 'vrakk'/'allveelaev'.
        if (
            "vrakk" not in nimi_l
            and "varakk" not in nimi_l
            and "allveelaev" not in nimi_l
        ):
            continue
        sid = (
            clean_str(pr.get("vk_registrinumber"))
            or clean_str(pr.get("vid"))
            or clean_str(pr.get("id"))
        )
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo, is_poly = _geojson_geom_latlon(ft.get("geometry"))
        reg_html = str(pr.get("register_url") or "")
        m_url = re.search(r'href="([^"]+)"', reg_html)
        url = (
            m_url.group(1).replace("&amp;", "&")
            if m_url
            else f"https://register.muinas.ee/public.php?menuID=monument&action=view&id={sid}"
        )
        is_wreck_structure = "rajatis" in nimi_l
        if is_wreck_structure:
            stype = "Structure (shipwreck-built)"
            rcat = f"{tyyp_code}:Wreck_Structure"
        elif "allveelaev" in nimi_l:
            stype = "Submarine wreck"
            rcat = f"{tyyp_code}:Submarine"
        else:
            stype = "Shipwreck (Protected Monument)"
            rcat = f"{tyyp_code}:Shipwreck"
        rows.append(
            _make_record(
                source="ee_muinsuskaitse",
                source_id=sid,
                name=nimi,
                lat=la,
                lon=lo,
                year_sunk=None,
                narrative=_join_narrative(
                    tyyp_nimi, pr.get("vk_mk_nimi"), pr.get("vk_ov_nimi")
                ),
                ship_type=stype,
                license=lic,
                license_url=lic_url,
                source_url=url,
                core_ok=True,
                country_region="Estonia",
                coord_generalized=is_poly,
                coord_precision="polygon_centroid" if is_poly else "monument_point",
                status=tyyp_nimi,
                raw_category=rcat,
                retrieved_at=ret,
            )
        )
    return rows


def norm_nl_zuidholland() -> list[dict[str, Any]]:
    folder = RAW_DIR / "nl_zuidholland" / "scheepsrestanten"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "Public Domain Mark 1.0"
    lic_url = "http://creativecommons.org/publicdomain/mark/1.0/deed.nl"
    ret = _meta_fetched_at(folder)

    for idx, ft in enumerate(_load_wfs_pages(folder), 1):
        pr = ft.get("properties") or {}
        sid = clean_str(pr.get("WAARNEMING")) or str(idx)
        if sid in seen:
            sid = f"{sid}_{idx}"
        seen.add(sid)
        la, lo, is_poly = _geojson_geom_latlon(ft.get("geometry"))
        gem = clean_str(pr.get("GEMEENTE"))
        rows.append(
            _make_record(
                source="nl_zuidholland",
                source_id=sid,
                name=f"Scheepsrestant {gem} ({sid})"
                if gem
                else f"Scheepsrestant {sid}",
                lat=la,
                lon=lo,
                narrative=_join_narrative(
                    pr.get("TOELICHTING"),
                    f"Period: {pr.get('BEGIN_PERIODE')} - {pr.get('EIND_PERIODE')}"
                    if clean_str(pr.get("BEGIN_PERIODE"))
                    else None,
                    f"Material: {pr.get('MATERIAAL')}, Condition: {pr.get('TOESTAND')}"
                    if clean_str(pr.get("MATERIAAL"))
                    else None,
                ),
                ship_type=_join_narrative(pr.get("ALG_CODE"), pr.get("SPEC_CODE")),
                license=lic,
                license_url=lic_url,
                source_url="https://data.overheid.nl/dataset/84012-cultuurhistorische-hoofdstructuur--scheepsrestanten",
                core_ok=True,
                country_region="Netherlands (South Holland)",
                coord_generalized=is_poly,
                coord_precision="archis_point",
                status=clean_str(pr.get("TOESTAND")),
                raw_category=clean_str(pr.get("ALG_CODE")),
                retrieved_at=ret,
            )
        )
    return rows


def norm_adriatic_adrireef() -> list[dict[str, Any]]:
    zp = RAW_DIR / "adriatic_adrireef" / "adrireef.zip"
    if not zp.exists():
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    ret = _meta_fetched_at(zp)
    lic = "CC BY 4.0"
    lic_url = "https://zenodo.org/records/24761809"

    with tempfile.TemporaryDirectory(prefix="adri_") as td:
        with zipfile.ZipFile(zp) as z:
            z.extract("75295_pipe.csv", td)
        with (Path(td) / "75295_pipe.csv").open(
            "r", encoding="utf-8", errors="replace", newline=""
        ) as f:
            for idx, r in enumerate(csv.DictReader(f), 1):
                if (clean_str(r.get("type")) or "").lower() != "wreck":
                    continue
                sid = f"adrireef_{idx}"
                if sid in seen:
                    continue
                seen.add(sid)
                la, lo = valid_lat_lon(r.get("latitude"), r.get("longitude"))
                # Dimension string like "95 / 14.81 / 7.60" (length / width / height in meters)
                dim = clean_str(r.get("dimension_leng_width_heigh_m"))
                length_m = (
                    _parse_measure_m(dim.split("/")[0], default_unit="m", max_val=500.0)
                    if dim
                    else None
                )
                depth_m = _parse_measure_m(
                    r.get("depth_m"), default_unit="m"
                ) or _parse_measure_m(r.get("min_depth_m"), default_unit="m")
                ton = parse_float(r.get("weight_or_displacement_tons"))
                if ton is not None and ton <= 0:
                    ton = None
                ctry = clean_str(r.get("country")) or "Adriatic Sea"
                wname = clean_str(r.get("name"))
                struct = clean_str(r.get("structure_wreck")) or "Wreck"
                is_aircraft = bool(
                    _ADRI_AIRCRAFT_PAT.search(f"{struct} {wname or ''}")
                )
                rows.append(
                    _make_record(
                        source="adriatic_adrireef",
                        source_id=sid,
                        name=wname,
                        lat=la,
                        lon=lo,
                        depth_m=depth_m,
                        length_m=length_m,
                        year_sunk=None,
                        narrative=_join_narrative(
                            f"Aircraft type: {struct}" if is_aircraft else None,
                            r.get("observations"),
                            f"Location: {r.get('location')}, {r.get('region')}, {ctry}"
                            if clean_str(r.get("location"))
                            else None,
                            f"Seabed: {r.get('surrounding_seabed')}"
                            if clean_str(r.get("surrounding_seabed"))
                            else None,
                            f"Literature: {r.get('available_literature')}"
                            if clean_str(r.get("available_literature"))
                            else None,
                        ),
                        ship_type="Aircraft" if is_aircraft else struct,
                        tonnage=ton,
                        license=lic,
                        license_url=lic_url,
                        source_url="https://zenodo.org/records/24761809",
                        core_ok=True,
                        country_region=f"Adriatic Sea ({ctry})",
                        coord_generalized=False,
                        coord_precision="adrireef_verified",
                        raw_category="ADRIREEF_Aircraft"
                        if is_aircraft
                        else "ADRIREEF_Wreck",
                        retrieved_at=ret,
                    )
                )
    return rows


def norm_es_galicia_ideg() -> list[dict[str, Any]]:
    folder = RAW_DIR / "es_galicia_ideg" / "catalogo_pecios"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Primary evidence conflict verified live: mapas.xunta.gal/aviso-legal & PGCIX §11.1 (pp. 62-63)
    # declare a custom license "compatible con CC-BY 4.0 INT" subject to product-specific terms,
    # whereas the official Xunta Open Data catalog record for PBA/Afeccions_PatrimonioCultural
    # (abertos.xunta.gal dataset 0541 HTML + DCAT-AP RDF) declares Creative Commons BY-SA 4.0
    # and MapServer/11 layer metadata has empty copyrightText/idCredit -> keep core_ok=False.
    lic = "Xunta de Galicia IDEG/PGCIX (compatible CC-BY 4.0 INT; abertos.xunta.gal 0541 Share-Alike 4.0 conflict)"
    lic_url = "https://mapas.xunta.gal/aviso-legal"
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        nome = clean_str(a.get("NOME")) or ""
        # Keep genuine shipwrecks/pecios (all 20 returned by PECIO/NAUFRAG/GALEON/SUBACU filter)
        if not any(
            k in nome.lower()
            for k in ("pecio", "naufrag", "galeón", "galeon", "subacu", "afundiment")
        ):
            continue
        sid = (
            clean_str(a.get("ID_IPAGA"))
            or clean_str(a.get("OBJECTID_1"))
            or clean_str(a.get("OBJECTID"))
        )
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo, is_poly = _arcgis_geom_latlon(ft.get("geometry"))
        rows.append(
            _make_record(
                source="es_galicia_ideg",
                source_id=sid,
                name=nome,
                lat=la,
                lon=lo,
                narrative=_join_narrative(
                    f"Concello: {a.get('CONCELLO')}, Provincia: {a.get('PROVINCIA')}"
                    if clean_str(a.get("CONCELLO"))
                    else None,
                    f"Documento: {a.get('DOCUMENTO')}"
                    if clean_str(a.get("DOCUMENTO"))
                    else None,
                    a.get("OBSERVACIO"),
                ),
                ship_type="Pecio arqueológico",
                license=lic,
                license_url=lic_url,
                source_url=clean_str(a.get("PUBLICACIO"))
                or "https://ideg.xunta.gal/servizos/rest/services/PBA/Afeccions_PatrimonioCultural/MapServer/11",
                core_ok=False,
                country_region="Spain (Galicia)",
                coord_generalized=is_poly,
                coord_precision="pba_catalogo_point",
                status=clean_str(a.get("INTERESE")),
                raw_category=clean_str(a.get("CONTORNO")) or "PECIO",
                retrieved_at=ret,
            )
        )
    return rows


def norm_gl_lake_ontario() -> list[dict[str, Any]]:
    p = RAW_DIR / "gl_lake_ontario" / "wrecks.csv"
    if not p.exists():
        return []
    rows: list[dict[str, Any]] = []
    ret = _meta_fetched_at(p)
    lic = "CC BY 4.0"
    lic_url = "http://creativecommons.org/licenses/by/4.0"

    for idx, line in enumerate(p.read_text("utf-8").splitlines(), 1):
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 2:
            continue
        la, lo = valid_lat_lon(parts[0], parts[1])
        if la is None or lo is None:
            continue
        rows.append(
            _make_record(
                source="gl_lake_ontario",
                source_id=f"lo_{idx:03d}",
                name=f"Lake Ontario Shipwreck #{idx}",
                lat=la,
                lon=lo,
                narrative="Verified historical shipwreck location in Lake Ontario (Conolly & Robertson 2025, Journal of Maritime Archaeology; Borealis doi:10.5683/SP3/Y2LHA1).",
                ship_type="Historical Shipwreck",
                license=lic,
                license_url=lic_url,
                source_url="https://doi.org/10.5683/SP3/Y2LHA1",
                core_ok=True,
                country_region="Great Lakes (Lake Ontario — Canada/US)",
                coord_generalized=False,
                coord_precision="academic_verified_4dp",
                raw_category="LakeOntario_Conolly2025",
                retrieved_at=ret,
            )
        )
    return rows


def norm_gl_wisconsin_dnr() -> list[dict[str, Any]]:
    folder = RAW_DIR / "gl_wisconsin_dnr" / "historic_shipwrecks"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Verified live: 0 CC-BY-SA occurrences in WI DNR DCAT catalog; dnr.wisconsin.gov/legal is a
    # general disclaimer with no explicit open reuse license and layer credits Wisconsin Historical Society.
    lic = "Wisconsin DNR Legal Disclaimer (no explicit open reuse license; WHS attribution)"
    lic_url = "https://dnr.wisconsin.gov/legal"
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        sid = clean_str(a.get("SITE_ID")) or clean_str(a.get("OBJECTID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo, is_poly = _arcgis_geom_latlon(ft.get("geometry"))
        if la is None or lo is None:
            la, lo = valid_lat_lon(a.get("Y_COORD"), a.get("X_COORD"))
        rows.append(
            _make_record(
                source="gl_wisconsin_dnr",
                source_id=sid,
                name=clean_str(a.get("SITE_NAME")),
                lat=la,
                lon=lo,
                depth_m=_parse_measure_m(a.get("DEPTH_FT"), default_unit="ft"),
                year_sunk=parse_year(a.get("YEAR_SANK")),
                narrative="Shallow historic shipwreck in Lake Michigan (Wisconsin Historical Society / Wisconsin DNR Lake Michigan State Water Trail).",
                ship_type="Historic Shipwreck",
                license=lic,
                license_url=lic_url,
                source_url=clean_str(a.get("SOURCE_URL"))
                or "https://dnrmaps.wi.gov/arcgis/rest/services/PR_TRAILS/PR_LAKE_MICHIGAN_STATE_WATER_TRAIL_Ext/MapServer/2",
                core_ok=False,
                country_region="Great Lakes (Wisconsin — Lake Michigan)",
                coord_generalized=is_poly,
                coord_precision=clean_str(a.get("ORIG_HRZ_COLL_MTHD_CODE")),
                year_built=parse_year(a.get("YEAR_BUILT")),
                raw_category="WI_DNR_Historic_Shipwreck",
                retrieved_at=ret,
            )
        )
    return rows


def norm_gl_michigan_dnr() -> list[dict[str, Any]]:
    folder = RAW_DIR / "gl_michigan_dnr" / "mupc_shipwrecks"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Verified live: 0 CC-BY-SA occurrences in MI DCAT catalog; AGOL item ccd21f038f474d8c8bbb0dd7f158fbf2
    # specifies custom Michigan public-record terms with indemnification clause + third-party MUPC credit.
    lic = "Michigan GIS Open Data Custom Public Record Terms (indemnification clause; third-party MUPC)"
    lic_url = "https://www.arcgis.com/sharing/rest/content/items/ccd21f038f474d8c8bbb0dd7f158fbf2?f=json"
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        # Use unique F__OBJECTID first (OBJECTID has nulls and duplicate 107).
        sid = clean_str(a.get("F__OBJECTID")) or clean_str(a.get("OBJECTID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo, is_poly = _arcgis_geom_latlon(ft.get("geometry"))
        if la is None or lo is None:
            la, lo = valid_lat_lon(
                a.get("LatitudeDecimalDegrees"), a.get("LongitudeDecimalDegrees")
            )
        ton = parse_float(a.get("Gross"))
        if ton is not None and ton <= 0:
            ton = None
        lake = clean_str(a.get("Lake"))
        verified = clean_str(a.get("Verified"))
        is_verified = (verified or "").lower() == "yes"
        rows.append(
            _make_record(
                source="gl_michigan_dnr",
                source_id=sid,
                name=clean_str(a.get("Vessel")),
                lat=la,
                lon=lo,
                depth_m=_parse_measure_m(a.get("Depth"), default_unit="ft"),
                length_m=_parse_measure_m(
                    a.get("Length"), default_unit="ft", max_val=500.0
                ),
                year_sunk=parse_year(a.get("LostYR")),
                narrative=_join_narrative(
                    a.get("Description"),
                    f"Lake: {lake}" if lake else None,
                    f"Preserve: {a['Preserve']}"
                    if clean_str(a.get("Preserve"))
                    else None,
                    f"Location: {a['Location']}"
                    if clean_str(a.get("Location"))
                    else None,
                    f"Builder: {a['Builder']} ({a.get('BuildPlace') or ''})"
                    if clean_str(a.get("Builder"))
                    else None,
                    f"Lives lost: {a['LivesLost']}"
                    if clean_str(a.get("LivesLost"))
                    else None,
                ),
                ship_type=clean_str(a.get("VesselType")),
                cargo=clean_str(a.get("Cargo")),
                tonnage=ton,
                license=lic,
                license_url=lic_url,
                source_url="https://services3.arcgis.com/Jdnp1TjADvSDxMAX/arcgis/rest/services/MUPC_Shipwreck_Locations_2020_view/FeatureServer/0",
                core_ok=False,
                country_region=f"Great Lakes (Michigan — Lake {lake})"
                if lake
                else "Great Lakes (Michigan)",
                coord_generalized=bool(is_poly or not is_verified),
                coord_precision="Verified"
                if is_verified
                else (f"Unverified ({verified})" if verified else "Unverified"),
                status="Verified location" if is_verified else "Unverified location",
                year_built=parse_year(a.get("Built")),
                cause_loss=clean_str(a.get("LossType")),
                raw_category="MI_DNR_MUPC",
                retrieved_at=ret,
            )
        )
    return rows


def norm_carib_noaa_sanctuaries() -> list[dict[str, Any]]:
    folder = RAW_DIR / "carib_noaa_sanctuaries" / "fknms_shipwreck_trail"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    # US federal work (17 U.S.C. §105); AGOL item bd358a25df514ec69a87da5e16383ead
    # documents NOAA NOS/ONMS/FKNMS ownership, 9-wreck trail scope, and citation request.
    lic = "Public Domain"
    lic_url = "https://www.arcgis.com/sharing/rest/content/items/bd358a25df514ec69a87da5e16383ead?f=json"
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        sid = clean_str(a.get("OBJECTID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo = valid_lat_lon(a.get("LatDD"), a.get("LonDD"))
        if la is None or lo is None:
            la, lo, _ = _arcgis_geom_latlon(ft.get("geometry"))
        site_name = clean_str(a.get("Site"))
        # FKNMS Trail publishes 11 points for 9 distinct wrecks:
        # Adelaide Baker (A) + (Cluster B), and Amesbury + Amesbury (Bow).
        is_subsite = bool(
            re.search(r"\((?:Cluster B|Bow)\)", site_name or "", re.I)
        )
        rows.append(
            _make_record(
                source="carib_noaa_sanctuaries",
                source_id=f"fknms:{sid}",
                name=site_name,
                lat=la,
                lon=lo,
                depth_m=_parse_measure_m(a.get("Depth_ft"), default_unit="ft"),
                narrative="NOAA Florida Keys National Marine Sanctuary Shipwreck Trail (9 historic wrecks across 11 trail points).",
                ship_type="Shipwreck Trail Site",
                license=lic,
                license_url=lic_url,
                source_url="https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/ShipwreckTrail_FKNMS/FeatureServer/4",
                core_ok=True,
                country_region="USA (Florida Keys — NOAA FKNMS)",
                coord_generalized=False,
                coord_precision="noaa_sanctuary_gps",
                status="Sub-site of multi-point wreck (9-wreck trail)"
                if is_subsite
                else "Primary wreck point (9-wreck trail)",
                raw_category="FKNMS_Shipwreck_Trail_Subsite"
                if is_subsite
                else "FKNMS_Shipwreck_Trail",
                retrieved_at=ret,
            )
        )
    return rows


def norm_carib_bermuda() -> list[dict[str, Any]]:
    folder = RAW_DIR / "carib_bermuda" / "historic_wrecks_open_2024"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    lic = "Government of Bermuda Historic Wrecks (Open) Disclaimer (no explicit CC/OGL/PD license)"
    lic_url = "https://www.arcgis.com/sharing/rest/content/items/3dd9ab265da1436ca4021d6ed7c10243?f=json"
    ret = _meta_fetched_at(folder)

    for ft in _load_arcgis_batches(folder):
        a = ft.get("attributes") or {}
        sid = clean_str(a.get("FID"))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        la, lo = valid_lat_lon(a.get("LATITUDE"), a.get("LONGITUDE"))
        if la is None or lo is None:
            la, lo, _ = _arcgis_geom_latlon(ft.get("geometry"))
        rows.append(
            _make_record(
                source="carib_bermuda",
                source_id=sid,
                name=clean_str(a.get("NAME")),
                lat=la,
                lon=lo,
                depth_m=_parse_measure_m(a.get("DEPTH"), default_unit="ft"),
                length_m=_parse_measure_m(
                    a.get("LENGTH"), default_unit="ft", max_val=500.0
                ),
                year_sunk=parse_year(a.get("SUNK")),
                narrative=_join_narrative(
                    "Bermuda Historic Wrecks Act 2001 open recreational dive wreck.",
                    f"Protection zone: {a['PROTECTION']}"
                    if clean_str(a.get("PROTECTION"))
                    else None,
                ),
                ship_type="Historic Wreck",
                license=lic,
                license_url=lic_url,
                source_url="https://services5.arcgis.com/YFNj7IqppWGZsn5o/arcgis/rest/services/Historic_Wrecks_Open_2024/FeatureServer/0",
                core_ok=False,
                country_region="Bermuda (NW Atlantic / Caribbean)",
                coord_generalized=False,
                coord_precision="government_open_wreck",
                status=f"Protection radius {a['PROTECTION']}"
                if clean_str(a.get("PROTECTION"))
                else "Open wreck",
                raw_category="Bermuda_Open_Wreck_2024",
                retrieved_at=ret,
            )
        )
    return rows


NORMALIZERS = [
    ("se_raa_fornsok", norm_se_raa_fornsok),
    ("au_auchd", norm_au_auchd),
    ("au_wa_wam", norm_au_wa_wam),
    ("au_vic_vhd", norm_au_vic_vhd),
    ("ca_ns_marine", norm_ca_ns_marine),
    ("no_kartverket_vrak", norm_no_kartverket_vrak),
    ("no_ra_kulturminner", norm_no_ra_kulturminner),
    ("fi_museovirasto", norm_fi_museovirasto),
    ("baltic_helcom", norm_baltic_helcom),
    ("fr_shom", norm_fr_shom),
    ("uk_wales_rcahmw", norm_uk_wales_rcahmw),
    ("uk_scotland_hes", norm_uk_scotland_hes),
    ("uk_england_he", norm_uk_england_he),
    ("uk_ni_hed", norm_uk_ni_hed),
    ("ie_nms_wiid", norm_ie_nms_wiid),
    ("jp_jcg_msil", norm_jp_jcg_msil),
    ("ee_muinsuskaitse", norm_ee_muinsuskaitse),
    ("nl_zuidholland", norm_nl_zuidholland),
    ("adriatic_adrireef", norm_adriatic_adrireef),
    ("es_galicia_ideg", norm_es_galicia_ideg),
    ("gl_lake_ontario", norm_gl_lake_ontario),
    ("gl_wisconsin_dnr", norm_gl_wisconsin_dnr),
    ("gl_michigan_dnr", norm_gl_michigan_dnr),
    ("carib_noaa_sanctuaries", norm_carib_noaa_sanctuaries),
    ("carib_bermuda", norm_carib_bermuda),
]


def build_records() -> dict[str, Any]:
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    all_rows: list[dict[str, Any]] = []
    per_source: list[dict[str, Any]] = []

    for key, fn in NORMALIZERS:
        recs = fn()
        if not recs:
            print(f"[WARN] {key}: 0 records", flush=True)
            continue
        # Audit per-source uniqueness & license invariants
        ids = [r["source_id"] for r in recs]
        assert len(ids) == len(set(ids)), f"Duplicate source_id in {key}"
        core_vals = {r["core_ok"] for r in recs}
        lics = sorted({r["license"] for r in recs})
        for r in recs:
            if r["core_ok"]:
                assert r["license"] in CORE_OK_LICENSE_FAMILIES, (
                    f"Invalid core_ok=True license {r['license']} in {key}"
                )
                assert r["license_url"], (
                    f"Missing license_url for core_ok=True in {key}"
                )
            if r["lat"] is not None or r["lon"] is not None:
                assert r["lat"] is not None and r["lon"] is not None, (
                    f"Partial coord in {key}/{r['source_id']}"
                )
                assert -90.0 <= r["lat"] <= 90.0 and -180.0 <= r["lon"] <= 180.0, (
                    f"Out-of-bounds coord in {key}/{r['source_id']}"
                )

        n_geo = sum(1 for r in recs if r["lat"] is not None)
        n_named = sum(1 for r in recs if r["name"] is not None)
        n_year = sum(1 for r in recs if r["year_sunk"] is not None)
        n_narr = sum(1 for r in recs if r["narrative"] is not None)
        n_depth = sum(1 for r in recs if r["depth_m"] is not None)
        n_core = sum(1 for r in recs if r["core_ok"])
        region_counts = Counter(
            r["country_region"] for r in recs if r["country_region"]
        )
        region_summary = " | ".join(reg for reg, _ in region_counts.most_common())
        per_source.append(
            {
                "source": key,
                "country_region": region_summary,
                "country_regions": dict(region_counts.most_common()),
                "records": len(recs),
                "core_ok_records": n_core,
                "non_core_records": len(recs) - n_core,
                "with_coords": n_geo,
                "with_name": n_named,
                "with_year_sunk": n_year,
                "with_depth_m": n_depth,
                "with_narrative": n_narr,
                "license": lics[0],
                "license_url": recs[0]["license_url"],
                "core_ok": bool(all(core_vals)),
                "core_ok_partial": bool(any(core_vals) and not all(core_vals)),
            }
        )
        all_rows.extend(recs)
        print(
            f"[NORM] {key:24s} n={len(recs):6d} geo={n_geo:6d} name={n_named:6d} yr={n_year:5d} core_ok={n_core}/{len(recs)} lic={lics[0]}",
            flush=True,
        )

    df = pd.DataFrame(all_rows, columns=ALL_COLS)
    # Enforce strict Arrow/Pandas column dtypes
    for col in ("lat", "lon", "depth_m", "length_m", "tonnage"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    for col in ("year_sunk", "year_built"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    df["core_ok"] = df["core_ok"].astype("bool")
    df["coord_generalized"] = df["coord_generalized"].astype("bool")
    for col in ALL_COLS:
        if col not in (
            "lat",
            "lon",
            "depth_m",
            "length_m",
            "tonnage",
            "year_sunk",
            "year_built",
            "core_ok",
            "coord_generalized",
        ):
            df[col] = df[col].astype("string")

    # Strict final assertions
    assert list(df.columns)[: len(REQUIRED_COLS)] == REQUIRED_COLS
    assert not df.duplicated(subset=["source", "source_id"]).any(), (
        "Duplicate (source, source_id) detected!"
    )
    assert df["source"].notna().all() and df["source_id"].notna().all()
    assert df["license"].notna().all() and df["source_url"].notna().all()

    out_parquet = INTERIM_DIR / "records.parquet"
    tmp_parquet = out_parquet.with_name(out_parquet.name + ".part")
    df.to_parquet(tmp_parquet, index=False, compression="zstd")
    tmp_parquet.replace(out_parquet)

    # Disk budget check (<= 6 GiB across data/raw/regional and data/interim/regional)
    raw_bytes = sum(p.stat().st_size for p in RAW_DIR.rglob("*") if p.is_file())
    interim_bytes = sum(p.stat().st_size for p in INTERIM_DIR.rglob("*") if p.is_file())
    total_gib = (raw_bytes + interim_bytes) / (1024**3)
    assert total_gib <= 6.0, f"Disk budget exceeded: {total_gib:.2f} GiB > 6.0 GiB"

    summary = {
        "generated_at": now_utc(),
        "output_parquet": str(out_parquet.relative_to(RAW_DIR.parents[2])),
        "parquet_sha256": sha256_file(out_parquet),
        "parquet_bytes": out_parquet.stat().st_size,
        "total_records": int(len(df)),
        "core_ok_records": int(df["core_ok"].sum()),
        "non_core_records": int((~df["core_ok"]).sum()),
        "with_coords": int(df["lat"].notna().sum()),
        "core_ok_with_coords": int((df["core_ok"] & df["lat"].notna()).sum()),
        "with_name": int(df["name"].notna().sum()),
        "with_year_sunk": int(df["year_sunk"].notna().sum()),
        "with_depth_m": int(df["depth_m"].notna().sum()),
        "with_length_m": int(df["length_m"].notna().sum()),
        "with_narrative": int(df["narrative"].notna().sum()),
        "total_sources": len(per_source),
        "core_ok_sources": sum(1 for x in per_source if x["core_ok"]),
        "non_core_sources": sum(1 for x in per_source if not x["core_ok"]),
        "disk_raw_mib": round(raw_bytes / (1024**2), 2),
        "disk_interim_mib": round(interim_bytes / (1024**2), 2),
        "disk_total_gib": round(total_gib, 4),
        "sources": per_source,
    }
    atomic_write_json(INTERIM_DIR / "summary.json", summary)
    print(
        f"\nWrote {out_parquet} ({summary['parquet_bytes'] / 1e6:.2f} MB, sha256={summary['parquet_sha256'][:16]}...)\n"
        f"Total records: {summary['total_records']:,} | core_ok=True: {summary['core_ok_records']:,} ({summary['core_ok_sources']} sources) "
        f"| core_ok=False: {summary['non_core_records']:,} ({summary['non_core_sources']} sources)\n"
        f"With coords: {summary['with_coords']:,} | Disk total: {summary['disk_total_gib']:.3f} GiB (cap 6.0 GiB)",
        flush=True,
    )
    return summary


if __name__ == "__main__":
    build_records()
