"""Offline reconciliation of the plan, the provider charges and locally retained results."""

import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
import json

from pipeline import budget
from pipeline.acquire import atomic, sha
from pipeline.cloud import runner
from pipeline.cloud.language import ROOT, version
from pipeline.phase1b.fields import METRICS
from pipeline.phase1b.queues import lines

TRAINED = ROOT.parent / "seafloor_v2"
WEIGHTS = {"ssl": "encoder.pt", "fit": "detectors.pt"}


def check(ok, what):
    if not ok:
        raise ValueError(what)


def audit(final=True):
    account = json.loads(runner.LEDGER.read_bytes())
    jobs = account["jobs"]
    check(
        account["profile"] == runner.PROFILE
        and D(account["limit_usd"]) == budget.LIMIT
        and D(account["gpu_cutoff_usd"]) == budget.STOP_GPU,
        "Wrong budget",
    )
    check(len({r["job"] for r in jobs}) == len(jobs), "Repeat application")
    check(
        not final or D(account["pending_usd"]) == 0,
        "Reconcile billing before certification",
    )
    spent = D(0)
    breakdown = Counter()
    pilots = set()
    runs, models = {}, {}
    end = None
    for j in jobs:
        name = j["job"]
        if j["actual_usd"] is None:
            check(j == jobs[-1] and not final, "Unreconciled application")
            break
        stage = j.get("stage")
        paid = D(j["actual_usd"])
        cap = D(j["reserved_usd"])
        check(
            0 <= paid <= cap and j.get("billing_ref"),
            "Missing charge or ceiling overrun " + name,
        )
        limit = budget.LIMIT if j["hardware"] == "CPU" else budget.STOP_GPU
        check(spent + cap <= limit, "Reservation ceiling " + name)
        spent += paid
        breakdown[stage or "1A"] += paid
        check(budget.LIMIT - spent == D(j["remaining_usd"]), "Balance " + name)
        if stage is None:
            continue
        pilot = "pilot" in name
        check((pilot and cap < 1) or (not pilot and stage in pilots), "Pilot " + name)
        start = datetime.fromisoformat(j["started"])
        check(end is None or start >= end, "Overlapping reservation")
        end = datetime.fromisoformat(j["ended"])
        config = ROOT / (name + ".config.json")
        cfg = json.loads(config.read_bytes())
        check(
            cfg["name"] == name
            and cfg["stage"] == stage
            and j["region"] == "us-east"
            and runner.HARDWARE[stage] == (j["hardware"], j["cores"], j["ram_gib"])
            and cfg["seconds"] + 90 == j["max_seconds"],
            "Job configuration " + name,
        )
        options = cfg["options"]
        if "file" in options:
            check(sha(ROOT / options["file"]) == options["sha"], "Input " + name)
        runs[name] = dict(config_sha256=sha(config), success=j["success"], **cfg)
        if not j["success"]:
            continue
        receipt = ROOT / (name + ".json")
        data = json.loads(receipt.read_bytes())
        check(
            data["stage"] == stage and data["duration_s"] == j["worker_seconds"],
            "Worker " + name,
        )
        r = data["result"]
        if "file" in options:
            check(r["input_sha256"] == options["sha"], "Worker input " + name)
        runs[name].update(receipt_sha256=sha(receipt), duration_s=data["duration_s"])
        if stage in ("read", "pairs", "judge", "challenge"):
            # Early runs predate the accepted field. Count stopped JSON outputs directly.
            accepted = 0
            for part, digest in r["chunks"].items():
                file = ROOT / name / part
                check(sha(file) == digest, "Damaged response " + name)
                accepted += sum(
                    isinstance(x, dict) and finish == "stop"
                    for _, x, finish in lines(file)
                )
            check(accepted == r.get("accepted", accepted), "Acceptance mismatch")
            r["accepted"] = accepted
            runs[name].update(rows=r["rows"], accepted=accepted)
            if r["schema"] != version(stage):
                runs[name]["superseded"] = True
                continue
            if pilot and stage == "read":
                check(accepted >= 500 and paid < D("0.50"), "Reader pilot")
        if pilot and j.get("useful") and runner.usable(r):
            pilots.add(stage)
        if stage in WEIGHTS and not pilot:
            check(
                r["device"] == "cuda" and not r.get("experiment"),
                "Unexpected checkpoint",
            )
            models[stage] = r
    check(
        spent == D(account["spent_usd"])
        and spent + D(account["pending_usd"]) + D(account["available_usd"])
        == budget.LIMIT,
        "Account totals",
    )
    report = dict(
        ledger_sha256=sha(runner.LEDGER),
        usd=str(spent),
        stages={k: str(v) for k, v in breakdown.items()},
        valid_pilots=sorted(pilots),
        runs=runs,
    )
    if final:
        check(set(pilots) == set(runner.HARDWARE), "Missing pilot")
        for stage, file in WEIGHTS.items():
            row = models[stage]
            check(
                row["completed"]
                and row == json.loads((TRAINED / (stage + ".json")).read_bytes())
                and row["weights_sha256"] == sha(TRAINED / file)
                and row["checkpoint_sha256"] == sha(TRAINED / f"{stage}_resume.pt"),
                "Unfinished training " + stage,
            )
        check(
            models["ssl"]["weights_sha256"] == models["fit"]["encoder_sha256"]
            and models["fit"]["ssl_steps"] == models["ssl"]["steps"]
            and models["fit"]["scratch"],
            "Encoder lineage",
        )
        report["training"] = {
            k: {c: v for c, v in row.items() if c != "curve"}
            for k, row in models.items()
        }
        atomic(
            METRICS / "compute.json",
            (
                json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
            ).encode(),
        )
    print("Reconciled", report["usd"], report["stages"], len(runs), "jobs")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--partial", action="store_true")
    audit(not p.parse_args().partial)
