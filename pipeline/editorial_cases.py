"""Internal, coordinate-free story shortlist and sensitivity of the two-inventory example."""

import csv
import json
import os
from collections import Counter, defaultdict

import duckdb

from pipeline.deposit.build import DEFAULT, FILES, digest, raw_records, write_rows
from pipeline.deposit.study import from_csv

CASES = """
WITH candidates AS (
SELECT w.wreck_id, w.name, w.year_for_filter AS loss_year, a.name AS departure,
    b.name AS destination, w.origin_id, w.destination_id, w.length_m, w.depth_m,
    w.n_sources, w.identity_qualified, g.product, round(g.coverage*100,1) AS measured_pct,
    g.rid AS window_rid, g.rid=w.anchor AS window_on_anchor, w.has_photo AS photo_link,
    w.has_3d_model AS model_link, r.origin_method, r.destination_method
FROM globalwrecks w
JOIN routes r USING (wreck_id)
JOIN ports a ON w.origin_id=a.port_id
JOIN ports b ON w.destination_id=b.port_id
JOIN gallery g USING(wreck_id)
WHERE w.record_kind='wreck_site' AND w.has_exact_coords
    AND w.year_for_filter IS NOT NULL AND w.name IS NOT NULL
    AND g.has_exact_coords AND NOT g.partial_coverage AND g.source_kind='multibeam'
QUALIFY row_number() OVER (PARTITION BY w.wreck_id
    ORDER BY g.rid=w.anchor DESC, g.coverage DESC,g.dx_m,g.rid)=1
)
SELECT *, count(*) OVER (PARTITION BY origin_id) AS from_same_port,
          count(*) OVER (PARTITION BY destination_id) AS to_same_port
FROM candidates ORDER BY loss_year, wreck_id
"""


def sensitivity(records, version):
    tallies = Counter()
    for source, year, located in records:
        if source in {"WIID", "AUCHD"} and year:
            tallies[source, year, "recorded"] += 1
            tallies[source, year, "located"] += int(located)
    for source in ("WIID", "AUCHD"):
        for start in range(1880, 1921):
            earlier, later = range(start - 50, start), range(start, start + 50)

            def totals(label, source=source, periods=(earlier, later)):
                return [
                    sum(tallies[source, year, label] for year in years)
                    for years in periods
                ]

            a, b = totals("recorded")
            x, y = totals("located")
            yield {
                "view": version,
                "source": source,
                "first_year_second_period": start,
                "all_earlier": a,
                "all_later": b,
                "mapped_earlier": x,
                "mapped_later": y,
                "reversal": a > b and x < y,
                "higher_later_share": x * b < y * a,
            }


def shared_ports(rows):
    """Count connected records, ignoring direction for browsing only."""
    adjacent = defaultdict(set)
    for r in rows:
        a, b = r["origin_id"], r["destination_id"]
        adjacent[a].add(b)
        adjacent[b].add(a)
    unseen = set(adjacent)
    components = []
    while unseen:
        stack = [unseen.pop()]
        reached = set(stack)
        while stack:
            for nxt in adjacent[stack.pop()] & unseen:
                unseen.remove(nxt)
                stack.append(nxt)
                reached.add(nxt)
        components.append(reached)
    largest = max(components, key=len)
    return {
        "ports": len(adjacent),
        "journeys": len(rows),
        "connected_ports": len(largest),
        "connected_journeys": sum(r["origin_id"] in largest for r in rows),
        "components": len(components),
    }


def pilot(cases):
    paths = [
        ("Liverpool", ["MARLAY", "QUEEN VICTORIA", "TAYLEUR", "CHEVIOT", "Tasman"]),
        ("Darwin", ["SS Brisbane", "Booya"]),
        ("Antwerpen", ["MARCO", "REDWOOD"]),
        ("Hamburg", ["HOHENLINDEN", "PREMIER"]),
        ("Newcastle", ["Bulli", "LADY MILDRED", "CHEVIOT"]),
    ]
    for label, names in paths:
        previous = {}
        for i, name in enumerate(names):
            (r,) = [
                row
                for row in cases
                if row["name"] == name and not row["identity_qualified"]
            ]
            ports = {
                r["origin_id"]: r["departure"],
                r["destination_id"]: r["destination"],
            }
            common = sorted(ports.keys() & previous.keys())
            if i and not common:
                raise ValueError("Unlinked stories")
            yield {
                "series": label,
                "order": i + 1,
                "via": " / ".join(ports[k] for k in common),
                **r,
            }
            previous = ports


def main():
    os.umask(0o077)
    out = DEFAULT / "editorial"
    out.mkdir(exist_ok=True)
    base = DEFAULT / "expanded"
    c = duckdb.connect("data/processed/core/globalwrecks.duckdb", read_only=True)
    results = c.sql(CASES)
    cases = [dict(zip(results.columns, row, strict=True)) for row in results.fetchall()]
    with (base / FILES[2] / "tables/sections.csv").open(encoding="utf-8") as f:
        sections = {r["wreck_id"]: r for r in csv.DictReader(f)}
    for r in cases:
        profile = sections.get(r["wreck_id"], {})
        r["section_id"] = profile.get("section_id")
        r["same_profile_record"] = r["window_rid"] == profile.get("rid")
    if len(cases) != 127 or len({r["wreck_id"] for r in cases}) != 127:
        raise ValueError("Review shortlist selection before reuse")
    rows = [
        *sensitivity(from_csv(base / FILES[0]), "Core"),
        *sensitivity(raw_records(), "original"),
    ]
    if len(rows) != 164:
        raise ValueError("Incomplete sensitivity")
    exact = c.sql(
        "select origin_id,destination_id from routes where record_kind='wreck_site' and has_exact_coords"
    ).fetchall()
    print(
        shared_ports(cases),
        shared_ports([{"origin_id": a, "destination_id": b} for a, b in exact]),
    )
    write_rows(out / "pilot.csv", list(pilot(cases)))
    write_rows(out / "voyages.csv", cases)
    write_rows(out / "windows.csv", rows)
    for view in ("Core", "original"):
        for src in ("WIID", "AUCHD"):
            selected = [r for r in rows if r["source"] == src and r["view"] == view]
            print(
                view,
                src,
                "reversals, rising shares",
                sum(r["reversal"] for r in selected),
                sum(r["higher_later_share"] for r in selected),
            )
    print(
        "cases, profiles, matching sources",
        len(cases),
        sum(bool(r["section_id"]) for r in cases),
        sum(r["same_profile_record"] for r in cases),
    )
    sums = {p.name: digest(p.read_bytes()) for p in sorted(out.glob("*.csv"))}
    (out / "hashes.json").write_text(json.dumps(sums, indent=2) + "\n")


if __name__ == "__main__":
    main()
