"""Complete the Unified chart crosswalk without changing the frozen SSL corpus."""

import argparse
from collections import Counter
import json

import geopandas as gpd

from pipeline.acquire import atomic, sha
from pipeline.cloud.blue_jobs import SCHEME
from pipeline.cloud.language import pack
from pipeline.phase1b.queues import OBS, ROOT, lines
from pipeline.phase1b.surveys import catalog


def unified():
    d = catalog()
    grid = gpd.read_file(SCHEME)
    geo = gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d.lon, d.lat), crs=4326)
    queue = []
    counts = Counter()
    matches = geo.sjoin(grid[["tile", "geometry"]], predicate="intersects")
    groups = {k: g.sort_values("rid") for k, g in matches.groupby("tile")}
    tiles = set()
    for name in ("pilot", "main"):
        stream = lines(ROOT / f"blue-{name}.gz")
        header = next(stream)
        for job in stream:
            if job["id"] in tiles:
                raise ValueError("Duplicate tile")
            tiles.add(job["id"])
            df = groups.get(job["id"])
            if df is None:
                continue
            known = {v[0] for v in job["points"]}
            extra = df[~df.rid.isin(known)]
            if extra.empty:
                continue
            counts.update(extra.source)
            points = [[r.rid, r.lon, r.lat] for r in extra.itertuples()]
            queue.append(dict(job, ssl=False, points=points))
    if not queue or any(j["ssl"] for j in queue):
        raise ValueError("Expected chart-only entries")
    digest = pack(ROOT / "blue-unified.gz", [header, *queue])
    report = dict(
        catalogue=sha(OBS),
        tiles=len(tiles),
        requests=len(queue),
        sha=digest,
        extra_intersections=counts,
        ssl=False,
    )
    atomic(
        ROOT / "blue-unified.json",
        json.dumps(report, sort_keys=True, indent=2).encode(),
    )
    print(report)


def remaining(stage, suffix, retries=1, limit=None):
    """Resume a prefix and allow bounded retries of transient transport errors only."""
    requested, attempted, failed, terminal = {}, Counter(), {}, set()
    parts = ("sample", "extended") if stage == "bag" else ("pilot", "main")
    for part in parts:
        stream = lines(ROOT / f"{stage}-{part}.gz")
        header = next(stream)
        for row in stream:
            if row["id"] in requested:
                raise ValueError("Conflicting request")
            requested[row["id"]] = row
    for receipt in sorted(ROOT.glob(f"wreck-atlas-{stage}-*.json")):
        if receipt.name.endswith(".config.json"):
            continue
        r = json.loads(receipt.read_bytes())["result"]
        path = receipt.with_suffix("") / "tiles.gz"
        if sha(path) != r["tiles_sha256"]:
            raise ValueError("Result checksum")
        for row in lines(path):
            name = row["id"]
            if name not in requested:
                raise ValueError("Unregistered job")
            attempted[name] += 1
            if "error" not in row:
                terminal.add(name)
                continue
            why = row["error"] + " " + row.get("message", "")
            failed[name] = why
            if (
                row["error"]
                not in {
                    "TimeoutError",
                    "ReadTimeout",
                    "ConnectTimeout",
                    "ConnectionError",
                    "ChunkedEncodingError",
                    "SSLError",
                    "HTTPError",
                    "ValueError",
                    "OSError",
                }
                or any(
                    s in why.lower()
                    for s in (
                        "401",
                        "403",
                        "permission",
                        "access",
                        "denied",
                        "captcha",
                        "waf",
                        "forbidden",
                        "404",
                        "429",
                        "refused",
                    )
                )
                or not any(
                    s in why.lower()
                    for s in (
                        "timeout",
                        "timed out",
                        "connection",
                        "chunked",
                        "http 5",
                        "peer reset",
                        "disconnect",
                        "temporar",
                    )
                )
            ):
                terminal.add(name)
    todo = [
        v for k, v in requested.items() if k not in terminal and attempted[k] <= retries
    ]
    if limit is not None:
        if limit < 1:
            raise ValueError("Require a positive pilot size")
        todo = todo[:limit]
    print(
        "requested",
        len(requested),
        "attempted",
        len(attempted),
        "queued",
        len(todo),
        "prior errors",
        Counter(failed.values()).most_common(8),
    )
    if todo:
        name = ROOT / f"{stage}-{suffix}.gz"
        if name.exists():
            raise ValueError("Queue already exists")
        print(name.name, pack(name, [header, *todo]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["blue", "bag", "survey", "extra"])
    p.add_argument("--suffix", default="resume")
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    if a.mode == "blue":
        unified()
    else:
        remaining(a.mode, a.suffix, limit=a.limit)
