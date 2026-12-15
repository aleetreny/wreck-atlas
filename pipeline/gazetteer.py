"""GeoNames harbour and port register. Keep only explicit feature types.

A coastal town, a river, a bay and an unspecified location are not port records.
Use populous city names only to detect homonyms, never as replacement locations.
"""

import csv
import json
import zipfile
from pathlib import Path

import pandas as pd

from pipeline.acquire import RAW, atomic, fetch, sha

BASE = "https://download.geonames.org/export/dump/"
CACHE = Path("data/interim/gazetteer")
PORTS = CACHE / "marine.parquet"
CITIES = CACHE / "places.parquet"


def acquire():
    CACHE.mkdir(parents=True, exist_ok=True)
    parts = {
        k: fetch("gazetteer/" + k, BASE + k)
        for k in [
            "readme.txt",
            "featureCodes_en.txt",
            "countryInfo.txt",
            "allCountries.zip",
        ]
    }
    if "creativecommons.org/licenses/by/4.0/" not in parts["readme.txt"].read_text():
        raise ValueError("Check GeoNames terms")
    countries = {
        row[0]: row[4]
        for row in csv.reader(
            parts["countryInfo.txt"].open(), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        if len(row) > 4 and not row[0].startswith("#")
    }
    marine, places = [], []
    with (
        zipfile.ZipFile(parts["allCountries.zip"]) as z,
        z.open("allCountries.txt") as stream,
    ):
        for i, line in enumerate(stream, 1):
            if b"\tL\tPRT\t" in line or b"\tH\tHBR\t" in line:
                cols = line.decode().split("\t")
                if cols[8] in countries and cols[7] in {"PRT", "HBR"}:
                    marine.append(
                        dict(
                            port_id="gn_" + cols[0],
                            name=cols[1],
                            ascii=cols[2],
                            country=countries[cols[8]],
                            cc=cols[8],
                            lat=float(cols[4]),
                            lon=float(cols[5]),
                            feature=cols[7],
                        )
                    )
            elif b"\tP\tPPL" in line:
                cols = line.split(b"\t")
                if (cols[14] and int(cols[14]) >= 10000) and cols[7] in {
                    b"PPL",
                    b"PPLA",
                    b"PPLA2",
                    b"PPLA3",
                    b"PPLC",
                }:
                    places.append(
                        dict(
                            ascii=cols[2].decode(),
                            lat=float(cols[4]),
                            lon=float(cols[5]),
                            cc=cols[8].decode(),
                        )
                    )
    ports = pd.DataFrame(marine)
    if (
        not ports.port_id.is_unique
        or not ports.lat.between(-90, 90).all()
        or not ports.lon.between(-180, 180).all()
    ):
        raise ValueError("Invalid port key or position")
    ports.to_parquet(PORTS, index=False)
    pd.DataFrame(places).to_parquet(CITIES, index=False)
    report = dict(
        source=BASE,
        license="CC-BY-4.0",
        rows=i,
        ports=len(ports),
        countries=int(ports.cc.nunique()),
        cities=len(places),
        features=ports.feature.value_counts().to_dict(),
        sha256={p.name: sha(p) for p in [*parts.values(), PORTS, CITIES]},
    )
    atomic(CACHE / "manifest.json", json.dumps(report, indent=2).encode())
    print(report)


if __name__ == "__main__":
    acquire()


def matches(wpi, aliases, blocked):
    """Link only a single plausible port. Never infer country from a wreck."""
    import re
    from collections import defaultdict

    from pipeline.extract import normport
    from pipeline.link import distance

    manifest = json.loads((CACHE / "manifest.json").read_bytes())
    for file in [PORTS, CITIES, RAW / "gazetteer/allCountries.zip"]:
        if sha(file) != manifest["sha256"][file.name]:
            raise ValueError("Changed GeoNames source")
    marine = pd.read_parquet(PORTS)
    country_code = dict(zip(marine.port_id, marine.cc))
    geonames = marine.drop(columns=["cc", "ascii"]).assign(
        gazetteer="GeoNames", license="CC-BY-4.0"
    )
    wpi = wpi.assign(gazetteer="WPI", license="PD-US", feature="WPI")
    points = pd.concat([wpi, geonames], ignore_index=True)
    points["wpi"] = points.wpi.astype("Int64")
    by_id = {r.port_id: r for r in points.itertuples()}
    cities = defaultdict(list)
    for r in pd.read_parquet(CITIES).itertuples():
        cities[normport(r.ascii)].append(r)
    candidates = defaultdict(set)
    for name, ids in aliases.items():
        if name:
            candidates[name].update(ids)
    for r in marine.itertuples():
        for value in [r.name, r.ascii]:
            t = normport(value)
            if len(t) < 4:
                continue
            candidates[t].add(r.port_id)
            short = re.sub(
                r"^(?:PORT OF|PUERTO DE|PORT DE|HARBOUR OF|HARBOR OF) ", "", t
            )
            short = re.sub(r" (?:HARBOUR|HARBOR|PORT)$", "", short)
            if len(short) >= 4 and short not in {
                "NORTH",
                "SOUTH",
                "WEST",
                "EAST",
                "NEW",
                "OLD",
                "OUTER",
                "INNER",
                "MAIN",
                "GRAND",
                "LITTLE",
                "NATURAL",
            }:
                candidates[short].add(r.port_id)

    def km(a, b):
        return float(distance(a.lat, a.lon, b.lat, b.lon)) / 1000

    def choose(options):
        w = [p for p in options if p.gazetteer == "WPI"]
        ports = [p for p in options if p.feature == "PRT"]
        select = w or ports or options
        if len(select) == 1 and all(km(select[0], o) <= 15 for o in options):
            return select[0]

    def nation(v):
        return {
            "UNITED STATES OF AMERICA": "UNITED STATES",
            "UK": "UNITED KINGDOM",
        }.get(v, v)

    lookup, qualified = {}, {}
    country_names = {normport(c) for c in points.country.dropna().unique()} - {
        "SINGAPORE",
        "GIBRALTAR",
        "HONG KONG",
    }
    for name, ids in candidates.items():
        if len(name) < 3 or name in {
            "CAPE",
            "SAIL",
            "WINE",
            "GREEN",
            "NEW",
            "GRAND",
            "PORT",
            "NORTH",
            "SOUTH",
            "WEST",
            "EAST",
            "BAY",
            "COAST",
            "RIVER",
            "HARBOUR",
            "HARBOR",
            "CHANNEL",
            "ISLAND",
        }:
            continue
        groups = defaultdict(list)
        for code in sorted(ids):
            r = by_id[code]
            if pd.notna(r.country):
                groups[nation(normport(r.country))].append(r)
        for group, options in groups.items():
            pick = choose(options)
            if not pick:
                continue
            # New abbreviations of names such as X Harbour require disambiguation
            # against populous places as well as the worldwide port register.
            if pick.gazetteer == "GeoNames":
                cc = country_code[pick.port_id]
                if any(v.cc == cc and km(pick, v) > 40 for v in cities[name]):
                    continue
            qualified[name, group] = pick.port_id
            if len(groups) != 1 or name in blocked or name in country_names:
                continue
            if pick.gazetteer == "GeoNames" and (
                len(name) < 4 or any(km(pick, v) > 40 for v in cities[name])
            ):
                continue
            lookup[name] = pick.port_id
    return points, lookup, qualified
