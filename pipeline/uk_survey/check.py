"""Read original ASCII cells directly and verify the public overlap offline."""
from collections import Counter
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pyarrow.parquet as pq
import pyproj
import rasterio

from survey import NODATA, OUT, POINTS, RAW, REGIONS, sha


def check():
    m = json.loads((OUT / "manifest.json").read_text())
    pins = json.loads(Path(__file__).with_name("snapshot.json").read_text())
    assert sha(POINTS) == pins["points_sha256"] == m["points_sha256"]
    assert sha(OUT / "public_overlap.json") == pins["overlap_sha256"] == m["overlap_sha256"]
    for name, item in {**m["metadata"], **m["archives"]}.items():
        assert sha(RAW / name) == item["sha256"], name
    assert {n: v["sha256"] for n, v in m["selected"].items()} == {
        n: v["sha256"] for n, v in pins["inputs"].items()
    }

    public = pq.read_table(POINTS, columns=["source", "source_id", "lat", "lon", "length_m"]).to_pandas()
    pyproj.datadir.append_data_dir(str(RAW.resolve()))
    tr = pyproj.Transformer.from_pipeline(m["transform"])
    x, y = tr.transform(public.lon.values, public.lat.values)
    hits = json.loads((OUT / "public_overlap.json").read_text())

    for region, (left, bottom, right, top) in REGIONS.items():
        path = Path(m["rasters"][region]["path"])
        assert sha(path) == pins["rasters"][region] == m["rasters"][region]["sha256"]
        idx = np.flatnonzero((left <= x) & (x < right) & (bottom < y) & (y <= top))
        original = {}
        for name, item in sorted(m["selected"].items()):
            if item["region"] != region:
                continue
            west = 600000 + int(name[2:4]) * 1000
            north = (301000 if name.startswith("tg") else 201000) + int(name[4:6]) * 1000
            rows = idx[(x[idx] >= west) & (x[idx] < west+1000) & (y[idx] > north-1000) & (y[idx] <= north)]
            if len(rows) == 0:
                continue
            with ZipFile(RAW / item["archive"]) as z:
                lines = z.read(z.infolist()[item["member"]]).splitlines()[6:]
            for i in rows:
                value = np.float32(lines[int(2*(north-y[i]))].split()[int(2*(x[i]-west))])
                if value != NODATA:
                    original[i] = float(value)

        with rasterio.open(path) as src:
            observed = {i: float(v[0]) for i, v in zip(idx, src.sample(zip(x[idx], y[idx]))) if v[0] != NODATA}
        assert original == observed
        by_source = {(public.source.iloc[i], public.source_id.iloc[i]): v for i, v in original.items()}
        assert by_source == {(h["source"], h["source_id"]): h["elevation_m_odn"] for h in hits if h["raster"] == path.name}
        print(region, "bounds", dict(Counter(public.source.iloc[idx])), "valid", len(observed),
              "length >=25 m", sum(int(public.length_m.iloc[i] >= 25) for i in observed))


if __name__ == "__main__":
    check()
