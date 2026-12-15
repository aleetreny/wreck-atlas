"""Recount published descriptions after removing fields synthesized in regional ETL."""

import re
import unicodedata

import pandas as pd

from pipeline.normalize import WORK

LABELS = {
    "RAA": ("County:", "Placement:"),
    "NS": ("Location:", "Lives lost:", "Built at:"),
    "FHA": ("Municipality:", "Dating:"),
    "ZUID": ("Period:", "Material:"),
    "HED": ("UKHO no:", "Designation:"),
    "ADRI": ("Location:", "Seabed:", "Literature:"),
}
EMPTY_SE = (
    "För beskrivning av lämningen se Inventeringsbok under Dokument och bilder.",
    "Beskrivningen är inte kvalitetssäkrad. Information kan saknas, vara felaktig eller inaktuell.",
)


def body(source, text):
    if source == "WAM":
        # Only the original sinking field may carry prose. Discard the other labels.
        text = " ".join(
            p.removeprefix("Sinking: ")
            for p in text.split(" | ")
            if p.startswith("Sinking: ")
        )
    elif source in LABELS:
        text = " ".join(
            p for p in text.split(" | ") if not p.startswith(LABELS[source])
        )
    if source == "RAA":
        for phrase in EMPTY_SE:
            text = text.replace(phrase, " ")
        text = text.replace("Tradition: ", " ")
    return " ".join(unicodedata.normalize("NFC", text).split())


def audit():
    d = pd.read_parquet(WORK / "linked.parquet", columns=["source", "narrative"])
    union = set()
    full = set()
    result = {}
    for s, sub in d.groupby("source"):
        raw = sub.narrative.dropna()
        strings = raw[raw.str.len().ge(80)]
        cleaned = [body(s, t) for t in strings]
        long = [t for t in cleaned if len(t) >= 80]
        result[s] = {
            "rows": len(raw),
            "normalized_distinct80": strings.nunique(),
            "body_rows80": len(long),
            "body_distinct80": len(set(long)),
        }
        union.update(long)
        full.update(strings)
    return {
        "normalized_distinct80": len(full),
        "body_distinct80": len(union),
        "body_casefold80": len({t.casefold() for t in union}),
        # Sensitivity only. Surveys with different numbers may be different histories.
        "numeric_template80": len({re.sub(r"\d+", "#", t.casefold()) for t in union}),
        "by_source": result,
    }
