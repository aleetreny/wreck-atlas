"""Refit Fellegi-Sunter, withhold documentary controls, restrict LLM intervention."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import gb_links, link, link_transfer
from pipeline.acquire import atomic, sha
from pipeline.cloud.language import ROOT, key, pack
from pipeline.phase1b.queues import OBS, collect
from pipeline.validation import metrics
from pipeline.phase1b.measurements import (
    observations,
    repeats as norway_repeats,
    enc_repeats,
)
from pipeline.phase1b.transfer import scale_repeats, rerank

TRIAL = ROOT / "scores.parquet"
LINKED = ROOT / "linked.parquet"
AUDIT = Path("research/audits/metrics/v2")
HIDE = ["WIID", "NMRW", "HED"]


def inputs():
    d = observations().sort_values("rid").reset_index(drop=True)
    if not d.rid.is_unique or not d.source_id.notna().all():
        raise ValueError("Unstable keys")
    spatial = d.lat.notna() & d.lon.notna() & ~d.record_kind.eq("hulk")
    sites = d[spatial].reset_index(drop=True)
    x = link.feature_table(sites)
    x["coarse"] |= ~sites.has_exact_coords | ~sites.record_kind.eq("wreck_site")
    x.loc[x.coarse, "single_pos"] = False
    return d, sites, x


def withheld(sites):
    cited = gb_links.labels(sites).dropna().unique()
    return (
        sites.source.isin(HIDE)
        | (
            sites.source.eq("HERITAGE")
            & sites.original_id.str.fullmatch("W[0-9]+", na=False)
        )
        | (sites.source.eq("UKHO") & sites.original_id.isin(cited))
    )


def pending(p):
    return p.match_probability.ge(0.55) & p.match_probability.lt(0.95)


def features(r):
    def side(suffix):
        def value(k):
            v = getattr(r, k + "_" + suffix)
            return None if pd.isna(v) else v.item() if isinstance(v, np.generic) else v

        return dict(
            name=value("nm"),
            year=value("yr"),
            depth_m=value("dep"),
            generalized=bool(value("coarse")),
        )

    return json.dumps(
        dict(left=side("l"), right=side("r"), distance_metres=round(r.metres)),
        ensure_ascii=False,
        separators=(",", ":"),
    )


def train():
    d, sites, x = inputs()
    exclude = withheld(sites) | x.coarse | sites.rid.isin(norway_repeats(d))
    prev = link.WORK
    try:
        link.WORK = ROOT
        p = link.score(x, exclude)
    finally:
        link.WORK = prev
    p["metres"] = link.distance(p.lat_l, p.lon_l, p.lat_r, p.lon_r)
    p["named"] = p.nm_l.notna() & p.nm_r.notna()
    messages = {}
    for row in p[pending(p)].itertuples():
        m = features(row)
        messages[row.Index] = (key(m), m)
    p["review_key"] = pd.Series({i: v[0] for i, v in messages.items()}, dtype="string")
    p.to_parquet(TRIAL, index=False, compression="zstd")
    queue = dict(messages.values())
    digest = pack(ROOT / "ambiguous.gz", sorted(queue.items()))
    report = dict(
        observations=sha(OBS),
        scores=sha(TRIAL),
        model=sha(ROOT / "splink.json"),
        jobs=digest,
        rows=len(d),
        geographic=len(x),
        fit_eligible=int((~exclude).sum()),
        pairs=len(p),
        ambiguous=len(messages),
        unique_prompts=len(queue),
    )
    atomic(
        ROOT / "splink_receipt.json",
        json.dumps(report, sort_keys=True, indent=2).encode(),
    )
    print(report)


def documentary(sites, p, decisions):
    """Use source references for evaluation only. Never infer a truth from proximity."""
    raw = pd.read_parquet(
        "data/interim/observations.parquet",
        columns=["source", "original_id", "exclusion"],
    )
    qs = link_transfer.queries(sites, raw)
    out = {}
    for k, q in qs.items():
        a = link_transfer.candidates(p.assign(accepted=decisions), k)
        label = link_transfer.DOMAINS[k]
        out[k] = {
            "target": label,
            "truths": int(q.truth.notna().sum()),
            "queries": len(q),
        }
        for method, select in [
            ("splink_095", a.match_probability.ge(0.95)),
            ("blind_decision", a.accepted),
        ]:
            out[k][method] = metrics(*link_transfer.counts(q, a, select).sum(axis=0))
    return out


def resolve(d, sites, x, p, answers):
    unknown = pending(p)
    if set(p.loc[unknown, "review_key"]) - answers.keys():
        raise ValueError("Incomplete pair adjudication")
    verdict = p.review_key.map({k: r["decision"] for k, r in answers.items()})
    confidence = p.review_key.map({k: r["confidence"] for k, r in answers.items()})
    if not confidence[unknown].between(0, 1).all():
        raise ValueError("Confidence outside domain")
    veto = verdict.eq("different") & confidence.ge(0.85)
    positive = (
        verdict.eq("same")
        & confidence.ge(0.85)
        & p.named
        & p.gamma_nm.ge(1)
        & p.metres.le(1000)
        & (p.gamma_yr.eq(1) | p.metres.le(120))
    )
    if (positive & ~unknown).any():
        raise ValueError("Adjudication outside band")
    # Supply the proposed merge as a threshold crossing only inside the rule engine.
    # The original probability is never modified in the saved scores or in evaluation.
    # Drop distant graph edges before clustering to keep bounded memory.
    # The full pair set still contributes to the rival margins and to adjudication.
    transferred, models = rerank(sites, p)
    linz = scale_repeats(d)
    norwegian = norway_repeats(d)
    enc = enc_repeats(d)
    repeats = linz | norwegian | enc
    proposal = p.loc[
        (p.metres <= 2000)
        & ~(p.unique_id_l.isin(repeats) | p.unique_id_r.isin(repeats))
    ].copy()
    proposal.loc[positive, "match_probability"] = 0.95
    # For disputed and coarse pairs remove both automatic proximity fallbacks.
    coarse = p.coarse_l | p.coarse_r
    reject = veto | (coarse & (~p.named | ((p.metres > 200) & ~p.gamma_yr.eq(1))))
    permit = ~reject | (p.index.isin(transferred) & ~veto)
    subset = proposal.loc[permit.reindex(proposal.index)]
    held = sites.source.eq("WIID") | (
        sites.source.eq("HERITAGE")
        & sites.original_id.str.fullmatch("W[0-9]+", na=False)
    )
    official = {
        r.rid: "IE:" + (r.original_id if r.source == "HERITAGE" else r.source_id)
        for r in sites[held].itertuples()
    }
    official.update(gb_links.official_links(sites))
    anchored = p.unique_id_l.map(official).notna() & p.unique_id_l.map(official).eq(
        p.unique_id_r.map(official)
    )
    roots_blind, _ = link.cluster(x, subset, transferred=transferred)
    for child, parent in repeats.items():
        roots_blind[child] = roots_blind.get(parent, parent)
    decisions = p.unique_id_l.map(roots_blind).eq(p.unique_id_r.map(roots_blind))
    stats = documentary(sites, p, decisions)
    selected = proposal.loc[(permit | anchored).reindex(proposal.index)]
    roots, actual = link.cluster(x, selected, official, transferred=transferred)
    for child, parent in repeats.items():
        roots[child] = roots.get(parent, parent)
    # Retain consistent geographic anchor priority, independent of textual enrichment.
    d = d.copy()
    d["group"] = d.rid.map(roots).fillna(d.rid)
    d["blind_anchor"] = d.rid.map(roots_blind).fillna(d.rid)
    d["priority"] = d.source.map({s: i for i, s in enumerate(link.PRIORITY)}).fillna(
        100
    )
    ordered = d.sort_values(
        [
            "has_exact_coords",
            "is_primary_official",
            "core_strict_open",
            "priority",
            "rid",
        ],
        ascending=[False, False, False, True, True],
    )
    anchor = ordered.drop_duplicates("group").set_index("group").rid
    d["anchor"] = d.group.map(anchor)
    d["wreck_id"] = d.anchor.map(lambda s: "gw_" + key(s)[:20])
    d["is_anchor"] = d.rid.eq(d.anchor)
    if d.is_anchor.sum() != d.wreck_id.nunique():
        raise ValueError("Ambiguous anchor")
    p["decision"] = verdict
    p["llm_confidence"] = confidence
    p["blind_link"] = decisions
    p["accepted"] = p.unique_id_l.map(roots).eq(p.unique_id_r.map(roots))
    p["rule"] = actual.rule.reindex(p.index).fillna("veto_or_coarse")
    p["review_promoted"] = positive
    p.to_parquet(ROOT / "pairs.parquet", index=False, compression="zstd")
    d.drop(columns=["group", "priority"]).to_parquet(
        LINKED, index=False, compression="zstd"
    )
    return dict(
        documentary=stats,
        transfer=models,
        repeated_linz_scales=len(linz),
        repeated_enc_marks=len(enc),
        repeated_norwegian_references=len(norwegian),
        decisions=verdict.value_counts().to_dict(),
        promoted=int(positive.sum()),
        positive_merged=int((positive & p.accepted).sum()),
        veto=int(veto.sum()),
        rows=len(d),
        entities=int(d.is_anchor.sum()),
        linked=sha(LINKED),
    )


def finish():
    d, sites, x = inputs()
    report = json.loads((ROOT / "splink_receipt.json").read_bytes())
    if report["observations"] != sha(OBS) or report["scores"] != sha(TRIAL):
        raise ValueError("Stale linkage")
    # Retrospective guard only. Model probabilities and prompts are already frozen.
    # Check the complete connected component against the valid historical intervals.
    source = ROOT / "fields.parquet"
    dates = pd.read_parquet(source, columns=["rid", "year_sunk"]).set_index("rid")
    if not dates.index.is_unique or set(dates.index) != set(d.rid):
        raise ValueError("Date keys differ from the catalogue")
    valid = sites.year_min.le(sites.year_max)
    x["yr"] = sites.year_sunk.fillna(sites.rid.map(dates.year_sunk))
    x["period_lower"] = x.yr.fillna(sites.year_min.where(valid)).fillna(-100000)
    x["period_upper"] = x.yr.fillna(sites.year_max.where(valid)).fillna(100000)
    report["fields"] = sha(source)
    result = resolve(d, sites, x, pd.read_parquet(TRIAL), collect("pairs"))
    atomic(
        AUDIT / "linkage.json",
        (
            json.dumps({**report, **result}, sort_keys=True, indent=2, allow_nan=False)
            + "\n"
        ).encode(),
    )
    print({k: v for k, v in result.items() if k != "transfer"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["train", "finish"])
    {"train": train, "finish": finish}[parser.parse_args().step]()
