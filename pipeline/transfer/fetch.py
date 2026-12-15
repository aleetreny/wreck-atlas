"""Deterministic BlueTopo selection from a frozen nationwide metadata inventory."""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import rasterio as rio
import requests
from acquire import SCHEME
from blue import contributors
from grid import horizontal
from shapely.geometry import box

from .common import INDEX, LOCK, MANIFEST, PRIOR, RAW, guard, read, save_once, sha

ORIGINAL = INDEX.parent
NAV = ORIGINAL / "navigation.gpkg"


def selection():
    prior = read(PRIOR)
    assert (
        prior[INDEX.name]["sha256"] == sha(INDEX) and prior[INDEX.name]["url"] == SCHEME
    )
    tiles = gpd.read_file(INDEX)
    assert tiles.crs.to_epsg() == 4326
    counts = {}
    for name in ["pilot", "inventory"]:
        rows = read(Path("data/interim/blue_inventory") / (name + ".json"))
        for tile, res, status, _, _, n in rows:
            if status == "ok" and res == "4m" and n >= 62500:
                assert tile not in counts
                counts[tile] = n
    bounds = tiles.bounds
    x = (bounds.minx + bounds.maxx) / 2
    y = (bounds.miny + bounds.maxy) / 2
    region = tiles[
        (tiles.UTM == "17")
        & (tiles.Resolution == "4m")
        & tiles.tile.isin(counts)
        & x.between(-81.70, -79.25)
        & y.between(24, 31)
    ]
    assert len(region) == region.tile.nunique() == 131
    for west, south, east, north in [
        (-81, 33, -69, 43),
        (-96, 25, -82, 31),
        (-91, 42, -78, 48),
        (-125, 32, -117, 49),
    ]:
        assert not region.intersects(
            box(west - 0.2, south - 0.2, east + 0.2, north + 0.2)
        ).any()
    old = {f[:8] for f in prior if f.startswith("BH")}
    assert old == {f.stem for f in ORIGINAL.glob("BH*.xml")}
    assert {f.stem for f in ORIGINAL.glob("BH*.tiff")} <= old
    assert set(region.tile).isdisjoint(old)
    assert not region.intersects(tiles[tiles.tile.isin(old)].geometry.union_all()).any()
    nav = gpd.read_file(NAV).to_crs(4326)
    other = nav[
        nav.S102V30.str.split("/").str[-1].isin([p for p in prior if p.endswith(".h5")])
    ]
    assert len(other) == 20 and not region.intersects(other.geometry.union_all()).any()
    for name in prior:
        if name.endswith(".bag"):
            with rio.open(ORIGINAL / name) as src:
                footprint = box(
                    *rio.warp.transform_bounds(horizontal(src), 4326, *src.bounds)
                )
                assert not region.intersects(footprint).any()
    jobs = {}
    for row in region.sort_values("tile").itertuples():
        for suffix, kind in [(".xml", "RAT"), (".tiff", "GeoTIFF")]:
            url = getattr(row, kind + "_Link")
            tile = row.tile
            assert re.fullmatch("[A-Z0-9]{8}", tile)
            assert re.fullmatch(
                r"https://noaa-ocs-nationalbathymetry-pds\.s3\.amazonaws\.com/BlueTopo/"
                + tile
                + "/BlueTopo_"
                + tile
                + r"_\d{8}\.tiff"
                + (r"\.aux\.xml" if suffix == ".xml" else ""),
                url,
            )
            jobs[tile + suffix] = {
                "url": url,
                "sha256": getattr(row, kind + "_SHA256_Checksum").lower(),
            }
    return jobs, {t: counts[t] for t in region.tile}


def download(item):
    name, pin = item
    path = RAW / name
    if not path.exists():
        for attempt in range(4):
            try:
                with requests.get(
                    pin["url"], stream=True, timeout=(10, 60), allow_redirects=False
                ) as resp:
                    resp.raise_for_status()
                    n = int(resp.headers["Content-Length"])
                    assert (
                        resp.status_code == 200
                        and 0 < n <= (32 if name.endswith("tiff") else 1) * 2**20
                    )
                    contents = resp.content
                    assert len(contents) == n
                break
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(2**attempt)
        import hashlib

        assert hashlib.sha256(contents).hexdigest() == pin["sha256"]
        with path.open("xb") as f:
            f.write(contents)
    assert sha(path) == pin["sha256"]
    return path.stat().st_size


def prefix(survey):
    return survey.upper().split("_MB_")[0]


def eligible(counts):
    prior = read(PRIOR)
    seen = {"H11709", "H12604"}
    for name in prior:
        if name.startswith("BH") and name.endswith(".xml"):
            assert sha(ORIGINAL / name) == prior[name]["sha256"]
            seen.update(
                prefix(r["source_survey_id"]) for r in contributors(ORIGINAL / name)
            )
    allowed = {}
    for tile, n in sorted(counts.items()):
        rows = list(contributors(RAW / (tile + ".xml")))
        assert sum(int(r["count"]) for r in rows) == n
        allowed[tile] = {
            int(r["value"]): r["source_survey_id"]
            for r in rows
            if prefix(r["source_survey_id"]) not in seen
        }
    codes = {prefix(s) for values in allowed.values() for s in values.values()}
    assert codes and codes.isdisjoint(seen)
    return allowed, len(seen), len(codes)


def check():
    jobs, counts = selection()
    assert read(MANIFEST) == {
        "lock_sha256": sha(LOCK),
        "scheme": SCHEME,
        "files": jobs,
        "eligible_pixels": counts,
    }
    for name, pin in jobs.items():
        assert sha(RAW / name) == pin["sha256"]
    return eligible(counts)[0]


def main():
    guard()
    jobs, counts = selection()
    save_once(
        MANIFEST,
        {
            "lock_sha256": sha(LOCK),
            "scheme": SCHEME,
            "files": jobs,
            "eligible_pixels": counts,
        },
    )
    print("Selected", len(counts), "tiles", flush=True)
    with ThreadPoolExecutor(2) as pool:
        sizes = list(pool.map(download, jobs.items()))
    _, old, new = eligible(counts)
    guard()
    print(
        "Verified",
        len(sizes),
        "files",
        sum(sizes),
        "bytes. Prior and new prefixes",
        old,
        new,
    )


if __name__ == "__main__":
    main()
