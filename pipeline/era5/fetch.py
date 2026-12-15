"""Fetch only wind speed and its axes. Repack losslessly to stay below 4 GiB."""
import base64
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw/era5"
OUT = ROOT / "data/interim/era5"
sys.path.insert(0, str(OUT / "deps"))

import numcodecs
import numpy as np
import requests

numcodecs.blosc.set_nthreads(1)
PACK = numcodecs.Blosc(cname="zstd", clevel=7, shuffle=1)
BASE = ("https://storage.googleapis.com/gcp-public-data-arco-era5/ar/"
        "1959-2022-6h-240x121_equiangular_with_poles_conservative.zarr")
CDS = "https://cds.climate.copernicus.eu/api/catalogue/v1/collections/reanalysis-era5-single-levels"
VAR = "10m_wind_speed"
SHAPE = (8, 240, 121)
# ARCO time[0] is +24 h from the CF origin 1959-01-01.
EPOCH = date(1959, 1, 2)
START, MID, END = [(date(y, 1, 1) - EPOCH).days * 4 for y in (1981, 1996, 2011)]
INDICES = range(START // 8, (END + 7) // 8)
LOCAL = threading.local()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path, data):
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_bytes(data)
    temp.replace(path)


def get(url):
    if not hasattr(LOCAL, "session"):
        LOCAL.session = requests.Session()
        LOCAL.session.trust_env = False
    for attempt in range(6):
        try:
            r = LOCAL.session.get(url, timeout=(10, 45))
            r.raise_for_status()
            data = r.content
            if url.startswith(BASE):
                checksum = base64.b64encode(hashlib.md5(data).digest()).decode()
                if "md5=" + checksum not in r.headers["x-goog-hash"]:
                    raise ValueError("GCS MD5 mismatch")
            return data, dict(sha256=sha(data), bytes=len(data),
                              generation=r.headers.get("x-goog-generation"),
                              accessed=r.headers["Date"])
        except (requests.RequestException, ValueError):
            if attempt == 5:
                raise
            time.sleep(2 ** attempt)


def axes():
    items = {}
    for key in ("cds.json", ".zmetadata", "latitude/0", "longitude/0",
                "time/1", "time/2", "time/3"):
        url = CDS if key == "cds.json" else BASE + "/" + key
        data, record = get(url)
        path = RAW / key.replace("/", "_")
        atomic(path, data)
        items[path.name] = dict(record, url=url)
    validate_axes()
    atomic(RAW / "axes.json", json.dumps(items, indent=2).encode())


def validate_axes():
    meta = json.loads((RAW / ".zmetadata").read_bytes())["metadata"]
    links = json.loads((RAW / "cds.json").read_bytes())["links"]
    if not any(x["rel"] == "license" and x["href"].endswith("/CC-BY-4.0") for x in links):
        raise ValueError("Check licensing before reuse")
    for name, shape, dtype, dims in (
        (VAR, SHAPE, "<f4", ["time", "longitude", "latitude"]),
        ("time", (23010,), "<i8", ["time"]),
        ("longitude", (240,), "<f8", ["longitude"]),
        ("latitude", (121,), "<f8", ["latitude"]),
    ):
        arr = meta[name + "/.zarray"]
        if (tuple(arr["chunks"]) != shape or arr["dtype"] != dtype or
                arr["order"] != "C" or arr["compressor"]["id"] != "blosc" or
                arr["filters"] or meta[name + "/.zattrs"]["_ARRAY_DIMENSIONS"] != dims):
            raise ValueError(f"Unexpected Zarr layout for {name}")
    if meta["time/.zattrs"]["units"] != "hours since 1959-01-01":
        raise ValueError("Unexpected time origin")

    def decode(key, dtype):
        return np.frombuffer(numcodecs.blosc.decompress((RAW / key).read_bytes()), dtype)

    np.testing.assert_allclose(decode("latitude_0", "<f8"), np.arange(121) * 1.5 - 90, atol=1e-10, rtol=0)
    np.testing.assert_allclose(decode("longitude_0", "<f8"), np.arange(240) * 1.5, atol=1e-10, rtol=0)
    hours = np.concatenate([decode("time_" + str(i), "<i8") for i in (1, 2, 3)])
    np.testing.assert_array_equal(hours[START-23010:END-23010], np.arange(START, END) * 6 + 24)


def land_mask():
    """Land fraction for diagnostics only. It never changes the wind fields."""
    meta = json.loads((RAW / ".zmetadata").read_bytes())["metadata"]
    if meta["land_sea_mask/.zattrs"]["_ARRAY_DIMENSIONS"] != ["longitude", "latitude"]:
        raise ValueError("Check mask axes")
    record = json.loads((RAW / "lsm.json").read_bytes())
    data = (RAW / "lsm.blosc").read_bytes()
    if sha(data) != record["sha256"]:
        raise ValueError("Land mask checksum mismatch")
    mask = np.frombuffer(numcodecs.blosc.decompress(data), "<f4").reshape(SHAPE[1:])
    if not (mask.min() == 0 and mask.max() == 1):
        raise ValueError("Invalid land fraction")
    return mask, record


def chunk_path(i):
    return RAW / f"{i}.blosc"


def download(i):
    key = f"{VAR}/{i}.0.0"
    payload, record = get(BASE + "/" + key)
    raw = numcodecs.blosc.decompress(payload)
    a = np.frombuffer(raw, dtype="<f4").reshape(SHAPE)
    if not (a.min() >= 0 and a.max() < 150):
        raise ValueError(f"Invalid wind speed in {key}")
    packed = PACK.encode(a)
    if PACK.decode(packed) != raw:
        raise ValueError(f"Lossy recompression in {key}")
    return packed, dict(record, key=key, raw_sha256=sha(raw),
                        packed_sha256=sha(packed), packed_bytes=len(packed))


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    log = RAW / "chunks.jsonl"
    if not (RAW / "axes.json").exists():
        axes()
    validate_axes()
    if not (RAW / "lsm.json").exists():
        url = BASE + "/land_sea_mask/0.0"
        data, entry = get(url)
        atomic(RAW / "lsm.blosc", data)
        atomic(RAW / "lsm.json", json.dumps(dict(entry, url=url), indent=2).encode())
    land_mask()
    done = {}
    if log.exists():
        for line in log.read_text().splitlines(keepends=True):
            if not line.endswith("\n"):  # interrupted final write
                continue
            row = json.loads(line)
            i = row["index"]
            if (i in INDICES and row["key"] == f"{VAR}/{i}.0.0" and chunk_path(i).exists()
                    and sha(chunk_path(i).read_bytes()) == row["packed_sha256"]):
                done[i] = row
        atomic(log, b"".join((json.dumps(r) + "\n").encode() for r in done.values()))
    pending = [i for i in INDICES if i not in done]
    used = sum(chunk_path(i).stat().st_size for i in done)
    with log.open("a") as output, ThreadPoolExecutor(max_workers=2) as workers:
        for pos in range(0, len(pending), 20):
            batch = pending[pos:pos+20]
            for i, (packed, record) in zip(batch, workers.map(download, batch), strict=True):
                if used + len(packed) > 3.83 * 2**30:
                    raise ValueError("Raw cache size limit")
                atomic(chunk_path(i), packed)
                used += len(packed)
                done[i] = dict(index=i, **record)
                print(json.dumps(done[i]), file=output, flush=True)
            print(f"{len(done)}/{len(INDICES)} objects, {used:,} cached bytes", flush=True)
    if set(done) != set(INDICES):
        raise ValueError("Unexpected entries in cache")
    atomic(log, b"".join((json.dumps(done[i]) + "\n").encode() for i in INDICES))


if __name__ == "__main__":
    main()
