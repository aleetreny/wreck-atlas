"""Compare footprints and identifiers before inference, without exporting geometry."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

import numpy as np
import pyarrow.parquet as pq
from pyproj import Transformer, datadir
from scipy.spatial import cKDTree

from pipeline.refine.fit import POINTS, original
from pipeline.refine.geography import envelopes
from pipeline.refine.profiles import PAD, STEP
from pipeline.refine.scan import EPSG as PRIOR, METRICS, OLD, OUT, TRAIN, read, sha
from pipeline.seafloor_v2.local import REFINE, TRANSFER

from .inputs import EPSG, ROOT, SIZE, local, require, rows

SPAN = SIZE * STEP
EA = Path("data/interim/uk_survey")
BLUE = ("wreck-atlas-blue-pilot-b", "wreck-atlas-blue-expand-a")


def held(region):
    return "ireland" if region == "ireland" else "external"


def table(path, columns):
    return (
        pq.ParquetFile(local(path))
        .read(columns=columns, use_threads=False)
        .to_pandas(use_threads=False)
    )


def old_keys():
    keys = set()
    for k in PRIOR:
        if k != "uk":
            keys.update(s.replace("/", ":", 1) for s in original(k)["ids"])
    ea = read(Path("pipeline/uk_survey/snapshot.json"))
    overlap = local(EA / "public_overlap.json")
    require(sha(overlap) == ea["overlap_sha256"])
    keys.update("UKHO:" + str(r["source_id"]) for r in read(overlap))
    # A superset of the Florida reference keys, before support and grouping.
    require(sha(local(POINTS)) == read(METRICS)["coverage_ext"]["points_sha256"])
    d = table(POINTS, ["source", "source_id", "lat", "lon"])
    d = d[
        d.lon.between(-83, -78)
        & d.lat.between(23, 32)
        & d.source.isin(["ENC", "AWOIS", "UKHO"])
    ]
    keys.update(d.source + ":" + d.source_id)
    return keys


def negative_veto(region, lonlat):
    if not len(lonlat):
        return
    pins = read(REFINE)["inputs"]["features"]
    for k in TRAIN:
        if k == held(region):
            continue
        path = local(OUT / (k + ".npz"))
        require(sha(path) == pins[k])
        xy = np.column_stack(
            Transformer.from_crs(4326, PRIOR[k], always_xy=True).transform(*lonlat.T)
        )
        with np.load(path, allow_pickle=False) as archive:
            tree = cKDTree(archive["xy"])
        finite = xy[np.isfinite(xy).all(1)]
        require(
            (tree.query(finite, workers=1)[0] > 500).all(),
            "Training negative veto overlap",
        )


def survey_ssl():
    """Reconstruct the candidate shard list and the full SSL-enabled US tile set."""
    eligible, shards = set(), {}
    for name, tag in zip(BLUE, ("pilot", "main"), strict=True):
        result = read(ROOT / (name + ".json"))["result"]
        queue = ROOT / f"blue-{tag}.gz"
        require(sha(queue) == result["input_sha256"])
        _, *jobs = rows(queue)
        require(len(jobs) == result["requested"] == result["processed"])
        path = local(ROOT / name / "tiles.gz")
        require(sha(path) == result["tiles_sha256"], "SSL provenance digest mismatch")
        tiles = rows(path)
        require(sum(r.get("n_ssl", 0) for r in tiles) == result["ssl"])
        for job, tile in zip(jobs, tiles, strict=True):
            require(job["product"] == "BlueTopo" and job["id"] == tile["id"])
            if tile.get("n_ssl"):
                require(
                    job["ssl"] and job["sha"].lower() == tile["sha"],
                    "Unexpected SSL contribution",
                )
        eligible.update(
            j["id"] for j in jobs if j["ssl"] and j["product"] == "BlueTopo"
        )
        require(sum(s["n"] for s in result["shards"]) == result["ssl"])
        for s in result["shards"]:
            require(s["file"] not in shards)
            shards[s["file"]] = s["sha256"]
    return eligible, [shards[key] for key in sorted(shards)]


def ssl_verified(ssl, digests):
    if len(digests) != ssl["shards"] or not 0 < ssl["shards_read"] <= len(digests):
        return False
    # Ocean.next permutes lexicographically sorted files without replacement.
    order = np.random.default_rng([ssl["seed"], 0]).permutation(len(digests))
    hashes = {int(k): digests[k] for k in order[: ssl["shards_read"]]}
    return (
        hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
        == ssl["hashes_sha256"]
    )


def xyz(epsg, xy):
    tr = Transformer.from_crs(epsg, 4978, always_xy=True)
    out = np.column_stack(tr.transform(*xy.T, np.zeros(len(xy))))
    require(np.isfinite(out).all(), "Invalid projected footprint")
    return out


def blue_bounds(tiles):
    # R-tree minima and maxima are rounded outwards. No raster or GDAL sidecar.
    path = local(Path("data/raw/mbes/scheme.gpkg"))
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        records = db.execute("""
            SELECT tile,minx,miny,maxx,maxy FROM BlueTopo_Tile_Scheme_20261214_192226
            JOIN rtree_BlueTopo_Tile_Scheme_20261214_192226_geom ON fid=id
        """)
        bbox = np.array([r[1:] for r in records if r[0] in tiles])
    require(len(bbox) == len(tiles))
    lo, hi = np.split(bbox, 2, axis=1)
    center = xyz(4326, (lo + hi) / 2)
    radius = np.linalg.norm(hi - lo, axis=1) * 112000 + PAD * STEP
    return center, float(radius.max())


def history():
    manifest = local(OLD / "manifest.json")
    require(sha(manifest) == read(REFINE)["inputs"]["manifest"])
    require(sha(local(OLD / "extension.json")) == read(manifest)["extension.json"])
    ea = read(Path("pipeline/uk_survey/snapshot.json"))
    for key, digest in ea["rasters"].items():
        require(sha(local(EA / f"ea_PM_1531_{key}.tif")) == digest)
    grid = local(Path("data/raw/uk_survey/uk_os_OSTN15_NTv2_OSGBtoETRS.tif"))
    require(sha(grid) == ea["ostn15_sha256"])
    datadir.append_data_dir(str(grid.parent.resolve()))
    known = envelopes()
    florida = local(Path("pipeline/transfer/inputs.json"))
    require(sha(florida) == read(TRANSFER)["inputs_sha256"])
    known["florida"] = blue_bounds(
        {Path(k).stem for k in read(florida)["files"] if k.endswith(".tiff")}
    )
    tiles, shards = survey_ssl()
    known["ssl"] = blue_bounds(tiles)
    return known, shards


def separated(region, windows, known, counts):
    if not windows:
        return []
    cells = sorted({w.cell for w in windows})
    mid = (np.array(cells) + 0.5) * SPAN
    centers = xyz(EPSG[region], mid)
    half = SPAN / 2 + PAD * STEP
    radius = 2 * np.sqrt(2) * half
    for dx in (-1, 1):
        for dy in (-1, 1):
            corners = xyz(EPSG[region], mid + np.array([dx, dy]) * half)
            require(
                (np.linalg.norm(corners - centers, axis=1) < radius).all(),
                "Distorted grid",
            )
    keep = np.ones(len(cells), bool)
    for key, (others, bound) in known.items():
        gap = cKDTree(others).query(centers, workers=1)[0] - radius - bound
        conflict = gap <= 1000
        if conflict.any():
            label = "other_region" if key.startswith("new_") else key
            counts["cells_near_" + label] += int(conflict.sum())
        keep &= ~conflict
    if keep.any():
        known["new_" + region] = centers[keep], radius
    counts["cells_rejected"] = int((~keep).sum())
    counts["cells_retained"] = int(keep.sum())
    allowed = {cells[i] for i in np.flatnonzero(keep)}
    return [w for w in windows if w.cell in allowed]
