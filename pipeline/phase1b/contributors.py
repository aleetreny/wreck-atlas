"""Extend the initial BAG queue using the measured contributors at chart centres."""

import concurrent.futures
from collections import Counter
import json
import re

from pipeline.acquire import atomic, sha
from pipeline.phase1b.bags import PATTERN, RAW, URL, available
from pipeline.phase1b.gallery import cloud
from pipeline.cloud.language import ROOT, pack
from pipeline.phase1b.queues import lines, OBS
import pandas as pd


def build():
    if any(ROOT.glob("wreck-atlas-bag-*.config.json")):
        raise RuntimeError("Queue frozen")
    coords = pd.read_parquet(OBS, columns=["rid", "lon", "lat"]).set_index("rid")
    pilot = {r["id"].upper(): r for r in list(lines(ROOT / "bag-pilot.gz"))[1:]}
    header, *bulk = lines(ROOT / "bag-main.gz")
    jobs = {r["id"].upper(): r for r in bulk}
    known = {
        x["id"].upper(): x for x in json.loads((ROOT / "bag-checks.json").read_bytes())
    }
    for code, desc in known.items():
        if desc.get("bytes", 0) >= 2_000_000_000 and desc["status"] == 200:
            jobs[code] = dict(desc, points=[])
    extras = {}
    existing = {p.stem.upper() for p in (RAW / "mbes").glob("*.bag")}
    for crop in cloud(["blue"]):
        code = crop.get("survey") or ""
        match = re.fullmatch(PATTERN.pattern, code, re.I)
        if not match or code in existing:
            continue
        survey, res, region = match.groups()
        s = (
            survey
            + "_MB_"
            + res.lower()
            + "_"
            + re.sub(r"(?<=\d)OF(?=\d)", "of", region)
        )
        if code not in known and code not in extras:
            base = (int(s[1:6]) - 1) // 2000 * 2000
            extras[code] = dict(
                id=s,
                product="BAG",
                basin="US",
                url=f"{URL}H{base + 1}-H{base + 2000}/{survey}/BAG/{s}.bag",
                points=[],
            )
        item = jobs.get(code) or extras.get(code) or pilot.get(code)
        if item and crop["rid"] not in {x[0] for x in item["points"]}:
            rid = crop["rid"]
            item["points"].append([rid, *coords.loc[rid].to_list()])
            item.update(n_points=len(item["points"]))
    probe = ROOT / "bag-contributors.json"
    saved = (
        {r["id"]: r for r in json.loads(probe.read_bytes())} if probe.exists() else {}
    )
    pending = []
    for r in extras.values():
        checked = saved.get(r["id"])
        if not checked:
            pending.append(r)
        elif checked["url"] != r["url"]:
            raise ValueError("Contributor URL drift")
        else:
            r.update(status=checked["status"], bytes=checked["bytes"])
    if pending:
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for r in pool.map(available, pending):
                saved[r["id"]] = {
                    k: r.get(k, 0) for k in ("id", "url", "status", "bytes")
                }
        atomic(probe, json.dumps(list(saved.values()), sort_keys=True).encode())
    admitted = [
        r
        for r in extras.values()
        if r["status"] == 200 and 0 < r["bytes"] < 5_000_000_000
    ]
    bulk = [j for j in jobs.values() if j["points"]] + admitted
    bulk.sort(key=lambda j: (-j["n_points"], j["id"]))
    pack(ROOT / "bag-sample.gz", [header, *pilot.values()])
    h = pack(ROOT / "bag-extended.gz", [header, *bulk])
    print(
        "Probed",
        Counter(x["status"] for x in extras.values()),
        "eligible",
        len(admitted),
        "extra GB",
        sum(x["bytes"] for x in admitted) / 1e9,
    )
    print("Bulk", len(bulk), h, "probe", sha(probe))


if __name__ == "__main__":
    build()
