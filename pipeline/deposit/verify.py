"""Local release gate. Verify freshly extracted files, never upload anything."""

import csv
import io
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import duckdb
import h3
import pyarrow.parquet as pq
from shapely import from_wkb
from shapely.geometry import shape

from .build import DEFAULT, FILES, digest, write_json
from .verify_csv import check, check_hashes, require


def validate_archives(target, root):
    output = target / "upload"
    expected = {x + ".zip" for x in FILES} | {"START_HERE.md"}
    lines = (output / "SHA256SUMS.txt").read_text().splitlines()
    require(
        {p.name for p in output.iterdir()} == expected | {"SHA256SUMS.txt"},
        "upload contents",
    )
    require(
        {s.split("  ")[1] for s in lines} == expected and len(lines) == 4,
        "outer inventory",
    )
    for line in lines:
        h, name = line.split("  ")
        require(digest((output / name).read_bytes()) == h, "outer digest")
    for folder in FILES:
        with ZipFile(output / (folder + ".zip")) as z:
            names = z.namelist()
            require(
                len(names) == len(set(names)) and z.testzip() is None, "ZIP integrity"
            )
            for info in z.infolist():
                path = Path(info.filename)
                require(
                    path.parts[0] == folder
                    and ".." not in path.parts
                    and info.external_attr >> 16 == 0o100644,
                    "ZIP path",
                )
            z.extractall(root)
        d = root / folder
        require(check_hashes(d) + 1 == len(names), "inner inventory")
        require(
            (d / "README.md").read_bytes() == (output / "START_HERE.md").read_bytes(),
            "README mismatch",
        )
    return [root / f for f in FILES]


def validate_tables(flat, col):
    check(flat)
    subprocess.run(
        [sys.executable, "-I", "study.py"], cwd=flat, check=True, stdout=subprocess.PIPE
    )
    c = duckdb.connect(config={"threads": 2})
    dictionary = list(
        csv.DictReader((flat / "dictionary.csv").read_text().splitlines())
    )
    require(all(None not in x and all(x.values()) for x in dictionary), "dictionary")
    schema = json.loads((flat / "schema.json").read_bytes())
    names = {t: {x["column"] for x in dictionary if x["table"] == t} for t in schema}
    require(
        set(names)
        == {
            "entities",
            "observations",
            "voyages",
            "ports",
            "evidence",
            "source_coverage",
        },
        "table list",
    )
    unsafe = re.compile(
        r"(?i)(?:/Users/|(?:token|password|api_key|auth)=|[\d.]+°|[-+]?\d{1,3}[.]\d{4,} *[, ] *[-+]?\d{1,3}[.]\d{4,}|[\w.]+@[\w.]+\.[a-z]+)"
    )
    for t, fields in names.items():
        p = col / "tables" / (t + ".parquet")
        q = flat / "tables" / (t + ".csv")
        require(
            not fields.intersection(
                {
                    "lat",
                    "lon",
                    "geometry",
                    "h3",
                    "h3_5",
                    "coordinates",
                    "narrative",
                    "quote",
                    "author",
                    "owner",
                }
            ),
            "projection",
        )
        require(
            fields == set(pq.read_schema(p).names) == set(schema[t]),
            "dictionary coverage",
        )
        require(not unsafe.search(q.read_text()), "unsafe field in " + t)
        # Compare every field in both directions, including nulls and multiplicities.
        c.execute(f"create view {t} as select * from '{p}'")
        types = {key: kind for key, kind, *_ in c.sql(f"describe {t}").fetchall()}
        c.execute(
            f"""create temp table copy_{t} as select * from read_csv('{q}', columns={types},header=true,auto_detect=false,quote='"',escape='"')"""
        )
        for a, b in [(t, "copy_" + t), ("copy_" + t, t)]:
            require(
                c.sql(f"select count(*) from (from {a} except all from {b})").fetchall()
                == [(0,)],
                "CSV drift in " + t,
            )
    count = c.sql("""SELECT count(*) FROM voyages v JOIN entities e USING(wreck_id)
                   WHERE v.rid<>coalesce(json_extract_string(e.lineage,'$.origin_port'),e.anchor)
                   OR v.origin_confidence NOT BETWEEN 0 AND 1 OR v.destination_confidence NOT BETWEEN 0 AND 1""").fetchall()
    require(count == [(0,)], "origin or destination misattributed")
    expected = json.loads((flat / "SOURCES.json").read_bytes())["sources"]
    require(
        dict(c.sql("select source,records from source_coverage").fetchall())
        == {k: v["records"] for k, v in expected.items()},
        "credit registry",
    )
    require(all(s["status"] == ["verified_open"] for s in expected.values()), "rights")
    results = []
    for query in (col / "queries.sql").read_text().split(";"):
        if query.strip():
            query = query.replace("'tables/", f"'{col}/tables/")
            results.append(c.sql(query).fetchall())
    require(
        [len(r) for r in results[:4]] == [5, 4, 4, 10] and results[4], "SQL examples"
    )
    require(
        results[1]
        == [
            ("AUCHD", 1850, 2874, 346),
            ("AUCHD", 1900, 1921, 399),
            ("WIID", 1850, 6277, 347),
            ("WIID", 1900, 2642, 648),
        ],
        "study counts",
    )
    c.close()


def validate_grid(flat, col):
    features = json.loads((flat / "grid.geojson").read_bytes())["features"]
    geo = pq.read_table(col / "grid.geo.parquet")
    require(
        json.loads(geo.schema.metadata[b"geo"])["primary_column"] == "geometry",
        "GeoParquet",
    )
    require(len(features) == len(geo) == 595, "grid count")
    cells = set()
    for a, b in zip(features, geo.to_pylist(), strict=True):
        p = from_wkb(b.pop("geometry"))
        require(
            a["properties"] == b and p.is_valid and p.equals(shape(a["geometry"])),
            "grid cross-check",
        )
        require(
            h3.get_resolution(b["h3_r2"]) == 2 and b["sites"] >= b["positions"] >= 10,
            "coarse support",
        )
        cells.add(b["h3_r2"])
    require(len(cells) == 595 and sum(geo["sites"].to_pylist()) == 73611, "grid totals")


def validate_relief(flat, relief):
    with (flat / "tables/observations.csv").open(encoding="utf8", newline="") as f:
        lookup = {
            r["rid"]: r["wreck_id"]
            for r in csv.DictReader(f)
            if r["coord_precision"] == "exact" and r["is_primary_official"] == "true"
        }
    links = list(
        csv.DictReader((relief / "tables/sections.csv").read_text().splitlines())
    )
    sections = {r["section_id"] for r in links}
    require(
        len(sections) == 4394
        and len(links) == len({r["wreck_id"] for r in links}) == 4527,
        "relief totals",
    )
    for r in links:
        require(
            lookup[r["rid"]] == r["wreck_id"]
            and 0.5 <= float(r["coverage"]) <= 1
            and r["credit"],
            "section link",
        )
        if r["wreck_id"] == "gw_599f571e6c9bc6d1cb3e":
            require(
                r["section_id"] == "p_5fedb17e0b6443bb5643ac1a", "Tayleur cross-section"
            )
    n = 0
    for key in sections:
        data = (relief / "sections" / (key + ".csv")).read_bytes()
        require("p_" + digest(data)[:24] == key, "section hash")
        rows = list(csv.reader(io.StringIO(data.decode())))
        require(
            rows.pop(0) == ["axis", "sample", "offset_m", "relief_m"],
            "unexpected fields",
        )
        require({r[0] for r in rows} == {"NS", "WE"}, "axes")
        for axis in ("NS", "WE"):
            arr = [row for row in rows if row[0] == axis]
            require(all(int(r[1]) == i for i, r in enumerate(arr)), "index")
            require(
                sum(bool(r[3]) for r in arr) * 2 >= len(arr)
                and float(arr[len(arr) // 2][2]) == 0,
                "axis coverage",
            )
        n += len(rows)
    return n


def validate(target):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp).resolve()
        flat, col, relief = validate_archives(target, root)
        validate_tables(flat, col)
        validate_grid(flat, col)
        n = validate_relief(flat, relief)
        from pipeline.phase1b import privacy

        privacy.permissions()
        summary, ids, positions = privacy.check_exclusion(False)
        require(summary["quarantine"] == 0, "private veto")
        checked = privacy.scan(root, ids, positions)
        privacy.scan(target / "upload", ids, positions)
    report = {
        "archives": 3,
        "common_tables": 6,
        "sql_examples": 5,
        "profile_samples": n,
        "checked_files_including_git": checked,
        "privacy": "pass",
        "checksums": digest((target / "upload/SHA256SUMS.txt").read_bytes()),
    }
    write_json(target / "verification.json", report)
    print(report)


if __name__ == "__main__":
    validate(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
