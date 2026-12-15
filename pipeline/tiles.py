"""Deterministic MVT points in a PMTiles v3 archive. Only approved tables are read."""

import gzip
from collections import Counter, defaultdict

import numpy as np
import pandas as pd
from mapbox_vector_tile.Mapbox.vector_tile_pb2 import tile
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import write

from pipeline.product import CORE

EXTENT = 4096
MAX_LAT = 85.0511287798066
LAYERS = {
    "clusters": (0, 5, {"h3": "String", "n": "Number"}),
    "cemeteries": (4, 12, {"h3": "String", "n": "Number"}),
}
for tier in range(1, 4):
    LAYERS[f"tier{tier}"] = (6, 12, {"wreck_id": "String", "kind": "String"})


def encode(layers):
    msg = tile()
    for key, rows in layers.items():
        layer = msg.layers.add(name=key, version=2, extent=EXTENT)
        layer.keys.extend(LAYERS[key][2])
        values = {}
        for x, y, items in rows:
            feature = layer.features.add(type=1)
            feature.geometry.extend((9, x * 2, y * 2))
            for i, value in enumerate(items):
                if value not in values:
                    values[value] = len(values)
                    dest = layer.values.add()
                    if isinstance(value, str):
                        dest.string_value = value
                    else:
                        dest.uint_value = int(value)
                feature.tags.extend((i, values[value]))
    return gzip.compress(msg.SerializeToString(), compresslevel=6, mtime=0)


def project(lat, lon, z):
    scale = 2**z * EXTENT
    xs = (lon + 180) / 360
    ys = (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2
    return [np.clip(np.rint(u * scale), 0, scale - 1).astype("int64") for u in (xs, ys)]


def build(directory=CORE, name="GlobalWrecks"):
    core = pd.read_parquet(
        directory / "globalwrecks.parquet",
        columns=["wreck_id", "tier", "lat", "lon", "kind"],
    )
    cells = pd.read_parquet(directory / "clusters.parquet")
    temp = directory / "wrecks.tmp"
    stats = Counter()
    with write(temp) as writer:
        for z in range(13):
            groups = defaultdict(lambda: defaultdict(list))

            def add(frame, key, cols):
                sub = frame[frame.lat.abs() <= MAX_LAT]
                xs, ys = project(sub.lat.to_numpy(), sub.lon.to_numpy(), z)
                stats[(z, key)] = len(sub)
                for x, y, vals in zip(
                    xs.tolist(),
                    ys.tolist(),
                    sub[cols].itertuples(index=False, name=None),
                    strict=True,
                ):
                    k = zxy_to_tileid(z, x // EXTENT, y // EXTENT)
                    groups[k][key].append((x % EXTENT, y % EXTENT, vals))

            if z <= 5:
                add(
                    cells[cells.resolution.eq([1, 1, 2, 3, 4, 5][z])],
                    "clusters",
                    ["h3", "n"],
                )
            if z >= 4:
                add(cells[cells.cemetery], "cemeteries", ["h3", "n"])
            if z >= 6:
                for i in range(1, 4):
                    add(core[core.tier.eq(i)], f"tier{i}", ["wreck_id", "kind"])
            for tid, items in sorted(groups.items()):
                writer.write_tile(tid, encode(items))
        writer.finalize(
            dict(
                tile_type=TileType.MVT,
                tile_compression=Compression.GZIP,
                min_lat_e7=-850511288,
                max_lat_e7=850511288,
            ),
            dict(
                name=name,
                attribution="See credits.json",
                vector_layers=[
                    dict(id=k, minzoom=a, maxzoom=b, fields=cols)
                    for k, (a, b, cols) in LAYERS.items()
                ],
            ),
        )
    temp.replace(directory / "wrecks.pmtiles")
    print(
        "features",
        sum(stats.values()),
        "outside Mercator",
        len(core[core.lat.abs() > MAX_LAT]),
    )


if __name__ == "__main__":
    build()
