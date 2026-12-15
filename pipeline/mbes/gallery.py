"""Strictly chart-centred gallery. No model results or snapped positions are read."""

import json
from collections import Counter
from hashlib import sha256

import numpy as np
import rasterio as rio
from acquire import GALLERY, POINTS, RAW, WORK, save, sha
from grid import eligibility, horizontal, inputs, mapper, points, read, region
from PIL import Image
from rasterio.windows import Window
from scipy import ndimage as ndi

FLOOR = 0.50
RANGE = 144
CREDITS = {
    "BlueTopo": "Derived from NOAA Office of Coast Survey BlueTopo. CC0 contributors only.",
    "NCEI": "NOAA National Ocean Service hydrographic survey, archived by NOAA NCEI.",
    "INFOMAR": "Adapted from INFOMAR. Contains Irish Public Sector Data (Geological Survey Ireland & Marine Institute) licensed under a Creative Commons Attribution 4.0 International (CC BY 4.0) licence. https://creativecommons.org/licenses/by/4.0/",
}
CATALOGUE = {
    "AWOIS": "NOAA Office of Coast Survey AWOIS",
    "ENC": "NOAA Office of Coast Survey ENC",
    "UKHO": "Contains public sector information, licensed under the Open Government Licence v3.0, from the UK Hydrographic Office",
    "INFOMAR": CREDITS["INFOMAR"],
}


def charts(src, basin, df):
    # Preselect in geographic coordinates to avoid transformations outside the UTM domain.
    west, south, east, north = rio.warp.transform_bounds(
        horizontal(src), 4326, *src.bounds
    )
    subset = df[df.lon.between(west, east) & df.lat.between(south, north)]
    if subset.empty:
        return
    xx, yy = mapper(4326, horizontal(src)).transform(
        subset.lon.values, subset.lat.values
    )
    rr, cc = rio.transform.rowcol(src.transform, xx, yy)
    for record, r, c in zip(subset.itertuples(), rr, cc):
        if r >= 0 and c >= 0 and r < src.height and c < src.width:
            yield record, r, c


def thumbnail(z, dx, dy):
    good = np.isfinite(z)
    # Weighted local mean excludes nodata. Keep gaps transparent.
    window = (round(110 / dy), round(110 / dx))
    mean = ndi.uniform_filter(np.nan_to_num(z), window) / np.maximum(
        ndi.uniform_filter(good.astype("f4"), window), 1e-4
    )
    anomaly = np.nan_to_num(z - mean)
    gy, gx = np.gradient(np.where(good, z, mean), dy, dx)
    shade = (0.7 + 0.5 * (gy + gx)) / np.sqrt(1 + gx * gx + gy * gy)
    contrast = np.clip(0.5 + 0.28 * np.tanh(anomaly / 1.25) + 1.4 * (shade - 0.7), 0, 1)
    rgb = (
        np.array([8, 32, 54])
        + (np.array([245, 237, 205]) - [8, 32, 54]) * contrast[:, :, None]
    )
    rgb[~good] = 0
    image = Image.fromarray(np.dstack((rgb, good * 255)).astype(np.uint8))
    # Display with square metric pixels even when the source grid is rectangular.
    target = round(2 * RANGE / min(dx, dy)) + 1
    return image.resize((target, target), Image.Resampling.BILINEAR), anomaly


def profile(z, anomaly, rx, ry, dx, dy):
    def values(x, mask):
        return [round(float(v), 3) if ok else None for v, ok in zip(x, mask)]

    def transect(x, y, step):
        mask = np.isfinite(x)
        return {
            "step_m": step,
            "elevation_m": values(x, mask),
            "relative_m": values(y, mask),
        }

    return {
        "west_east": transect(z[ry], anomaly[ry], dx),
        "north_south": transect(z[:, rx], anomaly[:, rx], dy),
    }


def write_cog(file, src, bounds, z):
    """Only the official chart pixel determines the georeferencing, including padded edges."""
    tmp = file.with_suffix(".tmp")
    try:
        with rio.open(
            tmp,
            "w",
            driver="COG",
            width=z.shape[1],
            height=z.shape[0],
            crs=horizontal(src),
            transform=src.window_transform(bounds),
            nodata=np.nan,
            dtype="float32",
            count=1,
            blocksize=128,
            compress="DEFLATE",
            predictor="FLOATING_POINT",
            overview_resampling="AVERAGE",
        ) as dst:
            dst.write(z, 1)
        tmp.replace(file)
    finally:
        tmp.unlink(missing_ok=True)


def base_digest():
    rows = json.loads((GALLERY / "index.json").read_bytes())
    base = [r for r in rows if r["product"] != "EA"]
    return sha256(
        json.dumps(base, ensure_ascii=False, allow_nan=False, indent=2).encode()
    ).hexdigest()


def generate():
    index = GALLERY / "index.json"
    previous = json.loads(index.read_bytes()) if index.exists() else []
    extras = [r for r in previous if r["product"] == "EA"]
    for row in extras:
        for k in ["cog", "profile", "png"]:
            file = GALLERY / row[k]
            if (
                file.parent != GALLERY
                or file.is_symlink()
                or sha(file) != row[k + "_sha256"]
            ):
                raise ValueError("Invalid supplemental asset")
    df = points()
    paths = [
        p for p in inputs(True) if not p.name.startswith(("au_", "depth_"))
    ] + sorted(RAW.glob("*.bag"))
    entries = {}
    unmasked = set()
    measured = set()
    support = {}
    for path in paths:
        source = {".tiff": "BlueTopo", ".bag": "NCEI", ".tif": "INFOMAR"}[path.suffix]
        allowed = eligibility(path) if source == "BlueTopo" else None
        raw = (
            path if path.parent == RAW else RAW / (path.stem.rsplit("_", 1)[0] + ".zip")
        )
        receipt = json.loads(raw.with_name(raw.name + ".json").read_bytes())
        with rio.open(path) as src:
            basin = region(path, src)
            dx, dy = src.res
            if not (
                0.5 <= min(dx, dy) and max(dx, dy) <= 4 and horizontal(src).is_projected
            ):
                continue
            rx, ry = round(RANGE / dx), round(RANGE / dy)
            for point, r, c in charts(src, basin, df):
                key = (point.source, point.source_id)
                unmasked.add(key)
                bounds = Window(c - rx, r - ry, 2 * rx + 1, 2 * ry + 1)
                w = bounds.intersection(Window(0, 0, src.width, src.height))
                z = np.full((2 * ry + 1, 2 * rx + 1), np.nan, dtype="f4")
                ro, co = (
                    int(w.row_off - bounds.row_off),
                    int(w.col_off - bounds.col_off),
                )
                z[ro : ro + int(w.height), co : co + int(w.width)] = read(
                    src, w, allowed
                )
                if not np.isfinite(z[ry, rx]):
                    continue
                measured.add(key)
                fraction = float(np.isfinite(z).mean())
                if fraction < FLOOR:
                    continue
                support.setdefault(source, set()).add(key)
                if key in entries and (
                    entries[key]["dx_m"] * entries[key]["dy_m"],
                    -entries[key]["coverage"],
                ) <= (dx * dy, -fraction):
                    continue
                credit = path.stem
                if allowed is not None:
                    ids = src.read(3, window=Window(c, r, 1, 1))
                    credit = allowed[int(ids[0, 0])]
                name = sha256(("/".join(key)).encode()).hexdigest()[:24]
                image, anomaly = thumbnail(z, dx, dy)
                png = GALLERY / (name + ".png")
                js = GALLERY / (name + ".json")
                cog = GALLERY / (name + ".tif")
                write_cog(cog, src, bounds, z)
                image.save(png)
                save(js, profile(z, anomaly, rx, ry, dx, dy))
                entries[key] = {
                    "source": key[0],
                    "source_id": key[1],
                    "catalogue_credit": CATALOGUE[key[0]],
                    "product": source,
                    "credit": CREDITS[source],
                    "survey": credit,
                    "url": receipt["url"],
                    "raster_sha256": receipt["sha256"],
                    "dx_m": dx,
                    "dy_m": dy,
                    "coverage": fraction,
                    "chart_context_only": True,
                    "png": png.name,
                    "cog": cog.name,
                    "cog_sha256": sha(cog),
                    "profile": js.name,
                    "png_sha256": sha(png),
                    "profile_sha256": sha(js),
                }
    rows = [entries[k] for k in sorted(entries)]
    if extras and rows != [r for r in previous if r["product"] != "EA"]:
        raise ValueError(
            "Base changed under EA extension. Rebuild in a fresh release directory"
        )
    combined = sorted(rows + extras, key=lambda r: (r["source"], r["source_id"]))
    save(index, combined)
    # Delete only obsolete files owned by this generator.
    known = {r[k] for r in combined for k in ("png", "profile", "cog")}
    for suffix in ("png", "json", "tif"):
        for file in GALLERY.glob("?" * 24 + "." + suffix):
            if file.name not in known and all(
                c in "0123456789abcdef" for c in file.stem
            ):
                file.unlink()
    report = {
        "points_sha256": sha(POINTS),
        "covered_bounds": len(unmasked),
        "measured_center": len(measured),
        "previews": len(rows),
        "product": Counter(v["product"] for v in rows),
        "catalogue": Counter(v["source"] for v in rows),
        "eligible": {key: len(v) for key, v in support.items()},
    }
    save(WORK / "gallery.json", report)
    print(report)


if __name__ == "__main__":
    with rio.Env(GDAL_CACHEMAX=192 * 1024**2):
        generate()
