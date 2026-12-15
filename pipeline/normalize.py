"""One row per source feature. Preserve status, units, approximate positions and time intervals."""

import csv
import io
import json
import math
import re
import zipfile
from collections import Counter
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import Polygon

from pipeline import admission
from pipeline.acquire import AW, ENC, HES, MASS, NMRW, RAW, UK, WFS, WIID

WORK = Path("data/interim")
LICENSES = {
    "NRHE": "OGL-3.0",
    "NMRW": "OGL-3.0",
    "WIID": "CC-BY-4.0",
    "UKHO": "OGL-3.0",
    "EMOD_WW": "OGL-3.0",
    "HERITAGE": "CC-BY-4.0",
    "INFOMAR": "CC-BY-4.0",
    "DARMC": "CC0-1.0",
    "AWOIS": "PD-US",
    "ENC": "PD-US",
    "WD": "CC0-1.0",
    "OXREP": "unresolved",
    "MASS": "CC-BY-SA-4.0",
}
LINKS = {
    "NRHE": HES,
    "NMRW": NMRW,
    "WIID": WIID,
    "UKHO": UK + "60c0908526b844a68494c038a457e1a7/data",
    "EMOD_WW": WFS,
    "HERITAGE": WFS,
    "INFOMAR": "https://data.gov.ie/en_GB/dataset/infomar-shipwrecks",
    "DARMC": "https://doi.org/10.7910/DVN/WG4E6Y",
    "AWOIS": AW,
    "ENC": ENC + "approach/MapServer",
    "WD": "https://www.wikidata.org/wiki/",
    "OXREP": "https://oxrep.site.ox.ac.uk/shipwrecks-database",
    "MASS": MASS + "list/",
}
NONSHIP = re.compile(
    r"^(flying fortress bomber|aircraft$|airplane$|aeroplane$|vehicle|structure|fishing farm|mobile crane|platform|float/|stones/|cables/|helicopter|anchor|dolphins/|explosives/|reef|boiler/|buoy|cement/|equipment|caisson|metal|pipes/|storage tank|light$|container$|lighthouse|beacon|fisherman's fastener|monolith/|mulberry unit|bombardon|wellhead|wood$|bridge)",
    re.I,
)
NAMELESS = r"(?i)(?:UNNAMED WRECK|UNIDENTIFIED WRECK|UNKNOWN(?: \(.+\)| \d{4})?|NAME UNKNOWN|WRECKS)"
MISSING = {
    "",
    "n/a",
    "unknown",
    "nan",
    "none",
    "null",
    "<na>",
    "-",
    "?",
    "unidentified",
    "wreck",
    "unnamed",
    "unbekannt",
}


def clean(value):
    if value is None or pd.isna(value):
        return None
    s = " ".join(str(value).split())
    return s if s.casefold() not in MISSING else None


def num(v):
    try:
        n = float(v)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def year(v):
    n = num(v)
    if n and n.is_integer() and -10000 <= n <= 2026:
        return int(n)
    return None


def dmm(s):
    deg, m, comp = s.split()
    if comp not in {"W", "E", "N", "S"} or not 0 <= float(m) <= 60:
        raise ValueError("invalid DMM")
    return (-1 if comp in ("W", "S") else 1) * (int(deg) + float(m) / 60)


def row(src, ident, lat, lon, **attributes):
    rec = dict(
        source=src,
        source_id=str(ident),
        lat=num(lat),
        lon=num(lon),
        license=LICENSES.get(src),
        source_url=LINKS.get(src),
        status=None,
        position_quality=None,
        name=None,
        narrative=None,
        year_sunk=None,
        discovery_year=None,
        depth_m=None,
        length_m=None,
        ship_type=None,
        flag=None,
        cargo=None,
        tonnage=None,
        tonnage_type=None,
        sensor=None,
        loss_date=None,
        year_min=None,
        year_max=None,
        origin_hint=None,
        destination_hint=None,
        exclusion=None,
    )
    rec.update(attributes)
    for key in ["year_sunk", "year_min", "year_max", "discovery_year"]:
        rec[key] = year(rec[key])
    for key, limit in [("depth_m", 11000), ("length_m", 500), ("tonnage", 1000000)]:
        val = num(rec[key])
        rec[key] = val if val and 0 < val <= limit else None
    for key in [
        "name",
        "narrative",
        "ship_type",
        "flag",
        "cargo",
        "sensor",
        "position_quality",
        "status",
        "origin_hint",
        "destination_hint",
        "loss_date",
        "tonnage_type",
    ]:
        if key == "status" and str(rec[key]).casefold() == "wreck":
            continue
        rec[key] = clean(rec[key])
    return rec


def ukho():
    with zipfile.ZipFile(RAW / "ukho.zip") as z:
        with z.open("Wrecks.txt") as stream:
            rows = list(
                csv.DictReader(
                    io.TextIOWrapper(stream, encoding="utf8", newline=""),
                    delimiter="\t",
                )
            )
    ids = Counter(r["wreck_id"] for r in rows)

    def to_row(src, r, ident, lat, lon, exclude=None):
        date = clean(r["date_sunk"])
        status = clean(r["status"])
        if not exclude:
            if NONSHIP.match(r["type"] or ""):
                exclude = "non_vessel"
            elif re.search("dead|lifted|doubtful|^41[01]$", status or "", re.I):
                exclude = "withdrawn_or_uncertain"
        return row(
            src,
            ident,
            lat,
            lon,
            name=r["name"],
            ship_type=r["type"],
            flag=r["flag"],
            length_m=r["length"],
            depth_m=r["depth"],
            tonnage=r["tonnage"],
            cargo=r["cargo"],
            status=status,
            year_sunk=date[:4] if date and len(date) in (4, 6, 8, 10) else None,
            loss_date=date,
            exclusion=exclude,
            original_id=r["wreck_id"],
            tonnage_type=r.get("tonnage_type", r.get("tonnage_ty")),
            survey_method=clean(r.get("depth_method", r.get("depth_meth"))),
            sensor=r.get("original_sensor", r.get("original_s")),
            position_quality=r.get("position_method", r.get("position_m")),
            discovery_year=r.get("original_detection_year", r.get("original_d")),
            narrative=r.get("circumstances_of_loss", r.get("circumstan")),
        )

    seq = Counter()
    for r in rows:
        ident = r["wreck_id"]
        seq[ident] += 1
        if ids[ident] > 1:
            ident += f".{seq[ident]}"
        yield to_row(
            "UKHO",
            r,
            ident,
            dmm(r["latitude"]),
            dmm(r["longitude"]),
            None if r["wreck_category"] else "not_classified_as_wreck",
        )
    for f in json.loads((RAW / "wwshipwrecks.json").read_bytes())["features"]:
        r = f["properties"]
        lon, lat = f["geometry"]["coordinates"][:2]
        yield to_row(
            "EMOD_WW",
            r,
            f["id"],
            lat,
            lon,
            "superseded_by_ukho" if r["wreck_id"] in ids else "prior_snapshot_only",
        )


def europe():
    for f in json.loads((RAW / "heritageshipwrecks.json").read_bytes())["features"]:
        r = f["properties"]
        lon, lat = f["geometry"]["coordinates"][:2]
        yield row(
            "HERITAGE",
            f["id"],
            lat,
            lon,
            original_id=clean(r["source_id"]),
            name=r["name"],
            narrative=" ".join(
                filter(None, map(clean, [r["sink_context"], r["obj_desc"]]))
            ),
            depth_m=r["least_depth"],
            length_m=r["object_length"],
            tonnage=r["est_tonnag"],
            ship_type=r["obj_type"],
            year_sunk=r["sink_yr"],
            position_quality=r["point_info"],
            origin_hint=r["place_orig"],
            destination_hint=r["place_dest"],
            status=r["statutory"],
            provider=clean(r["source_inf"]),
            exclusion="non_vessel" if NONSHIP.match(r["obj_type"] or "") else None,
        )
    counts = Counter()
    for r in gpd.read_file(RAW / "infomar.zip").to_crs(4326).itertuples():
        counts[r.shipwk_id] += 1
        ident = r.shipwk_id + (
            f".{counts[r.shipwk_id]}" if counts[r.shipwk_id] > 1 else ""
        )
        yield row(
            "INFOMAR",
            ident,
            r.geometry.y,
            r.geometry.x,
            original_id=r.shipwk_id,
            name=r.vesselname,
            ship_type=r.vesseltype,
            year_sunk=r.date_loss.year,
            depth_m=r.h2odepth_m,
            length_m=r.wrecklen_m,
            narrative=r.comments,
            survey_id=clean(r.survey_id),
            photo_url=clean(r.url_image),
            model_url=clean(r.url3dmodel),
            position_quality="survey",
            exclusion="non_vessel"
            if NONSHIP.match(clean(r.vesseltype) or "")
            else None,
        )


def arc_iter(path):
    ids = json.loads((path / "ids.json").read_bytes())
    expected = set(ids["objectIds"] or [])
    for page in sorted(path.glob("[0-9]*.json")):
        for f in json.loads(page.read_bytes())["features"]:
            oid = f["attributes"][ids["objectIdFieldName"]]
            expected.remove(oid)
            yield str(oid), f["attributes"], f.get("geometry") or {}
    if expected:
        raise ValueError(f"{path}: missing {len(expected)} features")


def aw_history():
    import html
    from xml.etree import ElementTree as ET

    for file in sorted((RAW / "aw_kmz").glob("*.zip")):
        with zipfile.ZipFile(file) as z:
            tree = ET.fromstring(
                z.read(next(i for i in z.namelist() if i.endswith(".kml")))
            )
            for entry in tree.findall(".//{*}Placemark"):
                text = entry.findtext("{*}description", "")
                fields = {
                    k: html.unescape(v.strip())
                    for k, v in re.findall(
                        r"<th>([^<>]+)</th>\s*<td>(.*?)</td>", text, re.S
                    )
                }
                yield fields


def us():
    histories = {r["RECRD"]: r for r in aw_history()}
    combined = {r["record"]: r for _, r, _ in arc_iter(RAW / "aw_all") if r["record"]}
    for _, r, _ in arc_iter(RAW / "aw"):
        older = histories.pop(r["RECRD"], {})
        h = clean(older.get("HISTORY"))
        latest = clean(r["HISTORY"])
        close = (
            older
            and abs(float(older["LATDEC"]) - float(r["LATDEC"])) < 0.0001
            and abs(float(older["LONDEC"]) - float(r["LONDEC"])) < 0.0001
        )
        use_archived = bool(
            h and close and (not latest or (len(h) > len(latest) and latest[:45] in h))
        )

        name = clean(r["VESSLTERMS"])
        units = r["SOUNDING_T"]
        factor = {
            "Feet and tenths": 0.3048,
            "Meters and tenths": 1,
            "Fathoms and tenths": 1.8288,
        }.get(units)
        depth = (num(r["DEPTH"]) or 0) * factor if factor else None
        aux = combined.get(int(r["RECRD"]), {})
        matched = (
            abs(float(r["LATDEC"]) - aux.get("latitudeDD", 999)) < 0.0001
            and abs(float(r["LONDEC"]) - aux.get("longitudeD", 999)) < 0.0001
        )
        yield row(
            "AWOIS",
            r["RECRD"],
            r["LATDEC"],
            r["LONDEC"],
            name=name,
            year_sunk=r["YEARSUNK"],
            depth_m=depth,
            narrative=h if use_archived else latest,
            history_version="kmz" if use_archived else "arcgis",
            status=older.get("FEATURE_TYPE"),
            position_quality=r["GP_QUALITY"],
            corroborated=matched,
            exclusion="non_vessel"
            if name in ("OBSTRUCTION", "ROCK", "FISH HAVEN", "DUMP SITE")
            else None,
        )
    for ident, r in histories.items():
        yield row(
            "AWOIS",
            ident,
            r["LATDEC"],
            r["LONDEC"],
            name=r.get("VESSLTERMS"),
            year_sunk=r.get("YEARSUNK"),
            status=r.get("FEATURE_TYPE"),
            narrative=r.get("HISTORY"),
            position_quality=r.get("GP_QUALITY"),
            history_version="kmz",
            exclusion="non_vessel"
            if r.get("FEATURE_TYPE", "").startswith("Rock")
            else "prior_snapshot_only",
        )
    for layer in sorted((RAW / "enc").glob("*_wreck_*")):
        for oid, r, g in arc_iter(layer):
            if g.get("rings"):
                shape = max(
                    (Polygon(ring) for ring in g["rings"]), key=lambda geom: geom.area
                )
                lon, lat = shape.representative_point().coords[0]
            else:
                lon, lat = g.get("x"), g.get("y")
            yield row(
                "ENC",
                layer.name + "-" + oid,
                lat,
                lon,
                name=r["OBJNAM"],
                depth_m=r.get("VALSOU"),
                narrative=r.get("INFORM"),
                status=r.get("CATWRK"),
                chart=r.get("DSNM"),
                source_url=ENC + layer.name.split("_")[0] + "/MapServer",
                position_quality="chart_area" if "rings" in g else "chart_point",
            )


def archaeology():
    for src, key, cols in [
        ("DARMC", "harvard", ("Name 1", "Start Date", "End Date")),
        ("OXREP", "oxrep", ("Wreck Name", "Earliest Date", "Latest Date")),
    ]:
        frame = pd.read_excel(RAW / (key + ".xlsx"), sheet_name=int(src == "DARMC"))
        for i, r in frame.iterrows():
            low, high = map(year, (r[cols[1]], r[cols[2]]))
            yield row(
                src,
                str(i + 2),
                r.Latitude,
                r.Longitude,
                name=r[cols[0]],
                year_min=low,
                year_max=high,
                year_sunk=low if low == high else None,
                position_quality="approximate",
                narrative=r.Comments,
                cargo=r.get("Other Cargo", r.get("Other cargo")),
                discovery_year=r.get("Year Found"),
                original_id=clean(r.get("2010 Wreck ID", r.get("Wreck ID"))),
                exclusion="rights_unresolved" if src == "OXREP" else None,
            )


def enrichment():
    by_id = {}
    for b in json.loads((RAW / "wikidata.json").read_bytes())["results"]["bindings"]:
        values = {k: v["value"] for k, v in b.items()}
        q = values["item"].split("/")[-1]
        d = by_id.setdefault(
            q, {k: set() for k in ("coord", "label", "loss", "event", "site", "image")}
        )
        for k in d:
            if k in values:
                d[k].add(values[k])
    for q, sets in sorted(by_id.items()):
        d = {k: min(s) if len(s) == 1 else None for k, s in sets.items()}
        coord = re.fullmatch(r"Point\(([-+.0-9]+) ([-+.0-9]+)\)", d["coord"] or "")
        lon, lat = coord.groups() if coord else (None, None)
        yield row(
            "WD",
            q,
            lat,
            lon,
            name=d["label"],
            source_url=LINKS["WD"] + q,
            photo_url=d["image"],
            wiki_url=d["site"],
            exclusion="enrichment_only",
        )
    for r in json.loads((RAW / "mass.json").read_bytes()):
        if r["type"] != "wreck":
            continue
        body = RAW / "mass" / (str(r["id"]) + ".json")
        item = json.loads(body.read_bytes()) if body.is_file() else {}
        if item and (
            str(item["id"]) != str(r["id"])
            or "CC BY-SA 4.0" not in item["license"]["title"]
        ):
            raise ValueError("MaSS identifier or rights changed")
        yield row(
            "MASS",
            r["id"],
            r["lat"],
            r["lon"],
            name=r["name"],
            ship_type=r["subtype"],
            narrative=re.sub("<[^>]+>", " ", item.get("body") or ""),
            year_min=r["lastyear"],
            year_max=r["lastyearend"],
            discovery_year=r["discovery"],
            exclusion="share_alike",
            author=clean(item.get("author")),
            source_url=MASS + "get/" + str(r["id"]),
        )


def extra():
    for _, r, g in arc_iter(RAW / "wiid"):
        yield row(
            "WIID",
            r["Wreck_No"],
            r["DD_Lat"],
            r["DD_Long"],
            name=r["Wreck_Name"],
            narrative=None
            if (r["Description"] or "").startswith(
                "We regret that we are unable to supply descriptive details"
            )
            else r["Description"],
            provider=clean(r["Source_of_Co_ordinate"]),
            secondary_record=any(
                re.search(r"wrecksite|gmwd|uboat[.]net", str(v), re.I)
                for v in r.values()
            ),
            year_sunk=r["Date_of_Loss_Year_Only"],
            loss_date=r["Date_of_Loss"],
            ship_type=r["Classification"],
            exclusion="non_vessel"
            if NONSHIP.match(r["Classification"] or "")
            else None,
        )
    for _, r, g in arc_iter(RAW / "wales"):
        label = clean(r["name"]) or ""
        anywhere = re.findall(r"(?i)\bUKHO\s+(\d+)\b", label)
        code = anywhere[0] if len(anywhere) == 1 else None
        label = re.sub(r"(?i)^U[KJ]HO\s+\d+\s*\((.*)\)$", r"\1", label)
        label = re.sub(r"(?i)\s*\(UKHO\s+\d+\)\s*$", "", label)
        non_vessel = bool(
            re.search(
                r"(?i)\b(?:obstruction|geological feature|non shipwreck|fisher(?:men)?[’']s fastening)\b",
                label,
            )
        )
        yield row(
            "NMRW",
            r["nprn"],
            r["lat"],
            r["long"],
            name=label,
            original_id=code,
            exclusion="non_vessel" if non_vessel else None,
            source_url=r["url"] or LINKS["NMRW"],
            status=r["evidence"],
            position_quality=r["location"],
            period=clean(r["period"]),
        )
    scot = gpd.read_file(RAW / "scotland.zip", layer="Canmore_Maritime").to_crs(4326)
    for r in scot.itertuples():
        assert r.LICENCE == "Open Government Licence"
        name = (r.NMRSNAME or "").partition(":")[0]
        ship = (r.SITETYPE or "").partition(" (")[0]
        found = re.search(r"-\((\d{4})\)$", r.SITETYPE or "")
        pos = r.geometry.representative_point()
        ok = (
            r.FORM in {"WRK", "CAS"}
            and "MARITIME CRAFT" in (r.BROADCLASS or "")
            and not re.search(
                r"^(AIRCRAFT(?! CARRIER)|OBSTRUCTION|UNIDENTIFIED OBJECT|ANCHOR|WAR MEMORIAL|BALLAST MOUND|HILT|NAIL|CANNON|SEAPLANE|HELICOPTER|FLYING BOAT|AEROPLANE)",
                ship,
            )
        )
        yield row(
            "NRHE",
            r.CANMOREID,
            pos.y,
            pos.x,
            name=name,
            ship_type=ship,
            status=r.FORM,
            position_quality=r.ACCURACY,
            year_sunk=found[1] if found else None,
            source_url=r.URL,
            period=clean(r.SITETYPE),
            exclusion=None if ok else "non_vessel_or_observation",
        )


def replay_pilot():
    """Rebuild the original in-house input, never a release table.

    The pilot predated stricter exclusion of aircraft and secondary sources.
    The MBES reader admits only the four hydrographic catalogues. Validate
    their exact record and coordinate identity against current admissions.
    """
    from pipeline.acquire import sha

    frame = pd.DataFrame.from_records(
        r for func in (ukho, europe, us, extra) for r in func()
    )
    frame = frame[
        frame.source.isin(["HERITAGE", "UKHO", "AWOIS", "ENC", "WIID", "INFOMAR"])
    ].copy()
    frame.loc[
        frame.source.isin(["HERITAGE", "WIID"]) & frame.ship_type.eq("Airplane"),
        "exclusion",
    ] = None
    frame.loc[
        frame.provider.str.contains("wrecksite|gmwd", case=False, na=False)
        & frame.source.eq("HERITAGE"),
        "exclusion",
    ] = "third_party"
    for c in ["year_sunk", "discovery_year"]:
        frame[c] = frame[c].astype("Int32")
    selected = frame[frame.exclusion.isna()]
    cols = [
        "source",
        "source_id",
        "lat",
        "lon",
        "name",
        "length_m",
        "depth_m",
        "year_sunk",
        "discovery_year",
        "sensor",
    ]
    selected = selected.drop_duplicates(["lat", "lon", "name"])[cols]
    tmp = WORK / "pilot.tmp"
    selected.to_parquet(tmp, index=False)
    expected = json.loads(Path("pipeline/mbes/metrics.json").read_text())["benchmark"][
        "points_sha256"
    ]
    if sha(tmp) != expected:
        raise ValueError(
            "Pilot snapshot changed. Revalidate MBES before replacing its anchors"
        )
    tmp.replace(WORK / "public_points.parquet")


def protect_lineage(frame):
    """Apply the same direct attribution veto to national and mirrored records."""
    secondary = frame.provider.str.contains(
        r"wrecksite|gmwd|uboat[.]net", case=False, na=False
    )
    secondary |= frame.secondary_record.eq(True)
    frame.loc[secondary, "narrative"] = None
    frame.loc[secondary, "exclusion"] = "third_party"
    # A citation alone does not change an authority's position. Do not derive
    # historical fields from the cited passages in the permissive corpus.
    blocked = frame.narrative.str.contains(r"wrecksite|gmwd", case=False, na=False)
    separate = frame.license.str.contains(r"BY[- ]SA|ODbL", case=False, na=False)
    blocked |= ~separate & frame.narrative.str.contains(
        r"uboat[.]net|wikipedia[.]org|wikimedia[.]org", case=False, na=False
    )
    # The WFS contains truncated copies. A citation at the end of the
    # official text can be absent from its prefix in the snapshot.
    suppressed = frame.loc[blocked & frame.source.eq("UKHO"), "original_id"].dropna()
    blocked |= frame.source.eq("EMOD_WW") & frame.original_id.isin(suppressed)
    frame["text_withheld"] = blocked
    frame.loc[blocked, "narrative"] = None


def build():
    from pipeline import alaska, offshore
    from pipeline.wiid import unlocated

    frame = pd.DataFrame.from_records(
        r
        for func in (
            ukho,
            europe,
            us,
            archaeology,
            enrichment,
            extra,
            admission.rows,
            unlocated,
            alaska.observations,
            offshore.rows,
        )
        for r in func()
    )
    non_boats = frame.name.str.fullmatch(
        r"(?i)(?:obstruction|rock|fish haven|dump site|buoy|anchor|aircraft|airplane)",
        na=False,
    )
    frame.loc[non_boats & frame.exclusion.isna(), "exclusion"] = "non_vessel"
    nameless = frame.name.str.fullmatch(NAMELESS, na=False)
    frame.loc[nameless, "name"] = None
    protect_lineage(frame)
    coords = (
        frame.lat.between(-90, 90)
        & frame.lon.between(-180, 180)
        & ~((frame.lat == 0) & (frame.lon == 0))
    )
    frame.loc[~coords & frame.exclusion.isna(), "exclusion"] = "no_position"
    if frame.duplicated(["source", "source_id"]).any():
        raise ValueError(
            frame[frame.duplicated(["source", "source_id"])].source.value_counts()
        )
    for c in ["discovery_year", "year_sunk", "year_min", "year_max"]:
        frame[c] = frame[c].astype("Int32")
    frame["rid"] = frame.source + ":" + frame.source_id
    print(frame.groupby(["source", frame.exclusion.fillna("admitted")]).size())
    frame.to_parquet(WORK / "observations.parquet", index=False, compression="zstd")
    if not (WORK / "public_points.parquet").exists():
        replay_pilot()
    return frame


if __name__ == "__main__":
    build()
