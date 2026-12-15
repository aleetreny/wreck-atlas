# Survey v2 — Inventario Abierto No-NOAA y Adaptador Modal (`GOAL_SPEC_V2` §1.3)

15 de diciembre de 2026 · CPU local (≤ 2 hilos) · **0 USD** en Modal/Daytona (no ejecutados) · **0 accesos a sitios prohibidos / logins / evasiones WAF**.

## 1. Resumen Ejecutivo

Se implementó `docs/GOAL_SPEC_V2.md` §1.3 (excluyendo NOAA BlueTopo/NCEI/S-102) produciendo:
- **Índice priorizado y deduplicado de descarga nueva:** `data/interim/survey_v2/jobs.jsonl` (**1.611** unidades activas, 2,8 MB, `0` duplicados de ID o URL, `0` ya procesadas, `0` fuera del límite de 15 GiB de *scratch* comprimido; SHA-256 `629ef2bd3e298f4dafce11bb7e9984a52ae9e6f96d773b103e237dc0eb1b5b76`).
- **Registro de excluidos:** `data/interim/survey_v2/excluded_jobs.jsonl` (**478** filas, 670 KB, con motivo explícito; incluye las **30** unidades ya procesadas en oleada 3: 10 UK EA `PM_1531`, 14 INFOMAR, 6 AusSeabed; SHA-256 `7b0d1903a9bbbdfb261891e1791fec47d09ee5cf5e3f0f22c9f42c3436490cba`).
- **Auditoría completa de las 4.213 teselas UK EA:** `data/interim/survey_v2/ea_4213_tile_audit.csv.gz` (39 KB, 4.213/4.213 polígonos cruzados con `OSTN15` en `EPSG:27700`; SHA-256 `d7e3980b6aa8bfbf30c4f439c44364fdfacf50280e4f8ac29d8df2fa65053041`).
- **Resumen agregado:** `data/interim/survey_v2/index_summary.json` (6,7 KB; SHA-256 `e4003de83f65373d6cd8cf72a06fa9cebc1b0e4c4a0db3c43ea2772b7f9467ec`).
- **Adaptador autocontenido para Modal CPU:** `pipeline/survey_v2/cloud.py` (`iter_rasters(job, scratch, ...)`, `prepare_job(...)`, `ensure_ostn15(...)`), sin dependencias de ficheros del Mac salvo `jobs.jsonl`.
- **Hook opcional UKHO CHP (1 comando, 100 % offline):** `data/raw/ukho_chp/ingest.sh` + `pipeline/survey_v2/ukho_hook.py` (lee `data/interim/mbes/uk_footprints.json` en solo lectura; 0 llamadas de red).

### Alcance de cobertura (solape de huella ≠ visibilidad confirmada de casco)
- Entidades admitidas distintas en las 30 unidades no-NOAA ya procesadas (oleada 3): **158**.
- Entidades admitidas distintas en `jobs.jsonl` (1.611 unidades nuevas): **4.294**.
- **Entidades netas nuevas respecto a oleada 3:** **4.232** (unión total oleada 3 + v2: **4.390**).
- **Volumen comprimido conocido:** **56,693 GB** totales en los proveedores con `Content-Length` / S3 `Size` (**39,430 GB** en Tiers 1–3; **44,574 GB** en Tiers 1–4), más las teselas ZIP dinámicas de Defra (UK EA y SurfZone 2019), que omiten `Content-Length` y rechazan `HEAD` con HTTP `405`.

> **Nota metodológica de conteo:** `n_points` cuenta entidades distintas de `data/interim/linked.parquet` (135.933 filas → 123.676 `wreck_id`, excluyendo las 726 coordenadas de terceros disputadas de `WIID`/`HERITAGE` respecto a `public_points.parquet`) **más** ubicaciones únicas (~10 m) de `data/raw/regional/nz_linz/` (412 filas → 298 ubicaciones; los 13 *hulks* se reportan por separado en `n_nz_hulks`). Como `NZ_LINZ` aún no está enlazado con `AUCHD` en `linked.parquet` (Bloque A), en Nueva Zelanda ambos prefijos no están cruzados entre sí; cada fila incluye `n_public_points` (estricto sobre `public_points.parquet`), `n_points_exact` (excluyendo calidades gruesas `1km`/`5km`/`named location`/`approximate`/`unreliable`/`location_unconfirmed`), `n_nz_linz`, `n_nz_hulks`, `n_v2_extra_points` (`MASS` + `external_fr_shom`, informativo) y `n_by_source`.

---

## 2. Cobertura por Producto y por Tier

### 2.1 Por producto (`jobs.jsonl`, excluyendo ya procesados)

| Producto | `source_kind` | Licencia | Jobs | Con `n_points>0` | Tier 1–3 | Entidades únicas en producto | `Σ n_new_points_greedy` | Tamaño conocido (GB) | Máx. unidad (MB) | Área huella sumada (km²) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `UK_EA_COASTAL` | `multibeam` | OGL-3.0 | 265 | 110 | 72 | 240 | 216 | *dinámico* | *dinámico* | 2.010,50 *(unión total EA: 1.561,50)* |
| `UK_EA_RIVERINE` | `multibeam` | OGL-3.0 | 269 | 22 | 4 | 40 | 12 | *dinámico* | *dinámico* | 1.390,52 *(unión total EA: 795,00)* |
| `UK_EA_SURFZONE_2019` | `blended_mbes_lidar_voidfilled` | OGL-3.0 | 264 | 264 | 220 | 781 | 670 | *dinámico* | *dinámico* | 3.259,93 *(solo polígonos MBES)* |
| `INFOMAR` | `multibeam` (280) / `topobathy_lidar` (20) | CC-BY-4.0 | 300 | 230 | 200 | 2.926 | 2.907 | 26,343 | 1.090,95 | 146.285,21 |
| `AUSSEABED` | `multibeam` (72) / `multibeam_lidar` (1) | CC-BY-4.0 | 73 | 32 | 27 | 199 | 199 | 24,960 | 2.802,63 | 86.389,23 *(51.615,53 con pecios; 34.773,70 bbox fondo)* |
| `NZ_COASTAL_1M` | `topobathy_lidar` | CC-BY-4.0 | 377 | 71 | 67 | 225 | 225 | 4,458 | 56,23 | 3.239,04 |
| `NZ_COASTAL_2M` | `topobathy_lidar` | CC-BY-4.0 | 63 | 34 | 3 | 179 | 3 | 0,932 | 80,65 | 2.310,85 |
| **Total** | — | — | **1.611** | **763** | **593** | **4.294** *(unión)* | **4.232** | **56,693** | **2.802,63** | — |

### 2.2 Por nivel de prioridad (selección voraz marginal tras descontar oleada 3)

| Tier | Etiqueta | Jobs | Desglose por producto | `Σ n_new_points_greedy` | `Σ n_points_exact` *(con solape)* | Tamaño conocido (GB) |
|---:|---|---:|---|---:|---:|---:|
| 1 | `wreck_pure_mbes_new` (`≤ 5 m`) | 290 | INFOMAR 188, UK_EA_COASTAL 72, AUSSEABED 26, UK_EA_RIVERINE 4 | 2.620 | 2.047 | 37,836 |
| 2 | `wreck_topobathy_lidar_new` | 83 | NZ_COASTAL_1M 67, INFOMAR 12 (LiDAR), NZ_COASTAL_2M 3, AUSSEABED 1 (`Multibeam \| LiDAR`) | 327 | 68 | 1,594 |
| 3 | `wreck_surfzone_mbes_new` | 220 | UK_EA_SURFZONE_2019 220 *(220/220 incluyen NNRCMP/CCO)* | 670 | 675 | *dinámico* |
| 4 | `wreck_6_to_10m_new` (12) / `wreck_repeat_or_overlap` (159) | 171 | UK_EA_SURFZONE_2019 44, UK_EA_COASTAL 38, INFOMAR 31, NZ_COASTAL_2M 31, UK_EA_RIVERINE 18, AUSSEABED 5, NZ_COASTAL_1M 4 | 615 *(solo los 12 de 6–10 m)* | 671 | 5,143 |
| 5 | `background_ssl_froc` (`n_points == 0`) | 847 | NZ_COASTAL_1M 306, UK_EA_RIVERINE 247, UK_EA_COASTAL 155, INFOMAR 69, AUSSEABED 41, NZ_COASTAL_2M 29 | 0 | 0 | 12,119 |

---

## 3. Auditoría por Proveedor

### 3.1 UK Environment Agency (4.213/4.213 teselas revisadas)
- **Verificación en vivo:** `Bathymetry_Catalogues/FeatureServer/0` devolvió `count = 4.213` el 15 dic 2026 (idéntico a las copias locales `data/raw/uk_survey/ea_index_{0,2000,4000}.json`).
- **Composición:** **2.679** `COASTAL MULTIBEAM` + **1.534** `RIVERINE MULTIBEAM`, **65 proyectos**, **2.145** referencias `os_ref` únicas, **277** cuadrados de 5 km (`os_ref_5k`), años **2010–2022**, **544** unidades de descarga `(srvy_type, year, resolution, os_ref_5k)` en `https://environment.data.gov.uk/tiles/collections/survey/{bathymetry_coastal_multibeam|bathymetry_riverine_multibeam}/{year}/{res}/{os_ref_5k}`.
- **Área huella:** 4.150,02 km² sumados entre campañas/años; **2.080,50 km²** de unión no solapada (1.561,50 km² costero, 795,00 km² fluvial).
- **Cruce con catálogo (`OSTN15` activo):** 355/4.213 polígonos intersectan `linked` (353 intersectan `public_points`), repartidos en **32 proyectos** (**31 nuevos** más allá de `PM_1531`). Principales proyectos nuevos: `PM_1915` (42 unidades, 2019–2020, 54 teselas con cruce), `PM_1295` (42 unidades, 2012–2013, 36 teselas), `PM_2031` (17 unidades, 2021, 36 teselas), `PM_1841` (12 unidades, 2018, 30 teselas), `PM_1694` (15 unidades, 2016, 27 teselas), `PM_1824` (7 unidades, 2018, 25 teselas), `PM_1801` (fluvial, 17 unidades, 2017–2018, 18 teselas).
- **Exclusión `PM_1531`:** Las **10** unidades de 5 km presentes en el índice (109 filas) cuyas URL coinciden con `data/interim/uk_survey/manifest.json` (que registró 13 URL contando 3 teselas limítrofes `TG5500`/`TM5585`/etc.) quedaron excluidas en `excluded_jobs.jsonl`. *(Nota: 7 ASCII de `PM_1531` permanecían en `missing` en el manifiesto previo por corrupción transitoria de Defra.)*
- **Anomalías reales verificadas en Defra:**
  1. `HEAD` devuelve HTTP `405` y `GET` omite `Content-Length`.
  2. 22 filas del proyecto `PM_1685` (2016 fluvial) omiten la extensión en `filename` (p. ej. `se9424_20160119`); al descargar `SE9020`, Defra entrega el fichero completo `se9424_20160119mb.asc` (10/10 ASCII válidos mosaqueados).
  3. Las 40 filas catalogadas con `resolution = 1` (2013 fluvial, `PM_1379`) entregaron en la prueba `SK7595` cabeceras ASCII con `cellsize = 0.5` m (`cloud.py` usa siempre el `cellsize` real de la cabecera).
  4. Como documentó `UK_SURVEY.md`, Defra puede devolver filas ASCII truncadas con CRC válido; `cloud.py` valida cabecera y número de tokens por fila y reintenta hasta `max_retries`.

### 3.2 UK Channel Coast Observatory (`coastalmonitoring.org`) y hallazgo `SurfZone_DEM_2019`
- **Acceso directo CCO:** Verificado el 15 dic 2026 (`data/raw/survey_v2/cco_probe_receipt.json`). Las descargas de batimetría y el servicio WMS (`https://maps.coastalmonitoring.org/ccoresources/wms/wms3.php`) **exigen cuenta registrada gratuita** (el WMS devolvió HTTP `401 Unauthorized` y `/mapviewer/` HTTP `403 Forbidden`; no se reintentaron ni se evadieron). `robots.txt` prohíbe `/cco/` y se respetó. La API pública (`/ccoresources/api/`) cubre únicamente observaciones en tiempo real (oleaje/marea/meteo con API key). `/ccoresources/shapefiles/` solo contiene vectores. En `data.gov.uk` CKAN, los registros MEDIN de CCO *swath bathymetry* (hasta 2025, OGL v3.0) son solo metadatos (`resources: []`).
- **Alternativa anónima verificada (`UK_EA_SURFZONE_2019`):** `SurfZone_DEM_2019_Extents` en ArcGIS de EA contiene **1.951 polígonos `Multi-Beam SONAR`** (unión **4.648,70 km²**, 635 teselas de 5 km) descargables directamente sin login en `https://environment.data.gov.uk/tiles/collections/survey/surfzone_dem_2019/2019/2/{os_ref_5k}` (GeoTIFF 2 m, OGL v3.0). Es un producto compuesto (LIDAR + MBES + relleno de huecos), pero sus polígonos `Multi-Beam SONAR` incorporan batimetría de los programas regionales NNRCMP/CCO (Southeast: 109 teselas activas, Northeast: 68, Southwest: 30, East Riding: 16, Northwest: 5, además de EA: 45).
- Se cruzaron los pecios **exclusivamente** contra los polígonos `Multi-Beam SONAR` (no LIDAR ni *void fill*): **264** teselas con cruce (**781** entidades; **670 netas nuevas** respecto a EA puro, en **220** teselas Tier 3, **220/220** con aporte NNRCMP/CCO). Las 371 teselas SurfZone sin pecios quedaron fuera de `jobs.jsonl`.

### 3.3 UKHO CHP (`seabed.admiralty.co.uk`)
- Sigue requiriendo login interactivo; **no bloqueante** y **0 accesos de red**.
- Se dejó el hook de 1 comando en `data/raw/ukho_chp/ingest.sh` (`README.md` + `pipeline/survey_v2/ukho_hook.py`), cruzando ficheros depositados localmente contra `data/interim/mbes/uk_footprints.json` (86 campañas `HI*` en solo lectura; top: `HI1580` con 66 registros UKHO, `HI1586` con 54, `HI1366` con 40).

### 3.4 Irlanda — INFOMAR (CC BY 4.0)
- **373** filas en `IE_GSI_MI_Marine_Download_Seabed_Survey_Leg_Data_IE_Waters_WGS84` (verificado en vivo). **46** carecen de `GRID_URL` HTTP (45 `Bathymetry Unavailable` + 1 vacío). Las 327 restantes corresponden a **326** URL distintas (`CV13_SEAI_4` tenía 2 polígonos apuntando al mismo ZIP, unificados).
- **Exclusiones:** 14 ya procesados (`ie_*.zip`), 5 gruesos `> 10 m` (25–150 m), **7 con HTTP `404`** en `HEAD` (`KRY15_01`, `KRY15_03`, `KRY15_04`, `KRY15_05`, `GEO19_02`, `KRY19_02`, `KRY21_01`).
- **Activos:** **300** jobs (**26,343 GB** totales, máx. **1.090,95 MB** `infomar_CV10_01`): **280** `multibeam` + **20** `topobathy_lidar` (`Li_03/06/08/10`, bahías de 5 m). Resoluciones nominales: `1 m` (2), `2 m` (106), `5 m` (180), `7 m` (1), `10 m` (11). CRS: `EPSG:32629` (284), `EPSG:32630` (12), `EPSG:4326` (4 campañas `TC26*`, reproyectadas automáticamente). Incluyen **486** enlaces directos `SURVEY_ID` de `IE_GSI_MI_Shipwrecks_IE_Waters_WGS84_LAT` (de 608 totales).
- **Trampa Deflate64 / expansión 100–200×:** En los 14 `ie_*.zip` locales, 3 usan **Deflate64** (método 9): `ie_GEO16_03.zip` (18,2 MB → **3.657,3 MB** sin comprimir, 201×), `ie_GEO17_02.zip` (21,7 MB → **2.505,6 MB**, 115×) e `ie_KRY17_01.zip` (53,9 MB → **4.190,2 MB**, 78×). `cloud.py` usa `/vsizip/` en streaming para método 0/8 si el miembro no cabe en `max_scratch_bytes`, y comprueba espacio antes de extraer Deflate64 (lanzando `OSError` limpio si superase 13 GiB en Modal).

### 3.5 Australia — AusSeabed (CC BY 4.0)
- **552** capas `_L0_Coverage` en `warehouse.ausseabed.gov.au` WFS; **196** consultadas (`≤ 5 m` no satelitales, más `5–10 m` con cruce de bbox).
- **Rescate vía `MARINEDATAREGISTER_ACQUISITIONS_INDEX` (`NEWGAID`):** 56 capas `≤ 5 m` tenían `DATA_URL = "tbd"` y 1 usaba URI `s3://seabed-producthouse-open/...`. Al cruzar por `NEWGAID` con el registro (filtrando `EMBARGO=No`, `CC BY 4.0` no-NC, excluyendo `Backscatter`), se rescataron **54 capas → 21 ZIP únicos** en `files.ausseabed.gov.au/survey/` (21/21 HTTP `200 OK`), sumando **13 ZIP con pecios y 82 entidades netas nuevas** (entre ellos `DarwinHarbour-Bathymetry-1m-2015`, `DarwinHarbour-Bathymetry-1m-2010`, `WilsonsPromontoryMarineNationalPark-0.2m-2013`). Solo 3 ZIP MDR `≤ 5 m` quedaron sin capa `_L0_Coverage` (`RaineIsland-Bathymetry-2m-64m-2021.zip`, `DavisHarbourAntarcticaBathymetry-2m-2017.zip`, `MacreadieSeagrass-Bathymetry-Depth-20cm-2015.zip`).
- Las URL `seabed-producthouse-open.s3...` se resolvieron directamente al distribuidor oficial público `https://files.ausseabed.gov.au/survey/<basename>` (convención de `pipeline/mbes/expand.py`). **2** URL devolvieron HTTP `403` en `HEAD` (`KeppelBay-Bathymetry-1m-2004.zip`, `RoebuckMarineParkSurvey_26-1AU_Bathymetry_SF51_Depth_0.25m_2026.zip`) y quedaron excluidas sin reintentos.
- **Activos:** **73** ZIP únicos (**24,960 GB** totales, máx. **2.802,63 MB** `au_DarwinHarbour-Bathymetry-1m-2015`; 72 `multibeam` + 1 `multibeam_lidar` `Geographe_Marine_Park`). **32** con pecios (**199** entidades; geometrías WFS exactas en 92/92 capas con cruce de bbox). Se aceptó el archivo `SouthernGreatBarrierReefShelf-Bathymetry-2m-64m-2020zip` (errata sin punto en AusSeabed; `cloud.py` detecta ZIP por *magic bytes*).
- **Anomalías de catálogo detectadas:** `AREA_KM2` de `ElizabethMiddletonReef` estaba en m² (255 millones) → `build_index.py` recalcula siempre `area_km2` desde la geometría. `Davis_Station_Antarctica_Bathymetry__2m_2017_L0_Coverage` enlaza al ZIP `11m`, y `Wilsons_Promontory...0_25m_MSL_cog.tif` tiene paso real de **2,5 × 2,5 m** dentro del GeoTIFF.

### 3.6 Nueva Zelanda — LINZ `s3://nz-coastal` y catálogo multihaz
- **Batimetría sumergida verificada en `s3://nz-coastal`:** Bucket S3 público anónimo (`ap-southeast-2`, CC BY 4.0, 116 colecciones STAC, **2.968** objetos, `EPSG:2193` NZTM2000, datum vertical `NZVD2016`, COGs `float32` con compresión **LERC**, clave STAC `"visual"`). Se verificaron píxeles sumergidos reales (`z < 0` m) en todas las muestras: Wellington Harbour `BQ31_10000_0205.tiff` hasta **−10,40 m** (38,7 % `< 0`), Dunedin `CD17_10000_0405.tiff` hasta **−16,47 m** (42,7 % `< 0`), Bay of Islands `AV29_10000_0302.tiff` hasta **−8,40 m** (45,0 % `< 0`), Mangawhai `dem_2m` `AY32.tiff` hasta **−36,60 m** (98,4 % `< 0`).
- **Indexación regional (sin duplicar el mosaico nacional `new-zealand/` de 65 hojas):**
  - `NZ_COASTAL_1M`: **28** colecciones regionales → **377** teselas (**4,458 GB**, máx. 56,23 MB).
  - `NZ_COASTAL_2M`: **26** colecciones regionales → **63** teselas (**0,932 GB**, máx. 80,65 MB).
- **Cruce con `capture-area.geojson` exacto (54 ficheros):** `dem_1m` cubre **25** filas LINZ (20 ubicaciones únicas) + **205** `linked` (`AUCHD`) en 71 teselas (más 5 *hulks* aparte); `dem_2m` cubre **19** filas LINZ (15 ubicaciones) + **164** `linked` en 34 teselas (4 *hulks* aparte), aportando **3** entidades netas nuevas más allá de 1 m.
- **59 modelos multihaz de LINZ (`data/raw/regional/nz_linz/multibeam_catalog_index.json`):** CC BY 4.0 (1 m: 19, 2 m: 17, 4 m: 1, 5 m: 14, 10–50 m: 8). Sus servicios de exportación/WMTS en `data.linz.govt.nz` requieren API key gratuita de Koordinates (`auth_method: ["apikey"]`). El bucket anónimo `s3://nz-bathymetry` respondió HTTP `200 OK` pero contiene únicamente un `catalog.json` vacío de **616 bytes** (`0` colecciones hijas) a 15 dic 2026.

---

## 4. Interfaz para Modal CPU y Dependencias

- **Entrada:** `data/interim/survey_v2/jobs.jsonl` (esquema con `product`, `id`, `basin`, `url`, `n_points`, `n_points_exact`, `n_public_points`, `n_new_points_greedy`, `n_by_source`, `res_m`, `source_kind`, `format`, `default_crs`, `vertical_datum`, `vertical_sign`, `bytes`, `checksum`, `area_km2`, `bbox_wgs84`, `priority_tier`, `priority_rank`, `priority_score`, `license`, `credit`, `provider_meta`, y `filenames` para EA).
- **Función principal:** `pipeline.survey_v2.cloud.iter_rasters(job: dict, scratch: str, *, receipt_dir=None, receipt_out=None, return_meta=False, max_scratch_bytes=13*1024**3, cleanup_yielded=True, keep_raw=False, max_retries=3, timeout=(15.0, 180.0), threads=None)`.
- **Garantías de salida:** Cada path cedido es un `str` absoluto a un GeoTIFF monobanda `float32`, teselado 256×256, `DEFLATE` (`predictor=3`, `sparse_ok=True`, `BIGTIFF=IF_SAFER`), norte arriba, CRS proyectado horizontal en **metros**, elevación **estrictamente sumergida** (`-11000 < z < 0`, negativo hacia abajo) y `nodata = NaN` explícito, con metadatos en `src.tags()` y en `<tif_path>.meta.json`. Al avanzar el generador (`cleanup_yielded=True`), borra el GeoTIFF y su sidecar; al salir borra el archivo crudo y `scratch/<id>`.
- **Dependencias en Modal Linux Python 3.12:**
  - Base: `rasterio>=1.4` *(wheel manylinux incluye GDAL con soporte **LERC** necesario para `s3://nz-coastal`)*, `numpy`, `pyproj`, `requests`. (`scipy`, `shapely`, `pandas` no son importados por `cloud.py`.)
  - Extra recomendada: **`zipfile-deflate64>=0.2.0`** (o `apt-get install -y p7zip-full` / `unzip` como respaldo automático) para los ZIP INFOMAR con método 9 (Deflate64).
  - Opcional: `ensure_ostn15(cache_dir)` descarga la malla BSD-2-Clause `uk_os_OSTN15_NTv2_OSGBtoETRS.tif` (~3 MB, SHA-256 verificado `5d6ed64d2119952c4c559fa1fccbc594b6520fc3ec3ef2fc10be13202c4384fa`) desde `cdn.proj.org` para reproyectar puntos WGS84 → `EPSG:27700` con ~1 m de precisión (no hace falta para `iter_rasters`, que entrega EA nativamente en `EPSG:27700`).

---

## 5. Verificación Local (CPU, ≤ 2 hilos, ≤ 3 GiB)

Comando ejecutado (`exit 0`, duración total 2 m 13 s, `ruff check --select E,F,B,W --ignore E501 pipeline/survey_v2/` → `All checks passed!`):

```sh
PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps" \
  PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
  VECLIB_MAXIMUM_THREADS=2 GDAL_NUM_THREADS=2 \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.survey_v2.verify_local
```

### 5.1 Pruebas unitarias y de esquema (8/8 PASS)
- `blocked_hosts`: bloquea `wrecksite.eu`, `uboat.net`, `seabed.admiralty.co.uk` con `PermissionError` antes de abrir red.
- `unsafe_job_id`: rechaza `../escape`, `a/b`, espacios, vacío y `..` con `ValueError`.
- `non_elevation_filter`: conserva `HS52_*`, `obs_depth_*`, `*_Bathyemtry_*`; descarta `*_hs.tiff`, `*Backscatter*`, `SR_BY_*`, `BS_*`, `*_slope_*`, `*_uncertainty*`.
- `scratch_budget_guard`: dispara `OSError` al superar `max_scratch_bytes` (además, en una corrida previa sobre `ie_GEO16_03.zip` con límite 2 GiB, el guardia frenó la extracción del TIFF Deflate64 de `3.724.457.851` bytes antes de escribir en disco).
- `aaigrid_validator`: acepta cabeceras con `nodata_value` y rechaza filas con número erróneo de columnas (`col_count_mismatch_row_0`).
- `jobs_jsonl_schema`: `1.611` activos, `478` excluidos, `0` IDs/URLs duplicados, `0` hosts prohibidos, `0` fugas de ya procesados.
- `ukho_hook_offline`: carpeta vacía (`0` jobs, `0` red) + GeoTIFF sintético `20190622_HI1580_synthetic_2m.tif` emparejado contra `uk_footprints.json` (`n_points=66`) y normalizado.
- `deflate64_module_ready`: `zipfile_deflate64=True` (detectado `ie_GEO16_03.zip` método 9).

### 5.2 Pruebas extremo a extremo por proveedor (**15/15 PASS**, 18 GeoTIFF verificados píxel a píxel)
Cada GeoTIFF cedido se reabrió verificando: path `str` absoluto, `GTiff`, monobanda `float32`, CRS proyectado en metros, norte arriba, `nodata=NaN` explícito, `read_masks` consistente, **0** píxeles finitos `≥ 0` o `< -11000`, etiquetas GDAL y sidecar `.meta.json`, borrado automático al avanzar el generador (`cleanup_yielded=True`) y recibo JSON en `data/interim/survey_v2/verify_receipts/` (**58.080 bytes** totales). La primera muestra (`UK_EA_COASTAL_sample1`) se ejecutó con la firma por defecto `iter_rasters(job, scratch)` (`return_meta=False`, devuelve `str`).

| Caso | Producto / ID | Descarga (MB) | Rásteres | CRS salida (reproj.) | Paso (m) | Píxeles válidos | Área válida (km²) | Rango `z` [min, p50, max] (m) | Enmasc. `≥ 0` | Omit. | Tiempo (s) |
|---|---|---:|---:|---|---|---:|---:|---|---:|---:|---:|
| `UK_EA_COASTAL_sample1` | `uk_ea_c_2012_0p5m_TM0020` | 0,98 | 1 *(3 asc)* | `EPSG:27700` (no) | 0,5 × 0,5 | 353.405 | 0,088 | `[-3,38, -1,87, -0,01]` | 5.890 | 0 | 4,23 |
| `UK_EA_COASTAL_lattice` | `uk_ea_c_2018_0p5m_TA3500` | 0,99 | 1 *(4 asc)* | `EPSG:27700` (no) | 0,5 × 0,5 | 466.190 | 0,117 | `[-9,04, -6,89, -1,77]` | 0 | 0 | 6,05 |
| `UK_EA_RIVERINE_0p5m` | `uk_ea_r_2015_0p5m_TM1540` | 0,36 | 1 | `EPSG:27700` (no) | 0,5 × 0,5 | 124.300 | 0,031 | `[-9,15, -2,26, -0,01]` | 1.482 | 0 | 1,37 |
| `UK_EA_RIVERINE_missing_ext` | `uk_ea_r_2016_0p5m_SE9020` | 3,23 | 1 *(10 asc)* | `EPSG:27700` (no) | 0,5 × 0,5 | 1.541.649 | 0,385 | `[-8,16, -3,96, -0,01]` | 237 | 0 | 7,10 |
| `UK_EA_RIVERINE_1m` | `uk_ea_r_2013_1m_SK7595` | 1,06 | 1 *(4 asc)* | `EPSG:27700` (no) | 0,5 × 0,5 | 606.676 | 0,152 | `[-6,07, -3,21, -0,01]` | 3.572 | 0 | 3,06 |
| `UK_EA_SURFZONE_2019_cco` | `uk_ea_surfzone_2019_2m_SW3520` | 12,82 | 1 | `EPSG:27700` (no) | 2,0 × 2,0 | 2.222.889 | 8,892 | `[-53,61, -18,02, <0]` | 1.741.437 | 0 | 14,83 |
| `INFOMAR_utm_small` | `infomar_GEO11_05` | 0,65 | 1 | `EPSG:32629` (no) | 5,0 × 5,0 | 163.088 | 4,077 | `[-29,94, -3,86, <0]` | 7.687 | 0 | 8,58 |
| `INFOMAR_sample2` *(WGS84)* | `infomar_TC26015` | 31,79 | 3 | `EPSG:32629` (**sí**) | 5,63–6,36 | 8.616.734 | 311,639 | `[-207,34, …, -128,87]` | 0 | 0 | 48,79 |
| `AUSSEABED_tier1_hires` | `au_WilsonsPromontory…-0.2m-2013` | 101,61 | 1 | `EPSG:32755` (no) | 2,5 × 2,5 | 24.547.409 | 153,421 | `[-96,01, -48,23, -0,004]` | 0 | 0 | 6,54 |
| `AUSSEABED_new_sample2` | `au_PerthCanyonEM300Trials-10m-40m-2003` | 5,02 | 2 | `EPSG:32750` (no) | 10 y 40 | 1.085.973 | 905,954 | `[-4.192,69, …, -11,75]` | 0 | 0 | 0,41 |
| `AUSSEABED_local_4326_reproj` | `verify_au_fremantle_4326_local` *(file://)* | 4,95 | 1 | `EPSG:32750` (**sí**) | 1,84 × 1,84 | 1.286.764 | 4,356 | `[-57,22, -50,61, -35,63]` | 0 | 2 | 0,86 |
| `NZ_COASTAL_1M_linz` | `nz_1m_toetoes-harbour_2026_CG12_10000_0501` | 9,99 | 1 | `EPSG:2193` (no) | 1,0 × 1,0 | 3.709.099 | 3,709 | `[-8,75, -1,08, <0]` | 3.439.473 | 0 | 4,23 |
| `NZ_COASTAL_2M_linz` | `nz_2m_wellington-harbour-port-nicholson_2025-2026_BQ32` | 4,31 | 1 | `EPSG:2193` (no) | 2,0 × 2,0 | 2.244.978 | 8,980 | `[-12,10, -5,11, <0]` | 48.527 | 0 | 2,22 |
| `INFOMAR_local_deflate64` | `verify_ie_GEO17_02_d64_local` *(file://, método 9)* | 21,69 | 1 | `EPSG:32629` (no) | 2,53 × 2,26 | 4.643.797 | 26,531 | `[-34,76, -4,85, -0,10]` | 0 | 0 | 5,04 |
| `INFOMAR_local_vsizip_fallback` | `verify_ie_GEO16_01_vsizip_local` *(file://, tope 500 MiB)* | 38,41 | 1 | `EPSG:32629` (no) | 2,19 × 2,19 | 8.279.678 | 39,577 | `[-39,65, -9,42, -0,0001]` | 8.034 | 0 | 18,99 |

### 5.3 Uso de disco, recibos y estado de alcance
- **Recibos conservados:** `data/interim/survey_v2/verify_summary.json` + `data/interim/survey_v2/verify_receipts/*.receipt.json` (**58.080 bytes**; `0` ZIPs ni GeoTIFF conservados).
- **Pico temporal en Mac:** ~2,57 GiB durante la extracción Deflate64 de `ie_GEO17_02.zip` (eliminado inmediatamente; tope 3 GiB respetado).
- **Retenido final en Mac:** ~74 MB totales (`data/raw/survey_v2/` metadatos/geometrías ~70 MB + `data/interim/survey_v2/` ~3,6 MB + `pipeline/survey_v2/` ~180 KB + `data/raw/ukho_chp/` ~8 KB).
- **No tocados:** `data/restricted/`, `web/`, manuscritos, ficheros ajenos; `git ls-files data = 0`; sin commits; sin subdelegación; sin ejecuciones de Modal ni Daytona.
