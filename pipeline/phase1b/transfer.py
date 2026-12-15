"""Out-of-territory reranker and exact repeated scale resolution."""

import pandas as pd
from pipeline import link, link_transfer as audit
from pipeline.validation import metrics


def references(sites):
    raw = pd.read_parquet(
        "data/interim/observations.parquet",
        columns=["source", "original_id", "exclusion"],
    )
    return audit.queries(sites, raw)


def rerank(sites, p):
    qs = references(sites)
    a = {
        k: audit.candidates(p[audit.COLUMNS].assign(row=p.index), k)
        for k in audit.DOMAINS
    }
    x = {k: audit.features(v) for k, v in a.items()}
    result = {}
    chosen = []
    for k, origins in audit.TRAIN.items():
        b = a[k]
        train, guard = audit.separated(
            pd.concat([qs[i] for i in origins]),
            qs[k],
            pd.concat([a[i] for i in origins]),
            b,
        )
        examples = pd.concat([a[i] for i in origins], ignore_index=True)
        inputs = pd.concat([x[i] for i in origins], ignore_index=True)
        pos = examples.dest.eq(examples.q.map(train.truth))
        keep = examples.q.isin(train.index)
        model = audit.fit(inputs[keep], pos[keep])
        score = audit.predict(x[k], model)
        methods = audit.decisions(b, score)
        # Disallow transfer extrapolation for distant and explicitly contradictory pairs.
        allow = (
            (b.metres <= 200)
            & (~b.named | b.gamma_nm.ge(1))
            & ~(b.yr_l - b.yr_r).abs().gt(1).fillna(False)
        )
        methods["routed"] = methods["mutual_050"] & allow
        selected = b.loc[methods["routed"], "row"]
        chosen.extend(selected)
        values = {m: audit.counts(qs[k], b, s) for m, s in methods.items()}
        result[k] = dict(
            metrics={m: metrics(*v.sum(axis=0)) for m, v in values.items()},
            model=model,
            bootstrap=audit.intervals(
                qs[k].block, {m: v for m, v in values.items() if m != "routed"}
            ),
            fit=dict(domains=origins, **guard),
        )
    return pd.Index(chosen), result


def scale_repeats(d):
    """Collapse only a repeated LINZ identity, type and location, never proximity alone."""
    n = d[d.source.eq("NZ_LINZ") & d.original_id.notna()].copy()
    n = n.sort_values(
        ["has_exact_coords", "coord_precision", "rid"], ascending=[False, False, True]
    )
    base = n.drop_duplicates(["original_id", "record_kind"])
    both = n.merge(
        base[["original_id", "record_kind", "rid", "lat", "lon"]],
        on=["original_id", "record_kind"],
        suffixes=("", "_first"),
        validate="m:1",
    )
    repeat = both[
        both.rid.ne(both.rid_first)
        & (link.distance(both.lat, both.lon, both.lat_first, both.lon_first) <= 25)
    ]
    return dict(zip(repeat.rid, repeat.rid_first, strict=True))
