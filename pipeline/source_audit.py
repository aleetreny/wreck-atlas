"""Audit stored data against acquisition receipts and published catalogue identifiers."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from pipeline import alaska, offshore
from pipeline.acquire import RAW, atomic, sha
from pipeline.basins import sphere
from pipeline.normalize import NAMELESS, WORK

REG = RAW.parent / "regional"


def receipts(root):
    n = size = 0
    summary = hashlib.sha256()
    for side in sorted(root.rglob("*.meta" if root == RAW else "*.meta.json")):
        doc = json.loads(side.read_bytes())
        if "jsonl_sha256" in doc:
            if len(doc["source_gpkg_sha256"]) != 64:
                raise ValueError("Missing source hash")
            path = side.parent / doc["jsonl_file"]
            expected = doc["jsonl_sha256"]
            summary.update(doc["source_gpkg_sha256"].encode())
        else:
            path = Path(str(side).removesuffix(".meta.json").removesuffix(".meta"))
            expected = doc["sha256"]
        if (
            not path.resolve().is_relative_to(root.resolve())
            or path.is_symlink()
            or sha(path) != expected
        ):
            raise ValueError(f"Receipt mismatch {path.name}")
        size += path.stat().st_size
        n += 1
        summary.update(
            json.dumps(
                [path.relative_to(root).as_posix(), expected], separators=(",", ":")
            ).encode()
        )
        summary.update(b"\n")
    if not n:
        raise ValueError(f"Missing receipts in {root}")
    return dict(n=n, retained_bytes=size, inventory_sha256=summary.hexdigest())


def identifiers():
    au = {
        str(int(x["shipwreckId"]))
        for x in json.loads((RAW / "australia.json").read_bytes())
    }
    mass = {
        str(int(x["id"]))
        for x in json.loads((RAW / "mass.json").read_bytes())
        if x["type"] == "wreck"
    }
    output = {}
    for folder, expected in [("au_history", au), ("mass", mass)]:
        received = {
            p.stem
            for p in (RAW / folder).glob("*.json")
            if p.with_suffix(".json.meta").exists()
        }
        if received - expected:
            raise ValueError("Unexpected detail ID")
        output[folder] = {
            "expected": len(expected),
            "received": len(received),
            "missing": len(expected - received),
        }
    return output


def ontario():
    # This 19th-century location sample has no vessel identifiers. Publish only
    # counts of proximity to chart marks, never coordinates or inferred matches.
    data = pd.read_parquet(
        WORK / "regional/records.parquet", columns=["source", "lat", "lon", "license"]
    )
    controls = data[data.source.eq("gl_lake_ontario")]
    if set(controls.license) != {"CC BY 4.0"}:
        raise ValueError("Ontario source drift")
    points = pd.read_parquet(WORK / "model_points.parquet")
    tree = cKDTree(sphere(points.lat, points.lon))
    meters = 12742017.6 * np.arcsin(
        np.minimum(1, tree.query(sphere(controls.lat, controls.lon))[0] / 2)
    )
    return dict(
        records=len(meters),
        within_m={
            str(m): int((meters <= m).sum()) for m in [100, 250, 500, 1000, 2000]
        },
    )


def ireland():
    from pipeline import wiid

    d = pd.read_parquet(
        WORK / "observations.parquet", filters=[("source", "=", "WIID")]
    )
    items = pd.DataFrame(wiid.unlocated()).set_index("source_id")
    items.loc[items.name.str.fullmatch(NAMELESS, na=False), "name"] = None
    items["year_sunk"] = items.year_sunk.astype("Int32")
    extra = d[d.status.eq("unlocated")].set_index("source_id")
    cols = [
        "lat",
        "lon",
        "license",
        "source_url",
        "name",
        "ship_type",
        "narrative",
        "loss_date",
        "year_sunk",
        "exclusion",
    ]
    pd.testing.assert_frame_equal(
        items[cols].sort_index(),
        extra[cols].sort_index(),
        check_dtype=False,
        check_exact=True,
    )
    bulk = pd.read_csv(wiid.BULK / "full.csv", dtype=str, keep_default_na=False)
    if not (
        d.source_id.is_unique
        and set(d.source_id) == set(bulk["Wreck No"])
        and extra[["lat", "lon"]].isna().all(axis=None)
    ):
        raise ValueError("WIID coverage or unlocated placeholder mismatch")
    heritage = pd.read_parquet(
        WORK / "observations.parquet", filters=[("source", "=", "HERITAGE")]
    )
    regional = bulk.set_index("Wreck No")["Source of Co-ordinate"]
    disputed = regional.str.contains(wiid.BLOCKED, na=False)
    mirrors = heritage[heritage.original_id.isin(regional.index[disputed])]
    if not mirrors.exclusion.eq("third_party").all() or mirrors.narrative.notna().any():
        raise ValueError("Third-party coordinate reappeared via EMODnet")
    selected = extra[extra.exclusion.eq("no_position")]
    long = selected.narrative.dropna()
    return {
        "source": wiid.CATALOGUE,
        "license": "CC-BY-4.0",
        "credit": wiid.CREDIT,
        "rows": len(d),
        "sha256": sha(wiid.BULK / "full.csv"),
        "located": len(d) - len(extra),
        "unlocated": len(extra),
        "excluded_coordinate_mirrors": len(mirrors),
        "decisions": extra.exclusion.value_counts().to_dict(),
        "narratives": len(long),
        "distinct": long.nunique(),
        "distinct80": long[long.str.len() >= 80].nunique(),
        "with_year": int(selected.year_sunk.notna().sum()),
        "with_name": int(selected.name.notna().sum()),
    }


def inspect(strict):
    summary = json.loads((WORK / "regional/summary.json").read_bytes())
    regional = pd.read_parquet(WORK / "regional/records.parquet")
    if (
        regional.duplicated(["source", "source_id"]).any()
        or len(regional) != summary["total_records"]
    ):
        raise ValueError("Regional snapshot drift")
    path = WORK / "regional/records.parquet"
    digest = sha(path)
    if digest not in summary.values():
        raise ValueError("Wrong regional checksum")
    report = dict(
        sources={p.name: receipts(p) for p in [RAW, REG, RAW.parent / "spatial"]},
        details=identifiers(),
        wiid=ireland(),
        alaska=alaska.receipt(),
        offshore=offshore.receipt(),
        regional_rows=len(regional),
        regional_sha256=digest,
        ontario_chart_overlap=ontario(),
    )
    if strict and any(v["missing"] for v in report["details"].values()):
        raise ValueError("Catalogue details incomplete")
    atomic(
        WORK / "validation/source_receipts.json", json.dumps(report, indent=2).encode()
    )
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--partial", action="store_true")
    inspect(not parser.parse_args().partial)
