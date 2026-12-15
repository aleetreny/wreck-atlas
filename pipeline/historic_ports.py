"""Separately licensed historical navigation context. No wreck or model joins."""

import argparse

import geopandas as gpd
import pandas as pd

from pipeline.acquire import RAW, fetch, sha
from pipeline.product import OUT

FOLDER = OUT / "context_by_sa"
CREDIT = (
    "Eduard J Alvarez-Palau, Oliver Dunn, Dan Bogart, Max Satchell & Leigh Shaw-Taylor "
    "(2019). Historic ports and coastal sailing routes in England and Wales, 1540-1914. "
    "UK Data Service. Reprojected to WGS84, original planar coordinates omitted, "
    "record numbers and attribution added. Adaptation licensed CC BY-SA 4.0."
)
SOURCE = "https://doi.org/10.5255/UKDA-SN-853711"
TERMS = "https://creativecommons.org/licenses/by-sa/4.0/"
TABLES = {
    "HistoricPorts": (
        "ports.geo.parquet",
        479,
        "9bffbec80c75e90157e27332017da6e1d98bc0ecfa7acc207592d76e62c88332",
    ),
    "ShippingRoutes": (
        "routes.geo.parquet",
        2652,
        "d3ad404aca35f5a9fb4785c2edd99d0e2bc04882b8356b392531602ae827f73f",
    ),
}


def build(verify=False):
    if not verify:
        FOLDER.mkdir(parents=True, exist_ok=True)
    if FOLDER.resolve() != FOLDER.absolute():
        raise ValueError("Invalid context folder")
    for i, (name, (path, n, expected)) in enumerate(TABLES.items(), 1):
        key = f"gazetteer/by_sa_{name}.zip"
        url = f"https://reshare.ukdataservice.ac.uk/853711/{i}/Data_{name}.zip"
        src = RAW / key if verify else fetch(key, url)
        if sha(src) != expected:
            raise ValueError("Review changed historic transport source")
        source = gpd.read_file("zip://" + str(src.absolute()))
        if (
            source.crs.to_epsg() != 27700
            or len(source) != n
            or not source.is_valid.all()
            or source.is_empty.any()
        ):
            raise ValueError("Invalid context geometry")
        x = source.drop(columns=["POINT_X", "POINT_Y"], errors="ignore").to_crs(4326)
        x["row_id"] = range(1, n + 1)
        x["credit"] = CREDIT
        x["source"] = SOURCE
        x["license_url"] = TERMS
        target = FOLDER / path
        if target.is_symlink():
            raise ValueError("Invalid context file")
        if not verify:
            x.to_parquet(target, index=False, compression="zstd")
        actual = gpd.read_parquet(target)
        if actual.crs.to_epsg() != 4326 or not actual.geom_equals_exact(x, 0).all():
            raise ValueError("Historical geometry mismatch")
        pd.testing.assert_frame_equal(
            actual.drop(columns="geometry"),
            x.drop(columns="geometry"),
            check_exact=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    build(parser.parse_args().verify)
