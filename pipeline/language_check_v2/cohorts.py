"""Read-only reproduction of the exact blind linkages in ``pipeline.historical_check``.

Design invariants:
- Strictly read-only (NEVER calls ``acquire_clean_rulet_pdfs``, which rewrites
  screening receipts under ``data/raw/gold_search/``).
- Zero network access, zero access to ``data/restricted/``.
- Reuses constants, parsers, and SHA-256 verification directly from
  ``pipeline.historical_check.{acquire_rulet,auckland_eval,rulet_eval}``.
- Coordinates are NEVER stored in any returned DataFrame:
  - Auckland's 53 raw columns are scanned in memory solely for provenance hygiene
    (matching ``auckland_eval.py``), then coordinate columns are dropped immediately.
  - RULET's ``lat``/``lon`` are used strictly in memory inside ``in_uscg_district``
    for homonym disambiguation (matching ``rulet_eval.py``), then dropped immediately.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

import pandas as pd

from pipeline.historical_check.acquire_rulet import (
    AUCKLAND_RECORD,
    AUCKLAND_XLSX,
    CLEAN_SHA_FILE,
    PROHIBITED_RE,
    RULET_INDEX_HTML,
    RULET_MASTER_PDF,
    SCREENING_RECEIPT,
    sha256_file,
    verify_existing_raws,
)
from pipeline.historical_check.auckland_eval import (
    DEV_HASHES_PATH,
    ID_QUAL_RE,
    LNK_PATH,
    OBS_PATH,
    SECTION_RE,
    UBOAT_STYLE_RE,
    VAL_NARR_PATH,
    norm_company_relaxed,
    norm_place,
    norm_str,
    parse_auckland_date,
    parse_ukho_date,
)
from pipeline.historical_check.rulet_eval import (
    in_uscg_district,
    parse_clean_rulet_pdfs,
    parse_master_pdf,
)
from pipeline.language_check_v2.adapters import normalize_narrative, sha256_text
from pipeline.link import canonical
from pipeline.llm import key as text_key

AUCKLAND_COORD_COLS = {
    "lat",
    "lng",
    "Lat",
    "Lng",
    "Position Latitude",
    "Position Longitude",
    "Position From Land",
}

AUCKLAND_KEEP_COLS = [
    "Record ID",
    "Name of Vessel",
    "Type of Vessel",
    "Year Built",
    "Place Built",
    "Builders Yard",
    "Gross Tonnage",
    "Owner date of loss",
    "Management Company",
    "Departure ports ALL",
    "Departure ports 1",
    "Departure ports 2",
    "Date of Attack",
    "Destroyed",
    "Date Destroyed",
    "Destroyed damaged by",
    "Killed",
    "Survivors",
    "Attacker name",
    "Date Entered",
    "Data Entered by",
]

NUMBERED_USCG_DISTRICTS = frozenset({"1", "5", "7", "8", "9", "11", "13", "14", "17"})


@dataclass
class CohortsBundle:
    inputs_sha256: dict[str, str]
    auckland_audit: dict[str, Any]
    auckland_funnels: dict[str, Any]
    auckland_cohorts: dict[str, pd.DataFrame]
    rulet_master_meta: dict[str, Any]
    rulet_prov_summary: dict[str, Any]
    rulet_awois_df: pd.DataFrame
    rulet_awois_linkage: dict[str, Any]
    rulet_awois_cues: dict[str, int]
    rulet_ppw: dict[str, dict[str, Any]]
    rulet_catalog_base_rates: dict[str, Any]


def attach_cluster_keys(df: pd.DataFrame) -> pd.DataFrame:
    """Attach ``narrative_hash`` and ``cluster_id`` (singleton per empty narrative)."""
    d = df.reset_index(drop=True).copy()
    hashes: list[str | None] = []
    clusters: list[str] = []
    for idx, rec in enumerate(d.itertuples(index=False)):
        narr = normalize_narrative(getattr(rec, "narrative", None))
        if narr.strip():
            h = sha256_text(narr)
            hashes.append(h)
            clusters.append(h)
        else:
            rid = getattr(rec, "rid", idx)
            hashes.append(None)
            clusters.append(f"empty:{rid}")
    d["narrative_hash"] = hashes
    d["cluster_id"] = clusters
    return d


def _drop_coord_columns(df: pd.DataFrame) -> pd.DataFrame:
    bad = [
        c
        for c in df.columns
        if c is None
        or str(c) in AUCKLAND_COORD_COLS
        or str(c).lower() in {"lat", "lon", "lng", "latitude", "longitude"}
    ]
    return df.drop(columns=bad, errors="ignore")


def _build_auckland(
    dev_hashes: set[str],
    val_rids: set[str],
    val_hashes: set[str],
    lnk: pd.DataFrame,
    obs: pd.DataFrame,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, pd.DataFrame]]:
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

    # Provenance scan across ALL 53 raw columns before dropping coordinate columns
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
        "prov_explicit_excluded": int(auck["prov_explicit"].sum()),
        "prov_style_uboat_total": int(auck["prov_style_uboat"].sum()),
        "prov_style_uboat_without_explicit": int(
            (auck["prov_style_uboat"] & ~auck["prov_explicit"]).sum()
        ),
        "post2008_al_db_rows": int(auck["post2008_cohort"].sum()),
    }

    helper_cols = [
        "exact_date",
        "loss_year",
        "date_parse_kind",
        "cname",
        "prov_explicit",
        "prov_style_uboat",
        "post2008_cohort",
    ]
    auck = auck[AUCKLAND_KEEP_COLS + helper_cols].copy()

    def prep_cat(df_in: pd.DataFrame) -> pd.DataFrame:
        d = _drop_coord_columns(df_in).copy()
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

    uk_lnk = prep_cat(lnk[lnk["source"] == "UKHO"])
    uk_obs = prep_cat(obs[obs["source"] == "UKHO"])

    a_clean = auck[(auck["Destroyed"] == "Yes") & (~auck["prov_explicit"])].copy()
    a_ed = a_clean[a_clean["cname"].notna() & a_clean["exact_date"].notna()].copy()
    a_ed_dup = a_ed.duplicated(["cname", "exact_date"], keep=False)
    a_ed_uniq = a_ed[~a_ed_dup].copy()

    def build_exact_funnel(cat_df: pd.DataFrame, label: str) -> tuple[pd.DataFrame, dict]:
        c_ed = cat_df[cat_df["cname"].notna() & cat_df["exact_date"].notna()].copy()
        a_nl = auck[
            (auck["Destroyed"] != "Yes")
            & (~auck["prov_explicit"])
            & auck["cname"].notna()
            & auck["exact_date"].notna()
        ]
        m_nl = a_nl.merge(c_ed, on=["cname", "exact_date"])
        m_raw = a_ed.merge(c_ed, on=["cname", "exact_date"], suffixes=("_auck", "_cat"))
        ship_mult_hist = (
            Counter(m_raw.groupby("Record ID")["rid"].size())
            if len(m_raw)
            else Counter()
        )
        c_ed_uniq = c_ed[~c_ed.duplicated(["cname", "exact_date"], keep=False)]
        m_1to1 = a_ed_uniq.merge(
            c_ed_uniq, on=["cname", "exact_date"], suffixes=("_auck", "_cat")
        )
        has_narr = m_1to1["narrative"].notna()
        no_dev = ~m_1to1["in_dev"]
        no_cat_prohib = ~m_1to1["cat_prohib_narr"]
        final = attach_cluster_keys(m_1to1[has_narr & no_dev & no_cat_prohib])

        funnel = {
            "catalogue": label,
            "cat_total_rows": len(cat_df),
            "cat_with_cname_and_exact_date": len(c_ed),
            "cat_with_narrative": int(cat_df["narrative"].notna().sum()),
            "auck_destroyed_yes_clean_prov": len(a_clean),
            "auck_with_cname_and_exact_date": len(a_ed),
            "auck_internal_dup_cname_exact_date": int(a_ed_dup.sum()),
            "non_loss_auckland_matches_excluded": len(m_nl),
            "raw_exact_date_pairs": len(m_raw),
            "raw_exact_date_unique_auck_ships": int(m_raw["Record ID"].nunique())
            if len(m_raw)
            else 0,
            "multiplicity_ships_by_k_cat_rows": {
                f"k={k}": int(v) for k, v in sorted(ship_mult_hist.items())
            },
            "strict_1to1_exact_date_pairs": len(m_1to1),
            "excluded_missing_narrative": int((~has_narr).sum()),
            "excluded_dev_hash_leakage": int((has_narr & ~no_dev).sum()),
            "excluded_cat_prohibited_narr": int(
                (has_narr & no_dev & ~no_cat_prohib).sum()
            ),
            "final_evaluated_n": len(final),
            "final_unique_narrative_hashes": int(final["narrative"].nunique()),
            "final_unique_clusters": int(final["cluster_id"].nunique()),
            "final_in_frozen_validation_packet_rid": int(final["in_val_rid"].sum()),
            "final_id_qual_ukho_names": int(final["id_qual"].sum()),
        }
        return final, funnel

    uk_lnk_final, funnel_uk_lnk = build_exact_funnel(
        uk_lnk, "UKHO_admitted (linked.parquet)"
    )
    uk_obs_final, funnel_uk_obs = build_exact_funnel(
        uk_obs, "UKHO_all (observations.parquet)"
    )

    ultra_clean = attach_cluster_keys(
        uk_lnk_final[
            ~uk_lnk_final["prov_style_uboat"]
            & ~uk_lnk_final["post2008_cohort"]
            & ~uk_lnk_final["id_qual"]
        ]
    )
    unique_narr = attach_cluster_keys(
        uk_lnk_final.sort_values("rid").drop_duplicates("narrative", keep="first")
    )

    a_yr = a_clean[a_clean["cname"].notna() & a_clean["loss_year"].notna()].copy()
    u_yr = uk_lnk[uk_lnk["cname"].notna() & uk_lnk["year_sunk"].notna()].copy()
    u_yr["loss_year"] = u_yr["year_sunk"].astype(int)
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
    pm1_final = attach_cluster_keys(
        m_pm1[
            (m_pm1["ddiff"] <= 1)
            & m_pm1["narrative"].notna()
            & (~m_pm1["in_dev"])
            & (~m_pm1["cat_prohib_narr"])
        ]
    )

    cohorts = {
        "primary_strict_ukho_admitted_exact_date": uk_lnk_final,
        "ultra_clean_no_style_no_idqual": ultra_clean,
        "unique_narrative_hash": unique_narr,
        "ukho_all_observations_exact_date": uk_obs_final,
        "ukho_admitted_date_pm1d": pm1_final,
    }
    funnels = {
        "ukho_admitted_exact_date": funnel_uk_lnk,
        "ukho_all_obs_exact_date": funnel_uk_obs,
    }
    return auck_audit, funnels, cohorts


def _match_rulet_to_source(
    ref_df: pd.DataFrame,
    cat_df: pd.DataFrame,
    clean_awois_map: dict[str, list[str]],
    use_explicit_awois: bool,
    dev_hashes: set[str],
) -> tuple[pd.DataFrame, dict[str, Any]]:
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
        if dist not in NUMBERED_USCG_DISTRICTS:
            continue
        stats["n_ref_with_numbered_district"] += 1
        cand_row = None
        how = None
        if (
            use_explicit_awois
            and r.cname in clean_awois_map
            and cat_by_id is not None
        ):
            vids = [aid for aid in clean_awois_map[r.cname] if aid in cat_by_id.index]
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
        rec = {
            "rid": cand_row["rid"],
            "wreck_id": cand_row["wreck_id"],
            "source": cand_row["source"],
            "narrative": cand_row["narrative"],
            "year_sunk": cand_row["year_sunk"],
            "ship_type": cand_row["ship_type"],
            "cargo": cand_row["cargo"],
            "tonnage": cand_row["tonnage"],
            "tonnage_type": cand_row["tonnage_type"],
            "match_how": how,
        }
        if hasattr(r, "packet_provenance"):
            rec["stratum"] = r.packet_provenance
        elif hasattr(r, "removal_category"):
            rec["stratum"] = r.removal_category
        else:
            rec["stratum"] = "unknown"
        matched.append(rec)

    cols = [
        "rid",
        "wreck_id",
        "source",
        "narrative",
        "year_sunk",
        "ship_type",
        "cargo",
        "tonnage",
        "tonnage_type",
        "match_how",
        "stratum",
    ]
    out_df = attach_cluster_keys(pd.DataFrame(matched, columns=cols))
    stats["final_matched_n"] = len(out_df)
    stats["final_unique_clusters"] = int(out_df["cluster_id"].nunique()) if len(out_df) else 0
    return out_df, stats


def _build_rulet(
    dev_hashes: set[str],
    lnk_geo: pd.DataFrame,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    pd.DataFrame,
    dict[str, Any],
    dict[str, int],
    dict[str, dict[str, Any]],
    dict[str, Any],
]:
    df_pri, df_app, master_meta = parse_master_pdf()
    df_clean, prov_summary = parse_clean_rulet_pdfs(df_pri)

    lnk_all = lnk_geo.copy()
    lnk_all["cname"] = lnk_all["name"].map(canonical)
    aw = lnk_all[lnk_all["source"] == "AWOIS"].copy()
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
                "rid": found_row["rid"],
                "wreck_id": found_row["wreck_id"],
                "source": found_row["source"],
                "match_method": method,
                "narrative": str(narr),
                # Carry the 5 structured fields solely for the separated unmasked mode.
                "year_sunk": found_row["year_sunk"],
                "ship_type": found_row["ship_type"],
                "cargo": found_row["cargo"],
                "tonnage": found_row["tonnage"],
                "tonnage_type": found_row["tonnage_type"],
                # Archival reference fields from clean NOAA RULET 2013 PDFs
                "ref_year_built": r.year_built,
                "ref_cause_primary": r.cause_primary,
                "ref_cause_kind": r.cause_kind,
                "ref_propulsion_type": r.propulsion_type,
                "ref_origin_port": norm_place(r.origin_port),
                "ref_destination_port": norm_place(r.destination_port),
                "ref_shipyard": r.shipyard,
                "ref_build_city": r.build_city,
                "ref_owner": norm_str(r.owner),
                "ref_owner_relaxed": norm_company_relaxed(r.owner),
                "ref_shipyard_relaxed": norm_company_relaxed(r.builder_raw),
                "ref_gross_tonnage_raw": r.gross_tonnage_raw,
            }
        )

    mdf = attach_cluster_keys(pd.DataFrame(matched_rows))
    match_audit["final_evaluated_n"] = len(mdf)
    match_audit["final_unique_clusters"] = int(mdf["cluster_id"].nunique()) if len(mdf) else 0
    cues = {
        "mentions_tanker_in_text": int(
            mdf["narrative"].str.contains(r"\bTANKER\b", case=False, na=False).sum()
        )
        if len(mdf)
        else 0,
        "mentions_oil_or_fuel_in_text": int(
            mdf["narrative"]
            .str.contains(r"\b(?:OIL|FUEL|PETROL|CRUDE|BUNKER)\b", case=False, na=False)
            .sum()
        )
        if len(mdf)
        else 0,
        "mentions_gt_tonnage_in_text": int(
            mdf["narrative"]
            .str.contains(
                r"\b\d{3,6}\s*(?:GT|GRT|GROSS\s+TONS?)\b", case=False, na=False
            )
            .sum()
        )
        if len(mdf)
        else 0,
        "mentions_ss_or_mv_in_text": int(
            mdf["narrative"]
            .str.contains(r"\b(?:S/S|S\.S\.|M/V|M\.V\.)\b", case=False, na=False)
            .sum()
        )
        if len(mdf)
        else 0,
        "mentions_exploding_or_burning_in_text": int(
            mdf["narrative"]
            .str.contains(r"\b(?:EXPLODING|BURNING)\b", case=False, na=False)
            .sum()
        )
        if len(mdf)
        else 0,
        "pure_survey_boilerplate_le_60_chars": int(
            (mdf["narrative"].str.len() <= 60).sum()
        )
        if len(mdf)
        else 0,
    }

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
    pri_clean_ref = df_pri[df_pri["packet_provenance"] == "clean_packet_36"]

    cluster_cols = [
        "rid",
        "wreck_id",
        "source",
        "narrative",
        "year_sunk",
        "ship_type",
        "cargo",
        "tonnage",
        "tonnage_type",
    ]
    rulet_ppw: dict[str, dict[str, Any]] = {}
    for src in ("AWOIS", "UKHO"):
        cat = lnk_all[lnk_all["source"] == src]
        use_id = src == "AWOIS"
        m_pc, st_pc = _match_rulet_to_source(
            pri_clean_ref, cat, clean_awois_map, use_id, dev_hashes
        )
        m_pa, st_pa = _match_rulet_to_source(
            df_pri, cat, clean_awois_map, use_id, dev_hashes
        )
        m_ap, st_ap = _match_rulet_to_source(
            df_app, cat, clean_awois_map, False, dev_hashes
        )
        clusters: dict[str, pd.DataFrame] = {}
        if src == "AWOIS":
            for lbl, sub in (
                ("priority_clean_36", m_pc),
                ("priority_master_87", m_pa),
                ("appendix_a_486", m_ap),
            ):
                if sub.empty:
                    clusters[lbl] = pd.DataFrame(columns=cluster_cols)
                else:
                    wids = set(sub["wreck_id"])
                    clusters[lbl] = (
                        lnk_all[lnk_all["wreck_id"].isin(wids)][cluster_cols]
                        .reset_index(drop=True)
                        .copy()
                    )
        rulet_ppw[src] = {
            "priority_clean_36": (m_pc, st_pc),
            "priority_master_87": (m_pa, st_pa),
            "appendix_a": (m_ap, st_ap),
            "clusters": clusters,
        }

    base_rates = {}
    for src in ("AWOIS", "UKHO"):
        sub = lnk_all[lnk_all["source"] == src]
        base_rates[f"{src}_admitted_n"] = len(sub)
        base_rates[f"{src}_admitted_structured_nonnull"] = {
            c: int(sub[c].notna().sum())
            for c in ("ship_type", "cargo", "tonnage", "tonnage_type", "year_sunk")
        }

    return (
        master_meta,
        prov_summary,
        mdf,
        match_audit,
        cues,
        rulet_ppw,
        base_rates,
    )


def load_all_cohorts() -> CohortsBundle:
    """Verify raw SHA-256 digests and construct all Auckland & RULET blind cohorts."""
    raw_shas = verify_existing_raws()
    inputs_sha256 = {
        str(AUCKLAND_XLSX): raw_shas[AUCKLAND_XLSX.name],
        str(AUCKLAND_RECORD): raw_shas[AUCKLAND_RECORD.name],
        str(RULET_MASTER_PDF): raw_shas[RULET_MASTER_PDF.name],
        str(RULET_INDEX_HTML): raw_shas[RULET_INDEX_HTML.name],
        str(SCREENING_RECEIPT): sha256_file(SCREENING_RECEIPT),
        str(CLEAN_SHA_FILE): sha256_file(CLEAN_SHA_FILE),
        str(OBS_PATH): sha256_file(OBS_PATH),
        str(LNK_PATH): sha256_file(LNK_PATH),
        str(DEV_HASHES_PATH): sha256_file(DEV_HASHES_PATH),
    }
    if VAL_NARR_PATH.is_file():
        inputs_sha256[str(VAL_NARR_PATH)] = sha256_file(VAL_NARR_PATH)

    dev_hashes = set(DEV_HASHES_PATH.read_text(encoding="utf-8").splitlines())
    val_rids: set[str] = set()
    val_hashes: set[str] = set()
    if VAL_NARR_PATH.is_file():
        val_df = pd.read_json(VAL_NARR_PATH, lines=True)
        val_rids = set(val_df["rid"])
        val_hashes = set(val_df["narrative"].map(text_key))

    lnk_cols = [
        "rid",
        "wreck_id",
        "source",
        "source_id",
        "name",
        "lat",
        "lon",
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
    obs_cols = [c for c in lnk_cols if c not in {"wreck_id", "lat", "lon"}]
    lnk = pd.read_parquet(LNK_PATH, columns=lnk_cols)
    obs = pd.read_parquet(OBS_PATH, columns=obs_cols)

    auck_audit, auck_funnels, auck_cohorts = _build_auckland(
        dev_hashes, val_rids, val_hashes, lnk, obs
    )
    (
        rulet_master_meta,
        rulet_prov_summary,
        rulet_awois_df,
        rulet_awois_linkage,
        rulet_awois_cues,
        rulet_ppw,
        rulet_base_rates,
    ) = _build_rulet(dev_hashes, lnk)

    # Assert zero coordinate columns survived on any exported cohort DataFrame
    for cname, cdf in auck_cohorts.items():
        leaked = [
            c
            for c in cdf.columns
            if str(c).lower() in {"lat", "lon", "lng", "latitude", "longitude"}
        ]
        assert not leaked, f"Coordinate column leaked in Auckland {cname}: {leaked}"
    for src, blk in rulet_ppw.items():
        for key_name in ("priority_clean_36", "priority_master_87", "appendix_a"):
            df_part = blk[key_name][0]
            leaked = [
                c
                for c in df_part.columns
                if str(c).lower() in {"lat", "lon", "lng", "latitude", "longitude"}
            ]
            assert not leaked, f"Coordinate column leaked in RULET {src}/{key_name}: {leaked}"

    return CohortsBundle(
        inputs_sha256=dict(sorted(inputs_sha256.items())),
        auckland_audit=auck_audit,
        auckland_funnels=auck_funnels,
        auckland_cohorts=auck_cohorts,
        rulet_master_meta=rulet_master_meta,
        rulet_prov_summary=rulet_prov_summary,
        rulet_awois_df=rulet_awois_df,
        rulet_awois_linkage=rulet_awois_linkage,
        rulet_awois_cues=rulet_awois_cues,
        rulet_ppw=rulet_ppw,
        rulet_catalog_base_rates=rulet_base_rates,
    )
