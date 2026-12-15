"""Configuration, canonical paths, disk budget, and verified open-data registry for Wave 2."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = ROOT / "data" / "raw" / "spatial"
INTERIM_DIR = ROOT / "data" / "interim" / "spatial"
PROCESSED_DIR = ROOT / "data" / "processed" / "ocean"
AUDIT_PATH = ROOT / "research" / "audits" / "AUDIT_WAVE_2.md"
DEFAULT_POINTS_PATH = ROOT / "data" / "interim" / "model_points.parquet"

# Strict Wave 2 disk cap (GiB) across data/raw/spatial + data/interim/spatial + data/processed/ocean
MAX_DISK_GIB = 40.0

USER_AGENT = "WreckAtlas/0.2 (academic spatial statistics research; github.com/aleetreny/wreck-atlas)"

# H3 multi-resolution hierarchy (all >= ~10 km edge, regional aggregates)
H3_PRIMARY_RES = 4  # ~204k global ocean cells, ~1,770 km2 avg area, ~26 km edge
H3_COASTAL_RES = (
    5  # coastal/shelf zoom (<500 m depth or <150 km from coast), ~253 km2, ~9.9 km edge
)
H3_OVERVIEW_RES = (
    2,
    3,
)  # exact hierarchical parent rollups (res 3: ~29k cells; res 2: ~4.2k cells)

# Verified live open covariate sources (zero credentials, zero paywall, zero scraping)
SOURCES = {
    "gebco_2026_grid": {
        "url": "https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.zip",
        "filename": "gebco_2026/GEBCO_2026.zip",
        "license": "Public Domain / GEBCO Terms of Use (free use with attribution)",
        "citation": "GEBCO Compilation Group (2026) GEBCO 2026 Grid. DOI: 10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa",
        "role": "Global 15 arc-sec bathymetry/topography (depth, slope, roughness, shoals, coastline distance)",
    },
    "gebco_2026_tid": {
        "url": "https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/type_identifier_grid/netcdf/gebco_2026_tid.zip",
        "filename": "gebco_2026/gebco_2026_tid.zip",
        "license": "Public Domain / GEBCO Terms of Use (free use with attribution)",
        "citation": "GEBCO Compilation Group (2026) GEBCO 2026 Type Identifier (TID) Grid.",
        "role": "Global 15 arc-sec survey-effort source classification (direct sonar TID 10-17 vs indirect/satellite TID 40-45)",
    },
    "gebco_2019_tid": {
        "url": "https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2019/type_identifier_grid/netcdf/gebco_2019_tid.zip",
        "filename": "gebco_2019/gebco_2019_tid.zip",
        "license": "Public Domain / GEBCO Terms of Use (free use with attribution)",
        "citation": "GEBCO Compilation Group (2019) GEBCO 2019 Type Identifier (TID) Grid.",
        "role": "Historical 2019 TID baseline for retrospective validation after 2019 and 2019->2026 Seabed 2030 new-survey mask",
    },
    "dcdb_multibeam": {
        "url": "https://gis.ngdc.noaa.gov/arcgis/rest/services/web_mercator/multibeam_dynamic/MapServer/0",
        "filename": "dcdb/dcdb_multibeam_surveys.parquet",
        "license": "Public Domain (NOAA NCEI / IHO DCDB)",
        "citation": "NOAA NCEI / IHO Data Centre for Digital Bathymetry (DCDB) Multibeam Bathymetric Surveys.",
        "role": "Global multibeam survey tracklines with SURVEY_YEAR (pre-2015, pre-2020, post-2015, post-2020 survey effort)",
    },
    "cliwoc_21": {
        "url": "https://hs.pangaea.de/Projects/CLIWOC/CLIWOC21CORE.zip",
        "filename": "cliwoc/CLIWOC21CORE.zip",
        "license": "CC-BY-3.0",
        "citation": "Garcia-Herrera et al. (2007) CLIWOC Database 2.1 (Core IMMA, 1662-1855). PANGAEA DOI: 10.1594/PANGAEA.743343",
        "role": "Historical Age-of-Sail shipping exposure (281,920 ship logbook daily positions, 1662-1855)",
    },
    "icoads_wspd_nobs": {
        "url": "https://downloads.psl.noaa.gov/Datasets/icoads/2degree/enh/wspd.nobs.nc",
        "filename": "icoads/wspd.nobs.nc",
        "license": "Public Domain (NOAA PSL / ICOADS)",
        "citation": "Freeman et al. (2017) ICOADS Release 3.0 2-degree Enhanced Monthly Summaries, NOAA PSL.",
        "role": "Era-stratified historical ship observation density (1800-1870 Sail, 1871-1913 Steam, 1914-1945 World Wars, 1946-1999 Post-War, 2000+ Modern)",
    },
    "icoads_wspd_mean": {
        "url": "https://downloads.psl.noaa.gov/Datasets/icoads/2degree/enh/wspd.mean.nc",
        "filename": "icoads/wspd.mean.nc",
        "license": "Public Domain (NOAA PSL / ICOADS)",
        "citation": "NOAA PSL ICOADS 2-degree Enhanced Monthly Wind Speed Mean.",
        "role": "Climatological marine surface wind speed",
    },
    "icoads_wspd_sextile5": {
        "url": "https://downloads.psl.noaa.gov/Datasets/icoads/2degree/enh/wspd.sextile5.nc",
        "filename": "icoads/wspd.sextile5.nc",
        "license": "Public Domain (NOAA PSL / ICOADS)",
        "citation": "NOAA PSL ICOADS 2-degree Enhanced Monthly Wind Speed 5th Sextile (83.3rd pct).",
        "role": "Upper-tail marine wind speed climatology",
    },
    "icoads_wspd3_mean": {
        "url": "https://downloads.psl.noaa.gov/Datasets/icoads/2degree/enh/wspd3.mean.nc",
        "filename": "icoads/wspd3.mean.nc",
        "license": "Public Domain (NOAA PSL / ICOADS)",
        "citation": "NOAA PSL ICOADS 2-degree Enhanced Monthly Wind Speed Cubed.",
        "role": "Marine wind-power / sea-state energy proxy (U^3)",
    },
    "icoads_slp_stddev": {
        "url": "https://downloads.psl.noaa.gov/Datasets/icoads/2degree/enh/slp.stddev.nc",
        "filename": "icoads/slp.stddev.nc",
        "license": "Public Domain (NOAA PSL / ICOADS)",
        "citation": "NOAA PSL ICOADS 2-degree Enhanced Monthly Sea Level Pressure StdDev.",
        "role": "Extratropical storm-track / baroclinic cyclone variability proxy",
    },
    "icoads_cldc_mean": {
        "url": "https://downloads.psl.noaa.gov/Datasets/icoads/2degree/enh/cldc.mean.nc",
        "filename": "icoads/cldc.mean.nc",
        "license": "Public Domain (NOAA PSL / ICOADS)",
        "citation": "NOAA PSL ICOADS 2-degree Enhanced Monthly Cloudiness.",
        "role": "Low-visibility / marine overcast climatology proxy",
    },
    "pacioos_ww3_global": {
        "url": "https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ww3_global",
        "filename": "waves/ww3_global_swh_climatology_2017_2026.nc",
        "license": "Public Domain / Free Redistribution (NOAA NCEP / PacIOOS University of Hawaii)",
        "citation": "NOAA/NCEP & PacIOOS WaveWatch III Global 0.5-deg Wave Model (2017-2026 climatology streamed via ERDDAP).",
        "role": "Global 0.5-deg significant wave height extremes: swh_p99, swh_p95, swh_p90, swh_mean, swh_max, swh_std",
    },
    "ibtracs_v04r01": {
        "url": "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.ALL.list.v04r01.csv",
        "filename": "cyclones/ibtracs.ALL.list.v04r01.csv",
        "license": "Public Domain (NOAA NCEI)",
        "citation": "Knapp et al. (2010/2024) IBTrACS v04r01 Global Tropical Cyclone Best Track Archive (1842-2026), NOAA NCEI.",
        "role": "Historical tropical cyclone passage density, hurricane-force frequency, and peak sustained wind",
    },
    "world_port_index": {
        "url": "https://data.humdata.org/dataset/3f976f27-2566-4ea7-b29e-7fc6ebc90aab/resource/060abaf3-8c9f-4df4-b7e3-5335a15c6247/download/world_port_index.zip",
        "filename": "ports/world_port_index.zip",
        "license": "Public Domain (U.S. NGA Pub 150 via HDX)",
        "citation": "National Geospatial-Intelligence Agency (NGA) World Port Index (Pub 150).",
        "role": "Global port gravity exposure, distance to nearest port, harbor size & coastal logistics proxy",
    },
    "wb_ais_shipdensity": {
        "url": "https://zenodo.org/api/records/16894236/files/shipdensity_global.zip/content",
        "filename": "shipping/shipdensity_global.zip",
        "license": "CC-BY-4.0 (World Bank / IMF Cerdeiro et al. 2020 mirror, Zenodo 16894236)",
        "citation": "World Bank & IMF (Cerdeiro et al. 2020) Global Shipping Traffic Density (0.005-deg AIS 2015-2021), Zenodo 16894236.",
        "role": "High-resolution global modern AIS vessel density (shipping corridors & marine observation activity; tested in ablations)",
    },
    "natural_earth_countries": {
        "url": "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_0_countries.geojson",
        "filename": "geo/ne_10m_admin_0_countries.geojson",
        "license": "Public Domain (Natural Earth)",
        "citation": "Natural Earth 1:10m Admin 0 Countries.",
        "role": "Nearest sovereign jurisdiction & World Bank income/hydrographic reporting capacity group",
    },
}


def wave2_disk_usage_gib() -> float:
    total = 0
    for d in (RAW_DIR, INTERIM_DIR, PROCESSED_DIR):
        if d.exists():
            for p in d.rglob("*"):
                if p.is_file():
                    total += p.stat().st_size
    return total / (1024**3)
