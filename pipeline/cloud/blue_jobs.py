"""Inventory NOAA 2–4 m tiles against public charted wrecks. No model locations."""

import json
from pathlib import Path
import xml.etree.ElementTree as ET
import re


from pipeline.cloud.language import ROOT, pack

RAW = Path("data/raw")
DB = Path("data/interim")
SCHEME = RAW / "mbes/scheme.gpkg"


def campaign(s):
    # Pool depth bands and subtiles belonging to a common hydrographic survey.
    m = re.match(r"^([A-Z]+\d{4,})", s.upper())
    return m[1] if m else re.split(r"_MB_|_MULTIBEAM", s.upper())[0]


def sources(tree):
    keys = [n.text for n in tree.findall(".//FieldDefn/Name")]
    for row in tree.findall(".//Row"):
        f = dict(zip(keys, [c.text or "" for c in row], strict=True))
        label = f["source_survey_id"].upper()
        if (
            f["bathy_coverage"] == "1"
            and f["coverage"] == "1"
            and f["license_name"].lower() == "cc0-1.0"
            and re.search("(_MB_|MULTIBEAM)", label)
            and "INTERPOLAT" not in label
        ):
            yield int(f["value"]), label, int(f["count"])


def public():
    import geopandas as gpd
    import pandas as pd

    obs = pd.read_parquet(
        DB / "linked.parquet",
        columns=[
            "rid",
            "source",
            "source_id",
            "lat",
            "lon",
            "position_quality",
            "regional_kind",
        ],
    )
    obs = obs[
        obs.source.isin(
            ["ENC", "AWOIS", "UKHO", "INFOMAR", "WIID", "HERITAGE", "FKNMS", "WAM"]
        )
    ].copy()
    return gpd.GeoDataFrame(
        obs, geometry=gpd.points_from_xy(obs.lon, obs.lat), crs=4326
    )


def build():
    import geopandas as gpd
    import pandas as pd
    import shapely

    t = gpd.read_file(SCHEME)
    counts = pd.DataFrame(
        [
            r
            for f in ["pilot", "inventory"]
            for r in json.loads((DB / f"blue_inventory/{f}.json").read_text())
        ],
        columns="tile res state total good mb".split(),
    )
    t = t.merge(counts, on="tile", validate="1:1")
    assert len(t) == len(counts) and t.state.eq("ok").all()
    held = [p for name in ["mbes", "transfer"] for p in (RAW / name).glob("BH*.xml")]
    blocked = {campaign(s) for p in held for _, s, _ in sources(ET.parse(p))}
    used = t[t.tile.isin({p.stem for p in held})]
    if len(used) < 300:
        raise ValueError("Missing holdouts")
    # A full degree buffer in both axes around each published evaluation tile.
    boxes = [
        shapely.box(a - 1, b - 1, c + 1, d + 1)
        for a, b, c, d in used.geometry.bounds.to_numpy()
    ]
    veto = shapely.union_all(boxes + [shapely.box(-85, 23, -78, 32)])
    t["ssl"] = ~shapely.intersects(t.geometry, veto)
    hits = t[["tile", "geometry"]].sjoin(public())
    points = {
        k: [[r.rid, r.lon, r.lat] for r in group.itertuples()]
        for k, group in hits.groupby("tile")
    }
    t = t.sort_values("tile")
    jobs = [
        dict(
            id=r.tile,
            url=r.GeoTIFF_Link,
            sha=r.GeoTIFF_SHA256_Checksum,
            xml_url=r.RAT_Link,
            xml_sha=r.RAT_SHA256_Checksum,
            res=int(r.res[0]),
            points=points.get(r.tile, []),
            ssl=bool(r.ssl),
            nominal=int(r.mb),
            product="BlueTopo",
            basin="US",
        )
        for r in t.itertuples()
        if r.mb
    ]
    summary = dict(
        total=len(t),
        crossed=len(points),
        eligible=len(jobs),
        crossed_eligible=sum(bool(j["points"]) for j in jobs),
        nominal_km2=sum(j["nominal"] * j["res"] ** 2 for j in jobs) * 1e-6,
        excluded_surveys=len(blocked),
        held_tiles=len(used),
        ssl_tiles=sum(j["ssl"] for j in jobs),
        ssl_nominal_km2=sum(j["nominal"] * j["res"] ** 2 for j in jobs if j["ssl"])
        * 1e-6,
    )
    pilot = sorted(
        (j for j in jobs if j["ssl"] and j["nominal"] >= 1000000),
        key=lambda j: (-len(j["points"]), j["id"]),
    )[:24]
    ids = {j["id"] for j in pilot}
    for k, rows in [
        ("pilot", pilot),
        ("main", [j for j in jobs if j["id"] not in ids]),
    ]:
        summary[k] = dict(
            rows=len(rows),
            sha=pack(ROOT / f"blue-{k}.gz", [dict(blocked=sorted(blocked)), *rows]),
        )
    (ROOT / "blue-selection.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    build()
