"""Fixed input receipts, sensor/coverage checks, and multiplicity-safe survey crosswalk."""

import json
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio as rio
from acquire import RAW, WORK, fetch, save, setup, sha
from blue import contributors

MANIFEST = Path(__file__).with_name("inputs.json")


def inventory():
    records = {}
    for receipt in sorted(RAW.glob("*.json")):
        raw = receipt.with_suffix("")
        if not raw.is_file():
            continue
        meta = json.loads(receipt.read_bytes())
        if sha(raw) != meta["sha256"] or raw.stat().st_size != meta["bytes"]:
            raise ValueError("Bad source receipt")
        records[raw.name] = meta
    return records


def replay():
    items = json.loads(MANIFEST.read_bytes())
    for key, meta in items.items():
        if Path(key).name != key or not meta["url"].startswith("https://"):
            raise ValueError("Invalid source")
        fetch(key, meta["url"], meta["sha256"])
    assert inventory() == items


def summary():
    s = json.loads((RAW / "uk.json").read_bytes())["data"]["metadataDataset"]
    campaigns = [p.stem[3:] for p in RAW.glob("ie_*.zip")]
    matches = []
    for v in s:
        for f in v["foreignSystems"]:
            for ref in f["foreignSystemIds"]:
                code = ref["code"].replace("-", "_")
                for campaign in campaigns:
                    if " GSI " + campaign + " " in code:
                        matches.append(
                            {
                                "ukho_id": v["id"],
                                "infomar": campaign,
                                "archive": ref["code"],
                            }
                        )
    save(WORK / "ukho_matches.json", matches)
    sources = Counter()
    for p in RAW.glob("BH*.tiff"):
        for row in contributors(p.with_suffix(".xml")):
            sources[row["source_survey_id"]] += int(row["count"])
    au = gpd.read_file(RAW / "wam.geojson")
    with rio.open(next(WORK.glob("au_Fremantle*_1.tif"))) as src:
        a = au.to_crs(src.crs)
        west, south, east, north = src.bounds
        inside = a.cx[west:east, south:north]
        overlap = sum(
            int(np.isfinite(v[0]))
            for v in src.sample([(g.x, g.y) for g in inside.geometry])
        )
    # S-102 soundings can be blended or interpolated. Do not infer the sensor from grid spacing.
    from gallery import charts
    from grid import points

    df = points()
    s102 = {}
    for file in sorted(RAW.glob("*.h5")):
        with rio.open(file) as src:
            z = src.read(1, masked=True)
            u = src.read(2, masked=True)
            key = str(src.res[0])
            out = s102.setdefault(
                key, {"files": 0, "valid": 0, "submerged": 0, "reference_pixels": 0}
            )
            out["files"] += 1
            out["valid"] += int(z.count())
            out["submerged"] += int(np.ma.filled((z > 0) & (u >= 0), False).sum())
            out["reference_pixels"] += sum(
                1
                for pt, r, c in charts(src, None, df)
                if not np.ma.is_masked(z[r, c]) and z[r, c] > 0
            )
    save(
        WORK / "sources.json",
        {
            "blue": len(list(RAW.glob("BH*.tiff"))),
            "blue_distinct_contributor_strings": len(sources),
            "ukho_inventory": len(s),
            "ukho_matches": len(matches),
            "ukho_distinct_gsi": len({v["infomar"] for v in matches}),
            "infomar": len(campaigns),
            "backscatter": len(list(RAW.glob("bs_*.zip"))),
            "wam_rows": len(au),
            "wam_in_extent": len(inside),
            "wam_at_measured_pixel": overlap,
            "s102": s102,
        },
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    setup()
    if args.freeze:
        fetch(
            "ie.json",
            "https://data.gov.ie/api/3/action/package_search?q=INFOMAR%20bathymetry&rows=50",
        )
        fetch(
            "au.xml",
            "https://warehouse.ausseabed.gov.au/geoserver/ows?service=WFS&request=GetCapabilities",
        )
        save(MANIFEST, inventory())
    elif args.replay:
        RAW.mkdir(exist_ok=True, parents=True)
        replay()
    else:
        assert inventory() == json.loads(MANIFEST.read_bytes())
        summary()
