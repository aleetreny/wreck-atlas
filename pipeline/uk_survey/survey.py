"""Environment Agency PM_1531. Run at project root. No feature detection."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import time
import zipfile

from bs4 import BeautifulSoup
import numpy as np
import pyarrow.parquet as pq
import pyproj
import rasterio
from rasterio.io import MemoryFile
from rasterio.windows import Window
import requests

RAW = Path("data/raw/uk_survey")
OUT = Path("data/interim/uk_survey")
POINTS = OUT.parent / "public_points.parquet"
PROJ_GRID = "uk_os_OSTN15_NTv2_OSGBtoETRS.tif"
EA = "https://environment.data.gov.uk/"
INDEX = EA + "KB6uNVj5ZcJr7jUP/ArcGIS/rest/services/Bathymetry_Catalogues/FeatureServer/0/query"
LICENSE = EA + "dataset/5fa53736-11f5-417b-b160-9ac98bd012f5"
OGL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
CREDIT = "© Environment Agency copyright and/or database right 2019. All rights reserved."
BASE = EA + "tiles/collections/survey/bathymetry_coastal_multibeam/2014/0.5/"
TILES = "TG5000 TG5500 TM4555 TM4560 TM4565 TM5080 TM5085 TM5090 TM5095 TM5580 TM5585 TM5590 TM5595".split()
NODATA = -9999
REGIONS = {"north": (653000, 283000, 657000, 304000), "south": (646000, 255000, 649000, 268000)}


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(path, url, limit):
    if path.is_file():
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".part")
    with requests.get(url, stream=True, timeout=150) as response:
        response.raise_for_status()
        with tmp.open("wb") as dst:
            for chunk in response.iter_content(1024 * 1024):
                if dst.tell() + len(chunk) > limit:
                    raise ValueError("Unexpected file size")
                dst.write(chunk)
    tmp.replace(path)


def metadata():
    sources = {"ea_licence.html": LICENSE, PROJ_GRID: "https://cdn.proj.org/" + PROJ_GRID,
               "uk_os_README.txt": "https://cdn.proj.org/uk_os_README.txt"}
    for offset in (0, 2000, 4000):
        params = dict(where="1=1", f="geojson", outFields="*", outSR=27700,
                      resultRecordCount=2000, resultOffset=offset, orderByFields="objectid")
        sources[f"ea_index_{offset}.json"] = requests.Request("GET", INDEX, params=params).prepare().url
    files = {}
    index = collections.defaultdict(list)
    for name, url in sources.items():
        path = RAW / name
        fetch(path, url, 5_000_000)
        files[name] = dict(url=url, sha256=sha(path))
        if name.startswith("ea_index"):
            for feature in json.loads(path.read_bytes())["features"]:
                attrs = feature["properties"]
                if attrs["project_id"] == "PM_1531":
                    if attrs["srvy_type"] != "COASTAL MULTIBEAM" or float(attrs["resolution"]) != 0.5:
                        raise ValueError(attrs)
                    index[attrs["filename"]].append(attrs["objectid"])
    page = BeautifulSoup((RAW / "ea_licence.html").read_bytes(), "html.parser")
    if not page.find("a", href=OGL, string="Open Government Licence") or CREDIT not in page.get_text():
        raise ValueError("Review Environment Agency licence")
    if len(index) != 84:
        raise ValueError("Check changed catalogue")
    return files, index


def inventory(index, archives, valid, rejected):
    for file in sorted(RAW.rglob("2014_*.zip")):
        tile = file.stem.split("_")[1]
        if tile not in TILES:
            raise ValueError(file)
        archive = str(file.relative_to(RAW))
        if archive in archives:
            continue
        with zipfile.ZipFile(file) as z:
            members = []
            for i, item in enumerate(z.infolist()):
                name = item.filename
                if name not in index or item.file_size > 40_000_000:
                    raise ValueError(name)
                content = z.read(item)
                digest = hashlib.sha256(content).hexdigest()
                members.append([name, digest])
                if name in valid and valid[name]["sha256"] == digest:
                    continue
                # A valid ZIP CRC does not guarantee the server assembled a valid ASCII grid.
                lines = content.splitlines()[6:]
                if len(lines) != 2000 or any(len(line.split()) != 2000 for line in lines):
                    rejected.append([archive, i, name, len(lines)])
                    continue
                if name in valid:
                    raise ValueError(f"Conflicting well-formed copies for {name}")
                valid[name] = dict(archive=archive, member=i, sha256=digest, index_ids=index[name])
            archives[archive] = dict(sha256=sha(file), bytes=file.stat().st_size,
                                     url=BASE+tile, members=members)


def inputs(index, snapshot, download):
    archives, valid, rejected = {}, {}, []
    inventory(index, archives, valid, rejected)
    expected = snapshot["inputs"]
    # Re-request only missing grids. Defra occasionally returns a 404 or a
    # structurally damaged member inside an otherwise correct ZIP.
    if download:
        for attempt in range(4):
            urls = {expected[n]["url"] for n in expected.keys() - valid.keys()}
            if not urls:
                break
            for url in sorted(urls):
                if url not in {BASE + t for t in TILES}:
                    raise ValueError(url)
                tile = url.split("/")[-1]
                try:
                    fetch(RAW/f"download{attempt}"/f"2014_{tile}.zip", url, 100_000_000)
                except requests.HTTPError as exc:
                    if exc.response.status_code != 404:
                        raise
                    time.sleep(2)
            inventory(index, archives, valid, rejected)
    failures = [n for n, d in expected.items() if valid.get(n, {}).get("sha256") != d["sha256"]]
    if failures:
        raise ValueError(f"Missing or changed ASCII grids. Preserve original ZIPs: {failures}")
    return archives, {n: valid[n] for n in expected}, rejected


def read_asc(name, item):
    with zipfile.ZipFile(RAW / item["archive"]) as z:
        data = z.read(z.infolist()[item["member"]])
    if hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise ValueError(name)
    with MemoryFile(data, ext=".asc") as mem, mem.open() as src:
        x = 600000 + 1000 * int(name[2:4])
        y = (300000 if name.startswith("tg") else 200000) + 1000 * int(name[4:6])
        expected = rasterio.transform.from_origin(x, y+1000, 0.5, 0.5)
        if (src.transform != expected or src.nodata != NODATA or src.shape != (2000, 2000)
                or src.count != 1 or src.driver != "AAIGrid"):
            raise ValueError(name)
        values = src.read(1, out_dtype="float32")
        measured = values[values != NODATA]
        if not np.all(np.isfinite(measured) & (np.abs(measured) < 100)):
            raise ValueError(name)
    return x, y, values


def build(region, valid):
    left, bottom, right, top = REGIONS[region]
    path = OUT / f"ea_PM_1531_{region}.tif"
    transform = rasterio.transform.from_origin(left, top, .5, .5)
    groups = collections.defaultdict(list)
    for name in sorted(valid):
        groups[name[:6]].append(name)
    pixels = repeats = 0
    with rasterio.open(path, "w", driver="GTiff", height=2*(top-bottom), width=2*(right-left),
                       count=1, dtype="float32", crs="EPSG:27700", transform=transform,
                       nodata=NODATA, compress="deflate", predictor=3, tiled=True,
                       blockxsize=256, blockysize=256, sparse_ok=True) as dst:
        dst.update_tags(project_id="PM_1531", vertical_datum="Ordnance Datum Newlyn",
                        attribution=CREDIT, licence=OGL, source=LICENSE)
        dst.set_band_description(1, "Elevation (m ODN)")
        dst.set_band_unit(1, "m")
        for cell, names in groups.items():
            if (int(cell[2:4]) >= 50) != (region == "north"):
                continue
            grid = np.full((2000, 2000), NODATA, dtype="float32")
            # One cell per location. Last survey end date wins only where valid.
            for name in names:
                x, y, data = read_asc(name, valid[name])
                ok = data != NODATA
                repeats += int(np.sum(ok & (grid != NODATA)))
                grid[ok] = data[ok]
                valid[name].update(region=region, cells=int(ok.sum()))
            pixels += int(np.sum(grid != NODATA))
            dst.write(grid, 1, window=Window(2*(x-left), 2*(top-y-1000), 2000, 2000))
    return path, dict(path=str(path), sha256=sha(path), pixels=pixels, overlapping_cells=repeats,
                      projected_km2=pixels * 0.25e-6, bytes=path.stat().st_size)


def measure(path, stats, points):
    with rasterio.open(path) as src:
        if src.crs.to_epsg() != 27700 or src.res != (.5, .5) or src.nodata != NODATA:
            raise ValueError(path)
        observed = sum(int(np.count_nonzero(src.read_masks(1, window=w))) for _, w in src.block_windows(1))
        if observed != stats["pixels"]:
            raise ValueError("Reopened raster coverage mismatch")
        rows, cols = rasterio.transform.rowcol(src.transform, points.x, points.y)
        inside = (rows >= 0) & (cols >= 0) & (rows < src.height) & (cols < src.width)
        hits = []
        for i in np.flatnonzero(inside):
            p = points.iloc[i]
            window = Window(int(cols[i])-100, int(rows[i])-100, 200, 200)
            a = src.read(1, window=window, boundless=True, fill_value=NODATA)
            if a[100, 100] != NODATA:
                hits.append(dict(source=p.source, source_id=p.source_id, raster=path.name,
                                 elevation_m_odn=float(a[100, 100]), valid_fraction_100m=float(np.mean(a != NODATA))))
        stats.update(in_bounds=len(points[inside]), valid_centres=len(hits),
                     below_odn=sum(h["elevation_m_odn"] < 0 for h in hits),
                     full_100m=sum(h["valid_fraction_100m"] == 1 for h in hits))
        return hits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Fetch missing Defra tiles for the pinned grids")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    files, index = metadata()
    snapshot = json.loads(Path(__file__).with_name("snapshot.json").read_text())
    if files[PROJ_GRID]["sha256"] != snapshot["ostn15_sha256"] or sha(POINTS) != snapshot["points_sha256"]:
        raise ValueError("OSTN15 or public points changed")
    archives, valid, rejected = inputs(index, snapshot, args.download)
    missing = sorted(index.keys() - valid.keys())
    print(len(valid), "valid files. Missing:", missing, flush=True)
    pyproj.datadir.append_data_dir(str(RAW.resolve()))
    tr = pyproj.Transformer.from_crs(4326, 27700, always_xy=True)
    points = pq.read_table(POINTS, columns=["source","source_id","lat","lon"]).to_pandas()
    points = points.query("source in ['UKHO','AWOIS','ENC','INFOMAR'] and 51 < lat < 54 and 0 < lon < 3").copy()
    points["x"], points["y"] = tr.transform(points.lon.values, points.lat.values)
    op = tr.get_last_used_operation()
    if PROJ_GRID not in op.definition or points.duplicated(["source","source_id"]).any():
        raise ValueError("Check OSTN15 and public keys")
    rasters, hits = {}, []
    for region in REGIONS:
        path, stats = build(region, valid)
        hits.extend(measure(path, stats, points))
        rasters[region] = stats
        print(region, stats, flush=True)
    if len({(p["source"],p["source_id"]) for p in hits}) != len(hits):
        raise ValueError("Duplicate key in coverage")
    hitfile = OUT/"public_overlap.json"
    hitfile.write_text(json.dumps(hits, indent=2)+"\n")
    manifest = dict(project="Environment Agency PM_1531", attribution=CREDIT, licence=OGL,
                    metadata=files, archives=archives, rejected=rejected, selected=valid, missing=missing,
                    crs="EPSG:27700", step_m=[.5,.5], vertical="m ODN", transform=op.definition,
                    operation_accuracy_m=op.accuracy, points_sha256=sha(POINTS), rasters=rasters,
                    overlap_sha256=sha(hitfile), sources=collections.Counter(p["source"] for p in hits))
    (OUT/"manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True)+"\n")
    if ({k: v["sha256"] for k, v in rasters.items()} != snapshot["rasters"]
            or manifest["overlap_sha256"] != snapshot["overlap_sha256"]):
        raise ValueError("Output changed. Check GDAL and PROJ versions.")


if __name__ == "__main__":
    main()
