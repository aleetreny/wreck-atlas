"""Audit recall of the inference queues and second-pass error flags.

The judge sees the unfiltered output, never the eventual merged catalogue.
"""

from collections import Counter, defaultdict
import json

import pandas as pd

from pipeline.acquire import atomic, sha
from pipeline.cloud.language import key, REV, MODEL, SHORT, version
from pipeline.phase1b import queues, ground
from pipeline.phase1b.fields import METRICS

MISSING = {
    "origin_port",
    "destination_port",
    "year_built",
    "propulsion_type",
    "cause_primary",
    "lives_lost",
}


def checks(answer, raw):
    if set(answer) != {"unsupported", "missing"}:
        raise ValueError("Judge schema")
    out = {}
    for name, permitted in (("unsupported", set(raw)), ("missing", MISSING - set(raw))):
        values = answer[name]
        if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
            raise ValueError("Judge response type")
        fields = {SHORT.get(field, field) for field in values}
        out[name] = fields & permitted
        out[name + "_unknown"] = len(fields - permitted)
    return out


def audit():
    obs = pd.read_parquet(
        queues.OBS, columns=["narrative", "source", "rid"]
    ).sort_values("rid")
    docs = queues.documents(obs)
    chunks, groups = queues.segments(docs)
    extracted = queues.collect("read")
    if set(chunks) != set(extracted):
        raise ValueError("Read queue missing segments or unexpected results")
    pairs = dict(queues.lines(queues.ROOT / "ambiguous.gz"))
    all_pairs = queues.collect("pairs")
    answers = {k: v for k, v in all_pairs.items() if k in pairs}
    if set(answers) != set(pairs) or not all(
        0 <= x["confidence"] <= 1 for x in answers.values()
    ):
        raise ValueError("Pair response coverage")
    requests = queues.judge_queue(obs, docs, groups)
    verdicts = queues.collect("judge")
    if set(requests) != set(verdicts) or len(requests) < 300:
        raise ValueError("Judge response coverage")
    sources = (
        obs.dropna(subset=["narrative"])
        .drop_duplicates("narrative")
        .set_index("narrative")
        .source
    )
    origins = {}
    for doc in sources.index:
        if doc.strip():
            for h in groups[key(doc)]:
                origins.setdefault(h, doc)
    strata = defaultdict(Counter)
    all_cases = Counter()
    flags = {
        name: Counter()
        for name in (
            "predictions",
            "unsupported",
            "missing",
            "retained_flagged",
            "missing_eligible",
        )
    }
    for idx, payload in requests.items():
        o = json.loads(payload)
        raw = o["proposal"]
        t = o["source"]
        if key(payload) != idx or raw != extracted[key(t)]:
            raise ValueError("Invalid judge request")
        audit = checks(verdicts[idx], raw)
        grounded = ground.validate(raw, t)
        flags["predictions"].update(raw.keys())
        flags["unsupported"].update(audit["unsupported"])
        flags["retained_flagged"].update(audit["unsupported"] & grounded.keys())
        flags["missing"].update(audit["missing"])
        flags["missing_eligible"].update(MISSING - raw.keys())
        row = dict(
            n=1,
            short=int(len(t) <= 220),
            empty=int(not raw),
            flagged_unsupported=int(bool(audit["unsupported"])),
            flagged_missing=int(bool(audit["missing"])),
            unrecognized_flags=audit["missing_unknown"] + audit["unsupported_unknown"],
        )
        doc = origins[key(t)]
        row["over_3300_bytes"] = int(len(doc.encode()) > 3300)
        row["split"] = int(len(groups[key(doc)]) > 1)
        strata[sources.at[doc]].update(row)
        all_cases.update(row)
    proofs = {}
    for task in ("read", "judge", "pairs"):
        for path in sorted(queues.ROOT.glob(f"wreck-atlas-{task}-*.json")):
            if ".config." in path.name:
                continue
            data = json.loads(path.read_bytes())["result"]
            if data.get("schema") != version(task):
                continue
            proofs[path.stem] = dict(
                receipt_sha256=sha(path),
                **{
                    k: data[k]
                    for k in (
                        "rows",
                        "requested",
                        "input_tokens",
                        "completion_tokens",
                        "gpu",
                        "invalid",
                        "input_sha256",
                        "seconds",
                    )
                },
            )
    result = dict(
        model=MODEL,
        revision=REV,
        observations=sha(queues.OBS),
        schema={stage: version(stage) for stage in queues.TASKS},
        distinct_texts=len(docs),
        unified_distinct=int(obs.narrative.nunique()),
        legacy_distinct=len(queues.documents()),
        distinct_segments=len(chunks),
        read_answers=len(extracted),
        split_documents=sum(len(rows) > 1 for rows in groups.values()),
        empty_segments=sum(not v for v in extracted.values()),
        adjudicated_prompts=len(pairs),
        pilot_only_prompts=len(all_pairs) - len(answers),
        decisions=Counter(x["decision"] for x in answers.values()),
        same_model_review=True,
        human_gold=False,
        judge=all_cases,
        by_first_source=strata,
        fields=flags,
        runs=proofs,
    )
    atomic(
        METRICS / "inference.json",
        (json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n").encode(),
    )
    print(all_cases, len(strata), len(chunks), len(pairs))


if __name__ == "__main__":
    audit()
