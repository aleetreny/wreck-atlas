"""Documentary agreement metrics and paired cluster bootstrap by narrative.

Important terminology invariant (anti-inflation):
Auckland (Zenodo 3496241) and NOAA RULET 2013 are independent *archival
documentary references*, NOT human span-level annotations of the hydrographic
narratives. Therefore:
- ``doc_precision`` = ``n_agree / n_pred_on_ref`` (conditional documentary
  agreement among rows with both a valid reference and a prediction).
- ``doc_recall`` = ``n_agree / n_ref`` (documentary recovery; abstaining when
  the fact is absent from the narrative is correct relative to the text, so
  ``in_text`` vs ``not_in_text`` is always reported for lexically checkable
  fields).
- ``doc_f1`` = ``2 * n_agree / (n_ref + n_pred_on_ref)`` (harmonic mean of
  ``doc_precision`` and ``doc_recall``).
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from pipeline.historical_check.auckland_eval import (
    AUCKLAND_CAUSE_MAP,
    PLATFORM_ONLY_CAUSES,
    lives_in_text,
    norm_attacker,
    norm_company_relaxed,
    norm_place,
    norm_str,
    parse_lives_strict,
    ratio,
    token_in_text,
    uboat_in_text,
)
from pipeline.language_check_v2.adapters import (
    V1_FIELDS,
    is_missing,
    is_ppw_flagged,
    normalize_narrative,
)

STRUCTURAL_NON_PPW_STRATA = frozenset(
    {"structural_coal_powered", "structural_non_ppw_other"}
)

AUCKLAND_CORE_FIELDS: tuple[str, ...] = (
    "year_built",
    "cause_primary",
    "origin_port",
    "build_city",
    "attacking_vessel",
    "lives_lost",
    "shipyard",
    "owner",
)
AUCKLAND_VARIANT_BASE: dict[str, str] = {
    "shipyard_relaxed": "shipyard",
    "owner_relaxed": "owner",
    "attacking_vessel_uboat_only": "attacking_vessel",
    "cause_primary_or_secondary": "cause_primary",
}
RULET_AWOIS_CORE_FIELDS: tuple[str, ...] = (
    "year_built",
    "cause_primary",
    "propulsion_type",
    "origin_port",
    "destination_port",
    "build_city",
    "shipyard",
    "owner",
    "ppw_risk_proxy",
)
RULET_AWOIS_VARIANT_BASE: dict[str, str] = {
    "shipyard_relaxed": "shipyard",
    "owner_relaxed": "owner",
}

BOOT_TOL = 1e-15


def _r6(val: float | None) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, 6)


def coerce_int_array(values: Any) -> np.ndarray:
    """Parse exact integers into float64 array (NaN for missing, bool, or non-int)."""
    out = np.full(len(values), np.nan, dtype=np.float64)
    for i, v in enumerate(values):
        if isinstance(v, (bool, np.bool_)) or is_missing(v):
            continue
        if isinstance(v, (int, np.integer)):
            out[i] = float(int(v))
        elif isinstance(v, (float, np.floating)):
            fv = float(v)
            if math.isfinite(fv) and fv.is_integer():
                out[i] = fv
        elif isinstance(v, str):
            s = v.strip().replace(",", "")
            if re.fullmatch(r"-?\d+", s):
                out[i] = float(int(s))
    return out


def coerce_float_array(values: Any) -> np.ndarray:
    """Parse finite floats into float64 array (NaN for missing or bool)."""
    out = np.full(len(values), np.nan, dtype=np.float64)
    for i, v in enumerate(values):
        if isinstance(v, (bool, np.bool_)) or is_missing(v):
            continue
        if isinstance(v, (int, float, np.integer, np.floating)):
            fv = float(v)
            if math.isfinite(fv):
                out[i] = fv
        elif isinstance(v, str):
            s = v.strip().replace(",", "")
            try:
                fv = float(s)
            except ValueError:
                continue
            if math.isfinite(fv):
                out[i] = fv
    return out


def coerce_lower_str_list(values: Any) -> list[str | None]:
    out: list[str | None] = []
    for v in values:
        if isinstance(v, (bool, np.bool_)) or is_missing(v):
            out.append(None)
        elif isinstance(v, str):
            s = v.strip().lower()
            out.append(s or None)
        else:
            out.append(None)
    return out


def coerce_norm_list(values: Any, fn) -> list[str | None]:
    out: list[str | None] = []
    for v in values:
        if isinstance(v, (bool, np.bool_)) or is_missing(v):
            out.append(None)
        else:
            out.append(fn(v))
    return out


def derive_seed(base_seed: int, label: str) -> int:
    digest = hashlib.sha256(f"{base_seed}:{label}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


@dataclass(frozen=True)
class BootstrapDesign:
    n_rows: int
    n_clusters: int
    n_boot: int
    seed: int
    cluster_idx: np.ndarray  # shape (n_rows,), int64
    weights: np.ndarray  # shape (n_boot, n_clusters), int32


def build_bootstrap_design(
    cluster_ids: list[str] | pd.Series,
    n_boot: int,
    base_seed: int,
    label: str,
) -> BootstrapDesign:
    """Build deterministic cluster-bootstrap multinomial weight matrix by narrative."""
    ids = [str(c) for c in cluster_ids]
    n_rows = len(ids)
    uniq = sorted(set(ids))
    n_clusters = len(uniq)
    pos = {c: i for i, c in enumerate(uniq)}
    cluster_idx = np.array([pos[c] for c in ids], dtype=np.int64)
    seed = derive_seed(base_seed, label)
    if n_boot <= 0 or n_clusters == 0:
        weights = np.zeros((0, n_clusters), dtype=np.int32)
    else:
        rng = np.random.default_rng(seed)
        probs = np.full(n_clusters, 1.0 / n_clusters, dtype=np.float64)
        weights = rng.multinomial(n_clusters, probs, size=n_boot).astype(np.int32)
    return BootstrapDesign(
        n_rows=n_rows,
        n_clusters=n_clusters,
        n_boot=max(0, int(n_boot)),
        seed=seed,
        cluster_idx=cluster_idx,
        weights=weights,
    )


def _cluster_sum(design: BootstrapDesign, mask: np.ndarray) -> np.ndarray:
    if design.n_clusters == 0:
        return np.zeros(0, dtype=np.float64)
    return np.bincount(
        design.cluster_idx,
        weights=mask.astype(np.float64),
        minlength=design.n_clusters,
    )


def _safe_div_vec(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    out = np.full(num.shape, np.nan, dtype=np.float64)
    ok = den > 0
    out[ok] = num[ok] / den[ok]
    return out


def _boot_doc_vectors(
    design: BootstrapDesign,
    ref_valid: np.ndarray,
    pred_valid: np.ndarray,
    agree: np.ndarray,
) -> dict[str, np.ndarray]:
    if design.n_boot == 0 or design.n_clusters == 0:
        empty = np.zeros(0, dtype=np.float64)
        return {"doc_precision": empty, "doc_recall": empty, "doc_f1": empty}
    pred_on_ref = ref_valid & pred_valid
    agree_on_ref = pred_on_ref & agree
    w = design.weights.astype(np.float64, copy=False)
    b_ref = w @ _cluster_sum(design, ref_valid)
    b_pred = w @ _cluster_sum(design, pred_on_ref)
    b_agree = w @ _cluster_sum(design, agree_on_ref)
    return {
        "doc_precision": _safe_div_vec(b_agree, b_pred),
        "doc_recall": _safe_div_vec(b_agree, b_ref),
        "doc_f1": _safe_div_vec(2.0 * b_agree, b_ref + b_pred),
    }


def _summarize_ci(vec: np.ndarray, point: float | None, n_boot: int) -> dict[str, Any]:
    if point is None or n_boot == 0 or vec.size == 0:
        return {
            "value": point,
            "ci_low_95": None,
            "ci_high_95": None,
            "n_boot_defined": 0,
            "n_boot_total": n_boot,
        }
    finite = vec[np.isfinite(vec)]
    if finite.size == 0:
        return {
            "value": point,
            "ci_low_95": None,
            "ci_high_95": None,
            "n_boot_defined": 0,
            "n_boot_total": n_boot,
        }
    lo, hi = np.percentile(finite, [2.5, 97.5])
    return {
        "value": point,
        "ci_low_95": _r6(lo),
        "ci_high_95": _r6(hi),
        "n_boot_defined": int(finite.size),
        "n_boot_total": n_boot,
    }


def _summarize_paired_diff(
    vec_a: np.ndarray,
    vec_b: np.ndarray,
    val_a: float | None,
    val_b: float | None,
    n_boot: int,
) -> dict[str, Any]:
    delta = _r6(val_b - val_a) if (val_a is not None and val_b is not None) else None
    if delta is None or n_boot == 0 or vec_a.size == 0:
        return {
            "value_a": val_a,
            "value_b": val_b,
            "delta": delta,
            "ci_low_95": None,
            "ci_high_95": None,
            "p_two_sided": None,
            "n_boot_defined": 0,
            "n_boot_total": n_boot,
        }
    ok = np.isfinite(vec_a) & np.isfinite(vec_b)
    n_def = int(ok.sum())
    if n_def == 0:
        return {
            "value_a": val_a,
            "value_b": val_b,
            "delta": delta,
            "ci_low_95": None,
            "ci_high_95": None,
            "p_two_sided": None,
            "n_boot_defined": 0,
            "n_boot_total": n_boot,
        }
    diff = vec_b[ok] - vec_a[ok]
    diff = np.where(np.abs(diff) <= BOOT_TOL, 0.0, diff)
    lo, hi = np.percentile(diff, [2.5, 97.5])
    n_le = int(np.sum(diff <= BOOT_TOL))
    n_ge = int(np.sum(diff >= -BOOT_TOL))
    p_val = min(1.0, (2 * min(n_le, n_ge) + 1) / (n_def + 1))
    return {
        "value_a": val_a,
        "value_b": val_b,
        "delta": delta,
        "ci_low_95": _r6(lo),
        "ci_high_95": _r6(hi),
        "p_two_sided": _r6(p_val),
        "n_boot_defined": n_def,
        "n_boot_total": n_boot,
    }


def _panel_counts(
    ref_valid: np.ndarray,
    pred_valid: np.ndarray,
    agree: np.ndarray,
    design: BootstrapDesign | None = None,
) -> dict[str, Any]:
    n_ref = int(ref_valid.sum())
    pred_on_ref = ref_valid & pred_valid
    n_pred = int(pred_on_ref.sum())
    n_abstain = n_ref - n_pred
    n_agree = int((pred_on_ref & agree).sum())
    n_mismatch = n_pred - n_agree
    p = ratio(n_agree, n_pred)
    r = ratio(n_agree, n_ref)
    f1 = ratio(2 * n_agree, n_ref + n_pred)
    out: dict[str, Any] = {
        "n_ref": n_ref,
        "n_pred_on_ref": n_pred,
        "n_abstain_on_ref": n_abstain,
        "abstain_rate": ratio(n_abstain, n_ref),
        "n_agree": n_agree,
        "n_mismatch": n_mismatch,
        "doc_precision": p,
        "doc_recall": r,
        "doc_f1": f1,
        # Aliases retained for direct compatibility with historical_check/auckland_eval.py
        "cond_agreement": p,
        "doc_recovery": r,
    }
    if design is not None:
        vecs = _boot_doc_vectors(design, ref_valid, pred_valid, agree)
        out["bootstrap_95"] = {
            "doc_precision": _summarize_ci(vecs["doc_precision"], p, design.n_boot),
            "doc_recall": _summarize_ci(vecs["doc_recall"], r, design.n_boot),
            "doc_f1": _summarize_ci(vecs["doc_f1"], f1, design.n_boot),
        }
    return out


@dataclass
class FieldEvalArrays:
    field: str
    base_field: str
    is_variant: bool
    ref_valid: np.ndarray
    pred_valid: np.ndarray
    agree: np.ndarray
    in_text: np.ndarray | None
    norm_pred: list[Any]
    diagnostics: dict[str, Any]
    all_positives_only: bool = False


def score_field_arrays(
    fa: FieldEvalArrays,
    design: BootstrapDesign,
    *,
    in_schema: bool = True,
) -> dict[str, Any]:
    if not in_schema:
        return {
            "field": fa.field,
            "base_field": fa.base_field,
            "is_variant": fa.is_variant,
            "in_model_schema": False,
            "n_ref": int(fa.ref_valid.sum()),
        }
    panel = _panel_counts(fa.ref_valid, fa.pred_valid, fa.agree, design)
    panel["field"] = fa.field
    panel["base_field"] = fa.base_field
    panel["is_variant"] = fa.is_variant
    panel["in_model_schema"] = True
    panel["all_positives_only_cohort"] = fa.all_positives_only
    panel["n_pred_on_missing_or_excluded_ref"] = int(
        ((~fa.ref_valid) & fa.pred_valid).sum()
    )
    panel["n_clusters_with_ref"] = (
        int(np.sum(_cluster_sum(design, fa.ref_valid) > 0)) if design.n_clusters else 0
    )
    if fa.in_text is not None:
        it_ref = fa.ref_valid & fa.in_text
        nit_ref = fa.ref_valid & (~fa.in_text)
        panel["in_text"] = _panel_counts(it_ref, fa.pred_valid, fa.agree, design)
        panel["not_in_text"] = _panel_counts(nit_ref, fa.pred_valid, fa.agree, None)
    if fa.diagnostics:
        panel["diagnostics"] = fa.diagnostics
    return panel


def compare_field_pair(
    fa_a: FieldEvalArrays,
    fa_b: FieldEvalArrays,
    design: BootstrapDesign,
    *,
    slice_name: str = "all_ref",
) -> dict[str, Any]:
    if slice_name == "in_text":
        assert fa_a.in_text is not None
        ref_mask = fa_a.ref_valid & fa_a.in_text
    else:
        ref_mask = fa_a.ref_valid

    pa = ref_mask & fa_a.pred_valid
    pb = ref_mask & fa_b.pred_valid
    aa = pa & fa_a.agree
    ab = pb & fa_b.agree

    n_changed = 0
    for idx in np.flatnonzero(ref_mask):
        va = fa_a.norm_pred[idx]
        vb = fa_b.norm_pred[idx]
        a_none = va is None or (isinstance(va, float) and math.isnan(va))
        b_none = vb is None or (isinstance(vb, float) and math.isnan(vb))
        if a_none and b_none:
            continue
        if a_none != b_none or va != vb:
            n_changed += 1

    va_p = ratio(int(aa.sum()), int(pa.sum()))
    vb_p = ratio(int(ab.sum()), int(pb.sum()))
    va_r = ratio(int(aa.sum()), int(ref_mask.sum()))
    vb_r = ratio(int(ab.sum()), int(ref_mask.sum()))
    va_f = ratio(2 * int(aa.sum()), int(ref_mask.sum()) + int(pa.sum()))
    vb_f = ratio(2 * int(ab.sum()), int(ref_mask.sum()) + int(pb.sum()))

    vecs_a = _boot_doc_vectors(design, ref_mask, fa_a.pred_valid, fa_a.agree)
    vecs_b = _boot_doc_vectors(design, ref_mask, fa_b.pred_valid, fa_b.agree)
    return {
        "field": fa_a.field,
        "base_field": fa_a.base_field,
        "is_variant": fa_a.is_variant,
        "slice": slice_name,
        "n_ref": int(ref_mask.sum()),
        "n_clusters_total": design.n_clusters,
        "n_clusters_with_ref": (
            int(np.sum(_cluster_sum(design, ref_mask) > 0)) if design.n_clusters else 0
        ),
        "n_pred_a": int(pa.sum()),
        "n_pred_b": int(pb.sum()),
        "n_both_pred": int((pa & pb).sum()),
        "n_b_only_pred": int((pb & ~pa).sum()),
        "n_a_only_pred": int((pa & ~pb).sum()),
        "n_agree_a": int(aa.sum()),
        "n_agree_b": int(ab.sum()),
        "n_both_agree": int((aa & ab).sum()),
        "n_b_only_agree": int((ab & ~aa).sum()),
        "n_a_only_agree": int((aa & ~ab).sum()),
        "n_neither_agree": int((ref_mask & ~aa & ~ab).sum()),
        "n_rows_pred_value_changed": n_changed,
        "metrics": {
            "doc_precision": _summarize_paired_diff(
                vecs_a["doc_precision"],
                vecs_b["doc_precision"],
                va_p,
                vb_p,
                design.n_boot,
            ),
            "doc_recall": _summarize_paired_diff(
                vecs_a["doc_recall"],
                vecs_b["doc_recall"],
                va_r,
                vb_r,
                design.n_boot,
            ),
            "doc_f1": _summarize_paired_diff(
                vecs_a["doc_f1"],
                vecs_b["doc_f1"],
                va_f,
                vb_f,
                design.n_boot,
            ),
        },
    }


def _col_or_none(preds: pd.DataFrame, col: str, n: int) -> list[Any]:
    if col in preds.columns and len(preds) == n:
        return preds[col].tolist()
    return [None] * n


def prepare_auckland_references(df: pd.DataFrame) -> dict[str, Any]:
    """Pre-compute reference arrays and in-text masks for an Auckland cohort."""
    narrs = [normalize_narrative(t) for t in df["narrative"].tolist()]
    n = len(df)

    # 1. year_built
    yb_ref = pd.to_numeric(df["Year Built"], errors="coerce").to_numpy(dtype=np.float64)
    yb_valid = np.isfinite(yb_ref) & (yb_ref >= 1800) & (yb_ref <= 1946)
    yb_in_text = np.array(
        [
            bool(re.search(rf"(?<!\d){int(y)}(?!\d)", t)) if np.isfinite(y) else False
            for y, t in zip(yb_ref, narrs)
        ],
        dtype=bool,
    )

    # 2. cause_primary
    raw_cause = [
        str(x).strip().lower() if pd.notna(x) else None
        for x in df["Destroyed damaged by"].tolist()
    ]
    c_ref = [AUCKLAND_CAUSE_MAP.get(x) if x else None for x in raw_cause]
    c_valid = np.array([x is not None for x in c_ref], dtype=bool)
    c_excl = Counter()
    for rc, ok in zip(raw_cause, c_valid):
        if ok:
            continue
        if not rc:
            c_excl["missing"] += 1
        elif "|" in rc or rc == "air launched torpedo":
            c_excl["multi_cause_or_air_torpedo"] += 1
        elif rc in PLATFORM_ONLY_CAUSES:
            c_excl["platform_only_ambiguous"] += 1
        elif "unknown" in rc:
            c_excl["unknown"] += 1
        elif rc == "accident":
            c_excl["generic_accident"] += 1
        else:
            c_excl["other_ambiguous"] += 1

    # 3. origin_port
    multi_atk = df["Date of Attack"].astype(str).str.contains(r"\|", na=False).to_numpy()
    dp1_notna = df["Departure ports 1"].notna().to_numpy()
    dp2_notna = df["Departure ports 2"].notna().to_numpy()
    single_dep = dp1_notna & (~dp2_notna) & (~multi_atk)
    multi_dep = dp1_notna & dp2_notna & (~multi_atk)
    op_ref = [
        norm_place(v) if ok else None
        for v, ok in zip(df["Departure ports 1"].tolist(), single_dep)
    ]
    op_valid = np.array([x is not None for x in op_ref], dtype=bool)
    op_in_text = np.array(
        [token_in_text(r, t) for r, t in zip(op_ref, narrs)], dtype=bool
    )
    md_dp1 = [norm_place(v) for v in df["Departure ports 1"].tolist()]
    md_dplast = [
        norm_place(str(v).split("|")[-1]) if pd.notna(v) else None
        for v in df["Departure ports ALL"].tolist()
    ]
    md_all_sets = [
        {norm_place(p) for p in str(v).split("|") if norm_place(p)}
        if pd.notna(v)
        else set()
        for v in df["Departure ports ALL"].tolist()
    ]

    # 4. build_city
    bc_ref = [norm_place(v) for v in df["Place Built"].tolist()]
    bc_valid = np.array([x is not None for x in bc_ref], dtype=bool)
    bc_in_text = np.array(
        [token_in_text(r, t) for r, t in zip(bc_ref, narrs)], dtype=bool
    )

    # 5. attacking_vessel
    atk_parsed = [norm_attacker(v) for v in df["Attacker name"].tolist()]
    atk_ref = [x[0] for x in atk_parsed]
    atk_kind = [x[1] for x in atk_parsed]
    atk_valid = np.array([x is not None for x in atk_ref], dtype=bool)
    ub_valid = np.array([k == "uboat" for k in atk_kind], dtype=bool)
    atk_in_text = np.array(
        [uboat_in_text(r, t) for r, t in zip(atk_ref, narrs)], dtype=bool
    )

    # 6. lives_lost
    ll_parsed = [parse_lives_strict(r) for _, r in df.iterrows()]
    ll_ref = np.array(
        [float(x[0]) if x[0] is not None else np.nan for x in ll_parsed],
        dtype=np.float64,
    )
    ll_kind = [x[1] for x in ll_parsed]
    ll_valid = np.isfinite(ll_ref)
    ll_in_text = np.array(
        [
            lives_in_text(int(r), t) if np.isfinite(r) else False
            for r, t in zip(ll_ref, narrs)
        ],
        dtype=bool,
    )

    # 7. shipyard
    sy_ref_strict = [norm_str(v) for v in df["Builders Yard"].tolist()]
    sy_ref_rel = [norm_company_relaxed(v) for v in df["Builders Yard"].tolist()]
    sy_valid = np.array([x is not None for x in sy_ref_strict], dtype=bool)

    # 8. owner
    ow_ref_strict = [norm_str(v) for v in df["Owner date of loss"].tolist()]
    ow_ref_rel = [norm_company_relaxed(v) for v in df["Owner date of loss"].tolist()]
    ow_valid = np.array([x is not None for x in ow_ref_strict], dtype=bool)
    mgmt_rel = [norm_company_relaxed(v) for v in df["Management Company"].tolist()]

    return {
        "n": n,
        "narrs": narrs,
        "yb_ref": yb_ref,
        "yb_valid": yb_valid,
        "yb_in_text": yb_in_text,
        "raw_cause": raw_cause,
        "c_ref": c_ref,
        "c_valid": c_valid,
        "c_excl": dict(sorted(c_excl.items())),
        "op_ref": op_ref,
        "op_valid": op_valid,
        "op_in_text": op_in_text,
        "multi_dep": multi_dep,
        "multi_atk": multi_atk,
        "md_dp1": md_dp1,
        "md_dplast": md_dplast,
        "md_all_sets": md_all_sets,
        "bc_ref": bc_ref,
        "bc_valid": bc_valid,
        "bc_in_text": bc_in_text,
        "atk_ref": atk_ref,
        "atk_kind": atk_kind,
        "atk_valid": atk_valid,
        "ub_valid": ub_valid,
        "atk_in_text": atk_in_text,
        "ll_ref": ll_ref,
        "ll_kind": ll_kind,
        "ll_valid": ll_valid,
        "ll_in_text": ll_in_text,
        "sy_ref_strict": sy_ref_strict,
        "sy_ref_rel": sy_ref_rel,
        "sy_valid": sy_valid,
        "ow_ref_strict": ow_ref_strict,
        "ow_ref_rel": ow_ref_rel,
        "ow_valid": ow_valid,
        "mgmt_rel": mgmt_rel,
    }


def evaluate_auckland_predictions(
    refs: dict[str, Any],
    preds: pd.DataFrame,
    df: pd.DataFrame,
) -> dict[str, FieldEvalArrays]:
    """Compute per-row agreement vectors and diagnostics for one system on Auckland."""
    n = refs["n"]
    narrs = refs["narrs"]
    out: dict[str, FieldEvalArrays] = {}

    # 1. year_built
    yb_p = coerce_int_array(_col_or_none(preds, "year_built", n))
    yb_pv = np.isfinite(yb_p)
    yb_ag = refs["yb_valid"] & yb_pv & (refs["yb_ref"] == yb_p)
    both_yb = refs["yb_valid"] & yb_pv
    yb_diag = {
        "n_ref_raw_nonnull": int(df["Year Built"].notna().sum()),
        "n_off_by_1_year": int(np.sum(both_yb & (np.abs(refs["yb_ref"] - yb_p) == 1))),
        "n_diff_gt_1_year": int(np.sum(both_yb & (np.abs(refs["yb_ref"] - yb_p) > 1))),
        "n_mismatches_where_pred_is_verbatim_in_UKHO_BUILT_clause": int(
            sum(
                bool(re.search(rf"\bBUILT\b[^.;]{{0,85}}\b{int(p)}\b", t, re.I))
                for p, t, m_err in zip(yb_p, narrs, both_yb & ~yb_ag)
                if m_err and np.isfinite(p)
            )
        ),
    }
    out["year_built"] = FieldEvalArrays(
        field="year_built",
        base_field="year_built",
        is_variant=False,
        ref_valid=refs["yb_valid"],
        pred_valid=yb_pv,
        agree=yb_ag,
        in_text=refs["yb_in_text"],
        norm_pred=[int(x) if np.isfinite(x) else None for x in yb_p],
        diagnostics=yb_diag,
    )

    # 2. cause_primary (+ cause_primary_or_secondary)
    c_p = coerce_lower_str_list(_col_or_none(preds, "cause_primary", n))
    c_sec = coerce_lower_str_list(_col_or_none(preds, "cause_secondary", n))
    c_pv = np.array([x is not None for x in c_p], dtype=bool)
    c_ag = np.array(
        [ok and p is not None and p == r for ok, p, r in zip(refs["c_valid"], c_p, refs["c_ref"])],
        dtype=bool,
    )
    c_either = np.array(
        [
            ok and ((p == r) or (s == r))
            for ok, p, s, r in zip(refs["c_valid"], c_p, c_sec, refs["c_ref"])
        ],
        dtype=bool,
    )
    mismatch_pairs = Counter(
        f"{r}->{p}"
        for r, p, m_err in zip(refs["c_ref"], c_p, refs["c_valid"] & c_pv & ~c_ag)
        if m_err
    )
    per_class = {}
    for cls in sorted({x for x in refs["c_ref"] if x is not None}):
        m_cls = np.array([x == cls for x in refs["c_ref"]], dtype=bool)
        np_ = int((m_cls & c_pv).sum())
        na_ = int((m_cls & c_ag).sum())
        nr_ = int(m_cls.sum())
        per_class[cls] = {
            "n_ref": nr_,
            "n_pred": np_,
            "n_agree": na_,
            "doc_precision": ratio(na_, np_),
            "doc_recall": ratio(na_, nr_),
            "doc_f1": ratio(2 * na_, nr_ + np_),
        }
    c_diag = {
        "n_ref_raw_nonnull": int(df["Destroyed damaged by"].notna().sum()),
        "excluded_from_strict_denominator": refs["c_excl"],
        "n_mismatches_matched_by_cause_secondary": int(
            np.sum(refs["c_valid"] & c_pv & ~c_ag & c_either)
        ),
        "mismatch_pairs_ref_to_pred": dict(mismatch_pairs.most_common(15)),
        "per_class": per_class,
    }
    out["cause_primary"] = FieldEvalArrays(
        field="cause_primary",
        base_field="cause_primary",
        is_variant=False,
        ref_valid=refs["c_valid"],
        pred_valid=c_pv,
        agree=c_ag,
        in_text=None,
        norm_pred=c_p,
        diagnostics=c_diag,
    )
    c_any_pv = np.array(
        [(p is not None) or (s is not None) for p, s in zip(c_p, c_sec)], dtype=bool
    )
    out["cause_primary_or_secondary"] = FieldEvalArrays(
        field="cause_primary_or_secondary",
        base_field="cause_primary",
        is_variant=True,
        ref_valid=refs["c_valid"],
        pred_valid=c_pv,  # keep denominator aligned with cause_primary predictions
        agree=c_either & c_any_pv,
        in_text=None,
        norm_pred=[(p, s) if (p or s) else None for p, s in zip(c_p, c_sec)],
        diagnostics={},
    )

    # 3. origin_port
    op_p = coerce_norm_list(_col_or_none(preds, "origin_port", n), norm_place)
    dp_p = coerce_norm_list(_col_or_none(preds, "destination_port", n), norm_place)
    op_pv = np.array([x is not None for x in op_p], dtype=bool)
    op_ag = np.array(
        [ok and p is not None and p == r for ok, p, r in zip(refs["op_valid"], op_p, refs["op_ref"])],
        dtype=bool,
    )
    op_err = refs["op_valid"] & op_pv & ~op_ag
    md_idx = np.flatnonzero(refs["multi_dep"])
    md_pred_idx = [i for i in md_idx if op_p[i] is not None]
    md_n_pred = len(md_pred_idx)
    md_m1 = sum(1 for i in md_pred_idx if op_p[i] == refs["md_dp1"][i])
    md_ml = sum(1 for i in md_pred_idx if op_p[i] == refs["md_dplast"][i])
    md_ma = sum(1 for i in md_pred_idx if op_p[i] in refs["md_all_sets"][i])
    op_diag = {
        "n_ref_raw_nonnull": int(df["Departure ports 1"].notna().sum()),
        "n_excluded_multi_dep_ports": int(refs["multi_dep"].sum()),
        "n_excluded_multi_attack": int(
            (df["Departure ports 1"].notna().to_numpy() & refs["multi_atk"]).sum()
        ),
        "single_dep_mismatch_and_swallow": int(
            sum(
                bool(p and " AND " in p and r and r in p.split(" AND "))
                for r, p, e in zip(refs["op_ref"], op_p, op_err)
                if e
            )
        ),
        "single_dep_mismatch_trailing_qualifier": int(
            sum(
                bool(p and r and p.startswith(r + " ") and " AND " not in p)
                for r, p, e in zip(refs["op_ref"], op_p, op_err)
                if e
            )
        ),
        "single_dep_mismatch_equals_extracted_destination": int(
            sum(
                bool(r and d and r == d)
                for r, d, e in zip(refs["op_ref"], dp_p, op_err)
                if e
            )
        ),
        "multi_dep_diagnostic": {
            "n_ref": int(len(md_idx)),
            "n_pred": md_n_pred,
            "match_dp1": md_m1,
            "match_dp_last": md_ml,
            "match_any_in_dp_all": md_ma,
            "cond_agree_dp1": ratio(md_m1, md_n_pred),
            "cond_agree_dp_last": ratio(md_ml, md_n_pred),
            "cond_agree_any_in_dp_all": ratio(md_ma, md_n_pred),
        },
    }
    out["origin_port"] = FieldEvalArrays(
        field="origin_port",
        base_field="origin_port",
        is_variant=False,
        ref_valid=refs["op_valid"],
        pred_valid=op_pv,
        agree=op_ag,
        in_text=refs["op_in_text"],
        norm_pred=op_p,
        diagnostics=op_diag,
    )

    # 4. build_city
    bc_p = coerce_norm_list(_col_or_none(preds, "build_city", n), norm_place)
    bc_pv = np.array([x is not None for x in bc_p], dtype=bool)
    bc_ag = np.array(
        [ok and p is not None and p == r for ok, p, r in zip(refs["bc_valid"], bc_p, refs["bc_ref"])],
        dtype=bool,
    )
    bc_err = refs["bc_valid"] & bc_pv & ~bc_ag
    bc_diag = {
        "n_ref_raw_nonnull": int(df["Place Built"].notna().sum()),
        "n_mismatches_non_place_regex_bleed": int(
            sum(
                bool(
                    p
                    and re.search(
                        r"\b(?:WITH|ENGINE|FLEET|SHIP|TONS|PASSAGE|BOILER|TURBINE|SUNK|FOR)\b",
                        p,
                    )
                )
                for p, e in zip(bc_p, bc_err)
                if e
            )
        ),
    }
    out["build_city"] = FieldEvalArrays(
        field="build_city",
        base_field="build_city",
        is_variant=False,
        ref_valid=refs["bc_valid"],
        pred_valid=bc_pv,
        agree=bc_ag,
        in_text=refs["bc_in_text"],
        norm_pred=bc_p,
        diagnostics=bc_diag,
    )

    # 5. attacking_vessel (+ uboat_only)
    atk_p = coerce_norm_list(
        _col_or_none(preds, "attacking_vessel", n), lambda x: norm_attacker(x)[0]
    )
    atk_pv = np.array([x is not None for x in atk_p], dtype=bool)
    atk_ag = np.array(
        [ok and p is not None and p == r for ok, p, r in zip(refs["atk_valid"], atk_p, refs["atk_ref"])],
        dtype=bool,
    )
    ub_ag = refs["ub_valid"] & atk_pv & np.array(
        [p == r for p, r in zip(atk_p, refs["atk_ref"])], dtype=bool
    )
    atk_diag = {
        "n_ref_raw_nonnull": int(df["Attacker name"].notna().sum()),
        "attacker_kinds": dict(sorted(Counter(refs["atk_kind"]).items())),
        "n_mismatches_where_pred_uboat_is_in_text": int(
            sum(
                uboat_in_text(p, t)
                for p, t, e in zip(atk_p, narrs, refs["atk_valid"] & atk_pv & ~atk_ag)
                if e
            )
        ),
    }
    out["attacking_vessel"] = FieldEvalArrays(
        field="attacking_vessel",
        base_field="attacking_vessel",
        is_variant=False,
        ref_valid=refs["atk_valid"],
        pred_valid=atk_pv,
        agree=atk_ag,
        in_text=refs["atk_in_text"],
        norm_pred=atk_p,
        diagnostics=atk_diag,
    )
    out["attacking_vessel_uboat_only"] = FieldEvalArrays(
        field="attacking_vessel_uboat_only",
        base_field="attacking_vessel",
        is_variant=True,
        ref_valid=refs["ub_valid"],
        pred_valid=atk_pv,
        agree=ub_ag,
        in_text=refs["atk_in_text"],
        norm_pred=atk_p,
        diagnostics={},
    )

    # 6. lives_lost
    ll_p = coerce_int_array(_col_or_none(preds, "lives_lost", n))
    ll_pv = np.isfinite(ll_p)
    ll_ag = refs["ll_valid"] & ll_pv & (refs["ll_ref"] == ll_p)
    ll_both = refs["ll_valid"] & ll_pv
    ll_by_kind = {}
    for k in ("exact_int", "sum_numeric", "sum_with_master", "zero_all_survived"):
        km = np.array([x == k for x in refs["ll_kind"]], dtype=bool)
        ll_by_kind[k] = _panel_counts(km, ll_pv, km & ll_pv & (refs["ll_ref"] == ll_p))
    ll_diag = {
        "parse_kind_counts": dict(sorted(Counter(refs["ll_kind"]).items())),
        "n_off_by_1": int(np.sum(ll_both & (np.abs(refs["ll_ref"] - ll_p) == 1))),
        "by_parse_kind": ll_by_kind,
    }
    out["lives_lost"] = FieldEvalArrays(
        field="lives_lost",
        base_field="lives_lost",
        is_variant=False,
        ref_valid=refs["ll_valid"],
        pred_valid=ll_pv,
        agree=ll_ag,
        in_text=refs["ll_in_text"],
        norm_pred=[int(x) if np.isfinite(x) else None for x in ll_p],
        diagnostics=ll_diag,
    )

    # 7. shipyard (strict + relaxed)
    sy_raw = _col_or_none(preds, "shipyard", n)
    sy_p = coerce_norm_list(sy_raw, norm_str)
    sy_pr = coerce_norm_list(sy_raw, norm_company_relaxed)
    sy_pv = np.array([x is not None for x in sy_p], dtype=bool)
    sy_ag = np.array(
        [ok and p is not None and p == r for ok, p, r in zip(refs["sy_valid"], sy_p, refs["sy_ref_strict"])],
        dtype=bool,
    )
    sy_agr = np.array(
        [ok and p is not None and p == r for ok, p, r in zip(refs["sy_valid"], sy_pr, refs["sy_ref_rel"])],
        dtype=bool,
    )
    out["shipyard"] = FieldEvalArrays(
        field="shipyard",
        base_field="shipyard",
        is_variant=False,
        ref_valid=refs["sy_valid"],
        pred_valid=sy_pv,
        agree=sy_ag,
        in_text=None,
        norm_pred=sy_p,
        diagnostics={"n_ref_raw_nonnull": int(df["Builders Yard"].notna().sum())},
    )
    out["shipyard_relaxed"] = FieldEvalArrays(
        field="shipyard_relaxed",
        base_field="shipyard",
        is_variant=True,
        ref_valid=refs["sy_valid"],
        pred_valid=sy_pv,
        agree=sy_agr,
        in_text=None,
        norm_pred=sy_pr,
        diagnostics={},
    )

    # 8. owner (strict + relaxed)
    ow_raw = _col_or_none(preds, "owner", n)
    ow_p = coerce_norm_list(ow_raw, norm_str)
    ow_pr = coerce_norm_list(ow_raw, norm_company_relaxed)
    ow_pv = np.array([x is not None for x in ow_p], dtype=bool)
    ow_ag = np.array(
        [ok and p is not None and p == r for ok, p, r in zip(refs["ow_valid"], ow_p, refs["ow_ref_strict"])],
        dtype=bool,
    )
    ow_agr = np.array(
        [ok and p is not None and p == r for ok, p, r in zip(refs["ow_valid"], ow_pr, refs["ow_ref_rel"])],
        dtype=bool,
    )
    ow_mgmt = int(
        sum(
            1
            for ok, pv, agr, pr, mg in zip(
                refs["ow_valid"], ow_pv, ow_agr, ow_pr, refs["mgmt_rel"]
            )
            if ok and pv and not agr and mg is not None and pr == mg
        )
    )
    out["owner"] = FieldEvalArrays(
        field="owner",
        base_field="owner",
        is_variant=False,
        ref_valid=refs["ow_valid"],
        pred_valid=ow_pv,
        agree=ow_ag,
        in_text=None,
        norm_pred=ow_p,
        diagnostics={
            "n_ref_raw_nonnull": int(df["Owner date of loss"].notna().sum()),
            "n_mismatches_matching_management_company_relaxed": ow_mgmt,
        },
    )
    out["owner_relaxed"] = FieldEvalArrays(
        field="owner_relaxed",
        base_field="owner",
        is_variant=True,
        ref_valid=refs["ow_valid"],
        pred_valid=ow_pv,
        agree=ow_agr,
        in_text=None,
        norm_pred=ow_pr,
        diagnostics={"n_mismatches_matching_management_company_relaxed": ow_mgmt},
    )
    return out


def prepare_rulet_awois_references(mdf: pd.DataFrame) -> dict[str, Any]:
    """Pre-compute reference arrays and in-text masks for the clean RULET AWOIS cohort."""
    n = len(mdf)
    narrs = [normalize_narrative(t) for t in mdf["narrative"].tolist()] if n else []
    if n == 0:
        return {"n": 0, "narrs": []}

    yb_ref = pd.to_numeric(mdf["ref_year_built"], errors="coerce").to_numpy(dtype=np.float64)
    yb_in_text = np.array(
        [
            bool(re.search(rf"(?<!\d){int(y)}(?!\d)", t)) if np.isfinite(y) else False
            for y, t in zip(yb_ref, narrs)
        ],
        dtype=bool,
    )
    c_ref = coerce_lower_str_list(mdf["ref_cause_primary"].tolist())
    pr_ref = coerce_lower_str_list(mdf["ref_propulsion_type"].tolist())
    pr_cue_in_text = np.array(
        [
            bool(
                re.search(
                    r"\b(?:S/?S|M/?V|STEAM|DIESEL|MOTOR|TURBINE|TANKER)\b", t, re.I
                )
            )
            for t in narrs
        ],
        dtype=bool,
    )
    op_ref = [None if is_missing(v) else str(v) for v in mdf["ref_origin_port"].tolist()]
    dp_ref = [None if is_missing(v) else str(v) for v in mdf["ref_destination_port"].tolist()]
    bc_ref = [None if is_missing(v) else str(v) for v in mdf["ref_build_city"].tolist()]
    sy_ref = [None if is_missing(v) else str(v) for v in mdf["ref_shipyard"].tolist()]
    ow_ref = [None if is_missing(v) else str(v) for v in mdf["ref_owner"].tolist()]
    sy_rel = [None if is_missing(v) else str(v) for v in mdf["ref_shipyard_relaxed"].tolist()]
    ow_rel = [None if is_missing(v) else str(v) for v in mdf["ref_owner_relaxed"].tolist()]

    return {
        "n": n,
        "narrs": narrs,
        "yb_ref": yb_ref,
        "yb_valid": np.isfinite(yb_ref),
        "yb_in_text": yb_in_text,
        "c_ref": c_ref,
        "c_valid": np.array([x is not None for x in c_ref], dtype=bool),
        "pr_ref": pr_ref,
        "pr_valid": np.array([x is not None for x in pr_ref], dtype=bool),
        "pr_in_text": pr_cue_in_text,
        "op_ref": op_ref,
        "op_valid": np.array([x is not None for x in op_ref], dtype=bool),
        "op_in_text": np.array([token_in_text(r, t) for r, t in zip(op_ref, narrs)], dtype=bool),
        "dp_ref": dp_ref,
        "dp_valid": np.array([x is not None for x in dp_ref], dtype=bool),
        "dp_in_text": np.array([token_in_text(r, t) for r, t in zip(dp_ref, narrs)], dtype=bool),
        "bc_ref": bc_ref,
        "bc_valid": np.array([x is not None for x in bc_ref], dtype=bool),
        "bc_in_text": np.array([token_in_text(r, t) for r, t in zip(bc_ref, narrs)], dtype=bool),
        "sy_ref": sy_ref,
        "sy_valid": np.array([x is not None for x in sy_ref], dtype=bool),
        "sy_rel": sy_rel,
        "ow_ref": ow_ref,
        "ow_valid": np.array([x is not None for x in ow_ref], dtype=bool),
        "ow_rel": ow_rel,
        "ppw_valid": np.ones(n, dtype=bool),
    }


def evaluate_rulet_awois_predictions(
    refs: dict[str, Any],
    preds: pd.DataFrame,
) -> dict[str, FieldEvalArrays]:
    n = refs["n"]
    if n == 0:
        return {}
    out: dict[str, FieldEvalArrays] = {}

    yb_p = coerce_int_array(_col_or_none(preds, "year_built", n))
    yb_pv = np.isfinite(yb_p)
    out["year_built"] = FieldEvalArrays(
        field="year_built",
        base_field="year_built",
        is_variant=False,
        ref_valid=refs["yb_valid"],
        pred_valid=yb_pv,
        agree=refs["yb_valid"] & yb_pv & (refs["yb_ref"] == yb_p),
        in_text=refs["yb_in_text"],
        norm_pred=[int(x) if np.isfinite(x) else None for x in yb_p],
        diagnostics={},
    )

    c_p = coerce_lower_str_list(_col_or_none(preds, "cause_primary", n))
    c_pv = np.array([x is not None for x in c_p], dtype=bool)
    out["cause_primary"] = FieldEvalArrays(
        field="cause_primary",
        base_field="cause_primary",
        is_variant=False,
        ref_valid=refs["c_valid"],
        pred_valid=c_pv,
        agree=np.array(
            [ok and p is not None and p == r for ok, p, r in zip(refs["c_valid"], c_p, refs["c_ref"])],
            dtype=bool,
        ),
        in_text=None,
        norm_pred=c_p,
        diagnostics={"n_excluded_multi_or_ambig": int(np.sum(~refs["c_valid"]))},
    )

    pr_p = coerce_lower_str_list(_col_or_none(preds, "propulsion_type", n))
    pr_pv = np.array([x is not None for x in pr_p], dtype=bool)
    out["propulsion_type"] = FieldEvalArrays(
        field="propulsion_type",
        base_field="propulsion_type",
        is_variant=False,
        ref_valid=refs["pr_valid"],
        pred_valid=pr_pv,
        agree=np.array(
            [ok and p is not None and p == r for ok, p, r in zip(refs["pr_valid"], pr_p, refs["pr_ref"])],
            dtype=bool,
        ),
        in_text=refs["pr_in_text"],
        norm_pred=pr_p,
        diagnostics={},
    )

    for field, ref_key, val_key, it_key, norm_fn in (
        ("origin_port", "op_ref", "op_valid", "op_in_text", norm_place),
        ("destination_port", "dp_ref", "dp_valid", "dp_in_text", norm_place),
        ("build_city", "bc_ref", "bc_valid", "bc_in_text", norm_place),
        ("shipyard", "sy_ref", "sy_valid", None, norm_str),
        ("owner", "ow_ref", "ow_valid", None, norm_str),
    ):
        p_s = coerce_norm_list(_col_or_none(preds, field, n), norm_fn)
        pv = np.array([x is not None for x in p_s], dtype=bool)
        rv = refs[val_key]
        out[field] = FieldEvalArrays(
            field=field,
            base_field=field,
            is_variant=False,
            ref_valid=rv,
            pred_valid=pv,
            agree=np.array(
                [ok and p is not None and p == r for ok, p, r in zip(rv, p_s, refs[ref_key])],
                dtype=bool,
            ),
            in_text=refs[it_key] if it_key else None,
            norm_pred=p_s,
            diagnostics={},
        )

    for vfield, base, ref_key, val_key in (
        ("shipyard_relaxed", "shipyard", "sy_rel", "sy_valid"),
        ("owner_relaxed", "owner", "ow_rel", "ow_valid"),
    ):
        raw = _col_or_none(preds, base, n)
        p_s = coerce_norm_list(raw, norm_str)
        p_r = coerce_norm_list(raw, norm_company_relaxed)
        pv = np.array([x is not None for x in p_s], dtype=bool)
        rv = refs[val_key]
        out[vfield] = FieldEvalArrays(
            field=vfield,
            base_field=base,
            is_variant=True,
            ref_valid=rv,
            pred_valid=pv,
            agree=np.array(
                [ok and p is not None and p == r for ok, p, r in zip(rv, p_r, refs[ref_key])],
                dtype=bool,
            ),
            in_text=None,
            norm_pred=p_r,
            diagnostics={},
        )

    ppw_raw = _col_or_none(preds, "ppw_risk_proxy", n)
    ppw_flag = np.array([is_ppw_flagged(v) for v in ppw_raw], dtype=bool)
    out["ppw_risk_proxy"] = FieldEvalArrays(
        field="ppw_risk_proxy",
        base_field="ppw_risk_proxy",
        is_variant=False,
        ref_valid=refs["ppw_valid"],
        pred_valid=ppw_flag,
        agree=ppw_flag.copy(),
        in_text=None,
        norm_pred=[bool(x) for x in ppw_flag],
        diagnostics={
            "label_counts": dict(
                sorted(Counter(str(v) for v in ppw_raw if is_ppw_flagged(v)).items())
            )
        },
        all_positives_only=True,
    )
    return out


def _boot_ppw_vectors(
    design: BootstrapDesign,
    is_pos: np.ndarray,
    flagged: np.ndarray,
) -> dict[str, np.ndarray]:
    if design.n_boot == 0 or design.n_clusters == 0:
        empty = np.zeros(0, dtype=np.float64)
        return {
            "ppw_precision": empty,
            "ppw_recall": empty,
            "ppw_fpr": empty,
            "ppw_f1": empty,
        }
    w = design.weights.astype(np.float64, copy=False)
    tp = w @ _cluster_sum(design, is_pos & flagged)
    fn = w @ _cluster_sum(design, is_pos & ~flagged)
    fp = w @ _cluster_sum(design, ~is_pos & flagged)
    tn = w @ _cluster_sum(design, ~is_pos & ~flagged)
    return {
        "ppw_precision": _safe_div_vec(tp, tp + fp),
        "ppw_recall": _safe_div_vec(tp, tp + fn),
        "ppw_fpr": _safe_div_vec(fp, fp + tn),
        "ppw_f1": _safe_div_vec(2.0 * tp, 2.0 * tp + fp + fn),
    }


def score_ppw_binary(
    is_pos: np.ndarray,
    flagged: np.ndarray,
    design: BootstrapDesign,
    *,
    n_shared_clusters_pos_neg: int = 0,
    n_shared_rids_pos_neg: int = 0,
) -> dict[str, Any]:
    tp = int(np.sum(is_pos & flagged))
    fn = int(np.sum(is_pos & ~flagged))
    fp = int(np.sum(~is_pos & flagged))
    tn = int(np.sum(~is_pos & ~flagged))
    prec = ratio(tp, tp + fp)
    rec = ratio(tp, tp + fn)
    fpr = ratio(fp, fp + tn)
    f1 = ratio(2 * tp, 2 * tp + fp + fn)
    vecs = _boot_ppw_vectors(design, is_pos, flagged)
    return {
        "n_pos": tp + fn,
        "n_neg": fp + tn,
        "n_clusters_total": design.n_clusters,
        "n_shared_clusters_pos_neg": n_shared_clusters_pos_neg,
        "n_shared_rids_pos_neg": n_shared_rids_pos_neg,
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "tn": tn,
        "ppw_precision": prec,
        "ppw_recall": rec,
        "ppw_fpr": fpr,
        "ppw_f1": f1,
        "bootstrap_95": {
            "ppw_precision": _summarize_ci(vecs["ppw_precision"], prec, design.n_boot),
            "ppw_recall": _summarize_ci(vecs["ppw_recall"], rec, design.n_boot),
            "ppw_fpr": _summarize_ci(vecs["ppw_fpr"], fpr, design.n_boot),
            "ppw_f1": _summarize_ci(vecs["ppw_f1"], f1, design.n_boot),
        },
    }


def compare_ppw_binary_pair(
    is_pos: np.ndarray,
    flag_a: np.ndarray,
    flag_b: np.ndarray,
    design: BootstrapDesign,
) -> dict[str, Any]:
    def pts(f: np.ndarray) -> dict[str, float | None]:
        tp = int(np.sum(is_pos & f))
        fn = int(np.sum(is_pos & ~f))
        fp = int(np.sum(~is_pos & f))
        tn = int(np.sum(~is_pos & ~f))
        return {
            "ppw_precision": ratio(tp, tp + fp),
            "ppw_recall": ratio(tp, tp + fn),
            "ppw_fpr": ratio(fp, fp + tn),
            "ppw_f1": ratio(2 * tp, 2 * tp + fp + fn),
        }

    pa = pts(flag_a)
    pb = pts(flag_b)
    va = _boot_ppw_vectors(design, is_pos, flag_a)
    vb = _boot_ppw_vectors(design, is_pos, flag_b)
    return {
        "n_pos": int(is_pos.sum()),
        "n_neg": int((~is_pos).sum()),
        "n_clusters_total": design.n_clusters,
        "pos_b_only_flagged": int(np.sum(is_pos & flag_b & ~flag_a)),
        "pos_a_only_flagged": int(np.sum(is_pos & flag_a & ~flag_b)),
        "neg_b_only_flagged": int(np.sum(~is_pos & flag_b & ~flag_a)),
        "neg_a_only_flagged": int(np.sum(~is_pos & flag_a & ~flag_b)),
        "metrics": {
            m: _summarize_paired_diff(va[m], vb[m], pa[m], pb[m], design.n_boot)
            for m in ("ppw_precision", "ppw_recall", "ppw_fpr", "ppw_f1")
        },
    }


def score_auckland_ppw_structural(
    df: pd.DataFrame,
    preds: pd.DataFrame,
) -> dict[str, Any]:
    """Secondary structural PPW diagnostic on Auckland primary (NOT environmental truth)."""
    if df.empty:
        return {}
    n = len(df)
    ppw_raw = _col_or_none(preds, "ppw_risk_proxy", n)
    ppw_labels = [str(v) if is_ppw_flagged(v) else "none" for v in ppw_raw]
    gt_num = pd.to_numeric(df["Gross Tonnage"], errors="coerce")
    vcls = (
        df["Type of Vessel"]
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
            "vclass": vcls.to_numpy(),
            "gt_ge_400": gt_num.ge(400).fillna(False).to_numpy(),
            "ppw_label": ppw_labels,
        }
    )
    out: dict[str, Any] = {}
    for (vc, ge400), g in diag_df.groupby(["vclass", "gt_ge_400"]):
        flagged = int((g["ppw_label"] != "none").sum())
        out[f"{vc}__gt_ge_400={bool(ge400)}"] = {
            "n": len(g),
            "flagged": flagged,
            "rate": ratio(flagged, len(g)),
            "label_counts": dict(sorted(Counter(g["ppw_label"]).items())),
        }
    return dict(sorted(out.items()))


def _parse_leading_tonnage(val: Any) -> float:
    if is_missing(val):
        return np.nan
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)", str(val))
    if not m:
        return np.nan
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return np.nan


def evaluate_supplementary_v2(
    df: pd.DataFrame,
    preds_v2: pd.DataFrame,
    extra_keys: list[str],
    benchmark: str,
) -> dict[str, Any]:
    """Summarize non-v1 v2 columns and exploratory archival checks (separated from primary)."""
    n = len(df)
    if n == 0 or preds_v2.empty:
        return {"exploratory_v2_only": True, "n_rows": n, "nonnull_counts": {}, "checks": {}}
    nonnull = {}
    for k in sorted(set(extra_keys)):
        if k in preds_v2.columns:
            nonnull[k] = int(sum(1 for v in preds_v2[k].tolist() if not is_missing(v)))
    checks: dict[str, Any] = {}
    if "tonnage" in preds_v2.columns:
        pred_t = coerce_float_array(preds_v2["tonnage"].tolist())
        pv = np.isfinite(pred_t)
        if benchmark == "auckland" and "Gross Tonnage" in df.columns:
            ref_t = pd.to_numeric(df["Gross Tonnage"], errors="coerce").to_numpy(dtype=np.float64)
        elif benchmark == "rulet_awois" and "ref_gross_tonnage_raw" in df.columns:
            ref_t = np.array(
                [_parse_leading_tonnage(v) for v in df["ref_gross_tonnage_raw"].tolist()],
                dtype=np.float64,
            )
        else:
            ref_t = np.full(n, np.nan)
        rv = np.isfinite(ref_t) & (ref_t > 0)
        exact = rv & pv & (np.round(ref_t) == np.round(pred_t))
        rel1 = rv & pv & (np.abs(ref_t - pred_t) / np.maximum(ref_t, 1.0) <= 0.01)
        checks["tonnage_exact"] = _panel_counts(rv, pv, exact)
        checks["tonnage_within_1pct"] = _panel_counts(rv, pv, rel1)
    if benchmark == "auckland" and "survivors" in preds_v2.columns and "Survivors" in df.columns:
        ref_s = coerce_int_array(df["Survivors"].tolist())
        pred_s = coerce_int_array(preds_v2["survivors"].tolist())
        rv = np.isfinite(ref_s)
        pv = np.isfinite(pred_s)
        checks["survivors_exact_numeric_only"] = _panel_counts(rv, pv, rv & pv & (ref_s == pred_s))
    return {
        "exploratory_v2_only": True,
        "n_rows": n,
        "v1_fields_nonnull_counts": {
            k: int(sum(1 for v in _col_or_none(preds_v2, k, n) if not is_missing(v)))
            for k in V1_FIELDS
        },
        "extra_fields_nonnull_counts": nonnull,
        "checks": checks,
    }
