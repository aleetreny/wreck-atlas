"""Verification suite for GlobalWrecks Unified v2 observations (GOAL_SPEC_V2 §1.1).

Uses Python's standard library ``unittest`` so it runs cleanly under both
``python -m unittest -v pipeline/unified/test_unified.py`` and ``pytest``.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import unittest
from collections import Counter
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from pipeline.unified.policy import (
    ALLOWED_COORD_PRECISION,
    ALLOWED_LICENSE_STATUS,
    ALLOWED_RECORD_KIND,
    AUDIT_PATH,
    FORBIDDEN_HOST_RE,
    FORBIDDEN_PROVENANCE_RE,
    NEW_COLUMNS,
    OUT_DIR,
    RAW_UNIFIED_DIR,
    REQUIRED_NON_NULL,
    ROOT,
    UNIFIED_SCHEMA,
    V1_COLUMNS,
    V1_OBS_PATH,
    WIKI_TEXT_RE,
)

OBS_PATH = OUT_DIR / "observations.parquet"
READY_PATH = OUT_DIR / "READY.json"
MANIFEST_PATH = OUT_DIR / "MANIFEST.json"
REVIEW_PATH = OUT_DIR / "EXCLUDED_SOURCES_REVIEW.json"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class TestUnifiedObservationsV2(unittest.TestCase):
    v1_admitted_arrow: pa.Table
    unified_arrow: pa.Table
    unified_df: pd.DataFrame

    @classmethod
    def setUpClass(cls) -> None:
        t = pq.read_table(V1_OBS_PATH).replace_schema_metadata(None)
        cls.v1_admitted_arrow = t.filter(pc.is_null(t["exclusion"])).combine_chunks()
        cls.unified_arrow = pq.read_table(OBS_PATH)
        cls.unified_df = cls.unified_arrow.to_pandas()

    def test_files_and_ready_sha256(self) -> None:
        for p in (OBS_PATH, READY_PATH, MANIFEST_PATH, REVIEW_PATH):
            self.assertTrue(p.is_file(), f"Missing {p}")

        ready = json.loads(READY_PATH.read_bytes())
        manifest = json.loads(MANIFEST_PATH.read_bytes())
        actual_sha = _sha256(OBS_PATH)
        actual_bytes = OBS_PATH.stat().st_size

        self.assertIs(ready["ready"], True)
        self.assertEqual(ready["observations_sha256"], actual_sha)
        self.assertEqual(ready["observations_bytes"], actual_bytes)
        self.assertEqual(ready["manifest_sha256"], _sha256(MANIFEST_PATH))
        self.assertEqual(manifest["output"]["sha256"], actual_sha)
        self.assertEqual(manifest["output"]["bytes"], actual_bytes)
        self.assertEqual(ready["rows"], manifest["output"]["rows"])
        self.assertEqual(ready["rows"], pq.ParquetFile(OBS_PATH).metadata.num_rows)
        self.assertEqual(ready["v1_input_sha256"], _sha256(V1_OBS_PATH))

    def test_schema_preserves_v1_and_adds_required_columns(self) -> None:
        v1_schema = pq.ParquetFile(V1_OBS_PATH).schema_arrow
        out_schema = self.unified_arrow.schema
        self.assertEqual(len(out_schema), len(v1_schema) + len(NEW_COLUMNS))
        self.assertEqual(len(out_schema), 60)
        self.assertEqual(
            [(f.name, f.type) for f in list(out_schema)[: len(v1_schema)]],
            [(f.name, f.type) for f in v1_schema],
        )
        self.assertEqual(
            [(f.name, f.type) for f in out_schema],
            [(f.name, f.type) for f in UNIFIED_SCHEMA],
        )

    def test_v1_135933_rows_preserved_verbatim(self) -> None:
        self.assertEqual(self.v1_admitted_arrow.num_rows, 135_933)
        head = self.unified_arrow.slice(0, 135_933).select(V1_COLUMNS)
        self.assertTrue(
            head.equals(self.v1_admitted_arrow),
            "First 135,933 rows diverged from v1 observations.parquet",
        )

    def test_required_columns_100_percent_populated(self) -> None:
        for col in REQUIRED_NON_NULL:
            arr = self.unified_arrow[col]
            self.assertEqual(arr.null_count, 0, f"{col} has {arr.null_count} nulls")
            if pa.types.is_large_string(arr.type):
                lengths = pc.utf8_length(pc.utf8_trim_whitespace(arr))
                empties = int(pc.sum(pc.equal(lengths, 0)).as_py() or 0)
                self.assertEqual(empties, 0, f"{col} has {empties} empty strings")

    def test_global_unique_rid_and_domains(self) -> None:
        df = self.unified_df
        self.assertTrue(df["rid"].is_unique)
        self.assertFalse(df.duplicated(["source", "source_id"]).any())
        self.assertTrue((df["rid"] == df["source"] + ":" + df["source_id"]).all())
        self.assertTrue(set(df["license_status"].unique()) <= ALLOWED_LICENSE_STATUS)
        self.assertTrue(set(df["record_kind"].unique()) <= ALLOWED_RECORD_KIND)
        self.assertTrue(set(df["coord_precision"].unique()) <= ALLOWED_COORD_PRECISION)
        self.assertTrue(set(df["exclusion"].dropna().unique()) <= {"no_position", "historical_event"})
        self.assertTrue((df["core_strict_open"] == (df["license_status"] == "verified_open")).all())

    def test_coordinate_and_exclusion_invariants(self) -> None:
        df = self.unified_df
        geoloc = df["exclusion"].isna()
        coords_ok = (
            df["lat"].notna()
            & df["lon"].notna()
            & df["lat"].between(-90.0, 90.0)
            & df["lon"].between(-180.0, 180.0)
            & ~((df["lat"] == 0.0) & (df["lon"] == 0.0))
        )
        self.assertTrue((geoloc == coords_ok).all())
        self.assertFalse((df["has_exact_coords"] & ~coords_ok).any())
        self.assertTrue(((df["coord_precision"] == "unlocated") == ~coords_ok).all())
        self.assertTrue(df.loc[~coords_ok, "lat"].isna().all())
        self.assertTrue(df.loc[~coords_ok, "lon"].isna().all())

    def test_mandatory_and_extra_sources_present_and_tagged(self) -> None:
        df = self.unified_df
        counts = df["source"].value_counts().to_dict()
        expected_counts = [
            ("OXREP", 1818),
            ("MASS", 2586),
            ("WD", 31006),
            ("BOEM_AK", 6368),
            ("external_fr_shom", 4705),  # 4787 minus 82 aircraft
            ("external_no_ra_kulturminner", 3722),
            ("external_jp_jcg_msil", 1870),
            ("external_gl_michigan_dnr", 334),
            ("external_gl_wisconsin_dnr", 76),
            ("external_gl_lake_ontario", 44),
            ("external_carib_bermuda", 24),
            ("external_es_galicia_ideg", 20),
            ("VHD", 781),
            ("WIID", 17220),  # 2815 v1 + 14405 unlocated
            ("NS", 4750),  # 4043 v1 + 707 unlocated
            ("NMRW", 6106),  # 6099 v1 + 7 unlocated
            ("ADS", 123),
            ("DANS", 549),
            ("CA_CRHP", 7),
            ("NPS", 15),
            ("NOAA_ONMS", 251),
            ("NHHC_DANFS", 90),
            ("PL_GDYNIA", 78),
            ("NOAA_SBNMS", 11),
            ("BE_VLIZ", 309),
            ("FL_MITS", 12),
            ("NO_BRUKERMINNER", 48),  # excludes buried horses + isolated stock anchor
        ]
        for src, expected in expected_counts:
            self.assertEqual(counts.get(src), expected, f"{src}: expected {expected}, got {counts.get(src)}")
        self.assertEqual(len(counts), 48)

        # NZ LINZ: 409 wrecks (412 - 3 aircraft) + 13 hulks = 422, incl. antimeridian Pacific features
        linz = df[df["source"] == "NZ_LINZ"]
        self.assertEqual(len(linz), 422)
        self.assertEqual(linz["record_kind"].value_counts().to_dict(), {"wreck_site": 409, "hulk": 13})
        self.assertTrue(linz["core_strict_open"].all())
        self.assertGreaterEqual(int((linz["lon"] < 0).sum()), 90)

        # RAA offshore: exact 545 rows from v1 (no duplication)
        self.assertEqual(int((df["provider"] == "se_raa_ksamsok_offshore").sum()), 545)

        # Wikidata tagging
        wd = df[df["source"] == "WD"]
        self.assertTrue((~wd["is_primary_official"]).all())
        self.assertTrue((wd["license_status"] == "enrichment_only").all())
        self.assertTrue((~wd["core_strict_open"]).all())
        self.assertTrue((wd["provider"] == "wikidata").all())

        # BOEM_AK & DANFS tagging
        for hsrc in ("BOEM_AK", "NHHC_DANFS"):
            sub = df[df["source"] == hsrc]
            self.assertTrue((sub["record_kind"] == "historical_event").all())
            self.assertTrue((~sub["has_exact_coords"]).all())
            self.assertTrue((sub["exclusion"] == "historical_event").all())

        # Gold benchmarks must NOT be ingested
        for forbidden_src in ("AUCKLAND", "RULET", "ZENODO_3496241"):
            self.assertNotIn(forbidden_src, counts)

    def test_nmhr_named_location_and_clean_prose(self) -> None:
        df = self.unified_df
        nmhr = df[df["source"] == "NMHR"]
        self.assertEqual(len(nmhr), 36_972)
        self.assertFalse(nmhr["has_exact_coords"].any())
        self.assertFalse((nmhr["name"].fillna("").str.casefold() == "null").any())
        keys = list(zip(nmhr["lat"].round(6), nmhr["lon"].round(6)))
        cc = Counter(keys)
        grouped = nmhr[[cc[k] > 1 for k in keys]]
        self.assertGreater(len(grouped), 25_000)
        self.assertTrue((grouped["coord_precision"] == "named_location").all())
        self.assertTrue(set(grouped["record_kind"].unique()) <= {"documentary", "hulk"})
        narr = nmhr["narrative"].dropna()
        self.assertFalse(narr.str.startswith("Summary:").any())
        self.assertFalse(narr.str.contains(r'\\"|\\n', regex=True).any())

    def test_narratives_and_names_clean_on_added_rows(self) -> None:
        v1_rids = set(self.v1_admitted_arrow["rid"].to_pylist())
        added = self.unified_df[~self.unified_df["rid"].isin(v1_rids)]

        # Metadata-only / single-boilerplate sources must have NULL narrative
        for src in (
            "external_jp_jcg_msil",
            "external_gl_wisconsin_dnr",
            "external_gl_lake_ontario",
            "external_carib_bermuda",
            "external_es_galicia_ideg",
            "VHD",
            "PL_GDYNIA",
            "NOAA_SBNMS",
            "BE_VLIZ",
        ):
            sub = added[added["source"] == src]
            self.assertTrue(sub["narrative"].isna().all(), f"{src} still has non-null boilerplate narrative")

        # MASS HTML entities unescaped and withheld rows cleared
        mass = added[added["source"] == "MASS"]
        self.assertFalse(mass["narrative"].fillna("").str.contains(r"&(?:nbsp|amp|quot|lt|gt|#\d+);", regex=True).any())
        self.assertTrue(mass.loc[mass["text_withheld"].eq(True), "narrative"].isna().all())

        # OXREP shifted rows fixed
        ox5 = added[added["rid"] == "OXREP:5"].iloc[0]
        ox6 = added[added["rid"] == "OXREP:6"].iloc[0]
        self.assertNotEqual(ox5["narrative"], "Roman Imperial")
        self.assertNotEqual(ox6["narrative"], "Late Roman Imperial")

        # NO_RA stripped opaque "| Dating:" codes; MI stripped "| Lake:" suffix
        nora = added[added["source"] == "external_no_ra_kulturminner"]
        self.assertFalse(nora["narrative"].fillna("").str.contains(r"\|\s*Dating:", regex=True).any())
        mi = added[added["source"] == "external_gl_michigan_dnr"]
        self.assertFalse(mi["narrative"].fillna("").str.contains(r"\|\s*(?:Lake|Preserve|Location|Builder):", regex=True).any())

        # PL_GDYNIA balanced quotes; FL_MITS punctuation spacing; DANFS no dangling St. heading
        pl = added[added["source"] == "PL_GDYNIA"]
        for nm in pl["name"].dropna():
            self.assertEqual(nm.count('"') % 2, 0, f"Unbalanced quotes in PL_GDYNIA name: {nm!r}")
            self.assertNotIn("„", nm)
            self.assertNotIn("”", nm)
        fl = added[added["source"] == "FL_MITS"]
        self.assertFalse(fl["narrative"].str.contains(r"\s[,.;:!?]", regex=True).any())
        danfs = added[added["source"] == "NHHC_DANFS"]
        self.assertFalse(danfs["narrative"].str.contains(r"\s(?:St|Ste|Mt|Ft|Pt)\.$", regex=True).any())

        # NO_BRUKERMINNER excludes the two audited non-wreck records (buried horses, isolated stock anchor)
        nb_ids = set(added.loc[added["source"] == "NO_BRUKERMINNER", "source_id"])
        self.assertNotIn("fbbd5964-c207-11eb-a3a5-005056bf50a4", nb_ids)
        self.assertNotIn("f6d81973-c208-11eb-a3a5-005056bf50a4", nb_ids)

        # Zero forbidden provenance in added narratives/providers/urls
        self.assertFalse(added["narrative"].fillna("").str.contains(FORBIDDEN_PROVENANCE_RE).any())
        self.assertFalse(added["provider"].fillna("").str.contains(FORBIDDEN_PROVENANCE_RE).any())
        self.assertFalse(added["source_url"].str.contains(FORBIDDEN_HOST_RE).any())
        non_sa = added[added["license_status"] != "share_alike"]
        self.assertFalse(non_sa["narrative"].fillna("").str.contains(WIKI_TEXT_RE).any())

        # Zero unescaped HTML tags in added narratives
        self.assertFalse(added["narrative"].fillna("").str.contains(r"<(?:p|br|div|a\s|em|strong|span)\b", regex=True, case=False).any())

    def test_raw_unified_manifest_and_excluded_review(self) -> None:
        raw_m = json.loads((RAW_UNIFIED_DIR / "MANIFEST.json").read_bytes())
        self.assertEqual(raw_m["file_count"], len(raw_m["files"]))
        manifest_paths = {entry["path"] for entry in raw_m["files"]}
        disk_paths = {
            p.relative_to(RAW_UNIFIED_DIR).as_posix()
            for p in RAW_UNIFIED_DIR.rglob("*")
            if p.is_file() and p.name != "MANIFEST.json"
        }
        self.assertEqual(disk_paths, manifest_paths, "Unlisted or missing files in data/raw/unified/")

        total = 0
        for entry in raw_m["files"]:
            p = RAW_UNIFIED_DIR / entry["path"]
            self.assertTrue(p.is_file(), f"Missing {p}")
            self.assertEqual(p.stat().st_size, entry["bytes"])
            self.assertEqual(_sha256(p), entry["sha256"])
            total += entry["bytes"]
        self.assertEqual(total, raw_m["total_bytes"])

        review = json.loads(REVIEW_PATH.read_bytes())
        self.assertEqual(review["regional_entries_reviewed"], 18)
        self.assertEqual(review["extra_na_entries_reviewed"], 27)
        by_src = {(e["origin"], e["source"]): e["decision"] for e in review["entries"]}
        self.assertEqual(by_src[("regional", "Province of BC — Shipwreck Point Locations")], "KEPT_EXCLUDED")
        self.assertEqual(by_src[("regional", "Onroerend Erfgoed WFS (vioe_geoportaal)")], "KEPT_EXCLUDED")
        self.assertEqual(by_src[("regional", "BSH — DUWHAS Underwater Obstructions WFS")], "KEPT_EXCLUDED")
        self.assertEqual(by_src[("extra_na", "wrecksite.eu, GMWD, uboat.net")], "PROHIBITED_OR_SECONDARY")

    def test_disk_budget_git_and_audit_doc_no_coords(self) -> None:
        used = sum(
            p.stat().st_size
            for d in (OUT_DIR, RAW_UNIFIED_DIR)
            if d.exists()
            for p in d.rglob("*")
            if p.is_file()
        )
        self.assertLess(used, 2 * (1024**3), f"Unified disk usage {used} exceeds 2 GiB")
        free_gib = shutil.disk_usage(ROOT).free / (1024**3)
        self.assertGreaterEqual(free_gib, 30.0, f"Mac free disk {free_gib:.1f} GiB < 30 GiB")
        tracked = subprocess.check_output(["git", "ls-files", "data"], cwd=ROOT).decode().strip()
        self.assertEqual(tracked, "", f"git tracks data files: {tracked[:200]}")

        self.assertTrue(AUDIT_PATH.is_file(), f"Missing audit doc {AUDIT_PATH}")
        audit_text = AUDIT_PATH.read_text(encoding="utf-8")
        # Ensure zero raw geographic coordinates or OS NGR grid references appear in the audit report
        self.assertIsNone(re.search(r"\d{1,3}\s*°\s*\d{1,2}\s*['’′]", audit_text), "DMS coordinate leaked in UNIFIED.md")
        self.assertIsNone(re.search(r"[φλ]\s*=", audit_text), "Lat/lon symbol leaked in UNIFIED.md")
        self.assertIsNone(
            re.search(r"-?\d{1,2}\.\d{3,}\s*,\s*-?\d{1,3}\.\d{3,}", audit_text),
            "Decimal coordinate pair leaked in UNIFIED.md",
        )
        self.assertIsNone(
            re.search(r"\b(?:[HNST][A-HJ-Z]|O[A-HJ-Z])\s*\d{4,5}\s*\d{4,5}\b", audit_text),
            "OS NGR leaked in UNIFIED.md",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
