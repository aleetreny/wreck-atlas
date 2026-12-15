"""Two independent readers, no inferred labels, and an explicit disagreement trail."""

import json
from collections import Counter
from hashlib import sha256

import pandas as pd

from pipeline.acquire import atomic, sha
from pipeline.extract import CARGO, CAUSES, FIELDS, PROPULSION
from pipeline.normalize import clean

VOCAB = {
    "cause_primary": CAUSES,
    "cause_secondary": CAUSES,
    "propulsion_type": PROPULSION,
    "cargo_category": CARGO,
    "ppw_risk_proxy": {"oil_cargo_or_tanker", "powered_gross_400_plus"},
}
NUMERIC = {"lives_lost", "year_built", "engine_hp"}


def blind_packet(root, label, packet):
    """Remove raw row keys and stratification data. Keep the hash as a join key."""
    cols = ["sample_id"]
    if label == "pairs":
        cols += ["metres"] + [
            k + "_" + s
            for s in ("l", "r")
            for k in (
                "name",
                "year_sunk",
                "depth_m",
                "ship_type",
                "position_quality",
                "narrative",
            )
        ]
    elif label == "narratives":
        cols += ["narrative", "ship_type", "year_sunk", "cargo"]
    else:
        raise ValueError("Unexpected task")
    body = (
        packet[cols].to_json(orient="records", lines=True, force_ascii=False).encode()
    )
    digest = sha256(body).hexdigest()
    path = root / f"{label}_blind_{digest[:12]}.jsonl"
    if not path.exists():
        atomic(path, body)
    if sha(path) != digest:
        raise ValueError("Changed blind packet")
    return digest


def strict_object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Repeated JSON key")
    return dict(pairs)


def check_fields(r, fields):
    for f in fields:
        val = r[f]
        if val is None:
            continue
        if f == "match":
            if type(val) is not bool:
                raise ValueError("Not a match flag")
        elif f in NUMERIC:
            if (
                type(val) is not int
                or val < 0
                or (f == "year_built" and not 1 <= val <= 2026)
                or (f == "engine_hp" and not val)
            ):
                raise ValueError("Not an admissible integer")
        elif (
            not isinstance(val, str)
            or not clean(val)
            or (f in VOCAB and val not in VOCAB[f])
        ):
            raise ValueError("Unexpected text or category")


def parse(path, digest, allowed, fields, adjudication=False):
    entries = {}
    keys = {"reviewer", "review_type", "sample_id", "packet_sha256", *fields}
    with path.open(encoding="utf8") as f:
        for line in f:
            r = json.loads(line, object_pairs_hook=strict_object)
            if not isinstance(r, dict) or not keys <= r.keys() <= keys | {"comment"}:
                raise ValueError("Review schema differs from packet")
            uid = r["sample_id"]
            if uid in entries or uid not in allowed or r["packet_sha256"] != digest:
                raise ValueError("Duplicate, foreign or stale review")
            if (
                not isinstance(r["reviewer"], str)
                or not clean(r["reviewer"])
                or r["review_type"] != "human"
            ):
                raise ValueError("Expected human attribution")
            if "comment" in r and not isinstance(r["comment"], str):
                raise ValueError("Invalid review comment")
            if adjudication and not clean(r.get("comment")):
                raise ValueError("Explain adjudication")
            check_fields(r, fields)
            entries[uid] = r
    return entries


def resolve(root, label, packet, digest):
    paths = [
        root / f"{label}_{slot}.jsonl"
        for slot in ("reader_a", "reader_b", "adjudication")
    ]
    if not any(p.exists() for p in paths):
        return None
    if (root / f"{label}_review.jsonl").exists():
        raise ValueError("Keep legacy reviews separate")
    if not all(p.exists() for p in paths[:2]):
        return [], {
            "status": "second_reader_pending",
            "input_sha256": {p.stem: sha(p) for p in paths if p.exists()},
        }
    fields = ["match"] if label == "pairs" else FIELDS
    allowed = set(packet.sample_id)
    a, b = [parse(p, digest, allowed, fields) for p in paths[:2]]
    if not a or a.keys() != b.keys():
        raise ValueError("Reader packets must have the same non-empty sample")

    def people(table):
        return {clean(r["reviewer"]).casefold() for r in table.values()}

    if people(a) & people(b):
        raise ValueError("Overlapping readers")
    errors = Counter()
    disputed = set()
    for uid, row in a.items():
        for f in fields:
            if row[f] != b[uid][f]:
                errors[f] += 1
                disputed.add(uid)
    arb = parse(paths[2], digest, disputed, fields, True) if paths[2].exists() else {}
    if people(arb) & (people(a) | people(b)):
        raise ValueError("Reviewer cannot adjudicate own sample")
    metadata = {
        "read_twice": len(a),
        "disputes": len(disputed),
        "adjudicated": len(arb),
        "disagreements_by_field": {k: errors[k] for k in fields},
        "input_sha256": {p.stem: sha(p) for p in paths if p.exists()},
    }
    if disputed != arb.keys():
        return [], {**metadata, "status": "adjudication_pending"}
    for uid, r in arb.items():
        if any(r[f] != a[uid][f] and a[uid][f] == b[uid][f] for f in fields):
            raise ValueError("Adjudicator changed an agreed field")
    return [arb.get(uid, r) for uid, r in a.items()], metadata


def strata_status(label, packet, ref):
    def cells(frame):
        src = frame.family if label == "pairs" else frame.rid.str.split(":").str[0]
        return pd.Series(list(zip(src, frame.band)), dtype=object)

    observed = cells(ref)
    required = set(cells(packet))
    if len(ref) < 300:
        return "insufficient_n"
    if (label == "pairs" and ref.family.eq("uk_us").sum() < 200) or set(
        observed
    ) != required:
        return "missing_strata"
    return "sufficient_n"
