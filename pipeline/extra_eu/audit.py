#!/usr/bin/env python3
"""Read-only forensic audit of staged sources in ``data/raw/extra_eu/``.

Computes exact counts, license breakdowns, vessel/non-vessel splits, narrative
lengths (>= 80 chars, raw & HTML-cleaned & distinct), provenance/secondary-source
flags, sensitivity indicators, and exact/prefix/500m overlap against the existing
repository tables (WITHOUT modifying production tables and WITHOUT emitting any
coordinates, NGRs, or sensitive locations into stdout or ``AUDIT_SUMMARY.json``).

Usage:
  PYTHONPATH="$PWD/_local/deps:$PWD" python pipeline/extra_eu/audit.py
"""

from __future__ import annotations

import gzip
import html
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[2]
STAGED = ROOT / "data" / "raw" / "extra_eu"
EVIDENCE = STAGED / "evidence"
OBS_PATH = ROOT / "data" / "interim" / "observations.parquet"
REG_PATH = ROOT / "data" / "interim" / "regional" / "records.parquet"

EARTH_R_M = 6_371_004.4
RADIUS_500M = 2.0 * np.sin(500.0 / (2.0 * EARTH_R_M))

FORBIDDEN_RE = re.compile(r"wrecksite|gmwd|uboat[.]net", re.I)
WIKI_RE = re.compile(r"\bwikipedi[aä]\b|\bwikidata\b", re.I)
COPYRIGHT_RE = re.compile(r"\bcopyright\b|©|\ball rights reserved\b", re.I)
UKHO_REF_RE = re.compile(r"\bukho\b|hydrographic office|\badmiralty\b", re.I)
SENSITIVE_RE = re.compile(
    r"protection of military remains|\bpmra\b|protected wreck|"
    r"protection of wrecks act|\bwar grave\b|human remains|"
    r"controlled site|designated site|military remains act",
    re.I,
)
NAMED_LOC_RE = re.compile(
    r"\bnamed location\b|not been found|not located|unlocated|"
    r"generalised|generalized|approximate position|recorded loss",
    re.I,
)
AIRCRAFT_SUBJ_RE = re.compile(
    r"\b(aircraft|aeroplane|airplane|seaplane|flying boat|helicopter|"
    r"airship|dirigible|glider|bomber|fighter|flying bomb|v1|v2|"
    r"biplane|monoplane|aircraft crash|floatplane|autogyro|balloon|"
    r"reconnaissance aircraft|torpedo bomber|maritime patrol aircraft)\b",
    re.I,
)
VESSEL_SUBJ_RE = re.compile(
    r"\b(ship|vessel|boat|craft|hulk|barge|schooner|brig|brigantine|"
    r"barque|barquentine|ketch|sloop|cutter|lugger|smack|trawler|drifter|"
    r"steamer|steamship|motor vessel|sailing vessel|cargo vessel|merchant|"
    r"collier|tanker|coaster|tug|lighter|wherry|punt|skiff|ferry|yacht|"
    r"warship|frigate|destroyer|corvette|minesweeper|submarine|u-boat|"
    r"cruiser|battleship|gunboat|sloop of war|torpedo boat|landing craft|"
    r"galley|galleon|carrack|cog|caravel|yawl|coble|dandy|billyboy|trow|"
    r"keel|snow|pink|hoy|ketch|galliot|felucca|xebec|dhow|sampan|"
    r"dugout|logboat|canoe|coracle|curragh|lifeboat|pilot boat|lightship|"
    r"dredger|hopper|cable layer|liner|passenger vessel|paddle steamer|"
    r"fishing vessel|fishing boat|whaler|privateer|East Indiaman|"
    r"armed merchant|liberty ship|monitor|minelayer|patrol vessel|"
    r"patrol boat|motor torpedo boat|motor gun boat|sailing ship|"
    r"square rigger|full rigged ship|three masted|steam drifter|"
    r"steam trawler|steam yacht|steam tug|steam launch|launch|pinnace|"
    r"dinghy|rowboat|rowing boat|gondola|flat|scow|shallop|puffer|"
    r"steam puffer|gabbard|fifie|zulu|ballast lighter|hulks|wrecks?)\b",
    re.I,
)
VESSEL_NON_WRECK_RE = re.compile(
    VESSEL_SUBJ_RE.pattern.replace("|wrecks?", ""), re.I
)
FASTENER_SUBJ_RE = re.compile(
    r"\b(fishermens?['’]?s? fastener|obstruction|foul ground|foul|"
    r"debris|snag|anchor|chain|cable|buoy|boiler|propeller|mine|"
    r"ordnance|munition|bomb|torpedo|depth charge|caisson|phoenix|"
    r"mulberry|bombardon|beacon|mooring|pipeline|wellhead|container|"
    r"paravane|sinker|wreckage of aircraft|vehicle|tank|car|lorry|"
    r"gun|cannon|dredging|material|stone|boulder|geological)\b",
    re.I,
)

# Redact coordinates/NGRs from any example prose printed in audit artifacts.
COORD_REDACT_PATTERNS = [
    re.compile(r"\b[A-Z]{2}\s?\d{3,6}\s?\d{3,6}\b"),  # UK OSGB/Irish NGR
    re.compile(r"\b\d{1,3}\s?[°ºd]\s?\d{1,2}(?:[.,]\d+)?\s?['’m]?(?:\s?\d{1,2}(?:[.,]\d+)?\s?[\"”s]?)?\s?[NSEW]\b", re.I),
    re.compile(r"-?\d{1,2}\.\d{3,}\s*[,/;\s]\s*-?\d{1,3}\.\d{3,}"),
    re.compile(r"\b\d{1,3}[-–]\d{2}(?:[-–]\d{2}(?:\.\d+)?)?\s?[NSEW]\b"),
    re.compile(r"\b(?:lat(?:itude)?|lon(?:g(?:itude)?)?|easting|northing|pos(?:ition)?|NGR|WGS84|ED50|ETRS89|OSGB)\s*[:=]?\s*[-+]?\d[\d.,\s°'\"NSEW/]*", re.I),
    re.compile(r"\b\d{5,7}\s*[,/]\s*\d{5,7}\b"),
]


def redact_coords(text: str) -> str:
    out = text
    for pat in COORD_REDACT_PATTERNS:
        out = pat.sub("[COORD_REDACTED]", out)
    return out


def collapse_ws(s: Any) -> str:
    if not isinstance(s, str):
        return ""
    return " ".join(s.split())


def clean_html_text(s: Any) -> str:
    if not isinstance(s, str):
        return ""
    t = re.sub(r"<(?:br|/p|/div|/li|/tr)\s*/?>", " ", s, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    return " ".join(t.split())


def norm_key(s: str) -> str:
    return collapse_ws(s).casefold()


def strip_summary_prefix(s: str) -> str:
    t = re.sub(r"^(?:summary|description|full description)\s*:\s*", "", s, flags=re.I)
    return t.strip().strip('"').strip("'").strip()


def read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def to_xyz(lats: list[float], lons: list[float]) -> np.ndarray:
    a = np.radians(np.asarray(lats, dtype=np.float64))
    b = np.radians(np.asarray(lons, dtype=np.float64))
    return np.stack([np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)], axis=1)


def count_within_500m(
    lats: list[float], lons: list[float], trees: dict[str, cKDTree]
) -> dict[str, int]:
    if not lats:
        return {k: 0 for k in trees}
    pts = to_xyz(lats, lons)
    out: dict[str, int] = {}
    for name, tree in trees.items():
        if tree.n == 0:
            out[name] = 0
            continue
        dists, _ = tree.query(pts, distance_upper_bound=RADIUS_500M)
        out[name] = int(np.isfinite(dists).sum())
    return out


def pcts(vals: list[int]) -> dict[str, int] | None:
    if not vals:
        return None
    arr = np.asarray(vals, dtype=np.int64)
    return {
        f"p{p}": int(np.percentile(arr, p)) for p in (10, 25, 50, 75, 90, 99)
    } | {"min": int(arr.min()), "max": int(arr.max())}


def has_ukho_prefix_match(key: str, ukho_prefixes_80: set[str], ukho_full: set[str]) -> bool:
    if key in ukho_full:
        return True
    if len(key) >= 80 and key[:80] in ukho_prefixes_80:
        return True
    return False


def load_repo_baseline() -> dict[str, Any]:
    con = duckdb.connect()
    rows = con.execute(
        f"""
        SELECT source, source_id, original_id, exclusion, text_withheld,
               narrative, lat, lon, name, year_sunk, license
        FROM '{OBS_PATH.as_posix()}'
        """
    ).fetchall()

    core_admitted_80: set[str] = set()
    core_admitted_raw_80: set[str] = set()
    unloc_80: set[str] = set()
    ukho_80: set[str] = set()
    ukho_pref80: set[str] = set()
    mass_80: set[str] = set()
    blocked_80: set[str] = set()
    source_ids_by_src: dict[str, set[str]] = {}
    orig_ids_by_src: dict[str, set[str]] = {}
    names_by_src: dict[str, set[str]] = {}
    coords_by_src: dict[str, tuple[list[float], list[float]]] = {}
    all_core_coords: tuple[list[float], list[float]] = ([], [])
    admitted_count = 0
    admitted_with_text80_rows = 0

    for src, sid, oid, excl, withheld, narr, lat, lon, name, yr, lic in rows:
        sid_s = str(sid) if sid is not None else ""
        if sid_s:
            source_ids_by_src.setdefault(src, set()).add(sid_s)
        if oid is not None and str(oid):
            orig_ids_by_src.setdefault(src, set()).add(str(oid))
        if name:
            names_by_src.setdefault(src, set()).add(collapse_ws(str(name)).casefold())

        nt = collapse_ws(narr) if isinstance(narr, str) else ""
        nk = nt.casefold()
        is_withheld = bool(withheld)

        if is_withheld and len(nt) >= 80:
            blocked_80.add(nk)

        if excl is None:
            admitted_count += 1
            if not is_withheld and len(nt) >= 80:
                admitted_with_text80_rows += 1
                core_admitted_80.add(nk)
                core_admitted_raw_80.add(nt)
            if lat is not None and lon is not None and np.isfinite(lat) and np.isfinite(lon):
                all_core_coords[0].append(float(lat))
                all_core_coords[1].append(float(lon))
                if src in ("UKHO", "HERITAGE", "NHLE", "NMRW", "NRHE", "RAA", "ZUID", "WIID", "FHA", "EMOD_WW", "KART", "INFOMAR"):
                    c = coords_by_src.setdefault(src, ([], []))
                    c[0].append(float(lat))
                    c[1].append(float(lon))
        elif excl == "no_position" and not is_withheld and len(nt) >= 80:
            unloc_80.add(nk)

        if src == "UKHO" and len(nt) >= 80:
            ukho_80.add(nk)
            ukho_pref80.add(nk[:80])
        if src == "MASS" and len(nt) >= 80:
            mass_80.add(nk)
        if src == "MASS" and lat is not None and lon is not None and np.isfinite(lat) and np.isfinite(lon):
            c = coords_by_src.setdefault("MASS_SAT", ([], []))
            c[0].append(float(lat))
            c[1].append(float(lon))

    # Also grab regional RAA source_ids directly
    reg_raa_ids: set[str] = set()
    if REG_PATH.exists():
        rrows = con.execute(
            f"SELECT source, source_id FROM '{REG_PATH.as_posix()}' WHERE lower(source) LIKE '%raa%' OR lower(source) LIKE '%fornsok%'"
        ).fetchall()
        for _, sid in rrows:
            if sid:
                reg_raa_ids.add(str(sid))

    trees: dict[str, cKDTree] = {}
    for k, (la, lo) in coords_by_src.items():
        trees[k] = cKDTree(to_xyz(la, lo))
    trees["ALL_CORE"] = cKDTree(to_xyz(*all_core_coords))

    return {
        "total_obs_rows": len(rows),
        "admitted_rows": admitted_count,
        "admitted_rows_text80": admitted_with_text80_rows,
        "core_admitted_unique80_casefold": len(core_admitted_80),
        "core_admitted_unique80_exact": len(core_admitted_raw_80),
        "core_admitted_80": core_admitted_80,
        "unloc_80": unloc_80,
        "ukho_80": ukho_80,
        "ukho_pref80": ukho_pref80,
        "mass_80": mass_80,
        "blocked_80": blocked_80,
        "source_ids_by_src": source_ids_by_src,
        "orig_ids_by_src": orig_ids_by_src,
        "names_by_src": names_by_src,
        "reg_raa_ids": reg_raa_ids,
        "trees": trees,
    }


def extract_unpathd_desc(data: dict[str, Any]) -> str:
    d = data.get("description")
    if isinstance(d, str):
        return d
    if isinstance(d, dict):
        return str(d.get("text") or "")
    if isinstance(d, list):
        parts = []
        for x in d:
            if isinstance(x, str):
                parts.append(x)
            elif isinstance(x, dict) and x.get("text"):
                parts.append(str(x["text"]))
        return " ".join(parts)
    return ""


def extract_unpathd_title(data: dict[str, Any]) -> str:
    t = data.get("title")
    if isinstance(t, str):
        return t
    if isinstance(t, dict):
        return str(t.get("text") or "")
    return ""


def extract_unpathd_labels(data: dict[str, Any], field: str) -> list[str]:
    vals = data.get(field) or []
    out = []
    if isinstance(vals, list):
        for v in vals:
            if isinstance(v, str) and v.strip():
                out.append(v.strip())
            elif isinstance(v, dict):
                lbl = v.get("prefLabel") or v.get("text") or v.get("label")
                if isinstance(lbl, str) and lbl.strip():
                    out.append(lbl.strip())
    elif isinstance(vals, dict):
        lbl = vals.get("prefLabel") or vals.get("text")
        if lbl:
            out.append(str(lbl).strip())
    return out


def extract_unpathd_point(data: dict[str, Any]) -> tuple[float | None, float | None, str]:
    sp = data.get("spatial")
    places = []
    lat = lon = None
    items = sp if isinstance(sp, list) else ([sp] if isinstance(sp, dict) else [])
    for it in items:
        if not isinstance(it, dict):
            continue
        pn = it.get("placeName")
        if pn:
            places.append(str(pn))
        gp = it.get("geopoint")
        if isinstance(gp, dict) and lat is None:
            la = gp.get("lat")
            lo = gp.get("lon")
            try:
                if la is not None and lo is not None:
                    lat = float(la)
                    lon = float(lo)
                    if not (np.isfinite(lat) and np.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
                        lat = lon = None
            except (TypeError, ValueError):
                lat = lon = None
    return lat, lon, " | ".join(places)


def classify_unpathd_record(
    native: list[str], derived: list[str], title: str, desc_clean: str
) -> str:
    n_low = [s.lower() for s in native]
    d_low = [s.lower() for s in derived]
    n_join = " ; ".join(n_low)
    has_wreck = ("wreck" in n_low) or ("wrecks (sites)" in d_low) or ("wreck" in d_low)
    has_air = bool(AIRCRAFT_SUBJ_RE.search(n_join))
    has_vessel_nonwreck = bool(VESSEL_NON_WRECK_RE.search(n_join))
    has_fastener = bool(FASTENER_SUBJ_RE.search(n_join))

    # Also check title for aircraft when nativeSubject is only "wreck"
    title_air = bool(
        re.search(
            r"\b(aircraft|aeroplane|seaplane|flying boat|helicopter|airship|"
            r"spitfire|hurricane|lancaster|wellington|blenheim|halifax|stirling|"
            r"beaufighter|mosquito|heinkel|junkers|dornier|messerschmitt|focke|"
            r"b-17|b-24|liberator|fortress|dakota|catalina|sunderland|beaufort|"
            r"whitley|hampden|typhoon|tempest|mustang|thunderbolt|lightning|"
            r"swordfish|albacore|barracuda|walrus|defiant|gladiator|lysander|"
            r"v1 flying bomb|flying bomb)\b",
            title,
            re.I,
        )
    )
    if has_air and has_vessel_nonwreck:
        return "aircraft_and_vessel_mixed"
    if has_air or (has_wreck and not has_vessel_nonwreck and title_air):
        return "aircraft"
    if has_wreck and has_fastener and not has_vessel_nonwreck:
        return "wreck_tagged_nonvessel_or_fastener"
    if has_wreck:
        return "wreck_vessel"
    if has_vessel_nonwreck:
        return "other_vessel_site"
    if has_fastener:
        return "fastener_or_obstruction"
    return "other_heritage"


def audit_nmhr(base: dict[str, Any]) -> tuple[dict[str, Any], set[str], set[str]]:
    path = STAGED / "uk_england_nmhr_unpathd" / "nmhr_ogl3.jsonl.gz"
    recs = read_jsonl_gz(path)
    rights = Counter()
    policies = Counter()
    res_types = Counter()
    has_types = Counter()
    buckets: dict[str, dict[str, Any]] = {}
    bucket_top_subj: dict[str, Counter[str]] = {}
    bucket_coords: dict[str, tuple[list[float], list[float]]] = {}
    bucket_coords_n80: dict[str, tuple[list[float], list[float]]] = {}

    flags = Counter()
    flags_vessel = Counter()
    desc_counter_vessel = Counter()
    id_overlaps = Counter()
    temporal_has = 0
    temporal_vessel = 0
    named_loc_place_vessel = 0
    summary_prefix_vessel = 0

    vessel_clean_keys_geo: set[str] = set()
    vessel_clean_keys_nogeo: set[str] = set()
    samples_by_len: dict[str, list[dict[str, Any]]] = {
        "80_149": [],
        "150_399": [],
        "400_999": [],
        "1000_plus": [],
    }
    nhle_ids = base["source_ids_by_src"].get("NHLE", set())
    her_ids = base["source_ids_by_src"].get("HERITAGE", set())
    her_oids = base["orig_ids_by_src"].get("HERITAGE", set())
    ukho_ids = base["source_ids_by_src"].get("UKHO", set())

    for r in recs:
        d = r.get("data") or {}
        rights[str(d.get("accessRights") or "<MISSING>").strip()] += 1
        policies[str(d.get("accessPolicy") or "<MISSING>").strip()] += 1
        res_types[str(d.get("resourceType") or "<MISSING>")] += 1
        for ht in (d.get("has_type") if isinstance(d.get("has_type"), list) else [d.get("has_type")]):
            if ht:
                has_types[str(ht)] += 1

        title = extract_unpathd_title(d)
        raw_desc = extract_unpathd_desc(d)
        desc_raw = collapse_ws(raw_desc)
        desc_clean = clean_html_text(raw_desc)
        desc_subst = strip_summary_prefix(desc_clean)
        native = extract_unpathd_labels(d, "nativeSubject")
        derived = extract_unpathd_labels(d, "derivedSubject")
        lat, lon, place_str = extract_unpathd_point(d)
        has_geo = lat is not None and lon is not None

        b = classify_unpathd_record(native, derived, title, desc_clean)
        st = buckets.setdefault(
            b,
            {
                "total": 0,
                "has_geo": 0,
                "has_desc": 0,
                "n80_raw": 0,
                "n80_clean": 0,
                "n80_subst": 0,
                "forbidden_rows": 0,
                "u80_all": set(),
                "u80_clean_noforb": set(),
                "u80_subst_noforb": set(),
                "u80_geo_noforb": set(),
                "u80_nogeo_noforb": set(),
                "u80_net_core": set(),
                "u80_net_core_unloc": set(),
                "u80_net_core_ukho_pref": set(),
                "u80_net_core_geo": set(),
                "lens_80": [],
            },
        )
        st["total"] += 1
        if has_geo:
            st["has_geo"] += 1
            bc = bucket_coords.setdefault(b, ([], []))
            bc[0].append(lat)  # type: ignore[arg-type]
            bc[1].append(lon)  # type: ignore[arg-type]
        if desc_clean:
            st["has_desc"] += 1
        for lbl in native:
            bucket_top_subj.setdefault(b, Counter())[lbl.lower()] += 1

        if d.get("temporal"):
            temporal_has += 1

        # ID checks
        oid = str(d.get("originalId") or "").strip()
        other_ids = d.get("otherId") or []
        all_id_strs = [oid]
        if isinstance(other_ids, list):
            for x in other_ids:
                all_id_strs.append(str(x))
        id_blob = " ".join(all_id_strs)
        if oid and oid in nhle_ids:
            id_overlaps["originalId_in_NHLE"] += 1
        if oid and (oid in her_ids or oid in her_oids):
            id_overlaps["originalId_in_HERITAGE"] += 1
        if oid and oid in ukho_ids:
            id_overlaps["originalId_in_UKHO"] += 1
        for x in all_id_strs:
            m = re.search(r"HOB_UID[:\s-]*(\d+)", x, re.I)
            if m and m.group(1) in (her_ids | her_oids):
                id_overlaps["HOB_UID_in_HERITAGE"] += 1

        all_text_blob = f"{title} {desc_clean} {id_blob} {d.get('identifier') or ''}"
        is_forb = bool(FORBIDDEN_RE.search(all_text_blob))
        is_wiki = bool(WIKI_RE.search(desc_clean))
        is_copy = bool(COPYRIGHT_RE.search(desc_clean))
        is_ukho_ref = bool(UKHO_REF_RE.search(desc_clean))
        is_sens = bool(SENSITIVE_RE.search(f"{title} {desc_clean}"))
        is_nloc = bool(NAMED_LOC_RE.search(f"{place_str} {desc_clean}"))
        is_nloc_place = "named location" in place_str.lower()

        if is_forb:
            flags["forbidden_wrecksite_gmwd_uboat"] += 1
        if is_wiki:
            flags["mentions_wikipedia_wikidata"] += 1
        if is_copy:
            flags["mentions_copyright"] += 1
        if is_ukho_ref:
            flags["mentions_ukho_admiralty"] += 1
        if is_sens:
            flags["mentions_pmra_pwa_wargrave"] += 1
        if is_nloc:
            flags["mentions_named_loc_or_unlocated"] += 1

        is_vessel_bucket = b in ("wreck_vessel", "other_vessel_site")
        if is_vessel_bucket:
            if d.get("temporal"):
                temporal_vessel += 1
            if is_nloc_place:
                named_loc_place_vessel += 1
            if desc_clean.lower().startswith("summary:"):
                summary_prefix_vessel += 1
            if is_forb:
                flags_vessel["forbidden_wrecksite_gmwd_uboat"] += 1
            if is_wiki:
                flags_vessel["mentions_wikipedia_wikidata"] += 1
            if is_copy:
                flags_vessel["mentions_copyright"] += 1
            if is_ukho_ref:
                flags_vessel["mentions_ukho_admiralty"] += 1
            if is_sens:
                flags_vessel["mentions_pmra_pwa_wargrave"] += 1
            if is_nloc:
                flags_vessel["mentions_named_loc_or_unlocated"] += 1

        if len(desc_raw) >= 80:
            st["n80_raw"] += 1
        if len(desc_clean) >= 80:
            st["n80_clean"] += 1
            ck = norm_key(desc_clean)
            st["u80_all"].add(ck)
            st["lens_80"].append(len(desc_clean))
            if is_forb:
                st["forbidden_rows"] += 1
            else:
                st["u80_clean_noforb"].add(ck)
                if len(desc_subst) >= 80:
                    st["n80_subst"] += 1
                    st["u80_subst_noforb"].add(norm_key(desc_subst))
                if has_geo:
                    st["u80_geo_noforb"].add(ck)
                    bcn = bucket_coords_n80.setdefault(b, ([], []))
                    bcn[0].append(lat)  # type: ignore[arg-type]
                    bcn[1].append(lon)  # type: ignore[arg-type]
                else:
                    st["u80_nogeo_noforb"].add(ck)
                if ck not in base["core_admitted_80"]:
                    st["u80_net_core"].add(ck)
                    if has_geo:
                        st["u80_net_core_geo"].add(ck)
                    if ck not in base["unloc_80"]:
                        st["u80_net_core_unloc"].add(ck)
                    if not has_ukho_prefix_match(ck, base["ukho_pref80"], base["ukho_80"]):
                        st["u80_net_core_ukho_pref"].add(ck)
                if b == "wreck_vessel":
                    if has_geo:
                        vessel_clean_keys_geo.add(ck)
                    else:
                        vessel_clean_keys_nogeo.add(ck)
            if is_vessel_bucket:
                desc_counter_vessel[desc_clean] += 1
                if not is_forb:
                    ln = len(desc_clean)
                    sb = (
                        "80_149"
                        if ln < 150
                        else "150_399"
                        if ln < 400
                        else "400_999"
                        if ln < 1000
                        else "1000_plus"
                    )
                    if len(samples_by_len[sb]) < 3 and ln % 7 == len(samples_by_len[sb]):
                        samples_by_len[sb].append(
                            {
                                "bucket": b,
                                "originalId": oid,
                                "title": redact_coords(title[:80]),
                                "len": ln,
                                "nativeSubject": native[:6],
                                "snippet": redact_coords(desc_clean[:280]),
                            }
                        )

    # Spatial overlap (< 500 m) for wreck_vessel and other_vessel_site
    target_trees = {
        k: base["trees"][k]
        for k in ("UKHO", "HERITAGE", "NHLE", "NMRW", "EMOD_WW", "ALL_CORE", "MASS_SAT")
        if k in base["trees"]
    }
    spatial_overlap = {}
    for b in ("wreck_vessel", "other_vessel_site", "aircraft"):
        if b in bucket_coords:
            spatial_overlap[f"{b}_all"] = count_within_500m(*bucket_coords[b], target_trees)
        if b in bucket_coords_n80:
            spatial_overlap[f"{b}_n80_noforb"] = count_within_500m(
                *bucket_coords_n80[b], target_trees
            )

    bucket_summary = {}
    for b, st in sorted(buckets.items(), key=lambda kv: -kv[1]["total"]):
        bucket_summary[b] = {
            "total": st["total"],
            "has_geo": st["has_geo"],
            "has_desc": st["has_desc"],
            "n80_raw": st["n80_raw"],
            "n80_clean": st["n80_clean"],
            "n80_subst_noforb": st["n80_subst"],
            "forbidden_rows_n80": st["forbidden_rows"],
            "unique80_all": len(st["u80_all"]),
            "unique80_clean_noforb": len(st["u80_clean_noforb"]),
            "unique80_subst_noforb": len(st["u80_subst_noforb"]),
            "unique80_geo_noforb": len(st["u80_geo_noforb"]),
            "unique80_nogeo_noforb": len(st["u80_nogeo_noforb"]),
            "unique80_net_new_vs_core_exact": len(st["u80_net_core"]),
            "unique80_net_new_vs_core_geo": len(st["u80_net_core_geo"]),
            "unique80_net_new_vs_core_plus_unloc": len(st["u80_net_core_unloc"]),
            "unique80_net_new_vs_core_and_ukho_prefix": len(st["u80_net_core_ukho_pref"]),
            "len_percentiles_80": pcts(st["lens_80"]),
            "top_native_subjects": bucket_top_subj.get(b, Counter()).most_common(15),
        }

    # Check exact otherId overlap format on a couple of HERITAGE records
    top_repeated = [
        {"count": c, "text": redact_coords(t[:200])}
        for t, c in desc_counter_vessel.most_common(10)
        if c > 1
    ]

    summary = {
        "total_records": len(recs),
        "unique_ids": len({r["id"] for r in recs}),
        "accessRights": dict(rights.most_common()),
        "accessPolicy": dict(policies.most_common()),
        "resourceType": dict(res_types.most_common()),
        "has_type": dict(has_types.most_common()),
        "temporal_present_all": temporal_has,
        "temporal_present_vessel": temporal_vessel,
        "named_location_in_placeName_vessel": named_loc_place_vessel,
        "summary_prefix_vessel": summary_prefix_vessel,
        "id_overlaps": dict(id_overlaps),
        "flags_all": dict(flags),
        "flags_vessel": dict(flags_vessel),
        "buckets": bucket_summary,
        "spatial_overlap_500m": spatial_overlap,
        "top_repeated_vessel_descriptions": top_repeated,
        "samples_redacted": samples_by_len,
    }
    return summary, vessel_clean_keys_geo, vessel_clean_keys_nogeo


def audit_ads(
    base: dict[str, Any], nmhr_keys: set[str]
) -> tuple[dict[str, Any], set[str], set[str]]:
    dest_dir = STAGED / "uk_ads_unpathd_ccby"
    files = sorted(dest_dir.glob("*.jsonl.gz"))
    per_file: dict[str, Any] = {}
    all_geo_keys: set[str] = set()
    all_nogeo_keys: set[str] = set()
    target_trees = {
        k: base["trees"][k]
        for k in ("UKHO", "NMRW", "HERITAGE", "NRHE", "NHLE", "ALL_CORE")
        if k in base["trees"]
    }

    for fp in files:
        recs = read_jsonl_gz(fp)
        rights = Counter()
        policies = Counter()
        contribs = Counter()
        creators = Counter()
        owners = Counter()
        buckets = Counter()
        flags = Counter()
        desc_counts = Counter()
        u80_all: set[str] = set()
        u80_vessel: set[str] = set()
        u80_vessel_geo: set[str] = set()
        u80_vessel_net_core: set[str] = set()
        u80_vessel_net_core_nmhr: set[str] = set()
        n80_vessel = 0
        has_geo_vessel = 0
        lats, lons = [], []
        lens = []
        samples = []

        for r in recs:
            d = r.get("data") or {}
            rights[str(d.get("accessRights") or "<MISSING>").strip()] += 1
            policies[str(d.get("accessPolicy") or "<MISSING>").strip()] += 1
            for field, ctr in (("contributor", contribs), ("creator", creators), ("owner", owners)):
                vals = d.get(field) or []
                for v in (vals if isinstance(vals, list) else [vals]):
                    if isinstance(v, dict) and v.get("name"):
                        ctr[str(v["name"]).strip()] += 1
                    elif isinstance(v, str) and v.strip():
                        ctr[v.strip()] += 1

            title = extract_unpathd_title(d)
            desc_clean = clean_html_text(extract_unpathd_desc(d))
            native = extract_unpathd_labels(d, "nativeSubject")
            derived = extract_unpathd_labels(d, "derivedSubject")
            lat, lon, _ = extract_unpathd_point(d)
            has_geo = lat is not None and lon is not None
            b = classify_unpathd_record(native, derived, title, desc_clean)
            buckets[b] += 1

            is_forb = bool(FORBIDDEN_RE.search(f"{title} {desc_clean} {d.get('identifier') or ''}"))
            if is_forb:
                flags["forbidden"] += 1
            if WIKI_RE.search(desc_clean):
                flags["wikipedia"] += 1
            if COPYRIGHT_RE.search(desc_clean):
                flags["copyright"] += 1
            if UKHO_REF_RE.search(desc_clean):
                flags["ukho_ref"] += 1
            if SENSITIVE_RE.search(desc_clean):
                flags["pmra_pwa"] += 1

            if len(desc_clean) >= 80:
                u80_all.add(norm_key(desc_clean))
                if b in ("wreck_vessel", "other_vessel_site"):
                    n80_vessel += 1
                    lens.append(len(desc_clean))
                    desc_counts[desc_clean] += 1
                    if not is_forb:
                        ck = norm_key(desc_clean)
                        u80_vessel.add(ck)
                        if has_geo:
                            has_geo_vessel += 1
                            lats.append(lat)  # type: ignore[arg-type]
                            lons.append(lon)  # type: ignore[arg-type]
                            u80_vessel_geo.add(ck)
                            all_geo_keys.add(ck)
                        else:
                            all_nogeo_keys.add(ck)
                        if ck not in base["core_admitted_80"]:
                            u80_vessel_net_core.add(ck)
                            if ck not in nmhr_keys:
                                u80_vessel_net_core_nmhr.add(ck)
                    if len(samples) < 4 and not is_forb:
                        samples.append(
                            {
                                "title": redact_coords(title[:80]),
                                "bucket": b,
                                "len": len(desc_clean),
                                "snippet": redact_coords(desc_clean[:260]),
                            }
                        )

        per_file[fp.name] = {
            "total": len(recs),
            "accessRights": dict(rights.most_common()),
            "accessPolicy": dict(policies.most_common()),
            "buckets": dict(buckets.most_common()),
            "flags": dict(flags),
            "top_contributors": contribs.most_common(10),
            "top_creators": creators.most_common(10),
            "top_owners": owners.most_common(10),
            "unique80_all": len(u80_all),
            "vessel_n80": n80_vessel,
            "vessel_n80_has_geo_noforb": has_geo_vessel,
            "vessel_unique80_noforb": len(u80_vessel),
            "vessel_unique80_geo_noforb": len(u80_vessel_geo),
            "vessel_unique80_net_new_vs_core": len(u80_vessel_net_core),
            "vessel_unique80_net_new_vs_core_and_nmhr": len(u80_vessel_net_core_nmhr),
            "len_percentiles_vessel_80": pcts(lens),
            "spatial_overlap_500m_vessel_n80": count_within_500m(lats, lons, target_trees),
            "top_repeated_vessel_descriptions": [
                {"count": c, "text": redact_coords(t[:200])}
                for t, c in desc_counts.most_common(8)
                if c > 1
            ],
            "samples_redacted": samples,
        }
    return per_file, all_geo_keys, all_nogeo_keys


def audit_se(base: dict[str, Any]) -> tuple[dict[str, Any], set[str], set[str]]:
    dest_dir = STAGED / "se_raa_ksamsok_offshore"
    raa_obs_ids = base["source_ids_by_src"].get("RAA", set())
    raa_reg_ids = base["reg_raa_ids"]
    raa_all_ids = raa_obs_ids | raa_reg_ids
    target_trees = {
        k: base["trees"][k] for k in ("RAA", "UKHO", "ALL_CORE") if k in base["trees"]
    }
    status_re = re.compile(
        r"\b(utgår|överförd|förstörd|felregistrering|avregistrerad|ej bekräftad|saknas)\b",
        re.I,
    )
    air_re = re.compile(r"\b(flygplan|flygvrak|helikopter|bombplan|jaktplan)\b", re.I)

    out: dict[str, Any] = {}
    offshore_geo_keys: set[str] = set()
    offshore_nogeo_keys: set[str] = set()

    for key in ("offshore_fartygs_cc0", "stockbat_fyndplats_cc0"):
        recs = read_jsonl_gz(dest_dir / f"{key}.jsonl.gz")
        in_raa = 0
        has_geo = 0
        dq = Counter()
        bdates = Counter()
        places = Counter()
        flags = Counter()
        n80 = 0
        u80_all: set[str] = set()
        u80_new_id: set[str] = set()
        u80_net_core: set[str] = set()
        u80_net_core_geo: set[str] = set()
        lens = []
        lats, lons = [], []
        samples = []

        for r in recs:
            idl = str(r.get("idLabel") or "").strip()
            rid = str(r.get("id") or "").strip()
            already = (idl in raa_all_ids) or (rid in raa_all_ids)
            if already:
                in_raa += 1
            la, lo = r.get("lat"), r.get("lon")
            geo = la is not None and lo is not None
            if geo:
                has_geo += 1
            dq[str(r.get("dataQuality") or "<MISSING>")] += 1
            bdates[str(r.get("buildDate") or "<MISSING>")] += 1
            places[str(r.get("placeLabel") or "<MISSING>")] += 1

            desc = clean_html_text(r.get("description") or "")
            is_forb = bool(FORBIDDEN_RE.search(desc))
            if is_forb:
                flags["forbidden"] += 1
            if WIKI_RE.search(desc):
                flags["wikipedia"] += 1
            if status_re.search(desc):
                flags["status_flag_in_desc"] += 1
            if air_re.search(desc):
                flags["aircraft_keyword"] += 1

            if len(desc) >= 80:
                n80 += 1
                lens.append(len(desc))
                ck = norm_key(desc)
                u80_all.add(ck)
                if not already and not is_forb:
                    u80_new_id.add(ck)
                    if geo:
                        lats.append(float(la))
                        lons.append(float(lo))
                    if ck not in base["core_admitted_80"]:
                        u80_net_core.add(ck)
                        if geo:
                            u80_net_core_geo.add(ck)
                    if key == "offshore_fartygs_cc0":
                        if geo:
                            offshore_geo_keys.add(ck)
                        else:
                            offshore_nogeo_keys.add(ck)
                if len(samples) < 4 and not already:
                    samples.append(
                        {
                            "idLabel": idl,
                            "itemLabel": r.get("itemLabel"),
                            "len": len(desc),
                            "snippet": redact_coords(desc[:260]),
                        }
                    )

        out[key] = {
            "total": len(recs),
            "already_in_repo_raa_by_id": in_raa,
            "strictly_absent_from_raa_by_id": len(recs) - in_raa,
            "has_geo": has_geo,
            "dataQuality": dict(dq.most_common()),
            "buildDates": dict(bdates.most_common(10)),
            "top_placeLabels": places.most_common(10),
            "flags": dict(flags),
            "n80": n80,
            "unique80_all": len(u80_all),
            "unique80_absent_from_raa_noforb": len(u80_new_id),
            "unique80_net_new_vs_core_exact": len(u80_net_core),
            "unique80_net_new_vs_core_geo": len(u80_net_core_geo),
            "len_percentiles_80": pcts(lens),
            "spatial_overlap_500m_new_n80": count_within_500m(lats, lons, target_trees),
            "samples_redacted": samples,
        }
    return out, offshore_geo_keys, offshore_nogeo_keys


def _dv_fields(block: dict[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not isinstance(block, dict):
        return out
    for f in block.get("fields") or []:
        tn = f.get("typeName")
        if tn:
            out[tn] = f.get("value")
    return out


def audit_nl_dans(base: dict[str, Any]) -> tuple[dict[str, Any], set[str], set[str]]:
    dest_dir = STAGED / "nl_dans_scheepswrak"
    zuid_names = base["names_by_src"].get("ZUID", set())
    mass_names = base["names_by_src"].get("MASS", set())
    ship_re = re.compile(
        r"\b(scheepswrak\w*|shipwreck\w*|scheepsrest\w*|scheepsvondst\w*|"
        r"vaartuig|kogge|tjalk|skûtsje|beurtschip|vrachtschip|waterschip|"
        r"vissersschip|kanonneerboot|oomboot|stoomschip|zeilschip|schip|"
        r"boot|bark|brik|schoener|fluit|spiegelschip|oostindi[eë]vaarder|"
        r"punter|aak|kotter|logger|bonsem|praam|schouw|hengst|hoogaars|"
        r"botter|bom|kof|galjoot|hooker|hoeker|polderwrak|wrakopgraving)\b",
        re.I,
    )
    air_re = re.compile(r"\b(vliegtuigwrak\w*|vliegtuig|aircraft|bomber|lancaster|wellington|spitfire|heinkel|junkers|dornier|messerschmitt)\b", re.I)
    other_wrak_re = re.compile(r"\b(autowrak\w*|fietswrak\w*|treinwrak\w*|wrakke\b|wrakhout)\b", re.I)
    parcel_re = re.compile(r"\b([A-Z]{1,2})\s*[- ]?\s*(\d{1,3})\b")

    out: dict[str, Any] = {}
    all_geo_keys: set[str] = set()
    all_nogeo_keys: set[str] = set()

    for key in ("dans_ccby4", "dans_cc0"):
        recs = read_jsonl_gz(dest_dir / f"{key}.jsonl.gz")
        cats = Counter()
        query_combos = Counter()
        schemes = Counter()
        rights_holders = Counter()
        terms_access = Counter()
        file_req = Counter()
        spatial_kinds = Counter()
        flags = Counter()
        parcel_hits = Counter()

        u80_all: set[str] = set()
        u80_ship: set[str] = set()
        u80_ship_pt: set[str] = set()
        u80_ship_nopt: set[str] = set()
        u80_ship_net_core: set[str] = set()
        u80_ship_net_core_mass: set[str] = set()
        n80_ship = 0
        lens = []
        samples = []

        for r in recs:
            mb = r.get("metadataBlocks") or {}
            cit = _dv_fields(mb.get("citation"))
            dr = _dv_fields(mb.get("dansRights"))
            dts = _dv_fields(mb.get("dansTemporalSpatial"))

            title = collapse_ws(cit.get("title") or r.get("search_name") or "")
            descs = []
            for d_item in (cit.get("dsDescription") or []):
                if isinstance(d_item, dict):
                    dv = d_item.get("dsDescriptionValue")
                    if isinstance(dv, dict) and dv.get("value"):
                        descs.append(clean_html_text(dv["value"]))
                    elif isinstance(dv, str):
                        descs.append(clean_html_text(dv))
            desc_clean = " ".join(x for x in descs if x)
            if not desc_clean and r.get("search_description"):
                desc_clean = clean_html_text(r["search_description"])

            query_combos["+".join(r.get("matched_queries") or [])] += 1
            for rh in (dr.get("dansRightsHolder") or []):
                if isinstance(rh, str) and rh.strip():
                    rights_holders[rh.strip()] += 1
            if r.get("termsOfAccess"):
                terms_access["has_termsOfAccess"] += 1
            if r.get("termsOfUse"):
                terms_access["has_termsOfUse"] += 1
            file_req[str(bool(r.get("fileAccessRequest")))] += 1

            pts = dts.get("dansSpatialPoint") or []
            has_pt = False
            for pt in (pts if isinstance(pts, list) else []):
                if not isinstance(pt, dict):
                    continue
                x = (pt.get("dansSpatialPointX") or {}).get("value")
                y = (pt.get("dansSpatialPointY") or {}).get("value")
                sch = (pt.get("dansSpatialPointScheme") or {}).get("value")
                if x is not None and y is not None and str(x).strip() and str(y).strip():
                    has_pt = True
                    schemes[str(sch or "<MISSING>")] += 1
            has_box = bool(dts.get("dansSpatialBox"))
            has_text_sp = bool(dts.get("dansSpatialCoverageText"))
            if has_pt:
                spatial_kinds["has_point"] += 1
            elif has_box:
                spatial_kinds["box_only"] += 1
            elif has_text_sp:
                spatial_kinds["text_only"] += 1
            else:
                spatial_kinds["none"] += 1

            blob = f"{title} {desc_clean}"
            if air_re.search(blob) and not ship_re.search(title):
                cat = "aircraft_wreck"
            elif other_wrak_re.search(blob) and not ship_re.search(blob):
                cat = "other_non_ship_wrak"
            elif ship_re.search(blob):
                cat = "shipwreck_related"
            else:
                cat = "ambiguous_or_other"
            cats[cat] += 1

            is_forb = bool(FORBIDDEN_RE.search(blob))
            if is_forb:
                flags["forbidden"] += 1
            if WIKI_RE.search(blob):
                flags["wikipedia"] += 1
            if COPYRIGHT_RE.search(blob):
                flags["copyright"] += 1

            # Check Flevoland/IJsselmeer parcel code match against ZUID / MASS names (aggregate only)
            if cat == "shipwreck_related":
                matched_z = False
                matched_m = False
                for let, num in parcel_re.findall(title):
                    cands = {f"{let} {num}".lower(), f"{let}-{num}".lower(), f"{let}{num}".lower()}
                    if any(c in zn for c in cands for zn in zuid_names):
                        matched_z = True
                    if any(c in mn for c in cands for mn in mass_names):
                        matched_m = True
                if matched_z:
                    parcel_hits["title_parcel_in_ZUID"] += 1
                if matched_m:
                    parcel_hits["title_parcel_in_MASS"] += 1

            if len(desc_clean) >= 80:
                ck = norm_key(desc_clean)
                u80_all.add(ck)
                if cat == "shipwreck_related":
                    n80_ship += 1
                    lens.append(len(desc_clean))
                    if not is_forb:
                        u80_ship.add(ck)
                        if has_pt:
                            u80_ship_pt.add(ck)
                            all_geo_keys.add(ck)
                        else:
                            u80_ship_nopt.add(ck)
                            all_nogeo_keys.add(ck)
                        if ck not in base["core_admitted_80"]:
                            u80_ship_net_core.add(ck)
                            if ck not in base["mass_80"]:
                                u80_ship_net_core_mass.add(ck)
                    if len(samples) < 4 and not is_forb:
                        samples.append(
                            {
                                "global_id": r.get("global_id"),
                                "title": redact_coords(title[:90]),
                                "has_pt": has_pt,
                                "len": len(desc_clean),
                                "snippet": redact_coords(desc_clean[:260]),
                            }
                        )

        out[key] = {
            "total": len(recs),
            "categories": dict(cats.most_common()),
            "query_combos": dict(query_combos.most_common()),
            "spatial_kinds": dict(spatial_kinds.most_common()),
            "spatial_point_schemes": dict(schemes.most_common()),
            "top_rights_holders": rights_holders.most_common(10),
            "terms_flags": dict(terms_access),
            "fileAccessRequest": dict(file_req),
            "flags": dict(flags),
            "parcel_hits_ship": dict(parcel_hits),
            "unique80_all": len(u80_all),
            "ship_n80": n80_ship,
            "ship_unique80_noforb": len(u80_ship),
            "ship_unique80_has_point_noforb": len(u80_ship_pt),
            "ship_unique80_no_point_noforb": len(u80_ship_nopt),
            "ship_unique80_net_new_vs_core": len(u80_ship_net_core),
            "ship_unique80_net_new_vs_core_and_mass": len(u80_ship_net_core_mass),
            "len_percentiles_ship_80": pcts(lens),
            "samples_redacted": samples,
        }
    return out, all_geo_keys, all_nogeo_keys


def inspect_extra_legal_details() -> dict[str, Any]:
    details: dict[str, Any] = {}
    wfs_p = EVIDENCE / "no_geonorge_wfs_247e750b.json"
    if wfs_p.exists():
        j = json.loads(wfs_p.read_text("utf-8"))
        details["no_wfs"] = {
            "Title": j.get("Title"),
            "DateUpdated": j.get("DateUpdated"),
            "Constraints": j.get("Constraints"),
        }
    oapi_p = EVIDENCE / "no_geonorge_oapi_47c7e832.json"
    if oapi_p.exists():
        j = json.loads(oapi_p.read_text("utf-8"))
        details["no_oapi"] = {
            "Title": j.get("Title"),
            "DateUpdated": j.get("DateUpdated"),
            "Constraints": j.get("Constraints"),
        }
    iso_p = EVIDENCE / "uk_medin_iso_nmhr_d6c7b0af.xml"
    if iso_p.exists():
        iso = iso_p.read_text("utf-8", "replace")
        blocks = re.findall(
            r"<gmd:resourceConstraints>.*?</gmd:resourceConstraints>", iso, flags=re.S
        )
        details["uk_nmhr_iso_constraints"] = [
            " ".join(re.sub(r"<[^>]+>", " ", b).split()) for b in blocks
        ]
    dg_p = EVIDENCE / "uk_datagovuk_nmhr.json"
    if dg_p.exists():
        j = json.loads(dg_p.read_text("utf-8")).get("result", {})
        details["uk_nmhr_dguk_extras"] = {
            e["key"]: e["value"]
            for e in (j.get("extras") or [])
            if any(k in e["key"].lower() for k in ("licen", "constraint", "access", "use", "guid", "contact", "spatial"))
        }
        details["uk_nmhr_dguk_resources"] = [
            {"name": res.get("name"), "format": res.get("format"), "url": res.get("url")}
            for res in (j.get("resources") or [])
        ]
    return details


def main() -> None:
    print("Loading repository baseline...")
    base = load_repo_baseline()
    print(
        f"  Baseline: obs={base['total_obs_rows']:,}, admitted={base['admitted_rows']:,}, "
        f"unique80_exact={base['core_admitted_unique80_exact']:,}, "
        f"unique80_casefold={base['core_admitted_unique80_casefold']:,}, "
        f"unloc_u80={len(base['unloc_80']):,}"
    )

    print("Auditing NMHR...")
    nmhr_sum, nmhr_geo, nmhr_nogeo = audit_nmhr(base)
    nmhr_all = nmhr_geo | nmhr_nogeo

    print("Auditing ADS...")
    ads_sum, ads_geo, ads_nogeo = audit_ads(base, nmhr_all)

    print("Auditing Sweden K-samsök...")
    se_sum, se_geo, se_nogeo = audit_se(base)

    print("Auditing Netherlands DANS...")
    nl_sum, nl_geo, nl_nogeo = audit_nl_dans(base)

    core = base["core_admitted_80"]
    core_plus_unloc = core | base["unloc_80"]

    # Conservative cross-source deduplicated unions (wreck_vessel only for NMHR,
    # vessel buckets for ADS, offshore_fartygs only for SE, shipwreck_related for NL)
    union_geo_no_nmhr = (ads_geo | se_geo | nl_geo) - core
    union_geo_with_nmhr = (nmhr_geo | ads_geo | se_geo | nl_geo) - core
    union_geo_no_nmhr_nopt = (ads_geo | se_geo) - core  # strictly WGS84 coords (excl DANS RD New / unlocated)
    union_all_with_nmhr_incl_nogeo = (
        nmhr_geo | nmhr_nogeo | ads_geo | ads_nogeo | se_geo | se_nogeo | nl_geo | nl_nogeo
    ) - core_plus_unloc

    manifest_path = STAGED / "MANIFEST.json"
    manifest_info = (
        json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else None
    )

    report = {
        "baseline": {
            "total_obs_rows": base["total_obs_rows"],
            "admitted_rows": base["admitted_rows"],
            "admitted_rows_text80": base["admitted_rows_text80"],
            "core_admitted_unique80_exact": base["core_admitted_unique80_exact"],
            "core_admitted_unique80_casefold": base["core_admitted_unique80_casefold"],
            "unlocated_unique80_casefold": len(base["unloc_80"]),
            "gap_to_35000_exact": 35000 - base["core_admitted_unique80_exact"],
            "gap_to_35000_casefold": 35000 - base["core_admitted_unique80_casefold"],
        },
        "disk_budget": (
            {
                "payload_bytes": manifest_info["payload_bytes"],
                "total_bytes_including_sidecars": manifest_info["total_bytes_including_sidecars"],
                "budget_bytes": manifest_info["budget_bytes"],
                "within_budget": manifest_info["within_budget"],
                "file_count": manifest_info["file_count"],
            }
            if manifest_info
            else None
        ),
        "uk_england_nmhr_unpathd": nmhr_sum,
        "uk_ads_unpathd_ccby": ads_sum,
        "se_raa_ksamsok_offshore": se_sum,
        "nl_dans_scheepswrak": nl_sum,
        "cross_source_net_new_unions_casefold": {
            "wgs84_geo_excl_nmhr_and_dans": len(union_geo_no_nmhr_nopt),
            "all_geo_excl_nmhr": len(union_geo_no_nmhr),
            "all_geo_incl_nmhr_wreck_vessel": len(union_geo_with_nmhr),
            "nmhr_wreck_vessel_geo_only_net_core": len(nmhr_geo - core),
            "ads_vessel_geo_only_net_core": len(ads_geo - core),
            "se_offshore_geo_only_net_core": len(se_geo - core),
            "nl_dans_has_point_net_core": len(nl_geo - core),
            "nl_dans_no_point_net_core_plus_unloc": len(nl_nogeo - core_plus_unloc),
            "all_incl_nogeo_net_core_plus_unloc": len(union_all_with_nmhr_incl_nogeo),
        },
        "extra_legal_details": inspect_extra_legal_details(),
    }

    out_path = STAGED / "AUDIT_SUMMARY.json"
    out_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {out_path}")
    print("\n=== KEY SUMMARY ===")
    print(json.dumps(report["cross_source_net_new_unions_casefold"], indent=2))
    print("\n=== EXTRA LEGAL DETAILS ===")
    print(json.dumps(report["extra_legal_details"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
