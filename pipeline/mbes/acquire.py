"""Reproducible official survey inputs. Run from repository root."""

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

import requests

RAW = Path("data/raw/mbes")
WORK = Path("data/interim/mbes")
PRIVATE = Path("data/restricted/mbes")
GALLERY = Path("data/processed/gallery")
POINTS = WORK.parent / "public_points.parquet"
BLUE = "https://noaa-ocs-nationalbathymetry-pds.s3.amazonaws.com/"
SCHEME = (
    BLUE + "BlueTopo/_BlueTopo_Tile_Scheme/BlueTopo_Tile_Scheme_20261214_192226.gpkg"
)
UK = "https://seabedmappingservice-live.azurewebsites.net/api/featuremetadata"
IE = (
    "https://gsi.geodata.gov.ie/server/rest/services/Marine/"
    "IE_GSI_MI_Marine_Download_Seabed_Survey_Leg_Data_IE_Waters_WGS84/"
    "FeatureServer/0/query?f=json&where=1%3D1&outFields=%2A&returnGeometry=false"
)
AU = "https://warehouse.ausseabed.gov.au/geoserver/ows?service=WFS&request=GetFeature&typename=ausseabed:"
NCEI = "https://data.ngdc.noaa.gov/platforms/ocean/nos/coast/"
S102 = "https://noaa-s102-pds.s3.amazonaws.com/ed3.0.0/Mid_Atlantic/Atlantic_City/"
lock = Lock()


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(file, data):
    tmp = file.with_suffix(file.suffix + ".temp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2))
    tmp.replace(file)


def fetch(name, url, expected=None, limit=600):
    """Budget 15 GiB for raw inputs, reserve the rest for downstream stages."""
    path = RAW / name
    part = path.with_suffix(path.suffix + ".part")
    receipt = path.with_suffix(path.suffix + ".json")
    if receipt.exists():
        metadata = json.loads(receipt.read_bytes())
        if metadata["url"] != url:
            raise ValueError("URL changed for cached asset")
        expected = expected or metadata["sha256"]
    for attempt in range(3):
        try:
            if not path.exists():
                with requests.get(url, stream=True, timeout=(12, 90)) as response:
                    response.raise_for_status()
                    length = int(response.headers.get("content-length", 0))
                    if length > limit * 1024**2:
                        raise ValueError("oversize")
                    with part.open("wb") as stream:
                        for block in response.iter_content(1024**2):
                            with lock:
                                if stream.tell() + len(block) > limit * 1024**2:
                                    raise ValueError("oversize")
                                if (
                                    sum(p.stat().st_size for p in RAW.iterdir())
                                    > 15 * 1024**3
                                ):
                                    raise ValueError("raw budget")
                                stream.write(block)
                    if not part.stat().st_size or (
                        length
                        and not response.headers.get("content-encoding")
                        and length != part.stat().st_size
                    ):
                        raise OSError("incomplete download")
                if expected and sha(part) != expected:
                    raise ValueError("invalid checksum")
                with lock:
                    part.replace(path)
            digest = sha(path)
            if expected and digest != expected:
                raise ValueError("invalid checksum")
            with lock:
                save(
                    receipt,
                    {"url": url, "bytes": path.stat().st_size, "sha256": digest},
                )
            return path
        except (OSError, requests.RequestException):
            if attempt == 2:
                raise
            time.sleep(2**attempt)
        finally:
            with lock:
                part.unlink(missing_ok=True)


def batch(jobs, workers=4):
    def run(job):
        try:
            p = fetch(*job)
            print(p.name, p.stat().st_size, flush=True)
        except (OSError, ValueError, requests.RequestException) as exc:
            print(
                job[0],
                type(exc).__name__,
                getattr(getattr(exc, "response", None), "status_code", None),
                flush=True,
            )

    list(ThreadPoolExecutor(workers).map(run, jobs))


def noaa_pilot():
    # The overview of a variable-resolution BAG is too coarse for this pilot.
    jobs = []
    for section, bag in [
        ("H10001-H12000", "H11709_MB_1m_MLLW_1of2"),
        ("H12001-H14000", "H12604_MB_50cm_MLLW_1of3"),
    ]:
        jobs.append((bag + ".bag", f"{NCEI}{section}/{bag[:6]}/BAG/{bag}.bag"))
    s = "102US005NJ1CC262277.h5"
    jobs.append((s, S102 + s))
    batch(jobs)


def australia(regions):
    for region in regions:
        key = region + "_L0_Coverage"
        url = AU + key + "&outputformat=json&count=1"
        entry = json.loads(fetch(region + ".geojson", url).read_bytes())["features"][0][
            "properties"
        ]
        if (
            entry["LEGAL_CONS"] != "Creative Commons - Attribution 4.0 International"
            or entry["BATHY_TYPE"] != "Multibeam"
        ):
            print("Quarantine", region)
            continue
        batch([("au_" + region + ".zip", entry["DATA_URL"])])


def ireland(ids):
    items = json.loads(fetch("Leg.json", IE).read_bytes())["features"]
    urls = {f["attributes"]["SURVEY_ID"]: f["attributes"]["GRID_URL"] for f in items}
    batch([("ie_" + key + ".zip", urls[key]) for key in ids if key in urls], 3)


def setup():
    for d in (RAW, WORK, GALLERY):
        d.mkdir(exist_ok=True, parents=True)
    PRIVATE.mkdir(exist_ok=True, parents=True, mode=0o700)


if __name__ == "__main__":
    setup()
    batch([("uk.json", UK), ("scheme.gpkg", SCHEME)])
    noaa_pilot()
    ireland(["LIR17_02", "CV08_03"])
    australia(
        [
            "Sydney_Harbour_Bathymetry__2m_2004",
            "Fremantle_Cockburn_Sound_Bathymetry__2m_2004",
        ]
    )
