"""Measure actual integer pixel support and public crops, without double-counting retries."""

from collections import Counter, defaultdict
import csv
import gzip
from pathlib import Path
import json

from pipeline.acquire import atomic, sha
from pipeline.cloud.language import ROOT, key
from pipeline.phase1b.fields import METRICS
from pipeline.phase1b.queues import lines


def blue_crosswalk():
    """Reconstruct all eligible BlueTopo tile/site pairs independently of query order."""
    import geopandas as gpd

    from pipeline.cloud.blue_jobs import DB, SCHEME
    from pipeline.phase1b.surveys import catalog, OBS

    counts, resolution = {}, {}
    for name in ("pilot", "inventory"):
        file = DB / f"blue_inventory/{name}.json"
        for tile, res, state, total, good, mb in json.loads(file.read_bytes()):
            if (
                tile in counts
                or state != "ok"
                or res not in {"2m", "4m"}
                or not 0 <= mb <= good <= total
            ):
                raise ValueError("BlueTopo inventory")
            counts[tile] = mb
            resolution[tile] = int(res[0])
    ids = {tile for tile, mb in counts.items() if mb}
    grid = gpd.read_file(SCHEME)
    selected = grid.loc[grid.tile.isin(ids)]
    if len(selected) != len(ids) or set(selected.tile) != ids:
        raise ValueError("Missing or repeated BlueTopo geometry")
    origins = selected.set_index("tile")
    points = catalog()
    geo = gpd.GeoDataFrame(
        points[["rid", "source"]],
        geometry=gpd.points_from_xy(points.lon, points.lat),
        crs=4326,
    )
    if grid.crs != geo.crs or not selected.geometry.is_valid.all():
        raise ValueError("Invalid chart datum or footprint")
    matches = selected[["tile", "geometry"]].sjoin(geo, predicate="intersects")
    expected = set(zip(matches.tile, matches.rid, strict=True))
    coords = {r.rid: (r.lon, r.lat) for r in points.itertuples()}
    scheduled, seen = set(), set()
    for suffix in ("pilot", "main", "unified"):
        queue = lines(ROOT / f"blue-{suffix}.gz")
        next(queue)
        for job in queue:
            tile = job["id"]
            if (
                (tile in seen) != (suffix == "unified")
                or (suffix == "unified" and job["ssl"])
                or job["nominal"] != counts[tile]
                or job["res"] != resolution[tile]
                or job["sha"] != origins.at[tile, "GeoTIFF_SHA256_Checksum"]
                or job["xml_sha"] != origins.at[tile, "RAT_SHA256_Checksum"]
            ):
                raise ValueError("Inventory identity or SSL drift")
            seen.add(tile)
            for rid, lon, lat in job["points"]:
                if (tile, rid) in scheduled or coords.get(rid) != (lon, lat):
                    raise ValueError("Repeated or displaced chart record")
                scheduled.add((tile, rid))
    if seen != ids or scheduled != expected:
        raise ValueError("Incomplete chart crosswalk")
    return dict(
        scheme_sha256=sha(SCHEME),
        catalogue_sha256=sha(OBS),
        inspected_tiles=len(counts),
        eligible_tiles=len(ids),
        intersecting_tiles=matches.tile.nunique(),
        distinct_chart_records=matches.rid.nunique(),
        intersections=len(expected),
        by_source=matches.source.value_counts().to_dict(),
    )


def ea_inventory():
    """Reconcile provider polygons with grouped requests and accepted ASCII members."""
    index = ROOT.parent / "survey_v2/ea_4213_tile_audit.csv.gz"
    previous = ROOT.parent / "uk_survey/manifest.json"
    legacy = json.loads(previous.read_bytes())
    with gzip.open(index, "rt") as src:
        entries = list(csv.DictReader(src))
    projects = {r["project_id"] for r in entries}
    if (
        len(entries) != 4213
        or len(projects) != 65
        or len({r["objectid"] for r in entries}) != len(entries)
    ):
        raise ValueError("Unexpected Defra index")
    prior = set(legacy["selected"]) | set(legacy["missing"])
    batch = {}
    for part in ("pilot", "main"):
        for job in lines(ROOT / f"survey-{part}.gz"):
            if job.get("product") in {"UK_EA_COASTAL", "UK_EA_RIVERINE"}:
                batch[job["id"]] = job
    inventory = defaultdict(set)
    archived = set()
    for row in entries:
        filename = row["filename"].lower()
        if row["already_processed"] == "True":
            archived.add(filename)
        else:
            inventory[row["unit_id"]].add(filename)
    if archived != prior or inventory != {
        k: {f.lower() for f in j["filenames"]} for k, j in batch.items()
    }:
        raise ValueError("Unscheduled Defra index member")
    failed = set()
    delivered = {}
    for path in ROOT.glob("wreck-atlas-survey-*/tiles.gz"):
        for r in lines(path):
            unit = r["id"]
            if unit not in batch:
                continue
            if "error" in r:
                failed.add(unit)
            else:
                if not r["raw"] or not set(r["ea_missing"]) <= inventory[unit]:
                    raise ValueError("Missing delivery evidence")
                delivered[unit] = r
    if (failed | delivered.keys()) != batch.keys():
        raise ValueError("Incomplete Defra requests")
    counts = defaultdict(Counter)
    for row in entries:
        unit, member = row["unit_id"], row["filename"].lower()
        if row["already_processed"] == "True":
            status = (
                "accepted" if member in legacy["selected"] else "missing_or_invalid"
            )
        elif unit not in delivered:
            status = "request_failed"
        elif member in delivered[unit]["ea_missing"]:
            status = "missing_or_invalid"
        else:
            status = "accepted"
        counts["index_rows"][status] += 1
        if int(row["n_points"]):
            counts["intersecting_prior_catalogue"][status] += 1
    return dict(
        index_sha256=sha(index),
        prior_sha256=sha(previous),
        projects=len(projects),
        distinct_filenames=len({r["filename"].lower() for r in entries}),
        archive_units=len(
            {r["unit_id"] for r in entries if r["already_processed"] == "True"}
        ),
        new_units=len(batch),
        new_units_with_charts=sum(bool(j["points"]) for j in batch.values()),
        failed_units_with_charts=sum(
            bool(batch[k]["points"]) for k in failed - delivered.keys()
        ),
        units_with_submerged_data=sum(bool(x["files"]) for x in delivered.values()),
        **counts,
    )


def totals(stage, require_complete=True):
    parts = ["sample", "extended"] if stage == "bag" else ["pilot", "main"]
    if stage == "blue" and (ROOT / "blue-unified.gz").exists():
        parts.append("unified")
    requested = {}
    products = defaultdict(Counter)

    # The same footprint can be read again for newly admitted sites. Queue keys
    # include the points, physical coverage keys do not.
    def ident(job):
        return key(json.dumps(job, sort_keys=True))

    for part in parts:
        q = lines(ROOT / f"{stage}-{part}.gz")
        next(q)
        for job in q:
            requested[ident(job)] = job["product"]
    result = {}
    seen = set()
    success = set()
    errors = {}
    sources = set()
    shards = {}
    proofs = {}
    for receipt in sorted(ROOT.glob(f"wreck-atlas-{stage}-*.json")):
        if receipt.name.endswith(".config.json"):
            continue
        r = json.loads(receipt.read_bytes())["result"]
        proofs[receipt.stem] = sha(receipt)
        cfg = json.loads(receipt.with_suffix(".config.json").read_bytes())
        q = ROOT / cfg["options"]["file"]
        if sha(q) != r["input_sha256"]:
            raise ValueError("Input digest")
        path = receipt.with_suffix("") / "tiles.gz"
        if sha(path) != r["tiles_sha256"]:
            raise ValueError("Tiles digest")
        stream = lines(q)
        next(stream)
        completed = list(lines(path))
        if len(completed) != r["processed"]:
            raise ValueError("Delivery cardinality")
        if sum(t.get("n_ssl", 0) for t in completed) != r["ssl"]:
            raise ValueError("Training count")
        for s in r["shards"]:
            if s["file"] in shards:
                raise ValueError("Duplicated shard")
            shards[s["file"]] = s["sha256"]
        for row in completed:
            job = next(stream)
            code = ident(job)
            if code not in requested or job["id"] != row["id"]:
                raise ValueError("Unknown survey")
            agg = products[job["product"]]
            agg["attempts"] += 1
            seen.add(code)
            if "error" in row:
                errors[code] = row["error"]
                agg["failed_attempts"] += 1
                continue
            if code in success:
                raise ValueError("Redundant successful request")
            success.add(code)
            agg["successful"] += 1
            agg["with_chart_intersection"] += bool(job["points"])
            agg["with_surface"] += bool(row.get("files") or row.get("sha"))
            agg["with_gallery"] += int(row["gallery"] > 0)
            agg["crops"] += row["gallery"]
            agg["windows"] += row.get("held", 0)
            agg["partial_ea_members"] += len(row.get("ea_missing", []))
            agg["rejected_members"] += row.get("rejected", 0)
            agg["skipped_resolution"] += row.get("skipped_resolution", 0)
            agg["ssl"] += row["n_ssl"]
            if row["n_ssl"] and not job["ssl"]:
                raise ValueError("Training leak")
            if row["id"] not in sources:
                sources.add(row["id"])
                agg["units"] += 1
                # Areas across external surfaces may overlap. Do not sum into a global estimate.
                agg["projected_km2"] += row.get("area", 0)
    if require_complete and seen != requested.keys():
        raise ValueError("Incomplete survey queue")
    for k in requested.keys() - success:
        products[requested[k]]["not_delivered"] += 1
    result.update(
        requested=len(requested),
        attempted=len(seen),
        completed=len(success),
        unique_units=len(sources),
        outstanding=len(requested.keys() - seen),
        unavailable=Counter(errors[k] for k in seen - success),
        products=products,
        receipt_sha256=proofs,
    )
    if stage == "blue":
        result["shards"] = len(shards)
        result["ssl_digests_sha256"] = key(
            json.dumps(
                {i: shards[k] for i, k in enumerate(sorted(shards))}, sort_keys=True
            )
        )
    return result


def report():
    results = {stage: totals(stage) for stage in ("blue", "bag", "survey", "extra")}
    results["survey"]["ea_inventory"] = ea_inventory()
    results["blue"]["crosswalk"] = blue_crosswalk()
    ssl = json.loads(Path("data/interim/seafloor_v2/ssl.json").read_bytes())
    blue = results["blue"]
    if not (
        ssl["completed"]
        and ssl["hashes_sha256"] == blue["ssl_digests_sha256"]
        and ssl["rows_in_opened_shards"]
        == blue["products"]["BlueTopo"]["ssl"]
        >= 250000
        and ssl["duplicate_shards"] == 0
        and ssl["full_epochs"] >= 1
        and blue["unique_units"] == 4699
        and blue["products"]["BlueTopo"]["projected_km2"] >= 50000
    ):
        raise ValueError("Corpus audit failed")
    atomic(
        METRICS / "coverage.json",
        (
            json.dumps(results, sort_keys=True, indent=2, allow_nan=False) + "\n"
        ).encode(),
    )
    print({k: (v["completed"], v["requested"]) for k, v in results.items()})


if __name__ == "__main__":
    report()
