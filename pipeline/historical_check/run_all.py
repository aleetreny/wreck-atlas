"""Reproducible runner for external historical evaluation (Auckland Zenodo 3496241 & NOAA RULET 2013).

Writes strictly aggregated, coordinate-free, deterministic artifacts into
data/interim/historical_check/ and verifies SHA-256 receipts of all inputs and outputs.

Usage:
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \\
    PYTHONPATH=$PWD/_local/deps:$PWD \\
    /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python \\
    -m pipeline.historical_check.run_all [--offline]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from pipeline.historical_check.acquire_rulet import (
    acquire_clean_rulet_pdfs,
    sha256_file,
)
from pipeline.historical_check.auckland_eval import run_auckland_evaluation
from pipeline.historical_check.rulet_eval import run_rulet_evaluation

OUT_DIR = Path("data/interim/historical_check")


def write_deterministic_json(path: Path, payload: dict) -> str:
    data = (
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return sha256_file(path)


def write_deterministic_csv(path: Path, rows: list[dict], columns: list[str]) -> str:
    df = pd.DataFrame(rows, columns=columns)
    data = df.to_csv(index=False, lineterminator="\n").encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return sha256_file(path)


def export_tables(auck_res: dict, rulet_res: dict) -> dict[str, dict]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, dict] = {}

    def reg(path: Path, digest: str, rows: int | None = None) -> None:
        outputs[path.name] = {
            "path": str(path),
            "bytes": path.stat().st_size,
            "sha256": digest,
            **({"rows": rows} if rows is not None else {}),
        }

    # 1. Auckland linkage funnel CSV
    funnel_rows = []
    for k in ("ukho_admitted_exact_date", "ukho_all_obs_exact_date"):
        f = auck_res["linkage_funnels"][k]
        funnel_rows.append(
            {
                "cohort_key": k,
                "catalogue": f["catalogue"],
                "cat_total_rows": f["cat_total_rows"],
                "cat_with_cname_and_exact_date": f["cat_with_cname_and_exact_date"],
                "cat_with_narrative": f["cat_with_narrative"],
                "auck_destroyed_yes_clean_prov": f["auck_destroyed_yes_clean_prov"],
                "auck_with_cname_and_exact_date": f["auck_with_cname_and_exact_date"],
                "auck_internal_dup_cname_exact_date": f[
                    "auck_internal_dup_cname_exact_date"
                ],
                "non_loss_auckland_matches_excluded": f[
                    "non_loss_auckland_matches_excluded"
                ],
                "raw_exact_date_pairs": f["raw_exact_date_pairs"],
                "raw_exact_date_unique_auck_ships": f[
                    "raw_exact_date_unique_auck_ships"
                ],
                "multiplicity_k1": f["multiplicity_ships_by_k_cat_rows"].get("k=1", 0),
                "multiplicity_k2": f["multiplicity_ships_by_k_cat_rows"].get("k=2", 0),
                "multiplicity_k3": f["multiplicity_ships_by_k_cat_rows"].get("k=3", 0),
                "multiplicity_k4": f["multiplicity_ships_by_k_cat_rows"].get("k=4", 0),
                "strict_1to1_exact_date_pairs": f["strict_1to1_exact_date_pairs"],
                "excluded_missing_narrative": f["excluded_missing_narrative"],
                "excluded_dev_hash_leakage": f["excluded_dev_hash_leakage"],
                "excluded_cat_prohibited_narr": f["excluded_cat_prohibited_narr"],
                "final_evaluated_n": f["final_evaluated_n"],
                "final_unique_narrative_hashes": f["final_unique_narrative_hashes"],
                "final_id_qual_ukho_names": f["final_id_qual_ukho_names"],
                "final_in_frozen_validation_packet_rid": f[
                    "final_in_frozen_validation_packet_rid"
                ],
            }
        )
    p_funnel = OUT_DIR / "auckland_linkage_funnel.csv"
    reg(
        p_funnel,
        write_deterministic_csv(p_funnel, funnel_rows, list(funnel_rows[0].keys())),
        len(funnel_rows),
    )

    # 2. Auckland field metrics (primary + text-presence split)
    field_rows = []
    prim = auck_res["primary_evaluation"]
    for field, m in prim["fields"].items():
        it = m.get("in_text") or {}
        nit = m.get("not_in_text") or {}
        field_rows.append(
            {
                "cohort": prim["cohort"],
                "n_records": prim["n_records"],
                "field": field,
                "n_ref": m["n_ref"],
                "n_pred_on_ref": m["n_pred_on_ref"],
                "n_abstain_on_ref": m["n_abstain_on_ref"],
                "abstain_rate": m["abstain_rate"],
                "n_agree": m["n_agree"],
                "n_mismatch": m["n_mismatch"],
                "cond_agreement": m["cond_agreement"],
                "doc_recovery": m["doc_recovery"],
                "n_pred_on_missing_or_excluded_ref": m[
                    "n_pred_on_missing_or_excluded_ref"
                ],
                "in_text_n_ref": it.get("n_ref"),
                "in_text_n_pred": it.get("n_pred"),
                "in_text_n_agree": it.get("n_agree"),
                "in_text_cond_agreement": it.get("cond_agreement"),
                "in_text_recovery": it.get("recovery"),
                "not_in_text_n_ref": nit.get("n_ref"),
                "not_in_text_n_pred": nit.get("n_pred"),
                "not_in_text_n_abstain": nit.get("n_abstain"),
            }
        )
    p_fields = OUT_DIR / "auckland_field_metrics.csv"
    reg(
        p_fields,
        write_deterministic_csv(p_fields, field_rows, list(field_rows[0].keys())),
        len(field_rows),
    )

    # 3. Auckland sensitivity comparison CSV
    sens_rows = []
    all_cohorts = [("primary_strict", prim)] + list(
        auck_res["sensitivity_evaluations"].items()
    )
    for cname, ev in all_cohorts:
        for field, m in ev["fields"].items():
            sens_rows.append(
                {
                    "cohort": cname,
                    "n_records": ev["n_records"],
                    "field": field,
                    "n_ref": m["n_ref"],
                    "n_pred_on_ref": m["n_pred_on_ref"],
                    "n_abstain_on_ref": m["n_abstain_on_ref"],
                    "n_agree": m["n_agree"],
                    "n_mismatch": m["n_mismatch"],
                    "cond_agreement": m["cond_agreement"],
                    "doc_recovery": m["doc_recovery"],
                }
            )
    p_sens = OUT_DIR / "auckland_sensitivity_metrics.csv"
    reg(
        p_sens,
        write_deterministic_csv(p_sens, sens_rows, list(sens_rows[0].keys())),
        len(sens_rows),
    )

    # 4. RULET clean AWOIS masked extraction CSV
    ra_rows = []
    ra = rulet_res["clean_rulet_awois_masked_extraction"]
    for field, m in ra["fields"].items():
        it = m.get("in_text") or {}
        nit = m.get("not_in_text") or {}
        ra_rows.append(
            {
                "n_records": ra["linkage"]["final_evaluated_n"],
                "field": field,
                "n_ref": m["n_ref"],
                "n_pred_on_ref": m["n_pred_on_ref"],
                "n_abstain_on_ref": m["n_abstain_on_ref"],
                "abstain_rate": m["abstain_rate"],
                "n_agree": m["n_agree"],
                "n_mismatch": m["n_mismatch"],
                "cond_agreement": m["cond_agreement"],
                "doc_recovery": m["doc_recovery"],
                "in_text_n_ref": it.get("n_ref"),
                "in_text_n_pred": it.get("n_pred"),
                "in_text_n_agree": it.get("n_agree"),
                "not_in_text_n_ref": nit.get("n_ref"),
                "not_in_text_n_abstain": nit.get("n_abstain"),
            }
        )
    p_ra = OUT_DIR / "rulet_awois_field_metrics.csv"
    reg(
        p_ra,
        write_deterministic_csv(p_ra, ra_rows, list(ra_rows[0].keys())),
        len(ra_rows),
    )

    # 5. RULET PPW evaluation CSV (AWOIS & UKHO across strata)
    ppw_rows = []
    for src, blk in rulet_res["ppw_evaluation"]["by_source"].items():
        pc = blk["priority_clean_36_only"]
        ppw_rows.append(
            {
                "source": src,
                "benchmark_group": "priority_clean_36_only",
                "stratum": "clean_packet_36",
                "n_matched": pc["linkage"]["final_matched_n"],
                "masked_flagged": pc["masked_flagged"],
                "masked_rate": pc["masked_recall"],
                "unmasked_flagged": pc["unmasked_flagged"],
                "unmasked_rate": pc["unmasked_recall"],
            }
        )
        pa = blk["priority_master_87_stratified"]
        ppw_rows.append(
            {
                "source": src,
                "benchmark_group": "priority_master_87_all",
                "stratum": "all_87_master_table_3_7",
                "n_matched": pa["linkage"]["final_matched_n"],
                "masked_flagged": pa["masked_flagged"],
                "masked_rate": pa["masked_recall"],
                "unmasked_flagged": pa["unmasked_flagged"],
                "unmasked_rate": pa["unmasked_recall"],
            }
        )
        for strat, g in sorted(pa["by_packet_provenance"].items()):
            ppw_rows.append(
                {
                    "source": src,
                    "benchmark_group": "priority_master_87_by_packet_prov",
                    "stratum": strat,
                    "n_matched": g["n_matched"],
                    "masked_flagged": g["masked_flagged"],
                    "masked_rate": g["masked_recall"],
                    "unmasked_flagged": g["unmasked_flagged"],
                    "unmasked_rate": g["unmasked_recall"],
                }
            )
        ap = blk["appendix_a_screened_out"]
        ppw_rows.append(
            {
                "source": src,
                "benchmark_group": "appendix_a_screened_out_all",
                "stratum": "all_numbered_districts",
                "n_matched": ap["linkage"]["final_matched_n"],
                "masked_flagged": ap["masked_flagged"],
                "masked_rate": ap["masked_fpr"],
                "unmasked_flagged": ap["unmasked_flagged"],
                "unmasked_rate": ap["unmasked_fpr"],
            }
        )
        for cat_lbl, g in sorted(ap["by_removal_category"].items()):
            ppw_rows.append(
                {
                    "source": src,
                    "benchmark_group": "appendix_a_by_removal_category",
                    "stratum": cat_lbl,
                    "n_matched": g["n_matched"],
                    "masked_flagged": g["masked_flagged"],
                    "masked_rate": g["masked_fpr"],
                    "unmasked_flagged": g["unmasked_flagged"],
                    "unmasked_rate": g["unmasked_fpr"],
                }
            )
    p_ppw = OUT_DIR / "rulet_ppw_metrics.csv"
    reg(
        p_ppw,
        write_deterministic_csv(p_ppw, ppw_rows, list(ppw_rows[0].keys())),
        len(ppw_rows),
    )

    # 6. Master summary JSON (coordinate-free, deterministic)
    summary = {
        "schema": "historical-check/1.0",
        "coordinate_free_aggregate_only": True,
        "auckland_zenodo_3496241": auck_res,
        "noaa_rulet_2013": rulet_res,
    }
    p_sum = OUT_DIR / "summary.json"
    reg(p_sum, write_deterministic_json(p_sum, summary))

    # 7. Deterministic MANIFEST.json (inputs + outputs SHA-256, zero volatile timestamps)
    inputs_merged = dict(auck_res["inputs_sha256"])
    inputs_merged.update(rulet_res["inputs_sha256"])
    manifest = {
        "schema": "historical-check-manifest/1.0",
        "inputs_sha256": dict(sorted(inputs_merged.items())),
        "outputs": dict(sorted(outputs.items())),
    }
    p_man = OUT_DIR / "MANIFEST.json"
    write_deterministic_json(p_man, manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Do not access the network; verify and reuse cached raw files only.",
    )
    args = parser.parse_args()
    acquire_clean_rulet_pdfs(offline=args.offline)
    auck_res = run_auckland_evaluation()
    rulet_res = run_rulet_evaluation()
    manifest = export_tables(auck_res, rulet_res)
    print(json.dumps(manifest["outputs"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
