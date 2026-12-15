"""Probe reliability of the same-model review without inventing human ground truth."""

import argparse
import json
import re
from collections import Counter, defaultdict

from pipeline.acquire import atomic, sha
from pipeline.cloud.language import key, version
from pipeline.phase1b import queues
from pipeline.phase1b.fields import FIELDS, METRICS, PRE_REVIEW

FIELDS_TO_TEST = {
    "year_built",
    "year_sunk",
    "shipyard",
    "owner",
    "build_city",
    "cause_primary",
    "origin_port",
    "destination_port",
    "attacking_vessel",
    "lives_lost",
    "survivors",
    "vessel_type",
    "cargo_detail",
    "length_m",
    "engine_hp",
    "hull_material",
    "tonnage",
    "crew_count",
    "nationality_flag",
    "propulsion_type",
}


def controls():
    """Matched synthetic controls. Each wrong value is also mentioned in the passage."""
    for i in range(32):
        built = 1841 + i * 3
        sunk = built + 15 + i % 9
        dead, saved = 1 + i % 16, 23 + i
        record = f"The steamer was launched and built in {built}. She foundered in {sunk}. Of those aboard {saved} survived and {dead} died."
        for k, x, y in [
            ("year_built", built, sunk),
            ("year_sunk", sunk, built),
            ("survivors", saved, dead),
            ("lives_lost", dead, saved),
        ]:
            yield "positive", record, k, x
            yield "negative", record, k, y
    for i in range(32):
        yield (
            "absent",
            f"The schooner grounded during a gale in {1823 + i}.",
            "lives_lost",
            i + 1,
        )


def sample():
    import pandas as pd

    data = pd.read_parquet(
        PRE_REVIEW, columns=["rid", "model_fields", *sorted(FIELDS_TO_TEST)]
    )
    obs = pd.read_parquet(queues.OBS, columns=["rid", "source", "narrative"])
    d = data.merge(obs, on="rid", validate="1:1")
    groups = defaultdict(dict)
    for row in d.loc[d.model_fields.str.len().gt(0)].itertuples():
        if len(row.narrative.encode()) > 5150:
            continue
        for name in sorted(FIELDS_TO_TEST.intersection(row.model_fields)):
            value = getattr(row, name)
            if pd.isna(value):
                continue
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            groups[name][key(row.narrative)] = (row.source, row.narrative, value)
    # Independent deterministic draw. No score, judge decision or historical benchmark is used.
    for k, values in sorted(groups.items()):
        for h in sorted(values, key=lambda h: key("one-field/" + k + h))[:52]:
            group, text, value = values[h]
            yield group, text, k, value


def requests():
    cases = {}
    for rows in [controls(), sample()]:
        for group, text, name, value in rows:
            payload = json.dumps(
                dict(text=text, field=name, value=value),
                ensure_ascii=False,
                allow_nan=False,
            )
            cases[key(payload)] = (payload, group)
    return cases


def norm(s):
    return " ".join(re.sub(r"\s+", " ", s).casefold().split())


def score(cases):
    responses = queues.collect("challenge")
    if responses.keys() != cases.keys():
        raise ValueError("Missing field decisions")
    synthetic = {"positive", "negative", "absent"}
    scores = defaultdict(Counter)
    for h, (payload, group) in cases.items():
        q = json.loads(payload)
        r = responses[h]
        if set(r) != {"verdict", "quote"} or r["verdict"] not in {
            "supported",
            "contradicted",
            "insufficient",
        }:
            raise ValueError("Invalid response")
        literal = bool(norm(r["quote"]) and norm(r["quote"]) in norm(q["text"]))
        for bucket in (
            [group]
            if group in synthetic
            else ["unified", "field/" + q["field"], "source/" + group]
        ):
            scores[bucket].update(["n", r["verdict"]])
            if literal and r["verdict"] == "supported":
                scores[bucket]["supported_with_literal"] += 1
    summary = dict(
        pre_review_fields=sha(PRE_REVIEW),
        released_fields=sha(FIELDS),
        schema=version("challenge"),
        samples=len(cases),
        controls="Synthetic contrasts with swapped loss/build years and death/survivor counts, plus omitted deaths",
        limitations="Same model. No independent gold. Diagnostic only. Stratified short single-segment claims.",
        scores=scores,
    )
    atomic(
        METRICS / "challenge.json",
        (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode(),
    )
    for k in sorted(synthetic | {"unified"}):
        print(k, dict(scores[k]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode")
    args = p.parse_args()
    cases = requests()
    if args.mode == "score":
        score(cases)
    else:
        queues.issue("challenge", args.mode, {k: v[0] for k, v in cases.items()})
