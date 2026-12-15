# Auditoría de Ingestión — GlobalWrecks Unified v2 (`GOAL_SPEC_V2` §1.1)

- **Esquema:** `unified-observations/2.0` (`stage=final`)
- **Generado (UTC):** `2026-12-15T09:28:53.371542+00:00`
- **Tabla principal:** `data/interim/unified/observations.parquet`
- **Alcance:** Ingestión, normalización, etiquetado de licencias/precisión/tipo, limpieza de prosa narrativa y revisión de `EXCLUDED_SOURCES.json`. **Sin** ejecución de Splink, LLM, Modal, Daytona, subdelegación ni mutaciones en Git, `web/`, `data/restricted/` ni `data/interim/observations.parquet`.
- **Nota ética (cero coordenadas):** Este documento **no incluye ninguna coordenada geográfica ni referencia de cuadrícula**. Todas las posiciones pertenecen exclusivamente a catálogos públicos previamente publicados; ningún candidato nuevo sin cartografiar ha sido generado ni ingerido.

---

## 1. Resumen Ejecutivo y Recibos SHA-256

La tabla `data/interim/unified/observations.parquet` consolida **243,293 observaciones** repartidas en **48 fuentes** y **60 columnas** PyArrow (las **52** columnas originales de v1 con nombres y tipos idénticos + **8** columnas nuevas obligatorias; junto con `source_url`, las **9** columnas requeridas presentan **0 % de nulos y 0 cadenas vacías/en blanco**):

- **135,933** filas admitidas de v1 (`exclusion IS NULL` en `data/interim/observations.parquet`) preservadas **bit a bit** en sus 52 columnas originales (verificado mediante `pa.Table.equals` sin conversión intermedia a pandas).
- **107,360** filas añadidas (`rid` global único con formato `source:source_id`), compuestas por:
  - **68,473** filas recuperadas de fuentes v1 previamente aisladas/documentales (68,555 candidatas menos 82 aeronaves de SHOM).
  - **38,429** filas de fuentes locales nuevas (`NMHR`, `DANS`, `NZ_LINZ`, `NOAA_ONMS`, `ADS`, `NHHC_DANFS`, `NPS`, `CA_CRHP`).
  - **458** filas de 5 fuentes públicas compatibles adquiridas tras revisar `EXCLUDED_SOURCES.json` y `EXTRA_EU.md` (`BE_VLIZ`, `PL_GDYNIA`, `NO_BRUKERMINNER`, `FL_MITS`, `NOAA_SBNMS`).
- **219,369** observaciones geolocalizadas (`exclusion IS NULL`, **96,397** con `has_exact_coords=true`) y **23,924** sin coordenadas (`17,466` `no_position` + `6,458` `historical_event`).
- **159,839** observaciones en el núcleo abierto estricto (`core_strict_open=true`, equivalentes a `license_status='verified_open'`), de las cuales **136,699** están geolocalizadas.
- **205,468** observaciones de registro primario oficial (`is_primary_official=true`).
- **154,670** observaciones con nombre (`name IS NOT NULL`).
- **99,732** narrativas no nulas (**78,469** distintas); **61,831** con longitud `>= 80` caracteres (**58,457** distintas exactas; **58,442** distintas *casefold*).
- **Escritura atómica:** `observations.parquet` (compresión Zstandard, `row_group_size=16384`), `MANIFEST.json` y `READY.json` se escriben mediante archivo temporal `.tmp.<pid>` + `fsync` + `os.replace`.

| Artefacto | Bytes | SHA-256 | Rol |
|---|---:|---|---|
| `data/interim/observations.parquet` | — (entrada inmutable) | `4ed2f4b68ca65374af164598d119bf5477ca803c0732e2c2128aae401fbdeba3` | Entrada v1 (334,460 filas totales; 135,933 admitidas) |
| `data/interim/unified/observations.parquet` | `20,744,045` | `e641b14889db0c067f5a960912679f476ea1dcc8dc4196b5a8b4bcc3a0ab49f6` | Tabla unificada v2 (243,293 × 60) |
| `data/interim/unified/MANIFEST.json` | `35,000` | `7475a2572468f48db2bac13d7904e318ef77ba6d921109dd5f575ff7dbaf38e3` | Esquema, estadísticas por loader y por fuente |
| `data/interim/unified/READY.json` | `2,160` | `5acbbee9538fb5374481618fc24dc1f4187bca518e4fd71d4dd22fa9e45ed74b` | Semáforo de estabilidad y contrato de consumo |
| `data/interim/unified/EXCLUDED_SOURCES_REVIEW.json` | `24,152` | `baf169236be0ea521a1cdb06fe56f623896ba2c1e8878f3c3d3e0c86f9e16b21` | Disposición de 47 entradas excluidas/omitidas |
| `data/raw/unified/MANIFEST.json` | `640,718` (payload, 52 ficheros) | `bb2d7a024fec2627550d9728c0f019dc5eadd939594d5eeaac1b838e469db6e9` | Inventario SHA-256 de las 5 fuentes nuevas |

---

## 2. Esquema PyArrow (60 Columnas) y Contrato de Consumo

### 2.1 Columnas preservadas de v1 (posiciones 1–52, orden y tipos exactos)

| # | Columna | Tipo PyArrow | # | Columna | Tipo PyArrow |
|---:|---|---|---:|---|---|
| 1 | `source` *(no nulo)* | `large_string` | 27 | `original_id` | `large_string` |
| 2 | `source_id` *(no nulo)* | `large_string` | 28 | `survey_method` | `large_string` |
| 3 | `lat` | `double` | 29 | `provider` | `large_string` |
| 4 | `lon` | `double` | 30 | `survey_id` | `large_string` |
| 5 | `license` *(no nulo)* | `large_string` | 31 | `photo_url` | `large_string` |
| 6 | `source_url` *(no nulo 100 %)* | `large_string` | 32 | `model_url` | `large_string` |
| 7 | `status` | `large_string` | 33 | `history_version` | `large_string` |
| 8 | `position_quality` | `large_string` | 34 | `corroborated` | `bool` |
| 9 | `name` | `large_string` | 35 | `chart` | `large_string` |
| 10 | `narrative` | `large_string` | 36 | `wiki_url` | `large_string` |
| 11 | `year_sunk` | `int32` | 37 | `author` | `large_string` |
| 12 | `discovery_year` | `int32` | 38 | `secondary_record` | `bool` |
| 13 | `depth_m` | `double` | 39 | `period` | `large_string` |
| 14 | `length_m` | `double` | 40 | `license_url` | `large_string` |
| 15 | `ship_type` | `large_string` | 41 | `regional_kind` | `large_string` |
| 16 | `flag` | `large_string` | 42 | `structured_built` | `double` |
| 17 | `cargo` | `large_string` | 43 | `cause_hint` | `large_string` |
| 18 | `tonnage` | `double` | 44 | `official_deaths` | `double` |
| 19 | `tonnage_type` | `large_string` | 45 | `official_yard` | `large_string` |
| 20 | `sensor` | `large_string` | 46 | `official_city` | `large_string` |
| 21 | `loss_date` | `large_string` | 47 | `official_hp` | `double` |
| 22 | `year_min` | `int32` | 48 | `engine_hint` | `large_string` |
| 23 | `year_max` | `int32` | 49 | `detail_received` | `bool` |
| 24 | `origin_hint` | `large_string` | 50 | `official_owner` | `large_string` |
| 25 | `destination_hint` | `large_string` | 51 | `text_withheld` | `bool` |
| 26 | `exclusion` | `large_string` | 52 | `rid` *(no nulo, único)* | `large_string` |

### 2.2 Columnas nuevas de Unified v2 (posiciones 53–60, 100 % pobladas)

| # | Columna | Tipo PyArrow | Dominio / Invariante |
|---:|---|---|---|
| 53 | `license_status` | `large_string` | `{verified_open, share_alike, presumed_open_unlabeled, distinct_license_review, nc_nd_restricted, enrichment_only}` |
| 54 | `core_strict_open` | `bool` | Invariante estricto: `core_strict_open == (license_status == 'verified_open')` |
| 55 | `license_raw` | `large_string` | Declaración literal o resumida de términos/licencia en origen |
| 56 | `attribution` | `large_string` | Cadena de atribución requerida por fuente/autor (heredada de `credits.json` o `SOURCE_POLICY`) |
| 57 | `has_exact_coords` | `bool` | `true` solo para `coord_precision` en `{exact, chart_polygon}` (nunca en filas sin coordenadas) |
| 58 | `is_primary_official` | `bool` | `true` para agencias hidrográficas/patrimoniales oficiales; `false` para Wikidata, MaSS, OXREP, DARMC, ADS, DANS, ADRI, Borealis Lake Ontario, BE_VLIZ, NO_BRUKERMINNER |
| 59 | `record_kind` | `large_string` | `{wreck_site, hulk, documentary, historical_event, unlocated}` |
| 60 | `coord_precision` | `large_string` | `{exact, chart_polygon, polygon_centroid, approximate, named_location, unlocated}` |

### 2.3 Contrato de `exclusion` y filtros aguas abajo

En `observations.parquet` v2 **no** entran filas `non_vessel`, `third_party`, `superseded_by_ukho`, `not_classified_as_wreck`, `withdrawn_or_uncertain` ni exclusiones por licencia. Los únicos valores de `exclusion` son:

- `NULL` (`219,369` filas): observación con `(lat, lon)` finito, dentro de rango WGS-84 y distinto del origen nulo.
- `no_position` (`17,466` filas): registro de catálogo o documental sin coordenadas (`lat` y `lon` son `NULL`).
- `historical_event` (`6,458` filas): evento histórico de pérdida sin geometría de pecio (`BOEM_AK` y `NHHC_DANFS`).

Filtros recomendados (publicados en `READY.json`):
- **Splink v2:** `df[df.exclusion.isna()]` — usar `coord_precision == 'named_location'` y `has_exact_coords` para evitar colapsar pérdidas agrupadas (`NMHR`, `NRHE`, `NMRW`, `WD`, `DARMC`, `OXREP`), y deduplicar copias multiescala de `NZ_LINZ` mediante `original_id` (`fidn`).
- **LLM GPU (extracción de narrativas):** `df[df.narrative.notna()]` (o `df[df.narrative.str.len() >= 80]`); cero filas `third_party` o `non_vessel` incluidas.
- **Core estricto abierto:** `df[df.core_strict_open & df.exclusion.isna()]` (`136,699` filas).
- **Subconjunto v1 exacto:** primeras `135,933` filas (las 52 columnas v1 coinciden bit a bit con `data/interim/observations.parquet`).
- **Unión con satélites v1:** se conservan exactamente los `source` y `rid` (`source:source_id`) previos de `OXREP`, `MASS`, `WD`, `BOEM_AK`, `VHD`, `WIID`, `NS`, `NMRW` y `external_*` para enlazar 1:1 con tablas v1 (`text_index.parquet`, `fields.parquet`, `satellites/*`) sin remapeo.

---

## 3. Métricas Agregadas

### Por `license_status`

| `license_status` | Filas | `core_strict_open` | % |
|---|---:|---:|---:|
| `verified_open` | 159,839 | `true` | 65.70 % |
| `distinct_license_review` | 42,918 | `false` | 17.64 % |
| `enrichment_only` | 31,006 | `false` | 12.74 % |
| `share_alike` | 7,291 | `false` | 3.00 % |
| `presumed_open_unlabeled` | 2,239 | `false` | 0.92 % |
| `nc_nd_restricted` | 0 | `false` | 0.00 % |
| **Total** | **243,293** | — | **100.00 %** |

### Por `record_kind`

| `record_kind` | Filas | % |
|---|---:|---:|
| `wreck_site` | 165,490 | 68.02 % |
| `documentary` | 54,503 | 22.40 % |
| `unlocated` | 16,672 | 6.85 % |
| `historical_event` | 6,458 | 2.65 % |
| `hulk` | 170 | 0.07 % |
| **Total** | **243,293** | **100.00 %** |

### Por `coord_precision`

| `coord_precision` | Filas | `has_exact_coords` | % |
|---|---:|---:|---:|
| `exact` | 95,106 | `true` | 39.09 % |
| `approximate` | 68,915 | `false` | 28.33 % |
| `named_location` | 50,234 | `false` | 20.65 % |
| `unlocated` | 23,924 | `false` | 9.83 % |
| `polygon_centroid` | 3,823 | `false` | 1.57 % |
| `chart_polygon` | 1,291 | `true` | 0.53 % |
| **Total** | **243,293** | — | **100.00 %** |

### Por bloque de origen

| Bloque | Filas | Fuentes |
|---|---:|---|
| `v1_adm` (admitidas v1 intactas) | 135,933 | 22 fuentes core (3 también aportan filas `no_position` en `v1_iso`: `WIID`, `NS`, `NMRW`) |
| `v1_iso` (aisladas/documentales v1 recuperadas) | 68,473 | 13 exclusivas + extensiones `no_position` de `WIID`/`NS`/`NMRW` |
| `local_new` (nuevas ya en disco) | 38,429 | `NMHR`, `DANS`, `NZ_LINZ`, `NOAA_ONMS`, `ADS`, `NHHC_DANFS`, `NPS`, `CA_CRHP` |
| `extra_new` (adquiridas tras revisar exclusiones) | 458 | `BE_VLIZ`, `PL_GDYNIA`, `NO_BRUKERMINNER`, `FL_MITS`, `NOAA_SBNMS` |
| **Total** | **243,293** | **48 fuentes distintas** |

---

## 4. Desglose Completo por Fuente (48 Fuentes)

| Fuente | Origen | Filas | v1 adm | Añadidas | Geoloc | Exactas | Sin pos. | Con nombre | Narr. | Narr. ≥80 | Dist. ≥80 | `license_status` | Strict | Oficial | `record_kinds` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---|
| `UKHO` | v1_adm | 46,793 | 46,793 | 0 | 46,793 | 46,793 | 0 | 17,913 | 13,427 | 10,070 | 9,968 | `verified_open` | true | true | wreck_site:46793 |
| `NMHR` | local_new | 36,972 | 0 | 36,972 | 36,972 | 0 | 0 | 30,074 | 36,971 | 15,830 | 15,210 | `distinct_license_review` | false | true | documentary:29920, hulk:157, wreck_site:6895 |
| `WD` | v1_iso | 31,006 | 0 | 31,006 | 30,558 | 0 | 448 | 30,541 | 0 | 0 | 0 | `enrichment_only` | false | false | unlocated:448, wreck_site:30558 |
| `NRHE` | v1_adm | 22,083 | 22,083 | 0 | 22,083 | 3,295 | 0 | 17,864 | 0 | 0 | 0 | `verified_open` | true | true | documentary:18415, wreck_site:3668 |
| `ENC` | v1_adm | 18,876 | 18,876 | 0 | 18,876 | 18,876 | 0 | 189 | 707 | 18 | 10 | `verified_open` | true | true | wreck_site:18876 |
| `WIID` | v1+v1_iso | 17,220 | 2,815 | 14,405 | 2,815 | 2,815 | 14,405 | 12,057 | 3,655 | 2,460 | 2,373 | `verified_open` | true | true | unlocated:14405, wreck_site:2815 |
| `RAA` | v1_adm | 8,684 | 8,684 | 0 | 8,684 | 3,157 | 0 | 0 | 8,502 | 8,430 | 7,526 | `verified_open` | true | true | wreck_site:8684 |
| `AUCHD` | v1_adm | 7,157 | 7,157 | 0 | 7,157 | 1,245 | 0 | 7,079 | 3,421 | 3,291 | 3,278 | `verified_open` | true | true | wreck_site:7157 |
| `BOEM_AK` | v1_iso | 6,368 | 0 | 6,368 | 0 | 0 | 6,368 | 6,044 | 6,363 | 2,480 | 2,437 | `verified_open` | true | true | historical_event:6368 |
| `HERITAGE` | v1_adm | 6,348 | 6,348 | 0 | 6,348 | 6,348 | 0 | 2,908 | 3,777 | 1,826 | 1,816 | `verified_open` | true | true | wreck_site:6348 |
| `AWOIS` | v1_adm | 6,191 | 6,191 | 0 | 6,191 | 3,050 | 0 | 2,380 | 6,119 | 5,764 | 5,722 | `verified_open` | true | true | wreck_site:6191 |
| `NMRW` | v1+v1_iso | 6,106 | 6,099 | 7 | 6,099 | 1,127 | 7 | 5,225 | 0 | 0 | 0 | `verified_open` | true | true | documentary:4967, unlocated:7, wreck_site:1132 |
| `NS` | v1+v1_iso | 4,750 | 4,043 | 707 | 4,043 | 0 | 707 | 4,737 | 1,247 | 859 | 857 | `verified_open` | true | true | unlocated:707, wreck_site:4043 |
| `external_fr_shom` | v1_iso | 4,705 | 0 | 4,705 | 4,705 | 3,209 | 0 | 2,157 | 3,774 | 2,023 | 2,020 | `share_alike` | false | true | wreck_site:4705 |
| `external_no_ra_kulturminner` | v1_iso | 3,722 | 0 | 3,722 | 3,722 | 0 | 0 | 3,625 | 3,685 | 3,038 | 1,718 | `distinct_license_review` | false | true | documentary:196, wreck_site:3526 |
| `MASS` | v1_iso | 2,586 | 0 | 2,586 | 2,496 | 0 | 90 | 2,586 | 2,401 | 2,370 | 2,366 | `share_alike` | false | false | unlocated:90, wreck_site:2496 |
| `external_jp_jcg_msil` | v1_iso | 1,870 | 0 | 1,870 | 1,870 | 1,870 | 0 | 0 | 0 | 0 | 0 | `distinct_license_review` | false | true | wreck_site:1870 |
| `OXREP` | v1_iso | 1,818 | 0 | 1,818 | 1,584 | 0 | 234 | 1,818 | 597 | 301 | 297 | `presumed_open_unlabeled` | false | false | unlocated:234, wreck_site:1584 |
| `KART` | v1_adm | 1,471 | 1,471 | 0 | 1,471 | 1,471 | 0 | 50 | 0 | 0 | 0 | `verified_open` | true | true | wreck_site:1471 |
| `DARMC` | v1_adm | 1,237 | 1,237 | 0 | 1,237 | 0 | 0 | 1,237 | 664 | 198 | 182 | `verified_open` | true | false | wreck_site:1237 |
| `FHA` | v1_adm | 945 | 945 | 0 | 945 | 113 | 0 | 945 | 706 | 630 | 485 | `verified_open` | true | true | wreck_site:945 |
| `WAM` | v1_adm | 897 | 897 | 0 | 897 | 276 | 0 | 888 | 868 | 641 | 614 | `verified_open` | true | true | wreck_site:897 |
| `HELCOM` | v1_adm | 877 | 877 | 0 | 877 | 877 | 0 | 741 | 645 | 26 | 17 | `verified_open` | true | true | wreck_site:877 |
| `VHD` | v1_iso | 781 | 0 | 781 | 0 | 0 | 781 | 781 | 0 | 0 | 0 | `verified_open` | true | true | unlocated:781 |
| `INFOMAR` | v1_adm | 608 | 608 | 0 | 608 | 608 | 0 | 213 | 30 | 0 | 0 | `verified_open` | true | true | wreck_site:608 |
| `DANS` | local_new | 549 | 0 | 549 | 41 | 0 | 508 | 549 | 549 | 540 | 538 | `verified_open` | true | false | documentary:549 |
| `HED` | v1_adm | 447 | 447 | 0 | 447 | 243 | 0 | 228 | 447 | 37 | 37 | `verified_open` | true | true | wreck_site:447 |
| `NZ_LINZ` | local_new | 422 | 0 | 422 | 422 | 413 | 0 | 73 | 2 | 2 | 1 | `verified_open` | true | true | hulk:13, wreck_site:409 |
| `external_gl_michigan_dnr` | v1_iso | 334 | 0 | 334 | 334 | 64 | 0 | 334 | 333 | 311 | 308 | `distinct_license_review` | false | true | wreck_site:334 |
| `BE_VLIZ` | extra_new | 309 | 0 | 309 | 309 | 0 | 0 | 309 | 0 | 0 | 0 | `presumed_open_unlabeled` | false | false | wreck_site:309 |
| `NOAA_ONMS` | local_new | 251 | 0 | 251 | 0 | 0 | 251 | 251 | 251 | 251 | 251 | `verified_open` | true | true | documentary:251 |
| `ADS` | local_new | 123 | 0 | 123 | 122 | 0 | 1 | 123 | 123 | 115 | 115 | `verified_open` | true | false | documentary:123 |
| `MKA` | v1_adm | 115 | 115 | 0 | 115 | 115 | 0 | 115 | 115 | 0 | 0 | `verified_open` | true | true | wreck_site:115 |
| `ADRI` | v1_adm | 105 | 105 | 0 | 105 | 105 | 0 | 103 | 105 | 105 | 104 | `verified_open` | true | false | wreck_site:105 |
| `NHHC_DANFS` | local_new | 90 | 0 | 90 | 0 | 0 | 90 | 90 | 90 | 90 | 90 | `verified_open` | true | true | historical_event:90 |
| `PL_GDYNIA` | extra_new | 78 | 0 | 78 | 78 | 78 | 0 | 54 | 0 | 0 | 0 | `verified_open` | true | true | wreck_site:78 |
| `ZUID` | v1_adm | 76 | 76 | 0 | 76 | 76 | 0 | 76 | 76 | 55 | 55 | `verified_open` | true | true | wreck_site:76 |
| `external_gl_wisconsin_dnr` | v1_iso | 76 | 0 | 76 | 76 | 76 | 0 | 76 | 0 | 0 | 0 | `presumed_open_unlabeled` | false | true | wreck_site:76 |
| `NHLE` | v1_adm | 57 | 57 | 0 | 57 | 0 | 0 | 57 | 0 | 0 | 0 | `verified_open` | true | true | wreck_site:57 |
| `NO_BRUKERMINNER` | extra_new | 48 | 0 | 48 | 48 | 0 | 0 | 45 | 48 | 36 | 36 | `verified_open` | true | false | documentary:48 |
| `external_gl_lake_ontario` | v1_iso | 44 | 0 | 44 | 44 | 44 | 0 | 44 | 0 | 0 | 0 | `verified_open` | true | false | wreck_site:44 |
| `external_carib_bermuda` | v1_iso | 24 | 0 | 24 | 24 | 24 | 0 | 24 | 0 | 0 | 0 | `presumed_open_unlabeled` | false | true | wreck_site:24 |
| `external_es_galicia_ideg` | v1_iso | 20 | 0 | 20 | 20 | 20 | 0 | 20 | 0 | 0 | 0 | `distinct_license_review` | false | true | wreck_site:20 |
| `NPS` | local_new | 15 | 0 | 15 | 0 | 0 | 15 | 15 | 15 | 15 | 15 | `verified_open` | true | true | documentary:15 |
| `FL_MITS` | extra_new | 12 | 0 | 12 | 0 | 0 | 12 | 12 | 12 | 12 | 12 | `presumed_open_unlabeled` | false | true | documentary:12 |
| `NOAA_SBNMS` | extra_new | 11 | 0 | 11 | 11 | 0 | 0 | 4 | 0 | 0 | 0 | `verified_open` | true | true | wreck_site:11 |
| `FKNMS` | v1_adm | 9 | 9 | 0 | 9 | 9 | 0 | 9 | 0 | 0 | 0 | `verified_open` | true | true | wreck_site:9 |
| `CA_CRHP` | local_new | 7 | 0 | 7 | 0 | 0 | 7 | 7 | 7 | 7 | 7 | `verified_open` | true | true | documentary:7 |

---

## 5. Reconciliación Exacta de `data/interim/observations.parquet` v1 (334,460 filas)

| `exclusion` en v1 | Filas | Acción en Unified v2 |
|---|---:|---|
| `NULL` (admitidas) | 135,933 | Preservadas verbatim en las primeras 135,933 filas (0 cambios en 52 columnas) |
| `enrichment_only` | 31,006 | Incorporadas como `WD` (`license_status='enrichment_only'`, `core_strict_open=false`, `provider='wikidata'`) |
| `no_position` | 15,900 | Incorporadas: `WIID` (14,405), `VHD` (781), `NS` (707), `NMRW` (7) con `exclusion='no_position'` |
| `share_alike` | 7,373 | Incorporadas `7,291`: `MASS` (2,586) + `external_fr_shom` (4,705); descartadas `82` aeronaves de SHOM |
| `historical_event` | 6,368 | Incorporadas como `BOEM_AK` (`exclusion='historical_event'`, `record_kind='historical_event'`) |
| `distinct_license` | 3,722 | Incorporadas como `external_no_ra_kulturminner` (`distinct_license_review`) |
| `rights_or_publication_review` | 2,304 | Incorporadas: `external_jp_jcg_msil` (1,870), `external_gl_michigan_dnr` (334), `external_gl_wisconsin_dnr` (76), `external_carib_bermuda` (24) |
| `rights_unresolved` | 1,818 | Incorporadas como `OXREP` (`presumed_open_unlabeled`) |
| `anonymous_academic_control` | 44 | Incorporadas como `external_gl_lake_ontario` (`verified_open`, CC BY 4.0) |
| `license_conflict` | 20 | Incorporadas como `external_es_galicia_ideg` (`distinct_license_review`) |
| `superseded_by_ukho` | 67,004 | Mantenidas fuera (duplicados/reemplazados por UKHO) |
| `not_classified_as_wreck` | 33,818 | Mantenidas fuera |
| `withdrawn_or_uncertain` | 21,986 | Mantenidas fuera (`UKHO`: 21,761; `RAA`: 225; siguen disponibles en v1 y en el satélite `retired_ukho.parquet`) |
| `non_vessel_or_observation` | 3,826 | Mantenidas fuera |
| `third_party` | 1,428 | Mantenidas fuera (incluye `WIID` 751, `BOEM_AK` 39) |
| `non_vessel` | 1,119 | Mantenidas fuera (incluye `NMRW` 70, `WIID` 10, `BOEM_AK` 2) |
| `prior_snapshot_only` | 483 | Mantenidas fuera |
| `not_total_loss` | 190 | Mantenidas fuera (`NS` 190) |
| `non_wreck_or_refloated` | 61 | Mantenidas fuera |
| `area` | 52 | Mantenidas fuera |
| `fragment` / `subsite` | 5 | Mantenidas fuera (`3` + `2`) |
| **Total v1** | **334,460** | `135,933` preservadas + `68,473` recuperadas + `82` SHOM aeronaves + `129,972` exclusiones válidas |

---

## 6. Auditoría de Calidad, Limpieza y Control Anti-Inflación por Fuente

- **v1 admitidas (`135,933`):** cargadas como buffers PyArrow crudos (`filter(pc.is_null(exclusion))`), evitando la promoción de `int32` nullable a `float64` de pandas; se añaden las 8 columnas nuevas y se verifica igualdad exacta `head.equals(v1_admitted_arrow)`. Sus narrativas **no** fueron modificadas.
- **`RAA` offshore (`se_raa_ksamsok_offshore`):** los `545` registros de `offshore_fartygs_cc0.jsonl.gz` **ya estaban** dentro de las `8,684` filas admitidas de `RAA` en v1; **no** se duplicaron. Atribución específica asignada desde `credits.json["RAA"]["offshore"]`.
- **`NZ_LINZ` (`422`):** de `412` pecios + `13` pontones/hulks en 17 capas de `data/raw/regional/nz_linz/` (CC BY 4.0), se descartaron **3 aeronaves** (`layer-50379.4915840`, `layer-50379.4915853`, `layer-50633.1025`), quedando **409 `wreck_site` + 13 `hulk`**. Se corrigió el salto de antimeridiano (longitudes continuas de 180 a 201 este envueltas restando 360 *después* de `representative_point()`), recuperando **89** elementos del Pacífico que de otro modo habrían fallado la validación WGS-84. **Aviso para Splink:** existen **88 `fidn` distintos repetidos** entre bandas de escala hidrográfica (**105 filas extra**); se retienen siguiendo la convención de `ENC` con `original_id=fidn` y `chart=LINZ-{layer_id}` para deduplicación explícita en Splink v2.
- **`NMHR` (`36,972`):** de `50,679` registros crudos de Unpath'd Waters, se conservan **36,815** registros de pecio/pérdida (`29,920 documentary`, `6,895 wreck_site`) + **157 `hulk`**; se descartan `7,256` `fastener_or_obstruction`, `4,241` `other_heritage`, `1,595` `aircraft`, `391` `other_vessel_site`, `219` `wreck_tagged_nonvessel_or_fastener` y `5` `aircraft_and_vessel_mixed`.
  - Todo clúster con coordenadas idénticas repetidas se etiqueta como `coord_precision='named_location'` (`29,924` filas) y `record_kind` en `{documentary, hulk}`; las restantes `7,048` quedan como `approximate` (`has_exact_coords=false` en las 36,972).
  - Se decodificaron las descripciones doblemente serializadas en JSON (`\"`, `\n`), se eliminó el prefijo `Summary:` / `Description:` y se convirtieron a `NULL` los `6,796` títulos literales `"null"`.
  - Se contabilizan **108** menciones a PMRA/PWA/tumbas de guerra (ya publicadas en el registro abierto).
- **`ADS` (`123`, `122` geolocalizadas):** `118` registros con DOI (`CC-BY-4.0` y 1 `CC-BY-3.0`) + `5` registros limpios de buques de Bangor/Unpath'd sin DOI (`SY Calista`, `SS Ringwall`, `Empress`, `FV Ariel`, `Mourne Fleet Glad Tidings`). Descartados: `106` plantillas *boilerplate* MADU, `37` con procedencia prohibida o wiki, `30` `other_vessel_site`, `7` `other_heritage`, `3` resúmenes de colección sin DOI y `1` mixto aeronave/buque.
- **`DANS` (`549`, `41` geolocalizadas):** solo metadatos (`CC-BY-4.0`/`CC0-1.0`); geometrías RD New (EPSG:28992) reproyectadas a WGS-84. Descartados `212` títulos no-pecio y `198` denegados/aeronaves.
- **`OXREP` (`1,818`):** corregidas las 2 filas del Excel original desplazadas 2 columnas a la derecha (`OXREP:5` Acquaviva y `OXREP:6` Acque Chiare), restaurando `narrative`, `period`, `depth_m`, `length_m`, `tonnage` y `cargo`.
- **`MASS` (`2,586`):** decodificadas entidades HTML (`&nbsp;`, etc.) en `1,072` narrativas; las `94` filas marcadas `text_withheld=true` (que citaban `wrecksite`/`gmwd`) permanecen con `narrative=NULL`.
- **`external_fr_shom` (`4,705`):** excluidas `82` aeronaves (`80 Aéronef` + `2 Hélicoptère`), conservando `Porte-avion` y `Cargo porte-conteneurs`. Se eliminaron fragmentos vacíos (`Inconnues`, `Navire.`).
- **`external_no_ra_kulturminner` (`3,722`):** eliminado el sufijo interno opaco `| Dating: <código>` en `1,706` filas. `196` registros con `status='FJE'` (retirados/excavados) se marcan `record_kind='documentary'`. **Limitación en origen:** `49` filas contienen `¿` por codificación con pérdida en la descarga original (`ø`/`å`/`æ` colapsados); se conservan sin inventar caracteres.
- **Limpieza de *boilerplate* en fuentes añadidas:** se fija `narrative=NULL` en las fuentes solo-metadatos (`external_jp_jcg_msil`, `external_gl_wisconsin_dnr`, `external_gl_lake_ontario`, `external_carib_bermuda`, `external_es_galicia_ideg`, `VHD`, `PL_GDYNIA`, `NOAA_SBNMS`, `BE_VLIZ`). Se recorta la cola sintetizada `| Lake:/Preserve:/Location:/Builder:/Lives lost:` en `external_gl_michigan_dnr` y `| Location:/Lives lost:/Built at:` en `NS` sin coordenadas.
- **`BOEM_AK` (`6,368`):** `record_kind='historical_event'`, enriquecido con `loss_date` y `year_sunk` (solo cuando `not recovery_mentioned`) desde `alaska_events.parquet`.
- **`extra_na` (`NOAA_ONMS` 251, `NPS` 15, `CA_CRHP` 7):** `NOAA_ONMS` combina `225` HTML (incl. `umpqua11`) + `9` GFNMS netas (descartando `5` solapes con HTML) + `16` OCNMS StoryMap + `1` FKNMS (*City of Washington*). `NPS` excluye `alicia.htm` (*boilerplate*). `CA_CRHP` incorpora el *Statement of Significance* en inglés.
- **`NHHC_DANFS` (`90`):** analizador estructural conservador (`pipeline/unified/danfs.py`) sobre los 8 volúmenes GPO 1959–1981 (`7,542` inicios de ficha). Descartados: `3,793` sin verbo de pérdida, `3,519` desajuste de nombre/biografía, `119` blanco/hundimiento deliberado, `11` vendidos/supervivientes, `7` cortos, `3` reflotados. En auditoría manual aleatoria (semilla `2026`), **15/15 (100 %)** correspondieron a pérdidas navales reales. Por precaución bajo **SMCA 2004**, se redactaron **4** coordenadas históricas embebidas en prosa (`[historical coordinates omitted; see GPO source]`). También se limpió el fragmento suelto `St.` al final de `dictionaryofamer06wash:L40885` (*St. Augustine*, procedente del encabezado siguiente *St. Clair*). El resto de los volúmenes GPO queda diferido a un parser/LLM dedicado para evitar contaminación de precisión.
- **Extras nuevos (`458`):**
  - `PL_GDYNIA` (`78`, CC0 1.0): 5 hojas XLSX oficiales de las Oficinas Marítimas de Gdynia y Szczecin (`dane.gov.pl/592`: Gdynia ≤50 m = 33, >50 m = 13, prohibidos = 2; Szczecin abiertos = 26, prohibidos = 4). Las 2 filas sin coordenadas eran notas de pie de fuente (`Źródło:`/`Żródło:`, etiquetadas `footer_note`). Se normalizaron comillas polacas `„”` para evitar desequilibrios (p. ej. `"Barkas" - Hel`).
  - `NOAA_SBNMS` (`11`, PD-US): 11 sitios aproximados de Stellwagen Bank NMS (`coord_precision='approximate'`, `has_exact_coords=false`, `narrative=NULL`).
  - `BE_VLIZ` (`309`, `presumed_open_unlabeled`): capa WFS `NorthSea:scheepswrakken_20150922` (0 aeronaves). Se omitió `Kustportaal:bathy_vliz_wrecks` (70 huellas de levantamiento MBES, no un catálogo de pecios).
  - `FL_MITS` (`12`, `presumed_open_unlabeled`): las 12 Reservas Arqueológicas Subacuáticas oficiales de Florida (prosa de 1.5–5.5 KB; se normalizó el espaciado antes de signos de puntuación; `narrative` limpias de menús y avisos de dirección).
  - `NO_BRUKERMINNER` (`48`, CC BY 4.0): 143 candidatos extraídos de 29,263 registros escaneados en 30 páginas de la API OGC de Riksantikvaren; descartados `78` `title_not_vessel` y `17` `non_vessel_denied`, incluidos **2 registros retirados tras inspección manual completa de los 50 títulos**: `fbbd5964-c207-11eb-a3a5-005056bf50a4` (caballos enterrados en la playa tras la varada del *D/S Urundi*) y `f6d81973-c208-11eb-a3a5-005056bf50a4` (ancla de cepo aislada con cadena). Marcados `is_primary_official=false` y `coord_precision='approximate'`.

---

## 7. Registro de Licencias, Atribuciones y Salvedades Pendientes

Todas las cadenas completas de `license_raw` y `attribution` están en `pipeline/unified/policy.py` y en cada fila de `observations.parquet`. Puntos que requieren revisión jurídica **antes de redistribución comercial o inclusión en un Core estrictamente abierto**:

| Fuente | `license_status` | Salvedad clave |
|---|---|---|
| `NMHR` (36,972) | `distinct_license_review` | Los registros hijos declaran OGL v3.0, pero el elemento MEDIN ISO 20.2 remite a términos de Heritage Gateway (HTTP 403 en verificación previa). Mantenida fuera de `core_strict_open`. |
| `external_fr_shom` (4,705) | `share_alike` | CC BY-SA 4.0 (`doi:10.17183/EPAVES_OBSTRUCTIONS`). Cualquier capa derivada que la mezcle debe respetar *share-alike*. |
| `external_no_ra_kulturminner` (3,722) | `distinct_license_review` | NLOD 1.0 (compatible con uso abierto, licencia propia distinta de OGL/CC-BY). |
| `MASS` (2,586) | `share_alike` | CC BY-SA 4.0 (RCE + contribuidores). |
| `external_jp_jcg_msil` (1,870) | `distinct_license_review` | Japan Govt Standard Terms v2.0, sujeta al Art. 25 de la *Hydrographic Activities Act*. |
| `OXREP` (1,818) | `presumed_open_unlabeled` | Descarga académica pública sin cabecera SPDX explícita; posiciones aproximadas anti-expolio. |
| `external_gl_michigan_dnr` (334) | `distinct_license_review` | Términos personalizados de Michigan GIS Open Data (cláusula de indemnización y co-atribución MUPC). |
| `BE_VLIZ` (309) | `presumed_open_unlabeled` | WFS público con `Fees: NONE`, pero `AccessConstraints` indica cortesía *"Please contact VLIZ if you want to use a layer"*. |
| `external_gl_wisconsin_dnr` (76) | `presumed_open_unlabeled` | Aviso legal DNR/WHS sin licencia abierta SPDX explícita. |
| `external_carib_bermuda` (24) | `presumed_open_unlabeled` | Capa pública *Historic Wrecks (Open)* sin etiqueta SPDX explícita. |
| `external_es_galicia_ideg` (20) | `distinct_license_review` | Conflicto entre licencia IDEG/PGCIX (compatible CC BY 4.0) y ficha `abertos.xunta.gal` 0541 (CC BY-SA 4.0). |
| `FL_MITS` (12) | `presumed_open_unlabeled` | Programa estatal público (FPAN / FL DHR), `robots.txt` vacío, aviso `© 2026` sin cláusula *All Rights Reserved* ni etiqueta CC explícita. |
| `WD` (31,006) | `enrichment_only` | CC0 1.0, pero es capa comunitaria/importada; excluida de `core_strict_open` y marcada `is_primary_official=false`. |

---

## 8. Revisión de `EXCLUDED_SOURCES.json` y Exclusiones Intencionales

El archivo `data/interim/unified/EXCLUDED_SOURCES_REVIEW.json` documenta las **47 entradas** revisadas (`18` de `data/raw/regional/EXCLUDED_SOURCES.json`, `27` de `data/raw/extra_na/EXCLUDED_SOURCES.json` y `2` de `research/audits/EXTRA_EU.md`):

- **`INTEGRATED` (4):** `NZ_LINZ` (ya en disco), `NOAA_SBNMS` (PD-US verificado), `PL_GDYNIA` (CC0 1.0), `NO_BRUKERMINNER` (CC BY 4.0).
- **`PARTIALLY_INTEGRATED` (2):** `BE_VLIZ` (solo `NorthSea:scheepswrakken_20150922`; se omite `bathy_vliz_wrecks`), `FL_MITS` (12 reservas; siguen excluidos CA SLC, TX THC, VA DHR, FL BAR, MA BUAR, `alaskashipwreck.com`).
- **`ALREADY_COVERED` (2):** Nova Scotia (`NS`), NOAA AWOIS/ENC/FKNMS.
- **`PROHIBITED_OR_SECONDARY` (2):** `wrecksite.eu`, `GMWD`, `uboat.net`, `Zenodo 7347768`, `Zenodo 24134579` (**cero peticiones enviadas**).
- **`KEPT_EXCLUDED` (37):**
  - *Exclusiones explícitas / licencias restrictivas:* BC *Access Only* (ID 22), Flandes `vioe_geoportaal` (*Niet voor publieke doeleinden*), `NIWA` (datos comerciales de terceros), `NOAA Thunder Bay POI` (texto generado con IA), `BGSU` (`robots.txt` bloquea rastreo), `Wisconsin Shipwrecks` (`© 2026`, cabecera Cloudflare *Content-Signal* en `robots.txt`, índice JS sin descarga masiva), `Swayze/Baillod`, `GLSHS`/`MNHS`, `nsshipwrecks.ca`.
  - *Autenticación / WAF / indisponibilidad (sin bypass):* `BSH DUWHAS` (login), `TSB MARSIS` (403), `LAC` (403/502), `USCG` (403), `Alpena`/`MHGL` (403), `SA/WA` portales estatales (403), `QLD`/`IDEIB` (499), `DRASSM`/`datos.gob.mx` (502/404), `SLKS` Dinamarca (timeout + CC BY-NC-ND 4.0 re-verificado el 2026-12-15), `SAHRA` Sudáfrica (timeout re-verificado el 2026-12-15), `CA SLC` (sin descarga masiva; solo solicitud por correo + `Crawl-delay: 10`), `TX THC` (sin catálogo abierto masivo).
  - *Sin catálogo vectorial/abierto o fuera de alcance:* `IDEIHM` (solo WMS), `IAPH SIGNauta` / `CARTAsub` (coordenadas subacuáticas retenidas anti-expolio), `WAHVA` (derelictos modernos), `BOEM` OCS contratistas/NHPA §304, `NRHP` XLSX (índice sin narrativas), `Parks Canada` PDFs (ya cubiertos en `CA_CRHP` ID 19683), estatutos militares `SMCA`/`PMRA`.

### Exclusiones intencionales adicionales (no incluidas en `observations.parquet`)

1. **`data/raw/gold_search/` (`zenodo_3496241` Auckland WWII Museum y `rulet_pdfs` NOAA RULET):** excluidos deliberadamente para evitar fugas (*data leakage*) en conjuntos dorados de evaluación LLM/Splink.
2. **`stockbat_fyndplats_cc0.jsonl.gz` (358 canoas monóxilas interiores suecas):** excluidas por no ser pecios marítimos/fluviales de buques.
3. **`uk_scotland_hes` (27 polígonos HMPA):** ya cubiertos vía `NRHE` (distancia mediana 39 m; 26/27 a ≤500 m; solo `hmpa:102` *Clestrain Hurdles, Scapa Flow* a 581 m).
4. **`withdrawn_or_uncertain` v1 (21,986 filas: 21,761 `UKHO` + 225 `RAA`):** excluidas de la tabla principal; conservadas en v1 y en el satélite `retired_ukho.parquet`.

---

## 9. Inventario de Código, Espacio en Disco y Reproducción

### Módulos creados (`pipeline/unified/`)
- `__init__.py` — marcador de paquete.
- `policy.py` — esquema de 60 columnas, `SOURCE_POLICY`, dominios permitidos, expresiones regulares de procedencia prohibida y funciones de limpieza/precisión/tipo.
- `sources_local.py` — cargadores de `v1_admitted`, `v1_isolated`, `NZ_LINZ`, `NMHR`, `ADS`, `DANS` y `extra_na`.
- `danfs.py` — analizador conservador de los 8 volúmenes GPO 1959–1981 de DANFS.
- `acquire_extras.py` — descargador respetuoso con caché, filtro `FORBIDDEN_HOST_RE`, límite 256 MiB y generación de `data/raw/unified/MANIFEST.json`.
- `extras.py` — cargadores de las 5 fuentes extras con verificación SHA-256 contra `data/raw/unified/MANIFEST.json`.
- `build.py` — ensamblador, validador (incl. igualdad Arrow con v1) y escritura atómica de `observations.parquet`, `MANIFEST.json` y `READY.json`.
- `excluded_review.py` — generador de `data/interim/unified/EXCLUDED_SOURCES_REVIEW.json`.
- `test_unified.py` — suite de verificación en `unittest` (compatible también con `pytest`).

### Uso de disco (límite ≤ 2 GiB adicionales, ≥ 30 GiB libres)
- `data/raw/unified/`: `649,982` bytes exactos (`776K` en disco, 52 ficheros + `MANIFEST.json`).
- `data/interim/unified/`: `20,805,357` bytes exactos (`20M` en disco).
- **Total añadido:** `21,455,339` bytes (**20.46 MiB**, ≈1.0 % del tope de 2 GiB).
- **Espacio libre en Mac:** `156 GiB` (muy por encima del mínimo de `30 GiB`).

### Comandos exactos de reproducción y verificación (máx. 2 hilos)

```bash
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 POLARS_MAX_THREADS=2
export PYTHONPATH="$PWD/_local/deps:$PWD"
PY="/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python"

# 1. (Opcional, ya en caché con SHA-256) Descargar las 5 fuentes extras
$PY -m pipeline.unified.acquire_extras

# 2. Construir atómicamente observations.parquet, MANIFEST.json y READY.json
$PY -m pipeline.unified.build --stage final

# 3. Regenerar la auditoría estructurada de EXCLUDED_SOURCES.json
$PY -m pipeline.unified.excluded_review

# 4. Ejecutar la suite completa de verificación
$PY -m unittest -v pipeline/unified/test_unified.py
```

---

## 10. Limitaciones Conocidas y Siguientes Pasos

1. **Deduplicación cross-fuente y multiescala pendiente:** `observations.parquet` es una tabla de *observaciones*, no de entidades resueltas. `NMHR` solapa con `UKHO`/`NRHE`/`NHLE`, `NZ_LINZ` tiene `88` `fidn` repetidos entre escalas (`105` filas extra) y `PL_GDYNIA`/`BE_VLIZ`/`NOAA_SBNMS` solapan parcialmente con `UKHO`/`HELCOM`/`HERITAGE`/`ENC`. Todo ello debe resolverse en Splink v2.
2. **Revisión legal pendiente antes de publicación comercial:** resolver `NMHR` (ISO Element 20.2), cortesía de `BE_VLIZ`, conflicto PGCIX/CC BY-SA de Galicia y separación estricta de capas `share_alike` (`external_fr_shom`, `MASS`).
3. **Cobertura parcial de `NHHC_DANFS`:** solo se incluyen las `90` pérdidas de altísima precisión extraídas sin ambigüedad; ampliar recall requerirá extracción estructurada en GPU.
4. **Codificación upstream de `external_no_ra_kulturminner`:** `49` registros conservan `¿` de origen.
