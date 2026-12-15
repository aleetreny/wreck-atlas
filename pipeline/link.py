"""Probabilistic linkage followed by conservative, source-constrained clustering."""

import hashlib
import json
import re
import unicodedata

import duckdb
import numpy as np
import pandas as pd
import splink.comparison_library as cl
from splink import DuckDBAPI, Linker, SettingsCreator, block_on

from pipeline import gb_links
from pipeline.admission import GENERAL, KIND
from pipeline.normalize import WORK

SEED = 260315
PRIORITY = [
    "UKHO",
    "INFOMAR",
    "AWOIS",
    "WIID",
    "HERITAGE",
    "NRHE",
    "NMRW",
    "DARMC",
    "ENC",
]
GENERIC = r"^(?:UNKNOWN|UNIDENTIFIED|UNNAMED|NAME UNKNOWN|WRECK|NOT KNOWN|UNIDENTIFIED WRECK|UNNAMED WRECK|OBSTRUCTION|CRAFT|VESSEL|BARGE|SHIPWRECK|UNIDENTIFIED CRAFT|STEAMSHIP|UNIDENTIFIED VESSEL)(?: \d+)?$"


def canonical(value):
    if pd.isna(value):
        return None
    s = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().upper()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"^(?:HMS|HMT|SS|S\.S\.|MV|M/V|USS|RMS|FV|SMS|HMAS|HMS/M)\s+", "", s)
    s = " ".join(re.sub("[^A-Z0-9]+", " ", s).split())
    if re.fullmatch(GENERIC, s) or len(s) < 3:
        return None
    return re.sub(r"^U (\d+)$", r"U\1", s)


def feature_table(d):
    x = pd.DataFrame(
        dict(
            unique_id=d.rid,
            nm=d.name.map(canonical),
            yr=d.year_sunk,
            lat=d.lat,
            lon=d.lon,
            dep=d.depth_m.round(0),
            src=d.source,
        )
    )
    gb = x.src.isin(["HED", "NMRW"])
    x.loc[gb, "nm"] = (
        d.loc[gb, "name"].str.replace(gb_links.WELSH, "", regex=True).map(canonical)
    )
    if x.loc[gb, "nm"].str.contains("UKHO", na=False).any():
        raise ValueError("Unmasked UKHO reference")
    enc = x.src.eq("ENC")
    x.loc[enc, "src"] = d.loc[enc, "source_id"].str.split("_").str[0]
    x["single_pos"] = ~x.duplicated(["src", "lat", "lon"], keep=False) & ~x.src.isin(
        ["DARMC", "NRHE", "NMRW"]
    )
    for i, (a, b) in enumerate([(0, 0), (0, 0.5), (0.5, 0), (0.5, 0.5)]):
        x["area" + str(i)] = np.floor(x.lat * 20 + a).astype(
            "int64"
        ) * 20000 + np.floor(x.lon * 10 + b).astype("int64")
    x["coarse"] = x.src.isin(["NRHE", "NMRW", "DARMC", *GENERAL])
    if "regional_kind" in d:
        x["coarse"] |= d.regional_kind.isin(["report", "generalized"])
    x.loc[x.coarse, "single_pos"] = False
    return x.reset_index(drop=True)


def exclusive_level(model, train):
    """Split the <=12 m level without multiplying correlated spatial evidence.

    Estimate the exact-position component on non-held-out sources only. Shift
    controls estimate chance coincidences at a coordinate precision of 1e-7°.
    The estimate is a sensitivity scenario, not calibrated truth.
    """
    from scipy.spatial import cKDTree

    eligible = train[
        train.src.isin(
            [
                "AWOIS",
                "UKHO",
                "INFOMAR",
                "approach",
                "berthing",
                "coastal",
                "general",
                "harbour",
                "overview",
            ]
        )
    ]
    n_pairs = (len(eligible) ** 2 - int((eligible.src.value_counts() ** 2).sum())) // 2
    coords = eligible[["lat", "lon"]].to_numpy()
    a, b = np.radians(coords.T)
    xyz = np.stack([np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)], axis=1)
    i, j = cKDTree(xyz).query_pairs(12 / 6371004.4, output_type="ndarray").T
    src = eligible.src.to_numpy()
    keep = eligible.single_pos.to_numpy()
    other = src[i] != src[j]
    exact = (coords[i] == coords[j]).all(axis=1) & keep[i] & keep[j] & other
    delta = np.rint((coords[i] - coords[j]) * 1e7).astype(int)
    offsets = np.array(
        [(a, b) for a in range(-50, 51, 10) for b in range(-50, 51, 10) if a or b]
    )
    control = sum(
        int(((delta == offset).all(axis=1) & other & keep[i] & keep[j]).sum())
        for offset in offsets
    )
    levels = next(
        c for c in model["comparisons"] if c["output_column_name"] == "lat_lon"
    )["comparison_levels"]
    near = levels[1]
    freq = float(exact.sum() + 1) / (int(other.sum()) + 2)
    m = freq * near["m_probability"]
    u = min(
        near["u_probability"] * 0.99, max(1e-10, (control + 3) / len(offsets) / n_pairs)
    )
    near["m_probability"] -= m
    near["u_probability"] -= u
    levels.insert(
        1,
        dict(
            sql_condition="single_pos_l AND single_pos_r AND lat_l = lat_r AND lon_l = lon_r",
            label_for_charts="Exclusive exact coordinates",
            m_probability=m,
            u_probability=u,
        ),
    )
    (WORK / "position_controls.json").write_text(
        json.dumps(
            dict(
                training_pairs=n_pairs,
                near=int(other.sum()),
                unique_exact=int(exact.sum()),
                offsets=len(offsets),
                controls=control,
                m=m,
                u=u,
            ),
            indent=2,
        )
    )


def score(x, held):
    db = duckdb.connect(config={"threads": 4, "memory_limit": "6GB"})
    api = DuckDBAPI(connection=db)
    # Calibrate m on geographic and lexical blocks. Initialise rare bins before EM.
    settings = SettingsCreator(
        link_type="dedupe_only",
        probability_two_random_records_match=2e-6,
        comparisons=[
            cl.JaroWinklerAtThresholds("nm", [0.95, 0.86]).configure(
                m_probabilities=[0.75, 0.08, 0.07, 0.1],
                u_probabilities=[0.0002, 0.0002, 0.002, 0.9976],
            ),
            cl.ExactMatch("yr").configure(
                m_probabilities=[0.92, 0.08], u_probabilities=[0.025, 0.975]
            ),
            cl.ExactMatch("dep").configure(
                m_probabilities=[0.55, 0.45], u_probabilities=[0.025, 0.975]
            ),
            cl.DistanceInKMAtThresholds(
                "lat", "lon", [0.012, 0.05, 0.15, 0.5, 2]
            ).configure(
                m_probabilities=[0.35, 0.24, 0.16, 0.12, 0.08, 0.05],
                u_probabilities=[2e-7, 8e-7, 3e-6, 1e-5, 4e-5, 0.999946],
            ),
        ],
        blocking_rules_to_generate_predictions=[
            f"l.area{i} = r.area{i} AND l.src <> r.src" for i in range(4)
        ]
        + [
            "l.nm = r.nm AND abs(l.lat-r.lat)<0.12 AND abs(l.lon-r.lon)<0.25 AND l.src <> r.src"
        ],
        additional_columns_to_retain=["src", "coarse"],
        max_iterations=100,
        retain_intermediate_calculation_columns=True,
    )
    link = Linker(
        api.register(
            x[~held & ~x.src.isin(["NRHE", "NMRW", "DARMC", *KIND])].copy(),
            dataset_display_name="fit",
        ),
        settings,
    )
    link.training.estimate_u_using_random_sampling(
        max_pairs=30_000_000, seed=SEED, min_count_per_level=50
    )
    link.training.estimate_parameters_using_expectation_maximisation(
        block_on("nm", "yr")
    )
    link.training.estimate_parameters_using_expectation_maximisation(
        block_on("lat", "lon")
    )
    link.misc.save_model_to_json(str(WORK / "splink.json"), overwrite=True)
    fitted = json.loads((WORK / "splink.json").read_text())
    # Smooth sparse bins and normalise because EM sessions can observe only a subset of levels.
    for comp in fitted["comparisons"]:
        levs = [r for r in comp["comparison_levels"] if not r.get("is_null_level")]
        for k in ["m_probability", "u_probability"]:
            vals = [max(1e-10, r[k]) for r in levs]
            for rec, v in zip(levs, vals):
                rec[k] = v / sum(vals)
    fitted.pop("linker_uid", None)
    fitted["linker_uid"] = "atlas_links"
    (WORK / "splink_base.json").write_text(json.dumps(fitted, indent=2))
    exclusive_level(fitted, x[~held])
    (WORK / "splink.json").write_text(json.dumps(fitted, indent=2) + "\n")
    link = Linker(api.register(x, dataset_display_name="predict"), fitted)
    pairs = link.inference.predict().as_pandas_dataframe()
    db.close()
    return pairs


def distance(lat1, lon1, lat2, lon2):
    a, b, c, d = map(np.radians, (lat1, lon1, lat2, lon2))
    return 12742008.8 * np.arcsin(
        np.sqrt(
            np.minimum(
                1,
                np.sin((c - a) / 2) ** 2
                + np.cos(a) * np.cos(c) * np.sin((d - b) / 2) ** 2,
            )
        )
    )


def cluster(x, p, official=None, sites=None, transferred=None):
    p = p.copy()
    p["metres"] = distance(p.lat_l, p.lon_l, p.lat_r, p.lon_r)
    p["named"] = p.nm_l.notna() & p.nm_r.notna()
    same = p.nm_l.eq(p.nm_r).fillna(False)
    date_conflict = (p.yr_l - p.yr_r).abs().gt(1).fillna(False)
    place_only = p.src_l.isin(["NRHE", "NMRW", "DARMC"]) | p.src_r.isin(
        ["NRHE", "NMRW", "DARMC"]
    )
    place_only |= p.coarse_l | p.coarse_r
    depth_agree = (p.dep_l - p.dep_r).abs().le(1).fillna(False)
    # Adjacent scales of the same chart often repeat unnamed features.
    colocated = (
        ~place_only & ~p.named & ((p.metres <= 4) | ((p.metres <= 20) & depth_agree))
    )
    strong = (
        (p.match_probability >= 0.95) & p.named & (p.gamma_nm >= 1) & (p.metres <= 2000)
    )
    p["rule"] = np.select(
        [date_conflict, strong, colocated, same & (p.metres < 100)],
        ["conflict", "splink", "chart", "name"],
        default="unresolved",
    )
    # With multiple unnamed wrecks at one reported location, ordering IDs is not evidence.
    ambiguous = p.loc[colocated & ~date_conflict]
    unresolved = ambiguous.duplicated(
        ["unique_id_l", "src_r"], keep=False
    ) | ambiguous.duplicated(["unique_id_r", "src_l"], keep=False)
    p.loc[unresolved[unresolved].index, "rule"] = "ambiguous"
    if transferred is not None:
        # Reciprocal matches from geographically held-out coefficients.
        # Official contradictions and the component-level constraints below still apply.
        p.loc[p.index.isin(transferred) & ~date_conflict, "rule"] = "transfer"
    gb_pairs = (p.src_l.isin(["NMRW", "HED"]) & p.src_r.eq("UKHO")) | (
        p.src_r.isin(["NMRW", "HED"]) & p.src_l.eq("UKHO")
    )
    conflict = gb_pairs & p.named & p.gamma_nm.eq(0)
    denied = {}
    if sites is not None:
        near = gb_links.proximity(p) & (
            p.unique_id_l.isin(sites) | p.unique_id_r.isin(sites)
        )
        p.loc[
            near
            & ~date_conflict
            & ~conflict
            & p.rule.isin(["unresolved", "ambiguous"]),
            "rule",
        ] = "chart"
        for a, b in zip(p.unique_id_l[conflict], p.unique_id_r[conflict]):
            denied.setdefault(a, set()).add(b)
    p["official"] = False
    if official is not None:
        left = p.unique_id_l.map(official)
        right = p.unique_id_r.map(official)
        known = left.notna() & right.notna() & left.str[:3].eq(right.str[:3])
        p.loc[known, "rule"] = "conflict"
        bound = np.where(left.str.startswith("GB:", na=False), 500, 4)
        p.loc[
            known & left.eq(right) & ~date_conflict & ~conflict & p.metres.le(bound),
            "rule",
        ] = "official"
        p["official"] = p.rule.eq("official")
    candidates = p[p.rule.isin(["splink", "chart", "name", "official", "transfer"])].sort_values(
        ["official", "match_probability", "metres", "unique_id_l", "unique_id_r"],
        ascending=[False, False, True, True, True],
    )
    groups = {uid: {uid} for uid in x.unique_id}
    attrs = x.set_index("unique_id").to_dict(orient="index")
    p["merged"] = False
    for r in candidates.itertuples():
        a, b = groups[r.unique_id_l], groups[r.unique_id_r]
        if a == b:
            continue
        merged = a | b
        if len({attrs[i]["src"] for i in merged}) != len(merged):
            continue
        if official is not None and any(
            len(
                {
                    official[i]
                    for i in merged
                    if i in official and official[i].startswith(scope)
                }
            )
            > 1
            for scope in ["IE:", "GB:"]
        ):
            continue
        if any(i in denied and not denied[i].isdisjoint(merged) for i in merged):
            continue
        years = [attrs[i]["yr"] for i in merged if pd.notna(attrs[i]["yr"])]
        if years and max(years) - min(years) > 1:
            continue
        if "period_lower" in attrs[r.unique_id_l]:
            begin = max(attrs[i]["period_lower"] for i in merged)
            end = min(attrs[i]["period_upper"] for i in merged)
            if begin > end + 1:
                continue
        names = {attrs[i]["nm"] for i in merged if pd.notna(attrs[i]["nm"])}
        if len(names) > 1 and r.rule == "chart":
            continue
        if any(
            distance(attrs[i]["lat"], attrs[i]["lon"], attrs[j]["lat"], attrs[j]["lon"])
            > 2000
            for i in a
            for j in b
        ):
            continue
        for uid in merged:
            groups[uid] = merged
        p.at[r.Index, "merged"] = True

    def rank(key):
        src = key.partition(":")[0]
        return (PRIORITY.index(src) if src in PRIORITY else len(PRIORITY), key)

    roots = {uid: min(ids, key=rank) for uid, ids in groups.items()}
    p["same_cluster"] = p.unique_id_l.map(roots) == p.unique_id_r.map(roots)
    return roots, p


def run():
    records = pd.read_parquet(WORK / "observations.parquet")
    d = records[records.exclusion.isna()].sort_values("rid").reset_index(drop=True)
    x = feature_table(d)
    # Reserve both copies of the known Irish crosswalk before estimating parameters.
    held = d.source.eq("WIID") | (
        d.source.eq("HERITAGE") & d.original_id.str.fullmatch("W[0-9]+", na=False)
    )
    cited = gb_links.labels(d).dropna().unique()
    withheld = d.source.isin(["HED", "NMRW"]) | (
        d.source.eq("UKHO") & d.original_id.isin(cited)
    )
    p = score(x, held | withheld)
    # Freeze probabilistic results before applying authoritative crosswalks to production.
    original, _ = cluster(x, p)
    d["baseline_anchor"] = d.rid.map(original)
    welsh = (
        d.source.eq("NMRW")
        & d.status.str.contains("Wreck", na=False)
        & d.position_quality.isin(
            [
                "Grid reference converted from a latitude and longitude coordinate",
                "Grid reference taken at centre of site",
            ]
        )
    )
    hed = d.source.eq("HED") & ~d.position_quality.str.contains(
        "Unreliable|Approximate", case=False, na=False
    )
    sites = set(d.rid[welsh | hed])
    before, blind = cluster(x, p, sites=sites)
    d["blind_anchor"] = d.rid.map(before)
    official = {
        r.rid: "IE:" + (r.original_id if r.source == "HERITAGE" else r.source_id)
        for r in d[held].itertuples()
    }
    official.update(gb_links.official_links(d))
    roots, p = cluster(x, p, official, sites)
    p["blind_cluster"] = blind.same_cluster
    p["blind_rule"] = blind.rule
    d["anchor"] = d.rid.map(roots)
    d["wreck_id"] = d.anchor.map(
        lambda s: "gw_" + hashlib.sha256(s.encode()).hexdigest()[:20]
    )
    d["is_anchor"] = d.rid == d.anchor
    p.to_parquet(WORK / "pairs.parquet", index=False, compression="zstd")
    d.to_parquet(WORK / "linked.parquet", index=False, compression="zstd")
    print(p.groupby(["rule", "merged"]).size(), len(d), d.wreck_id.nunique())


if __name__ == "__main__":
    run()
