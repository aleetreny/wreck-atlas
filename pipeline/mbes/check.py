"""Fail closed on release leakage, broken joins, missing provenance or inconsistent folds."""

import argparse
import json
import pickle
import subprocess
import sys
from contextlib import ExitStack

import numpy as np
import rasterio as rio
import torch
from acquire import GALLERY, POINTS, PRIVATE, RAW, WORK, save, sha
from evidence import MANIFEST, inventory
from features import EXCLUDE, TEST_RADIUS
from gallery import CATALOGUE, CREDITS, base_digest, thumbnail
from gallery import profile as transects
from grid import REGIONS, eligibility, horizontal, mapper, points, secure
from grid import read as depth
from PIL import Image
from scipy.spatial import cKDTree
from terrain import radial
from train import Net, froc, load, score


def read(path):
    return json.loads(path.read_bytes())


def gallery():
    with ExitStack() as stack:
        return validate_gallery(stack)


def validate_gallery(stack):
    rows = read(GALLERY / "index.json")
    official = {(a.source, a.source_id): a for a in points().itertuples()}
    seen = set()
    files = {"index.json"}
    if any(row["product"] == "EA" for row in rows):
        subprocess.run(
            [sys.executable, "-m", "pipeline.uk_survey.previews", "--verify"],
            check=True,
        )
        files.update(
            row[k]
            for row in rows
            if row["product"] == "EA"
            for k in ("cog", "profile", "png")
        )
        rows = [row for row in rows if row["product"] != "EA"]
    refs = {v["url"]: (k, v["sha256"]) for k, v in read(MANIFEST).items()}
    keys = {
        "source",
        "source_id",
        "catalogue_credit",
        "product",
        "credit",
        "survey",
        "url",
        "raster_sha256",
        "dx_m",
        "dy_m",
        "coverage",
        "chart_context_only",
        "png",
        "cog",
        "cog_sha256",
        "profile",
        "png_sha256",
        "profile_sha256",
    }
    previous = None
    for row in sorted(rows, key=lambda row: (row["url"], row["survey"])):
        assert set(row) == keys
        key = row["source"], row["source_id"]
        assert key in official and key not in seen and row["chart_context_only"]
        seen.add(key)
        assert (
            0.5 <= row["coverage"] <= 1 and refs[row["url"]][1] == row["raster_sha256"]
        )
        for k in ["png", "profile", "cog"]:
            file = GALLERY / row[k]
            assert file.resolve().parent == GALLERY.resolve() and not file.is_symlink()
            assert sha(file) == row[k + "_sha256"]
            assert file.name not in files
            files.add(file.name)
        with Image.open(GALLERY / row["png"]) as im:
            assert not im.info and im.mode == "RGBA" and im.width == im.height
            im.verify()
        profile = read(GALLERY / row["profile"])
        assert set(profile) == {"west_east", "north_south"}
        assert row["catalogue_credit"] == CATALOGUE[key[0]]
        assert row["credit"] == CREDITS[row["product"]]
        with rio.open(GALLERY / row["cog"]) as src:
            assert src.count == 1 and src.dtypes == ("float32",)
            assert src.tags(ns="IMAGE_STRUCTURE").get("LAYOUT") == "COG"
            assert src.res == (row["dx_m"], row["dy_m"]) and np.isnan(src.nodata)
            if max(src.shape) > 128:
                assert src.overviews(1)
            assert set(src.tags()) <= {"AREA_OR_POINT"}
            point = official[key]
            x, y = mapper(4326, horizontal(src)).transform(point.lon, point.lat)
            ry, rx = src.height // 2, src.width // 2
            assert src.index(x, y) == (ry, rx)
            z = src.read(1)
            assert np.isfinite(z).mean() == row["coverage"]
            path = RAW / refs[row["url"]][0]
            if row["product"] == "INFOMAR":
                assert path.stem == row["survey"].rsplit("_", 1)[
                    0
                ] and path.name.startswith("ie_")
                path = WORK / (row["survey"] + ".tif")
                assert path.resolve().parent == WORK.resolve()
            elif row["product"] == "BlueTopo":
                assert path.suffix == ".tiff" and path.name.startswith("BH")
            else:
                assert row["product"] == "NCEI" and path.suffix == ".bag"
            if path != previous:
                stack.close()
                previous = path
                native = stack.enter_context(rio.open(path))
                allowed = eligibility(path) if path.suffix == ".tiff" else None
            if horizontal(src) != horizontal(native):
                # BAG WKT contains a bound NAD83 with zero TOWGS84. GeoTIFF
                # normalizes this to EPSG:26918. Verify agreement in metres.
                assert row["product"] == "NCEI" and horizontal(src).to_epsg() == 26918
                xx, yy = np.meshgrid(
                    [src.bounds.left, x, src.bounds.right],
                    [src.bounds.bottom, y, src.bounds.top],
                )
                nx, ny = mapper(horizontal(native), horizontal(src)).transform(xx, yy)
                assert np.max(np.hypot(nx - xx, ny - yy)) < 1e-3
            r, c = native.index(x, y)
            if allowed is not None:
                sid = int(native.read(3, window=rio.windows.Window(c, r, 1, 1))[0, 0])
                assert row["survey"] == allowed[sid]
            else:
                assert row["survey"] == path.stem
            bounds = rio.windows.Window(c - rx, r - ry, src.width, src.height)
            assert src.transform.almost_equals(native.window_transform(bounds))
            w = bounds.intersection(
                rio.windows.Window(0, 0, native.width, native.height)
            )
            ro, co = int(w.row_off - bounds.row_off), int(w.col_off - bounds.col_off)
            truth = np.full_like(z, np.nan)
            truth[ro : ro + int(w.height), co : co + int(w.width)] = depth(
                native, w, allowed
            )
            assert np.array_equal(z, truth, equal_nan=True)
            expected, anomaly = thumbnail(z, *src.res)
            assert transects(z, anomaly, rx, ry, *src.res) == profile
            with Image.open(GALLERY / row["png"]) as saved:
                assert np.array_equal(expected, saved)
        centers = []
        for axis, p in profile.items():
            assert set(p) == {"step_m", "elevation_m", "relative_m"}
            assert p["step_m"] == row["dx_m" if axis == "west_east" else "dy_m"]
            a = p["elevation_m"]
            assert len(a) == len(p["relative_m"]) == 2 * round(144 / p["step_m"]) + 1
            centers.append(a[len(a) // 2])
        assert centers[0] is not None and centers[0] == centers[1]
    assert previous is not None
    assert {p.name for p in GALLERY.iterdir()} == files
    assert not subprocess.check_output(["git", "ls-files", "data/processed/gallery"])
    return len(rows)


def metrics(rescore):
    benchmark = read(WORK / "benchmark.json")
    for filename in ["gallery", "coverage", "benchmark"]:
        assert read(WORK / (filename + ".json"))["points_sha256"] == sha(POINTS)
    folds = read(WORK / "folds.json")
    training = read(WORK / "training.json")
    terrain = read(WORK / "terrain.json")
    assert sha(WORK / "folds.json") == training["folds_sha256"]
    assert sha(WORK / "benchmark.json") == training["benchmark_sha256"]
    assert sha(PRIVATE / "all_ssl.pt") == training["final"]["weights_sha256"]
    seen = set()
    locations = {}
    sensitivity = {}
    for key, fold in folds.items():
        basin = benchmark["basins"][key]
        assert fold["area"] == basin["km2"] and fold["n"] == basin["anchors"]
        d = load(key)
        assert len(d["chart"]) == fold["n"] and len(d["xy"]) == basin["maxima"]
        assert not seen.intersection(d["ids"])
        seen.update(d["ids"])
        locations[key] = np.column_stack(
            mapper(REGIONS[key], 4978).transform(*d["chart"].T, np.zeros(fold["n"]))
        )
        assert not cKDTree(d["chart"]).query_pairs(TEST_RADIUS)
        q = np.load(PRIVATE / f"{key}_review.npz")
        assert len(q["xy"]) <= 50 and (q["distance"] > EXCLUDE).all()
        for kind in ["ssl", "scratch", "lrm", "terrain"]:
            result = terrain[key] if kind == "terrain" else fold[kind]
            if kind in ("ssl", "scratch"):
                tr = result["training"]
                assert (
                    set(tr["train"]) == set(folds) - {key}
                    and key not in tr["ssl_regions"]
                )
                assert sha(PRIVATE / f"{key}_{kind}.pt") == tr["weights_sha256"]
            if kind == "terrain":
                assert sha(PRIVATE / f"{key}_terrain.pkl") == result["weights_sha256"]
            last = 0
            for p in result["curve"]:
                assert (
                    p["tp"] / fold["n"] == p["recall"] and last <= p["tp"] <= fold["n"]
                )
                assert p["fp"] * 1000 / fold["area"] == p["fp_per_1000"] <= p["budget"]
                last = p["tp"]
            if not rescore or kind == "lrm":
                continue
            if kind == "terrain":
                # Only open the locally trained file after checksum verification.
                model = pickle.loads((PRIVATE / f"{key}_terrain.pkl").read_bytes())
                ranks = model.decision_function(radial(d["x"]))
            else:
                ckpt = torch.load(
                    PRIVATE / f"{key}_{kind}.pt", map_location="cpu", weights_only=True
                )
                model = Net()
                model.load_state_dict(ckpt["state"])
                ranks = score(model, d["x"])
            recomputed, _ = froc(d, ranks, fold["area"])
            assert recomputed["curve"] == result["curve"]
            sensitivity.setdefault(key, {})[kind] = {}
            for radius in [35, 75, 150]:
                test, _ = froc(d, ranks, fold["area"], radius)
                sensitivity[key][kind][radius] = test["curve"][6]["tp"]
            # A fixed score is a transferable threshold. The FROC budgets themselves are descriptive.
            for scenario, keep in [
                ("zero", ranks >= 0),
                ("zero_u1", (ranks >= 0) & (d["x"][:, 8, 12, 12].numpy() <= 1.0)),
            ]:
                reduced = {"chart": d["chart"], "xy": d["xy"][keep]}
                if keep.any():
                    fixed, _ = froc(reduced, ranks[keep], fold["area"])
                    sensitivity[key][kind][scenario] = [
                        fixed["full_tp"],
                        fixed["full_fp"],
                    ]
                else:
                    sensitivity[key][kind][scenario] = [0, 0]
        print("verified", key, flush=True)
    closest = min(
        cKDTree(a).query(b)[0].min()
        for k, a in locations.items()
        for j, b in locations.items()
        if j > k
    )
    assert closest > 1000.0
    if rescore:
        save(WORK / "sensitivity.json", sensitivity)
    return len(seen), float(closest / 1000)


def run(rescore):
    secure()
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True)
    assert read(MANIFEST) == inventory()
    with rio.Env(GDAL_CACHEMAX=192 * 1024**2):
        previews = gallery()
    anchors, min_distance = metrics(rescore)
    if rescore:
        from extension import evaluate

        evaluate(replay=True)
    ds = [RAW, WORK, PRIVATE, GALLERY]
    total = sum(f.stat().st_size for root in ds for f in root.rglob("*") if f.is_file())
    assert total < 28 * 1024**3
    gallery_hash = base_digest()
    save(
        WORK / "checks.json",
        {
            "previews": previews,
            "anchors": anchors,
            "min_interbasin_chord_km": min_distance,
            "total_bytes": total,
            "weight_replay": rescore,
            "extension_sha256": sha(WORK / "extension.json"),
            "index_sha256": gallery_hash,
        },
    )
    print("verified", previews, anchors, total, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rescore", action="store_true")
    run(parser.parse_args().rescore)
