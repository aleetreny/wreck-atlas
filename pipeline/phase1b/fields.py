"""Fuse independent textual evidence and official attributes at observation level."""

import json
import operator
import re
from collections import Counter
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from pipeline import extract
from pipeline.acquire import atomic, sha
from pipeline.cloud.language import FLOAT, INT, ROOT, TEXT, key, version
from pipeline.phase1b import ground, queues, voyage
from pipeline.phase1b.voyage import EXCL, directed

FIELDS = ROOT / "fields.parquet"
PRE_REVIEW = ROOT / "fields_pre_review.parquet"
METRICS = Path("research/audits/metrics/v2")
SLOTS = ("origin", "destination")
NAMES = [k for k in TEXT if k != "evidence"]


def pack(o):
    return json.dumps(
        o, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def proposals(answers, docs, strict=True):
    parts, groups = queues.segments(docs)
    if strict and set(parts) - answers.keys():
        raise ValueError(f"Missing {len(set(parts) - answers.keys())} responses")
    out = {}
    for k, keys in groups.items():
        if any(h not in answers for h in keys):
            continue
        parsed = [ground.validate(answers[h], parts[h]) for h in keys]
        best = max(parsed, key=lambda g: (len(g["spans"]), g.get("confidence", -1)))
        row = {**best, "spans": dict(best["spans"])}
        # Never splice endpoints across chunks or keep a disputed property.
        for field in set().union(*(r["spans"] for r in parsed)):
            values = {pack(r[field]).casefold() for r in parsed if field in r}
            if len(values) > 1:
                row.pop(field, None)
                row["spans"].pop(field, None)
                if field.endswith("_port"):
                    for slot in SLOTS:
                        row.pop(slot + "_port", None)
                        row["spans"].pop(slot + "_port", None)
            elif field not in row and field not in (
                "origin_port",
                "destination_port",
                "intermediate_ports",
            ):
                r = next(r for r in parsed if field in r)
                row[field], row["spans"][field] = r[field], r["spans"][field]
        out[k] = row
    return out


def load_proposals(strict=True):
    docs = queues.documents(pd.read_parquet(queues.OBS, columns=["narrative"]))
    return proposals(queues.collect("read"), docs, strict)


ADMIN = re.compile(
    r"^(?:skipsfunn .+|charted wreck.*|fartygs-/båtlämning|(?:ikke)?farligvrak|strandetvrak|shipwreck(?: \(protected monument\))?|hulk|craft|wreck|alusten hylyt.*|historical shipwreck|wreck site|unidentified wreck|unknown wreck|shipwreck site)$",
    re.I,
)


def update_proxy(r, out, ev, added):
    """Recompute on a single enriched observation, never pool partial evidence across sites."""
    if out.get("ppw_risk_proxy") not in {None, "powered_gross_400_plus"}:
        return
    if out.get("cargo_category") == "petroleum" or re.search(
        r"\btanker\b", out.get("vessel_type") or "", re.I
    ):
        basis = (
            "cargo_category"
            if out.get("cargo_category") == "petroleum"
            else "vessel_type"
        )
        out["ppw_risk_proxy"] = "oil_cargo_or_tanker"
        ev["ppw_risk_proxy"] = ev.get(basis, basis)
        if basis in added:
            added.add("ppw_risk_proxy")
    elif (
        str(r.tonnage_type).casefold() == "gross"
        and (out.get("tonnage") or 0) >= 400
        and (out.get("year_sunk") or 0) >= 1900
        and out.get("propulsion_type") in ("motor", "steam", "turbine")
    ):
        out["ppw_risk_proxy"] = "powered_gross_400_plus"
        ev["ppw_risk_proxy"] = "tonnage|tonnage_type|propulsion_type|year_sunk"
    elif out.get("ppw_risk_proxy"):
        out["ppw_risk_proxy"] = None
        ev.pop("ppw_risk_proxy", None)
        added.discard("ppw_risk_proxy")


def disputed_roles(t, out):
    """Abstain where the source reverses roles or reports incompatible totals."""
    attacker = out.get("attacking_vessel")
    if attacker and re.search(
        r"(?<!\w)"
        + re.escape(attacker)
        + r"\s+(?:was|had been)\s+(?:lost|sunk|destroyed)\s+in\s+the\s+same\s+attack\b",
        t,
        re.I,
    ):
        yield "attacking_vessel"
    survivors = out.get("survivors")
    if survivors and any(
        int(n) != survivors
        for n in re.findall(
            r"\ball\s+(?:the\s+)?crew\s+of\s+(\d+)\s+(?:(?:were|reported)\s+)?(?:safe|rescued|saved)\b",
            t,
            re.I,
        )
    ):
        yield "survivors"
    if re.search(
        r"\binga\b[^.]{0,60}\btorpeder\w*\s+fungerade\b", t, re.I
    ) and re.search(r"\bbottenventiler\w*\s+öppnades\b", t, re.I):
        for field in ("cause_primary", "cause_secondary"):
            if out.get(field) == "torpedo":
                yield field


def extract_row(r, evidence, *, pre_review=False):
    """Same function for masked external validation and production, no catalogue joins."""
    out = extract.extract(r)
    t = " ".join((extract.clean(r.narrative) or "").split())
    ev = json.loads(out["evidence"])
    added = set()
    matched = {}

    def add(k, v, span):
        out[k] = v
        ev[k] = str(span)[:220]
        added.add(k)

    for k, span in evidence.get("spans", {}).items():
        v = evidence[k]
        if out.get(k) is not None:
            matched[k] = str(v).casefold() == str(out[k]).casefold()
        if k in {"origin_port", "destination_port", "intermediate_ports"}:
            continue
        if k == "attacking_vessel" and not re.search(
            r"\b(?:torped\w*|by|attacked|attack|fire from|u[ -]?\d+|rammed)\b", t, re.I
        ):
            continue
        if k == "ppw_risk_proxy":
            if v == "oil_cargo" and not re.search(
                r"\b(?:carrying|cargo|lad[ei]n|laden|tanker|transporting|loaded|petroleum|fuels?)\b",
                t,
                re.I,
            ):
                continue
            v = "fuel_reported" if v == "fuel_reported" else "oil_cargo_or_tanker"
        if k.startswith("cause_") and re.search(
            r"\b(?:no|never|not|denied|unlikely)\s+" + re.escape(span) + r"\b", t, re.I
        ):
            continue
        if k == "cargo_category":
            v = extract.matches(v.upper(), extract.CARGO)[0] or v.lower()
        if out.get(k) is None or (
            k in {"shipyard", "owner"}
            and len(v) > len(out[k])
            and v.upper().startswith(out[k].upper())
        ):
            add(k, v, span)
    if ADMIN.fullmatch(out.get("vessel_type") or ""):
        out.pop("vessel_type", None)
        ev.pop("vessel_type", None)
        added.discard("vessel_type")
    a, b = (evidence.get(s + "_port") for s in SLOTS)
    voyage.repair(t, out, ev)
    m = directed(t, a, b)
    if m:
        for slot, v in zip(SLOTS, [a, b], strict=True):
            add(slot + "_port", v, m[0])
        if evidence.get("intermediate_ports"):
            via = [
                v
                for v in evidence["intermediate_ports"]
                if v.upper() not in (a.upper(), b.upper())
                and re.search(
                    r"\b(?:via|calling at|by way of) " + voyage.literal(v), m[0], re.I
                )
            ]
            if via:
                add("intermediate_ports", via, m[0])
    elif not out.get("origin_port") and not out.get("destination_port"):
        for slot, v, pat in [
            (
                "origin",
                a,
                r"\b(?:from|departed|left|van|från|fra|desde|sailed from|passage|aus)\s+",
            ),
            (
                "destination",
                b,
                r"\b(?:bound for|bound to|destined for|destino a|destination|on passage to)\s+",
            ),
        ]:
            if not v or EXCL.search(v):
                continue
            m = re.search(pat + re.escape(v) + r"(?!\w)", t, re.I)
            if m:
                add(slot + "_port", v, m[0])
                break
    # The descriptive heading is usually more precise than the period field.
    period = re.match(r"^([1-2]\d{3}) wreck of\b", t, re.I)
    if period and int(period[1]) <= 2026:
        out["year_sunk"] = int(period[1])
        ev["year_sunk"] = period[0]
        added.discard("year_sunk")
    for dest, src in [
        ("year_sunk", "year_sunk"),
        ("tonnage", "tonnage"),
        ("length_m", "length_m"),
        ("vessel_type", "ship_type"),
        ("nationality_flag", "flag"),
        ("year_built", "structured_built"),
    ]:
        value = getattr(r, src, None)
        if pd.isna(value):
            continue
        if dest in FLOAT and not 0 < float(value) <= (
            550 if dest == "length_m" else 1000000
        ):
            continue
        if dest == "year_built" and not 500 <= value <= 2026:
            continue
        if dest in INT:
            value = int(value)
        if dest in ("vessel_type", "nationality_flag"):
            value = ground.textval(value)
            if not value or (dest == "vessel_type" and ADMIN.fullmatch(value)):
                continue
        out[dest] = value
        ev[dest] = "source:" + src
        added.discard(dest)
    if "year_sunk" in added and any(
        pd.notna(limit) and wrong(out["year_sunk"], limit)
        for limit, wrong in [
            (getattr(r, "year_min", None), operator.lt),
            (getattr(r, "year_max", None), operator.gt),
        ]
    ):
        out["year_sunk"] = None
        added.discard("year_sunk")
        ev.pop("year_sunk", None)
    if (
        out.get("year_sunk")
        and out.get("year_built")
        and out["year_sunk"] < out["year_built"]
    ):
        k = "year_sunk" if "year_sunk" in added else "year_built"
        out[k] = None
        ev.pop(k, None)
        added.discard(k)
    if out.get("cause_primary") == out.get("cause_secondary"):
        out["cause_secondary"] = None
        ev.pop("cause_secondary", None)
        added.discard("cause_secondary")
    if out.get("ppw_risk_proxy") is None:
        signal = re.search(
            r"\b(?:fuel oil|bunker oil|petroleum cargo|oil cargo|oil (?:leak\w*|slick|spill)|leaking oil)\b",
            t,
            re.I,
        )
        if re.search(r"\b(?:oil )?tanker\b", out.get("vessel_type") or "", re.I):
            out["ppw_risk_proxy"] = "oil_cargo_or_tanker"
            ev["ppw_risk_proxy"] = ev.get("vessel_type", "source:ship_type")
            if "vessel_type" in added:
                added.add("ppw_risk_proxy")
        elif signal and not re.search(
            r"\b(?:no|without|removed|not)\b[^.]{0,20}$", t[: signal.start()], re.I
        ):
            out["ppw_risk_proxy"] = "fuel_reported"
            ev["ppw_risk_proxy"] = signal[0]
    update_proxy(r, out, ev, added)
    withheld = [] if pre_review else list(disputed_roles(t, out))
    for k in withheld:
        out[k] = None
        ev.pop(k, None)
        added.discard(k)
        matched.pop(k, None)
    out.update(
        evidence=pack(ev),
        crosscheck=pack(matched),
        confidence=evidence.get("confidence"),
        quote=evidence.get("quote"),
        concise_summary_en=None if withheld else evidence.get("concise_summary_en"),
        model_fields=sorted(added),
    )
    return out


def process_row(r, proposals, loc, *, pre_review=False):
    t = extract.clean(r.narrative) or ""
    h = (
        key(r.narrative)
        if isinstance(r.narrative, str) and r.narrative.strip()
        else None
    )
    f = extract_row(r, proposals.get(h, {}), pre_review=pre_review)
    extract.regional_fields(r, f, loc.country)
    ev = json.loads(f["evidence"])
    update_proxy(r, f, ev, set(f["model_fields"]))
    f["evidence"] = pack(ev)
    structured = any(ev.get(s + "_port", "").startswith("source:") for s in SLOTS)
    if not structured:
        f["route_review_reason"] = voyage.review(
            " ".join(t.split()),
            f.get("origin_port"),
            f.get("destination_port"),
            ev.get("origin_port"),
            r.source,
        )
    f["model_fields"] = [
        k
        for k in f["model_fields"]
        if k in ev and not ev[k].startswith(("source:", r.source + ":"))
    ]
    for slot in SLOTS:
        name = f[slot + "_port"]
        if not name:
            continue
        pid, method, confidence = loc.resolve(
            name,
            source=r.source,
            text=t,
            hint=extract.clean(getattr(r, slot + "_hint")),
            fixed_id=f.get(slot + "_id"),
            year=f.get("year_sunk"),
        )
        f.update(
            {
                slot + "_id": pid or None,
                slot + "_method": method,
                slot + "_confidence": confidence,
            }
        )
    if f.get("route_review_reason"):
        for slot in SLOTS:
            f[slot + "_id"] = None
            f[slot + "_method"] = "withheld_ambiguous_leg"
            f[slot + "_confidence"] = 0.0
    if f.get("origin_id") and f.get("origin_id") == f.get("destination_id"):
        f["destination_id"] = None
        f["destination_method"] = "round_trip_unresolved"
        f["destination_confidence"] = 0.0
    stops = []
    if not structured and f.get("origin_id") and f.get("destination_id"):
        stops, route_span = voyage.waypoints(" ".join(t.split()), f, ev, r.source, loc)
    if stops:
        if stops != f.get("intermediate_ports"):
            f["model_fields"] = [
                k for k in f["model_fields"] if k != "intermediate_ports"
            ]
        f["intermediate_ports"] = stops
        ev["intermediate_ports"] = route_span
        f["evidence"] = pack(ev)
    else:
        f.pop("intermediate_ports", None)
        ev.pop("intermediate_ports", None)
        f["evidence"] = pack(ev)
    if f.get("year_built") and f.get("year_sunk") and f["year_built"] > f["year_sunk"]:
        f["year_built"] = None
        ev.pop("year_built", None)
        f["evidence"] = pack(ev)
    f["model_fields"] = [
        k for k in f["model_fields"] if f.get(k) is not None and k in ev
    ]
    if f["model_fields"] and f.get("confidence") is None:
        raise ValueError("Model attribution without confidence")
    f.update(rid=r.rid, text_hash=h)
    return f


def materialize(d, validated, loc, target):
    schema = pa.schema(
        [
            (k, pa.string())
            for k in [
                "rid",
                "text_hash",
                *NAMES,
                "engine_hp_unit",
                "evidence",
                "quote",
                "crosscheck",
                "origin_id",
                "destination_id",
                "origin_method",
                "destination_method",
                "route_review_reason",
            ]
        ]
        + [(k, pa.int32()) for k in INT]
        + [
            (k, pa.float64())
            for k in [
                *FLOAT,
                "confidence",
                "origin_confidence",
                "destination_confidence",
            ]
        ]
        + [
            ("intermediate_ports", pa.list_(pa.string())),
            ("model_fields", pa.list_(pa.string())),
        ]
    )
    temp = target.with_suffix(".tmp")
    coverage = Counter()
    with pq.ParquetWriter(temp, schema, compression="zstd") as pw:
        for i in range(0, len(d), 5000):
            rows = [
                process_row(r, validated, loc, pre_review=target == PRE_REVIEW)
                for r in d.iloc[i : i + 5000].itertuples()
            ]
            for f in rows:
                coverage.update(f["model_fields"])
            pw.write_table(pa.Table.from_pylist(rows, schema=schema))
    temp.replace(target)
    return coverage


def build():
    from pipeline.ports_v2 import Locator

    d = pd.read_parquet(queues.OBS)
    docs = queues.documents(d)
    answers = queues.collect("read")
    validated = proposals(answers, docs)
    if set(validated) != set(docs):
        raise ValueError("Incomplete")
    loc = Locator()
    materialize(d, validated, loc, PRE_REVIEW)
    loc.ports.to_parquet(ROOT / "ports.parquet", index=False, compression="zstd")
    coverage = materialize(d, validated, loc, FIELDS)
    counts = pd.read_parquet(
        FIELDS,
        columns=[
            "rid",
            "text_hash",
            "origin_id",
            "destination_id",
            "year_sunk",
            "concise_summary_en",
        ],
    )
    report = dict(
        observations=sha(queues.OBS),
        fields=sha(FIELDS),
        ports=sha(ROOT / "ports.parquet"),
        schema=version("read"),
        documents=len(docs),
        segments=len(answers),
        with_narrative=int(counts.text_hash.notna().sum()),
        routes=int((counts.origin_id.notna() & counts.destination_id.notna()).sum()),
        added=coverage,
        summaries=int(counts.concise_summary_en.notna().sum()),
        years=int(counts.year_sunk.notna().sum()),
    )
    atomic(
        METRICS / "language.json",
        (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(),
    )
    print(report)


if __name__ == "__main__":
    build()
