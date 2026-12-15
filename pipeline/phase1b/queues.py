"""Content-addressed inference queues. The v1 response log is never an input."""

import argparse
import gzip
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

from pipeline.acquire import sha
from pipeline.cloud.language import REV, ROOT, key, pack, version
from pipeline.cloud.worker import VOLUME

OBS = Path("data/interim/unified/observations.parquet")
TASKS = ("read", "pairs", "judge")


def lines(f):
    with gzip.open(f, "rt") as stream:
        for item in stream:
            yield json.loads(item)


def collect(stage):
    results = {}
    for p in sorted(ROOT.glob("wreck-atlas-" + stage + "-*.json")):
        if p.name.endswith(".config.json"):
            continue
        r = json.loads(p.read_bytes())["result"]
        if r.get("schema") != version(stage) or r["revision"] != REV:
            continue
        dest = ROOT / p.stem
        cfg = json.loads(p.with_suffix(".config.json").read_bytes())["options"]
        q = ROOT / cfg["file"]
        if sha(q) != r["input_sha256"]:
            raise ValueError("Input digest")
        if not dest.exists():
            continue
        keys = iter(k for k, _ in lines(q))
        n = 0
        for name, digest in sorted(r["chunks"].items()):
            f = dest / name
            if sha(f) != digest:
                raise ValueError("Output digest")
            for k, x, why in lines(f):
                if next(keys) != k:
                    raise ValueError("Response order")
                n += 1
                if x is not None and why == "stop":
                    results[k] = x
        if n != r["rows"]:
            raise ValueError("Truncated response set")
    return results


def fetch(job):
    """Pull only completed compact outputs. Always verify each payload before use."""
    dest = ROOT / job
    if not re.fullmatch("wreck-atlas-[a-z0-9-]+", job):
        raise ValueError("Job")
    receipt = json.loads(dest.with_suffix(".json").read_bytes())
    r = receipt["result"]
    hashes = r.get("chunks", r.get("packs", {})).copy()
    if "tiles_sha256" in r:
        hashes["tiles.gz"] = r["tiles_sha256"]
    if shutil.disk_usage(".").free < 35 * 1024**3:
        raise RuntimeError("Disk limit")
    dest.mkdir(exist_ok=True)
    if not all((dest / k).is_file() and sha(dest / k) == v for k, v in hashes.items()):
        subprocess.run(
            [
                "modal",
                "volume",
                "get",
                "--profile",
                "alejandrotreny100",
                "--force",
                VOLUME,
                "/runs/" + job,
                str(dest.parent),
            ],
            check=True,
        )
    for name, value in hashes.items():
        if sha(dest / name) != value:
            raise ValueError("Invalid remote file")
    print(
        job,
        {
            k: v
            for k, v in r.items()
            if isinstance(v, (str, float, int)) and not k.endswith("sha256")
        },
    )


def chunks(s, max_bytes=5150, overlap=195):
    raw = s.encode()
    start = 0
    while True:
        part = raw[start : start + max_bytes].decode("utf8", "ignore")
        yield part
        if start + max_bytes >= len(raw):
            return
        start += max_bytes - overlap


def documents(obs=None):
    legacy = dict(json.loads(line) for line in open("data/interim/reader.jsonl"))
    if not all(key(t) == k for k, t in legacy.items()):
        raise ValueError("Wrong legacy key")
    if obs is not None:
        for t in obs.narrative.dropna().unique():
            if t.strip():
                legacy[key(t)] = t
    return legacy


def segments(docs):
    result = {}
    groups = {}
    for k, s in docs.items():
        names = []
        for c in chunks(s):
            addr = key(c)
            result[addr] = c
            names.append(addr)
        groups[k] = names
    return result, groups


def issue(stage, suffix, queue, limit=None):
    done = collect(stage)
    rows = [(k, t) for k, t in sorted(queue.items()) if k not in done]
    random.Random(35027).shuffle(rows)
    if limit:
        rows = rows[:limit]
    if not rows:
        print("All inputs accounted for", len(queue))
        return
    p = ROOT / f"{stage}-{suffix}.gz"
    if p.exists():
        if list(lines(p)) != [list(r) for r in rows]:
            raise ValueError("Immutable queue name already used")
        h = sha(p)
    else:
        h = pack(p, rows)
    print("queued", len(rows), "from", len(queue), p.name, h)


def judge_queue(obs, docs, parts):
    from collections import defaultdict

    extracted = collect("read")
    strata = defaultdict(list)
    for row in obs.dropna(subset=["narrative"]).sort_values("rid").itertuples():
        t = row.narrative
        k = key(t)
        if not t.strip():
            continue
        band = (
            "split"
            if len(parts[k]) > 1
            else "extended"
            if len(t.encode()) > 3300
            else "long"
            if len(t) > 220
            else "short"
        )
        strata[(row.source, band, any(extracted[h] for h in parts[k]))].append(k)
    result = {}
    for group, items in sorted(strata.items()):
        for k in sorted(set(items), key=lambda h: key("judge-" + h))[:24]:
            # Audit all chunks of sampled long texts without truncating the tail.
            for segment in chunks(docs[k]):
                payload = json.dumps(
                    dict(source=segment, proposal=extracted[key(segment)]),
                    ensure_ascii=False,
                )
                result[key(payload)] = payload
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["base", "complete", "judge", "fetch", "pairs"])
    p.add_argument("suffix")
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    if a.mode == "fetch":
        return fetch("wreck-atlas-" + a.suffix)
    if a.mode == "pairs":
        q = dict(lines(ROOT / "ambiguous.gz"))
        return issue("pairs", a.suffix, q, a.limit)
    import pandas as pd

    obs = (
        None
        if a.mode == "base"
        else pd.read_parquet(OBS, columns=["rid", "source", "narrative"])
    )
    docs = documents(obs)
    data, groups = segments(docs)
    print("documents", len(docs), "segments", len(data))
    if a.mode == "judge":
        return issue("judge", a.suffix, judge_queue(obs, docs, groups), a.limit)
    issue("read", a.suffix, data, a.limit)


if __name__ == "__main__":
    main()
