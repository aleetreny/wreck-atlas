# Auditoría de Colecciones Abiertas de Naufragios de Norteamérica Ausentes del Core (`EXTRA_NA`)

**Fecha de verificación y descarga:** 2026-12-15 UTC (`acquire`: `2026-12-15T05:39:58Z`; `verify`: `2026-12-15T05:47:41Z`).
**Ámbito:** Revisión en origen de colecciones de naufragios de Norteamérica todavía ausentes del núcleo (*Core*), con foco en **narrativas históricas reales inéditas en el Core** (`len >= 80` caracteres, i. e. `>79` caracteres de prosa pura sin relleno de metadatos). Contraste dirigido en **Canadá** (*On the Rocks* y archivos federales/provinciales), **NOAA / NPS / NHHC / BOEM / fuentes federales de EE. UU.** y **bibliotecas y museos de los Grandes Lagos** (más estados costeros de EE. UU. y México).
**Estado de integración:** **NO integrado en producción.** Las descargas quedan estrictamente aisladas y en cuarentena de revisión en `data/raw/extra_na/` (`63,832 MiB` lógicos; `66M` en disco; `6,234 %` del tope de `1 GiB`) con código reproducible únicamente en `pipeline/extra_na/`.

> **Reglas de rigor, licencia y seguridad:**
> - **Licencias admitidas únicamente:** `CC BY`, `CC0`, `OGL` o Dominio Público (`PD`) explícitos. Una respuesta HTTP 200 o una mención informal nunca acredita permiso de redistribución. Cada fuente y licencia se almacena en su propia subcarpeta aislada (`0` directorios con licencias mezcladas: `ca_crhp_ogl/` bajo `OGL-Canada` separado de las 5 carpetas `PD-US`).
> - **Cero posiciones inéditas y cero coordenadas en este informe:** No se han descargado ni se publican posiciones arqueológicas inéditas ni restringidas. Este documento **no contiene coordenadas geográficas**.
> - **Cero fuentes prohibidas:** No se realizó ninguna petición HTTP a `wrecksite.eu`, `GMWD`, `uboat.net` ni Wikipedia/Wikimedia (bloqueo en código mediante `FORBIDDEN_HOST_RE`). Las páginas HTML se cribaron en memoria antes de escribirse a disco y las filas de tablas PDF que citan dominios prohibidos o *copyleft* se segregaron aparte.

---

El diagnóstico se refiere al corte previo a la incorporación de Suecia. La [auditoría de integración](AUDIT_WAVE_1.md) recoge el recuento definitivo de Alaska tras corregir las once continuaciones de fila. El [recibo de referencias documentales](metrics/documentary.json) detalla la selección posterior para los índices.

## 1. Resumen Ejecutivo y Brecha frente al Objetivo de 35.000

### 1.1. Línea base del Core (corte verificado)
- **Archivo base (solo lectura):** `data/interim/observations.parquet` (`SHA-256 c70ba3fdb8fa56d255e064055ed3efa5c2c4951f4aa9d60ce2b1830288c24200`), coherente con el corte actualizado de [AUDIT_WAVE_1.md](AUDIT_WAVE_1.md) (`135.388` observaciones admitidas de `22` fuentes; `123.131` entidades).
- **Relatos distintos `>=80` caracteres admitidos en el Core:** **`30.708`** (`4.292` por debajo de la meta de `35.000`; descendió desde `30.732` tras la depuración conservadora de `24` relatos con citas de terceros documentada en [AUDIT_WAVE_1.md](AUDIT_WAVE_1.md)).
- **Capa documental preexistente (fuera del denominador cartografiado):** Según [AUDIT_WAVE_1.md](AUDIT_WAVE_1.md), ya existen `15.900` registros sin posición con `2.337` textos distintos `>=80` (incluidos `1.938` irlandeses), que suman `33.045` junto al Core pero **se mantienen separados** del catálogo cartografiado.
- **Distribución actual del Core en la caja de Norteamérica** (latitudes 15 a 85 norte, longitudes 50 a 179 oeste; `30.746` filas admitidas):

| Fuente en Core | Filas en Norteamérica | `unique80` en Norteamérica | Total global admitido (`unique80`) | Observación |
|---|---:|---:|---:|---|
| `AWOIS` | 6.188 | 5.721 | 6.191 (5.722) | Principal aportador actual de relatos NA |
| `NS` | 4.041 | 786 | 4.043 (787) | Es *On the Rocks* (ver §2.1: sufijos inflan `unique80`) |
| `UKHO` | 1.907 | 334 | 46.793 (9.968) | Cobertura marginal en NA |
| `HERITAGE` | 151 | 25 | 6.348 (1.816) | Cobertura marginal en NA |
| `ENC` | 18.450 | 9 | 18.876 (10) | Casi sin narrativas históricas |
| `FKNMS` | 9 | 0 | 9 (0) | 9 pecios del *Shipwreck Trail* sin prosa |
| **Suma por fuente** | **30.746** | **6.875** | **135.388 (30.708)** | *Antes de deduplicar entre fuentes NA* |

### 1.2. Nuevos relatos `>79` caracteres descargados (separados por licencia, geometría y nivel de verificación)

No se mezclan licencias ni se inflan narrativas con metadatos. Se separa **Nivel 1** (verificadas por buque/sitio, limpias) de **Nivel 2** (cribado heurístico OCR pendiente de validación):

| Nivel | Carpeta (`data/raw/extra_na/`) | Licencia aislada | Tipo espacial | Relatos nuevos `>=80` c. (estricto) | Relatos nuevos `>=80` c. (amplio / bruto) | Solape textual con Core | Notas y cautelas clave |
|---|---|---|---|---:|---:|---:|---|
| **1A** | `noaa_onms_pd` (HTML) | `PD-US` | Santuarios públicos conocidos | **225** | 225 | 0 / 225 | `144–23.332` c. (med. `2.008`). `1` página retenida (`cityofwashington.html`, falso positivo léxico). Incluye arrecifes artificiales en FKNMS y *USS Independence* (ver §4.3). |
| **1A** | `noaa_onms_pd` (AGOL / StoryMaps) | `PD-US` | Santuarios públicos (`returnGeometry=false`) | **+9** (GFNMS AGOL netos) | +26 (`+9` GFNMS, `+16` OCNMS, `+1` FKNMS) | 0 / 14 (GFNMS) | `GFNMS AGOL` tiene `14` fichas (`5` solapan con HTML `farallones` → `+9` netas). `OCNMS StoryMap` tiene `65` bloques (`27.434` c.) de **`16` buques distintos** (sin partir aún). `FKNMS StoryMap` aporta *City of Washington* (`+1`). |
| **1A** | `nps_shipwrecks_pd` (HTML) | `PD-US` | Parques nacionales públicos | **15** | 16 (páginas buque) | 0 / 16 | `15` con prosa real (`940–3.264` c.: `10` ISRO, `4` BISC, `1` SLBE). `bisc/alicia.htm` (`118` c.) es solo 1 línea técnica + dirección postal. Además `6` índices temáticos (`114–11.416` c.). |
| **1A** | `ca_crhp_ogl` (XLSX) | **`OGL-Canada`** *(aislada)* | Sitios Históricos Nacionales | **7** | 7 sitios (7 EN + 7 FR) | 0 / 7 | Bilingüe EN (`1.716–4.109` c.) y FR (`1.802–4.922` c.). **No** se cuenta como 14 ni se mezcla con `PD-US`. |
| **1B** | `boem_alaska_pd` (PDF 1729–2000) | `PD-US` | **0 coordenadas** (documental) | **1.393** *(sin URL 3ª)* / **1.452** *(NA pérdida)* | **2.154** *(NA pérdida + ambiguos)* / 2.437 *(todo limpio)* | 0 / 2.437 *(21 por nombre+año)* | `6.420` filas parseadas; `39` excluidas por citas prohibidas/`wikipedia`; `6.381` limpias. `other_or_ambiguous` NA (`+702`) incluye muchos naufragios reales en muestreo (ver §4.1). |
| **1C** | `boem_vam_pd` (HTML) | `PD-US` | Páginas temáticas (Golfo) | *(0 por buque)* | 5 páginas temáticas | 0 / 5 | `2.171–5.803` c. Las `6` fichas `id` del Museo Virtual son notas técnicas de modelos 3D/fotogrametría (`820–2.029` c.), no relatos históricos por buque. |
| **2 (OCR)** | `nhhc_danfs_gpo_pd` (DjVu TXT) | `PD-US` *(17 U.S.C. § 105; `licenseurl=null` en IA)* | Global / naval (sin tabla espacial) | **No sumar a Nivel 1** | 479 candidatos (`222` NA) de 8.198 entradas | 0 / 479 | **Precisión en auditoría manual (`n=15`): ~47–53 % (`7–8/15`).** 8 volúmenes GPO 1959–1981 limpios (`0` prohibidos), pero el filtro regex sufre desbordamiento entre entradas (ver §4.5). |

### 1.3. Totales agregados y veredicto frente a la meta de 35.000
- **Solo pecios/sitios públicos cartografiables (Nivel 1A, sin `BOEM` documental ni `DANFS`):**
  - HTML/sitios individuales estrictos: **`240` `PD-US`** (`225` ONMS + `15` NPS) + **`7` `OGL-Canada`** = **`247`**.
  - Con AGOL/StoryMaps deduplicados (`+9` GFNMS, `+16` OCNMS, `+1` FKNMS *City of Washington*): **`266` `PD-US`** + **`7` `OGL-Canada`** = **`273`**.
  - Si se añaden además las **`36`** fichas limpias de **NOAA RULET** ya descargadas localmente en `data/raw/gold_search/rulet_pdfs/` (no duplicadas aquí): `283–309` relatos (**`6,6–7,2 %`** de la brecha de `4.292` sobre el Core cartografiado).
- **Incluyendo la capa documental `BOEM Alaska` (0 coordenadas; `no_position` salvo enlace por entidad):**
  - Conservador estricto (`BOEM` NA pérdida sin URL 3ª `1.393` + `240` `PD-US` | `7` `OGL-Canada`): **`1.633` `PD-US`** + **`7` `OGL-Canada`** = **`1.640`** (`1.666` con AGOL/StoryMaps).
  - Conservador estándar (`BOEM` NA pérdida `1.452` + `249` `PD-US` [incl. `+9` GFNMS] | `7` `OGL-Canada`): **`1.701` `PD-US`** + **`7` `OGL-Canada`** = **`1.708`** (`1.725` con StoryMaps).
  - Amplio NA (`BOEM` NA pérdida + ambiguos `2.154` + `266` `PD-US` | `7` `OGL-Canada`): **`2.420` `PD-US`** + **`7` `OGL-Canada`** = **`2.427`**.
  - Frente a la brecha de `4.292`, el Nivel 1 combinado equivale a **`38,2–56,5 %`** (`39,1–57,4 %` contando las `36` RULET ya locales).
- **Veredicto honesto:** Las colecciones abiertas de Norteamérica con licencia explícita **NO cierran por sí solas** la brecha hasta `35.000` (y menos aún dentro del denominador estrictamente cartografiado). La causa estructural es legal: *On the Rocks* ya está en el Core; casi todas las bibliotecas de los Grandes Lagos, archivos provinciales canadienses y agencias estatales de EE. UU. carecen de licencia `CC BY`/`CC0`/`OGL`/`PD` explícita; y las bases espaciales masivas federales (BOEM Atlántico/Golfo/Pacífico/Alaska 2024, NPS NRHP) permanecen restringidas bajo **NHPA § 304** y **SMCA 2004**.

---

## 2. Inventario Existente Auditado (Sin Duplicar Trabajo)

Antes de descargar nada se verificó lo ya presente en el repositorio:

1. **Nueva Escocia (`data/raw/regional/ca_ns_marine/`) — *On the Rocks* ya está ingerido.** Verificado en §3.1. **Hallazgo de calidad importante:** el CSV `ns_shipwrecks.csv` (`4.939` filas, Socrata `rq3a-h5hk`) tiene los campos de texto prácticamente vacíos (`Story=0`, `Description=0`, `Details=0`, `Remarks=4`), mientras que la capa ArcGIS (`arcgis_geom/`, `4.940` filas) conserva `Story` (`100` no vacíos, `96` `>=80`, máx. `2.404`), `Description` (`169`, `108` `>=80`, máx. `1.171`), `Details` (`262`, `101` `>=80`, máx. `259`) y `Remarks` (`1.145`, `194` `>=80`, máx. `598`). Sin embargo, al concatenar **solo** texto libre puro (`Story|Description|Details|Remarks`), hay `1.377` no vacíos, `449` `>=80` y **`446` únicos `>=80`** en toda la tabla; los `787` `unique80` admitidos en el Core se deben a que `pipeline/regional/normalize.py` añade sufijos de metadatos (`| Location: ... | Lives lost: ... | Built at: ...`) tras notas breves. Además existen `163` filas `no_position` y `89` `not_total_loss` con `>=80` ya en local.
2. **NOAA AWOIS (`data/raw/catalog/aw_all/`, `12.660` filas):**
   - Filas con `record != 0` fuera de `aw`/`aw_kmz`: `5.086` (`5.057` `OBSTRUCTION`, `4` `UNKNOWN`, `25` `FISH HAVEN`/`DUMP SITE`/otros) → **`0`** no-obstrucciones con `history >= 80`.
   - Filas con `record == 0`: `2.191` (`315` pecios o con nombre, `216` `history >= 80` únicos) → **`215/216`** ya coinciden exactamente o por prefijo en el Core; el único restante es `SUBMERGED PILES` (no es un pecio).
   - Verificado también el repositorio espejo `jalbertbowden/AWOIS-data` (`51` archivos): existe `AWOIS_S-Obstructions.kmz` sin `S-Wrecks` y no existen archivos `U`, lo que explica por qué `pipeline/acquire.py` consulta exactamente `"ABCDEFGHIJKLMNOPQRTVWXYZ"`. **0 relatos nuevos perdidos en AWOIS.**
3. **NOAA RULET (`data/raw/gold_search/rulet_pdfs/`):** Ya existen **`38`** fichas PDF limpias locales (de `89` oficiales; `51` excluidas por citas a fuentes prohibidas), de las cuales **`36`** contienen una sección *Casualty Narrative* `>=80` c. todavía no integrada en el Core. **No re-descargado.** (Ver [GOLD_SEARCH.md](GOLD_SEARCH.md).)
4. **Grandes Lagos ya locales (`data/raw/regional/`):**
   - `gl_lake_ontario`: `44` puntos anónimos bajo `CC BY 4.0` (Borealis `doi:10.5683/SP3/Y2LHA1`), **`0`** narrativas reales.
   - `gl_michigan_dnr`: `334` filas bajo términos propios de registro público de Michigan + MUPC (`core_ok=False`).
   - `gl_wisconsin_dnr`: `76` filas bajo *disclaimer* legal de WI DNR + WHS (`core_ok=False`).
   - *(Detalle completo en [SOURCES_REGIONAL.md](SOURCES_REGIONAL.md).)*

---

## 3. Contraste en Origen: Canadá (*On the Rocks* y Archivos Regionales)

### 3.1. *On the Rocks: Shipwrecks of Nova Scotia* — Verificado idéntico al Core
- **URL:** `https://maritimemuseum.novascotia.ca/shipwrecks-database` (la URL clásica `novascotia.ca/museum/wrecks/` redirige a `maritimemuseum.novascotia.ca`).
- **Verificación en vivo:** Incrusta la aplicación ArcGIS Experience `eac46ae693a3468994ae0697a0c03f40` → WebMap `96dd9aa43f904ec996dfa1ffae531679` → **única capa** `CUL_NS_Shipwrecks_WM84_PROD/FeatureServer/0` (ítem `b98081aed2db421eb35cc962068feb3a`), licencia **Open Government Licence – Nova Scotia (`ns-oglns`)**, **`4.940` entidades**, **`0` adjuntos**, **`0` tablas relacionadas**, `dataLastEditDate: 1776861754031` (abril de 2026). La propia página indica textualmente: *"We plan to add stories about select ships as time allows."*
- **Veredicto:** **Ya capturado en `data/raw/regional/ca_ns_marine/`. NO duplicado.** No existe una capa oculta de relatos adicionales en *On the Rocks*.

### 3.2. Canadian Register of Historic Places (CRHP — Federal) — **DESCARGADO (`ca_crhp_ogl/`)**
- **URLs verificadas:** `https://open.canada.ca/data/api/3/action/package_show?id=e9385d68-ce65-46fa-a9fc-1b1f377f3f5d` · XLSX: `https://open.canada.ca/data/dataset/e9385d68-ce65-46fa-a9fc-1b1f377f3f5d/resource/7e691189-5c74-4fb4-866c-5389d5abfa48/download/rclp-crhp-2026-12-12-donnees-federales-federal-data.xlsx`
- **Licencia:** **Open Government Licence – Canada (`ca-ogl-lgo`)** — `https://open.canada.ca/en/open-government-licence-canada` (JSON CKAN y HTML guardados como evidencia primaria). **Aislada en `ca_crhp_ogl/`.**
- **Contenido:** `2.530` registros federales (`7.210.591` B). De ellos, **`7`** son Sitios Históricos Nacionales de naufragio (excluidos faros y edificios que solo mencionan pecios): `15149` (*Breadalbane*), `15164` (*RMS Empress of Ireland*), `15926` (*Elizabeth and Mary*), `19683` (*HMS Erebus and HMS Terror*), `14941` (*Hamilton and Scourge*, Lago Ontario), `15957` (*Corossol*) y `17341` (*Battle of the Restigouche* / *Machault*).
- **Conteo:** **`7/7`** con *Statement of Significance* bilingüe EN (`1.716–4.109` c.) y FR (`1.802–4.922` c.), **`0`** en el Core, **`0`** coordenadas, **`0`** hits prohibidos.

### 3.3. Resto de archivos federales y provinciales de Canadá (auditados, no descargados)

| Jurisdicción / Fuente | URL verificada | Licencia / Estado | Resultado |
|---|---|---|---|
| **TSB Canada — MARSIS (1995–presente)** | `https://open.canada.ca/data/en/dataset/ad8d1b73-df09-4521-9bdb-61c529328218` | `OGL-Canada` (`ca-ogl-lgo`) | **HTTP 403 WAF** (`Microsoft-Azure-Application-Gateway/v2`) en `www.tsb.gc.ca` (tanto diccionario como CSVs). Además son incidentes operativos modernos (post-1995), no naufragios históricos. |
| **Library and Archives Canada (LAC)** | `https://recherche-collection-search.bac-lac.gc.ca/eng/home/index` | Sin dataset masivo abierto | `open.canada.ca` (`organization:lac-bac`) tiene `69` datasets, todos administrativos (`0` marítimos/pecios). `bac-lac.gc.ca` y `library-archives.canada.ca` devuelven **HTTP 502**; el buscador devuelve **HTTP 403**. |
| **Transport Canada — WAHVA** | `https://problem-vessels-public-record.tc.canada.ca` | `OGL-Canada` (`ca-ogl-lgo`) | Avisos regulatorios modernos de embarcaciones abandonadas/peligrosas; fuera de ámbito histórico. |
| **Parks Canada (*Erebus* / *Terror*)** | `https://open.canada.ca/data/en/dataset/00311a21-c6da-4b3d-98be-7cdea45af4bb` | `OGL-Canada` (`ca-ogl-lgo`) | Solo `6` informes PDF arqueológicos anuales de 2 buques ya cubiertos oficialmente en `ca_crhp_ogl` (ID `19683`). |
| **British Columbia Data Catalogue** | `https://catalogue.data.gov.bc.ca/api/3/action/package_show?id=shipwreck-point-locations` | **`Access Only` (ID 22)** | **Excluido por licencia:** prohíbe copia/redistribución. |
| **Données Québec (MCC / ISAQ / SPCL)** | `https://www.donneesquebec.ca/` | `CC BY 4.0` (portal) | Consultas CKAN (`epave`, `épave`, `naufrage`) devuelven **`0`** datasets; `spcl_xsl.csv` y `sad-site-archeologique.csv` contienen **`0`** catálogos de pecios. |
| **Ontario Data Catalogue** | `https://data.ontario.ca/` | Mixta (`OGL-ON-1.0` / `other-closed`) | *Cultural heritage value* es `other-closed`; *Ontario Hydro Network* es solo geometría hidrográfica sin narrativas. |
| **NL, NB, PEI, AB, SK, YT y MUN MHA** | `https://open.canada.ca/` | — | `0` datasets abiertos de pecios en NL/NB/PEI; Yukon/Alberta **HTTP 403**; Saskatchewan **HTTP 502**; `mha.mun.ca` *timeout*. |
| **`nsshipwrecks.ca` (privado)** | `https://nsshipwrecks.ca/` | Sin licencia abierta | Proyecto WordPress privado; **excluido**. |

---

## 4. Contraste en Origen: BOEM / NOAA / NPS / NHHC / EE. UU. Federal

### 4.1. BOEM Alaska Shipwreck Table (1729–2000, act. 2011) — **DESCARGADO (`boem_alaska_pd/`)**
- **URLs verificadas:**
  - Portada (evidencia de licencia): `https://www.boem.gov/regions/alaska-ocs-region/alaska-shipwrecks-1729-2000`
  - Tabla PDF (`610` pp., `6.737.297` B): `https://www.boem.gov/sites/default/files/uploadedFiles/BOEM/About_BOEM/BOEM_Regions/Alaska_Region/Ships/2011_Shipwreck.pdf`
  - Fuentes PDF (`48.951` B): `https://www.boem.gov/sites/default/files/uploadedFiles/BOEM/About_BOEM/BOEM_Regions/Alaska_Region/Ships/Shipwreck_Sources.pdf`
  - Políticas de copyright cacheadas: `https://www.boem.gov/about-boem/copyright-restrictions-and-permissions` y `https://www.doi.gov/copyright`
- **Licencia:** **`PD-US` explícito.** La página oficial declara textualmente (verificado en `license_landing_page.html`): ***"This database is publicly accessible, provided freely in the public domain."*** Elaborado por personal federal de MMS/BOEMRE (17 U.S.C. § 105; título interno del PDF: `Microsoft Word - Shipwreck Table BOEMRE FINAL 1751-2000 4-29-2011.doc`).
- **Posiciones:** **`0` coincidencias de `COORD_RE`** en las 610 páginas del PDF y en el JSONL emitido (`Location` es solo texto descriptivo). No aporta posiciones inéditas; es una **capa documental** (`no_position` salvo enlace posterior a entidades cartografiadas).
- **Auditoría de parseo (`pdftotext -bbox`) y procedencia:**
  - **`6.420` filas parseadas** (`1729–2000`; umbral vertical `y_hdr=46` en p. 1 y `34` en pp. 2–610 para no perder la primera línea a `y=41,6`).
  - **`39` filas excluidas** (`prohibited_rows_excluded.json`, `0` coordenadas) por citar fuentes prohibidas o *copyleft*: `27` `uboat.net`, `13` `wikipedia.org`, `1` `wrecksite.eu`, `0` `gmwd` (`2` filas coinciden con dos dominios).
  - **`6.381` filas limpias** (`parsed_clean_nocoords.jsonl`): `63` contienen comillas en `narrative` (`36` en `na_loss >= 80`) y `166` citan URLs de terceros no-`.gov`/`.mil` (principales: `combinedfleet.com` 55, `tamaroa.org` 19, `kadiak.org` 15, `hazegray.org` 10, `forum.axishistory.com` 9, `navsource.org` 9; `60` en `na_loss >= 80`).
  - Desglose geográfico (`6.381` limpias): `alaska_or_unspecified` `5.488` (`2.109` `unique80`), `other_north_america` `619` (`188` `unique80`), `adjacent_non_na` (Rusia/Kamchatka/Chukotka, Japón, Hawái, Pacífico medio — p. ej. *St. Peter* 1741 en isla de Bering) `274` (`140` `unique80`).
  - Desglose por estado de pérdida (`6.381` limpias): `total_loss_or_wreck` `4.598` (`1.551` `unique80`; NA `4.390` / **`1.452`**, med. `173` c., máx. `2.335` c.), `other_or_ambiguous` `1.404` (`738` `unique80`; NA `1.343` / **`702`**), `non_loss_incident` `369` (`139` `unique80`; NA `364` / `134`), `non_vessel_or_note` `10` (`9` `unique80`; NA `10` / `9`).
  - **Nota sobre `other_or_ambiguous` (`702` NA `unique80`):** El muestreo muestra que muchos son naufragios reales con redacción distinta a la regex conservadora (p. ej. *Sv. Ieremiia* 1753 *"Driven onto offshore rocks..."*, *Sv. Kapiton* 1758 *"Ship driven onto rocky reef..."*, *Unnamed* 1761 *"cast ashore"*, *Unknown* 1783 *"Stranded in storm"*). Por ello `1.452` (`1.393` sin URL de terceros) es una **cota inferior conservadora** y `2.154` (`total_loss_or_wreck` + `other_or_ambiguous` NA) es la **cota superior antes de revisión**.
  - **Cruce con Core:** `2.437/2.437` textos `>=80` son nuevos en el Core; solo **`21`** filas limpias `>=80` coinciden por `(nombre_normalizado, año)`.
  - **Exclusiones BOEM:** `OCS Study BOEM 2024-011` (`https://espis.boem.gov/Final%20Reports/BOEM_2024-011.pdf`) es obra de contratista privado (`Gray & Pape, Inc.`, contrato `140M0121F0047`, no directamente 17 U.S.C. § 105) y no libera la geodatabase actualizada (NHPA § 304). Las bases regionales de BOEM Atlántico (`ASD`), Golfo y Pacífico también están restringidas bajo NHPA § 304.

### 4.2. BOEM Virtual Archaeology Museum y Golfo — **DESCARGADO (`boem_vam_pd/`)**
- **Licencia:** `PD-US` (`https://www.boem.gov/about-boem/copyright-restrictions-and-permissions`).
- **Contenido:** **`5` páginas temáticas** (`virtual-archaeology-museum` `3.964` c., `deepwater-shipwrecks` `5.803` c., `civil-war-shipwrecks-1861-1865` `3.679` c., `world-war-ii-shipwrecks` `2.223` c., `historic-shipwrecks-gulf-america` `2.171` c.; `0/5` en Core, `0` prohibidos, `0` marcas de copyright).
- **Límite verificado:** Los `6` bloques `id` de pecios destacados (`Blake-Ridge-Shipwreck`, `Monterrey-A/B/C-Shipwreck`, `Shipwreck-15377`, `Shipwreck-15563`, `820–2.029` c.) son **descripciones técnicas de los modelos fotogramétricos 3D** del ROV *Deep Discoverer*, no biografías históricas individuales, por lo que no se suman como 6 buques.

### 4.3. NOAA Office of National Marine Sanctuaries (ONMS) — **DESCARGADO (`noaa_onms_pd/`)**
- **Licencia:** `PD-US` (17 U.S.C. § 105; evidencias guardadas de `nauticalcharts.noaa.gov/data/data-licensing.html`, `oceanservice.noaa.gov/disclaimers.html`, `sanctuaries.noaa.gov/about/policies.html`, `data.gov/privacy-policy/`, `usa.gov/government-copyright`). Solo EE. UU. continental y Grandes Lagos (**Hawái / `papahanaumokuakea.gov` quedó fuera** por geografía).
- **Cribado de adquisición:** `250` URLs descubiertas vía sitemaps/índices oficiales → `4` *soft-404* descartados (`artifacts.html`, `glmhc-archives.html`, `dive_slates.html`, `projects.html`) + **`1` retención léxica conservadora** (`https://floridakeys.noaa.gov/shipwrecktrail/cityofwashington.html`, que contiene el sustantivo común en inglés `"wrecksite"`, no `wrecksite.eu`; retenida porque `pipeline/normalize.py` filtra `r"wrecksite|gmwd"`).
- **Páginas HTML individuales (`245` guardadas → `20` no-buques/aeronaves/índices excluidos manualmente vía `ONMS_EXACT_NON_VESSEL` → `225` buques distintos `>=80` c.):**

| Santuario | Región | HTML guardados | Excluidos (índice/aeronave) | Buques distintos `>=80` c. | Notas |
|---|---|---:|---:|---:|---|
| `thunderbay` | Lago Hurón (GL) | 82 | 0 | **82** | `thunderbay.noaa.gov/shipwrecks/` |
| `monitor` | Atlántico (NC) | 59 | 5 | **54** | Excl. `site_plans`, 3 subpáginas `u-576-*`, `world-war-i` |
| `lake_ontario` | Lago Ontario (GL) | 35 | 0 | **35** | `sanctuaries.noaa.gov/lake-ontario/heritage/shipwrecks/` |
| `montereybay` | Pacífico (CA) | 16 | 1 | **15** | Excl. dirigible `macon.html`. `umpqua11.html` dice *"Due to copyright issues, newspaper articles cannot be reproduced here"* (aviso limpio `PD-US`). |
| `stellwagen` | Atlántico (MA) | 25 | 11 | **14** | Excl. 11 páginas generales/subpáginas (incl. `bibb.html`, `helgoland.html`, `portland-list.html`) |
| `mallows_potomac` | Potomac (MD) | 11 | 0 | **11** | `sanctuaries.noaa.gov/mallows-potomac/shipwrecks/` |
| `floridakeys` | Cayos (FL) | 8 | 0 | **8** | Cubre 8/9 pecios de `FKNMS` en Core (sin *City of Washington*, retenida). **Cautela:** *Duane*, *Eagle* y *Thunderbolt* son arrecifes artificiales hundidos deliberadamente (1985–1987). |
| `farallones` | Pacífico (CA) | 9 | 3 | **6** | Excl. `lost-arctic-whaling-fleet`, `macon`, `pby-5`. Incluye *USS Independence* (1951). |
| **Total HTML** | — | **245** | **20** | **225** | **`225/225` ausentes del Core**, `0` prohibidos, `0` coords en JSONL. *Northern Light* aparece en `lake_ontario` (goleta de 1899) y `thunderbay` (vapor de 1858): **dos buques distintos**. |

- **Recursos NOAA AGOL / índices / folleto adicionales (todos `returnGeometry=false`):**
  - `gfnms_tour_features.json` (`83fb39636e48428f915237ec403e859a`): `14` fichas `>=80` c. (`0` en Core, `0` prohibidos; `Attribution` son solo créditos fotográficos, no se descargan imágenes). `5` solapan con HTML `farallones` (*City of Chester*, *City of Rio de Janeiro*, *Ituna*, *Independence*, *Fernstream*) → **`+9` buques distintos netos** (*Pomona*, *Selja*, *Conestoga*, *Frank H. Buck*, *Lyman A. Stewart*, *Dorothy Wintermote*, *Jacob Luckenbach*, *Puerto Rican*, *Kenkoku Maru*; `376–733` c.).
  - `ocnms_storymap` (`2b5714fa27214da6b7cd854e9c5d9120`): `65` bloques `>=80` c. (`27.434` c., `ai_disclosure=false`, `0` prohibidos) correspondientes a **`16` buques distintos** de Olympic Coast (1808–1991: *Saint Nicholas*, *Hojun-maru*, *Southerner*, *Emily Farnum*, *Pacific*, *Austria*, *Leonor*, *HMS Condor*, *Prince Arthur*, *W. J. Pirrie*, *Skagway*, *Temple Bar*, *Coast Trader*, *Lamut*, *exUSS Bugara*, *Tenyo Maru*).
  - `fknms_storymap` (`6d973f48422f4c83bc059769155c416e`): `13` bloques `>=80` c. (`6.544` c., `ai_disclosure=false`, `0` prohibidos) sobre los 9 pecios del sendero; incluye **`City of Washington` limpio** (`+1` frente a las `8` HTML).
  - `gfnms_storymap` (`d6d8e91c4e3b417fbd64638810188cb0`): solo `3` bloques introductorios (`555` c.; incrusta el *FeatureServer* anterior).
  - `montereybay_losses.html`: tabla estructurada de **`459` filas sin narrativas**.
  - `cinms_shipwreck_final.pdf` (`1.668.596` B, `2` pp., `11.065` c.): folleto divulgativo ilustrado conjunto con el sello de **California State Lands Commission** y cita de terceros (*John Call Family*). **Se conserva solo como referencia; NO se cuenta como tabla `PD-US` limpia.**
- **Exclusiones críticas NOAA:**
  - **`10c872aa81d547cdae938d8e557c4fcf` (*Points of Interest Thunder Bay*):** **EXCLUIDO** porque su `licenseInfo` oficial declara *"This story's description and tags were created with the assistance of Generative AI."* Solo se guardó el JSON de metadatos como prueba forense (`excluded_tbnms_poi_ai_item_meta_only.json`).
  - **`8a5f384811db41aba608c256fc222ce9` (*Stellwagen Shipwreck Sites 2020*):** `11` filas con `0` campos narrativos.
  - **`MarineCadastre` `WreckAndObstruction.zip`:** HTTP 404.

### 4.4. National Park Service (NPS) — **DESCARGADO (`nps_shipwrecks_pd/`)**
- **Licencia:** **`PD-US` explícito** (17 U.S.C. §§ 101 y 105 verificado en `license_nps_disclaimer.htm`, `https://www.nps.gov/aboutus/disclaimer.htm`).
- **Contenido (`22` páginas `.htm` guardadas, `0` excluidas):** `6` páginas índice (`isro`, `bisc`, `slbe`, `piro`, `caha`, `caco`; prosa `114–11.416` c., destacando Cape Cod `11.416` c., Sleeping Bear Dunes `10.446` c. y Cape Hatteras `5.885` c.) + **`16` páginas individuales de buques** (`16/16` ausentes del Core, `0` marcas de copyright, `0` coordenadas en `parsed_vessels_nocoords.jsonl`):
  - **Isle Royale (`isro`, Lago Superior):** **`10`** relatos reales (`940–2.147` c.: *Algoma*, *America*, *Henry Chisholm*, *Chester A. Congdon*, *George M. Cox*, *Cumberland*, *Emperor*, *Glenlyon*, *Kamloops*, *Monarch*).
  - **Biscayne (`bisc`, FL):** **`4`** relatos reales (`1.648–3.264` c.: *Arratoon Apcar*, *Erl King*, *Lugano*, *Mandalay*) + **`1` ficha breve** (*Alicia*, `118` c.: 1 línea de dimensiones/tipo + dirección postal del parque en Homestead; **no** contada en el total estricto de `15`).
  - **Sleeping Bear Dunes (`slbe`, Lago Míchigan):** **`1`** relato real (`1.697` c.: *Francisco Morazán*).
- **Exclusiones NPS:** NRHP Excel (`national-register-listed_20260522.xlsx`, `100.866` filas, `217` `shipwreck`/`wreck`, `297` tipo buque, `130` dirección restringida, `53` enlaces NARA) tiene **`0`** columnas narrativas (ya auditado en [GOLD_SEARCH.md](GOLD_SEARCH.md)); `irma.nps.gov/DataStore` devuelve **HTTP 502**; `public-nps.opendata.arcgis.com` devuelve **HTTP 500**.

### 4.5. NHHC *Dictionary of American Naval Fighting Ships* (DANFS, Vols. I–VIII, GPO 1959–1981) — **DESCARGADO (`nhhc_danfs_gpo_pd/`, Nivel 2 OCR)**
- **Motivo de la edición impresa:** `https://www.history.navy.mil/` devolvió **HTTP 404** (`awselb/2.0`) en todas las rutas (incluida `/`); `hazegray.org/danfs/` dio *timeout*. Se adquirieron en su lugar los `8` volúmenes oficiales impresos del *Navy Department / U.S. G.P.O.* (`dictionaryofamer01wash`..`08wash`, digitalizados por Univ. of Florida Smathers Libraries en Internet Archive, acceso público sin restricciones; `36.094.312` B en `_djvu.txt`).
- **Licencia y cautela honesta:** Obra estatutaria del Gobierno Federal de EE. UU. (**17 U.S.C. § 105**). En los **8/8 volúmenes** se verificó pie de imprenta GPO/Navy (`gpo_imprint_verified: true`), **`0` avisos de copyright** en los primeros 25 KB y **`0` hits prohibidos** (además los Vols. I–VI se publicaron en 1959–1976 sin aviso de copyright). **Cautela:** el campo de metadatos `licenseurl` de Internet Archive es `null` en los 8 ítems; el estatus `PD-US` descansa en 17 U.S.C. § 105 + pie de imprenta GPO oficial + ausencia de aviso de copyright (no en una etiqueta automática de IA). Además, el texto bruto de `16` candidatos contiene coordenadas históricas publicadas en 1959–1981 y los buques de guerra de EE. UU. están sujetos a **SMCA 2004**.
- **Conteo heurístico (`8.198` entradas parseadas `>=80` c.):** Vol. I `736`, II `1.496`, III `1.297`, IV `1.076`, V `1.074`, VI `1.334`, VII `621`, VIII `564`. Clasificación regex en la cola (últimos 600 c.): `479` `combat_or_marine_loss` (`222` `north_america_or_us_coastal`, `95` `outside_na_theater`, `85` `mixed_theater_check`, `77` `unspecified_theater`), `202` `sunk_as_target_or_deliberate`, `65` `ambiguous_lost_and_sold`, `2` `non_vessel_airship`, `7.450` `non_loss_or_other`.
- **Auditoría manual sobre muestra determinista (`n=15`, semilla `20261215`, `VERIFICATION_SUMMARY.json`):**
  - **Pérdidas reales inequívocas (`7/15`, `46,7 %`):** *Little* (DD-803, Vol. IV), *Launch No. 3* (Vol. II), *Mahackemo* (Vol. IV), CSS *Tennessee* I (Vol. II, quemado en grada para evitar captura), *Yacal* (Vol. VIII), *Sea Gull* (Vol. VI), y `L48942` (Vol. VII, pérdida total de 1874).
  - **Caso límite / desguace deliberado (`1/15`):** `L42223` (*Pensacola*, Vol. V, quemado y hundido por la propia Armada en 1912).
  - **Falsos positivos / desbordamiento entre entradas (`7/15`, `46,7 %`):** *Gilliam* (blanco de Bikini, cola invadida por la biografía de *Private Gilligan*), *Columbia* (reflotado y vendido en 1867), *Measure* (desbordamiento hacia transporte con contrato cancelado en 1945), `L32119` (*Conyngham* DDG-17, alistado en 1963), *Bluegill* (superviviente WWII), *Era No.* (desbordamiento hacia *Express* capturado), *Mary Pope* (cola contaminada con canción/OCR).
  - **Conclusión:** El corpus bruto GPO es valioso y limpio, pero **la precisión del filtro regex (~47–53 %) y del etiquetador de teatro es insuficiente** para admitir cuentas automáticas. Requiere parser estructural de DANFS (fronteras por cabecera/columna) y validación antes de su integración.

### 4.6. Otras fuentes federales y objetivos históricos OCR futuros (no descargados)
- **`history.uscg.mil` (USCG):** **HTTP 403** (y MISLE en `homeport`/`dco` falló 502/403 en [GOLD_SEARCH.md](GOLD_SEARCH.md)).
- **`catalog.data.gov` CKAN API:** `/api/3/action/package_search` devolvió **HTTP 404** (HTML con `0` ítems).
- **Objetivos OCR históricos `PD` identificados para fases futuras (no descargados ni parseados aquí):** *Mansfield (1899), History of the Great Lakes Vol. 1* (`historyofgreatla01mans_djvu.txt`, `4,18 MB` en IA), *U.S. Life-Saving Service Annual Reports* (1876–1914) y *Merchant Vessels of the United States (MVUS)* en IA; `ibiblio.org/hyperwar/USN/USN-Chron.html` (Cressman 1999, NHC, HTTP 200).
- **White et al. (2025), Mallows Bay (Duke RDR `10.7924/r4v12927x`):** devolvió HTTP 202 (ortomosaicos/localizaciones, no narrativas).

---

## 5. Bibliotecas de los Grandes Lagos, Estados Costeros de EE. UU. y México

Ninguna biblioteca universitaria/pública de los Grandes Lagos ni agencia estatal costera de EE. UU. auditada ofrece una licencia abierta explícita (`CC BY`/`CC0`/`OGL`/`PD`) para sus narrativas de naufragios. Las **únicas** narrativas abiertas explícitas halladas en los Grandes Lagos son las federales `PD-US` (**NOAA Thunder Bay `82`**, **NOAA Lake Ontario `35`**, **NPS Isle Royale `10`**, **NPS Sleeping Bear Dunes `1`**) y **Canadá CRHP `14941` (*Hamilton and Scourge*)** bajo `OGL-Canada`.

| Fuente / Institución | URL verificada | Estado / Licencia verificada en origen | Decisión |
|---|---|---|---|
| **BGSU — Historical Collections of the Great Lakes** | `https://greatlakes.bgsu.edu/` | HTTP 200; sin licencia `CC BY`/`CC0`/`OGL`/`PD`; `robots.txt` bloquea rastreadores automatizados/IA | **Excluida** |
| **Alpena County Library (`greatlakeships.org`)** | `https://greatlakeships.org/` | **HTTP 403**; sin licencia abierta explícita | **Excluida** |
| **Wisconsin's Great Lakes Shipwrecks** | `https://www.wisconsinshipwrecks.org/` | `© 2026 - Wisconsin Sea Grant, Wisconsin Historical Society` | **Excluida (copyright)** |
| **Maritime History of the Great Lakes** | `https://www.maritimehistoryofthegreatlakes.ca/` | **HTTP 403**; sin licencia abierta explícita | **Excluida** |
| **David Swayze Shipwreck File** | `https://www.baillod.com/` | `greatlakesshipwreckfile.org` **HTTP 502**; `baillod.com` lleva `Copyright © 2010 by Brendon Baillod` | **Excluida (copyright)** |
| **Great Lakes Shipwreck Historical Society** | `https://www.shipwreckmuseum.com/` | `© Copyright 2026 \| All Rights Reserved` | **Excluida (copyright)** |
| **Minnesota Historical Society (MNHS)** | `https://www.mnhs.org/` | `© 2026 Minnesota Historical Society` | **Excluida (copyright)** |
| **Toronto PL / Save Ontario Shipwrecks / UDM / MPL / UW–La Crosse** | — | Toronto PL **403**; SOS **502**; UDM Dowling, MPL GLMC y UW–La Crosse sin dataset narrativo `CC BY`/`CC0`/`OGL`/`PD` | **Excluidas** |
| **Estados costeros EE. UU.** (CA SLC, FL Museums in the Sea, TX THC, VA DHR, FL BAR, MA BUAR) | `https://www.slc.ca.gov/shipwrecks/` | CSLC `Copyright © State of California`; FL `©2026`; TX `© 2026`; VA `© All Rights Reserved`; FL BAR / MA BUAR **403** | **Excluidas** |
| **`alaskashipwreck.com` (espejo privado)** | — | **HTTP 403**; sitio privado | **Excluida** |
| **México (`datos.gob.mx`)** | `https://api.datos.gob.mx/` | **HTTP 502 / 404** en endpoints CKAN públicos | **No disponible** |
| **`wrecksite.eu`, `GMWD`, `uboat.net`** | *No accedidas* | Prohibidas por mandato y protocolo (`FORBIDDEN_HOST_RE`) | **Prohibidas** |

*(El registro completo estructurado de las 27 entradas excluidas figura en `data/raw/extra_na/EXCLUDED_SOURCES.json`.)*

---

## 6. Inventario de Artefactos, Hashes SHA-256 y Reproducibilidad

### 6.1. Integridad y presupuesto de disco (`data/raw/extra_na/`)
- **Manifiesto (`MANIFEST.json` / `SHA256SUMS.txt`):** **`661` archivos**, `62.360.191` B (`59,471 MiB`), generados el `2026-12-15T05:39:59Z`.
- **Verificación `shasum -a 256 -c SHA256SUMS.txt`:** **`661/661` OK** (`exit=0`, `0` faltantes, `0` discrepancias).
- **Recibos laterales (`.meta.json`):** **`328/328` OK** (URL, URL final, código HTTP, fecha UTC, bytes, SHA-256, `license_id`, `license_url`).
- **Aislamiento de licencias:** **`0` directorios mixtos** (`ca_crhp_ogl`: `["OGL-Canada"]`; las otras 5 carpetas: `["PD-US"]`).
- **Tamaño total del directorio** (incluidos `parsed_*.jsonl` y `VERIFICATION_SUMMARY.json`): **`66.932.448` B (`63,832 MiB`, `6,234 %` del tope de `1 GiB`)**; `66M` en `du -sh`.

| Subcarpeta | Licencia | Archivos brutos | Recibos `.meta.json` | Derivados / logs | `du -sh` |
|---|---|---:|---:|---:|---:|
| `boem_alaska_pd/` | `PD-US` | 5 | 5 | 2 | 10M |
| `boem_vam_pd/` | `PD-US` | 6 | 6 | 1 | 484K |
| `noaa_onms_pd/` | `PD-US` | 274 | 274 | 2 | 11M |
| `nps_shipwrecks_pd/` | `PD-US` | 23 | 23 | 2 | 1.2M |
| `ca_crhp_ogl/` | `OGL-Canada` | 3 | 3 | 0 | 6.9M |
| `nhhc_danfs_gpo_pd/` | `PD-US` | 17 | 17 | 0 | 36M |
| **Total subcarpetas** *(+ 5 índices raíz)* | — | **328** | **328** | **7** | **66M** |

### 6.2. Hashes SHA-256 de archivos principales

| Archivo relativo a `data/raw/extra_na/` | Bytes | SHA-256 |
|---|---:|---|
| `boem_alaska_pd/2011_Shipwreck.pdf` | 6.737.297 | `38e4df55e5fc31b940b53d84e918030048063326ce3d930241f492168257b157` |
| `boem_alaska_pd/Shipwreck_Sources.pdf` | 48.951 | `92f5b6ffd555c25d00512d08dd31d194faf36fe1690f1c5bfb1f592d389ab672` |
| `boem_alaska_pd/license_landing_page.html` | 57.912 | `2403ecda76ff002f2d78eefc755916d1bdcb0fcc9591f261c915f6628b4d1571` |
| `ca_crhp_ogl/rclp-crhp-2026-12-12-donnees-federales-federal-data.xlsx` | 7.210.591 | `7f3f87ef0c3bb074dd87bdd425d62adf2e4f4632ef83e2cc9d3917466dbb6575` |
| `ca_crhp_ogl/license_open_canada_package.json` | 8.754 | `624601bcfaa29920004cfa1c7ed5ac42346e24ba8846424255b2caeb5458d8d7` |
| `noaa_onms_pd/agol/gfnms_tour_features.json` | 11.650 | `91293d274c56d97c4bae686f2971b924f19f0ccf82f9ddb298a27a3ddd00b996` |
| `noaa_onms_pd/agol/ocnms_storymap_data.json` | 65.990 | `13b15377dc4e244b68941d358d7cb2dc594a2b399898a5eea255b8138946b26f` |
| `noaa_onms_pd/agol/fknms_storymap_data.json` | 32.612 | `fd8c688d777854957193f1c55d947fe98ec230a187fb6316a4e3293d1e1b907c` |
| `noaa_onms_pd/agol/gfnms_storymap_data.json` | 3.786 | `5fcfa9b3ebf758e86ac8feca3040e9ab5299e7629da6c81e95161659f1a8ec07` |
| `noaa_onms_pd/agol/excluded_tbnms_poi_ai_item_meta_only.json` | 2.337 | `74fe6dc97a4825d1b979384a85892acf90892ab9d5b00aa5b95d2876d1d79b18` |
| `noaa_onms_pd/indices/montereybay_losses.html` | 209.781 | `b0ff1007716196811412e87a197fdb67d8ce0fc4f19d622dc3a7bd11d6352cbe` |
| `noaa_onms_pd/cinms_shipwreck_final.pdf` *(solo ref.)* | 1.668.596 | `23c80d8258a1382bd91d7447f048e99f919e8d4dee3afc29ef92651252574f2a` |
| `nps_shipwrecks_pd/license_nps_disclaimer.htm` | 38.448 | `48594d63a85ea1b8ad6a4998acd3e3dc28d0a912a1b1dd896f8e3243d2a9c54e` |
| `nhhc_danfs_gpo_pd/volumes/dictionaryofamer01wash_djvu.txt` | 2.169.176 | `e346f5293c7e665369ba46f8974b1f83d2e0ce55c5c96f57c341f1d54f4c5f46` |
| `nhhc_danfs_gpo_pd/volumes/dictionaryofamer02wash_djvu.txt` | 4.090.351 | `a51d89fcb528b15555e954cfe436cd47b191bc0cee2284462c915fc9da2fd9bc` |
| `nhhc_danfs_gpo_pd/volumes/dictionaryofamer03wash_djvu.txt` | 5.474.337 | `c6372203034e3518d3f454d1819ee84e47f3ba08419a16dae52d6b9a53d93f76` |
| `nhhc_danfs_gpo_pd/volumes/dictionaryofamer04wash_djvu.txt` | 4.418.097 | `ae10d4f56489215d0528afa43009581eb533ac1bc4170ca1bd84d59fc2705c3e` |
| `nhhc_danfs_gpo_pd/volumes/dictionaryofamer05wash_djvu.txt` | 4.104.367 | `594aea8d891700de70a700e5264a32d98de5831e94109caf6bb7dfdde76bb8af` |
| `nhhc_danfs_gpo_pd/volumes/dictionaryofamer06wash_djvu.txt` | 5.811.291 | `43ef6ce51b653baee02755f40005df743f1793f62611906c227a0ebe3f1612d1` |
| `nhhc_danfs_gpo_pd/volumes/dictionaryofamer07wash_djvu.txt` | 5.440.140 | `300811c76ce55b6cc79648e31283be705481994467a6e04948ba1a6e305cec7a` |
| `nhhc_danfs_gpo_pd/volumes/dictionaryofamer08wash_djvu.txt` | 4.586.553 | `b7bdad4ec4360ddf15d232c37fe032361a2e8ba56209c70102017470ed23047f` |

### 6.3. Código reproducible (`pipeline/extra_na/`) y comandos
- `pipeline/extra_na/__init__.py` — paquete aislado.
- `pipeline/extra_na/common.py` — escrituras atómicas, SHA-256, guardia estricta de `1 GiB`, reintentos, bloqueo `FORBIDDEN_HOST_RE`, cribado `PROHIBITED_TEXT_RE`, detector `COORD_RE`, *soft-404* y recibos `.meta.json`.
- `pipeline/extra_na/acquire.py` — descarga en 6 carpetas aisladas con cribado HTML en memoria, evidencias primarias de licencia, `EXCLUDED_SOURCES.json`, `MANIFEST.json`, `SHA256SUMS.txt` y `ACQUIRE_REPORT.json`.
- `pipeline/extra_na/verify.py` — verificación offline de integridad/licencias/presupuesto, parseo de las 6 fuentes, cruce de solo lectura con `data/interim/observations.parquet` y emisión de `VERIFICATION_SUMMARY.json` + JSONL sin coordenadas (`boem_alaska_pd/parsed_clean_nocoords.jsonl`, `noaa_onms_pd/parsed_vessels_nocoords.jsonl`, `nps_shipwrecks_pd/parsed_vessels_nocoords.jsonl`).
- `pipeline/extra_na/run.py` — interfaz CLI:

```bash
# Adquisición completa + verificación (usa caché con comprobación SHA-256)
PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.extra_na.run

# Solo verificación offline (sin red)
PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.extra_na.run --verify-only

# Verificación criptográfica independiente
(cd data/raw/extra_na && shasum -a 256 -c SHA256SUMS.txt)
```

---

## 7. Límites Principales y Pasos Siguientes Recomendados (Para Revisión)

1. **Separación cartografiable vs. documental:** `boem_alaska_pd` no contiene coordenadas (`0` hits `COORD_RE`); no debe sumarse al denominador del catálogo cartografiado salvo cuando una fila se enlace con verificación a una entidad pública ya cartografiada (`21` coincidencias nominales iniciales por nombre y año). Además, conviene revisar/mantener aparte las `166` filas con URL de terceros no-`.gov`/`.mil` y las `63` con comillas, y clasificar mejor `other_or_ambiguous` (`702` NA `unique80`).
2. **Revisión de procedencia y clase en `noaa_onms_pd` y `nps_shipwrecks_pd`:**
   - En `floridakeys`, filtrar o etiquetar como arrecifes artificiales los hundimientos deliberados (*Duane*, *Eagle*, *Thunderbolt*) antes de sumarlos a naufragios históricos; *City of Washington* puede recuperarse desde `fknms_storymap` (o revisando la regla léxica sobre `cityofwashington.html`, donde `"wrecksite"` es sustantivo común).
   - En `ocnms_storymap`, partir los `65` bloques en los `16` buques individuales y comprobar solape nominal con BOEM/Core.
   - Mantener `cinms_shipwreck_final.pdf` fuera de ingesta `PD-US` automática (logo conjunto CSLC + cita de terceros).
   - En `nps_shipwrecks_pd`, excluir `bisc/alicia.htm` (`118` c., ficha técnica + dirección postal) de cualquier conteo de narrativas.
3. **Aislamiento de `ca_crhp_ogl`:** Mantener `OGL-Canada` (`ca-ogl-lgo`) en su propia capa/tabla de licencia con atribución explícita al Gobierno de Canadá, sin mezclarla con `PD-US`, y contar cada sitio una sola vez (EN/FR como variantes de idioma).
4. **DANFS (`nhhc_danfs_gpo_pd`):** No usar las `479` (`222` NA) filas del filtro regex sin construir antes un parser estructural que delimite exactamente cada entrada y excluya biografías de homónimos, referencias cruzadas (`see ...`), buques reflotados/vendidos y blancos deliberados, y revisar el criterio de licencia (`17 U.S.C. § 105` vs. `licenseurl=null` en IA) y **SMCA 2004**.
5. **Reaprovechamiento ya local:** Integrar las `36` fichas limpias de `NOAA RULET` ya presentes en `data/raw/gold_search/rulet_pdfs/` (y considerar el efecto de los sufijos de metadatos en `ca_ns_marine`: `446` textos libres puros vs. `787` con sufijos).
