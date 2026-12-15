"""Extract measured backgrounds and chart-centred crops on ephemeral cloud disks."""

import concurrent.futures
import gzip
import hashlib
import json
import math
from pathlib import Path
import tempfile
import time
import xml.etree.ElementTree as ET

from pipeline.cloud.blue_jobs import campaign, sources
from pipeline.cloud.language import pack


def download(url, path, sha=None):
    import requests

    if not url.startswith(
        (
            "https://noaa-ocs-nationalbathymetry-pds.s3.amazonaws.com/BlueTopo/",
            "https://data.ngdc.noaa.gov/",
            "https://www.ngdc.noaa.gov/",
            "https://noaa-nos-bag-pds.s3.amazonaws.com/",
        )
    ):
        raise ValueError("Unknown download origin")
    for attempt in range(3):
        try:
            h = hashlib.sha256()
            with requests.get(
                url, stream=True, timeout=(10, 60), allow_redirects=False
            ) as r:
                if r.status_code in {401, 403}:
                    raise PermissionError("Access refused")
                if r.status_code != 200:
                    raise ValueError(f"HTTP {r.status_code}")
                with path.open("wb") as f:
                    for b in r.iter_content(2**20):
                        h.update(b)
                        f.write(b)
                        if f.tell() > 3 * 1024**3:
                            raise ValueError("File cap")
            if sha and h.hexdigest() != sha.lower():
                raise ValueError("Checksum mismatch")
            return h.hexdigest()
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise
            time.sleep(1 + attempt)


def background(z, step=28):
    import numpy as np

    if min(z.shape) < 64:
        return np.empty((0, 64, 64), dtype="float32")
    view = np.lib.stride_tricks.sliding_window_view(z, (64, 64))[::step, ::step]
    mask = np.isfinite(z).astype("int32")
    ii = np.pad(
        mask.cumsum(0, dtype=np.int32).cumsum(1, dtype=np.int32), ((1, 0), (1, 0))
    )
    cnt = (
        ii[64::step, 64::step]
        - ii[:-64:step, 64::step]
        - ii[64::step, :-64:step]
        + ii[:-64:step, :-64:step]
    )
    return view[cnt >= math.ceil(0.95 * 4096)]


def charts(src, points, read, ids=None):
    from pyproj import CRS, Transformer
    from rasterio.windows import Window
    import numpy as np

    crs = CRS(src.crs)
    crs = crs.sub_crs_list[0] if crs.is_compound else crs
    if not crs.is_projected or abs(crs.axis_info[0].unit_conversion_factor - 1) > 0.001:
        raise ValueError("Must be metric")
    dx, dy = map(abs, src.res)
    if (
        not 0.45 <= dx <= 5.05
        or abs(dx - dy) > 0.1
        or src.transform.b
        or src.transform.d
    ):
        raise ValueError("Resolution")
    mapper = Transformer.from_crs(4326, crs, always_xy=True)
    for rid, lon, lat in points:
        x, y = mapper.transform(lon, lat)
        if not (
            src.bounds.left <= x < src.bounds.right
            and src.bounds.bottom < y <= src.bounds.top
        ):
            continue
        r, c = src.index(x, y)
        radius = 64 if dx > 1 else 96
        window = Window(c - radius, r - radius, 2 * radius + 1, 2 * radius + 1)
        z = read(window)
        frac = float(np.isfinite(z).mean())
        if not np.isfinite(z[radius, radius]) or frac < 0.1:
            continue
        survey = ids[0][int(ids[1][r, c])] if ids is not None else ""
        yield (
            dict(
                rid=rid,
                crs=crs.to_string(),
                transform=list(src.window_transform(window))[:6],
                coverage=frac,
                survey=survey,
            ),
            z,
        )


def blue(job, tmp, blocked):
    import rasterio as rio
    import numpy as np
    from rasterio.warp import transform_bounds

    xml = tmp / "info.xml"
    download(job["xml_url"], xml, job["xml_sha"])
    entries = list(sources(ET.parse(xml)))
    if sum(x[2] for x in entries) != job["nominal"]:
        raise ValueError("Contribution count")
    allowed = {i: s for i, s, n in entries}
    f = tmp / "original.tif"
    checksum = download(job["url"], f, job["sha"])
    with rio.open(f) as src:
        z = src.read(1, masked=True).filled(np.nan)
        code = src.read(3)
        bounds = transform_bounds(src.crs, 4326, *src.bounds)
        x, y = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
        lake = -93 < x < -74 and 41 < y < 50
        z[
            (z >= (250 if lake else 0)) | (z < -11000) | ~np.isin(code, list(allowed))
        ] = np.nan

        def cut(w):
            r, c = int(w.row_off), int(w.col_off)
            a, b = int(w.height), int(w.width)
            data = np.full((a, b), np.nan, np.float32)
            r0, c0 = max(r, 0), max(c, 0)
            r1, c1 = min(r + a, z.shape[0]), min(c + b, z.shape[1])
            data[r0 - r : r1 - r, c0 - c : c1 - c] = z[r0:r1, c0:c1]
            return data

        gallery = (
            list(charts(src, job["points"], cut, (allowed, code)))
            if job["points"]
            else []
        )
        res = src.res[0]
        if abs(res - job["res"]) > 0.01:
            raise ValueError("Native resolution changed")
        pixels = int(np.isfinite(z).sum())
        patches = None
        if job["ssl"]:
            drop = [i for i, s in allowed.items() if campaign(s) in blocked]
            if drop:
                z[np.isin(code, drop)] = np.nan
            patches = background(z)
        return (
            dict(
                id=job["id"],
                sha=checksum,
                pixels=pixels,
                res=res,
                area=pixels * res**2 / 1e6,
                n_ssl=0 if patches is None else len(patches),
            ),
            gallery,
            patches,
        )


def transfer_windows(src, job, centres, count):
    """A 4 m common grid, without proposal selection or detections. Up to 3 windows per job."""
    import numpy as np
    from pyproj import Transformer
    from rasterio.transform import from_origin
    from rasterio.warp import reproject, Resampling
    import rasterio as rio

    if not job.get("evaluation") or max(src.res) > 4.05 or count <= 0:
        return
    prod = job["product"]
    epsg = (
        2193
        if prod.startswith("NZ")
        else 27700
        if prod.startswith("UK")
        else 32629
        if prod == "INFOMAR"
        else 3577
    )
    mapper = Transformer.from_crs(src.crs, epsg, always_xy=True)
    # The midpoint is unconditional. One chart stratum per fixed block, no peak test.
    a, b, c, d = src.bounds
    xy = [((a + c) / 2, (b + d) / 2)]
    for m, _ in centres:
        tr = m["transform"]
        xy.append((tr[2] + tr[0] * (len(_) / 2), tr[5] + tr[4] * (len(_) / 2)))
    seen = set()
    for j, (x, y) in enumerate(xy):
        x, y = mapper.transform(x, y)
        if not math.isfinite(x + y):
            continue
        col, row = math.floor(x / 2048), math.floor(y / 2048)
        if (col, row) in seen:
            continue
        seen.add((col, row))
        dst = np.full((512, 512), np.nan, np.float32)
        reproject(
            rio.band(src, 1),
            dst,
            dst_crs=f"EPSG:{epsg}",
            dst_nodata=np.nan,
            dst_transform=from_origin(col * 2048, (row + 1) * 2048, 4, 4),
            resampling=Resampling.bilinear,
            num_threads=1,
        )
        if np.isfinite(dst).sum() < 4096:
            continue
        yield dict(epsg=epsg, col=col, row=row, stratum="site" if j else "area"), dst
        count -= 1
        if not count:
            break


def external(job, tmp):
    import rasterio as rio
    import numpy as np

    receipt = {}
    if job["product"] == "BAG":
        f = tmp / "original.bag"
        h = download(job["url"], f)
        files = [
            (
                f,
                dict(
                    sha256=h, vertical_datum="NCEI BAG native", source_kind="multibeam"
                ),
            )
        ]
        receipt["downloads"] = [{"sha256": h}]
    else:
        from pipeline.survey_v2.cloud import iter_rasters

        files = iter_rasters(
            job,
            str(tmp),
            return_meta=True,
            receipt_out=receipt,
            threads=1,
            timeout=(12.0, 65.0),
            max_retries=2,
        )
    gallery = []
    hashes = []
    windows = []
    area = 0.0
    skipped = 0
    for file, meta in files:
        h = meta["sha256"]
        hashes.append(h)
        with rio.open(file) as src:
            if not 0.45 <= src.res[0] <= 5.05 or abs(src.res[0] - src.res[1]) > 0.1:
                skipped += 1
                continue

            def cut(w):
                z = src.read(
                    1, window=w, boundless=True, masked=True, out_dtype="float32"
                ).filled(np.nan)
                z[(z >= 0) | (z < -11000)] = np.nan
                return z

            hits = list(charts(src, job["points"], cut))
            for m, z in hits:
                m.update(
                    sha=h,
                    source_kind=meta["source_kind"],
                    datum=meta.get("vertical_datum"),
                    reprojected=meta.get("reprojected", False),
                    member=meta.get("member"),
                )
                gallery.append((m, z))
            for m, z in transfer_windows(src, job, hits, 3 - len(windows)):
                m.update(
                    id=job["id"],
                    sha=h,
                    product=job["product"],
                    kind=meta["source_kind"],
                    year=job.get("year"),
                )
                windows.append((m, z))
            area += float(meta.get("area_km2_valid", 0))
    record = dict(
        id=job["id"],
        files=hashes,
        n_ssl=0,
        area=area,
        held=len(windows),
        raw=[r["sha256"] for r in receipt.get("downloads", []) if r.get("sha256")],
        skipped_resolution=skipped,
        ea_missing=receipt.get("ea_missing_expected", []),
        rejected=len(receipt.get("rejected_members", [])),
        status=receipt.get("status"),
    )
    return record, gallery, None, windows


def process(conf, out, volume):
    import numpy as np

    opts = conf["options"]
    file = Path("/work/in") / opts["file"]
    if hashlib.sha256(file.read_bytes()).hexdigest() != opts["sha"]:
        raise ValueError("Corrupt survey input")
    settings, *jobs = [json.loads(s) for s in gzip.open(file)]
    blocked = set(settings["blocked"])
    start = time.monotonic()
    root = Path("/work/ssl")
    root.mkdir(exist_ok=True)
    prefix = conf["name"]

    def one(job):
        try:
            with tempfile.TemporaryDirectory() as d:
                if job["product"] == "BlueTopo":
                    return (*blue(job, Path(d), blocked), [])
                return external(job, Path(d))
        except Exception as e:
            return (
                dict(
                    id=job["id"],
                    error=type(e).__name__,
                    message=str(e).split("http")[0][:105],
                ),
                [],
                None,
                [],
            )

    records = []
    patches = []
    resolutions = []
    shards = []
    packs = {}
    areas = 0
    rows = 0
    last = 0

    def flush():
        if not patches:
            return
        p = root / f"{prefix}-{len(shards):04d}.npz"
        np.savez(
            p,
            z=np.concatenate(patches),
            res=np.concatenate(resolutions),
            basin=np.array("US_external"),
        )
        with p.open("rb") as stream:
            h = hashlib.file_digest(stream, "sha256").hexdigest()
        shards.append(dict(file=p.name, n=sum(map(len, patches)), sha256=h))
        patches.clear()
        resolutions.clear()

    n = opts.get("batch", 48)
    with concurrent.futures.ThreadPoolExecutor(
        max_workers=opts.get("threads", 8)
    ) as pool:
        for i in range(0, len(jobs), n):
            if time.monotonic() - start > conf["seconds"] - max(25, last * 1.8 + 10):
                break
            t = time.monotonic()
            store = {}
            meta = []
            window_meta = []
            window_data = {}
            for j, (stat, charts_out, bg, windows) in enumerate(
                pool.map(one, jobs[i : i + n])
            ):
                record = jobs[i + j]
                stat["gallery"] = len(charts_out)
                records.append(stat)
                areas += stat.get("area", 0.0)
                for row, z in charts_out:
                    row.update(
                        id=record["id"], url=record["url"], product=record["product"]
                    )
                    if "sha" not in row:
                        row["sha"] = stat["sha"]
                    store["z" + str(len(meta))] = z
                    meta.append(row)
                for m, img in windows:
                    window_data["z" + str(len(window_meta))] = img
                    window_meta.append(m)
                if bg is not None and len(bg):
                    patches.append(bg)
                    resolutions.append(np.full(len(bg), stat["res"], np.float32))
                    if sum(map(len, patches)) >= 3072:
                        flush()
            if window_meta:
                p = out / f"windows-{i:06d}.npz"
                np.savez_compressed(
                    p, meta=np.asarray(json.dumps(window_meta)), **window_data
                )
                with p.open("rb") as stream:
                    packs[p.name] = hashlib.file_digest(stream, "sha256").hexdigest()
            if meta:
                p = out / f"crops-{i:06d}.npz"
                np.savez_compressed(p, meta=np.asarray(json.dumps(meta)), **store)
                with p.open("rb") as stream:
                    packs[p.name] = hashlib.file_digest(stream, "sha256").hexdigest()
                rows += len(meta)
            if (i // n) % 8 == 7:
                pack(out / "progress.gz", records)
                volume.commit()
            last = time.monotonic() - t
        flush()
    record_sha = pack(out / "tiles.gz", records)
    volume.commit()
    return dict(
        input_sha256=opts["sha"],
        requested=len(jobs),
        processed=len(records),
        failed=sum("error" in r for r in records),
        charts=rows,
        projected_km2=areas,
        ssl=sum(s["n"] for s in shards),
        shards=shards,
        packs=packs,
        tiles_sha256=record_sha,
    )
