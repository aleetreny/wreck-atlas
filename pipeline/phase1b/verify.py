"""Independent decoding of static products and cross-checks against observation keys."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
from PIL import Image
import rasterio as rio

from pipeline.acquire import sha, atomic
from pipeline.verify import verify_tiles
from pipeline.phase1b import catalogue, package, lineage
from pipeline.phase1b.gallery import (
    ASSETS,
    validate,
    surface,
    legacy,
    cloud,
    best,
    relief,
)
from pipeline.phase1b.measurements import observations, repeats
from pipeline.phase1b.queues import OBS
from pipeline.phase1b.package import check, DEPLOY, METRICS


def verify_credits(path, rows):
    """A provider can distribute different releases under different terms."""
    sources = json.loads((path / "credits.json").read_bytes())["sources"]
    check(set(sources) == set(rows.source), "Missing credit")
    variants = 0
    for key, group in rows.groupby("source"):
        item = sources[key]
        expected = {}
        for (lic, url), part in group.groupby(["license", "license_url"], dropna=False):
            expected[lic, None if pd.isna(url) else url] = (
                len(part),
                sorted(set(part.attribution)),
            )
        actual = {
            (v["license"], v["terms"]): (v["records"], v["credit"])
            for v in item["variants"]
        }
        check(
            len(expected) == len(item["variants"])
            and expected == actual
            and item["records"] == len(group)
            and item["status"] == sorted(set(group.license_status))
            and item["license_raw"] == sorted(set(group.license_raw))
            and item["license"]
            == ("multiple" if len(expected) > 1 else group.license.iloc[0]),
            "Inconsistent licensing variants",
        )
        variants += len(expected)
    return variants


def bag_crs_error(original, encoded, transform, shape, output=None):
    """Check bound BAG WKT against the delivered grid at every pixel and corner."""
    from pyproj import CRS, Geod, Transformer

    before, after = CRS.from_user_input(original), CRS.from_user_input(encoded)
    variants = {
        "UTM-16N-Nad83": 26916,
        "UTM-18N-Nad83": 26918,
        "UTM-19N-Nad83": 26919,
        "UTM-17N": 32617,
    }
    check(
        before.is_bound
        and before.target_crs.to_epsg() == 4326
        and after.to_epsg() is not None
        and (before.source_crs.to_epsg() or variants.get(before.source_crs.name))
        == after.to_epsg(),
        "Unknown source or exported BAG CRS",
    )
    h, w = shape
    y, x = np.indices(shape, dtype=float)
    pixels = (
        np.r_[x.ravel() + 0.5, 0, w, w, 0],
        np.r_[y.ravel() + 0.5, 0, 0, h, h],
    )

    def position(crs, grid):
        projection = Transformer.from_crs(
            crs, 4326, always_xy=True, allow_ballpark=False
        )
        return projection.transform(*(grid @ pixels), errcheck=True)

    _, _, distance = Geod(ellps="WGS84").inv(
        *position(before, transform),
        *position(after, output if output is not None else transform),
    )
    error = float(np.max(distance))
    check(error < 0.001, "Georeferencing differs by at least a millimetre")
    return error


def verify_gallery(root, trial):
    idx = pd.read_parquet(root / "unified/gallery.parquet")
    d = (pd.read_parquet(OBS) if trial else observations()).set_index("rid")
    stages = ("blue",) if trial else ("blue", "bag", "survey", "extra")
    origins = best([*legacy(), *cloud(stages)])
    check(idx.rid.is_unique and set(idx.rid) == set(origins), "Omitted assets")
    check(
        len(idx) * len(ASSETS)
        == sum(f.is_file() for f in (root / "gallery").rglob("*")),
        "Dangling gallery files",
    )
    tolerance = 0.0
    bag_offsets, changes = [], []
    for r in idx.itertuples():
        obs = d.loc[r.rid]
        check(
            r.chart_context_only and obs.record_kind == "wreck_site",
            "Uncharted gallery centre",
        )
        files = {k: root / "gallery" / getattr(r, k) for k in ASSETS}
        for k, f in files.items():
            check(sha(f) == getattr(r, k + "_sha256"), "Media checksum")
        profile = json.loads(files["profile"].read_bytes())
        with rio.open(files["cog"]) as src:
            check(
                src.count == 1
                and src.tags(ns="IMAGE_STRUCTURE").get("LAYOUT") == "COG",
                "Invalid COG",
            )
            z = src.read(1)
            original = origins[r.rid]
            check(
                r.source_kind == original["source_kind"]
                and r.is_multibeam == (r.source_kind == "multibeam")
                and r.url == original["url"]
                and r.credit == original["credit"]
                and r.raster_sha256 == original["sha"]
                and r.product == original["product"]
                and r.dx_m == original["dx"]
                and r.dy_m == original["dy"]
                and r.coverage == original["coverage"]
                and r.partial_coverage == (r.coverage < 0.5)
                and r.has_exact_coords == obs.has_exact_coords
                and r.coord_precision == obs.coord_precision,
                "Mismatched gallery metadata",
            )
            a, tr, crs = surface(original)
            check(np.array_equal(z, a, equal_nan=True), "Altered source elevations")
            if r.product == "BAG" and str(crs).startswith("BOUNDCRS["):
                check(
                    profile["source_grid"] == dict(wkt=str(crs), affine=list(tr)[:6])
                    and (
                        src.transform.a,
                        src.transform.b,
                        src.transform.d,
                        src.transform.e,
                    )
                    == (tr.a, tr.b, tr.d, tr.e),
                    "Source grid missing or sampling changed",
                )
                if src.transform != tr:
                    changes.append(
                        np.hypot(src.transform.c - tr.c, src.transform.f - tr.f)
                    )
                bag_offsets.append(
                    bag_crs_error(crs, src.crs, tr, z.shape, src.transform)
                )
            else:
                check(src.transform == tr and src.crs == crs, "Grid mismatch")
            validate(z, src.transform, src.crs, obs, original)
        with Image.open(files["png"]) as img:
            check(img.mode == "RGBA" and img.format == "PNG", "Invalid relief")
            img.verify()
        expected, residual = relief(z, r.dx_m, r.dy_m)
        with Image.open(files["png"]) as img:
            check(
                np.array_equal(np.asarray(img), np.asarray(expected)),
                "Relief image differs from measured elevation",
            )
        for k, v, delta in [
            ("west_east", z[len(z) // 2], r.dx_m),
            ("north_south", z[:, z.shape[1] // 2], r.dy_m),
        ]:
            line = profile[k]
            check(abs(line["step_m"] - delta) < 1.0e-7, "Profile spacing")
            check(
                np.allclose(
                    np.asarray(line["elevation_m"], dtype="f8"),
                    v,
                    equal_nan=True,
                    atol=0.00051,
                    rtol=0,
                ),
                "Profile values",
            )
            rel = (
                residual[len(z) // 2]
                if k == "west_east"
                else residual[:, z.shape[1] // 2]
            )
            check(
                np.allclose(
                    np.asarray(line["relative_m"], dtype="f8"),
                    np.where(np.isfinite(v), rel, np.nan),
                    equal_nan=True,
                    atol=0.00051,
                    rtol=0,
                ),
                "Relative profile values",
            )
        m = profile["mesh"]
        raw = np.fromfile(files["mesh"], dtype="<i2").reshape(m["rows"], m["cols"])
        ok = raw != m["nodata"]
        check(np.array_equal(ok, np.isfinite(z)), "Invented mesh surface")
        error = np.max(
            np.abs(z[ok] - (raw[ok].astype("f8") * m["scale_m"] + m["offset_m"]))
        )
        check(error <= m["scale_m"] * 0.50001, "Mesh error")
        tolerance = max(tolerance, float(error))
    return dict(
        assets=len(idx),
        distinct_cogs=idx.cog_sha256.nunique(),
        supported_entities=idx.loc[~idx.partial_coverage, "wreck_id"].nunique(),
        supported_exact_multibeam_entities=idx.loc[
            ~idx.partial_coverage & idx.is_multibeam & idx.has_exact_coords, "wreck_id"
        ].nunique(),
        supported_multibeam_entities=idx.loc[
            ~idx.partial_coverage & idx.is_multibeam, "wreck_id"
        ].nunique(),
        mesh_max_error_m=tolerance,
        bag_crs_reencoded=len(bag_offsets),
        bag_grid_adjustments=len(changes),
        bag_max_grid_shift_m=float(max(changes, default=0.0)),
        bag_crs_max_displacement_m=max(bag_offsets, default=0.0),
        neutral_centres=True,
        products=idx["product"].value_counts().to_dict(),
        sensors=idx["source_kind"].value_counts().to_dict(),
        sources=idx.source.value_counts().to_dict(),
        partial=int(idx.partial_coverage.sum()),
        distinct_entities=idx.wreck_id.nunique(),
        distinct_multibeam=idx.loc[idx.is_multibeam, "wreck_id"].nunique(),
    )


def match_tables(db, root, view):
    files = {t: root / view / (t + ".parquet") for t in package.TABLES}
    for t in ("column", "models"):
        files[t] = root / "abyss" / (t + ".parquet")
    if view == "unified":
        for t in ["observed_reference_r4", *[f"ocean_r{i}" for i in range(2, 6)]]:
            files[t] = root / "analysis/core" / (t + ".parquet")
    db.execute("SET threads=2")
    check(
        {row[0] for row in db.execute("SHOW TABLES").fetchall()} == set(files),
        "Table allowlist",
    )
    for name, file in files.items():
        query = f'SELECT * FROM "{name}"'
        raw = "SELECT * FROM read_parquet(?)"
        check(
            db.execute("DESCRIBE " + query).fetchall()
            == db.execute("DESCRIBE " + raw, [str(file)]).fetchall(),
            "DuckDB schema " + name,
        )
        # Matching cardinality plus multiset containment covers nulls and duplicates.
        check(
            db.execute(f'SELECT count(*) FROM "{name}"').fetchone()
            == db.execute(
                "SELECT count(*) FROM read_parquet(?)", [str(file)]
            ).fetchone()
            and db.execute(
                f"SELECT count(*) FROM ({query} EXCEPT ALL {raw})", [str(file)]
            ).fetchone()[0]
            == 0,
            "DuckDB data " + name,
        )
    return len(files)


def verify_view(root, view, original, trial):
    path = root / view
    s = json.loads((path / "summary.json").read_bytes())
    c = pd.read_parquet(path / "globalwrecks.parquet")
    d = pd.read_parquet(path / "observations.parquet")
    g = pd.read_parquet(path / "gallery.parquet")
    a = original[original.core_strict_open] if view == "core" else original
    check(
        set(d.rid) == set(a.rid) and len(d) == len(a) == s["observations"],
        "Observation set mismatch",
    )
    check(
        set(c.wreck_id) == set(d.wreck_id)
        and c.wreck_id.is_unique
        and len(c) == s["entities"],
        "Missing entities",
    )
    fixed = [
        "source",
        "source_id",
        "lat",
        "lon",
        "record_kind",
        "source_url",
        "core_strict_open",
        "attribution",
        "license_raw",
        "license_status",
        "coord_precision",
        "has_exact_coords",
    ]
    lookup = a.set_index("rid")
    actual = d.set_index("rid")
    for k in fixed:
        a1 = lookup[k].reindex(actual.index)
        check(a1.equals(actual[k]), f"Modified observation attribute {k}")
    if not trial:
        for k in ("license", "license_url"):
            check(lookup[k].reindex(actual.index).equals(actual[k]), "Changed licence")
        pairs = repeats(a)
        check(
            all(
                actual.at[i, "wreck_id"] == actual.at[j, "wreck_id"]
                for i, j in pairs.items()
            ),
            "Unresolved duplicate registry entries",
        )
        check(
            d.loc[d.source.eq("NZ_LINZ"), "discovery_year"].isna().all(),
            "Chart revision interpreted as discovery",
        )
        check(
            not c.vessel_type.isin(
                [
                    "Skipsfunn (Enkeltminne)",
                    "Skipsfunn (Lokalitet)",
                    "Charted Wreck (ENC)",
                    "Fartygs-/båtlämning",
                    "ikkeFarligVrak",
                    "farligVrak",
                    "strandetVrak",
                    "Shipwreck (Protected Monument)",
                    "hulk",
                ]
            ).any(),
            "Administrative label used as vessel type",
        )
        s["license_variants"] = verify_credits(path, d)
        s["resolved_norway_pairs"] = len(pairs)
    check(d.groupby("wreck_id").is_anchor.sum().eq(1).all(), "Anchor cardinality")
    authoritative = d[d.is_anchor].set_index("wreck_id").reindex(c.wreck_id)
    for name in [
        "lat",
        "lon",
        "source",
        "source_id",
        "record_kind",
        "coord_precision",
        "has_exact_coords",
    ]:
        check(
            c[name].equals(authoritative[name].reset_index(drop=True)),
            "Non-source anchor " + name,
        )
    check(c.anchor.tolist() == authoritative.rid.tolist(), "Anchor reference")
    check(
        c.core_strict_open.tolist()
        == d.groupby("wreck_id").core_strict_open.all().reindex(c.wreck_id).tolist(),
        "Mixed licence",
    )
    check(
        not c[["source_url", "attribution", "license_raw", "license_status"]]
        .isna()
        .any()
        .any(),
        "Missing rights",
    )
    check(
        c.core_strict_open.eq(c.license_status.eq("verified_open")).all(),
        "Entity status",
    )
    check(
        c.has_mbes_vignette.eq(c.wreck_id.isin(g.wreck_id[g.is_multibeam])).all(),
        "Vignette flag",
    )
    check(
        c.richness_score.between(0, 100).all()
        and c.tier.eq(0).equals(c.record_kind.eq("hulk")),
        "Tier rules",
    )
    check(
        c.tier.eq(1).sum() >= 3000
        and c.loc[c.is_flagship_complete, "tier"].eq(1).all(),
        "Museum coverage",
    )
    check(
        (
            c.loc[
                c.year_disagreement | c.year_outside_interval, "year_for_filter"
            ].isna()
        ).all(),
        "Disputed year",
    )
    if not trial:
        museum = c.loc[c.tier.eq(1)]
        check(
            catalogue.name_flags(museum).all()
            and museum.record_kind.eq("wreck_site").all()
            and museum[["lat", "lon"]].notna().all().all(),
            "Museum selection",
        )
        s["museum_facets"] = {k: int(museum[k].sum()) for k in catalogue.FACETS}
        primary = g[g.primary].set_index("wreck_id")
        check(
            primary.index.is_unique
            and set(primary.index) == set(g.wreck_id)
            and c.set_index("wreck_id").gallery_rid.dropna().to_dict()
            == primary.rid.to_dict()
            and g.rid.is_unique
            and g.rid.map(actual.wreck_id).equals(g.wreck_id)
            and c.mbes_supported.eq(
                c.wreck_id.isin(g.wreck_id[g.is_multibeam & ~g.partial_coverage])
            ).all(),
            "Gallery linkage",
        )
    # Resolve every cross-source lineage entry. A strict row cannot even cite a non-core donor.
    ids = d.set_index("rid").wreck_id.to_dict()
    valid_keys = {bundle[0] for bundle in catalogue.BUNDLES}
    for wid, blob in zip(c.wreck_id, c.lineage, strict=True):
        if blob != "{}":
            check(
                all(
                    k in valid_keys and ids.get(v) == wid
                    for k, v in json.loads(blob).items()
                ),
                "Bad provenance",
            )
    placed = c[c.lat.notna()]
    geo = gpd.read_parquet(
        path / "globalwrecks.geo.parquet", columns=["wreck_id", "geometry"]
    )
    check(
        geo.crs.to_epsg() == 4326 and geo.wreck_id.tolist() == placed.wreck_id.tolist(),
        "GeoParquet CRS or key",
    )
    check(
        np.array_equal(geo.geometry.x, placed.lon)
        and np.array_equal(geo.geometry.y, placed.lat),
        "Altered geometry",
    )
    check(not (c.year_built > c.year_sunk).any(), "Temporal contradiction")
    check(s["routes"] == c.has_complete_route.sum(), "Routes")
    if not trial:
        check(
            c.has_route_conflict.equals(c.wreck_id.isin(catalogue.route_conflicts(d)))
            and not c.loc[c.has_route_conflict, "has_complete_route"].any()
            and not c.loc[c.has_route_conflict, catalogue.ORIGIN].notna().any().any(),
            "Incompatible routes",
        )
    with duckdb.connect(str(path / "globalwrecks.duckdb"), read_only=True) as db:
        spatial_checks = lineage.check(db, path, c, g, trial)

        def count(sql):
            return db.execute(sql).fetchone()[0]

        s["matched_tables"] = match_tables(db, root, view)
        check(
            count(
                "select count(*) from routes r join ports p on p.port_id=r.origin_id join ports q on q.port_id=r.destination_id join globalwrecks c using(wreck_id) where p.port_id<>q.port_id and c.has_complete_route and c.lat is not null"
            )
            == s["routes"],
            "Route referential integrity",
        )
        check(
            count(
                "select count(*) from gallery g join observations o using(rid,wreck_id) where o.record_kind='wreck_site'"
            )
            == len(g),
            "Gallery joins",
        )
        check(
            count(
                'select count(*) from "column" where abs(pressure_abs_pa-(101325+1025*9.80665*depth_m))<1e-5'
            )
            == 6896,
            "Physical column",
        )
        check(
            count("select count(*) from duckdb_indexes() where is_unique") >= 8,
            "DuckDB indexes",
        )
        if view == "core":
            check(
                count("select count(*) from observations where not core_strict_open")
                == 0,
                "Core contamination",
            )
            check(
                count(
                    "select count(*) from information_schema.tables where table_name like 'ocean_%'"
                )
                == 0,
                "Mixed observations in Core database",
            )
    for name in ["ports", "routes", "gallery"]:
        check(
            len(json.loads((path / f"{name}.json").read_bytes()))
            == s["vignettes" if name == "gallery" else name],
            "JSON length",
        )
    assets = pd.read_parquet(path / "media.parquet")
    if not trial:
        check(
            assets.link_only.all()
            and assets.asset_terms_known.equals(assets.license.notna()),
            "Media terms flags",
        )
        for field, kind in [("has_photo", "image"), ("has_3d_model", "model")]:
            valid = assets[assets.verified & assets.kind.eq(kind)]
            known = valid.loc[valid.asset_terms_known]
            s[kind + "_links"] = dict(
                associations=len(valid),
                with_terms=len(known),
                cc_by_4_urls=int(
                    known.loc[known.license.eq("CC-BY-4.0"), "url"].nunique()
                ),
                distinct_urls=int(valid.url.nunique()),
            )
            check(
                c[field].equals(c.wreck_id.isin(valid.wreck_id)),
                "Unverified media badge",
            )
        noaa = assets[assets.asset_id.notna()]
        registered = pd.read_parquet(root / "abyss/models.parquet").set_index("id")
        check(
            len(noaa) >= 6
            and noaa.license.eq("CC-BY-4.0").all()
            and noaa.asset_id.map(registered.source_url).eq(noaa.url).all(),
            "NOAA model credit",
        )
    n, f = verify_tiles(c, path)
    return dict(
        **s,
        location_proofs=spatial_checks,
        tiles=n,
        features=f,
        source_positions_equal=True,
        valid_provenance=True,
    )


def verify(root, trial=False):
    manifest = json.loads((root / "manifest.json").read_bytes())
    check(manifest["trial"] == trial, "Wrong build mode")
    check(
        {k: v for k, v in manifest.items() if k != "trial"} == package.inventory(root),
        "Release manifest mismatch",
    )
    info = dict(
        manifest=sha(root / "manifest.json"),
        checksums=sha(root / "SHA256SUMS"),
        objects=len(manifest["files"]) + 2,
        bytes=sum(x["bytes"] for x in manifest["files"].values())
        + (root / "manifest.json").stat().st_size
        + (root / "SHA256SUMS").stat().st_size,
    )
    original = pd.read_parquet(OBS) if trial else observations()
    for view in package.VIEWS:
        info[view] = verify_view(root, view, original, trial)
        print(view, "checked", info[view]["features"], flush=True)
    info["gallery"] = verify_gallery(root, trial)
    env = {**os.environ, "NODE_PATH": str(Path("_local/wasm/node_modules").absolute())}
    subprocess.run(
        ["node", "pipeline/phase1b/consumer.cjs", str(root)], env=env, check=True
    )
    info["wasm"] = True
    if not trial:
        check(info["gallery"]["assets"] >= 5000, "Gallery shortfall")
        check(info["unified"]["routes"] > 2136, "Route coverage")
        atomic(
            METRICS / "release.json",
            (json.dumps(info, indent=2, sort_keys=True) + "\n").encode(),
        )
    print("Verified", info["objects"], info["bytes"], info["gallery"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path, nargs="?", default=DEPLOY)
    parser.add_argument("--trial", action="store_true")
    args = parser.parse_args()
    verify(args.root, args.trial)
