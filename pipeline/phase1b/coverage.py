"""Measure actual integer pixel support and public crops, without double-counting retries."""

from collections import Counter, defaultdict
from pathlib import Path
import json

from pipeline.acquire import atomic, sha
from pipeline.cloud.language import ROOT, key
from pipeline.phase1b.fields import METRICS
from pipeline.phase1b.queues import lines


def totals(stage, require_complete=True):
    parts = ["sample", "extended"] if stage == "bag" else ["pilot", "main"]
    if stage == "blue" and (ROOT / "blue-unified.gz").exists():
        parts.append("unified")
    requested = {}
    products = defaultdict(Counter)

    # The same footprint can be read again for newly admitted sites. Queue keys
    # include the points, physical coverage keys do not.
    def ident(job):
        return key(json.dumps(job, sort_keys=True))

    for part in parts:
        q = lines(ROOT / f"{stage}-{part}.gz")
        next(q)
        for job in q:
            requested[ident(job)] = job["product"]
    result = {}
    seen = set()
    success = set()
    errors = {}
    sources = set()
    shards = {}
    proofs = {}
    for receipt in sorted(ROOT.glob(f"wreck-atlas-{stage}-*.json")):
        if receipt.name.endswith(".config.json"):
            continue
        r = json.loads(receipt.read_bytes())["result"]
        proofs[receipt.stem] = sha(receipt)
        cfg = json.loads(receipt.with_suffix(".config.json").read_bytes())
        q = ROOT / cfg["options"]["file"]
        if sha(q) != r["input_sha256"]:
            raise ValueError("Input digest")
        path = receipt.with_suffix("") / "tiles.gz"
        if sha(path) != r["tiles_sha256"]:
            raise ValueError("Tiles digest")
        stream = lines(q)
        next(stream)
        completed = list(lines(path))
        if len(completed) != r["processed"]:
            raise ValueError("Delivery cardinality")
        if sum(t.get("n_ssl", 0) for t in completed) != r["ssl"]:
            raise ValueError("Training count")
        for s in r["shards"]:
            if s["file"] in shards:
                raise ValueError("Duplicated shard")
            shards[s["file"]] = s["sha256"]
        for row in completed:
            job = next(stream)
            code = ident(job)
            if code not in requested or job["id"] != row["id"]:
                raise ValueError("Unknown survey")
            agg = products[job["product"]]
            agg["attempts"] += 1
            seen.add(code)
            if "error" in row:
                errors[code] = row["error"]
                agg["failed_attempts"] += 1
                continue
            if code in success:
                raise ValueError("Redundant successful request")
            success.add(code)
            agg["successful"] += 1
            agg["crops"] += row["gallery"]
            agg["windows"] += row.get("held", 0)
            agg["partial_ea_members"] += len(row.get("ea_missing", []))
            agg["rejected_members"] += row.get("rejected", 0)
            agg["skipped_resolution"] += row.get("skipped_resolution", 0)
            agg["ssl"] += row["n_ssl"]
            if row["n_ssl"] and not job["ssl"]:
                raise ValueError("Training leak")
            if row["id"] not in sources:
                sources.add(row["id"])
                agg["units"] += 1
                # Areas across external surfaces may overlap. Do not sum into a global estimate.
                agg["projected_km2"] += row.get("area", 0)
    if require_complete and seen != requested.keys():
        raise ValueError("Incomplete survey queue")
    for k in requested.keys() - success:
        products[requested[k]]["not_delivered"] += 1
    result.update(
        requested=len(requested),
        attempted=len(seen),
        completed=len(success),
        unique_units=len(sources),
        outstanding=len(requested.keys() - seen),
        unavailable=Counter(errors[k] for k in seen - success),
        products=products,
        receipt_sha256=proofs,
    )
    if stage == "blue":
        result["shards"] = len(shards)
        result["ssl_digests_sha256"] = key(
            json.dumps(
                {i: shards[k] for i, k in enumerate(sorted(shards))}, sort_keys=True
            )
        )
    return result


def report():
    results = {stage: totals(stage) for stage in ("blue", "bag", "survey", "extra")}
    ssl = json.loads(Path("data/interim/seafloor_v2/ssl.json").read_bytes())
    blue = results["blue"]
    if not (
        ssl["completed"]
        and ssl["hashes_sha256"] == blue["ssl_digests_sha256"]
        and ssl["rows_in_opened_shards"]
        == blue["products"]["BlueTopo"]["ssl"]
        >= 250000
        and ssl["duplicate_shards"] == 0
        and ssl["full_epochs"] >= 1
        and blue["unique_units"] == 4699
        and blue["products"]["BlueTopo"]["projected_km2"] >= 50000
    ):
        raise ValueError("Corpus audit failed")
    atomic(
        METRICS / "coverage.json",
        (
            json.dumps(results, sort_keys=True, indent=2, allow_nan=False) + "\n"
        ).encode(),
    )
    print({k: (v["completed"], v["requested"]) for k, v in results.items()})


if __name__ == "__main__":
    report()
