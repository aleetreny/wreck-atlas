"""Report evidence for the release decision. Never authorizes publication."""

import json
from pathlib import Path

from pipeline import prose
from pipeline.acquire import sha


def comparison(sample):
    """One common criterion for true intensity and naive XGB. No events means no test."""
    methods = sample["methods"]
    naive = methods["xgb_poisson_naive"]
    corrected = methods["lgcp_true"]
    result = {"events": sample["events"], "naive": naive, "corrected": corrected}
    keys = ("auc", "nats_per_detection")
    available = sample["events"] > 0 and all(
        m[k] is not None for m in (naive, corrected) for k in keys
    )
    result["higher_on_both"] = (
        all(corrected[k] > naive[k] for k in keys) if available else None
    )
    return result


def positive_test(data):
    results = []
    for row in data["checks"]:
        hold = row["holdouts"]
        results.append(
            {
                "cut": row["cut"],
                "dated": comparison(hold["known_prior_loss"]),
                "new_dcdb": comparison(hold["dcdb_only_known_prior_loss"]),
            }
        )
    if [r["cut"] for r in results] != [2015, 2020]:
        raise ValueError("Missing temporal evaluation")
    return results


def summarize(manifest_hash, totals, transfer, validation, campaigns):
    mbes = Path("pipeline/refine/metrics.json")
    fl = Path("pipeline/transfer/metrics.json")
    lobo = json.loads(mbes.read_bytes())["lobo"]
    florida = json.loads(fl.read_bytes())
    model = lobo["models"]["profiles"]
    (point,) = [p for p in model["curve"] if p["budget"] == 100]
    if not (
        0 <= point["fp_per_1000"] <= 100
        and point["tp"] <= lobo["n"]
        and abs(point["recall"] - point["tp"] / lobo["n"]) < 1e-10
        and abs(point["fp_per_1000"] - point["fp"] * 1000 / lobo["km2"]) < 1e-10
    ):
        raise ValueError("Inconsistent continuous-area metrics")
    review = {
        k: {
            "status": v["status"],
            "reviewed": v["reviewed"],
            "passes_numeric_thresholds": v.get("passes_numeric_thresholds"),
        }
        for k, v in totals["review"].items()
    }
    if set(review) != {"pairs", "narratives"}:
        raise ValueError("Missing validation task")
    temporal = positive_test(validation["historical_hindcasts"]["holdout_relief"])
    geographic = [
        {"cut": r["cut"], **comparison(r["main"])} for r in campaigns["checks"]
    ]
    if [r["cut"] for r in geographic] != [2015, 2020]:
        raise ValueError("Missing geographic alternative")
    content = prose.audit()
    if totals["unique80"] != content["normalized_distinct80"]:
        raise ValueError("Narrative population mismatch")
    return {
        "manifest_sha256": manifest_hash,
        "public_release_approved": False,
        "core": {
            "distinct_narratives_80": content["body_distinct80"],
            "text_audit": content,
            "target": 35000,
            "missing_to_target": max(0, 35000 - content["body_distinct80"]),
            "review": review,
            "documentary_only_f1": {
                k: v["all"]["mutual_050"]["f1"] for k, v in transfer["open_set"].items()
            },
        },
        "spatial": {
            "historical": temporal,
            "geographic_alternative": geographic,
            "out_of_fold_observed": {
                k: {f: s[f] for f in ("roc_auc", "pr_auc", "nb2_ll")}
                for k, s in validation["spatial_block_cv"].items()
                if k in ("xgb_poisson_naive", "xgb_effort_plugin", "thinned_lgcp_full")
            },
        },
        "bathymetry": {
            "reference": "catalogue associations only",
            "lobo_continuous": {"km2": lobo["km2"], "references": lobo["n"], **point},
            "florida_fixed_reviews": {
                "references": florida["coverage"]["references"],
                **florida["whole"]["profiles"]["review100"],
            },
            "input_sha256": {str(f): sha(f) for f in (mbes, fl)},
        },
    }
