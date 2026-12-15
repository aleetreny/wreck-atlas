"""External documentary evaluation of masked pipeline.extract.extract() against
Auckland War Memorial Museum / John A. Ross WWII Merchant Navy dataset (Zenodo 3496241).

Strict design invariants:
- Read-only access to data/interim/observations.parquet, data/interim/linked.parquet,
  and data/raw/gold_search/zenodo_3496241_*.
- Linkage uses ONLY univocal (canonical_name, exact_loss_date) without touching ANY
  evaluated target field.
- Evaluates pipeline.extract.extract() masking ALL non-narrative fields to None
  (year_sunk=None, ship_type=None, cargo=None, tonnage=None, tonnage_type=None)
  with reader=None (no structured hints, no regional_fields, no LLM).
- Explicitly audits and separates:
  (a) provenance hygiene (uboat.net/uboatwaffe/wikipedia/wrecksite/gmwd + stylistic cohort),
  (b) non-loss records (Destroyed != 'Yes'),
  (c) ambiguity / multiplicity / doubles / triples / quadruples,
  (d) leakage (pipeline/tests/development_hashes.txt & validation packet overlap),
  (e) documentary references vs text-presence (in_text vs not_in_text).
- Emits ONLY aggregated outputs (zero coordinates/locations).
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from pipeline.extract import FIELDS, extract
from pipeline.historical_check.acquire_rulet import (
    AUCKLAND_RECORD,
    AUCKLAND_XLSX,
    PROHIBITED_RE,
    sha256_file,
    verify_existing_raws,
)
from pipeline.link import canonical
from pipeline.llm import key as text_key

OBS_PATH = Path("data/interim/observations.parquet")
LNK_PATH = Path("data/interim/linked.parquet")
DEV_HASHES_PATH = Path("pipeline/tests/development_hashes.txt")
VAL_NARR_PATH = Path("data/interim/validation/narratives.jsonl")

UBOAT_STYLE_RE = re.compile(
    r"\bAt \d{2}[.:]\d{2} hours on \d{1,2} [A-Z][a-z]+, 19\d\d", re.I
)
ID_QUAL_RE = re.compile(
    r"POSSIB|MAYBE|UNCONFIRMED|DOUBTFUL|PROBAB|UNKNOWN|UNIDENTIFIED|PART OF|SECTION[)]|[?]",
    re.I,
)
SECTION_RE = re.compile(r"BOW|STERN|FORE|AFTER|PART OF|SECTION", re.I)

# Pre-registered unambiguous single-cause mapping from Auckland 'Destroyed damaged by'
# to pipeline.extract.CAUSES keys. Platform-only labels (Submarine, E Boat, Warship,
# Raider), generic Accident/Unknown, and multi-cause pipe/aerial-torpedo entries are
# strictly excluded from the single-cause denominator and audited separately.
AUCKLAND_CAUSE_MAP = {
    "torpedo": "torpedo",
    "torpedoes": "torpedo",
    "mine": "mine",
    "magnetic mine": "mine",
    "limpet mine": "mine",
    "parachute mine": "mine",
    "bomb": "air_attack",
    "aircraft": "air_attack",
    "flying bomb": "air_attack",
    "shelling": "gunfire",
    "shore batteries": "gunfire",
    "collision": "collision",
    "scuttled": "scuttled",
    "fire": "fire",
    "explosion": "explosion",
    "capsized": "capsized",
}

PLATFORM_ONLY_CAUSES = {
    "submarine",
    "e boat",
    "german warship",
    "german raider",
    "japanese warship",
    "british warship",
    "destroyer",
    "midget submarine",
}

ROLE_WORDS = (
    r"(?:crew|crew\s+members?|gunners?|men|man|officers?|passengers?|boys?|hands|"
    r"seamen|sailors?|ratings?|naval\s+ratings?|pilots?|raaf\s+personn[ae]l|"
    r"ramc|army|soldiers?|troops?|stewards?|apprentices?|nurses?|doctors?|"
    r"patients?|signallers?|radio\s+operators?|engineers?|firemen|"
    r"dems\s+gunners?|dems|dbs|missing)"
)

LEGAL_SUFFIX_RE = re.compile(
    r"\b(?:THE|LTD|LIMITED|CO|COMPANY|CORP|CORPORATION|INC|INCORPORATED|"
    r"SHIPBUILDING|SHIPBUILDERS?|SHIP\s+BUILDING|S\s*B|SB|YARD|WORKS|"
    r"DRY\s*DOCK|ENGINEERING|ENG|LINE|LINES|STEAMSHIP|SS|S\s*S|NAVIGATION|NAV|"
    r"SHIPPING|TRANSPORT|AND|SONS?|BROS?|BROTHERS)\b"
)


def parse_auckland_date(val) -> tuple[str | None, int | None, str]:
    """Parse Auckland 'Date Destroyed' conservatively without guessing missing day."""
    if pd.isna(val):
        return None, None, "missing"
    if isinstance(val, (datetime, pd.Timestamp)):
        return val.strftime("%Y-%m-%d"), int(val.year), "datetime"
    s = str(val).strip()
    approx = bool(re.search(r"approx|<>", s, re.I))
    s_clean = re.sub(r"<>|approx\.?", "", s, flags=re.I).strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s_clean)
    if m:
        d, mo, y = map(int, m.groups())
        try:
            return (
                datetime(y, mo, d).strftime("%Y-%m-%d"),
                y,
                ("approx_dmy" if approx else "dmy"),
            )
        except ValueError:
            return None, y, "invalid_calendar_date"
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            dt = datetime.strptime(s_clean, fmt)
            return (
                dt.strftime("%Y-%m-%d"),
                int(dt.year),
                ("approx_text" if approx else "text_date"),
            )
        except ValueError:
            pass
    m = re.fullmatch(r"(19\d{2})", s_clean)
    if m:
        return None, int(m.group(1)), "year_only"
    m = re.fullmatch(r"([A-Za-z]{3})-(\d{2})", s_clean)
    if m:
        return None, 1900 + int(m.group(2)), "month_year_only"
    return None, None, "unparsed_or_typo"


def parse_ukho_date(val) -> str | None:
    if pd.isna(val):
        return None
    s = str(val).strip()
    if len(s) == 8 and s.isdigit():
        try:
            return datetime(int(s[:4]), int(s[4:6]), int(s[6:8])).strftime("%Y-%m-%d")
        except ValueError:
            return None
    return None


def norm_str(val) -> str | None:
    if val is None or pd.isna(val):
        return None
    s = (
        unicodedata.normalize("NFKD", str(val))
        .encode("ascii", "ignore")
        .decode()
        .upper()
    )
    s = s.replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9]+", " ", s).strip()
    return s or None


def norm_place(val) -> str | None:
    if val is None or pd.isna(val):
        return None
    s = str(val).split(",")[0].strip()
    return norm_str(s)


def norm_company_relaxed(val) -> str | None:
    base = norm_str(val)
    if not base:
        return None
    # Strip trailing city if present after comma in raw text
    head = norm_str(str(val).split(",")[0]) if "," in str(val) else base
    stripped = " ".join(LEGAL_SUFFIX_RE.sub(" ", head or base).split())
    return stripped or base


def norm_attacker(val) -> tuple[str | None, str]:
    if val is None or pd.isna(val):
        return None, "missing"
    s = str(val).strip().upper()
    if not s:
        return None, "missing"
    if "|" in s:
        return None, "multi_attacker"
    m_u = re.fullmatch(r"(U[BC]?)[- ]?0*(\d+)", s)
    if m_u:
        return f"{m_u.group(1)}{m_u.group(2)}", "uboat"
    n = norm_str(s)
    if not n:
        return None, "missing"
    return n, "non_uboat"


def parse_lives_strict(row: pd.Series) -> tuple[int | None, str]:
    """Conservative parser for Auckland 'Killed' / 'Survivors' without guessing."""
    k = row["Killed"]
    surv = row["Survivors"]
    if pd.notna(row["Date of Attack"]) and "|" in str(row["Date of Attack"]):
        return None, "excluded_multi_attack"
    if pd.isna(k):
        if pd.notna(surv) and re.fullmatch(r"all\.?", str(surv).strip(), re.I):
            return 0, "zero_all_survived"
        return None, "missing"
    s = str(k).strip()
    if re.search(
        r"\||approx|about|\?|/|or\b|hospital|later|died of|unknown|possibly|probably|"
        r"some|several|\d+\s*-\s*\d+",
        s,
        re.I,
    ):
        return None, "excluded_ambiguous_text"
    if s.isdigit():
        return int(s), "exact_int"
    if s.lower() == "all":
        return None, "excluded_all_unsummed"
    parts = [
        p.strip(" .")
        for p in re.split(r"\s*(?:,|&|\+|\band\b|\bplus\b)\s*", s, flags=re.I)
        if p.strip(" .")
    ]
    if not parts:
        return None, "missing"
    total = 0
    has_master = False
    for p in parts:
        if re.fullmatch(r"(?:the\s+)?(?:master|captain)", p, re.I):
            total += 1
            has_master = True
        else:
            m = re.fullmatch(r"(\d+)\s+" + ROLE_WORDS, p, re.I)
            if m:
                total += int(m.group(1))
            elif p.isdigit():
                total += int(p)
            else:
                return None, "excluded_unparsed_clause"
    return total, ("sum_with_master" if has_master else "sum_numeric")


def masked_extract(narrative: str) -> dict:
    """Invoke pipeline.extract.extract() strictly masking everything except narrative."""
    stub = SimpleNamespace(
        narrative=narrative,
        year_sunk=None,
        ship_type=None,
        cargo=None,
        tonnage=None,
        tonnage_type=None,
    )
    assert stub.year_sunk is None
    assert stub.ship_type is None
    assert stub.cargo is None
    assert stub.tonnage is None
    assert stub.tonnage_type is None
    out = extract(stub, reader=None)
    assert out["crosscheck"] is None
    return out


def ratio(num: int, den: int) -> float | None:
    return round(num / den, 6) if den else None


def score_binary_panel(
    ref_valid: pd.Series,
    pred_valid: pd.Series,
    agree: pd.Series,
    in_text: pd.Series | None = None,
) -> dict:
    """Compute support, abstentions, conditional agreement, documentary recovery, and text split."""
    n_ref = int(ref_valid.sum())
    pred_on_ref = ref_valid & pred_valid
    n_pred = int(pred_on_ref.sum())
    n_abstain = n_ref - n_pred
    n_agree = int((pred_on_ref & agree).sum())
    n_mismatch = n_pred - n_agree
    n_pred_missing_ref = int((~ref_valid & pred_valid).sum())
    res = {
        "n_ref": n_ref,
        "n_pred_on_ref": n_pred,
        "n_abstain_on_ref": n_abstain,
        "abstain_rate": ratio(n_abstain, n_ref),
        "n_agree": n_agree,
        "n_mismatch": n_mismatch,
        "cond_agreement": ratio(n_agree, n_pred),
        "doc_recovery": ratio(n_agree, n_ref),
        "doc_f1_caution_not_span": ratio(2 * n_agree, n_ref + n_pred),
        "n_pred_on_missing_or_excluded_ref": n_pred_missing_ref,
    }
    if in_text is not None:
        it_ref = ref_valid & in_text
        nit_ref = ref_valid & ~in_text
        for tag, mask in [("in_text", it_ref), ("not_in_text", nit_ref)]:
            nr = int(mask.sum())
            np_ = int((mask & pred_valid).sum())
            na_ = int((mask & pred_valid & agree).sum())
            res[tag] = {
                "n_ref": nr,
                "n_pred": np_,
                "n_abstain": nr - np_,
                "n_agree": na_,
                "n_mismatch": np_ - na_,
                "cond_agreement": ratio(na_, np_),
                "recovery": ratio(na_, nr),
            }
    return res


def token_in_text(token: str | None, narrative: str) -> bool:
    if (
        token is None
        or pd.isna(token)
        or not token
        or not narrative
        or pd.isna(narrative)
    ):
        return False
    norm_narr = norm_str(narrative) or ""
    return bool(re.search(r"(?<!\w)" + re.escape(str(token)) + r"(?!\w)", norm_narr))


def uboat_in_text(token: str | None, narrative: str) -> bool:
    if (
        token is None
        or pd.isna(token)
        or not token
        or not narrative
        or pd.isna(narrative)
    ):
        return False
    m = re.fullmatch(r"(U[BC]?)(\d+)", str(token))
    if m:
        pat = rf"(?<!\w){m.group(1)}[- ]?0*{m.group(2)}(?!\d)"
        return bool(re.search(pat, str(narrative), re.I))
    return token_in_text(token, narrative)


def lives_in_text(val: int | None, narrative: str) -> bool:
    if val is None or not narrative:
        return False
    t = narrative.upper()
    if val == 0:
        return bool(
            re.search(
                r"\b(?:NO (?:LOSS OF LIFE|LIVES LOST|CASUALTIES)|"
                r"ALL (?:HANDS |CREW )?(?:SAVED|SURVIVED|RESCUED)|ZERO\b)",
                t,
            )
        )
    words = {
        1: "ONE",
        2: "TWO",
        3: "THREE",
        4: "FOUR",
        5: "FIVE",
        6: "SIX",
        7: "SEVEN",
        8: "EIGHT",
        9: "NINE",
        10: "TEN",
        11: "ELEVEN",
        12: "TWELVE",
        13: "THIRTEEN",
        14: "FOURTEEN",
        15: "FIFTEEN",
        16: "SIXTEEN",
        17: "SEVENTEEN",
        18: "EIGHTEEN",
        19: "NINETEEN",
        20: "TWENTY",
    }
    pats = [rf"(?<!\d){val}(?!\d)"]
    if val in words:
        pats.append(rf"\b{words[val]}\b")
    return bool(re.search("|".join(pats), t))


def evaluate_cohort(df: pd.DataFrame, cohort_name: str) -> dict:
    """Run masked extract() on every narrative in df and compute full field metrics."""
    df = df.reset_index(drop=True)
    preds = pd.DataFrame([masked_extract(t) for t in df["narrative"]])
    n_total = len(df)
    out: dict = {
        "cohort": cohort_name,
        "n_records": n_total,
        "n_unique_narratives": int(df["narrative"].nunique()),
        "median_narrative_chars": int(df["narrative"].str.len().median())
        if n_total
        else 0,
        "fields": {},
    }

    # 1. year_built
    yb_ref = pd.to_numeric(df["Year Built"], errors="coerce")
    yb_pred = pd.to_numeric(preds["year_built"], errors="coerce")
    yb_valid = yb_ref.notna() & yb_ref.between(1800, 1946)
    yb_agree = yb_valid & yb_pred.notna() & (yb_ref == yb_pred)
    yb_in_text = pd.Series(
        [
            bool(re.search(rf"(?<!\d){int(y)}(?!\d)", t)) if pd.notna(y) else False
            for y, t in zip(yb_ref, df["narrative"])
        ]
    )
    yb_metrics = score_binary_panel(yb_valid, yb_pred.notna(), yb_agree, yb_in_text)
    both_yb = yb_valid & yb_pred.notna()
    off1 = int((both_yb & ((yb_ref - yb_pred).abs() == 1)).sum())
    gt1 = int((both_yb & ((yb_ref - yb_pred).abs() > 1)).sum())
    pred_in_built_span = int(
        sum(
            bool(re.search(rf"\bBUILT\b[^.;]{{0,85}}\b{int(p)}\b", t, re.I))
            for p, t, m_err in zip(yb_pred, df["narrative"], both_yb & ~yb_agree)
            if m_err and pd.notna(p)
        )
    )
    yb_metrics["diagnostics"] = {
        "n_ref_raw_nonnull": int(df["Year Built"].notna().sum()),
        "n_off_by_1_year": off1,
        "n_diff_gt_1_year": gt1,
        "n_mismatches_where_pred_is_verbatim_in_UKHO_BUILT_clause": pred_in_built_span,
    }
    out["fields"]["year_built"] = yb_metrics

    # 2. cause_primary
    raw_cause = df["Destroyed damaged by"].map(
        lambda x: str(x).strip().lower() if pd.notna(x) else None
    )
    c_ref = raw_cause.map(lambda x: AUCKLAND_CAUSE_MAP.get(x) if x else None)
    c_pred = preds["cause_primary"]
    c_sec = preds["cause_secondary"]
    c_valid = c_ref.notna()
    c_agree = c_valid & c_pred.notna() & (c_ref == c_pred)
    c_either = c_valid & ((c_pred == c_ref) | (c_sec == c_ref))
    c_metrics = score_binary_panel(c_valid, c_pred.notna(), c_agree, in_text=None)

    excl_reasons = Counter()
    for rc in raw_cause[~c_valid]:
        if pd.isna(rc) or not rc:
            excl_reasons["missing"] += 1
        elif "|" in str(rc) or rc == "air launched torpedo":
            excl_reasons["multi_cause_or_air_torpedo"] += 1
        elif rc in PLATFORM_ONLY_CAUSES:
            excl_reasons["platform_only_ambiguous"] += 1
        elif "unknown" in rc:
            excl_reasons["unknown"] += 1
        elif rc == "accident":
            excl_reasons["generic_accident"] += 1
        else:
            excl_reasons["other_ambiguous"] += 1

    # Confusion counts on mismatches
    mismatch_pairs = Counter(
        f"{r}->{p}"
        for r, p, m_err in zip(c_ref, c_pred, c_valid & c_pred.notna() & ~c_agree)
        if m_err
    )
    # Check how many mismatches are rescued by cause_secondary
    rescued_by_sec = int((c_valid & c_pred.notna() & ~c_agree & (c_sec == c_ref)).sum())
    # Per-class conditional agreement & recovery
    per_class = {}
    for cls in sorted(c_ref.dropna().unique()):
        m_cls = c_ref == cls
        np_ = int((m_cls & c_pred.notna()).sum())
        na_ = int((m_cls & c_agree).sum())
        per_class[cls] = {
            "n_ref": int(m_cls.sum()),
            "n_pred": np_,
            "n_agree": na_,
            "cond_agreement": ratio(na_, np_),
            "doc_recovery": ratio(na_, int(m_cls.sum())),
        }
    # Platform-only descriptive breakdown (e.g. Submarine -> torpedo/gunfire/mine)
    plat_mask = raw_cause.isin(PLATFORM_ONLY_CAUSES)
    plat_dist = {
        plat: Counter(c_pred[raw_cause == plat].fillna("abstain")).most_common(6)
        for plat in sorted(raw_cause[plat_mask].unique())
    }
    c_metrics["diagnostics"] = {
        "n_ref_raw_nonnull": int(df["Destroyed damaged by"].notna().sum()),
        "excluded_from_strict_denominator": dict(sorted(excl_reasons.items())),
        "n_mismatches_matched_by_cause_secondary": rescued_by_sec,
        "cond_agreement_primary_or_secondary": ratio(
            int((c_valid & c_pred.notna() & c_either).sum()),
            int((c_valid & c_pred.notna()).sum()),
        ),
        "mismatch_pairs_ref_to_pred": dict(mismatch_pairs.most_common(15)),
        "per_class": per_class,
        "excluded_platform_only_pred_distribution": plat_dist,
    }
    out["fields"]["cause_primary"] = c_metrics

    # 3. origin_port (stratified: single_dep unambiguous primary vs multi_dep diagnostic)
    multi_atk = df["Date of Attack"].astype(str).str.contains(r"\|", na=False)
    single_dep = (
        df["Departure ports 1"].notna() & df["Departure ports 2"].isna() & ~multi_atk
    )
    multi_dep = (
        df["Departure ports 1"].notna() & df["Departure ports 2"].notna() & ~multi_atk
    )

    op_ref = df["Departure ports 1"].where(single_dep).map(norm_place)
    op_pred = preds["origin_port"].map(norm_place)
    dest_pred = preds["destination_port"].map(norm_place)
    op_valid = op_ref.notna()
    op_agree = op_valid & op_pred.notna() & (op_ref == op_pred)
    op_in_text = pd.Series(
        [token_in_text(r, t) for r, t in zip(op_ref, df["narrative"])]
    )
    op_metrics = score_binary_panel(op_valid, op_pred.notna(), op_agree, op_in_text)

    # Error taxonomy on single_dep mismatches
    op_err_mask = op_valid & op_pred.notna() & ~op_agree
    and_swallow = int(
        sum(
            bool(p and " AND " in p and r and r in p.split(" AND "))
            for r, p, e in zip(op_ref, op_pred, op_err_mask)
            if e
        )
    )
    prefix_suffix = int(
        sum(
            bool(p and r and p.startswith(r + " ") and " AND " not in p)
            for r, p, e in zip(op_ref, op_pred, op_err_mask)
            if e
        )
    )
    reversed_to_dest = int(
        sum(
            bool(r and d and r == d)
            for r, d, e in zip(op_ref, dest_pred, op_err_mask)
            if e
        )
    )
    # Multi-dep diagnostic
    md_df = df[multi_dep]
    md_pred = op_pred[multi_dep]
    md_both = md_pred.notna()
    md_dp1 = md_df["Departure ports 1"].map(norm_place)
    md_dplast = md_df["Departure ports ALL"].map(
        lambda x: norm_place(str(x).split("|")[-1]) if pd.notna(x) else None
    )
    md_all_sets = md_df["Departure ports ALL"].map(
        lambda x: (
            {norm_place(p) for p in str(x).split("|") if norm_place(p)}
            if pd.notna(x)
            else set()
        )
    )
    md_n_pred = int(md_both.sum())
    op_metrics["diagnostics"] = {
        "n_ref_raw_nonnull": int(df["Departure ports 1"].notna().sum()),
        "n_excluded_multi_dep_ports": int(multi_dep.sum()),
        "n_excluded_multi_attack": int(
            (df["Departure ports 1"].notna() & multi_atk).sum()
        ),
        "single_dep_mismatch_and_swallow_bug": and_swallow,
        "single_dep_mismatch_trailing_qualifier": prefix_suffix,
        "single_dep_mismatch_equals_extracted_destination": reversed_to_dest,
        "multi_dep_diagnostic": {
            "n_ref": int(multi_dep.sum()),
            "n_pred": md_n_pred,
            "match_dp1": int((md_both & (md_pred == md_dp1)).sum()),
            "match_dp_last": int((md_both & (md_pred == md_dplast)).sum()),
            "match_any_in_dp_all": int(
                sum(p in s for p, s, b in zip(md_pred, md_all_sets, md_both) if b)
            ),
            "cond_agree_dp1": ratio(
                int((md_both & (md_pred == md_dp1)).sum()), md_n_pred
            ),
            "cond_agree_dp_last": ratio(
                int((md_both & (md_pred == md_dplast)).sum()), md_n_pred
            ),
            "cond_agree_any_in_dp_all": ratio(
                int(sum(p in s for p, s, b in zip(md_pred, md_all_sets, md_both) if b)),
                md_n_pred,
            ),
        },
    }
    out["fields"]["origin_port"] = op_metrics

    # 4. build_city
    bc_ref = df["Place Built"].map(norm_place)
    bc_pred = preds["build_city"].map(norm_place)
    bc_valid = bc_ref.notna()
    bc_agree = bc_valid & bc_pred.notna() & (bc_ref == bc_pred)
    bc_in_text = pd.Series(
        [token_in_text(r, t) for r, t in zip(bc_ref, df["narrative"])]
    )
    bc_metrics = score_binary_panel(bc_valid, bc_pred.notna(), bc_agree, bc_in_text)
    bc_err = bc_valid & bc_pred.notna() & ~bc_agree
    bc_bleed = int(
        sum(
            bool(
                p
                and re.search(
                    r"\b(?:WITH|ENGINE|FLEET|SHIP|TONS|PASSAGE|BOILER|TURBINE|SUNK|FOR)\b",
                    p,
                )
            )
            for p, e in zip(bc_pred, bc_err)
            if e
        )
    )
    bc_metrics["diagnostics"] = {
        "n_ref_raw_nonnull": int(df["Place Built"].notna().sum()),
        "n_mismatches_non_place_regex_bleed": bc_bleed,
    }
    out["fields"]["build_city"] = bc_metrics

    # 5. attacking_vessel
    atk_parsed = df["Attacker name"].map(norm_attacker)
    atk_ref = pd.Series([x[0] for x in atk_parsed])
    atk_kind = pd.Series([x[1] for x in atk_parsed])
    atk_pred = preds["attacking_vessel"].map(lambda x: norm_attacker(x)[0])
    atk_valid = atk_ref.notna()
    atk_agree = atk_valid & atk_pred.notna() & (atk_ref == atk_pred)
    atk_in_text = pd.Series(
        [uboat_in_text(r, t) for r, t in zip(atk_ref, df["narrative"])]
    )
    atk_metrics = score_binary_panel(
        atk_valid, atk_pred.notna(), atk_agree, atk_in_text
    )
    # Also stratify U-boat subset (since extract.ATTACK only recognizes U/UB/UC/HMS/USS)
    ub_valid = atk_kind == "uboat"
    ub_metrics = score_binary_panel(
        ub_valid,
        atk_pred.notna(),
        ub_valid & atk_pred.notna() & (atk_ref == atk_pred),
        atk_in_text,
    )
    atk_metrics["diagnostics"] = {
        "n_ref_raw_nonnull": int(df["Attacker name"].notna().sum()),
        "attacker_kinds": dict(sorted(Counter(atk_kind).items())),
        "uboat_only_subset": ub_metrics,
        "n_mismatches_where_pred_uboat_is_in_text": int(
            sum(
                uboat_in_text(p, t)
                for p, t, e in zip(
                    atk_pred, df["narrative"], atk_valid & atk_pred.notna() & ~atk_agree
                )
                if e
            )
        ),
    }
    out["fields"]["attacking_vessel"] = atk_metrics

    # 6. lives_lost
    ll_parsed = [parse_lives_strict(r) for _, r in df.iterrows()]
    ll_ref = pd.Series([x[0] for x in ll_parsed], dtype="Float64")
    ll_kind = pd.Series([x[1] for x in ll_parsed])
    ll_pred = pd.to_numeric(preds["lives_lost"], errors="coerce")
    ll_valid = ll_ref.notna()
    ll_agree = ll_valid & ll_pred.notna() & (ll_ref == ll_pred)
    ll_in_text = pd.Series(
        [
            lives_in_text(int(r), t) if pd.notna(r) else False
            for r, t in zip(ll_ref, df["narrative"])
        ]
    )
    ll_metrics = score_binary_panel(ll_valid, ll_pred.notna(), ll_agree, ll_in_text)
    ll_by_kind = {}
    for k in ["exact_int", "sum_numeric", "sum_with_master", "zero_all_survived"]:
        km = ll_kind == k
        ll_by_kind[k] = score_binary_panel(
            km, ll_pred.notna(), km & ll_pred.notna() & (ll_ref == ll_pred), ll_in_text
        )
    ll_both = ll_valid & ll_pred.notna()
    ll_metrics["diagnostics"] = {
        "parse_kind_counts": dict(sorted(Counter(ll_kind).items())),
        "n_off_by_1": int((ll_both & ((ll_ref - ll_pred).abs() == 1)).sum()),
        "by_parse_kind": ll_by_kind,
    }
    out["fields"]["lives_lost"] = ll_metrics

    # 7. shipyard (strict exact + pre-registered legal-suffix normalized + comma-truncation audit)
    sy_ref_strict = df["Builders Yard"].map(norm_str)
    sy_pred_strict = preds["shipyard"].map(norm_str)
    sy_valid = sy_ref_strict.notna()
    sy_agree_strict = (
        sy_valid & sy_pred_strict.notna() & (sy_ref_strict == sy_pred_strict)
    )
    sy_metrics = score_binary_panel(
        sy_valid, sy_pred_strict.notna(), sy_agree_strict, None
    )

    sy_ref_rel = df["Builders Yard"].map(norm_company_relaxed)
    sy_pred_rel = preds["shipyard"].map(norm_company_relaxed)
    sy_agree_rel = sy_valid & sy_pred_rel.notna() & (sy_ref_rel == sy_pred_rel)
    # Detect comma-truncation bug in extract.YARD: UKHO narrative has "<pred>," right after pred
    comma_trunc = int(
        sum(
            bool(
                p_raw
                and re.search(
                    r"\bBUILT\b[^.;]{0,45}\bBY +" + re.escape(str(p_raw)) + r",",
                    t,
                    re.I,
                )
                and not re.search(
                    r"\b" + re.escape(str(bc_p)) + r"\b",
                    str(raw_r),
                    re.I,
                )
                if pd.notna(bc_p) and pd.notna(raw_r)
                else bool(
                    p_raw
                    and re.search(
                        r"\bBUILT\b[^.;]{0,45}\bBY +"
                        + re.escape(str(p_raw))
                        + r",\s*[A-Z]",
                        t,
                        re.I,
                    )
                    and p
                    and len(p.split()) == 1
                    and p in (r_s or "").split()
                )
            )
            for p_raw, p, r_s, raw_r, bc_p, t, e in zip(
                preds["shipyard"],
                sy_pred_strict,
                sy_ref_strict,
                df["Builders Yard"],
                preds["build_city"],
                df["narrative"],
                sy_valid & sy_pred_strict.notna() & ~sy_agree_strict,
            )
            if e
        )
    )
    sy_metrics["diagnostics"] = {
        "n_ref_raw_nonnull": int(df["Builders Yard"].notna().sum()),
        "relaxed_legal_suffix_stripped": score_binary_panel(
            sy_valid, sy_pred_strict.notna(), sy_agree_rel, None
        ),
        "n_mismatches_exact_comma_truncation_bug": comma_trunc,
    }
    out["fields"]["shipyard"] = sy_metrics

    # 8. owner (strict exact + legal-suffix normalized + Management Company diagnostic)
    ow_ref_strict = df["Owner date of loss"].map(norm_str)
    ow_pred_strict = preds["owner"].map(norm_str)
    ow_valid = ow_ref_strict.notna()
    ow_agree_strict = (
        ow_valid & ow_pred_strict.notna() & (ow_ref_strict == ow_pred_strict)
    )
    ow_metrics = score_binary_panel(
        ow_valid, ow_pred_strict.notna(), ow_agree_strict, None
    )

    ow_ref_rel = df["Owner date of loss"].map(norm_company_relaxed)
    ow_pred_rel = preds["owner"].map(norm_company_relaxed)
    ow_agree_rel = ow_valid & ow_pred_rel.notna() & (ow_ref_rel == ow_pred_rel)

    mgmt_rel = df["Management Company"].map(norm_company_relaxed)
    ow_matches_mgmt = int(
        (
            ow_valid
            & ow_pred_strict.notna()
            & ~ow_agree_rel
            & mgmt_rel.notna()
            & (ow_pred_rel == mgmt_rel)
        ).sum()
    )
    ow_metrics["diagnostics"] = {
        "n_ref_raw_nonnull": int(df["Owner date of loss"].notna().sum()),
        "relaxed_legal_suffix_stripped": score_binary_panel(
            ow_valid, ow_pred_strict.notna(), ow_agree_rel, None
        ),
        "n_mismatches_matching_management_company_relaxed": ow_matches_mgmt,
    }
    out["fields"]["owner"] = ow_metrics

    # Record masked non-null prediction rates for the 7 non-Auckland-evaluable fields
    out["unevaluable_in_auckland_masked_pred_counts"] = {
        f: int(preds[f].notna().sum()) for f in FIELDS if f not in out["fields"]
    }
    return out


def run_auckland_evaluation() -> dict:
    """Execute complete Auckland Zenodo 3496241 external evaluation with full funnel & sensitivities."""
    raw_shas = verify_existing_raws()
    input_shas = {
        str(AUCKLAND_XLSX): raw_shas[AUCKLAND_XLSX.name],
        str(AUCKLAND_RECORD): raw_shas[AUCKLAND_RECORD.name],
        str(OBS_PATH): sha256_file(OBS_PATH),
        str(LNK_PATH): sha256_file(LNK_PATH),
        str(DEV_HASHES_PATH): sha256_file(DEV_HASHES_PATH),
    }
    if VAL_NARR_PATH.is_file():
        input_shas[str(VAL_NARR_PATH)] = sha256_file(VAL_NARR_PATH)

    dev_hashes = set(DEV_HASHES_PATH.read_text(encoding="utf-8").splitlines())
    val_rids = set()
    val_hashes = set()
    if VAL_NARR_PATH.is_file():
        val_df = pd.read_json(VAL_NARR_PATH, lines=True)
        val_rids = set(val_df["rid"])
        val_hashes = set(val_df["narrative"].map(text_key))

    # Load Auckland Excel (read-only); capture raw schema BEFORE adding helper columns
    auck = pd.read_excel(AUCKLAND_XLSX, dtype=object)
    orig_cols = list(auck.columns)
    parsed_dates = auck["Date Destroyed"].map(parse_auckland_date)
    auck["exact_date"] = [p[0] for p in parsed_dates]
    auck["loss_year"] = [p[1] for p in parsed_dates]
    auck["date_parse_kind"] = [p[2] for p in parsed_dates]
    auck["cname"] = auck["Name of Vessel"].map(
        lambda x: canonical(str(x)) if pd.notna(x) else None
    )
    auck["yr_entered"] = pd.to_datetime(auck["Date Entered"], errors="coerce").dt.year

    # Provenance scan across ALL 53 raw columns
    prov_hits_by_kw: dict[str, int] = {}
    for label, pat in [
        ("uboat_any", r"uboat"),
        ("uboat_net", r"uboat\.net"),
        ("uboatwaffe", r"uboatwaffe"),
        ("wrecksite", r"wrecksite"),
        ("gmwd", r"gmwd"),
        ("wikipedia_or_wikimedia", r"wikipedia|wikimedia"),
        ("ukho_literal", r"\bukho\b|hydrographic"),
        ("awois_literal", r"\bawois\b"),
    ]:
        m_kw = pd.Series(False, index=auck.index)
        for c in orig_cols:
            m_kw |= (
                auck[c].astype(str).str.contains(pat, case=False, na=False, regex=True)
            )
        prov_hits_by_kw[label] = int(m_kw.sum())

    auck["prov_explicit"] = False
    auck["prov_style_uboat"] = False
    for c in orig_cols:
        s = auck[c].astype(str)
        auck["prov_explicit"] |= s.str.contains(PROHIBITED_RE, na=False)
        auck["prov_style_uboat"] |= s.str.contains(UBOAT_STYLE_RE, na=False)
    auck["post2008_cohort"] = auck["Data Entered by"].isin(["AL", "DB"]) | (
        auck["yr_entered"] >= 2009
    )

    auck_audit = {
        "total_rows": len(auck),
        "total_columns": len(orig_cols),
        "provenance_keyword_row_counts": prov_hits_by_kw,
        "prov_explicit_excluded": int(auck["prov_explicit"].sum()),
        "prov_style_uboat_total": int(auck["prov_style_uboat"].sum()),
        "prov_style_uboat_without_explicit": int(
            (auck["prov_style_uboat"] & ~auck["prov_explicit"]).sum()
        ),
        "post2008_al_db_rows": int(auck["post2008_cohort"].sum()),
        "destroyed_counts": {
            str(k): int(v)
            for k, v in auck["Destroyed"].fillna("MISSING").value_counts().items()
        },
        "non_loss_with_date_destroyed": {
            "destroyed_no_with_date": int(
                ((auck["Destroyed"] == "No") & auck["Date Destroyed"].notna()).sum()
            ),
            "destroyed_missing_with_date": int(
                (auck["Destroyed"].isna() & auck["Date Destroyed"].notna()).sum()
            ),
        },
        "date_parse_kinds": dict(sorted(Counter(auck["date_parse_kind"]).items())),
        "duplicate_cname_rows_all_auckland": int(
            auck[auck["cname"].notna()].duplicated("cname", keep=False).sum()
        ),
        "duplicate_cname_exact_date_all_auckland": int(
            auck[auck["cname"].notna() & auck["exact_date"].notna()]
            .duplicated(["cname", "exact_date"], keep=False)
            .sum()
        ),
        "duplicate_cname_loss_year_all_auckland": int(
            auck[auck["cname"].notna() & auck["loss_year"].notna()]
            .duplicated(["cname", "loss_year"], keep=False)
            .sum()
        ),
    }

    # Load UKHO and NOAA from linked.parquet & observations.parquet (read-only, minimal columns)
    keep_cols = [
        "rid",
        "source",
        "source_id",
        "name",
        "loss_date",
        "year_sunk",
        "narrative",
        "status",
        "exclusion",
        "text_withheld",
        "ship_type",
        "cargo",
        "tonnage",
        "tonnage_type",
    ]
    lnk = pd.read_parquet(LNK_PATH, columns=keep_cols + ["wreck_id"])
    obs = pd.read_parquet(OBS_PATH, columns=keep_cols)

    def prep_cat(df_in: pd.DataFrame) -> pd.DataFrame:
        d = df_in.copy()
        d["cname"] = d["name"].map(canonical)
        d["exact_date"] = d["loss_date"].map(parse_ukho_date)
        d["id_qual"] = d["name"].str.contains(ID_QUAL_RE, na=False)
        d["section_tag"] = d["name"].str.contains(SECTION_RE, na=False)
        d["cat_prohib_narr"] = (
            d["narrative"].astype(str).str.contains(PROHIBITED_RE, na=False)
        )
        d["in_dev"] = d["narrative"].map(
            lambda x: text_key(x) in dev_hashes if pd.notna(x) else False
        )
        d["in_val_rid"] = d["rid"].isin(val_rids)
        d["in_val_hash"] = d["narrative"].map(
            lambda x: text_key(x) in val_hashes if pd.notna(x) else False
        )
        return d

    uk_lnk = prep_cat(lnk[lnk.source == "UKHO"])
    uk_obs = prep_cat(obs[obs.source == "UKHO"])
    aw_lnk = prep_cat(lnk[lnk.source == "AWOIS"])
    aw_obs = prep_cat(obs[obs.source == "AWOIS"])
    enc_lnk = prep_cat(lnk[lnk.source == "ENC"])

    # Clean Auckland eligible pool: Destroyed == 'Yes' & ~prov_explicit
    a_clean = auck[(auck["Destroyed"] == "Yes") & (~auck["prov_explicit"])].copy()
    a_ed = a_clean[a_clean["cname"].notna() & a_clean["exact_date"].notna()].copy()
    a_ed_dup = a_ed.duplicated(["cname", "exact_date"], keep=False)
    a_ed_uniq = a_ed[~a_ed_dup].copy()

    def build_exact_funnel(
        cat_df: pd.DataFrame, label: str
    ) -> tuple[pd.DataFrame, dict]:
        c_ed = cat_df[cat_df["cname"].notna() & cat_df["exact_date"].notna()].copy()
        # Check non-loss Auckland matches on exact date for audit transparency
        a_nl = auck[
            (auck["Destroyed"] != "Yes")
            & (~auck["prov_explicit"])
            & auck["cname"].notna()
            & auck["exact_date"].notna()
        ]
        m_nl = a_nl.merge(c_ed, on=["cname", "exact_date"])

        # Raw exact-date join BEFORE dropping multiples (to audit doubles/triples/quads!)
        m_raw = a_ed.merge(c_ed, on=["cname", "exact_date"], suffixes=("_auck", "_cat"))
        auck_counts = (
            m_raw.groupby("Record ID")["rid"].transform("count")
            if len(m_raw)
            else pd.Series(dtype=int)
        )
        cat_counts = (
            m_raw.groupby("rid")["Record ID"].transform("count")
            if len(m_raw)
            else pd.Series(dtype=int)
        )
        m_raw["auck_mult"] = auck_counts
        m_raw["cat_mult"] = cat_counts

        ship_mult_hist = (
            Counter(m_raw.groupby("Record ID")["rid"].size())
            if len(m_raw)
            else Counter()
        )
        mult_rows = m_raw[m_raw["auck_mult"] > 1]
        mult_reason = {
            "rows_with_section_tag": int(mult_rows["section_tag"].sum())
            if len(mult_rows)
            else 0,
            "rows_with_id_qual_tag": int(mult_rows["id_qual"].sum())
            if len(mult_rows)
            else 0,
            "rows_with_exclusion_nonnull": int(mult_rows["exclusion"].notna().sum())
            if len(mult_rows)
            else 0,
        }

        # Strict 1-to-1: unique key on BOTH sides
        c_ed_uniq = c_ed[~c_ed.duplicated(["cname", "exact_date"], keep=False)]
        m_1to1 = a_ed_uniq.merge(
            c_ed_uniq, on=["cname", "exact_date"], suffixes=("_auck", "_cat")
        )

        # Sequential clean filtering with full accounting
        has_narr = m_1to1["narrative"].notna()
        no_dev = ~m_1to1["in_dev"]
        no_cat_prohib = ~m_1to1["cat_prohib_narr"]
        final = m_1to1[has_narr & no_dev & no_cat_prohib].copy()

        funnel = {
            "catalogue": label,
            "cat_total_rows": len(cat_df),
            "cat_with_cname_and_exact_date": len(c_ed),
            "cat_with_narrative": int(cat_df["narrative"].notna().sum()),
            "cat_text_withheld": int(cat_df["text_withheld"].fillna(False).sum()),
            "cat_prohibited_mentions_in_narrative_all": int(
                cat_df["cat_prohib_narr"].sum()
            ),
            "auck_destroyed_yes_clean_prov": len(a_clean),
            "auck_with_cname_and_exact_date": len(a_ed),
            "auck_internal_dup_cname_exact_date": int(a_ed_dup.sum()),
            "non_loss_auckland_matches_excluded": len(m_nl),
            "raw_exact_date_pairs": len(m_raw),
            "raw_exact_date_unique_auck_ships": int(m_raw["Record ID"].nunique())
            if len(m_raw)
            else 0,
            "raw_exact_date_unique_cat_rids": int(m_raw["rid"].nunique())
            if len(m_raw)
            else 0,
            "multiplicity_ships_by_k_cat_rows": {
                f"k={k}": int(v) for k, v in sorted(ship_mult_hist.items())
            },
            "multiplicity_cat_rids_gt1_auck_rows": int(
                m_raw[m_raw["cat_mult"] > 1]["rid"].nunique()
            )
            if len(m_raw)
            else 0,
            "multiplicity_row_tags": mult_reason,
            "strict_1to1_exact_date_pairs": len(m_1to1),
            "excluded_missing_narrative": int((~has_narr).sum()),
            "strict_1to1_with_narrative": int(has_narr.sum()),
            "excluded_dev_hash_leakage": int((has_narr & ~no_dev).sum()),
            "excluded_cat_prohibited_narr": int(
                (has_narr & no_dev & ~no_cat_prohib).sum()
            ),
            "final_evaluated_n": len(final),
            "final_in_frozen_validation_packet_rid": int(final["in_val_rid"].sum()),
            "final_in_frozen_validation_packet_hash": int(final["in_val_hash"].sum()),
            "final_duplicate_narrative_rows": int(
                final.duplicated("narrative", keep=False).sum()
            ),
            "final_unique_narrative_hashes": int(final["narrative"].nunique()),
            "final_id_qual_ukho_names": int(final["id_qual"].sum()),
            "final_auck_prov_style_uboat": int(final["prov_style_uboat"].sum()),
            "final_auck_post2008_al_db": int(final["post2008_cohort"].sum()),
            "final_auck_approx_date": int(
                final["date_parse_kind"].str.startswith("approx").sum()
            ),
        }
        return final, funnel

    uk_lnk_final, funnel_uk_lnk = build_exact_funnel(
        uk_lnk, "UKHO_admitted (linked.parquet)"
    )
    uk_obs_final, funnel_uk_obs = build_exact_funnel(
        uk_obs, "UKHO_all (observations.parquet)"
    )

    # Year-only & ±1 day comparison on UKHO_admitted to prove why exact date is essential
    a_yr = a_clean[a_clean["cname"].notna() & a_clean["loss_year"].notna()].copy()
    u_yr = uk_lnk[uk_lnk["cname"].notna() & uk_lnk["year_sunk"].notna()].copy()
    u_yr["loss_year"] = u_yr["year_sunk"].astype(int)
    m_yr = a_yr.merge(u_yr, on=["cname", "loss_year"], suffixes=("_auck", "_cat"))
    both_ed = m_yr["exact_date_auck"].notna() & m_yr["exact_date_cat"].notna()
    m_yr.loc[both_ed, "ddiff"] = (
        (
            pd.to_datetime(m_yr.loc[both_ed, "exact_date_auck"])
            - pd.to_datetime(m_yr.loc[both_ed, "exact_date_cat"])
        )
        .abs()
        .dt.days
    )
    year_join_audit = {
        "raw_year_pairs": len(m_yr),
        "unique_auck_ships": int(m_yr["Record ID"].nunique()),
        "unique_ukho_rids": int(m_yr["rid"].nunique()),
        "auck_ships_with_gt1_ukho": int(
            (m_yr.groupby("Record ID")["rid"].size() > 1).sum()
        ),
        "ukho_rids_with_gt1_auck": int(
            (m_yr.groupby("rid")["Record ID"].size() > 1).sum()
        ),
        "date_diff_days_when_both_exact": {
            "n_both_exact": int(both_ed.sum()),
            "0_days": int((m_yr["ddiff"] == 0).sum()),
            "1_day": int((m_yr["ddiff"] == 1).sum()),
            "2_to_7_days": int(((m_yr["ddiff"] >= 2) & (m_yr["ddiff"] <= 7)).sum()),
            "8_to_31_days": int(((m_yr["ddiff"] >= 8) & (m_yr["ddiff"] <= 31)).sum()),
            "gt_31_days_likely_homonym_or_error": int((m_yr["ddiff"] > 31).sum()),
        },
    }

    # Build strict sensitivity cohorts
    # (a) ultra_clean: primary_strict minus prov_style_uboat, post2008 AL/DB, and UKHO id_qual
    ultra_clean = uk_lnk_final[
        ~uk_lnk_final["prov_style_uboat"]
        & ~uk_lnk_final["post2008_cohort"]
        & ~uk_lnk_final["id_qual"]
    ].copy()

    # (b) unique_narrative_hash: primary_strict deduplicated by narrative (sorted by rid)
    unique_narr = (
        uk_lnk_final.sort_values("rid")
        .drop_duplicates("narrative", keep="first")
        .copy()
    )

    # (c) date_pm1d_strict: 1-to-1 on (cname, loss_year) AND |ddiff| <= 1 day
    a_yr_uniq = a_yr[~a_yr.duplicated(["cname", "loss_year"], keep=False)]
    u_yr_uniq = u_yr[~u_yr.duplicated(["cname", "loss_year"], keep=False)]
    m_pm1 = a_yr_uniq.merge(
        u_yr_uniq, on=["cname", "loss_year"], suffixes=("_auck", "_cat")
    )
    b_pm1 = m_pm1["exact_date_auck"].notna() & m_pm1["exact_date_cat"].notna()
    m_pm1 = m_pm1[b_pm1].copy()
    m_pm1["ddiff"] = (
        (
            pd.to_datetime(m_pm1["exact_date_auck"])
            - pd.to_datetime(m_pm1["exact_date_cat"])
        )
        .abs()
        .dt.days
    )
    pm1_final = m_pm1[
        (m_pm1["ddiff"] <= 1)
        & m_pm1["narrative"].notna()
        & (~m_pm1["in_dev"])
        & (~m_pm1["cat_prohib_narr"])
    ].copy()

    # (d) Check NOAA AWOIS & ENC overlap with Auckland (explicitly documenting why Auckland cannot validate NOAA)
    noaa_overlap = {}
    for label, df_n in [
        ("AWOIS_admitted", aw_lnk),
        ("AWOIS_all", aw_obs),
        ("ENC_admitted", enc_lnk),
    ]:
        u_n = df_n[df_n["cname"].notna() & df_n["year_sunk"].notna()].copy()
        u_n["loss_year"] = u_n["year_sunk"].astype(int)
        m_n = a_yr.merge(u_n, on=["cname", "loss_year"], suffixes=("_auck", "_cat"))
        noaa_overlap[label] = {
            "cat_total_rows": len(df_n),
            "cat_with_exact_loss_date": int(df_n["exact_date"].notna().sum()),
            "cat_with_year_sunk": int(df_n["year_sunk"].notna().sum()),
            "cat_with_year_sunk_1939_1945": int(
                df_n["year_sunk"].between(1939, 1945).sum()
            ),
            "auck_year_matches": len(m_n),
            "auck_year_matches_with_narrative": int(m_n["narrative"].notna().sum())
            if len(m_n)
            else 0,
        }

    # Evaluate all cohorts
    primary_eval = evaluate_cohort(
        uk_lnk_final, "primary_strict_ukho_admitted_exact_date"
    )
    sensitivities = {
        "ultra_clean_no_style_no_idqual": evaluate_cohort(
            ultra_clean, "ultra_clean_no_style_no_idqual"
        ),
        "unique_narrative_hash": evaluate_cohort(unique_narr, "unique_narrative_hash"),
        "ukho_all_observations_exact_date": evaluate_cohort(
            uk_obs_final, "ukho_all_observations_exact_date"
        ),
        "ukho_admitted_date_pm1d": evaluate_cohort(
            pm1_final, "ukho_admitted_date_pm1d"
        ),
    }

    # Secondary structural PPW diagnostic on primary UKHO cohort (clearly separated from masked evaluation;
    # Auckland is a historical vessel-class register, NOT an environmental oil-pollution assessment).
    ppw_struct = {}
    if len(uk_lnk_final):
        tmp = uk_lnk_final.reset_index(drop=True)
        ppw_m = [masked_extract(t)["ppw_risk_proxy"] for t in tmp["narrative"]]
        ppw_u = [extract(r, reader=None)["ppw_risk_proxy"] for r in tmp.itertuples()]
        gt_num = pd.to_numeric(tmp["Gross Tonnage"], errors="coerce")
        vcls = (
            tmp["Type of Vessel"]
            .fillna("MISSING")
            .map(
                lambda s: (
                    "tanker"
                    if "tanker" in str(s).lower()
                    else (
                        "coal_boat"
                        if "coal" in str(s).lower()
                        else (
                            "fishing_or_tug"
                            if any(w in str(s).lower() for w in ("fish", "tug"))
                            else "cargo_or_other"
                        )
                    )
                )
            )
        )
        diag_df = pd.DataFrame(
            {
                "vclass": vcls,
                "gt_ge_400": gt_num.ge(400).fillna(False),
                "ppw_masked": pd.Series(ppw_m).fillna("none"),
                "ppw_unmasked": pd.Series(ppw_u).fillna("none"),
            }
        )
        for (vc, ge400), g in diag_df.groupby(["vclass", "gt_ge_400"]):
            key_lbl = f"{vc}__gt_ge_400={bool(ge400)}"
            ppw_struct[key_lbl] = {
                "n": len(g),
                "masked_flagged": int((g["ppw_masked"] != "none").sum()),
                "masked_counts": dict(sorted(Counter(g["ppw_masked"]).items())),
                "unmasked_flagged": int((g["ppw_unmasked"] != "none").sum()),
                "unmasked_counts": dict(sorted(Counter(g["ppw_unmasked"]).items())),
            }

    return {
        "inputs_sha256": input_shas,
        "auckland_provenance_and_hygiene": auck_audit,
        "linkage_funnels": {
            "ukho_admitted_exact_date": funnel_uk_lnk,
            "ukho_all_obs_exact_date": funnel_uk_obs,
            "ukho_admitted_year_join_diagnostics": year_join_audit,
            "noaa_overlap_diagnostics": noaa_overlap,
        },
        "primary_evaluation": primary_eval,
        "sensitivity_evaluations": sensitivities,
        "secondary_ukho_ppw_structural_diagnostic": ppw_struct,
    }


if __name__ == "__main__":
    res = run_auckland_evaluation()
    print(
        json.dumps(
            {
                "primary_n": res["primary_evaluation"]["n_records"],
                "primary_summary": {
                    f: {
                        k: v[k]
                        for k in (
                            "n_ref",
                            "n_pred_on_ref",
                            "n_abstain_on_ref",
                            "n_agree",
                            "cond_agreement",
                            "doc_recovery",
                        )
                    }
                    for f, v in res["primary_evaluation"]["fields"].items()
                },
            },
            indent=2,
        )
    )
