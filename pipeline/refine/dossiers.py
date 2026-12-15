"""Local heritage review only. Regenerate in memory with --verify. No external I/O."""

import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pyarrow.parquet as pq
import pyproj
import rasterio as rio
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from .fit import FOLDS, UK_CACHE, original
from .matching import evaluate, suppress
from .profiles import mean
from .report import SEEDS, predictions
from .scan import EA, EPSG, GRID, METRICS, OLD, OUT, SIZE, STEP, read, sha

DEST = Path("pipeline/refine/metrics.json")
PRIVATE = Path("data/restricted")
HOME = PRIVATE / "dossiers"
INTERIM = Path("data/interim")
RAW = Path("data/raw/catalog")
EA_PINS = Path("pipeline/uk_survey/snapshot.json")
STRICT = UK_CACHE.with_name("min_52_of_64.npz")
FROZEN = "1720cc7c8b89ca1bd8cd486714e67ef94c98919ac03e0b5c17f53f91c2adb512"
UK_SNAPSHOT = "d9fa2b78162b807bac0f34d0aa0a6f7e8e9c812c49f55a26219fe9abade00398"
UK_STRICT = "9b34359966b257e5a0b12e336535bf2f65bd1d4764d2777e0dc1717aa394bfe3"
BUFFER = 525
RATE = 10
HALF = 36
STATUS = "unvalidated_private_heritage_review"
LIMIT = 900 * 1024**2


def require(ok):
    if not ok:
        raise ValueError("Private review invariant failed")


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, allow_nan=False, indent=2) + "\n").encode()


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def local(p):
    require(not p.is_absolute() and ".." not in p.parts)
    for part in (*p.parents, p):
        require(not part.is_symlink())
    return p


def checked(p, expected=None):
    require(local(p).is_file())
    actual = sha(p)
    require(expected is None or actual == expected)
    return actual


def git(*args, payload=None):
    return subprocess.run(
        ["git", *args],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    ).stdout


def ignored(paths):
    data = b"".join(os.fsencode(p) + b"\x00" for p in paths)
    require(git("check-ignore", "-z", "--stdin", payload=data) == data)
    require(not git("ls-files", "-z", "--", str(PRIVATE)))


def secure(p, directory):
    s = local(p).lstat()
    require(s.st_uid == os.getuid())
    require(stat.S_IMODE(s.st_mode) == (0o700 if directory else 0o600))
    require(
        stat.S_ISDIR(s.st_mode)
        if directory
        else stat.S_ISREG(s.st_mode) and s.st_nlink == 1
    )


def guard(verify):
    require(__debug__ and Path.cwd() == Path(__file__).resolve().parents[2])
    secure(PRIVATE, True)
    ignored([HOME / "probe"])
    if not local(HOME).exists() and not verify:
        HOME.mkdir(mode=0o700)
    secure(HOME, True)
    require(all(p.name == "queue" for p in HOME.iterdir()))
    if (HOME / "queue").exists() or (HOME / "queue").is_symlink():
        secure(HOME / "queue", True)
        for p in (HOME / "queue").iterdir():
            secure(p, False)
    os.environ.update(
        TMPDIR=str(HOME.absolute()),
        PROJ_NETWORK="OFF",
        GDAL_PAM_ENABLED="NO",
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
    )
    pyproj.network.set_network_enabled(False)


def frozen():
    checked(DEST, FROZEN)
    report = read(DEST)
    pins = report["inputs"]
    checked(METRICS, pins["mbes"])
    checked(EA, pins["ea"])
    checked(OLD / "manifest.json", pins["manifest"])
    manifest = read(OLD / "manifest.json")
    checked(OLD / "extension.json", manifest["extension.json"])
    files = set(read(OLD / "extension.json"))
    require(len(files) == 963)
    for f in files:
        require(re.fullmatch(r"[a-z]+_-?\d+_-?\d+\.tif", f))
        checked(GRID / f, manifest["extension/" + f])
    checked(EA_PINS, UK_SNAPSHOT)
    ea = read(EA_PINS)
    grid = Path("data/raw/uk_survey/uk_os_OSTN15_NTv2_OSGBtoETRS.tif")
    checked(grid, ea["ostn15_sha256"])
    pyproj.datadir.append_data_dir(str(grid.parent.absolute()))
    for name in ("north", "south"):
        checked(INTERIM / "uk_survey" / f"ea_PM_1531_{name}.tif", ea["rasters"][name])
    checked(STRICT, UK_STRICT)
    require(read(local(OUT / "features.json")) == pins["features"])
    for seed in SEEDS:
        fit = read(local(OUT / f"fit_{seed}.json"))
        require(fit == report["replicas"][str(seed)])
        for group, record in fit.items():
            local(OUT / f"{group}_{seed}.pkl")
            for key in record["test"]:
                local(OUT / f"{key}_{seed}.npy")
    data, charts = {}, {}
    for key in EPSG:
        p = OUT / f"{key}.npz"
        checked(p, pins["features"][key])
        with np.load(p, allow_pickle=False) as a:
            data[key] = {k: a[k] for k in ("area", "xy", "base", "pixels")}
            data[key]["relief"] = a["X"][:, 0].copy()
        local(UK_CACHE if key == "uk" else OLD / "evaluation" / p.name)
        previous = original(key)  # also checks original chart cache SHA-256
        d = data[key]
        require(np.array_equal(d["xy"][d["base"]], previous["xy"]))
        charts[key] = [previous["chart"]]
        if key != "uk":
            d["legacy_distance"] = np.full(len(d["xy"]), np.inf)
            d["legacy_distance"][d["base"]] = previous["distance"]
            require(np.isfinite(previous["distance"]).all())
        else:
            with np.load(STRICT) as strict:
                charts[key].append(strict["chart"])
        if p.name in manifest:
            checked(OLD / p.name, manifest[p.name])
            with np.load(OLD / p.name) as pilot:
                charts[key].append(pilot["chart"])
    require(set(report["folds"]) == set(FOLDS))
    return report, manifest, files, data, charts


def finite_pairs(xy):
    xy = np.asarray(xy, dtype="f8")
    require(xy.ndim == 2 and xy.shape[1] == 2)
    xy = xy[np.isfinite(xy).all(axis=1)]
    require(len(xy) and (np.abs(xy) <= [180, 90]).all())
    return xy


def fingerprint(xy):
    # Multiset, including repeated pairs. Ignore Parquet row order and all text fields.
    return digest(xy[np.lexsort(xy.T)].astype("<f8").tobytes())


def transform(xy, src, dst):
    tr = pyproj.Transformer.from_crs(src, dst, always_xy=True)
    args = list(xy.T)
    if dst == 4978:
        args.append(np.zeros(len(xy)))
    values = np.column_stack(tr.transform(*args, errcheck=True))
    require(np.isfinite(values).all())
    if src == 27700:
        require("OSTN15" in tr.get_last_used_operation().definition)
    return values


def archive_points(p):
    with ZipFile(local(p)) as archive:
        (name,) = [s for s in archive.namelist() if s.endswith(".kml")]
        tree = ET.fromstring(archive.read(name))
    values = []
    for item in tree.findall(".//{*}Placemark"):
        (point,) = item.findall(".//{*}Point/{*}coordinates")
        values.append([float(k) for k in point.text.split(",")[:2]])
    return finite_pairs(values)


def noaa():
    # Cover full AWOIS snapshots (including obstructions) and ENC area interiors.
    pts, boxes = [], []
    layers = sorted(local(RAW / "enc").glob("*_wreck_*"))
    require(len(layers) == 11)
    for folder in [RAW / "aw_all", RAW / "aw", *layers]:
        ids = read(local(folder / "ids.json"))
        missing = set(ids["objectIds"])
        for page in sorted(local(folder).glob("[0-9]*.json")):
            x = read(local(page))
            require(x["spatialReference"]["wkid"] == 4326)
            for obj in x["features"]:
                attr, geom = obj["attributes"], obj["geometry"]
                missing.remove(attr[ids["objectIdFieldName"]])
                if "rings" in geom:
                    vertices = np.vstack(geom["rings"])[:, :2]
                    require(len(finite_pairs(vertices)) == len(vertices))
                    boxes.append([vertices.min(0), vertices.max(0)])
                else:
                    pts.append([geom["x"], geom["y"]])
                if folder.name == "aw_all":
                    pts.append([attr["longitudeD"], attr["latitudeDD"]])
                elif folder.name == "aw":
                    pts.append([attr["LONDEC"], attr["LATDEC"]])
        require(not missing)
    boxes = np.asarray(boxes)
    require(len(boxes) == 1005 and (np.ptp(boxes, axis=1) < 1).all())
    return finite_pairs(pts), boxes


def controls(charts):
    sets = {}
    for name in (
        "observations",
        "regional/records",
        "public_points",
        "model_points",
        "linked",
        "ports",
    ):
        p = local(INTERIM / f"{name}.parquet")
        t = pq.ParquetFile(p).read(columns=["lon", "lat"])
        sets[name] = finite_pairs(np.column_stack((t["lon"], t["lat"])))
    au = Path("data/raw/mbes/auchd.kmz")
    meta = read(METRICS)["regions_ext"]
    checked(au, meta["auchd_sha256"])
    sets["auchd"] = archive_points(au)
    require(len(sets["auchd"]) == meta["auchd"])
    sets["awois_kmz"] = np.vstack(
        [archive_points(p) for p in sorted(local(RAW / "aw_kmz").glob("*.zip"))]
    )
    require(len(sets["awois_kmz"]) == 6201)
    sets["noaa"], boxes = noaa()
    for key, group in charts.items():
        xy = np.vstack(group)
        if len(xy):
            sets["charts_" + key] = transform(xy, EPSG[key], 4326)
    pins = {k: {"finite": len(v), "sha256": fingerprint(v)} for k, v in sets.items()}
    pins["enc_envelopes"] = {
        "count": len(boxes),
        "sha256": digest(boxes.astype("<f8").tobytes()),
    }
    points = np.vstack(list(sets.values()))
    return cKDTree(transform(points, 4326, 4978)), boxes, pins, points


def near_area(ll, boxes):
    # Conservative rectangle including interiors. Use a wider longitude margin at high latitudes.
    lat = np.abs(ll[1]) + 0.01
    if lat >= 90:
        return True
    margin = BUFFER / 110000 / np.array([np.cos(np.deg2rad(lat)), 1.0])
    return any(
        np.any(
            (
                (boxes[:, 0] - margin <= ll + [k, 0])
                & (boxes[:, 1] + margin >= ll + [k, 0])
            ).all(axis=1)
        )
        for k in (-360, 0, 360)
    )


def prefix(scores, area):
    require(np.isfinite(scores).all() and area > 0 and np.isfinite(area))
    order = np.argsort(-scores, kind="stable")
    cap = int(area * RATE / 1000)
    n = min(cap, len(scores))
    if 0 < n < len(scores):
        while n and scores[order[n - 1]] == scores[order[n]]:
            n -= 1
    return cap, order[:n]


def ranked(held, report, data, charts):
    keys = FOLDS[held]
    area = sum(float(data[k]["area"]) for k in keys)
    target = report["folds"][held]
    require(
        area == target["km2"]
        and sum(int(data[k]["pixels"]) for k in keys) == target["pixels"]
    )
    xy = np.vstack([data[k]["xy"] + [i * 1e8, 0] for i, k in enumerate(keys)])
    chart = np.vstack([charts[k][0] + [i * 1e8, 0] for i, k in enumerate(keys)])
    # Recheck every score file and weight against pinned training records. No pickle loading.
    replicas = predictions(held, data, replay=False)
    require(replicas.shape == (len(SEEDS), 3, len(xy)))
    require(((replicas >= 0) & (replicas <= 1)).all())
    score = replicas.mean(axis=(0, 1))
    keep = suppress(xy, score, radius=60)
    expected = target["models"]["profiles"]
    actual = evaluate(xy[keep], chart, score[keep], area)
    require(all(expected[k] == v for k, v in actual.items()))
    cap, top = prefix(score[keep], area)
    ids = np.flatnonzero(keep)[top]
    totals = {
        "proposed": len(xy),
        "after_nms": int(keep.sum()),
        "cap": cap,
        "prefix": len(top),
        "excluded": 0,
        "insufficient_support": 0,
        "queued": 0,
    }
    boundaries = np.cumsum([len(data[k]["xy"]) for k in keys])
    rows = []
    for pos, i in enumerate(ids, 1):
        part = np.searchsorted(boundaries, i, side="right")
        j = int(i - (boundaries[part - 1] if part else 0))
        values = replicas[:, :, i]
        rows.append(
            (
                keys[part],
                j,
                {
                    "rank": pos,
                    "score": float(score[i]),
                    "between_seed_sd": float(values.mean(1).std()),
                    "between_model_sd": float(values.mean(0).std()),
                },
            )
        )
    return totals, rows


def screen(key, index, data, charts, tree, boxes):
    d = data[key]
    xy = d["xy"][index]
    ll = transform(xy[None], EPSG[key], 4326)
    xyz = transform(ll, 4326, 4978)[0]
    chord = float(tree.query(xyz)[0])
    local_dist = np.linalg.norm(np.vstack(charts[key]) - xy, axis=1).min(initial=np.inf)
    if "legacy_distance" in d:
        local_dist = min(local_dist, d["legacy_distance"][index])
    if min(chord, local_dist) <= BUFFER or near_area(ll[0], boxes):
        return None
    return {
        "xy_m": xy.tolist(),
        "epsg": EPSG[key],
        "wgs84_lon_lat": ll[0].tolist(),
        "nearest_control_chord_m": chord,
    }


def crop(key, xy, files, manifest):
    # Read the same pixel centres as scan.process, stitching only verified neighbours.
    require(
        key != "uk"
    )  # EA support is below one review. Never substitute a 4 m source.
    x, y = (int(v // STEP) for v in xy)
    require([STEP * (i + 0.5) for i in (x, y)] == list(xy))
    radius = HALF + 15
    edge = 2 * radius + 1
    result = np.full((3, edge, edge), np.nan, dtype="<f4")
    sources = {}
    for col in range((x - radius) // SIZE, (x + radius) // SIZE + 1):
        for row in range((y - radius) // SIZE, (y + radius) // SIZE + 1):
            name = f"{key}_{col}_{row}.tif"
            if name not in files:
                continue
            left, top = col * SIZE, (row + 1) * SIZE
            dx, dy = left - (x - radius), y + radius + 1 - top
            u, v = max(0, -dx), max(0, -dy)
            i, j = max(0, dx), max(0, dy)
            w, h = min(SIZE - u, edge - i), min(SIZE - v, edge - j)
            sources[name] = checked(GRID / name, manifest["extension/" + name])
            with rio.open(GRID / name, driver="GTiff") as src:
                require(src.crs.to_epsg() == EPSG[key] and src.shape == (SIZE, SIZE))
                require(
                    src.transform
                    == rio.transform.from_origin(left * STEP, top * STEP, STEP, STEP)
                )
                result[:, j : j + h, i : i + w] = src.read(
                    window=rio.windows.Window(u, v, w, h)
                )
    z = result[0]
    require(np.isfinite(z[radius - 1 : radius + 2, radius - 1 : radius + 2]).all())
    lrm = z - mean(z, 15)
    return np.concatenate([result, lrm[None]])[:, 15:-15, 15:-15].copy(), sources


def support(cube):
    z, u, _, lrm = cube
    valid = np.isfinite(z)
    known = valid & np.isfinite(u) & (u >= 0)
    centre = (HALF, HALF)
    return {
        "coverage": float(valid.mean()),
        "elevation_m": float(z[centre]),
        "local_relief_m": float(lrm[centre]),
        "uncertainty_coverage": float(known.mean()),
        "centre_vertical_uncertainty_m": float(u[centre]) if known[centre] else None,
        "median_vertical_uncertainty_m": float(np.median(u[known]))
        if known.any()
        else None,
    }


def admissible(q):
    u = q["centre_vertical_uncertainty_m"]
    return (
        q["coverage"] >= 0.90
        and q["local_relief_m"] >= 0.6
        and (u is None or q["local_relief_m"] >= 2 * u)
    )


def transects(cube):
    def line(axis):
        return [
            [float(k) if np.isfinite(k) else None for k in series] for series in axis
        ]

    return {
        "offset_m": (np.arange(-HALF, HALF + 1) * STEP).tolist(),
        "west_to_east": line(cube[:, HALF, :]),
        "south_to_north": line(cube[:, ::-1, HALF]),
    }


def panel(cube):
    # Native cells, nearest-neighbour magnification, no infilling or geotags.
    canvas = Image.new("RGB", (840, 530), "white")
    draw = ImageDraw.Draw(canvas)
    scale = 5
    span = scale * cube.shape[-1]
    for ox, layer, title in (
        (30, cube[0], "Grid elevation (m)"),
        (450, cube[3], "Local relief (m)"),
    ):
        lo, hi = np.nanpercentile(layer, [1, 99])
        if ox == 450:
            hi = max(abs(lo), abs(hi), 0.01)
            lo = -hi
        hi = max(hi, lo + 0.01)
        frac = np.clip((layer - lo) / (hi - lo), 0, 1)
        rgb = np.stack(
            [
                np.interp(frac, [0, 0.5, 1], a)
                for a in [(13, 81, 255), (38, 159, 225), (68, 165, 137)]
            ],
            axis=2,
        )
        rgb[~np.isfinite(layer)] = (202, 202, 202)
        canvas.paste(
            Image.fromarray(rgb.astype("u1")).resize(
                (span, span), Image.Resampling.NEAREST
            ),
            (ox, 52),
        )
        draw.text((ox, 18), title, fill="black", font_size=18)
        cx, cy = ox + span // 2, 52 + span // 2
        draw.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), outline="white", width=2)
        draw.line((ox, 432, ox + 100 // STEP * scale, 432), fill="black", width=3)
        draw.text((ox + 135, 424), "100 m", fill="black", font_size=14)
        draw.text(
            (ox, 450),
            f"Blue {lo:.2f} m   /   Yellow {hi:.2f} m",
            fill="black",
            font_size=15,
        )
    draw.text(
        (30, 494),
        "PRIVATE    |    UNVALIDATED    |    Grid north up    |    Grey = missing    |    Not for navigation",
        fill="black",
        font_size=16,
    )
    b = io.BytesIO()
    canvas.save(b, format="PNG")
    return b.getvalue()


def crosscheck_geodesic(ll, points):
    # An independent ellipsoid check across all longitudes within a >1 km latitude strip.
    lon, lat = ll
    near = points[np.abs(points[:, 1] - lat) <= 0.01]
    if len(near):
        _, _, distance = pyproj.Geod(ellps="WGS84").inv(
            np.full(len(near), lon), np.full(len(near), lat), *near.T
        )
        require((np.asarray(distance) > BUFFER).all())


def generate():
    report, manifest, files, data, charts = frozen()
    tree, boxes, pins, points = controls(charts)
    artifacts, groups, queue = {}, {}, []
    for held in FOLDS:
        totals, rows = ranked(held, report, data, charts)
        groups[held] = totals
        for key, index, rank in rows:
            location = screen(key, index, data, charts, tree, boxes)
            if location is None:
                totals["excluded"] += 1
                continue
            cube, sources = crop(key, location["xy_m"], files, manifest)
            quality = support(cube)
            require(abs(quality["local_relief_m"] - data[key]["relief"][index]) < 1e-4)
            if not admissible(quality):
                totals["insufficient_support"] += 1
                continue
            crosscheck_geodesic(location["wgs84_lon_lat"], points)
            totals["queued"] += 1
            ref = digest(encoded([FROZEN, key, index]))[:32]
            entry = {"ref": ref, "fold": held, "rank": rank["rank"], "status": STATUS}
            queue.append(entry)
            buf = io.BytesIO()
            np.save(buf, cube, allow_pickle=False)
            artifacts[ref + ".npy"] = buf.getvalue()
            artifacts[ref + ".png"] = panel(cube)
            artifacts[ref + ".json"] = encoded(
                dict(
                    **entry,
                    grid=key,
                    feature_row=index,
                    position=location,
                    ranking=rank,
                    support=quality,
                    grid_sha256=sources,
                    transects=transects(cube),
                    validated=False,
                    disclosure_allowed=False,
                    navigation=False,
                    caveats=[
                        "Uncalibrated ordering. Seed and model variation are descriptive only.",
                        "Missing uncertainty is unknown. Sensor, horizontal error and datum require review.",
                        "Check coverage, seams, sediment, geology, infrastructure, archives and independent surveys.",
                    ],
                )
            )
        require(
            totals["prefix"]
            == sum(totals[k] for k in ("excluded", "insufficient_support", "queued"))
        )
        require(totals["prefix"] <= totals["cap"])
    require(len(queue) * 3 == len(artifacts))
    summary = {
        k: sum(t[k] for t in groups.values()) for k in next(iter(groups.values()))
    }
    ref_files = ["dossiers", "fit", "scan", "report", "matching", "profiles"]
    artifacts["queue.json"] = encoded(
        {
            "status": STATUS,
            "validated": False,
            "disclosure_allowed": False,
            "groups": groups,
            "queue": queue,
            "cap_per_1000_km2": RATE,
            "veto_m": BUFFER,
            "nms_m": 60,
            "summary": summary,
            "bands": [
                "grid_elevation_m",
                "vertical_uncertainty_m_if_supplied",
                "backscatter_native_if_supplied",
                "elevation_minus_31x31_valid_mean_m",
            ],
            "layout": "Numpy C,Y,X. Grid north up, east right. Centre pixel at position. Missing = NaN or null.",
            "step_m": STEP,
            "half_width_m": STEP * HALF,
            "seeds": SEEDS,
            "rank_order": "Within fold after NMS, before controls. No cross-fold score comparison.",
            "provenance": {
                "refinement_sha256": FROZEN,
                "uk_snapshot_sha256": UK_SNAPSHOT,
                "mbes_manifest_sha256": report["inputs"]["manifest"],
                "uk_strict_sha256": UK_STRICT,
                "controls": pins,
                "code_sha256": {
                    n: checked(DEST.with_name(n + ".py")) for n in ref_files
                },
            },
        }
    )
    artifacts["manifest.json"] = encoded({k: digest(v) for k, v in artifacts.items()})
    require(sum(len(v) + 4096 for v in artifacts.values()) < LIMIT)
    return artifacts, summary


def audit_public(artifacts):
    # No sensitive patterns in command-line arguments. Search the Git index and local delivery.
    entries = json.loads(artifacts["queue.json"])["queue"]
    patterns = [item["ref"].encode() for item in entries]
    for item in entries:
        record = json.loads(artifacts[item["ref"] + ".json"])
        require(
            record["status"] == STATUS
            and not record["validated"]
            and not record["disclosure_allowed"]
        )
        lon, lat = record["position"]["wgs84_lon_lat"]
        for pair in ((lon, lat), (lat, lon)):
            patterns.extend(
                sep.join(str(v) for v in pair).encode() for sep in (",", ", ")
            )
    # Read local index blobs without passing sensitive queries to Git.
    staged = git("ls-files", "--stage", "-z")
    objects = [v.split(b" ", 2)[1] for v in staged.split(b"\0") if v]
    contents = git("cat-file", "--batch", payload=b"\n".join(objects) + b"\n")
    require(not any(v in contents or v in staged for v in patterns))
    sizes = {len(v) for v in artifacts.values()}
    hashes = {digest(v) for v in artifacts.values()}
    delivery = local(Path("data/processed"))
    require(delivery.is_dir())
    public = [Path(os.fsdecode(s)) for s in git("ls-files", "-z").split(b"\0") if s]
    public.extend(delivery.rglob("*"))
    public.extend(
        [
            DEST.with_name("dossiers.py"),
            DEST.with_name("test_dossiers.py"),
            Path("research/audits/DOSSIERS.md"),
        ]
    )
    pattern = re.compile(b"|".join(map(re.escape, patterns))) if patterns else None
    for p in public:
        local(p)
        if p.is_dir() or not p.exists():
            continue
        require(p.is_file() and not any(s in os.fsencode(p) for s in patterns))
        if p.stat().st_size in sizes:
            require(sha(p) not in hashes)
        if pattern:
            with p.open("rb") as stream:
                overlap = b""
                while chunk := stream.read(1024 * 1024):
                    require(pattern.search(overlap + chunk) is None)
                    overlap = chunk[-128:]


def compare(root, artifacts):
    secure(root, True)
    require({p.name for p in root.iterdir()} == set(artifacts))
    ignored([root / name for name in artifacts])
    for name, blob in artifacts.items():
        p = root / name
        secure(p, False)
        require(sha(p) == digest(blob))


def publish_private(artifacts, verify):
    root = HOME / "queue"
    require(
        all(
            re.fullmatch(
                r"(?:[a-f0-9]{32}\.(?:json|png|npy)|(?:queue|manifest)\.json)", name
            )
            for name in artifacts
        )
    )
    ignored([root / name for name in artifacts])
    if verify or root.exists():
        compare(root, artifacts)
        return
    # Entire generation is validated in memory first. Never overwrite a prior run.
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        stage = Path(tmp).absolute().relative_to(Path.cwd())
        secure(stage, True)
        ignored([stage / name for name in artifacts])
        for name, blob in artifacts.items():
            fd = os.open(
                stage / name,
                os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY,
                0o600,
            )
            with os.fdopen(fd, "wb") as stream:
                stream.write(blob)
        compare(stage, artifacts)
        require(not local(root).exists())
        stage.rename(root)
    compare(root, artifacts)


def main(argv):
    os.umask(0o077)
    phase = "guard"
    # Suppress Python and native diagnostics, including paths from GDAL and input parsers.
    stdout = os.dup(1)
    try:
        with open(os.devnull, "wb") as null:
            os.dup2(null.fileno(), 1)
            os.dup2(null.fileno(), 2)
        require(argv in ([], ["--verify"]))
        verify = bool(argv)
        guard(verify)
        phase = "inputs or replay"
        artifacts, summary = generate()
        phase = "leak audit"
        audit_public(artifacts)
        phase = "private comparison"
        publish_private(artifacts, verify)
        message = dict(
            verified=verify, **summary, bytes=sum(map(len, artifacts.values()))
        )
        os.write(stdout, encoded(message))
        return 0
    except Exception:  # noqa: BLE001 - never surface private input paths
        os.write(stdout, f"Private review stopped ({phase}).\n".encode())
        return 1
    finally:
        os.close(stdout)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
