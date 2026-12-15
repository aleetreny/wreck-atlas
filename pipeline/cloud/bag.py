"""Concurrent, size-bounded NCEI gallery extraction. Never creates evaluation windows."""

import gzip
import hashlib
import json
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Condition

import numpy as np
import rasterio as rio
import requests

from .language import pack
from .sea import charts


def read_cut(src, w):
    """Use native HDF5 blocks, reading only intersecting pixels even at boundaries."""
    crop = w.intersection(rio.windows.Window(0, 0, src.width, src.height))
    z = np.full((int(w.height), int(w.width)), np.nan, dtype="float32")
    r, c = int(crop.row_off - w.row_off), int(crop.col_off - w.col_off)
    a = src.read(1, window=crop, masked=True, out_dtype="float32").filled(np.nan)
    a[(a >= 0) | (a < -11000)] = np.nan
    z[r : r + a.shape[0], c : c + a.shape[1]] = a
    return z


def extract(job, path, deadline):
    url = job["url"]
    if (
        job["product"] != "BAG"
        or job.get("ssl")
        or job.get("evaluation")
        or job["status"] != 200
        or not 0 < job["bytes"] < 5_000_000_000
        or not re.fullmatch(
            r"https://data\.ngdc\.noaa\.gov/platforms/ocean/nos/coast/H\d+-H\d+/H\d+/BAG/[a-zA-Z0-9_]+\.bag",
            url,
        )
        or not url.endswith("/" + job["id"] + ".bag")
    ):
        raise ValueError("Unverified BAG source")
    digest = hashlib.sha256()
    with requests.get(url, stream=True, timeout=(10, 45), allow_redirects=False) as res:
        if res.status_code != 200:
            raise ValueError(f"HTTP {res.status_code}")
        with open(path, "wb") as f:
            for chunk in res.iter_content(2**20):
                if time.monotonic() > deadline:
                    raise TimeoutError("Time limit")
                if f.tell() + len(chunk) > job["bytes"]:
                    raise ValueError("BAG larger than inventoried")
                digest.update(chunk)
                f.write(chunk)
            if f.tell() != job["bytes"]:
                raise ValueError("Truncated BAG")
    h = digest.hexdigest()
    with rio.open(path) as src:
        if src.driver != "BAG":
            raise ValueError("Unexpected format")
        skipped = int(
            not 0.45 <= src.res[0] <= 5.05 or abs(src.res[0] - src.res[1]) > 0.1
        )
        hits = (
            []
            if skipped
            else list(charts(src, job["points"], lambda w: read_cut(src, w)))
        )
    for m, _ in hits:
        m.update(
            id=job["id"],
            url=url,
            product="BAG",
            sha=h,
            source_kind="multibeam",
            datum="NCEI BAG native",
            reprojected=False,
            member=None,
        )
    return dict(
        id=job["id"],
        files=[h],
        raw=[h],
        gallery=len(hits),
        n_ssl=0,
        area=0.0,
        held=0,
        skipped_resolution=skipped,
        ea_missing=[],
        rejected=0,
        status=None,
    ), hits


def process(conf, out, volume):
    opts = conf["options"]
    q = Path("/work/in") / opts["file"]
    if hashlib.sha256(q.read_bytes()).hexdigest() != opts["sha"]:
        raise ValueError("Queue hash")
    with gzip.open(q) as f:
        _, *jobs = map(json.loads, f)
    stop = time.monotonic() + conf["seconds"] - 95
    budget = 11 * 1024**3
    lock = Condition()

    def work(job):
        nonlocal budget
        size = job["bytes"]
        if not 0 < size < 5_000_000_000:
            raise ValueError("Size bound")
        with lock:
            lock.wait_for(lambda: budget >= size)
            if time.monotonic() > stop:
                return None
            budget -= size
        try:
            with tempfile.TemporaryDirectory() as tmp:
                return extract(job, Path(tmp) / "input.bag", stop + 15)
        except Exception as exc:
            return dict(
                id=job["id"],
                error=type(exc).__name__,
                message=str(exc).split("http")[0][:90],
            ), []
        finally:
            with lock:
                budget += size
                lock.notify_all()

    records, packs = [], {}
    batch = int(opts["batch"])
    with ThreadPoolExecutor(max_workers=min(int(opts["threads"]), 8)) as pool:
        for i in range(0, len(jobs), batch):
            if time.monotonic() > stop:
                break
            store, meta = {}, []
            for item in pool.map(work, jobs[i : i + batch]):
                if item is None:
                    break
                row, hits = item
                records.append(row)
                for m, z in hits:
                    store["z" + str(len(meta))] = z
                    meta.append(m)
            if meta:
                p = out / f"crops-{i:06d}.npz"
                np.savez_compressed(p, meta=np.asarray(json.dumps(meta)), **store)
                packs[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
            pack(out / "progress.gz", records)
            volume.commit()
            if len(records) < i + batch:
                break
    digest = pack(out / "tiles.gz", records)
    volume.commit()
    return dict(
        input_sha256=opts["sha"],
        requested=len(jobs),
        processed=len(records),
        failed=sum("error" in r for r in records),
        charts=sum(r.get("gallery", 0) for r in records),
        projected_km2=0.0,
        ssl=0,
        shards=[],
        packs=packs,
        tiles_sha256=digest,
    )
