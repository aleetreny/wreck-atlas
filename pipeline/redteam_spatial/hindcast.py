"""Independent conditional location test. Frozen specification in PROTOCOL.md."""
import gzip
import json
import shutil
import tempfile
from pathlib import Path

import h3.api.basic_int as h3
import numpy as np
import pandas as pd
from scipy.io import netcdf_file

from pipeline.normalize import NONSHIP, dmm
from pipeline.redteam_spatial.coverage import OUT, digest, write

RAW = Path("data/raw/catalog")
UK = RAW / "ukho.zip"
ETOPO = RAW / "etopo1.grd.gz"
PROTOCOL = Path(__file__).with_name("PROTOCOL.md")
PHYSICAL = ["acoustic sensor", "video sensor", "LIDAR", "diver sighting", "magnetic sensor"]


def terrain():
    """Independent of GEBCO, UKHO and the contemporary list of wet H3 cells."""
    cells = sorted(c for base in h3.get_res0_cells() for c in h3.cell_to_children(base, 4))
    assert len(cells) == len(set(cells)) == h3.get_num_cells(4)
    frac = []
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        file = Path(tmp) / "terrain.nc"
        with gzip.open(ETOPO, "rb") as src, file.open("wb") as dest:
            shutil.copyfileobj(src, dest, 1 << 20)
        assert file.stat().st_size < 1 << 30
        with netcdf_file(file, "r", mmap=True) as ds:
            for dim, n in [("x", 21600), ("y", 10800)]:
                expected = (np.arange(n) + .5 - n / 2) / 60
                assert np.allclose(ds.variables[dim][:], expected, atol=1e-5, rtol=0)
            assert ds.variables["z"].dimensions == ("y", "x")
            for i in range(0, len(cells), 2048):
                groups = [h3.cell_to_children(c, 6) for c in cells[i:i + 2048]]
                sizes = np.array(list(map(len, groups)))
                a, b = np.array([h3.cell_to_latlng(k) for group in groups for k in group]).T
                z = ds.variables["z"][((a + 90) * 60).astype(int), ((b + 180) * 60).astype(int)]
                assert z.min() >= -12000 and z.max() <= 10000
                shallow = (z >= -200) & (z <= -1)
                frac.extend(np.add.reduceat(shallow.astype(int), sizes.cumsum() - sizes) / sizes)
    area = np.array([h3.cell_area(k, "km^2") for k in cells])
    return pd.DataFrame(dict(area=area, shelf=area * (np.array(frac) + .01),
                             parent=[h3.cell_to_parent(k, 2) for k in cells]), index=cells)


def ukho():
    cols = ["wreck_id", "original_detection_year", "last_amended_date", "last_detection_year",
            "date_sunk", "original_sensor", "wreck_category", "type", "status", "latitude", "longitude"]
    d = pd.read_csv(UK, sep="\t", usecols=cols, dtype=str, keep_default_na=False)
    d = d.loc[d.wreck_category.ne("") & ~d.type.str.match(NONSHIP) &
              ~d.status.str.contains(r"dead|lifted|doubtful|^41[01]$", case=False)].copy()
    d["dy"] = pd.to_numeric(d.original_detection_year, errors="coerce")
    d["last"] = pd.to_numeric(d.last_detection_year, errors="coerce")
    d["amended"] = pd.to_datetime(d.last_amended_date, format="%Y%m%d", errors="coerce").dt.year
    d["loss"] = pd.to_numeric(d.date_sunk.str[:4], errors="coerce").where(
        d.date_sunk.str.len().isin([4, 6, 8, 10]))
    d["cell"] = [h3.latlng_to_cell(dmm(a), dmm(b), 4) for a, b in zip(d.latitude, d.longitude)]
    return d


def earlier(d, cut):
    ok = (d.dy.between(1500, cut-1) & d.amended.between(d.dy, cut-1)
          & (d.last_detection_year.eq("") | d["last"].between(d.dy, cut-1))
          & (d.date_sunk.eq("") | d.loss.le(d.dy)))
    train = d[ok].sort_values(["dy", "cell"]).drop_duplicates("wreck_id")
    assert train.dy.lt(cut).all() and train.amended.lt(cut).all()
    return train


def probabilities(grid, train):
    n = train.cell.value_counts().reindex(grid.index, fill_value=0)
    assert n.sum() == len(train)
    p = grid[["area", "shelf"]] / grid.groupby("parent")[["area", "shelf"]].transform("sum")
    p["history"] = (n + 10 * p.shelf) / (n.groupby(grid.parent).transform("sum") + 10)
    assert (p > 0).all().all() and np.allclose(p.groupby(grid.parent).sum(), 1)
    return p


def stats(rows):
    if rows.empty:
        return {"n": 0}
    by = rows.groupby("block")
    counts = by.size().to_numpy()
    blocks = len(counts)
    result = dict(n=len(rows), blocks=blocks, cells=rows.cell.nunique(), parents=rows.parent.nunique(),
                  largest_block=int(counts.max()), effective_blocks=float(counts.sum()**2 / (counts @ counts)),
                  log_scores=rows[["area", "shelf", "history"]].mean().to_dict())
    for a, b in [("history", "shelf"), ("shelf", "area")]:
        diff = (rows[a] - rows[b]).groupby(rows.block).sum().to_numpy()
        item = dict(estimate=float(diff.sum() / counts.sum()))
        if blocks > 1:
            keep = np.arange(blocks) != counts.argmax()
            item["drop_largest"] = float(diff[keep].sum() / counts[keep].sum())
        if blocks >= 10:
            idx = np.random.default_rng(15122026).integers(blocks, size=(2000, blocks))
            gains = diff[idx].sum(axis=1) / counts[idx].sum(axis=1)
            item["percentile95"] = np.quantile(gains, [.025, .975]).tolist()
        result[a + "_minus_" + b] = item
    return result


def run():
    files = [UK, ETOPO, PROTOCOL, Path(__file__), Path("pipeline/normalize.py")]
    hashes = {str(k): digest(k) for k in files}
    assert hashes[str(PROTOCOL)] == "cbf743a65be4425dc5f8a7616bdf07d1a9cf2745b9413045b9e0f0c9f53f2203"
    assert hashes[str(ETOPO)] == json.loads(Path(str(ETOPO) + ".meta").read_text())["sha256"]
    grid = terrain()
    d = ukho()
    res = dict(cells=len(grid), raw_eligible=len(d), training={}, results={})
    pooled = {"known": [], "including_unknown": []}
    used = set()
    for cut in (2015, 2020):
        pre = earlier(d, cut)
        prob = probabilities(grid, pre)
        # Removing every future row must not change predictions.
        alt = earlier(d.loc[d.dy.lt(cut) & d.amended.lt(cut)], cut)
        assert probabilities(grid, alt).equals(prob)
        res["training"][cut] = dict(records=len(pre), occupied=pre.cell.nunique(), max_amended=int(pre.amended.max()))
        test = d[d.dy.between(cut, cut + 4) & d.original_sensor.isin(PHYSICAL)
                 & (d.loss.lt(cut) | d.date_sunk.eq("")) & ~d.wreck_id.isin(pre.wreck_id)
                 & ~d.wreck_id.isin(used)].sort_values(["dy", "cell"]).drop_duplicates("wreck_id")
        used.update(test.wreck_id)
        assert not set(test.wreck_id).intersection(pre.wreck_id)
        rows = np.log(prob.loc[test.cell]).reset_index(names="cell")
        rows["parent"] = rows.cell.map(lambda k: h3.cell_to_parent(k, 2))
        rows["block"] = rows.cell.map(lambda k: h3.cell_to_parent(k, 1))
        res["results"][cut] = {}
        for key, subset in [("known", rows[test.loss.notna().to_numpy()]), ("including_unknown", rows)]:
            pooled[key].append(subset)
            res["results"][cut][key] = stats(subset)
    res["results"]["pooled"] = {k: stats(pd.concat(v, ignore_index=True)) for k, v in pooled.items()}
    write("hindcast.json", res, hashes)


if __name__ == "__main__":
    run()
