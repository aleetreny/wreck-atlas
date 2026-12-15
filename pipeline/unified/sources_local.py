"""Loaders for v1 base/isolated observations and all local GOAL_SPEC_V2 §1.1 datasets."""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd
from pyproj import Transformer
from shapely.geometry import shape

from pipeline.extra_eu import audit as eu
from pipeline.normalize import MISSING, NAMELESS, NONSHIP, clean, num, year
from pipeline.unified.policy import (
    FORBIDDEN_PROVENANCE_RE,
    ROOT,
    SOURCE_POLICY,
    V1_COLUMNS,
    WIKI_TEXT_RE,
    attribution_for,
    classify_precision,
    classify_record_kind,
    clean_html_prose,
    clean_isolated_narrative,
    clean_nmhr_desc,
    collapse_ws,
    empty_v1_row,
    valid_coord,
)

RAW = ROOT / "data" / "raw"
NAMELESS_RE = re.compile(NAMELESS)
MISSING_NAMES = MISSING | {"null", "none", "n/a", "unnamed"}

CATWRK_MAP = {
    "1": "non-dangerous wreck",
    "2": "dangerous wreck",
    "3": "distributed remains of wreck",
    "4": "wreck showing mast/masts",
    "5": "wreck showing any portion of hull or superstructure",
}
CATHLK_MAP = {
    "1": "floating restaurant",
    "2": "historic ship hulk",
    "3": "museum hulk",
    "4": "accommodation hulk",
    "5": "floating breakwater hulk",
    "6": "casino hulk",
    "7": "training vessel hulk",
}

DANS_DENY_TITLE = re.compile(
    r"vliegtuig|aircraft|bomber|autowrak|fietswrak|treinwrak|wrakhout|"
    r"bureauonderzoek|booronderzoek|archeologisch vooronderzoek|"
    r"inventariserend veldonderzoek|proefsleuven|begeleiding.*(?:weg|riool|dijk|kabel)",
    re.I,
)
DANS_SHIP_TITLE = re.compile(
    r"\b(?:scheepswrak\w*|shipwreck\w*|scheepsrest\w*|scheepsvondst\w*|"
    r"polderwrak\w*|wrakopgraving\w*|scheepsopgraving\w*|kogge|tjalk|"
    r"skûtsje|beurtschip|vrachtschip|waterschip|vissersschip|stoomschip|"
    r"zeilschip|oostindi[eë]vaarder|spiegelschip|fluit|punter|aak|kotter|"
    r"logger|praam|schouw|hengst|hoogaars|botter|kof|galjoot|hoeker|wrak\b)",
    re.I,
)
DANS_AIR_RE = re.compile(
    r"\b(?:vliegtuigwrak\w*|vliegtuig|aircraft|bomber|lancaster|wellington|spitfire|heinkel|junkers|dornier|messerschmitt)\b",
    re.I,
)
GFNMS_SKIP_OIDS = {2, 4, 6, 11, 12}  # Already present in farallones HTML pages
CRHP_IDS = {"15149", "15164", "15926", "19683", "14941", "15957", "17341"}
MADU_TEMPLATE = "The Welsh Wreck Research Project is a volunteer effort"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_manifest_files(manifest_path: Path, base_dir: Path, rel_paths: list[str]) -> dict[str, str]:
    data = json.loads(manifest_path.read_bytes())
    lookup = {item["path"]: item["sha256"] for item in data["files"]}
    verified: dict[str, str] = {}
    for rel in rel_paths:
        expected = lookup.get(rel)
        if not expected:
            raise ValueError(f"{rel} missing from {manifest_path}")
        actual = sha256_file(base_dir / rel)
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch for {base_dir / rel}")
        verified[rel] = actual
    return verified


def _clean_name(val: Any) -> str | None:
    s = collapse_ws(val)
    if not s:
        return None
    if s.casefold() in MISSING_NAMES:
        return None
    if NAMELESS_RE.fullmatch(s):
        return None
    return s


def load_v1_admitted(v1_df: pd.DataFrame, credits: dict[str, dict[str, Any]]) -> pd.DataFrame:
    """Return the exact 135,933 v1 admitted rows with ALL 52 original columns untouched + 8 new columns."""
    adm = v1_df[v1_df["exclusion"].isna()].copy().reset_index(drop=True)
    if len(adm) != 135_933:
        raise ValueError(f"Expected 135,933 v1 admitted rows, got {len(adm)}")
    lic_status: list[str] = []
    core_open: list[bool] = []
    lic_raw: list[str] = []
    attr: list[str] = []
    has_exact: list[bool] = []
    official: list[bool] = []
    rec_kind: list[str] = []
    c_prec: list[str] = []

    for r in adm.itertuples(index=False):
        pol = SOURCE_POLICY[r.source]
        prec, exact = classify_precision(
            r.source, r.lat, r.lon, r.position_quality, r.regional_kind, r.status
        )
        rk = classify_record_kind(r.source, r.lat, r.lon, r.status, r.position_quality)
        lic_status.append(pol["status"])
        core_open.append(bool(pol["core"]))
        lic_raw.append(pol["license_raw"])
        attr.append(attribution_for(r.source, r.provider, credits))
        has_exact.append(bool(exact))
        official.append(bool(pol["official"]))
        rec_kind.append(rk)
        c_prec.append(prec)

    adm["license_status"] = lic_status
    adm["core_strict_open"] = core_open
    adm["license_raw"] = lic_raw
    adm["attribution"] = attr
    adm["has_exact_coords"] = has_exact
    adm["is_primary_official"] = official
    adm["record_kind"] = rec_kind
    adm["coord_precision"] = c_prec
    return adm


def _oxrep_enrichment() -> dict[str, dict[str, Any]]:
    """Load OXREP supplemental columns and fix the 2 upstream shifted rows (Excel rows 5 & 6)."""
    ox_path = RAW / "catalog" / "oxrep.xlsx"
    meta = json.loads((RAW / "catalog" / "oxrep.xlsx.meta").read_bytes())
    if sha256_file(ox_path) != meta["sha256"]:
        raise ValueError("OXREP xlsx SHA-256 mismatch")
    frame = pd.read_excel(ox_path)
    out: dict[str, dict[str, Any]] = {}
    for i, r in frame.iterrows():
        sid = str(i + 2)
        shifted = i in (3, 4) and isinstance(r.get("Min depth"), str) and r.get("Min depth") == "Italy"
        if shifted:
            # Columns shifted right by 2 starting around Country/Min depth -> Marble holds Comments
            comment = collapse_ws(r.get("Marble"))
            period = collapse_ws(r.get("Comments"))
            depth = 30.0 if i == 3 else 5.5
            cargo = "amphorae" if r.get("Columns etc") == 1.0 else None
            out[sid] = dict(shifted=True, narrative=comment, period=period, depth_m=depth, cargo=cargo)
            continue
        extra: dict[str, Any] = {}
        period = collapse_ws(r.get("Period"))
        if period:
            extra["period"] = period
        dmin = num(r.get("Min depth"))
        dmax = num(r.get("Max depth"))
        if dmin is not None and dmax is not None and 0 < dmin <= dmax <= 11000:
            extra["depth_m"] = round((dmin + dmax) / 2.0, 2)
        elif dmin is not None and 0 < dmin <= 11000:
            extra["depth_m"] = dmin
        elif dmax is not None and 0 < dmax <= 11000:
            extra["depth_m"] = dmax
        el = r.get("Estimated length")
        if isinstance(el, (int, float)):
            lv = num(el)
            if lv and 0 < lv <= 500:
                extra["length_m"] = lv
        elif isinstance(el, str):
            m = re.search(r"(\d+(?:\.\d+)?)\s*m\b", el, re.I)
            if m:
                lv = float(m.group(1))
                if 0 < lv <= 500:
                    extra["length_m"] = lv
        et = num(r.get("Estimated tonnage"))
        if et and 0 < et <= 1_000_000:
            extra["tonnage"] = et
            extra["tonnage_type"] = "estimated (OXREP)"
        tags = []
        if r.get("Amphorae") is True or r.get("Amphorae") == 1:
            tags.append("amphorae")
        if r.get("Marble") is True or r.get("Marble") == 1:
            tags.append("marble")
        if r.get("Columns etc") is True or r.get("Columns etc") == 1:
            tags.append("stone columns")
        if r.get("Sarcophagi") is True or r.get("Sarcophagi") == 1:
            tags.append("sarcophagi")
        if r.get("Blocks") is True or r.get("Blocks") == 1:
            tags.append("stone blocks")
        other = collapse_ws(r.get("Other cargo"))
        if other and other.casefold() not in {"false", "true", "0", "1"}:
            tags.append(other)
        if tags:
            extra["cargo"] = "; ".join(tags)
        out[sid] = extra
    return out


def _wikidata_dates() -> dict[str, tuple[int | None, str | None]]:
    """Extract unambiguous loss/event dates from raw wikidata.json."""
    wd_path = RAW / "catalog" / "wikidata.json"
    meta = json.loads((RAW / "catalog" / "wikidata.json.meta").read_bytes())
    if sha256_file(wd_path) != meta["sha256"]:
        raise ValueError("wikidata.json SHA-256 mismatch")
    raw = json.loads(wd_path.read_bytes())
    by_id: dict[str, dict[str, set[str]]] = {}
    for b in raw["results"]["bindings"]:
        q = b["item"]["value"].split("/")[-1]
        d = by_id.setdefault(q, {"loss": set(), "event": set()})
        for k in ("loss", "event"):
            if k in b and b[k].get("value"):
                d[k].add(b[k]["value"])
    out: dict[str, tuple[int | None, str | None]] = {}
    for q, sets in by_id.items():
        val = None
        if len(sets["loss"]) == 1:
            val = next(iter(sets["loss"]))
        elif not sets["loss"] and len(sets["event"]) == 1:
            val = next(iter(sets["event"]))
        if not val:
            continue
        m = re.match(r"^(-?\d{4})-(\d{2})-(\d{2})", val)
        if m:
            yr = int(m.group(1))
            if -10000 <= yr <= 2026:
                ld = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                out[q] = (yr, ld)
    return out


def _alaska_meta() -> dict[str, dict[str, Any]]:
    """Load exact event_year, date_as_reported, and recovery_mentioned from alaska_events satellite + raw PDF."""
    sat = ROOT / "data" / "processed" / "satellites" / "alaska_events.parquet"
    df = pd.read_parquet(sat, columns=["source_id", "event_year", "date_as_reported", "recovery_mentioned"])
    return {
        str(r.source_id): dict(
            event_year=int(r.event_year) if pd.notna(r.event_year) else None,
            date_as_reported=collapse_ws(r.date_as_reported),
            recovery_mentioned=bool(r.recovery_mentioned),
        )
        for r in df.itertuples(index=False)
    }


def load_v1_isolated(
    v1_df: pd.DataFrame, credits: dict[str, dict[str, Any]], stats: dict[str, Any]
) -> list[dict[str, Any]]:
    """Load and unify previously isolated/excluded-by-license or unlocated v1 sources."""
    ox_extra = _oxrep_enrichment()
    wd_dates = _wikidata_dates()
    ak_meta = _alaska_meta()

    target_sources = {
        "OXREP",
        "MASS",
        "WD",
        "BOEM_AK",
        "VHD",
        "WIID",
        "NS",
        "NMRW",
        "external_fr_shom",
        "external_no_ra_kulturminner",
        "external_jp_jcg_msil",
        "external_gl_michigan_dnr",
        "external_gl_wisconsin_dnr",
        "external_gl_lake_ontario",
        "external_carib_bermuda",
        "external_es_galicia_ideg",
    }
    sub = v1_df[v1_df["exclusion"].notna() & v1_df["source"].isin(target_sources)]
    dropped = Counter()
    kept = Counter()
    rows: list[dict[str, Any]] = []

    for r in sub.itertuples(index=False):
        src = str(r.source)
        excl = str(r.exclusion)
        # Filter out non-wreck/third-party/not-total-loss exclusions
        if src == "BOEM_AK" and excl != "historical_event":
            dropped[f"BOEM_AK:{excl}"] += 1
            continue
        if src in {"WIID", "NS", "NMRW", "VHD"} and excl != "no_position":
            dropped[f"{src}:{excl}"] += 1
            continue
        if src == "external_fr_shom" and str(r.ship_type or "") in {"Aéronef", "Hélicoptère"}:
            dropped["external_fr_shom:aircraft"] += 1
            continue
        if excl in {"non_vessel", "third_party", "superseded_by_ukho", "not_classified_as_wreck", "withdrawn_or_uncertain"}:
            dropped[f"{src}:{excl}"] += 1
            continue

        rec = {col: getattr(r, col) for col in V1_COLUMNS}
        # Normalize pandas NA / NaN to Python None
        for k, v in rec.items():
            if v is pd.NA:
                rec[k] = None
            elif isinstance(v, float) and math.isnan(v):
                rec[k] = None

        rec["rid"] = f"{rec['source']}:{rec['source_id']}"
        rec["text_withheld"] = bool(rec.get("text_withheld") or False)

        # Source-specific enrichment & prose cleaning
        if src == "OXREP":
            ex = ox_extra.get(str(rec["source_id"]), {})
            if ex.get("shifted"):
                rec["narrative"] = ex.get("narrative")
                rec["cargo"] = ex.get("cargo")
                rec["period"] = ex.get("period")
                rec["depth_m"] = ex.get("depth_m")
            else:
                if ex.get("period") and not rec.get("period"):
                    rec["period"] = ex["period"]
                if ex.get("depth_m") and rec.get("depth_m") is None:
                    rec["depth_m"] = ex["depth_m"]
                if ex.get("length_m") and rec.get("length_m") is None:
                    rec["length_m"] = ex["length_m"]
                if ex.get("tonnage") and rec.get("tonnage") is None:
                    rec["tonnage"] = ex["tonnage"]
                    rec["tonnage_type"] = ex.get("tonnage_type")
                if ex.get("cargo"):
                    rec["cargo"] = ex["cargo"]
            rec["narrative"] = collapse_ws(rec.get("narrative"))
            rec["provider"] = rec.get("provider") or "oxrep"
        elif src == "MASS":
            if rec["text_withheld"]:
                rec["narrative"] = None
            else:
                rec["narrative"] = clean_isolated_narrative("MASS", rec.get("narrative"))
            rec["license_url"] = rec.get("license_url") or "https://creativecommons.org/licenses/by-sa/4.0/"
            rec["provider"] = rec.get("provider") or "rce_mass"
        elif src == "WD":
            rec["provider"] = "wikidata"
            rec["license_url"] = "https://creativecommons.org/publicdomain/zero/1.0/"
            dt = wd_dates.get(str(rec["source_id"]))
            if dt and rec.get("year_sunk") is None:
                rec["year_sunk"], rec["loss_date"] = dt
        elif src == "BOEM_AK":
            rec["provider"] = "boem_alaska_pd"
            rec["license_url"] = "https://www.boem.gov/regions/alaska-ocs-region/alaska-shipwrecks-1729-2000"
            am = ak_meta.get(str(rec["source_id"]))
            if am:
                rec["loss_date"] = am["date_as_reported"]
                if not am["recovery_mentioned"]:
                    rec["year_sunk"] = am["event_year"]
                else:
                    rec["status"] = "casualty_report_recovery_mentioned"
            rec["narrative"] = collapse_ws(rec.get("narrative"))
        elif src in {
            "external_fr_shom",
            "external_no_ra_kulturminner",
            "external_jp_jcg_msil",
            "external_gl_michigan_dnr",
            "external_gl_wisconsin_dnr",
            "external_gl_lake_ontario",
            "external_carib_bermuda",
            "external_es_galicia_ideg",
            "VHD",
            "NS",
        }:
            rec["narrative"] = clean_isolated_narrative(src, rec.get("narrative"))
            if src == "external_fr_shom":
                rec["license_url"] = "https://creativecommons.org/licenses/by-sa/4.0/"
            elif src == "external_gl_lake_ontario":
                rec["license_url"] = "https://creativecommons.org/licenses/by/4.0/"
        else:
            rec["narrative"] = collapse_ws(rec.get("narrative"))

        # Check forbidden provenance in narrative
        is_share_alike = SOURCE_POLICY[src]["status"] == "share_alike"
        narr = rec.get("narrative")
        if narr and (
            FORBIDDEN_PROVENANCE_RE.search(narr)
            or (not is_share_alike and WIKI_TEXT_RE.search(narr))
        ):
            rec["narrative"] = None
            rec["text_withheld"] = True

        # Ensure source_url is non-empty
        if not collapse_ws(rec.get("source_url")):
            raise ValueError(f"Missing source_url on {rec['rid']}")

        # Coordinates & exclusion contract
        has_pos = valid_coord(rec["lat"], rec["lon"])
        if not has_pos:
            rec["lat"] = None
            rec["lon"] = None
            rec["exclusion"] = "historical_event" if src == "BOEM_AK" else "no_position"
        else:
            rec["exclusion"] = None

        pol = SOURCE_POLICY[src]
        prec, exact = classify_precision(
            src, rec["lat"], rec["lon"], rec.get("position_quality"), rec.get("regional_kind"), rec.get("status")
        )
        rk = classify_record_kind(src, rec["lat"], rec["lon"], rec.get("status"), rec.get("position_quality"))
        attr = attribution_for(src, rec.get("provider"), credits)
        if src == "MASS" and rec.get("author"):
            attr = f"{rec['author']}; {attr}"

        rec["license_status"] = pol["status"]
        rec["core_strict_open"] = bool(pol["core"])
        rec["license_raw"] = pol["license_raw"]
        rec["attribution"] = attr
        rec["has_exact_coords"] = bool(exact)
        rec["is_primary_official"] = bool(pol["official"])
        rec["record_kind"] = rk
        rec["coord_precision"] = prec

        rows.append(rec)
        kept[src] += 1

    stats["v1_isolated_kept"] = dict(sorted(kept.items()))
    stats["v1_isolated_dropped"] = dict(sorted(dropped.items()))
    return rows


def load_nz_linz(stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Load LINZ NZ 11 wreck layers (412 raw) + 6 hulk layers (13 raw), CC BY 4.0."""
    root = RAW / "regional" / "nz_linz"
    wreck_manifest = json.loads((root / "MANIFEST.json").read_bytes())
    hulk_manifest = json.loads((root / "hulks" / "MANIFEST.json").read_bytes())
    pol = SOURCE_POLICY["NZ_LINZ"]

    rows: list[dict[str, Any]] = []
    dropped = Counter()
    kept_wrecks = 0
    kept_hulks = 0
    fidn_counts = Counter()

    def _ingest_layer(path: Path, layer_id: int, title: str, expected_sha: str, expected_n: int, is_hulk: bool) -> None:
        nonlocal kept_wrecks, kept_hulks
        if sha256_file(path) != expected_sha:
            raise ValueError(f"LINZ SHA-256 mismatch: {path}")
        fc = json.loads(path.read_bytes())
        feats = fc.get("features") or []
        if len(feats) != expected_n:
            raise ValueError(f"LINZ feature count mismatch in {path}: {len(feats)} != {expected_n}")
        is_poly = layer_id in {50764, 51790, 50565, 50687, 51215}
        is_small_scale = layer_id == 50424
        for idx, f in enumerate(feats):
            pr = f.get("properties") or {}
            geom = f.get("geometry")
            if not geom:
                dropped["no_geometry"] += 1
                continue
            gtype = geom.get("type", "")
            if gtype == "Point":
                lon, lat = float(geom["coordinates"][0]), float(geom["coordinates"][1])
            else:
                pt = shape(geom).representative_point()
                lon, lat = float(pt.x), float(pt.y)
            # LINZ hydrographic layers use continuous [165, 201] longitude across the antimeridian
            # (Cook Islands, Tonga, Samoa, Tokelau, Niue, Chatham). Wrap after representative_point().
            if 180.0 < lon <= 360.0:
                lon -= 360.0
            if not valid_coord(lat, lon):
                dropped["invalid_coord"] += 1
                continue

            wreck_of = collapse_ws(pr.get("wreck_of"))
            inform = collapse_ws(pr.get("inform"))
            if wreck_of and wreck_of.casefold() in {"plane", "aircraft", "helicopter"}:
                dropped["aircraft_wreck_of"] += 1
                continue
            if inform and re.search(r"\bhelicopter\s+wreck\b|\baircraft\b|\bplane\b", inform, re.I):
                dropped["aircraft_inform"] += 1
                continue

            raw_id = str(f.get("id") or f"layer-{layer_id}.{idx + 1}")
            feat_num = raw_id.split(".")[-1] if "." in raw_id else raw_id
            sid = f"{layer_id}:{feat_num}"
            orig_id = collapse_ws(pr.get("fidn") or pr.get("t50_fid"))
            if pr.get("fidn") and not is_hulk:
                fidn_counts[str(pr["fidn"])] += 1

            name = _clean_name(pr.get("objnam") or pr.get("name") or pr.get("name_ascii"))
            ship_type = "hulk" if is_hulk else (wreck_of if wreck_of and wreck_of.casefold() != "ship" else None)
            narr: str | None = None
            if inform:
                if inform.casefold() == "barge" and not ship_type:
                    ship_type = "barge"
                elif inform.casefold() in {"tiroa", "wild wave"} and not name:
                    name = inform
                elif len(inform) >= 25 and not inform.casefold().startswith("dries "):
                    narr = inform

            depth_val = num(pr.get("valsou"))
            depth_m = depth_val if depth_val is not None and 0 < depth_val <= 11000 else None
            len_val = num(pr.get("horlen"))
            length_m = len_val if len_val is not None and 0 < len_val <= 500 else None

            if is_hulk:
                status = CATHLK_MAP.get(str(pr.get("cathlk") or ""), "hulk")
            else:
                status = CATWRK_MAP.get(str(pr.get("catwrk") or ""), "topo wreck point" if "Topo" in title else "wreck")

            sordat = collapse_ws(pr.get("sordat"))
            disc_yr = year(sordat[:4]) if sordat and len(sordat) >= 4 and sordat[:4].isdigit() else None

            if is_poly or gtype != "Point":
                prec, exact = "chart_polygon", True
                pq = "linz_polygon_representative_point"
            elif is_small_scale:
                prec, exact = "approximate", False
                pq = "linz_hydro_small_scale"
            else:
                prec, exact = "exact", True
                pq = "linz_hydro_point" if "Hydro" in title else "linz_topo_point"

            rec = empty_v1_row()
            rec.update(
                source="NZ_LINZ",
                source_id=sid,
                rid=f"NZ_LINZ:{sid}",
                original_id=orig_id,
                lat=float(lat),
                lon=float(lon),
                license="CC-BY-4.0",
                license_url="https://creativecommons.org/licenses/by/4.0/",
                source_url=f"https://data.linz.govt.nz/layer/{layer_id}/",
                provider="nz_linz",
                chart=f"LINZ-{layer_id}",
                name=name,
                narrative=narr,
                ship_type=ship_type,
                depth_m=depth_m,
                length_m=length_m,
                status=status,
                position_quality=pq,
                discovery_year=disc_yr,
                regional_kind="hydrographic" if "Hydro" in title else "heritage",
                exclusion=None,
                text_withheld=False,
                license_status=pol["status"],
                core_strict_open=pol["core"],
                license_raw=pol["license_raw"],
                attribution=pol["attribution"],
                has_exact_coords=exact,
                is_primary_official=pol["official"],
                record_kind="hulk" if is_hulk else "wreck_site",
                coord_precision=prec,
            )
            rows.append(rec)
            if is_hulk:
                kept_hulks += 1
            else:
                kept_wrecks += 1

    for entry in wreck_manifest["layers"]:
        if entry["license_type"] != "cc-by":
            raise ValueError(f"Unexpected LINZ license: {entry}")
        _ingest_layer(
            root / entry["file"],
            int(entry["layer_id"]),
            entry["title"],
            entry["sha256"],
            int(entry["features_downloaded"]),
            is_hulk=False,
        )
    for entry in hulk_manifest:
        if "Attribution 4.0" not in entry["license"]:
            raise ValueError(f"Unexpected LINZ hulk license: {entry}")
        lid = int(entry["layer_id"])
        _ingest_layer(
            root / "hulks" / f"layer_{lid}.geojson",
            lid,
            entry["title"],
            entry["sha256"],
            int(entry["features"]),
            is_hulk=True,
        )

    stats["nz_linz"] = {
        "raw_wrecks": int(wreck_manifest["total_features_downloaded"]),
        "raw_hulks": sum(int(e["features"]) for e in hulk_manifest),
        "kept_wrecks": kept_wrecks,
        "kept_hulks": kept_hulks,
        "dropped": dict(sorted(dropped.items())),
        "repeated_fidn_distinct": sum(1 for v in fidn_counts.values() if v > 1),
        "repeated_fidn_extra_rows": sum(v - 1 for v in fidn_counts.values() if v > 1),
    }
    return rows


def load_nmhr(stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Load Historic England NMHR (50,679 raw via Unpath'd Waters) with named_location clustering."""
    base = RAW / "extra_eu"
    rel = "uk_england_nmhr_unpathd/nmhr_ogl3.jsonl.gz"
    _verify_manifest_files(base / "MANIFEST.json", base, [rel])
    pol = SOURCE_POLICY["NMHR"]

    staged: list[tuple[dict[str, Any], bool, str | None, str, float | None, float | None, str, str | None]] = []
    dropped = Counter()
    coord_counts: Counter[tuple[float, float]] = Counter()
    sensitive_count = 0

    with gzip.open(base / rel, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            d = r.get("data") or {}
            title_raw = eu.clean_html_text(eu.extract_unpathd_title(d))
            raw_desc = eu.extract_unpathd_desc(d)
            desc_clean = clean_nmhr_desc(raw_desc)
            nat = eu.extract_unpathd_labels(d, "nativeSubject")
            der = eu.extract_unpathd_labels(d, "derivedSubject")
            cat = eu.classify_unpathd_record(nat, der, title_raw, desc_clean or "")
            is_hulk = False
            if cat == "wreck_vessel":
                pass
            elif cat == "other_vessel_site" and "hulk" in {x.casefold() for x in nat}:
                is_hulk = True
            else:
                dropped[cat] += 1
                continue

            if desc_clean and (FORBIDDEN_PROVENANCE_RE.search(desc_clean) or WIKI_TEXT_RE.search(desc_clean)):
                dropped["prohibited_text"] += 1
                continue

            lat, lon, place_str = eu.extract_unpathd_point(d)
            if valid_coord(lat, lon):
                lat_f, lon_f = float(lat), float(lon)
                coord_counts[(round(lat_f, 6), round(lon_f, 6))] += 1
            else:
                lat_f = lon_f = None

            # Pick most informative non-generic native subject as ship_type
            ship_type = None
            for s in nat:
                sl = s.casefold()
                if sl not in {"wreck", "maritime", "monument", "findspot", "feature"}:
                    ship_type = s.lower()
                    break
            staged.append((r, is_hulk, desc_clean, title_raw, lat_f, lon_f, place_str, ship_type))

    rows: list[dict[str, Any]] = []
    named_loc_n = 0
    approx_n = 0
    unloc_n = 0
    hulk_n = 0

    for r, is_hulk, desc_clean, title_raw, lat_f, lon_f, place_str, ship_type in staged:
        d = r["data"]
        rid_part = str(r["id"])
        orig_id = collapse_ws(d.get("originalId"))
        name = _clean_name(title_raw)
        # Parse broad temporal period (do NOT assign year_sunk from period range!)
        ymin = ymax = None
        period_name = None
        temps = d.get("temporal")
        if isinstance(temps, list) and temps and isinstance(temps[0], dict):
            ymin = year(temps[0].get("from"))
            ymax = year(temps[0].get("until"))
            period_name = collapse_ws(temps[0].get("periodName"))
        if desc_clean and eu.SENSITIVE_RE.search(desc_clean):
            sensitive_count += 1

        if lat_f is not None and lon_f is not None:
            csz = coord_counts[(round(lat_f, 6), round(lon_f, 6))]
            is_named_loc = csz > 1 or bool(eu.NAMED_LOC_RE.search(place_str)) or bool(desc_clean and eu.NAMED_LOC_RE.search(desc_clean))
            if is_named_loc:
                prec = "named_location"
                rk = "hulk" if is_hulk else "documentary"
                pq = f"nmhr_named_location_cluster_{csz}" if csz > 1 else "nmhr_named_location_text"
                named_loc_n += 1
            else:
                prec = "approximate"
                rk = "hulk" if is_hulk else "wreck_site"
                pq = "nmhr_singleton_point"
                approx_n += 1
            excl = None
        else:
            prec = "unlocated"
            rk = "hulk" if is_hulk else "documentary"
            pq = "unlocated"
            excl = "no_position"
            unloc_n += 1

        if is_hulk:
            hulk_n += 1

        # Keep narrative only when meaningful (drop tiny 1-char artifacts)
        narr = desc_clean if desc_clean and len(desc_clean) >= 3 else None
        url = collapse_ws(d.get("landingPage")) or f"https://unpathd.ads.ac.uk/resource/{rid_part}"

        rec = empty_v1_row()
        rec.update(
            source="NMHR",
            source_id=rid_part,
            rid=f"NMHR:{rid_part}",
            original_id=orig_id,
            lat=lat_f,
            lon=lon_f,
            license="OGL-3.0",
            license_url="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
            source_url=url,
            provider="uk_england_nmhr_unpathd",
            name=name,
            narrative=narr,
            ship_type=ship_type,
            year_min=ymin,
            year_max=ymax,
            period=period_name,
            position_quality=pq,
            status="hulk" if is_hulk else ("named_location_record" if prec == "named_location" else "monument_record"),
            regional_kind="report" if prec == "named_location" else "heritage",
            exclusion=excl,
            text_withheld=False,
            license_status=pol["status"],
            core_strict_open=pol["core"],
            license_raw=pol["license_raw"],
            attribution=pol["attribution"],
            has_exact_coords=False,
            is_primary_official=pol["official"],
            record_kind=rk,
            coord_precision=prec,
        )
        rows.append(rec)

    stats["nmhr"] = {
        "raw_total": len(rows) + sum(dropped.values()),
        "kept_total": len(rows),
        "kept_hulks": hulk_n,
        "coord_precision": {"named_location": named_loc_n, "approximate": approx_n, "unlocated": unloc_n},
        "sensitive_pmra_pwa_mentions": sensitive_count,
        "dropped": dict(sorted(dropped.items())),
    }
    return rows


def load_ads(stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Load Archaeology Data Service (ADS) CC-BY-4.0 & CC-BY-3.0 wreck records."""
    base = RAW / "extra_eu"
    rels = [
        "uk_ads_unpathd_ccby/ads_wrecks_ccby4.jsonl.gz",
        "uk_ads_unpathd_ccby/ads_wrecks_ccby3.jsonl.gz",
    ]
    _verify_manifest_files(base / "MANIFEST.json", base, rels)
    terms = {
        "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
        "CC-BY-3.0": "https://creativecommons.org/licenses/by/3.0/",
    }
    pol = SOURCE_POLICY["ADS"]
    rows: list[dict[str, Any]] = []
    dropped = Counter()
    seen: set[str] = set()

    for rel in rels:
        for r in eu.read_jsonl_gz(base / rel):
            d = r.get("data") or {}
            lic = r.get("canonical_license")
            if lic not in terms or d.get("accessRights") != terms[lic]:
                raise ValueError(f"ADS license drift: {lic} vs {d.get('accessRights')}")
            title = eu.clean_html_text(eu.extract_unpathd_title(d))
            body = clean_nmhr_desc(eu.extract_unpathd_desc(d))
            nat = eu.extract_unpathd_labels(d, "nativeSubject")
            der = eu.extract_unpathd_labels(d, "derivedSubject")
            cat = eu.classify_unpathd_record(nat, der, title, body or "")
            if cat != "wreck_vessel":
                dropped[f"cat:{cat}"] += 1
                continue
            if not body:
                dropped["empty_body"] += 1
                continue
            if body.startswith(MADU_TEMPLATE):
                dropped["madu_template"] += 1
                continue
            blob = f"{title} {body}"
            if FORBIDDEN_PROVENANCE_RE.search(blob) or eu.WIKI_RE.search(blob):
                dropped["prohibited_or_wiki"] += 1
                continue
            url = collapse_ws(d.get("landingPage"))
            if not url or not url.startswith("https://doi.org/10.5284/"):
                # Retain clean individual CC-BY-4.0 Unpath'd/ADS vessel records without DOI
                # (excluding umbrella project/collection summaries).
                tl = title.casefold()
                if any(
                    k in tl
                    for k in (
                        "bangor wreck stories",
                        "analogue-digital connector",
                        "messages in bottles",
                    )
                ):
                    dropped["missing_doi_collection_summary"] += 1
                    continue
                uid = collapse_ws(r.get("id"))
                if not uid:
                    dropped["missing_doi"] += 1
                    continue
                url = f"https://unpathd.ads.ac.uk/resource/{uid}"
                sid = f"unpathd:{uid}"
                orig_id = uid
            else:
                sid = url.removeprefix("https://doi.org/10.5284/").strip("/")
                orig_id = url.removeprefix("https://doi.org/")
            if sid in seen:
                dropped["duplicate_doi"] += 1
                continue
            seen.add(sid)
            creators = ", ".join(
                collapse_ws(v.get("name")) or ""
                for v in (d.get("creator") or [])
                if isinstance(v, dict) and collapse_ws(v.get("name"))
            )
            if not creators:
                creators = "Archaeology Data Service contributor"
            lat, lon, _ = eu.extract_unpathd_point(d)
            has_pos = valid_coord(lat, lon)

            rec = empty_v1_row()
            rec.update(
                source="ADS",
                source_id=sid,
                rid=f"ADS:{sid}",
                original_id=orig_id,
                lat=float(lat) if has_pos else None,
                lon=float(lon) if has_pos else None,
                license=lic,
                license_url=terms[lic],
                source_url=url,
                provider="uk_ads_unpathd_ccby",
                name=_clean_name(title),
                narrative=body,
                author=creators,
                status="archive_record",
                position_quality="unpathd_geopoint" if has_pos else "unlocated",
                exclusion=None if has_pos else "no_position",
                text_withheld=False,
                license_status=pol["status"],
                core_strict_open=pol["core"],
                license_raw=f"Creative Commons Attribution {lic.removeprefix('CC-BY-')} ({lic})",
                attribution=f"{creators}; Archaeology Data Service (via Unpath'd Waters), {lic}.",
                has_exact_coords=False,
                is_primary_official=pol["official"],
                record_kind="documentary",
                coord_precision="approximate" if has_pos else "unlocated",
            )
            rows.append(rec)

    stats["ads"] = {
        "kept": len(rows),
        "with_coords": sum(r["lat"] is not None for r in rows),
        "dropped": dict(sorted(dropped.items())),
    }
    return rows


def load_dans(stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Load DANS Data Station Archaeology metadata-only shipwreck records (CC-BY-4.0 / CC0-1.0)."""
    base = RAW / "extra_eu"
    rels = [
        "nl_dans_scheepswrak/dans_ccby4.jsonl.gz",
        "nl_dans_scheepswrak/dans_cc0.jsonl.gz",
    ]
    _verify_manifest_files(base / "MANIFEST.json", base, rels)
    terms = {
        "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
        "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
    }
    pol = SOURCE_POLICY["DANS"]
    tx = Transformer.from_crs("EPSG:28992", "EPSG:4326", always_xy=True)

    rows: list[dict[str, Any]] = []
    dropped = Counter()
    seen: set[str] = set()

    for rel in rels:
        for d in eu.read_jsonl_gz(base / rel):
            lic = d.get("license")
            if lic not in terms or d.get("license_uri") != terms[lic]:
                raise ValueError(f"DANS license drift: {lic}")
            meta = d.get("metadataBlocks") or {}
            cit = eu._dv_fields(meta.get("citation"))
            rights = eu._dv_fields(meta.get("dansRights"))
            title = clean_html_prose(cit.get("title") or d.get("search_name")) or ""
            holders = rights.get("dansRightsHolder") or []
            if isinstance(holders, str):
                holders = [holders]
            is_bata = any("batavialand" in str(h).casefold() for h in holders)
            if DANS_DENY_TITLE.search(title) or DANS_AIR_RE.search(title):
                dropped["denied_title_or_aircraft"] += 1
                continue
            if not (is_bata or DANS_SHIP_TITLE.search(title)):
                dropped["non_shipwreck_title"] += 1
                continue
            url = collapse_ws(d.get("persistentUrl"))
            if not url or not url.startswith("https://doi.org/10."):
                dropped["missing_doi"] += 1
                continue
            sid = url.removeprefix("https://doi.org/")
            if sid in seen:
                dropped["duplicate_doi"] += 1
                continue
            seen.add(sid)

            descs = cit.get("dsDescription") or []
            parts = [
                clean_html_prose(x.get("dsDescriptionValue", {}).get("value"))
                for x in descs
                if isinstance(x, dict)
            ]
            text = collapse_ws(" ".join(p for p in parts if p)) or clean_html_prose(d.get("search_description"))
            if not text:
                dropped["empty_text"] += 1
                continue
            if FORBIDDEN_PROVENANCE_RE.search(f"{title} {text}") or eu.WIKI_RE.search(f"{title} {text}"):
                dropped["prohibited_or_wiki"] += 1
                continue

            # Extract & reproject RD New (EPSG:28992) or WGS84 points (metadata-only)
            ts = eu._dv_fields(meta.get("dansTemporalSpatial"))
            pts = ts.get("dansSpatialPoint") or []
            if isinstance(pts, dict):
                pts = [pts]
            coords: list[tuple[float, float]] = []
            for pt in pts:
                if not isinstance(pt, dict):
                    continue
                sc = str((pt.get("dansSpatialPointScheme") or {}).get("value") or "")
                xv = (pt.get("dansSpatialPointX") or {}).get("value")
                yv = (pt.get("dansSpatialPointY") or {}).get("value")
                try:
                    xf = float(str(xv).replace(",", "."))
                    yf = float(str(yv).replace(",", "."))
                except (TypeError, ValueError):
                    continue
                if "RD" in sc and -7000 <= xf <= 300000 and 289000 <= yf <= 629000:
                    lo, la = tx.transform(xf, yf)
                    if 50.0 <= la <= 56.0 and 2.0 <= lo <= 8.0 and valid_coord(la, lo):
                        coords.append((la, lo))
                elif "longitude" in sc.casefold() and valid_coord(yf, xf):
                    coords.append((yf, xf))
            if coords:
                lat_f = sum(c[0] for c in coords) / len(coords)
                lon_f = sum(c[1] for c in coords) / len(coords)
                has_pos = True
            else:
                lat_f = lon_f = None
                has_pos = False

            credit_parts = list(dict.fromkeys([*(d.get("search_authors") or []), *holders]))
            credit = collapse_ws(", ".join(str(x) for x in credit_parts if x)) or "DANS depositor"

            rec = empty_v1_row()
            rec.update(
                source="DANS",
                source_id=sid,
                rid=f"DANS:{sid}",
                original_id=sid,
                lat=lat_f,
                lon=lon_f,
                license=lic,
                license_url=terms[lic],
                source_url=url,
                provider="nl_dans_scheepswrak",
                name=_clean_name(title),
                narrative=text,
                author=credit,
                status="metadata_only_dataset",
                position_quality="dans_rd_new_reprojected" if has_pos else "unlocated",
                exclusion=None if has_pos else "no_position",
                text_withheld=False,
                license_status=pol["status"],
                core_strict_open=pol["core"],
                license_raw=lic,
                attribution=f"{credit}; DANS Data Station Archaeology, {lic} (metadata only).",
                has_exact_coords=False,
                is_primary_official=pol["official"],
                record_kind="documentary",
                coord_precision="approximate" if has_pos else "unlocated",
            )
            rows.append(rec)

    stats["dans"] = {
        "kept": len(rows),
        "with_coords": sum(r["lat"] is not None for r in rows),
        "dropped": dict(sorted(dropped.items())),
    }
    return rows


def load_extra_na(stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Load NOAA_ONMS (225 HTML + 9 GFNMS + 16 OCNMS + 1 FKNMS), NPS (15 HTML), and CA_CRHP (7 NHS)."""
    root = RAW / "extra_na"
    _verify_manifest_files(
        root / "MANIFEST.json",
        root,
        [
            "noaa_onms_pd/agol/gfnms_tour_features.json",
            "noaa_onms_pd/agol/ocnms_storymap_data.json",
            "noaa_onms_pd/agol/fknms_storymap_data.json",
            "ca_crhp_ogl/rclp-crhp-2026-12-12-donnees-federales-federal-data.xlsx",
            "ca_crhp_ogl/license_open_canada_package.json",
        ],
    )
    rows: list[dict[str, Any]] = []
    counts = Counter()
    dropped = Counter()

    # 1. NOAA ONMS HTML (225)
    pol_onms = SOURCE_POLICY["NOAA_ONMS"]
    onms_seen: set[str] = set()
    for line in (root / "noaa_onms_pd" / "parsed_vessels_nocoords.jsonl").read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        if d.get("license_id") != "PD-US":
            raise ValueError("ONMS license drift")
        narr = collapse_ws(d.get("narrative"))
        if not narr or len(narr) < 80:
            dropped["onms_short"] += 1
            continue
        if FORBIDDEN_PROVENANCE_RE.search(narr):
            dropped["onms_prohibited"] += 1
            continue
        slug = d["url"].rstrip("/").split("/")[-1]
        sid = f"html:{d['sanctuary']}/{slug}"
        if sid in onms_seen:
            sid = f"{sid}_{len(onms_seen)}"
        onms_seen.add(sid)
        rec = empty_v1_row()
        rec.update(
            source="NOAA_ONMS",
            source_id=sid,
            rid=f"NOAA_ONMS:{sid}",
            name=_clean_name(d.get("vessel") or d.get("title")),
            narrative=narr,
            status=f"sanctuary_page:{d['sanctuary']}",
            license="PD-US",
            license_url="https://sanctuaries.noaa.gov/about/policies.html",
            source_url=d["url"],
            provider="noaa_onms_pd",
            exclusion="no_position",
            text_withheld=False,
            license_status=pol_onms["status"],
            core_strict_open=pol_onms["core"],
            license_raw=pol_onms["license_raw"],
            attribution=pol_onms["attribution"],
            has_exact_coords=False,
            is_primary_official=pol_onms["official"],
            record_kind="documentary",
            coord_precision="unlocated",
        )
        rows.append(rec)
        counts["NOAA_ONMS_html"] += 1

    # 2. GFNMS AGOL tour (+9 net distinct from farallones HTML)
    gf = json.loads((root / "noaa_onms_pd" / "agol" / "gfnms_tour_features.json").read_bytes())
    for feat in gf.get("features") or []:
        a = feat.get("attributes") or {}
        oid = int(a["objectid"])
        if oid in GFNMS_SKIP_OIDS:
            dropped["gfnms_overlap_html"] += 1
            continue
        desc_raw = re.sub(r"<a\b[^>]*>.*?</a>", " ", str(a.get("description") or ""), flags=re.I | re.S)
        narr = clean_html_prose(desc_raw)
        if not narr or len(narr) < 80 or FORBIDDEN_PROVENANCE_RE.search(narr):
            dropped["gfnms_filtered"] += 1
            continue
        nm = re.sub(r"\s*\(\d{4}\)\s*$", "", str(a.get("name") or "")).strip()
        sid = f"gfnms:{oid}"
        rec = empty_v1_row()
        rec.update(
            source="NOAA_ONMS",
            source_id=sid,
            rid=f"NOAA_ONMS:{sid}",
            name=_clean_name(nm),
            narrative=narr,
            year_sunk=year(a.get("ShipwreckYear")),
            status="sanctuary_tour:gfnms",
            license="PD-US",
            license_url="https://sanctuaries.noaa.gov/about/policies.html",
            source_url="https://www.arcgis.com/home/item.html?id=83fb39636e48428f915237ec403e859a",
            provider="noaa_onms_pd",
            exclusion="no_position",
            text_withheld=False,
            license_status=pol_onms["status"],
            core_strict_open=pol_onms["core"],
            license_raw=pol_onms["license_raw"],
            attribution=pol_onms["attribution"],
            has_exact_coords=False,
            is_primary_official=pol_onms["official"],
            record_kind="documentary",
            coord_precision="unlocated",
        )
        rows.append(rec)
        counts["NOAA_ONMS_gfnms"] += 1

    # 3. OCNMS StoryMap (16 vessel tour stops)
    oc = json.loads((root / "noaa_onms_pd" / "agol" / "ocnms_storymap_data.json").read_bytes())
    oc_nodes = oc.get("nodes") or {}
    for node in oc_nodes.values():
        if node.get("type") != "tour":
            continue
        for pl in (node.get("data") or {}).get("places") or []:
            pid = str(pl["id"])
            title_txt = clean_html_prose(((oc_nodes.get(pl.get("title")) or {}).get("data") or {}).get("text")) or ""
            yr_m = re.search(r"\s*[-–]\s*(\d{4})\s*$", title_txt)
            yr_val = year(yr_m.group(1)) if yr_m else None
            nm = re.sub(r"\s*[-–]\s*\d{4}\s*$", "", title_txt).strip()
            parts = []
            for cid in pl.get("contents") or []:
                cn = oc_nodes.get(cid) or {}
                if cn.get("type") == "text":
                    t = clean_html_prose((cn.get("data") or {}).get("text"))
                    if t:
                        parts.append(t)
            narr = collapse_ws(" ".join(parts))
            if not narr or len(narr) < 80 or FORBIDDEN_PROVENANCE_RE.search(narr):
                dropped["ocnms_filtered"] += 1
                continue
            sid = f"ocnms:{pid}"
            rec = empty_v1_row()
            rec.update(
                source="NOAA_ONMS",
                source_id=sid,
                rid=f"NOAA_ONMS:{sid}",
                name=_clean_name(nm),
                narrative=narr,
                year_sunk=yr_val,
                status="sanctuary_storymap:ocnms",
                license="PD-US",
                license_url="https://sanctuaries.noaa.gov/about/policies.html",
                source_url="https://www.arcgis.com/home/item.html?id=2b5714fa27214da6b7cd854e9c5d9120",
                provider="noaa_onms_pd",
                exclusion="no_position",
                text_withheld=False,
                license_status=pol_onms["status"],
                core_strict_open=pol_onms["core"],
                license_raw=pol_onms["license_raw"],
                attribution=pol_onms["attribution"],
                has_exact_coords=False,
                is_primary_official=pol_onms["official"],
                record_kind="documentary",
                coord_precision="unlocated",
            )
            rows.append(rec)
            counts["NOAA_ONMS_ocnms"] += 1

    # 4. FKNMS StoryMap: City of Washington only (+1; other 8 are already in HTML)
    fk = json.loads((root / "noaa_onms_pd" / "agol" / "fknms_storymap_data.json").read_bytes())
    fk_nodes = fk.get("nodes") or {}
    for node in fk_nodes.values():
        if node.get("type") != "tour":
            continue
        for pl in (node.get("data") or {}).get("places") or []:
            title_txt = clean_html_prose(((fk_nodes.get(pl.get("title")) or {}).get("data") or {}).get("text")) or ""
            if "city of washington" not in title_txt.casefold():
                continue
            parts = []
            for cid in pl.get("contents") or []:
                cn = fk_nodes.get(cid) or {}
                if cn.get("type") == "text":
                    t = clean_html_prose((cn.get("data") or {}).get("text"))
                    if t and not t.startswith("Depth:") and "Latitude:" not in t:
                        parts.append(t)
            narr = collapse_ws(" ".join(parts))
            if narr and not FORBIDDEN_PROVENANCE_RE.search(narr):
                sid = f"fknms:{pl['id']}"
                rec = empty_v1_row()
                rec.update(
                    source="NOAA_ONMS",
                    source_id=sid,
                    rid=f"NOAA_ONMS:{sid}",
                    name="City of Washington",
                    narrative=narr,
                    status="sanctuary_storymap:fknms",
                    license="PD-US",
                    license_url="https://sanctuaries.noaa.gov/about/policies.html",
                    source_url="https://www.arcgis.com/home/item.html?id=6d973f48422f4c83bc059769155c416e",
                    provider="noaa_onms_pd",
                    exclusion="no_position",
                    text_withheld=False,
                    license_status=pol_onms["status"],
                    core_strict_open=pol_onms["core"],
                    license_raw=pol_onms["license_raw"],
                    attribution=pol_onms["attribution"],
                    has_exact_coords=False,
                    is_primary_official=pol_onms["official"],
                    record_kind="documentary",
                    coord_precision="unlocated",
                )
                rows.append(rec)
                counts["NOAA_ONMS_fknms"] += 1

    # 5. NPS HTML (15; excluding bisc/alicia.htm mailing-address snippet)
    pol_nps = SOURCE_POLICY["NPS"]
    for line in (root / "nps_shipwrecks_pd" / "parsed_vessels_nocoords.jsonl").read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        if d.get("license_id") != "PD-US":
            raise ValueError("NPS license drift")
        if d["url"].endswith("/alicia.htm"):
            dropped["nps_alicia_boilerplate"] += 1
            continue
        narr = collapse_ws(d.get("narrative"))
        if not narr or len(narr) < 80 or FORBIDDEN_PROVENANCE_RE.search(narr):
            dropped["nps_filtered"] += 1
            continue
        title = re.sub(r"\s*[-–]\s*[^-–]+\(U\.S\. National Park Service\)\s*$", "", str(d.get("title") or "")).strip()
        title = re.sub(r"^Shipwreck of the\s+", "", title, flags=re.I).strip()
        stem = d["url"].rstrip("/").split("/")[-1].rsplit(".", 1)[0]
        sid = f"{d['park']}/{stem}"
        rec = empty_v1_row()
        rec.update(
            source="NPS",
            source_id=sid,
            rid=f"NPS:{sid}",
            name=_clean_name(title),
            narrative=narr,
            status=f"nps_park:{d['park']}",
            license="PD-US",
            license_url="https://www.nps.gov/aboutus/disclaimer.htm",
            source_url=d["url"],
            provider="nps_shipwrecks_pd",
            exclusion="no_position",
            text_withheld=False,
            license_status=pol_nps["status"],
            core_strict_open=pol_nps["core"],
            license_raw=pol_nps["license_raw"],
            attribution=pol_nps["attribution"],
            has_exact_coords=False,
            is_primary_official=pol_nps["official"],
            record_kind="documentary",
            coord_precision="unlocated",
        )
        rows.append(rec)
        counts["NPS"] += 1

    # 6. CA_CRHP (7 curated federal shipwreck National Historic Sites, EN)
    pol_ca = SOURCE_POLICY["CA_CRHP"]
    pkg = json.loads((root / "ca_crhp_ogl" / "license_open_canada_package.json").read_bytes())["result"]
    if pkg.get("license_id") != "ca-ogl-lgo":
        raise ValueError("CA_CRHP license drift")
    cf = pd.read_excel(root / "ca_crhp_ogl" / "rclp-crhp-2026-12-12-donnees-federales-federal-data.xlsx", dtype=str).fillna("")
    for _, r in cf.iterrows():
        key = str(r["Numéro d'URL"]).strip()
        if key not in CRHP_IDS:
            continue
        text = collapse_ws(
            " ".join(
                [
                    r.get("Énoncé d'importance - Description du lieu patrimonial (Anglais)", ""),
                    r.get("Énoncé d'importance - Valeur patrimoniale (Anglais)", ""),
                ]
            )
        )
        if not text or FORBIDDEN_PROVENANCE_RE.search(text):
            dropped["crhp_filtered"] += 1
            continue
        url = f"https://open.canada.ca/data/en/dataset/{pkg['id']}#{key}"
        rec = empty_v1_row()
        rec.update(
            source="CA_CRHP",
            source_id=key,
            rid=f"CA_CRHP:{key}",
            original_id=key,
            name=_clean_name(r.get("Nom (Anglais)")),
            narrative=text,
            status="national_historic_site_canada",
            license="OGL-Canada",
            license_url="https://open.canada.ca/en/open-government-licence-canada",
            source_url=url,
            provider="ca_crhp_ogl",
            exclusion="no_position",
            text_withheld=False,
            license_status=pol_ca["status"],
            core_strict_open=pol_ca["core"],
            license_raw=pol_ca["license_raw"],
            attribution=pol_ca["attribution"],
            has_exact_coords=False,
            is_primary_official=pol_ca["official"],
            record_kind="documentary",
            coord_precision="unlocated",
        )
        rows.append(rec)
        counts["CA_CRHP"] += 1

    stats["extra_na"] = {"kept": dict(sorted(counts.items())), "dropped": dict(sorted(dropped.items()))}
    return rows
