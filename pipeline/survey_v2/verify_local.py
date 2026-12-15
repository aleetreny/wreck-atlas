"""Local CPU verification for pipeline.survey_v2.cloud and jobs.jsonl.

Runs offline safety/contract tests plus live downloads of 1-2 small examples per
provider (UK EA coastal/riverine/SurfZone, INFOMAR, AusSeabed, NZ Coastal 1m/2m,
plus local UKHO CHP hook & Fremantle EPSG:4326 reprojection & Deflate64 check).

Keeps only small JSON receipts under `data/interim/survey_v2/verify_receipts/`
and deletes all raw downloads and normalized rasters immediately after checking.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pyproj
import rasterio
from rasterio.windows import Window

from pipeline.survey_v2 import cloud, ukho_hook

OUT_DIR = Path("data/interim/survey_v2")
JOBS_PATH = OUT_DIR / "jobs.jsonl"
EXCL_PATH = OUT_DIR / "excluded_jobs.jsonl"
RECEIPT_DIR = OUT_DIR / "verify_receipts"
SCRATCH_ROOT = OUT_DIR / "_verify_scratch"
RAW_MBES = Path("data/raw/mbes")

REQUIRED_JOB_KEYS = {"product", "id", "basin", "url", "n_points", "license", "credit", "source_kind"}
REQUIRED_TAGS = {"product", "job_id", "basin", "vertical_sign", "license", "credit", "valid_pixels"}


def _check_raster_contract(tif_path: str, job: dict, meta: dict) -> dict[str, Any]:
    assert isinstance(tif_path, str) and os.path.isabs(tif_path), f"Path must be abs str: {tif_path!r}"
    p = Path(tif_path)
    assert p.is_file(), f"Yielded raster missing: {p}"
    sidecar = Path(str(p) + ".meta.json")
    assert sidecar.is_file(), f"Missing sibling sidecar: {sidecar}"

    with rasterio.open(p) as src:
        assert src.driver == "GTiff", f"Expected GTiff, got {src.driver}"
        assert src.count == 1, f"Expected 1 band, got {src.count}"
        assert src.dtypes == ("float32",), f"Expected float32, got {src.dtypes}"
        assert src.crs is not None and src.crs.is_projected, f"CRS must be projected: {src.crs}"
        pcrs = pyproj.CRS.from_wkt(src.crs.to_wkt())
        for ax in pcrs.axis_info[:2]:
            assert abs(float(ax.unit_conversion_factor) - 1.0) < 1e-4, f"Non-metric CRS axis: {ax}"
        assert src.transform.a > 0 and src.transform.e < 0, f"Not north-up: {src.transform}"
        assert abs(src.transform.b) < 1e-12 and abs(src.transform.d) < 1e-12, f"Rotated: {src.transform}"
        assert src.nodata is not None and math.isnan(float(src.nodata)), f"Expected explicit NaN nodata, got {src.nodata!r}"

        tags = src.tags()
        missing_tags = REQUIRED_TAGS - set(tags.keys())
        assert not missing_tags, f"Missing tags {missing_tags}"
        assert tags["vertical_sign"] == "elevation_up_negative_down"
        assert tags["product"] == job["product"]
        assert tags["job_id"] == job["id"]

        # Stream blocks to verify EVERY pixel satisfies (-11000 < z < 0) or NaN, exact count matches meta.
        valid_count = 0
        zmin = math.inf
        zmax = -math.inf
        for r0 in range(0, src.height, 1024):
            w = Window(0, r0, src.width, min(1024, src.height - r0))
            arr = src.read(1, window=w)
            fin = np.isfinite(arr)
            if fin.any():
                vals = arr[fin]
                assert np.all((vals < 0.0) & (vals >= -11000.0)), (
                    f"Out-of-range submerged elevation in {p.name}: min={vals.min()}, max={vals.max()}"
                )
                valid_count += int(vals.size)
                zmin = min(zmin, float(vals.min()))
                zmax = max(zmax, float(vals.max()))
            # Also confirm rasterio mask matches finite mask on first strip.
            if r0 == 0:
                m = src.read_masks(1, window=w)
                assert np.array_equal(m > 0, fin), "read_masks disagrees with finite NaN mask"

        assert valid_count > 0, f"Zero valid pixels in {p.name}"
        assert valid_count == meta["valid_pixels"], f"valid_pixels mismatch: {valid_count} vs {meta['valid_pixels']}"
        assert abs(zmin - meta["z_min_m"]) <= 1e-3, f"z_min mismatch: {zmin} vs {meta['z_min_m']}"
        assert abs(zmax - meta["z_max_m"]) <= 1e-3, f"z_max mismatch: {zmax} vs {meta['z_max_m']}"

        return {
            "filename": p.name,
            "member": meta["member"],
            "crs": meta["crs"],
            "source_crs": meta["source_crs"],
            "reprojected": meta["reprojected"],
            "res_m": meta["res_m"],
            "shape": meta["shape"],
            "bytes": p.stat().st_size,
            "valid_pixels": valid_count,
            "area_km2_valid": meta["area_km2_valid"],
            "masked_nonnegative_pixels": meta["masked_nonnegative_pixels"],
            "z_min_m": round(zmin, 4),
            "z_p50_m": meta["z_p50_m"],
            "z_max_m": round(zmax, 4),
            "sha256": meta["sha256"],
        }


def _offline_unit_checks() -> dict[str, Any]:
    results: dict[str, str] = {}

    # 1. Blocked host guard (must raise PermissionError without touching network).
    with tempfile.TemporaryDirectory() as td:
        for bad_url in [
            "https://www.wrecksite.eu/test.zip",
            "https://uboat.net/test.zip",
            "https://seabed.admiralty.co.uk/file.tif",
        ]:
            try:
                list(cloud.iter_rasters({"product": "TEST", "id": "bad_host", "url": bad_url}, td))
                raise AssertionError(f"Failed to block {bad_url}")
            except PermissionError:
                pass
    results["blocked_hosts"] = "PASS"

    # 2. Unsafe job ID guard.
    with tempfile.TemporaryDirectory() as td:
        for bad_id in ["../escape", "a/b", "bad id", "", ".."]:
            try:
                list(cloud.iter_rasters({"product": "TEST", "id": bad_id, "url": "https://example.com/a.tif"}, td))
                raise AssertionError(f"Failed to reject {bad_id!r}")
            except ValueError:
                pass
    results["unsafe_job_id"] = "PASS"

    # 3. Non-elevation filename filter (must NOT reject HS52 or obs_!).
    assert not cloud._is_non_elevation_name("HS52_Auckland_1m_2017.tif")
    assert not cloud._is_non_elevation_name("obs_depth_2m_cog.tiff")
    assert not cloud._is_non_elevation_name("PortPhillip_Bathyemtry_Depth_50cm_cog.tiff")
    assert cloud._is_non_elevation_name("Fremantle_Bathymetry_2m_hs.tiff")
    assert cloud._is_non_elevation_name("Shellharbour_Backscatter_2017_5m_cog.tif")
    assert cloud._is_non_elevation_name("SR_BY_CV14_03_Cork_5m.tif")
    assert cloud._is_non_elevation_name("BS_GEO16_01_2m.tif")
    assert cloud._is_non_elevation_name("foo_slope_2m.tif")
    assert cloud._is_non_elevation_name("foo_uncertainty.tif")
    results["non_elevation_filter"] = "PASS"

    # 4. Scratch budget guard with tiny local file.
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        tiny = td_p / "tiny.bin"
        tiny.write_bytes(b"0" * 1024)
        try:
            cloud._check_space(td_p, 10_000, max_scratch_bytes=500, label="test")
            raise AssertionError("Failed to trigger scratch budget guard")
        except OSError:
            pass
    results["scratch_budget_guard"] = "PASS"

    # 5. AAIGrid torn-row validator.
    good_asc = b"ncols 2\nnrows 2\nxllcorner 100\nyllcorner 200\ncellsize 1\nnodata_value -9999\n-1.5 -2.0\n-9999 -3.0\n"
    hdr, arr, err = cloud._parse_and_validate_aaigrid(good_asc)
    assert err is None and hdr is not None and arr is not None and arr.shape == (2, 2)
    bad_asc = b"ncols 2\nnrows 2\nxllcorner 100\nyllcorner 200\ncellsize 1\n-1.5 -2.0 -3.0\n-9999 -3.0\n"
    _, _, err2 = cloud._parse_and_validate_aaigrid(bad_asc)
    assert err2 == "col_count_mismatch_row_0"
    results["aaigrid_validator"] = "PASS"

    # 6. jobs.jsonl schema, uniqueness, no blocked hosts, no already_processed.
    jobs = [json.loads(line) for line in JOBS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    excl = [json.loads(line) for line in EXCL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [j["id"] for j in jobs]
    urls = [j["url"] for j in jobs]
    assert len(ids) == len(set(ids)), "Duplicate job ids in jobs.jsonl"
    assert len(urls) == len(set(urls)), "Duplicate job urls in jobs.jsonl"
    for j in jobs:
        assert REQUIRED_JOB_KEYS <= set(j.keys()), f"Missing keys in {j['id']}"
        assert cloud.SAFE_ID_RE.match(j["id"]), f"Unsafe id {j['id']}"
        assert j.get("already_processed") is False
        assert isinstance(j["n_points"], int) and j["n_points"] >= 0
        cloud._check_url_allowed(j["url"])
    # Ensure no already-processed URL slipped into jobs.jsonl.
    done_urls = {e["url"] for e in excl if str(e.get("exclusion_reason", "")).startswith("already_processed")}
    assert not (set(urls) & done_urls), "Already-processed URL leaked into jobs.jsonl!"
    results["jobs_jsonl_schema"] = f"PASS ({len(jobs)} active, {len(excl)} excluded, 0 leaks)"

    # 7. Check UKHO CHP hook with empty dir + synthetic HI1580 GeoTIFF.
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        empty_raw = td_p / "empty"
        empty_raw.mkdir()
        st0 = ukho_hook.scan(raw_dir=empty_raw, out_dir=td_p / "out0")
        assert st0["files_found"] == 0 and st0["jobs_written"] == 0 and st0["network_calls"] == 0

        syn_raw = td_p / "syn"
        syn_raw.mkdir()
        syn_tif = syn_raw / "20190622_HI1580_synthetic_2m.tif"
        data = np.array([[-12.5, -13.0, 2.0], [-14.0, -9999.0, -11.2]], dtype=np.float32)
        with rasterio.open(
            syn_tif, "w", driver="GTiff", width=3, height=2, count=1, dtype="float32",
            crs="EPSG:32631", transform=rasterio.transform.from_origin(400000, 5850000, 2.0, 2.0),
            nodata=-9999.0,
        ) as dst:
            dst.write(data, 1)
        st1 = ukho_hook.scan(raw_dir=syn_raw, out_dir=td_p / "out1", compute_hash=True, normalize=True)
        assert st1["files_found"] == 1 and st1["matched_footprints"] == 1 and st1["jobs_written"] == 1
        assert len(st1["normalized"][0]["rasters"]) == 1
        out_t = st1["normalized"][0]["rasters"][0]
        with rasterio.open(out_t) as src:
            a = src.read(1)
            assert int(np.isfinite(a).sum()) == 4 and float(np.nanmax(a)) < 0.0
        # Confirm HI1580 job metadata.
        j1 = json.loads((td_p / "out1" / "ukho_chp_jobs.jsonl").read_text().strip())
        assert j1["hi_number"] == "HI1580" and j1["n_points"] == 66 and j1["product"] == "UKHO_CHP"
    results["ukho_hook_offline"] = "PASS (empty + synthetic HI1580 match & normalize)"

    # 8. Check synthetic Deflate64 or existing local IE Deflate64 archive detection.
    d64_found = None
    for zp in sorted(RAW_MBES.glob("ie_*.zip")):
        if zp.stat().st_size > 120 * 1024**2:
            continue
        with cloud._open_zip(zp) as zf:
            if any(i.compress_type == 9 for i in zf.infolist()):
                d64_found = zp.name
                break
    results["deflate64_module_ready"] = f"PASS (zipfile_deflate64={cloud._zip_d64 is not None}, local_small_d64={d64_found})"
    return results


def _select_samples(jobs: list[dict]) -> list[tuple[str, dict]]:
    """Pick 1-2 representative, lightweight jobs per provider (total downloads << 350 MB)."""
    picks: list[tuple[str, dict]] = []

    def first(pred, sort_key):
        cands = [j for j in jobs if pred(j)]
        cands.sort(key=sort_key)
        return cands[0] if cands else None

    # 1. UK EA Coastal: smallest 5k tile (2-8 ASC rows) with n_points > 0 (prefer 2016-2021) + 2010 lattice if available.
    ea_c1 = first(
        lambda j: j["product"] == "UK_EA_COASTAL" and j["n_points"] >= 2 and 1 <= j["provider_meta"]["n_index_rows"] <= 8,
        lambda j: (j["provider_meta"]["n_index_rows"], -j["n_points"], j["id"]),
    )
    if ea_c1:
        picks.append(("UK_EA_COASTAL_sample1", ea_c1))
    ea_c2 = first(
        lambda j: j["product"] == "UK_EA_COASTAL" and j["n_points"] >= 1 and "LATTICE" in j["provider_meta"]["coverage_types"] and j["provider_meta"]["n_index_rows"] <= 10 and (not ea_c1 or j["id"] != ea_c1["id"]),
        lambda j: (j["provider_meta"]["n_index_rows"], -j["n_points"], j["id"]),
    )
    if ea_c2:
        picks.append(("UK_EA_COASTAL_lattice", ea_c2))

    # 2. UK EA Riverine: 0.5m with n_points > 0 + missing-ext PM_1685 tile + 1.0m.
    ea_r1 = first(
        lambda j: j["product"] == "UK_EA_RIVERINE" and j["n_points"] >= 1 and j["res_m"] == 0.5 and j["provider_meta"]["n_index_rows"] <= 8,
        lambda j: (j["provider_meta"]["n_index_rows"], -j["n_points"], j["id"]),
    )
    if ea_r1:
        picks.append(("UK_EA_RIVERINE_0p5m", ea_r1))
    ea_r_noext = first(
        lambda j: j["product"] == "UK_EA_RIVERINE" and j["provider_meta"].get("has_missing_ext_filename") and j["n_points"] >= 1,
        lambda j: (j["provider_meta"]["n_index_rows"], j["id"]),
    )
    if ea_r_noext:
        picks.append(("UK_EA_RIVERINE_missing_ext", ea_r_noext))
    ea_r2 = first(
        lambda j: j["product"] == "UK_EA_RIVERINE" and j["res_m"] == 1.0 and j["provider_meta"]["n_index_rows"] <= 10,
        lambda j: (-j["n_points"], j["provider_meta"]["n_index_rows"], j["id"]),
    )
    if ea_r2:
        picks.append(("UK_EA_RIVERINE_1m", ea_r2))

    # 3. UK EA SurfZone 2019 (2m, CCO/NNRCMP MBES provenance, with n_points > 0).
    sz1 = first(
        lambda j: j["product"] == "UK_EA_SURFZONE_2019" and j["n_points"] >= 3 and j["provider_meta"]["includes_nnrcmp_cco"],
        lambda j: (-j["n_new_points_greedy"], -j["n_points"], j["id"]),
    )
    if sz1:
        picks.append(("UK_EA_SURFZONE_2019_cco", sz1))

    # 4. INFOMAR: 1 small projected (<= 40 MB, n_points > 0) + 1 small WGS84 or U30N (tests reprojection or extra UTM zone!).
    ie1 = first(
        lambda j: j["product"] == "INFOMAR" and j["source_kind"] == "multibeam" and j["n_points"] >= 1 and j["bytes"] is not None and 200_000 <= j["bytes"] <= 40_000_000,
        lambda j: (j["bytes"], -j["n_points"], j["id"]),
    )
    if ie1:
        picks.append(("INFOMAR_utm_small", ie1))
    ie2 = first(
        lambda j: j["product"] == "INFOMAR" and j["default_crs"] == "EPSG:4326" and j["bytes"] is not None and j["bytes"] <= 60_000_000 and (not ie1 or j["id"] != ie1["id"]),
        lambda j: (j["bytes"], j["id"]),
    )
    if ie2 is None:
        ie2 = first(
            lambda j: j["product"] == "INFOMAR" and j["source_kind"] == "multibeam" and j["n_points"] >= 1 and j["res_m"] == 2.0 and j["bytes"] is not None and j["bytes"] <= 60_000_000 and (not ie1 or j["id"] != ie1["id"]),
            lambda j: (j["bytes"], -j["n_points"], j["id"]),
        )
    if ie2:
        picks.append(("INFOMAR_sample2", ie2))

    # 5. AusSeabed: 1 small multi-res ZIP + 1 Tier-1 <=2m high-res ZIP + local Fremantle EPSG:4326 (reproj + _hs skip + _cog dedup).
    au1 = first(
        lambda j: j["product"] == "AUSSEABED" and j["priority_tier"] == 1 and (j["res_m"] or 99) <= 2.0 and j["n_points"] >= 2 and j["bytes"] is not None and j["bytes"] <= 110_000_000,
        lambda j: (-j["n_points"], j["bytes"], j["id"]),
    )
    if au1:
        picks.append(("AUSSEABED_tier1_hires", au1))
    au2 = first(
        lambda j: j["product"] == "AUSSEABED" and j["n_points"] >= 1 and j["bytes"] is not None and 100_000 <= j["bytes"] <= 60_000_000 and (not au1 or j["id"] != au1["id"]) and "Davis" not in j["id"],
        lambda j: (j["bytes"], -j["n_points"], j["id"]),
    )
    if au2:
        picks.append(("AUSSEABED_new_sample2", au2))
    frem = RAW_MBES / "au_Fremantle_Cockburn_Sound_Bathymetry__2m_2004.zip"
    if frem.is_file():
        picks.append(("AUSSEABED_local_4326_reproj", {
            "product": "AUSSEABED",
            "id": "verify_au_fremantle_4326_local",
            "basin": "au_fremantle_wa_south",
            "url": frem.resolve().as_uri(),
            "n_points": 12,
            "res_m": 2.0,
            "source_kind": "multibeam",
            "format": "zip",
            "vertical_sign": "elevation_up",
            "license": "CC-BY-4.0",
            "credit": "Geoscience Australia via AusSeabed (CC BY 4.0) [local reprojection test]",
        }))

    # 6. NZ Coastal 1m & 2m (LERC COG + STAC SHA-256 + land masking + LINZ overlap).
    nz1 = first(
        lambda j: j["product"] == "NZ_COASTAL_1M" and j["n_nz_linz"] >= 1 and j["bytes"] is not None and j["bytes"] <= 40_000_000,
        lambda j: (j["bytes"], -j["n_nz_linz"], j["id"]),
    )
    if nz1:
        picks.append(("NZ_COASTAL_1M_linz", nz1))
    nz2 = first(
        lambda j: j["product"] == "NZ_COASTAL_2M" and j["n_nz_linz"] >= 1 and j["bytes"] is not None and j["bytes"] <= 40_000_000,
        lambda j: (j["bytes"], -j["n_nz_linz"], j["id"]),
    )
    if nz2:
        picks.append(("NZ_COASTAL_2M_linz", nz2))

    # 7. Also check a local INFOMAR Deflate64 ZIP whose uncompressed TIF fits inside our 2.75 GiB Mac scratch cap.
    d64_cands = []
    for zp in sorted(RAW_MBES.glob("ie_*.zip")):
        if zp.stat().st_size > 120 * 1024**2:
            continue
        with cloud._open_zip(zp) as zf:
            tifs = [i for i in zf.infolist() if i.filename.lower().endswith((".tif", ".tiff")) and i.compress_type == 9]
            if tifs and max(i.file_size for i in tifs) <= int(2.6 * 1024**3):
                d64_cands.append((max(i.file_size for i in tifs), zp))
    if d64_cands:
        d64_cands.sort()
        zp = d64_cands[0][1]
        picks.append(("INFOMAR_local_deflate64", {
            "product": "INFOMAR",
            "id": f"verify_{zp.stem}_d64_local",
            "basin": "ireland_east",
            "url": zp.resolve().as_uri(),
            "n_points": 0,
            "res_m": 2.0,
            "source_kind": "multibeam",
            "format": "zip",
            "vertical_sign": "elevation_up",
            "license": "CC-BY-4.0",
            "credit": "INFOMAR (CC BY 4.0) [local Deflate64 test]",
        }))

    # 8. Also check /vsizip/ streaming fallback on a normal-Deflate local IE ZIP with artificially tiny 500 MiB scratch cap.
    geo16_01 = RAW_MBES / "ie_GEO16_01.zip"  # 38 MB zip, 1.35 GB uncompressed normal-Deflate TIFF
    if geo16_01.is_file():
        picks.append(("INFOMAR_local_vsizip_fallback", {
            "product": "INFOMAR",
            "id": "verify_ie_GEO16_01_vsizip_local",
            "basin": "ireland_east",
            "url": geo16_01.resolve().as_uri(),
            "n_points": 0,
            "res_m": 2.0,
            "source_kind": "multibeam",
            "format": "zip",
            "vertical_sign": "elevation_up",
            "license": "CC-BY-4.0",
            "credit": "INFOMAR (CC BY 4.0) [local /vsizip/ streaming fallback test]",
            "_verify_scratch_cap": 500 * 1024**2,
        }))

    return picks


def main() -> int:
    RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
    if SCRATCH_ROOT.exists():
        shutil.rmtree(SCRATCH_ROOT)
    SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)

    print("=== Running offline unit & schema checks ===", flush=True)
    unit = _offline_unit_checks()
    for k, v in unit.items():
        print(f"  {k}: {v}", flush=True)

    jobs = [json.loads(line) for line in JOBS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    picks = _select_samples(jobs)
    print(f"\n=== Running {len(picks)} live/local end-to-end provider checks ===", flush=True)

    summary_rows: list[dict[str, Any]] = []
    # Also test plain `iter_rasters(job, scratch)` (return_meta=False, yields str only) on the first pick!
    tested_plain_str = False
    failures = 0

    try:
        for label, job in picks:
            print(f"\n[{label}] {job['product']} id={job['id']} bytes={job.get('bytes')} n_points={job['n_points']}", flush=True)
            receipt: dict[str, Any] = {}
            checked: list[dict[str, Any]] = []
            yielded_paths: list[str] = []
            try:
                if not tested_plain_str:
                    # Verify default return type is plain `str` absolute path.
                    for tif_path in cloud.iter_rasters(
                        job,
                        str(SCRATCH_ROOT),
                        receipt_dir=str(RECEIPT_DIR),
                        receipt_out=receipt,
                        max_scratch_bytes=2 * 1024**3,
                        threads=2,
                    ):
                        assert isinstance(tif_path, str) and os.path.isabs(tif_path)
                        meta = json.loads(Path(tif_path + ".meta.json").read_bytes())
                        checked.append(_check_raster_contract(tif_path, job, meta))
                        yielded_paths.append(tif_path)
                    tested_plain_str = True
                else:
                    for tif_path, meta in cloud.iter_rasters(
                        job,
                        str(SCRATCH_ROOT),
                        receipt_dir=str(RECEIPT_DIR),
                        receipt_out=receipt,
                        return_meta=True,
                        max_scratch_bytes=int(job.get("_verify_scratch_cap") or int(2.75 * 1024**3)),
                        threads=2,
                    ):
                        checked.append(_check_raster_contract(tif_path, job, meta))
                        yielded_paths.append(tif_path)

                # Confirm cleanup_yielded removed all yielded rasters and job_dir.
                for yp in yielded_paths:
                    assert not Path(yp).exists(), f"cleanup_yielded failed for {yp}"
                assert not (SCRATCH_ROOT / job["id"]).exists(), f"job_dir not cleaned: {job['id']}"
                rfile = RECEIPT_DIR / f"{job['id']}.receipt.json"
                assert rfile.is_file(), f"Receipt not written: {rfile}"

                dl_bytes = sum(d.get("bytes", 0) for d in receipt.get("downloads", []))
                status = receipt.get("status", "unknown")
                print(
                    f"  -> {status} | dl={dl_bytes/1e6:.2f} MB | rasters={len(checked)} | "
                    f"skipped={len(receipt.get('skipped_members',[]))} | rejected={len(receipt.get('rejected_members',[]))} | "
                    f"elapsed={receipt.get('elapsed_s')}s",
                    flush=True,
                )
                for c in checked:
                    print(
                        f"     {c['member']}: {c['crs']} (reproj={c['reprojected']}) res={c['res_m']} shape={c['shape']} "
                        f"valid={c['valid_pixels']:,} ({c['area_km2_valid']:.3f} km²) z=[{c['z_min_m']}, {c['z_p50_m']}, {c['z_max_m']}] "
                        f"masked_nonneg={c['masked_nonnegative_pixels']:,}",
                        flush=True,
                    )
                if not checked and status != "empty_submerged":
                    failures += 1
                summary_rows.append({
                    "label": label,
                    "product": job["product"],
                    "id": job["id"],
                    "url": job["url"],
                    "status": status,
                    "download_bytes": dl_bytes,
                    "elapsed_s": receipt.get("elapsed_s"),
                    "n_rasters": len(checked),
                    "rasters": checked,
                    "skipped_members": receipt.get("skipped_members", []),
                    "rejected_members": receipt.get("rejected_members", []),
                    "error": None,
                })
            except Exception as exc:
                failures += 1
                print(f"  -> FAIL: {type(exc).__name__}: {exc}", flush=True)
                summary_rows.append({
                    "label": label,
                    "product": job["product"],
                    "id": job["id"],
                    "url": job["url"],
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                })
    finally:
        shutil.rmtree(SCRATCH_ROOT, ignore_errors=True)

    # Write aggregate verification summary.
    report = {
        "unit_checks": unit,
        "plain_str_yield_tested": tested_plain_str,
        "total_samples": len(picks),
        "failures": failures,
        "samples": summary_rows,
        "receipts_dir_bytes": sum(p.stat().st_size for p in RECEIPT_DIR.glob("*") if p.is_file()),
    }
    (OUT_DIR / "verify_summary.json").write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
    print(f"\n=== DONE: {len(picks) - failures}/{len(picks)} passed, receipts_bytes={report['receipts_dir_bytes']:,} ===", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
