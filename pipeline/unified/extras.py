"""Loaders for verified compatible extras acquired into data/raw/unified/."""

from __future__ import annotations

import gzip
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup

from pipeline.unified.policy import (
    FORBIDDEN_PROVENANCE_RE,
    RAW_UNIFIED_DIR,
    SOURCE_POLICY,
    WIKI_TEXT_RE,
    collapse_ws,
    empty_v1_row,
    valid_coord,
)
from pipeline.unified.sources_local import sha256_file

DMS_RE = re.compile(
    r"(\d{1,3})\s*°\s*(\d{1,2})\s*['’′]\s*(\d{1,2}(?:[.,]\d+)?)\s*[\"”″']?\s*([NSEW])",
    re.I,
)
PL_UNKNOWN_RE = re.compile(r"^(?:wrak\s+nieznany|nieznany|nn\d*)$", re.I)

NO_TITLE_VESSEL_RE = re.compile(
    r"\b(?:skips?vrak|båtvrak|vrak(?:et|rester)?|skipsfunn|båtfunn|skutevrak|"
    r"forlis\w*|d/s|m/s|m/k|s/s|k/s|m/b|f/s|hms|knm|brigg|bark|skonnert|"
    r"dampskip|damper|tråler|kutter|snekke|seilbåt|seilskip|seilskute|"
    r"ferge|lekter|ubåt|u-båt|krigsskip|jager|fregatt|korvett|tankskip|"
    r"galeas|jakt|slupp|skøyte|frakteskute\w*|fraktebåt|frakteskøyte|"
    r"lasteskip|lastebåt|fiskebåt|fiskeskøyte|robåt|motorbåt|dampbåt|"
    r"slepebåt|taubåt|pram|båt(?:en)?|skip(?:et)?|skut(?:e|a)|jegt|jekt|"
    r"kanonbåt|torpedobåt|minesveiper|krysser|handelsskip|hvalbåt|losbåt|redningsskøyte)\b",
    re.I,
)
NO_TITLE_DENY_RE = re.compile(
    r"\b(?:flyvrak|fly\b|bombefly|jagerfly|sjøfly|helikopter|bilvrak|bil\b|lastebil|"
    r"togvrak|lokomotiv|stridsvogn|bunker|minnesmerke|bauta|statue|hytte\w*|"
    r"hoppbakke|gate\b|gaten\b|anker\w*|kirke|kirkegård|grav\b|gravminne|"
    r"begravd\w*|hestegrav\w*|stokkanker\w*|"
    r"fyr\b|fyrstasjon|festning|batteri|kanon\b|vanntyveri|skole|gård\b|hus\b|"
    r"brygge\b|kai\b|naust\b|verft\b|mølle|bro\b|bru\b|vei\b|tunnel|gruve|"
    r"båthus|båtstø|skipreide|skipsverft|steinkai)\b",
    re.I,
)
NO_BODY_AIR_RE = re.compile(r"\b(?:flyvrak|bombefly|jagerfly|sjøfly|helikopter|flystyrt|bilvrak)\b", re.I)
NO_BODY_ANCHOR_ONLY_RE = re.compile(r"^(?:beskrivelse:\s*)?(?:stokk)?anker\b", re.I)

VLIZ_AIR_RE = re.compile(r"\b(?:vliegtuig|aircraft|bomber|helikopter|seaplane|zeppelin)\b", re.I)
VLIZ_UNKNOWN_RE = re.compile(r"^(?:onbekend|unknown|nn|n\.?n\.?|\?)$", re.I)

FL_NAMES = {
    "city-of-hawkinsville": "City of Hawkinsville",
    "georges-valentine": "Georges Valentine",
    "half-moon": "Half Moon",
    "lofthus": "Lofthus",
    "regina": "Regina",
    "san-pedro": "San Pedro",
    "ss-copenhagen": "SS Copenhagen",
    "ss-tarpon": "SS Tarpon",
    "urca-de-lima": "Urca de Lima",
    "uss-massachusetts": "USS Massachusetts (BB-2)",
    "uss-narcissus": "USS Narcissus",
    "vamar": "Vamar",
}


def _verify_raw_unified(rel_paths: list[str]) -> None:
    manifest_p = RAW_UNIFIED_DIR / "MANIFEST.json"
    if not manifest_p.is_file():
        return
    data = json.loads(manifest_p.read_bytes())
    lookup = {f["path"]: f["sha256"] for f in data["files"]}
    for rel in rel_paths:
        if rel not in lookup:
            raise ValueError(f"{rel} missing from {manifest_p}")
        if sha256_file(RAW_UNIFIED_DIR / rel) != lookup[rel]:
            raise ValueError(f"SHA-256 mismatch for {RAW_UNIFIED_DIR / rel}")


def _parse_dms(text: Any) -> float | None:
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return None
    s = str(text).replace("\xa0", " ").strip()
    m = DMS_RE.search(s)
    if not m:
        return None
    deg, mins, secs, hemi = int(m.group(1)), int(m.group(2)), float(m.group(3).replace(",", ".")), m.group(4).upper()
    val = deg + mins / 60.0 + secs / 3600.0
    if hemi in {"S", "W"}:
        val = -val
    return val


def _parse_float(val: Any) -> float | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).replace("\xa0", " ").replace(",", ".").strip()
    m = re.match(r"^-?\d+(?:\.\d+)?$", s)
    if not m:
        return None
    return float(s)


def _load_poland(stats: dict[str, Any]) -> list[dict[str, Any]]:
    d = RAW_UNIFIED_DIR / "pl_gdynia_cc0"
    if not d.is_dir():
        return []
    specs = [
        ("gdynia_under_50m.xlsx", "gdynia_u50", "open_diving_under_50m", "https://dane.gov.pl/pl/dataset/592/resource/52241"),
        ("gdynia_over_50m.xlsx", "gdynia_o50", "open_diving_over_50m", "https://dane.gov.pl/pl/dataset/592/resource/50401"),
        ("gdynia_prohibited.xlsx", "gdynia_proh", "diving_prohibited_war_grave", "https://dane.gov.pl/pl/dataset/592/resource/52242"),
        ("szczecin_open.xlsx", "szczecin_open", "open_diving", "https://dane.gov.pl/pl/dataset/592/resource/2420"),
        ("szczecin_prohibited.xlsx", "szczecin_proh", "diving_prohibited", "https://dane.gov.pl/pl/dataset/592/resource/2410"),
    ]
    _verify_raw_unified([f"pl_gdynia_cc0/{fn}" for fn, *_ in specs])
    pol = SOURCE_POLICY["PL_GDYNIA"]
    rows: list[dict[str, Any]] = []
    dropped = Counter()

    for fn, prefix, status, url in specs:
        df = pd.read_excel(d / fn, sheet_name=0, header=None)
        hdrs = df.index[df[0].astype(str).str.strip().str.startswith("Lp.")].tolist()
        data = df.iloc[hdrs[0] + 1 :] if hdrs else df
        for ridx, row in data.iterrows():
            lp = collapse_ws(row[0])
            raw_name = collapse_ws(row[1])
            lat = _parse_dms(row[2])
            lon = _parse_dms(row[3])
            if lat is None or lon is None or not valid_coord(lat, lon):
                if lp and re.match(r"^(?:ź|ż)ródło\s*:", lp, re.I):
                    dropped["footer_note"] += 1
                elif lp or raw_name:
                    dropped["no_valid_coord"] += 1
                continue
            d_over = _parse_float(row[6]) if len(row) > 6 else None
            d_bed = _parse_float(row[7]) if len(row) > 7 else None
            depth = d_bed if (d_bed and 0 < d_bed <= 11000) else (d_over if (d_over and 0 < d_over <= 11000) else None)
            nm = re.sub(r"[„”]", '"', raw_name).strip() if raw_name else None
            if nm and nm.startswith('"') and nm.endswith('"') and nm.count('"') == 2:
                nm = nm[1:-1].strip()
            if nm and PL_UNKNOWN_RE.fullmatch(nm):
                nm = None
            lp_num = re.sub(r"[^0-9A-Za-z]+", "", lp or str(ridx))
            sid = f"{prefix}:{lp_num}"
            rec = empty_v1_row()
            rec.update(
                source="PL_GDYNIA",
                source_id=sid,
                rid=f"PL_GDYNIA:{sid}",
                original_id=lp.rstrip(".") if lp else None,
                lat=lat,
                lon=lon,
                name=nm,
                narrative=None,
                depth_m=depth,
                status=status,
                position_quality="official_maritime_office_dms",
                license="CC0-1.0",
                license_url="https://creativecommons.org/publicdomain/zero/1.0/",
                source_url=url,
                provider="pl_gdynia_cc0",
                regional_kind="hydrographic",
                exclusion=None,
                text_withheld=False,
                license_status=pol["status"],
                core_strict_open=pol["core"],
                license_raw=pol["license_raw"],
                attribution=pol["attribution"],
                has_exact_coords=True,
                is_primary_official=pol["official"],
                record_kind="wreck_site",
                coord_precision="exact",
            )
            rows.append(rec)

    stats["PL_GDYNIA"] = {"kept": len(rows), "dropped": dict(dropped)}
    return rows


def _load_sbnms(stats: dict[str, Any]) -> list[dict[str, Any]]:
    d = RAW_UNIFIED_DIR / "noaa_sbnms_pd"
    if not d.is_dir():
        return []
    _verify_raw_unified(["noaa_sbnms_pd/sites.geojson", "noaa_sbnms_pd/item_meta.json"])
    gj = json.loads((d / "sites.geojson").read_bytes())
    pol = SOURCE_POLICY["NOAA_SBNMS"]
    rows: list[dict[str, Any]] = []
    for f in gj.get("features") or []:
        pr = f.get("properties") or {}
        geom = f.get("geometry") or {}
        if geom.get("type") != "Point":
            continue
        lon, lat = float(geom["coordinates"][0]), float(geom["coordinates"][1])
        if not valid_coord(lat, lon):
            continue
        fid = str(pr.get("FID") or f.get("id"))
        nm = collapse_ws(pr.get("VesselName"))
        if nm and nm.casefold() in {"unknown", "unnamed", "unidentified"}:
            nm = None
        fath = _parse_float(pr.get("Fathoms"))
        depth = round(fath * 1.8288, 2) if fath and 0 < fath < 6000 else None
        rec = empty_v1_row()
        rec.update(
            source="NOAA_SBNMS",
            source_id=fid,
            rid=f"NOAA_SBNMS:{fid}",
            original_id=fid,
            lat=lat,
            lon=lon,
            name=nm,
            narrative=None,
            depth_m=depth,
            status=collapse_ws(pr.get("Status")) or "Historic",
            position_quality="noaa_garfo_approximate_avoidance_400ft",
            license="PD-US",
            license_url="https://www.fisheries.noaa.gov/resource/map/stellwagen-bank-national-marine-sanctuary-shipwreck-sites-0",
            source_url="https://www.arcgis.com/home/item.html?id=8a5f384811db41aba608c256fc222ce9",
            provider="noaa_sbnms_pd",
            regional_kind="heritage",
            exclusion=None,
            text_withheld=False,
            license_status=pol["status"],
            core_strict_open=pol["core"],
            license_raw=pol["license_raw"],
            attribution=pol["attribution"],
            has_exact_coords=False,
            is_primary_official=pol["official"],
            record_kind="wreck_site",
            coord_precision="approximate",
        )
        rows.append(rec)
    stats["NOAA_SBNMS"] = {"kept": len(rows)}
    return rows


def _load_vliz(stats: dict[str, Any]) -> list[dict[str, Any]]:
    d = RAW_UNIFIED_DIR / "be_vliz_unlabeled"
    if not d.is_dir():
        return []
    _verify_raw_unified(["be_vliz_unlabeled/scheepswrakken_20150922.geojson", "be_vliz_unlabeled/service_identification.xml"])
    gj = json.loads((d / "scheepswrakken_20150922.geojson").read_bytes())
    pol = SOURCE_POLICY["BE_VLIZ"]
    rows: list[dict[str, Any]] = []
    dropped = Counter()
    for f in gj.get("features") or []:
        pr = f.get("properties") or {}
        geom = f.get("geometry") or {}
        if geom.get("type") != "Point":
            dropped["non_point"] += 1
            continue
        lon, lat = float(geom["coordinates"][0]), float(geom["coordinates"][1])
        if not valid_coord(lat, lon):
            dropped["invalid_coord"] += 1
            continue
        cat = collapse_ws(pr.get("categorie"))
        nm = collapse_ws(pr.get("naam"))
        if (cat and VLIZ_AIR_RE.search(cat)) or (nm and VLIZ_AIR_RE.search(nm)):
            dropped["aircraft"] += 1
            continue
        if nm and VLIZ_UNKNOWN_RE.fullmatch(nm):
            nm = None
        fid = str(f.get("id") or "").removeprefix("scheepswrakken_20150922.")
        flag = collapse_ws(pr.get("nationalit"))
        if flag and flag.casefold() in {"onbekend", "unknown", "?"}:
            flag = None
        rec = empty_v1_row()
        rec.update(
            source="BE_VLIZ",
            source_id=fid,
            rid=f"BE_VLIZ:{fid}",
            original_id=fid,
            lat=lat,
            lon=lon,
            name=nm,
            narrative=None,
            ship_type=cat,
            flag=flag,
            status="vliz_northsea_2015",
            position_quality="vliz_wfs_point",
            license="UNLABELED-PUBLIC",
            license_url="https://geo.vliz.be/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
            source_url="https://geo.vliz.be/geoserver/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=NorthSea:scheepswrakken_20150922",
            provider="be_vliz_unlabeled",
            regional_kind="heritage",
            exclusion=None,
            text_withheld=False,
            license_status=pol["status"],
            core_strict_open=pol["core"],
            license_raw=pol["license_raw"],
            attribution=pol["attribution"],
            has_exact_coords=False,
            is_primary_official=pol["official"],
            record_kind="wreck_site",
            coord_precision="approximate",
        )
        rows.append(rec)
    stats["BE_VLIZ"] = {"kept": len(rows), "dropped": dict(dropped)}
    return rows


def _load_fl_mits(stats: dict[str, Any]) -> list[dict[str, Any]]:
    d = RAW_UNIFIED_DIR / "fl_mits_unlabeled"
    if not d.is_dir():
        return []
    pol = SOURCE_POLICY["FL_MITS"]
    rows: list[dict[str, Any]] = []
    dropped = Counter()
    for slug, display_name in sorted(FL_NAMES.items()):
        p = d / f"{slug}.html"
        if not p.is_file():
            continue
        _verify_raw_unified([f"fl_mits_unlabeled/{slug}.html"])
        soup = BeautifulSoup(p.read_bytes(), "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
            tag.decompose()
        paras = []
        for el in soup.find_all("p"):
            t = collapse_ws(el.get_text(" ", strip=True))
            if not t or len(t) < 40:
                continue
            if t.startswith(("DOWNLOAD THE ", "Quick Facts", "Florida's Museums in the Sea", "Florida Public Archaeology Network", "©")):
                continue
            if "207 E Main Street" in t or "(850) 595-0050" in t:
                continue
            paras.append(t)
        narr = collapse_ws(re.sub(r"\s+([,.;:!?])", r"\1", " ".join(paras)))
        if not narr or len(narr) < 80:
            dropped["short"] += 1
            continue
        if FORBIDDEN_PROVENANCE_RE.search(narr) or WIKI_TEXT_RE.search(narr):
            dropped["prohibited"] += 1
            continue
        url = f"https://museumsinthesea.fpan.us/preserves/{slug}/"
        rec = empty_v1_row()
        rec.update(
            source="FL_MITS",
            source_id=slug,
            rid=f"FL_MITS:{slug}",
            name=display_name,
            narrative=narr,
            status="fl_underwater_archaeological_preserve",
            license="UNLABELED-PUBLIC",
            license_url="https://museumsinthesea.fpan.us/",
            source_url=url,
            provider="fl_mits_unlabeled",
            exclusion="no_position",
            text_withheld=False,
            license_status=pol["status"],
            core_strict_open=pol["core"],
            license_raw=pol["license_raw"],
            attribution=pol["attribution"],
            has_exact_coords=False,
            is_primary_official=pol["official"],
            record_kind="documentary",
            coord_precision="unlocated",
        )
        rows.append(rec)
    stats["FL_MITS"] = {"kept": len(rows), "dropped": dict(dropped)}
    return rows


def _load_brukerminner(stats: dict[str, Any]) -> list[dict[str, Any]]:
    d = RAW_UNIFIED_DIR / "no_brukerminner_ccby4"
    gz = d / "brukerminner_wrecks_ccby4.jsonl.gz"
    if not gz.is_file():
        return []
    _verify_raw_unified(["no_brukerminner_ccby4/brukerminner_wrecks_ccby4.jsonl.gz"])
    pol = SOURCE_POLICY["NO_BRUKERMINNER"]
    rows: list[dict[str, Any]] = []
    dropped = Counter()
    with gzip.open(gz, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            feat = json.loads(line)
            pr = feat.get("properties") or {}
            fid = str(feat.get("id") or "")
            title = collapse_ws(str(pr.get("tittel") or "").replace('\\"', '"')) or ""
            body = collapse_ws(str(pr.get("beskrivelse") or "").replace('\\"', '"'))
            if (
                NO_TITLE_DENY_RE.search(title)
                or (body and NO_BODY_AIR_RE.search(body))
                or (body and NO_BODY_ANCHOR_ONLY_RE.match(body))
            ):
                dropped["non_vessel_denied"] += 1
                continue
            if not NO_TITLE_VESSEL_RE.search(title):
                dropped["title_not_vessel"] += 1
                continue
            blob = f"{title} {body or ''}"
            if FORBIDDEN_PROVENANCE_RE.search(blob) or WIKI_TEXT_RE.search(blob):
                dropped["prohibited_or_wiki"] += 1
                continue
            geom = feat.get("geometry") or {}
            if geom.get("type") != "Point":
                dropped["non_point"] += 1
                continue
            lon, lat = float(geom["coordinates"][0]), float(geom["coordinates"][1])
            if not valid_coord(lat, lon):
                dropped["invalid_coord"] += 1
                continue
            author = collapse_ws(pr.get("opprettet_av"))
            url = collapse_ws(pr.get("linkkulturminnesok")) or f"https://www.kulturminnesok.no/kart/?id={fid}"
            attr = f"{author}; {pol['attribution']}" if author else pol["attribution"]
            nm = title.rstrip(",.; ") if title else None
            if nm and nm.casefold() in {"vrak", "div vrak", "skipsvrak", "båtvrak"}:
                nm = None
            rec = empty_v1_row()
            rec.update(
                source="NO_BRUKERMINNER",
                source_id=fid,
                rid=f"NO_BRUKERMINNER:{fid}",
                original_id=fid,
                lat=lat,
                lon=lon,
                name=nm,
                narrative=body,
                author=author,
                status="citizen_science_report",
                position_quality="user_reported_wgs84",
                license="CC-BY-4.0",
                license_url="https://creativecommons.org/licenses/by/4.0/",
                source_url=url,
                provider="no_brukerminner_ccby4",
                regional_kind="report",
                exclusion=None,
                text_withheld=False,
                license_status=pol["status"],
                core_strict_open=pol["core"],
                license_raw=pol["license_raw"],
                attribution=attr,
                has_exact_coords=False,
                is_primary_official=pol["official"],
                record_kind="documentary",
                coord_precision="approximate",
            )
            rows.append(rec)
    stats["NO_BRUKERMINNER"] = {"kept": len(rows), "dropped": dict(dropped)}
    return rows


def load_acquired_extras() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stats: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    for fn in (_load_poland, _load_sbnms, _load_vliz, _load_fl_mits, _load_brukerminner):
        rows.extend(fn(stats))
    stats["total_extras_kept"] = len(rows)
    return rows, stats
