"""Record only aggregate checks after assembling a research preview. Does not deploy."""

import json
import os
import stat
from decimal import Decimal
from pathlib import Path

import pandas as pd

from pipeline import budget, contract, gates, link_transfer, reader_audit, source_audit
from pipeline.acquire import atomic, sha
from pipeline.product import CORE, OUT, WORK
from pipeline.redteam_spatial import campaigns, dating, distance
from pipeline.spatial.integrity import grid_receipts
from pipeline.verify import check, verify

METRICS = Path("research/audits/metrics")
VALIDATION = WORK / "validation"


def private_modes(path=Path("data/restricted")):
    """Only count entries. Do not emit a path or a record if a check fails."""
    counts = {"directories": 0, "files": 0}
    check(path.is_dir() and path.absolute() == path.resolve(), "Unsafe private root")
    for p in (path, *path.rglob("*")):
        s = p.lstat()
        is_dir = stat.S_ISDIR(s.st_mode)
        check(
            (is_dir or (stat.S_ISREG(s.st_mode) and s.st_nlink == 1))
            and s.st_uid == os.getuid()
            and stat.S_IMODE(s.st_mode) == (0o700 if is_dir else 0o600),
            "Unsafe private permissions or link",
        )
        counts["directories" if is_dir else "files"] += 1
    return counts


def archive(source, label=None):
    body = source.read_bytes()
    if len(body) > 700_000 or any(
        s in body
        for s in (
            b"data/restricted",
            b"/Users/",
            b"X-Amz-Signature=",
            b"Authorization:",
        )
    ):
        raise ValueError("Unexpected content in aggregate")
    atomic(METRICS / (label or source.name), body)


def run():
    private_modes()
    grid_receipts()
    geo = json.loads(campaigns.PATH.read_bytes())
    check(geo["inputs_sha256"] == campaigns.signature(), "Outdated campaign holdouts")
    sensitivity = dating.run(verify=True)
    buffer = json.loads(distance.PATH.read_bytes())
    check(buffer["grid_sha256"] == sha(distance.INPUT), "Outdated split audit")
    check(
        len(buffer["spatial_fold"]) == 5
        and all(
            row["haversine_km"] >= 100
            for group in [buffer["spatial_fold"], buffer["basin_id"]]
            for row in group.values()
        )
        and all(test["support"]["haversine_km"] >= 100 for test in geo["checks"]),
        "Missing 100 km geographic separation",
    )
    source_audit.inspect(True)
    reader_audit.run()
    sizes = verify()
    check(contract.DOC.read_text() == contract.render(), "Stale contract")
    manifest = json.loads(contract.MANIFEST.read_bytes())
    totals = json.loads((VALIDATION / "summary.json").read_bytes())
    credits = json.loads((VALIDATION / "reader_receipts.json").read_bytes())
    for k in ["valid", "rejected"]:
        check(credits[k] == totals["reader"][k], "Stale reader summary")
    check(
        totals["clusters"] == sizes["entities"]
        and totals["rows"] == sizes["observations"],
        "Stale review population",
    )
    for group, items in totals["review"].items():
        check(
            sha(VALIDATION / (group + ".jsonl")) == items["sha256"],
            "Changed reviewer packet",
        )
        if "blind_sha256" in items:
            digest = items["blind_sha256"]
            check(
                sha(VALIDATION / f"{group}_blind_{digest[:12]}.jsonl") == digest,
                "Blind packet mismatch",
            )
        inputs = {
            name: sha(VALIDATION / (name + ".jsonl"))
            for name in (
                group + "_reader_a",
                group + "_reader_b",
                group + "_adjudication",
            )
            if (VALIDATION / (name + ".jsonl")).exists()
        }
        check(inputs == items.get("input_sha256", {}), "Stale review report")
        legacy = VALIDATION / f"{group}_review.jsonl"
        check(
            (sha(legacy) if legacy.exists() else None) == items.get("review_sha256"),
            "Stale single review",
        )
    transfer = link_transfer.run(verify=True, verbose=False)
    for key, score in transfer["domains"].items():
        ref = (
            totals["linkage"]
            if key == "HERITAGE"
            else totals["cross_references"][key]["all"]
        )
        check(
            score["all"]["splink_095"] == ref["splink_at_095"],
            "Different transfer population",
        )
    archive(link_transfer.RECEIPT)
    receipt = json.loads((WORK / "historical_check/MANIFEST.json").read_bytes())
    for name, digest in receipt["inputs_sha256"].items():
        check(sha(Path(name)) == digest, "Outdated historical comparison")
    for label, item in receipt["outputs"].items():
        check(sha(Path(item["path"])) == item["sha256"], "Changed historical audit")
        if label in [
            "auckland_field_metrics.csv",
            "rulet_ppw_metrics.csv",
            "rulet_awois_field_metrics.csv",
            "auckland_sensitivity_metrics.csv",
            "auckland_linkage_funnel.csv",
        ]:
            archive(WORK / "historical_check" / label, "historical/" + label)
    ledger = json.loads(budget.BASE.with_suffix(".json").read_bytes())
    used = budget.total(ledger["jobs"])
    check(
        used == Decimal(ledger["spent_usd"]) <= budget.LIMIT
        and all(j["actual_usd"] is not None for j in ledger["jobs"])
        and Decimal(ledger["available_usd"]) == budget.LIMIT - used,
        "Unreconciled cost",
    )
    for name in [
        "catalogues",
        "basin",
        "region",
        "kind",
        "century",
        "tier",
        "overlap500m",
    ]:
        archive(VALIDATION / (name + ".csv"))
    for name in ["summary", "source_receipts", "reader_receipts", "documentary"]:
        archive(VALIDATION / (name + ".json"))
    check(
        set(buffer["basin_id"])
        == set(
            json.loads((OUT / "ocean/validation_summary.json").read_bytes())[
                "leave_one_basin_out"
            ]
        ),
        "Missing geographic region",
    )
    archive(WORK / "hydro_summary.json")
    archive(WORK / "redteam_spatial/native.json", "native_grid_check.json")
    archive(dating.PATH)
    archive(OUT / "ocean/validation_summary.json")
    archive(WORK / "spatial/weights/observed/receipt.json", "observed_reference.json")
    archive(WORK / "spatial/prepared_points_summary.json")
    data = pd.read_parquet(CORE / "globalwrecks.parquet")
    chart = pd.read_parquet(CORE / "gallery.parquet")
    report = {
        "schema": manifest["schema"],
        "release": manifest["release"],
        "navigation": manifest["navigation"],
        "public_release_approved": manifest["public_release_approved"],
        "content_bytes": sum(i["bytes"] for i in manifest["files"].values()),
        "files": len(manifest["files"]),
        "manifest_sha256": sha(contract.MANIFEST),
        "modal_spend_usd": str(used),
        "details": sizes,
        "survey_products": chart["product"].value_counts().to_dict(),
        "gallery_rows": len(chart),
        "gallery_entities": chart.wreck_id.nunique(),
        "partial": int(chart.partial_coverage.sum()),
        "tier": data.tier.value_counts().to_dict(),
        "kind": data.kind.value_counts().to_dict(),
        "verified_sources_in_catalogue": totals["sources"],
        "human_review": {
            k: v["reviewed"] if v.get("read_twice") else 0
            for k, v in totals["review"].items()
        },
        "named": int(data.name.notna().sum()),
        "with_loss_year": int(data.year_sunk.notna().sum()),
        "weights_sha256": {
            str(p.relative_to(WORK)): sha(p)
            for group in ("spatial", "temporal")
            for p in sorted((WORK / group / "weights").glob("*.npz"))
        },
    }
    atomic(
        METRICS / "release.json",
        json.dumps(report, sort_keys=True, indent=2, allow_nan=False).encode(),
    )
    evidence = gates.summarize(
        report["manifest_sha256"],
        totals,
        transfer,
        json.loads((OUT / "ocean/validation_summary.json").read_bytes()),
        geo,
    )
    # Hypothetical allocations never count as observed historical losses.
    evidence["spatial"]["missing_dates_sensitivity"] = {
        "sha256": sha(METRICS / dating.PATH.name),
        "checks": [
            {
                "cut": item["cut"],
                "dates_unknown": item["dates_unknown"],
                "support_cells": item["support"],
                "occupied_cells": item["positive_cells"],
                "blocks": item["holdout_relief"]["blocks"],
                "max_effective_blocks": max(
                    r["max_effective_blocks"]
                    for r in item["holdout_relief"]["by_number_of_prior_losses"]
                ),
            }
            for item in sensitivity["checks"]
        ],
    }
    atomic(
        METRICS / "gates.json",
        (
            json.dumps(evidence, sort_keys=True, indent=2, allow_nan=False) + "\n"
        ).encode(),
    )
    print(sizes)


if __name__ == "__main__":
    run()
