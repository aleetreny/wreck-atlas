"""Metric pressure column and curated links. No wreck coordinates or third-party meshes."""

import json
import re

import numpy as np
import pandas as pd

from pipeline.acquire import RAW, atomic
from pipeline.product import OUT, records, save

DIR = OUT / "abyss"
FT = 0.3048
# Depth, length and beam. Each profile is an illustrative plan view, not a ship plan or survey.
HULLS = [
    (
        "USS Monitor",
        230 * FT,
        172,
        41.5,
        "round",
        "https://monitor.noaa.gov/shipwrecks/uss_monitor.html",
        "https://www.history.navy.mil/research/histories/ship-histories/danfs/m/monitor-i.html",
    ),
    (
        "SS Edmund Fitzgerald",
        530 * FT,
        729,
        75,
        "laker",
        "https://nmssanctuaries.blob.core.windows.net/sanctuaries-prod/media/archive/protect/ppw/pdfs/edmund_fitzgerald.pdf#page=7",
        "https://nmssanctuaries.blob.core.windows.net/sanctuaries-prod/media/archive/protect/ppw/pdfs/edmund_fitzgerald.pdf#page=6",
    ),
    (
        "Endurance",
        3008,
        144,
        25,
        "barquentine",
        "https://endurance22.org/endurance-is-found",
        "https://documents.ats.aq/ATCM46/att/ATCM46_att010_e.pdf#page=14",
    ),
    (
        "RMS Titanic",
        3800,
        882.75,
        92.5,
        "liner",
        "https://www.gc.noaa.gov/documents/05varmer2006an.pdf",
        "https://titanicinternationalsociety.org/wp-content/uploads/2020/02/titanic-fact-sheet.pdf",
    ),
    (
        "USS Indianapolis",
        5500,
        610,
        66,
        "cruiser",
        "https://www.history.navy.mil/news-and-events/news/2020/USS_Indianapolis_Supreme_Success_and_Sacrifice.html",
        "https://www.history.navy.mil/research/histories/ship-histories/danfs/i/indianapolis-ii.html",
    ),
    (
        "USS Samuel B. Roberts",
        6865,
        306,
        36 + 7 / 12,
        "narrow",
        "https://www.guinnessworldrecords.com/world-records/deepest-shipwreck",
        "https://www.history.navy.mil/content/history/nhhc/research/histories/ship-histories/danfs/s/samuel-b-roberts-de-413-i.html",
    ),
]
PROFILES = {
    "laker": [0.36, 0.93, 1, 1, 1, 1, 1, 1, 1, 0.85, 0],
    "barquentine": [0.24, 0.68, 0.88, 0.96, 1, 1, 0.99, 0.93, 0.8, 0.53, 0],
    "cruiser": [0.25, 0.65, 0.88, 1, 1, 1, 0.97, 0.8, 0.51, 0.24, 0],
    "round": [0, 0.74, 0.98, 1, 1, 1, 1, 1, 0.98, 0.74, 0],
    "liner": [0, 0.63, 0.94, 1, 1, 1, 1, 0.95, 0.74, 0.39, 0],
    "narrow": [0.45, 0.67, 0.86, 0.97, 1, 1, 0.97, 0.87, 0.64, 0.34, 0],
}


def ships():
    out = []
    for name, depth, length, beam, shape, ref, dims in HULLS:
        length = round(length * FT, 4)
        beam = round(beam * FT, 4)
        a = [
            [round(length * i / 10, 4), round(beam * y / 2, 4)]
            for i, y in enumerate(PROFILES[shape])
        ]
        poly = a + [[x, -y] for x, y in a[::-1] if y != 0]
        if poly[0] != poly[-1]:
            poly.append(poly[0])
        out.append(
            dict(
                name=name,
                depth_m=round(depth, 2),
                length_m=length,
                beam_m=beam,
                schematic_outline_m=poly,
                depth_source=ref,
                dimensions_source=dims,
                record="deepest_documented" if depth == 6865 else None,
            )
        )
    return out


def models():
    links = {}
    for path in sorted((RAW / "collections").glob("*.json")):
        for item in json.loads(path.read_bytes())["results"]:
            lic = item["license"] or {}
            if lic.get("slug") != "by" or not lic["url"].endswith("/by/4.0/"):
                continue
            if re.search("Mobile Version|Half Hull", item["name"], re.I):
                continue
            desc = item["description"]
            creator = re.search(r"(?:Model by|Credit:)\s*([^\n]+)", desc)
            if not creator:
                raise ValueError("Credit unavailable")
            credit = creator[1].split("For further")[0].strip().rstrip(".")
            tags = " ".join(t["name"] for t in item["tags"])
            method = (
                "photogrammetry"
                if re.search(r"photogrammetr|photoscan", tags + " " + desc, re.I)
                else "unspecified"
            )
            links[item["uid"]] = dict(
                id=item["uid"],
                name=item["name"],
                creator=credit,
                publisher=item["user"]["displayName"],
                source_url=item["viewerUrl"],
                license="CC-BY-4.0",
                license_url=lic["url"],
                method=method,
            )
    return pd.DataFrame(links.values()).sort_values("id")


def build(directory=DIR):
    z = np.arange(6896)
    pressure = 101325 + 1025 * 9.80665 * z
    water = np.select(
        [z < 200, z < 1000, z < 4000, z < 6000],
        ["epipelagic", "mesopelagic", "bathypelagic", "abyssopelagic"],
        default="hadal",
    )
    d = pd.DataFrame(
        dict(
            depth_m=z.astype("int16"),
            pressure_abs_pa=pressure,
            pressure_abs_atm=pressure / 101325,
            light=np.select(
                [z < 200, z < 1000], ["euphotic", "dysphotic"], default="aphotic"
            ),
            zone=water,
        )
    )
    for name, df in [("column", d), ("models", models())]:
        save(df, directory / (name + ".parquet"))
        records(df, directory / (name + ".json"))
        print(name, len(df))
    atomic(directory / "ships.json", json.dumps(ships(), indent=2).encode())


if __name__ == "__main__":
    build()
