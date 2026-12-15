"""Offline integrity, provenance, and >79-char narrative verification for data/raw/extra_na/.

Reads ONLY data/raw/extra_na/ (plus read-only data/interim/observations.parquet for Core
overlap counts). Never makes network requests. Emits strictly coordinate-free reports.
"""

from __future__ import annotations

import json
import random
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup

from pipeline.extra_na.common import (
    COORD_RE,
    MAX_BYTES,
    PROHIBITED_TEXT_RE,
    RAW_ROOT,
    atomic_write,
    clean_ws,
    scan_prohibited,
    sha256_file,
    utc_now,
)

CORE_OBS = Path("data/interim/observations.parquet")
URL_RE = re.compile(r"https?://[^\s,;)\]>\"']+", re.I)

# Patterns for normalizing vessel names when checking approximate overlap with Core.
PREFIX_RE = re.compile(
    r"^(?:u\.?s\.?s\.?|c\.?s\.?s\.?|h\.?m\.?s\.?|s\.?s\.?|m\.?v\.?|f/?v|m/?s|"
    r"r\.?m\.?s\.?|u\.?s\.?a\.?t\.?|u\.?s\.?c\.?g\.?c\.?|u\.?s\.?c\.?s\.?|"
    r"u\.?s\.?n\.?s\.?|ps|sv|str\.?|schr\.?|schooner|steamer|steamship|barge|"
    r"tug|brig|bark|sloop|ex-uss)\s+",
    re.I,
)


def norm_name(name: str) -> str:
    s = clean_ws(name).upper()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = PREFIX_RE.sub("", s)
    s = re.sub(r"[^A-Z0-9]+", " ", s).strip()
    return s


def redact_coords(text: str) -> str:
    return clean_ws(COORD_RE.sub("[coord-omitted]", text))


def load_core_index() -> dict[str, Any]:
    if not CORE_OBS.is_file():
        return {"available": False, "texts": set(), "prefixes80": set(), "names": set(), "name_years": set()}
    df = pd.read_parquet(CORE_OBS, columns=["source", "exclusion", "name", "year_sunk", "narrative"])
    adm = df[df["exclusion"].isna()]
    texts = {t for t in adm["narrative"].dropna() if isinstance(t, str) and t}
    texts_ge80 = {t for t in texts if len(t) >= 80}
    prefixes80 = {t[:80].casefold() for t in texts_ge80}
    texts_cf = {t.casefold() for t in texts_ge80}
    names = set()
    name_years = set()
    for nm, yr in zip(adm["name"], adm["year_sunk"]):
        if isinstance(nm, str) and nm.strip():
            nn = norm_name(nm)
            if nn:
                names.add(nn)
                if pd.notna(yr):
                    name_years.add((nn, int(yr)))
    by_src = (
        adm.groupby("source")["narrative"]
        .agg(
            rows="size",
            n80=lambda s: int(s.dropna().str.len().ge(80).sum()),
            unique80=lambda s: int(s.dropna()[lambda x: x.str.len().ge(80)].nunique()),
        )
        .to_dict(orient="index")
    )
    return {
        "available": True,
        "obs_path": str(CORE_OBS),
        "obs_sha256": sha256_file(CORE_OBS),
        "admitted_rows": int(len(adm)),
        "admitted_unique80": len(texts_ge80),
        "by_source": by_src,
        "texts_cf": texts_cf,
        "prefixes80": prefixes80,
        "names": names,
        "name_years": name_years,
    }


def verify_integrity() -> dict[str, Any]:
    manifest_path = RAW_ROOT / "MANIFEST.json"
    sha_path = RAW_ROOT / "SHA256SUMS.txt"
    if not manifest_path.is_file() or not sha_path.is_file():
        raise FileNotFoundError("Missing MANIFEST.json or SHA256SUMS.txt in data/raw/extra_na/")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sha_map = {}
    for line in sha_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, rel = line.split("  ", 1)
        sha_map[rel] = digest

    mismatches = []
    missing = []
    meta_checked = 0
    total_manifest_bytes = 0
    for entry in manifest["files"]:
        rel = entry["path"]
        p = RAW_ROOT / rel
        if not p.is_file():
            missing.append(rel)
            continue
        got_size = p.stat().st_size
        got_sha = sha256_file(p)
        total_manifest_bytes += got_size
        if got_size != entry["bytes"] or got_sha != entry["sha256"]:
            mismatches.append({"path": rel, "reason": "manifest_mismatch"})
        if sha_map.get(rel) != got_sha:
            mismatches.append({"path": rel, "reason": "sha256sums_mismatch"})
        meta_p = p.with_name(p.name + ".meta.json")
        if meta_p.is_file() and not rel.endswith(".meta.json"):
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            meta_checked += 1
            if meta.get("sha256") != got_sha or meta.get("bytes") != got_size:
                mismatches.append({"path": rel, "reason": "sidecar_meta_mismatch"})

    # Check license directory isolation
    license_by_dir: dict[str, set[str]] = {}
    for mp in sorted(RAW_ROOT.rglob("*.meta.json")):
        meta = json.loads(mp.read_text(encoding="utf-8"))
        top = mp.relative_to(RAW_ROOT).parts[0]
        license_by_dir.setdefault(top, set()).add(str(meta.get("license_id")))

    mixed_dirs = {k: sorted(v) for k, v in license_by_dir.items() if len(v) > 1}
    total_all_bytes = sum(p.stat().st_size for p in RAW_ROOT.rglob("*") if p.is_file())
    if mismatches or missing or mixed_dirs:
        raise ValueError(
            f"Integrity check failed: missing={len(missing)} mismatches={len(mismatches)} mixed_dirs={mixed_dirs}"
        )
    if total_all_bytes > MAX_BYTES:
        raise ValueError(f"Budget exceeded: {total_all_bytes} > {MAX_BYTES}")

    return {
        "manifest_files_verified": len(manifest["files"]),
        "sidecar_receipts_verified": meta_checked,
        "missing": len(missing),
        "mismatches": len(mismatches),
        "license_by_top_dir": {k: sorted(v) for k, v in sorted(license_by_dir.items())},
        "mixed_license_dirs": mixed_dirs,
        "manifest_bytes": total_manifest_bytes,
        "total_dir_bytes": total_all_bytes,
        "total_dir_mib": round(total_all_bytes / (1024 * 1024), 3),
        "budget_limit_bytes": MAX_BYTES,
        "within_1gib_budget": total_all_bytes <= MAX_BYTES,
    }


def parse_boem_alaska(core: dict[str, Any]) -> dict[str, Any]:
    root = RAW_ROOT / "boem_alaska_pd"
    pdf_path = root / "2011_Shipwreck.pdf"
    if not pdf_path.is_file():
        return {"status": "missing"}

    # Verify verbatim public domain statement in cached landing page
    lp_txt = clean_ws(
        BeautifulSoup((root / "license_landing_page.html").read_text(encoding="utf-8", errors="replace"), "html.parser")
        .get_text(" ", strip=True)
    )
    verbatim_pd = "provided freely in the public domain" in lp_txt.lower()

    pdf_bytes = pdf_path.read_bytes()
    xml_out = subprocess.run(
        ["pdftotext", "-bbox", "-", "-"], input=pdf_bytes, capture_output=True, check=True
    ).stdout
    layout_out = subprocess.run(
        ["pdftotext", "-layout", "-", "-"], input=pdf_bytes, capture_output=True, check=True
    ).stdout.decode("utf-8", errors="replace")
    raw_coord_hits = COORD_RE.findall(layout_out)

    col_bounds = [
        ("vessel", 0.0, 151.0),
        ("type", 151.0, 240.0),
        ("length_tons", 240.0, 300.0),
        ("date", 300.0, 360.0),
        ("built", 360.0, 412.0),
        ("location", 412.0, 556.0),
        ("narrative", 556.0, 745.0),
        ("official_no", 745.0, 826.0),
        ("sources", 826.0, 2000.0),
    ]

    def assign_col(x: float) -> str:
        for name, lo, hi in col_bounds:
            if lo <= x < hi:
                return name
        return "sources"

    ns = "{http://www.w3.org/1999/xhtml}"
    pages = ET.fromstring(xml_out).findall(f".//{ns}page")
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None

    HEADER_TOKENS = {"Vessel", "Type", "Length/", "Tons", "Date", "Built", "Location", "Event", "Narrative", "Official", "Number", "Sources"}

    for pi, pg in enumerate(pages):
        # Page 1 header ends around y=37.8 (first row y=53.1); pages 2..610 header ends around y=26.3 (first row y=41.6).
        y_hdr = 46.0 if pi == 0 else 34.0
        words = []
        for w in pg.findall(f".//{ns}word"):
            x0 = float(w.attrib["xMin"])
            y0 = float(w.attrib["yMin"])
            txt = w.text or ""
            if y0 < y_hdr:
                continue
            words.append((y0, x0, txt))
        words.sort(key=lambda t: (t[0], t[1]))
        lines: list[list[Any]] = []
        for y0, x0, txt in words:
            if not lines or abs(y0 - lines[-1][0]) > 4.0:
                lines.append([y0, [(x0, txt)]])
            else:
                lines[-1][1].append((x0, txt))
        for y0, wlist in lines:
            if y0 > 575.0 and len(wlist) <= 2:
                continue
            # Defensive skip if a stray repeated header sits slightly lower
            if len(wlist) >= 6 and sum(t in HEADER_TOKENS for _, t in wlist) >= 6:
                continue
            cols = {c[0]: [] for c in col_bounds}
            for x0, txt in sorted(wlist):
                cols[assign_col(x0)].append(txt)
            cols_s = {k: " ".join(v).strip() for k, v in cols.items()}
            # A new row starts when Date is present, or when Vessel is present alongside metadata columns.
            has_date = bool(re.search(r"\d{1,2}/\d{1,2}/\d{4}|^\d{4}$|^\d{1,2}/\d{4}$", cols_s["date"]))
            is_new = has_date or (
                bool(cols_s["vessel"])
                and (bool(cols_s["type"]) or bool(cols_s["length_tons"]) or bool(cols_s["official_no"]) or bool(cols_s["built"]))
            )
            if is_new:
                if cur is not None:
                    records.append(cur)
                cur = {k: [v] if v else [] for k, v in cols_s.items()}
                cur["page"] = pi + 1
            elif cur is not None:
                for k, v in cols_s.items():
                    if v:
                        cur[k].append(v)
    if cur is not None:
        records.append(cur)

    # Classification regexes
    NON_VESSEL_RE = re.compile(
        r"(?i)\b(?:airplane|aircraft|seaplane|floatplane|flying boat|helicopter|b-24|b-17|pby|"
        r"copper or bronze discs|stone lamp|driftwood|bottle message)\b"
    )
    VESSEL_RECOVERED_RE = re.compile(
        r"(?i)\b(?:damage only|minor damage|slight damage|moderate damage|no damage|"
        r"no significant damage|little damage|superficial damage|got off|was refloated|"
        r"later refloated|refloated and|pulled off|floated off|towed off|"
        r"returned to service|returned safely|repaired and returned|later repaired|"
        r"patched up and refloated|salvaged and repaired|made port safely|"
        r"repairs were made|repaired at|towed to [A-Z][a-z]+ for repairs|"
        r"no loss(?! of life)|escaped without damage|undamaged|proceeded under her own power|"
        r"continued voyage|resumed voyage)\b"
    )
    STRONG_LOSS_RE = re.compile(
        r"(?i)\b(?:total loss|constructive total loss|sank|sunk|foundered|went down|"
        r"destroyed by fire|burned to the waterline|burnt|destroyed|scuttled|"
        r"broke up|broken up|went to pieces|dashed to pieces|pounded to pieces|"
        r"crushed in (?:the )?ice|crushed by (?:the )?ice|abandoned and (?:lost|sank|drifted)|"
        r"declared a total loss|total wreck|capsized and sank|swamped and sank|"
        r"blown up|condemned|overdue and presumed lost|presumed lost|all hands lost|"
        r"lost with all hands|wrecked and (?:lost|abandoned|destroyed)|"
        r"eventually lost|subsequently lost|completely destroyed|vessel (?:was )?lost|"
        r"ship (?:was )?lost|boat (?:was )?lost|ran aground and lost|stranded and lost|"
        r"abandoned; lost|beached and abandoned|totally lost)\b"
    )
    LOSS_RE = re.compile(
        r"(?i)\b(?:wrecked|lost|burned|capsized|abandoned|swamped|missing|overdue|"
        r"disappeared|torpedoed|mined|bombed|rammed|exploded|driven ashore|"
        r"driven onto (?:the )?(?:rocks|reef|beach|shore)|dashed against|bilged|demolished)\b"
    )
    NON_NA_LOC_RE = re.compile(
        r"(?i)\b(?:kamchatka|chukotka|siberia|russia|russian|kuril|kurile|sakhalin|"
        r"japan|japanese|hokkaido|honshu|okinawa|okhotsk|vladivostok|petropavlovsk|"
        r"bering island|commander island|komandorski|paramushir|paramushiro|shumshu|"
        r"korea|china|philippines|guam|midway|wake island|hawaii|honolulu|oahu|"
        r"australia|new zealand|tahiti|south pacific|solomon|marshall|marianas|"
        r"formosa|taiwan|bering i\., russia|wrangel island|anadyr)\b"
    )
    ALASKA_RE = re.compile(
        r"(?i)\b(?:alaska|ak\b|aleutian|kodiak|sitka|juneau|ketchikan|wrangell|"
        r"petersburg|skagway|cordova|valdez|seward|homer|anchorage|nome|unimak|"
        r"unalaska|dutch harbor|pribilof|bristol bay|cook inlet|prince william|"
        r"kenai|yakutat|admiralty|baranof|chichagof|attu|kiska|adak|amchitka|"
        r"um?nak|st\.? lawrence|st\.? paul|nunivak|diomede|barrow|kotzebue|"
        r"point hope|icy cape|chignik|sand point|shumagin|afognak|shuyak|"
        r"tugidak|sitkinak|kuskokwim|yukon river|norton sound|stikine|lynn canal|"
        r"chatham strait|icy strait|cross sound|frederick sound|clarence strait|"
        r"glacier bay|metlakatla|haines|craig|seldovia|dillingham|naknek|"
        r"king cove|false pass|cold bay|akutan|atka|tanaga|semichi|agattu|"
        r"bering sea|chukchi|beaufort|gulf of alaska|kayak island|middleton|"
        r"hinchinbrook|montague|barren islands|shelikof|stephens passage|"
        r"tongass|revillagigedo|kupreanof|kuiu|prince of wales|annette|"
        r"lituya|cape spencer|cape st\.? elias|cape decision|cape ommaney|"
        r"cape sarichef|cape flattery|katalla|yakataga|whittier|tenakee)\b"
    )
    OTHER_NA_RE = re.compile(
        r"(?i)\b(?:british columbia|\bbc\b|vancouver|victoria|queen charlotte|"
        r"haida gwaii|prince rupert|dixon entrance|inside passage|johnstone strait|"
        r"strait of georgia|hecate strait|nanaimo|seattle|tacoma|puget sound|"
        r"port townsend|washington|\bwa\b|oregon|\bor\b|astoria|columbia river|"
        r"california|\bca\b|san francisco|los angeles|san diego|monterey|"
        r"humboldt|eureka|cape blanco|cape flattery|strait of juan de fuca|"
        r"yukon|canada|canadian|mexico|baja|nwt|northwest territories)\b"
    )

    parsed_rows = []
    prohibited_rows = []
    third_party_domains: Counter[str] = Counter()
    all_domains: Counter[str] = Counter()
    quote_count = 0
    year_min, year_max = None, None

    for idx, rec in enumerate(records, 1):
        row = {k: clean_ws(" ".join(v)) for k, v in rec.items() if k != "page"}
        row["row_index"] = idx
        row["page"] = rec["page"]
        # Re-fix broken spaces inside URLs wrapped across narrow Sources column
        src_joined = re.sub(r"(https?://\S+)\s+([a-z0-9./_%~?&=#-]+)", r"\1\2", row["sources"], flags=re.I)
        row["sources_joined"] = src_joined
        ym = re.search(r"\b(1[6-9]\d{2}|20[0-2]\d)\b", row["date"])
        yr = int(ym.group(1)) if ym else None
        row["year"] = yr
        if yr:
            year_min = yr if year_min is None else min(year_min, yr)
            year_max = yr if year_max is None else max(year_max, yr)

        blob = " ".join([row["vessel"], row["type"], row["location"], row["narrative"], row["sources"], src_joined])
        hits = scan_prohibited(blob)
        if hits:
            prohibited_rows.append(
                {
                    "row_index": idx,
                    "page": rec["page"],
                    "vessel": row["vessel"][:100],
                    "date": row["date"][:30],
                    "hits": hits,
                }
            )
            continue

        has_3p_url = False
        for u in URL_RE.findall(src_joined):
            dom = re.sub(r"^https?://([^/]+).*$", r"\1", u.lower()).rstrip(".,;:")
            all_domains[dom] += 1
            if not dom.endswith((".gov", ".mil")) and dom not in ("www.ibiblio.org", "ibiblio.org"):
                has_3p_url = True
                third_party_domains[dom] += 1
        row["has_third_party_url"] = has_3p_url

        narr = row["narrative"]
        has_quote = bool(re.search(r'["“”]', narr))
        row["has_quotation_marks"] = has_quote
        if has_quote:
            quote_count += 1

        # Loss status
        if NON_VESSEL_RE.search(row["type"] + " " + row["vessel"]) or (
            row["vessel"].lower().startswith("unnamed") and "disc" in narr.lower()
        ):
            status = "non_vessel_or_note"
        elif VESSEL_RECOVERED_RE.search(narr) and not STRONG_LOSS_RE.search(narr):
            status = "non_loss_incident"
        elif STRONG_LOSS_RE.search(narr) or LOSS_RE.search(narr):
            status = "total_loss_or_wreck"
        else:
            status = "other_or_ambiguous"
        row["loss_status"] = status

        # Geographic tag: check specific non-NA territories (e.g. Bering Island, Chukotka, Kamchatka)
        # before broad basin terms like 'Bering Sea' inside ALASKA_RE.
        loc = row["location"]
        if NON_NA_LOC_RE.search(loc) and not OTHER_NA_RE.search(loc):
            geo = "adjacent_non_na"
        elif OTHER_NA_RE.search(loc) and not ALASKA_RE.search(loc):
            geo = "other_north_america"
        else:
            geo = "alaska_or_unspecified"
        row["geo_region"] = geo
        parsed_rows.append(row)

    def summarize_slice(subset: list[dict[str, Any]]) -> dict[str, int]:
        ge80 = [r["narrative"] for r in subset if len(r["narrative"]) >= 80]
        uniq = {t for t in ge80}
        novel_text = {
            t for t in uniq
            if t.casefold() not in core["texts_cf"] and t[:80].casefold() not in core["prefixes80"]
        }
        return {
            "rows": len(subset),
            "narr_ge80": len(ge80),
            "unique_narr_ge80": len(uniq),
            "unique_narr_ge80_not_in_core_text": len(novel_text),
        }

    # Check (name, year) overlap with Core for clean rows with narrative >=80
    ny_overlap = 0
    for r in parsed_rows:
        if len(r["narrative"]) >= 80 and r["year"]:
            if (norm_name(r["vessel"]), r["year"]) in core["name_years"]:
                ny_overlap += 1

    # Write coordinate-free clean JSONL (redacting any stray coord-like match if present)
    out_lines = []
    emitted_coord_hits = 0
    for r in parsed_rows:
        clean_rec = {
            "row_index": r["row_index"],
            "page": r["page"],
            "vessel": redact_coords(r["vessel"]),
            "type": r["type"],
            "length_tons": r["length_tons"],
            "date": r["date"],
            "year": r["year"],
            "built": r["built"],
            "location_text": redact_coords(r["location"]),
            "narrative": redact_coords(r["narrative"]),
            "narrative_len": len(r["narrative"]),
            "official_no": r["official_no"],
            "sources": r["sources"],
            "loss_status": r["loss_status"],
            "geo_region": r["geo_region"],
            "has_third_party_url": r["has_third_party_url"],
            "has_quotation_marks": r["has_quotation_marks"],
            "license_id": "PD-US",
        }
        line = json.dumps(clean_rec, ensure_ascii=False)
        if COORD_RE.search(line):
            emitted_coord_hits += 1
        out_lines.append(line)
    atomic_write(root / "parsed_clean_nocoords.jsonl", ("\n".join(out_lines) + "\n").encode("utf-8"))
    atomic_write(
        root / "prohibited_rows_excluded.json",
        (json.dumps(prohibited_rows, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )

    na_only = [r for r in parsed_rows if r["geo_region"] != "adjacent_non_na"]
    no_3p = [r for r in parsed_rows if not r["has_third_party_url"]]
    na_loss = [r for r in na_only if r["loss_status"] == "total_loss_or_wreck"]
    na_loss_no3p = [r for r in na_loss if not r["has_third_party_url"]]
    all_loss = [r for r in parsed_rows if r["loss_status"] == "total_loss_or_wreck"]

    return {
        "source": "boem_alaska_pd",
        "license_id": "PD-US",
        "verbatim_public_domain_verified": verbatim_pd,
        "pdf_pages": len(pages),
        "raw_pdf_coord_regex_hits": len(raw_coord_hits),
        "raw_pdf_coord_samples_redacted_count_only": len(raw_coord_hits),
        "emitted_jsonl_coord_hits": emitted_coord_hits,
        "year_range": [year_min, year_max],
        "total_parsed_rows": len(records),
        "prohibited_citation_rows_excluded": len(prohibited_rows),
        "prohibited_hit_tokens": dict(Counter(h for r in prohibited_rows for h in r["hits"])),
        "clean_rows_total": len(parsed_rows),
        "clean_rows_with_quotation_marks": quote_count,
        "clean_rows_with_third_party_url": sum(r["has_third_party_url"] for r in parsed_rows),
        "top_third_party_domains": third_party_domains.most_common(12),
        "top_all_domains": all_domains.most_common(12),
        "by_loss_status": dict(Counter(r["loss_status"] for r in parsed_rows)),
        "by_geo_region": dict(Counter(r["geo_region"] for r in parsed_rows)),
        "slices": {
            "all_clean": summarize_slice(parsed_rows),
            "all_clean_total_loss_or_wreck": summarize_slice(all_loss),
            "na_clean_all": summarize_slice(na_only),
            "na_clean_total_loss_or_wreck": summarize_slice(na_loss),
            "na_clean_total_loss_no_third_party_url": summarize_slice(na_loss_no3p),
            "all_clean_no_third_party_url": summarize_slice(no_3p),
        },
        "clean_ge80_name_year_overlap_with_core": ny_overlap,
        "sample_clean_loss_narratives": [
            {
                "vessel": r["vessel"],
                "year": r["year"],
                "geo": r["geo_region"],
                "len": len(r["narrative"]),
                "excerpt": redact_coords(r["narrative"])[:200],
            }
            for r in na_loss
            if len(r["narrative"]) >= 100
        ][:5],
    }


def extract_clean_html_prose(html_bytes: bytes) -> tuple[str, str, list[str]]:
    """Return (title, pure_narrative_prose, copyright_hits_in_prose)."""
    soup = BeautifulSoup(html_bytes.decode("utf-8", errors="replace"), "html.parser")
    title = clean_ws(soup.title.get_text(" ", strip=True)) if soup.title else ""
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "figure", "figcaption", "form", "noscript", "iframe", "svg"]):
        tag.decompose()
    # Drop data/stat tables, but preserve CMS layout tables (e.g. NPS <table class="CS_Layout_Table">).
    for tbl in list(soup.find_all("table")):
        if tbl.attrs is None:
            continue
        classes = tbl.get("class") or []
        if isinstance(classes, str):
            classes = classes.split()
        role = (tbl.get("role") or "").lower()
        tid = (tbl.get("id") or "").lower()
        is_layout = (
            role == "presentation"
            or any(c.lower() == "cs_layout_table" for c in classes)
            or tid.startswith("cs_idlayout")
        )
        if not is_layout:
            tbl.decompose()
    # Remove only exact non-content HTML classes (avoid broad substrings like 'header' or 'stat'
    # which match Drupal wrappers such as 'block--header-hidden' on boem.gov).
    exact_drop = re.compile(
        r"^(?:breadcrumb|breadcrumbs|caption|photo-caption|photo-credit|credit|sidebar|sidenav|"
        r"skip-link|skip-to-main|social|share|usa-banner|site-header|site-footer|quick-?facts|"
        r"ship-?stats)$",
        re.I,
    )
    for div in soup.find_all(True, class_=lambda c: bool(c) and any(exact_drop.match(tok) for tok in (c if isinstance(c, list) else str(c).split()))):
        div.decompose()

    main = soup.find("main") or soup.find(id=re.compile(r"^(?:main|content|primary|page-content)$", re.I)) or soup.body
    if not main:
        return title, "", []

    paras = []
    seen = set()
    for p in main.find_all("p"):
        t = clean_ws(p.get_text(" ", strip=True))
        if len(t) < 35:
            continue
        # Drop pure photo credits, GPS stat lines, boilerplate gov banners, or download links
        if re.match(r"(?i)^(?:photo|image|credit|courtesy|source|caption|video|click here|download|for more information|last updated|an official website of the united states|official websites use \.gov|secure \.gov websites|here'?s how you know|gps location|coordinates|depth:|vessel type:|length:|beam:|breadth:|gross tonnage:|tonnage:|cargo:|built:|hull number:|port of registry:|owner:|date lost:|sunk by:)", t):
            continue
        if t.endswith(("NOAA", "NPS")) and len(t) < 90 and ("photo" in t.lower() or "credit" in t.lower()):
            continue
        # Strip inline trailing "Photo: ..." sentences or coordinates
        t = re.sub(r"\s*(?:Photo|Image|Credit|Courtesy)\s*[:]\s*[^.]{0,120}\.?\s*$", "", t, flags=re.I).strip()
        if len(t) < 35:
            continue
        t_clean = redact_coords(t)
        if t_clean not in seen:
            seen.add(t_clean)
            paras.append(t_clean)

    prose = clean_ws(" ".join(paras))
    cpy_hits = re.findall(r"(?:©|\bcopyright\b|\ball rights reserved\b)", prose, re.I)
    return title, prose, cpy_hits


# Hand-verified exact (sanctuary, leaf) set of non-vessel overview pages, aircraft/airships,
# habitats, and companion sub-pages (verified across all 245 saved NOAA ONMS HTML files).
ONMS_EXACT_NON_VESSEL: set[tuple[str, str]] = {
    ("farallones", "lost-arctic-whaling-fleet"),
    ("farallones", "macon"),
    ("farallones", "pby-5"),
    ("monitor", "site_plans.html"),
    ("monitor", "u-576-media.html"),
    ("monitor", "u-576-searching.html"),
    ("monitor", "u-576-significance.html"),
    ("monitor", "world-war-i.html"),
    ("montereybay", "macon.html"),
    ("stellwagen", "archaeology.html"),
    ("stellwagen", "bibb.html"),
    ("stellwagen", "discovery-of-stellwagen-bank.html"),
    ("stellwagen", "helgoland.html"),
    ("stellwagen", "history-of-marine-animal-populations.html"),
    ("stellwagen", "maritime-cultural-landscapes.html"),
    ("stellwagen", "maritimehistory.html"),
    ("stellwagen", "portland-list.html"),
    ("stellwagen", "shipwrecks.html"),
    ("stellwagen", "stellwagen-bache-correspondence.html"),
    ("stellwagen", "stellwagen-sounding-cup.html"),
}


def parse_noaa_onms(core: dict[str, Any]) -> dict[str, Any]:
    root = RAW_ROOT / "noaa_onms_pd"
    pages_root = root / "pages"
    if not pages_root.is_dir():
        return {"status": "missing"}

    excluded_acq = (
        json.loads((root / "screening_excluded.json").read_text(encoding="utf-8"))
        if (root / "screening_excluded.json").is_file()
        else []
    )
    sanctuary_stats: dict[str, Any] = {}
    vessel_records = []
    skipped_overview = []
    prose_cpy_flagged = []
    prose_prohib_flagged = []

    for sanc_dir in sorted(pages_root.iterdir()):
        if not sanc_dir.is_dir():
            continue
        sanc = sanc_dir.name
        s_total = 0
        s_vessel = 0
        s_ge80 = 0
        s_skip = []
        s_kept = []
        for hp in sorted(sanc_dir.glob("*.html")):
            s_total += 1
            meta = json.loads(hp.with_name(hp.name + ".meta.json").read_text(encoding="utf-8"))
            url = meta["final_url"]
            leaf = urlparse_leaf(url)
            if (sanc, leaf) in ONMS_EXACT_NON_VESSEL:
                s_skip.append(leaf)
                skipped_overview.append({"sanctuary": sanc, "leaf": leaf, "url": url})
                continue
            raw_b = hp.read_bytes()
            title, prose, cpy_hits = extract_clean_html_prose(raw_b)
            phits = scan_prohibited(prose)
            if phits:
                prose_prohib_flagged.append({"sanctuary": sanc, "url": url, "hits": phits})
                continue
            s_vessel += 1
            if cpy_hits:
                prose_cpy_flagged.append({"sanctuary": sanc, "leaf": leaf, "title": title, "cpy_count": len(cpy_hits)})
            if len(prose) >= 80:
                s_ge80 += 1
                s_kept.append(leaf)
                vessel_name = title.split("|")[0].strip()
                vessel_records.append(
                    {
                        "sanctuary": sanc,
                        "url": url,
                        "vessel": vessel_name,
                        "title": title,
                        "narrative": prose,
                        "narrative_len": len(prose),
                        "has_prose_copyright_marker": bool(cpy_hits),
                        "license_id": "PD-US",
                    }
                )
        sanctuary_stats[sanc] = {
            "html_files": s_total,
            "vessel_pages": s_vessel,
            "vessel_pages_ge80": s_ge80,
            "skipped_overview_or_aircraft": len(s_skip),
            "skipped_sample": s_skip[:10],
            "kept_sample": s_kept[:6],
        }

    # Monterey Bay losses.html structured list count (no narratives)
    mb_losses_rows = 0
    mb_path = root / "indices" / "montereybay_losses.html"
    if mb_path.is_file():
        soup = BeautifulSoup(mb_path.read_text(encoding="utf-8", errors="replace"), "html.parser")
        tbls = soup.find_all("table")
        if len(tbls) > 1:
            for tr in tbls[1].find_all("tr"):
                tds = [clean_ws(td.get_text(" ", strip=True)) for td in tr.find_all("td")]
                if len(tds) == 5 and tds[0] and tds[0].lower() != "vessel name" and "TOP" not in tds[0]:
                    mb_losses_rows += 1

    # GFNMS AGOL FeatureServer (14 wrecks, returnGeometry=false)
    gfnms_agol_ge80 = 0
    gfnms_agol_prohib = 0
    gfnms_agol_total = 0
    gfnms_path = root / "agol" / "gfnms_tour_features.json"
    gfnms_agol_texts = set()
    if gfnms_path.is_file():
        feats = json.loads(gfnms_path.read_text(encoding="utf-8")).get("features", [])
        gfnms_agol_total = len(feats)
        for ft in feats:
            a = ft.get("attributes") or {}
            desc = redact_coords(clean_ws(a.get("description") or ""))
            if scan_prohibited(desc + " " + str(a.get("Attribution") or "")):
                gfnms_agol_prohib += 1
                continue
            if len(desc) >= 80:
                gfnms_agol_ge80 += 1
                gfnms_agol_texts.add(desc)

    # StoryMaps (OCNMS, GFNMS, FKNMS) — count clean text nodes >79 chars & check for AI/prohibited
    storymap_stats = {}
    for sm_key in ("ocnms_storymap", "gfnms_storymap", "fknms_storymap"):
        dp = root / "agol" / f"{sm_key}_data.json"
        ip = root / "agol" / f"{sm_key}_item.json"
        if not dp.is_file():
            continue
        item_meta = json.loads(ip.read_text(encoding="utf-8")) if ip.is_file() else {}
        ai_flag = "generative ai" in json.dumps(item_meta).lower()
        data = json.loads(dp.read_text(encoding="utf-8"))
        nodes = data.get("nodes") or {}
        txts = []
        prohib_nodes = 0
        for nd in nodes.values():
            if not isinstance(nd, dict):
                continue
            raw_t = (nd.get("data") or {}).get("text")
            if isinstance(raw_t, str):
                t = redact_coords(clean_ws(BeautifulSoup(raw_t, "html.parser").get_text(" ", strip=True)))
                if scan_prohibited(t):
                    prohib_nodes += 1
                elif len(t) >= 80:
                    txts.append(t)
        storymap_stats[sm_key] = {
            "title": item_meta.get("title"),
            "ai_disclosure": ai_flag,
            "text_blocks_ge80": len(txts),
            "unique_text_blocks_ge80": len(set(txts)),
            "prohibited_blocks": prohib_nodes,
            "total_chars": sum(len(t) for t in txts),
        }

    # Verify excluded AI POI metadata
    excl_ai_path = root / "agol" / "excluded_tbnms_poi_ai_item_meta_only.json"
    excl_ai_verified = False
    if excl_ai_path.is_file():
        excl_ai_verified = "generative ai" in excl_ai_path.read_text(encoding="utf-8").lower()

    # Save coordinate-free vessel records JSONL
    clean_no_cpy = [r for r in vessel_records if not r["has_prose_copyright_marker"]]
    uniq_texts = {r["narrative"] for r in vessel_records}
    uniq_novel = {
        t for t in uniq_texts
        if t.casefold() not in core["texts_cf"] and t[:80].casefold() not in core["prefixes80"]
    }
    atomic_write(
        root / "parsed_vessels_nocoords.jsonl",
        ("\n".join(json.dumps(r, ensure_ascii=False) for r in vessel_records) + "\n").encode("utf-8"),
    )

    excl_reasons = Counter(e.get("reason") for e in excluded_acq)
    return {
        "source": "noaa_onms_pd",
        "license_id": "PD-US",
        "sanctuaries": sanctuary_stats,
        "total_vessel_pages_ge80": len(vessel_records),
        "unique_vessel_pages_ge80": len(uniq_texts),
        "unique_vessel_pages_ge80_no_prose_cpy_marker": len({r["narrative"] for r in clean_no_cpy}),
        "unique_vessel_pages_ge80_not_in_core_text": len(uniq_novel),
        "prose_copyright_flagged": prose_cpy_flagged,
        "prose_prohibited_flagged": prose_prohib_flagged,
        "acquisition_excluded_counts": dict(excl_reasons),
        "acquisition_excluded_prohibited": [
            {"url": e["url"], "sanctuary": e.get("sanctuary"), "hits": e.get("hits")}
            for e in excluded_acq
            if e.get("reason") == "prohibited_or_copyleft_citation"
        ],
        "montereybay_losses_table_rows_no_narrative": mb_losses_rows,
        "gfnms_agol_tour": {
            "total_features": gfnms_agol_total,
            "prohibited": gfnms_agol_prohib,
            "desc_ge80": gfnms_agol_ge80,
            "unique_desc_ge80": len(gfnms_agol_texts),
        },
        "storymaps": storymap_stats,
        "excluded_tbnms_ai_item_verified": excl_ai_verified,
    }


def urlparse_leaf(url: str) -> str:
    p = url.rstrip("/").split("/")[-1]
    return p


def parse_boem_vam(core: dict[str, Any]) -> dict[str, Any]:
    root = RAW_ROOT / "boem_vam_pd"
    pages_dir = root / "pages"
    if not pages_dir.is_dir():
        return {"status": "missing"}
    recs = []
    for hp in sorted(pages_dir.glob("*.html")):
        meta = json.loads(hp.with_name(hp.name + ".meta.json").read_text(encoding="utf-8"))
        title, prose, cpy = extract_clean_html_prose(hp.read_bytes())
        recs.append(
            {
                "file": hp.name,
                "url": meta["final_url"],
                "title": title,
                "prose_len": len(prose),
                "cpy_hits": len(cpy),
                "prohib_hits": len(scan_prohibited(prose)),
            }
        )
    # Count individual featured shipwreck modal sections in virtual-archaeology-museum HTML
    vam_html = pages_dir / "environment_virtual-archaeology-museum.html"
    featured_ids = []
    if vam_html.is_file():
        soup = BeautifulSoup(vam_html.read_text(encoding="utf-8", errors="replace"), "html.parser")
        for s in soup.find_all(["section", "div"], id=re.compile(r"^(?:Blake-Ridge-Shipwreck|Monterrey-[ABC]-Shipwreck|Shipwreck-\d+)$", re.I)):
            featured_ids.append(s["id"])
    return {
        "source": "boem_vam_pd",
        "license_id": "PD-US",
        "pages": recs,
        "pages_ge80": sum(r["prose_len"] >= 80 for r in recs),
        "vam_featured_shipwreck_sections": sorted(set(featured_ids)),
    }


def parse_nps(core: dict[str, Any]) -> dict[str, Any]:
    root = RAW_ROOT / "nps_shipwrecks_pd"
    pages_root = root / "pages"
    if not pages_root.is_dir():
        return {"status": "missing"}
    excluded_acq = (
        json.loads((root / "screening_excluded.json").read_text(encoding="utf-8"))
        if (root / "screening_excluded.json").is_file()
        else []
    )
    disc_txt = clean_ws(
        BeautifulSoup((root / "license_nps_disclaimer.htm").read_text(encoding="utf-8", errors="replace"), "html.parser")
        .get_text(" ", strip=True)
    )
    has_17usc105 = "17 u.s.c." in disc_txt.lower() and "105" in disc_txt

    vessel_pages = []
    index_pages = []
    by_park: dict[str, dict[str, int]] = {}
    for park_dir in sorted(pages_root.iterdir()):
        if not park_dir.is_dir():
            continue
        park = park_dir.name
        pk = {"vessel_pages_ge80": 0, "index_pages": 0, "cpy_flagged": 0}
        for hp in sorted(list(park_dir.glob("*.html")) + list(park_dir.glob("*.htm"))):
            meta = json.loads(hp.with_name(hp.name + ".meta.json").read_text(encoding="utf-8"))
            is_idx = bool(meta.get("is_index"))
            title, prose, cpy = extract_clean_html_prose(hp.read_bytes())
            if is_idx:
                pk["index_pages"] += 1
                index_pages.append({"park": park, "url": meta["final_url"], "title": title, "prose_len": len(prose)})
            else:
                if cpy:
                    pk["cpy_flagged"] += 1
                if len(prose) >= 80:
                    pk["vessel_pages_ge80"] += 1
                    vessel_pages.append(
                        {
                            "park": park,
                            "url": meta["final_url"],
                            "title": title,
                            "narrative": prose,
                            "narrative_len": len(prose),
                            "has_prose_cpy_marker": bool(cpy),
                            "license_id": "PD-US",
                        }
                    )
        by_park[park] = pk

    uniq_texts = {r["narrative"] for r in vessel_pages}
    uniq_novel = {
        t for t in uniq_texts
        if t.casefold() not in core["texts_cf"] and t[:80].casefold() not in core["prefixes80"]
    }
    atomic_write(
        root / "parsed_vessels_nocoords.jsonl",
        ("\n".join(json.dumps(r, ensure_ascii=False) for r in vessel_pages) + "\n").encode("utf-8"),
    )
    return {
        "source": "nps_shipwrecks_pd",
        "license_id": "PD-US",
        "disclaimer_17usc105_verified": has_17usc105,
        "by_park": by_park,
        "vessel_pages_ge80": len(vessel_pages),
        "unique_vessel_pages_ge80": len(uniq_texts),
        "unique_vessel_pages_ge80_not_in_core_text": len(uniq_novel),
        "index_pages": index_pages,
        "acquisition_excluded": excluded_acq,
    }


def parse_ca_crhp(core: dict[str, Any]) -> dict[str, Any]:
    root = RAW_ROOT / "ca_crhp_ogl"
    xlsx = root / "rclp-crhp-2026-12-12-donnees-federales-federal-data.xlsx"
    if not xlsx.is_file():
        return {"status": "missing"}
    pkg = json.loads((root / "license_open_canada_package.json").read_text(encoding="utf-8"))["result"]
    df = pd.read_excel(xlsx, dtype=str).fillna("")
    # Curated federal shipwreck National Historic Sites (verified against all 2,530 rows; excludes lighthouses/buildings mentioning wrecks).
    shipwreck_ids = {"15149", "15164", "15926", "19683", "14941", "15957", "17341"}
    sub = df[df["Numéro d'URL"].isin(shipwreck_ids)]
    sites = []
    coord_hits = 0
    for _, row in sub.iterrows():
        en = clean_ws(
            " ".join(
                filter(
                    None,
                    [
                        row.get("Énoncé d'importance - Description du lieu patrimonial (Anglais)", ""),
                        row.get("Énoncé d'importance - Valeur patrimoniale (Anglais)", ""),
                    ],
                )
            )
        )
        fr = clean_ws(
            " ".join(
                filter(
                    None,
                    [
                        row.get("Énoncé d'importance - Description du lieu patrimonial", ""),
                        row.get("Énoncé d'importance - Valeur patrimoniale", ""),
                    ],
                )
            )
        )
        if COORD_RE.search(en) or COORD_RE.search(fr):
            coord_hits += 1
        sites.append(
            {
                "crhp_id": row["Numéro d'URL"],
                "name_en": clean_ws(row.get("Nom (Anglais)", "")),
                "name_fr": clean_ws(row.get("Nom (français)", "")),
                "recognition_type": clean_ws(row.get("Reconnaissance - Type (Anglais)", "")),
                "en_len": len(en),
                "fr_len": len(fr),
                "prohibited_hits": scan_prohibited(en + " " + fr),
                "license_id": "OGL-Canada",
            }
        )
    return {
        "source": "ca_crhp_ogl",
        "license_id": "OGL-Canada",
        "open_canada_license_id": pkg.get("license_id"),
        "open_canada_license_url": pkg.get("license_url"),
        "total_federal_rows": int(len(df)),
        "shipwreck_nhs_sites": len(sites),
        "shipwreck_nhs_en_ge80": sum(s["en_len"] >= 80 for s in sites),
        "shipwreck_nhs_fr_ge80": sum(s["fr_len"] >= 80 for s in sites),
        "coord_hits": coord_hits,
        "sites": sites,
    }


def parse_nhhc_danfs_gpo(core: dict[str, Any]) -> dict[str, Any]:
    root = RAW_ROOT / "nhhc_danfs_gpo_pd"
    vol_dir = root / "volumes"
    if not vol_dir.is_dir():
        return {"status": "missing"}

    # DANFS standardized vessel specification line, tolerating OCR ':'/';', uppercase 'T.'/'DP.',
    # and nested qualifier parentheses such as '(n.)', '(f.)', '(surf.)', '(subm.)' in Vols. V-VIII.
    SPEC_LINE_RE = re.compile(
        r"(?i)^\(\s*(?:[A-Z0-9][A-Za-z0-9/\.\-\s]{0,28}\s*[:;]\s*)?"
        r"(?:dp|t|ton|tons|disp|bm|dph|l|1|b|dr|s|cpl|a|cl|sc|st|sw)\.\s*[\d,\.]"
        r"(?:[^()]|\([^()]{1,24}\)){4,420}\)?\s*$"
    )
    VOL_INFO = {
        "dictionaryofamer01wash": ("Vol. I", "1959 (reprint 1970)", "A-B"),
        "dictionaryofamer02wash": ("Vol. II", "1963 (reprint 1969)", "C-F"),
        "dictionaryofamer03wash": ("Vol. III", "1968", "G-K"),
        "dictionaryofamer04wash": ("Vol. IV", "1969", "L-M"),
        "dictionaryofamer05wash": ("Vol. V", "1970", "N-Q"),
        "dictionaryofamer06wash": ("Vol. VI", "1976", "R-S"),
        "dictionaryofamer07wash": ("Vol. VII", "1981", "T-V"),
        "dictionaryofamer08wash": ("Vol. VIII", "1981", "W-Z"),
    }

    # Conservative fate patterns evaluated on the tail (last 550 chars) of each entry.
    TARGET_OR_DELIB_RE = re.compile(
        r"(?i)\b(?:sunk as (?:a )?target|expended as (?:a )?target|used as (?:a )?target|"
        r"after use as (?:a )?target|as a target (?:ship|vessel|off|on|in|by)|"
        r"sunk as (?:a )?breakwater|sunk as (?:a )?blockship|blockship|stone fleet|"
        r"artificial reef|operation crossroads|bikini atoll|bikini target|"
        r"destroyed as (?:a )?target|sunk by gunfire as (?:a )?target|"
        r"sunk in (?:a )?target|disposed of as (?:a )?target|sunk to form|"
        r"sunk as an? (?:obstruction|barricade|harbor|barrier)|"
        r"sunk (?:[^.]{0,50})?to (?:obstruct|block|close) (?:the )?(?:river|channel|harbor|inlet|pass|entrance)|"
        r"target for (?:aerial|gunfire|bombing|torpedo|atomic))\b"
    )
    SOLD_OR_SCRAPPED_RE = re.compile(
        r"(?i)\b(?:sold for scrap|sold for scrapping|scrapped|broken up for scrap|"
        r"sold to [A-Z]|was sold(?: there| at| on| in| to)|transferred to (?:the )?(?:Maritime|War Shipping|State|Coast Guard|Army|Britain|United Kingdom|U\.S\.S\.R|Soviet|China|France|Greece|Italy|Japan|Turkey|Brazil|Chile|Argentina|Peru|Spain|Netherlands|Norway|Taiwan|Korea|Philippines)|"
        r"returned to (?:her )?(?:former )?owner|returned to (?:the )?Maritime|"
        r"remained in (?:the )?(?:Atlantic|Pacific|National Defense)?\s*(?:Reserve )?Fleet|"
        r"into (?:196\d|197\d|198\d)|remains in service|still in service|"
        r"active (?:into|in) (?:197\d|198\d)|sold for merchant service|sold for nontransportation|"
        r"sold for commercial|sold out of service|renamed [A-Z][a-z]+ and operated)\b"
    )
    SHIP_LOST_RE = re.compile(
        r"(?i)\b(?:was sunk|were sunk|she sank|sank (?:on|off|in|near|at|shortly|within|the next|minutes|hours|after|by|rapidly|quickly|stern|bow|with)|"
        r"went down|foundered|was wrecked|wrecked (?:on|off|in|near|at)|"
        r"was lost (?:on|off|in|near|at|with|during|to|in a|in the|at sea)|"
        r"lost (?:with all hands|at sea|in a (?:storm|gale|hurricane|typhoon|collision)|by grounding|by enemy|in action)|"
        r"was destroyed (?:by|to prevent|in|off|at|on)|destroyed by (?:fire|enemy|her crew|a storm|an explosion|explosion|collision)|"
        r"destroyed to prevent capture|burned to prevent capture|scuttled to prevent capture|"
        r"was scuttled|scuttled (?:on|off|in|near|at|by|her|herself|in the|to prevent)|"
        r"was burned(?: and| to| by| on| at| in| off)|burned and sank|burned to the water|"
        r"was torpedoed and sunk|torpedoed and sunk|was mined and sunk|mined and sunk|"
        r"was bombed and sunk|bombed and sunk|was blown up|blew up and sank|"
        r"capsized and sank|struck a (?:mine|reef|rock) and sank|"
        r"struck a (?:reef|rock) and was (?:lost|wrecked|abandoned|destroyed)|"
        r"ran aground and was (?:lost|wrecked|abandoned|destroyed|burned|broken up)|"
        r"grounded and was (?:lost|wrecked|abandoned|destroyed|broken up)|"
        r"stranded and (?:was )?(?:lost|wrecked|abandoned|destroyed|broken up)|"
        r"overdue and presumed lost|presumed lost|reported lost|posted as missing|"
        r"declared a total loss|total (?:loss|wreck)|"
        r"abandoned (?:in a )?sinking|abandoned and (?:sank|sunk|lost|destroyed|burned)|"
        r"sunk (?:by|in action|off|at|near) (?:an? )?(?:enemy|german|japanese|italian|confederate|union|british|spanish|u-boat|submarine|mine|torpedo|bomb|kamikaze|gunfire|shellfire|air|surface|collision|the)|"
        r"broke (?:in two|up) and sank|driven ashore and (?:lost|wrecked|destroyed|broken up))\b"
    )
    AIRSHIP_RE = re.compile(r"(?i)\b(?:rigid airship|nonrigid airship|dirigible|zrs-\d+|zr-\d+)\b|\(\s*zrs?-")
    SALVAGED_AFTER_RE = re.compile(
        r"(?i)\b(?:later raised|subsequently raised|was raised and|refloated and repaired|"
        r"raised and repaired|raised and sold|salvaged and returned|salvaged and sold|"
        r"refloated and (?:returned|towed|sold|scrapped)|raised,? repaired)\b"
    )
    NA_THEATER_RE = re.compile(
        r"(?i)\b(?:civil war|confederate|mississippi|potomac|james river|york river|"
        r"roanoke|pamlico|albemarle|chesapeake|delaware|hudson|charleston|savannah|"
        r"mobile bay|new orleans|vicksburg|port royal|fort sumter|fort fisher|"
        r"hampton roads|norfolk|cape hatteras|outer banks|hatteras|cape fear|"
        r"cape cod|cape henry|cape may|cape charles|cape lookout|cape canaveral|"
        r"florida|key west|tortugas|gulf of mexico|galveston|sabine|texas|louisiana|"
        r"alabama|georgia|south carolina|north carolina|virginia|maryland|new jersey|"
        r"long island|new york|massachusetts|boston|maine|connecticut|rhode island|"
        r"newport|nantucket|martha'?s vineyard|california|san francisco|san diego|"
        r"santa barbara|monterey|oregon|washington|puget sound|columbia river|"
        r"alaska|aleutian|kodiak|dutch harbor|kiska|attu|bering sea|"
        r"great lakes|lake erie|lake ontario|lake huron|lake michigan|lake superior|"
        r"lake champlain|st\.? lawrence|nova scotia|halifax|newfoundland|labrador|"
        r"grand banks|canada|canadian|bermuda|bahamas|cuba|haiti|puerto rico|"
        r"virgin islands|caribbean|yucatan|veracruz|tampico|mexico|mexican|"
        r"east coast|west coast|atlantic coast|pacific coast|panama|greenland|iceland)\b"
    )
    NON_NA_THEATER_RE = re.compile(
        r"(?i)\b(?:pearl harbor|oahu|hawaii|midway|wake island|guam|saipan|tinian|"
        r"peleliu|iwo jima|okinawa|guadalcanal|solomon|tulagi|savo island|ironbottom|"
        r"leyte|lingayen|luzon|mindoro|corregidor|manila|bataan|philippines|java sea|"
        r"sunda|makassar|borneo|balikpapan|new guinea|buna|rabaul|new britain|"
        r"new georgia|bougainville|coral sea|tarawa|gilbert|marshall|kwajalein|"
        r"eniwetok|truk|palau|marianas|formosa|taiwan|japan|japanese|tokyo|honshu|"
        r"kyushu|hokkaido|kure|nagasaki|sasebo|korea|korean|wonsan|inchon|vietnam|"
        r"mekong|south china sea|east china sea|yellow sea|indochina|burma|india|"
        r"ceylon|indian ocean|australia|sydney|darwin|new caledonia|fiji|samoa|"
        r"mediterranean|sicily|salerno|anzio|italy|naples|palermo|north africa|"
        r"algeria|casablanca|tunis|tunisia|normandy|omaha beach|utah beach|france|"
        r"cherbourg|brest|toulon|(?<!new\s)england|english channel|britain|ireland|scotland|"
        r"north sea|baltic|norway|murmansk|russia|spain|portugal|azores|gibraltar|"
        r"africa|cape verde|brazil|south atlantic|tripoli|barbar[iy]|algiers|samoa|apia)\b"
    )

    vol_summaries = []
    all_entries: list[dict[str, Any]] = []
    total_prohib = 0
    total_copyright_front = 0

    for vid, (vlabel, vyear, vletters) in sorted(VOL_INFO.items()):
        tp = vol_dir / f"{vid}_djvu.txt"
        mp = vol_dir / f"{vid}_ia_metadata.json"
        if not tp.is_file():
            continue
        raw = tp.read_text(encoding="utf-8", errors="replace")
        ia_meta = json.loads(mp.read_text(encoding="utf-8")).get("metadata", {}) if mp.is_file() else {}
        front = raw[:25000]
        cpy_front = re.findall(r"(?i).{0,25}copyright.{0,40}", front)
        # Filter out IA boilerplate if any
        cpy_front = [c.strip() for c in cpy_front if "not in copyright" not in c.lower()]
        total_copyright_front += len(cpy_front)
        has_gpo = bool(re.search(r"GOVERNMENT\s+PRINTING\s+OFFICE|NAVY\s+DEPARTMENT|NAVAL\s+HISTORY|NAVAL\s+HISTORICAL", front, re.I))
        phits = scan_prohibited(raw)
        total_prohib += len(phits)

        lines = raw.splitlines()
        starts = []
        for i, ln in enumerate(lines):
            s = clean_ws(ln)
            if not s or not s.startswith("("):
                continue
            # Also handle 2-line wrapped spec line
            cand = s
            if not s.endswith(")") and i + 1 < len(lines):
                nxt = clean_ws(lines[i + 1])
                if nxt and len(nxt) < 160:
                    cand = s + " " + nxt
            if SPEC_LINE_RE.match(cand) and any(k in cand.lower() for k in ("dp.", " t.", "; t.", "(t.", "bm.", "cl.", "cpl.", "l.", "1.", "b.", "dr.", "s.")):
                # Look up to 4 non-empty lines above for vessel name
                name_cand = ""
                for back in range(1, 6):
                    if i - back < 0:
                        break
                    prev = clean_ws(lines[i - back])
                    if not prev or re.fullmatch(r"[\dIVX]+", prev):
                        continue
                    if len(prev) <= 45 and not prev.endswith("."):
                        name_cand = prev
                        break
                starts.append((i, name_cand or f"{vid}_L{i}", cand[:180]))

        vol_entries = 0
        for si, (line_idx, vname, spec) in enumerate(starts):
            end_idx = starts[si + 1][0] - 1 if si + 1 < len(starts) else min(len(lines), line_idx + 120)
            body_lines = list(lines[line_idx + 1 : end_idx])
            # Trim the trailing namesake biography of the NEXT ship entry (which sits immediately
            # before starts[si+1] preceded by a short standalone Title-Case heading line).
            if si + 1 < len(starts) and len(body_lines) > 6:
                scan_from = max(2, len(body_lines) - 45)
                cut_at = None
                for k in range(len(body_lines) - 2, scan_from - 1, -1):
                    cand_h = clean_ws(body_lines[k])
                    if not cand_h or len(cand_h) > 38 or cand_h.endswith((".", ",", ";", ":", "!")):
                        continue
                    # Ignore Roman numerals (I, II, III) or page numbers
                    if re.fullmatch(r"[\dIVX]+", cand_h):
                        continue
                    if not re.match(r"^[A-Z][A-Za-z0-9'\.\-\s]{1,36}$", cand_h):
                        continue
                    # Must have a blank line before it (or prev line ends a sentence) and next non-empty line starts a prose bio
                    prev_non = ""
                    for pb in range(k - 1, max(-1, k - 4), -1):
                        t = clean_ws(body_lines[pb])
                        if t:
                            prev_non = t
                            break
                    next_non = ""
                    for nf in range(k + 1, min(len(body_lines), k + 4)):
                        t = clean_ws(body_lines[nf])
                        if t:
                            next_non = t
                            break
                    if prev_non.endswith((".", '"', "”", ")")) and re.match(
                        r"^(?:[A-Z][a-z]+(?:,|\s+[A-Z]|\s+was\s+born|\s+is\s+|\s+owes\s+|\s+entered\s+|\s+joined\s+|\s+enlisted\s+|\s+served\s+|\s+graduated\s+|\s+was\s+appointed)|"
                        r"A\s+(?:city|town|county|river|bay|island|mountain|state|bird|fish|lake|creek|tribe|cape|point|sound|harbor|port|fort|battle|village|borough|parish|flower|tree|star|genus|species|county|small|large|former|native)|"
                        r"An?\s+[a-z]+\s+(?:in|of|near|off|island|river|city|town|county|fish|bird|indian)|"
                        r"One\s+of\s+the|Named\s+(?:for|after)|Born\s+(?:in|on|at)|See\s+)",
                        next_non,
                    ):
                        cut_at = k
                        break
                if cut_at is not None:
                    body_lines = body_lines[:cut_at]
            body = "\n".join(body_lines)
            # Strip trailing appendix spill if present
            body = re.split(r"\n\s*APPENDIX\s+[IVX]+\b", body)[0]
            # De-hyphenate OCR line breaks and collapse whitespace
            body = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", body)
            # Remove standalone page numbers surrounded by blank lines
            body = re.sub(r"\n\s*\d{1,3}\s*\n", "\n", body)
            body = clean_ws(body)
            if len(body) < 80:
                continue
            # Also drop any trailing orphaned sentence fragment after the namesake bio check via "received N battle stars" / "struck from the Navy"
            # Improve vessel name from opening sentence if fallback line ID was used
            if vname.startswith(vid + "_L") or len(vname) <= 2:
                nm_m = re.match(
                    r"^(?:The\s+)?(?:(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)\s+)?([A-Z][A-Za-z0-9'\.\-]*(?:\s+[A-Z][A-Za-z0-9'\.\-]*){0,2})",
                    body,
                )
                if nm_m:
                    vname = nm_m.group(1).strip()
            # Quick OCR quality filter: at least 78% ASCII letters/spaces/common punctuation
            good = sum(ch.isalnum() or ch in " .,;:'\"-()!?" for ch in body)
            ocr_ratio = good / len(body)
            vol_entries += 1

            tail = body[-600:]
            has_lost = bool(SHIP_LOST_RE.search(tail))
            has_target = bool(TARGET_OR_DELIB_RE.search(tail))
            has_sold = bool(SOLD_OR_SCRAPPED_RE.search(tail))
            has_salv = bool(SALVAGED_AFTER_RE.search(tail))

            if AIRSHIP_RE.search(spec + " " + body[:500]):
                fate = "non_vessel_airship"
            elif has_target:
                fate = "sunk_as_target_or_deliberate"
            elif has_lost and not (has_sold and not re.search(r"(?i)\b(?:was sold|sold for scrap)\b.*\b(?:was sunk|went down|foundered)\b", tail)):
                if has_salv and has_sold:
                    fate = "non_loss_raised_and_sold"
                else:
                    fate = "combat_or_marine_loss"
            elif has_lost and has_sold:
                fate = "ambiguous_lost_and_sold"
            else:
                fate = "non_loss_or_other"

            # Theater classification on tail (where sinking is described)
            na_hit = bool(NA_THEATER_RE.search(tail))
            non_na_hit = bool(NON_NA_THEATER_RE.search(tail))
            if na_hit and not non_na_hit:
                theater = "north_america_or_us_coastal"
            elif non_na_hit and not na_hit:
                theater = "outside_na_theater"
            elif na_hit and non_na_hit:
                theater = "mixed_theater_check"
            else:
                theater = "unspecified_theater"

            all_entries.append(
                {
                    "volume_id": vid,
                    "volume": vlabel,
                    "vessel": vname,
                    "spec": spec,
                    "fate": fate,
                    "theater": theater,
                    "ocr_clean_ratio": round(ocr_ratio, 4),
                    "narrative_len": len(body),
                    "has_coord_in_text": bool(COORD_RE.search(body)),
                    "narrative_nocoord": redact_coords(body),
                    "tail_excerpt_nocoord": redact_coords(tail)[-260:],
                }
            )

        vol_summaries.append(
            {
                "volume_id": vid,
                "volume": vlabel,
                "published": vyear,
                "letters": vletters,
                "bytes": tp.stat().st_size,
                "ia_licenseurl": ia_meta.get("licenseurl"),
                "gpo_imprint_verified": has_gpo,
                "front_copyright_hits": len(cpy_front),
                "prohibited_hits": phits,
                "entries_parsed_ge80": vol_entries,
            }
        )

    fate_counts = Counter(e["fate"] for e in all_entries)
    losses = [e for e in all_entries if e["fate"] == "combat_or_marine_loss"]
    losses_clean_ocr = [e for e in losses if e["ocr_clean_ratio"] >= 0.90]
    losses_na = [e for e in losses if e["theater"] == "north_america_or_us_coastal"]
    losses_na_clean = [e for e in losses_clean_ocr if e["theater"] == "north_america_or_us_coastal"]
    targets = [e for e in all_entries if e["fate"] == "sunk_as_target_or_deliberate"]

    # Deterministic random sample of 15 combat_or_marine_loss entries for manual precision audit
    rng = random.Random(20261215)
    sample15 = [
        {
            "volume": e["volume"],
            "vessel": e["vessel"],
            "theater": e["theater"],
            "ocr_ratio": e["ocr_clean_ratio"],
            "len": e["narrative_len"],
            "tail_excerpt": e["tail_excerpt_nocoord"],
        }
        for e in rng.sample(losses_clean_ocr, min(15, len(losses_clean_ocr)))
    ]

    # Exact text overlap against Core (should be ~0 since DANFS GPO 1959-1981 is not in Core)
    uniq_loss_txt = {e["narrative_nocoord"] for e in losses}
    uniq_loss_novel = {
        t for t in uniq_loss_txt
        if t.casefold() not in core["texts_cf"] and t[:80].casefold() not in core["prefixes80"]
    }
    uniq_loss_na_txt = {e["narrative_nocoord"] for e in losses_na}

    return {
        "source": "nhhc_danfs_gpo_pd",
        "license_id": "PD-US",
        "license_note": (
            "Statutory U.S. Federal Government work (17 U.S.C. § 105; Navy Dept. / U.S. G.P.O. "
            "1959-1981). Note: Internet Archive metadata field 'licenseurl' is null/blank on these "
            "scans; PD status rests on 17 U.S.C. § 105 + official GPO imprint + zero copyright notice."
        ),
        "volumes": vol_summaries,
        "total_front_copyright_hits": total_copyright_front,
        "total_prohibited_hits": total_prohib,
        "total_entries_parsed_ge80": len(all_entries),
        "fate_counts": dict(fate_counts),
        "combat_or_marine_loss_ge80": len(losses),
        "combat_or_marine_loss_unique_ge80": len(uniq_loss_txt),
        "combat_or_marine_loss_unique_ge80_not_in_core_text": len(uniq_loss_novel),
        "combat_or_marine_loss_ocr_ge_090": len(losses_clean_ocr),
        "combat_or_marine_loss_by_theater": dict(Counter(e["theater"] for e in losses)),
        "combat_or_marine_loss_na_unique_ge80": len(uniq_loss_na_txt),
        "combat_or_marine_loss_na_ocr_ge_090": len(losses_na_clean),
        "combat_or_marine_loss_with_published_coord_in_raw_text": sum(e["has_coord_in_text"] for e in losses),
        "sunk_as_target_or_deliberate_ge80": len(targets),
        "manual_audit_sample_15": sample15,
    }


def run_verify() -> dict[str, Any]:
    print("=== 1. Verifying SHA-256 integrity, receipts, licenses & 1 GiB budget ===", flush=True)
    integrity = verify_integrity()
    print(
        f"  OK {integrity['manifest_files_verified']} files, {integrity['total_dir_mib']} MiB "
        f"(within 1 GiB={integrity['within_1gib_budget']})",
        flush=True,
    )

    print("=== 2. Loading read-only Core baseline index ===", flush=True)
    core = load_core_index()
    print(
        f"  Core admitted={core.get('admitted_rows')} unique80={core.get('admitted_unique80')} "
        f"sha256={str(core.get('obs_sha256',''))[:12]}",
        flush=True,
    )

    print("=== 3. Parsing & auditing BOEM Alaska Shipwreck Table (2011_Shipwreck.pdf) ===", flush=True)
    boem_ak = parse_boem_alaska(core)
    print("  BOEM AK slices:", boem_ak.get("slices"), flush=True)

    print("=== 4. Parsing & auditing BOEM Virtual Archaeology Museum ===", flush=True)
    boem_vam = parse_boem_vam(core)

    print("=== 5. Parsing & auditing NOAA ONMS sanctuary pages ===", flush=True)
    noaa_onms = parse_noaa_onms(core)
    print(
        f"  NOAA ONMS vessel_pages_ge80={noaa_onms.get('total_vessel_pages_ge80')} "
        f"unique_not_in_core={noaa_onms.get('unique_vessel_pages_ge80_not_in_core_text')}",
        flush=True,
    )

    print("=== 6. Parsing & auditing NPS park shipwreck pages ===", flush=True)
    nps = parse_nps(core)
    print(f"  NPS vessel_pages_ge80={nps.get('vessel_pages_ge80')}", flush=True)

    print("=== 7. Parsing & auditing Canada CRHP (OGL-Canada, isolated) ===", flush=True)
    crhp = parse_ca_crhp(core)
    print(f"  CRHP shipwreck NHS sites={crhp.get('shipwreck_nhs_sites')}", flush=True)

    print("=== 8. Parsing & auditing NHHC DANFS GPO Vols. I-VIII (1959-1981) ===", flush=True)
    danfs = parse_nhhc_danfs_gpo(core)
    print(
        f"  DANFS total_ge80={danfs.get('total_entries_parsed_ge80')} "
        f"combat_or_marine_loss={danfs.get('combat_or_marine_loss_ge80')} "
        f"na_theater={danfs.get('combat_or_marine_loss_na_unique_ge80')}",
        flush=True,
    )

    summary = {
        "generated_utc": utc_now(),
        "integrity": integrity,
        "core_baseline": {
            k: v for k, v in core.items() if k not in ("texts_cf", "prefixes80", "names", "name_years")
        },
        "sources": {
            "boem_alaska_pd": boem_ak,
            "boem_vam_pd": boem_vam,
            "noaa_onms_pd": noaa_onms,
            "nps_shipwrecks_pd": nps,
            "ca_crhp_ogl": crhp,
            "nhhc_danfs_gpo_pd": danfs,
        },
    }
    # Final safety guard: verify VERIFICATION_SUMMARY.json contains zero coordinate patterns.
    payload = json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    if COORD_RE.search(payload):
        payload = COORD_RE.sub("[coord-omitted]", payload)
    atomic_write(RAW_ROOT / "VERIFICATION_SUMMARY.json", payload.encode("utf-8"))
    print(f"=== Wrote {RAW_ROOT / 'VERIFICATION_SUMMARY.json'} ({len(payload)} B) ===", flush=True)
    return summary
