"""Recheck chart pixels excluded by the 50% rule and additional public registers.

No classifier, proposed centres, unverified locations or KMZ positions are inputs.
Separate immutable outputs from the two existing gallery cohorts.
"""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio as rio
from PIL import Image
from rasterio.windows import Window

from pipeline.acquire import atomic, sha
from pipeline.admission import CREDIT
from pipeline.product import WORK
from pipeline.transfer import fetch as florida

# isort: split

from acquire import RAW, save
from gallery import CATALOGUE, CREDITS, RANGE, charts, profile, thumbnail, write_cog
from grid import eligibility, horizontal, inputs, read

DEST = WORK / "extra_charts"
CAT = {
    **CATALOGUE,
    "FKNMS": CREDIT["FKNMS"],
    "WIID": "National Monuments Service, Wreck Inventory of Ireland Database. CC BY 4.0.",
    "AUCHD": CREDIT["AUCHD"]
    + ". Adapted under CC BY 3.0 Australia. https://creativecommons.org/licenses/by/3.0/au/",
}


def sources():
    pins = json.loads(Path("pipeline/mbes/inputs.json").read_bytes())

    def checked(f):
        pin = pins[f.name]
        if sha(f) != pin["sha256"]:
            raise ValueError("Survey changed")
        return pin

    for path in inputs(True) + sorted(RAW.glob("*.bag")):
        product = {".tiff": "BlueTopo", ".bag": "NCEI", ".tif": "INFOMAR"}[path.suffix]
        ids = None
        if product == "BlueTopo":
            checked(path.with_suffix(".xml"))
            ids = eligibility(path)
        if path.stem.startswith(("au_", "depth_")):
            product = "AusSeabed"
            code = (
                path.stem.removeprefix("depth_")
                if path.stem.startswith("depth_")
                else path.stem[3:].rsplit("_", 1)[0]
            )
            pin = checked(RAW / ("au_" + code + ".zip"))
            meta = RAW / (code + ".geojson")
            checked(meta)
            row = json.loads(meta.read_bytes())["features"][0]["properties"]
            if (
                row["BATHY_TYPE"] != "Multibeam"
                or row["EMBARGO"] != "No"
                or row["LEGAL_CONS"]
                != "Creative Commons - Attribution 4.0 International"
            ):
                raise ValueError("Review Australian licence")
            credit = f"Adapted from {row['TITLE']}, {row['DATA_OWNER']} via AusSeabed. CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ {row['USER_CONST']}."
        else:
            credit = CREDITS[product]
            pin = checked(
                path
                if path.parent == RAW
                else RAW / (path.stem.rsplit("_", 1)[0] + ".zip")
            )
        yield path, ids, product, pin, credit
    flpins = json.loads(florida.MANIFEST.read_bytes())["files"]
    for tile, ids in florida.check().items():
        path = florida.RAW / (tile + ".tiff")
        yield path, ids, "BlueTopo", flpins[path.name], CREDITS["BlueTopo"]


def authorized():
    frame = pd.read_parquet(WORK / "linked.parquet")
    valid = frame[
        frame.source.isin(CAT)
        & (
            ~frame.source.eq("AUCHD")
            | (
                frame.position_quality.eq("official_status")
                & frame.regional_kind.eq("heritage")
            )
        )
    ].copy()
    if valid.duplicated(["source", "source_id"]).any() or valid.exclusion.notna().any():
        raise ValueError("Invalid chart register")
    return valid[["source", "source_id", "lat", "lon"]]


def select():
    from pipeline.chart_assets import INDEXES, load
    from pipeline.product import OUT

    complete = {
        (r["source"], str(r["source_id"]))
        for key, directory in [
            ("gallery", OUT / "gallery"),
            ("gallery_fl", WORK / "transfer/gallery"),
        ]
        for r in load(directory, INDEXES[key])
    }
    official = authorized()
    keep = [k not in complete for k in zip(official.source, official.source_id)]
    candidates = official[keep]
    picked = {}
    for path, ids, product, pin, credit in sources():
        with rio.open(path) as src:
            dx, dy = src.res
            if (
                not 0.5 <= min(dx, dy) <= max(dx, dy) <= 4
                or not horizontal(src).is_projected
            ):
                continue
            rx, ry = round(RANGE / dx), round(RANGE / dy)
            for point, rr, cc in charts(src, None, candidates):
                key = point.source, str(point.source_id)
                central = Window(cc, rr, 1, 1)
                if not np.isfinite(read(src, central, ids)[0, 0]):
                    continue
                bounds = Window(cc - rx, rr - ry, 2 * rx + 1, 2 * ry + 1)
                w = bounds.intersection(Window(0, 0, src.width, src.height))
                z = np.full((2 * ry + 1, 2 * rx + 1), np.nan, "f4")
                i, j = int(w.row_off - bounds.row_off), int(w.col_off - bounds.col_off)
                z[i : i + int(w.height), j : j + int(w.width)] = read(src, w, ids)
                fraction = float(np.isfinite(z).mean())
                rank = (fraction < 0.5, -fraction, dx * dy, path.name)
                if key in picked and rank >= picked[key][0]:
                    continue
                if not np.isfinite(z[ry, rx]):
                    raise ValueError("Misplaced central sounding")
                survey = (
                    path.stem
                    if ids is None
                    else ids[int(src.read(3, window=central)[0, 0])]
                )
                meta = dict(
                    source=key[0],
                    source_id=key[1],
                    catalogue_credit=CAT[key[0]],
                    product=product,
                    credit=credit,
                    survey=survey,
                    url=pin["url"],
                    raster_sha256=pin["sha256"],
                    dx_m=dx,
                    dy_m=dy,
                    coverage=fraction,
                    chart_context_only=True,
                )
                picked[key] = (rank, path, bounds, z, meta)
    return picked


def run(verify):
    if not __debug__ or DEST.resolve() != DEST.absolute():
        raise ValueError("Unsafe output path or disabled checks")
    if not verify:
        DEST.mkdir(exist_ok=True)
    if any(p.is_symlink() for p in DEST.iterdir()):
        raise ValueError("Gallery symlink")
    rows = []
    files = {"index.json"}
    for key, (_, path, bounds, z, meta) in sorted(select().items()):
        name = sha256("/".join(key).encode()).hexdigest()[:24]
        cog, png, js = [DEST / (name + s) for s in [".tif", ".png", ".json"]]
        dx, dy = meta["dx_m"], meta["dy_m"]
        image, relief = thumbnail(z, dx, dy)
        axes = profile(z, relief, z.shape[1] // 2, z.shape[0] // 2, dx, dy)
        with rio.open(path) as src:
            transform = src.window_transform(bounds)
            if not verify and not cog.exists():
                write_cog(cog, src, bounds, z)
        if not verify:
            if not png.exists():
                image.save(png)
            if not js.exists():
                save(js, axes)
        with rio.open(cog) as dst, Image.open(png) as data:
            if (
                dst.transform != transform
                or dst.tags(ns="IMAGE_STRUCTURE")["LAYOUT"] != "COG"
                or not np.array_equal(dst.read(1), z, equal_nan=True)
                or not np.array_equal(np.asarray(data), np.asarray(image))
                or json.loads(js.read_bytes()) != axes
            ):
                raise ValueError("Asset cannot be reproduced")
        for tag, f in [("cog", cog), ("png", png), ("profile", js)]:
            files.add(f.name)
            meta[tag] = f.name
            meta[tag + "_sha256"] = sha(f)
        rows.append(meta)
    index = DEST / "index.json"
    payload = json.dumps(rows, ensure_ascii=False, indent=2, allow_nan=False).encode()
    if not verify and not index.exists():
        atomic(index, payload)
    if index.read_bytes() != payload or files != {f.name for f in DEST.iterdir()}:
        raise ValueError("Asset inventory drift")
    print(
        len(rows),
        sha(index),
        Counter((r["source"], r["product"], r["coverage"] < 0.5) for r in rows),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    run(parser.parse_args().verify)
