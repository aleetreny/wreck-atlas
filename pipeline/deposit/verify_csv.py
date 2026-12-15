"""Offline integrity and join checks for the extracted CSV deposit. Standard library only."""

import csv
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path


def require(ok, label):
    if not ok:
        raise ValueError(label)


def check_hashes(root):
    indexed = set()
    for line in (root / "SHA256SUMS").read_text().splitlines():
        expected, filename = line.split("  ", 1)
        path = (root / filename).resolve()
        require(
            root.resolve() in path.parents and filename not in indexed, "unsafe index"
        )
        require(
            sha256(path.read_bytes()).hexdigest() == expected,
            "bad hash for " + filename,
        )
        indexed.add(filename)
    return len(indexed)


def check(root):
    total = check_hashes(root)
    counts = json.loads((root / "SNAPSHOT.json").read_bytes())["counts"]

    def rows(table):
        with (root / "tables" / (table + ".csv")).open(
            encoding="utf-8", newline=""
        ) as f:
            n = 0
            for r in csv.DictReader(f):
                n += 1
                require(None not in r and None not in r.values(), "malformed row")
                yield r
            require(n == counts[table], "wrong count for " + table)

    groups = defaultdict(set)
    sources = defaultdict(set)
    members = {}
    anchors = {}
    source_count = Counter()
    for r in rows("observations"):
        rid, w = r["rid"], r["wreck_id"]
        require(
            rid not in members and rid.startswith(r["source"] + ":") and w, "bad member"
        )
        members[rid] = w
        sources[w].add(r["source"])
        groups[w].add(rid)
        source_count[r["source"]] += 1
        require(
            all(
                r[k]
                for k in (
                    "attribution",
                    "license",
                    "source_url",
                    "license_raw",
                    "rights_reference",
                )
            ),
            "incomplete rights",
        )
        if r["is_anchor"] == "true":
            require(w not in anchors, "duplicate anchor")
            anchors[w] = rid
    require(
        source_count
        == {r["source"]: int(r["records"]) for r in rows("source_coverage")},
        "coverage",
    )
    entities = set()
    disputed = set()
    for r in rows("entities"):
        w = r["wreck_id"]
        require(w not in entities and anchors.get(w) == r["anchor"], "anchor")
        entities.add(w)
        require(
            len(groups[w]) == int(r["n_records"])
            and len(sources[w]) == int(r["n_sources"]),
            "group size",
        )
        require(set(json.loads(r["lineage"]).values()) <= groups[w], "lineage")
        if "true" in (r["year_disagreement"], r["year_outside_interval"]):
            require(not r["year_for_filter"], "conflicting date")
        if r["has_route_conflict"] == "true":
            disputed.add(w)
    require(entities == set(groups) == set(anchors), "orphan")
    ports = {r["port_id"] for r in rows("ports")}
    used = set()
    journeys = set()
    for r in rows("voyages"):
        w = r["wreck_id"]
        pair = {r["origin_id"], r["destination_id"]}
        require(
            members.get(r["rid"]) == w
            and w not in journeys
            and w not in disputed
            and len(pair) == 2,
            "journey",
        )
        journeys.add(w)
        used.update(pair)
    require(used == ports and len(ports) == counts["ports"], "port joins")
    seen = set()
    for r in rows("evidence"):
        w = r["wreck_id"]
        require(w in entities and w not in seen, "duplicate evidence")
        seen.add(w)
        n = [
            int(r[k]) for k in ("windows", "multibeam", "supported", "exact_supported")
        ]
        require(n == sorted(n, reverse=True) and n[-1] >= 0, "support")
    print(
        f"Verified {total} files, {len(members):,} records, {len(entities):,} groups and {len(journeys):,} journeys."
    )


if __name__ == "__main__":
    check(
        Path(sys.argv[1]).resolve()
        if len(sys.argv) > 1
        else Path(__file__).resolve().parent
    )
