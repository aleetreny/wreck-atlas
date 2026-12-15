"""Screen UKHO surveys by published footprints only and verify AUCHD against native depth."""

import json
import re

import shapely
from acquire import RAW, WORK, save
from extension import native_support, regional
from grid import points
from shapely.geometry import shape


def screen():
    records = json.loads((RAW / "uk.json").read_bytes())["data"]["metadataDataset"]
    p = points()
    p = p[p.source == "UKHO"]
    tree = shapely.STRtree(shapely.points(p.lon, p.lat))
    rows = []
    covered = set()
    unknown = 0
    for item in records:
        title = item["resourceTitle"]
        if not re.search(r"\bHI\d+", title):
            continue
        steps = [
            j["spatialResolution"]
            for j in item["datasetSpatialResolutions"]
            if j["spatialResolutionType"]["spatialResolutionType"] == "distance"
            and 0.5 <= j["spatialResolution"] <= 2
        ]
        if not steps:
            continue
        extent = item["derivedSpatialExtent"]
        if extent["crs"] != 4326:
            unknown += 1
            continue
        hits = tree.query(shapely.make_valid(shape(extent)), predicate="intersects")
        covered.update(hits.tolist())
        rows.append(
            {
                "id": item["id"],
                "title": title,
                "steps": steps,
                "public_ukho_records": len(hits),
                "listed_bytes": sum(f["size"] for f in item["datafiles"]),
            }
        )
    rows.sort(key=lambda r: (-r["public_ukho_records"], r["listed_bytes"], r["id"]))
    save(WORK / "uk_footprints.json", rows)
    return {
        "hi_skipped_crs": unknown,
        "hi_entries": len(rows),
        "hi_nonempty": sum(bool(r["public_ukho_records"]) for r in rows),
        "hi_distinct_catalogue": len(covered),
        "hi1366": next(r for r in rows if "HI1366 " in r["title"]),
    }


if __name__ == "__main__":
    out = {"uk_footprints_only": screen(), "au_native": native_support(regional())[0]}
    save(WORK / "survey_screen.json", out)
    print(out)
