# Extra Survey v2 — Inventario Opcional Abierto (1 m) y Adaptador Modal (`GOAL_SPEC_V2` §1.3.7)

15 de diciembre de 2026 · CPU local (≤ 2 hilos) · **0 USD** en Modal/Daytona (no ejecutados) · **0** operaciones Git · **0** subagentes · **0** accesos a `data/restricted/`, sitios prohibidos, logins o evasiones WAF.

---

## 1. Resumen Ejecutivo

Se completó la preparación local de las fuentes batimétricas opcionales de alta resolución (`0,5–4 m`, anónimas, sin clave) previstas en `docs/GOAL_SPEC_V2.md` §1.3.7, reutilizando y auditando los metadatos cacheados en `data/raw/extra_survey_v2/` (sin repetir comprobaciones ya cerradas):

- **Dos productos 1,0 m verificados y empaquetados (598 trabajos activos en total, `0` solape con `data/interim/survey_v2/jobs.jsonl`):**
  1. **`NL_RWS_BODEMHOOGTE_1M`** (Países Bajos, Rijkswaterstaat, **multihaz puro 1 m**, `EPSG:28992`, `CC0-1.0`, `core_strict_open=true`): **23** GeoTIFFs (`10,014 GB` totales). **12** archivos Tier 1 (`8,169 GB`) cubren **158/158** `rid`s con píxel central sumergido verificado (`z < 0` m en WCS/GeoTIFF, `158` `wreck_id` enlazados, `154` clústeres a 100 m). **Alta prioridad — merece mucho la pena.**
  2. **`FR_SHOM_LITTO3D_1M`** (Francia, SHOM/IGN Litto3D®, **1 m LiDAR/multihaz**, `.7z` con `.asc` de 1 km, `Etalab-2.0` en 17/21 campañas con cruces): **575** trabajos activos (**554** con píxel opaco en centro WMS-R = `425,783 GB`, **21** solo cercanos = `18,575 GB`). **Solo merece la pena el codo de alto rendimiento** (los archivos recientes de 1–6 GB están inflados por nubes de puntos `.xyz`/`.laz`):
     - **Oleada 2 (`≤ 30 GB`):** **282** teselas (`29,560 GB`, **100 % `Etalab-2.0`**) → **2.090** `rid`s (**1.658** entidades `linked`+SHOM, **793** clústeres únicos a 100 m = **62,9 %** de los 1.260 clústeres elegibles en apenas **6,9 %** del volumen total).
     - **Oleada 3 opcional (`30–100 GB`):** **113** teselas (`69,478 GB`) → **+727** `rid`s (**+267** clústeres a 100 m; total acumulado 1.060/1.260 = **84,1 %**).
     - **Cola pesada (`> 100 GB`, NO recomendada):** **142** teselas (`300,006 GB`) → solo **+447** `rid`s (**+200** clústeres a 100 m; **1,49 `rid`s/GB**).
- **Fuentes opcionales descartadas o diferidas (300 filas en `excluded_jobs.jsonl`):** Noruega (`NHM_DTM_TOPOBATHY` 1 m: solo 36 `rid`s / 21 `wreck_id` en 8 teselas vía ImageServer; MAREANO 5 m/50 m clasificado costero por ley de defensa; NGU Oslofjord 1 m: API 404 y ≤ 35 `wreck_id`), Canadá (CHS NONNA-10/100: demasiado grueso `10–100 m`; OGSL: solo 4 campañas locales), SHOM 5 m (`L3D_MAR_LR_2011` y `L3D_MAR_PNMI_2012` verificados en vivo como `MNS 5 m` únicamente; `MNT_COTIER_*_5m`), SHOM `Morbihan 2015` (16/16 reemplazadas por `BZH 2018–2021`), RWS 10–100 m, Alemania BSH (404), Escocia Marine Data (404) y EMODnet DTM (~115 m).
- **Corrección crítica detectada en `cloud.py` heredado:** Al ejecutar las pruebas unitarias se detectó `os.path.lstat(...)` (en lugar de `os.lstat(...)`) en `_dir_bytes`, que habría fallado en toda descarga en Modal. Además se endureció la validación de redirecciones salto a salto, `SHOM_EXCLUDE_RE` (delimitador `.` y `MNS`), guardia contra pares de años (`2018_2021`) en `SHOM_TILE_KM_RE`, tokens CRS de Polinesia/RGF93 y paridad completa de etiquetas GDAL (`credit`, `source_crs`, `source_url`) y metadatos (`masked_nonnegative_pixels`, `masked_below_min_pixels`) con `pipeline/survey_v2/cloud.py`.

### Entregables y huellas SHA-256

| Archivo | Filas / Tamaño | SHA-256 |
|---|---:|---|
| `data/interim/extra_survey_v2/jobs.jsonl` | 598 · 1,62 MB | `155bd18c304112c408da7e6532c5a8645c334c0f362354588a1ff4bbfe396c60` |
| `data/interim/extra_survey_v2/jobs_nl_rws_bodemhoogte_1m.jsonl` | 23 · 50,3 KB | `36498c9934f3da0a79fd3d46b8c4acd6f9b1834d1dabceb484108ca22d27614a` |
| `data/interim/extra_survey_v2/jobs_fr_shom_litto3d_1m.jsonl` | 575 · 1,57 MB | `9370d6723dfbc98792d9d05425d2800b81ec96fcd4d1003c60f5a2e91101b188` |
| `data/interim/extra_survey_v2/excluded_jobs.jsonl` | 300 · 128,5 KB | `7e230c8dc4d3a87934376902986c7b9619fd8e9056aedae58d3d3cdfc5cd2639` |
| `data/interim/extra_survey_v2/index_summary.json` | 21,7 KB | `e9db75be9e5e5ffd176ff5084b0821956f4a7eed7c2b07e82627bdcae3bd827f` |
| `data/interim/extra_survey_v2/verify_summary.json` | 8,2 KB | `92ef582d2d392d2ba7a8ed961dd7b1808156188e97f70efa4dbb35a257813bb1` |
| `data/interim/extra_survey_v2/verify_receipts/*.receipt.json` | 8 · 24,1 KB | *(recibos individuales por caso en vivo)* |
| `pipeline/extra_survey_v2/{__init__,cloud,build_index,verify_local}.py` + `README.md` | ~172 KB | — |

---

## 2. Priorización, Oleadas y Estimación en Modal

> **Nota anti-inflación:** En Francia, `HERITAGE`, `UKHO` y `external_fr_shom` (aún pendiente de enlazado en `linked.parquet` v1) registran a menudo el **mismo** pecio por triplicado. Por ello se reportan simultáneamente `rid`s brutos, entidades (`linked` + no enlazados) y **clústeres espaciales deterministas a 100 m** (y 50 m en el resumen). Además, para SHOM el cribado previo proviene de la transparencia (alfa) del WMS-R (`EPSG:3857`), que confirma presencia de dato renderizado pero **no** garantiza signo `z < 0` ni cobertura `≥ 10 %` en la ventana 193×193 m (ver §4.2).

### 2.1 Por oleada recomendada (perfil Modal `survey`: 8 vCPU, 32 GiB RAM, `region="us-east"`, `$0,00030772/s`)

| Oleada | Tier | Producto(s) | Jobs | `core_strict_open` | Volumen (GB) | `Δ rid`s | `Δ ent.` | `Δ clúst. 100 m` | `rid`s / GB | Cómputo est. (USD) | Reserva sug. (USD)* | Recomendación |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `wave1_rws_core` | 1 | `NL_RWS_BODEMHOOGTE_1M` | 12 | 12/12 | 8,169 | 158 | 158 | 154 | 19,34 | `$0,09–$0,28` | `$0,92` | **EJECUTAR** (100 % `z < 0` verificado, sin `.7z`) |
| `wave2_shom_30gb` | 2 | `FR_SHOM_LITTO3D_1M` | 282 | 282/282 | 29,560 | 2.090 | 1.658 | 793 | 70,70 | `$0,30–$0,83` | `$1,51` | **EJECUTAR** tras piloto `< $0,25` |
| `wave3_shom_100gb` | 3 | `FR_SHOM_LITTO3D_1M` | 113 | 109/113 | 69,478 | 727 | 597 | 267 | 10,46 | `$0,57–$1,82` | `$2,56` | **OPCIONAL** (si sobra presupuesto de batimetría) |
| `wave4_shom_heavy_tail_optional` | 4 | `FR_SHOM_LITTO3D_1M` | 142 | 140/142 | 300,006 | 447 | 367 | 200 | 1,49 | `$2,35–$7,74` | `$8,83` | **NO** en Fase 1B (nubes `.xyz` pesadas) |
| `wave5_repeat_or_near_only` | 4 | RWS (1) + SHOM (38) | 39 | 37/39 | 45,452 | 0 | 0 | 0 | 0,00 | `$0,39–$1,44` | `$2,15` | **NO** (18 solapados + 21 solo `near`) |
| `wave6_background_ssl_froc` | 5 | `NL_RWS_BODEMHOOGTE_1M` | 10 | 10/10 | 1,707 | 0 | 0 | 0 | 0,00 | `$0,04–$0,08` | `$0,71` | **OPCIONAL** (solo SSL/fondo; 0 hits exactos) |

*\*Reserva sugerida según fórmula de `pipeline/cloud/runner.py` (`(t_max + 90 s) × tasa × 1,06 + $0,60` colchón de tráfico); excluye compilación única de imagen (~2–3 min). Saldo disponible en `pipeline/MODAL_BUDGET_LEDGER.md` al momento de la auditoría: `$22,29` (`$5` orientativos para batimetría).*

### 2.2 Curva de rendimiento acumulado de `FR_SHOM_LITTO3D_1M` (selección voraz por `Δ clúst. 100 m / GB`)

| Tope (GB) | GB reales | Teselas | Clústeres 100 m (% de 1.260) | Entidades (`lk` + SHOM) | `rid`s (% de 3.264) |
|---:|---:|---:|---:|---:|---:|
| 5 | 5,050 | 117 | 367 (29,1 %) | 731 | 937 (28,7 %) |
| 10 | 10,001 | 158 | 521 (41,3 %) | 1.102 | 1.377 (42,2 %) |
| 20 | 20,101 | 233 | 690 (54,8 %) | 1.447 | 1.813 (55,5 %) |
| **30** | **30,629** | **283** | **802 (63,7 %)** | **1.677** | **2.119 (64,9 %)** |
| 50 | 50,111 | 341 | 922 (73,2 %) | 1.950 | 2.447 (75,0 %) |
| 75 | 75,696 | 371 | 1.010 (80,2 %) | 2.160 | 2.702 (82,8 %) |
| **100** | **100,169** | **396** | **1.062 (84,3 %)** | **2.259** | **2.821 (86,4 %)** |
| 200 | 200,006 | 461 | 1.171 (92,9 %) | 2.449 | 3.053 (93,5 %) |
| 300 | 302,200 | 508 | 1.229 (97,5 %) | 2.562 | 3.193 (97,8 %) |
| Todo `Δ>0` | 399,045 | 537 | 1.260 (100 %) | 2.622 | 3.264 (100 %) |

*(Las 17 teselas elegibles restantes con `n_ctr > 0` hasta 554 tienen `0` ganancia marginal por solape entre campañas, más 3 excluidas `> 6 GiB` o multivolumen que contenían 115 `rid`s adicionales: `3.379 − 3.264 = 115`.)*

---

## 3. Auditoría Detallada por Proveedor

### 3.1 Países Bajos — Rijkswaterstaat `bodemhoogte_1mtr` (`NL_RWS_BODEMHOOGTE_1M`)
- **Acceso y licencia:** 23 GeoTIFFs públicos directos en `https://downloads.rijkswaterstaatdata.nl/bodemhoogte_1mtr/` (23/23 `HEAD 200 OK`, `Accept-Ranges: bytes`, 18 `NAP` actualizados dic 2026 + 5 `LAT` actualizados mar 2026). ISO XML oficial (`rws_sample_{nap,lat,wadden}.xml`) confirma **CC0 1.0** (`creativecommons.org/publicdomain/zero/1.0/deed.nl`) y origen **100 % multihaz** (*«multibeam-lodingen»*).
- **Rendimiento verificado (`z < 0` m):** 158 `rid`s únicos (`156 UKHO` + `2 ZUID`, 100 % `core_strict_open`, 158 `wreck_id` enlazados, 157 clústeres 50 m / 154 a 100 m), profundidad verificada entre **`−43,56 m`** y **`−1,44 m`**, más 2 `sub_near5m`. Los 5 archivos `LAT` **no solapan** con sus homólogos `NAP` (0 hits comunes; cubren canales offshore del Mar del Norte). El único solape entre los 13 archivos con hits es `UKHO:28209` (`ZD_noordzee_midden_LAT` ⊂ `ZD_zeetoegangsgeul_IJmuiden_LAT`), dejando **12** archivos Tier 1 (`8,169 GB`).
- **Principales archivos:** `ZD_zuid_NAP` (823,4 MB, 54 hits, 65,6/GB), `ZD_noordzee_zuid_NAP` (587,1 MB, 30 hits, 51,1/GB), `NN_waddenzee_NAP` (1.439,4 MB, 33 hits, 22,9/GB), `ZD_zeetoegangsgeul_Rotterdam_LAT` (1.846,5 MB, 13 hits; nota: 4 sondas WCS dieron error y se probarán directamente en el GeoTIFF en Modal), `ZD_noord_NAP` (1.092,0 MB, 9 hits), `ZD_zeetoegangsgeul_IJmuiden_LAT` (595,8 MB, 7 hits).
- **Matiz `MASS`:** `MN_noord_NAP` (IJsselmeer, 719,6 MB) tiene 0 hits exactos verificados pero 177 registros `MASS` con `coord_precision="approximate"`; queda en Tier 5 (`wave6_background_ssl_froc`).
- **Otros servicios RWS descartados (verificados en vivo vía WCS `DescribeCoverage`):** `bathymetrie_ncp` (**100 m**), `bodemhoogte_zeeland` (**10 m**), `bodemhoogte_ijsselmeergebied` (**20 m**) y `bodemhoogte_20mtr` (**20 m**).

### 3.2 Francia — SHOM / IGN Litto3D® (`FR_SHOM_LITTO3D_1M`)
- **URL de descarga real (trampa detectada en vivo):** `shom_prepkg.xml` anuncia `.../prepackageGroup/{group}/file/{fileName}`, que devuelve **HTTP 404**. La URL funcional verificada (`HEAD 200 OK`) es:
  `https://services.data.shom.fr/INSPIRE/telechargement/prepackageGroup/{group}/prepackage/{prepackage}/file/{fileName}`.
- **Licencia:** `<Fees>none</Fees><AccessConstraints>none</AccessConstraints>` en el servicio INSPIRE. 17/21 campañas con hits están confirmadas como **`Etalab-2.0` (`lov2`)** en `data.gouv.fr` y/o XML ISO embebido (`core_strict_open=true`). Las 4 campañas `L3D_LIDAR_RANCE_2019` y `L3D_LIDAR_POLYNESIE_{BOR,MOO,TAHITI}_2015` (que no aparecieron en la búsqueda de `data.gouv.fr`) quedan etiquetadas honestamente como `presumed_open_unlabeled` (`core_strict_open=false`) hasta verificar su XML al descomprimir en Modal (**0** de ellas entran en `wave2_shom_30gb`).
- **Cobertura y exclusiones SHOM (de 27 grupos batimétricos en `shom_prepkg.xml`):**
  - **22** grupos 1 m activos (21 con cruces exactos + `TAHARUU_2015` con 3 teselas y 0 cruces): 2.843 prepaquetes totales → **792** con cruce de pecio exacto (2.051 sin cruce, no descargados ni medidos por ser >1 TB de nubes de puntos).
  - **2** grupos descartados tras abrir sus `.7z` en vivo: **`L3D_MAR_LR_2011`** (35 teselas con cruce, `0740_6255.7z`) y **`L3D_MAR_PNMI_2012`** (26 teselas con cruce, `0105_6835.7z`) contienen **únicamente `MNS` a `cellsize = 5 m` (`201×201`)**, sin `MNT 1 m` (y `PNMI_2012` está 42/42 solapada por `FINISTR_2014`).
  - **1** grupo reemplazado: `L3D_MAR_MORBIHAN_2015` (16/16 teselas cubiertas por `LITTO3D_BZH_2018_2021`).
  - **2** grupos `MNT_COTIER_*_5m` (Île de Ré y Port Saint-Malo): descartados por `5 m > 4,05 m`. `BATHYELLI` es rejilla de separación vertical (elipsoide↔cero hidrográfico), no batimetría.
  - **3** teselas 1 m excluidas por tamaño/formato: `LITTO3D_SPM_2023/0560_5185` (**16,33 GB**, multivolumen `.7z.001`/`.002`), `LITTO3D_STMARTIN_2019/0490_2000` (**7,27 GB** `> 6 GiB`) y `L3D_MAR_CORSE_2017_2018/1195_6065` (**6,86 GB** `> 6 GiB`).
  - **214** teselas descartadas por `no_wmsr_alpha_at_wreck` (`n_ctr = 0` y `n_near = 0`).
- **Principales campañas en `wave2_shom_30gb` (282 teselas, 29,56 GB):** `LITTO3D_FINISTR_2014` (73), `LITTO3D_PACA_2015` (70), `LITTO3D_LR_2009` (23), `LITTO3D_GUAD_2016` (22), `LITTO3D_MART_2016` (21), `LITTO3D_BZH_2018_2021` (19), `L3D_MAR_NHDF_2016_2018` (18), `LITTO3D_NAQ_2020_2022` (12), `LITTO3D_EPARSES_2012` (8), `L3D_MAR_CORSE_2017_2018` (7), más `REUNION` (3), `ROCHES_DOUVRES_BARNOUIC` (2), `STMARTIN` (2), `MAYOT` (1), `STBARTHELEMY` (1).
- **Desglose de `rid`s elegibles (`3.264` total; `1.683` `wreck_id` enlazados; `1.376` clústeres 50 m; `1.260` clústeres 100 m):** `HERITAGE` 1.217, `UKHO` 1.108, `external_fr_shom` 939 (`2.325` `core_strict_open`).
- **Advertencia sobre archivos `.7z` sólidos:** Los `.7z` de SHOM recientes empaquetan `.xyz`/`.laz` junto a los `.asc`. Si un archivo es sólido (LZMA), extraer un único `.asc` puede obligar a descomprimir bloques previos en CPU. Usar `p7zip-full` (`7z`) en Modal y ejecutar siempre un piloto `< $0,25` antes de lanzar `wave2`.
- **Nota `BATHYELLI` / `datagouv`:** En `LITTO3D_*` (tierra-mar), `cloud.py` enmascara estrictamente `z ≥ 0` a `NaN`.

### 3.3 Otras fuentes §1.3.7 descartadas o diferidas (evidencia en `optional_sources_probe.json`)

| Fuente | Acceso / Estado | Licencia | Resolución | Rendimiento / Motivo | Veredicto |
|---|---|---|---|---|---|
| **Noruega Høydedata** (`NHM_DTM_TOPOBATHY_25832/33/35`) | ArcGIS ImageServer (`maxImageWidth=4096`, sin descarga preempaquetada ni checksum) | Abierto (Kartverket) | 1 m `F32` | De 4.511 entradas `bathy` (40 teselas no vacías), solo **36 `rid`s** (`20 KART` + `16 UKHO`) → **21 `wreck_id` únicos** (~20 lugares) en **8 teselas** UTM 32N (`z ∈ [−14,37, −1,17]`, mediana `−6,19 m`) | **Diferida** (bajo rendimiento + requiere tiled `exportImage`) |
| **Noruega MAREANO / Kartverket** | Geonorge (`13b707ad-...`) | Abierto / NLOD | 5 m offshore / **50 m costero** | Ley de defensa noruega clasifica `> 50 m` en aguas territoriales; 5 m solo offshore (`> 4,05 m`) | **Descartada** (legal + gruesa) |
| **Noruega NGU Oslofjord 1 m** | Geonorge (`80321d12-...`) · API `nedlasting.ngu.no` devolvió **HTTP 404** | Abierto (`noConditionsApply`) | 1 m | Cota superior bbox completo: 63 `rid`s / **35 `wreck_id`** (solapa con Høydedata) | **Diferida** (404 + bajo rendimiento) |
| **Canadá CHS NONNA** | WCS `nonna-geoserver.data.chs-shc.ca` (`200 OK`) | `OGL-Canada` + PDF NONNA | **10 m y 100 m** (`NONNA 10` / `100`) | Supera `4,05 m` y el corte duro `5,05 m` de `sea.py` | **Descartada** (gruesa) |
| **Canadá OGSL** | CKAN `catalogue.ogsl.ca` (`200 OK`) | `CC-BY-4.0` | Variable | Solo 4 campañas locales de batimetría en San Lorenzo (sin malla nacional) | **Diferida** (fragmentada) |
| **Alemania BSH / Escocia Marine** | WCS / CKAN-DKAN | — | — | **HTTP 404** (BSH DUWHAS requiere login/WAF, no intentado) | **Descartada** (404 / login) |
| **EMODnet Bathymetry DTM** | WCS (`200 OK`) | Abierto | **~115 m** | Demasiado gruesa para cascos | **Descartada** (gruesa) |

---

## 4. Verificación Local (CPU, ≤ 2 hilos, 0 MB crudos retenidos)

Ejecutado `python -u -m pipeline.extra_survey_v2.verify_local` (`exit 0`, **13 s** totales, backend `.7z` local: `bsdtar 3.5.3` / `libarchive 3.7.4`) y verificación sintáctica AST (`4/4` módulos OK).

### 4.1 Pruebas unitarias, seguridad y esquema (**11/11 PASS**, offline)
- `blocked_and_non_allowlisted_urls`: bloquea `wrecksite.eu`, `uboat.net`, `seabed.admiralty.co.uk`, `gmwd`, hosts ajenos, `http://`, credenciales en URL y `file://remoto` con `PermissionError` antes de abrir red.
- `unsafe_job_id`: rechaza `../escape`, `a/b`, espacios, vacío, `.`, `..` y `> 160` caracteres.
- `redirect_allowlist_guard`: bloquea `302 → wrecksite.eu` en 1 sola llamada (sin seguir ni reintentar) y acepta `302` relativo al mismo host permitido.
- `no_retry_401_403`: exactamente 1 intento en HTTP `401` y `403` con `max_retries=3`.
- `scratch_budget_guard`: dispara `OSError` al superar `max_scratch_bytes` *(detectó el bug `os.path.lstat` en `cloud.py` heredado)*.
- `shom_member_filters_and_crs`: conserva `MNT1m`/`MNT1M`/`MNT` 1 m; descarta `MNT5m`, `MNS`, `foo_5m.asc`, `foo_mnt5.asc`, `Masque_*`, `Semis_*`; omite el par de años `2018_2021` y selecciona `0197_6873`; rechaza traversal (`../`), comodines (`*`) y symlinks en `rejected_members`; valida CRS (`2154`, `32620`, `5490`, `3296`, `3297`, `32737`).
- `aaigrid_validator`: acepta `xllcorner`/`xllcenter` válidos y rechaza desajustes de columnas/filas y `cellsize = 5 m`.
- `synthetic_rws_and_sea_compat`: prueba la llamada exacta de `pipeline.cloud.sea.external` + `pipeline.cloud.sea.charts` (193×193 m), `masked_nonnegative_pixels=2`, `masked_below_min_pixels=1`, verificación y rechazo SHA-256, `return_meta=False`, `prepare_job`, borrado automático y **0** claves de coordenadas en `meta`/recibos.
- `synthetic_shom_7z_and_mosaic`: `.7z` real creado con `bsdtar --format=7zip` (2 teselas 1 m adyacentes + 1 tesela 5 m), extracción selectiva, mosaico `500×250`, verificación MD5 y `sea.charts`.
- `jobs_jsonl_schema`: 598 combinados = 23 RWS + 575 SHOM + 300 excluidos; 0 IDs/URLs duplicados; 100 % URLs en allowlist; 100 % `res_m ≤ 4,05`; 100 % `scratch_safe_15gib=true`; 100 % `evaluation_default=false`; 0 campos `points` incrustados; 0 solape con `survey_v2`; SHA-256 exactos.

### 4.2 Pruebas extremo a extremo en vivo (**8/8 PASS**, `122,39 MB` transitorios, **`0,0 MB`** retenidos)

| Caso | Descarga (MB) | MD5 OK | CRS / Datum salida | Forma | Píxeles válidos | Enmasc. `≥ 0` | Rango `z` `[min, p50, max]` (m) | Hits `sea.charts` / esp. | Tiempo (s) |
|---|---:|:---:|---|---:|---:|---:|---|---:|---:|
| `SHOM_NHDF_maritime_1p8MB` | 1,84 | sí | `EPSG:2154` / `NGF-IGN69` | 1000×1000 | 88.763 | 0 | `[−9,99, −8,12, −5,02]` | **3 / 3** | 0,69 |
| `SHOM_BZH_landsea_2p9MB` | 2,90 | sí | `EPSG:2154` / `NGF-IGN69` | 1000×2000 | 54.634 | 0 | `[−26,52, −20,90, −2,44]` | **0 / 3** *(a)* | 0,81 |
| `SHOM_MART_utm20n_1p8MB` | 1,76 | sí | `EPSG:32620` / `MART87` | 2000×1000 | 589.669 | 28.205 | `[−50,50, −34,26, −0,01]` | **3 / 3** | 0,53 |
| `SHOM_EPARSES_utms_2p0MB` | 2,00 | sí | `EPSG:32738` / `ZRS` | 1000×2000 | 165.450 | 0 | `[−41,51, −32,77, −4,12]` | **0 / 1** *(a)* | 0,57 |
| `SHOM_PACA_med_3p9MB` | 3,92 | sí | `EPSG:2154` / `NGF-IGN69` | 1000×1000 | 161.566 | 3.641 | `[−36,19, −18,95, −0,01]` | **1 / 1** | 0,81 |
| `SHOM_FINISTR_legacy_6p2MB` | 6,24 | sí | `EPSG:2154` / `NGF-IGN69` | 3000×3000 | 1.956.704 | 0 | `[−31,14, −25,57, −14,73]` | **3 / 3** | 1,96 |
| `RWS_ON_oost_bg_25MB` *(plain `str`)* | 24,97 | n/a | `empty_submerged` *(b)* | — | 0 | — | — | 0 / 0 | 1,69 |
| `RWS_WNN_n_hit_79MB` | 78,76 | n/a | `EPSG:28992` / `NAP` | 513×513 | 129.138 | 2.522 | `[−12,43, −6,56, −0,0004]` | **1 / 1** | 5,26 |

*(a) En `BZH_0195_6875` (`opaque_frac = 0,52 %`, 97,3 % nodata) y `EPARSES_0255_8110` (`opaque_frac = 2,41 %`, 91,7 % nodata), `_select_shom_members` extrajo correctamente las teselas de 1 km que contienen el pecio, pero los puntos caen en el borde de una franja LiDAR muy dispersa: la pirámide WMS-R WebMercator dilata píxeles opacos en los bordes mientras que `sea.charts` exige píxel central 1 m finito y cobertura `≥ 10 %` en 193×193 m. Conversión real en esta muestra de borde: **10/14 (71,4 %)** en SHOM y **1/1 (100 %)** en RWS.*
*(b) `ON_oost_NAP` es un tramo fluvial del este de Países Bajos por encima de `0 m NAP`; `empty_submerged` es el resultado correcto.*

---

## 5. Uso de Disco y Contrato con el Orquestador

- **Retenido final en Mac:** `data/raw/extra_survey_v2/` **6,7 MB** (`+0,1 MB` nuevos: `optional_sources_probe.json`), `data/interim/extra_survey_v2/` **3,3 MB**, `pipeline/extra_survey_v2/` **172 KB** → **~3,5 MB nuevos retenidos** (pico transitorio ~79 MB; límite 600 MB; `0` crudos retenidos).
- **Integración pendiente en el orquestador (fuera del alcance de escritura de este agente):**
  1. En `pipeline/cloud/sea.py` (`external()`), despachar `product in {"NL_RWS_BODEMHOOGTE_1M", "FR_SHOM_LITTO3D_1M"}` a `pipeline.extra_survey_v2.cloud.iter_rasters`.
  2. **Crítico:** En `pipeline/cloud/sea.py` (`transfer_windows()`), todo producto desconocido cae por defecto a **`EPSG:3577`**. Mantener `job["evaluation"] = False` salvo que se añada el mapeo a `EPSG:28992` (RWS) y CRS métrico regional / `default_crs` (SHOM).
  3. En `pipeline/cloud/runner.py`, añadir `.add_local_python_source("pipeline.extra_survey_v2")` y, solo para SHOM `.7z`, `.apt_install("p7zip-full")` (o `libarchive-tools` / `py7zr`).
  4. Reutilizar el patrón de `pipeline/phase1b/surveys.py` para adjuntar `points` desde `data/interim/unified/observations.parquet` usando `bbox_wgs84`.
