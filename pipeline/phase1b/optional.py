"""Select high-yield open bathymetry without changing the frozen external test."""

from collections import Counter
import json
from pipeline.cloud.language import ROOT, pack
from pipeline.acquire import sha, atomic
from pipeline.phase1b.surveys import catalog, points

INDEX = ROOT.parent / "extra_survey_v2/jobs.jsonl"


def build():
    d = catalog()
    pilot, main = [], []
    by_product = Counter()
    for line in INDEX.open():
        job = json.loads(line)
        if not (
            job["recommended_wave"].startswith(("wave1_", "wave2_", "wave3_"))
            and job["core_strict_open"]
            and job["scratch_safe_15gib"]
        ):
            continue
        pts = points(d, job["bbox_wgs84"])
        if not pts:
            continue
        job.update(points=pts, evaluation=False, ssl=False)
        product = job["product"]
        by_product[product] += 1
        is_pilot = by_product[product] <= (2 if product.startswith("NL") else 7)
        (pilot if is_pilot else main).append(job)
    report = {"input": sha(INDEX), "by_product": by_product}
    for tag, jobs in [("pilot", pilot), ("main", main)]:
        digest = pack(ROOT / f"extra-{tag}.gz", [dict(blocked=[]), *jobs])
        report[tag] = dict(
            jobs=len(jobs), bytes=sum(x["bytes"] for x in jobs), sha256=digest
        )
    atomic(
        ROOT / "extra-selection.json",
        (json.dumps(report, indent=2, sort_keys=True) + "\n").encode(),
    )
    print(report)


if __name__ == "__main__":
    build()
