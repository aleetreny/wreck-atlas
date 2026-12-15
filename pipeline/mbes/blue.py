"""Sample official BlueTopo tiles. Filter raw bathymetric coverage and reuse terms."""

import argparse
import re
import xml.etree.ElementTree as ET

import geopandas as gpd
import pandas as pd
from acquire import POINTS, RAW, SCHEME, WORK, batch, fetch, save


def contributors(path):
    table = ET.parse(path)
    keys = [n.text for n in table.findall(".//FieldDefn/Name")]
    for row in table.findall(".//Row"):
        fields = dict(zip(keys, [cell.text or "" for cell in row], strict=True))
        if (
            fields["bathy_coverage"] == "1"
            and fields["coverage"] == "1"
            and fields["license_name"].lower() == "cc0-1.0"
            and re.search(r"(_MB_|MULTIBEAM)", fields["source_survey_id"].upper())
            and "interpolat" not in fields["source_survey_id"].lower()
        ):
            yield fields


def select(mode):
    tiles = gpd.read_file(fetch("scheme.gpkg", SCHEME))
    tiles = tiles[(tiles.Resolution == "4m") & tiles.GeoTIFF_Link.notna()].copy()
    if mode == "pilot":
        selection = tiles[tiles.tile == "BH4XD5FH"]
    elif mode == "blocks":
        # Fixed geographic pilot, independent of catalogue position and relief.
        selection = pd.concat(
            [
                tiles.cx[x - 0.19 : x + 0.19, y - 0.14 : y + 0.14]
                for x, y in [
                    (-73.85, 40.35),
                    (-88.15, 30.15),
                    (-122.60, 37.78),
                    (-82.95, 44.96),
                ]
            ]
        )
    else:
        points = pd.read_parquet(POINTS)
        print(points.source.value_counts())
        points = points[
            points.source.str.lower().str.contains("noaa|enc|awoi|ukho|wwship")
        ]
        geoms = gpd.GeoDataFrame(
            points, geometry=gpd.points_from_xy(points.lon, points.lat), crs=4326
        )
        tiles["count"] = (
            tiles.sjoin(geoms)
            .groupby("tile")
            .size()
            .reindex(tiles.tile, fill_value=0)
            .values
        )
        selected = []
        # Broad disjoint coasts. Selection enriches catalog density, hence not a prevalence survey.
        for west, east, south, north in [
            (-77, -69, 35, 43),
            (-96, -83, 26, 30.5),
            (-125, -117, 32, 49),
            (-90, -78, 42, 48),
        ]:
            subset = tiles.cx[west:east, south:north].sort_values(
                ["count", "tile"], ascending=[False, True]
            )
            selected.append(subset.head(70 if mode == "survey" else 15))
        selection = pd.concat(selected)
    batch(
        [
            (row.tile + ".xml", row.RAT_Link, row.RAT_SHA256_Checksum)
            for row in selection.itertuples()
        ],
        6,
    )
    jobs = []
    for row in selection.itertuples():
        xml = RAW / (row.tile + ".xml")
        if not xml.exists():
            continue
        count = sum(int(f["count"]) for f in contributors(xml))
        if count >= 20000:
            jobs.append(
                (row.tile + ".tiff", row.GeoTIFF_Link, row.GeoTIFF_SHA256_Checksum)
            )
    print("Eligible", len(jobs))
    save(WORK / f"tiles-{mode}.json", jobs)
    batch(jobs, 5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["pilot", "blocks", "demo", "survey"])
    select(parser.parse_args().mode)
