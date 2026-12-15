"""Source-authored UKHO references for Wales and Northern Ireland.

See research/audits/GB_PROTOCOL.md. No identifier feature enters Splink.
"""

import numpy as np
import pandas as pd

WELSH = r"(?i)\(UKHO\s+([0-9]+)\)\s*$"
NI = r"(?i)\bUKHO no:\s*([1-9][0-9]*)(?:\.0)?\s*$"


def labels(d):
    label = d.original_id.where(d.source.eq("NMRW"))
    return label.fillna(
        d.narrative.where(d.source.eq("HED")).str.extract(NI, expand=False)
    )


def targets(d):
    uk = d.loc[d.source.eq("UKHO"), ["rid", "original_id"]]
    uk = uk[~uk.original_id.duplicated(keep=False)]
    x = d.loc[d.source.isin(["NMRW", "HED"]), ["rid", "source"]].copy()
    x["code"] = labels(d).reindex(x.index)
    x = x[x.code.notna()]
    x = x.loc[~x.duplicated(["source", "code"], keep=False)]
    return x.merge(
        uk.rename(columns={"rid": "chart"}),
        left_on="code",
        right_on="original_id",
        validate="m:1",
    )


def official_links(d):
    ref = targets(d)
    pairs = dict(zip(ref.rid, "GB:" + ref.code))
    # Different UKHO IDs explicitly contradict a reference, even when nearby.
    uk = d[d.source.eq("UKHO")]
    pairs.update(dict(zip(uk.rid, "GB:" + uk.original_id)))
    return pairs


def nearest_candidate(a):
    nearest = (
        a.metres.le(40)
        & (~a.named | a.gamma_nm.ge(1))
        & ~((a.yr_l - a.yr_r).abs().gt(1).fillna(False))
    )
    for axis in ["q", "dest"]:
        order = a.sort_values("metres", kind="stable")
        ranks = order.groupby(axis).cumcount()
        first = order[ranks.eq(0)]
        second = order[ranks.eq(1)].set_index(axis).metres
        margin = (
            first[axis]
            .map(second)
            .fillna(np.inf)
            .ge(np.maximum(3 * first.metres, 0.01))
        )
        nearest &= a.index.isin(first[margin].index)
    return nearest


def proximity(p):
    selections = []
    for agency in ["NMRW", "HED"]:
        forward = p.src_l.eq(agency) & p.src_r.eq("UKHO")
        backward = p.src_r.eq(agency) & p.src_l.eq("UKHO")
        a = p[forward | backward].copy()
        a["q"] = a.unique_id_l.where(forward, a.unique_id_r)
        a["dest"] = a.unique_id_r.where(forward, a.unique_id_l)
        selections.extend(a.index[nearest_candidate(a)])
    return p.index.isin(selections)


def evaluate(records, d, p):
    from pipeline.link import canonical, distance
    from pipeline.validation import metrics

    truth = targets(d)
    chart = d[d.source.eq("UKHO")].set_index("rid")
    registry = d.set_index("rid")
    result = {}
    for agency in ["HED", "NMRW"]:
        q = truth[truth.source.eq(agency)].set_index("rid")
        target = q.chart
        left, right = registry.loc[q.index], chart.loc[target]
        sep = distance(
            left.lat.values, left.lon.values, right.lat.values, right.lon.values
        )
        named = (
            left.name.map(canonical).notna() & right.name.map(canonical).notna().values
        )
        # All pairs between the source catalogues participate in the competition.
        forward = p.src_l.eq(agency) & p.src_r.eq("UKHO")
        backward = p.src_r.eq(agency) & p.src_l.eq("UKHO")
        a = p.loc[forward | backward].copy()
        a["q"] = a.unique_id_l.where(forward, a.unique_id_r)
        a["dest"] = a.unique_id_r.where(forward, a.unique_id_l)
        if a.duplicated(["q", "dest"]).any():
            raise ValueError("Repeated pair in candidate list")
        hit = a.match_probability.ge(0.95)
        mutual = hit.copy()
        nearest = nearest_candidate(a)
        for axis in ["q", "dest"]:
            top = a.match_probability.eq(
                a.groupby(axis).match_probability.transform("max")
            )
            mutual &= top & top.groupby(a[axis]).transform("sum").eq(1)
        methods = {
            "splink_at_095": a[hit],
            "mutual_095": a[mutual],
            "distance": a[nearest],
        }
        for field, method in [
            ("baseline_anchor", "blind_hybrid"),
            ("blind_anchor", "revised_development"),
            ("anchor", "production_with_key"),
        ]:
            lookup = pd.Series(chart.index, index=chart[field])
            if not lookup.index.is_unique:
                raise ValueError("Multiple UKHO anchors in cluster")
            methods[method] = pd.DataFrame(
                dict(q=left.index, dest=left[field].map(lookup).to_numpy())
            ).dropna()
        report = dict(
            raw_rows_with_key=int(
                labels(records[records.source.eq(agency)]).notna().sum()
            ),
            admitted_with_key=int(labels(d[d.source.eq(agency)]).notna().sum()),
            admitted_unambiguous_with_target=len(q),
            strong_name_conflicts=int(
                (a.q.map(target).eq(a.dest) & a.named & a.gamma_nm.eq(0)).sum()
            ),
            blocked_positive=int(a.q.map(target).eq(a.dest).sum()),
        )
        for key, sel in [
            ("all", np.ones(len(q), bool)),
            ("named", named),
            ("missing_name", ~named),
            ("over_20m", sep > 20),
            ("within_20m", sep <= 20),
        ]:
            ids = q.index[sel]
            scores = dict(support=len(ids))
            for method, links in methods.items():
                b = links.loc[links.q.isin(ids)]
                tp = int(b.q.map(target).eq(b.dest).sum())
                scores[method] = metrics(tp, len(b) - tp, len(ids) - tp)
            report[key] = scores
        result[agency] = report
    return result
