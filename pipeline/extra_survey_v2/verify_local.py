"""Local CPU verification and test suite for `pipeline.extra_survey_v2`.

Runs:
    1. Offline unit, security, redirect-allowlist, 401/403 non-retry, archive-safety,
       AAIGrid validation, synthetic RWS/SHOM normalization, `pipeline.cloud.sea.charts`
       compatibility, privacy (zero coordinates in meta/receipts), and `jobs.jsonl` schema tests.
    2. Live end-to-end tests on tiny official samples (1-2 RWS GeoTIFFs + 6 SHOM .7z tiles,
       ~122 MB total transferred, peak < 120 MB on disk, deleted immediately after checking).

Retains ONLY small privacy-safe JSON receipts under `data/interim/extra_survey_v2/verify_receipts/`
and `data/interim/extra_survey_v2/verify_summary.json`. Zero coordinates or raw rasters retained.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyproj
import rasterio
import requests
from rasterio.transform import from_origin
from rasterio.windows import Window

from pipeline.cloud import sea
from pipeline.extra_survey_v2 import SUPPORTED_PRODUCTS, cloud

OUT_DIR = Path("data/interim/extra_survey_v2")
RAW_DIR = Path("data/raw/extra_survey_v2")
UNIFIED_OBS = Path("data/interim/unified/observations.parquet")
RECEIPT_DIR = OUT_DIR / "verify_receipts"
SCRATCH_ROOT = OUT_DIR / "_verify_scratch"

REQUIRED_JOB_KEYS = {
    "product", "id", "basin", "url", "n_points", "n_points_exact", "n_public_points",
    "n_nz_linz", "n_v2_extra_points", "n_verified_pixel_ctr", "n_verified_pixel_near",
    "res_m", "source_kind", "format", "default_crs", "vertical_datum", "vertical_sign",
    "bytes", "area_km2", "bbox_wgs84", "license", "license_status", "core_strict_open",
    "credit", "priority_tier", "priority_label", "priority_rank", "product_priority_rank",
    "recommended_wave", "scratch_safe_15gib", "evaluation_default",
}
REQUIRED_TAGS = {
    "product", "job_id", "basin", "source_url", "source_crs", "reprojected",
    "negated_from_source", "vertical_sign", "vertical_datum", "source_kind",
    "license", "credit", "valid_pixels", "area_km2_valid",
}
REQUIRED_META_KEYS = {
    "path", "filename", "product", "job_id", "basin", "member", "source_url",
    "source_driver", "source_crs", "source_res", "crs", "crs_is_projected",
    "crs_units", "reprojected", "res_m", "shape", "dtype", "count", "nodata",
    "vertical_sign", "negated_from_source", "vertical_datum", "source_kind",
    "license", "credit", "area_km2_valid", "bytes", "sha256", "valid_pixels",
    "masked_nonnegative_pixels", "masked_below_min_pixels", "masked_land_or_oob_pixels",
}
FORBIDDEN_PRIVACY_KEYS = {"points", "bbox", "bbox_wgs84", "bounds", "bounds_wgs84", "lat", "lon"}
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,160}$")


class _FakeResponse:
    def __init__(self, status_code: int, headers: dict[str, str] | None = None, body: bytes = b"", url: str = "") -> None:
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body
        self.url = url
        self.closed = False

    def iter_content(self, chunk_size: int = 1024):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            err = requests.HTTPError(f"HTTP {self.status_code}")
            err.response = self  # type: ignore[assignment]
            raise err

    def close(self) -> None:
        self.closed = True


def _check_privacy_tree(obj: Any, path: str = "root") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k not in FORBIDDEN_PRIVACY_KEYS, f"Forbidden coordinate key {k!r} at {path}"
            _check_privacy_tree(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:50]):
            _check_privacy_tree(v, f"{path}[{i}]")


def _check_raster_contract(tif_path: str, job: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    assert isinstance(tif_path, str) and os.path.isabs(tif_path), f"Must be abs str: {tif_path!r}"
    p = Path(tif_path)
    assert p.is_file(), f"Missing yielded raster: {p}"
    sidecar = Path(str(p) + ".meta.json")
    assert sidecar.is_file(), f"Missing sidecar: {sidecar}"
    sc_data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert sc_data == meta, "Sidecar metadata disagrees with yielded meta dict"

    missing_meta = REQUIRED_META_KEYS - set(meta.keys())
    assert not missing_meta, f"Missing meta keys: {missing_meta}"
    _check_privacy_tree(meta, "meta")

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
        dx, dy = map(abs, src.res)
        assert 0.45 <= dx <= 4.05 and abs(dx - dy) <= 0.1, f"Unexpected resolution: {src.res}"
        assert src.nodata is not None and math.isnan(float(src.nodata)), f"Expected NaN nodata, got {src.nodata!r}"

        tags = src.tags()
        missing_tags = REQUIRED_TAGS - set(tags.keys())
        assert not missing_tags, f"Missing GDAL tags: {missing_tags}"
        assert tags["vertical_sign"] == "elevation_up_negative_down"
        assert tags["product"] == job["product"]
        assert tags["job_id"] == job["id"]
        assert tags["credit"] == str(job.get("credit", ""))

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
                    f"Out-of-range elevation in {p.name}: min={vals.min()}, max={vals.max()}"
                )
                valid_count += int(vals.size)
                zmin = min(zmin, float(vals.min()))
                zmax = max(zmax, float(vals.max()))
            if r0 == 0:
                m = src.read_masks(1, window=w)
                assert np.array_equal(m > 0, fin), "read_masks disagrees with finite NaN mask"

        assert valid_count > 0, f"Zero valid pixels in {p.name}"
        assert valid_count == meta["valid_pixels"], f"valid_pixels mismatch: {valid_count} vs {meta['valid_pixels']}"
        assert abs(zmin - meta["z_min_m"]) <= 1e-3
        assert abs(zmax - meta["z_max_m"]) <= 1e-3

        sea_hits = 0
        if job.get("points"):
            def _cut(win: Window) -> np.ndarray:
                z = src.read(1, window=win, boundless=True, masked=True, out_dtype="float32").filled(np.nan)
                z[(z >= 0) | (z < -11000)] = np.nan
                return z
            crops = list(sea.charts(src, job["points"], _cut))
            sea_hits = len(crops)
            for cm, cz in crops:
                assert cz.shape == (193, 193) if dx <= 1.0 else (129, 129)
                assert np.isfinite(cz[cz.shape[0] // 2, cz.shape[1] // 2])
                assert cm["coverage"] >= 0.1

        return {
            "filename": p.name,
            "member": meta["member"],
            "crs": meta["crs"],
            "source_crs": meta["source_crs"],
            "vertical_datum": meta["vertical_datum"],
            "reprojected": meta["reprojected"],
            "res_m": meta["res_m"],
            "shape": meta["shape"],
            "bytes": int(p.stat().st_size),
            "valid_pixels": valid_count,
            "area_km2_valid": meta["area_km2_valid"],
            "masked_nonnegative_pixels": meta["masked_nonnegative_pixels"],
            "masked_below_min_pixels": meta["masked_below_min_pixels"],
            "z_min_m": round(zmin, 4),
            "z_p50_m": meta["z_p50_m"],
            "z_max_m": round(zmax, 4),
            "sha256": meta["sha256"],
            "sea_charts_hits": sea_hits,
        }


def _offline_unit_checks() -> dict[str, Any]:
    res: dict[str, Any] = {}

    # 1. Blocked & non-allowlisted hosts, non-HTTPS, credentials, remote file://.
    with tempfile.TemporaryDirectory() as td:
        for bad_url in [
            "https://www.wrecksite.eu/test.tif",
            "https://uboat.net/test.7z",
            "https://seabed.admiralty.co.uk/file.tif",
            "https://data.gmwd.example/x.tif",
            "https://example.com/x.tif",
            "http://downloads.rijkswaterstaatdata.nl/bodemhoogte_1mtr/ON_oost_NAP.tif",
            "https://user:pass@downloads.rijkswaterstaatdata.nl/x.tif",
            "file://remote-host/etc/passwd",
        ]:
            try:
                list(cloud.iter_rasters({"product": "TEST", "id": "bad_host", "url": bad_url}, td))
                raise AssertionError(f"Failed to block {bad_url}")
            except PermissionError:
                pass
    res["blocked_and_non_allowlisted_urls"] = "PASS"

    # 2. Unsafe job IDs.
    with tempfile.TemporaryDirectory() as td:
        for bad_id in ["../escape", "a/b", "bad id", "", "..", ".", "x" * 161]:
            try:
                list(cloud.iter_rasters({
                    "product": "NL_RWS_BODEMHOOGTE_1M",
                    "id": bad_id,
                    "url": "https://downloads.rijkswaterstaatdata.nl/bodemhoogte_1mtr/ON_oost_NAP.tif",
                }, td))
                raise AssertionError(f"Failed to reject {bad_id!r}")
            except ValueError:
                pass
    res["unsafe_job_id"] = "PASS"

    # 3. Hop-by-hop redirect allowlist guard (must NOT follow redirect to blocked/external host).
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        calls: list[str] = []

        def _fake_redir_bad(self, url, **kwargs):
            assert kwargs.get("allow_redirects") is False
            calls.append(url)
            return _FakeResponse(302, {"Location": "https://www.wrecksite.eu/secret.tif"}, url=url)

        with patch.object(requests.Session, "get", _fake_redir_bad):
            try:
                cloud._download_file(
                    "https://downloads.rijkswaterstaatdata.nl/a.tif",
                    td_p / "a.tif",
                    td_p,
                    max_bytes=10_000,
                    max_scratch_bytes=10_000_000,
                    max_retries=2,
                    timeout=(5.0, 5.0),
                )
                raise AssertionError("Failed to block malicious redirect")
            except PermissionError:
                pass
        assert len(calls) == 1, f"Expected 1 call (no follow, no retry), got {calls}"

        # Allowed same-host redirect succeeds.
        calls.clear()
        payload = b"hello-geotiff"
        def _fake_redir_ok(self, url, **kwargs):
            calls.append(url)
            if url.endswith("/a.tif"):
                return _FakeResponse(302, {"Location": "/b.tif"}, url=url)
            return _FakeResponse(200, {"Content-Length": str(len(payload))}, body=payload, url=url)

        with patch.object(requests.Session, "get", _fake_redir_ok):
            dl = cloud._download_file(
                "https://downloads.rijkswaterstaatdata.nl/a.tif",
                td_p / "ok.tif",
                td_p,
                max_bytes=10_000,
                max_scratch_bytes=10_000_000,
                max_retries=2,
                timeout=(5.0, 5.0),
            )
            assert dl["bytes"] == len(payload) and len(calls) == 2
    res["redirect_allowlist_guard"] = "PASS"

    # 4. Zero retry on HTTP 401/403.
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        for code in (401, 403):
            calls = []
            def _fake_auth(self, url, **kwargs):
                calls.append(url)
                return _FakeResponse(code, url=url)
            with patch.object(requests.Session, "get", _fake_auth):
                try:
                    cloud._download_file(
                        "https://services.data.shom.fr/INSPIRE/test.7z",
                        td_p / f"c{code}.7z",
                        td_p,
                        max_bytes=10_000,
                        max_scratch_bytes=10_000_000,
                        max_retries=3,
                        timeout=(5.0, 5.0),
                    )
                    raise AssertionError(f"Failed to raise PermissionError on HTTP {code}")
                except PermissionError:
                    pass
            assert len(calls) == 1, f"HTTP {code} retried: {len(calls)} calls"
    res["no_retry_401_403"] = "PASS"

    # 5. Scratch budget guard.
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        (td_p / "tiny.bin").write_bytes(b"0" * 1024)
        try:
            cloud._check_space(td_p, 10_000, max_scratch_bytes=500, label="test")
            raise AssertionError("Scratch budget guard did not fire")
        except OSError:
            pass
    res["scratch_budget_guard"] = "PASS"

    # 6. SHOM member filters, CRS tokens, year-pair guard, traversal/symlink/wildcard rejection.
    mk = lambda p, sym=False: cloud.ArchiveMember(p, 7_000_000, False, sym)
    assert cloud._is_shom_1m_asc(mk("0605_7100/x/MNT1m/NHDF-MAR_FRA_0607_7096_MNT_2016-2018_L93_RGF93_IGN69.asc"))
    assert cloud._is_shom_1m_asc(mk("0195_6875/x/MNT1m/LITTO3D_FRA_0197_6873_MNT1M_20231011_LAMB93_RGF93_IGN69.asc"))
    assert cloud._is_shom_1m_asc(mk("0755_6255/x/MNT/LITTO3D_FRA_0755_6255_MNT_20130802_LAMB93_RGF93_IGN69.asc"))
    assert not cloud._is_shom_1m_asc(mk("0195_6875/x/MNT5m/LITTO3D_FRA_0197_6873_MNT5M_20231011.asc"))
    assert not cloud._is_shom_1m_asc(mk("0755_6255/x/MNT/LITTO3D_FRA_0755_6255_MNT5_20130802.asc"))
    assert not cloud._is_shom_1m_asc(mk("0740_6255/x/MNS/L3D-BATHY_FRA_0744_6251_MNS_20121217.asc"))
    assert not cloud._is_shom_1m_asc(mk("foo_5m.asc"))
    assert not cloud._is_shom_1m_asc(mk("foo_mnt5.asc"))
    assert not cloud._is_shom_1m_asc(mk("x/Masque_Distance/foo_DST.asc"))
    assert not cloud._is_shom_1m_asc(mk("x/Semis_points_Sol/foo_PTS.xyz"))

    assert cloud._parse_shom_crs("a_L93_RGF93_b.asc", None) == "EPSG:2154"
    assert cloud._parse_shom_crs("a_RGF93_V2B_LAMB93_b.asc", None) == "EPSG:2154"
    assert cloud._parse_shom_crs("a_UTM20N_WGS84_b.asc", None) == "EPSG:32620"
    assert cloud._parse_shom_crs("a_UTM20N_RGAF09_b.asc", None) == "EPSG:5490"
    assert cloud._parse_shom_crs("a_UTM05S_RGPF_b.asc", None) == "EPSG:3296"
    assert cloud._parse_shom_crs("a_UTM06S_RGPF_b.asc", None) == "EPSG:3297"
    assert cloud._parse_shom_crs("a_UTM37S_WGS84_b.asc", None) == "EPSG:32737"

    # Point inside 0197_6873 (Lambert-93: x=197500, y=6872500).
    tr = pyproj.Transformer.from_crs(2154, 4326, always_xy=True)
    lon, lat = tr.transform(197_500.0, 6_872_500.0)
    rcpt = {"skipped_members": [], "rejected_members": []}
    mems = [
        mk("LITTO3D_2018_2021_0197_6873_MNT_LAMB93_RGF93_IGN69.asc"),  # year pair before tile!
        mk("LITTO3D_FRA_0999_6200_MNT_LAMB93_RGF93_IGN69.asc"),       # faraway
        mk("../escape_0197_6873_MNT.asc"),                             # traversal
        mk("bad*_0197_6873_MNT.asc"),                                  # wildcard
        mk("sym_0197_6873_MNT.asc", sym=True),                         # symlink
        mk("MNT5m/LITTO3D_FRA_0197_6873_MNT5.asc"),                    # 5m excluded
        mk("Readme_[2024].pdf"),                                       # non-asc ignored cleanly
    ]
    sel = cloud._select_shom_members(mems, {"default_crs": "EPSG:2154"}, [("T:1", lon, lat)], rcpt)
    assert [m.path for m in sel] == ["LITTO3D_2018_2021_0197_6873_MNT_LAMB93_RGF93_IGN69.asc"]
    assert len(rcpt["skipped_members"]) == 1
    assert len(rcpt["rejected_members"]) == 3
    res["shom_member_filters_and_crs"] = "PASS"

    # 7. AAIGrid strict validator.
    with tempfile.TemporaryDirectory() as td:
        p_ok = Path(td) / "ok.asc"
        p_ok.write_text("ncols 2\nnrows 2\nxllcenter 100.0\nyllcenter 200.0\ncellsize 1.0\nnodata_value -99999\n-1.5 0.0\n-99999 -3.25\n")
        hdr, arr = cloud._parse_aaigrid_strict(p_ok)
        assert hdr is not None and hdr["xll"] == 99.5 and hdr["yll"] == 199.5 and arr.shape == (2, 2)
        p_bad = Path(td) / "bad.asc"
        p_bad.write_text("ncols 2\nnrows 2\nxllcorner 0\nyllcorner 0\ncellsize 1\n-1.0\n-2.0 -3.0\n")
        assert cloud._parse_aaigrid_strict(p_bad)[0] is None
        p_5m = Path(td) / "c5.asc"
        p_5m.write_text("ncols 2\nnrows 2\nxllcorner 0\nyllcorner 0\ncellsize 5\n-1 -2\n-3 -4\n")
        assert cloud._parse_aaigrid_strict(p_5m) == (None, "resolution_out_of_range_5.0m")
    res["aaigrid_validator"] = "PASS"

    # 8. Synthetic RWS GeoTIFF: exact `sea.external` / `sea.charts` contract, checksum, cleanup, prepare_job.
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        tif = td_p / "syn_rws.tif"
        scratch = td_p / "scratch"
        rdir = td_p / "receipts"
        data = np.full((300, 300), -3.4028235e38, dtype=np.float32)
        data[50:250, 50:250] = -12.34
        data[50, 50] = 2.5       # land -> masked_nonnegative
        data[50, 51] = 0.0       # zero -> masked_nonnegative
        data[50, 52] = -12000.0  # below min -> masked_below_min
        tf = from_origin(100_000.0, 450_000.0, 1.0, 1.0)
        with rasterio.open(
            tif, "w", driver="GTiff", width=300, height=300, count=1, dtype="float32",
            crs="EPSG:28992", transform=tf, nodata=-3.4028235e38, tiled=True,
            blockxsize=256, blockysize=256, compress="deflate",
        ) as dst:
            dst.write(data, 1)
        sha_ok = hashlib.sha256(tif.read_bytes()).hexdigest()
        tr_rd = pyproj.Transformer.from_crs(28992, 4326, always_xy=True)
        plon, plat = tr_rd.transform(100_150.5, 449_849.5)
        job = {
            "product": "NL_RWS_BODEMHOOGTE_1M",
            "id": "syn_rws_test",
            "basin": "nl_test",
            "url": tif.as_uri(),
            "sha256": sha_ok,
            "source_kind": "multibeam",
            "vertical_datum": "NAP",
            "license": "CC0-1.0",
            "credit": "Synthetic test credit",
            "points": [["TEST:1", plon, plat]],
        }
        rcpt: dict[str, Any] = {}
        yielded_paths: list[Path] = []
        for out_p, meta in cloud.iter_rasters(
            job, str(scratch), receipt_dir=str(rdir), receipt_out=rcpt,
            return_meta=True, threads=1, timeout=(12.0, 65.0), max_retries=2,
        ):
            chk = _check_raster_contract(out_p, job, meta)
            assert chk["sea_charts_hits"] == 1
            assert meta["masked_nonnegative_pixels"] == 2
            assert meta["masked_below_min_pixels"] == 1
            yielded_paths.append(Path(out_p))
        assert len(yielded_paths) == 1
        assert not yielded_paths[0].exists(), "cleanup_yielded failed"
        assert not (scratch / "syn_rws_test").exists(), "job_dir not cleaned"
        assert rcpt["status"] == "ok" and rcpt["downloads"][0]["sha256_verified"] is True
        _check_privacy_tree(rcpt, "receipt")
        assert (rdir / "syn_rws_test.receipt.json").is_file()

        # Plain return_meta=False yields str.
        plain = list(cloud.iter_rasters(job, str(scratch)))
        assert len(plain) == 1 and isinstance(plain[0], str)

        # prepare_job keeps files alive until context exit.
        with cloud.prepare_job(job, str(scratch)) as (items, prcpt):
            assert len(items) == 1 and Path(items[0][0]).is_file() and prcpt["status"] == "ok"
        assert not (scratch / "syn_rws_test").exists()

        # Checksum mismatch raises ValueError.
        bad_job = dict(job, sha256="0" * 64)
        try:
            list(cloud.iter_rasters(bad_job, str(scratch)))
            raise AssertionError("SHA-256 mismatch not rejected")
        except ValueError:
            pass
    res["synthetic_rws_and_sea_compat"] = "PASS"

    # 9. Synthetic SHOM .7z (via bsdtar -a -cf) selective extraction, mosaic, MD5 check.
    backend = cloud._detect_7z_backend()
    if backend == "bsdtar":
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            stage = td_p / "stage"
            d1 = stage / "0195_6875/t1/MNT1m"
            d2 = stage / "0195_6875/t2/MNT1m"
            d5 = stage / "0195_6875/t1/MNT5m"
            d1.mkdir(parents=True); d2.mkdir(parents=True); d5.mkdir(parents=True)
            # Two 250x250 adjacent tiles sharing 1 m lattice.
            row_sub = " ".join(["-7.5"] * 250)
            row_mix = " ".join(["1.2"] * 10 + ["-7.5"] * 240)
            body1 = "\n".join([row_mix] + [row_sub] * 249) + "\n"
            body2 = "\n".join([row_sub] * 250) + "\n"
            (d1 / "LITTO3D_FRA_0197_6873_MNT_LAMB93_RGF93_IGN69.asc").write_text(
                f"ncols 250\nnrows 250\nxllcorner 197000\nyllcorner 6872000\ncellsize 1\nnodata_value -99999\n{body1}"
            )
            (d2 / "LITTO3D_FRA_0197_6874_MNT_LAMB93_RGF93_IGN69.asc").write_text(
                f"ncols 250\nnrows 250\nxllcorner 197000\nyllcorner 6872250\ncellsize 1\nnodata_value -99999\n{body2}"
            )
            (d5 / "LITTO3D_FRA_0197_6873_MNT5_LAMB93_RGF93_IGN69.asc").write_text(
                "ncols 2\nnrows 2\nxllcorner 197000\nyllcorner 6872000\ncellsize 5\n-1 -2\n-3 -4\n"
            )
            arch = td_p / "syn.7z"
            proc = subprocess.run(
                ["bsdtar", "-cf", str(arch), "--format=7zip", "-C", str(stage), "0195_6875"],
                capture_output=True, text=True,
            )
            if proc.returncode == 0 and arch.is_file():
                md5_ok = hashlib.md5(arch.read_bytes()).hexdigest()
                tr_l93 = pyproj.Transformer.from_crs(2154, 4326, always_xy=True)
                slon, slat = tr_l93.transform(197_125.0, 6_872_125.0)
                sjob = {
                    "product": "FR_SHOM_LITTO3D_1M",
                    "id": "syn_shom_test",
                    "basin": "fr_test",
                    "url": arch.as_uri(),
                    "checksum": f"md5:{md5_ok}",
                    "default_crs": "EPSG:2154",
                    "vertical_datum": "NGF-IGN69",
                    "source_kind": "multibeam_lidar",
                    "license": "Etalab-2.0",
                    "credit": "Synthetic SHOM",
                    "points": [["SHOM:1", slon, slat]],
                }
                srcpt: dict[str, Any] = {}
                outs = []
                for op, om in cloud.iter_rasters(sjob, str(td_p / "scr"), return_meta=True, receipt_out=srcpt):
                    outs.append(_check_raster_contract(op, sjob, om))
                    assert om["n_source_tiles"] == 2
                    assert om["masked_nonnegative_pixels"] == 10
                    assert om["shape"] == [500, 250]
                assert len(outs) == 1 and outs[0]["sea_charts_hits"] == 1
                assert srcpt["downloads"][0]["md5_verified"] is True
                _check_privacy_tree(srcpt, "shom_receipt")
                res["synthetic_shom_7z_and_mosaic"] = "PASS"
            else:
                res["synthetic_shom_7z_and_mosaic"] = "SKIP_BSDTAR_WRITE"
    else:
        res["synthetic_shom_7z_and_mosaic"] = f"SKIP_BACKEND_{backend}"

    # 10. `jobs.jsonl` schema, per-product partitions, SHA-256, and privacy.
    summary = json.loads((OUT_DIR / "index_summary.json").read_text(encoding="utf-8"))
    for fname, info in summary["outputs"].items():
        fp = OUT_DIR / fname
        assert fp.is_file(), f"Missing output {fp}"
        got_sha = hashlib.sha256(fp.read_bytes()).hexdigest()
        assert got_sha == info["sha256"], f"SHA mismatch on {fname}"

    comb = [json.loads(ln) for ln in (OUT_DIR / "jobs.jsonl").read_text(encoding="utf-8").splitlines()]
    rws = [json.loads(ln) for ln in (OUT_DIR / "jobs_nl_rws_bodemhoogte_1m.jsonl").read_text(encoding="utf-8").splitlines()]
    shom = [json.loads(ln) for ln in (OUT_DIR / "jobs_fr_shom_litto3d_1m.jsonl").read_text(encoding="utf-8").splitlines()]
    excl = [json.loads(ln) for ln in (OUT_DIR / "excluded_jobs.jsonl").read_text(encoding="utf-8").splitlines()]

    assert len(comb) == len(rws) + len(shom) == summary["outputs"]["jobs.jsonl"]["rows"]
    assert {r["id"] for r in comb} == ({r["id"] for r in rws} | {r["id"] for r in shom})
    assert len({r["id"] for r in comb}) == len(comb)
    assert len({r["url"] for r in comb}) == len(comb)
    assert all(r["product"] == "NL_RWS_BODEMHOOGTE_1M" for r in rws)
    assert all(r["product"] == "FR_SHOM_LITTO3D_1M" for r in shom)
    assert [r["priority_rank"] for r in comb] == list(range(1, len(comb) + 1))
    assert [r["product_priority_rank"] for r in rws] == list(range(1, len(rws) + 1))
    assert [r["product_priority_rank"] for r in shom] == list(range(1, len(shom) + 1))

    for row in comb:
        missing = REQUIRED_JOB_KEYS - set(row.keys())
        assert not missing, f"Job {row.get('id')} missing {missing}"
        assert row["product"] in SUPPORTED_PRODUCTS
        assert SAFE_ID_RE.match(row["id"])
        assert "points" not in row, f"Individual wreck points must not be embedded in jobs.jsonl: {row['id']}"
        cloud._check_url_allowed(row["url"])
        assert 0.45 <= float(row["res_m"]) <= 4.05
        assert row["scratch_safe_15gib"] is True
        assert row["evaluation_default"] is False
        w, s, e, n = row["bbox_wgs84"]
        assert -180.0 <= w <= e <= 180.0 and -90.0 <= s <= n <= 90.0
    assert all("exclusion_reason" in e and "points" not in e for e in excl)
    assert summary["overlap_with_survey_v2"]["rws_verified_ctr_rids_in_survey_v2"] == 0
    assert summary["overlap_with_survey_v2"]["shom_verified_ctr_rids_in_survey_v2"] == 0
    res["jobs_jsonl_schema"] = {
        "status": "PASS",
        "combined": len(comb),
        "rws": len(rws),
        "shom": len(shom),
        "excluded": len(excl),
    }
    res["archive_backend_local"] = backend
    return res


def _live_sample_checks() -> dict[str, Any]:
    RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
    if SCRATCH_ROOT.exists():
        shutil.rmtree(SCRATCH_ROOT)
    SCRATCH_ROOT.mkdir(parents=True)

    comb = {
        j["id"]: j
        for j in (json.loads(ln) for ln in (OUT_DIR / "jobs.jsonl").read_text(encoding="utf-8").splitlines())
    }
    obs = pd.read_parquet(UNIFIED_OBS, columns=["rid", "lon", "lat", "record_kind", "has_exact_coords"])
    obs = obs[obs["lat"].notna() & obs["lon"].notna() & (obs["record_kind"] == "wreck_site") & (obs["has_exact_coords"] == True)]  # noqa: E712

    def _attach_points(job: dict[str, Any]) -> dict[str, Any]:
        j = dict(job)
        w, s, e, n = j["bbox_wgs84"]
        sub = obs[obs["lat"].between(s - 0.001, n + 0.001) & obs["lon"].between(w - 0.001, e + 0.001)]
        j["points"] = [[r.rid, float(r.lon), float(r.lat)] for r in sub.itertuples()]
        return j

    # Tiny official samples spanning every layout/CRS variant (~122 MB total, deleted right after each case).
    cases = [
        ("SHOM_NHDF_maritime_1p8MB", "fr_shom_1m_nhdf1618_0605_7100", True, False),
        ("SHOM_BZH_landsea_2p9MB", "fr_shom_1m_bzh1821_0195_6875", True, False),
        ("SHOM_MART_utm20n_1p8MB", "fr_shom_1m_mart16_0700_1610", True, False),
        ("SHOM_EPARSES_utms_2p0MB", "fr_shom_1m_eparses12_0255_8110", True, False),
        ("SHOM_PACA_med_3p9MB", "fr_shom_1m_paca15_1020_6275", True, False),
        ("SHOM_FINISTR_legacy_6p2MB", "fr_shom_1m_finistr14_0170_6755", True, False),
        ("RWS_ON_oost_bg_25MB", "nl_rws_1m_ON_oost_NAP", False, True),
        ("RWS_WNN_n_hit_79MB", "nl_rws_1m_WNN_n_NAP", True, False),
    ]
    results: dict[str, Any] = {}
    total_dl_bytes = 0
    try:
        for label, jid, with_pts, plain_mode in cases:
            base = comb[jid]
            job = _attach_points(base) if with_pts else dict(base)
            rcpt: dict[str, Any] = {}
            rasters: list[dict[str, Any]] = []
            yielded_files: list[str] = []
            if plain_mode:
                for tif_p in cloud.iter_rasters(
                    job, str(SCRATCH_ROOT), receipt_dir=str(RECEIPT_DIR), receipt_out=rcpt,
                    return_meta=False, threads=2, timeout=(15.0, 120.0), max_retries=2,
                ):
                    assert isinstance(tif_p, str) and os.path.isabs(tif_p) and Path(tif_p).is_file()
                    sc = json.loads(Path(tif_p + ".meta.json").read_text(encoding="utf-8"))
                    rasters.append(_check_raster_contract(tif_p, job, sc))
                    yielded_files.append(tif_p)
            else:
                for tif_p, meta in cloud.iter_rasters(
                    job, str(SCRATCH_ROOT), receipt_dir=str(RECEIPT_DIR), receipt_out=rcpt,
                    return_meta=True, threads=2, timeout=(15.0, 120.0), max_retries=2,
                ):
                    rasters.append(_check_raster_contract(tif_p, job, meta))
                    yielded_files.append(tif_p)

            for yf in yielded_files:
                assert not Path(yf).exists(), f"Failed to delete {yf}"
            assert not (SCRATCH_ROOT / jid).exists(), f"Failed to delete scratch/{jid}"
            _check_privacy_tree(rcpt, f"live_receipt:{label}")

            dl_b = sum(int(d.get("bytes", 0)) for d in rcpt.get("downloads", []))
            total_dl_bytes += dl_b
            results[label] = {
                "job_id": jid,
                "product": base["product"],
                "status": rcpt["status"],
                "download_bytes": dl_b,
                "download_mb": round(dl_b / 1e6, 2),
                "md5_verified": all(d.get("md5_verified") for d in rcpt.get("downloads", [])) if base.get("md5") else None,
                "n_points_passed": len(job.get("points", [])),
                "n_rasters": len(rasters),
                "total_sea_charts_hits": sum(r["sea_charts_hits"] for r in rasters),
                "n_verified_pixel_ctr_expected": base["n_verified_pixel_ctr"],
                "elapsed_s": rcpt["elapsed_s"],
                "skipped_members": len(rcpt.get("skipped_members", [])),
                "rejected_members": len(rcpt.get("rejected_members", [])),
                "rasters": [
                    {
                        "member": r["member"],
                        "crs": r["crs"],
                        "vdatum": r["vertical_datum"],
                        "res_m": r["res_m"],
                        "shape": r["shape"],
                        "valid_pixels": r["valid_pixels"],
                        "masked_nonneg": r["masked_nonnegative_pixels"],
                        "z_min_m": r["z_min_m"],
                        "z_p50_m": r["z_p50_m"],
                        "z_max_m": r["z_max_m"],
                        "sea_charts_hits": r["sea_charts_hits"],
                    }
                    for r in rasters[:10]
                ],
            }
            print(
                f"  [LIVE] {label:28s} status={rcpt['status']} dl={dl_b/1e6:5.1f}MB "
                f"rasters={len(rasters)} sea_hits={results[label]['total_sea_charts_hits']} "
                f"exp_ctr={base['n_verified_pixel_ctr']} t={rcpt['elapsed_s']:.1f}s",
                flush=True,
            )
    finally:
        shutil.rmtree(SCRATCH_ROOT, ignore_errors=True)

    return {"total_downloaded_mb_transient": round(total_dl_bytes / 1e6, 2), "retained_raw_mb": 0.0, "cases": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline-only", action="store_true")
    args = parser.parse_args()

    print("Running offline unit & schema checks...", flush=True)
    offline = _offline_unit_checks()
    print(f"Offline checks PASSED ({len(offline)} suites).", flush=True)

    live: dict[str, Any] = {"skipped": True}
    if not args.offline_only:
        print("Running live end-to-end sample checks (~122 MB transient, 0 MB retained)...", flush=True)
        live = _live_sample_checks()

    summary = {
        "schema": "wreck_atlas.extra_survey_v2.verify_summary.v1",
        "generated_utc": datetime.now(tz=timezone.utc).isoformat(),
        "offline": offline,
        "live": live,
    }
    _check_privacy_tree(summary, "verify_summary")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "verify_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {OUT_DIR / 'verify_summary.json'}")


if __name__ == "__main__":
    main()
