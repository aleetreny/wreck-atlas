"""Build prioritized, overlap-aware, per-product optional survey job indices (GOAL_SPEC_V2 §1.3.7).

Reads ONLY pre-fetched metadata under `data/raw/extra_survey_v2/` plus read-only public/unified
catalogs (`data/interim/unified/observations.parquet`, `data/interim/linked.parquet`,
`data/interim/public_points.parquet`, `data/interim/survey_v2/jobs.jsonl`). Makes ZERO network
calls, NEVER reads `data/restricted/`, and NEVER emits individual wreck coordinates.

Verified accessible high-resolution (1.0 m) products emitted:
    - `NL_RWS_BODEMHOOGTE_1M`: Netherlands Rijkswaterstaat 1 m multibeam (CC0 1.0, EPSG:28992).
    - `FR_SHOM_LITTO3D_1M`: France SHOM/IGN Litto3D® 1 m prepackages (Etalab-2.0 / INSPIRE open).

Outputs (under `data/interim/extra_survey_v2/` by default):
    - `jobs.jsonl`                          Combined prioritized manifest (RWS + SHOM).
    - `jobs_nl_rws_bodemhoogte_1m.jsonl`    Per-product manifest for `NL_RWS_BODEMHOOGTE_1M`.
    - `jobs_fr_shom_litto3d_1m.jsonl`       Per-product manifest for `FR_SHOM_LITTO3D_1M`.
    - `excluded_jobs.jsonl`                 Excluded/oversize/coarse/empty/deferred units.
    - `index_summary.json`                  Aggregate metrics, yield curves, Modal estimates, SHA-256s.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import shapely
from shapely.geometry import box, shape

from pipeline.extra_survey_v2.cloud import DEFAULT_MAX_7Z_BYTES, DEFAULT_MAX_TIF_BYTES, _check_url_allowed

RAW_DIR = Path("data/raw/extra_survey_v2")
OUT_DIR = Path("data/interim/extra_survey_v2")
UNIFIED_OBS = Path("data/interim/unified/observations.parquet")
LINKED_PARQUET = Path("data/interim/linked.parquet")
PUBLIC_POINTS = Path("data/interim/public_points.parquet")
SURVEY_V2_JOBS = Path("data/interim/survey_v2/jobs.jsonl")

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,160}$")
SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9._-]+")

# Effective byte cap matches `pipeline.extra_survey_v2.cloud.iter_rasters` at 13 GiB scratch.
MAX_SCRATCH_BYTES = 13 * 1024**3
EFFECTIVE_7Z_CAP = min(int(MAX_SCRATCH_BYTES * 0.48), DEFAULT_MAX_7Z_BYTES)  # 6 GiB = 6,442,450,944
EFFECTIVE_TIF_CAP = min(int(MAX_SCRATCH_BYTES * 0.55), DEFAULT_MAX_TIF_BYTES)

CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
ETALAB2_URL = "https://www.etalab.gouv.fr/wp-content/uploads/2017/04/ETALAB-Licence-Ouverte-v2.0.pdf"
SHOM_PREPKG_BASE = "https://services.data.shom.fr/INSPIRE/telechargement/prepackageGroup"
RWS_CREDIT = "Rijkswaterstaat (Bathymetrie Nederland - vaargeulen 1 mtr., bodemhoogte_1mtr), CC0 1.0 Universal."
SHOM_CREDIT_LOV2 = (
    "Contient des informations publiques du Shom / IGN (Litto3D®), "
    "mises à disposition selon les termes de la Licence Ouverte / Open Licence v2.0 (Etalab)."
)
SHOM_CREDIT_INSPIRE = (
    "Shom INSPIRE elevation prepackage (Fees=none, AccessConstraints=none); "
    "verify embedded ISO-19139 XML licence tag on first extraction."
)

# Modal `survey` profile in `pipeline/cloud/runner.py`: CPU 8 vCPU, 32 GiB RAM, region="us-east".
MODAL_US_EAST_MULT = 1.75
MODAL_SURVEY_RATE_USD_PER_S = MODAL_US_EAST_MULT * (0.0000131 * 8 + 0.00000222 * 32)  # 0.00030772 $/s
MODAL_TRAFFIC_BUFFER_USD = 0.60


@dataclass(frozen=True)
class ShomGroupSpec:
    default_crs: str  # "UTM_AUTO_S" computes WGS84 UTM South zone from tile centroid.
    vertical_datum: str
    basin: str
    year: int
    year_end: int
    source_kind: str
    maritime_only: bool
    lov2_confirmed: bool
    sensor_note: str
    status: str = "active_1m"  # or "coarse_5m_mns_only", "superseded", "coarse_5m_mnt"


SHOM_GROUPS: dict[str, ShomGroupSpec] = {
    "L3D_MAR_NHDF_2016_2018_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_manche_nhdf", 2016, 2018, "multibeam_lidar", True, True,
        "Litto3D partie maritime (airborne bathy LiDAR + hydrographic soundings).",
    ),
    "L3D_MAR_CORSE_2017_2018_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN78 (Corse)", "fr_corse", 2017, 2018, "multibeam_lidar", True, True,
        "Litto3D partie maritime (airborne bathy LiDAR + soundings).",
    ),
    "L3D_MAR_LR_2014_2015_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_med_occitanie", 2014, 2015, "multibeam_lidar", True, True,
        "Litto3D partie maritime (airborne bathy LiDAR + soundings).",
    ),
    "LITTO3D_BZH_2018_2021_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_bretagne", 2018, 2021, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + soundings); cloud.py masks z >= 0.",
    ),
    "LITTO3D_FINISTR_2014_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_bretagne_finistere", 2014, 2014, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + soundings); cloud.py masks z >= 0.",
    ),
    "LITTO3D_NAQ_2020_2022_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_nouvelle_aquitaine", 2020, 2022, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + MBES/soundings); cloud.py masks z >= 0.",
    ),
    "LITTO3D_PACA_2015_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_med_paca", 2015, 2015, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + soundings); cloud.py masks z >= 0.",
    ),
    "LITTO3D_LR_2009_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_med_occitanie", 2009, 2009, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + soundings); cloud.py masks z >= 0.",
    ),
    "L3D_LIDAR_ROCHES_DOUVRES_BARNOUIC_2022_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_manche_bretagne", 2022, 2022, "topobathy_lidar", True, True,
        "Airborne bathymetric LiDAR; confirmed Etalab-2.0 via data.gouv.fr and archive XML.",
    ),
    "L3D_LIDAR_RANCE_2019_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_manche_rance", 2019, 2019, "topobathy_lidar", True, False,
        "Airborne bathymetric LiDAR; INSPIRE download open (Fees=none), XML licence pending check.",
    ),
    "LITTO3D_GUAD_2016_PACK_DL": ShomGroupSpec(
        "EPSG:5490", "GUAD88 (Guadeloupe)", "fr_outremer_antilles", 2016, 2016, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + soundings); cloud.py masks z >= 0.",
    ),
    "LITTO3D_MART_2016_PACK_DL": ShomGroupSpec(
        "EPSG:32620", "MART87 (Martinique)", "fr_outremer_antilles", 2016, 2016, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + soundings); live archive uses UTM20N_WGS84_MART87.",
    ),
    "LITTO3D_STBARTHELEMY_2019_PACK_DL": ShomGroupSpec(
        "EPSG:5490", "GUAD88SB (Saint-Barthelemy)", "fr_outremer_antilles", 2019, 2019, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea; cloud.py masks z >= 0.",
    ),
    "LITTO3D_STMARTIN_2019_PACK_DL": ShomGroupSpec(
        "EPSG:5490", "GUAD88SM (Saint-Martin)", "fr_outremer_antilles", 2019, 2019, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea; cloud.py masks z >= 0.",
    ),
    "LITTO3D_REUNION_2016_PACK_DL": ShomGroupSpec(
        "EPSG:2975", "REUN89 (La Reunion)", "fr_outremer_indian", 2016, 2016, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + soundings); cloud.py masks z >= 0.",
    ),
    "LITTO3D_MAYOT_2012_PACK_DL": ShomGroupSpec(
        "EPSG:4471", "MAYO53 (Mayotte)", "fr_outremer_indian", 2012, 2012, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + soundings); cloud.py masks z >= 0.",
    ),
    "LITTO3D_EPARSES_2012_PACK_DL": ShomGroupSpec(
        "UTM_AUTO_S", "ZH (Zero Hydrographique)", "fr_outremer_indian", 2012, 2012, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (multi-zone UTM South); cloud.py reads exact CRS/vdatum from filename.",
    ),
    "LITTO3D_SPM_2023_PACK_DL": ShomGroupSpec(
        "EPSG:4467", "DANG06 (Saint-Pierre-et-Miquelon)", "fr_outremer_spm", 2023, 2023, "multibeam_lidar", False, True,
        "Litto3D continuous land-sea (LiDAR + bathy); cloud.py masks z >= 0.",
    ),
    "L3D_LIDAR_POLYNESIE_BOR_2015_PACK_DL": ShomGroupSpec(
        "EPSG:3296", "ZRS (Zero de reference local)", "fr_outremer_polynesie", 2015, 2015, "topobathy_lidar", True, False,
        "Airborne bathymetric LiDAR (Bora Bora, UTM 5S); XML licence pending check.",
    ),
    "L3D_LIDAR_POLYNESIE_MOO_2015_PACK_DL": ShomGroupSpec(
        "EPSG:3297", "ZRS (Zero de reference local)", "fr_outremer_polynesie", 2015, 2015, "topobathy_lidar", True, False,
        "Airborne bathymetric LiDAR (Moorea, UTM 6S); XML licence pending check.",
    ),
    "L3D_LIDAR_POLYNESIE_TAHITI_2015_PACK_DL": ShomGroupSpec(
        "EPSG:3297", "ZRS (Zero de reference local)", "fr_outremer_polynesie", 2015, 2015, "topobathy_lidar", True, False,
        "Airborne bathymetric LiDAR (Tahiti, UTM 6S); XML licence pending check.",
    ),
    "L3D_LIDAR_POLYNESIE_TAHARUU_2015_PACK_DL": ShomGroupSpec(
        "EPSG:3297", "ZRS (Zero de reference local)", "fr_outremer_polynesie", 2015, 2015, "topobathy_lidar", True, False,
        "Airborne bathymetric LiDAR (Taharuu, UTM 6S); 0 exact-wreck hits.",
    ),
    # Verified non-1m / superseded SHOM groups:
    "L3D_MAR_LR_2011_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_med_occitanie", 2011, 2011, "multibeam_lidar", True, True,
        "Verified live (0740_6255.7z): contains only 5 m MNS (201x201), no 1 m MNT.",
        status="coarse_5m_mns_only",
    ),
    "L3D_MAR_PNMI_2012_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_bretagne_finistere", 2012, 2012, "multibeam_lidar", True, True,
        "Verified live (0105_6835.7z): contains only 5 m MNS (201x201); 42/42 tiles covered by FINISTR_2014.",
        status="coarse_5m_mns_only",
    ),
    "L3D_MAR_MORBIHAN_2015_PACK_DL": ShomGroupSpec(
        "EPSG:2154", "NGF-IGN69", "fr_bretagne", 2015, 2015, "multibeam_lidar", True, True,
        "16/16 prepackage tiles are 100% superseded by newer LITTO3D_BZH_2018_2021_PACK_DL.",
        status="superseded",
    ),
}

SHOM_SHORT_PREFIX = {
    "L3D_MAR_NHDF_2016_2018_PACK_DL": "nhdf1618",
    "L3D_MAR_CORSE_2017_2018_PACK_DL": "corse1718",
    "L3D_MAR_LR_2014_2015_PACK_DL": "lr1415",
    "LITTO3D_BZH_2018_2021_PACK_DL": "bzh1821",
    "LITTO3D_FINISTR_2014_PACK_DL": "finistr14",
    "LITTO3D_NAQ_2020_2022_PACK_DL": "naq2022",
    "LITTO3D_PACA_2015_PACK_DL": "paca15",
    "LITTO3D_LR_2009_PACK_DL": "lr09",
    "L3D_LIDAR_ROCHES_DOUVRES_BARNOUIC_2022_PACK_DL": "rdb22",
    "L3D_LIDAR_RANCE_2019_PACK_DL": "rance19",
    "LITTO3D_GUAD_2016_PACK_DL": "guad16",
    "LITTO3D_MART_2016_PACK_DL": "mart16",
    "LITTO3D_STBARTHELEMY_2019_PACK_DL": "stbarth19",
    "LITTO3D_STMARTIN_2019_PACK_DL": "stmartin19",
    "LITTO3D_REUNION_2016_PACK_DL": "reunion16",
    "LITTO3D_MAYOT_2012_PACK_DL": "mayot12",
    "LITTO3D_EPARSES_2012_PACK_DL": "eparses12",
    "LITTO3D_SPM_2023_PACK_DL": "spm23",
    "L3D_LIDAR_POLYNESIE_BOR_2015_PACK_DL": "poly_bor15",
    "L3D_LIDAR_POLYNESIE_MOO_2015_PACK_DL": "poly_moo15",
    "L3D_LIDAR_POLYNESIE_TAHITI_2015_PACK_DL": "poly_tahiti15",
    "L3D_LIDAR_POLYNESIE_TAHARUU_2015_PACK_DL": "poly_taharuu15",
    "L3D_MAR_LR_2011_PACK_DL": "lr11",
    "L3D_MAR_PNMI_2012_PACK_DL": "pnmi12",
    "L3D_MAR_MORBIHAN_2015_PACK_DL": "morbihan15",
}


def _safe_id(text: str, max_len: int = 120) -> str:
    s = SAFE_TOKEN_RE.sub("_", text).strip("_.-")
    return s[:max_len] or "unit"


def _norm_lon(lon: float) -> float:
    return ((float(lon) + 180.0) % 360.0) - 180.0


def _geom_area_km2_wgs84(geom: shapely.Geometry) -> float:
    if geom is None or geom.is_empty:
        return 0.0
    c = geom.centroid
    lat_r = math.radians(max(-85.0, min(85.0, float(c.y))))
    return float(geom.area) * (111.320 * math.cos(lat_r)) * 110.574


def _utm_south_epsg(lon: float) -> str:
    zone = max(1, min(60, int(math.floor((_norm_lon(lon) + 180.0) / 6.0)) + 1))
    return f"EPSG:{32700 + zone}"


def _rws_basin(stem: str) -> str:
    s = stem.lower()
    if "waddenzee" in s or "lemmer" in s:
        return "nl_wadden_sea"
    if "noordzee" in s or "ijmuiden" in s or "rotterdam" in s:
        return "nl_north_sea"
    if "zd_noord" in s or "zd_zuid" in s:
        return "nl_zeeland_delta"
    if "mn_" in s:
        return "nl_ijsselmeer_markermeer"
    return "nl_inland_waterways"


def _parse_year_http(date_str: str | None) -> int | None:
    if not date_str:
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", date_str)
    return int(m.group(1)) if m else None


def _compute_spatial_clusters(
    rid_coords: dict[str, tuple[float, float]],
    radius_m: float = 100.0,
) -> dict[str, str]:
    """Deterministic single-linkage (union-find) spatial clusters for `rid`s within `radius_m`."""
    rids = sorted(rid_coords.keys())
    parent = {r: r for r in rids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    cell_deg = radius_m / 110_574.0
    buckets: dict[tuple[int, int], list[tuple[str, float, float]]] = defaultdict(list)
    for r in rids:
        lon, lat = rid_coords[r]
        cos_l = max(0.05, math.cos(math.radians(lat)))
        cell_lon = radius_m / (111_320.0 * cos_l)
        by = int(math.floor(lat / cell_deg))
        bx = int(math.floor(lon / cell_lon))
        for dy in (-1, 0, 1):
            for dx in (-2, -1, 0, 1, 2):
                for other, olon, olat in buckets.get((bx + dx, by + dy), ()):
                    dlon = lon - olon
                    if dlon > 180.0:
                        dlon -= 360.0
                    elif dlon < -180.0:
                        dlon += 360.0
                    mid_cos = math.cos(math.radians(0.5 * (lat + olat)))
                    dist = math.hypot(dlon * 111_320.0 * mid_cos, (lat - olat) * 110_574.0)
                    if dist <= radius_m:
                        union(r, other)
        buckets[(bx, by)].append((r, lon, lat))

    return {r: f"c{int(radius_m)}:{find(r)}" for r in rids}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    h = hashlib.sha256()
    with tmp.open("wb") as fh:
        for row in rows:
            line = (json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
            fh.write(line)
            h.update(line)
    tmp.replace(path)
    return h.hexdigest()


def _estimate_modal(total_gb: float, n_jobs: int, is_shom_7z: bool) -> dict[str, Any]:
    """Conservative Modal CPU (8 vCPU, 32 GiB, us-east) duration and USD estimates."""
    if n_jobs == 0 or total_gb <= 0:
        return {"total_gb": 0.0, "n_jobs": 0, "wall_s_range": [0, 0], "compute_usd_range": [0.0, 0.0]}
    # Transatlantic download + extraction aggregate throughput (4-8 worker threads):
    # RWS (GeoTIFF streaming): ~10-40 MB/s aggregate.
    # SHOM (.7z LZMA solid/non-solid + selective .asc): ~12-40 MB/s aggregate.
    lo_mb_s = 12.0 if is_shom_7z else 10.0
    hi_mb_s = 40.0
    overhead_s = 60.0 + (0.6 if is_shom_7z else 1.5) * n_jobs
    min_s = int(math.ceil((total_gb * 1000.0) / hi_mb_s + overhead_s))
    max_s = int(math.ceil((total_gb * 1000.0) / lo_mb_s + overhead_s))
    # Add 90 s cold-start cushion matching `runner.py` reservation formula.
    lo_usd = round(min_s * MODAL_SURVEY_RATE_USD_PER_S, 3)
    hi_usd = round(max_s * MODAL_SURVEY_RATE_USD_PER_S, 3)
    cap_usd = round((max_s + 90) * MODAL_SURVEY_RATE_USD_PER_S * 1.06 + MODAL_TRAFFIC_BUFFER_USD, 2)
    return {
        "total_gb": round(total_gb, 3),
        "n_jobs": n_jobs,
        "wall_s_range": [min_s, max_s],
        "wall_min_range": [round(min_s / 60.0, 1), round(max_s / 60.0, 1)],
        "compute_usd_range": [lo_usd, hi_usd],
        "suggested_reservation_cap_usd": cap_usd,
        "assumptions": (
            f"8 vCPU / 32 GiB RAM, us-east (${MODAL_SURVEY_RATE_USD_PER_S:.8f}/s), "
            f"{lo_mb_s:.0f}-{hi_mb_s:.0f} MB/s aggregate transatlantic throughput; "
            f"excludes image build (~2-3 min once). "
            + ("Run <$0.25 pilot first to measure real .7z solid-block CPU time." if is_shom_7z else "")
        ).strip(),
    }


def _load_catalogs() -> dict[str, Any]:
    obs = pd.read_parquet(
        UNIFIED_OBS,
        columns=[
            "rid", "source", "source_id", "lat", "lon", "record_kind",
            "has_exact_coords", "core_strict_open", "license_status",
            "is_primary_official", "coord_precision", "depth_m",
        ],
    )
    obs_valid = obs[obs["lat"].notna() & obs["lon"].notna()].copy()
    obs_valid["lon"] = obs_valid["lon"].map(_norm_lon)

    obs_ws = obs_valid[obs_valid["record_kind"] == "wreck_site"].reset_index(drop=True)
    obs_ex = obs_ws[obs_ws["has_exact_coords"] == True].reset_index(drop=True)  # noqa: E712
    obs_extra = obs_ws[
        (obs_ws["has_exact_coords"] == False)  # noqa: E712
        & obs_ws["source"].isin(["MASS", "external_fr_shom"])
    ].reset_index(drop=True)

    obs_meta = obs_valid.set_index("rid")[
        ["source", "lon", "lat", "core_strict_open", "license_status", "has_exact_coords", "record_kind"]
    ].to_dict("index")

    lk = pd.read_parquet(LINKED_PARQUET, columns=["source", "source_id", "wreck_id"])
    lk["rid"] = lk["source"].astype(str) + ":" + lk["source_id"].astype(str)
    lk_wid = dict(zip(lk["rid"].tolist(), ("lk:" + lk["wreck_id"].astype(str)).tolist()))

    pp = pd.read_parquet(PUBLIC_POINTS, columns=["source", "source_id", "lat", "lon"]).dropna(subset=["lat", "lon"])
    pp = pp.copy()
    pp["lon"] = pp["lon"].map(_norm_lon)
    pp["key"] = pp["source"].astype(str) + ":" + pp["source_id"].astype(str)
    pp_tree = shapely.STRtree(shapely.points(pp["lon"].values, pp["lat"].values))

    sv2_boxes = []
    if SURVEY_V2_JOBS.is_file():
        with SURVEY_V2_JOBS.open("r", encoding="utf-8") as fh:
            for line in fh:
                j = json.loads(line)
                w, s, e, n = j["bbox_wgs84"]
                sv2_boxes.append(box(w, s, e, n))
    sv2_tree = shapely.STRtree(sv2_boxes) if sv2_boxes else None

    return {
        "obs_rows": int(len(obs)),
        "obs_ws_rows": int(len(obs_ws)),
        "obs_ex": obs_ex,
        "obs_ex_tree": shapely.STRtree(shapely.points(obs_ex["lon"].values, obs_ex["lat"].values)),
        "obs_extra": obs_extra,
        "obs_extra_tree": shapely.STRtree(shapely.points(obs_extra["lon"].values, obs_extra["lat"].values)),
        "obs_meta": obs_meta,
        "lk_wid": lk_wid,
        "pp": pp,
        "pp_tree": pp_tree,
        "sv2_tree": sv2_tree,
    }


def _polygon_counts(geom: shapely.Geometry, cat: dict[str, Any]) -> dict[str, Any]:
    ex_idx = cat["obs_ex_tree"].query(geom, predicate="intersects")
    extra_idx = cat["obs_extra_tree"].query(geom, predicate="intersects")
    pp_idx = cat["pp_tree"].query(geom, predicate="intersects")

    if len(ex_idx):
        sub = cat["obs_ex"].iloc[ex_idx]
        rids = sub["rid"].tolist()
        ents = {cat["lk_wid"].get(r, r) for r in rids}
        lk_ents = {cat["lk_wid"][r] for r in rids if r in cat["lk_wid"]}
        by_src = dict(Counter(sub["source"].tolist()).most_common())
    else:
        rids, ents, lk_ents, by_src = [], set(), set(), {}

    n_extra = int(len(extra_idx))
    extra_by_src = (
        dict(Counter(cat["obs_extra"].iloc[extra_idx]["source"].tolist()).most_common())
        if n_extra
        else {}
    )
    n_pp = int(cat["pp"].iloc[pp_idx]["key"].nunique()) if len(pp_idx) else 0
    return {
        "n_points": len(ents),
        "n_points_exact": len(rids),
        "n_points_linked_entities": len(lk_ents),
        "n_public_points": n_pp,
        "n_admitted_rows": len(rids),
        "n_nz_linz": 0,
        "n_nz_hulks": 0,
        "n_v2_extra_points": n_extra,
        "n_by_source": by_src,
        "n_extra_by_source": extra_by_src,
    }


def _build_rws(
    cat: dict[str, Any],
    clusters_100m: dict[str, str],
) -> tuple[list[tuple[dict[str, Any], set[str], set[str], set[str]]], list[dict[str, Any]], dict[str, Any]]:
    heads = {h["url"]: h for h in json.loads((RAW_DIR / "rws_tif_heads.json").read_text(encoding="utf-8"))}
    nap_gj = json.loads((RAW_DIR / "rws_index_nap.geojson").read_text(encoding="utf-8"))
    lat_gj = json.loads((RAW_DIR / "rws_index_lat.geojson").read_text(encoding="utf-8"))
    vh = json.loads((RAW_DIR / "rws_verified_hits_by_stem.json").read_text(encoding="utf-8"))
    wcs_audit = json.loads((RAW_DIR / "rws_wcs_pixel_audit.json").read_text(encoding="utf-8"))
    probe = json.loads((RAW_DIR / "optional_sources_probe.json").read_text(encoding="utf-8"))

    active: list[tuple[dict[str, Any], set[str], set[str], set[str]]] = []
    excluded: list[dict[str, Any]] = []

    features = [("NAP", f) for f in nap_gj["features"]] + [("LAT", f) for f in lat_gj["features"]]
    for datum, feat in features:
        props = feat["properties"]
        url = str(props["geotiff"]).strip()
        _check_url_allowed(url)
        head = heads.get(url)
        stem = url.rsplit("/", 1)[-1].removesuffix(".tif")
        job_id = _safe_id(f"nl_rws_1m_{stem}")
        geom = shapely.make_valid(shape(feat["geometry"]))
        w, s, e, n = [round(float(v), 6) for v in geom.bounds]
        area_km2 = round(_geom_area_km2_wgs84(geom), 3)
        if not head or head.get("status") != 200:
            excluded.append({
                "product": "NL_RWS_BODEMHOOGTE_1M",
                "id": job_id,
                "url": url,
                "exclusion_reason": f"http_status_{head.get('status') if head else 'missing_head'}",
            })
            continue
        nbytes = int(head["bytes"])
        if nbytes > EFFECTIVE_TIF_CAP:
            excluded.append({
                "product": "NL_RWS_BODEMHOOGTE_1M",
                "id": job_id,
                "url": url,
                "bytes": nbytes,
                "exclusion_reason": "exceeds_scratch_cap",
            })
            continue

        poly_counts = _polygon_counts(geom, cat)
        ctr_items = vh.get("sub_ctr", {}).get(stem, [])
        near_items = vh.get("sub_near5m", {}).get(stem, [])
        ctr_rids = {x["rid"] for x in ctr_items}
        near_rids = {x["rid"] for x in near_items}
        ctr_ents = {cat["lk_wid"].get(r, r) for r in ctr_rids}
        ctr_lk_ents = {cat["lk_wid"][r] for r in ctr_rids if r in cat["lk_wid"]}
        ctr_clusters = {clusters_100m.get(r, r) for r in ctr_rids}
        ctr_core_open = sum(1 for r in ctr_rids if (cat["obs_meta"].get(r) or {}).get("core_strict_open"))
        zs = [float(x["z"]) for x in ctr_items if x.get("z") is not None]
        yr = _parse_year_http(head.get("last_modified")) or 2026
        stem_wcs = wcs_audit.get("by_stem", {}).get(stem, {})
        ver_method = (
            "rws_geotiff_range_z_lt_0"
            if stem == "ZD_noordzee_zuid_LAT"
            else "rws_wcs_z_lt_0"
        )

        row: dict[str, Any] = {
            "product": "NL_RWS_BODEMHOOGTE_1M",
            "id": job_id,
            "basin": _rws_basin(stem),
            "url": url,
            "n_points": poly_counts["n_points"],
            "n_points_exact": poly_counts["n_points_exact"],
            "n_points_linked_entities": poly_counts["n_points_linked_entities"],
            "n_public_points": poly_counts["n_public_points"],
            "n_admitted_rows": poly_counts["n_admitted_rows"],
            "n_nz_linz": 0,
            "n_nz_hulks": 0,
            "n_v2_extra_points": poly_counts["n_v2_extra_points"],
            "n_by_source": poly_counts["n_by_source"],
            "n_verified_pixel_ctr": len(ctr_rids),
            "n_verified_pixel_near": len(near_rids),
            "n_verified_pixel_ctr_linked_entities": len(ctr_lk_ents),
            "n_verified_pixel_ctr_clusters_100m": len(ctr_clusters),
            "n_verified_pixel_ctr_core_open": ctr_core_open,
            "pixel_verification_method": ver_method,
            "z_verified_min_m": round(min(zs), 3) if zs else None,
            "z_verified_max_m": round(max(zs), 3) if zs else None,
            "res_m": 1.0,
            "source_kind": "multibeam",
            "format": "tif",
            "default_crs": "EPSG:28992",
            "vertical_datum": datum,
            "vertical_sign": "elevation_up",
            "bytes": nbytes,
            "md5": None,
            "sha256": None,
            "checksum": None,
            "area_km2": area_km2,
            "bbox_wgs84": [w, s, e, n],
            "year": yr,
            "year_end": yr,
            "is_latest_epoch_for_tile": True,
            "overlaps_finer_or_newer": False,
            "already_processed": False,
            "scratch_safe_15gib": True,
            "evaluation_default": False,
            "license": "CC0-1.0",
            "license_status": "verified_open",
            "core_strict_open": True,
            "license_url": CC0_URL,
            "credit": RWS_CREDIT,
            "modal_extra_deps": [],
            "provider_meta": {
                "stem": stem,
                "district_name": props.get("naam"),
                "objectid": props.get("objectid"),
                "head_status": head.get("status"),
                "accept_ranges": head.get("accept_ranges"),
                "etag": head.get("etag"),
                "last_modified": head.get("last_modified"),
                "wcs_audit_counts": stem_wcs,
                "n_extra_by_source": poly_counts["n_extra_by_source"],
                "note_datum": (
                    "LAT offshore fairway grid (updated Mar 2026); 0 verified hit overlap with NAP counterpart."
                    if datum == "LAT"
                    else "NAP coastal/inland 1 m multibeam grid (updated Dec 2026)."
                ),
            },
        }
        active.append((row, ctr_rids, ctr_ents, ctr_clusters))

    # Record verified coarse RWS WCS services in excluded_jobs.jsonl.
    for svc, res_m in [
        ("bathymetrie_ncp", 100.0),
        ("bodemhoogte_zeeland", 10.0),
        ("bodemhoogte_ijsselmeergebied", 20.0),
        ("bodemhoogte_20mtr", 20.0),
    ]:
        excluded.append({
            "product": "NL_RWS_OTHER_COARSE",
            "id": _safe_id(f"nl_rws_excl_{svc}"),
            "url": f"https://geo.rijkswaterstaat.nl/services/ogc/gdr/{svc}/wcs",
            "res_m": res_m,
            "exclusion_reason": f"coarse_gt_4m_{int(res_m)}m",
            "provider_meta": probe.get("rws_other_wcs", {}).get(svc, {}),
        })

    rws_stats = {
        "total_tifs_in_index": len(features),
        "active_jobs": len(active),
        "jobs_with_verified_ctr": sum(1 for r, *_ in active if r["n_verified_pixel_ctr"] > 0),
        "jobs_without_verified_ctr": sum(1 for r, *_ in active if r["n_verified_pixel_ctr"] == 0),
        "total_bytes": sum(r["bytes"] for r, *_ in active),
        "hit_jobs_bytes": sum(r["bytes"] for r, *_ in active if r["n_verified_pixel_ctr"] > 0),
        "wcs_probe_errors": int(wcs_audit.get("unique_err", 0)),
    }
    return active, excluded, rws_stats


def _build_shom(
    cat: dict[str, Any],
    clusters_100m: dict[str, str],
    include_near_only: bool,
) -> tuple[list[tuple[dict[str, Any], set[str], set[str], set[str]]], list[dict[str, Any]], dict[str, Any]]:
    sm_list = json.loads((RAW_DIR / "shom_hit_tiles_meta.json").read_text(encoding="utf-8"))
    sm = {f"{x['group']}/{x['prepackage']}": x for x in sm_list}
    sa = json.loads((RAW_DIR / "shom_wmsr_alpha_check.json").read_text(encoding="utf-8"))

    # Load all cached WFS geometries keyed by "{group}/{tile_id}".
    wfs_geoms: dict[str, shapely.Geometry] = {}
    wfs_counts_by_group: dict[str, int] = {}
    for wp in sorted(RAW_DIR.glob("shom_wfs_*.geojson")):
        gname = wp.stem.removeprefix("shom_wfs_")
        gj = json.loads(wp.read_text(encoding="utf-8"))
        feats = gj.get("features", [])
        wfs_counts_by_group[gname] = len(feats)
        for feat in feats:
            props = feat["properties"]
            tid = props.get("name") or props.get("fid")
            if tid and feat.get("geometry"):
                wfs_geoms[f"{gname}/{tid}"] = shapely.make_valid(shape(feat["geometry"]))

    grp_counts: dict[str, int] = {}
    for gp in sorted(RAW_DIR.glob("shom_grp_*.json")):
        gname = gp.stem.removeprefix("shom_grp_")
        gd = json.loads(gp.read_text(encoding="utf-8"))
        grp_counts[gname] = len(gd.get("prepackageResources", []))

    active: list[tuple[dict[str, Any], set[str], set[str], set[str]]] = []
    excluded: list[dict[str, Any]] = []
    non_hit_tiles_total = 0

    for gname in sorted(SHOM_GROUPS.keys()):
        spec = SHOM_GROUPS[gname]
        if spec.status == "superseded":
            excluded.append({
                "product": "FR_SHOM_LITTO3D_1M",
                "id": _safe_id(f"fr_shom_excl_grp_{SHOM_SHORT_PREFIX[gname]}"),
                "url": f"{SHOM_PREPKG_BASE}/{gname}",
                "exclusion_reason": "superseded_by_LITTO3D_BZH_2018_2021",
                "provider_meta": {"group": gname, "n_prepackages": grp_counts.get(gname, 0), "note": spec.sensor_note},
            })
            continue
        if spec.status == "active_1m":
            n_total = grp_counts.get(gname, 0)
            n_hits = sum(1 for k in sm if k.startswith(gname + "/"))
            non_hit_tiles_total += max(0, n_total - n_hits)

    # Also record the two 5 m coastal MNT groups from shom_prepkg.xml.
    for gname in ("MNT_COTIER_ILE_DE_RE_5m_PBMA_PACK_DL", "MNT_COTIER_PORT_SM_PAPI_SM_5m_PACK_DL"):
        excluded.append({
            "product": "FR_SHOM_MNT_COTIER_5M",
            "id": _safe_id(f"fr_shom_excl_{gname[:48]}"),
            "url": f"{SHOM_PREPKG_BASE}/{gname}",
            "res_m": 5.0,
            "exclusion_reason": "coarse_gt_4m_5m",
            "provider_meta": {"group": gname, "n_prepackages": grp_counts.get(gname, 0)},
        })

    for key in sorted(sm.keys()):
        item = sm[key]
        gname = item["group"]
        pp = item["prepackage"]
        spec = SHOM_GROUPS[gname]
        prefix = SHOM_SHORT_PREFIX[gname]
        job_id = _safe_id(f"fr_shom_1m_{prefix}_{pp}")
        files = item.get("files") or []
        total_bytes = sum(int(f.get("fileSize") or 0) for f in files)
        primary_fn = files[0]["fileName"] if files else f"{pp}.7z"
        url = f"{SHOM_PREPKG_BASE}/{gname}/prepackage/{pp}/file/{primary_fn}"

        if spec.status == "coarse_5m_mns_only":
            excluded.append({
                "product": "FR_SHOM_LITTO3D_1M",
                "id": job_id,
                "url": url,
                "res_m": 5.0,
                "bytes": total_bytes,
                "exclusion_reason": "coarse_5m_mns_only",
                "provider_meta": {"group": gname, "prepackage": pp, "note": spec.sensor_note},
            })
            continue

        if item.get("status") != 200 or not files:
            excluded.append({
                "product": "FR_SHOM_LITTO3D_1M",
                "id": job_id,
                "url": url,
                "exclusion_reason": f"meta_status_{item.get('status')}",
                "provider_meta": {"group": gname, "prepackage": pp},
            })
            continue

        if len(files) > 1:
            excluded.append({
                "product": "FR_SHOM_LITTO3D_1M",
                "id": job_id,
                "url": url,
                "bytes": total_bytes,
                "exclusion_reason": "multivolume_7z_and_oversize" if total_bytes > EFFECTIVE_7Z_CAP else "multivolume_7z",
                "provider_meta": {
                    "group": gname,
                    "prepackage": pp,
                    "n_files": len(files),
                    "files": [f.get("fileName") for f in files],
                    "n_verified_pixel_ctr": int((sa.get(key) or {}).get("n_ctr", 0)),
                },
            })
            continue

        if total_bytes > EFFECTIVE_7Z_CAP:
            excluded.append({
                "product": "FR_SHOM_LITTO3D_1M",
                "id": job_id,
                "url": url,
                "bytes": total_bytes,
                "exclusion_reason": "exceeds_6gib_scratch_cap",
                "provider_meta": {
                    "group": gname,
                    "prepackage": pp,
                    "file_name": primary_fn,
                    "n_verified_pixel_ctr": int((sa.get(key) or {}).get("n_ctr", 0)),
                },
            })
            continue

        alpha = sa.get(key)
        if not alpha or alpha.get("status") != 200:
            excluded.append({
                "product": "FR_SHOM_LITTO3D_1M",
                "id": job_id,
                "url": url,
                "bytes": total_bytes,
                "exclusion_reason": "wmsr_alpha_unchecked_or_error",
                "provider_meta": {"group": gname, "prepackage": pp, "alpha_status": alpha.get("status") if alpha else None},
            })
            continue

        ctr_rids = set(alpha.get("hit_rids") or [])
        near_rids = set(alpha.get("near_rids") or [])
        if not ctr_rids and (not near_rids or not include_near_only):
            excluded.append({
                "product": "FR_SHOM_LITTO3D_1M",
                "id": job_id,
                "url": url,
                "bytes": total_bytes,
                "exclusion_reason": "no_wmsr_alpha_at_wreck" if not near_rids else "wmsr_alpha_near_only_omitted",
                "provider_meta": {
                    "group": gname,
                    "prepackage": pp,
                    "n_polygon_pts": int(item.get("n_pts", 0)),
                    "opaque_frac": alpha.get("opaque_frac"),
                },
            })
            continue

        _check_url_allowed(url)
        geom = wfs_geoms[key]
        w, s, e, n = [round(float(v), 6) for v in geom.bounds]
        area_km2 = round(_geom_area_km2_wgs84(geom), 3)
        default_crs = _utm_south_epsg(geom.centroid.x) if spec.default_crs == "UTM_AUTO_S" else spec.default_crs
        poly_counts = _polygon_counts(geom, cat)

        ctr_ents = {cat["lk_wid"].get(r, r) for r in ctr_rids}
        ctr_lk_ents = {cat["lk_wid"][r] for r in ctr_rids if r in cat["lk_wid"]}
        ctr_clusters = {clusters_100m.get(r, r) for r in ctr_rids}
        ctr_core_open = sum(1 for r in ctr_rids if (cat["obs_meta"].get(r) or {}).get("core_strict_open"))

        md5_hex = str(files[0].get("fileMd5") or "").strip().lower() or None
        is_near_only = len(ctr_rids) == 0 and len(near_rids) > 0
        # Flag tiles in older overlapping campaigns (LR_2009 vs LR_2014_2015, FINISTR vs BZH).
        overlaps_newer = (
            (gname == "LITTO3D_LR_2009_PACK_DL" and f"L3D_MAR_LR_2014_2015_PACK_DL/{pp}" in wfs_geoms)
            or (gname == "LITTO3D_FINISTR_2014_PACK_DL" and f"LITTO3D_BZH_2018_2021_PACK_DL/{pp}" in wfs_geoms)
        )

        row: dict[str, Any] = {
            "product": "FR_SHOM_LITTO3D_1M",
            "id": job_id,
            "basin": spec.basin,
            "url": url,
            "n_points": poly_counts["n_points"],
            "n_points_exact": poly_counts["n_points_exact"],
            "n_points_linked_entities": poly_counts["n_points_linked_entities"],
            "n_public_points": poly_counts["n_public_points"],
            "n_admitted_rows": poly_counts["n_admitted_rows"],
            "n_nz_linz": 0,
            "n_nz_hulks": 0,
            "n_v2_extra_points": poly_counts["n_v2_extra_points"],
            "n_by_source": poly_counts["n_by_source"],
            "n_verified_pixel_ctr": len(ctr_rids),
            "n_verified_pixel_near": len(near_rids),
            "n_verified_pixel_ctr_linked_entities": len(ctr_lk_ents),
            "n_verified_pixel_ctr_clusters_100m": len(ctr_clusters),
            "n_verified_pixel_ctr_core_open": ctr_core_open,
            "pixel_verification_method": "shom_wmsr_alpha_only_unverified_sign",
            "z_verified_min_m": None,
            "z_verified_max_m": None,
            "res_m": 1.0,
            "source_kind": spec.source_kind,
            "format": "7z",
            "default_crs": default_crs,
            "vertical_datum": spec.vertical_datum,
            "vertical_sign": "elevation_up",
            "bytes": total_bytes,
            "md5": md5_hex,
            "sha256": None,
            "checksum": f"md5:{md5_hex}" if md5_hex else None,
            "area_km2": area_km2,
            "bbox_wgs84": [w, s, e, n],
            "year": spec.year,
            "year_end": spec.year_end,
            "is_latest_epoch_for_tile": not overlaps_newer,
            "overlaps_finer_or_newer": overlaps_newer,
            "already_processed": False,
            "scratch_safe_15gib": True,
            "evaluation_default": False,
            "license": "Etalab-2.0" if spec.lov2_confirmed else "SHOM-INSPIRE-open",
            "license_status": "verified_open" if spec.lov2_confirmed else "presumed_open_unlabeled",
            "core_strict_open": bool(spec.lov2_confirmed),
            "license_url": ETALAB2_URL if spec.lov2_confirmed else f"{SHOM_PREPKG_BASE}?request=GetCapabilities",
            "credit": SHOM_CREDIT_LOV2 if spec.lov2_confirmed else SHOM_CREDIT_INSPIRE,
            "modal_extra_deps": ["p7zip-full (apt) | libarchive-tools (apt) | py7zr (pip)"],
            "provider_meta": {
                "group": gname,
                "prepackage": pp,
                "file_name": primary_fn,
                "maritime_only": spec.maritime_only,
                "sensor_note": spec.sensor_note,
                "wmsr_opaque_frac": alpha.get("opaque_frac"),
                "wmsr_near_only": is_near_only,
                "n_extra_by_source": poly_counts["n_extra_by_source"],
                "note_sign": (
                    "WMS-R alpha confirms rendered data presence only (not z < 0); "
                    + (
                        "maritime-only product (mostly submerged/intertidal)."
                        if spec.maritime_only
                        else "continuous land-sea product; onshore pixels are masked by cloud.py."
                    )
                ),
                "note_archive": (
                    "Contains 1 km 1 m AAIGrid .asc plus optional 5 m MNT and heavy .xyz/.laz point clouds; "
                    "cloud.py extracts only 1 m .asc members."
                ),
            },
        }
        active.append((row, ctr_rids, ctr_ents, ctr_clusters))

    shom_stats = {
        "active_1m_groups_total": sum(1 for sp in SHOM_GROUPS.values() if sp.status == "active_1m"),
        "active_1m_groups_with_hits": len({k.split("/")[0] for k in sm if SHOM_GROUPS[k.split("/")[0]].status == "active_1m"}),
        "total_prepackages_across_22_1m_groups": sum(
            grp_counts.get(g, 0) for g, sp in SHOM_GROUPS.items() if sp.status == "active_1m"
        ),
        "hit_tiles_in_meta_all": len(sm),
        "hit_tiles_in_meta_1m": sum(1 for k in sm if SHOM_GROUPS[k.split("/")[0]].status == "active_1m"),
        "hit_tiles_excluded_5m_mns": sum(1 for k in sm if SHOM_GROUPS[k.split("/")[0]].status == "coarse_5m_mns_only"),
        "non_hit_tiles_not_sized_1m": non_hit_tiles_total,
        "active_jobs": len(active),
        "active_jobs_ctr_gt0": sum(1 for r, *_ in active if r["n_verified_pixel_ctr"] > 0),
        "active_jobs_near_only": sum(1 for r, *_ in active if r["n_verified_pixel_ctr"] == 0),
    }
    return active, excluded, shom_stats


def _build_deferred_optional_excluded(cat: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Record Norway, Canada, and other §1.3.7 optional probes as deferred/excluded."""
    no_ex = json.loads((RAW_DIR / "no_topobathy_exact_verified.json").read_text(encoding="utf-8"))
    no_rids = set(no_ex["hits"].keys())
    no_lk = {cat["lk_wid"][r] for r in no_rids if r in cat["lk_wid"]}
    probe = json.loads((RAW_DIR / "optional_sources_probe.json").read_text(encoding="utf-8"))

    by_tile: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rid, info in no_ex["hits"].items():
        by_tile[info["tile"]].append({"rid": rid, **info})

    excluded: list[dict[str, Any]] = []
    for tile_id, items in sorted(by_tile.items()):
        zs = [x["z"] for x in items]
        tile_rids = {x["rid"] for x in items}
        tile_lk = {cat["lk_wid"][r] for r in tile_rids if r in cat["lk_wid"]}
        excluded.append({
            "product": "NO_HOYDEDATA_TOPOBATHY_1M",
            "id": _safe_id(f"no_topobathy_1m_{tile_id}"),
            "url": "https://hoydedata.no/arcgis/rest/services/NHM_DTM_TOPOBATHY_25832/ImageServer",
            "res_m": 1.0,
            "default_crs": "EPSG:25832",
            "n_verified_pixel_ctr": len(tile_rids),
            "n_verified_pixel_ctr_linked_entities": len(tile_lk),
            "z_verified_min_m": round(min(zs), 2),
            "z_verified_max_m": round(max(zs), 2),
            "exclusion_reason": "deferred_low_yield_and_imageserver_only",
            "provider_meta": {
                "tile": tile_id,
                "oid": items[0]["oid"],
                "note": (
                    "Only 36 verified rids (21 linked entities) nationwide across 8 UTM 32N tiles; "
                    "requires tiled ArcGIS exportImage (max 4096x4096, no prepackaged file/checksum)."
                ),
            },
        })

    for row in [
        {
            "product": "NO_KARTVERKET_MAREANO_5M",
            "id": "no_excl_mareano_5m_and_50m",
            "url": "https://kartkatalog.geonorge.no/api/getdata/13b707ad-a379-4bf0-a707-da237d646f44",
            "res_m": 5.0,
            "exclusion_reason": "defense_classified_coastal_50m_and_coarse_gt_4m",
            "provider_meta": {
                "note": "Norwegian defense law degrades territorial waters to 50 m; 5 m is strictly offshore (> 4.05 m).",
            },
        },
        {
            "product": "NO_NGU_OSLOFJORD_1M",
            "id": "no_excl_ngu_oslofjord_1m",
            "url": "https://nedlasting.ngu.no/api/capabilities/dataset/80321d12-119e-4d0c-886b-4b087843b688",
            "res_m": 1.0,
            "exclusion_reason": "deferred_low_yield_and_dl_api_404",
            "provider_meta": {
                "note": "At most 63 exact rids (35 linked entities) in entire bbox; listed NGU download API returned HTTP 404.",
                "status": probe.get("no_ngu_oslofjord_dl", {}).get("status"),
            },
        },
        {
            "product": "CA_CHS_NONNA_10",
            "id": "ca_excl_chs_nonna_10_100",
            "url": "https://nonna-geoserver.data.chs-shc.ca/geoserver/wcs",
            "res_m": 10.0,
            "license": "OGL-Canada",
            "exclusion_reason": "coarse_gt_4m_10m_and_100m",
            "provider_meta": {
                "coverages": probe.get("ca_nonna_wcs_real", {}).get("coverages", []),
                "note": "Only 10 m and 100 m coverages exposed; exceeds both 4.05 m §1.3.7 and 5.05 m sea.py cutoff.",
            },
        },
        {
            "product": "CA_OGSL_RESEARCH",
            "id": "ca_excl_ogsl_local_surveys",
            "url": "https://catalogue.ogsl.ca/api/3/action/package_search?q=bathymetrie+multifaisceaux",
            "license": "CC-BY-4.0",
            "exclusion_reason": "deferred_fragmented_local_research_surveys",
            "provider_meta": {
                "note": "Only 4 local St. Lawrence bathymetry datasets in CKAN search (no national high-res grid).",
            },
        },
        {
            "product": "DE_BSH_WCS",
            "id": "de_excl_bsh_wcs_404",
            "url": "https://gdi.bsh.de/mapservice_gs/EL_Bathymetrie/ows?SERVICE=WCS&REQUEST=GetCapabilities",
            "exclusion_reason": "endpoint_http_404",
            "provider_meta": {"note": "WCS returned HTTP 404; BSH DUWHAS is login/WAF gated (not attempted)."},
        },
        {
            "product": "UK_SCOTLAND_MARINE",
            "id": "uk_excl_scotland_marine_api_404",
            "url": "https://data.marine.gov.scot/api/3/action/package_search?q=bathymetry",
            "exclusion_reason": "endpoint_http_404",
            "provider_meta": {"note": "Both CKAN and DKAN endpoints returned HTTP 404 (HTML page)."},
        },
        {
            "product": "EU_EMODNET_DTM",
            "id": "eu_excl_emodnet_dtm_115m",
            "url": "https://ows.emodnet-bathymetry.eu/wcs?SERVICE=WCS&REQUEST=GetCapabilities",
            "res_m": 115.0,
            "exclusion_reason": "coarse_gt_4m_115m",
            "provider_meta": {"note": "~115 m composite DTM; unsuitable for individual shipwreck hull detection."},
        },
    ]:
        excluded.append(row)

    summary = {
        "no_topobathy_1m": {
            "verified_rids": len(no_rids),
            "verified_linked_entities": len(no_lk),
            "n_tiles": len(by_tile),
            "by_source": no_ex.get("by_source", {}),
            "z_min_med_max": no_ex.get("z_min_med_max", []),
            "verdict": "deferred_low_yield_and_imageserver_only",
        },
        "no_mareano_5m": {"verdict": "excluded_defense_50m_coastal_and_coarse_5m"},
        "no_ngu_oslofjord_1m": {"verdict": "deferred_low_yield_and_dl_api_404", "bbox_linked_entities_upper_bound": 35},
        "ca_chs_nonna": {"verdict": "excluded_coarse_10m_100m", "coverages": probe.get("ca_nonna_wcs_real", {}).get("coverages", [])},
        "ca_ogsl": {"verdict": "deferred_fragmented_local_research_surveys"},
        "de_bsh": {"verdict": "excluded_http_404"},
        "uk_scotland_marine": {"verdict": "excluded_http_404"},
        "eu_emodnet_dtm": {"verdict": "excluded_coarse_115m"},
    }
    return excluded, summary


def _greedy_prioritize_product(
    items: list[tuple[dict[str, Any], set[str], set[str], set[str]]],
    *,
    is_shom: bool,
    cat: dict[str, Any],
    wave2_gb: float,
    wave3_gb: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Greedy yield-per-GB marginal selection inside one product."""
    obs_meta = cat["obs_meta"]
    with_ctr = [it for it in items if it[1]]
    without_ctr = [it for it in items if not it[1]]

    cov_c: set[str] = set()
    cov_e: set[str] = set()
    cov_r: set[str] = set()
    picked: list[dict[str, Any]] = []
    pool = list(with_ctr)
    cum_bytes = 0
    milestones_gb = [5, 10, 20, 30, 50, 75, 100, 150, 200, 300, 450]
    mi = 0
    yield_curve: list[dict[str, Any]] = []

    while pool:
        best_idx = -1
        best_key = None
        for i, (row, rids, ents, clusters) in enumerate(pool):
            mc = len(clusters - cov_c)
            mr = len(rids - cov_r)
            if mc == 0 and mr == 0:
                continue
            gb = max(row["bytes"] / 1e9, 0.002)  # 2 MB floor prevents 0-division distortion.
            primary = mc if mc > 0 else mr * 0.25
            yield_c = primary / gb
            m_core = sum(1 for r in (rids - cov_r) if (obs_meta.get(r) or {}).get("core_strict_open"))
            maritime = 1 if row.get("provider_meta", {}).get("maritime_only", True) else 0
            # Tie-break: higher yield/GB, more marginal clusters, more core-open, maritime-only, newer, smaller.
            key = (round(yield_c, 6), mc, mr, m_core, maritime, row.get("year_end") or 0, -row["bytes"], row["id"])
            if best_key is None or key > best_key:
                best_key = key
                best_idx = i
        if best_idx < 0:
            break

        row, rids, ents, clusters = pool.pop(best_idx)
        new_c = clusters - cov_c
        new_e = ents - cov_e
        new_r = rids - cov_r
        cov_c |= new_c
        cov_e |= new_e
        cov_r |= new_r
        cum_bytes += row["bytes"]
        cum_gb = cum_bytes / 1e9
        gb_actual = max(row["bytes"] / 1e9, 1e-6)

        row["n_new_points_greedy"] = len(new_e)
        row["n_new_clusters_100m_greedy"] = len(new_c)
        row["n_new_rids_greedy"] = len(new_r)
        row["yield_rids_per_gb"] = round(len(new_r) / gb_actual, 2)
        row["yield_clusters_100m_per_gb"] = round(len(new_c) / gb_actual, 2)
        row["cumulative_product_gb"] = round(cum_gb, 3)

        if not is_shom:
            row["priority_tier"] = 1
            row["priority_label"] = "rws_multibeam_verified_submerged"
            row["recommended_wave"] = "wave1_rws_core"
            row["priority_score"] = round(10_000.0 + len(new_r) * 20.0 + row["yield_rids_per_gb"], 3)
        elif cum_gb <= wave2_gb:
            row["priority_tier"] = 2
            row["priority_label"] = "shom_1m_high_yield_core"
            row["recommended_wave"] = f"wave2_shom_{int(wave2_gb)}gb"
            row["priority_score"] = round(5_000.0 + row["yield_clusters_100m_per_gb"], 3)
        elif cum_gb <= wave3_gb:
            row["priority_tier"] = 3
            row["priority_label"] = "shom_1m_medium_yield_expansion"
            row["recommended_wave"] = f"wave3_shom_{int(wave3_gb)}gb"
            row["priority_score"] = round(1_000.0 + row["yield_clusters_100m_per_gb"], 3)
        else:
            row["priority_tier"] = 4
            row["priority_label"] = "shom_1m_heavy_pointcloud_tail"
            row["recommended_wave"] = "wave4_shom_heavy_tail_optional"
            row["priority_score"] = round(100.0 + row["yield_clusters_100m_per_gb"], 3)

        picked.append(row)
        while is_shom and mi < len(milestones_gb) and cum_gb >= milestones_gb[mi]:
            yield_curve.append({
                "cap_gb": milestones_gb[mi],
                "actual_gb": round(cum_gb, 3),
                "tiles": len(picked),
                "clusters_100m": len(cov_c),
                "entities_lk_plus_unlinked": len(cov_e),
                "rids": len(cov_r),
            })
            mi += 1

    if is_shom and picked:
        yield_curve.append({
            "cap_gb": "all_marginal",
            "actual_gb": round(cum_bytes / 1e9, 3),
            "tiles": len(picked),
            "clusters_100m": len(cov_c),
            "entities_lk_plus_unlinked": len(cov_e),
            "rids": len(cov_r),
        })

    # Remaining with_ctr items have 0 marginal new hits (overlaps).
    pool.sort(key=lambda it: (-it[0]["n_verified_pixel_ctr"], it[0]["bytes"], it[0]["id"]))
    for row, *_ in pool:
        cum_bytes += row["bytes"]
        row["n_new_points_greedy"] = 0
        row["n_new_clusters_100m_greedy"] = 0
        row["n_new_rids_greedy"] = 0
        row["yield_rids_per_gb"] = 0.0
        row["yield_clusters_100m_per_gb"] = 0.0
        row["cumulative_product_gb"] = round(cum_bytes / 1e9, 3)
        row["priority_tier"] = 4
        row["priority_label"] = "wreck_repeat_or_overlap"
        row["recommended_wave"] = "wave5_repeat_or_near_only"
        row["priority_score"] = round(10.0 + row["n_verified_pixel_ctr"] * 0.1, 3)
        picked.append(row)

    # Without center hits: SHOM near-only (tier 4) or RWS background (tier 5).
    without_ctr.sort(
        key=lambda it: (
            -it[0]["n_verified_pixel_near"],
            -it[0]["n_v2_extra_points"],
            it[0]["bytes"],
            it[0]["id"],
        )
    )
    for row, *_ in without_ctr:
        cum_bytes += row["bytes"]
        row["n_new_points_greedy"] = 0
        row["n_new_clusters_100m_greedy"] = 0
        row["n_new_rids_greedy"] = 0
        row["yield_rids_per_gb"] = 0.0
        row["yield_clusters_100m_per_gb"] = 0.0
        row["cumulative_product_gb"] = round(cum_bytes / 1e9, 3)
        if is_shom:
            row["priority_tier"] = 4
            row["priority_label"] = "wreck_near_only_alpha"
            row["recommended_wave"] = "wave5_repeat_or_near_only"
            row["priority_score"] = round(5.0 + row["n_verified_pixel_near"] * 0.1, 3)
        else:
            row["priority_tier"] = 5
            row["priority_label"] = "background_ssl_froc"
            row["recommended_wave"] = "wave6_background_ssl_froc"
            row["priority_score"] = round(math.log1p(row["area_km2"]) + (0.5 if row["n_verified_pixel_near"] else 0.0), 4)
        picked.append(row)

    for rank, row in enumerate(picked, start=1):
        row["product_priority_rank"] = rank
    return picked, yield_curve


def build(
    out_dir: Path = OUT_DIR,
    *,
    shom_wave2_gb: float = 30.0,
    shom_wave3_gb: float = 100.0,
    include_rws_background: bool = True,
    include_shom_near_only: bool = True,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cat = _load_catalogs()

    # Precompute deterministic 100 m spatial clusters across all verified center rids (RWS + SHOM + NO).
    vh = json.loads((RAW_DIR / "rws_verified_hits_by_stem.json").read_text(encoding="utf-8"))
    sa = json.loads((RAW_DIR / "shom_wmsr_alpha_check.json").read_text(encoding="utf-8"))
    no_ex = json.loads((RAW_DIR / "no_topobathy_exact_verified.json").read_text(encoding="utf-8"))
    all_rids = (
        {x["rid"] for lst in vh.get("sub_ctr", {}).values() for x in lst}
        | {r for v in sa.values() for r in v.get("hit_rids", [])}
        | set(no_ex.get("hits", {}).keys())
    )
    rid_coords = {
        r: (float(cat["obs_meta"][r]["lon"]), float(cat["obs_meta"][r]["lat"]))
        for r in all_rids
        if r in cat["obs_meta"]
    }
    clusters_100m = _compute_spatial_clusters(rid_coords, radius_m=100.0)
    clusters_50m = _compute_spatial_clusters(rid_coords, radius_m=50.0)

    rws_items, rws_excl, rws_stats = _build_rws(cat, clusters_100m)
    if not include_rws_background:
        for r, *_ in [it for it in rws_items if not it[1]]:
            rws_excl.append({
                "product": r["product"],
                "id": r["id"],
                "url": r["url"],
                "bytes": r["bytes"],
                "exclusion_reason": "rws_no_verified_submerged_ctr_omitted",
            })
        rws_items = [it for it in rws_items if it[1]]

    shom_items, shom_excl, shom_stats = _build_shom(cat, clusters_100m, include_near_only=include_shom_near_only)
    def_excl, def_summary = _build_deferred_optional_excluded(cat)

    rws_jobs, _ = _greedy_prioritize_product(
        rws_items, is_shom=False, cat=cat, wave2_gb=shom_wave2_gb, wave3_gb=shom_wave3_gb
    )
    shom_jobs, shom_yield_curve = _greedy_prioritize_product(
        shom_items, is_shom=True, cat=cat, wave2_gb=shom_wave2_gb, wave3_gb=shom_wave3_gb
    )

    combined = sorted(
        rws_jobs + shom_jobs,
        key=lambda r: (
            r["priority_tier"],
            0 if r["product"] == "NL_RWS_BODEMHOOGTE_1M" else 1,
            r["product_priority_rank"],
            r["id"],
        ),
    )
    for rank, row in enumerate(combined, start=1):
        row["priority_rank"] = rank

    # Keep per-product `priority_rank` aligned with `combined`? Preserve both `priority_rank` (global)
    # and `product_priority_rank` (1..N within product) — both already set on shared dict references!
    excluded = rws_excl + shom_excl + def_excl

    # Strict uniqueness & safety assertions.
    ids = [r["id"] for r in combined]
    urls = [r["url"] for r in combined]
    assert len(ids) == len(set(ids)), f"Duplicate job IDs: {[k for k, v in Counter(ids).items() if v > 1][:10]}"
    assert len(urls) == len(set(urls)), f"Duplicate job URLs: {[k for k, v in Counter(urls).items() if v > 1][:10]}"
    assert all(SAFE_ID_RE.match(jid) for jid in ids), "Unsafe job ID detected"
    assert all(r["scratch_safe_15gib"] for r in combined), "Unsafe scratch job in active set"
    assert all(r["res_m"] <= 4.05 for r in combined), "Coarse >4.05m job in active set"

    # Measure verified-hit overlap against `survey_v2/jobs.jsonl`.
    def _sv2_overlap(rids_set: set[str]) -> int:
        if cat["sv2_tree"] is None:
            return 0
        cnt = 0
        for r in rids_set:
            if r not in rid_coords:
                continue
            p = shapely.Point(*rid_coords[r])
            if len(cat["sv2_tree"].query(p, predicate="intersects")) > 0:
                cnt += 1
        return cnt

    rws_ctr_rids = set().union(*(it[1] for it in rws_items)) if rws_items else set()
    shom_ctr_rids = set().union(*(it[1] for it in shom_items)) if shom_items else set()
    shom_all_wmsr_rids = {r for v in sa.values() for r in v.get("hit_rids", [])}

    jobs_sha = _write_jsonl(out_dir / "jobs.jsonl", combined)
    rws_sha = _write_jsonl(out_dir / "jobs_nl_rws_bodemhoogte_1m.jsonl", rws_jobs)
    shom_sha = _write_jsonl(out_dir / "jobs_fr_shom_litto3d_1m.jsonl", shom_jobs)
    excl_sha = _write_jsonl(out_dir / "excluded_jobs.jsonl", excluded)

    by_tier: dict[str, Any] = {}
    for t in sorted({r["priority_tier"] for r in combined}):
        sub = [r for r in combined if r["priority_tier"] == t]
        gb = sum(r["bytes"] for r in sub) / 1e9
        by_tier[str(t)] = {
            "jobs": len(sub),
            "labels": dict(Counter(r["priority_label"] for r in sub)),
            "products": dict(Counter(r["product"] for r in sub)),
            "total_gb": round(gb, 3),
            "max_mb": round(max(r["bytes"] for r in sub) / 1e6, 2),
            "sum_new_rids_greedy": sum(r["n_new_rids_greedy"] for r in sub),
            "sum_new_entities_greedy": sum(r["n_new_points_greedy"] for r in sub),
            "sum_new_clusters_100m_greedy": sum(r["n_new_clusters_100m_greedy"] for r in sub),
        }

    by_wave: dict[str, Any] = {}
    for wname in sorted({r["recommended_wave"] for r in combined}):
        sub = [r for r in combined if r["recommended_wave"] == wname]
        gb = sum(r["bytes"] for r in sub) / 1e9
        is_shom_w = all(r["product"] == "FR_SHOM_LITTO3D_1M" for r in sub)
        by_wave[wname] = {
            "jobs": len(sub),
            "products": dict(Counter(r["product"] for r in sub)),
            "total_gb": round(gb, 3),
            "sum_new_rids_greedy": sum(r["n_new_rids_greedy"] for r in sub),
            "sum_new_entities_greedy": sum(r["n_new_points_greedy"] for r in sub),
            "sum_new_clusters_100m_greedy": sum(r["n_new_clusters_100m_greedy"] for r in sub),
            "avg_rids_per_gb": round(sum(r["n_new_rids_greedy"] for r in sub) / gb, 2) if gb > 0 else 0.0,
            "modal_estimate": _estimate_modal(gb, len(sub), is_shom_7z=is_shom_w),
        }

    shom_by_group: dict[str, Any] = {}
    for r, rids, ents, cl100 in shom_items:
        g = r["provider_meta"]["group"]
        rec = shom_by_group.setdefault(g, {
            "basin": r["basin"],
            "maritime_only": r["provider_meta"]["maritime_only"],
            "license": r["license"],
            "license_status": r["license_status"],
            "active_jobs_ctr": 0,
            "active_jobs_near_only": 0,
            "total_gb_ctr": 0.0,
            "rids": set(),
            "clusters_100m": set(),
            "jobs_in_wave2": 0,
            "jobs_in_wave3": 0,
        })
        if r["n_verified_pixel_ctr"] > 0:
            rec["active_jobs_ctr"] += 1
            rec["total_gb_ctr"] += r["bytes"] / 1e9
            rec["rids"] |= rids
            rec["clusters_100m"] |= cl100
        else:
            rec["active_jobs_near_only"] += 1
        if r["priority_tier"] == 2:
            rec["jobs_in_wave2"] += 1
        elif r["priority_tier"] == 3:
            rec["jobs_in_wave3"] += 1
    shom_by_group_clean = {
        g: {
            "basin": v["basin"],
            "maritime_only": v["maritime_only"],
            "license": v["license"],
            "license_status": v["license_status"],
            "active_jobs_ctr": v["active_jobs_ctr"],
            "active_jobs_near_only": v["active_jobs_near_only"],
            "total_gb_ctr": round(v["total_gb_ctr"], 3),
            "unique_rids": len(v["rids"]),
            "unique_clusters_100m": len(v["clusters_100m"]),
            "jobs_in_wave2": v["jobs_in_wave2"],
            "jobs_in_wave3": v["jobs_in_wave3"],
        }
        for g, v in sorted(shom_by_group.items())
    }

    summary = {
        "schema": "wreck_atlas.extra_survey_v2.index_summary.v1",
        "generated_utc": datetime.now(tz=timezone.utc).isoformat(),
        "params": {
            "shom_wave2_gb": shom_wave2_gb,
            "shom_wave3_gb": shom_wave3_gb,
            "include_rws_background": include_rws_background,
            "include_shom_near_only": include_shom_near_only,
            "effective_7z_cap_bytes": EFFECTIVE_7Z_CAP,
            "effective_tif_cap_bytes": EFFECTIVE_TIF_CAP,
        },
        "inputs": {
            "unified_observations_rows": cat["obs_rows"],
            "unified_wreck_site_rows": cat["obs_ws_rows"],
            "unified_exact_wreck_site_rows": int(len(cat["obs_ex"])),
            "unified_observations_sha256": _sha256_file(UNIFIED_OBS),
            "survey_v2_jobs_sha256": _sha256_file(SURVEY_V2_JOBS) if SURVEY_V2_JOBS.is_file() else None,
        },
        "outputs": {
            "jobs.jsonl": {"rows": len(combined), "sha256": jobs_sha},
            "jobs_nl_rws_bodemhoogte_1m.jsonl": {"rows": len(rws_jobs), "sha256": rws_sha},
            "jobs_fr_shom_litto3d_1m.jsonl": {"rows": len(shom_jobs), "sha256": shom_sha},
            "excluded_jobs.jsonl": {"rows": len(excluded), "sha256": excl_sha},
        },
        "overlap_with_survey_v2": {
            "rws_verified_ctr_rids_in_survey_v2": _sv2_overlap(rws_ctr_rids),
            "shom_verified_ctr_rids_in_survey_v2": _sv2_overlap(shom_ctr_rids),
        },
        "rws_summary": {
            **rws_stats,
            "unique_verified_ctr_rids": len(rws_ctr_rids),
            "unique_verified_ctr_linked_entities": len({cat["lk_wid"][r] for r in rws_ctr_rids if r in cat["lk_wid"]}),
            "unique_verified_ctr_clusters_50m": len({clusters_50m.get(r, r) for r in rws_ctr_rids}),
            "unique_verified_ctr_clusters_100m": len({clusters_100m.get(r, r) for r in rws_ctr_rids}),
            "by_source": dict(Counter(cat["obs_meta"][r]["source"] for r in rws_ctr_rids if r in cat["obs_meta"]).most_common()),
        },
        "shom_summary": {
            **shom_stats,
            "total_gb_active_ctr": round(sum(r["bytes"] for r in shom_jobs if r["n_verified_pixel_ctr"] > 0) / 1e9, 3),
            "total_gb_active_near_only": round(sum(r["bytes"] for r in shom_jobs if r["n_verified_pixel_ctr"] == 0) / 1e9, 3),
            "unique_verified_ctr_rids_eligible": len(shom_ctr_rids),
            "unique_verified_ctr_rids_all_wmsr_incl_oversize": len(shom_all_wmsr_rids),
            "unique_verified_ctr_linked_entities_eligible": len({cat["lk_wid"][r] for r in shom_ctr_rids if r in cat["lk_wid"]}),
            "unique_verified_ctr_clusters_50m_eligible": len({clusters_50m.get(r, r) for r in shom_ctr_rids}),
            "unique_verified_ctr_clusters_100m_eligible": len({clusters_100m.get(r, r) for r in shom_ctr_rids}),
            "by_source_eligible": dict(Counter(cat["obs_meta"][r]["source"] for r in shom_ctr_rids if r in cat["obs_meta"]).most_common()),
            "core_strict_open_rids_eligible": sum(1 for r in shom_ctr_rids if (cat["obs_meta"].get(r) or {}).get("core_strict_open")),
        },
        "shom_yield_curve": shom_yield_curve,
        "shom_by_group": shom_by_group_clean,
        "by_tier": by_tier,
        "by_wave": by_wave,
        "excluded_reasons": dict(Counter(f"{e.get('product')}:{e.get('exclusion_reason')}" for e in excluded).most_common()),
        "deferred_optional_sources": def_summary,
    }
    (out_dir / "index_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--shom-wave2-gb", type=float, default=30.0)
    parser.add_argument("--shom-wave3-gb", type=float, default=100.0)
    parser.add_argument("--no-rws-background", action="store_true")
    parser.add_argument("--no-shom-near-only", action="store_true")
    args = parser.parse_args()
    summary = build(
        out_dir=args.out_dir,
        shom_wave2_gb=args.shom_wave2_gb,
        shom_wave3_gb=args.shom_wave3_gb,
        include_rws_background=not args.no_rws_background,
        include_shom_near_only=not args.no_shom_near_only,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
