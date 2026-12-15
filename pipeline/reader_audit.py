"""Account for all source narratives, including explicit refusals to extract."""

import json
from collections import Counter

import pandas as pd

from pipeline.acquire import atomic, sha
from pipeline.llm import CAUSE, PROP, RETRY_PROMPT, REV, VERSION, WORK, key, validate


def check_response(obj, text, previous):
    if obj["revision"] != REV or obj["prompt"] != VERSION:
        raise ValueError("Unknown local reader")
    if previous is None:
        if "retry" in obj:
            raise ValueError("Missing original")
    elif (
        previous.get("retry")
        or "rejected" not in previous
        or obj.get("retry") != key(RETRY_PROMPT)
    ):
        raise ValueError("Unexpected re-read")
    if ("fields" in obj) == ("rejected" in obj):
        raise ValueError("Invalid response state")
    if "fields" in obj:
        f = obj["fields"]
        encoded = [
            CAUSE.index(f["cause_primary"]),
            PROP.index(f["propulsion_type"]),
            f["year_built"],
            f["origin_port"],
            f["destination_port"],
        ]
        encoded[:2] = [i or None for i in encoded[:2]]
        if validate(json.dumps(encoded), text) != f:
            raise ValueError("Invalid extracted schema")


def run():
    d = pd.read_parquet(
        WORK / "observations.parquet",
        columns=["rid", "source", "original_id", "exclusion", "narrative"],
    )
    d = d[d.narrative.notna() & ~d.exclusion.eq("third_party").fillna(False)].copy()
    index = pd.read_parquet(WORK / "text_index.parquet").set_index("rid").text_hash
    if (
        not d.rid.is_unique
        or not index.index.is_unique
        or set(index.index) != set(d.rid)
    ):
        raise ValueError("Narrative index differs from inputs")
    d["digest"] = d.rid.map(index)
    queue = {}
    with (WORK / "reader.jsonl").open() as stream:
        for line in stream:
            digest, text = json.loads(line)
            if digest != key(text) or digest in queue:
                raise ValueError("Wrong text hash")
            queue[digest] = text
    if set(queue) != set(index):
        raise ValueError("Wrong queue")
    longer = dict(
        zip(d[d.source.eq("UKHO")].original_id, d[d.source.eq("UKHO")].narrative)
    )
    for row in d.itertuples():
        if queue[row.digest] == row.narrative:
            continue
        if not (
            row.source == "EMOD_WW"
            and longer.get(row.original_id) == queue[row.digest]
            and queue[row.digest].startswith(row.narrative)
        ):
            raise ValueError("Text mismatch outside verified UKHO prefix")
    result = {}
    log = WORK / f"reader-{VERSION}.jsonl"
    with log.open() as stream:
        for line in stream:
            obj = json.loads(line)
            digest = obj["hash"]
            if digest in queue:
                check_response(obj, queue[digest], result.get(digest))
                result[digest] = obj
    if set(result) != set(queue):
        raise ValueError(f"{len(queue) - len(result)} texts unprocessed")
    rejected = {h for h, obj in result.items() if "rejected" in obj}
    if any("retry" not in result[h] for h in rejected):
        raise ValueError("Reader retry pending")
    fields = pd.read_parquet(
        WORK / "fields.parquet", columns=["rid", "crosscheck"]
    ).set_index("rid")
    if not fields.index.is_unique or not d.rid.isin(fields.index).all():
        raise ValueError("Unaccounted NLP input")
    d["valid"] = ~d.digest.isin(rejected)
    if not d.rid.map(fields.crosscheck).notna().eq(d.valid).all():
        raise ValueError("Materialized extraction has a stale reader")
    report = dict(
        revision=REV,
        prompt=VERSION,
        log_sha256=sha(log),
        input_sha256=sha(WORK / "reader.jsonl"),
        narratives=len(d),
        distinct=len(queue),
        valid=len(result) - len(rejected),
        retried=sum("retry" in r for r in result.values()),
        rejected=len(rejected),
        reasons=Counter(result[h]["rejected"] for h in rejected),
        sources=d.groupby("source")
        .agg(
            narratives=("digest", "size"),
            unique=("digest", "nunique"),
            valid=("valid", "sum"),
        )
        .to_dict("index"),
    )
    atomic(
        WORK / "validation/reader_receipts.json",
        json.dumps(report, sort_keys=True, indent=2).encode(),
    )
    print(
        {
            k: v
            for k, v in report.items()
            if k in ("valid", "retried", "rejected", "distinct", "narratives")
        }
    )


if __name__ == "__main__":
    run()
