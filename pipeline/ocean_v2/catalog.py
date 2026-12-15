"""Public catalogue -> one location per entity, never a mean of source positions."""

from pathlib import Path

import h3
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

WORK = Path("data/interim")
PUBLIC = WORK / "unified/observations.parquet"
KEYS = ["rid", "anchor", "wreck_id", "is_anchor"]
BASE = [
    "source",
    "source_id",
    "original_id",
    "lat",
    "lon",
    "year_sunk",
    "discovery_year",
    "sensor",
    "license_status",
    "has_exact_coords",
    "record_kind",
    "coord_precision",
    "core_strict_open",
    "is_primary_official",
]
OPTIONAL = ["regional_kind", "year_min", "year_max"]
ERAS = ("antiquity", "sail", "steam_industrial", "wwi_wwii", "modern")
ERA_BOUNDS = (500, 1849, 1913, 1945, 2026)
# Eligible observation sources. A heritage register alone cannot act as a sounding.
CHARTS = {
    "UKHO",
    "ENC",
    "AWOIS",
    "KART",
    "INFOMAR",
    "NZ_LINZ",
    "PL_GDYNIA",
    "external_fr_shom",
    "external_jp_jcg_msil",
    "SHOM",
    "JCG",
}
CAUSES = {
    "grounding",
    "collision",
    "storm",
    "fire",
    "mine",
    "torpedo",
    "air_attack",
    "gunfire",
    "scuttled",
    "capsized",
    "flooding",
    "explosion",
    "foundered",
    "artificial_reef",
}
OIL = {"oil_cargo_or_tanker", "oil_cargo", "tanker", "fuel_reported"}
PPW = OIL | {"powered_gross_400_plus"}
SITES = ("hydro", "other_exact_site", "approximate_site")
EVENTS = ("historical_event", "documentary")
POPULATIONS = (*SITES, *EVENTS, "unlocated", "hulk")


def input_paths(trial):
    root = WORK if trial else WORK / "phase1b"
    return [root / "linked.parquet", root / "fields.parquet"] + (
        [PUBLIC] if trial else []
    )


def load_catalog(trial):
    linked, fields, *extra = input_paths(trial)
    if trial:
        # Keep v1 identity assignments. New public observations remain provisional
        # singletons, never silently treated as the completed phase 1B linkage.
        links = pd.read_parquet(linked, columns=KEYS)
        public = pd.read_parquet(extra[0], columns=["rid", *BASE, *OPTIONAL])
        if not links.rid.isin(public.rid).all():
            raise ValueError("Missing trial observations")
        d = public.merge(links, on="rid", how="left", validate="1:1")
        d["anchor"] = d.anchor.fillna(d.rid)
        d["wreck_id"] = d.wreck_id.fillna("trial_" + d.rid)
        d["is_anchor"] = d.rid.eq(d.anchor)
    else:
        optional = [c for c in OPTIONAL if c in pq.read_schema(linked).names]
        d = pd.read_parquet(linked, columns=KEYS + BASE + optional)
    cols = ["rid", "cause_primary", "ppw_risk_proxy"] + ([] if trial else ["year_sunk"])
    f = pd.read_parquet(fields, columns=cols).rename(
        columns={"year_sunk": "extracted_year"}
    )
    if trial:
        f["extracted_year"] = np.nan
    if not trial and (len(f) != len(d) or not d.rid.isin(f.rid).all()):
        raise ValueError("Expected one fields row per linked rid")
    d = d.merge(f, on="rid", how="left", validate="1:1")
    return prepare(d)


def year(values):
    y = pd.to_numeric(values, errors="coerce").astype(float)
    return y.where(y.between(-10000, 2026) & y.ne(0) & y.mod(1).eq(0))


def era(values):
    return pd.cut(year(values), [-10001, *ERA_BOUNDS], labels=ERAS).astype("str")


def cells(rows, level):
    result = pd.Series(index=rows.index, dtype="str")
    valid = (
        rows.lat.between(-90, 90)
        & rows.lon.between(-180, 180)
        & ~rows.coord_precision.eq("unlocated")
        & ~rows.record_kind.eq("unlocated")
    )
    result.loc[valid] = [
        h3.latlng_to_cell(a, b, level) for a, b in zip(rows.lat[valid], rows.lon[valid])
    ]
    return result


def effective_conflict(d):
    return d.year_sunk.fillna(d.extracted_year).groupby(d.wreck_id).nunique().gt(1)


def prepare(d):
    d = d.copy()
    if (
        not d.rid.is_unique
        or d[KEYS].isna().any().any()
        or not d.is_anchor.eq(d.rid.eq(d.anchor)).all()
        or not d.groupby("wreck_id").is_anchor.sum().eq(1).all()
        or not d.groupby("wreck_id").anchor.nunique().eq(1).all()
    ):
        raise ValueError("Broken observation or entity keys")
    for col in OPTIONAL:
        if col not in d:
            d[col] = np.nan
    for col in ["lat", "lon"]:
        d[col] = pd.to_numeric(d[col], errors="coerce").astype(float)
    for col in [
        "year_sunk",
        "year_min",
        "year_max",
        "discovery_year",
        "extracted_year",
    ]:
        d[col] = year(d[col])
    # A new textual inference must never alter pre-cut detection history.
    d.loc[d.discovery_year.lt(d.year_sunk), "discovery_year"] = np.nan
    d["h4"] = cells(d, 4)
    exact = d.has_exact_coords.eq(True) & d.coord_precision.eq("exact") & d.h4.notna()
    site = d.record_kind.eq("wreck_site")
    hydro = (
        exact
        & site
        & d.is_primary_official.eq(True)
        & d.source.isin(CHARTS)
        & ~(d.source.eq("NZ_LINZ") & d.regional_kind.eq("heritage"))
        & ~d.license_status.isin(["enrichment_only", "nc_nd_restricted"])
    )
    d["population"] = np.select(
        [
            hydro.fillna(False).to_numpy(bool),
            (site & exact).fillna(False).to_numpy(bool),
            site.fillna(False).to_numpy(bool),
        ],
        SITES,
        default=d.record_kind.fillna("unlocated").to_numpy(str),
    )
    d.loc[site & d.coord_precision.eq("named_location"), "population"] = "documentary"
    if not d.population.isin(POPULATIONS).all():
        raise ValueError(
            f"Unexpected record_kind {d.loc[~d.population.isin(POPULATIONS), 'record_kind'].unique()}"
        )
    # Never expose free text, names or coordinates in cells by cause/PPW.
    for col, allowed in [("ppw_risk_proxy", PPW), ("cause_primary", CAUSES)]:
        values = d[col].astype("str").str.strip().str.lower()
        d[col + "_unmapped"] = values.notna() & ~values.isin(
            allowed | {"", "unknown", "none", "null"}
        )
        d[col] = values.where(values.isin(allowed))
    d = d.sort_values(
        ["is_anchor", "is_primary_official", "core_strict_open", "rid"],
        ascending=[False, False, False, True],
    ).reset_index(drop=True)
    low, high = era(d.year_min), era(d.year_max)
    d["range_era"] = low.where(low.eq(high) & d.year_min.le(d.year_max))
    groups = d.groupby("wreck_id", sort=False)
    a = d[d.is_anchor].copy().set_index("wreck_id")
    # No LLM year displaces a real structured loss. Conflicting periods are
    # excluded from the affected era layer rather than dating by majority vote.
    structured, extracted = groups.year_sunk.first(), groups.extracted_year.first()
    a["loss"] = structured.fillna(extracted)
    a["year_origin"] = np.select(
        [structured.notna(), extracted.notna(), groups.range_era.first().notna()],
        ["structured", "extracted", "interval"],
        default="unknown",
    )
    a["era"] = era(a.loss).fillna(groups.range_era.first())
    conflicting = (
        (
            era(groups.year_sunk.min()).ne(era(groups.year_sunk.max()))
            & structured.notna()
        )
        | (
            structured.isna()
            & extracted.notna()
            & era(groups.extracted_year.min()).ne(era(groups.extracted_year.max()))
        )
        | (a.loss.isna() & groups.range_era.nunique().gt(1))
    )
    loss = d.wreck_id.map(a.loss)
    incompatible = (loss.lt(d.year_min) | loss.gt(d.year_max)) & d.year_min.le(
        d.year_max
    )
    conflicting |= incompatible.groupby(d.wreck_id).any()
    conflicting |= effective_conflict(d)
    a.loc[conflicting, "loss"] = np.nan
    a.loc[conflicting, "era"] = np.nan
    a.loc[conflicting, "year_origin"] = "conflicting"
    a["era"] = a.era.fillna("unknown")
    a["cause"] = groups.cause_primary.first().fillna("unknown")
    direct = (
        d.ppw_risk_proxy.where(d.ppw_risk_proxy.isin(OIL)).groupby(d.wreck_id).first()
    )
    a["ppw"] = direct.fillna(groups.ppw_risk_proxy.first()).fillna("unknown")
    a["raw_hydro"] = d.population.eq("hydro").groupby(d.wreck_id).sum()
    a["strict_entity"] = (
        d.core_strict_open.eq(True).fillna(False).groupby(d.wreck_id).all()
    )
    a["h5"] = cells(a, 5)
    a["h5"] = a.h5.where(a.h4.notna())
    for level in (2, 3):
        a[f"h{level}"] = a.h4.map(
            lambda c, r=level: h3.cell_to_parent(c, r), na_action="ignore"
        )
    return d, a


def count_layers(a, level, keys):
    key = f"h{level}"
    on = a[a[key].isin(keys)]
    hydro = on.population.eq("hydro")
    sites = on.population.isin(SITES)
    flags = {f"n_{p}": on.population.eq(p) for p in POPULATIONS}
    flags.update(
        n_obs_dedup=hydro,
        n_obs_raw=on.raw_hydro.where(hydro, 0),
        n_obs_ukho=hydro & on.source.eq("UKHO"),
        n_obs_strict=hydro & on.strict_entity,
        n_sites=sites,
        n_events=on.population.isin(EVENTS),
        n_named_location=on.coord_precision.eq("named_location"),
        n_chart_polygon=sites & on.coord_precision.eq("chart_polygon"),
        n_ppw=hydro & on.ppw.isin(PPW),
        n_oil=hydro & on.ppw.isin(OIL),
        n_cause_known=hydro & on.cause.ne("unknown"),
    )
    for label in (*ERAS, "unknown"):
        selected = on.era.eq(label)
        flags[f"n_era_{label}"] = selected & hydro
        flags[f"n_sites_{label}"] = selected & sites
        flags[f"n_events_{label}"] = selected & on.population.isin(EVENTS)
    result = (
        pd.DataFrame(flags)
        .groupby(on[key])
        .sum()
        .reindex(keys, fill_value=0)
        .astype("int32")
    )
    if (
        result.n_obs_dedup.sum() != hydro.sum()
        or not result.filter(regex="^n_era_").sum(axis=1).eq(result.n_obs_dedup).all()
    ):
        raise ValueError("Incomplete hydrographic population")
    cube = (
        on.groupby(
            [
                key,
                "population",
                "era",
                "cause",
                "ppw",
                "license_status",
                "strict_entity",
            ],
            dropna=False,
        )
        .size()
        .rename("n")
        .reset_index()
        .rename(
            columns={
                key: "h3",
                "cause": "cause_primary",
                "ppw": "ppw_risk_proxy",
                "license_status": "anchor_license_status",
                "strict_entity": "core_strict_open",
            }
        )
    )
    cube["resolution"] = np.int8(level)
    if cube.n.sum() != len(on):
        raise ValueError("Incomplete cause cube")
    return result, cube


def populations(d, a, support):
    masks = {level: a[f"h{level}"].isin(keys) for level, keys in support.items()}
    groups = {}
    for name, group in [
        ("sites", SITES),
        ("events_and_documents", EVENTS),
        ("historical_events_only", ("historical_event",)),
        ("documents_only", ("documentary",)),
    ]:
        m = a.population.isin(group)
        groups[name] = {
            "entities": int(m.sum()),
            "located": int((m & a.h4.notna()).sum()),
            "in_r4": int((m & masks[4]).sum()),
            "in_r5": int((m & masks[5]).sum()),
            "dates": a.year_origin[m].value_counts().to_dict(),
            "eras": a.era[m].value_counts().to_dict(),
            "cause": a.cause[m].value_counts().to_dict(),
            "ppw": a.ppw[m].value_counts().to_dict(),
        }
    by_source = a.assign(
        located=a.h4.notna(), in_r4=masks[4], in_r5=masks[5], dated=a.era.ne("unknown")
    )
    by_source = (
        by_source.groupby(["source", "population", "license_status"], dropna=False)
        .agg(
            entities=("rid", "size"),
            located=("located", "sum"),
            r4=("in_r4", "sum"),
            r5=("in_r5", "sum"),
            dated=("dated", "sum"),
            strict=("strict_entity", "sum"),
        )
        .reset_index()
    )
    hydro = a.population.eq("hydro")
    linz = a[hydro & a.source.eq("NZ_LINZ") & a.original_id.notna()]
    return {
        "observations": len(d),
        "entities": len(a),
        "by_source": by_source.to_dict("records"),
        "repeated_linz_original_ids_among_anchors": int(
            linz.original_id.duplicated().sum()
        ),
        "populations": a.population.value_counts().to_dict(),
        "contrast": groups,
        "n_hydro": int(hydro.sum()),
        "hydro_by_era": a.era[hydro & masks[4]].value_counts().to_dict(),
        "hydro_by_year_origin": a.year_origin[hydro & masks[4]]
        .value_counts()
        .to_dict(),
        "raw_hydro_with_other_anchor": int(a.raw_hydro[~hydro].sum()),
        "conflicting_causes": int(
            d.groupby("wreck_id").cause_primary.nunique().gt(1).sum()
        ),
        "unmapped_ppw": int(d.ppw_risk_proxy_unmapped.sum()),
        "unmapped_causes": int(d.cause_primary_unmapped.sum()),
        "hydro_outside": {f"r{k}": int((hydro & ~v).sum()) for k, v in masks.items()},
        "hydro_included": {f"r{k}": int((hydro & v).sum()) for k, v in masks.items()},
    }
