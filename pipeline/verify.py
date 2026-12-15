"""Independently decode every vector tile and check joins, lineage and published coordinates."""

import gzip
import json
import subprocess
from collections import Counter

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
from mapbox_vector_tile.Mapbox.vector_tile_pb2 import tile
from pmtiles.reader import MmapSource, Reader, all_tiles

from pipeline.bundle import MANIFEST, inventory
from pipeline.check_ocean import check_assets, check_spatial
from pipeline.historic_ports import build as check_context
from pipeline.product import APPROVED, BUNDLES, CORE, OUT, WORK, approved
from pipeline.tiles import EXTENT, LAYERS, MAX_LAT, project


def verify_ports(core):
    from pipeline.extract import ports

    gaz, _, _ = ports()
    actual = pd.read_parquet(CORE / "ports.parquet")
    check(
        actual.port_id.is_unique and set(actual.port_id) == set(gaz.port_id),
        "Port inventory depends on linked records",
    )
    ref = gaz.set_index("port_id").loc[actual.port_id]
    pd.testing.assert_frame_equal(
        actual.set_index("port_id"), ref, check_dtype=False, check_exact=True
    )
    for slot in ["origin", "destination"]:
        check(set(core[slot + "_id"].dropna()) <= set(actual.port_id), "Orphan port")
    return len(actual)


def check(ok, label):
    if not ok:
        raise ValueError(label)


def verify_unlocated(orig):
    from pipeline.extract import FIELDS

    base = orig[orig.exclusion.eq("no_position") & orig.source.isin(APPROVED)]
    check(base.license.eq(base.source.map(APPROVED)).all(), "Unapproved archive")
    labels = [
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
    fields = pd.read_parquet(
        WORK / "fields.parquet", columns=["rid", *FIELDS, "origin_id", "destination_id"]
    )
    expected = base[labels].join(fields.set_index("rid"), how="left", validate="1:1")
    archive = pd.read_parquet(OUT / "satellites/unlocated.parquet").set_index("rid")
    pd.testing.assert_frame_equal(
        archive.sort_index(), expected.sort_index(), check_exact=True
    )
    ports = set(pd.read_parquet(CORE / "ports.parquet", columns=["port_id"]).port_id)
    for col in ["origin_id", "destination_id"]:
        check(set(archive[col].dropna()) <= ports, "Orphan archival port")


def verify_tiles(core, directory=CORE):
    c = pd.read_parquet(directory / "clusters.parquet")
    idx = core[core.lat.abs() <= MAX_LAT].set_index("wreck_id")
    c = c[c.lat.abs() <= MAX_LAT].set_index("h3")
    count = Counter()
    seen = set()
    ntiles = 0
    prev = -1
    with (directory / "wrecks.pmtiles").open("rb") as f:
        source = MmapSource(f)
        reader = Reader(source)
        meta = reader.metadata()
        check(
            {d["id"] for d in meta["vector_layers"]} == set(LAYERS),
            "PMTiles layer list",
        )
        for (z, x, y), data in all_tiles(source):
            ntiles += 1
            if z != prev:
                check(z == prev + 1, "Zoom gap")
                prev = z
                seen.clear()
                want = {}

                def expected(frame, key, attr):
                    xs, ys = project(frame.lat.to_numpy(), frame.lon.to_numpy(), z)
                    for k, a, b, v in zip(frame.index, xs, ys, frame[attr]):
                        want[(key, k)] = (a, b, v)

                if z >= 6:
                    for i in [1, 2, 3]:
                        expected(idx[idx.tier.eq(i)], f"tier{i}", "kind")
                else:
                    expected(c[c.resolution.eq([1, 1, 2, 3, 4, 5][z])], "clusters", "n")
                if z >= 4:
                    expected(c[c.cemetery], "cemeteries", "n")
                count["expected"] += len(want)
            t = tile.FromString(gzip.decompress(data))
            for layer in t.layers:
                check(
                    layer.extent == EXTENT
                    and list(layer.keys) == list(LAYERS[layer.name][2]),
                    "Layer metadata",
                )
                values = [
                    v.string_value if v.HasField("string_value") else v.uint_value
                    for v in layer.values
                ]
                for ft in layer.features:
                    check(
                        ft.type == 1
                        and len(ft.geometry) == 3
                        and ft.geometry[0] == 9
                        and len(ft.tags) == 4
                        and ft.tags[0] == 0
                        and ft.tags[2] == 1,
                        "MVT geometry or fields",
                    )
                    key = (layer.name, values[ft.tags[1]])
                    check(
                        key not in seen and key in want,
                        "Unapproved or duplicate feature",
                    )
                    seen.add(key)
                    a, b, v = want[key]
                    check(
                        (a // EXTENT, b // EXTENT) == (x, y)
                        and ft.geometry[1] == 2 * (a % EXTENT)
                        and ft.geometry[2] == 2 * (b % EXTENT)
                        and values[ft.tags[3]] == v,
                        "Projection or attribute mismatch",
                    )
                    count["actual"] += 1
    check(prev == 12 and count["actual"] == count["expected"], "Incomplete pyramid")
    return ntiles, count["actual"]


def verify():
    from pipeline.reference import verify as verify_reference

    check(
        not subprocess.check_output(
            [
                "git",
                "ls-files",
                "data/restricted",
                "data/raw",
                "data/processed",
                "data/interim",
            ]
        ),
        "Tracked data",
    )
    for p in [
        "data/restricted/test",
        "data/raw/test",
        "data/interim/test",
        "data/processed/test",
    ]:
        check(
            subprocess.run(["git", "check-ignore", "-q", p]).returncode == 0,
            "Git exposure",
        )
    inv = json.loads(MANIFEST.read_bytes())
    check(inv == inventory(), "Manifest differs from assets")
    check_assets(inv["files"])
    check_context(verify=True)
    observed = check_spatial(inv["files"])
    verify_reference()
    d = pd.read_parquet(WORK / "linked.parquet")
    approved(d)
    obs = pd.read_parquet(CORE / "observations.parquet")
    core = pd.read_parquet(CORE / "globalwrecks.parquet")
    orig = pd.read_parquet(WORK / "observations.parquet").set_index("rid")
    verify_unlocated(orig)
    from pipeline import alaska, documentary

    documentary.evaluate(verify=True)

    alaska_events = pd.read_parquet(OUT / "satellites/alaska_events.parquet")
    pd.testing.assert_frame_equal(
        alaska_events,
        alaska.table(orig.reset_index(), pd.read_parquet(WORK / "fields.parquet")),
        check_exact=True,
    )
    check(set(alaska_events.rid).isdisjoint(obs.rid), "Casualty promoted to wreck")
    check(
        not set(alaska_events)
        & {
            "lat",
            "lon",
            "geometry",
            "wreck_id",
            "loss_date",
            "year_sunk",
            "ppw_risk_proxy",
            "place",
            "narrative",
        },
        "Casualty schema",
    )
    ports = set(pd.read_parquet(CORE / "ports.parquet", columns=["port_id"]).port_id)
    for col in ["origin_id", "destination_id"]:
        check(set(alaska_events[col].dropna()) <= ports, "Orphan Alaska port")
    check(
        set(obs.rid) == set(orig[orig.exclusion.isna()].index) == set(d.rid)
        and obs.rid.is_unique,
        "Membership drift",
    )
    check(
        core.wreck_id.is_unique and set(core.wreck_id) == set(obs.wreck_id),
        "Entity count",
    )
    check(
        np.array_equal(
            core[["lat", "lon"]].to_numpy(),
            orig.loc[core.anchor, ["lat", "lon"]].to_numpy(),
        ),
        "Non-catalogue coordinates",
    )
    allowed = obs.set_index("rid").wreck_id.to_dict()
    bases = {group[0] for group in BUNDLES}
    for w, a, raw in core[["wreck_id", "anchor", "lineage"]].itertuples(
        index=False, name=None
    ):
        m = json.loads(raw)
        check(
            set(m) <= bases
            and allowed[a] == w
            and all(allowed[k] == w for k in m.values()),
            "Lineage crossed entity boundary",
        )
    geo = gpd.read_parquet(CORE / "globalwrecks.geo.parquet")
    check(
        geo.crs.to_epsg() == 4326
        and np.array_equal(geo.geometry.x, core.lon)
        and np.array_equal(geo.geometry.y, core.lat)
        and geo.wreck_id.equals(core.wreck_id),
        "GeoParquet mismatch",
    )
    with duckdb.connect(str(CORE / "globalwrecks.duckdb"), read_only=True) as con:
        for root in [CORE, OUT / "abyss"]:
            for p in root.glob("*.parquet"):
                if p.name.endswith(".geo.parquet"):
                    continue
                check(
                    con.execute(f'SELECT count(*) FROM "{p.stem}"').fetchone()[0]
                    == inv["files"][str(p.relative_to(OUT))]["rows"],
                    "DuckDB row count",
                )
                # Combined with equal cardinality this checks both directions,
                # including nulls and multiplicity. No row content leaves DuckDB.
                mismatches = con.execute(
                    f'SELECT count(*) FROM (SELECT * FROM "{p.stem}" EXCEPT ALL SELECT * FROM read_parquet(?))',
                    [str(p)],
                ).fetchone()[0]
                check(mismatches == 0, "DuckDB content drift")
        n = con.execute(
            "SELECT count(*) FROM routes JOIN globalwrecks USING(wreck_id) JOIN ports a ON a.port_id=routes.origin_id JOIN ports b ON b.port_id=routes.destination_id WHERE a.port_id<>b.port_id"
        ).fetchone()[0]
        check(
            n
            == len(json.loads((CORE / "routes.json").read_bytes()))
            == con.execute("SELECT count(*) FROM routes").fetchone()[0],
            "Orphan route",
        )
        check(
            con.execute("SELECT count(*) FROM duckdb_indexes()").fetchone()[0] >= 12,
            "Missing indexes",
        )
    col = pd.read_parquet(OUT / "abyss/column.parquet")
    check(
        np.array_equal(col.depth_m, np.arange(6896))
        and col.pressure_abs_pa.is_monotonic_increasing,
        "Column",
    )
    port_count = verify_ports(core)
    z, features = verify_tiles(core)
    return dict(
        entities=len(core),
        observed_in_ocean=observed,
        observations=len(obs),
        routes=n,
        ports=port_count,
        tiles=z,
        features=features,
    )


if __name__ == "__main__":
    print(verify())
