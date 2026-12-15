"""Prioritize source BAGs under charted sites using NOAA's published contributor names."""

from collections import defaultdict
import concurrent.futures
import json
import re
import xml.etree.ElementTree as ET

import requests
import geopandas as gpd
from pipeline.cloud.blue_jobs import RAW, SCHEME, public, sources
from pipeline.cloud.language import ROOT, pack

PATTERN = re.compile(r"^(H1[0-4]\d{3})_MB_(50cm|75cm|1m|150cm|2m)_([A-Za-z0-9_]+)$")
URL = "https://data.ngdc.noaa.gov/platforms/ocean/nos/coast/"


def available(item):
    try:
        with requests.head(item["url"], allow_redirects=False, timeout=18) as r:
            item.update(
                status=r.status_code, bytes=int(r.headers.get("content-length", 0))
            )
    except requests.RequestException as exc:
        item["status"] = type(exc).__name__
    return item


def build():
    files = [p for name in ["mbes", "transfer"] for p in (RAW / name).glob("BH*.xml")]
    scheme = gpd.read_file(SCHEME)
    matched = scheme[scheme.tile.isin({p.stem for p in files})].sjoin(public())
    rows = defaultdict(dict)
    for f in files:
        pts = matched[matched.tile.eq(f.stem)]
        if pts.empty:
            continue
        tree = ET.parse(f)
        allowed = {i for i, _, count in sources(tree) if count > 0}
        fields = [n.text for n in tree.findall(".//FieldDefn/Name")]
        for row in tree.findall(".//Row"):
            x = dict(zip(fields, [c.text or "" for c in row], strict=True))
            s = x["source_survey_id"]
            if int(x["value"]) not in allowed or not PATTERN.fullmatch(s):
                continue
            for t in pts.itertuples():
                rows[s][t.rid] = (t.lon, t.lat)
    jobs = []
    for s, hits in rows.items():
        if (RAW / "mbes" / (s + ".bag")).exists():
            continue
        base = (int(s[1:6]) - 1) // 2000 * 2000
        url = f"{URL}H{base + 1}-H{base + 2000}/{s[:6]}/BAG/{s}.bag"
        jobs.append(
            dict(
                id=s,
                product="BAG",
                basin="US",
                url=url,
                n_points=len(hits),
                points=[[k, *v] for k, v in sorted(hits.items())],
            )
        )
    jobs.sort(key=lambda j: (-j["n_points"], j["id"]))
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        checks = list(pool.map(available, jobs))
    (ROOT / "bag-checks.json").write_text(
        json.dumps([{k: v for k, v in r.items() if k != "points"} for r in checks])
    )
    selected = [
        r for r in checks if r["status"] == 200 and 0 < r["bytes"] < 2_000_000_000
    ]
    for suffix, subset in [("pilot", selected[:8]), ("main", selected[8:])]:
        digest = pack(ROOT / f"bag-{suffix}.gz", [dict(blocked=[]), *subset])
        print(suffix, len(subset), sum(r["bytes"] for r in subset), digest)


if __name__ == "__main__":
    build()
