"""Append EA previews from public UKHO centres only. No detection inputs."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio as rio
from PIL import Image

from pipeline.uk_survey import survey
from pipeline.uk_survey.ea import MBES, approved, read, require

# isort: split

from acquire import GALLERY, save, sha
from gallery import CATALOGUE, FLOOR, RANGE, profile, thumbnail, write_cog

INDEX = GALLERY / "index.json"
PRODUCT = "EA"
CREDIT = (
    f"Anglian Coastal Monitoring, PM_1531 (2014), m ODN. Derived from Environment Agency "
    f"multibeam bathymetry. {survey.CREDIT} Open Government Licence v3.0. {survey.OGL}"
)
ASSETS = {"png": ".png", "profile": ".json", "cog": ".tif"}


def digest(rows):
    return hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, allow_nan=False, indent=2).encode()
    ).hexdigest()


def key(row):
    return row["source"], row["source_id"]


def check_files(rows):
    expected = {"index.json"}
    require(len({key(r) for r in rows}) == len(rows), "Duplicate gallery key")
    for row in rows:
        for kind in ASSETS:
            file = GALLERY / row[kind]
            require(
                file.parent == GALLERY
                and file.name not in expected
                and not file.is_symlink()
                and sha(file) == row[kind + "_sha256"],
                "Gallery file mismatch",
            )
            expected.add(file.name)
    require(expected == {p.name for p in GALLERY.iterdir()}, "Unindexed files")


def entry(stage, src, path, checksum, point):
    r, c = src.index(point.x, point.y)
    radius = round(RANGE / 0.5)
    side = 2 * radius + 1
    win = rio.windows.Window(c - radius, r - radius, side, side)
    z = src.read(1, window=win, boundless=True, fill_value=survey.NODATA)
    z[(z == survey.NODATA) | (z >= 0) | (z < -11000)] = np.nan
    fraction = float(np.isfinite(z).mean())
    require(
        fraction >= FLOOR and np.isfinite(z[radius, radius]), "Insufficient coverage"
    )
    stem = hashlib.sha256(("UKHO/" + point.Index).encode()).hexdigest()[:24]
    files = {kind: stage / (stem + ext) for kind, ext in ASSETS.items()}
    image, anomaly = thumbnail(z, *src.res)
    data = profile(z, anomaly, radius, radius, *src.res)
    if stage != GALLERY:
        write_cog(files["cog"], src, win, z)
        image.save(files["png"])
        save(files["profile"], data)

    with rio.open(files["cog"]) as saved:
        require(
            saved.tags(ns="IMAGE_STRUCTURE").get("LAYOUT") == "COG"
            and saved.overviews(1)
            and saved.crs == src.crs
            and saved.dtypes == ("float32",)
            and saved.transform == src.window_transform(win)
            and np.isnan(saved.nodata)
            and saved.index(point.x, point.y) == (radius, radius)
            and set(saved.tags()) <= {"AREA_OR_POINT"}
            and np.array_equal(saved.read(1), z, equal_nan=True),
            "COG mismatch",
        )
    with Image.open(files["png"]) as im:
        require(
            not im.info
            and im.mode == "RGBA"
            and np.array_equal(image, im)
            and np.array_equal(np.array(im)[:, :, 3] > 0, np.isfinite(z)),
            "PNG mismatch",
        )
    require(read(files["profile"]) == data, "Transect mismatch")
    result = {
        "source": "UKHO",
        "source_id": point.Index,
        "catalogue_credit": CATALOGUE["UKHO"],
        "product": PRODUCT,
        "credit": CREDIT,
        "survey": path.stem,
        "url": survey.LICENSE,
        "raster_sha256": checksum,
        "dx_m": 0.5,
        "dy_m": 0.5,
        "coverage": fraction,
        "chart_context_only": True,
    }
    for kind, file in files.items():
        result[kind] = file.name
        result[kind + "_sha256"] = sha(file)
    return result


def run(verify):
    original = sha(INDEX)
    rows = read(INDEX)
    base = [r for r in rows if r["product"] != PRODUCT]
    before = read(MBES / "metrics.json")["gallery_index_sha256"]
    require(
        digest(base) == before,
        "Different base gallery. Preserve it and check the release.",
    )
    check_files(rows)
    with TemporaryDirectory(dir=survey.OUT) as tmp:
        stage = GALLERY if verify else Path(tmp)
        additions = []
        for path, records in approved().values():
            checksum = sha(path)
            with rio.open(path) as src:
                for point in records.itertuples():
                    additions.append(entry(stage, src, path, checksum, point))
        merged = sorted(base + additions, key=key)
        require(
            all(set(r) == set(base[0]) for r in additions)
            and len(set(map(key, merged))) == len(merged),
            "Gallery schema or key conflict",
        )
        require(rows == base or rows == merged, "Unexpected EA entries")
        require(sha(INDEX) == original, "Concurrent index change")
        if not verify and rows == base:
            require(
                all(not (GALLERY / p.name).exists() for p in stage.iterdir()),
                "Asset conflict",
            )
            for p in stage.iterdir():
                p.replace(GALLERY / p.name)
            save(INDEX, merged)
    require(read(INDEX) == merged, "EA index mismatch")
    check_files(merged)
    summary = {
        "product": PRODUCT,
        "source": "UKHO",
        "added": len(additions),
        "total": len(merged),
        "base_sha256": before,
        "index_sha256": sha(INDEX),
        "min_coverage": min(r["coverage"] for r in additions),
        "max_coverage": max(r["coverage"] for r in additions),
        "bytes": sum(
            (GALLERY / r[k]).stat().st_size for r in additions for k in ASSETS
        ),
    }
    report = survey.OUT / "gallery.json"
    if verify:
        require(summary == read(report), "Gallery replay drift")
    else:
        save(report, summary)
    print(summary)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--verify", action="store_true")
    with rio.Env(GDAL_CACHEMAX=128 * 1024**2):
        run(args.parse_args().verify)
