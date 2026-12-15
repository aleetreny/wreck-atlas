# Auditoría y Construcción de la Covariable Independiente de Arrecifes Marinos (`reefs`)

**Fecha de verificación en vivo:** 15 de diciembre de 2026
**Ámbito:** Capa global independiente de arrecifes marinos para uso exclusivo en modelos **descriptivos** de la Oleada 2 (`r4` y `r5`), con licencias estrictamente compatibles con el núcleo limpio (`OGL` / `PD` / `CC0` / `CC BY`), cero imputación fuera de cobertura y verificación independiente de antimeridiano, alta latitud, geodesia y fuentes externas.

---

## 1. Dictamen de Licencias y Selección de Fuentes (Verificado en Vivo)

### 1.1. Fuentes Aceptadas (Verificadas en Origen Primario — Cero NC, Cero SA, Cero ODbL)

| Fuente | Rol | Licencia Verificada en Origen Primario | Evidencia Primaria en Vivo | Cobertura y Alcance |
|---|---|---|---|---|
| **Allen Coral Atlas (ACA) v2.0 — Reef Extent (Consolidated)** | **Capa primaria global** (`r4.parquet`, `r5.parquet`) | **CC BY 4.0** (`https://creativecommons.org/licenses/by/4.0/`) | 1) `https://allencoralatlas.org/resources/` (HTTP 200): *«Allen Coral Atlas maps, bathymetry and map statistics are © 2018-2026 Allen Coral Atlas Partnership and Arizona State University Center for Global Discovery and Conservation Science and licensed CC BY 4.0»*. 2) Google Earth Engine `ACA/reef_habitat/v2_0` (HTTP 200): *«Terms of Use: CC-BY-4.0»*. 3) HUB Ocean ODP JSON-LD `608f2d92-c08d-48e1-930d-c4bb4d19a5ad` (HTTP 200): `cc-by-4.0`. | 30 provincias coralinas tropicales/subtropicales (`-31,77°` Lord Howe a `+32,71°` Bermudas), resolución nativa 5 m, aguas ópticamente someras (<15–20 m) y claras (~423.835 km²). **Excluye explícitamente mosaicos satelitales Planet (`CC BY-NC-SA 4.0`) y WDPA.** |
| **Allen Coral Atlas — Mapped Regions & Statistics** | **Máscara oficial de cobertura** + reconciliación de áreas | **CC BY 4.0** (`https://creativecommons.org/licenses/by/4.0/`) | Misma licencia primaria en `allencoralatlas.org/resources/` + HUB Ocean JSON-LD `0a1c8ed3-ba02-4bd3-92dd-9a69791724c4` (HTTP 200). | Polígonos exactos de las 30 regiones analizadas por ACA + superficie oficial por región (`reefextent.Reef.cover_sqkm`, total 423.834,80 km²). |
| **Lyons et al. (2024) — Zenodo `10.5281/zenodo.10223786`** (*Cell Reports Sustainability*) | **Control de agregación #1** (solo columna `reef_exten` de ACA) | **CC BY 4.0** | Zenodo API `records/10223786` (HTTP 200): `license.id = cc-by-4.0`, MD5 verificado `65d00a6fe24f8be4886a90afe13bb6ac`. | Malla global 0,1° × 0,1° limitada a `[-30,15°, +30,25°]` (omite Bermudas y Lord Howe). **Se ignoran estrictamente sus columnas `wcmc`, `pageo_*`, `paben_*` y `score_*`.** |
| **Natural Earth 1:10m Reefs (`ne_10m_reefs`, WDB2)** | **Control independiente #2** (no-ACA) | **Public Domain** | `https://www.naturalearthdata.com/about/terms-of-use/` (HTTP 200): dedicación explícita al Dominio Público sin restricciones. | 1.043 polilíneas (`LineString`, sin polígonos ni área) de grandes arrecifes/atolones tropicales en `[-29,98°, +28,45°]`. Demasiado gruesa para fracción de área, idónea para contraste independiente de localización. |

> **Nota crítica de linaje en ACA `Reef Extent`:** Verificado en vivo en `https://allencoralatlas.org/methods/` (HTTP 200), el producto *Reef Extent* combina exclusivamente: (1) las 12 zonas geomorfológicas de ACA, (2) la capa ML propia de ACA desarrollada para GCRMN 2020 y (3) suavizado morfológico sobre esa misma malla 5 m. La capa UNEP-WCMC 2010 solo se empleó originalmente como máscara gruesa de adquisición de escenas satelitales, no copiándose geometrías WCMC en el producto *Reef Extent* publicado bajo CC BY 4.0.

### 1.2. Fuentes Globales Descartadas (Con Evidencia Primaria en Vivo)

| Fuente | Motivo de Exclusión | Evidencia Primaria Verificada en Vivo |
|---|---|---|
| **UNEP-WCMC `WCMC-008` (Global Distribution of Coral Reefs v4.1) y `WCMC-001` (Cold-water Corals)** | **Restricción Non-Commercial (NC) + prohibición de redistribución/sublicencia** | `https://www.unep-wcmc.org/en/general-data-license` (HTTP 200): Cláusula 2 (*No commercial use*: prohíbe uso comercial tanto del dato como de *Derivative Works* sin permiso escrito) y Cláusula 3 (*No sub-licensing or redistribution*). **Trampa de agregador detectada:** el JSON-LD de HUB Ocean (`b6d0b072-519a-4e25-82a4-7c7f6a575161`) etiqueta WCMC-008 como `CC BY-SA 4.0`, contradiciendo tanto nuestra política anti-SA como la licencia NC primaria de UNEP-WCMC. |
| **WRI *Reefs at Risk Revisited* (2011)** | **Términos heredados de UNEP-WCMC (NC) + reporte CC BY-NC-ND 3.0 + enlace de descarga caído** | Su capa base de arrecifes hereda la compilación UNEP-WCMC/Millennium/ReefBase bajo condiciones UNEP-WCMC; `wri.org/data/reefs-risk-revisited-data-sets` devuelve HTTP 404. |
| **Harris et al. (2014) Global Seafloor Geomorphic Features Map (`bluehabitats.org`) — subcapa Coral Reefs** | **Términos incompatibles de terceros ocultos tras licencia agregada CC BY 4.0** | Aunque el paquete GSFM general se distribuye bajo CC BY 4.0 (`bluehabitats.org/?page_id=58`, HTTP 200), su categoría *Coral Reefs* procede directamente de *Reefs at Risk Revisited* / UNEP-WCMC. Excluida por contaminación de terceros. |
| **NOAA Coral Reef Watch (CRW) máscara de píxeles 5 km** | **Linaje de terceros UNEP-WCMC / IUCN + sin capa poligonal abierta independiente** | `coralreefwatch.noaa.gov` documenta que su máscara 5 km integra *UNEP-WCMC World Atlas of Coral Reefs* e IUCN; el repositorio operacional `star.nesdis.noaa.gov/pub/sod/mecb/crw/data/5km/v3.1_op/` distribuye mallas SST/climatología, no polígonos independientes de arrecifes. |
| **OpenStreetMap (`natural=reef`, `seamark:*`)** | **Licencia ODbL (share-alike incompatible)** | Prohibido expresamente por protocolo del repositorio. |
| **Allen Coral Atlas — Planet Satellite Coral Reef Mosaics** | **Licencia CC BY-NC-SA 4.0** | `allencoralatlas.org/resources/` (HTTP 200): explícitamente separados de los mapas CC BY 4.0. Nunca descargados ni usados. |
| **Giménez-Romero et al. (2023/2024) — Zenodo `10.5281/zenodo.10025083`** | **Licencia CC BY 4.0 válida, pero inviable por tamaño (>2 GiB) y alcance reducido** | 31 archivos GeoJSON sin comprimir suman **14,69 GiB** (un solo archivo `Southeast-Asian-Archipelago.geojson` ocupa **2,56 GiB**, superando el tope de 2 GiB) y cubre únicamente la clase bentónica `Coral/Algae` (<10 m, 52.423 km²), omitiendo cresta/planicie/roca arrecifal de peligro náutico (423.835 km²). |

### 1.3. Alternativas Regionales Autorizadas (Documentadas para Futura Sensibilidad en Latitudes Templadas — NO Mezcladas)

No existe ninguna capa global única bajo `OGL`/`PD`/`CC0`/`CC BY` que cubra de forma homogénea tanto arrecifes coralinos tropicales como arrecifes rocosos templados y arrecifes biogénicos de aguas frías. No se mezclan capas regionales heterogéneas en la malla global para no introducir sesgo cartográfico regional artificial; se registran como complementos regionales verificados en vivo para futuros análisis por cuenca:

- **Europa (roca y hábitats bentónicos modelados):** EMODnet Seabed Habitats — **EUSeaMap** (`https://emodnet.ec.europa.eu/en/seabed-habitats`, HTTP 200, **CC BY 4.0**).
- **Reino Unido (arrecifes Anexo I):** JNCC vía `data.gov.uk` CKAN API (HTTP 200, **`uk-ogl` / Open Government Licence v3.0**).
- **Nueva Zelanda (arrecifes costeros 1:50k):** LINZ capa `50323` *NZ Reef Polygons (Topo, 1:50k)* (`https://data.linz.govt.nz/services/api/v1/layers/50323/`, HTTP 200, **CC BY 4.0**).
- **EE. UU. tropical/subtropical:** NOAA NCCOS Benthic Habitat Maps vía ODP STAC (HTTP 200, **CC0 1.0 / Public Domain**; ya cubiertos globalmente por ACA).
- **Desembocadura del Amazonas (aguas turbias):** Moura et al. (2016) vía ODP STAC `07c35450-3c95-4014-b65a-953269f69b77` (HTTP 200, **CC BY 4.0**; ejemplo explícito de arrecife tropical en agua turbia no cubierto por ACA).
- **Noruega (corales profundos de aguas frías):** MAREANO Observed Coral Reefs vía ODP JSON-LD `3dd46055-f31e-4f46-afa0-ab78f44fcb7e` (HTTP 200, **CC BY 4.0**; corales profundos, no peligro de varada somero).

---

## 2. Créditos y Atribuciones Obligatorias

- **Allen Coral Atlas (CC BY 4.0):** *Allen Coral Atlas maps, bathymetry and map statistics are © 2018-2026 Allen Coral Atlas Partnership and Arizona State University Center for Global Discovery and Conservation Science and licensed CC BY 4.0 (`https://creativecommons.org/licenses/by/4.0/`, `doi:10.5281/zenodo.3833242`).* Distribuido vía Ocean Data Platform (HUB Ocean) OGC API Features.
- **Lyons et al. (2024) (CC BY 4.0, control de agregación):** *Lyons, M. B. et al. (2024). New global area estimates for coral reefs from high-resolution mapping. Cell Reports Sustainability, 1(2). Zenodo `doi:10.5281/zenodo.10223786`.*
- **Natural Earth (Public Domain, solo control independiente):** *Made with Natural Earth (1:10m Reefs, WDB2).*

---

---

## 3. Descargas, SHA-256 y Reconciliación Completa de 30 Regiones

Todas las descargas se realizaron de forma reproducible mediante [pipeline/reefs/acquire.py](../../pipeline/reefs/acquire.py) (`CPU <= 2` hilos) y quedan registradas en [data/raw/reefs/download_manifest.json](../../data/raw/reefs/download_manifest.json).

### 3.1. Inventario de Descargas y Huellas SHA-256 (`data/raw/reefs/`)

| Archivo | Tamaño | SHA-256 | Licencia / Notas |
|---|---:|---|---|
| `aca_mapped_regions.geojson` | 323.442 B | `abd76849125ee7075ad082d538119b796b680c181cff6c9f1fdf2c0325e2d207` | CC BY 4.0 · 30 regiones oficiales ACA (total oficial `423.834,80 km²`) |
| `aca_mapped_regions.jsonld.json` | 5.053 B | `8de804dd4d37573a661ea5559ba15e7dea2b07645015f1ebd978bc02503cc9a4` | Snapshot JSON-LD verificando `license = CC BY 4.0` |
| `aca_reef_extent_jsonld.json` | 5.264 B | `a96bb5a408d5b6fac51543607fcf9d7dc729982a4a5c4743f3599384aaea4c4e` | Snapshot JSON-LD verificando `license = CC BY 4.0` |
| `aca_reef_extent_polygons_single.geojson.gz` | 5.620.688 B (18,56 MB raw) | `c501222ea68eed9dffd071f9e17f204c8eb0a31c61e90ba3ec4514f97f0d53b3` (`raw: 9e69574c...`) | CC BY 4.0 · 2.051 features `::Polygon` |
| `aca_reef_extent_geomcoll.geojson` | 236.914 B | `b41b91a6b72889ce62d1165fbe513aebf5d024959abbd8436f838ab351da3e94` | CC BY 4.0 · 4 features `::GeometryCollection` |
| `aca_reef_extent_consolidated.parquet` | 381.818.246 B | `0eb1890342631cd842bc06a9560e0330f915ebed644627c31b65b8527a6fa2a0` | CC BY 4.0 · Archivo canónico deduplicado (zstd-9): **417.113 polígonos** extraídos de 14.588 `MultiPolygon` + 2.051 `Polygon` + 4 `GeometryCollection` descargados en 24 franjas de 15° (SHA-256 individual de cada franja en `download_manifest.json`; 0 duplicados WKB, 0 polígonos envueltos `>180°`). |
| `lyons2024_zenodo_10223786.zip` | 7.326.891 B | `a63a666298c945dfdbf631308f5d5450ddf3596110e2b8fb513ed7990af7915d` | CC BY 4.0 · MD5 verificado `65d00a6fe24f8be4886a90afe13bb6ac` · Solo control de agregación (`reef_exten`). |
| `ne_10m_reefs.geojson` | 460.003 B | `4dcfb7cb57e7c04108df66ca0ac1bb4125b2b40b6bb45d7d2aa589bd4e46dc57` | Public Domain · 1.043 `LineString` WDB2 · Solo control independiente. |

> **Nota técnica de captura (`odp-ktable`):** Se detectó que el servicio OGC API Features de HUB Ocean asigna `feature["id"]` secuencial por respuesta (`0..n-1`) en lugar de un ID global persistente. Por ello [acquire.py](../../pipeline/reefs/acquire.py) deduplica estrictamente por **SHA-256 canónico del contenido (propiedades + geometría)** y verifica ausencia de duplicados WKB.

### 3.2. Reconciliación Exacta de Áreas (30/30 Regiones ACA)

- **Superficie oficial ACA (`aca_mapped_regions.geojson`, 30 regiones):** `423.834,80 km²`
- **Superficie elipsoidal WGS84 descargada (`417.113` polígonos):** `423.547,20 km²` (**diferencia global `-0,068 %`**, máxima diferencia absoluta por región **`0,12 %`** — atribuible a proyección de áreas iguales frente a elipsoide WGS84 `pyproj.Geod`).
- Diferencias por región, incluidas las que cruzan el antimeridiano
  - **Bermuda (`32,02°N–32,71°N`):** oficial `538,66 km²` vs descargado `538,66 km²` (`+0,00 %`, 88 polígonos).
  - **Subtropical Eastern Australia / Lord Howe (`-31,77°S`):** oficial `175,69 km²` vs descargado `175,69 km²` (`+0,00 %`, 162 polígonos).
  - **Southwestern Pacific (Fiji/Tonga `±180°`):** oficial `17.224,52 km²` vs descargado `17.213,48 km²` (`-0,06 %`, 26.130 polígonos).
  - **Northern Caribbean / Florida / Bahamas:** oficial `171.029,81 km²` vs descargado `170.924,90 km²` (`-0,06 %`, 11.434 polígonos).
  - **Southeast Asian Archipelago:** oficial `39.859,32 km²` vs descargado `39.832,52 km²` (`-0,07 %`, 61.742 polígonos).
  - **Great Barrier Reef and Torres Strait:** oficial `21.543,88 km²` vs descargado `21.529,68 km²` (`-0,07 %`, 25.724 polígonos).

---

## 4. Artefactos H3 (`r4.parquet`, `r5.parquet`), Cobertura Incompleta y Política de Cero Imputación

Generados por [pipeline/reefs/build_grid.py](../../pipeline/reefs/build_grid.py) sobre las claves congeladas `h3_index` de `data/interim/spatial/h3_r4_ocean_features.parquet` (SHA-256 `08ed6dab...`, `211.667` filas) y `data/interim/spatial/h3_r5_coastal_features.parquet` (SHA-256 `c1577a7a...`, `352.378` filas), con manifiesto en [data/interim/reefs/manifest.json](../../data/interim/reefs/manifest.json).

| Artefacto | Filas | Tamaño | SHA-256 | Área arrecifal en malla (`%` de bruto) |
|---|---:|---:|---|---:|
| [data/interim/reefs/r4.parquet](../../data/interim/reefs/r4.parquet) | 211.667 | 3.550.698 B (3,55 MB) | `8554858f33defd91185fb1648eff3e436e8d5f8c9f1dfe56bb9a6d8e04813672` | `423.244,74 km²` (`99,929 %`) |
| [data/interim/reefs/r5.parquet](../../data/interim/reefs/r5.parquet) | 352.378 | 5.870.166 B (5,87 MB) | `6e3effc100feb094a3cc2bea16522f3f5dd4284768912d2689ca8991817e3bfb` | `422.966,18 km²` (`99,863 %`) |

**Uso total de disco (`data/raw/reefs/` + `data/interim/reefs/`):** **`0,3774 GiB`** (límite máximo: `2,00 GiB`).

### 4.1. Diagnóstico Explícito de Cobertura Incompleta

La capa global autorizada **NO tiene cobertura universal de todos los arrecifes del planeta**:
1. **Exclusión total de altas latitudes (`|lat| > 33°`):** `92.857` celdas `r4` (`43,87 %`, **45.065 pecios**) y `147.169` celdas `r5` (`41,76 %`, **43.732 pecios**). ACA no cartografía arrecifes rocosos templados/polares (Reino Unido, Canal de la Mancha, Mar del Norte, Mediterráneo, Pacífico NE, Patagonia, Nueva Zelanda, Ártico, Antártida) ni corales de aguas frías.
2. **Exclusión de aguas tropicales someras turbias / fuera de máscara ACA (`tropical_shallow_unmapped`: `|lat| <= 33°`, `depth_min_m <= 50 m`, `aca_mapped_region_frac == 0`):** `4.764` celdas `r4` (`2,25 %`, **10.742 pecios**) y `23.188` celdas `r5` (`6,58 %`, **10.452 pecios**), incluyendo costas fangosas/turbias como la plataforma amazónica, deltas del Misisipi/Ganges, costas del Golfo de EE. UU. y África Occidental donde la teledetección óptica no penetra hasta el fondo o no se ejecutó cartografía ACA.
3. **Celdas de frontera con cobertura parcial (`partial_mapped_region`: `0 < aca_mapped_region_frac < 0,99`):** `7.336` celdas `r4` y `18.999` celdas `r5`.
4. **Límite físico de profundidad (<15–20 m):** Arrecifes mesofóticos (>20 m) y bancos profundos quedan excluidos por física óptica.

### 4.2. Esquema y Reglas Estrictas de Cero Imputación

| Columna | Tipo Arrow | Definición y Regla de No-Imputación |
|---|---|---|
| `h3_index` | `large_string` | Clave H3 congelada, orden 1:1 idéntico a `h3_r{4,5}_*_features.parquet`. |
| `aca_mapped_region_frac` | `float32` | Fracción elipsoidal WGS84 `[0, 1]` de la celda cubierta por las 30 regiones mapeadas ACA (`0,0` fuera). |
| `aca_in_mapped_region` | `bool` | `True` si `aca_mapped_region_frac > 0`. |
| `in_tropical_coral_band` | `bool` | `True` si `\|lat\| <= 33,0°`. |
| `reef_coverage_status` | `large_string` | Estado explícito: `full_mapped_region`, `partial_mapped_region`, `tropical_deep_outside_mapped_region`, `tropical_shallow_unmapped`, `outside_tropical_domain`. |
| `dist_aca_mapped_region_km` | `float32` | Distancia geodésica esférica (km) a la región ACA más cercana (`0,0` dentro); **`NaN` en `\|lat\| > 33°`**. |
| `dist_reef_km` | `float32` | Distancia geodésica esférica (km) al polígono arrecifal ACA más cercano (`0,0` si intersecta la celda). **Estrictamente `NaN` en `outside_tropical_domain` (`\|lat\| > 33°`) Y en `tropical_shallow_unmapped` (`\|lat\| <= 33°`, `depth_min_m <= 50 m`, sin cobertura).** |
| `log_dist_reef` | `float32` | `log1p(dist_reef_km)` (misma máscara `NaN` que `dist_reef_km`). |
| `reef_proximity_25km` | `float32` | `exp(-dist_reef_km / 25)` en `(0, 1]` (peligro cercano; misma máscara `NaN`). |
| `reef_proximity_100km` | `float32` | `exp(-dist_reef_km / 100)` en `(0, 1]` (corredor archipelágico; misma máscara `NaN`). |
| `reef_area_km2` | `float32` | Área elipsoidal WGS84 (km²) de *Reef Extent* dentro de la celda (unión sin doble conteo). **Estrictamente `NaN` donde `aca_in_mapped_region == False`.** |
| `reef_mapped_area_frac` | `float32` | `reef_area_km2 / mapped_region_area_km2` en `[0, 1]` — fracción sobre la **porción mapeada** de la celda (válida en `full` y `partial`; **`NaN` fuera**). |
| `reef_area_frac` | `float32` | `reef_area_km2 / cell_geod_area_km2` — fracción de celda completa **SOLO en `full_mapped_region` (`aca_mapped_region_frac >= 0,99`); estrictamente `NaN` en celdas parciales y no mapeadas.** |
| `reef_ocean_area_frac` | `float32` | `clip(reef_area_km2 / ocean_area_km2, 0, 1)` **SOLO en `full_mapped_region` con `ocean_area_km2 > 0`; `NaN` en el resto.** Nota: en 17 celdas `r4` y 232 celdas `r5` con cayos/planicies intermareales, ACA 5 m clasifica como arrecife píxeles que GEBCO 15" clasifica como tierra (`reef_area_km2 > ocean_area_km2`), por lo que el cociente se acota a `1,0`; preferir `reef_mapped_area_frac` o `reef_area_frac` para inmunidad al datum costero GEBCO. |
| `has_mapped_reef` | `bool` (anulable) | `True` si `reef_area_km2 > 0`; `False` SOLO si `full_mapped_region` y `reef_area_km2 == 0`; **`null` en celdas parciales sin arrecife detectado y en toda celda no mapeada.** |

### 4.3. Conteos de Cobertura por Estado

| `reef_coverage_status` | Celdas `r4` | Pecios `r4` (`n_obs_dedup`) | Celdas `r5` | Pecios `r5` (`n_obs_dedup`) | ¿`dist_reef_km` válido? | ¿`reef_area_frac` válido? |
|---|---:|---:|---:|---:|---|---|
| `full_mapped_region` | 1.991 | 4.168 | 25.303 | 8.172 | Sí | Sí |
| `partial_mapped_region` | 7.336 | 6.019 | 18.999 | 1.263 | Sí | `NaN` (usar `reef_mapped_area_frac`) |
| `tropical_deep_outside_mapped_region` | 104.719 | 1.418 | 137.719 | 1.424 | Sí (distancia a arrecife coralino mapeado) | `NaN` |
| `tropical_shallow_unmapped` | 4.764 | 10.742 | 23.188 | 10.452 | **`NaN`** | **`NaN`** |
| `outside_tropical_domain` | 92.857 | 45.065 | 147.169 | 43.732 | **`NaN`** | **`NaN`** |
| **Total** | **211.667** | **67.412** | **352.378** | **65.043** | **114.046 (`r4`) / 182.021 (`r5`)** | **1.991 (`r4`) / 25.303 (`r5`)** |

---

## 5. Verificación Independiente (Antimeridiano, Alta Latitud, Geodesia y Fuentes Externas)

Ejecutada con [pipeline/reefs/verify.py](../../pipeline/reefs/verify.py), [pipeline/reefs/check_signal.py](../../pipeline/reefs/check_signal.py) y [pipeline/reefs/test_reefs.py](../../pipeline/reefs/test_reefs.py). Salida completa en [data/interim/reefs/verification_report.json](../../data/interim/reefs/verification_report.json) y [data/interim/reefs/descriptive_signal_check.json](../../data/interim/reefs/descriptive_signal_check.json):

1. **Integridad de claves y no imputación:** 100 % de igualdad exacta elemento a elemento en `h3_index` (`r4`: `211.667`, `r5`: `352.378`), SHA-256 verificado, `0` valores infinitos, `0` fugas no nulas en `outside_tropical_domain` (`92.857` celdas `r4` / `147.169` `r5`), `0` fugas en `tropical_shallow_unmapped`, `0` imputaciones de `reef_area_frac` en celdas parciales, `0` slivers arrecifales fuera de regiones mapeadas y todos los pentágonos H3 (`12` en `r4`, `5` en `r5`) validados.
2. **Control del antimeridiano (`±180°`):**
   - Todas las celdas H3 que cruzan `±180°` (`548` en `r4`, `399` en `r5`, incluyendo celdas polares a `89,6°N`) se parten exactamente en `±180°` con error máximo de área elipsoidal frente a `h3.cell_area` de **`0,91 %` (`r4`) / `0,84 %` (`r5`)** (elipsoide WGS84 vs esfera autálica).
   - En Fiji/Tonga (`-25°` a `-10°`, `|lon| >= 179°`), se comprobaron **`164` pares de vecinos opuestos a través de `±180°` en `r4`** (salto máximo `58,5 km`, `49` celdas con arrecife) y **`354` pares en `r5`** (salto máximo `20,2 km`, `163` celdas con arrecife): cero saltos espurios de ~38.000 km.
   - Comprobación puntual: `(-16,80°, +179,95°)` y `(-16,80°, -179,95°)` caen en la misma celda `r4` trans-antimeridiano con `dist_reef_km = 0,0` y `reef_area_km2 = 62,79 km²`.
3. **Auditoría geodésica de fuerza bruta (`pyproj.Geod.inv` WGS84, `300` celdas estratificadas — 150 `r4` + 150 `r5` incluyendo antimeridiano, cerca/medio/lejos):**
   - `r4`: error absoluto mediano **`0,376 km`**, error relativo mediano **`0,181 %`**, máximo **`0,560 %`** (achatamiento elipsoidal WGS84 en cuerdas de >2.500 km).
   - `r5`: error absoluto mediano **`0,214 km`**, error relativo mediano **`0,198 %`**, máximo **`0,546 %`**.
4. **Control de agregación #1 — Lyons et al. (2024) Zenodo `10223786` (CC BY 4.0, solo `reef_exten`, sin `wcmc`):**
   - Total en `|lat| <= 30,3°`: Lyons `419.625,87 km²` vs nuestra malla `r4` `422.697,97 km²` (`+0,732 %`, por actualizaciones ACA v2).
   - Correlación celda a celda entre las `5.852` celdas `r4` con arrecife: **Pearson `r = 0,9908`**, **Spearman `ρ = 0,9536`**.
   - Nuestra capa captura además **Bermuda (`538,66 km²`)** y **Lord Howe (`8,09 km²`)**, ambas omitidas por el recorte `±30,2°` de Lyons (2024).
5. **Control independiente #2 — Natural Earth `ne_10m_reefs` (Public Domain, WDB2, independiente de ACA):**
   - De las `1.049` celdas `r4` tocadas por vértices de las `1.043` líneas de arrecifes WDB2, `1.039` caen en dominio tropical válido ACA (y `10` en `tropical_shallow_unmapped`, confirmando honestamente pequeños vacíos costeros turbios de ACA).
   - Distancia a nuestra capa ACA: **mediana `0,0 km`**, **P90 `0,0 km`**, **`96,25 %`** en la misma celda `r4` (`0 km`), **`96,82 %` ≤ 25 km** y **`99,42 %` ≤ 50 km**.
6. **Comprobaciones de hitos clave (`r4`):**
   - Bermuda (`32,32°N, -64,75°W`): `full_mapped_region`, `dist=0,0 km`, `area=345,82 km²`, `has=True`.
   - Lord Howe (`-31,55°S, 159,08°E`): `partial_mapped_region`, `dist=0,0 km`, `area=8,09 km²`, `has=True`.
   - Mar Rojo / Yeda (`21,50°N, 38,80°E`) y Bahamas (`24,50°N, -77,50°W`): `dist=0,0 km`, `has=True`.
   - Plataforma Amazónica turbia (`1,20°N, -48,50°W`): `tropical_shallow_unmapped`, todos los campos arrecifales `None`/`NaN`.
   - Canal de la Mancha (`50,2°N`), Mar del Norte (`55,5°N`), Ártico (`75,0°N`), Océano Austral (`-60,0°S`): `outside_tropical_domain`, todos los campos arrecifales `None`/`NaN`.
7. **Diagnóstico descriptivo e independencia frente a bajos GEBCO (`check_signal.py`, meramente exploratorio):**
   - Dentro de regiones mapeadas ACA, la densidad observada de pecios crece de forma monótona **10,6× en `r4`** (`0,222 → 0,539 → 1,391 → 2,363` pecios/1.000 km²) y **10,7× en `r5`** (`0,338 → 0,758 → 2,081 → 3,620` pecios/1.000 km²) al subir `reef_mapped_area_frac` de `0` a `≥10 %`.
   - El **`4,7 %` de celdas `r4` con arrecife ACA (`6,1 %` en `r5`)** no están marcadas como `has_shoal_lt20m` en GEBCO 2026, y la correlación entre `reef_mapped_area_frac` y `has_shoal_lt20m` dentro de regiones mapeadas es modesta (`r = 0,207` en `r4`, `0,301` en `r5`), aportando señal independiente real.
8. **Pruebas unitarias y de contrato (`pipeline.reefs.test_reefs`):** `7/7 OK` en `0,112 s`.

---

## 6. Cómo Incorporar en Oleada 2 (SOLO Modelo Descriptivo) y Pruebas Recomendadas

### 6.1. Restricción Temporal Inviolable
- **SÍ permitido:** Modelos **descriptivos** contemporáneos sobre el catálogo completo (`pipeline/spatial/models_lgcp.py` / análisis de sensibilidad descriptivo).
- **STRICTAMENTE PROHIBIDO:** Nunca incluir ninguna variable de `data/interim/reefs/` en [pipeline/temporal.py](../../pipeline/temporal.py), [pipeline/redteam_spatial/hindcast.py](../../pipeline/redteam_spatial/hindcast.py) ni en cualquier validación retrospectiva con cortes pre-2015 o pre-2020, porque Allen Coral Atlas v2.0 se genera a partir de imágenes satelitales de **2018–2021**.

### 6.2. Integración Limpia Sin Imputación Silenciosa

Unir mediante cruce exacto 1:1 en `h3_index` (sin modificar `h3_r4_ocean_features.parquet` ni `h3_r5_coastal_features.parquet` hasta aprobar la ablación):

```python
df = df.merge(
    pd.read_parquet("data/interim/reefs/r4.parquet"),
    on="h3_index",
    how="left",
    validate="1:1",
)
```

> **Advertencia crítica sobre `Standardizer` (`pipeline/spatial/models_lgcp.py:156-183`):** `Standardizer.fit()` usa `np.mean`/`np.std` (no `nanmean`/`nanstd`). Pasar columnas con `NaN` directamente produce `NaN` en toda la matriz de diseño. Hay **dos vías limpias** sin imputar falsos ceros:

1. **Vía A — Submodelo descriptivo tropical (la más limpia e interpretable, cero datos faltantes):**
   - Restringir el ajuste de sensibilidad a `df["dist_reef_km"].notna()` (dominio tropical válido: `114.046` celdas `r4`, `182.021` `r5`) usando `reef_proximity_25km`, `reef_proximity_100km` o `log_dist_reef`, y en un segundo contraste a `df["aca_in_mapped_region"]` (`9.327` `r4`, `44.302` `r5`) añadiendo `reef_mapped_area_frac`.
   - Añadir `reef_proximity_25km`, `reef_proximity_100km`, `reef_mapped_area_frac` y `reef_area_frac` a `BOUNDED_UNIT_COLS` para preservar escala natural `[0, 1]` (`std >= 0,5`).
2. **Vía B — Modelo descriptivo global con indicador explícito de cobertura + centrado dentro del pliegue de entrenamiento:**
   - Nunca rellenar `NaN -> 0` sin indicador de cobertura (como demostró la Sección 4.3, `10.742` pecios caen en `tropical_shallow_unmapped` y `45.065` en `outside_tropical_domain`, lo que invertiría el signo de la pendiente por confusión de cobertura).
   - Dentro de cada pliegue de entrenamiento (`train_mask`), construir un par ortogonal por variable:
     - Indicador de cobertura `I_cov = dist_reef_km.notna().astype(float32)` (o `aca_in_mapped_region.astype(float32)`), añadido a `BOUNDED_UNIT_COLS`.
     - Variable condicionada centrada solo en celdas cubiertas del pliegue de entrenamiento: `z_reef = ((x - mean_train_cov) / max(std_train_cov, 0.5)) * I_cov`, asignando `0.0` únicamente donde `I_cov == 0`. Así el coeficiente $\beta_{\text{reef}}$ se estima exclusivamente a partir de celdas con cobertura real y contribuye exactamente `0` fuera de cobertura, mientras `I_cov` absorbe el desplazamiento de nivel entre regiones cubiertas y no cubiertas.

### 6.3. Pruebas y Ablaciones Obligatorias Antes de Promover a Producción

1. **Suite de verificación y contrato de arrecifes:**
   ```zsh
   PYTHONPATH=$PWD/_local/deps:$PWD OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
     /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B -m unittest -v pipeline.reefs.test_reefs
   PYTHONPATH=$PWD/_local/deps:$PWD OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
     /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B -m pipeline.reefs.verify
   ```
2. **Ablación bloqueada espacialmente (`validate_spatial.py` con buffer de 100 km y semillas emparejadas):** comparar `HAZARD_FEATURES_CORE` frente a `HAZARD_FEATURES_CORE + bloque_arrecifes` en devianza Poisson, log-verosimilitud NB2, ROC/PR-AUC y PIT únicamente sobre:
   - (a) subconjunto global con indicador de cobertura (Vía B), y
   - (b) subconjunto de cuencas tropicales (`caribbean_gulf`, `indian_ocean`, `nw_pacific`, `sw_pacific_oceania`, `south_atlantic`) en **Leave-One-Basin-Out** (LOBO), comprobando mejora fuera de muestra en cuencas coralinas sin degradar cuencas templadas (`north_sea_baltic`, `mediterranean_black`, `arctic`, `southern_ocean`).
3. **Prueba de colinealidad y estabilidad:** verificar VIF / cambio de signos en `has_shoal_lt20m`, `frac_shoal_lt20m` y `log_dist_coast` al añadir `reef_proximity_25km` y `reef_mapped_area_frac`, así como estabilidad del campo espacial `u` y de las métricas de esfuerzo (`p_detect`).
4. **Prueba de aislamiento retrospectivo:** añadir una aserción en pruebas de `pipeline/temporal.py` y `pipeline/redteam_spatial/` garantizando que ninguna columna con prefijo `reef_` o `aca_` aparezca en sus listas de predictores fechados.

El control de Lyons reutiliza cartografía de ACA y comprueba la agregación. Natural Earth aporta el contraste externo. La integración realizada utiliza el indicador de cobertura y la fracción cartografiada centrada en la media de los casos cubiertos del entrenamiento. Fuera del dominio solo actúa el indicador. Los archivos conservan los valores ausentes.
