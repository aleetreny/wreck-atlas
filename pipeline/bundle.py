"""Build a local, indexed, read-only delivery candidate. This module never deploys files."""

import json
import os

import duckdb
import pandas as pd

from pipeline import admission, alaska, chart_assets, offshore, schema, wiid
from pipeline.acquire import atomic, sha
from pipeline.normalize import LINKS
from pipeline.product import APPROVED, CORE, OUT, save

MANIFEST = OUT / "manifest.json"
CREDITS = {
    "UKHO": "Contains public sector information, licensed under the Open Government Licence v3.0, from the UK Hydrographic Office. © Crown copyright and database right 2026.",
    "AWOIS": "NOAA Office of Coast Survey, Automated Wreck and Obstruction Information System, historical snapshots.",
    "ENC": "NOAA Office of Coast Survey, ENC Direct to GIS. Derived, not for navigation.",
    "INFOMAR": "Contains Irish Public Sector Data (Geological Survey Ireland & Marine Institute) licensed under a Creative Commons Attribution 4.0 International (CC BY 4.0) licence.",
    "HERITAGE": "EMODnet Human Activities, Heritage Shipwrecks. Original providers retained in observations.",
    "WIID": wiid.CREDIT
    + ". Wreck Inventory of Ireland Database. Geological Survey Ireland and Marine Institute. Normalized and filtered by WreckAtlas.",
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
        if k not in admission.LICENSE
    }
    src["WIID"]["bulk"] = wiid.CATALOGUE
    src[alaska.SOURCE] = dict(
        credit="U.S. Bureau of Ocean Energy Management, Alaska Shipwreck Table, April 2011. Selected casualty records, transcribed and normalized.",
        license="PD-US",
        source=alaska.DOCUMENT,
        terms=alaska.URL,
    )
    if admission.SOURCE.exists():
        df = pd.read_parquet(admission.SOURCE)
        for raw, (k, _, v, credit, _) in admission.POLICY.items():
            subset = df[df.source.eq(raw)]
            if subset.empty:
                continue
            source = {
                "MKA": "https://gsavalik.envir.ee/geoserver/muinsuskaitse/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
                "RAA": "https://pub.raa.se/nedladdning/datauttag/lamningar_v1/",
                "VHD": "https://api.heritagecouncil.vic.gov.au/v1/shipwrecks",
                "WAM": "https://museum.wa.gov.au/maritime-archaeology-db/wrecks",
                "NHLE": "https://historicengland.org.uk/listing/the-list/",
                "FHA": subset.license_url.iloc[0],
            }.get(k, subset.source_url.iloc[0])
            src[k] = dict(
                credit=credit,
                license=v,
                terms=TERMS.get(v, subset.license_url.iloc[0]),
                source=source,
                evidence=subset.license_url.iloc[0],
                provider=raw,
            )
    src["RAA"]["offshore"] = dict(
        credit="Riksantikvarieämbetet, K-samsök. Records without county, reported positions. CC0 1.0.",
        source=offshore.CREDIT,
        provider=offshore.PROVIDER,
        license="CC0-1.0",
    )
    src["AUCHD"] = dict(
        credit=admission.CREDIT["AUCHD"],
        license="CC-BY-3.0-AU",
        terms="https://creativecommons.org/licenses/by/3.0/au/",
        source="https://auchd.dcceew.gov.au/public/wreck/mapSearch?mchType=SHIPWRECK",
    )
    src["GeoNames"] = dict(
        credit="GeoNames, harbour and port features. Names normalized and variants checked for homonyms.",
        source="https://www.geonames.org/export/",
        terms="https://creativecommons.org/licenses/by/4.0/",
        license="CC-BY-4.0",
    )
    src["WPI"] = dict(
        credit="National Geospatial-Intelligence Agency, World Port Index",
        source="https://www.arcgis.com/home/item.html?id=b4043522b2ea443489505d9d3cc02ac4",
        license="PD-US",
    )
    src["WOA23"] = dict(
        credit="NOAA NCEI, World Ocean Atlas 2023, quarter-degree basin mask, surface level. Nearest wet centre within 25 km.",
        source="https://www.ncei.noaa.gov/products/world-ocean-atlas",
        license="PD-US",
        terms="https://www.ncei.noaa.gov/data/oceans/woa/WOA23/DOCUMENTATION/WOA23_Product_Documentation.pdf",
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
    items = chart_assets.entries(stage=True)
    entries = pd.DataFrame(items)
    entries["source_id"] = entries.source_id.astype(str)
    d = pd.read_parquet(
        CORE / "observations.parquet",
        columns=["wreck_id", "source", "source_id", "rid"],
    )
    linked = entries.merge(d, on=["source", "source_id"], how="left", validate="m:1")
    if linked.rid.isna().any():
        raise ValueError("Gallery entry outside core")
    atomic(
        CORE / "gallery.json",
        linked.to_json(
            orient="records", force_ascii=False, double_precision=15
        ).encode(),
    )
    save(
        linked[
            [
                "wreck_id",
                "rid",
                "directory",
                "png",
                "profile",
                "product",
                "dx_m",
                "dy_m",
                "coverage",
                "partial_coverage",
                "chart_context_only",
            ]
            + (["cog"] if "cog" in linked else [])
        ],
        CORE / "gallery.parquet",
    )


def database():
    tmp = CORE / "build.tmp"
    tmp.unlink(missing_ok=True)
    with duckdb.connect(
        str(tmp), config={"threads": 3, "storage_compatibility_version": "v1.2.0"}
    ) as con:
        for root in [CORE, OUT / "abyss"]:
            for fname in sorted(schema.FIXED[root.name]):
                if not fname.endswith(".parquet") or fname.endswith(".geo.parquet"):
                    continue
                p = root / fname
                if p.absolute() != p.resolve() or not p.is_file():
                    raise ValueError("Unapproved database source")
                name = p.stem
                if not name.isidentifier():
                    raise ValueError("Bad table name")
                con.execute(
                    f'CREATE TABLE "{name}" AS SELECT * FROM read_parquet(?)', [str(p)]
                )
        for t, k in [
            ("globalwrecks", "wreck_id"),
            ("observations", "rid"),
            ("observed_reference_r4", "h3"),
            ("ports", "port_id"),
            ("routes", "wreck_id"),
            ("clusters", "h3"),
            ("column", "depth_m"),
            ("models", "id"),
            *((f"ocean_r{l}", "h3") for l in range(2, 6)),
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
    allowed = schema.permitted(chart_assets.entries())
    for f in sorted(OUT.rglob("*")):
        if f.is_symlink():
            raise ValueError("Symlink in release")
        if f.is_dir() or f == MANIFEST:
            continue
        name = f.relative_to(OUT).as_posix()
        if name not in allowed:
            raise ValueError("Undeclared asset: " + name)
        meta = dict(bytes=f.stat().st_size, sha256=sha(f))
        if f.suffix == ".parquet":
            meta.update(schema.describe(f))
        files[name] = meta
    if allowed - set(files):
        raise ValueError(f"Missing release assets {sorted(allowed - set(files))[:10]}")
    return dict(
        schema="wreck-atlas/0.3",
        release="research_preview",
        navigation=False,
        public_release_approved=False,
        files=files,
    )


if __name__ == "__main__":
    credits()
    gallery()
    database()
    inv = inventory()
    atomic(
        MANIFEST,
        json.dumps(inv, indent=2, ensure_ascii=False, allow_nan=False).encode(),
    )
    print(
        len(inv["files"]), sum(d["bytes"] for d in inv["files"].values()), sha(MANIFEST)
    )
