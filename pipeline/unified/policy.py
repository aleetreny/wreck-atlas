"""Schema, license classification, attribution, coordinate precision, and prose cleaning rules."""

from __future__ import annotations

import html
import json
import math
import re
from pathlib import Path
from typing import Any

import pyarrow as pa

ROOT = Path(__file__).resolve().parents[2]
V1_OBS_PATH = ROOT / "data" / "interim" / "observations.parquet"
OUT_DIR = ROOT / "data" / "interim" / "unified"
RAW_UNIFIED_DIR = ROOT / "data" / "raw" / "unified"
CREDITS_PATH = ROOT / "data" / "processed" / "core" / "credits.json"
AUDIT_PATH = ROOT / "research" / "audits" / "UNIFIED.md"

ALLOWED_LICENSE_STATUS = frozenset(
    {
        "verified_open",
        "share_alike",
        "presumed_open_unlabeled",
        "distinct_license_review",
        "nc_nd_restricted",
        "enrichment_only",
    }
)

ALLOWED_RECORD_KIND = frozenset(
    {
        "wreck_site",
        "hulk",
        "documentary",
        "historical_event",
        "unlocated",
    }
)

ALLOWED_COORD_PRECISION = frozenset(
    {
        "exact",
        "chart_polygon",
        "polygon_centroid",
        "approximate",
        "named_location",
        "unlocated",
    }
)

NEW_COLUMNS = [
    ("license_status", pa.large_string()),
    ("core_strict_open", pa.bool_()),
    ("license_raw", pa.large_string()),
    ("attribution", pa.large_string()),
    ("has_exact_coords", pa.bool_()),
    ("is_primary_official", pa.bool_()),
    ("record_kind", pa.large_string()),
    ("coord_precision", pa.large_string()),
]

REQUIRED_NON_NULL = [
    "rid",
    "source",
    "source_id",
    "license",
    "source_url",
    "license_status",
    "core_strict_open",
    "license_raw",
    "attribution",
    "has_exact_coords",
    "is_primary_official",
    "record_kind",
    "coord_precision",
]

V1_SCHEMA_FIELDS: list[tuple[str, pa.DataType]] = [
    ("source", pa.large_string()),
    ("source_id", pa.large_string()),
    ("lat", pa.float64()),
    ("lon", pa.float64()),
    ("license", pa.large_string()),
    ("source_url", pa.large_string()),
    ("status", pa.large_string()),
    ("position_quality", pa.large_string()),
    ("name", pa.large_string()),
    ("narrative", pa.large_string()),
    ("year_sunk", pa.int32()),
    ("discovery_year", pa.int32()),
    ("depth_m", pa.float64()),
    ("length_m", pa.float64()),
    ("ship_type", pa.large_string()),
    ("flag", pa.large_string()),
    ("cargo", pa.large_string()),
    ("tonnage", pa.float64()),
    ("tonnage_type", pa.large_string()),
    ("sensor", pa.large_string()),
    ("loss_date", pa.large_string()),
    ("year_min", pa.int32()),
    ("year_max", pa.int32()),
    ("origin_hint", pa.large_string()),
    ("destination_hint", pa.large_string()),
    ("exclusion", pa.large_string()),
    ("original_id", pa.large_string()),
    ("survey_method", pa.large_string()),
    ("provider", pa.large_string()),
    ("survey_id", pa.large_string()),
    ("photo_url", pa.large_string()),
    ("model_url", pa.large_string()),
    ("history_version", pa.large_string()),
    ("corroborated", pa.bool_()),
    ("chart", pa.large_string()),
    ("wiki_url", pa.large_string()),
    ("author", pa.large_string()),
    ("secondary_record", pa.bool_()),
    ("period", pa.large_string()),
    ("license_url", pa.large_string()),
    ("regional_kind", pa.large_string()),
    ("structured_built", pa.float64()),
    ("cause_hint", pa.large_string()),
    ("official_deaths", pa.float64()),
    ("official_yard", pa.large_string()),
    ("official_city", pa.large_string()),
    ("official_hp", pa.float64()),
    ("engine_hint", pa.large_string()),
    ("detail_received", pa.bool_()),
    ("official_owner", pa.large_string()),
    ("text_withheld", pa.bool_()),
    ("rid", pa.large_string()),
]

V1_COLUMNS = [name for name, _ in V1_SCHEMA_FIELDS]
UNIFIED_SCHEMA = pa.schema(
    [pa.field(name, dtype, nullable=True) for name, dtype in V1_SCHEMA_FIELDS]
    + [pa.field(name, dtype, nullable=True) for name, dtype in NEW_COLUMNS]
)

FORBIDDEN_PROVENANCE_RE = re.compile(r"wrecksite|gmwd|uboat[.]net", re.I)
WIKI_TEXT_RE = re.compile(r"wikipedia[.]org|wikimedia[.]org", re.I)
FORBIDDEN_HOST_RE = re.compile(
    r"wrecksite\.eu|gmwd|uboat\.net|seabed\.admiralty\.co\.uk|gdi\.bsh\.de|"
    r"greatlakes\.bgsu\.edu|greatlakeships\.org|maritimehistoryofthegreatlakes\.ca|"
    r"maps\.gov\.bc\.ca|geo\.onroerenderfgoed\.be|history\.uscg\.mil|"
    r"alaskashipwreck\.com|shipwreckmuseum\.com|data\.sa\.gov\.au|"
    r"trove\.scot|data\.nls\.uk|register\.muinas\.ee|api\.finna\.fi",
    re.I,
)

# 22 v1 core admitted sources (exact set in data/interim/observations.parquet where exclusion isna)
V1_CORE_SOURCES = frozenset(
    {
        "ADRI",
        "AUCHD",
        "AWOIS",
        "DARMC",
        "ENC",
        "FHA",
        "FKNMS",
        "HED",
        "HELCOM",
        "HERITAGE",
        "INFOMAR",
        "KART",
        "MKA",
        "NHLE",
        "NMRW",
        "NRHE",
        "NS",
        "RAA",
        "UKHO",
        "WAM",
        "WIID",
        "ZUID",
    }
)

# Source metadata: (license_status, core_strict_open, is_primary_official, license_raw_override, attribution)
def load_v1_credits() -> dict[str, dict[str, Any]]:
    data = json.loads(CREDITS_PATH.read_text(encoding="utf-8"))
    return data.get("sources", {})


SOURCE_POLICY: dict[str, dict[str, Any]] = {
    # v1 core 22 (verified open)
    "UKHO": dict(status="verified_open", core=True, official=True, license_raw="Open Government Licence v3.0 (OGL-3.0)"),
    "INFOMAR": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "AWOIS": dict(status="verified_open", core=True, official=True, license_raw="Public Domain (U.S. Federal Government work, 17 U.S.C. § 105)"),
    "WIID": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "HERITAGE": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "NRHE": dict(status="verified_open", core=True, official=True, license_raw="Open Government Licence v3.0 (OGL-3.0)"),
    "NMRW": dict(status="verified_open", core=True, official=True, license_raw="Open Government Licence v3.0 (OGL-3.0)"),
    "DARMC": dict(status="verified_open", core=True, official=False, license_raw="CC0 1.0 Universal Public Domain Dedication (CC0-1.0)"),
    "ENC": dict(status="verified_open", core=True, official=True, license_raw="Public Domain (U.S. Federal Government work, 17 U.S.C. § 105)"),
    "RAA": dict(status="verified_open", core=True, official=True, license_raw="CC0 1.0 Universal Public Domain Dedication (CC0-1.0)"),
    "AUCHD": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 3.0 Australia (CC-BY-3.0-AU)"),
    "WAM": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "VHD": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "NS": dict(status="verified_open", core=True, official=True, license_raw="Open Government Licence – Nova Scotia (OGL-NS)"),
    "KART": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "FHA": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "HELCOM": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution (CC-BY, version unspecified in HELCOM policy §5.2)"),
    "NHLE": dict(status="verified_open", core=True, official=True, license_raw="Open Government Licence v3.0 (OGL-3.0)"),
    "HED": dict(status="verified_open", core=True, official=True, license_raw="Open Government Licence v3.0 (OGL-3.0)"),
    "ZUID": dict(status="verified_open", core=True, official=True, license_raw="Public Domain Mark 1.0 (PDM-1.0)"),
    "ADRI": dict(status="verified_open", core=True, official=False, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "MKA": dict(status="verified_open", core=True, official=True, license_raw="Creative Commons Attribution 4.0 International (CC-BY-4.0)"),
    "FKNMS": dict(status="verified_open", core=True, official=True, license_raw="Public Domain (U.S. Federal Government work, 17 U.S.C. § 105)"),
    # v1 documentary / historical event
    "BOEM_AK": dict(
        status="verified_open",
        core=True,
        official=True,
        license_raw="Public Domain (U.S. Federal Government work, 17 U.S.C. § 105; BOEM explicit PD declaration)",
    ),
    # v1 previously isolated/excluded sources now unified per GOAL_SPEC_V2 §1.1
    "OXREP": dict(
        status="presumed_open_unlabeled",
        core=False,
        official=False,
        license_raw="Oxford Roman Economy Project (academic download; no explicit SPDX license header)",
        attribution="Oxford Roman Economy Project (OXREP) Shipwrecks Database v2.1 (Parker 1992; Strauss 2007/2013; Wilson, University of Oxford). Approximate anti-looting positions.",
    ),
    "MASS": dict(
        status="share_alike",
        core=False,
        official=False,
        license_raw="Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)",
        attribution="Maritime Stepping Stones (MaSS), Cultural Heritage Agency of the Netherlands (RCE) and individual contributors, CC BY-SA 4.0.",
    ),
    "WD": dict(
        status="enrichment_only",
        core=False,
        official=False,
        license_raw="CC0 1.0 Universal Public Domain Dedication (CC0-1.0)",
        attribution="Wikidata contributors (Q852190 shipwreck items), CC0 1.0. Community/imported enrichment layer, not a primary official register.",
    ),
    "external_fr_shom": dict(
        status="share_alike",
        core=False,
        official=True,
        license_raw="CC BY-SA 4.0",
        attribution="Shom, Base nationale des épaves et obstructions (doi:10.17183/EPAVES_OBSTRUCTIONS), CC BY-SA 4.0. Adaptation WreckAtlas.",
    ),
    "external_no_ra_kulturminner": dict(
        status="distinct_license_review",
        core=False,
        official=True,
        license_raw="Norwegian Licence for Open Government Data (NLOD) 1.0",
        attribution="Riksantikvaren, Kulturminnesøk / Askeladden, NLOD 1.0 (https://data.norge.no/nlod/no/1.0).",
    ),
    "external_jp_jcg_msil": dict(
        status="distinct_license_review",
        core=False,
        official=True,
        license_raw="Japan Govt Standard Terms v2.0 (subject to Hydrographic Activities Act Art. 25)",
        attribution="Japan Coast Guard (Hydrographic and Oceanographic Department), MSIL Umi-Shiru wreck layers (subject to Hydrographic Activities Act Art. 25).",
    ),
    "external_gl_michigan_dnr": dict(
        status="distinct_license_review",
        core=False,
        official=True,
        license_raw="Michigan GIS Open Data Custom Public Record Terms (indemnification clause; third-party MUPC)",
        attribution="Michigan Department of Natural Resources / Michigan Underwater Preserve Council (MUPC), Shipwreck Locations 2020.",
    ),
    "external_gl_wisconsin_dnr": dict(
        status="presumed_open_unlabeled",
        core=False,
        official=True,
        license_raw="Wisconsin DNR Legal Disclaimer (no explicit open reuse license; WHS attribution)",
        attribution="Wisconsin Department of Natural Resources and Wisconsin Historical Society, Lake Michigan State Water Trail historic shipwrecks.",
    ),
    "external_gl_lake_ontario": dict(
        status="verified_open",
        core=True,
        official=False,
        license_raw="Creative Commons Attribution 4.0 International (CC BY 4.0)",
        attribution="Conolly, J. & Robertson, C. (2025), Lake Ontario Historical Shipwreck Locations, Borealis doi:10.5683/SP3/Y2LHA1, CC BY 4.0.",
    ),
    "external_carib_bermuda": dict(
        status="presumed_open_unlabeled",
        core=False,
        official=True,
        license_raw="Government of Bermuda Historic Wrecks (Open) Disclaimer (no explicit CC/OGL/PD license)",
        attribution="Government of Bermuda, Department of Environment and Natural Resources, Historic Wrecks Open 2024 (Historic Wrecks Act 2001).",
    ),
    "external_es_galicia_ideg": dict(
        status="distinct_license_review",
        core=False,
        official=True,
        license_raw="Xunta de Galicia IDEG/PGCIX (compatible CC-BY 4.0 INT; abertos.xunta.gal 0541 CC BY-SA 4.0 conflict)",
        attribution="Cartografía cedida por © Instituto de Estudos do Territorio (IET) / Xunta de Galicia, Plan Básico Autonómico (IDEG / abertos.xunta.gal 0541).",
    ),
    # New local sources (GOAL_SPEC_V2 §1.1.7–1.1.9)
    "NZ_LINZ": dict(
        status="verified_open",
        core=True,
        official=True,
        license_raw="Creative Commons Attribution 4.0 International",
        attribution="Sourced from the LINZ Data Service (Toitū Te Whenua Land Information New Zealand) and licensed for reuse under the CC BY 4.0 licence.",
    ),
    "NMHR": dict(
        status="distinct_license_review",
        core=False,
        official=True,
        license_raw="OGL-UK-3.0 (child records declare OGL v3.0; MEDIN ISO Element 20.2 cites Heritage Gateway terms, pending verification)",
        attribution="Historic England, National Marine Heritage Record (via Unpath'd Waters / ADS). Contains public sector information licensed under OGL v3.0 (ISO Element 20.2 Heritage Gateway terms pending verification).",
    ),
    "ADS": dict(
        status="verified_open",
        core=True,
        official=False,
        license_raw="Creative Commons Attribution (CC-BY-4.0 / CC-BY-3.0 per record)",
        attribution="Archaeology Data Service (ADS) via Unpath'd Waters; creator attribution retained per record.",
    ),
    "DANS": dict(
        status="verified_open",
        core=True,
        official=False,
        license_raw="CC-BY-4.0 / CC0-1.0 per record (metadata only)",
        attribution="DANS Data Station Archaeology; rights-holder/author attribution retained per record.",
    ),
    "NOAA_ONMS": dict(
        status="verified_open",
        core=True,
        official=True,
        license_raw="Public Domain (U.S. Federal Government work, 17 U.S.C. § 105)",
        attribution="NOAA Office of National Marine Sanctuaries (U.S. Government public domain, 17 U.S.C. § 105).",
    ),
    "NPS": dict(
        status="verified_open",
        core=True,
        official=True,
        license_raw="Public Domain (U.S. Federal Government work, 17 U.S.C. § 105)",
        attribution="U.S. National Park Service (U.S. Government public domain, 17 U.S.C. § 105).",
    ),
    "CA_CRHP": dict(
        status="verified_open",
        core=True,
        official=True,
        license_raw="Open Government Licence – Canada (ca-ogl-lgo)",
        attribution="Parks Canada, Canadian Register of Historic Places. Contains information licensed under the Open Government Licence – Canada.",
    ),
    "NHHC_DANFS": dict(
        status="verified_open",
        core=True,
        official=True,
        license_raw="Public Domain (U.S. Navy / GPO print edition 1959–1981, 17 U.S.C. § 105; IA licenseurl=null)",
        attribution="U.S. Navy Department, Naval History and Heritage Command, Dictionary of American Naval Fighting Ships (Vols. I–VIII, U.S. GPO, 1959–1981).",
    ),
    # Verified public extras (acquired only after EXCLUDED_SOURCES / live license review)
    "PL_GDYNIA": dict(
        status="verified_open",
        core=True,
        official=True,
        license_raw="CC0 1.0 Universal Public Domain Dedication (CC0-1.0)",
        attribution="Urzędy Morskie w Gdyni i Szczecinie, Wykaz wraków statków morskich (dane.gov.pl dataset 592), CC0 1.0.",
    ),
    "NOAA_SBNMS": dict(
        status="verified_open",
        core=True,
        official=True,
        license_raw="Public Domain (U.S. Federal Government work, 17 U.S.C. § 105; NOAA NMFS/GARFO)",
        attribution="NOAA Fisheries (GARFO) & Stellwagen Bank National Marine Sanctuary, Shipwreck Sites 2020 (public domain; approximate representations).",
    ),
    "NO_BRUKERMINNER": dict(
        status="verified_open",
        core=True,
        official=False,
        license_raw="Creative Commons Attribution 4.0 International (CC BY 4.0)",
        attribution="Riksantikvaren, Kulturminnesøk – Brukerminner (user-contributed records), CC BY 4.0.",
    ),
    "BE_VLIZ": dict(
        status="presumed_open_unlabeled",
        core=False,
        official=False,
        license_raw="VLIZ GeoServer public WFS (Fees: NONE; AccessConstraints: 'Please contact VLIZ if you want to use a layer'; no explicit open license)",
        attribution="Flanders Marine Institute (VLIZ), NorthSea:scheepswrakken_20150922 (based on maritieme-archeologie.be, Belgian North Sea & Zeescheldt).",
    ),
    "FL_MITS": dict(
        status="presumed_open_unlabeled",
        core=False,
        official=True,
        license_raw="Florida Public Archaeology Network / Florida's Museums in the Sea (public state heritage program; no explicit CC license; © 2026 notice, no All Rights Reserved)",
        attribution="Florida's Museums in the Sea, Florida Division of Historical Resources / Florida Public Archaeology Network (FPAN).",
    ),
}


def valid_coord(lat: Any, lon: Any) -> bool:
    try:
        la = float(lat)
        lo = float(lon)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(la) and math.isfinite(lo)):
        return False
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        return False
    if la == 0.0 and lo == 0.0:
        return False
    return True


def collapse_ws(text: Any) -> str | None:
    if text is None:
        return None
    if isinstance(text, float) and math.isnan(text):
        return None
    s = html.unescape(str(text)).replace("\xa0", " ")
    s = " ".join(s.split())
    return s if s else None


def clean_html_prose(text: Any) -> str | None:
    if text is None:
        return None
    s = str(text)
    s = re.sub(r"<(?:br|/p|/div|/li|/tr|/h[1-6])\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = " ".join(s.split())
    return s if s else None


def clean_nmhr_desc(raw: Any) -> str | None:
    """Decode double-encoded Unpath'd NMHR description strings and strip 'Summary: ' prefix."""
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            decoded = json.loads(s)
            if isinstance(decoded, str):
                s = decoded
            else:
                s = s[1:-1]
        except json.JSONDecodeError:
            s = s[1:-1].replace('\\"', '"').replace("\\n", " ").replace("\\r", " ").replace("\\t", " ")
    else:
        s = s.replace("\\n", " ").replace('\\"', '"')
    s = clean_html_prose(s)
    if not s:
        return None
    s = re.sub(r"^(?:summary|description|full description)\s*:\s*", "", s, flags=re.I).strip()
    s = s.strip('"').strip()
    return s if s else None


def clean_isolated_narrative(source: str, text: Any) -> str | None:
    """Return real prose for non-v1-core rows, dropping synthesized ETL metadata/boilerplate."""
    s = collapse_ws(text)
    if not s:
        return None
    if source in {
        "external_jp_jcg_msil",
        "external_gl_wisconsin_dnr",
        "external_gl_lake_ontario",
        "external_carib_bermuda",
        "external_es_galicia_ideg",
        "VHD",
    }:
        return None
    if source == "MASS":
        return clean_html_prose(s)
    if source == "external_gl_michigan_dnr":
        parts = [
            p.strip()
            for p in s.split(" | ")
            if not p.strip().startswith(("Lake:", "Preserve:", "Location:", "Builder:", "Lives lost:"))
        ]
        return collapse_ws(" ".join(parts))
    if source == "external_no_ra_kulturminner":
        parts = [p.strip() for p in s.split(" | ") if not re.match(r"^Dating\s*:", p.strip(), re.I)]
        out = collapse_ws(" ".join(parts))
        return out
    if source == "external_fr_shom":
        parts = [
            p.strip()
            for p in s.split(" | ")
            if p.strip().casefold() not in {"inconnues", "inconnue", "inconnu", "navire.", "navire"}
        ]
        out = collapse_ws(" ".join(parts))
        return out
    if source == "NS":
        parts = [
            p.strip()
            for p in s.split(" | ")
            if not p.strip().startswith(("Location:", "Lives lost:", "Built at:"))
        ]
        return collapse_ws(" ".join(parts))
    return s


def _shom_precision_m(pq: str | None) -> float | None:
    if not pq:
        return None
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*m\b", str(pq), re.I)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


def classify_precision(
    source: str,
    lat: Any,
    lon: Any,
    position_quality: Any = None,
    regional_kind: Any = None,
    status: Any = None,
) -> tuple[str, bool]:
    """Return (coord_precision, has_exact_coords) for a row."""
    if not valid_coord(lat, lon):
        return "unlocated", False
    pq = str(position_quality).strip() if position_quality is not None and not (isinstance(position_quality, float) and math.isnan(position_quality)) else ""
    rk = str(regional_kind).strip() if regional_kind is not None and not (isinstance(regional_kind, float) and math.isnan(regional_kind)) else ""
    st = str(status).strip() if status is not None and not (isinstance(status, float) and math.isnan(status)) else ""

    if source in {"UKHO", "INFOMAR", "FKNMS", "HELCOM", "ADRI", "ZUID", "WIID", "external_gl_wisconsin_dnr", "external_gl_lake_ontario", "external_carib_bermuda", "external_es_galicia_ideg", "PL_GDYNIA"}:
        return "exact", True
    if source == "ENC":
        return ("chart_polygon", True) if pq == "chart_area" else ("exact", True)
    if source == "AWOIS":
        return ("exact", True) if pq in {"High", "Med"} else ("approximate", False)
    if source == "HERITAGE":
        return ("chart_polygon", True) if pq == "Polygon centroid" else ("exact", True)
    if source == "NMRW":
        if "named location" in pq.casefold():
            return "named_location", False
        if pq in {
            "Grid reference converted from a latitude and longitude coordinate",
            "Grid reference taken at centre of site",
        } and "wreck" in st.casefold():
            return "exact", True
        return "approximate", False
    if source == "NRHE":
        if st == "CAS" or pq == "General location":
            return "named_location", False
        if pq in {"NGR given to the nearest 1m", "NGR given to the nearest 10m"}:
            return "exact", True
        return "approximate", False
    if source in {"DARMC", "OXREP", "NS", "MASS", "WD", "ADS", "DANS", "NO_BRUKERMINNER", "BE_VLIZ", "NOAA_SBNMS"}:
        return "approximate", False
    if source == "AUCHD":
        return ("exact", True) if rk == "heritage" else ("approximate", False)
    if source == "FHA":
        return ("exact", True) if pq == "Tarkka (< 10 m)" else ("approximate", False)
    if source == "HED":
        if pq in {"Accurate", "Reasonable"} or (not pq and rk == "heritage"):
            return "exact", True
        return "approximate", False
    if source == "KART":
        return ("chart_polygon", True) if rk == "generalized" else ("exact", True)
    if source == "MKA":
        return ("chart_polygon", True) if pq == "polygon_centroid" else ("exact", True)
    if source in {"NHLE", "external_no_ra_kulturminner"}:
        return "polygon_centroid", False
    if source == "RAA":
        if pq == "polygon_centroid":
            return "polygon_centroid", False
        if rk == "heritage" and pq == "point_sweref99tm":
            return "exact", True
        return "approximate", False
    if source == "WAM":
        if re.search(r"gps|dgps|ran hydrographic|aerial|chart|survey|sonar|multibeam", pq, re.I):
            return "exact", True
        return "approximate", False
    if source == "external_fr_shom":
        pm = _shom_precision_m(pq)
        return ("exact", True) if (pm is not None and pm <= 100.0) else ("approximate", False)
    if source == "external_jp_jcg_msil":
        return ("chart_polygon", True) if pq == "polygon_centroid_enc" else ("exact", True)
    if source == "external_gl_michigan_dnr":
        return ("exact", True) if pq == "Verified" else ("approximate", False)
    return "approximate", False


def classify_record_kind(
    source: str,
    lat: Any,
    lon: Any,
    status: Any = None,
    position_quality: Any = None,
) -> str:
    st = str(status).strip() if status is not None and not (isinstance(status, float) and math.isnan(status)) else ""
    pq = str(position_quality).strip() if position_quality is not None and not (isinstance(position_quality, float) and math.isnan(position_quality)) else ""
    if source == "BOEM_AK":
        return "historical_event"
    if source in {"NOAA_ONMS", "NPS", "CA_CRHP", "ADS", "DANS", "FL_MITS"}:
        return "documentary"
    if not valid_coord(lat, lon):
        return "unlocated"
    if source == "NRHE" and st == "CAS":
        return "documentary"
    if source == "NMRW" and ("named location" in pq.casefold() or "wreck" not in st.casefold()):
        return "documentary"
    if source == "external_no_ra_kulturminner" and st == "FJE":
        return "documentary"
    return "wreck_site"


def attribution_for(source: str, provider: Any, credits: dict[str, dict[str, Any]]) -> str:
    if source == "RAA" and str(provider or "") == "se_raa_ksamsok_offshore":
        off = credits.get("RAA", {}).get("offshore", {}).get("credit")
        if off:
            return off
    pol = SOURCE_POLICY[source]
    if "attribution" in pol:
        return pol["attribution"]
    cred = credits.get(source, {}).get("credit")
    if cred:
        return cred
    raise KeyError(f"Missing attribution for source {source!r}")


def empty_v1_row() -> dict[str, Any]:
    return {col: None for col in V1_COLUMNS}
