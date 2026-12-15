"""Run disjoint public-only bathymetry queues on disposable CPU workers."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import time

from pipeline.cloud.language import ROOT, pack
from pipeline.cloud.sea import process

INPUT = Path("/work/in")
FILE = r"(survey|extra)-daytona-[a-z]+-[0-9]{2}\.gz"
ARTIFACT = r"(windows|crops)-[0-9]{6}\.npz"


def check(value, msg):
    if not value:
        raise ValueError(msg)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def jobs(path):
    with gzip.open(path) as stream:
        header, *items = map(json.loads, stream)
    check(header == {"blocked": []} and items, "Unsupported header or empty batch")
    stage = path.name.split("-")[0]
    for item in items:
        check(not item.get("ssl"), "Training disabled")
        if stage == "survey":
            check(not item["points"] and item["evaluation"], "Background only")
        else:
            check(
                stage == "extra"
                and not item["evaluation"]
                and item["core_strict_open"],
                "Only explicitly open, non-evaluation charts",
            )
    return items


def split(source, label, count, sample):
    check(re.fullmatch(r"(survey|extra)-[a-z-]+\.gz", source), "Invalid input")
    check(re.fullmatch(r"[a-z]+", label) and 1 <= count <= 6, "Invalid queue")
    stage = source.split("-")[0]
    rows = jobs(ROOT / source)
    check(0 <= sample < len(rows), "Pilot size")
    batches = [rows[:sample]] if sample else []
    batches += [rows[sample + i :: count] for i in range(count)]
    for n, batch in enumerate(batches):
        if not batch:
            continue
        path = ROOT / f"{stage}-daytona-{label}-{n:02}.gz"
        if path.exists():
            check(jobs(path) == batch, "Queue changed")
        else:
            pack(path, [{"blocked": []}, *batch])
        print(path.name, len(batch), digest(path))


def backoff():
    """One delayed, serial retry of UK background requests rate-limited on this worker."""
    from collections import Counter

    requests = {q["id"]: q for q in jobs(ROOT / "survey-remaining.gz")}
    seen = Counter()
    limited = set()
    for path in ROOT.glob("wreck-atlas-survey-*/tiles.gz"):
        receipt = json.loads(path.parent.with_suffix(".json").read_bytes())
        check(
            receipt["result"]["tiles_sha256"] == digest(path), "Changed survey results"
        )
        with gzip.open(path) as stream:
            for item in map(json.loads, stream):
                key = item["id"]
                if key not in requests:
                    continue
                seen[key] += 1
                if (
                    receipt.get("provider") == "daytona"
                    and item.get("error") == "HTTPError"
                    and item.get("message", "").startswith(
                        "429 Client Error: Too Many Requests"
                    )
                    and requests[key]["url"].startswith(
                        "https://environment.data.gov.uk/tiles/"
                    )
                ):
                    start = datetime.fromisoformat(receipt["started"]).timestamp()
                    if time.time() - (start + receipt["duration_s"]) >= 600:
                        limited.add(key)
    eligible = [q for k, q in requests.items() if k in limited and seen[k] == 1]
    if eligible:
        name = ROOT / "survey-daytona-slow-00.gz"
        check(not name.exists(), "Single recovery queue")
        print(name.name, len(eligible), pack(name, [{"blocked": []}, *eligible]))
    else:
        print("No eligible retries")


class LocalDisk:
    @staticmethod
    def commit():
        # The worker writes directly to its own disk. No shared volume to flush.
        pass


def worker(args):
    source, seconds, threads = args
    check(re.fullmatch(FILE, source), "Unknown worker queue")
    queue = INPUT / source
    rows = jobs(queue)
    name = "wreck-atlas-" + queue.stem
    folder = Path(name)
    folder.mkdir()
    stage = source.split("-")[0]
    cfg = dict(
        provider="daytona",
        name=name,
        stage=stage,
        seconds=seconds,
        options=dict(file=source, sha=digest(queue), threads=threads, batch=4),
    )
    if stage == "survey":
        check(threads == 1, "Serial UK access")
        pause = 12 if source == "survey-daytona-slow-00.gz" else 2
        os.environ["DEFRA_PAUSE_SECONDS"] = str(pause)
        cfg["options"]["pause_s"] = pause
    cfgfile = Path(name + ".config.json")
    cfgfile.write_text(json.dumps(cfg, sort_keys=True))
    started = datetime.now(timezone.utc).isoformat()
    start = time.monotonic()
    result = process(cfg, folder, LocalDisk())
    elapsed = time.monotonic() - start
    check(
        len(rows) == result["requested"] and result["ssl"] == 0,
        "Unexpected process result",
    )
    receipt = Path(name + ".json")
    receipt.write_text(
        json.dumps(
            dict(
                provider="daytona",
                stage=stage,
                started=started,
                duration_s=elapsed,
                result=result,
            ),
            sort_keys=True,
            allow_nan=False,
        )
    )
    with tarfile.open(name + ".tar", "x") as bundle:
        for path in [
            receipt,
            cfgfile,
            folder / "tiles.gz",
            *(folder / k for k in result["packs"]),
        ]:
            bundle.add(path, recursive=False)
    print(
        name,
        result["processed"],
        result["failed"],
        result["charts"],
        round(elapsed, 2),
        digest(Path(name + ".tar")),
        flush=True,
    )


def install(bundle):
    """Stream regular files only, allowlist paths and verify before installation."""
    name = bundle.stem
    source = name.removeprefix("wreck-atlas-") + ".gz"
    check(
        name.startswith("wreck-atlas-") and re.fullmatch(FILE, source), "Invalid bundle"
    )
    receipt, cfgfile = name + ".json", name + ".config.json"
    check(shutil.disk_usage(ROOT).free > 30 * 1024**3 + bundle.stat().st_size, "Disk")
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        dest = Path(tmp)
        (dest / name).mkdir()
        with tarfile.open(bundle, mode="r:") as tar:
            for entry in tar:
                check(
                    entry.isfile()
                    and (
                        entry.name in {receipt, cfgfile, name + "/tiles.gz"}
                        or re.fullmatch(name + "/" + ARTIFACT, entry.name)
                    ),
                    "Invalid entry",
                )
                with (
                    tar.extractfile(entry) as src,
                    (dest / entry.name).open("xb") as out,
                ):
                    shutil.copyfileobj(src, out)
        data = json.loads((dest / receipt).read_bytes())
        cfg = json.loads((dest / cfgfile).read_bytes())
        result = data["result"]
        check(
            cfg["name"] == name
            and data["stage"] == cfg["stage"] == source.split("-")[0]
            and cfg["provider"] == data["provider"] == "daytona"
            and cfg["options"]["file"] == source
            and cfg["options"]["sha"]
            == digest(ROOT / source)
            == result["input_sha256"],
            "Receipt",
        )
        rows = jobs(ROOT / source)
        folder = dest / name
        files = {**result["packs"], "tiles.gz": result["tiles_sha256"]}
        check(
            {x.name: digest(x) for x in folder.iterdir()} == files, "Incorrect payload"
        )
        with gzip.open(folder / "tiles.gz") as stream:
            tiles = list(map(json.loads, stream))
        check(
            result["requested"] == len(rows)
            and 0 < len(tiles) == result["processed"] <= len(rows)
            and [t["id"] for t in tiles] == [r["id"] for r in rows[: len(tiles)]]
            and sum("error" in t for t in tiles) == result["failed"],
            "Order or cardinality",
        )
        check(
            not any((ROOT / f).exists() for f in (receipt, cfgfile, name)),
            "Already installed",
        )
        for f in (name, cfgfile, receipt):
            (dest / f).rename(ROOT / f)
        print(name, result["processed"], result["failed"], result["charts"])


def account():
    """Price the lifetime of the sandbox once, not the sum of overlapping tasks."""
    from pipeline.acquire import atomic
    from pipeline.phase1b.fields import METRICS

    proof = ROOT / "daytona-sandbox.json"
    meta = json.loads(proof.read_bytes())
    check(
        meta["deletion_verified"] and meta["region"] == "eu-central-fra-1",
        "Sandbox closure",
    )
    created = datetime.fromisoformat(meta["created_at"])
    deleted = datetime.fromisoformat(meta["deletion_checked_at"])
    seconds = Decimal(str((deleted - created).total_seconds()))
    check(0 < seconds <= meta["lifetime_seconds"] + 60, "Sandbox lifetime")
    check(
        meta["cores"] == 2 and meta["memory_mib"] == 8192 and meta["disk_mib"] == 16384,
        "Unexpected CPU or memory allocation",
    )
    hourly = 4 * Decimal("0.0504") + 8 * Decimal("0.0162") + 11 * Decimal("0.000108")
    report = dict(
        **meta,
        proof_sha256=digest(proof),
        lifetime_s=float(seconds),
        price_url="https://www.daytona.io/pricing",
        estimate_basis="Linux, 4 vCPU, 8 GiB RAM and 11 billable GiB disk, before credits",
        estimated_usd=str((seconds * hourly / 3600).quantize(Decimal("0.000001"))),
        usd_per_hour=str(hourly),
        runs={},
    )
    for file in sorted(ROOT.glob("wreck-atlas-*-daytona-*.json")):
        if file.name.endswith(".config.json"):
            continue
        record = json.loads(file.read_bytes())
        config = file.with_suffix(".config.json")
        settings = json.loads(config.read_bytes())
        queue = ROOT / settings["options"]["file"]
        when = datetime.fromisoformat(record["started"])
        result = record["result"]
        check(
            record["provider"] == settings["provider"] == "daytona"
            and settings["name"] == file.stem
            and record["stage"] == settings["stage"] in {"survey", "extra"}
            and created
            <= when
            < when + timedelta(seconds=record["duration_s"])
            <= deleted
            and digest(queue) == settings["options"]["sha"] == result["input_sha256"]
            and result["ssl"] == 0
            and len(jobs(queue)) == result["requested"],
            "Unverified CPU delivery",
        )
        report["runs"][file.stem] = dict(
            config_sha256=digest(config),
            receipt_sha256=digest(file),
            started=record["started"],
            duration_s=record["duration_s"],
            **{
                k: result[k]
                for k in ("requested", "processed", "failed", "charts", "input_sha256")
            },
        )
    check(report["runs"], "Missing CPU deliveries")
    atomic(
        METRICS / "daytona.json",
        (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(),
    )
    return report


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("backoff")
    actions.add_parser("account")
    s = actions.add_parser("split")
    s.add_argument("source")
    s.add_argument("label")
    s.add_argument("count", type=int)
    s.add_argument("sample", type=int)
    w = actions.add_parser("work")
    w.add_argument("seconds", type=int)
    w.add_argument("threads", type=int, choices=(1, 2))
    w.add_argument("queues", nargs="+")
    actions.add_parser("install").add_argument("bundle", type=Path)
    a = parser.parse_args()
    if a.action == "account":
        print(account()["estimated_usd"])
    elif a.action == "backoff":
        backoff()
    elif a.action == "split":
        split(a.source, a.label, a.count, a.sample)
    elif a.action == "install":
        install(a.bundle)
    else:
        check(
            90 <= a.seconds <= 13000 and len(a.queues) * a.threads <= 6,
            "Resource bounds",
        )
        check(
            len(a.queues) == 1 or all(q.startswith("extra-") for q in a.queues),
            "Only one UK queue at a time",
        )
        with ProcessPoolExecutor(max_workers=len(a.queues)) as pool:
            list(pool.map(worker, [(q, a.seconds, a.threads) for q in a.queues]))
