"""Build GlobalWrecks Unified v2 observations.parquet, manifest, and READY.json atomically."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from pipeline.unified.danfs import parse_danfs_losses
from pipeline.unified.policy import (
    ALLOWED_COORD_PRECISION,
    ALLOWED_LICENSE_STATUS,
    ALLOWED_RECORD_KIND,
    NEW_COLUMNS,
    OUT_DIR,
    REQUIRED_NON_NULL,
    ROOT,
    UNIFIED_SCHEMA,
    V1_COLUMNS,
    V1_OBS_PATH,
    V1_SCHEMA_FIELDS,
    load_v1_credits,
    valid_coord,
)
from pipeline.unified.sources_local import (
    load_ads,
    load_dans,
    load_extra_na,
    load_nmhr,
    load_nz_linz,
    load_v1_admitted,
    load_v1_isolated,
    sha256_file,
)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def rows_to_arrow(rows: list[dict[str, Any]]) -> pa.Table:
    if not rows:
        arrays = [pa.array([], type=field.type) for field in UNIFIED_SCHEMA]
        return pa.Table.from_arrays(arrays, schema=UNIFIED_SCHEMA)
    arrays = []
    for field in UNIFIED_SCHEMA:
        name = field.name
        dtype = field.type
        vals = [r.get(name) for r in rows]
        if pa.types.is_int32(dtype):
            clean_vals = [int(v) if v is not None else None for v in vals]
            arrays.append(pa.array(clean_vals, type=pa.int32()))
        elif pa.types.is_float64(dtype):
            clean_vals = [float(v) if v is not None else None for v in vals]
            arrays.append(pa.array(clean_vals, type=pa.float64()))
        elif pa.types.is_boolean(dtype):
            clean_vals = [bool(v) if v is not None else None for v in vals]
            arrays.append(pa.array(clean_vals, type=pa.bool_()))
        else:
            clean_vals = [str(v) if v is not None else None for v in vals]
            arrays.append(pa.array(clean_vals, type=pa.large_string()))
    return pa.Table.from_arrays(arrays, schema=UNIFIED_SCHEMA)


def df_to_arrow(df: pd.DataFrame) -> pa.Table:
    cols = [field.name for field in UNIFIED_SCHEMA]
    sub = df[cols]
    arrays = []
    for field in UNIFIED_SCHEMA:
        s = sub[field.name]
        dtype = field.type
        if pa.types.is_int32(dtype):
            arrays.append(pa.array(s.astype("Int32"), type=pa.int32(), from_pandas=True))
        elif pa.types.is_float64(dtype):
            arrays.append(pa.array(s.astype("float64"), type=pa.float64(), from_pandas=True))
        elif pa.types.is_boolean(dtype):
            arrays.append(pa.array(s.astype("boolean"), type=pa.bool_(), from_pandas=True))
        else:
            arrays.append(pa.array(s, type=pa.large_string(), from_pandas=True))
    return pa.Table.from_arrays(arrays, schema=UNIFIED_SCHEMA)


def verify_v1_schema(v1_schema: pa.Schema) -> None:
    expected = [(name, dtype) for name, dtype in V1_SCHEMA_FIELDS]
    actual = [(f.name, f.type) for f in v1_schema]
    if actual != expected:
        raise ValueError(f"v1 schema drift detected!\nexpected={expected}\nactual={actual}")


def validate_and_summarize(table: pa.Table, v1_admitted_arrow: pa.Table) -> dict[str, Any]:
    # 1. Exact schema check (first 52 columns match v1 + 8 new columns)
    if [(f.name, f.type) for f in table.schema] != [(f.name, f.type) for f in UNIFIED_SCHEMA]:
        raise ValueError("Output Arrow schema does not match UNIFIED_SCHEMA")

    # 2. Required non-null and non-empty string checks
    for col in REQUIRED_NON_NULL:
        arr = table[col]
        if arr.null_count != 0:
            raise ValueError(f"Column {col} has {arr.null_count} nulls (must be 0)")
        if pa.types.is_large_string(arr.type):
            stripped = pa.compute.utf8_trim_whitespace(arr)
            empty = pa.compute.equal(pa.compute.utf8_length(stripped), 0)
            n_empty = int(pa.compute.sum(empty).as_py() or 0)
            if n_empty != 0:
                raise ValueError(f"Column {col} has {n_empty} empty/whitespace strings")

    # 3. Domain checks
    df = table.to_pandas()
    bad_ls = set(df["license_status"].unique()) - ALLOWED_LICENSE_STATUS
    if bad_ls:
        raise ValueError(f"Invalid license_status values: {bad_ls}")
    bad_rk = set(df["record_kind"].unique()) - ALLOWED_RECORD_KIND
    if bad_rk:
        raise ValueError(f"Invalid record_kind values: {bad_rk}")
    bad_cp = set(df["coord_precision"].unique()) - ALLOWED_COORD_PRECISION
    if bad_cp:
        raise ValueError(f"Invalid coord_precision values: {bad_cp}")

    # 4. Global unique rid == source + ":" + source_id
    if not df["rid"].is_unique:
        dups = df[df["rid"].duplicated(keep=False)]["rid"].head(10).tolist()
        raise ValueError(f"Duplicate rid detected: {dups}")
    if not (df["rid"] == df["source"] + ":" + df["source_id"]).all():
        bad = df[df["rid"] != df["source"] + ":" + df["source_id"]][["rid", "source", "source_id"]].head(5).to_dict("records")
        raise ValueError(f"rid != source:source_id on rows: {bad}")

    # 5. Core strict open invariant: core_strict_open <=> license_status == 'verified_open'
    if not (df["core_strict_open"] == (df["license_status"] == "verified_open")).all():
        raise ValueError("core_strict_open != (license_status == 'verified_open')")

    # 6. Coordinate & exclusion consistency
    geoloc = df["exclusion"].isna()
    coords_ok = (
        df["lat"].notna()
        & df["lon"].notna()
        & df["lat"].between(-90, 90)
        & df["lon"].between(-180, 180)
        & ~((df["lat"] == 0) & (df["lon"] == 0))
    )
    if not (geoloc == coords_ok).all():
        n_bad = int((geoloc != coords_ok).sum())
        raise ValueError(f"{n_bad} rows violate (exclusion IS NULL <=> valid non-zero coords)")
    if (df["has_exact_coords"] & ~coords_ok).any():
        raise ValueError("has_exact_coords=True on row without valid coords")
    if ((df["coord_precision"] == "unlocated") != ~coords_ok).any():
        raise ValueError("coord_precision=='unlocated' mismatch with coordinate presence")

    allowed_excl = {"no_position", "historical_event"}
    bad_excl = set(df["exclusion"].dropna().unique()) - allowed_excl
    if bad_excl:
        raise ValueError(f"Unexpected exclusion values: {bad_excl}")

    # 7. Check v1 135,933 rows are 100% preserved (exact Arrow equality) in all 52 original columns
    v1_rids = set(v1_admitted_arrow["rid"].to_pylist())
    if len(v1_rids) != 135_933:
        raise ValueError(f"Expected 135,933 unique v1 admitted rids, got {len(v1_rids)}")
    out_v1_arrow = table.slice(0, 135_933).select(V1_COLUMNS)
    if out_v1_arrow.num_rows != 135_933:
        raise ValueError(f"Missing v1 admitted rows: {out_v1_arrow.num_rows} != 135933")
    if not out_v1_arrow.equals(v1_admitted_arrow):
        for col in V1_COLUMNS:
            if not out_v1_arrow[col].equals(v1_admitted_arrow[col]):
                raise ValueError(f"v1 column {col!r} differs from original data/interim/observations.parquet!")
    # Also confirm no extra row reuses any v1 rid (already implied by global uniqueness)
    assert int(df["rid"].isin(v1_rids).sum()) == 135_933

    # 8. Check no forbidden provenance in non-v1 narratives
    new_mask = ~df["rid"].isin(v1_rids)
    new_narr = df.loc[new_mask, "narrative"].dropna()
    from pipeline.unified.policy import FORBIDDEN_PROVENANCE_RE, WIKI_TEXT_RE

    forb_hits = new_narr.str.contains(FORBIDDEN_PROVENANCE_RE).sum()
    if forb_hits:
        bad_srcs = df.loc[new_mask & df["narrative"].fillna("").str.contains(FORBIDDEN_PROVENANCE_RE), "source"].value_counts().to_dict()
        raise ValueError(f"Forbidden provenance found in {forb_hits} new narratives: {bad_srcs}")
    non_sa = new_mask & df["license_status"].ne("share_alike")
    wiki_hits = df.loc[non_sa, "narrative"].dropna().str.contains(WIKI_TEXT_RE).sum()
    if wiki_hits:
        bad_srcs = df.loc[non_sa & df["narrative"].fillna("").str.contains(WIKI_TEXT_RE), "source"].value_counts().to_dict()
        raise ValueError(f"Wikipedia/Wikimedia URL found in {wiki_hits} non-share-alike new narratives: {bad_srcs}")

    # 9. Summary metrics
    narr_all = df["narrative"].dropna()
    narr_80 = narr_all[narr_all.str.len() >= 80]
    by_source: dict[str, dict[str, Any]] = {}
    for src, sub in df.groupby("source", sort=True):
        sn = sub["narrative"].dropna()
        sn80 = sn[sn.str.len() >= 80]
        by_source[str(src)] = {
            "rows": int(len(sub)),
            "geolocated": int(sub["exclusion"].isna().sum()),
            "exact_coords": int(sub["has_exact_coords"].sum()),
            "unlocated": int(sub["exclusion"].notna().sum()),
            "named": int(sub["name"].notna().sum()),
            "narratives": int(len(sn)),
            "narratives_ge80": int(len(sn80)),
            "distinct_narratives_ge80": int(sn80.nunique()),
            "license_status": sorted(sub["license_status"].unique().tolist()),
            "core_strict_open": sorted(sub["core_strict_open"].unique().tolist()),
            "is_primary_official": sorted(sub["is_primary_official"].unique().tolist()),
            "record_kinds": sub["record_kind"].value_counts().to_dict(),
        }

    return {
        "total_rows": int(len(df)),
        "v1_preserved_rows": int(out_v1_arrow.num_rows),
        "added_rows": int(len(df) - out_v1_arrow.num_rows),
        "geolocated_rows": int(geoloc.sum()),
        "exact_coord_rows": int(df["has_exact_coords"].sum()),
        "unlocated_rows": int((~geoloc).sum()),
        "core_strict_open_rows": int(df["core_strict_open"].sum()),
        "core_strict_open_geolocated_rows": int((df["core_strict_open"] & geoloc).sum()),
        "primary_official_rows": int(df["is_primary_official"].sum()),
        "named_rows": int(df["name"].notna().sum()),
        "narrative_rows": int(len(narr_all)),
        "narrative_ge80_rows": int(len(narr_80)),
        "narrative_distinct": int(narr_all.nunique()),
        "narrative_distinct_ge80": int(narr_80.nunique()),
        "narrative_distinct_ge80_casefold": int(narr_80.str.casefold().nunique()),
        "by_license_status": {str(k): int(v) for k, v in df["license_status"].value_counts().sort_index().items()},
        "by_record_kind": {str(k): int(v) for k, v in df["record_kind"].value_counts().sort_index().items()},
        "by_coord_precision": {str(k): int(v) for k, v in df["coord_precision"].value_counts().sort_index().items()},
        "by_exclusion": {str(k): int(v) for k, v in df["exclusion"].fillna("<NULL>").value_counts().sort_index().items()},
        "n_sources": int(df["source"].nunique()),
        "by_source": by_source,
    }


def write_parquet_atomic(table: pa.Table, path: Path) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        pq.write_table(table, tmp, compression="zstd", row_group_size=16384)
        with tmp.open("rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return path.stat().st_size, sha256_file(path)


def build(include_danfs: bool = True, include_extras: bool = True, stage: str = "phase1_local") -> dict[str, Any]:
    pf = pq.ParquetFile(V1_OBS_PATH)
    verify_v1_schema(pf.schema_arrow)
    v1_arrow_raw = pf.read()
    v1_arrow = v1_arrow_raw.replace_schema_metadata(None)
    v1_adm_arrow = v1_arrow.filter(pc.is_null(v1_arrow["exclusion"])).combine_chunks()
    if v1_adm_arrow.num_rows != 135_933:
        raise ValueError(f"Expected 135,933 v1 admitted rows, got {v1_adm_arrow.num_rows}")
    v1_df = v1_arrow_raw.to_pandas()
    credits = load_v1_credits()

    stats: dict[str, Any] = {"v1_observations_total": int(len(v1_df))}
    v1_adm_df = load_v1_admitted(v1_df, credits)

    extra_rows: list[dict[str, Any]] = []
    extra_rows.extend(load_v1_isolated(v1_df, credits, stats))
    extra_rows.extend(load_nz_linz(stats))
    extra_rows.extend(load_nmhr(stats))
    extra_rows.extend(load_ads(stats))
    extra_rows.extend(load_dans(stats))
    extra_rows.extend(load_extra_na(stats))

    if include_danfs:
        danfs_rows, danfs_stats = parse_danfs_losses()
        extra_rows.extend(danfs_rows)
        stats["danfs"] = danfs_stats
    else:
        stats["danfs"] = {"skipped": True}

    if include_extras:
        try:
            from pipeline.unified.extras import load_acquired_extras

            ext_rows, ext_stats = load_acquired_extras()
            extra_rows.extend(ext_rows)
            stats["extras"] = ext_stats
        except ImportError:
            stats["extras"] = {"loaded": 0}

    # Append the 8 new columns directly onto the verbatim v1 Arrow buffers
    t_v1 = v1_adm_arrow
    for col_name, col_type in NEW_COLUMNS:
        if pa.types.is_boolean(col_type):
            arr = pa.array(v1_adm_df[col_name].astype(bool).tolist(), type=pa.bool_())
        else:
            arr = pa.array(v1_adm_df[col_name].astype(str).tolist(), type=pa.large_string())
        t_v1 = t_v1.append_column(pa.field(col_name, col_type, nullable=True), arr)
    t_v1 = t_v1.cast(UNIFIED_SCHEMA)
    t_extra = rows_to_arrow(extra_rows)
    table = pa.concat_tables([t_v1, t_extra], promote_options="none")

    summary = validate_and_summarize(table, v1_adm_arrow)

    obs_path = OUT_DIR / "observations.parquet"
    n_bytes, digest = write_parquet_atomic(table, obs_path)

    now = datetime.now(timezone.utc).isoformat()
    v1_sha = sha256_file(V1_OBS_PATH)
    manifest = {
        "schema_version": "unified-observations/2.0",
        "stage": stage,
        "generated_utc": now,
        "v1_input": {
            "path": "data/interim/observations.parquet",
            "sha256": v1_sha,
            "total_rows": int(len(v1_df)),
            "admitted_preserved_rows": 135_933,
        },
        "output": {
            "path": "data/interim/unified/observations.parquet",
            "bytes": n_bytes,
            "sha256": digest,
            "rows": int(table.num_rows),
            "columns": [{"name": f.name, "type": str(f.type)} for f in table.schema],
        },
        "loader_stats": stats,
        "summary": summary,
        "contract": {
            "exclusion_null_means": "Valid finite non-(0,0) coordinates; safe for spatial Splink blocking.",
            "exclusion_values": {
                "null": "Geolocated observation (check coord_precision and has_exact_coords for exactness; record_kind='hulk' separates hulks from wreck_site).",
                "no_position": "Unlocated catalog or documentary record without coordinates (lat/lon are NULL).",
                "historical_event": "Unlocated historical casualty report without site geometry (BOEM_AK, NHHC_DANFS).",
            },
            "llm_filter": "df[df.narrative.notna()] (or df[df.narrative.str.len() >= 80]); zero third_party or non_vessel rows are included in this file.",
            "splink_filter": "df[df.exclusion.isna()] (all have valid coords); use coord_precision=='named_location' and has_exact_coords to treat coarse/grouped NMHR/NRHE/NMRW/WD/DARMC/OXREP safely, and deduplicate NZ_LINZ multi-scale copies on original_id (fidn).",
            "strict_core_filter": "df[df.core_strict_open & df.exclusion.isna()]",
            "v1_exact_subset_filter": "Original 135,933 v1 admitted rows have all 52 v1 columns preserved verbatim.",
        },
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    manifest_path = OUT_DIR / "MANIFEST.json"
    atomic_write_bytes(manifest_path, manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

    ready = {
        "ready": True,
        "schema_version": "unified-observations/2.0",
        "stage": stage,
        "generated_utc": now,
        "observations_path": "data/interim/unified/observations.parquet",
        "observations_sha256": digest,
        "observations_bytes": n_bytes,
        "rows": int(table.num_rows),
        "v1_preserved_rows": 135_933,
        "geolocated_rows": summary["geolocated_rows"],
        "exact_coord_rows": summary["exact_coord_rows"],
        "unlocated_rows": summary["unlocated_rows"],
        "core_strict_open_rows": summary["core_strict_open_rows"],
        "narrative_ge80_rows": summary["narrative_ge80_rows"],
        "narrative_distinct_ge80": summary["narrative_distinct_ge80"],
        "manifest_path": "data/interim/unified/MANIFEST.json",
        "manifest_sha256": manifest_sha,
        "n_columns": int(table.num_columns),
        "new_columns": [name for name, _ in NEW_COLUMNS] + ["source_url"],
        "v1_input_sha256": v1_sha,
        "contract": manifest["contract"],
    }
    ready_bytes = (json.dumps(ready, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    atomic_write_bytes(OUT_DIR / "READY.json", ready_bytes)

    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Build GlobalWrecks Unified v2 observations.parquet")
    parser.add_argument("--no-danfs", action="store_true", help="Skip NHHC DANFS parser")
    parser.add_argument("--no-extras", action="store_true", help="Skip newly acquired EXCLUDED_SOURCES extras")
    parser.add_argument("--stage", default="phase1_local", help="Stage label in MANIFEST/READY")
    args = parser.parse_args()
    manifest = build(include_danfs=not args.no_danfs, include_extras=not args.no_extras, stage=args.stage)
    s = manifest["summary"]
    print(f"Wrote {manifest['output']['path']}: {s['total_rows']} rows, {manifest['output']['bytes']} bytes, sha256={manifest['output']['sha256']}")
    print(f"  v1_preserved={s['v1_preserved_rows']}, added={s['added_rows']}, geolocated={s['geolocated_rows']}, exact={s['exact_coord_rows']}, unlocated={s['unlocated_rows']}")
    print(f"  narratives={s['narrative_rows']}, ge80={s['narrative_ge80_rows']}, distinct_ge80={s['narrative_distinct_ge80']} (casefold={s['narrative_distinct_ge80_casefold']})")
    print(f"  by_license_status={s['by_license_status']}")
    print(f"  by_record_kind={s['by_record_kind']}")
    print(f"  by_coord_precision={s['by_coord_precision']}")
    print(f"  loader_stats={json.dumps(manifest['loader_stats'], ensure_ascii=False)}")


if __name__ == "__main__":
    main()
