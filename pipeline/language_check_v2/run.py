"""CLI runner for independent Phase 1B Block B documentary evaluation.

Strictly offline, read-only on raw/interim inputs, max 2 CPU threads, zero
Modal/network/model execution, zero access to ``data/restricted/``, and zero
coordinates written to any artifact.

When invoked with ``--baseline-only``, NEVER imports ``pipeline.phase1b.fields``.
"""

from __future__ import annotations

import os

for _env_var in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "PYARROW_IO_THREAD_COUNT",
):
    os.environ.setdefault(_env_var, "1")

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from pipeline.historical_check.acquire_rulet import sha256_file
from pipeline.language_check_v2.adapters import (
    DEFAULT_READER_PATH,
    DEFAULT_TEXT_INDEX_PATH,
    DEFAULT_V2_MODULE,
    V1_FIELDS,
    ArchivedReader,
    SystemAdapter,
    build_systems,
    is_missing,
    is_ppw_flagged,
    load_archived_reader,
    load_v2_hooks,
    predict_dataframe,
)
from pipeline.language_check_v2.cohorts import CohortsBundle, load_all_cohorts
from pipeline.language_check_v2.metrics import (
    STRUCTURAL_NON_PPW_STRATA,
    build_bootstrap_design,
    compare_field_pair,
    compare_ppw_binary_pair,
    evaluate_auckland_predictions,
    evaluate_rulet_awois_predictions,
    evaluate_supplementary_v2,
    prepare_auckland_references,
    prepare_rulet_awois_references,
    ratio,
    score_auckland_ppw_structural,
    score_field_arrays,
    score_ppw_binary,
)
from pipeline.language_check_v2.report import render_report

DEFAULT_OUT_DIR = Path("data/interim/language_check_v2")
DEFAULT_REPORT_PATH = Path("research/audits/LANGUAGE_CHECK_V2.md")
FORBIDDEN_COORD_KEYS = frozenset(
    {
        "lat",
        "lon",
        "lng",
        "latitude",
        "longitude",
        "position latitude",
        "position longitude",
    }
)
COORD_PAIR_RE = re.compile(
    r"(?:\d{1,3}[°º]\s*\d{1,2}['′]|\b-?\d{1,2}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}\b)"
)
RESTRICTED_PATH_RE = re.compile(r"data/restricted/dossiers", re.I)


def write_deterministic_json(path: Path, payload: dict[str, Any]) -> str:
    data = (
        json.dumps(
            payload,
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return sha256_file(path)


def write_deterministic_csv(
    path: Path, rows: list[dict[str, Any]], columns: list[str]
) -> str:
    df = pd.DataFrame(rows, columns=columns)
    data = df.to_csv(index=False, lineterminator="\n").encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return sha256_file(path)


def write_deterministic_text(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    tmp.replace(path)
    return sha256_file(path)


def assert_coordinate_free_payload(obj: Any, path: str = "$") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).strip().lower()
            if kl in FORBIDDEN_COORD_KEYS:
                raise ValueError(f"Forbidden coordinate key {k!r} at {path}")
            assert_coordinate_free_payload(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            assert_coordinate_free_payload(item, f"{path}[{i}]")
    elif isinstance(obj, str):
        if COORD_PAIR_RE.search(obj):
            raise ValueError(f"Possible coordinate string detected at {path}")
        if RESTRICTED_PATH_RE.search(obj):
            raise ValueError(f"Forbidden restricted path reference at {path}")


def _system_pairs(systems: list[SystemAdapter]) -> list[tuple[str, str]]:
    names = [s.name for s in systems]
    candidates = [
        ("deterministic", "legacy_qwen4b"),
        ("deterministic", "legacy_qwen4b_raw"),
        ("legacy_qwen4b", "legacy_qwen4b_raw"),
        ("deterministic", "v2"),
        ("legacy_qwen4b", "v2"),
        ("legacy_qwen4b_raw", "v2"),
    ]
    return [(a, b) for a, b in candidates if a in names and b in names]


def _changed_counts(
    preds_masked: pd.DataFrame, preds_unmasked: pd.DataFrame
) -> dict[str, int]:
    out: dict[str, int] = {}
    if len(preds_masked) != len(preds_unmasked) or len(preds_masked) == 0:
        return {k: 0 for k in V1_FIELDS}
    for k in V1_FIELDS:
        a = preds_masked[k].tolist() if k in preds_masked.columns else [None] * len(preds_masked)
        b = preds_unmasked[k].tolist() if k in preds_unmasked.columns else [None] * len(preds_unmasked)
        changed = 0
        for va, vb in zip(a, b):
            a_na = va is None or (not isinstance(va, (str, list, dict)) and pd.isna(va))
            b_na = vb is None or (not isinstance(vb, (str, list, dict)) and pd.isna(vb))
            if a_na and b_na:
                continue
            if a_na != b_na or va != vb:
                changed += 1
        out[k] = changed
    return out


def _evaluate_field_cohort(
    df: pd.DataFrame,
    cohort_name: str,
    benchmark: str,
    systems: list[SystemAdapter],
    *,
    n_boot: int,
    seed: int,
    coverage_log: list[dict[str, Any]],
    supplementary_v2: dict[str, Any],
    collect_supp: bool = False,
) -> tuple[dict[str, Any], dict[str, dict[str, pd.DataFrame]]]:
    design = build_bootstrap_design(
        df["cluster_id"].tolist() if len(df) else [],
        n_boot=n_boot,
        base_seed=seed,
        label=f"{benchmark}:{cohort_name}",
    )
    refs = (
        prepare_auckland_references(df)
        if benchmark == "auckland"
        else prepare_rulet_awois_references(df)
    )
    eval_fn = (
        (lambda p: evaluate_auckland_predictions(refs, p, df))
        if benchmark == "auckland"
        else (lambda p: evaluate_rulet_awois_predictions(refs, p))
    )

    preds_by_mode: dict[str, dict[str, pd.DataFrame]] = {"masked": {}, "unmasked": {}}
    mode_results: dict[str, Any] = {}
    sys_map = {s.name: s for s in systems}

    for mode, masked in (("masked", True), ("unmasked", False)):
        active = [s for s in systems if masked or s.supports_structured]
        arrays_by_sys: dict[str, dict[str, Any]] = {}
        sys_out: dict[str, Any] = {}

        for sys_adapter in active:
            preds, cov, extra_keys = predict_dataframe(
                df, sys_adapter, masked=masked, cohort_name=f"{benchmark}:{cohort_name}"
            )
            preds_by_mode[mode][sys_adapter.name] = preds
            coverage_log.append(cov)
            farrays = eval_fn(preds)
            arrays_by_sys[sys_adapter.name] = farrays
            fields_scored = {
                fname: score_field_arrays(
                    fa,
                    design,
                    in_schema=(fa.base_field in sys_adapter.schema_fields),
                )
                for fname, fa in farrays.items()
            }
            evaluated_bases = {fa.base_field for fa in farrays.values()}
            non_eval_counts = {
                f: int(
                    sum(1 for v in preds[f].tolist() if not is_missing(v))
                )
                if f in preds.columns and len(preds)
                else 0
                for f in V1_FIELDS
                if f not in evaluated_bases and f in sys_adapter.schema_fields
            }
            sys_out[sys_adapter.name] = {
                "fields": fields_scored,
                "unevaluable_v1_field_pred_counts": non_eval_counts,
            }
            if collect_supp and sys_adapter.name == "v2":
                supplementary_v2[f"{benchmark}:{cohort_name}:{mode}"] = (
                    evaluate_supplementary_v2(df, preds, extra_keys, benchmark)
                )

        paired_out: dict[str, Any] = {}
        for a, b in _system_pairs(active):
            sa, sb = sys_map[a], sys_map[b]
            pblk: dict[str, Any] = {}
            for fname, fa_a in arrays_by_sys[a].items():
                if (
                    fa_a.base_field not in sa.schema_fields
                    or fa_a.base_field not in sb.schema_fields
                ):
                    continue
                fa_b = arrays_by_sys[b][fname]
                fcomp: dict[str, Any] = {
                    "all_ref": compare_field_pair(
                        fa_a, fa_b, design, slice_name="all_ref"
                    )
                }
                if fa_a.in_text is not None:
                    fcomp["in_text"] = compare_field_pair(
                        fa_a, fa_b, design, slice_name="in_text"
                    )
                pblk[fname] = fcomp
            paired_out[f"{b}__minus__{a}"] = pblk

        mode_results[mode] = {"systems": sys_out, "paired_bootstrap": paired_out}

    changed = {
        s.name: _changed_counts(
            preds_by_mode["masked"][s.name], preds_by_mode["unmasked"][s.name]
        )
        for s in systems
        if s.supports_structured
    }
    res = {
        "cohort": cohort_name,
        "n_records": len(df),
        "n_unique_narratives": int(df["narrative_hash"].dropna().nunique()) if len(df) else 0,
        "n_clusters": design.n_clusters,
        "masked": mode_results["masked"],
        "unmasked": mode_results["unmasked"],
        "structured_vs_masked_changed_rows": changed,
    }
    return res, preds_by_mode


def _ppw_flags(preds: pd.DataFrame) -> tuple[np.ndarray, list[str]]:
    if preds.empty or "ppw_risk_proxy" not in preds.columns:
        return np.zeros(len(preds), dtype=bool), []
    raw = preds["ppw_risk_proxy"].tolist()
    flags = np.array([is_ppw_flagged(v) for v in raw], dtype=bool)
    labels = [str(v) for v in raw if is_ppw_flagged(v)]
    return flags, labels


def _evaluate_rulet_ppw(
    bundle: CohortsBundle,
    systems: list[SystemAdapter],
    *,
    n_boot: int,
    seed: int,
    coverage_log: list[dict[str, Any]],
) -> dict[str, Any]:
    ppw_systems = [s for s in systems if "ppw_risk_proxy" in s.schema_fields]
    pairs = _system_pairs(ppw_systems)
    by_source: dict[str, Any] = {}

    for src, blk in bundle.rulet_ppw.items():
        m_pc, st_pc = blk["priority_clean_36"]
        m_pa, st_pa = blk["priority_master_87"]
        m_ap, st_ap = blk["appendix_a"]
        clusters = blk.get("clusters", {})

        src_out: dict[str, Any] = {
            "linkage": {
                "priority_clean_36_only": st_pc,
                "priority_master_87_stratified": st_pa,
                "appendix_a_screened_out": st_ap,
            }
        }
        for mode, masked in (("masked", True), ("unmasked", False)):
            sys_out: dict[str, Any] = {}
            flags_store: dict[str, dict[str, np.ndarray]] = {}

            for sys_adapter in ppw_systems:
                p_pc, cov_pc, _ = predict_dataframe(
                    m_pc, sys_adapter, masked=masked, cohort_name=f"rulet_ppw:{src}:clean_36"
                )
                p_pa, cov_pa, _ = predict_dataframe(
                    m_pa, sys_adapter, masked=masked, cohort_name=f"rulet_ppw:{src}:master_87"
                )
                p_ap, cov_ap, _ = predict_dataframe(
                    m_ap, sys_adapter, masked=masked, cohort_name=f"rulet_ppw:{src}:appendix_a"
                )
                coverage_log.extend([cov_pc, cov_pa, cov_ap])

                f_pc, l_pc = _ppw_flags(p_pc)
                f_pa, l_pa = _ppw_flags(p_pa)
                f_ap, l_ap = _ppw_flags(p_ap)
                flags_store[sys_adapter.name] = {
                    "clean_36": f_pc,
                    "master_87": f_pa,
                    "appendix_a": f_ap,
                }

                by_prov: dict[str, Any] = {}
                if len(m_pa):
                    for strat, idx in m_pa.groupby("stratum").groups.items():
                        idx_arr = np.asarray(list(idx), dtype=int)
                        nf = int(f_pa[idx_arr].sum())
                        by_prov[str(strat)] = {
                            "n_matched": int(len(idx_arr)),
                            "flagged": nf,
                            "recall": ratio(nf, len(idx_arr)),
                            "label_counts": dict(
                                sorted(
                                    Counter(
                                        str(p_pa["ppw_risk_proxy"].iloc[i])
                                        for i in idx_arr
                                        if f_pa[i]
                                    ).items()
                                )
                            ),
                        }

                by_cat: dict[str, Any] = {}
                if len(m_ap):
                    for cat_lbl, idx in m_ap.groupby("stratum").groups.items():
                        idx_arr = np.asarray(list(idx), dtype=int)
                        nf = int(f_ap[idx_arr].sum())
                        by_cat[str(cat_lbl)] = {
                            "n_matched": int(len(idx_arr)),
                            "flagged": nf,
                            "fpr": ratio(nf, len(idx_arr)),
                            "label_counts": dict(
                                sorted(
                                    Counter(
                                        str(p_ap["ppw_risk_proxy"].iloc[i])
                                        for i in idx_arr
                                        if f_ap[i]
                                    ).items()
                                )
                            ),
                        }

                cluster_check: dict[str, Any] = {}
                for cl_name, cl_df in clusters.items():
                    if cl_df.empty:
                        cluster_check[cl_name] = {
                            "n_entities": 0,
                            "n_multi_record_entities": 0,
                            "cluster_flagged": 0,
                            "cluster_rate": None,
                        }
                        continue
                    flagged_wids = set()
                    for cr in cl_df.itertuples(index=False):
                        pred, _ = sys_adapter.predict_row(cr, masked)
                        if is_ppw_flagged(pred.get("ppw_risk_proxy")):
                            flagged_wids.add(cr.wreck_id)
                    n_ent = int(cl_df["wreck_id"].nunique())
                    n_multi = int((cl_df.groupby("wreck_id").size() > 1).sum())
                    cluster_check[cl_name] = {
                        "n_entities": n_ent,
                        "n_multi_record_entities": n_multi,
                        "cluster_flagged": len(flagged_wids),
                        "cluster_rate": ratio(len(flagged_wids), n_ent),
                    }

                sys_out[sys_adapter.name] = {
                    "priority_clean_36_only": {
                        "n_matched": len(m_pc),
                        "flagged": int(f_pc.sum()),
                        "recall": ratio(int(f_pc.sum()), len(m_pc)),
                        "label_counts": dict(sorted(Counter(l_pc).items())),
                    },
                    "priority_master_87_stratified": {
                        "n_matched": len(m_pa),
                        "flagged": int(f_pa.sum()),
                        "recall": ratio(int(f_pa.sum()), len(m_pa)),
                        "label_counts": dict(sorted(Counter(l_pa).items())),
                        "by_packet_provenance": dict(sorted(by_prov.items())),
                    },
                    "appendix_a_screened_out": {
                        "n_matched": len(m_ap),
                        "flagged": int(f_ap.sum()),
                        "fpr": ratio(int(f_ap.sum()), len(m_ap)),
                        "label_counts": dict(sorted(Counter(l_ap).items())),
                        "by_removal_category": dict(sorted(by_cat.items())),
                    },
                    "entity_cluster_rescue_check": cluster_check,
                }

            # Binary classification (Priority vs Appendix A all & structural-only)
            binary_out: dict[str, Any] = {}
            struct_mask = (
                m_ap["stratum"].isin(STRUCTURAL_NON_PPW_STRATA).to_numpy()
                if len(m_ap)
                else np.zeros(0, dtype=bool)
            )
            for p_name, p_df in (("clean_36", m_pc), ("master_87", m_pa)):
                for n_name, n_idx in (
                    ("appendix_a_all", np.arange(len(m_ap), dtype=int)),
                    ("appendix_a_structural_only", np.flatnonzero(struct_mask)),
                ):
                    comp_key = f"{p_name}__vs__{n_name}"
                    pos_clusters = p_df["cluster_id"].tolist() if len(p_df) else []
                    neg_clusters = (
                        m_ap["cluster_id"].iloc[n_idx].tolist() if len(n_idx) else []
                    )
                    pos_rids = set(p_df["rid"].tolist()) if len(p_df) else set()
                    neg_rids = (
                        set(m_ap["rid"].iloc[n_idx].tolist()) if len(n_idx) else set()
                    )
                    shared_cl = len(set(pos_clusters) & set(neg_clusters))
                    shared_rid = len(pos_rids & neg_rids)
                    is_pos = np.concatenate(
                        [
                            np.ones(len(p_df), dtype=bool),
                            np.zeros(len(n_idx), dtype=bool),
                        ]
                    )
                    design = build_bootstrap_design(
                        pos_clusters + neg_clusters,
                        n_boot=n_boot,
                        base_seed=seed,
                        label=f"rulet_ppw:{src}:{comp_key}",
                    )
                    bsys: dict[str, Any] = {}
                    combo_flags: dict[str, np.ndarray] = {}
                    for sys_adapter in ppw_systems:
                        fp = flags_store[sys_adapter.name][p_name]
                        fn = (
                            flags_store[sys_adapter.name]["appendix_a"][n_idx]
                            if len(n_idx)
                            else np.zeros(0, dtype=bool)
                        )
                        cf = np.concatenate([fp, fn])
                        combo_flags[sys_adapter.name] = cf
                        bsys[sys_adapter.name] = score_ppw_binary(
                            is_pos,
                            cf,
                            design,
                            n_shared_clusters_pos_neg=shared_cl,
                            n_shared_rids_pos_neg=shared_rid,
                        )
                    bpaired = {
                        f"{b}__minus__{a}": compare_ppw_binary_pair(
                            is_pos, combo_flags[a], combo_flags[b], design
                        )
                        for a, b in pairs
                    }
                    binary_out[comp_key] = {
                        "priority_group": p_name,
                        "negative_group": n_name,
                        "systems": bsys,
                        "paired_bootstrap": bpaired,
                    }

            src_out[mode] = {"systems": sys_out, "binary": binary_out}
        by_source[src] = src_out

    return {
        "by_source": by_source,
        "catalog_structural_base_rates": bundle.rulet_catalog_base_rates,
    }


def _export_artifacts(
    summary: dict[str, Any],
    inputs_sha256: dict[str, str],
    out_dir: Path,
    report_path: Path | None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, dict[str, Any]] = {}

    def reg(path: Path, digest: str, rows: int | None = None) -> None:
        outputs[path.name] = {
            "path": str(path),
            "bytes": path.stat().st_size,
            "sha256": digest,
            **({"rows": rows} if rows is not None else {}),
        }

    # 1. Auckland field metrics
    af_cols = [
        "cohort",
        "mode",
        "system",
        "field",
        "base_field",
        "is_variant",
        "n_records",
        "n_clusters",
        "n_ref",
        "n_clusters_with_ref",
        "n_pred_on_ref",
        "n_abstain_on_ref",
        "abstain_rate",
        "n_agree",
        "n_mismatch",
        "doc_precision",
        "doc_precision_ci_low_95",
        "doc_precision_ci_high_95",
        "doc_recall",
        "doc_recall_ci_low_95",
        "doc_recall_ci_high_95",
        "doc_f1",
        "doc_f1_ci_low_95",
        "doc_f1_ci_high_95",
        "n_pred_on_missing_or_excluded_ref",
        "in_text_n_ref",
        "in_text_n_pred",
        "in_text_n_agree",
        "in_text_doc_precision",
        "in_text_doc_recall",
        "in_text_doc_f1",
        "not_in_text_n_ref",
        "not_in_text_n_pred",
        "not_in_text_n_abstain",
    ]

    def field_rows_for(cohort_blk: dict[str, Any], cohort_name: str) -> list[dict[str, Any]]:
        rows = []
        for mode in ("masked", "unmasked"):
            for sname, sblk in cohort_blk[mode]["systems"].items():
                for fname, m in sblk["fields"].items():
                    if not m.get("in_model_schema", True):
                        continue
                    b95 = m.get("bootstrap_95", {})
                    it = m.get("in_text") or {}
                    nit = m.get("not_in_text") or {}
                    rows.append(
                        {
                            "cohort": cohort_name,
                            "mode": mode,
                            "system": sname,
                            "field": fname,
                            "base_field": m["base_field"],
                            "is_variant": m["is_variant"],
                            "n_records": cohort_blk["n_records"],
                            "n_clusters": cohort_blk["n_clusters"],
                            "n_ref": m["n_ref"],
                            "n_clusters_with_ref": m["n_clusters_with_ref"],
                            "n_pred_on_ref": m["n_pred_on_ref"],
                            "n_abstain_on_ref": m["n_abstain_on_ref"],
                            "abstain_rate": m["abstain_rate"],
                            "n_agree": m["n_agree"],
                            "n_mismatch": m["n_mismatch"],
                            "doc_precision": m["doc_precision"],
                            "doc_precision_ci_low_95": b95.get("doc_precision", {}).get("ci_low_95"),
                            "doc_precision_ci_high_95": b95.get("doc_precision", {}).get("ci_high_95"),
                            "doc_recall": m["doc_recall"],
                            "doc_recall_ci_low_95": b95.get("doc_recall", {}).get("ci_low_95"),
                            "doc_recall_ci_high_95": b95.get("doc_recall", {}).get("ci_high_95"),
                            "doc_f1": m["doc_f1"],
                            "doc_f1_ci_low_95": b95.get("doc_f1", {}).get("ci_low_95"),
                            "doc_f1_ci_high_95": b95.get("doc_f1", {}).get("ci_high_95"),
                            "n_pred_on_missing_or_excluded_ref": m[
                                "n_pred_on_missing_or_excluded_ref"
                            ],
                            "in_text_n_ref": it.get("n_ref"),
                            "in_text_n_pred": it.get("n_pred_on_ref"),
                            "in_text_n_agree": it.get("n_agree"),
                            "in_text_doc_precision": it.get("doc_precision"),
                            "in_text_doc_recall": it.get("doc_recall"),
                            "in_text_doc_f1": it.get("doc_f1"),
                            "not_in_text_n_ref": nit.get("n_ref"),
                            "not_in_text_n_pred": nit.get("n_pred_on_ref"),
                            "not_in_text_n_abstain": nit.get("n_abstain_on_ref"),
                        }
                    )
        return rows

    pb_cols = [
        "cohort",
        "mode",
        "pair",
        "field",
        "base_field",
        "is_variant",
        "slice",
        "metric",
        "n_ref",
        "n_clusters_total",
        "n_clusters_with_ref",
        "n_pred_a",
        "n_pred_b",
        "n_both_agree",
        "n_b_only_agree",
        "n_a_only_agree",
        "n_rows_pred_value_changed",
        "value_a",
        "value_b",
        "delta",
        "ci_low_95",
        "ci_high_95",
        "p_two_sided",
        "n_boot_defined",
        "n_boot_total",
    ]

    def paired_rows_for(cohort_blk: dict[str, Any], cohort_name: str) -> list[dict[str, Any]]:
        rows = []
        for mode in ("masked", "unmasked"):
            for pair_key, pblk in sorted(cohort_blk[mode]["paired_bootstrap"].items()):
                for fname, fblk in sorted(pblk.items()):
                    for sname, item in sorted(fblk.items()):
                        for mname in ("doc_precision", "doc_recall", "doc_f1"):
                            ms = item["metrics"][mname]
                            rows.append(
                                {
                                    "cohort": cohort_name,
                                    "mode": mode,
                                    "pair": pair_key,
                                    "field": fname,
                                    "base_field": item["base_field"],
                                    "is_variant": item["is_variant"],
                                    "slice": sname,
                                    "metric": mname,
                                    "n_ref": item["n_ref"],
                                    "n_clusters_total": item["n_clusters_total"],
                                    "n_clusters_with_ref": item["n_clusters_with_ref"],
                                    "n_pred_a": item["n_pred_a"],
                                    "n_pred_b": item["n_pred_b"],
                                    "n_both_agree": item["n_both_agree"],
                                    "n_b_only_agree": item["n_b_only_agree"],
                                    "n_a_only_agree": item["n_a_only_agree"],
                                    "n_rows_pred_value_changed": item[
                                        "n_rows_pred_value_changed"
                                    ],
                                    **ms,
                                }
                            )
        return rows

    af_rows: list[dict[str, Any]] = []
    apb_rows: list[dict[str, Any]] = []
    for ck, cblk in summary["auckland"]["cohorts"].items():
        af_rows.extend(field_rows_for(cblk, ck))
        apb_rows.extend(paired_rows_for(cblk, ck))

    p = out_dir / "auckland_field_metrics.csv"
    reg(p, write_deterministic_csv(p, af_rows, af_cols), len(af_rows))
    p = out_dir / "auckland_paired_bootstrap.csv"
    reg(p, write_deterministic_csv(p, apb_rows, pb_cols), len(apb_rows))

    # 2. RULET AWOIS field metrics & paired bootstrap
    ra_rows = field_rows_for(summary["rulet_awois"], "rulet_awois_clean")
    rapb_rows = paired_rows_for(summary["rulet_awois"], "rulet_awois_clean")
    p = out_dir / "rulet_awois_field_metrics.csv"
    reg(p, write_deterministic_csv(p, ra_rows, af_cols), len(ra_rows))
    p = out_dir / "rulet_awois_paired_bootstrap.csv"
    reg(p, write_deterministic_csv(p, rapb_rows, pb_cols), len(rapb_rows))

    # 3. RULET PPW metrics
    ppw_rows = []
    ppw_bin_rows = []
    ppw_pb_rows = []
    for src, sblk in summary["rulet_ppw"]["by_source"].items():
        for mode in ("masked", "unmasked"):
            for sname, d in sblk[mode]["systems"].items():
                pc = d["priority_clean_36_only"]
                ppw_rows.append(
                    {
                        "source": src,
                        "mode": mode,
                        "system": sname,
                        "benchmark_group": "priority_clean_36_only",
                        "stratum": "clean_packet_36",
                        "n_matched": pc["n_matched"],
                        "flagged": pc["flagged"],
                        "rate": pc["recall"],
                        "rate_kind": "recall",
                    }
                )
                pa = d["priority_master_87_stratified"]
                ppw_rows.append(
                    {
                        "source": src,
                        "mode": mode,
                        "system": sname,
                        "benchmark_group": "priority_master_87_all",
                        "stratum": "all_87_master_table_3_7",
                        "n_matched": pa["n_matched"],
                        "flagged": pa["flagged"],
                        "rate": pa["recall"],
                        "rate_kind": "recall",
                    }
                )
                for strat, g in sorted(pa["by_packet_provenance"].items()):
                    ppw_rows.append(
                        {
                            "source": src,
                            "mode": mode,
                            "system": sname,
                            "benchmark_group": "priority_master_87_by_packet_prov",
                            "stratum": strat,
                            "n_matched": g["n_matched"],
                            "flagged": g["flagged"],
                            "rate": g["recall"],
                            "rate_kind": "recall",
                        }
                    )
                ap = d["appendix_a_screened_out"]
                ppw_rows.append(
                    {
                        "source": src,
                        "mode": mode,
                        "system": sname,
                        "benchmark_group": "appendix_a_screened_out_all",
                        "stratum": "all_numbered_districts",
                        "n_matched": ap["n_matched"],
                        "flagged": ap["flagged"],
                        "rate": ap["fpr"],
                        "rate_kind": "fpr",
                    }
                )
                for cat_lbl, g in sorted(ap["by_removal_category"].items()):
                    ppw_rows.append(
                        {
                            "source": src,
                            "mode": mode,
                            "system": sname,
                            "benchmark_group": "appendix_a_by_removal_category",
                            "stratum": cat_lbl,
                            "n_matched": g["n_matched"],
                            "flagged": g["flagged"],
                            "rate": g["fpr"],
                            "rate_kind": "fpr",
                        }
                    )
            for comp_key, cdata in sorted(sblk[mode]["binary"].items()):
                for sname, b in cdata["systems"].items():
                    b95 = b["bootstrap_95"]
                    ppw_bin_rows.append(
                        {
                            "source": src,
                            "mode": mode,
                            "comparison": comp_key,
                            "priority_group": cdata["priority_group"],
                            "negative_group": cdata["negative_group"],
                            "system": sname,
                            "n_pos": b["n_pos"],
                            "n_neg": b["n_neg"],
                            "n_clusters_total": b["n_clusters_total"],
                            "n_shared_clusters_pos_neg": b["n_shared_clusters_pos_neg"],
                            "tp": b["tp"],
                            "fn": b["fn"],
                            "fp": b["fp"],
                            "tn": b["tn"],
                            "ppw_precision": b["ppw_precision"],
                            "ppw_precision_ci_low_95": b95["ppw_precision"]["ci_low_95"],
                            "ppw_precision_ci_high_95": b95["ppw_precision"]["ci_high_95"],
                            "ppw_recall": b["ppw_recall"],
                            "ppw_recall_ci_low_95": b95["ppw_recall"]["ci_low_95"],
                            "ppw_recall_ci_high_95": b95["ppw_recall"]["ci_high_95"],
                            "ppw_fpr": b["ppw_fpr"],
                            "ppw_fpr_ci_low_95": b95["ppw_fpr"]["ci_low_95"],
                            "ppw_fpr_ci_high_95": b95["ppw_fpr"]["ci_high_95"],
                            "ppw_f1": b["ppw_f1"],
                            "ppw_f1_ci_low_95": b95["ppw_f1"]["ci_low_95"],
                            "ppw_f1_ci_high_95": b95["ppw_f1"]["ci_high_95"],
                        }
                    )
                for pair_key, item in sorted(cdata["paired_bootstrap"].items()):
                    for mname in ("ppw_precision", "ppw_recall", "ppw_fpr", "ppw_f1"):
                        ppw_pb_rows.append(
                            {
                                "source": src,
                                "mode": mode,
                                "comparison": comp_key,
                                "pair": pair_key,
                                "metric": mname,
                                "n_pos": item["n_pos"],
                                "n_neg": item["n_neg"],
                                "n_clusters_total": item["n_clusters_total"],
                                "pos_b_only_flagged": item["pos_b_only_flagged"],
                                "pos_a_only_flagged": item["pos_a_only_flagged"],
                                "neg_b_only_flagged": item["neg_b_only_flagged"],
                                "neg_a_only_flagged": item["neg_a_only_flagged"],
                                **item["metrics"][mname],
                            }
                        )

    p = out_dir / "rulet_ppw_metrics.csv"
    reg(
        p,
        write_deterministic_csv(
            p,
            ppw_rows,
            [
                "source",
                "mode",
                "system",
                "benchmark_group",
                "stratum",
                "n_matched",
                "flagged",
                "rate",
                "rate_kind",
            ],
        ),
        len(ppw_rows),
    )
    p = out_dir / "rulet_ppw_binary_metrics.csv"
    reg(
        p,
        write_deterministic_csv(
            p,
            ppw_bin_rows,
            [
                "source",
                "mode",
                "comparison",
                "priority_group",
                "negative_group",
                "system",
                "n_pos",
                "n_neg",
                "n_clusters_total",
                "n_shared_clusters_pos_neg",
                "tp",
                "fn",
                "fp",
                "tn",
                "ppw_precision",
                "ppw_precision_ci_low_95",
                "ppw_precision_ci_high_95",
                "ppw_recall",
                "ppw_recall_ci_low_95",
                "ppw_recall_ci_high_95",
                "ppw_fpr",
                "ppw_fpr_ci_low_95",
                "ppw_fpr_ci_high_95",
                "ppw_f1",
                "ppw_f1_ci_low_95",
                "ppw_f1_ci_high_95",
            ],
        ),
        len(ppw_bin_rows),
    )
    p = out_dir / "rulet_ppw_paired_bootstrap.csv"
    reg(
        p,
        write_deterministic_csv(
            p,
            ppw_pb_rows,
            [
                "source",
                "mode",
                "comparison",
                "pair",
                "metric",
                "n_pos",
                "n_neg",
                "n_clusters_total",
                "pos_b_only_flagged",
                "pos_a_only_flagged",
                "neg_b_only_flagged",
                "neg_a_only_flagged",
                "value_a",
                "value_b",
                "delta",
                "ci_low_95",
                "ci_high_95",
                "p_two_sided",
                "n_boot_defined",
                "n_boot_total",
            ],
        ),
        len(ppw_pb_rows),
    )

    # 4. Auckland PPW structural
    appw_rows = []
    for mode in ("masked", "unmasked"):
        for sname, sdict in summary["auckland"]["secondary_ukho_ppw_structural"][mode].items():
            for st, g in sorted(sdict.items()):
                appw_rows.append(
                    {
                        "mode": mode,
                        "system": sname,
                        "stratum": st,
                        "n": g["n"],
                        "flagged": g["flagged"],
                        "rate": g["rate"],
                    }
                )
    p = out_dir / "auckland_ppw_structural.csv"
    reg(
        p,
        write_deterministic_csv(
            p, appw_rows, ["mode", "system", "stratum", "n", "flagged", "rate"]
        ),
        len(appw_rows),
    )

    # 5. Proposal coverage
    cov_cols = [
        "system",
        "cohort",
        "mode",
        "n_rows",
        "n_nonempty_narratives",
        "n_unique_nonempty_hashes",
        "n_in_store",
        "n_nonempty_payload",
        "n_empty_payload",
        "n_rejected",
        "n_missing",
    ]
    p = out_dir / "proposal_coverage.csv"
    reg(
        p,
        write_deterministic_csv(p, summary["proposal_coverage"], cov_cols),
        len(summary["proposal_coverage"]),
    )

    # 6. Master summary JSON
    assert_coordinate_free_payload(summary)
    p_sum = out_dir / "summary.json"
    reg(p_sum, write_deterministic_json(p_sum, summary))

    manifest: dict[str, Any] = {
        "schema": "language-check-v2-manifest/1.0",
        "coordinate_free_aggregate_only": True,
        "config": summary["config"],
        "inputs_sha256": dict(sorted(inputs_sha256.items())),
        "outputs": dict(sorted(outputs.items())),
    }
    if report_path is not None:
        md = render_report(summary, manifest)
        if COORD_PAIR_RE.search(md) or RESTRICTED_PATH_RE.search(md):
            raise ValueError("Coordinate or restricted path detected in Markdown report")
        rep_sha = write_deterministic_text(report_path, md)
        manifest["report"] = {
            "path": str(report_path),
            "bytes": report_path.stat().st_size,
            "sha256": rep_sha,
        }

    p_man = out_dir / "MANIFEST.json"
    write_deterministic_json(p_man, manifest)
    return manifest


def run_evaluation(
    *,
    baseline_only: bool = False,
    v2_module: str = DEFAULT_V2_MODULE,
    v2_hooks_override: tuple[Callable, dict[str, dict[str, Any]], dict[str, Any]] | None = None,
    reader_path: Path = DEFAULT_READER_PATH,
    text_index_path: Path | None = DEFAULT_TEXT_INDEX_PATH,
    out_dir: Path = DEFAULT_OUT_DIR,
    report_path: Path | None = DEFAULT_REPORT_PATH,
    n_boot: int = 2000,
    seed: int = 20261215,
    include_raw_4b: bool = True,
    skip_sensitivities: bool = False,
    bundle: CohortsBundle | None = None,
    archived_reader: ArchivedReader | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run full Block B evaluation and write deterministic artifacts."""
    if archived_reader is None:
        archived_reader = load_archived_reader(reader_path, text_index_path)

    v2_hooks = None
    v2_meta = None
    if not baseline_only:
        if v2_hooks_override is not None:
            ex_fn, props, v2_meta = v2_hooks_override
            v2_hooks = (ex_fn, props)
        else:
            ex_fn, props, v2_meta = load_v2_hooks(v2_module)
            v2_hooks = (ex_fn, props)

    systems = build_systems(
        archived_reader, include_raw_4b=include_raw_4b, v2_hooks=v2_hooks
    )
    if bundle is None:
        bundle = load_all_cohorts()

    inputs_sha = dict(bundle.inputs_sha256)
    if reader_path.is_file():
        inputs_sha[str(reader_path)] = sha256_file(reader_path)
    if text_index_path is not None and text_index_path.is_file():
        inputs_sha[str(text_index_path)] = sha256_file(text_index_path)
    if v2_meta and v2_meta.get("module_file"):
        mf = Path(v2_meta["module_file"])
        if mf.is_file():
            inputs_sha[str(mf)] = sha256_file(mf)

    coverage_log: list[dict[str, Any]] = []
    supplementary_v2: dict[str, Any] = {}

    auck_cohorts_out: dict[str, Any] = {}
    prim_preds_by_mode: dict[str, dict[str, pd.DataFrame]] = {"masked": {}, "unmasked": {}}
    prim_key = "primary_strict_ukho_admitted_exact_date"
    cohort_items = (
        [(prim_key, bundle.auckland_cohorts[prim_key])]
        if skip_sensitivities
        else list(bundle.auckland_cohorts.items())
    )
    for cname, cdf in cohort_items:
        cres, pbm = _evaluate_field_cohort(
            cdf,
            cname,
            "auckland",
            systems,
            n_boot=n_boot,
            seed=seed,
            coverage_log=coverage_log,
            supplementary_v2=supplementary_v2,
            collect_supp=(cname == prim_key),
        )
        auck_cohorts_out[cname] = cres
        if cname == prim_key:
            prim_preds_by_mode = pbm

    auck_ppw_struct: dict[str, dict[str, Any]] = {"masked": {}, "unmasked": {}}
    prim_df = bundle.auckland_cohorts[prim_key]
    for mode in ("masked", "unmasked"):
        for s in systems:
            if "ppw_risk_proxy" in s.schema_fields and s.name in prim_preds_by_mode[mode]:
                auck_ppw_struct[mode][s.name] = score_auckland_ppw_structural(
                    prim_df, prim_preds_by_mode[mode][s.name]
                )

    rulet_awois_out, _ = _evaluate_field_cohort(
        bundle.rulet_awois_df,
        "rulet_awois_clean",
        "rulet_awois",
        systems,
        n_boot=n_boot,
        seed=seed,
        coverage_log=coverage_log,
        supplementary_v2=supplementary_v2,
        collect_supp=True,
    )
    rulet_awois_out["linkage"] = bundle.rulet_awois_linkage
    rulet_awois_out["awois_narrative_cues_diagnostic"] = bundle.rulet_awois_cues

    rulet_ppw_out = _evaluate_rulet_ppw(
        bundle, systems, n_boot=n_boot, seed=seed, coverage_log=coverage_log
    )

    summary: dict[str, Any] = {
        "schema": "language-check-v2/1.0",
        "coordinate_free_aggregate_only": True,
        "config": {
            "baseline_only": baseline_only,
            "v2_module": None if baseline_only else v2_module,
            "n_boot": n_boot,
            "seed": seed,
            "include_raw_4b": include_raw_4b,
            "skip_sensitivities": skip_sensitivities,
            "bootstrap_unit": "unique_narrative_sha256_cluster",
            "bootstrap_p_formula": "(2 * min(count(delta <= 0), count(delta >= 0)) + 1) / (n_boot_defined + 1)",
        },
        "systems": [
            {
                "name": s.name,
                "label": s.label,
                "is_diagnostic": s.is_diagnostic,
                "supports_structured": s.supports_structured,
                "schema_fields": sorted(s.schema_fields),
            }
            for s in systems
        ],
        "archived_reader": archived_reader.stats,
        "v2_meta": v2_meta,
        "proposal_coverage": coverage_log,
        "auckland": {
            "provenance_and_hygiene": bundle.auckland_audit,
            "linkage_funnels": bundle.auckland_funnels,
            "cohorts": auck_cohorts_out,
            "secondary_ukho_ppw_structural": auck_ppw_struct,
        },
        "rulet_awois": rulet_awois_out,
        "rulet_ppw": rulet_ppw_out,
        "rulet_metadata": {
            "master_report_audit": bundle.rulet_master_meta,
            "individual_pdf_provenance_audit": bundle.rulet_prov_summary,
        },
        "supplementary_v2": supplementary_v2,
    }
    manifest = _export_artifacts(summary, inputs_sha, out_dir, report_path)
    return summary, manifest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline-only",
        action="store_true",
        help="Run deterministic and archived Qwen3-4B baselines without importing pipeline.phase1b.fields.",
    )
    parser.add_argument(
        "--v2-module",
        default=DEFAULT_V2_MODULE,
        help=f"Dotted module path exposing extract_row and load_proposals (default: {DEFAULT_V2_MODULE}).",
    )
    parser.add_argument(
        "--reader-path",
        type=Path,
        default=DEFAULT_READER_PATH,
        help=f"Archived Qwen3-4B JSONL path (default: {DEFAULT_READER_PATH}).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"Output directory for aggregate CSV/JSON/MANIFEST (default: {DEFAULT_OUT_DIR}).",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help=f"Output Markdown audit report path (default: {DEFAULT_REPORT_PATH}).",
    )
    parser.add_argument(
        "--no-report",
        action="store_true",
        help="Skip writing the Markdown report.",
    )
    parser.add_argument(
        "--n-boot",
        type=int,
        default=2000,
        help="Paired cluster-bootstrap replicates per cohort (default: 2000; 0 disables).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20261215,
        help="Deterministic base RNG seed for cluster bootstrap (default: 20261215).",
    )
    parser.add_argument(
        "--no-raw-4b",
        action="store_true",
        help="Omit standalone 5-field legacy_qwen4b_raw diagnostic.",
    )
    parser.add_argument(
        "--skip-sensitivities",
        action="store_true",
        help="Evaluate only Auckland primary_strict instead of all 5 cohorts.",
    )
    args = parser.parse_args(argv)

    if args.n_boot < 0:
        raise ValueError("--n-boot must be >= 0")

    _, manifest = run_evaluation(
        baseline_only=args.baseline_only,
        v2_module=args.v2_module,
        reader_path=args.reader_path,
        out_dir=args.out_dir,
        report_path=None if args.no_report else args.report_path,
        n_boot=args.n_boot,
        seed=args.seed,
        include_raw_4b=not args.no_raw_4b,
        skip_sensitivities=args.skip_sensitivities,
    )
    print(
        json.dumps(
            {
                "mode": "baseline_only" if args.baseline_only else "full",
                "outputs": manifest["outputs"],
                **({"report": manifest["report"]} if "report" in manifest else {}),
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
