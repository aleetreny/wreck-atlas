"""Build a fresh offline release. Never deploy, use corrected positions, or scan raw folders."""

import argparse
import json
from pathlib import Path
import shutil

import duckdb
import geopandas as gpd
import h3
import numpy as np
import pandas as pd
from pyproj import Geod

from pipeline import abyss, schema, tiles
from pipeline.acquire import sha, atomic
from pipeline.product import save, records
from pipeline.cloud.language import ROOT
from pipeline.phase1b import catalogue
from pipeline.phase1b.entities import LINKED
from pipeline.phase1b.fields import FIELDS, METRICS
from pipeline.phase1b.gallery import WORK, ASSETS, V1, json_bytes

OCEAN = ROOT.parent / "ocean_v2/export"
DEPLOY = Path("data/processed")
VIEWS = ("unified", "core")
SUPPLEMENTS = [
    "context_by_sa/ports.geo.parquet",
    "context_by_sa/routes.geo.parquet",
    *[
        "satellites/documents_" + tag + ".parquet"
        for tag in ["by3", "by4", "cc0", "ogl_ca", "pd_us"]
    ],
]
TABLES = (
    "globalwrecks",
    "observations",
    "routes",
    "ports",
    "gallery",
    "media",
    "clusters",
    "coverage",
)
FILES = {
    *(i + ".parquet" for i in TABLES),
    "globalwrecks.geo.parquet",
    "globalwrecks.duckdb",
    "routes.json",
    "ports.json",
    "gallery.json",
    "wrecks.pmtiles",
    "credits.json",
    "summary.json",
}


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def copy(src, target, digest):
    check(
        src.resolve() == src.absolute() and src.is_file() and not target.exists(),
        "Invalid origin or reused path",
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, target)
    check(sha(target) == digest, "Copy digest")


def ocean(stage, trial=False):
    manifest = OCEAN / "ocean/MANIFEST.json"
    m = json.loads(manifest.read_bytes())
    if not trial:
        check(
            m["input_mode"] == "phase1b" and m["ocean_backend_ready"],
            "Spatial analysis is not final",
        )
        for p in (LINKED, FIELDS):
            check(m["inputs_sha256"][str(p)] == sha(p), "Stale spatial data")
    # Inputs may be absolute on the training host. Keep the digests and use
    # portable keys throughout the distributable manifest.
    inputs = {}
    for name, digest in m["inputs_sha256"].items():
        relative = Path(name).resolve().relative_to(Path.cwd().resolve())
        check("restricted" not in relative.parts, "Unexpected training source")
        check(inputs.setdefault(str(relative), digest) == digest, "Input collision")
    m["inputs_sha256"] = inputs
    atomic(stage / "analysis/ocean/MANIFEST.json", json_bytes(m))
    for name, meta in m["files"].items():
        check(
            name.startswith(("core/", "ocean/")) and ".." not in Path(name).parts,
            "Unknown spatial output",
        )
        copy(OCEAN / name, stage / "analysis" / name, meta["sha256"])


def supplemental(stage):
    previous = json.loads((V1 / "manifest.json").read_bytes())
    for name in SUPPLEMENTS:
        copy(V1 / name, stage / name, previous["files"][name]["sha256"])
    alaska = pd.read_parquet(V1 / "satellites/alaska_events.parquet")
    # Preserve only bibliographic attributes from the old register, never 4B extractions.
    save(
        alaska[
            [
                "rid",
                "source_id",
                "source",
                "license",
                "source_url",
                "page",
                "end_page",
                "row_on_page",
                "event_year",
                "date_as_reported",
                "recovery_mentioned",
            ]
        ],
        stage / "satellites/alaska_events.parquet",
    )


def geo(frame, directory):
    located = frame[frame.lat.notna()].copy()
    g = gpd.GeoDataFrame(
        located, geometry=gpd.points_from_xy(located.lon, located.lat), crs="EPSG:4326"
    )
    g.to_parquet(
        directory / "globalwrecks.geo.parquet",
        index=False,
        compression="zstd",
        schema_version="1.0.0",
        row_group_size=16384,
    )


def clusters(c):
    obs = c[(c.record_kind == "wreck_site") & c.has_exact_coords].copy()
    obs["distinct_location"] = ~obs.duplicated(["lat", "lon"])
    grids = []
    for r in range(1, 6):
        indices = obs.h3_5.map(lambda s, level=r: h3.cell_to_parent(s, level))
        v = (
            obs.groupby(indices)
            .agg(
                n=("wreck_id", "size"),
                positions=("distinct_location", "sum"),
                named=("name", "count"),
                first_year=("year_for_filter", "min"),
                last_year=("year_for_filter", "max"),
            )
            .rename_axis("h3")
            .reset_index()
        )
        v["resolution"] = r
        v["lat"], v["lon"] = zip(*map(h3.cell_to_latlng, v.h3), strict=True)
        v["area_km2"] = v.h3.map(lambda s: h3.cell_area(s, "km^2"))
        grids.append(v)
    g = pd.concat(grids, ignore_index=True)
    g["density_km2"] = g.n / g.area_km2
    g["cemetery"] = g.resolution.eq(5) & g.positions.ge(10)
    return g


def graph(c, ports):
    r = c.loc[
        c.has_complete_route,
        [
            "wreck_id",
            "origin_id",
            "destination_id",
            "lat",
            "lon",
            "year_sunk",
            "year_for_filter",
            "record_kind",
            "coord_precision",
            "has_exact_coords",
            "license_status",
            "core_strict_open",
            "tier",
            "origin_method",
            "destination_method",
            "origin_confidence",
            "destination_confidence",
        ],
    ].copy()
    lookup = ports.set_index("port_id")
    check(lookup.index.is_unique and lookup.index.notna().all(), "Duplicate port key")
    for part in ["origin", "destination"]:
        ids = r[part + "_id"]
        x, y = (ids.map(lookup[k]) for k in ("lon", "lat"))
        _, _, dist = Geod(ellps="WGS84").inv(
            x.to_numpy(), y.to_numpy(), r.lon.to_numpy(), r.lat.to_numpy()
        )
        check(np.isfinite(dist).all(), "Orphan route")
        r[part + "_km"] = (dist / 1000).round(2)
    return r


def coverage(c):
    table = []
    sample = c.copy()
    sample["historical_century"] = sample.century.astype("string").fillna("unknown")
    for dim in ("region", "historical_century", "record_kind", "tier", "source"):
        for label, d in sample.groupby(dim, sort=True):
            row = dict(dimension=dim, label=str(label), records=len(d))
            for field in (
                "name",
                "lat",
                "year_sunk",
                "year_for_filter",
                "length_m",
                "depth_m",
                "vessel_type",
                "year_built",
                "cause_primary",
                "origin_id",
                "destination_id",
                "lives_lost",
                "ppw_risk_proxy",
                "shipyard",
                "propulsion_type",
                "cargo_category",
            ):
                row[field] = int(d[field].notna().sum())
            for field in catalogue.FACETS:
                row[field] = int(d[field].sum())
            table.append(row)
    return pd.DataFrame(table)


def credits(rows):
    old = json.loads((V1 / "core/credits.json").read_bytes())["sources"]
    sources = {}
    for source, sub in rows.groupby("source"):
        r = sub.iloc[0]
        item = dict(
            old.get(
                source,
                dict(
                    credit=r.attribution,
                    license=r.license,
                    terms=None if pd.isna(r.license_url) else r.license_url,
                    source=r.source_url,
                ),
            )
        )
        item.update(
            status=sorted(sub.license_status.unique()),
            records=len(sub),
            license_raw=sorted(sub.license_raw.unique()),
        )
        variants = []
        for (lic, terms), group in sub.groupby(
            ["license", "license_url"], dropna=False
        ):
            variants.append(
                dict(
                    license=lic,
                    terms=None if pd.isna(terms) else terms,
                    records=len(group),
                    credit=sorted(group.attribution.unique()),
                )
            )
        item["variants"] = variants
        if len(variants) > 1:
            item["license"] = "multiple"
            item["terms"] = None
            item["credit"] = "Use the attribution and licence of each observation."
        sources[source] = item
    return dict(
        sources=sources,
        notice="Retain record-level and survey credit. Not for navigation. Third-party media linked only. Verify downstream rights independently.",
        ports="NGA World Port Index and GeoNames (CC BY 4.0). Normalized names and historical aliases.",
        basins="NOAA World Ocean Atlas 2023 and Natural Earth. Regional attribution only.",
    )


def database(directory):
    db = directory / "globalwrecks.duckdb"
    check(not db.exists(), "Require a clean build directory")
    with duckdb.connect(
        str(db), config={"threads": 3, "storage_compatibility_version": "v1.2.0"}
    ) as con:
        tables = {k: directory / (k + ".parquet") for k in TABLES}
        for t in ["column", "models"]:
            tables[t] = directory.parent / "abyss" / (t + ".parquet")
        if directory.name == "unified":
            for t in [
                "observed_reference_r4",
                "ocean_r2",
                "ocean_r3",
                "ocean_r4",
                "ocean_r5",
            ]:
                tables[t] = directory.parent / "analysis" / "core" / (t + ".parquet")
        for t, path in tables.items():
            con.execute(
                f'CREATE TABLE "{t}" AS SELECT * FROM read_parquet(?)', [str(path)]
            )
        unique = dict(
            globalwrecks="wreck_id",
            observations="rid",
            routes="wreck_id",
            ports="port_id",
            gallery="rid",
            clusters="h3",
            column="depth_m",
            models="id",
        )
        for k in tables:
            if k.startswith(("ocean_", "observed_reference")):
                unique[k] = "h3"
        for table, col in unique.items():
            con.execute(f'CREATE UNIQUE INDEX {table}_id ON "{table}" ({col})')
        for table, cols in {
            "globalwrecks": ["h3_5", "name", "year_for_filter"],
            "observations": ["wreck_id"],
            "gallery": ["wreck_id"],
            "routes": ["origin_id", "destination_id"],
            "media": ["wreck_id"],
        }.items():
            for col in cols:
                con.execute(f'CREATE INDEX {table}_{col} ON "{table}" ({col})')
        con.execute("CHECKPOINT")


def view(stage, name, c, d, g, media, ports):
    folder = stage / name
    folder.mkdir()
    routes = graph(c, ports)
    counts = clusters(c)
    for tag, data in zip(
        TABLES, [c, d, routes, ports, g, media, counts, coverage(c)], strict=True
    ):
        save(data, folder / (tag + ".parquet"))
        if tag in ("gallery", "ports", "routes"):
            records(data, folder / (tag + ".json"))
    if name == "unified":
        for row in g.itertuples():
            for field in ASSETS:
                path = Path(getattr(row, field))
                check(
                    not path.is_absolute() and ".." not in path.parts,
                    "Unexpected gallery path",
                )
                copy(
                    WORK / path,
                    stage / "gallery" / path,
                    getattr(row, field + "_sha256"),
                )
    geo(c, folder)
    atomic(folder / "credits.json", json_bytes(credits(d)))
    tiles.build(folder, "GlobalWrecks-" + name.title())
    database(folder)
    report = dict(
        observations=len(d),
        entities=len(c),
        geocoded=int(c.lat.notna().sum()),
        sources=int(d.source.nunique()),
        sites=int(c.record_kind.eq("wreck_site").sum()),
        tiers=c.tier.value_counts().to_dict(),
        record_kinds=c.record_kind.value_counts().to_dict(),
        facets={k: int(c[k].sum()) for k in catalogue.FACETS},
        routes=len(routes),
        ports=len(ports),
        vignettes=len(g),
        multibeam=int(g.is_multibeam.sum()),
        supported=int((g.is_multibeam & ~g.partial_coverage).sum()),
        exact_routes=int(
            (routes.has_exact_coords & routes.record_kind.eq("wreck_site")).sum()
        ),
        routes_by_kind=routes.record_kind.value_counts().to_dict(),
        routes_by_precision=routes.coord_precision.value_counts().to_dict(),
        cemeteries=int(counts.cemetery.sum()),
        dated_conflicts=int((c.year_disagreement | c.year_outside_interval).sum()),
    )
    atomic(folder / "summary.json", json_bytes(report))
    print(name, report, flush=True)


def allowed(root):
    paths = {scope + "/" + name for scope in VIEWS for name in FILES}
    paths.update(
        "abyss/" + s
        for s in [
            "models.json",
            "models.parquet",
            "column.json",
            "column.parquet",
            "ships.json",
        ]
    )
    paths.update(SUPPLEMENTS)
    paths.update(["satellites/alaska_events.parquet", "analysis/ocean/MANIFEST.json"])
    paths.update(
        "analysis/" + k
        for k in json.loads((root / "analysis/ocean/MANIFEST.json").read_bytes())[
            "files"
        ]
    )
    gallery = pd.read_parquet(root / "unified/gallery.parquet")
    paths.update("gallery/" + path for col in ASSETS for path in gallery[col])
    return paths


def checksums(root, files):
    hashes = {name: entry["sha256"] for name, entry in files.items()}
    hashes["manifest.json"] = sha(root / "manifest.json")
    return "".join(f"{hashes[k]}  {k}\n" for k in sorted(hashes)).encode()


def inventory(root):
    actual = {str(p.relative_to(root)) for p in root.rglob("*") if not p.is_dir()}
    expected = allowed(root)
    sealed = (root / "manifest.json").exists()
    indexes = {"manifest.json", "SHA256SUMS"} if sealed else set()
    check(expected | indexes == actual, "Unmanaged file or missing artifact")
    check(not any(p.is_symlink() for p in root.rglob("*")), "Link in package")
    files = {}
    for name in sorted(expected):
        f = root / name
        check(
            f.absolute() == f.resolve() and f.stat().st_size > 0 and not f.is_symlink(),
            "Invalid published object",
        )
        entry = dict(sha256=sha(f), bytes=f.stat().st_size)
        if name.endswith(".parquet"):
            entry.update(schema.describe(f))
        files[name] = entry
    if sealed:
        check(
            (root / "SHA256SUMS").read_bytes() == checksums(root, files),
            "Checksum list does not match the payload",
        )
    return dict(
        schema="wreck-atlas/1b.1",
        navigation=False,
        public_release_approved=False,
        files=files,
    )


def build(stage, trial=False):
    check(
        not stage.exists() and stage.parent.resolve() == ROOT.resolve(),
        "Use an unused local staging root",
    )
    check(shutil.disk_usage(".").free >= 36 * 1024**3, "Disk headroom")
    stage.mkdir()
    ocean(stage, trial)
    supplemental(stage)
    abyss.build(stage / "abyss")
    if not trial:
        inputs = json.loads((METRICS / "linkage.json").read_bytes())
        check(
            sha(LINKED) == inputs["linked"] and sha(FIELDS) == inputs["fields"],
            "Unverified model data",
        )
        merged = catalogue.join(pd.read_parquet(LINKED), pd.read_parquet(FIELDS))
        ports = pd.read_parquet(ROOT / "ports.parquet")
    for scope in VIEWS:
        if trial:
            test = Path("_local/phase1b")
            portfile = test / "dry-ports.parquet"
            args = [
                pd.read_parquet(test / "trial" / scope / (s + ".parquet"))
                for s in ["globalwrecks", "observations", "gallery", "media"]
            ]
            ports = pd.read_parquet(portfile)
            c = args[0]
            c["year_for_filter"] = c.year_sunk.mask(
                c.year_outside_interval | c.year_disagreement
            ).astype("Int32")
        else:
            args = catalogue.assemble(merged, scope)
        view(stage, scope, *args, ports)
        del args
    manifest = inventory(stage)
    manifest["trial"] = trial
    atomic(stage / "manifest.json", json_bytes(manifest))
    atomic(stage / "SHA256SUMS", checksums(stage, manifest["files"]))
    print("manifest", len(manifest["files"]), sha(stage / "manifest.json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder")
    p.add_argument("--trial", action="store_true")
    a = p.parse_args()
    build(ROOT / a.folder, a.trial)
