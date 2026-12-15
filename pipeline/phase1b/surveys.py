"""Cross official surfaces with published locations only. Freeze external areas before scoring."""

import json
from collections import defaultdict

import pandas as pd

from pipeline.acquire import atomic, sha
from pipeline.cloud.language import ROOT, pack, key
from pipeline.phase1b.queues import OBS

INDEX = ROOT.parent / "survey_v2/jobs.jsonl"


def catalog():
    d = pd.read_parquet(OBS)
    return d[
        d.lat.notna()
        & d.record_kind.eq("wreck_site")
        & (
            d.has_exact_coords
            | d.source.isin(
                ["NZ_LINZ", "WIID", "WAM", "MASS", "external_fr_shom", "NHLE", "AWOIS"]
            )
        )
    ].sort_values("rid")


def points(d, bounds):
    w, s, e, n = bounds
    x = d[
        d.lat.between(s - 0.001, n + 0.001)
        & (
            d.lon.between(w - 0.001, e + 0.001)
            if e >= w
            else ((d.lon >= w - 0.001) | (d.lon <= e + 0.001))
        )
    ]
    return [[r.rid, r.lon, r.lat] for r in x.itertuples()]


def build():
    d = catalog()
    jobs = [json.loads(s) for s in INDEX.open()]
    todo = defaultdict(list)
    passed = set()
    for job in jobs:
        product = job["product"]
        if job["id"] in passed:
            raise ValueError("Repeated survey ID")
        passed.add(job["id"])
        if (job.get("res_m") or 0) > 5.05:
            continue
        pts = points(d, job["bbox_wgs84"])
        ea = product in ["UK_EA_COASTAL", "UK_EA_RIVERINE"]
        # All EA projects, including continuous area without a catalogue point.
        if not (
            ea
            or pts
            or job["n_points"]
            or job["n_nz_linz"]
            or job["n_public_points"]
            or job["n_v2_extra_points"]
        ):
            continue
        job["points"] = pts
        job["evaluation"] = product != "UK_EA_SURFZONE_2019" and job["res_m"] <= 4.05
        todo[product].append(job)
    # Keep first representative sites for the small-scale test. Force inclusion of each product.
    pilot, bulk = [], []
    report = {"input": sha(INDEX), "catalogue": sha(OBS), "products": {}}
    for prod, rows in sorted(todo.items()):
        rows.sort(
            key=lambda r: (
                not r["points"],
                (r.get("bytes") or 0) > 300e6,
                -r["n_points_exact"],
                -len(r["points"]),
                r["id"],
            )
        )
        pilot.extend(rows[:2])
        bulk.extend(rows[2:])
        report["products"][prod] = dict(
            requests=len(rows),
            intersections=sum(bool(j["points"]) for j in rows),
            targeted=sum(bool(j["n_points"]) for j in rows),
            references=len({p[0] for j in rows for p in j["points"]}),
        )
    bulk.sort(key=lambda r: (not r["points"], key("survey:" + r["id"])))
    for tag, part in [("pilot", pilot), ("main", bulk)]:
        h = pack(ROOT / f"survey-{tag}.gz", [dict(blocked=[]), *part])
        report[tag] = dict(n=len(part), sha=h)
    atomic(
        ROOT / "survey-selection.json",
        json.dumps(report, indent=2, sort_keys=True).encode(),
    )
    print(report)


if __name__ == "__main__":
    build()
