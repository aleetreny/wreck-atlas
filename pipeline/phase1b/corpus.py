"""Local lossless archive of training patches. No georeferencing or proposal outputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import time

import numpy as np
import pyarrow as pa

from pipeline.acquire import atomic, sha
from pipeline.cloud.language import ROOT, key
from pipeline.cloud.worker import VOLUME

ARCHIVE = Path("data/restricted/seafloor_v2/background")
PROOF = Path("research/audits/metrics/v2/corpus.json")


def require(ok):
    if not ok:
        raise ValueError("Unexpected training corpus or disk state")


def inventory():
    files = {}
    for file in ROOT.glob("wreck-atlas-blue-*.json"):
        if file.name.endswith(".config.json"):
            continue
        for part in json.loads(file.read_bytes())["result"]["shards"]:
            name = part["file"]
            require(
                re.fullmatch(r"wreck-atlas-blue-[a-z-]+-\d{4}\.npz", name)
                and name not in files
                and part["n"] > 0
            )
            files[name] = part
    meta = json.loads((ROOT.parent / "seafloor_v2/ssl.json").read_bytes())
    token = key(
        json.dumps(
            {i: files[k]["sha256"] for i, k in enumerate(sorted(files))}, sort_keys=True
        )
    )
    require(
        len(files) == meta["shards"] == meta["shards_read"] == 133
        and sum(item["n"] for item in files.values())
        == meta["rows_in_opened_shards"]
        == 498623
        and token == meta["hashes_sha256"]
    )
    return files, token


def load(path):
    require(path.is_file() and not path.is_symlink())
    data = path.read_bytes()
    size = int.from_bytes(data[:8], "little")
    require(0 < size < 512 * 2**20)
    original = pa.decompress(
        data[8:], decompressed_size=size, codec="zstd", asbytes=True
    )
    require(len(original) == size)
    return original


def fetch(part, path):
    # Stream only the exact shards recorded by the GPU. No job or raw raster.
    import modal

    require(os.environ.get("MODAL_PROFILE") == "alejandrotreny100")
    volume = modal.Volume.from_name(VOLUME)
    for attempt in range(3):
        data = b"".join(volume.read_file("/ssl/" + part["file"]))
        if hashlib.sha256(data).hexdigest() == part["sha256"]:
            compressed = pa.Codec("zstd", compression_level=7).compress(
                data, asbytes=True
            )
            atomic(path, len(data).to_bytes(8, "little") + compressed)
            return
        time.sleep(2**attempt)
    raise ValueError("Incomplete volume read")


def inspect(part, mode):
    path = ARCHIVE / (part["file"] + ".zst8")
    if not path.exists() and mode == "fetch":
        fetch(part, path)
    data = load(path)
    require(hashlib.sha256(data).hexdigest() == part["sha256"])
    with np.load(io.BytesIO(data), allow_pickle=False) as arrays:
        require(
            sorted(arrays.files) == ["basin", "res", "z"]
            and arrays["basin"].item() == "US_external"
        )
        z = arrays["z"]
        r = arrays["res"]
        require(
            z.dtype == np.float32
            and z.shape == (part["n"], 64, 64)
            and r.shape == (len(z),)
            and np.isin(r, [2, 4]).all()
            and not np.isinf(z).any()
            and (np.isfinite(z).sum(axis=(1, 2)) >= 3892).all()
        )
    if mode == "restore":
        target = ARCHIVE.parent / "ssl" / part["file"]
        require(target.resolve() == target.absolute() and not target.is_symlink())
        if not target.exists():
            atomic(target, data)
        require(
            sha(target) == part["sha256"] and target.stat().st_mode & 0o777 == 0o600
        )
    return path.stat().st_size, len(data), sha(path), int((r == 2).sum())


def run(mode="check", pilot=False):
    os.umask(0o077)
    require(
        mode in {"fetch", "check", "restore"}
        and shutil.disk_usage(".").free >= 40 * 1024**3
    )
    files, token = inventory()
    if mode == "fetch":
        ARCHIVE.mkdir(exist_ok=True, mode=0o700)
    require(
        ARCHIVE.resolve() == ARCHIVE.absolute()
        and ARCHIVE.stat().st_mode & 0o777 == 0o700
    )
    parts = [files[k] for k in sorted(files)]
    if pilot:
        parts = parts[:1]
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = []
        for i, row in enumerate(pool.map(lambda part: inspect(part, mode), parts), 1):
            rows.append(row)
            if i % 20 == 0:
                print(i, "verified", flush=True)
    if not pilot:
        require(set(p.name for p in ARCHIVE.iterdir()) == {k + ".zst8" for k in files})
    result = dict(
        shards=len(rows),
        total=sum(n["n"] for n in parts),
        original_bytes=sum(r[1] for r in rows),
        archive_bytes=sum(r[0] for r in rows),
        two_metre=sum(r[3] for r in rows),
        compressed_sha256=key(json.dumps([r[2] for r in rows])),
        training_sha256=token,
    )
    print(result)
    if not pilot and mode == "fetch":
        atomic(PROOF, (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    elif not pilot:
        require(result == json.loads(PROOF.read_bytes()))
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("check", "fetch", "restore"))
    p.add_argument("--pilot", action="store_true")
    args = p.parse_args()
    run(args.mode, args.pilot)
