"""Read only the verified survey queues, work receipts and 4 m window packs."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path
import re

import numpy as np

from pipeline.refine.scan import read, sha

ROOT = Path("data/interim/phase1b")
LOCK = Path("pipeline/surface_check/lock.json")
LOCK_SHA = "ccc4fa447fb6d5b2635010916cb18789311d95bbf0b27d2667a0c0627ea91f60"
EPSG = {"uk": 27700, "ireland": 32629, "australia": 3577, "nz": 2193}
PRODUCT = {
    "UK_EA_COASTAL": "uk",
    "UK_EA_RIVERINE": "uk",
    "UK_EA_SURFZONE_2019": "uk",
    "INFOMAR": "ireland",
    "AUSSEABED": "australia",
    "NZ_COASTAL_1M": "nz",
    "NZ_COASTAL_2M": "nz",
}
KINDS = {
    "multibeam": "mbes",
    "multibeam_lidar": "mixed",
    "blended_mbes_lidar_voidfilled": "mixed",
    "topobathy_lidar": "lidar",
}
SENSORS = ("mbes", "mixed", "lidar")
STRATA = ("area", "site")
SIZE = 512


class CheckError(ValueError):
    """Only literal, location-free messages can reach the CLI."""


def require(ok, reason="Invalid survey contract"):
    if not ok:
        raise CheckError(reason)


def local(path):
    require(
        path.resolve() == Path.cwd() / path and path.is_file(),
        "Missing or redirected input",
    )
    return path


def check_lock():
    require(
        __debug__ and sha(local(LOCK)) == LOCK_SHA,
        "Protocol changed or assertions disabled",
    )
    for name, digest in read(LOCK)["sha256"].items():
        require(sha(local(Path(name))) == digest, "Preregistered dependency changed")


def rows(path):
    with (
        local(path).open("rb") as source,
        gzip.GzipFile(fileobj=source, mode="rb") as stream,
    ):
        return [json.loads(line) for line in stream]


def universe():
    jobs = {}
    for label in ("pilot", "main"):
        header, *part = rows(ROOT / f"survey-{label}.gz")
        require(header == {"blocked": []})
        for job in part:
            require(job["id"] not in jobs and job["product"] in PRODUCT)
            require(job["source_kind"] in KINDS and not job["already_processed"])
            require(
                job["evaluation"]
                == (job["product"] != "UK_EA_SURFZONE_2019" and job["res_m"] <= 4.05)
            )
            jobs[job["id"]] = job
    return jobs


def campaign(job, digest):
    """Only merge separate normalized files with a common, unambiguous datum."""
    product, meta = job["product"], job["provider_meta"]
    datum = job.get("vertical_datum")
    key = digest
    if product.startswith("UK_EA") and datum == "Ordnance Datum Newlyn":
        if len(meta["project_ids"]) == 1:
            key = meta["project_ids"][0]
    elif product.startswith("NZ_COASTAL") and datum == "NZVD2016":
        key = meta.get("collection_id") or digest
    return (
        product,
        job["source_kind"],
        datum or "",
        job.get("year") or 0,
        job.get("year_end") or 0,
        key or digest,
    )


@dataclass(repr=False)
class Window:
    job: dict
    meta: dict
    z: np.ndarray

    @property
    def cell(self):
        return self.meta["col"], self.meta["row"]

    @property
    def group(self):
        return campaign(self.job, self.meta["sha"])

    @property
    def sensor(self):
        return KINDS[self.meta["kind"]]

    @property
    def priority(self):
        return (
            SENSORS.index(self.sensor),
            STRATA.index(self.meta["stratum"]),
            self.job["res_m"],
            -(self.job.get("year_end") or 0),
            self.job["id"],
            self.meta["sha"],
        )


def unpack(stream, digest, records, jobs):
    """Hash the very stream passed to NumPy. The path never comes from NPZ metadata."""
    require(
        hashlib.file_digest(stream, "sha256").hexdigest() == digest,
        "Window pack digest mismatch",
    )
    stream.seek(0)
    with np.load(stream, allow_pickle=False) as f:
        meta = json.loads(f["meta"].item())
        require(isinstance(meta, list) and 0 < len(meta) <= 3 * len(records))
        require(
            len(f.files) == 1 + len(meta)
            and set(f.files) == {"meta"} | {f"z{i}" for i in range(len(meta))}
        )
        for i, m in enumerate(meta):
            rec, job = records[m["id"]], jobs[m["id"]]
            require("error" not in rec and job["evaluation"])
            require(m["product"] == job["product"] and m["kind"] == job["source_kind"])
            require(
                m["epsg"] == EPSG[PRODUCT[job["product"]]]
                and m["year"] == job.get("year")
            )
            require(m["stratum"] in STRATA and m["sha"] in rec["files"])
            require(re.fullmatch("[0-9a-f]{64}", m["sha"]))
            require(all(type(m[k]) is int for k in ("col", "row")))
            z = f[f"z{i}"]
            require(z.dtype == np.float32 and z.shape == (SIZE, SIZE))
            require(not np.isinf(z).any() and np.isfinite(z).sum() >= 4096)
            require(not ((z >= 0) | (z < -11000)).any(), "Invalid submerged elevations")
            yield Window(job, m, z)


def delivery(folder, jobs):
    """Match all tiles to the actual executed prefix, including failures and empty jobs."""
    receipt_file = local(folder.with_suffix(".json"))
    config_file = local(folder.with_suffix(".config.json"))
    receipt, config = read(receipt_file), read(config_file)
    require(
        receipt["stage"] == config["stage"] == "survey"
        and config["name"] == folder.name
    )
    result, options = receipt["result"], config["options"]
    require(re.fullmatch(r"[a-zA-Z0-9_-]+\.gz", options["file"]))
    queue = local(ROOT / options["file"])
    require(
        sha(queue) == options["sha"] == result["input_sha256"],
        "Survey queue digest mismatch",
    )
    header, *batch = rows(queue)
    require(header == {"blocked": []} and len(batch) == result["requested"])
    require(
        all(job == jobs[job["id"]] for job in batch), "Survey outside locked selection"
    )
    tiles = local(folder / "tiles.gz")
    require(sha(tiles) == result["tiles_sha256"], "Tile digest mismatch")
    items = rows(tiles)
    require(len(items) == result["processed"] <= len(batch))
    require([x["id"] for x in items] == [j["id"] for j in batch[: len(items)]])
    require(result["failed"] == sum("error" in r for r in items))
    records = {r["id"]: r for r in items}
    require(
        len(records) == len(items)
        and all(
            ("error" in r and not r.get("held"))
            or ("error" not in r and type(r["held"]) is int and 0 <= r["held"] <= 3)
            for r in items
        )
    )
    packs = {k: v for k, v in result["packs"].items() if k.startswith("windows-")}
    require(
        set(packs) == {p.name for p in folder.glob("windows-*.npz")},
        "Missing or unlisted window pack",
    )
    windows = []
    for name, digest in sorted(packs.items()):
        require(re.fullmatch(r"windows-\d{6}\.npz", name))
        with local(folder / name).open("rb") as stream:
            windows.extend(unpack(stream, digest, records, jobs))
    require(
        Counter(w.job["id"] for w in windows)
        == Counter({k: r.get("held", 0) for k, r in records.items()}),
        "Inconsistent window count",
    )
    return records, windows, (sha(receipt_file), sha(config_file))


def exclusions():
    old = read(Path("pipeline/mbes/inputs.json"))
    ea = read(Path("pipeline/uk_survey/snapshot.json"))
    inputs = list(old.values()) + list(ea["inputs"].values())
    urls = {r["url"] for r in inputs}
    raw = {r["sha256"] for r in inputs}
    ids = {Path(k).stem.removeprefix("ie_") for k in old if k.startswith("ie_")}

    def reason(job, record):
        provider = job["provider_meta"]
        if job["url"] in urls or raw.intersection(record["raw"] + record["files"]):
            return "prior_input"
        if ids.intersection(
            provider.get("survey_ids", [])
        ) or "PM_1531" in provider.get("project_ids", []):
            return "prior_campaign"
        if job["product"].startswith("UK_EA") and len(provider["project_ids"]) != 1:
            return "ambiguous_campaign"
        return None

    return reason


def load():
    jobs, exclude = universe(), exclusions()
    folders = {f for f in ROOT.glob("wreck-atlas-survey-*") if f.is_dir()}
    receipts = {
        f.with_suffix("")
        for f in ROOT.glob("wreck-atlas-survey-*.json")
        if not f.name.endswith(".config.json")
    }
    require(folders and folders == receipts, "Incomplete or missing survey deliveries")
    counts = {r: Counter() for r in EPSG}
    used, succeeded, hashes = set(), set(), []
    windows = defaultdict(list)
    for folder in sorted(folders):
        records, data, pair = delivery(folder, jobs)
        hashes.append(pair)
        for key, item in records.items():
            region = PRODUCT[jobs[key]["product"]]
            used.add(key)
            if "error" not in item:
                succeeded.add(key)
            else:
                counts[region]["failed_attempts"] += 1
        for w in data:
            key = w.job["id"]
            region = PRODUCT[w.job["product"]]
            counts[region]["windows_" + w.meta["stratum"]] += 1
            reason = exclude(w.job, records[key])
            if reason:
                counts[region]["windows_excluded_" + reason] += 1
            else:
                windows[region].append(w)
    for key, job in jobs.items():
        c = counts[PRODUCT[job["product"]]]
        c["selected"] += 1
        c["enabled"] += job["evaluation"]
        c["unprocessed"] += key not in used
        c["failed_jobs"] += key in used and key not in succeeded
        c["successful"] += key in succeeded
    return windows, counts, hashes
