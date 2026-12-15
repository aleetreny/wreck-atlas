"""Materialize the integrated and verified-open views without borrowing excluded fields."""

import json
import re
from collections import defaultdict
import numpy as np
import pandas as pd

from pipeline import product
from pipeline.link import PRIORITY, canonical
from pipeline.phase1b import media
from pipeline.phase1b.gallery import WORK as RELIEF

PRIORITY = {s: i for i, s in enumerate(PRIORITY)}
RANK = {
    "verified_open": 0,
    "enrichment_only": 1,
    "presumed_open_unlabeled": 2,
    "distinct_license_review": 3,
    "share_alike": 4,
    "nc_nd_restricted": 5,
}
ORIGIN = [
    "origin_port",
    "destination_port",
    "origin_id",
    "destination_id",
    "intermediate_ports",
    "origin_method",
    "destination_method",
    "origin_confidence",
    "destination_confidence",
]
BUNDLES = [
    ["name"],
    ["nationality_flag"],
    ["vessel_type"],
    ["length_m"],
    ["depth_m"],
    ["tonnage", "tonnage_type"],
    ["loss_date", "year_sunk"],
    ["year_min", "year_max", "period"],
    ["discovery_year", "sensor"],
    ORIGIN,
    ["shipyard", "build_city"],
    ["owner"],
    ["year_built"],
    ["engine_hp", "engine_hp_unit"],
    ["propulsion_type"],
    ["hull_material"],
    ["event_or_storm_name"],
    ["cause_primary", "cause_secondary", "attacking_vessel"],
    ["lives_lost", "survivors", "crew_count"],
    ["cargo_category", "cargo_detail", "cargo"],
    ["ppw_risk_proxy"],
    ["historical_significance"],
    ["narrative", "concise_summary_en", "confidence", "text_hash"],
    ["photo_url"],
    ["model_url"],
    ["wiki_url"],
]
FACETS = [
    "has_mbes_vignette",
    "has_complete_route",
    "has_narrative",
    "has_photo",
    "has_3d_model",
    "core_strict_open",
    "has_exact_coords",
    "is_flagship_complete",
]
BASE = [
    "wreck_id",
    "rid",
    "source",
    "source_id",
    "source_url",
    "status",
    "lat",
    "lon",
    "record_kind",
    "has_exact_coords",
    "coord_precision",
    "position_quality",
    "is_primary_official",
]
DOUBT = re.compile(
    r"\b(?:UNKNOWN|WRECK OF UNKNOWN|UNIDENTIFIED|UNNAMED|POSSIBL\w*|DOUBTFUL|UNCERTAIN|PROBAB\w*|NOT KNOWN|UNCONFIRMED|NULL|PART OF|UNSPECIFIED|UNIDENTIFIED SHIP|OKÄND|INCONNU)\b|\?",
    re.I,
)


def ordered(d, which):
    if which == "core":
        d = d[d.core_strict_open].copy()
        if set(d.license_status) != {"verified_open"}:
            raise ValueError("Strict row with non-strict license")
    d = d.assign(
        priority=d.source.map(PRIORITY).fillna(100), site=d.record_kind.eq("wreck_site")
    )
    d = d.sort_values(
        [
            "is_anchor",
            "has_exact_coords",
            "site",
            "is_primary_official",
            "core_strict_open",
            "priority",
            "rid",
        ],
        ascending=[False, False, False, False, False, True, True],
        kind="stable",
    ).reset_index(drop=True)
    d["is_anchor"] = ~d.wreck_id.duplicated()
    d["anchor"] = d.wreck_id.map(d.loc[d.is_anchor].set_index("wreck_id").rid)
    return d


def join(links, fields):
    if set(links.rid) != set(fields.rid) or not links.rid.is_unique:
        raise ValueError("Observation set")
    d = links.drop(columns=["blind_anchor"], errors="ignore")
    overlap = list((set(d) & set(fields)) - {"rid"})
    d = d.rename(columns={k: "reported_" + k for k in overlap})
    d = d.merge(fields, on="rid", validate="1:1")
    if not (d.license_status.eq("verified_open") == d.core_strict_open).all():
        raise ValueError("Inconsistent licenses")
    if {"length_m", "tonnage", "year_sunk"} - set(overlap):
        raise ValueError("Missing structured override")
    d["reported_discovery_year"] = d.discovery_year
    d.loc[d.discovery_year.lt(d.year_sunk), "discovery_year"] = pd.NA
    d["valid_period"] = ~d.year_min.gt(d.year_max).fillna(False)
    d["has_dates_conflict"] = (
        d.year_sunk.notna() & ((d.year_sunk < d.year_min) | (d.year_sunk > d.year_max))
    ).fillna(False)
    return d


def rights(rows, core):
    """An integrated entity inherits the strictest review requirement of its constituents."""
    groups = rows.groupby("wreck_id", sort=False)
    core["n_records"] = groups.size().astype("uint16")
    core["n_sources"] = groups.source.nunique().astype("uint16")
    core["core_strict_open"] = groups.core_strict_open.all()
    if set(rows.license_status) - RANK.keys():
        raise ValueError("Unknown license status")
    core["license_status"] = (
        rows.license_status.map(RANK)
        .groupby(rows.wreck_id)
        .max()
        .map({v: k for k, v in RANK.items()})
    )
    a = rows[rows.is_anchor].set_index("wreck_id")
    mix = rows[rows.wreck_id.duplicated(False)]
    for field in ["attribution", "license_raw", "license_status", "source"]:
        k = {"license_status": "license_set", "source": "sources"}.get(field, field)
        col = a[field].copy()
        v = (
            mix.drop_duplicates(["wreck_id", field])
            .groupby("wreck_id", sort=False)[field]
            .agg(" | ".join)
        )
        col.loc[v.index] = v
        core[k] = col
    if (
        core[["license_status", "license_raw", "attribution", "source_url"]]
        .isna()
        .any()
        .any()
    ):
        raise ValueError("Attribution missing")


def name_flags(d):
    return d.name.fillna("").map(canonical).notna() & ~d.name.fillna("").str.contains(
        DOUBT
    )


def route_conflicts(rows):
    legs = rows.dropna(subset=["origin_id", "destination_id"])[
        ["wreck_id", "origin_id", "destination_id"]
    ].drop_duplicates()
    return legs.loc[legs.wreck_id.duplicated(keep=False), "wreck_id"].unique()


def enrich(rows, core):
    links = defaultdict(dict)
    valid = rows.valid_period
    name_ok = name_flags(rows)
    text_length = rows.narrative.str.len().fillna(0)
    for fields in BUNDLES:
        k = fields[0]
        pool = rows[fields].notna().any(axis=1)
        if k == "year_min":
            pool &= valid
        if k == "narrative":
            pool &= rows.narrative.notna()
        sub = rows.loc[pool, ["wreck_id", "rid", *fields]]
        if k == "origin_port":
            score = (sub.origin_id.notna() & sub.destination_id.notna()).astype(
                "int8"
            ) * 4 + sub[["origin_port", "destination_port"]].notna().sum(axis=1)
            sub = sub.loc[score.sort_values(ascending=False, kind="stable").index]
        if k == "ppw_risk_proxy":
            sub = sub.sort_values(
                k, key=lambda v: v.eq("powered_gross_400_plus"), kind="stable"
            )
        if k == "name":
            sub = sub.loc[
                name_ok[pool].sort_values(ascending=False, kind="stable").index
            ]
        if k == "narrative":
            # Prefer a usable story, then use the most authoritative anchor in that band.
            scale = np.digitize(text_length[pool], [80, 160, 400, 1500])
            sub = sub.iloc[np.argsort(-scale, kind="stable")]
        if k == "loss_date":
            score = (
                sub.year_sunk.notna().astype("int8")
                + sub.index.to_series()
                .map(rows.reported_year_sunk.notna())
                .astype("int8")
                * 2
            )
            sub = sub.loc[score.sort_values(ascending=False, kind="stable").index]
        best = sub.drop_duplicates("wreck_id").set_index("wreck_id")
        for c in fields:
            core[c] = best[c]
        for wid, rid in best.rid.items():
            if rid != core.at[wid, "anchor"]:
                links[wid][k] = rid
    # Never choose between different journeys by anchor order. Resolve the
    # conflict separately for each rights view and keep every original claim.
    core["has_route_conflict"] = core.index.isin(route_conflicts(rows))
    core.loc[core.has_route_conflict, ORIGIN] = None
    for wid in core.index[core.has_route_conflict]:
        links[wid].pop("origin_port", None)
    bad = core.year_built.gt(core.year_sunk).fillna(False)
    core.loc[bad, "year_built"] = pd.NA
    for wid in core.index[bad]:
        links[wid].pop("year_built", None)
    core["lineage"] = [
        json.dumps(links.get(i, {}), sort_keys=True, separators=(",", ":"))
        for i in core.index
    ]
    core["flag"] = core.nationality_flag
    core["ship_type"] = core.vessel_type
    core["year_disagreement"] = rows.groupby("wreck_id").year_sunk.nunique().gt(1)
    core["year_outside_interval"] = (
        (core.year_sunk < core.year_min) | (core.year_sunk > core.year_max)
    ).fillna(False)
    core["year_for_filter"] = core.year_sunk.mask(
        core.year_disagreement | core.year_outside_interval
    ).astype("Int32")


def locate(core):
    located = core.loc[core.lat.notna(), ["lon", "lat", "year_sunk"]].copy()
    if len(located):
        product.place(located)
        for c in located.columns:
            if c not in core:
                core[c] = located[c]
    year = core.year_for_filter.astype("float64")
    core.loc[core.discovery_year.lt(year), "discovery_year"] = pd.NA
    core["century"] = pd.array(
        np.where(year.gt(0), (year - 1) // 100 + 1, -((-year - 1) // 100 + 1)), "Int16"
    )
    core["region"] = core.region.fillna("Unlocated")
    core["kind"] = np.select(
        [
            core.record_kind.eq("hulk"),
            core.record_kind.eq("documentary"),
            core.record_kind.eq("historical_event"),
            core.lat.isna(),
            core.has_exact_coords,
        ],
        ["hulk", "documentary", "historical_event", "unlocated", "site"],
        default="approximate",
    )


def attach(rows, core, gallery, media_rows):
    owners = rows.set_index("rid").wreck_id
    gal = gallery[gallery.rid.isin(owners.index)].copy()
    gal["wreck_id"] = gal.rid.map(owners)
    gal["is_multibeam"] = gal.source_kind.eq("multibeam")
    gal = gal.sort_values(
        ["is_multibeam", "partial_coverage", "dx_m", "coverage", "rid"],
        ascending=[False, True, True, False, True],
    )
    gal["primary"] = ~gal.wreck_id.duplicated()
    core["has_mbes_vignette"] = core.index.isin(gal.wreck_id[gal.is_multibeam])
    core["has_bathymetry"] = core.index.isin(gal.wreck_id)
    core["gallery_rid"] = gal.loc[gal.primary].set_index("wreck_id").rid
    core["mbes_supported"] = core.index.isin(
        gal.wreck_id[gal.is_multibeam & ~gal.partial_coverage]
    )
    media_rows = media_rows[media_rows.rid.isin(owners.index)].copy()
    media_rows["wreck_id"] = media_rows.rid.map(owners)
    for kind, k, col in [
        ("model", "has_3d_model", "model_url"),
        ("image", "has_photo", "photo_url"),
    ]:
        active = media_rows[media_rows.kind.eq(kind) & media_rows.verified]
        core[k] = core.index.isin(active.wreck_id)
        # Retain the asset from the selected observation or point to a verified alternative.
        active = active.drop_duplicates("wreck_id").set_index("wreck_id")
        old = core[col].copy()
        core[col] = active.url
        changed = old.ne(core[col]).fillna(True) & core[k]
        for wid in core.index[changed]:
            lineage = json.loads(core.at[wid, "lineage"])
            lineage[col] = active.at[wid, "rid"]
            core.at[wid, "lineage"] = json.dumps(
                lineage, sort_keys=True, separators=(",", ":")
            )
    return gal.reset_index(drop=True), media_rows


def tiers(c):
    named = name_flags(c)
    c["identity_qualified"] = ~named
    located = c.lat.notna()
    wreck = c.record_kind.eq("wreck_site")
    length = (
        c.narrative.str.replace(
            r"\s*\|\s*(?:County|Placement|Municipality):.*", "", regex=True
        )
        .str.len()
        .fillna(0)
    )
    c["has_narrative"] = length.ge(80)
    c["has_complete_route"] = (
        c.origin_id.notna()
        & c.destination_id.notna()
        & c.origin_id.ne(c.destination_id).fillna(False)
        & located
        & ~c.record_kind.eq("hulk")
    )
    when = c.year_for_filter.notna()
    known_period = (
        ~c.year_disagreement
        & ~c.year_outside_interval
        & c.year_min.notna()
        & c.year_max.notna()
        & c.year_max.sub(c.year_min).between(0, 125)
    )
    dated = when | known_period
    rich = (
        c[
            [
                "year_built",
                "shipyard",
                "owner",
                "propulsion_type",
                "hull_material",
                "tonnage",
                "lives_lost",
                "cargo_category",
                "length_m",
                "nationality_flag",
            ]
        ]
        .notna()
        .sum(axis=1)
    )
    c["richness_score"] = np.round(
        np.clip(
            12 * named.astype(float)
            + 9 * when
            + 4 * (known_period & ~when)
            + np.minimum(16, length / 20)
            + 5 * c.cause_primary.notna()
            + 4 * c.vessel_type.notna()
            + 13 * c.has_complete_route
            + 10 * c.mbes_supported
            + 4 * c.has_photo
            + 5 * c.has_3d_model
            + 2 * rich
            + 2 * (c.n_sources >= 2),
            0,
            100,
        ),
        2,
    ).astype("float32")
    c["is_flagship_complete"] = (
        named
        & when
        & wreck
        & c.has_complete_route
        & c[["length_m", "flag", "cause_primary", "lives_lost"]].notna().all(axis=1)
    )
    museum = (
        located
        & wreck
        & named
        & (
            (dated & length.ge(180) & (c.richness_score >= 38))
            | (
                c.mbes_supported
                & (c.has_narrative | dated | c.has_photo | c.has_3d_model)
            )
            | (c.has_complete_route & (dated | c.has_narrative))
            | (c.richness_score >= 55)
            | c.is_flagship_complete
        )
    )
    documented = (
        (named & (dated | c.has_narrative | rich.ge(1)))
        | c.has_bathymetry
        | c.has_photo
        | c.has_3d_model
        | c.has_complete_route
    )
    c["tier"] = np.select(
        [c.record_kind.eq("hulk"), museum, documented], [0, 1, 2], default=3
    ).astype("uint8")
    if not c.loc[c.is_flagship_complete, "tier"].eq(1).all():
        raise ValueError("Flagship tier")


def assemble(joined, which):
    rows = ordered(joined, which)
    c = (
        rows.loc[rows.is_anchor, BASE]
        .rename(columns={"rid": "anchor"})
        .set_index("wreck_id")
    )
    rights(rows, c)
    enrich(rows, c)
    locate(c)
    gal, ext = attach(
        rows,
        c,
        # Preserve the exact grid spacing and coverage that generated the relief.
        pd.DataFrame.from_records(json.loads((RELIEF / "base.json").read_bytes())),
        pd.read_parquet(media.METADATA),
    )
    tiers(c)
    return (
        c.reset_index()
        .sort_values(["tier", "h3_5", "wreck_id"])
        .reset_index(drop=True),
        rows.drop(columns=["priority", "site"]),
        gal,
        ext,
    )
