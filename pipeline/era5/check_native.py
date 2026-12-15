"""Independent checks of the first and last synoptic wind fields at 0.25°."""
import json
from datetime import datetime

from .fetch import END, RAW, SHAPE, START, atomic, chunk_path, get, np, numcodecs, sha

BASE = "https://storage.googleapis.com/gcp-public-data-arco-era5/ar/full_37-1h-0p25deg-chunk-1.zarr-v3"
CHECK = RAW / "native"
TIMES = {START: "1981-01-01T00:00", END-1: "2010-12-31T18:00"}


def index(stamp):
    return int((datetime.fromisoformat(stamp) - datetime(1900, 1, 1)).total_seconds() / 3600)


def fetch():
    CHECK.mkdir(exist_ok=True)
    records = {}
    keys = [".zmetadata", "latitude/0", "longitude/0"]
    for stamp in TIMES.values():
        i = index(stamp)
        keys.append(f"time/{i // 67706}")
        keys.extend(f"10m_{uv}_component_of_wind/{i}.0.0" for uv in "uv")
    for key in keys:
        data, entry = get(BASE + "/" + key)
        atomic(CHECK / key.replace("/", "_"), data)
        records[key] = entry
    atomic(CHECK / "inventory.json", json.dumps(records, indent=2).encode())


def regrid(speed):
    """Conservative spherical overlap on nested 0.25°/1.5° grids including poles."""
    # Input latitude decreases, output latitude increases. At a longitude edge
    # half the weight belongs to each of the two adjacent coarse cells.
    x = np.arange(240)[:, None] * 6 + np.arange(-3, 4)
    zonal = np.average(speed[::-1, x % 1440], axis=2, weights=[.5, 1, 1, 1, 1, 1, .5])
    native = np.arange(721) * .25 - 90
    target = np.arange(121)[:, None] * 1.5 - 90
    hi = np.minimum(np.minimum(target + .75, native + .125), 90)
    lo = np.maximum(np.maximum(target - .75, native - .125), -90)
    w = np.maximum(0, np.sin(np.deg2rad(hi)) - np.sin(np.deg2rad(lo)))
    return (zonal.T @ w.T) / w.sum(axis=1)


def check():
    inventory = json.loads((CHECK / "inventory.json").read_bytes())
    for key, rec in inventory.items():
        if sha((CHECK / key.replace("/", "_")).read_bytes()) != rec["sha256"]:
            raise ValueError(f"Native sample mismatch {key}")

    def read(key, dtype="<f4"):
        return np.frombuffer(numcodecs.blosc.decompress((CHECK / key.replace("/", "_")).read_bytes()), dtype)

    meta = json.loads((CHECK / ".zmetadata").read_bytes())["metadata"]
    for uv in "uv":
        attrs = meta[f"10m_{uv}_component_of_wind/.zattrs"]
        if attrs["units"] != "m s**-1" or attrs["_ARRAY_DIMENSIONS"] != ["time", "latitude", "longitude"]:
            raise ValueError("Check native wind metadata")
    if meta["time/.zattrs"]["units"] != "hours since 1900-01-01 00:00:00":
        raise ValueError("Check native time units")
    np.testing.assert_array_equal(read("latitude/0"), 90 - np.arange(721) * .25)
    np.testing.assert_array_equal(read("longitude/0"), np.arange(1440) * .25)
    results = {}
    for t, stamp in TIMES.items():
        i = index(stamp)
        np.testing.assert_equal(read(f"time/{i // 67706}", "<i8")[i % 67706], i)
        u, v = [read(f"10m_{uv}_component_of_wind/{i}.0.0").reshape(721, 1440) for uv in "uv"]
        derived = regrid(np.hypot(u, v))
        source = np.frombuffer(numcodecs.blosc.decompress(chunk_path(t // 8).read_bytes()), "<f4")
        delta = np.abs(source.reshape(SHAPE)[t % 8] - derived)
        results[stamp] = dict(n=delta.size, mae_ms=float(delta.mean()), max_abs_ms=float(delta.max()))
        if not (delta.max() < .005 and delta.mean() < .001):
            raise ValueError(results)
    return dict(url=BASE, inventory_sha256=sha((CHECK / "inventory.json").read_bytes()), checks=results)


if __name__ == "__main__":
    if not (CHECK / "inventory.json").exists():
        fetch()
    print(check())
