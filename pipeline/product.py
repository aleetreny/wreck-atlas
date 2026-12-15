"""Public export from explicitly admitted authorities. No dependency on uncharted detections."""

import json
from pathlib import Path

import geopandas as gpd
import h3
import numpy as np
import pandas as pd

from pipeline import admission, basins
from pipeline.acquire import RAW, atomic
from pipeline.extract import FIELDS
from pipeline.link import PRIORITY, canonical, distance
from pipeline.normalize import LICENSES, WORK

OUT = Path("data/processed")
CORE = OUT / "core"
SAT = OUT / "satellites"
TOLERATED = {"PD-US", "OGL-3.0", "CC-BY-4.0", "CC0-1.0"}
APPROVED = {k: LICENSES[k] for k in PRIORITY} | admission.LICENSE
TOLERATED.update(admission.LICENSE.values())
# Bundles are copied from one observation to avoid inventing composite routes or engines.
BUNDLES = [
    ["name"],
    ["ship_type"],
    ["length_m"],
    ["depth_m"],
    ["tonnage", "tonnage_type"],
    ["flag"],
    ["year_sunk", "loss_date"],
    ["year_min", "year_max"],
    ["discovery_year", "sensor"],
    ["origin_port", "destination_port", "origin_id", "destination_id"],
    ["shipyard", "build_city"],
    ["cause_primary", "cause_secondary", "attacking_vessel"],
    ["engine_hp", "engine_hp_unit"],
    ["year_built"],
    ["owner"],
    ["propulsion_type"],
    ["lives_lost"],
    ["cargo_category"],
    ["ppw_risk_proxy"],
]


def save(df, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, compression="zstd", index=False, row_group_size=16384)
    tmp.replace(path)


def records(df, path):
    atomic(
        path,
        df.to_json(orient="records", force_ascii=False, double_precision=8).encode(),
    )


def approved(d):
    # Check the final membership independently of the ingest flags.
    veto = r"wrecksite|gmwd|uboat[.]net|wikipedia[.]org|wikimedia[.]org"
    if any(
        d[c].str.contains(veto, case=False, na=False).any()
        for c in ("provider", "narrative")
    ):
        raise ValueError("Third-party attribution remained in permissive catalogue")
    if (
        d.rid.duplicated().any()
        or d.exclusion.notna().any()
        or not d.license.isin(TOLERATED).all()
        or not d.source.map(APPROVED).eq(d.license).all()
    ):
        raise ValueError("Source, rights or membership violation")
    if (
        not d.groupby("wreck_id").is_anchor.sum().eq(1).all()
        or not d.rid.eq(d.anchor).eq(d.is_anchor).all()
    ):
        raise ValueError("Invalid anchors")
    if not (d.lat.between(-90, 90) & d.lon.between(-180, 180)).all():
        raise ValueError("Missing public point")


def place(core):
    marine = gpd.read_file(RAW / "marine.geojson")
    marine["name"] = marine.name.str.title()
    marine["size"] = marine.to_crs(6933).area
    points = gpd.GeoDataFrame(
        geometry=gpd.points_from_xy(core.lon, core.lat), crs=4326, index=core.index
    )
    pairs = points.sjoin(
        marine[["name", "size", "featurecla", "geometry"]], predicate="within"
    ).sort_values(["size", "name"])
    for key, frame in [
        ("ne_ocean", pairs[pairs.featurecla == "ocean"]),
        ("sea", pairs[pairs.featurecla != "ocean"]),
    ]:
        core[key] = frame.loc[~frame.index.duplicated(), "name"]
    basins.surface(core)
    core["region"] = (
        core.sea.fillna(core.ne_ocean).fillna(core.basin).fillna("Unassigned")
    )
    core["century"] = ((core.year_sunk - 1) // 100 + 1).astype("Int16")
    core["h3_5"] = [h3.latlng_to_cell(a, b, 5) for a, b in zip(core.lat, core.lon)]


def evidence(d):
    documented = (d.source.eq("NRHE") & d.status.eq("CAS")) | (
        d.source.eq("NMRW") & ~d.status.str.contains("Wreck", na=False)
    )
    return np.select(
        [
            documented,
            d.source.eq("DARMC"),
            d.source.isin(["NMRW", "NRHE", "HERITAGE", "WIID"]),
        ],
        ["report", "generalized", "heritage"],
        default="hydrographic",
    )


def assemble(d):
    approved(d)
    d = d.copy()
    d["kind"] = evidence(d)
    if "regional_kind" in d:
        d["kind"] = d.regional_kind.fillna(d.kind)
    # A lower quality position must not replace a source point by averaging or snapping.
    d["order"] = d.source.map({s: i for i, s in enumerate(PRIORITY)}).fillna(100)
    d = d.sort_values(["is_anchor", "order", "rid"], ascending=[False, True, True])
    base = [
        "wreck_id",
        "rid",
        "lat",
        "lon",
        "source",
        "position_quality",
        "status",
        "kind",
    ]
    core = (
        d.loc[d.is_anchor, base].set_index("wreck_id").rename(columns={"rid": "anchor"})
    )
    core["n_sources"] = d.groupby("wreck_id").source.nunique().astype("int16")
    core["n_records"] = d.groupby("wreck_id").size().astype("int16")
    origins = {}
    for bundle in BUNDLES:
        mask = d[bundle].notna().any(axis=1)
        part = d.loc[mask, ["wreck_id", "rid", *bundle]]
        if bundle[0] == "origin_port":
            part = part.assign(
                both=part.origin_id.notna() & part.destination_id.notna()
            ).sort_values("both", ascending=False, kind="stable")
        part = part.drop_duplicates("wreck_id").set_index("wreck_id")
        core = core.join(part[bundle])
        origins[bundle[0]] = part.rid.reindex(core.index)
    invalid = core.year_built.gt(core.year_sunk).fillna(False)
    core.loc[invalid, "year_built"] = pd.NA
    origins["year_built"] = origins["year_built"].mask(invalid)
    core["lineage"] = [
        json.dumps(
            {k: v for k, v in zip(origins, vs) if pd.notna(v)},
            sort_keys=True,
            separators=(",", ":"),
        )
        for vs in zip(*origins.values())
    ]
    named = core.name.map(canonical).notna()
    described = (
        core[
            [
                "year_sunk",
                "length_m",
                "depth_m",
                "cause_primary",
                "ship_type",
                "year_built",
                "year_min",
            ]
        ]
        .notna()
        .sum(axis=1)
    )
    core["identity_qualified"] = core.name.str.contains(
        r"POSSIB|MAYBE|UNCONFIRMED|DOUBTFUL|PROBAB|UNKNOWN|UNIDENTIFIED|PART OF|SECTION[)]|[?]",
        case=False,
        na=False,
    )
    museum = (
        named
        & core.kind.eq("hydrographic")
        & ~core.identity_qualified
        & core[
            [
                "year_sunk",
                "length_m",
                "cause_primary",
                "origin_id",
                "destination_id",
                "flag",
                "lives_lost",
            ]
        ]
        .notna()
        .all(axis=1)
        & core.origin_id.ne(core.destination_id)
    )
    core["tier"] = np.select(
        [museum.fillna(False), named & (described > 0)], [1, 2], default=3
    ).astype("uint8")
    place(core)
    return core.reset_index().sort_values(["tier", "h3_5", "wreck_id"])


def wikidata(obs, core):
    wd = obs[obs.source.eq("WD") & obs.lat.notna() & obs.lon.notna()][
        ["source_id", "name", "lat", "lon", "wiki_url", "photo_url"]
    ].copy()
    wd["key"] = wd.name.map(canonical)
    c = core[["wreck_id", "name", "lat", "lon"]].copy()
    c["key"] = c.name.map(canonical)
    both = c.dropna(subset=["key"]).merge(wd.dropna(subset=["key"]), on="key")
    both = both[distance(both.lat_x, both.lon_x, both.lat_y, both.lon_y) <= 200]
    both = both[~both.source_id.duplicated(False) & ~both.wreck_id.duplicated(False)]
    save(
        both[["wreck_id", "source_id", "wiki_url", "photo_url"]].rename(
            columns={"source_id": "qid"}
        ),
        SAT / "wikidata.parquet",
    )


def mass(obs, fields):
    rows = obs.loc[
        obs.source.eq("MASS"),
        ["rid", "source_url", "author", "name", "year_min", "year_max", "license"],
    ]
    save(
        rows.merge(
            fields.drop(columns=["evidence", "crosscheck"]),
            on="rid",
            how="left",
            validate="1:1",
        ),
        SAT / "mass_by_sa.parquet",
    )


def shom(obs, fields):
    # A distinct, attributed share-alike adaptation. Never link it back into Core.
    records = obs.loc[
        obs.source.eq("external_fr_shom"),
        ["rid", "source_id", "source_url", "license", "name", "ship_type"],
    ].copy()
    if set(records.license) != {"CC BY-SA 4.0"}:
        raise ValueError("SHOM license drift")
    records["attribution"] = (
        "Shom, Épaves et obstructions. Adaptation WreckAtlas, extraction de champs, coordonnées omises."
    )
    records["terms"] = "https://creativecommons.org/licenses/by-sa/4.0/"
    save(
        records.merge(
            fields.drop(columns=["evidence", "crosscheck"]),
            how="left",
            on="rid",
            validate="1:1",
        ),
        SAT / "shom_by_sa.parquet",
    )


def aggregates(core):
    valid = core[core.kind.isin(["hydrographic", "heritage"])]
    bins = []
    for res in [1, 2, 3, 4, 5]:
        which = valid.h3_5.map(lambda k: h3.cell_to_parent(k, res))
        g = (
            valid.groupby(which)
            .agg(
                n=("wreck_id", "size"),
                named=("name", "count"),
                first_year=("year_sunk", "min"),
                last_year=("year_sunk", "max"),
            )
            .rename_axis("h3")
            .reset_index()
        )
        g["resolution"] = res
        g["lat"], g["lon"] = zip(*map(h3.cell_to_latlng, g.h3))
        g["area_km2"] = g.h3.map(lambda k: h3.cell_area(k, "km^2"))
        bins.append(g)
    cells = pd.concat(bins, ignore_index=True)
    cells["density_km2"] = cells.n / cells.area_km2
    # Purely descriptive groups. Do not imply a verified archaeological cemetery.
    cells["cemetery"] = cells.resolution.eq(5) & cells.n.ge(10)
    save(cells, CORE / "clusters.parquet")
    return cells


def graph(core):
    ports = pd.read_parquet(WORK / "ports.parquet")
    routes = core.loc[
        core.origin_id.notna()
        & core.destination_id.notna()
        & core.origin_id.ne(core.destination_id),
        ["wreck_id", "origin_id", "destination_id", "lat", "lon", "year_sunk"],
    ].copy()
    used = set(routes.origin_id) | set(routes.destination_id)
    if ports.port_id.duplicated().any() or used - set(ports.port_id):
        raise ValueError("Broken port reference")
    for t, df in [("routes", routes), ("ports", ports)]:
        save(df, CORE / f"{t}.parquet")
        records(df, CORE / f"{t}.json")
    return routes


def build():
    linked = pd.read_parquet(WORK / "linked.parquet")
    fields = pd.read_parquet(WORK / "fields.parquet")
    d = linked.merge(fields, on="rid", how="left", validate="1:1")
    core = assemble(d)
    columns = [
        "wreck_id",
        "rid",
        "source",
        "source_id",
        "source_url",
        "license",
        "provider",
        "is_anchor",
        "status",
        "position_quality",
        "history_version",
        "text_withheld",
        "evidence",
        "crosscheck",
    ]
    save(d[columns], CORE / "observations.parquet")
    save(core, CORE / "globalwrecks.parquet")
    geo = gpd.GeoDataFrame(
        core, geometry=gpd.points_from_xy(core.lon, core.lat), crs=4326
    )
    save(geo, CORE / "globalwrecks.geo.parquet")
    model = core[core.kind.eq("hydrographic")][
        [
            "wreck_id",
            "source",
            "anchor",
            "name",
            "lat",
            "lon",
            "length_m",
            "depth_m",
            "year_sunk",
            "discovery_year",
            "sensor",
        ]
    ].rename(columns={"wreck_id": "cluster_id"})
    model["source_id"] = model.pop("anchor").str.split(":", n=1).str[1]
    # Count repeated hydrographic records at the selected chart anchor.
    # Never let a documentary-only record contribute an extra survey.
    row_kinds = d.regional_kind.fillna(pd.Series(evidence(d), index=d.index))
    hydro = d[row_kinds.eq("hydrographic")].groupby("wreck_id").source
    model["n_sources"] = model.cluster_id.map(hydro.nunique()).astype("int16")
    model["n_raw_hydro"] = model.cluster_id.map(hydro.size()).astype("int16")
    model["sources_csv"] = model.cluster_id.map(
        hydro.agg(lambda v: ",".join(sorted(set(v))))
    )
    # Editorial tier changes must never reorder the point process input.
    save(
        model.sort_values("cluster_id", kind="stable").reset_index(drop=True),
        WORK / "model_points.parquet",
    )
    obs = pd.read_parquet(WORK / "observations.parquet")
    # Retired chart entries can document a loss but cannot locate surviving remains.
    archive = obs[obs.exclusion.eq("no_position") & obs.source.isin(APPROVED)].copy()
    if not archive.license.eq(archive.source.map(APPROVED)).all():
        raise ValueError("Unknown archival license")
    save(
        archive[
            [
                "rid",
                "name",
                "ship_type",
                "year_sunk",
                "source",
                "source_id",
                "source_url",
                "license",
                "status",
                "loss_date",
            ]
        ].merge(
            fields[["rid", *FIELDS, "origin_id", "destination_id"]],
            on="rid",
            how="left",
            validate="1:1",
        ),
        SAT / "unlocated.parquet",
    )
    from pipeline import alaska

    save(alaska.table(obs, fields), SAT / "alaska_events.parquet")
    norway = obs.loc[
        obs.source.eq("external_no_ra_kulturminner")
        & obs.status.ne("FJE").fillna(False),
        ["rid", "name", "ship_type", "status", "source_url", "license", "license_url"],
    ].copy()
    if set(norway.license) != {"NLOD 1.0"}:
        raise ValueError("Norway rights drift")
    norway["credit"] = (
        "Riksantikvaren, Kulturminnesøk. Utvalg og bearbeiding av WreckAtlas, 2026."
    )
    save(norway, SAT / "norway_nlod.parquet")
    history = obs[
        obs.source.eq("UKHO")
        & obs.exclusion.eq("withdrawn_or_uncertain")
        & obs.name.notna()
        & obs.year_sunk.notna()
    ]
    history = history[
        [
            "rid",
            "name",
            "ship_type",
            "year_sunk",
            "loss_date",
            "flag",
            "status",
            "source_url",
            "license",
        ]
    ].merge(fields[["rid", *FIELDS]], on="rid", how="left", validate="1:1")
    save(history, SAT / "retired_ukho.parquet")
    wikidata(obs, core)
    mass(obs, fields)
    shom(obs, fields)
    routes = graph(core)
    cells = aggregates(core)
    print(
        pd.crosstab(core.kind, core.tier),
        len(routes),
        "routes",
        cells.cemetery.sum(),
        "groups",
        len(model),
        "model points",
    )
    print(core.basin.value_counts(dropna=False))
    print(core[FIELDS].count())


if __name__ == "__main__":
    build()
