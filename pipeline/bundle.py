"""Build a local, indexed, read-only delivery candidate. This module never deploys files."""

import json
import os

import duckdb
import pandas as pd
import pyarrow.parquet as pq

from pipeline.acquire import atomic, sha
from pipeline.normalize import LINKS
from pipeline.product import APPROVED, CORE, OUT, save

MANIFEST = OUT / "manifest.json"
CREDITS = {
    "UKHO": "Contains UK Hydrographic Office data © Crown copyright and database right 2026. Licensed under the Open Government Licence v3.0.",
    "AWOIS": "NOAA Office of Coast Survey, Automated Wreck and Obstruction Information System, historical snapshots.",
    "ENC": "NOAA Office of Coast Survey, ENC Direct to GIS. Derived, not for navigation.",
    "INFOMAR": "Contains Irish Public Sector Data (Geological Survey Ireland & Marine Institute) licensed under a Creative Commons Attribution 4.0 International (CC BY 4.0) licence.",
    "HERITAGE": "EMODnet Human Activities, Heritage Shipwrecks. Original providers retained in observations.",
    "WIID": "National Monuments Service, Wreck Inventory of Ireland Database, Geological Survey Ireland and Marine Institute.",
    "DARMC": "Digital Atlas of Roman and Medieval Civilizations, Harvard University. DOI 10.7910/DVN/WG4E6Y. Approximate positions.",
    "NMRW": "© Crown copyright: Royal Commission on the Ancient and Historical Monuments of Wales.",
    "NRHE": "Contains Historic Environment Scotland and OS data © Historic Environment Scotland and Crown Copyright and database right 2026, licensed under the Open Government Licence v3.0.",
}
TERMS = {
    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "OGL-3.0": "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
    "PD-US": "https://www.nauticalcharts.noaa.gov/data/data-licensing.html",
}


def credits():
    src = {
        k: dict(credit=CREDITS[k], license=v, terms=TERMS[v], source=LINKS[k])
        for k, v in APPROVED.items()
    }
    src["WPI"] = dict(
        credit="National Geospatial-Intelligence Agency, World Port Index",
        source="https://www.arcgis.com/home/item.html?id=b4043522b2ea443489505d9d3cc02ac4",
        license="PD-US",
    )
    src["NE"] = dict(
        credit="Made with Natural Earth, marine geography 1:10m",
        source="https://www.naturalearthdata.com/about/terms-of-use/",
        license="Public domain",
    )
    atomic(
        CORE / "credits.json",
        json.dumps(
            dict(
                sources=src,
                notice="Derived data. Cleaned, filtered, linked, reprojected and classified by WreckAtlas. Source accuracy and time periods vary. Not for navigation or locating archaeological remains. No endorsement.",
            ),
            ensure_ascii=False,
            indent=2,
        ).encode(),
    )


def gallery():
    m = OUT / "gallery" / "index.json"
    items = json.loads(m.read_bytes())
    entries = pd.DataFrame(items)
    entries["source_id"] = entries.source_id.astype(str)
    d = pd.read_parquet(
        CORE / "observations.parquet",
        columns=["wreck_id", "source", "source_id", "rid"],
    )
    linked = entries.merge(d, on=["source", "source_id"], how="left", validate="m:1")
    if linked.rid.isna().any():
        raise ValueError("Gallery entry outside core")
    expected = {
        entry[key]
        for entry in items
        for key in ("png", "profile", "cog")
        if entry.get(key)
    }
    if expected | {"index.json"} != {f.name for f in m.parent.iterdir()}:
        raise ValueError("Unindexed gallery file")
    for entry in items:
        for k in ["png", "profile", "cog"]:
            if not entry.get(k):
                continue
            f = m.parent / entry[k]
            if (
                not f.resolve().is_relative_to(m.parent.resolve())
                or not f.is_file()
                or sha(f) != entry[k + "_sha256"]
            ):
                raise ValueError("Gallery payload mismatch")
    save(
        linked[
            [
                "wreck_id",
                "rid",
                "png",
                "profile",
                "product",
                "dx_m",
                "dy_m",
                "coverage",
                "chart_context_only",
            ]
            + (["cog"] if "cog" in linked else [])
        ],
        CORE / "gallery.parquet",
    )


def database():
    tmp = CORE / "build.tmp"
    tmp.unlink(missing_ok=True)
    with duckdb.connect(str(tmp), config={"threads": 3}) as con:
        for root in [CORE, OUT / "abyss"]:
            for p in sorted(root.glob("*.parquet")):
                if p.name.endswith(".geo.parquet"):
                    continue
                name = p.stem
                if not name.isidentifier():
                    raise ValueError("Bad table name")
                con.execute(
                    f'CREATE TABLE "{name}" AS SELECT * FROM read_parquet(?)', [str(p)]
                )
        for t, k in [
            ("globalwrecks", "wreck_id"),
            ("observations", "rid"),
            ("ports", "port_id"),
            ("routes", "wreck_id"),
            ("clusters", "h3"),
            ("column", "depth_m"),
            ("models", "id"),
        ]:
            con.execute(f'CREATE UNIQUE INDEX "{t}_id" ON "{t}" ({k})')
        for t, k in [
            ("globalwrecks", "h3_5"),
            ("globalwrecks", "year_sunk"),
            ("globalwrecks", "name"),
            ("observations", "wreck_id"),
            ("gallery", "wreck_id"),
        ]:
            con.execute(f'CREATE INDEX "{t}_{k}" ON "{t}" ({k})')
        con.execute("CHECKPOINT")
    os.replace(tmp, CORE / "globalwrecks.duckdb")


def inventory():
    files = {}
    for f in sorted(OUT.rglob("*")):
        if f.is_symlink():
            raise ValueError("Symlink in release")
        if f.is_dir() or f == MANIFEST:
            continue
        name = f.relative_to(OUT).as_posix()
        if f.suffix.lower() not in {
            ".json",
            ".png",
            ".parquet",
            ".pmtiles",
            ".duckdb",
            ".tif",
            ".tiff",
            ".gz",
            ".csv",
            ".bin",
        } or f.parts[2] not in {"abyss", "core", "gallery", "satellites", "ocean"}:
            raise ValueError("Undeclared asset: " + name)
        meta = dict(bytes=f.stat().st_size, sha256=sha(f))
        if f.suffix == ".parquet":
            original = pq.ParquetFile(f)
            meta.update(
                rows=original.metadata.num_rows,
                fields={field.name: str(field.type) for field in original.schema_arrow},
            )
        files[name] = meta
    return dict(
        schema="wreck-atlas/0.1",
        release="research_preview",
        navigation=False,
        files=files,
    )


if __name__ == "__main__":
    credits()
    gallery()
    database()
    inv = inventory()
    atomic(MANIFEST, json.dumps(inv, indent=2, ensure_ascii=False).encode())
    print(
        len(inv["files"]), sum(d["bytes"] for d in inv["files"].values()), sha(MANIFEST)
    )
