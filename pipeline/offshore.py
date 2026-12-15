"""Official RAÄ K-samsök reports without a county, separated from inland findspots."""

import gzip
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from pipeline.acquire import sha
from pipeline.normalize import clean, row

ROOT = Path("data/raw/extra_eu")
ARCHIVE = ROOT / "se_raa_ksamsok_offshore/offshore_fartygs_cc0.jsonl.gz"
FACET = ROOT / "evidence/se_ksamsok_offshore_license_facet.xml"
QUERY = (
    'serviceOrganization="raä" AND itemName="Fartygs-/båtlämning" AND NOT countyName=*'
)
CC0 = "http://kulturarvsdata.se/resurser/license#cc0"
CREDIT = (
    "https://www.raa.se/hitta-information/oppna-data/riksantikvarieambetets-oppna-data/"
)
PROVIDER = "se_raa_ksamsok_offshore"


def record(r):
    if not (
        r["organization"] == "Riksantikvarieämbetet"
        and r["service"] == "kmr_lamningar"
        and r["itemLabel"] == "Fartygs-/båtlämning"
        and r["license"] == "CC0-1.0"
        and r["license_uri"] == CC0
        and r["dataQuality"].endswith("#raw")
        and re.fullmatch(r"L\d{4}:\d+", r["idLabel"])
        and re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", r["id"])
    ):
        raise ValueError("Unexpected K-samsök class, identity or rights")
    node = ET.fromstring(r["raw_xml"])
    pos = node.find(".//{http://www.opengis.net/gml}coordinates")
    if tuple(map(float, pos.text.split(","))) != (r["lon"], r["lat"]):
        raise ValueError("Reprojected or shifted public report")
    for k in ("id", "idLabel", "description", "itemLabel"):
        v = node.find(".//{http://kulturarvsdata.se/presentation#}" + k)
        if clean(None if v is None else v.text) != clean(r[k]):
            raise ValueError("Content mismatch with public XML")
    text = clean(r["description"])
    if text and (
        text.startswith("För beskrivning av lämningen se Inventeringsbok")
        or re.search(
            r"vragguiden|wrecksite|gmwd|uboat[.]net|wikimedia|wikipedia",
            text,
            re.IGNORECASE,
        )
    ):
        text = None
    # Free tags include alternative identifications. Preserve them only in raw.
    return row(
        "RAA",
        r["idLabel"],
        r["lat"],
        r["lon"],
        license=r["license"],
        source_url="https://pub.raa.se/visa/objekt/lamning/" + r["id"],
        license_url="https://creativecommons.org/publicdomain/zero/1.0/",
        status="RAÄ K-samsök | raw",
        provider=PROVIDER,
        regional_kind="report",
        position_quality="reported_wgs84",
        narrative=text,
        ship_type=None,
    )


def rows():
    info = json.loads(Path(str(ARCHIVE) + ".meta.json").read_bytes())
    root = ET.parse(FACET)
    facets = {
        i.findtext("indexFields/value"): int(i.findtext("records"))
        for i in root.findall("term")
    }
    if not (
        root.findtext("echo/query") == QUERY
        and root.findtext("echo/index") == "itemLicense"
        and facets.get(CC0) == sum(facets.values()) == 545
        and info["query"] == QUERY + ' AND itemLicense="' + CC0 + '"'
        and info["license_uri"] == CC0
        and info["complete_match"]
        and info["unique_ids"] == info["api_total_hits"] == info["records"] == 545
        and info["sha256"] == sha(ARCHIVE)
    ):
        raise ValueError("Reinspect K-samsök inventory and rights")
    with gzip.open(ARCHIVE) as f:
        data = [record(json.loads(line)) for line in f]
    if (
        len(data) != 545
        or len({d["source_id"] for d in data}) != len(data)
        or len({d["source_url"] for d in data}) != len(data)
    ):
        raise ValueError("Changed K-samsök identifiers")
    return data


def receipt():
    import pandas as pd

    from pipeline.normalize import WORK

    base = pd.read_parquet(
        WORK / "observations.parquet", filters=[("source", "=", "RAA")]
    )
    offshore = base[base.provider.eq(PROVIDER)].copy()
    if not (
        base.source_id.is_unique
        and offshore.exclusion.isna().all()
        and offshore.year_sunk.isna().all()
        and offshore.name.isna().all()
    ):
        raise ValueError("Swedish membership or dating changed")
    fields = [
        "source_id",
        "lat",
        "lon",
        "narrative",
        "provider",
        "license",
        "source_url",
        "regional_kind",
    ]
    pd.testing.assert_frame_equal(
        offshore[fields].reset_index(drop=True),
        pd.DataFrame(rows())[fields],
        check_exact=True,
        check_dtype=False,
    )
    txt = offshore.narrative.dropna()
    return {
        "license": "CC0-1.0",
        "source": CREDIT,
        "rows": len(offshore),
        "total_raa": len(base),
        "archive_sha256": sha(ARCHIVE),
        "facet_sha256": sha(FACET),
        "narratives": len(txt),
        "distinct80": txt[txt.str.len().ge(80)].nunique(),
    }
