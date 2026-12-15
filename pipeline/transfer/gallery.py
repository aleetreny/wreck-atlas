"""Official catalogue centres only. No inference results or detector code required."""

from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio as rio
from acquire import save
from gallery import (
    CATALOGUE,
    CREDITS,
    FLOOR,
    RANGE,
    charts,
    profile,
    thumbnail,
    write_cog,
)
from grid import points
from grid import read as elevation
from PIL import Image
from rasterio.windows import Window

from .common import LOCK, MANIFEST, RAW, WORK, guard, read, save_once, sha
from .fetch import check

OUT = WORK / "gallery"
INDEX = OUT / "index.json"
PACKAGE = Path("data/processed")


def entries():
    allowed = check()
    pins = read(MANIFEST)["files"]
    df = points()
    df = df[df.source.isin(["ENC", "AWOIS", "UKHO"])]
    obs = pd.read_parquet(
        PACKAGE / "core/observations.parquet",
        columns=["source", "source_id", "rid", "wreck_id"],
    )
    keys = set(zip(obs.source, obs.source_id))
    assert len(keys) == len(obs) and obs[["rid", "wreck_id"]].notna().all().all()
    selected = {}
    for tile, ids in allowed.items():
        path = RAW / (tile + ".tiff")
        with rio.open(path) as src:
            assert src.res == (4, 4)
            radius = RANGE // 4
            for point, row, col in charts(src, None, df):
                key = (point.source, point.source_id)
                bounds = Window(
                    col - radius, row - radius, 2 * radius + 1, 2 * radius + 1
                )
                window = bounds.intersection(Window(0, 0, src.width, src.height))
                z = np.full((2 * radius + 1,) * 2, np.nan, "f4")
                i, j = (
                    int(window.row_off - bounds.row_off),
                    int(window.col_off - bounds.col_off),
                )
                z[i : i + int(window.height), j : j + int(window.width)] = elevation(
                    src, window, ids
                )
                coverage = float(np.isfinite(z).mean())
                if not np.isfinite(z[radius, radius]) or coverage < FLOOR:
                    continue
                assert key in keys
                if key not in selected or coverage > selected[key][0]:
                    survey = ids[int(src.read(3, window=Window(col, row, 1, 1))[0, 0])]
                    selected[key] = coverage, survey, path, bounds, z
    for key, (fraction, survey, path, bounds, z) in sorted(selected.items()):
        stem = sha256("/".join(key).encode()).hexdigest()[:24]
        image, anomaly = thumbnail(z, 4, 4)
        cog, png, js = [OUT / (stem + s) for s in (".tif", ".png", ".json")]
        with rio.open(path) as src:
            affine = src.window_transform(bounds)
            if not cog.exists():
                write_cog(cog, src, bounds, z)
        with rio.open(cog) as src:
            assert (
                src.transform == affine
                and src.tags(ns="IMAGE_STRUCTURE")["LAYOUT"] == "COG"
            )
            assert np.array_equal(src.read(1), z, equal_nan=True)
        if not png.exists():
            image.save(png)
        with Image.open(png) as rendered:
            assert np.array_equal(np.asarray(rendered), np.asarray(image))
        axes = profile(z, anomaly, radius, radius, 4.0, 4.0)
        if not js.exists():
            save(js, axes)
        assert read(js) == axes
        pin = pins[path.name]
        yield {
            "source": key[0],
            "source_id": key[1],
            "catalogue_credit": CATALOGUE[key[0]],
            "product": "BlueTopo",
            "credit": CREDITS["BlueTopo"],
            "survey": survey,
            "url": pin["url"],
            "raster_sha256": pin["sha256"],
            "dx_m": 4.0,
            "dy_m": 4.0,
            "coverage": fraction,
            "chart_context_only": True,
            "png": png.name,
            "cog": cog.name,
            "cog_sha256": sha(cog),
            "profile": js.name,
            "png_sha256": sha(png),
            "profile_sha256": sha(js),
        }


def main():
    guard()
    OUT.mkdir(exist_ok=True)
    rows = list(entries())
    assert rows
    save_once(INDEX, rows)
    payload = {r[k] for r in rows for k in ["png", "cog", "profile"]}
    assert len(payload) == 3 * len(rows)
    assert {p.name for p in OUT.iterdir()} == payload | {"index.json"}
    old = read(PACKAGE / "gallery/index.json")
    old_keys = {(r["source"], r["source_id"]) for r in old}
    new_keys = {(r["source"], r["source_id"]) for r in rows}
    overlap = len(old_keys & new_keys)
    assert overlap in (0, len(rows))
    if overlap:
        assert all(r in old for r in rows)
    save_once(
        OUT.parent / "gallery.json",
        {
            "count": len(rows),
            "files": len(payload) + 1,
            "index_sha256": sha(INDEX),
            "inputs_sha256": sha(MANIFEST),
            "lock_sha256": sha(LOCK),
        },
    )
    guard()
    print("Verified official centres", len(rows), "already in package", overlap)


if __name__ == "__main__":
    main()
