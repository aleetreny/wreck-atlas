"""Blind recovery of structured AUCHD facts from the separately supplied General History.

These are checks on information recovery, not span annotation. A catalogue fact
may not be in the prose. Never use regional_fields() to predict these targets.
"""

import re
from types import SimpleNamespace

from pipeline.extract import extract
from pipeline.normalize import clean, year

# Single, explicit source categories. No matching against the prediction.
LOSS = {
    "ran aground": "grounding",
    "went aground": "grounding",
    "grounded": "grounding",
    "stranded": "grounding",
    "driven ashore": "grounding",
    "went ashore": "grounding",
    "fire": "fire",
    "burnt": "fire",
    "burned": "fire",
    "explosion": "explosion",
    "scuttled": "scuttled",
    "collision": "collision",
    "foundered": "foundered",
    "torpedoed": "torpedo",
    "sprang a leak": "flooding",
    "capsized": "capsized",
    "gale": "storm",
    "storm": "storm",
    "cyclone": "storm",
    "mined": "mine",
}
MOTOR = {
    "COMPOUND": "steam",
    "TRPLEXPN": "steam",
    "QDRPEXPN": "steam",
    "DIESEL": "motor",
    "STMTRBNE": "turbine",
}


def city(value):
    v = (clean(value) or "").split(",")[0].strip()
    if (
        v.casefold()
        in {
            "n/a",
            "na",
            "not known",
            "not applicable",
            "nil",
            "various",
            "unknown",
            "local",
        }
        or len(v) < 2
        or "?" in v
    ):
        return None
    return v


def catalogue(r):
    return dict(
        year_built=year(r.structured_built),
        origin_port=city(r.origin_hint),
        destination_port=city(r.destination_hint),
        cause_primary=LOSS.get((clean(r.cause_hint) or "").casefold()),
        propulsion_type=MOTOR.get(
            (clean(r.engine_hint) or "").split(" ", 1)[0].upper()
        ),
    )


def audit(d, hashes, valid):
    data = d[d.source.eq("AUCHD") & d.narrative.notna()].sort_values("rid")
    # An initial development pass examined IDs through 2146.
    data = data[data.source_id.str.split(":").str[-1].astype(int) > 2146]
    items = []
    for r in data.itertuples():
        x = SimpleNamespace(
            narrative=r.narrative,
            year_sunk=None,
            ship_type=None,
            cargo=None,
            tonnage=None,
            tonnage_type=None,
        )
        truth = catalogue(r)
        rules = extract(x)
        reader = valid.get(hashes.get(r.rid), {})
        for k, v in truth.items():
            if v is None:
                continue
            mention = bool(
                re.search(r"(?<!\w)" + re.escape(str(v)) + r"(?!\w)", r.narrative, re.I)
            )
            items.append(
                (
                    k,
                    str(v).casefold(),
                    mention,
                    str(rules.get(k) or "").casefold(),
                    str(reader.get(k) or "").casefold(),
                )
            )

    def measure(rows, j):
        support = len(rows)
        predicted = sum(bool(v[j]) for v in rows)
        exact = sum(v[1] == v[j] for v in rows)
        return dict(
            n_ref=support,
            n_pred=predicted,
            correct=exact,
            conditional_precision=exact / predicted if predicted else None,
            recovery=exact / support if support else None,
            f1=2 * exact / (support + predicted) if support else None,
        )

    results = {}
    for field in sorted({v[0] for v in items}):
        rows = [v for v in items if v[0] == field]
        panel = {"all_labelled": rows}
        if field in {"year_built", "origin_port", "destination_port"}:
            panel["literal_mention"] = [v for v in rows if v[2]]
        results[field] = {
            n: dict(rules=measure(t, 3), reader=measure(t, 4)) for n, t in panel.items()
        }
    return dict(
        histories=len(data),
        with_valid_reader=int(data.rid.map(hashes).isin(valid).sum()),
        results=results,
    )
