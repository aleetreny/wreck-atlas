"""Configuration, verified licenses, credits, and resource guards for marine reef covariates."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = ROOT / "data" / "raw" / "reefs"
INTERIM_DIR = ROOT / "data" / "interim" / "reefs"
AUDIT_PATH = ROOT / "research" / "audits" / "REEFS.md"

SPATIAL_R4_PATH = ROOT / "data" / "interim" / "spatial" / "h3_r4_ocean_features.parquet"
SPATIAL_R5_PATH = ROOT / "data" / "interim" / "spatial" / "h3_r5_coastal_features.parquet"

OUT_R4_PATH = INTERIM_DIR / "r4.parquet"
OUT_R5_PATH = INTERIM_DIR / "r5.parquet"
OUT_MANIFEST_PATH = INTERIM_DIR / "manifest.json"
DOWNLOAD_MANIFEST_PATH = RAW_DIR / "download_manifest.json"

# Hard limits requested by task mandate
MAX_DISK_GIB = 2.0
MAX_THREADS = 2

USER_AGENT = "WreckAtlas/0.2 (academic spatial research; marine reefs covariate audit)"

# Physical latitudinal envelope of Allen Coral Atlas shallow tropical/subtropical survey
# (30S-30N plus Lord Howe Island to -31.77S and Bermuda to +32.71N)
TROPICAL_CORAL_MAX_ABS_LAT = 33.0

# Verified live CC BY 4.0 / Public Domain sources (zero NC, zero SA, zero ODbL)
SOURCES = {
    "aca_mapped_regions": {
        "name": "Allen Coral Atlas - Mapped Regions & Statistics",
        "url": "https://api.hubocean.earth/api/features/collections/0a1c8ed3-ba02-4bd3-92dd-9a69791724c4/items?limit=100",
        "jsonld_url": "https://api.hubocean.earth/api/public/catalog/v2/jsonld/datasets/0a1c8ed3-ba02-4bd3-92dd-9a69791724c4",
        "primary_license_evidence": [
            "https://allencoralatlas.org/resources/",
            "https://developers.google.com/earth-engine/datasets/catalog/ACA_reef_habitat_v2_0",
        ],
        "license": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "credit": (
            "Allen Coral Atlas maps, bathymetry and map statistics are © 2018-2026 "
            "Allen Coral Atlas Partnership and Arizona State University Center for "
            "Global Discovery and Conservation Science, licensed CC BY 4.0 "
            "(doi:10.5281/zenodo.3833242). Distributed via Ocean Data Platform (HUB Ocean)."
        ),
        "role": "Official 30 ACA shallow coral reef mapping domain polygons and per-region area statistics.",
    },
    "aca_reef_extent_consolidated": {
        "name": "Allen Coral Atlas - Reef Extent - Consolidated",
        "base_url": "https://api.hubocean.earth/api/features/collections",
        "collections": {
            "Polygon": "608f2d92-c08d-48e1-930d-c4bb4d19a5ad::Polygon",
            "MultiPolygon": "608f2d92-c08d-48e1-930d-c4bb4d19a5ad::MultiPolygon",
            "GeometryCollection": "608f2d92-c08d-48e1-930d-c4bb4d19a5ad::GeometryCollection",
        },
        "jsonld_url": "https://api.hubocean.earth/api/public/catalog/v2/jsonld/datasets/608f2d92-c08d-48e1-930d-c4bb4d19a5ad",
        "primary_license_evidence": [
            "https://allencoralatlas.org/resources/",
            "https://allencoralatlas.org/methods/",
            "https://developers.google.com/earth-engine/datasets/catalog/ACA_reef_habitat_v2_0",
        ],
        "license": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "credit": (
            "Allen Coral Atlas maps, bathymetry and map statistics are © 2018-2026 "
            "Allen Coral Atlas Partnership and Arizona State University Center for "
            "Global Discovery and Conservation Science, licensed CC BY 4.0 "
            "(doi:10.5281/zenodo.3833242). Excludes Planet satellite mosaics (CC BY-NC-SA 4.0). "
            "Distributed via Ocean Data Platform (HUB Ocean)."
        ),
        "role": "Primary global 5m-derived shallow tropical coral reef extent polygons (all 30 ACA regions).",
    },
    "lyons2024_zenodo_10223786": {
        "name": "Lyons et al. (2024) Global Coral Reefs 0.1-deg Gridded Summary (ACA columns only)",
        "url": "https://zenodo.org/api/records/10223786/files/mitchest/global-coral-reefs-cell-reports-sub.zip/content",
        "record_url": "https://zenodo.org/records/10223786",
        "doi": "10.5281/zenodo.10223786",
        "expected_md5": "65d00a6fe24f8be4886a90afe13bb6ac",
        "license": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "credit": (
            "Lyons, M. B. et al. (2024). New global area estimates for coral reefs from "
            "high-resolution mapping. Cell Reports Sustainability, 1(2). Zenodo doi:10.5281/zenodo.10223786."
        ),
        "role": (
            "Independent cross-check of ACA reef_exten area totals within ±30.2° latitude. "
            "Strictly excludes wcmc, pageo_*, paben_*, and score_* columns."
        ),
    },
    "natural_earth_10m_reefs": {
        "name": "Natural Earth 1:10m Reefs (WDB2)",
        "url": "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_reefs.geojson",
        "primary_license_evidence": ["https://www.naturalearthdata.com/about/terms-of-use/"],
        "license": "Public Domain",
        "license_url": "https://www.naturalearthdata.com/about/terms-of-use/",
        "credit": "Made with Natural Earth (1:10m Reefs, derived from WDB2). Public Domain.",
        "role": "Independent non-ACA cartographic cross-check of major coral reef/atoll locations.",
    },
}


def reefs_disk_usage_bytes() -> int:
    total = 0
    for d in (RAW_DIR, INTERIM_DIR):
        if d.exists():
            for p in d.rglob("*"):
                if p.is_file():
                    total += p.stat().st_size
    return total


def reefs_disk_usage_gib() -> float:
    return reefs_disk_usage_bytes() / (1024**3)
