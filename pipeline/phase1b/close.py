"""Offline acceptance checks for the installed build. No external calls or model fitting."""

import json
import re
import shutil
import subprocess

from pipeline.acquire import atomic, sha
from pipeline.cloud.worker import MODEL, REV
from pipeline.phase1b import (
    blind,
    contract,
    corpus,
    coverage,
    daytona,
    privacy,
    promote,
    receipts,
    spatial_audit,
    vision_report,
)
from pipeline.phase1b.fields import FIELDS, METRICS, PRE_REVIEW
from pipeline.phase1b.package import DEPLOY, LINKED, check
from pipeline.phase1b.queues import OBS, ROOT
from pipeline.surface_check import inputs


def read(path):
    return json.loads(path.read_bytes())


def metric(k):
    return read(METRICS / (k + ".json"))


def language():
    linkage = metric("linkage")
    reader = metric("inference")
    fields = metric("language")
    challenge = metric("challenge")
    samples = read(blind.FOLDER / "manifest.json")
    check(
        reader["model"] == MODEL and reader["revision"] == REV and "30B" in MODEL,
        "Reader revision",
    )
    check(
        linkage["observations"]
        == reader["observations"]
        == fields["observations"]
        == samples["observations"]
        == sha(OBS),
        "Input provenance",
    )
    check(
        linkage["linked"] == sha(LINKED)
        and linkage["fields"]
        == fields["fields"]
        == challenge["released_fields"]
        == sha(FIELDS),
        "Join provenance",
    )
    check(
        reader["distinct_texts"] == fields["documents"]
        and reader["distinct_segments"] == reader["read_answers"] == fields["segments"]
        and reader["unified_distinct"] == 78469
        and fields["with_narrative"] == 99732,
        "Reader completeness",
    )
    check(
        reader["adjudicated_prompts"]
        == linkage["unique_prompts"]
        == sum(reader["decisions"].values())
        and sum(linkage["decisions"].values()) == linkage["ambiguous"]
        and linkage["ambiguous"] > 0,
        "Pair coverage",
    )
    check(
        set(linkage["documentary"]) == {"HERITAGE", "HED", "NMRW"}
        and reader["judge"]["n"] >= 300
        and reader["judge"]["split"] > 0
        and challenge["scores"]["unified"]["n"] >= 300
        and challenge["pre_review_fields"] == sha(PRE_REVIEW),
        "Evaluation completeness",
    )
    check(
        samples["scores"] == sha(blind.SCORES)
        and samples["status"] == "pending_human_review",
        "Review samples",
    )
    for task in ("pairs", "texts"):
        row = samples[task]
        base = blind.FOLDER / "local" / row["sha256"][:12]
        check(
            row["rows"] >= 500
            and sha(base / (task + ".jsonl")) == row["sha256"]
            and sha(base / "template.jsonl") == row["template"],
            "Review packet " + task,
        )


def vision():
    inputs.check_lock()
    data = ROOT.parent / "seafloor_v2"
    test = ROOT.parent / "surface_check"
    results = read(data / "metrics.json")
    transfer = read(test / "metrics.json")
    support = read(test / "support.json")
    # The pre-inference freeze must still describe every delivered input.
    digests = [
        [sha(folder.with_suffix(".json")), sha(folder.with_suffix(".config.json"))]
        for folder in sorted(ROOT.glob("wreck-atlas-survey-*"))
        if folder.is_dir()
    ]
    check(
        digests == support["receipts_sha256"]
        and support["protocol_lock_sha256"] == inputs.LOCK_SHA
        and set(transfer["regions"]) == set(inputs.EPSG)
        and all(
            sha(inputs.LOCK.parent / file) == h
            for file, h in support["evaluator_sha256"].items()
        ),
        "External support changed",
    )
    check(
        results["weights_sha256"]
        == transfer["weights_sha256"]
        == sha(data / "detectors.pt")
        and transfer["encoder_sha256"] == sha(data / "encoder.pt"),
        "Wrong checkpoint",
    )
    check(
        transfer["linked_sha256"] == sha(LINKED)
        and transfer["support_file_sha256"] == sha(test / "support.json")
        and not transfer["exploratory"]
        and transfer["ssl_shards_verified"]
        and not transfer["shared_reference_keys"],
        "Unverified separation",
    )
    check(
        len(results["folds"]) == 7
        and results["lobo"]["n"] == 1242
        and results["lobo"]["models"]["profiles"]["curve"][6]["tp"] == 237,
        "Historical support",
    )
    check(vision_report.aggregate() == metric("vision"), "FROC audit")
    tested = []
    summary = {}
    for region, block in transfer["regions"].items():
        check(
            not block["coverage"]["unprocessed"]
            and set(block["sensors"]) == set(inputs.SENSORS),
            "Partial transfer attempt",
        )
        summary[region] = dict(coverage=block["coverage"], sensors={})
        for label, row in block["sensors"].items():
            frozen = support["regions"][region]["sensors"][label]
            check(
                (row["status"] == "supported") == bool(row["evaluation"])
                and {k: v for k, v in row.items() if k != "evaluation"} == frozen,
                "Incomplete surface test",
            )
            entry = {**frozen, "scores": {}}
            summary[region]["sensors"][label] = entry
            outcome = row["evaluation"]
            if not outcome:
                continue
            tested.append((region, label))
            for group, result, n in (
                ("all", outcome, row["n"]),
                ("comparable", outcome["comparable"], row["comparable_n"]),
            ):
                check(
                    n == result["n"] and row["km2"] == result["km2"],
                    "Transfer denominator",
                )
                if not n:
                    continue
                vision_report.validate(result)
                entry["scores"][group] = dict(
                    proposals=result["proposals"],
                    curves={
                        k: dict(
                            tp=[p["tp"] for p in arm["curve"]],
                            fp=[p["fp"] for p in arm["curve"]],
                            fixed_tp=arm["review100"]["tp"],
                            reviews=arm["review100"]["reviews"],
                        )
                        for k, arm in result["models"].items()
                    },
                )
    check(tested, "No external coverage")
    atomic(
        METRICS / "surface.json",
        (
            json.dumps(
                dict(
                    support_sha256=sha(test / "support.json"),
                    metrics_sha256=sha(test / "metrics.json"),
                    budgets=vision_report.BUDGETS,
                    regions=summary,
                ),
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            + "\n"
        ).encode(),
    )
    return dict(
        lobo_sha256=sha(data / "metrics.json"),
        surface_sha256=sha(test / "metrics.json"),
        supported=tested,
    )


def main():
    check(shutil.disk_usage(".").free >= 30 * 1024**3, "Disk headroom")
    check(not subprocess.check_output(["git", "ls-files", "data"]), "Data tracked")
    check(
        not subprocess.check_output(
            ["git", "diff", "--name-only", "c3c96b0", "--", "web"]
        ),
        "Frontend changed",
    )
    check(
        subprocess.check_output(["git", "branch", "--show-current"]).strip() == b"main",
        "Unexpected branch",
    )
    subprocess.run(["git", "diff", "--check", "c3c96b0"], check=True)
    language()
    cv = vision()
    manifest = promote.validate(DEPLOY)
    check(
        contract.TARGET.read_text() == contract.render(DEPLOY),
        "Stale frontend contract",
    )
    check(
        spatial_audit.audit(DEPLOY / "analysis") == metric("spatial"),
        "Spatial analysis drift",
    )
    release = metric("release")
    u = release["unified"]
    check(
        u["observations"] == 243293
        and u["sources"] == 48
        and u["resolved_norway_pairs"] == 1575
        and u["entities"] == metric("linkage")["entities"]
        and u["tiers"]["1"] >= 3000
        and u["routes"] > 2136,
        "Insufficient catalogue",
    )
    check(
        u["multibeam"] >= 5000
        and release["gallery"]["neutral_centres"]
        and release["gallery"]["assets"] == u["vignettes"],
        "Gallery",
    )
    check(
        release["wasm"]
        and all(
            release[v]["valid_provenance"] and release[v]["source_positions_equal"]
            for v in ("unified", "core")
        ),
        "Catalogue integrity",
    )
    compute = receipts.audit()
    cpu = daytona.account()
    coverage.report()
    archive = corpus.run()
    check(
        archive["training_sha256"] == metric("coverage")["blue"]["ssl_digests_sha256"]
        and archive["total"] == compute["training"]["ssl"]["rows_in_opened_shards"]
        and compute["training"]["fit"]["input_sha256"]
        == sha(corpus.ARCHIVE.parent / "supervised.npz"),
        "Training set drift",
    )
    delivered = {
        job for stage in metric("coverage").values() for job in stage["receipt_sha256"]
    }
    check(
        delivered
        == set(cpu["runs"])
        | {
            name
            for name, job in compute["runs"].items()
            if job["success"] and job["stage"] in {"blue", "survey", "bag", "extra"}
        },
        "Survey without reconciled provider receipt",
    )
    private = privacy.run(final=True)
    check(
        private["leaks"] == 0
        and not private["disclosure"]
        and private["permissions"]
        and private["eligible"] + private["quarantine"] == 22,
        "Privacy",
    )
    tests = subprocess.run(
        ["bash", "pipeline/phase1b/tests.sh"],
        check=True,
        capture_output=True,
        text=True,
    )
    counts = list(
        map(
            int,
            re.findall(
                r"^Ran (\d+) tests? in ", tests.stderr + "\n" + tests.stdout, re.M
            ),
        )
    )
    check(len(counts) == 7 and sum(counts) >= 188, "Incomplete test suite")
    result = dict(
        product_backend_ready=True,
        academic_human_gold_certified="pending_human_review",
        public_release_approved=False,
        automatic_detection_approved=False,
        manifest=manifest,
        contract=sha(contract.TARGET),
        tests=sum(counts),
        modal_usd=compute["usd"],
        daytona_estimated_usd=cpu["estimated_usd"],
        vision=cv,
        evidence={
            k: sha(METRICS / (k + ".json"))
            for k in (
                "linkage",
                "language",
                "inference",
                "challenge",
                "spatial",
                "vision",
                "surface",
                "compute",
                "daytona",
                "coverage",
                "corpus",
                "privacy",
                "release",
            )
        },
    )
    atomic(
        METRICS / "completion.json",
        (json.dumps(result, sort_keys=True, indent=2) + "\n").encode(),
    )
    print("Verified", manifest, result["tests"], result["modal_usd"])


if __name__ == "__main__":
    main()
