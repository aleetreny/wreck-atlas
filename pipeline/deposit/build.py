"""Build a new deposit directory without touching the installed product."""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import zipfile
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from . import spatial, study
from .table_sql import DONORS, QUERIES

HERE = Path(__file__).resolve().parent
PRODUCT = Path("data/processed")
RELEASE = "c52db8d08d95a6655a082448e989def2d6fc582a59bd867822709df4cf7c8ecb"
GIT_BASE = "5169fc3ead0f8bd17f5d2b351ad0964d0bda2496"
VERSION = "1.0.0"
ORCID = "0009-0006-5270-0481"
TITLE = "GlobalWrecks Core — Historical shipwreck records, intended voyages and seafloor profiles"
DEFAULT = Path("data/deposits") / VERSION
FILES = ["GlobalWrecks-" + x + "-" + VERSION for x in ("CSV", "Parquet", "Relief")]
ALLOWED = {
    "globalwrecks": "e",
    "observations": "o",
    "ports": "p",
    "routes": "r",
    "gallery": "g",
}
RAW = {
    "WIID": (
        "wiid_bulk/full.csv",
        "ad657d26eb8a43824976ea1751538226c1af34626f680715667f255f108f2f0d",
    ),
    "AUCHD": (
        "australia.json",
        "ac58ee87ba5807127530e29369958cbd77ead9cafb63a55f89e1b98d005b52c3",
    ),
}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def write_json(path, obj):
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)
        + "\n",
        encoding="utf-8",
    )


def safe_name(name):
    if (
        not name
        or len(name) > 100
        or re.search(
            r"^\s*[=+@-]|[°@]|wrecksite|uboat[.]net|gmwd|wikipedia|https?://|www\.|\d\d\s+\d\d\s*[NSEW]|\d{1,3}\.\d{3,}|[\r\n]",
            name,
            re.IGNORECASE,
        )
    ):
        return None
    return name


def filter_lineage(s):
    return json.dumps(
        {k: v for k, v in json.loads(s).items() if k in DONORS},
        sort_keys=True,
        separators=(",", ":"),
    )


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def raw_records():
    for src, (rel, expected) in RAW.items():
        path = Path("data/raw/catalog") / rel
        if digest(path.read_bytes()) != expected:
            raise ValueError("Changed inventory")
        if src == "WIID":
            with path.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    y = row["Date_of_Loss_Year_Only"]
                    if y.isdecimal():
                        yield (
                            src,
                            int(y),
                            bool(float(row["DD_Lat"]) and float(row["DD_Long"])),
                        )
        else:
            for row in json.loads(path.read_bytes()):
                y = str(row["yearWrecked"])
                if y.isdecimal():
                    yield (
                        src,
                        int(y),
                        row["manageStatusCode"]
                        in {"INSPCTED", "LOCATED", "SURVEYED", "EXCVATED"},
                    )


def seal(folder, output):
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    sums = folder / "SHA256SUMS"
    sums.write_text(
        "".join(
            f"{digest(p.read_bytes())}  {p.relative_to(folder).as_posix()}\n"
            for p in files
        )
    )
    with zipfile.ZipFile(output / (folder.name + ".zip"), "x") as z:
        for path in [*files, sums]:
            entry = zipfile.ZipInfo(
                path.relative_to(folder.parent).as_posix(), (2026, 12, 15, 0, 0, 0)
            )
            entry.external_attr = 0o100644 << 16
            z.writestr(
                entry,
                path.read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=6,
            )


def build(target):
    os.umask(0o077)
    if shutil.disk_usage(".").free < 32 * 2**30:
        raise OSError("Insufficient scratch space")
    if not target.resolve().is_relative_to(
        Path("data/deposits").resolve()
    ) or not re.fullmatch(r"data/deposits/[a-zA-Z0-9._-]+", target.as_posix()):
        raise ValueError("Use a fresh path under data/deposits/")
    target.mkdir(parents=True, exist_ok=False)
    output = target / "upload"
    output.mkdir()
    packages = [target / "expanded" / s for s in FILES]
    flat, col, relief = packages
    for d in packages:
        (d / "tables").mkdir(parents=True)
        (d / "study").mkdir()
    (relief / "sections").mkdir()
    manifest = (PRODUCT / "manifest.json").read_bytes()
    if digest(manifest) != RELEASE:
        raise ValueError("Review product snapshot before export")
    entries = json.loads(manifest)["files"]
    inputs = {}

    def verified(name):
        if (
            name not in entries
            or ".." in name
            or name.startswith("/")
            or not name.startswith(("core/", "gallery/"))
        ):
            raise ValueError("Not an approved input")
        path = PRODUCT / name
        data = path.read_bytes()
        if path.is_symlink() or digest(data) != entries[name]["sha256"]:
            raise ValueError("Invalid input hash")
        if name.startswith("core/"):
            inputs[name] = digest(data)
        return data

    c = duckdb.connect(config={"threads": 2})
    for name, alias in ALLOWED.items():
        path = "core/" + name + ".parquet"
        verified(path)
        c.execute(f"CREATE VIEW {alias} AS SELECT * FROM '{PRODUCT / path}'")
    if c.execute(
        "select count(*) from o where license_status is distinct from 'verified_open' or core_strict_open is not true"
    ).fetchall()[0][0]:
        raise ValueError("Recheck eligibility")
    credits = json.loads(verified("core/credits.json"))
    c.register(
        "source_terms",
        pa.Table.from_pylist(
            [{"source": k, "terms": v["terms"]} for k, v in credits["sources"].items()]
        ),
    )
    c.create_function(
        "safe_name", safe_name, ["VARCHAR"], "VARCHAR", null_handling="special"
    )
    c.create_function("filter_lineage", filter_lineage, ["VARCHAR"], "VARCHAR")
    schema = {}
    for table, query in QUERIES.items():
        rows = c.sql(query).to_arrow_table()
        schema[table] = {
            col: {"type": str(rows[col].type), "missing": rows[col].null_count}
            for col in rows.column_names
        }
        pq.write_table(
            rows,
            col / "tables" / (table + ".parquet"),
            compression="zstd",
            row_group_size=32768,
        )
        c.register("selected", rows)
        c.execute(
            f"""COPY selected TO '{flat}/tables/{table}.csv' (FORMAT CSV, HEADER TRUE, NEW_LINE '\\n')"""
        )
        c.unregister("selected")
        print(table, len(rows), flush=True)
    result = {"grid": spatial.grid(c, flat, col)}
    links = spatial.profiles(c, verified, relief)
    write_rows(relief / "tables/sections.csv", links)
    result["profile_entities"] = len(links)
    result["unique_sections"] = len({r["section_id"] for r in links})
    result["suppressed_names"] = c.execute(
        "select count(name)-count(safe_name(name)) from e"
    ).fetchall()[0][0]
    result["matches"] = c.execute(
        "select count(*) from e where n_sources>1"
    ).fetchall()[0][0]
    result["input_sha256"] = inputs
    result["product_manifest"] = RELEASE
    result["source_commit"] = GIT_BASE
    result["raw_inventory_sha256"] = {k: v[1] for k, v in RAW.items()}
    result["counts"] = {
        t: c.execute(f"select count(*) from ({q})").fetchall()[0][0]
        for t, q in QUERIES.items()
    }
    selection = list(study.contrast(study.from_csv(flat)))
    raw = list(study.contrast(raw_records()))
    print(result, flush=True)
    write_json(target / "summary.json", result)
    for d in packages:
        write_json(d / "SOURCES.json", credits)
        write_json(d / "SNAPSHOT.json", result)
        write_rows(d / "study/selection.csv", selection)
        write_rows(d / "study/source_check.csv", raw)
        write_json(d / "schema.json", schema)
        for fname in [
            "GUIDE.md",
            "CITATION.cff",
            "RIGHTS.md",
            "dictionary.csv",
            "CLASSROOM.md",
        ]:
            shutil.copyfile(HERE / fname, d / fname)
        shutil.copyfile(HERE / "START_HERE.md", d / "README.md")
    shutil.copyfile(HERE / "queries.sql", col / "queries.sql")
    shutil.copyfile(HERE / "study.py", flat / "study.py")
    shutil.copyfile(HERE / "verify_csv.py", flat / "verify_csv.py")
    # Keep the payload explicit even if other files appear beside the builder.
    (flat / "rebuild").mkdir()
    for name in (
        "__init__.py",
        "build.py",
        "spatial.py",
        "study.py",
        "table_sql.py",
        "verify.py",
        "verify_csv.py",
        "test_deposit.py",
        "CITATION.cff",
        "README.md",
        "START_HERE.md",
        "GUIDE.md",
        "RIGHTS.md",
        "CLASSROOM.md",
        "dictionary.csv",
        "queries.sql",
        "zenodo.json",
    ):
        shutil.copyfile(HERE / name, flat / "rebuild" / name)
    for d in packages:
        seal(d, output)
    shutil.copyfile(HERE / "START_HERE.md", output / "START_HERE.md")
    files = sorted(output.iterdir())
    (output / "SHA256SUMS.txt").write_text(
        "".join(f"{digest(p.read_bytes())}  {p.name}\n" for p in files)
    )
    c.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=Path, default=DEFAULT)
    args = parser.parse_args()
    build(args.target)
