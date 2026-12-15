"""Wave 3 extension. Selection by survey support and chart density only."""

import json
import shutil
from pathlib import Path

import geopandas as gpd
import pandas as pd
from acquire import AU, POINTS, RAW, WORK, batch, fetch, save, sha

REGIONAL = RAW.parent / "regional" / "au_auchd"
INVENTORY = WORK.parent / "blue_inventory"


def australian():
    for filename, name in [
        ("auchd_shipwreck.kmz", "auchd.kmz"),
        ("search_page_license.html", "auchd.html"),
    ]:
        source = REGIONAL / filename
        meta = json.loads((REGIONAL / (filename + ".meta.json")).read_bytes())
        assert sha(source) == meta["sha256"]
        shutil.copyfile(source, RAW / name)
        save(
            RAW / (name + ".json"),
            {key: meta[key] for key in ("url", "bytes", "sha256")},
        )
    for key in [
        "Peterborough_to_Port_Fairy_Bathymetry__2m_2018",
        "Port_Fairy_to_Portland_Bathymetry__2m_2020",
        "NSW_Shellharbour_Tharawal_02203_Bathymetry__2m___2-5m_2017",
        "Port_Phillip_Bay_TieLines__Sandringham-St_Leonards__Bathymetry_St_Leonards_0_5m_2021",
    ]:
        url = AU + key + "_L0_Coverage&outputformat=json&count=1"
        fetch(key + ".geojson", url)


def blue():
    counts = {
        r[0]: r[-1]
        for key in ("pilot", "inventory")
        for r in json.loads((INVENTORY / (key + ".json")).read_bytes())
        if r[2] == "ok" and r[1] == "4m" and r[-1] >= 500000
    }
    ts = gpd.read_file(RAW / "scheme.gpkg")
    ts = ts[ts.tile.isin(counts) & ts.GeoTIFF_Link.notna()].copy()
    p = pd.read_parquet(POINTS)
    p = p[p.source.isin(["ENC", "AWOIS"])]
    points = gpd.GeoDataFrame(p, geometry=gpd.points_from_xy(p.lon, p.lat), crs=4326)
    ts["ref"] = (
        ts.sjoin(points).groupby("tile").size().reindex(ts.tile, fill_value=0).values
    )
    ts["pixels"] = ts.tile.map(counts)
    base = json.loads(Path(__file__).with_name("pilot_tiles.json").read_bytes())
    ts = ts[~ts.tile.map(lambda v: v + ".tiff" in base)]
    jobs = []
    for west, east, south, north, n in [
        (-81, -69, 33, 43, 36),
        (-95, -82, 25, 31, 32),
        (-91, -78, 42, 48, 16),
        (-125, -117, 32, 49, 24),
    ]:
        chosen = (
            ts.cx[west:east, south:north]
            .sort_values(["ref", "pixels", "tile"], ascending=[False, False, True])
            .head(n)
        )
        for row in chosen.itertuples():
            jobs.extend(
                [
                    (row.tile + ".xml", row.RAT_Link, row.RAT_SHA256_Checksum),
                    (row.tile + ".tiff", row.GeoTIFF_Link, row.GeoTIFF_SHA256_Checksum),
                ]
            )
    save(WORK / "tiles-extension.json", jobs)
    batch(jobs, 3)


def mirrors():
    # Official public distributor. The WFS product links themselves returned 403.
    jobs = []
    for prefix in ("Peterborough", "Port_Fairy", "NSW_Shellharbour", "Port_Phillip"):
        file = next(RAW.glob(prefix + "*.geojson"))
        props = json.loads(file.read_bytes())["features"][0]["properties"]
        assert props["BATHY_TYPE"] == "Multibeam" and props["EMBARGO"] == "No"
        assert props["LEGAL_CONS"] == "Creative Commons - Attribution 4.0 International"
        name = "au_" + file.stem + ".zip"
        if not (RAW / name).exists():
            jobs.append(
                (
                    name,
                    "https://files.ausseabed.gov.au/survey/"
                    + Path(props["DATA_URL"]).name,
                )
            )
    batch(jobs, 2)


if __name__ == "__main__":
    blue()
    australian()
    mirrors()
