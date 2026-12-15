"""Wreck Inventory of Ireland. Validate the official bulk export against the map."""

import csv
import json
import math
import re

from pipeline.acquire import RAW, fetch, sha

CATALOGUE = (
    "https://data.gov.ie/dataset/national-monuments-service-wreck-inventory-of-ireland"
)
CKAN = CATALOGUE.replace("/dataset/", "/api/3/action/package_show?id=")
ITEM = (
    "https://www.arcgis.com/sharing/rest/content/items/d4b084c880b546fabe38345461b563d2"
)
BULK = RAW / "wiid_bulk"
CREDIT = "National Monuments Service, Government of Ireland"
BLOCKED = re.compile(r"wrecksite|gmwd|uboat[.]net|wikipedia|wikimedia", re.I)
NOTICE = "we regret that we are unable to supply descriptive details"


def check_rights(catalogue):
    if not (
        catalogue.get("license_id") == "CC-BY-4.0"
        and catalogue.get("license_url")
        == "https://creativecommons.org/licenses/by/4.0/"
        and catalogue.get("organization", {}).get("title")
        == "Department of Housing, Local Government and Heritage"
        and [r["url"] for r in catalogue["resources"]] == [ITEM + "/data"]
    ):
        raise ValueError("Recheck WIID attribution, license or data URL")


def acquire():
    check_rights(fetch("wiid_bulk/catalogue.json", CKAN)["result"])
    info = fetch("wiid_bulk/item.json", ITEM + "?f=json")
    path = fetch("wiid_bulk/full.csv", ITEM + "/data")
    if path.stat().st_size != info["size"]:
        raise ValueError("WIID truncated or item changed")


def split(rows, located):
    seen = set()
    for r in rows:
        code = r["Wreck No"]
        if (
            not re.fullmatch("W[0-9]+", code)
            or code in seen
            or None in r
            or None in r.values()
        ):
            raise ValueError("Malformed or duplicate WIID record")
        seen.add(code)
        lat, lon = float(r["DD_Lat"]), float(r["DD_Long"])
        if not math.isfinite(lat) or not math.isfinite(lon):
            raise ValueError("Non-finite WIID coordinates")
        if lat == 0 and lon == 0:
            if code in located:
                raise ValueError("WIID position changed")
            yield r
        elif (
            code not in located
            or abs(lat - located[code][0]) > 1e-6
            or abs(lon - located[code][1]) > 1e-6
        ):
            raise ValueError("WIID geographies diverge")
    if not located.keys() <= seen:
        raise ValueError("Partial WIID export")


def unlocated():
    from pipeline.normalize import NONSHIP, arc_iter, row

    for name, url in [
        ("catalogue.json", CKAN),
        ("item.json", ITEM + "?f=json"),
        ("full.csv", ITEM + "/data"),
    ]:
        path = BULK / name
        side = json.loads((BULK / (name + ".meta")).read_bytes())
        if sha(path) != side["sha256"] or side["url"] != url:
            raise ValueError("Unverified WIID export")
    check_rights(json.loads((BULK / "catalogue.json").read_bytes())["result"])
    info = json.loads((BULK / "item.json").read_bytes())
    path = BULK / "full.csv"
    if (
        info["size"] != path.stat().st_size
        or info["licenseInfo"]
        or info["accessInformation"] != "National Monuments Service"
    ):
        raise ValueError("Check specific conditions on bulk WIID records")
    located = {
        r["Wreck_No"]: (float(r["DD_Lat"]), float(r["DD_Long"]))
        for _, r, _ in arc_iter(RAW / "wiid")
    }
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for r in split(csv.DictReader(handle), located):
            kind = r["Classification"]
            secondary = any(BLOCKED.search(v) for v in r.values())
            desc = r["Description"].strip()
            yield row(
                "WIID",
                r["Wreck No"],
                None,
                None,
                source_url=CATALOGUE,
                name=r["Wreck Name"],
                ship_type=kind,
                year_sunk=r["Date_of_Loss_Year_Only"],
                loss_date=r["Date of Loss"],
                secondary_record=secondary,
                status="unlocated",
                narrative=None
                if desc.casefold().startswith(NOTICE) or secondary
                else desc,
                exclusion="third_party"
                if secondary
                else "non_vessel"
                if NONSHIP.match(kind)
                else "no_position",
            )


if __name__ == "__main__":
    acquire()
