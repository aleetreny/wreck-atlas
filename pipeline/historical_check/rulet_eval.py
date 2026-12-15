"""External provenance-controlled evaluation against NOAA RULET 2013 (Public Domain).

Two strictly separated components:
1. Clean Individual NOAA RULET 2013 Assessment Packages (36 unique vessels from 38
   retained PDFs verified to have 0 mentions of uboat/wrecksite/gmwd/wikipedia/wikimedia):
   - Links to NOAA AWOIS (linked.parquet) via explicit official 'AWOIS Database No.'
     when stated in the NOAA packet, or univocal 1-to-1 (canonical_name, USCG District)
     without using any evaluated target field.
   - Evaluates strictly masked pipeline.extract.extract() (narrative-only, reader=None,
     no structured hints) across common structured fields and separates documentary
     absence from literal text presence (in_text vs not_in_text).
2. Potentially Polluting Wrecks (PPW) evaluation using NOAA RULET 2013:
   - Master Report (noaa_rulet_2013_potentiallypollutingwrecks.pdf; 0 prohibited mentions):
     Table 3-7 (87 priority PPW wrecks, stratified into 36 clean-packet vessels vs
     51 vessels whose separate online individual PDF cites uboat.net/wrecksite/wikipedia)
     and Appendix A (486 screened-out wrecks classified into structural vs post-sinking
     physical/remediation vs administrative removal rationales).
   - Evaluates ppw_risk_proxy under BOTH masked narrative-only extract() and full-record
     unmasked extract(r, reader=None) (without LLM or regional_fields) on AWOIS, UKHO,
     and linked.parquet entity clusters.

Strict privacy/safety invariant:
- Geographic USCG District envelopes are used ONLY internally in memory for homonym
  disambiguation; ZERO coordinates or locations are written to any output or report.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from xml.etree import ElementTree as ET

import pandas as pd

from pipeline.extract import extract
from pipeline.historical_check.acquire_rulet import (
    CLEAN_SHA_FILE,
    PROHIBITED_RE,
    RULET_CLEAN_DIR,
    RULET_INDEX_HTML,
    RULET_MASTER_PDF,
    SCREENING_RECEIPT,
    sha256_file,
    verify_existing_raws,
)
from pipeline.historical_check.auckland_eval import (
    DEV_HASHES_PATH,
    LNK_PATH,
    OBS_PATH,
    masked_extract,
    norm_company_relaxed,
    norm_place,
    norm_str,
    ratio,
    score_binary_panel,
    token_in_text,
)
from pipeline.link import canonical
from pipeline.llm import key as text_key

SKIP_ADDENDA_PDFS = {"fernstream2014.pdf", "usns_san_miguel.pdf"}

RULET_CAUSE_MAP = {
    "grounding": "grounding",
    "grounding (rock pinnacle)": "grounding",
    "collision": "collision",
    "storm": "storm",
    "rough seas": "storm",
    "foundering": "foundered",
    "flooding": "flooding",
    "sprung a leak": "flooding",
    "fire": "fire",
    "act of war (torpedo)": "torpedo",
    "act of war (torpedoed)": "torpedo",
    "act of war (torpedoed by submarine)": "torpedo",
}


def in_uscg_district(dist: str, lat: float, lon: float) -> bool:
    """Coarse USCG District envelope used strictly in-memory to block cross-basin homonyms."""
    if pd.isna(lat) or pd.isna(lon):
        return False
    if dist == "1":
        return 39.5 <= lat <= 46.5 and -76.0 <= lon <= -65.0
    if dist == "5":
        return 33.0 <= lat <= 41.0 and -79.0 <= lon <= -70.0
    if dist == "7":
        return 16.0 <= lat <= 34.5 and -85.0 <= lon <= -62.0
    if dist == "8":
        return 22.0 <= lat <= 31.5 and -98.5 <= lon <= -81.0
    if dist == "9":
        return 41.0 <= lat <= 49.5 and -93.5 <= lon <= -75.0
    if dist == "11":
        return 31.0 <= lat <= 42.5 and -127.0 <= lon <= -114.0
    if dist == "13":
        return 41.5 <= lat <= 49.5 and -128.0 <= lon <= -120.0
    if dist == "14":
        return 10.0 <= lat <= 28.5 and (
            -166.0 <= lon <= -151.0 or 140.0 <= lon <= 150.0
        )
    if dist == "17":
        return 50.0 <= lat <= 72.0 and (
            -180.0 <= lon <= -129.0 or 170.0 <= lon <= 180.0
        )
    return False


def parse_master_pdf() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Parse Table 3-7 (87 priority), District tables, and Appendix A (486 removed)."""
    txt = subprocess.check_output(
        ["pdftotext", "-layout", str(RULET_MASTER_PDF), "-"], text=True
    )
    master_prohib = sorted({m.lower() for m in PROHIBITED_RE.findall(txt)})
    if master_prohib:
        raise ValueError(
            f"Master RULET PDF unexpected prohibited hits: {master_prohib}"
        )

    pages = txt.split("\f")
    t37: dict[str, dict] = {}
    for pno in (79, 80, 81):
        for line in pages[pno].splitlines():
            m = re.match(
                r"^\s{1,8}([A-Za-z0-9].*?)\s{2,}(Crude|Light|Heavy)\s+([\d,]+)\s+(\d+)\s+(\d+)\s*$",
                line,
            )
            if m:
                nm = m.group(1).strip()
                t37[nm] = {
                    "name": nm,
                    "oil_type": m.group(2).strip(),
                    "wcd_bbl": int(m.group(3).replace(",", "")),
                    "wcd_score": int(m.group(4)),
                    "mp_score": int(m.group(5)),
                }

    dist_matched = 0
    for pno in range(83, 94):
        for line in pages[pno].splitlines():
            m = re.match(
                r"^\s{1,12}([A-Za-z0-9].*?)\s{2,}(\d+)\s+(\d+)\s+(\d+\*?)\s*$", line
            )
            if m:
                raw_nm = m.group(1).strip()
                nm = raw_nm.rstrip("*").strip()
                if nm in t37:
                    dist_raw = m.group(4).strip()
                    t37[nm]["district"] = dist_raw.rstrip("*")
                    t37[nm]["unconfirmed_loc"] = dist_raw.endswith("*")
                    t37[nm]["foreign_flag"] = raw_nm.endswith("**")
                    dist_matched += 1

    if len(t37) != 87 or dist_matched != 87:
        raise ValueError(
            f"Expected 87 RULET priority wrecks, got t37={len(t37)}, district={dist_matched}"
        )
    df_pri = pd.DataFrame(t37.values())
    df_pri["cname"] = df_pri["name"].map(canonical)

    # Parse Appendix A (pages 148-167) with exact bounding-box row grouping
    xml = subprocess.check_output(
        [
            "pdftotext",
            "-f",
            "148",
            "-l",
            "167",
            "-bbox-layout",
            str(RULET_MASTER_PDF),
            "-",
        ],
        text=True,
    )
    root = ET.fromstring(xml)
    ns = {"x": "http://www.w3.org/1999/xhtml"}
    app_rows = []
    for p_idx, page in enumerate(root.findall(".//x:page", ns), start=148):
        y_start = 270 if p_idx == 148 else 92
        words = [
            (
                float(w.attrib["yMin"]),
                float(w.attrib["yMax"]),
                float(w.attrib["xMin"]),
                w.text or "",
            )
            for w in page.findall(".//x:word", ns)
            if y_start <= float(w.attrib["yMin"]) <= 725
        ]
        words.sort(key=lambda t: (t[0], t[2]))
        blocks = []
        for y0, y1, x0, tok in words:
            if not blocks or y0 > blocks[-1]["y1"] + 0.6:
                blocks.append({"y0": y0, "y1": y1, "words": [(y0, x0, tok)]})
            else:
                blocks[-1]["y1"] = max(blocks[-1]["y1"], y1)
                blocks[-1]["words"].append((y0, x0, tok))
        for b in blocks:
            cols = {0: [], 1: [], 2: [], 3: []}
            for y0, x0, tok in b["words"]:
                c = 0 if x0 < 150 else (1 if x0 < 220 else (2 if x0 < 492 else 3))
                cols[c].append((round(y0 / 3.0), x0, tok))
            vals = [" ".join(tok for _, _, tok in sorted(cols[c])) for c in range(4)]
            app_rows.append(
                {
                    "name": vals[0],
                    "vessel_type": vals[1],
                    "rationale": vals[2],
                    "district": vals[3],
                }
            )
    if len(app_rows) != 486:
        raise ValueError(f"Expected 486 Appendix A rows, got {len(app_rows)}")
    df_app = pd.DataFrame(app_rows)
    df_app["cname"] = df_app["name"].map(canonical)
    df_app["removal_category"] = df_app.apply(classify_appendix_a, axis=1)

    master_meta = {
        "master_pdf_prohibited_hits": master_prohib,
        "priority_total": len(df_pri),
        "appendix_a_total": len(df_app),
        "appendix_a_by_category": dict(
            sorted(Counter(df_app["removal_category"]).items())
        ),
    }
    return df_pri, df_app, master_meta


def classify_appendix_a(row: pd.Series) -> str:
    rat = (row["rationale"] or "").lower()
    vtype = (row["vessel_type"] or "").lower()
    dist = str(row["district"])
    if dist in ("Outside EEZ", "In Service") or re.search(
        r"duplicate|outside.*eez|beyond the u\.s\. eez|foreign waters|canadian waters|"
        r"not in u\.s\.|no accurate location|disappeared without a trace|unknown location|"
        r"does not exist|never existed|managed by the national park service",
        rat,
    ):
        return "admin_out_of_scope_or_unlocated"
    if dist == "Salvaged" or re.search(
        r"salvaged|raised|repaired|scrapped|never sank|did not.*sink|not a shipwreck|"
        r"towed to port|refloated|spilled|emptied|removed|oil was removed|remediated|"
        r"pumped out|no more oil|no oil remains|any oil remains|no longer contain|"
        r"not contain any oil|does not contain oil|no more fuel|open to the sea|"
        r"broken up|broken apart|broke apart|broken to pieces|demolished|dynamite|"
        r"collapsed|scattered|covered by sand|target practice|bombing|shooting drill|"
        r"artificial reef|cleaned|burned out|gutted by fire|entirely destroyed|"
        r"no tank structures|no intact tank|kerosene is believed to no longer|"
        r"no longer present a pollution threat|believed.*no.*oil|nothing remains|"
        r"vaporized|blown apart|on land in alaska after an earthquake",
        rat,
    ):
        return "post_sinking_physical_or_remediated"
    if re.search(r"coal", rat):
        return "structural_coal_powered"
    if re.search(
        r"sail|schooner|wooden|wood |small |smaller than the initial screening|"
        r"barge|lighter|fishing|tug|no.*propulsion|not have a method of propulsion|"
        r"unpowered|non-self|did not carry a polluting|did not carry or burn oil|"
        r"no polluting|does not meet.*initial screening|lost in 18\d\d|"
        r"gross ton.*does not meet|lumber carrier|drug smuggling|narcotics",
        rat,
    ) or re.search(r"schooner|barge|sail|wooden", vtype):
        return "structural_non_ppw_other"
    return "other_removed"


def parse_rulet_cause(raw: str | None) -> tuple[str | None, str]:
    if not raw:
        return None, "missing"
    s = raw.strip().lower()
    if s in RULET_CAUSE_MAP:
        return RULET_CAUSE_MAP[s], "unambiguous"
    if s.startswith("collision with"):
        return "collision", "unambiguous"
    if s.startswith("grounding"):
        return "grounding", "unambiguous"
    if re.search(r"torpedo", s) and not re.search(r"mine|bomb|fire|shell", s):
        return "torpedo", "unambiguous"
    if re.search(r"fire.*explosion|explosion.*fire", s):
        return None, "multi_cause_fire_and_explosion"
    return None, "other_ambiguous"


def parse_rulet_propulsion(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip().lower()
    if "turbine" in s:
        return "turbine"
    if "steam" in s:
        return "steam"
    if "oil engine" in s or "diesel" in s or "motor" in s:
        return "motor"
    if "sail" in s:
        return "sail"
    return None


def parse_rulet_year(raw: str | None) -> int | None:
    if not raw:
        return None
    m = re.fullmatch(r"\s*((?:18|19|20)\d{2})\s*", str(raw))
    return int(m.group(1)) if m else None


def parse_rulet_date_year(raw: str | None) -> int | None:
    if not raw:
        return None
    m = re.search(r"\b((?:18|19|20)\d{2})\b", str(raw))
    return int(m.group(1)) if m else None


def split_builder(raw: str | None) -> tuple[str | None, str | None]:
    if not raw:
        return None, None
    s = str(raw).strip()
    if s.lower().startswith("unknown"):
        m_in = re.search(r"built in ([^,]+)", s, re.I)
        return None, norm_place(m_in.group(1)) if m_in else None
    parts = [p.strip() for p in s.split(",") if p.strip()]
    if len(parts) >= 3 and re.fullmatch(r"[A-Z]{2}", parts[-1]):
        return norm_str(", ".join(parts[:-2])), norm_place(parts[-2])
    if len(parts) == 2:
        return norm_str(parts[0]), norm_place(parts[1])
    return norm_str(s), None


def parse_clean_rulet_pdfs(df_pri: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Parse all 36 unique clean 2013 NOAA RULET PDFs (0 prohibited citations)."""
    if not SCREENING_RECEIPT.is_file():
        raise FileNotFoundError(
            f"Missing {SCREENING_RECEIPT}. Run pipeline.historical_check.acquire_rulet first."
        )
    screening = json.loads(SCREENING_RECEIPT.read_text(encoding="utf-8"))
    # Verify SHA-256 of every retained clean PDF on disk
    retained_recs = [r for r in screening["records"] if r["status"] == "retained_clean"]
    clean_sha_map: dict[str, str] = {}
    for rec in retained_recs:
        p = RULET_CLEAN_DIR / rec["filename"]
        if not p.is_file():
            raise FileNotFoundError(f"Missing retained clean RULET PDF: {p}")
        got = sha256_file(p)
        if got != rec["sha256"]:
            raise ValueError(f"SHA mismatch for {p}: {got} != {rec['sha256']}")
        clean_sha_map[rec["filename"]] = got

    pri_by_cname = {
        r.cname: r.district for r in df_pri.itertuples() if pd.notna(r.cname)
    }

    rows = []
    ref_domain_counts = Counter()
    for rec in sorted(retained_recs, key=lambda x: x["filename"]):
        fn = rec["filename"]
        if fn in SKIP_ADDENDA_PDFS:
            continue
        p = RULET_CLEAN_DIR / fn
        txt = subprocess.check_output(["pdftotext", "-layout", str(p), "-"], text=True)
        # Re-assert zero prohibited citations
        hits = sorted({m.lower() for m in PROHIBITED_RE.findall(txt)})
        if hits:
            raise ValueError(f"Prohibited citation found in clean PDF {fn}: {hits}")

        m_start = re.search(r"(?:Official Name|Name)\s*:", txt)
        s1 = txt[m_start.start() : m_start.start() + 24000] if m_start else ""
        end = re.search(r"\n\s*Vessel Risk Factors\s*\n", s1)
        if end:
            s1 = s1[: end.start()]

        def grab(labels: list[str]) -> str | None:
            for lb in labels:
                m = re.search(rf"(?:^|\s{{2,}}){lb}\s*:\s*([^\n]+)", s1, re.I | re.M)
                if m:
                    v = re.split(r"\s{3,}", m.group(1).strip())[0].strip()
                    if v.lower() not in {"unknown", "n/a", "none", ""}:
                        return v
            return None

        awois_ids = sorted(
            set(
                re.findall(
                    r"AWOIS\s*(?:Database\s*)?(?:No\.?|Number|Record|#)?\s*[:#-]?\s*(\d{1,6})",
                    txt,
                    re.I,
                )
            )
        )
        m_ref = re.search(
            r"Background Information References\s*\n(.*?)(?:Vessel Risk Factors|Section 2:|$)",
            s1,
            re.S,
        )
        ref_txt = m_ref.group(1) if m_ref else ""
        domains = sorted(
            {
                d.lower()
                for d in re.findall(
                    r"(?:https?://)?(?:www\.)?([a-z0-9.-]+\.(?:com|org|net|gov|edu|mil|us|uk|ca))",
                    ref_txt,
                    re.I,
                )
            }
        )
        for d in domains:
            ref_domain_counts[d] += 1

        official_name = grab(["Official Name", "Name"]) or rec["index_label"]
        # Fix 'George' truncated line in george_macdonald.pdf by checking index_label
        if (
            canonical(official_name) != canonical(rec["index_label"])
            and canonical(rec["index_label"]) in pri_by_cname
        ):
            official_name = rec["index_label"]
        cname = canonical(official_name)
        cause_std, cause_kind = parse_rulet_cause(grab(["Cause of Sinking"]))
        yard_std, city_std = split_builder(grab(["Builder"]))
        rows.append(
            {
                "filename": fn,
                "sha256": rec["sha256"],
                "name": official_name,
                "cname": cname,
                "district": pri_by_cname.get(cname),
                "vessel_type": grab(["Vessel Type"]),
                "year_built": parse_rulet_year(grab(["Year Built"])),
                "year_built_raw": grab(["Year Built"]),
                "builder_raw": grab(["Builder"]),
                "shipyard": yard_std,
                "build_city": city_std,
                "owner": grab(["Owner at Loss"]),
                "gross_tonnage_raw": grab(["Gross Tonnage"]),
                "powered_by_raw": grab(["Powered by"]),
                "propulsion_type": parse_rulet_propulsion(grab(["Powered by"])),
                "origin_port": grab(["Port Departed"]),
                "destination_port": grab(["Destination Port"]),
                "date_lost_raw": grab(["Date Lost"]),
                "loss_year": parse_rulet_date_year(grab(["Date Lost"])),
                "cause_raw": grab(["Cause of Sinking"]),
                "cause_primary": cause_std,
                "cause_kind": cause_kind,
                "awois_ids": awois_ids,
                "reference_domains": domains,
            }
        )

    df_clean = pd.DataFrame(rows)
    excl_hits = Counter(
        tuple(r["prohibited_hits"])
        for r in screening["records"]
        if r["status"] == "excluded_prohibited_citation"
    )
    prov_summary = {
        "total_indexed_pdfs": screening["total_indexed_pdfs"],
        "retained_clean_pdfs": screening["retained_clean"],
        "deduplicated_2014_addenda_pdfs": sorted(SKIP_ADDENDA_PDFS),
        "unique_clean_2013_vessels": len(df_clean),
        "excluded_prohibited_pdfs": screening["excluded_prohibited_citation"],
        "excluded_hit_combinations": {
            "+".join(k): int(v) for k, v in excl_hits.most_common()
        },
        "clean_pdfs_with_explicit_awois_id": int(df_clean["awois_ids"].map(bool).sum()),
        "clean_pdfs_top_reference_domains": dict(ref_domain_counts.most_common(15)),
    }
    return df_clean, prov_summary


def evaluate_clean_rulet_awois_extraction(
    df_clean: pd.DataFrame, aw_lnk: pd.DataFrame, dev_hashes: set[str]
) -> dict:
    """Link clean 36 RULET PDFs to AWOIS and evaluate masked narrative-only extract()."""
    aw = aw_lnk.copy()
    aw["cname"] = aw["name"].map(canonical)
    aw_by_id = aw.set_index("source_id")

    matched_rows = []
    match_audit = {
        "clean_vessels_total": len(df_clean),
        "matched_by_explicit_awois_id": 0,
        "matched_by_univocal_cname_district": 0,
        "excluded_ambiguous_multi_awois_in_district": 0,
        "unmatched_not_in_awois_in_district": 0,
        "excluded_missing_narrative": 0,
        "excluded_dev_hash_leakage": 0,
        "excluded_prohibited_in_awois_narr": 0,
    }
    used_rids: set[str] = set()

    for r in df_clean.itertuples():
        # Tier 1: Explicit official AWOIS Database No. in the NOAA RULET PDF
        found_row = None
        method = None
        valid_ids = [aid for aid in r.awois_ids if aid in aw_by_id.index]
        if len(valid_ids) == 1:
            cand = aw_by_id.loc[valid_ids[0]]
            if isinstance(cand, pd.DataFrame):
                cand = cand.iloc[0]
            found_row = cand
            method = "explicit_awois_id"
        elif len(valid_ids) == 0:
            # Tier 2: Univocal 1-to-1 (cname, USCG District)
            cands = aw[aw["cname"] == r.cname]
            if r.district:
                cands = cands[
                    cands.apply(
                        lambda x: in_uscg_district(r.district, x["lat"], x["lon"]),
                        axis=1,
                    )
                ]
            if len(cands) == 1:
                found_row = cands.iloc[0]
                method = "univocal_cname_district"
            elif len(cands) > 1:
                match_audit["excluded_ambiguous_multi_awois_in_district"] += 1
                continue
            else:
                match_audit["unmatched_not_in_awois_in_district"] += 1
                continue
        else:
            match_audit["excluded_ambiguous_multi_awois_in_district"] += 1
            continue

        if found_row["rid"] in used_rids:
            match_audit["excluded_ambiguous_multi_awois_in_district"] += 1
            continue

        narr = found_row["narrative"]
        if pd.isna(narr) or not str(narr).strip():
            match_audit["excluded_missing_narrative"] += 1
            continue
        if text_key(str(narr)) in dev_hashes:
            match_audit["excluded_dev_hash_leakage"] += 1
            continue
        if PROHIBITED_RE.search(str(narr)):
            match_audit["excluded_prohibited_in_awois_narr"] += 1
            continue

        used_rids.add(found_row["rid"])
        if method == "explicit_awois_id":
            match_audit["matched_by_explicit_awois_id"] += 1
        else:
            match_audit["matched_by_univocal_cname_district"] += 1
        matched_rows.append(
            {
                "filename": r.filename,
                "rulet_name": r.name,
                "district": r.district,
                "match_method": method,
                "rid": found_row["rid"],
                "wreck_id": found_row["wreck_id"],
                "narrative": str(narr),
                "year_built": r.year_built,
                "cause_primary": r.cause_primary,
                "cause_kind": r.cause_kind,
                "propulsion_type": r.propulsion_type,
                "origin_port": norm_place(r.origin_port),
                "destination_port": norm_place(r.destination_port),
                "shipyard": r.shipyard,
                "build_city": r.build_city,
                "owner": norm_str(r.owner),
                "owner_relaxed": norm_company_relaxed(r.owner),
                "shipyard_relaxed": norm_company_relaxed(r.builder_raw),
            }
        )

    mdf = pd.DataFrame(matched_rows)
    match_audit["final_evaluated_n"] = len(mdf)
    if mdf.empty:
        return {"linkage": match_audit, "fields": {}}

    preds = pd.DataFrame([masked_extract(t) for t in mdf["narrative"]])

    fields_out = {}
    # 1. year_built
    yb_r = pd.to_numeric(mdf["year_built"], errors="coerce")
    yb_p = pd.to_numeric(preds["year_built"], errors="coerce")
    yb_it = pd.Series(
        [
            bool(re.search(rf"(?<!\d){int(y)}(?!\d)", t)) if pd.notna(y) else False
            for y, t in zip(yb_r, mdf["narrative"])
        ]
    )
    fields_out["year_built"] = score_binary_panel(
        yb_r.notna(), yb_p.notna(), yb_r.notna() & yb_p.notna() & (yb_r == yb_p), yb_it
    )

    # 2. cause_primary
    c_r = mdf["cause_primary"]
    c_p = preds["cause_primary"]
    fields_out["cause_primary"] = score_binary_panel(
        c_r.notna(), c_p.notna(), c_r.notna() & c_p.notna() & (c_r == c_p), None
    )
    fields_out["cause_primary"]["n_excluded_multi_or_ambig"] = int(c_r.isna().sum())

    # 3. propulsion_type
    pr_r = mdf["propulsion_type"]
    pr_p = preds["propulsion_type"]
    pr_cue_in_text = pd.Series(
        [
            bool(
                re.search(
                    r"\b(?:S/?S|M/?V|STEAM|DIESEL|MOTOR|TURBINE|TANKER)\b", t, re.I
                )
            )
            for t in mdf["narrative"]
        ]
    )
    fields_out["propulsion_type"] = score_binary_panel(
        pr_r.notna(),
        pr_p.notna(),
        pr_r.notna() & pr_p.notna() & (pr_r == pr_p),
        pr_cue_in_text,
    )

    # 4-8. origin_port, destination_port, build_city, shipyard, owner
    for col, pred_norm_fn in [
        ("origin_port", norm_place),
        ("destination_port", norm_place),
        ("build_city", norm_place),
        ("shipyard", norm_str),
        ("owner", norm_str),
    ]:
        r_s = mdf[col]
        p_s = preds[col].map(pred_norm_fn)
        it = (
            pd.Series([token_in_text(rv, t) for rv, t in zip(r_s, mdf["narrative"])])
            if col in ("origin_port", "destination_port", "build_city")
            else None
        )
        fields_out[col] = score_binary_panel(
            r_s.notna(), p_s.notna(), r_s.notna() & p_s.notna() & (r_s == p_s), it
        )

    # 9. ppw_risk_proxy (all clean RULET vessels are official NOAA Priority PPW = True)
    ppw_p = preds["ppw_risk_proxy"].notna()
    ref_all_true = pd.Series(True, index=mdf.index)
    # Count textual cues that exist inside AWOIS narratives but are missed by extract.py
    cues = {
        "mentions_tanker_in_text": int(
            mdf["narrative"].str.contains(r"\bTANKER\b", case=False, na=False).sum()
        ),
        "mentions_oil_or_fuel_in_text": int(
            mdf["narrative"]
            .str.contains(r"\b(?:OIL|FUEL|PETROL|CRUDE|BUNKER)\b", case=False, na=False)
            .sum()
        ),
        "mentions_gt_tonnage_in_text": int(
            mdf["narrative"]
            .str.contains(
                r"\b\d{3,6}\s*(?:GT|GRT|GROSS\s+TONS?)\b", case=False, na=False
            )
            .sum()
        ),
        "mentions_ss_or_mv_in_text": int(
            mdf["narrative"]
            .str.contains(r"\b(?:S/S|S\.S\.|M/V|M\.V\.)\b", case=False, na=False)
            .sum()
        ),
        "mentions_exploding_or_burning_in_text": int(
            mdf["narrative"]
            .str.contains(r"\b(?:EXPLODING|BURNING)\b", case=False, na=False)
            .sum()
        ),
        "pure_survey_boilerplate_le_60_chars": int(
            (mdf["narrative"].str.len() <= 60).sum()
        ),
    }
    fields_out["ppw_risk_proxy_masked_narrative_only"] = score_binary_panel(
        ref_all_true, ppw_p, ppw_p, None
    )

    return {
        "linkage": match_audit,
        "awois_narrative_cues_diagnostic": cues,
        "fields": fields_out,
    }


def evaluate_ppw_rulet(
    df_pri: pd.DataFrame,
    df_app: pd.DataFrame,
    df_clean: pd.DataFrame,
    lnk: pd.DataFrame,
    dev_hashes: set[str],
) -> dict:
    """Evaluate ppw_risk_proxy against NOAA RULET 2013 Priority (87) vs Appendix A (486).

    Strictly separates:
    - Clean-packet Priority (36 vessels, 0 prohibited citations in individual PDFs)
    - Excluded-packet Priority (51 vessels in 0-uboat master Table 3-7 whose separate
      online PDF cites uboat.net/wrecksite/wikipedia)
    - Appendix A Screened-Out (486 vessels) by removal rationale:
      structural_coal_powered, structural_non_ppw_other,
      post_sinking_physical_or_remediated, admin_out_of_scope_or_unlocated.
    Evaluates BOTH masked narrative-only extract() and full-record unmasked extract(r, reader=None).
    """
    clean_cnames = set(df_clean["cname"].dropna())
    clean_awois_map = {
        r.cname: r.awois_ids
        for r in df_clean.itertuples()
        if pd.notna(r.cname) and r.awois_ids
    }
    df_pri = df_pri.copy()
    df_pri["packet_provenance"] = df_pri["cname"].map(
        lambda c: (
            "clean_packet_36" if c in clean_cnames else "excluded_packet_51_master_only"
        )
    )

    lnk_all = lnk.copy()
    lnk_all["cname"] = lnk_all["name"].map(canonical)

    # Pre-compute extract(masked) and extract(unmasked) lazily on matched rows
    def run_ppw_modes(sub_df: pd.DataFrame) -> tuple[int, int, dict[str, int]]:
        n_masked = 0
        n_unmasked = 0
        unmasked_labels = Counter()
        for r in sub_df.itertuples():
            narr = "" if pd.isna(r.narrative) else str(r.narrative)
            pm = masked_extract(narr)["ppw_risk_proxy"]
            pu = extract(r, reader=None)["ppw_risk_proxy"]
            if pm is not None:
                n_masked += 1
            if pu is not None:
                n_unmasked += 1
                unmasked_labels[pu] += 1
        return n_masked, n_unmasked, dict(sorted(unmasked_labels.items()))

    def match_rulet_to_source(
        ref_df: pd.DataFrame, cat_df: pd.DataFrame, use_explicit_awois: bool
    ) -> tuple[pd.DataFrame, dict]:
        """Strict 1-to-1 matching by explicit AWOIS ID (clean only) or (cname, USCG District)."""
        cat_by_id = cat_df.set_index("source_id") if use_explicit_awois else None
        matched = []
        stats = {
            "n_ref_input": len(ref_df),
            "n_ref_with_numbered_district": 0,
            "matched_explicit_id": 0,
            "matched_1to1_in_district": 0,
            "excluded_ambiguous_multi_in_district": 0,
            "unmatched_in_district": 0,
            "excluded_cat_prohib_narr": 0,
            "excluded_dev_hash_overlap": 0,
        }
        seen_rids: set[str] = set()
        for r in ref_df.itertuples():
            dist = str(r.district)
            if dist not in {"1", "5", "7", "8", "9", "11", "13", "14", "17"}:
                continue
            stats["n_ref_with_numbered_district"] += 1
            cand_row = None
            how = None
            if (
                use_explicit_awois
                and r.cname in clean_awois_map
                and cat_by_id is not None
            ):
                vids = [
                    aid for aid in clean_awois_map[r.cname] if aid in cat_by_id.index
                ]
                if len(vids) == 1:
                    c0 = cat_by_id.loc[vids[0]]
                    cand_row = c0.iloc[0] if isinstance(c0, pd.DataFrame) else c0
                    how = "explicit_awois_id"
            if cand_row is None:
                cands = cat_df[cat_df["cname"] == r.cname]
                if len(cands):
                    cands = cands[
                        cands.apply(
                            lambda x: in_uscg_district(dist, x["lat"], x["lon"]), axis=1
                        )
                    ]
                if len(cands) == 1:
                    cand_row = cands.iloc[0]
                    how = "1to1_cname_district"
                elif len(cands) > 1:
                    stats["excluded_ambiguous_multi_in_district"] += 1
                    continue
                else:
                    stats["unmatched_in_district"] += 1
                    continue

            if cand_row["rid"] in seen_rids:
                stats["excluded_ambiguous_multi_in_district"] += 1
                continue
            narr = "" if pd.isna(cand_row["narrative"]) else str(cand_row["narrative"])
            if narr and PROHIBITED_RE.search(narr):
                stats["excluded_cat_prohib_narr"] += 1
                continue
            if narr and text_key(narr) in dev_hashes:
                stats["excluded_dev_hash_overlap"] += 1
                continue

            seen_rids.add(cand_row["rid"])
            if how == "explicit_awois_id":
                stats["matched_explicit_id"] += 1
            else:
                stats["matched_1to1_in_district"] += 1
            rec = cand_row.to_dict()
            rec["rulet_name"] = r.name
            rec["rulet_district"] = dist
            rec["match_how"] = how
            if hasattr(r, "packet_provenance"):
                rec["stratum"] = r.packet_provenance
            elif hasattr(r, "removal_category"):
                rec["stratum"] = r.removal_category
            else:
                rec["stratum"] = "unknown"
            matched.append(rec)

        out_df = pd.DataFrame(matched)
        stats["final_matched_n"] = len(out_df)
        return out_df, stats

    results = {}
    for src in ("AWOIS", "UKHO"):
        cat = lnk_all[lnk_all["source"] == src]
        use_id = src == "AWOIS"

        # 1) Clean-packet Priority (36)
        pri_clean_ref = df_pri[df_pri["packet_provenance"] == "clean_packet_36"]
        m_pri_clean, st_pri_clean = match_rulet_to_source(pri_clean_ref, cat, use_id)
        nm_pc, nu_pc, lbl_pc = run_ppw_modes(m_pri_clean)

        # 2) Master Table 3-7 all 87 Priority (broken down by clean_packet_36 vs excluded_packet_51)
        m_pri_all, st_pri_all = match_rulet_to_source(df_pri, cat, use_id)
        nm_pa, nu_pa, lbl_pa = run_ppw_modes(m_pri_all)
        by_prov = {}
        if len(m_pri_all):
            for strat, grp in m_pri_all.groupby("stratum"):
                nm_g, nu_g, lbl_g = run_ppw_modes(grp)
                by_prov[strat] = {
                    "n_matched": len(grp),
                    "masked_flagged": nm_g,
                    "masked_recall": ratio(nm_g, len(grp)),
                    "unmasked_flagged": nu_g,
                    "unmasked_recall": ratio(nu_g, len(grp)),
                    "unmasked_label_counts": lbl_g,
                }

        # 3) Appendix A Screened-Out (486, numbered USCG districts)
        m_app, st_app = match_rulet_to_source(df_app, cat, False)
        nm_ap, nu_ap, lbl_ap = run_ppw_modes(m_app)
        by_cat = {}
        if len(m_app):
            for cat_lbl, grp in m_app.groupby("stratum"):
                nm_g, nu_g, lbl_g = run_ppw_modes(grp)
                by_cat[cat_lbl] = {
                    "n_matched": len(grp),
                    "masked_flagged": nm_g,
                    "masked_fpr": ratio(nm_g, len(grp)),
                    "unmasked_flagged": nu_g,
                    "unmasked_fpr": ratio(nu_g, len(grp)),
                    "unmasked_label_counts": lbl_g,
                }

        # 4) Entity-level (wreck_id cluster) check for matched AWOIS Priority & Appendix A:
        # Does linking to UKHO/other sources inside linked.parquet rescue any PPW flags?
        cluster_check = {}
        if src == "AWOIS":
            for lbl_c, m_df in [
                ("priority_clean_36", m_pri_clean),
                ("priority_master_87", m_pri_all),
                ("appendix_a_486", m_app),
            ]:
                if m_df.empty:
                    cluster_check[lbl_c] = {
                        "n_entities": 0,
                        "cluster_unmasked_flagged": 0,
                    }
                    continue
                wids = set(m_df["wreck_id"])
                cl_rows = lnk_all[lnk_all["wreck_id"].isin(wids)]
                flagged_wids = set()
                for cr in cl_rows.itertuples():
                    if extract(cr, reader=None)["ppw_risk_proxy"] is not None:
                        flagged_wids.add(cr.wreck_id)
                cluster_check[lbl_c] = {
                    "n_entities": len(wids),
                    "n_multi_record_entities": int(
                        (cl_rows.groupby("wreck_id").size() > 1).sum()
                    ),
                    "cluster_unmasked_flagged": len(flagged_wids),
                    "cluster_unmasked_rate": ratio(len(flagged_wids), len(wids)),
                }

        results[src] = {
            "priority_clean_36_only": {
                "linkage": st_pri_clean,
                "masked_flagged": nm_pc,
                "masked_recall": ratio(nm_pc, len(m_pri_clean)),
                "unmasked_flagged": nu_pc,
                "unmasked_recall": ratio(nu_pc, len(m_pri_clean)),
                "unmasked_label_counts": lbl_pc,
            },
            "priority_master_87_stratified": {
                "linkage": st_pri_all,
                "masked_flagged": nm_pa,
                "masked_recall": ratio(nm_pa, len(m_pri_all)),
                "unmasked_flagged": nu_pa,
                "unmasked_recall": ratio(nu_pa, len(m_pri_all)),
                "unmasked_label_counts": lbl_pa,
                "by_packet_provenance": by_prov,
            },
            "appendix_a_screened_out": {
                "linkage": st_app,
                "masked_flagged": nm_ap,
                "masked_fpr": ratio(nm_ap, len(m_app)),
                "unmasked_flagged": nu_ap,
                "unmasked_fpr": ratio(nu_ap, len(m_app)),
                "unmasked_label_counts": lbl_ap,
                "by_removal_category": by_cat,
            },
            "entity_cluster_rescue_check": cluster_check,
        }

    # Global AWOIS & UKHO catalog-wide PPW base-rate diagnostic (no external labels)
    awois_cat = lnk_all[lnk_all["source"] == "AWOIS"]
    ukho_cat = lnk_all[lnk_all["source"] == "UKHO"]
    base_rates = {
        "AWOIS_admitted_n": len(awois_cat),
        "AWOIS_admitted_structured_nonnull": {
            c: int(awois_cat[c].notna().sum())
            for c in ("ship_type", "cargo", "tonnage", "tonnage_type", "year_sunk")
        },
        "UKHO_admitted_n": len(ukho_cat),
        "UKHO_admitted_structured_nonnull": {
            c: int(ukho_cat[c].notna().sum())
            for c in ("ship_type", "cargo", "tonnage", "tonnage_type", "year_sunk")
        },
    }
    return {"by_source": results, "catalog_structural_base_rates": base_rates}


def run_rulet_evaluation() -> dict:
    raw_shas = verify_existing_raws()
    input_shas = {
        str(RULET_MASTER_PDF): raw_shas[RULET_MASTER_PDF.name],
        str(RULET_INDEX_HTML): raw_shas[RULET_INDEX_HTML.name],
        str(SCREENING_RECEIPT): sha256_file(SCREENING_RECEIPT),
        str(CLEAN_SHA_FILE): sha256_file(CLEAN_SHA_FILE),
        str(LNK_PATH): sha256_file(LNK_PATH),
        str(OBS_PATH): sha256_file(OBS_PATH),
        str(DEV_HASHES_PATH): sha256_file(DEV_HASHES_PATH),
    }
    dev_hashes = set(DEV_HASHES_PATH.read_text(encoding="utf-8").splitlines())

    df_pri, df_app, master_meta = parse_master_pdf()
    df_clean, prov_summary = parse_clean_rulet_pdfs(df_pri)

    cols = [
        "rid",
        "wreck_id",
        "source",
        "source_id",
        "name",
        "lat",
        "lon",
        "year_sunk",
        "ship_type",
        "cargo",
        "tonnage",
        "tonnage_type",
        "narrative",
    ]
    lnk = pd.read_parquet(LNK_PATH, columns=cols)
    aw_lnk = lnk[lnk["source"] == "AWOIS"]

    awois_ext = evaluate_clean_rulet_awois_extraction(df_clean, aw_lnk, dev_hashes)
    ppw_eval = evaluate_ppw_rulet(df_pri, df_app, df_clean, lnk, dev_hashes)

    return {
        "inputs_sha256": input_shas,
        "master_report_audit": master_meta,
        "individual_pdf_provenance_audit": prov_summary,
        "clean_rulet_awois_masked_extraction": awois_ext,
        "ppw_evaluation": ppw_eval,
    }


if __name__ == "__main__":
    res = run_rulet_evaluation()
    print(json.dumps(res, indent=2, ensure_ascii=False))
