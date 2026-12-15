"""Decode distributed coordinates by key, independently of byte-pattern detection."""

import json

import h3
import numpy as np
import pandas as pd

from pipeline.acquire import sha
from pipeline.cloud.language import ROOT
from pipeline.phase1b.fields import METRICS


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def unique(obj):
    if len(dict(obj)) != len(obj):
        raise ValueError("Duplicate field in JSON")
    return dict(obj)


def json_records(path, reference):
    # Compare the complete parsed structures, including nulls, keys and field order per record.
    raw = json.loads(path.read_bytes(), object_pairs_hook=unique)
    canonical = json.loads(
        reference.to_json(orient="records", force_ascii=False, double_precision=8)
    )
    require(raw == canonical, "JSON differs from source table")
    return len(raw)


def xy(frame, reference, key):
    require(frame[key].is_unique and reference[key].is_unique, "Repeated location key")
    order = frame[key]
    base = reference.set_index(key)
    require(order.isin(base.index).all(), "Foreign location key")
    for col in ("lon", "lat"):
        require(
            np.array_equal(
                frame[col].to_numpy(dtype=float),
                base.loc[order, col].to_numpy(dtype=float),
                equal_nan=True,
            ),
            "Location mismatch",
        )


def check(db, path, entities, gallery, trial):
    routes, ports, clusters = [
        pd.read_parquet(path / (k + ".parquet"))
        for k in ("routes", "ports", "clusters")
    ]
    xy(routes, entities, "wreck_id")
    if not trial:
        portfile = ROOT / "ports.parquet"
        require(
            sha(portfile)
            == json.loads((METRICS / "language.json").read_bytes())["ports"],
            "Port registry hash",
        )
        base = pd.read_parquet(portfile)
        require(len(base) == len(ports), "Port count")
        xy(ports, base, "port_id")
        require(
            not (
                entities.has_exact_coords & entities.coord_precision.ne("exact")
            ).any(),
            "Polygon labelled exact",
        )
        require(
            not (entities.discovery_year < entities.year_for_filter).any(),
            "Temporal reversal",
        )
        require(
            not entities.loc[entities.year_for_filter.isna(), "century"].notna().any(),
            "Century without supported date",
        )
        require(
            not clusters.loc[clusters.cemetery, "positions"].lt(10).any(),
            "Shared location inflates cluster",
        )
    centres = np.array(list(map(h3.cell_to_latlng, clusters.h3)))
    require(
        np.allclose(centres, clusters[["lat", "lon"]].to_numpy(), rtol=0, atol=1e-12),
        "H3 centre mismatch",
    )
    if not trial:
        idx = entities[
            entities.has_exact_coords & entities.record_kind.eq("wreck_site")
        ]
        require(
            all(
                cell == h3.latlng_to_cell(lat, lon, 5)
                for lat, lon, cell in zip(idx.lat, idx.lon, idx.h3_5, strict=True)
            ),
            "Foreign H3 index",
        )
        for level, group in clusters.groupby("resolution"):
            ids = idx.h3_5.map(lambda s, r=int(level): h3.cell_to_parent(s, r))
            n = ids.value_counts()
            locations = ids[~idx.duplicated(["lat", "lon"])].value_counts()
            require(
                len(n) == len(group)
                and group.h3.map(n).eq(group.n).all()
                and group.h3.map(locations).eq(group.positions).all(),
                "H3 membership mismatch",
            )
    for name, reference in (("ports", ports), ("routes", routes), ("gallery", gallery)):
        json_records(path / (name + ".json"), reference)
    for table, k in [
        ("observations", "rid"),
        ("globalwrecks", "wreck_id"),
        ("ports", "port_id"),
        ("routes", "wreck_id"),
        ("clusters", "h3"),
    ]:
        bad = db.execute(
            f"""SELECT count(*) FROM "{table}" t FULL OUTER JOIN read_parquet(?) p USING("{k}")
        WHERE t."{k}" IS NULL OR p."{k}" IS NULL OR t.lat IS DISTINCT FROM p.lat OR t.lon IS DISTINCT FROM p.lon""",
            [str(path / (table + ".parquet"))],
        ).fetchone()[0]
        require(not bad, "DuckDB coordinate mismatch")
    return dict(
        route_centres=len(routes),
        ports=len(ports),
        cell_centres=len(clusters),
        duckdb_tables=5,
        complete_json_matches=3,
        reference="observation + port registry + H3",
    )
