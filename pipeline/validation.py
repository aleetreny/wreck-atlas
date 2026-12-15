"""Audits with distinct scopes: external identifiers, independent reader, blind hand review."""

import json
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from pipeline import review
from pipeline.acquire import atomic, sha
from pipeline.extract import FIELDS, extract
from pipeline.llm import VERSION, key
from pipeline.normalize import WORK, clean
from pipeline.official_check import audit
from pipeline.product import CORE

CHECKS = WORK / "validation"
HEAD = [
    "year_built",
    "cause_primary",
    "propulsion_type",
    "origin_port",
    "destination_port",
]
SEED = 1532257


def metrics(tp, fp, fn):
    tp, fp, fn = map(int, [tp, fp, fn])
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / (tp + fn) if tp + fn else None,
        f1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
    )


def crosswalk(d, p):
    heritage = d[
        d.source.eq("HERITAGE") & d.original_id.str.fullmatch("W[0-9]+", na=False)
    ].set_index("rid")
    wiid = d[d.source.eq("WIID")].set_index("rid")
    expected = set(heritage.original_id) & set(wiid.source_id)
    if not heritage.original_id.is_unique or not wiid.source_id.is_unique:
        raise ValueError("Ambiguous official reference")
    a = p[p.unique_id_l.isin(heritage.index) & p.unique_id_r.isin(wiid.index)]
    truth = a.unique_id_l.map(heritage.original_id).eq(
        a.unique_id_r.map(wiid.source_id)
    )
    result = dict(
        expected=len(expected), blocked=len(a), blocked_positive=int(truth.sum())
    )
    hit = a.match_probability >= 0.95
    n = int((truth & hit).sum())
    result["splink_at_095"] = metrics(n, hit.sum() - n, len(expected) - n)
    # One-to-one conditional score within each catalogue pair. Reject tied maxima.
    at = a.loc[hit].copy()
    mutual = pd.Series(True, index=at.index)
    for side in ["unique_id_l", "unique_id_r"]:
        top = at.match_probability.eq(
            at.groupby(side).match_probability.transform("max")
        )
        mutual &= top & top.groupby(at[side]).transform("sum").eq(1)
    n = int(truth[at.index[mutual]].sum())
    result["splink_mutual_095"] = metrics(n, mutual.sum() - n, len(expected) - n)
    for name, col in [
        ("blind_hybrid", "blind_anchor"),
        ("production_includes_ids", "anchor"),
    ]:
        merged = heritage[[col, "original_id"]].merge(wiid[[col, "source_id"]], on=col)
        n = int(merged.original_id.eq(merged.source_id).sum())
        result[name] = metrics(n, len(merged) - n, len(expected) - n)
    return result


def draw(df, n):
    if len(df) < n:
        raise ValueError(f"Insufficient stratum {len(df)} < {n}")
    return df.sample(n, random_state=SEED)


def sample(d, p):
    t = (
        d.dropna(subset=["narrative"])
        .sort_values("rid")
        .drop_duplicates("narrative")
        .copy()
    )
    # Keep the manually inspected development packet out of further review.
    development = Path("pipeline/tests/development_hashes.txt")
    t = t[~t.narrative.map(key).isin(development.read_text().splitlines())].copy()
    t["band"] = pd.cut(t.narrative.str.len(), [0, 120, 350, np.inf], labels=False)
    chunks = []
    for src, n in [("UKHO", 300), ("AWOIS", 200), ("WIID", 50), ("HERITAGE", 50)]:
        u = t[t.source.eq(src)]
        each = min(n // 3, int(u.band.value_counts().min()))
        selected = pd.concat([draw(gr, each) for _, gr in u.groupby("band")])
        chunks.extend([selected, draw(u.drop(index=selected.index), n - len(selected))])
    texts = pd.concat(chunks).sample(frac=1, random_state=SEED)
    texts = texts[["rid", "narrative", "ship_type", "year_sunk", "cargo", "band"]]
    texts["sample_id"] = [key(r.rid + "|" + r.narrative) for r in texts.itertuples()]
    eligible = p[p.metres.le(2000)].sort_values(["unique_id_l", "unique_id_r"]).copy()
    eligible["family"] = np.select(
        [
            (eligible.src_l.eq("AWOIS") & eligible.src_r.eq("UKHO")),
            eligible.src_l.eq("AWOIS"),
            eligible.src_l.eq("UKHO") | eligible.src_r.eq("UKHO"),
        ],
        ["uk_us", "us", "uk"],
        default="other",
    )
    eligible["band"] = pd.cut(eligible.metres, [-1, 20, 150, 500, 2000], labels=False)
    pairs = []
    for _, part in eligible.groupby("family"):
        selected = pd.concat(
            [draw(gr, min(62, len(gr))) for _, gr in part.groupby("band")]
        )
        pairs.extend(
            [selected, draw(part.drop(index=selected.index), 250 - len(selected))]
        )
    pairs = pd.concat(pairs).sample(frac=1, random_state=SEED)[
        ["unique_id_l", "unique_id_r", "metres", "family", "band"]
    ]
    for side in ["l", "r"]:
        cols = [
            "name",
            "year_sunk",
            "depth_m",
            "ship_type",
            "position_quality",
            "narrative",
        ]
        pairs = pairs.join(
            d.set_index("rid")[cols].add_suffix("_" + side), on="unique_id_" + side
        )
        # Do not show source-authored keys during the blind adjudication.
        from pipeline.gb_links import NI, WELSH

        for column in ("name_" + side, "narrative_" + side):
            pairs[column] = (
                pairs[column]
                .str.replace(NI, "", regex=True)
                .str.replace(WELSH, "", regex=True)
                .str.rstrip()
            )
    pairs["sample_id"] = [
        key(
            json.dumps(
                [None if pd.isna(x) else str(x) for x in row], ensure_ascii=False
            )
        )
        for row in pairs.itertuples(index=False, name=None)
    ]
    for label, df in [("pairs", pairs), ("narratives", texts)]:
        if not df.sample_id.is_unique:
            raise ValueError("Duplicated unit")
        path = CHECKS / f"{label}.jsonl"
        data = df.to_json(orient="records", lines=True, force_ascii=False).encode()
        # Version by content. A later rebuild must never overwrite a submitted annotation.
        dest = CHECKS / (label + "-" + key(data.decode())[:12] + ".jsonl")
        if not dest.exists():
            atomic(dest, data)
        atomic(path, data)
    return pairs, texts


def compare(ref, results, fields):
    out = {}
    for col in fields:

        def norm(s):
            if col in {"year_built", "lives_lost", "engine_hp"} and pd.notna(s):
                n = float(s)
                if not n.is_integer() or isinstance(s, (bool, np.bool_)):
                    raise ValueError("Expected integer reference")
                return str(int(n))
            v = clean(s)
            return v.upper().strip() if v else ""

        a = ref[col].reset_index(drop=True).map(norm)
        b = results[col].reset_index(drop=True).map(norm)
        if len(a) != len(b):
            raise ValueError("Mismatched lengths")
        match = a.eq(b) & a.ne("")
        out[col] = metrics(
            match.sum(), b.ne("").sum() - match.sum(), a.ne("").sum() - match.sum()
        )
    return out


def reader_stats(d, texts):
    raw = WORK / f"reader-{VERSION}.jsonl"
    hashes = pd.read_parquet(WORK / "text_index.parquet").set_index("rid").text_hash
    current = set(hashes)
    responses = {}
    for line in raw.open():
        if not line.endswith("\n"):
            break
        obj = json.loads(line)
        if obj["hash"] in current:
            responses[obj["hash"]] = obj
    valid = {k: r["fields"] for k, r in responses.items() if r.get("fields")}
    subset = d[d.rid.isin(texts.rid) & d.rid.map(hashes).isin(valid)]
    ref = pd.DataFrame([valid[hashes[r]] for r in subset.rid], columns=HEAD)
    out = pd.DataFrame([extract(r) for r in subset.itertuples()], columns=HEAD)
    return dict(
        unique=len(current),
        processed=len(responses),
        valid=len(valid),
        rejected=len(responses) - len(valid),
        in_sample=len(subset),
        rule_agreement_with_reader=compare(ref, out, HEAD),
        external_auchd=audit(d, hashes, valid),
    )


def reviewed(label, packet, p):
    path = CHECKS / (label + "_review.jsonl")
    metadata = {}
    # Legacy, single-reader imports are diagnostic only. They can never qualify as gold.
    if path.exists():
        if any(
            (CHECKS / f"{label}_{k}.jsonl").exists()
            for k in ["reader_a", "reader_b", "adjudication"]
        ):
            raise ValueError("Mixed review formats")
        with path.open() as f:
            rows = [
                json.loads(row, object_pairs_hook=review.strict_object) for row in f
            ]
        metadata["review_sha256"] = sha(path)
        dual = False
    else:
        digest = review.blind_packet(CHECKS, label, packet)
        metadata["blind_sha256"] = digest
        result = review.resolve(CHECKS, label, packet, digest)
        if result is None:
            return {**metadata, "status": "missing", "reviewed": 0}
        rows, info = result
        metadata.update(info)
        if not rows:
            return {**metadata, "reviewed": 0}
        dual = True
    if not rows:
        return {"status": "missing", "reviewed": 0}
    if any(not isinstance(r.get("reviewer"), str) for r in rows):
        raise ValueError("Expected an attributed review")
    if len({r["sample_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate review")
    if any(
        r.get("review_type") != "human" or not clean(r.get("reviewer")) for r in rows
    ):
        raise ValueError("Unattributed review")
    ref = packet.merge(
        pd.DataFrame(rows), on="sample_id", validate="1:1", suffixes=(None, "_input")
    )
    if len(ref) != len(rows):
        raise ValueError("Review does not match packet")
    if label == "pairs":
        if any(
            "match" not in r or (r["match"] is not None and type(r["match"]) != bool)
            for r in rows
        ):
            raise ValueError("Every match must be a boolean or null")
        eligible = ref[ref.match.notna()]
        ref = eligible.merge(p, on=["unique_id_l", "unique_id_r"], validate="1:1")
        if len(ref) != len(eligible):
            raise ValueError("Reviewed pair absent from predictions")
        if not all(type(r) == bool for r in ref.match):
            raise ValueError("Expected boolean gold")

        ref["match"] = ref.match.astype(bool)
        strata = ref.groupby("family").size().to_dict()

        def binary(hit):
            return metrics(
                (hit & ref.match).sum(),
                (hit & ~ref.match).sum(),
                (~hit & ref.match).sum(),
            )

        scores = {
            "splink": binary(ref.match_probability >= 0.95),
            "hybrid": binary(ref.blind_cluster),
        }
    else:
        estimates = (
            pd.read_parquet(WORK / "fields.parquet")
            .set_index("rid")
            .reindex(ref.rid)
            .reset_index()
        )
        if not all(set(FIELDS) <= set(r) for r in rows):
            raise ValueError("Use an explicit null for missing fields")
        scores = compare(ref, estimates, FIELDS)
        strata = ref.rid.str.split(":").str[0].value_counts().to_dict()
    status = review.strata_status(label, packet, ref) if dual else "single_reader"
    targets = (
        {"splink": 0.92}
        if label == "pairs"
        else {
            k: 0.85 if k in {"origin_port", "destination_port"} else 0.90 for k in HEAD
        }
    )
    return dict(
        status=status,
        passes_numeric_thresholds=status == "sufficient_n"
        and all(
            scores[k]["f1"] is not None and scores[k]["f1"] >= v
            for k, v in targets.items()
        ),
        reviewed=len(ref),
        unevaluable=len(rows) - len(ref),
        reviewed_by_source=strata,
        metrics=scores,
        **metadata,
    )


def overlap(d):
    trees = {}
    for src, df in d.groupby("source"):
        a, b = map(np.radians, (df.lat, df.lon))
        trees[src] = cKDTree(
            np.stack([np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)], axis=1)
        )
    radius = 2 * np.sin(500 / (2 * 6371004.4))
    out = []
    for left, right in combinations(trees, 2):
        a = trees[left]
        b = trees[right]
        out.append(
            dict(
                source_l=left,
                source_r=right,
                n_l=a.n,
                n_r=b.n,
                pairs=int(a.count_neighbors(b, radius)),
                l_with_neighbor=int(
                    np.isfinite(b.query(a.data, distance_upper_bound=radius)[0]).sum()
                ),
                r_with_neighbor=int(
                    np.isfinite(a.query(b.data, distance_upper_bound=radius)[0]).sum()
                ),
            )
        )
    return pd.DataFrame(out)


def run():
    CHECKS.mkdir(exist_ok=True, parents=True)
    d = pd.read_parquet(WORK / "linked.parquet")
    p = pd.read_parquet(WORK / "pairs.parquet")
    core = pd.read_parquet(CORE / "globalwrecks.parquet")
    records = pd.read_parquet(WORK / "observations.parquet")
    grouped = records.groupby(
        ["source", records.exclusion.fillna("admitted")]
    ).narrative.agg(
        rows="size",
        text="count",
        unique="nunique",
        n80=lambda v: v.str.len().ge(80).sum(),
        unique80=lambda v: v[v.str.len() >= 80].nunique(),
    )
    grouped.to_csv(CHECKS / "catalogues.csv")
    overlap(d).to_csv(CHECKS / "overlap500m.csv", index=False)
    cols = [
        "name",
        "length_m",
        "depth_m",
        "year_sunk",
        "flag",
        "ship_type",
        "origin_id",
        "destination_id",
        *FIELDS,
    ]
    for axis in ["region", "century", "basin", "tier", "kind"]:
        g = core.groupby(axis, dropna=False)
        counts = g[cols].count()
        stats = counts.div(g.size(), axis=0).mul(100).round(3)
        stats.insert(0, "n", g.size())
        stats.to_csv(CHECKS / (axis + ".csv"), na_rep="unknown")
    pairs, texts = sample(d, p)
    from pipeline import gb_links

    historical = records.loc[
        records.exclusion.eq("no_position")
        & records.rid.isin(
            pd.read_parquet(
                CORE.parent / "satellites/unlocated.parquet", columns=["rid"]
            ).rid
        )
    ]
    retired = records.loc[
        records.rid.isin(
            pd.read_parquet(
                CORE.parent / "satellites/retired_ukho.parquet", columns=["rid"]
            ).rid
        )
    ]

    def long_texts(part):
        return set(part.narrative[part.narrative.str.len().ge(80)])

    active, archive, past = map(long_texts, [d, historical, retired])
    report = dict(
        historical_texts_80={
            "active": len(active),
            "unlocated": len(archive),
            "retired": len(past),
            "active_plus_unlocated": len(active | archive),
            "all_distinct": len(active | archive | past),
        },
        cross_references=gb_links.evaluate(records, d, p),
        linkage=crosswalk(d, p),
        reader=reader_stats(d, texts),
        clusters=len(core),
        rows=len(d),
        sources=d.source.nunique(),
        unique80=d[d.narrative.str.len().ge(80)].narrative.nunique(),
        review={
            k: dict(n=len(t), sha256=sha(CHECKS / (k + ".jsonl")), **reviewed(k, t, p))
            for k, t in [("pairs", pairs), ("narratives", texts)]
        },
    )
    atomic(CHECKS / "summary.json", json.dumps(report, indent=2).encode())
    print(report)


if __name__ == "__main__":
    run()
