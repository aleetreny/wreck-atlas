"""Build prioritized, overlap-aware, deduplicated non-NOAA survey job index (GOAL_SPEC_V2 §1.3).

Inputs (all read-only):
    - data/raw/uk_survey/ea_index_{0,2000,4000}.json  (4,213 UK EA multibeam tiles)
    - data/raw/uk_survey/uk_os_OSTN15_NTv2_OSGBtoETRS.tif (optional, improves UK WGS84->27700)
    - data/interim/uk_survey/manifest.json            (already-processed EA PM_1531)
    - data/raw/mbes/{ie,au}_*.zip{,.json}             (already-processed INFOMAR / AusSeabed)
    - data/raw/survey_v2/                             (pre-fetched metadata caches)
    - data/interim/public_points.parquet
    - data/interim/linked.parquet
    - data/interim/observations.parquet               (only MASS / external_fr_shom extra tally)
    - data/raw/regional/nz_linz/layer_*.geojson       (412 LINZ wrecks, CC BY 4.0)
    - data/raw/regional/nz_linz/hulks/layer_*.geojson (13 LINZ hulks, kept strictly separate)

Outputs (under data/interim/survey_v2/):
    - jobs.jsonl                (one row per new download unit, sorted by priority)
    - excluded_jobs.jsonl       (already-processed, oversize, coarse, failed-HEAD, etc.)
    - ea_4213_tile_audit.csv.gz (all 4,213 EA UK features with exact intersection counts)
    - index_summary.json        (aggregate metrics for research/audits/SURVEY_V2.md)
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pyproj
import shapely
from shapely.geometry import box, shape

RAW_V2 = Path("data/raw/survey_v2")
RAW_EA = Path("data/raw/uk_survey")
RAW_MBES = Path("data/raw/mbes")
RAW_NZ_LINZ = Path("data/raw/regional/nz_linz")
EA_MANIFEST = Path("data/interim/uk_survey/manifest.json")
OUT_DIR = Path("data/interim/survey_v2")

PUBLIC_POINTS = Path("data/interim/public_points.parquet")
LINKED_POINTS = Path("data/interim/linked.parquet")
OBS_POINTS = Path("data/interim/observations.parquet")

SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")
RES_RE = re.compile(r"(?:^|(?<![0-9a-z]))(\d+(?:[._]\d+)?)\s*(cm|m)(?![0-9a-z])", re.IGNORECASE)
OS_QUAD_RE = re.compile(r"^([A-Z]{2})(\d)(\d)(sw|se|nw|ne)$", re.IGNORECASE)

MAX_ZIP_BYTES = 6 * 1024**3   # Fits in 15 GiB Modal scratch alongside extracted member + output.
MAX_TIF_BYTES = 9 * 1024**3

OGL_URL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
CCBY4_URL = "https://creativecommons.org/licenses/by/4.0/"

CREDITS = {
    "UK_EA": (
        "© Environment Agency copyright and/or database right. Contains public sector "
        "information licensed under the Open Government Licence v3.0."
    ),
    "UK_EA_SURFZONE": (
        "Environment Agency SurfZone DEM 2019 (blended LIDAR, nearshore multibeam SONAR "
        "including NNRCMP/Regional Coastal Monitoring Programmes, and void patch fill). "
        "© Environment Agency copyright and/or database right. Open Government Licence v3.0."
    ),
    "INFOMAR": (
        "Adapted from INFOMAR. Contains Irish Public Sector Data (Geological Survey Ireland "
        "& Marine Institute) licensed under a Creative Commons Attribution 4.0 International "
        "(CC BY 4.0) licence."
    ),
    "AUSSEABED": (
        "AusSeabed / Geoscience Australia & contributing custodians. Licensed under "
        "Creative Commons Attribution 4.0 International (CC BY 4.0)."
    ),
    "NZ_COASTAL": (
        "Toitū Te Whenua Land Information New Zealand (LINZ) 3D Coastal Mapping Programme, "
        "licensed under Creative Commons Attribution 4.0 International (CC BY 4.0)."
    ),
}

# Position quality labels considered coarse / approximate / unconfirmed (excluded from `n_points_exact`).
COARSE_POS_QUALITY_SUBSTRINGS = (
    "1km",
    "5km",
    "named location",
    "general location",
    "approximate",
    "unreliable",
    "location_unconfirmed",
    "corner of kilometre",
    "not recorded",
)


def _safe_id(text: str, max_len: int = 120) -> str:
    s = SAFE_RE.sub("_", text).strip("_.-")
    return s[:max_len] or "unit"


def _is_exact_quality(source: str, pq: Any) -> bool:
    if pq is None or (isinstance(pq, float) and math.isnan(pq)):
        # UKHO / INFOMAR / ENC / AWOIS charted nulls are positional chart fixes unless flagged.
        return source in {"UKHO", "INFOMAR", "ENC", "AWOIS", "HERITAGE", "NHLE", "NZ_LINZ"}
    s = str(pq).strip().lower()
    if not s:
        return source in {"UKHO", "INFOMAR", "ENC", "AWOIS", "HERITAGE", "NHLE", "NZ_LINZ"}
    return not any(sub in s for sub in COARSE_POS_QUALITY_SUBSTRINGS)


def _os_quad_to_5k(ref: str) -> str:
    m = OS_QUAD_RE.match(ref.strip())
    if not m:
        return ref.strip().upper()
    sq, e1, n1, quad = m.groups()
    de = 5 if quad.lower() in {"se", "ne"} else 0
    dn = 5 if quad.lower() in {"nw", "ne"} else 0
    return f"{sq.upper()}{e1}{de}{n1}{dn}"


def _parse_res_m(text: str) -> float | None:
    if not text:
        return None
    vals = []
    for m in RES_RE.finditer(text.lower()):
        v = float(m.group(1).replace("_", "."))
        if m.group(2).lower() == "cm":
            v /= 100.0
        if 0.05 <= v <= 1000.0:
            vals.append(v)
    return min(vals) if vals else None


def _parse_year(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and not math.isnan(val):
        y = int(val)
        return y if 1900 <= y <= 2100 else None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def _norm_lon(lon: float) -> float:
    return ((lon + 180.0) % 360.0) - 180.0


def _geom_area_km2_wgs84(geom: shapely.Geometry) -> float:
    if geom is None or geom.is_empty:
        return 0.0
    c = geom.centroid
    lat_r = math.radians(max(-85.0, min(85.0, c.y)))
    kx = 111.320 * math.cos(lat_r)
    ky = 110.574
    return float(geom.area) * kx * ky


def _load_geojson_geom(path: Path) -> shapely.Geometry | None:
    gj = json.loads(path.read_bytes())
    t = gj.get("type")
    if t == "FeatureCollection":
        geoms = [shapely.make_valid(shape(f["geometry"])) for f in gj.get("features", []) if f.get("geometry")]
        return shapely.unary_union(geoms) if geoms else None
    if t == "Feature":
        return shapely.make_valid(shape(gj["geometry"])) if gj.get("geometry") else None
    return shapely.make_valid(shape(gj))


def _uk_basin(lon: float, lat: float) -> str:
    if lat < 51.35 and lon > -6.5:
        return "uk_channel"
    if lon < -2.2:
        return "uk_irish_celtic"
    if lat > 55.6:
        return "uk_scotland"
    return "uk_north_sea"


def _ie_basin(lon: float, lat: float) -> str:
    if lat >= 54.4:
        return "ireland_north"
    if lon >= -6.9 and lat >= 52.0:
        return "ireland_east"
    if lat < 52.5:
        return "ireland_south"
    return "ireland_west"


def _au_basin(lon: float, lat: float, title: str = "") -> str:
    t = title.lower()
    if lat < -55.0:
        return "antarctica"
    if lat < -39.3 or "tasmania" in t or "hobart" in t or "flinders" in t or "banks strait" in t:
        return "au_tasmania"
    if lon >= 149.5 and -37.6 <= lat <= -28.0:
        return "au_sydney_nsw"
    if 140.9 <= lon < 149.8 and -39.5 <= lat <= -37.2:
        return "au_victoria"
    if lon >= 141.0 and lat > -28.2:
        return "au_queensland"
    if 129.0 <= lon < 141.0 and lat <= -26.0:
        return "au_south_australia"
    if 129.0 <= lon < 141.0 and lat > -26.0:
        return "au_northern_territory"
    if lon < 129.0 and lat <= -26.0:
        return "au_fremantle_wa_south"
    if lon < 129.0 and lat > -26.0:
        return "au_wa_north"
    return "au_other"


def _nz_basin(region_slug: str) -> str:
    m = {
        "northland": "nz_northland",
        "auckland": "nz_auckland",
        "waikato": "nz_waikato",
        "bay-of-plenty": "nz_bay_of_plenty",
        "gisborne": "nz_gisborne",
        "taranaki": "nz_taranaki",
        "manawatu-whanganui": "nz_manawatu",
        "wellington": "nz_wellington",
        "nelson": "nz_nelson_tasman",
        "tasman": "nz_nelson_tasman",
        "west-coast": "nz_west_coast",
        "otago": "nz_otago",
        "southland": "nz_southland",
    }
    return m.get(region_slug.lower(), f"nz_{_safe_id(region_slug, 24)}")


def _load_catalogs() -> dict[str, Any]:
    """Load all admitted wreck points (read-only) with STRtrees in WGS84 and EPSG:27700."""
    ostn_dir = RAW_EA.resolve()
    if (ostn_dir / "uk_os_OSTN15_NTv2_OSGBtoETRS.tif").is_file():
        pyproj.datadir.append_data_dir(str(ostn_dir))
    tr_uk = pyproj.Transformer.from_crs(4326, 27700, always_xy=True)
    # Trigger transform once to record whether OSTN15 is active.
    tr_uk.transform(-1.0, 51.0)
    ostn_active = "OSTN15" in str(tr_uk.get_last_used_operation().definition)

    # 1. Public points (wave-3 reference snapshot, 78,425 rows).
    pp = pd.read_parquet(PUBLIC_POINTS, columns=["source", "source_id", "lat", "lon"]).dropna(subset=["lat", "lon"]).copy()
    pp["lon"] = pp["lon"].map(_norm_lon)
    pp["source_id"] = pp["source_id"].astype(str)
    pp["key"] = pp["source"] + "|" + pp["source_id"]
    pp_tree = shapely.STRtree(shapely.points(pp.lon.values, pp.lat.values))

    pp_uk = pp[pp.lon.between(-10.0, 4.0) & pp.lat.between(48.5, 62.0)].reset_index(drop=True)
    pp_uk["x"], pp_uk["y"] = tr_uk.transform(pp_uk.lon.values, pp_uk.lat.values)
    pp_uk_tree = shapely.STRtree(shapely.points(pp_uk.x.values, pp_uk.y.values))

    # 2. Linked admitted catalog (135,933 rows, 22 sources, excludes disputed third-party coords).
    lk = pd.read_parquet(
        LINKED_POINTS,
        columns=["source", "source_id", "lat", "lon", "wreck_id", "position_quality"],
    ).dropna(subset=["lat", "lon"]).copy()
    lk["lon"] = lk["lon"].map(_norm_lon)
    lk["source_id"] = lk["source_id"].astype(str)
    lk["entity_id"] = "lk:" + lk["wreck_id"].astype(str)
    lk["is_exact"] = [_is_exact_quality(s, q) for s, q in zip(lk["source"], lk["position_quality"], strict=True)]

    # 3. NZ LINZ (412 CC BY 4.0 wrecks across 11 layers; 13 hulks kept strictly separate).
    nz_rows = []
    nz_manifest = json.loads((RAW_NZ_LINZ / "MANIFEST.json").read_bytes())
    for layer in nz_manifest["layers"]:
        lid = layer["layer_id"]
        gj = json.loads((RAW_NZ_LINZ / layer["file"]).read_bytes())
        for idx, feat in enumerate(gj["features"]):
            if not feat.get("geometry"):
                continue
            g = shapely.make_valid(shape(feat["geometry"])).centroid
            lon = _norm_lon(float(g.x))
            lat = float(g.y)
            # Group identical ~10 m locations across overlapping chart scales (1:4k..1:1.5M)
            # so `n_points` does not quadruple-count the same charted wreck.
            loc_key = f"nzloc:{round(lon, 4):.4f}_{round(lat, 4):.4f}"
            nz_rows.append({
                "source": "NZ_LINZ",
                "source_id": f"{lid}_{idx}",
                "lat": lat,
                "lon": lon,
                "wreck_id": loc_key,
                "position_quality": "chart_point",
                "entity_id": loc_key,
                "is_exact": True,
            })
    nz_df = pd.DataFrame(nz_rows)

    adm = pd.concat([lk, nz_df], ignore_index=True)
    adm_tree = shapely.STRtree(shapely.points(adm.lon.values, adm.lat.values))

    adm_uk = adm[adm.lon.between(-10.0, 4.0) & adm.lat.between(48.5, 62.0)].reset_index(drop=True)
    adm_uk["x"], adm_uk["y"] = tr_uk.transform(adm_uk.lon.values, adm_uk.lat.values)
    adm_uk_tree = shapely.STRtree(shapely.points(adm_uk.x.values, adm_uk.y.values))

    # 4. NZ LINZ hulks (13 records, kept strictly separate per GOAL_SPEC_V2 §1.1 item 9).
    hulk_rows = []
    for fn in sorted((RAW_NZ_LINZ / "hulks").glob("layer_*.geojson")):
        lid = fn.stem.split("_")[1]
        for idx, feat in enumerate(json.loads(fn.read_bytes())["features"]):
            if not feat.get("geometry"):
                continue
            g = shapely.make_valid(shape(feat["geometry"])).centroid
            hulk_rows.append({"id": f"hulk_{lid}_{idx}", "lon": _norm_lon(float(g.x)), "lat": float(g.y)})
    hulk_df = pd.DataFrame(hulk_rows)
    hulk_tree = shapely.STRtree(shapely.points(hulk_df.lon.values, hulk_df.lat.values)) if len(hulk_df) else None

    # 5. Extra GOAL_SPEC_V2 §1.1 share-alike/public sources (MASS + FR SHOM) — informational only.
    obs = pd.read_parquet(
        OBS_POINTS,
        columns=["source", "source_id", "lat", "lon"],
        filters=[("source", "in", ["MASS", "external_fr_shom"])],
    ).dropna(subset=["lat", "lon"]).copy()
    obs["lon"] = obs["lon"].map(_norm_lon)
    obs_tree = shapely.STRtree(shapely.points(obs.lon.values, obs.lat.values)) if len(obs) else None

    obs_uk = obs[obs.lon.between(-10.0, 4.0) & obs.lat.between(48.5, 62.0)].reset_index(drop=True)
    if len(obs_uk):
        obs_uk["x"], obs_uk["y"] = tr_uk.transform(obs_uk.lon.values, obs_uk.lat.values)
    obs_uk_tree = shapely.STRtree(shapely.points(obs_uk.x.values, obs_uk.y.values)) if len(obs_uk) else None

    return {
        "ostn15_active": ostn_active,
        "tr_uk": tr_uk,
        "tr_uk_inv": pyproj.Transformer.from_crs(27700, 4326, always_xy=True),
        "pp": pp, "pp_tree": pp_tree,
        "pp_uk": pp_uk, "pp_uk_tree": pp_uk_tree,
        "adm": adm, "adm_tree": adm_tree,
        "adm_uk": adm_uk, "adm_uk_tree": adm_uk_tree,
        "nz_df": nz_df,
        "hulk_df": hulk_df, "hulk_tree": hulk_tree,
        "obs": obs, "obs_tree": obs_tree,
        "obs_uk": obs_uk, "obs_uk_tree": obs_uk_tree,
    }


def _already_processed() -> dict[str, set[str]]:
    ea_urls: set[str] = set()
    ea_asc: set[str] = set()
    if EA_MANIFEST.is_file():
        m = json.loads(EA_MANIFEST.read_bytes())
        ea_urls = {v["url"].rstrip("/") for v in m.get("archives", {}).values() if v.get("url")}
        ea_asc = {k.lower() for k in m.get("selected", {}).keys()}

    ie_ids = {p.stem[3:] for p in RAW_MBES.glob("ie_*.zip")}
    ie_urls: set[str] = set()
    for p in RAW_MBES.glob("ie_*.zip.json"):
        ie_urls.add(json.loads(p.read_bytes()).get("url", "").rstrip("/"))

    au_stems = {p.stem[3:] for p in RAW_MBES.glob("au_*.zip")}
    au_urls: set[str] = set()
    au_basenames: set[str] = set()
    for p in RAW_MBES.glob("au_*.zip.json"):
        u = json.loads(p.read_bytes()).get("url", "").rstrip("/")
        if u:
            au_urls.add(u)
            au_basenames.add(u.split("/")[-1].lower())
    return {
        "ea_urls": ea_urls,
        "ea_asc": ea_asc,
        "ie_ids": ie_ids,
        "ie_urls": ie_urls,
        "au_stems": au_stems,
        "au_urls": au_urls,
        "au_basenames": au_basenames,
    }


def _intersect_wgs84(geom: shapely.Geometry, cat: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    pp_idx = cat["pp_tree"].query(geom, predicate="intersects")
    adm_idx = cat["adm_tree"].query(geom, predicate="intersects")
    hulk_idx = cat["hulk_tree"].query(geom, predicate="intersects") if cat["hulk_tree"] is not None else []
    obs_idx = cat["obs_tree"].query(geom, predicate="intersects") if cat["obs_tree"] is not None else []

    pp_keys = set(cat["pp"]["key"].iloc[pp_idx].tolist()) if len(pp_idx) else set()
    if len(adm_idx):
        sub = cat["adm"].iloc[adm_idx]
        ent_all = set(sub["entity_id"].tolist())
        ent_exact = set(sub.loc[sub["is_exact"], "entity_id"].tolist())
        by_src = dict(Counter(sub["source"].tolist()).most_common())
        n_rows = int(len(sub))
        n_linz = int(by_src.get("NZ_LINZ", 0))
    else:
        ent_all, ent_exact, by_src, n_rows, n_linz = set(), set(), {}, 0, 0

    counts = {
        "n_points": len(ent_all),
        "n_points_exact": len(ent_exact),
        "n_public_points": len(pp_keys),
        "n_admitted_rows": n_rows,
        "n_nz_linz": n_linz,
        "n_nz_hulks": int(len(hulk_idx)),
        "n_v2_extra_points": int(len(obs_idx)),
        "n_by_source": by_src,
    }
    return counts, ent_all


def _intersect_uk(geom_27700: shapely.Geometry, cat: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    pp_idx = cat["pp_uk_tree"].query(geom_27700, predicate="intersects")
    adm_idx = cat["adm_uk_tree"].query(geom_27700, predicate="intersects")
    obs_idx = cat["obs_uk_tree"].query(geom_27700, predicate="intersects") if cat["obs_uk_tree"] is not None else []

    pp_keys = set(cat["pp_uk"]["key"].iloc[pp_idx].tolist()) if len(pp_idx) else set()
    if len(adm_idx):
        sub = cat["adm_uk"].iloc[adm_idx]
        ent_all = set(sub["entity_id"].tolist())
        ent_exact = set(sub.loc[sub["is_exact"], "entity_id"].tolist())
        by_src = dict(Counter(sub["source"].tolist()).most_common())
        n_rows = int(len(sub))
    else:
        ent_all, ent_exact, by_src, n_rows = set(), set(), {}, 0

    counts = {
        "n_points": len(ent_all),
        "n_points_exact": len(ent_exact),
        "n_public_points": len(pp_keys),
        "n_admitted_rows": n_rows,
        "n_nz_linz": 0,
        "n_nz_hulks": 0,
        "n_v2_extra_points": int(len(obs_idx)),
        "n_by_source": by_src,
    }
    return counts, ent_all


def _build_uk_ea(cat: dict[str, Any], done: dict[str, set[str]]) -> tuple[list[tuple[dict, set[str]]], list[dict], list[dict], set[str]]:
    feats = []
    for p in sorted(RAW_EA.glob("ea_index_*.json")):
        feats.extend(json.loads(p.read_bytes())["features"])
    assert len(feats) == 4213, f"Expected 4213 EA features, got {len(feats)}"

    by_unit: dict[tuple[str, int, str, str], list[tuple[dict, shapely.Geometry]]] = defaultdict(list)
    tile_audit_rows: list[dict] = []

    for f in feats:
        pr = f["properties"]
        g = shapely.make_valid(shape(f["geometry"]))
        st = pr["srvy_type"]
        yr = int(pr["year"])
        res_str = str(pr["resolution"]).strip()
        ref5 = str(pr["os_ref_5k"]).strip().upper()
        slug = "bathymetry_coastal_multibeam" if st == "COASTAL MULTIBEAM" else "bathymetry_riverine_multibeam"
        url = f"https://environment.data.gov.uk/tiles/collections/survey/{slug}/{yr}/{res_str}/{ref5}"
        unit_id = f"uk_ea_{'c' if st == 'COASTAL MULTIBEAM' else 'r'}_{yr}_{res_str.replace('.', 'p')}m_{ref5}"
        is_done = url in done["ea_urls"]
        counts, _ = _intersect_uk(g, cat)
        tile_audit_rows.append({
            "objectid": pr["objectid"],
            "filename": pr["filename"],
            "project_id": pr["project_id"],
            "srvy_type": st,
            "year": yr,
            "resolution_m": float(res_str),
            "os_ref": pr.get("os_ref"),
            "os_ref_5k": ref5,
            "coverage": pr.get("coverage"),
            "latest": pr.get("latest"),
            "area_km2": round(float(g.area) * 1e-6, 6),
            "n_points": counts["n_points"],
            "n_points_exact": counts["n_points_exact"],
            "n_public_points": counts["n_public_points"],
            "n_ukho": counts["n_by_source"].get("UKHO", 0),
            "unit_id": unit_id,
            "already_processed": is_done,
        })
        by_unit[(st, yr, res_str, ref5)].append((pr, g))

    # Track newest year per (srvy_type, os_ref_5k) to flag older repeat epochs.
    newest_year_by_5k: dict[tuple[str, str], int] = {}
    for (st, yr, _, ref5) in by_unit:
        newest_year_by_5k[(st, ref5)] = max(yr, newest_year_by_5k.get((st, ref5), 0))

    active: list[tuple[dict, set[str]]] = []
    excluded: list[dict] = []
    done_ents: set[str] = set()
    tr_inv = cat["tr_uk_inv"]

    for (st, yr, res_str, ref5), items in sorted(by_unit.items()):
        is_coastal = st == "COASTAL MULTIBEAM"
        slug = "bathymetry_coastal_multibeam" if is_coastal else "bathymetry_riverine_multibeam"
        url = f"https://environment.data.gov.uk/tiles/collections/survey/{slug}/{yr}/{res_str}/{ref5}"
        unit_id = f"uk_ea_{'c' if is_coastal else 'r'}_{yr}_{res_str.replace('.', 'p')}m_{ref5}"
        union_g = shapely.unary_union([g for _, g in items])
        counts, ent_set = _intersect_uk(union_g, cat)
        minx, miny, maxx, maxy = union_g.bounds
        w, s = tr_inv.transform(minx, miny)
        e, n = tr_inv.transform(maxx, maxy)
        clon, clat = 0.5 * (w + e), 0.5 * (s + n)
        is_latest_epoch = yr == newest_year_by_5k[(st, ref5)]
        fnames = sorted({str(pr["filename"]) for pr, _ in items if pr.get("filename")})
        projects = sorted({str(pr["project_id"]) for pr, _ in items if pr.get("project_id")})
        covs = sorted({str(pr.get("coverage") or "") for pr, _ in items if pr.get("coverage")})
        # Check if any PM_1531 ASC member was missed due to transient Defra corruption.
        row = {
            "product": "UK_EA_COASTAL" if is_coastal else "UK_EA_RIVERINE",
            "id": unit_id,
            "basin": _uk_basin(clon, clat),
            "url": url,
            **counts,
            "n_infomar_linked_wrecks": 0,
            "res_m": float(res_str),
            "source_kind": "multibeam",
            "format": "zip",
            "default_crs": "EPSG:27700",
            "vertical_datum": "Ordnance Datum Newlyn",
            "vertical_sign": "elevation_up",
            "bytes": None,  # Defra dynamic ZIP endpoint omits Content-Length and rejects HEAD (405).
            "checksum": None,
            "area_km2": round(float(union_g.area) * 1e-6, 4),
            "bbox_wgs84": [round(w, 6), round(s, 6), round(e, 6), round(n, 6)],
            "year": yr,
            "year_end": yr,
            "is_latest_epoch_for_tile": is_latest_epoch,
            "overlaps_finer_or_newer": not is_latest_epoch,
            "already_processed": url in done["ea_urls"],
            "scratch_safe_15gib": True,
            "license": "OGL-3.0",
            "license_status": "verified_open",
            "core_strict_open": True,
            "license_url": OGL_URL,
            "credit": CREDITS["UK_EA"],
            "filenames": fnames,
            "provider_meta": {
                "srvy_type": st,
                "os_ref_5k": ref5,
                "project_ids": projects,
                "n_index_rows": len(items),
                "n_unique_filenames": len(fnames),
                "coverage_types": covs,
                "has_missing_ext_filename": any("." not in fn for fn in fnames),
                "index_latest_flag_any": any(str(pr.get("latest", "")).lower() == "yes" for pr, _ in items),
            },
        }
        if row["already_processed"]:
            done_ents.update(ent_set)
            excluded.append({**row, "exclusion_reason": "already_processed_ea_pm1531"})
        else:
            active.append((row, ent_set))
    return active, excluded, tile_audit_rows, done_ents


def _build_uk_surfzone(cat: dict[str, Any]) -> tuple[list[tuple[dict, set[str]]], list[dict]]:
    feats = json.loads((RAW_V2 / "ea_surfzone_mbes_2019.geojson").read_bytes())["features"]
    by_ref: dict[str, list[tuple[dict, shapely.Geometry]]] = defaultdict(list)
    for f in feats:
        by_ref[str(f["properties"]["os_ref"]).strip()].append((f["properties"], shapely.make_valid(shape(f["geometry"]))))

    active: list[tuple[dict, set[str]]] = []
    excluded: list[dict] = []
    tr_inv = cat["tr_uk_inv"]
    for ref, items in sorted(by_ref.items()):
        ref5 = _os_quad_to_5k(ref)
        url = f"https://environment.data.gov.uk/tiles/collections/survey/surfzone_dem_2019/2019/2/{ref5}"
        unit_id = f"uk_ea_surfzone_2019_2m_{ref5}"
        union_g = shapely.unary_union([g for _, g in items])
        counts, ent_set = _intersect_uk(union_g, cat)
        minx, miny, maxx, maxy = union_g.bounds
        w, s = tr_inv.transform(minx, miny)
        e, n = tr_inv.transform(maxx, maxy)
        clon, clat = 0.5 * (w + e), 0.5 * (s + n)
        srcs = sorted({str(pr.get("source") or "") for pr, _ in items if pr.get("source")})
        yrs = [int(pr["year"]) for pr, _ in items if pr.get("year") is not None]
        row = {
            "product": "UK_EA_SURFZONE_2019",
            "id": unit_id,
            "basin": _uk_basin(clon, clat),
            "url": url,
            **counts,
            "n_infomar_linked_wrecks": 0,
            "res_m": 2.0,
            "source_kind": "blended_mbes_lidar_voidfilled",
            "format": "zip",
            "default_crs": "EPSG:27700",
            "vertical_datum": "Ordnance Datum Newlyn",
            "vertical_sign": "elevation_up",
            "bytes": None,
            "checksum": None,
            "area_km2": round(float(union_g.area) * 1e-6, 4),
            "bbox_wgs84": [round(w, 6), round(s, 6), round(e, 6), round(n, 6)],
            "year": min(yrs) if yrs else 2019,
            "year_end": max(yrs) if yrs else 2019,
            "is_latest_epoch_for_tile": True,
            "overlaps_finer_or_newer": False,
            "already_processed": False,
            "scratch_safe_15gib": True,
            "license": "OGL-3.0",
            "license_status": "verified_open",
            "core_strict_open": True,
            "license_url": OGL_URL,
            "credit": CREDITS["UK_EA_SURFZONE"],
            "provider_meta": {
                "os_ref_quad": ref,
                "os_ref_5k": ref5,
                "mbes_sources": srcs,
                "includes_nnrcmp_cco": any("coastal monitoring" in s.lower() for s in srcs),
                "n_mbes_polys": len(items),
                "note": "Counts reflect strict intersection with Multi-Beam SONAR provenance polygons only (not LIDAR/void-fill).",
            },
        }
        if counts["n_points"] == 0 and counts["n_public_points"] == 0:
            excluded.append({**row, "exclusion_reason": "surfzone_zero_wreck_blended_tile"})
        else:
            active.append((row, ent_set))
    return active, excluded


def _build_infomar(cat: dict[str, Any], done: dict[str, set[str]]) -> tuple[list[tuple[dict, set[str]]], list[dict], set[str]]:
    legs = json.loads((RAW_V2 / "infomar_legs.geojson").read_bytes())["features"]
    heads_by_url = {h["url"].rstrip("/"): h for h in json.loads((RAW_V2 / "infomar_head.json").read_bytes())}
    sw = json.loads((RAW_V2 / "infomar_shipwrecks.json").read_bytes()).get("features", [])
    sw_by_sid = Counter(str(f["attributes"].get("SURVEY_ID") or "").strip() for f in sw if f["attributes"].get("SURVEY_ID"))

    by_url: dict[str, list[tuple[dict, shapely.Geometry]]] = defaultdict(list)
    excluded: list[dict] = []
    for f in legs:
        pr = f["properties"]
        sid = str(pr.get("SURVEY_ID") or "").strip()
        oid = pr.get("OBJECTID")
        url = str(pr.get("GRID_URL") or "").strip().rstrip("/")
        if not url.startswith("http"):
            excluded.append({
                "product": "INFOMAR",
                "id": f"infomar_{_safe_id(sid)}_{oid}",
                "basin": "ireland_other",
                "url": url,
                "n_points": 0,
                "exclusion_reason": f"no_grid_url:{pr.get('GRIDSTATUS')}",
            })
            continue
        if not f.get("geometry"):
            continue
        g = shapely.make_valid(shape(f["geometry"]))
        if g.is_empty:
            continue
        by_url[url].append((pr, g))

    sid_counts = Counter(str(items[0][0].get("SURVEY_ID") or "").strip() for items in by_url.values())
    active: list[tuple[dict, set[str]]] = []
    done_ents: set[str] = set()
    used_ids: set[str] = set()

    for url, items in sorted(by_url.items()):
        pr = items[0][0]
        sids = sorted({str(p.get("SURVEY_ID") or "").strip() for p, _ in items if p.get("SURVEY_ID")})
        sid = sids[0] if sids else "unknown"
        basename = url.split("/")[-1]
        res_m = _parse_res_m(basename)
        g = shapely.unary_union([geom for _, geom in items])
        minx, miny, maxx, maxy = g.bounds
        clon, clat = 0.5 * (minx + maxx), 0.5 * (miny + maxy)
        counts, ent_set = _intersect_wgs84(g, cat)
        h = heads_by_url.get(url)
        nbytes = h.get("bytes") if h else None
        h_status = h.get("status") if h else None
        is_done = (url in done["ie_urls"]) or any(s in done["ie_ids"] for s in sids)
        gs = str(pr.get("GRIDSTATUS") or "")
        default_crs = "EPSG:32629"
        if "U30N" in gs or "U30N" in url.upper():
            default_crs = "EPSG:32630"
        elif "U28N" in gs or "U28N" in url.upper():
            default_crs = "EPSG:32628"
        elif "WGS84" in gs:
            default_crs = "EPSG:4326"
        is_lidar = ("lidar" in basename.lower()) or sid.lower().startswith("li_") or ("lidar" in str(pr.get("VESSELNAME") or "").lower())
        scratch_ok = (nbytes is None) or (nbytes <= MAX_ZIP_BYTES)

        if sid_counts[sid] > 1:
            stem = re.sub(r"\.zip$", "", basename, flags=re.I)
            uid_base = f"infomar_{_safe_id(stem, 72)}"
        else:
            uid_base = f"infomar_{_safe_id(sid, 72)}"
        uid = uid_base
        if uid in used_ids:
            uid = f"{uid_base[:63]}_{hashlib.sha256(url.encode()).hexdigest()[:8]}"
        used_ids.add(uid)

        row = {
            "product": "INFOMAR",
            "id": uid,
            "basin": _ie_basin(clon, clat),
            "url": url,
            **counts,
            "n_infomar_linked_wrecks": int(sum(sw_by_sid.get(s, 0) for s in sids)),
            "res_m": res_m,
            "source_kind": "topobathy_lidar" if is_lidar else "multibeam",
            "format": "zip",
            "default_crs": default_crs,
            "vertical_datum": "Lowest Astronomical Tide (LAT)",
            "vertical_sign": "elevation_up",
            "bytes": nbytes,
            "checksum": None,
            "area_km2": round(_geom_area_km2_wgs84(g), 3),
            "bbox_wgs84": [round(minx, 6), round(miny, 6), round(maxx, 6), round(maxy, 6)],
            "year": _parse_year(pr.get("SURVEYYEAR")),
            "year_end": _parse_year(pr.get("SURVEYYEAR")),
            "is_latest_epoch_for_tile": True,
            "overlaps_finer_or_newer": False,
            "already_processed": is_done,
            "scratch_safe_15gib": scratch_ok,
            "license": "CC-BY-4.0",
            "license_status": "verified_open",
            "core_strict_open": True,
            "license_url": CCBY4_URL,
            "credit": CREDITS["INFOMAR"],
            "provider_meta": {
                "survey_id": sid,
                "survey_ids": sids,
                "n_leg_rows": len(items),
                "vessel": pr.get("VESSELNAME"),
                "project": pr.get("PROJECT"),
                "collector": pr.get("COLLECTOR"),
                "iho_stand": pr.get("IHO_STAND"),
                "gridstatus": gs,
                "bs_url": pr.get("BS_URL") if str(pr.get("BS_URL") or "").startswith("http") else None,
                "head_status": h_status,
                "note_deflate64": "INFOMAR/GSI ZIPs may use Deflate64 (method 9); install zipfile-deflate64.",
            },
        }
        if is_done:
            done_ents.update(ent_set)
            excluded.append({**row, "exclusion_reason": "already_processed_infomar"})
        elif res_m is not None and res_m > 10.0:
            excluded.append({**row, "exclusion_reason": f"coarse_resolution_{res_m}m_gt_10m"})
        elif h_status is not None and h_status != 200:
            excluded.append({**row, "exclusion_reason": f"http_head_status_{h_status}"})
        elif not scratch_ok:
            excluded.append({**row, "exclusion_reason": f"exceeds_15gib_scratch_cap_{nbytes}_bytes"})
        else:
            active.append((row, ent_set))
    return active, excluded, done_ents


def _build_ausseabed(cat: dict[str, Any], done: dict[str, set[str]]) -> tuple[list[tuple[dict, set[str]]], list[dict], set[str]]:
    props_list = json.loads((RAW_V2 / "au_l0_props.json").read_bytes())
    heads = {h["name"]: h for h in json.loads((RAW_V2 / "au_l0_head.json").read_bytes())}
    geom_dir = RAW_V2 / "au_l0_geoms"

    # Group eligible HTTP-200 layers by canonical resolved ZIP URL so shared archives emit 1 job.
    by_url: dict[str, list[dict]] = defaultdict(list)
    excluded: list[dict] = []
    seen_excl_urls: set[str] = set()

    for item in props_list:
        p = item.get("props")
        name = item["name"]
        stem = name.removeprefix("ausseabed:").removesuffix("_L0_Coverage")
        if not p:
            excluded.append({"product": "AUSSEABED", "id": f"au_{_safe_id(stem)}", "basin": "au_other", "url": "", "n_points": 0, "exclusion_reason": f"wfs_props_error_{item.get('wfs_status')}"})
            continue
        bt = str(p.get("BATHY_TYPE") or p.get("BATHY_TYPES") or "")
        lc = str(p.get("LEGAL_CONS") or p.get("LEGAL_CONSTRAINTS") or "")
        em = str(p.get("EMBARGO") or "").strip()
        raw_u = str(p.get("DATA_URL") or "").strip()
        if "multibeam" not in bt.lower() or "contours" in bt.lower() or "singlebeam" in bt.lower():
            excluded.append({"product": "AUSSEABED", "id": f"au_{_safe_id(stem)}", "basin": "au_other", "url": raw_u, "n_points": 0, "exclusion_reason": f"not_multibeam:{bt}"})
            continue
        if "backscatter" in item["title"].lower() or "backscatter" in raw_u.lower():
            excluded.append({"product": "AUSSEABED", "id": f"au_{_safe_id(stem)}", "basin": "au_other", "url": raw_u, "n_points": 0, "exclusion_reason": "backscatter_not_bathymetry"})
            continue
        if em.lower() != "no":
            excluded.append({"product": "AUSSEABED", "id": f"au_{_safe_id(stem)}", "basin": "au_other", "url": raw_u, "n_points": 0, "exclusion_reason": f"embargoed:{em}"})
            continue
        if "attribution 4.0" not in lc.lower() or "noncommercial" in lc.lower():
            excluded.append({"product": "AUSSEABED", "id": f"au_{_safe_id(stem)}", "basin": "au_other", "url": raw_u, "n_points": 0, "exclusion_reason": f"non_ccby4:{lc}"})
            continue
        if not raw_u.startswith("http"):
            excluded.append({"product": "AUSSEABED", "id": f"au_{_safe_id(stem)}", "basin": "au_other", "url": raw_u, "n_points": 0, "exclusion_reason": "missing_data_url"})
            continue
        h = heads.get(name)
        if not h or h.get("status") != 200:
            st = h.get("status") if h else "missing"
            u = h.get("url") if h else raw_u
            if u not in seen_excl_urls:
                seen_excl_urls.add(u)
                excluded.append({"product": "AUSSEABED", "id": f"au_{_safe_id(stem)}", "basin": "au_other", "url": u, "n_points": 0, "exclusion_reason": f"http_head_status_{st}"})
            continue
        u = h["url"].rstrip("/")
        # Require direct ZIP or TIF/TIFF archive (skip HTML landing pages; allow 1 AusSeabed missing-dot `*zip` typo).
        ct = str(h.get("content_type") or "").lower()
        is_direct_ext = bool(re.search(r"\.(zip|tiff?|bag|asc)$", u, re.I)) or (
            u.lower().endswith("zip") and ("octet-stream" in ct or "zip" in ct)
        )
        if "text/html" in ct or not is_direct_ext:
            if u not in seen_excl_urls:
                seen_excl_urls.add(u)
                excluded.append({"product": "AUSSEABED", "id": f"au_{_safe_id(stem)}", "basin": "au_other", "url": u, "n_points": 0, "exclusion_reason": f"not_direct_raster_or_zip:{ct}"})
            continue
        by_url[u].append({**item, "_head": h, "_stem": stem})

    active: list[tuple[dict, set[str]]] = []
    done_ents: set[str] = set()
    used_ids: set[str] = set()
    for url, grp in sorted(by_url.items()):
        basename = url.split("/")[-1]
        is_done = (
            url in done["au_urls"]
            or basename.lower() in done["au_basenames"]
            or any(x["_stem"] in done["au_stems"] for x in grp)
        )
        # Build union geometry (exact MultiPolygon when cached, else WGS84 bbox).
        geoms = []
        geom_modes = set()
        for x in grp:
            gp = geom_dir / (x["name"].removeprefix("ausseabed:") + ".geojson")
            if gp.is_file():
                try:
                    gg = _load_geojson_geom(gp)
                    if gg is not None and not gg.is_empty:
                        geoms.append(gg)
                        geom_modes.add("exact_wfs")
                        continue
                except Exception:
                    pass
            geoms.append(box(*x["bbox"]))
            geom_modes.add("wgs84_bbox")
        union_g = shapely.unary_union(geoms)
        counts, ent_set = _intersect_wgs84(union_g, cat)
        minx, miny, maxx, maxy = union_g.bounds
        clon, clat = 0.5 * (minx + maxx), 0.5 * (miny + maxy)
        res_vals = [x["min_res"] for x in grp if x.get("min_res") is not None]
        if not res_vals:
            rv = _parse_res_m(basename)
            if rv is not None:
                res_vals = [rv]
        res_m = min(res_vals) if res_vals else None
        p0 = grp[0]["props"]
        nbytes = grp[0]["_head"].get("bytes")
        ct0 = str(grp[0]["_head"].get("content_type") or "").lower()
        is_zip = url.lower().endswith(".zip") or (url.lower().endswith("zip") and ("zip" in ct0 or "octet-stream" in ct0))
        scratch_ok = (nbytes is None) or (nbytes <= (MAX_ZIP_BYTES if is_zip else MAX_TIF_BYTES))
        title = str(p0.get("TITLE") or grp[0]["title"])
        yrs = [_parse_year(x["props"].get("START_DATE") or x["props"].get("END_DATE") or x["title"]) for x in grp]
        yrs = [y for y in yrs if y is not None]
        wfs_area_raw = []
        for x in grp:
            a = x["props"].get("AREA_KM2")
            if a is not None:
                try:
                    wfs_area_raw.append(float(a))
                except (TypeError, ValueError):
                    pass
        # Compute area_km2 directly from geometry (some WFS rows record AREA_KM2 in m^2, e.g. ElizabethMiddletonReef).
        area_km2 = round(_geom_area_km2_wgs84(union_g), 3)
        bt_all = " | ".join(str(x["props"].get("BATHY_TYPE") or x["props"].get("BATHY_TYPES") or "") for x in grp).lower()
        au_source_kind = "multibeam_lidar" if "lidar" in bt_all else "multibeam"

        # Compact safe unique ID using basename stem + short hash.
        b_stem = re.sub(r"\.(zip|tiff?|bag|asc)$", "", basename, flags=re.I)
        uid_base = f"au_{_safe_id(b_stem, 72)}"
        uid = uid_base
        if uid in used_ids:
            uid = f"{uid_base[:63]}_{hashlib.sha256(url.encode()).hexdigest()[:8]}"
        used_ids.add(uid)

        row = {
            "product": "AUSSEABED",
            "id": uid,
            "basin": _au_basin(clon, clat, title),
            "url": url,
            **counts,
            "n_infomar_linked_wrecks": 0,
            "res_m": res_m,
            "source_kind": au_source_kind,
            "format": "zip" if is_zip else Path(basename).suffix.lower().lstrip("."),
            "default_crs": None,
            "vertical_datum": "Survey native (typically MSL/LAT/EGM2008/AHD)",
            "vertical_sign": "elevation_up",
            "bytes": nbytes,
            "checksum": None,
            "area_km2": area_km2,
            "bbox_wgs84": [round(minx, 6), round(miny, 6), round(maxx, 6), round(maxy, 6)],
            "year": min(yrs) if yrs else None,
            "year_end": max(yrs) if yrs else None,
            "is_latest_epoch_for_tile": True,
            "overlaps_finer_or_newer": False,
            "already_processed": is_done,
            "scratch_safe_15gib": scratch_ok,
            "license": "CC-BY-4.0",
            "license_status": "verified_open",
            "core_strict_open": True,
            "license_url": CCBY4_URL,
            "credit": f"{p0.get('CUSTODIAN') or 'Geoscience Australia'} via {CREDITS['AUSSEABED']}",
            "provider_meta": {
                "title": title,
                "layer_names": [x["name"].removeprefix("ausseabed:") for x in grp],
                "newgaid": p0.get("NEWGAID"),
                "gaid": p0.get("GAID"),
                "custodian": p0.get("CUSTODIAN"),
                "sensors": p0.get("SENSORS"),
                "bathy_type": p0.get("BATHY_TYPE") or p0.get("BATHY_TYPES"),
                "sea_areas": p0.get("SEA_AREAS"),
                "meta_url": p0.get("META_URL"),
                "geometry_mode": "+".join(sorted(geom_modes)),
                "wfs_area_km2_raw": wfs_area_raw if wfs_area_raw else None,
                "raw_wfs_data_url": p0.get("DATA_URL"),
                "all_res_hints": sorted({r for x in grp for r in x.get("res_vals", [])}),
            },
        }
        if is_done:
            done_ents.update(ent_set)
            excluded.append({**row, "exclusion_reason": "already_processed_ausseabed"})
        elif not scratch_ok:
            excluded.append({**row, "exclusion_reason": f"exceeds_15gib_scratch_cap_{nbytes}_bytes"})
        else:
            active.append((row, ent_set))
    return active, excluded, done_ents


def _build_nz_coastal(cat: dict[str, Any]) -> tuple[list[tuple[dict, set[str]]], list[dict]]:
    colls = json.loads((RAW_V2 / "nz_coastal_collections_summary.json").read_bytes())
    coll_by_id = {c["id"]: c for c in colls}
    items = json.loads((RAW_V2 / "nz_coastal_items.json").read_bytes())

    cap_by_pref: dict[str, shapely.Geometry | None] = {}
    cap_dir = RAW_V2 / "nz_capture_areas"
    for p in sorted(cap_dir.glob("*.geojson")):
        pref = p.name.replace("__", "/").rsplit("/", 1)[0]
        cap_by_pref[pref] = _load_geojson_geom(p)

    # First pass: index 1m capture areas by STRtree per collection (fast, avoids huge global unary_union).
    cap_1m_list = [g for pref, g in cap_by_pref.items() if "/dem_1m/" in pref and g is not None and not g.is_empty]
    cap_1m_tree = shapely.STRtree(cap_1m_list) if cap_1m_list else None

    active: list[tuple[dict, set[str]]] = []
    excluded: list[dict] = []
    used_ids: set[str] = set()

    for it in items:
        key = it["key"]
        parts = key.split("/")
        region = parts[0]
        survey_slug = parts[1]
        kind = parts[2]  # dem_1m or dem_2m
        if kind not in {"dem_1m", "dem_2m"}:
            continue
        is_1m = kind == "dem_1m"
        tif_u = it.get("tif_url")
        if not tif_u:
            continue
        g_tile = shapely.make_valid(shape(it["geometry"])) if it.get("geometry") else box(*it["bbox"])
        pref = key.rsplit("/", 1)[0]
        cap = cap_by_pref.get(pref)
        if cap is not None:
            poly = g_tile.intersection(cap)
        else:
            poly = g_tile
        if poly.is_empty:
            continue
        counts, ent_set = _intersect_wgs84(poly, cat)
        bb = it.get("bbox") or list(poly.bounds)
        coll = coll_by_id.get(it.get("collection_id"), {})
        yrs = [_parse_year(it.get("start_datetime")), _parse_year(it.get("end_datetime"))]
        yrs = [y for y in yrs if y is not None]
        tile_id = str(it.get("id") or Path(key).stem)
        nbytes = it.get("tif_bytes")
        overlaps_1m = False
        if not is_1m and cap_1m_tree is not None and poly.area > 0:
            hit_1m = cap_1m_tree.query(poly, predicate="intersects")
            if len(hit_1m):
                ov_area = sum(poly.intersection(cap_1m_list[i]).area for i in hit_1m)
                overlaps_1m = ov_area > 0.25 * poly.area

        uid_base = f"nz_{'1m' if is_1m else '2m'}_{_safe_id(survey_slug, 48)}_{_safe_id(tile_id, 28)}"
        uid = uid_base
        if uid in used_ids:
            uid = f"{uid_base[:68]}_{hashlib.sha256(key.encode()).hexdigest()[:8]}"
        used_ids.add(uid)

        row = {
            "product": "NZ_COASTAL_1M" if is_1m else "NZ_COASTAL_2M",
            "id": uid,
            "basin": _nz_basin(region),
            "url": tif_u,
            **counts,
            "n_infomar_linked_wrecks": 0,
            "res_m": 1.0 if is_1m else 2.0,
            "source_kind": "topobathy_lidar",
            "format": "tiff",
            "default_crs": "EPSG:2193",
            "vertical_datum": "NZVD2016",
            "vertical_sign": "elevation_up",
            "bytes": nbytes,
            "checksum": it.get("checksum"),
            "area_km2": round(_geom_area_km2_wgs84(poly), 4),
            "bbox_wgs84": [round(float(x), 6) for x in bb[:4]],
            "year": min(yrs) if yrs else _parse_year(survey_slug),
            "year_end": max(yrs) if yrs else _parse_year(survey_slug),
            "is_latest_epoch_for_tile": True,
            "overlaps_finer_or_newer": overlaps_1m,
            "already_processed": False,
            "scratch_safe_15gib": (nbytes is None) or (nbytes <= MAX_TIF_BYTES),
            "license": "CC-BY-4.0",
            "license_status": "verified_open",
            "core_strict_open": True,
            "license_url": CCBY4_URL,
            "credit": CREDITS["NZ_COASTAL"],
            "provider_meta": {
                "region": region,
                "survey_slug": survey_slug,
                "tile_id": tile_id,
                "collection_id": it.get("collection_id"),
                "collection_title": coll.get("title"),
                "start_datetime": it.get("start_datetime"),
                "end_datetime": it.get("end_datetime"),
                "note_compression": "LERC-compressed COG; rasterio>=1.4 recommended.",
                "note_geometry": "Counts reflect strict intersection with collection capture-area.geojson (includes onshore+submerged; cloud.py masks z>=0).",
            },
        }
        active.append((row, ent_set))
    return active, excluded


def _prioritize(active: list[tuple[dict, set[str]]], initial_covered: set[str]) -> list[dict]:
    """Greedy marginal-coverage prioritization within clean tiers."""
    def base_benefit(row: dict, marginal_ents: int) -> float:
        res = row.get("res_m") or 5.0
        res_bonus = 2.0 / max(0.5, min(res, 10.0))  # 0.5m->4, 1m->2, 2m->1, 5m->0.4
        size_gb = (row["bytes"] / 1e9) if row.get("bytes") else 0.08
        size_pen = 1.0 / (1.0 + 0.35 * size_gb)
        latest_bonus = 1.15 if row.get("is_latest_epoch_for_tile", True) else 0.75
        coastal_bonus = 1.15 if row["product"] == "UK_EA_COASTAL" else 1.0
        exact_w = row["n_points_exact"] * 1.5 + row["n_public_points"] * 1.0 + row["n_infomar_linked_wrecks"] * 2.0 + row["n_nz_linz"] * 2.0
        return round((marginal_ents * 10.0 + exact_w) * (1.0 + 0.25 * res_bonus) * size_pen * latest_bonus * coastal_bonus, 3)

    covered: set[str] = set(initial_covered)
    assigned: list[dict] = []
    remaining = list(range(len(active)))

    def greedy_pick(indices: list[int], tier: int, label: str) -> list[int]:
        pool = list(indices)
        while pool:
            best_i = None
            best_key = None
            for i in pool:
                row, ents = active[i]
                marg = len(ents - covered)
                if marg == 0:
                    continue
                sc = base_benefit(row, marg)
                # Prefer finer resolution and newer year on ties.
                key = (sc, marg, row["n_points_exact"], -(row.get("res_m") or 99.0), row.get("year_end") or 0, row["id"])
                if best_key is None or key > best_key:
                    best_key = key
                    best_i = i
            if best_i is None:
                break
            row, ents = active[best_i]
            marg = len(ents - covered)
            row["n_new_points_greedy"] = marg
            row["priority_tier"] = tier
            row["priority_label"] = label
            row["priority_score"] = best_key[0]
            covered.update(ents)
            assigned.append(row)
            pool.remove(best_i)
        return pool

    pure_mbes_hi = [
        i for i in remaining
        if active[i][0]["source_kind"] == "multibeam"
        and (active[i][0].get("res_m") or 5.0) <= 5.0
        and active[i][0]["n_points"] > 0
    ]
    left_t1 = greedy_pick(pure_mbes_hi, 1, "wreck_pure_mbes_new")

    nz_1m_hi = [i for i in remaining if active[i][0]["product"] == "NZ_COASTAL_1M" and active[i][0]["n_points"] > 0]
    nz_2m_hi = [i for i in remaining if active[i][0]["product"] == "NZ_COASTAL_2M" and active[i][0]["n_points"] > 0]
    au_mix_hi = [i for i in remaining if active[i][0]["source_kind"] == "multibeam_lidar" and active[i][0]["n_points"] > 0]
    ie_lidar_hi = [i for i in remaining if active[i][0]["product"] == "INFOMAR" and active[i][0]["source_kind"] == "topobathy_lidar" and active[i][0]["n_points"] > 0]
    left_nz1 = greedy_pick(nz_1m_hi, 2, "wreck_topobathy_lidar_new")
    left_nz2 = greedy_pick(nz_2m_hi, 2, "wreck_topobathy_lidar_new")
    left_aum = greedy_pick(au_mix_hi, 2, "wreck_topobathy_lidar_new")
    left_iel = greedy_pick(ie_lidar_hi, 2, "wreck_topobathy_lidar_new")

    sz_hi = [i for i in remaining if active[i][0]["product"] == "UK_EA_SURFZONE_2019" and active[i][0]["n_points"] > 0]
    left_sz = greedy_pick(sz_hi, 3, "wreck_surfzone_mbes_new")

    # Also capture any INFOMAR/AusSeabed 5-10m legs with net-new wrecks in Tier 3 (or 4).
    coarse_hi = [
        i for i in remaining
        if active[i][0]["product"] in {"INFOMAR", "AUSSEABED"}
        and 5.0 < (active[i][0].get("res_m") or 0.0) <= 10.0
        and active[i][0]["n_points"] > 0
    ]
    left_coarse = greedy_pick(coarse_hi, 4, "wreck_6_to_10m_new")

    # Tier 4: overlapping / repeat-epoch units that still contain wrecks already covered in Tiers 1-3.
    assigned_ids = {r["id"] for r in assigned}
    repeats = [
        i for i in (left_t1 + left_nz1 + left_nz2 + left_aum + left_iel + left_sz + left_coarse)
        if active[i][0]["id"] not in assigned_ids
    ]
    # Include any unit with n_public_points > 0 but n_points == 0 (the 726 disputed third-party coords) as Tier 4 with 0 marginal.
    for i in remaining:
        r = active[i][0]
        if r["id"] not in assigned_ids and i not in repeats and (r["n_points"] > 0 or r["n_public_points"] > 0):
            repeats.append(i)
    repeats.sort(
        key=lambda i: (
            -(active[i][0]["n_points"]),
            -(active[i][0]["n_public_points"]),
            active[i][0].get("res_m") or 99.0,
            -(active[i][0].get("year_end") or 0),
            active[i][0]["id"],
        )
    )
    for i in repeats:
        row, _ = active[i]
        row["n_new_points_greedy"] = 0
        row["priority_tier"] = 4
        row["priority_label"] = "wreck_repeat_or_overlap"
        row["priority_score"] = base_benefit(row, 0)
        assigned.append(row)
        assigned_ids.add(row["id"])

    # Tier 5: background continuous-seafloor units (n_points == 0) for SSL / FROC.
    bg = [i for i in remaining if active[i][0]["id"] not in assigned_ids]
    bg.sort(
        key=lambda i: (
            0 if active[i][0]["product"] in {"UK_EA_COASTAL", "INFOMAR", "AUSSEABED"} else 1,
            0 if active[i][0].get("is_latest_epoch_for_tile", True) else 1,
            0 if (active[i][0].get("res_m") or 99.0) <= 5.0 else 1,
            -(active[i][0].get("area_km2") or 0.0),
            active[i][0]["id"],
        )
    )
    for i in bg:
        row, _ = active[i]
        row["n_new_points_greedy"] = 0
        row["priority_tier"] = 5
        row["priority_label"] = "background_ssl_froc"
        area = row.get("area_km2") or 1.0
        latest_m = 1.0 if row.get("is_latest_epoch_for_tile", True) else 0.25
        mbes_m = 1.0 if row["source_kind"] == "multibeam" else 0.5
        row["priority_score"] = round(math.log1p(area) * latest_m * mbes_m, 4)
        assigned.append(row)

    for rank, row in enumerate(assigned, start=1):
        row["priority_rank"] = rank
    return assigned


def _write_jsonl(path: Path, rows: list[dict]) -> str:
    tmp = path.with_suffix(".jsonl.tmp")
    h = hashlib.sha256()
    with tmp.open("wb") as fh:
        for r in rows:
            line = (json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
            fh.write(line)
            h.update(line)
    tmp.replace(path)
    return h.hexdigest()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cat = _load_catalogs()
    done = _already_processed()

    ea_act, ea_exc, ea_audit, ea_done_ents = _build_uk_ea(cat, done)
    sz_act, sz_exc = _build_uk_surfzone(cat)
    ie_act, ie_exc, ie_done_ents = _build_infomar(cat, done)
    au_act, au_exc, au_done_ents = _build_ausseabed(cat, done)
    nz_act, nz_exc = _build_nz_coastal(cat)

    done_ents_all = ea_done_ents | ie_done_ents | au_done_ents
    active = ea_act + sz_act + ie_act + au_act + nz_act
    excluded = ea_exc + sz_exc + ie_exc + au_exc + nz_exc

    # Sanity-check uniqueness and filesystem safety of every active job id and URL.
    ids = [r["id"] for r, _ in active]
    urls = [r["url"] for r, _ in active]
    assert len(ids) == len(set(ids)), f"Duplicate job IDs: {[k for k, v in Counter(ids).items() if v > 1][:10]}"
    assert len(urls) == len(set(urls)), f"Duplicate job URLs: {[k for k, v in Counter(urls).items() if v > 1][:10]}"
    assert all(re.match(r"^[A-Za-z0-9._-]{1,160}$", jid) for jid in ids), "Unsafe job ID detected!"

    union_active_ents: set[str] = set()
    prod_unique_ents: dict[str, set[str]] = defaultdict(set)
    for r, ents in active:
        union_active_ents.update(ents)
        prod_unique_ents[r["product"]].update(ents)

    jobs = _prioritize(active, done_ents_all)
    jobs_sha = _write_jsonl(OUT_DIR / "jobs.jsonl", jobs)
    excl_sha = _write_jsonl(OUT_DIR / "excluded_jobs.jsonl", excluded)

    # Save EA 4,213 per-feature audit CSV.gz.
    ea_df = pd.DataFrame(ea_audit)
    ea_csv = OUT_DIR / "ea_4213_tile_audit.csv.gz"
    ea_df.to_csv(ea_csv, index=False, compression="gzip")

    # Build rich summary JSON.
    by_prod: dict[str, dict[str, Any]] = {}
    for prod in sorted({j["product"] for j in jobs}):
        sub = [j for j in jobs if j["product"] == prod]
        known_bytes = [j["bytes"] for j in sub if j.get("bytes") is not None]
        by_prod[prod] = {
            "jobs": len(sub),
            "jobs_with_points": sum(1 for j in sub if j["n_points"] > 0),
            "jobs_tier_1_to_3": sum(1 for j in sub if j["priority_tier"] <= 3),
            "unique_entities_in_product": len(prod_unique_ents[prod]),
            "sum_n_new_points_greedy": sum(j["n_new_points_greedy"] for j in sub),
            "max_n_points_single_job": max((j["n_points"] for j in sub), default=0),
            "known_bytes_count": len(known_bytes),
            "known_total_gb": round(sum(known_bytes) / 1e9, 3),
            "known_max_mb": round(max(known_bytes) / 1e6, 2) if known_bytes else None,
            "sum_area_km2": round(sum(j.get("area_km2") or 0.0 for j in sub), 2),
        }

    by_tier = {}
    for t in sorted({j["priority_tier"] for j in jobs}):
        sub = [j for j in jobs if j["priority_tier"] == t]
        kb = [j["bytes"] for j in sub if j.get("bytes") is not None]
        by_tier[str(t)] = {
            "jobs": len(sub),
            "labels": dict(Counter(j["priority_label"] for j in sub)),
            "products": dict(Counter(j["product"] for j in sub)),
            "sum_n_new_points_greedy": sum(j["n_new_points_greedy"] for j in sub),
            "known_total_gb": round(sum(kb) / 1e9, 3),
        }

    excl_summary = dict(Counter(f"{e.get('product')}:{e.get('exclusion_reason')}" for e in excluded).most_common())

    summary = {
        "generated_utc": datetime.now(tz=timezone.utc).isoformat(),
        "ostn15_active": cat["ostn15_active"],
        "catalogs": {
            "public_points_rows": int(len(cat["pp"])),
            "linked_rows": int(len(cat["adm"]) - len(cat["nz_df"])),
            "linked_unique_wreck_ids": int(cat["adm"].loc[cat["adm"]["entity_id"].str.startswith("lk:"), "entity_id"].nunique()),
            "nz_linz_wreck_rows": int(len(cat["nz_df"])),
            "nz_linz_unique_loc_10m": int(cat["nz_df"]["entity_id"].nunique()),
            "nz_linz_hulks_separate": int(len(cat["hulk_df"])),
            "v2_extra_mass_shom_rows": int(len(cat["obs"])),
        },
        "already_processed_excluded": {
            "ea_pm1531_urls_in_manifest": len(done["ea_urls"]),
            "ea_pm1531_5k_units_excluded": len(ea_exc),
            "infomar_zips": len(done["ie_ids"]),
            "ausseabed_zips": len(done["au_stems"]),
        },
        "ea_4213_audit": {
            "total_features": int(len(ea_df)),
            "coastal_features": int((ea_df["srvy_type"] == "COASTAL MULTIBEAM").sum()),
            "riverine_features": int((ea_df["srvy_type"] == "RIVERINE MULTIBEAM").sum()),
            "projects": int(ea_df["project_id"].nunique()),
            "features_with_points": int((ea_df["n_points"] > 0).sum()),
            "features_with_public_points": int((ea_df["n_public_points"] > 0).sum()),
            "features_already_processed": int(ea_df["already_processed"].sum()),
        },
        "total_jobs": len(jobs),
        "total_excluded": len(excluded),
        "unique_entities_already_processed_non_noaa": len(done_ents_all),
        "unique_entities_in_active_jobs": len(union_active_ents),
        "unique_entities_net_new_vs_wave3": len(union_active_ents - done_ents_all),
        "unique_entities_union_wave3_plus_v2": len(union_active_ents | done_ents_all),
        "sum_n_new_points_greedy": sum(j["n_new_points_greedy"] for j in jobs),
        "jobs_jsonl_sha256": jobs_sha,
        "excluded_jsonl_sha256": excl_sha,
        "by_product": by_prod,
        "by_tier": by_tier,
        "by_basin": dict(Counter(j["basin"] for j in jobs).most_common()),
        "excluded_reasons": excl_summary,
    }
    (OUT_DIR / "index_summary.json").write_text(json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
