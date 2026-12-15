"""Audit documentary linkage in held-out territories. No production merges."""

import argparse
import json
from pathlib import Path

import h3
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

from pipeline import gb_links
from pipeline.acquire import atomic, sha
from pipeline.link import distance, feature_table
from pipeline.normalize import WORK
from pipeline.validation import CHECKS, metrics

PROTOCOL = Path("research/audits/LINK_TRANSFER_PROTOCOL.md")
RECEIPT = CHECKS / "link_transfer.json"
COLUMNS = [
    "unique_id_l",
    "unique_id_r",
    "src_l",
    "src_r",
    "metres",
    "match_weight",
    "match_probability",
    "gamma_nm",
    "gamma_dep",
    "gamma_yr",
    "named",
    "yr_l",
    "yr_r",
]
DOMAINS = {"NMRW": "UKHO", "HED": "UKHO", "HERITAGE": "WIID"}
TRAIN = {"NMRW": ["HED"], "HED": ["NMRW"], "HERITAGE": ["HED", "NMRW"]}


def features(p):
    """Operate on masked pair comparisons. All rivals participate, including unlabelled ones."""
    if p.duplicated(["q", "dest"]).any() or (p.metres < 0).any():
        raise ValueError("Invalid candidate graph")
    logdist = np.log1p(p.metres)
    x = pd.DataFrame({"log_metres": logdist, "weight": p.match_weight / 10})
    for k in ["gamma_nm", "gamma_dep", "gamma_yr"]:
        # Explicit missingness, unequal observed comparisons form the reference level.
        for code in [-1, 1, 2, 3] if k == "gamma_nm" else [-1, 1]:
            x[f"{k}_{code}"] = p[k].eq(code).astype(float)
    for axis in ["q", "dest"]:
        nearest = logdist.groupby(p[axis]).transform("min")
        unique = logdist.groupby(p[axis]).rank(method="max").eq(1)
        # If two candidates tie for first, their margins must both be zero.
        rival = logdist.mask(unique).groupby(p[axis]).transform("min")
        x["margin_" + axis] = (
            (rival.where(unique, nearest) - logdist).fillna(5).clip(-5, 5)
        )
        x["unique_" + axis] = unique.astype(float)
    if not np.isfinite(x.to_numpy()).all() or not np.isfinite(p.metres).all():
        raise ValueError("Missing comparison")
    return x


def candidates(p, agency):
    dst = DOMAINS[agency]
    a = p[p.src_l.eq(agency) & p.src_r.eq(dst)].copy()
    if (p.src_l.eq(dst) & p.src_r.eq(agency)).any():
        raise ValueError("Unexpected ordering of pair endpoints")
    return a.rename(columns={"unique_id_l": "q", "unique_id_r": "dest"}).reset_index(
        drop=True
    )


def queries(d, exclusions=None):
    """References held apart from feature creation."""
    truth = gb_links.targets(d)
    labels = {
        k: truth[truth.source.eq(k)].set_index("rid").chart for k in ["HED", "NMRW"]
    }
    reasons = pd.Series(dtype=str)
    if exclusions is not None:
        uk = exclusions.loc[exclusions.source.eq("UKHO")].drop_duplicates(
            "original_id", keep=False
        )
        reason = (
            uk.dropna(subset=["original_id", "exclusion"])
            .set_index("original_id")
            .exclusion
        )
        reg = d[d.source.isin(["NMRW", "HED"])].copy()
        reg["code"] = gb_links.labels(reg)
        reg = reg.dropna(subset=["code"]).drop_duplicates(
            ["source", "code"], keep=False
        )
        reasons = reg.set_index("rid").code.map(reason).dropna()
        for agency, active in labels.items():
            more = reasons.index.intersection(reg.rid[reg.source.eq(agency)])
            if not active.index.intersection(more).empty:
                raise ValueError("Both active and excluded")
            labels[agency] = active.reindex(active.index.append(more))
    h = d[d.source.eq("HERITAGE") & d.original_id.str.fullmatch("W[0-9]+", na=False)]
    w = d[d.source.eq("WIID")].set_index("source_id")
    if h.original_id.duplicated().any() or not w.index.is_unique:
        raise ValueError("Ambiguous Irish reference")
    labels["HERITAGE"] = h.set_index("rid").original_id.map(w.rid)
    sites = feature_table(d).set_index("unique_id")
    if not sites.index.is_unique:
        raise ValueError("Duplicate observation ID")
    out = {}
    for k, gold in labels.items():
        base = sites.loc[gold.index, ["lat", "lon", "nm"]].copy()
        base["truth"] = gold
        base["reason"] = reasons.reindex(gold.index).fillna("")
        target = sites.reindex(gold)
        base["distance"] = distance(
            base.lat.values, base.lon.values, target.lat.values, target.lon.values
        )
        base["named"] = base.nm.notna() & target.nm.notna().to_numpy()
        base["block"] = [h3.latlng_to_cell(a, b, 5) for a, b in zip(base.lat, base.lon)]
        out[k] = base.drop(columns="nm")
    return out


def xyz(d):
    a, b = np.radians(d[["lat", "lon"]].values).T
    return np.column_stack([np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)])


def separated(train, test, train_p, test_p):
    """Drop the entire training query for any candidate or target overlap."""
    dist = cKDTree(xyz(test)).query(xyz(train))[0]
    km = 12742.0088 * np.arcsin(np.minimum(1, dist / 2))

    def support(q, p):
        return set(p.dest[p.q.isin(q.index)]) | set(q.truth.dropna())

    forbidden = support(test, test_p)
    shared = set(train_p.q[train_p.dest.isin(forbidden)])
    keep = ~train.index.isin(shared) & ~train.truth.isin(forbidden).values & (km >= 25)
    subset = train.loc[keep]
    if (
        not len(subset)
        or len(subset.index.intersection(test.index))
        or support(subset, train_p) & forbidden
    ):
        raise ValueError("Invalid cross-territory separation")
    return subset, {
        "training_queries": len(subset),
        "removed": len(train) - len(subset),
        "min_km": float(km[keep].min()),
        "shared_destinations": 0,
    }


def fit(x, y):
    m = LogisticRegression(alpha=1, solver="lbfgs", tol=1e-10, max_iter=3000).fit(x, y)
    if m.n_iter_.max() >= m.max_iter:
        raise ValueError("Logistic fit did not converge")
    return {
        "intercept": float(m.intercept_[0]),
        "coefficients": dict(zip(x.columns, m.coef_[0].tolist())),
    }


def predict(x, model):
    coef = model["coefficients"]
    if set(coef) != set(x.columns):
        raise ValueError("Incompatible comparisons")
    return x.dot(pd.Series(coef)) + model["intercept"]


def choose(a, score, eligible, mutual=True):
    hit = eligible.copy()
    for axis in ["q", "dest"] if mutual else ["q"]:
        top = score.eq(score.groupby(a[axis]).transform("max"))
        hit &= top & top.groupby(a[axis]).transform("sum").eq(1)
    return hit


def decisions(a, z):
    # Compare logits rather than saturated probabilities when resolving ties.
    return {
        "mutual_050": choose(a, z, z.ge(0)),
        "query_050": choose(a, z, z.ge(0), False),
        "mutual_090": choose(a, z, expit(z) >= 0.9),
        "splink_095": a.match_probability.ge(0.95),
        "distance_mutual": gb_links.nearest_candidate(a),
        "nearest_40": choose(a, -a.metres, a.metres.le(40), False),
    }


def counts(q, a, selected):
    links = a.loc[selected & a.q.isin(q.index)]
    correct = links.q.map(q.truth).eq(links.dest)
    tp = links.q[correct].value_counts().reindex(q.index, fill_value=0)
    fp = links.q[~correct].value_counts().reindex(q.index, fill_value=0)
    fn = q.truth.notna().astype(int) - tp
    if (fn < 0).any():
        raise ValueError("Multiple credits for the same link")
    return np.column_stack([tp, fp, fn])


def intervals(blocks, results):
    codes, keys = pd.factorize(blocks)
    aggregated = np.zeros((len(keys), len(results), 3), dtype=np.int64)
    np.add.at(aggregated, codes, np.stack(list(results.values()), axis=1))
    rng = np.random.default_rng(260315)
    weights = rng.multinomial(len(keys), np.full(len(keys), 1 / len(keys)), size=2000)
    totals = (weights @ aggregated.reshape(len(keys), -1)).reshape(
        len(weights), len(results), 3
    )
    tp, fp, fn = totals.transpose(2, 1, 0)
    if (2 * tp + fp + fn == 0).any():
        raise ValueError("Empty bootstrap denominator")
    f = dict(zip(results, 2 * tp / (2 * tp + fp + fn)))

    def ci(v):
        return np.quantile(v, [0.025, 0.975]).tolist()

    return {
        "blocks": len(keys),
        "f1": {k: ci(v) for k, v in f.items()},
        "delta_f1": {
            k: ci(f["mutual_050"] - f[k]) for k in ["splink_095", "nearest_40"]
        },
    }


def assess(q, a, z):
    report = {}
    known = q.truth.notna()
    data = {k: counts(q, a, b) for k, b in decisions(a, z).items()}
    report["bootstrap"] = intervals(q.block, data)
    report["candidate_queries"] = int(q.index.isin(a.q).sum())
    report["positive_in_block"] = int(a.dest.eq(a.q.map(q.truth)).sum())
    for name, mask in {
        "all": q.index.notna(),
        "known": known,
        "within_20m": q.distance.le(20),
        "over_20m": q.distance.gt(20),
        "named": known & q.named,
        "missing_name": known & ~q.named,
        "no_target": ~known,
        "withdrawn": q.reason.eq("withdrawn_or_uncertain"),
        "excluded_by_type": q.reason.isin(["non_vessel", "not_classified_as_wreck"]),
    }.items():
        report[name] = dict(
            n=int(mask.sum()),
            **{k: metrics(*v[mask].sum(axis=0)) for k, v in data.items()},
        )
    return report


def run(verify=False, verbose=True):
    files = [
        PROTOCOL,
        Path(__file__),
        Path(gb_links.__file__),
        Path("pipeline/link.py"),
        Path("pipeline/validation.py"),
        WORK / "linked.parquet",
        WORK / "observations.parquet",
        WORK / "pairs.parquet",
        WORK / "splink.json",
    ]
    hashes = {f.name: sha(f) for f in files}
    stored = json.loads(RECEIPT.read_bytes()) if verify else None
    if verify and stored["sha256"] != hashes:
        raise ValueError("Stale evaluation")
    p = pd.read_parquet(WORK / "pairs.parquet", columns=COLUMNS)
    a = {k: candidates(p, k) for k in DOMAINS}
    x = {k: features(v) for k, v in a.items()}
    d = pd.read_parquet(
        WORK / "linked.parquet",
        columns=[
            "source",
            "source_id",
            "original_id",
            "rid",
            "name",
            "year_sunk",
            "narrative",
            "depth_m",
            "lat",
            "lon",
            "regional_kind",
        ],
    )
    raw = pd.read_parquet(
        WORK / "observations.parquet", columns=["source", "original_id", "exclusion"]
    )
    report = {"sha256": hashes, "domains": {}, "open_set": {}}
    for population, qs in [("domains", queries(d)), ("open_set", queries(d, raw))]:
        for k, origins in TRAIN.items():
            train, guard = separated(
                pd.concat([qs[i] for i in origins]),
                qs[k],
                pd.concat([a[i] for i in origins]),
                a[k],
            )
            examples = pd.concat([a[i] for i in origins], ignore_index=True)
            inputs = pd.concat([x[i] for i in origins], ignore_index=True)
            pos = examples.dest.eq(examples.q.map(train.truth))
            keep = examples.q.isin(train.index)
            model = (
                stored[population][k]["model"]
                if verify
                else fit(inputs[keep], pos[keep])
            )
            out = assess(qs[k], a[k], predict(x[k], model))
            out.update(
                model=model,
                training=dict(
                    domains=origins,
                    pairs=int(keep.sum()),
                    positives=int(pos.sum()),
                    **guard,
                ),
            )
            report[population][k] = out
            if verbose:
                print(population, k, out["all"]["mutual_050"])
    if verify:
        if report != stored:
            raise ValueError("Mismatch on replay")
    else:
        CHECKS.mkdir(parents=True, exist_ok=True)
        atomic(RECEIPT, (json.dumps(report, indent=2, allow_nan=False) + "\n").encode())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    run(parser.parse_args().verify)
