"""Exact 6-hourly ERA5 wind extremes on the fixed WreckAtlas H3 key sets."""
import json
import platform

from . import check_native
from .fetch import (BASE, END, INDICES, MID, OUT, RAW, ROOT, SHAPE, START, VAR,
                    atomic, chunk_path, land_mask, np, numcodecs, sha, validate_axes)

import h3
import pyarrow as pa
import pyarrow.parquet as pq

pa.set_cpu_count(1)
pa.set_io_thread_count(1)

FIELDS = ("era5_wind10_p99_ms", "era5_wind10_ge17p2_frac")
THRESHOLD = 17.2
INPUTS = {"r4": "h3_r4_ocean_features.parquet", "r5": "h3_r5_coastal_features.parquet"}
CREDIT = (
    "Hersbach et al. (2017), Complete ERA5, ECMWF / Copernicus Climate Change Service "
    "(C3S) Climate Data Store. C3S (2018), ERA5 single levels, doi:10.24381/cds.adbb2d47. "
    "Via Google Research, Carver & Merose (2023), ARCO-ERA5. "
    "Contains modified Copernicus Climate Change Service information (2022). "
    "Neither the European Commission nor ECMWF is responsible for any use that may be "
    "made of the Copernicus information or data it contains."
)


def inventory():
    validate_axes()
    axes = json.loads((RAW / "axes.json").read_bytes())
    for key, rec in axes.items():
        if sha((RAW / key).read_bytes()) != rec["sha256"]:
            raise ValueError(f"Metadata digest mismatch for {key}")
    rows = [json.loads(line) for line in (RAW / "chunks.jsonl").read_text().splitlines()]
    if [r["index"] for r in rows] != list(INDICES):
        raise ValueError("Incomplete, duplicated or unordered wind chunks")
    for r in rows:
        if r["key"] != f"{VAR}/{r['index']}.0.0":
            raise ValueError("Unexpected variable or index")
    return rows


def read_chunk(record):
    i = record["index"]
    data = chunk_path(i).read_bytes()
    if sha(data) != record["packed_sha256"]:
        raise ValueError(f"Compressed cache changed at {i}")
    raw = numcodecs.blosc.decompress(data)
    if sha(raw) != record["raw_sha256"]:
        raise ValueError(f"Original numeric bytes changed at {i}")
    wind = np.frombuffer(raw, dtype="<f4").reshape(SHAPE)
    if not (wind.min() >= 0 and wind.max() < 150):
        raise ValueError(f"Missing or nonphysical wind in {i}")
    return wind


def batches(rows, start, end, batch_size=96):
    """Read only [start,end), including when the interval cuts a chunk in two."""
    for offset in range(start, end, 8 * batch_size):
        stop = min(end, offset + 8 * batch_size)
        block = np.empty((stop - offset, *SHAPE[1:]), dtype=np.float32)
        for i in range(offset // 8, (stop + 7) // 8):
            lo, hi = max(offset, 8*i), min(stop, 8*i+8)
            block[lo-offset:hi-offset] = read_chunk(rows[i-INDICES.start])[lo-8*i:hi-8*i]
        yield block


def upper_k(n):
    # Type 7 p99 uses ranks floor((n-1)*0.99) and ceil((n-1)*0.99) from zero.
    return n - (n-1)*99//100


def reduce_blocks(blocks, keep):
    """Exact upper order statistics and threshold counts with bounded RAM."""
    count = 0
    tail = None
    hits = 0
    for block in blocks:
        count += len(block)
        hits += (block >= THRESHOLD).sum(axis=0, dtype=np.int32)
        values = np.moveaxis(block, 0, -1)
        merged = (np.ascontiguousarray(values) if tail is None
                  else np.concatenate((tail, values), axis=-1))
        if merged.shape[-1] > keep:
            merged.partition(-keep, axis=-1)
        tail = merged[..., -keep:].copy()
    return count, hits, tail


def fields(n, hits, tail):
    q_index, hundredths = divmod((n - 1) * 99, 100)
    lo = tail.shape[-1] + q_index - n
    if lo < 0:
        raise ValueError("Too few retained ranks")
    hi = lo + int(hundredths > 0)
    tail.partition((lo, hi), axis=-1)
    a = tail[..., lo].astype(float)
    p99 = a + (tail[..., hi] - a) * (hundredths / 100)
    return np.stack([p99, hits / n])


def climatology(rows):
    split = []
    for start, end in ((START, MID), (MID, END)):
        stats = reduce_blocks(batches(rows, start, end), upper_k(END - START))
        if stats[0] != end - start:
            raise ValueError("Incomplete period")
        split.append(stats)
    (n1, c1, x1), (n2, c2, x2) = split
    full = fields(n1+n2, c1+c2, np.concatenate([x1, x2], axis=-1))
    return full, fields(*split[0]), fields(*split[1])


def input_keys(res):
    path = ROOT / "data/interim/spatial" / INPUTS[res]
    # Project only this column. Neither outcomes nor existing climate features enter.
    keys = pq.ParquetFile(path).read(columns=["h3_index"], use_threads=False).column(0)
    names = keys.to_pylist()
    if keys.null_count or not names or len(set(names)) != len(names):
        raise ValueError(f"Invalid or duplicate {res} keys")
    if any(h3.get_resolution(k) != int(res[1]) for k in names):
        raise ValueError("Wrong H3 resolution")
    return keys, sha(("\n".join(names) + "\n").encode())


def sample(grid, lat, lon, nearest=False):
    """Interpolate *statistics* at the H3 centre, periodic across 0°."""
    x = np.mod(lon, 360) / 1.5
    y = np.clip((lat + 90) / 1.5, 0, 120)
    if nearest:
        return grid[:, np.rint(x).astype(int) % 240, np.rint(y).astype(int)]
    i, j = x.astype(int), y.astype(int)
    dx, dy = x - i, y - j
    j1 = np.minimum(j + 1, 120)
    i, i1 = i % 240, (i + 1) % 240
    return ((1-dx) * ((1-dy)*grid[:, i, j] + dy*grid[:, i, j1])
            + dx * ((1-dy)*grid[:, i1, j] + dy*grid[:, i1, j1]))


def sensitivity(x, y):
    diff = np.abs(x-y)
    return dict(median_abs=float(np.median(diff)), p95_abs=float(np.quantile(diff, .95)),
                mae=float(diff.mean()), max_abs=float(diff.max()))


def write(res, grids, land):
    keys, digest = input_keys(res)
    lat, lon = np.array([h3.cell_to_latlng(k) for k in keys.to_pylist()]).T
    full, early, late = [sample(g, lat, lon) for g in grids]
    nearest = sample(grids[0], lat, lon, nearest=True)
    fraction = sample(land[None], lat, lon)[0]
    coastal = dict(
        interpolated_land_ge_50pct=int(np.count_nonzero(fraction >= .5)),
        interpolated_land_ge_90pct=int(np.count_nonzero(fraction >= .9)),
        land_at_min_p99=float(fraction[full[0].argmin()]),
        land_at_max_p99=float(fraction[full[0].argmax()]),
    )
    if not (np.isfinite(full).all() and (full >= 0).all() and
            full[0].max() < 150 and full[1].max() <= 1):
        raise ValueError("Invalid climatology")
    arrays = {"h3_index": keys}
    stats = {}
    for i, key in enumerate(FIELDS):
        x = full[i].astype(np.float32)
        arrays[key] = pa.array(x)
        stats[key] = dict(min=float(x.min()), median=float(np.median(x)), max=float(x.max()),
                          zeros=int((x == 0).sum()), missing=0,
                          split_period=sensitivity(early[i], late[i]),
                          nearest_gridpoint=sensitivity(full[i], nearest[i]))
    path = OUT / f"{res}.parquet"
    table = pa.table(arrays).replace_schema_metadata({
        "credit": CREDIT, "licence": "CC-BY-4.0", "period": "1981–2010, 6h UTC",
        "spatial_support": "bilinear interpolation of 1.5 degree statistics to H3 centres",
    })
    temp = path.with_suffix(".tmp")
    pq.write_table(table, temp, compression="zstd")
    if not pq.ParquetFile(temp).read(use_threads=False).equals(table):
        raise ValueError("Parquet round-trip failed")
    temp.replace(path)
    return dict(input="data/interim/spatial/" + INPUTS[res], h3_index_sha256=digest,
                rows=len(keys), unique=len(keys), bytes=path.stat().st_size,
                sha256=sha(path.read_bytes()), fields=stats, land_diagnostic=coastal)


def main():
    rows = inventory()
    native = check_native.check()
    land, mask_metadata = land_mask()
    grids = climatology(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    source = {
        "url": BASE, "variable": VAR, "metadata": json.loads((RAW / "axes.json").read_bytes()),
        "land_sea_mask_diagnostic_only": mask_metadata,
        "objects": len(rows), "source_bytes": sum(r["bytes"] for r in rows),
        "sha256_concatenated_binary_source_sha256_in_index_order":
            sha(b"".join(bytes.fromhex(r["sha256"]) for r in rows)),
        "inventory": "data/raw/era5/chunks.jsonl",
        "inventory_sha256": sha((RAW / "chunks.jsonl").read_bytes()),
        "cache": "data/raw/era5/{index}.blosc. Lossless Zstd repack of original numeric bytes.",
        "native_wind_check": dict(native, inventory="data/raw/era5/native/inventory.json"),
    }
    manifest = {
        "source": source, "license": "CC-BY-4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "credit": CREDIT, "origin": "https://doi.org/10.24381/cds.adbb2d47",
        "provider": "https://github.com/google-research/arco-era5",
        "start_utc": "1981-01-01T00:00:00Z", "end_utc": "2010-12-31T18:00:00Z",
        "interval_hours": 6, "observations_per_node": END-START,
        "zarr_time_slice_half_open": [START, END], "grid": "global 240 x 121, 1.5 degrees",
        "method": "Conservatively regridded scalar 10 m speed. Compute node statistics, "
                  "then interpolate each bilinearly to H3 centres. No local downscaling.",
        "fields": {FIELDS[0]: "P99, linear (Hyndman-Fan type 7), m/s",
                   FIELDS[1]: "Fraction of 6-hourly samples with speed >= 17.2 m/s, unitless"},
        "missing_policy": "Abort on invalid or missing input. All grid points required, including land.",
        "sensitivity": "Absolute per-cell differences, unweighted, same units. "
                       "1981–1995 vs 1996–2010 and bilinear vs nearest node.",
        "key_hash": "SHA256 of UTF-8 h3_index values in source order, LF after every value.",
        "builder_sha256": {p.name: sha(p.read_bytes()) for p in sorted(
            (ROOT / "pipeline/era5").glob("*.py")) if not p.name.startswith("test_")},
        "outputs": {f"{res}.parquet": write(res, grids, land) for res in INPUTS},
        "software": {"python": platform.python_version(), "numpy": np.__version__,
                     "h3": h3.__version__, "pyarrow": pa.__version__, "numcodecs": numcodecs.__version__},
    }
    atomic(OUT / "manifest.json", (json.dumps(manifest, indent=2, allow_nan=False) + "\n").encode())
    print(json.dumps(manifest["outputs"], indent=2))


if __name__ == "__main__":
    main()
