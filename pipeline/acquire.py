"""Immutable per-response cache for the public catalogues. Run from repository root."""

import hashlib
import io
import json
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests

RAW = Path("data/raw/catalog")
UK = "https://datahub.admiralty.co.uk/portal/sharing/rest/content/items/"
WFS = "https://ows.emodnet-humanactivities.eu/geoserver/emodnet/ows"
MASS = "https://mass.cultureelerfgoed.nl/api/v1/"
ENC = "https://gis.charttools.noaa.gov/arcgis/rest/services/encdirect/enc_"
WD = "https://query.wikidata.org/sparql"
AW = "https://services1.arcgis.com/eGSDp8lpKe5izqVc/arcgis/rest/services/AWOIS_Wrecks/FeatureServer/0"
AW_ALL = "https://services5.arcgis.com/HDRa0B57OVrv2E1q/ArcGIS/rest/services/Wrecks_and_Obstructions/FeatureServer/0"
AGENT = "WreckAtlas/0.1 (historical data research; github.com/aleetreny/wreck-atlas)"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def atomic(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def fetch(key, url, params=None, pause=0):
    dest = RAW / key
    side = Path(str(dest) + ".meta")
    req = requests.Request("GET", url, params=params).prepare().url
    if dest.exists() and side.exists():
        info = json.loads(side.read_bytes())
        if info["url"] != req or info["sha256"] != sha(dest):
            raise ValueError(f"Cache mismatch {dest}. Archive it before refreshing.")
        return json.loads(dest.read_bytes()) if key.endswith(".json") else dest
    for n in range(4):
        if pause:
            time.sleep(pause)
        try:
            r = requests.get(req, headers={"User-Agent": AGENT}, timeout=(12, 145))
            r.raise_for_status()
            data = r.content
            if key.endswith(".json"):
                value = r.json()
                if isinstance(value, dict) and "error" in value:
                    raise ValueError(str(value["error"])[:300])
            elif key.endswith((".zip", ".xlsx")):
                if not zipfile.is_zipfile(io.BytesIO(data)):
                    raise ValueError("not a zip")
            elif not data or b"<html" in data[:500].lower():
                raise ValueError("empty or html")
            atomic(dest, data)
            info = dict(
                url=req,
                sha256=sha(dest),
                bytes=len(data),
                last_modified=r.headers.get("Last-Modified"),
                etag=r.headers.get("ETag"),
                fetched=datetime.now(timezone.utc).isoformat(),
                attempts=n + 1,
            )
            atomic(side, json.dumps(info, ensure_ascii=False, indent=2).encode())
            print("OK", key, len(data), flush=True)
            return value if key.endswith(".json") else dest
        except (requests.RequestException, ValueError) as error:
            print("RETRY", key, n + 1, str(error)[:200], flush=True)
            if n == 3:
                raise
            wait = getattr(getattr(error, "response", None), "headers", {}).get(
                "Retry-After", "0"
            )
            time.sleep(max(3**n, int(wait) if wait.isdigit() else 10))


def wfs(layer):
    obj = fetch(
        layer + ".json",
        WFS,
        dict(
            service="WFS",
            request="GetFeature",
            version="2.0.0",
            typeNames="emodnet:" + layer,
            count=150000,
            outputFormat="application/json",
        ),
    )
    ids = [f["id"] for f in obj["features"]]
    if len(set(ids)) != int(obj["numberMatched"]) or len(ids) != len(set(ids)):
        raise ValueError(f"Partial WFS {layer}")


WPI = "https://services7.arcgis.com/xuAg12SDp2ow0Fb8/arcgis/rest/services/UpdatedPub150/FeatureServer/0"
WIID = "https://services3.arcgis.com/ArIWe98F0BECP9pn/arcgis/rest/services/Wrecks/FeatureServer/3"
NMRW = "https://services7.arcgis.com/YFaBqL5jL3y8fq7s/arcgis/rest/services/NMRW/FeatureServer/0"
HES = "https://inspire.hes.scot/AtomService/DATA/Canmore_Points.zip"


def arc(prefix, url, where="1=1"):
    ids = fetch(
        prefix + "/ids.json",
        url + "/query",
        dict(where=where, returnIdsOnly="true", f="json"),
    )
    key = ids["objectIdFieldName"]
    allids = sorted(ids["objectIds"] or [])
    seen = []
    size = 400 if prefix.startswith(("aw", "enc/")) else 120
    for n in range(0, len(allids), size):
        batch = allids[n : n + size]
        selector = (
            dict(where=f"{key} BETWEEN {batch[0]} AND {batch[-1]}")
            if prefix.startswith("aw")
            else dict(objectIds=",".join(map(str, batch)))
        )
        data = fetch(
            f"{prefix}/{n:06d}.json",
            url + "/query",
            dict(
                **selector, outFields="*", outSR=4326, returnGeometry="true", f="json"
            ),
        )
        for f in data["features"]:
            seen.append(f["attributes"][key])
    if sorted(seen) != allids or len(seen) != len(set(seen)):
        raise ValueError(f"Partial ArcGIS layer {prefix} {len(seen)}/{len(allids)}")


def enc(scale):
    endpoint = ENC + scale + "/MapServer"
    meta = fetch("enc/" + scale + ".json", endpoint, {"f": "json"})
    for layer in meta["layers"]:
        kind = layer["name"].split(".")[-1].lower()
        if kind in ("wreck_point", "wreck_area"):
            arc("enc/" + scale + "_" + kind, endpoint + "/" + str(layer["id"]))


def wikidata():
    query = """SELECT ?item ?coord ?label ?image ?loss ?event ?site WHERE {
    ?item wdt:P31 wd:Q852190 .
    OPTIONAL {?item wdt:P625 ?coord}
    OPTIONAL {?item rdfs:label ?label FILTER(LANG(?label)="en")}
    OPTIONAL {?item wdt:P18 ?image}
    OPTIONAL {?item wdt:P576 ?loss}
    OPTIONAL {?item wdt:P585 ?event}
    OPTIONAL {?site schema:about ?item; schema:isPartOf <https://en.wikipedia.org/>}
    }"""
    fetch("wikidata.json", WD, dict(query=query, format="json"))


def mass_details():
    index = fetch("mass.json", MASS + "list/")
    for row in index:
        if row["type"] == "wreck":
            ident = str(int(row["id"]))
            fetch("mass/" + ident + ".json", MASS + "get/" + ident, pause=5.2)


def photos(name):
    url = "https://api.sketchfab.com/v3/models?user=" + name
    page = 0
    while url:
        if not url.startswith("https://api.sketchfab.com/v3/models?"):
            raise ValueError(url)
        d = fetch(f"photos/{name}-{page}.json", url)
        url = d["next"]
        page += 1


def supplemental():
    # A frozen mirror of the individual federal KMZ areas, used to restore untruncated histories.
    base = "https://raw.githubusercontent.com/jalbertbowden/AWOIS-data/1cc28dc31907b9bf9b710b850419298ba6f0b8a9/AWOIS/"
    with ThreadPoolExecutor(3) as pool:
        list(
            pool.map(
                lambda c: fetch(
                    "aw_kmz/" + c + ".zip", base + "AWOIS_" + c + "-Wrecks.kmz"
                ),
                "ABCDEFGHIJKLMNOPQRTVWXYZ",
            )
        )
    for key in [
        "bf7e1fd46d2e44de9516bab32cf590eb",
        "876f3b8bcd09402cb04630ddceb9874e",
        "7e6f3045663a4d4991cf5b6b63e849fa",
    ]:
        page = 0
        url = "https://api.sketchfab.com/v3/collections/" + key + "/models"
        while url:
            if not url.startswith("https://api.sketchfab.com/v3/collections/"):
                raise ValueError("Offsite collection")
            obj = fetch(f"collections/{key}-{page}.json", url)
            url = obj["next"]
            page += 1


WOA = "https://www.ncei.noaa.gov/data/oceans/woa/WOA23/"


def collect():
    tasks = {
        "ukho": lambda: fetch("ukho.zip", UK + "60c0908526b844a68494c038a457e1a7/data"),
        "infomar": lambda: fetch(
            "infomar.zip",
            "https://gsi.geodata.gov.ie/downloads/Marine/Data/Downloads/Shapefiles/IE_GSI_MI_Shipwrecks_IE_Waters_WGS84_LAT.zip",
        ),
        "oxrep": lambda: fetch(
            "oxrep.xlsx",
            "https://oxrep.site.ox.ac.uk/sites/g/files/vzsiac3281/files/oxrep_shipwrecks_database_2.1_march_2017.xlsx",
        ),
        "harvard": lambda: fetch(
            "harvard.xlsx",
            "https://dataverse.harvard.edu/api/access/datafile/3590067?format=original",
        ),
        "mass": lambda: fetch("mass.json", MASS + "list/"),
        "aw": lambda: arc("aw", AW),
        "aw_all": lambda: arc("aw_all", AW_ALL),
        "heritage": lambda: wfs("heritageshipwrecks"),
        "ww": lambda: wfs("wwshipwrecks"),
        "wd": wikidata,
        "extra": supplemental,
        "hes": lambda: fetch("scotland.zip", HES),
        "wales": lambda: arc("wales", NMRW, "site_type LIKE '%WRECK%'"),
        "wiid": lambda: arc("wiid", WIID),
        "royal_navy": lambda: fetch(
            "royal_navy.pdf",
            "https://www.3hconsulting.com/research/royalnavyshipwecks.pdf",
        ),
        "lic_heritage": lambda: fetch(
            "license/heritage.xml",
            "https://emodnet.ec.europa.eu/geonetwork/srv/api/records/e965088b-a265-4517-84df-c49b156af8a7/formatters/xml",
        ),
        "australia": lambda: fetch(
            "australia.json",
            "https://auchd.dcceew.gov.au/public/wreck/mapSearch/results",
            {"mchType": "SHIPWRECK"},
        ),
        "basin": lambda: fetch("basinmask_04.msk", WOA + "MASKS/basinmask_04.msk"),
        "woa": lambda: fetch(
            "woa23.pdf", WOA + "DOCUMENTATION/WOA23_Product_Documentation.pdf"
        ),
        "marine": lambda: fetch(
            "marine.geojson",
            "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_10m_geography_marine_polys.geojson",
        ),
        "ports": lambda: arc("ports", WPI),
    }
    for scale in ["approach", "harbour", "coastal", "berthing", "general", "overview"]:
        tasks[scale] = lambda s=scale: enc(s)
    for name in ["NOAAMonitorNMS", "thunderbaynms", "NOAAOceanExploration"]:
        tasks[name] = lambda v=name: photos(v)
    errors = {}
    with ThreadPoolExecutor(5) as pool:
        jobs = {
            k: pool.submit(v)
            for k, v in tasks.items()
            if len(sys.argv) == 1 or k in sys.argv[1:]
        }
        for k, j in jobs.items():
            try:
                j.result()
            except Exception as exc:
                errors[k] = str(exc)[:300]
                print("FAIL", k, errors[k], flush=True)
    if errors:
        raise SystemExit(errors)


if __name__ == "__main__":
    if sys.argv[1:] == ["mass_details"]:
        mass_details()
    else:
        collect()
