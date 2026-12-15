"""Make public assets only from chart-centred bathymetry. No detector input path."""

import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image
from pyproj import Transformer
import rasterio as rio
from rasterio.transform import Affine
from scipy import ndimage

from pipeline import chart_assets
from pipeline.acquire import atomic, sha
from pipeline.cloud.language import ROOT, key
from pipeline.phase1b.measurements import observations
from pipeline.phase1b.queues import lines

V1 = ROOT / "base_v1"
WORK = ROOT / "gallery-build"
ASSETS = {"cog": "tif", "png": "png", "mesh": "i16", "profile": "json"}
CREDITS = {
    "BlueTopo": "NOAA Office of Coast Survey BlueTopo. CC0 measured contributors only.",
    "BAG": "NOAA National Ocean Service survey archived by NCEI.",
}


def json_bytes(data):
    return (
        json.dumps(
            data,
            allow_nan=False,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    ).encode()


def freeze():
    if not V1.exists():
        if shutil.disk_usage(".").free < 36 * 1024**3:
            raise RuntimeError("Headroom")
        source = Path("data/processed")
        for name, expected in chart_assets.INDEXES.items():
            chart_assets.load(source / name, expected)
        folder = V1.with_suffix(".next")
        shutil.copytree(source, folder)
        folder.rename(V1)


def legacy():
    freeze()
    for name, digest in chart_assets.INDEXES.items():
        for item in chart_assets.load(V1 / name, digest):
            f = V1 / name / item["cog"]
            if f.parent != V1 / name or f.is_symlink() or sha(f) != item["cog_sha256"]:
                raise ValueError("Legacy asset digest")
            yield dict(
                rid=item["source"] + ":" + str(item["source_id"]),
                product=item["product"],
                credit=item["credit"],
                survey=item["survey"],
                url=item["url"],
                sha=item["raster_sha256"],
                source_kind="multibeam",
                coverage=item["coverage"],
                dx=item["dx_m"],
                dy=item["dy_m"],
                id=item["survey"],
                input_file=f,
                index=None,
            )


def jobs(stages):
    for stage in stages:
        for receipt in sorted(ROOT.glob(f"wreck-atlas-{stage}-*.json")):
            if receipt.name.endswith(".config.json"):
                continue
            result = json.loads(receipt.read_bytes())["result"]
            if (
                not result.get("charts")
                and not result.get("ssl")
                and not result.get("packs")
            ):
                continue
            q = (
                ROOT
                / json.loads(receipt.with_suffix(".config.json").read_bytes())[
                    "options"
                ]["file"]
            )
            if sha(q) != result["input_sha256"]:
                raise ValueError("Changed input")
            requests = iter(lines(q))
            next(requests)
            jobs = {j["id"]: j for j in requests}
            dest = receipt.with_suffix("")
            if sha(dest / "tiles.gz") != result["tiles_sha256"]:
                raise ValueError("Invalid tile list")
            records = {r["id"]: r for r in lines(dest / "tiles.gz")}
            if len(records) != result["processed"] or not records.keys() <= jobs.keys():
                raise ValueError("Missing surveys")
            yield stage, receipt, result, jobs, records, dest


def cloud(stages):
    for _, receipt, result, requests, records, dest in jobs(stages):
        seen = 0
        for name, digest in sorted(result["packs"].items()):
            if not name.startswith("crops-"):
                continue
            f = dest / name
            if f.parent != dest or f.is_symlink() or sha(f) != digest:
                raise ValueError("Crops digest")
            with np.load(f, allow_pickle=False) as group:
                meta = json.loads(str(group["meta"]))
                if len(meta) + 1 != len(group.files):
                    raise ValueError("Invalid archive")
                for i, m in enumerate(meta):
                    job = requests[m["id"]]
                    rec = records[m["id"]]
                    if (
                        m["rid"] not in {t[0] for t in job["points"]}
                        or m["url"] != job["url"]
                        or m["product"] != job["product"]
                        or m["sha"] not in rec.get("files", [rec.get("sha")])
                    ):
                        raise ValueError("Unverified crop")
                    m.update(
                        index=i,
                        input_file=f,
                        dx=abs(m["transform"][0]),
                        dy=abs(m["transform"][4]),
                        credit=job.get("credit") or CREDITS[m["product"]],
                    )
                    m.setdefault("source_kind", "multibeam")
                    seen += 1
                    yield m
        if seen != result["charts"]:
            raise ValueError(f"Chart count {receipt.stem}")


def best(rows):
    """Prefer a supported centre, then finer measurement and completeness."""
    chosen = {}

    def rank(m):
        return (
            m["coverage"] < 0.5,
            m["source_kind"] != "multibeam",
            max(m["dx"], m["dy"]),
            -m["coverage"],
            m["id"],
        )

    for m in rows:
        if not (
            0 < m["coverage"] <= 1
            and 0.45 <= min(m["dx"], m["dy"])
            and max(m["dx"], m["dy"]) <= 5.06
        ):
            raise ValueError("Out of range")
        rid = m["rid"]
        if rid not in chosen or rank(m) < rank(chosen[rid]):
            chosen[rid] = m
    return chosen


def surface(m):
    path = m["input_file"]
    if m["index"] is None:
        with rio.open(path) as src:
            return src.read(1, masked=True).filled(np.nan), src.transform, src.crs
    with np.load(path, allow_pickle=False) as group:
        return group[f"z{m['index']}"], Affine(*m["transform"]), m["crs"]


@lru_cache(maxsize=160)
def projector(crs):
    return Transformer.from_crs(4326, crs, always_xy=True)


def validate(z, tr, crs, obs, m):
    h, w = z.shape
    if (
        z.dtype != np.float32
        or h % 2 != 1
        or w % 2 != 1
        or not np.isfinite(z[h // 2, w // 2])
        or np.isinf(z).any()
    ):
        raise ValueError("Centre or band")
    if abs(np.isfinite(z).mean() - m["coverage"]) > 1e-6 or not np.allclose(
        [tr.a, -tr.e], [m["dx"], m["dy"]]
    ):
        raise ValueError("Coverage or resolution")
    x, y = projector(str(crs)).transform(obs.lon, obs.lat)
    cx, cy = tr * (w / 2, h / 2)
    err = np.hypot(x - cx, y - cy)
    # Includes subpixel rounding and the GB datum transform on hosts without OSTN15.
    extra = 4.0 if str(crs) == "EPSG:27700" else 0.5
    if err > np.hypot(tr.a, tr.e) / 2 + extra:
        raise ValueError(f"Anchor offset {err:.2f} in {m['product']}")
    return float(err)


def relief(z, dx, dy):
    ok = np.isfinite(z)
    win = max(3, round(110 / dy)), max(3, round(110 / dx))
    ma = ndimage.uniform_filter(np.nan_to_num(z).astype("f8"), win) / np.maximum(
        ndimage.uniform_filter(ok.astype("f8"), win), 1.0e-5
    )
    residual = np.where(ok, z - ma, 0)
    gy, gx = np.gradient(np.where(ok, z, ma), dy, dx)
    light = (0.7 + 0.5 * (gy + gx)) / np.sqrt(1 + gx * gx + gy * gy)
    intensity = np.clip(
        0.5 + 0.28 * np.tanh(residual / 1.25) + 1.4 * (light - 0.7), 0, 1
    )
    rgb = 8 + np.stack(
        (237 * intensity, 24 + 205 * intensity, 46 + 151 * intensity), axis=-1
    )
    rgb[~ok] = 0
    image = Image.fromarray(np.dstack((rgb, 255 * ok)).astype("uint8"))
    if abs(dx - dy) > 1.0e-4:
        image = image.resize(
            (
                round(z.shape[1] * dx / min(dx, dy)),
                round(z.shape[0] * dy / min(dx, dy)),
            ),
            Image.Resampling.BILINEAR,
        )
    return image, residual


def mesh(z):
    ok = np.isfinite(z)
    lo, hi = float(z[ok].min()), float(z[ok].max())
    offset = (lo + hi) / 2
    scale = max((hi - lo) / 65534, 0.001)
    a = np.full(z.shape, -32768, "<i2")
    a[ok] = np.clip(
        np.rint((z[ok].astype("f8") - offset) / scale), -32767, 32767
    ).astype("<i2")
    return a.tobytes(), dict(
        rows=len(z), cols=z.shape[1], scale_m=scale, offset_m=offset, nodata=-32768
    )


def profile(z, rel, dx, dy, info):
    def cross(x, y, step):
        def values(d):
            return [
                round(float(v), 3) if keep else None
                for v, keep in zip(d, np.isfinite(x), strict=True)
            ]

        return dict(elevation_m=values(x), relative_m=values(y), step_m=step)

    a, b = np.array(z.shape) // 2
    return dict(
        west_east=cross(z[a], rel[a], dx),
        north_south=cross(z[:, b], rel[:, b], dy),
        mesh=info,
    )


@lru_cache(maxsize=128)
def bound_bag(crs):
    """GeoTIFF may omit a BAG's explicit transform to WGS84 even for a named EPSG CRS."""
    from pyproj import CRS

    source = CRS.from_user_input(crs)
    epsg = (
        source.source_crs.to_epsg()
        or {
            "UTM-16N-Nad83": 26916,
            "UTM-18N-Nad83": 26918,
            "UTM-19N-Nad83": 26919,
            "UTM-17N": 32617,
        }[source.source_crs.name]
    )
    if source.target_crs.to_epsg() != 4326:
        raise ValueError("Unexpected geodetic reference")
    return (
        f"EPSG:{epsg}",
        Transformer.from_crs(source, 4326, always_xy=True, allow_ballpark=False),
        Transformer.from_crs(4326, epsg, always_xy=True, allow_ballpark=False),
    )


def encode_bag(crs, tr, shape):
    # Change only the origin of this small window, never a sample, axis or spacing.
    # verify.py independently compares all pixel centres and the four corners.
    target, to_geo, to_grid = bound_bag(crs)
    h, w = shape
    x, y = tr @ (w / 2, h / 2)
    u, v = to_grid.transform(*to_geo.transform(x, y, errcheck=True), errcheck=True)
    distance = np.hypot(u - x, v - y)
    if not distance < 3:
        raise ValueError("Unexpected BAG datum shift")
    output = tr if distance < 0.0001 else Affine.translation(u - x, v - y) @ tr
    return target, output


def write(m, obs):
    z, tr, crs = surface(m)
    err = validate(z, tr, crs, obs, m)
    dx, dy = m["dx"], m["dy"]
    img, res = relief(z, dx, dy)
    raw, info = mesh(z)
    name = key("v2." + obs.rid)[:24]
    paths = {k: Path(name[:2]) / (name + "." + ext) for k, ext in ASSETS.items()}
    sections = profile(z, res, dx, dy, info)
    if m["product"] == "BAG" and str(crs).startswith("BOUNDCRS["):
        sections["source_grid"] = {"wkt": str(crs), "affine": list(tr)[:6]}
        crs, tr = encode_bag(crs, tr, z.shape)
        validate(z, tr, crs, obs, m)
    for k, data in [
        ("mesh", raw),
        ("profile", json_bytes(sections)),
    ]:
        atomic(WORK / paths[k], data)
    img.save(WORK / paths["png"], compress_level=6)
    with rio.open(
        WORK / paths["cog"],
        "w",
        driver="COG",
        width=z.shape[1],
        height=len(z),
        crs=crs,
        transform=tr,
        nodata=np.nan,
        dtype="float32",
        count=1,
        blocksize=128,
        compress="DEFLATE",
        predictor="FLOATING_POINT",
        overview_resampling="AVERAGE",
    ) as dst:
        dst.write(z, 1)
    row = dict(
        rid=obs.rid,
        source=obs.source,
        source_id=obs.source_id,
        coord_precision=obs.coord_precision,
        has_exact_coords=bool(obs.has_exact_coords),
        catalogue_credit=obs.attribution,
        credit=m["credit"],
        product=m["product"],
        survey=m.get("survey") or m["id"],
        dataset=m["id"],
        source_kind=m["source_kind"],
        datum=m.get("datum"),
        reprojected=m.get("reprojected"),
        url=m["url"],
        raster_sha256=m["sha"],
        dx_m=dx,
        dy_m=dy,
        coverage=m["coverage"],
        partial_coverage=m["coverage"] < 0.5,
        chart_context_only=True,
        centre_error_m=round(err, 3),
        **{k: str(p) for k, p in paths.items()},
        **{k + "_sha256": sha(WORK / p) for k, p in paths.items()},
    )
    return row


def run(stages):
    d = observations().set_index("rid", drop=False)
    rows = list(legacy()) + list(cloud(stages))
    chosen = best(rows)
    print(
        "candidates",
        len(rows),
        "unique",
        len(chosen),
        Counter(m["product"] for m in chosen.values()),
        flush=True,
    )
    if shutil.disk_usage(".").free < 35 * 1024**3:
        raise RuntimeError("Storage floor")
    results = []
    for rid, m in sorted(chosen.items()):
        obs = d.loc[rid]
        if obs.record_kind != "wreck_site" or not np.isfinite([obs.lat, obs.lon]).all():
            raise ValueError(f"Invalid {obs.record_kind} from {obs.source}")
        results.append(write(m, obs))
    atomic(WORK / "base.json", json_bytes(results))
    print(len(results), sum(r["partial_coverage"] for r in results))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--stages", nargs="+", default=["blue", "bag", "survey", "extra"])
    run(p.parse_args().stages)
