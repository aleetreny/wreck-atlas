# Auditoría e Inventario de Fuentes Regionales (`SOURCES_REGIONAL`)

**Corte de auditoría inicial:** 15 de diciembre de 2026 UTC.
**Corte de verificación post-corrección:** 15 de diciembre de 2026 UTC (`pipeline.regional.run --normalize-only`).
**Objeto:** Verificación forense e inventario exhaustivo de las entregas regionales descargadas en `data/raw/regional/`, normalizadas en `data/interim/regional/records.parquet` y contrastadas con `data/interim/regional/summary.json`, `data/raw/regional/MANIFEST.json`, `data/raw/regional/EXCLUDED_SOURCES.json`, `pipeline/admission.py` y `data/interim/observations.parquet`.

> **Regla de rigor y seguridad:** No se certifica exhaustividad mundial. Una respuesta HTTP 200 nunca acredita permiso de redistribución abierta. Todas las licencias se verificaron independientemente contra evidencias primarias cacheadas en `data/raw/regional/` y consultas web/WFS/API/PDF en vivo (sin acceder jamás a `wrecksite.eu`, `GMWD` ni servicios con bloqueo de autenticación o anti-bot). **No se enumeran coordenadas** ni datos personales en este documento.

---

## 1. Resumen Ejecutivo y Verificación de Integridad (Post-Corrección)

| Métrica | Valor comprobado en `records.parquet` | Valor en `summary.json` | Coincidencia / Observación |
|---|---:|---:|---|
| Fichero principal | `data/interim/regional/records.parquet` | `data/interim/regional/records.parquet` | Verificado (`31` columnas exactas: `16` requeridas + `15` extendidas) |
| SHA-256 | `ff82f0a2fa997a058e9cf0604425dfbea27f6f82cb0a9313ef04c328151ab412` | Idéntico | **Exacto** |
| Tamaño del parquet | `5.231.998` bytes (`4,99` MiB) | `5.231.998` bytes | **Exacto** |
| Uso de disco regional | `311,06` MiB raw + `5,00` MiB interim (`0,3087` GiB) | `311,06` + `5,00` MiB (`0,3087` GiB) | Tope de presupuesto: `6,0` GiB (`+2,53` MiB en raw por nuevas evidencias legales primarias) |
| Filas totales / claves `(source, source_id)` duplicadas | **71.029** (`+24` recuperadas) / `0` duplicadas | `71.029` | **Exacto** (`+17` Escocia HMPA, `+4` Michigan, `+2` Estonia, `+1` Galicia) |
| Fuentes descargadas (`core_ok=True` total / parcial / `False`) | **25** (`17` totales / `1` parcial [`ie_nms_wiid`] / `7` `False`) | `25` (`17` / `8` en booleano estricto `all()`) | **Verificado:** Estonia promovida a `CC BY 4.0` (`core_ok=True`); `ie_nms_wiid` segregada fila a fila (`2.825 True` / `739 False`) |
| Filas `core_ok=True` / `core_ok=False` | **59.457** / **11.572** | `59.457` / `11.572` | **Exacto** |
| Filas con coordenadas / `core_ok` con coordenadas | **69.512** / **57.940** | `69.512` / `57.940` | `33.840` marcadas `coord_generalized=True` (`+270` MI no verificadas, `+17` HMPA, `+2` EE) |
| Filas con `name` / `year_sunk` / `depth_m` / `length_m` / `narrative` | `53.101` / `11.221` / `5.356` / `4.234` / `62.223` | Idénticos | Años espurios purgados en `SE`, `FI`, `ADRI`, `FR`, `NO RA`, `EE` y `WAM` (`1166`, `1207`, `1879<1903`) |
| Filas adicionales con `tonnage` / `flag` / `cargo` / `year_built` / `origin_port` / `destination_port` / `cause_loss` | `4.604` / `317` / `995` / `3.042` / `2.021` / `1.921` / `6.281` | Conservados | `flag` limpiado en `WAM` (`0`) y `HELCOM` (`150` códigos reales; sin `'teadmata'` ni tonelajes) |
| Campos oficiales estructurados (`official_deaths` / `official_city` / `official_owner` / `engine_hint`) | `628` / `2.729` / `482` / `3.903` | Conservados | Extraídos de `ca_ns_marine` y `au_wa_wam` |

### Simulación en seco frente a `pipeline/admission.py` (sin modificar código fuera de `regional/`)

Una prueba de solo lectura de `pipeline.admission.rows()` sobre el nuevo `records.parquet` finaliza con **0 errores** (`37.268` filas emitidas antes del filtro espacial final de `pipeline/normalize.py`):

1. **Tres espejos omitidos (`MIRRORS`, `33.363` filas):** `uk_scotland_hes` (`23.623`), `uk_wales_rcahmw` (`6.176`) e `ie_nms_wiid` (`3.564`, ahora con `739` filas marcadas `core_ok=False` por procedencia secundaria).
2. **Sustitución de `au_auchd` (`7.555` filas en parquet regional):** reemplazado por `pipeline/australia.py` (`7.157` `SHIPWRECK` verificados bajo `CC-BY-3.0-AU` con enlace `wreck?key=`).
3. **Efecto inmediato de las correcciones en las 12 fuentes activas de `POLICY`:**
   - `ADRI` (`adriatic_adrireef`): **`105` admitidas** y **`4` `non_vessel`** (las 4 aeronaves —B-17, dos B-24 y C-47— ahora tienen `ship_type="Aircraft"` y `raw_category="ADRIREEF_Aircraft"`, capturadas automáticamente por `NONSHIP`).
   - `WAM` (`au_wa_wam`): **`897` admitidas** y **`61` `non_wreck_or_refloated`** (incluye ahora la exclusión de `713.0` *Lady Joyous* por `raw_category="WAM-022:Secondary_Source_Wrecksite"`).
   - `FKNMS` (`carib_noaa_sanctuaries`): `11` emitidas (`9` `FKNMS_Shipwreck_Trail` + `2` `FKNMS_Shipwreck_Trail_Subsite`), con `license_url` primaria de NOAA AGOL y ámbito corregido `USA (Florida Keys — NOAA FKNMS)`.
   - `HELCOM`: `877` admitidas, ámbito corregido a `8 states, Germany withheld` y `150` banderas limpias.
4. **Corrección de capa externa (`external_*`):**
   - `external_fr_shom` (`4.787`) queda como la **única** fuente regional clasificada en `share_alike` (`CC BY-SA 4.0`).
   - `external_gl_michigan_dnr` (`334`, `+4` recuperadas) y `external_gl_wisconsin_dnr` (`76`) pasan correctamente a `rights_or_publication_review` (ya sin la falsa etiqueta `CC-BY-SA`).
   - `external_es_galicia_ideg` (`20`, `+1` recuperada) permanece prudentemente en `rights_or_publication_review` por el conflicto legal verificado con `abertos.xunta.gal` dataset `0541` (`CC BY-SA 4.0`).
   - **Nuevas candidatas elegibles para `admission.POLICY`:** **`ee_muinsuskaitse`** (`116` monumentos públicos cartografiados bajo **`CC BY 4.0`** verificado en WFS primario: `115` pecios + `1` estructura `Structure (shipwreck-built)`) y **`gl_lake_ontario`** (`44` puntos anónimos bajo **`CC BY 4.0`**).

---

## 2. Tabla Maestra de las 25 Fuentes Ingeridas en `records.parquet`

Todos los conteos han sido recalculados directamente sobre `data/interim/regional/records.parquet` (`SHA-256 ff82f0a2...`) y concuerdan al 100 % con `data/interim/regional/summary.json`.

| # | `source` | Jurisdicción real comprobada | Filas | Con coord. | Gen. | Nombre | Año | Prof. | Narr. | Licencia en parquet (`core_ok`) | Licencia verificada independientemente | Veredicto auditoría | Estado en `admission.py` (dry-run) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|
| 1 | `uk_scotland_hes` | UK (Escocia) | 23.623 | 23.623 | 18.855 | 22.332 | 2.497 | 0 | 23.623 | OGL v3.0 (`23.623/23.623`) | **OGL v3.0** (+ crédito OS obligatorio) | **CORREGIDO** (HMPA `ENT_REF`: 27/27) | `MIRROR` (`NRHE`) |
| 2 | `se_raa_fornsok` | Suecia (21 condados) | 8.416 | 8.416 | 97 | 0 | 0 | 0 | 8.416 | CC0 1.0 (`8.416/8.416`) | **CC0 1.0** (DCAT `catalog.raa.se/store/1/resource/12`) | **CORREGIDO** (`year_sunk=None`, sin códigos `raa_nummer` en `name`) | `RAA`: **8.139** adm. (`52` áreas, `225` bajas) |
| 3 | `au_auchd` | Australia / NZ / Oceanía | 7.555 | 7.555 | 0* | 7.514 | 0 | 0 | 0 | CC BY 3.0 Australia (`7.555/7.555`) | **CC BY 3.0 Australia** (`by/3.0/au/`) | **CORREGIDO** (licencia y URL `wreck?key=`; KMZ sin flags de localización, sustituido por `australia.py`) | Sustituido por `australia.py` (`AUCHD`: **7.157** adm.) |
| 4 | `uk_wales_rcahmw` | UK (Gales) | 6.176 | 6.163 | 4.817 | 6.174 | 0 | 0 | 6.175 | OGL v3.0 (`6.176/6.176`) | **OGL v3.0** (solo vector NMRW; NO medios Coflein) | `core_ok` válido para vector (espejo; 78 % documentales) | `MIRROR` (`NMRW`) |
| 5 | `ca_ns_marine` | Canadá (Nueva Escocia) | 4.940 | 4.217 | 4.940 | 4.940 | 4.937 | 0 | 4.888 | OGL - Nova Scotia (`4.940/4.940`) | **OGL – Nova Scotia** (`ns-oglns`, sin restricciones) | `core_ok` válido (con campos oficiales estructurados) | `NS`: **4.750** emitidas (`4.043` con pos. tras filtro `no_position`, `190` no pérdida total) |
| 6 | `fr_shom` | Francia (ZEE metro. y ultramar) | 4.787 | 4.787 | 0 | 2.197 | 0 | 3.133 | 3.872 | CC BY-SA 4.0 (`0/4.787`) | **CC BY-SA 4.0** (verbatim en `data.gouv.fr` y XML `.7z`) | **CORREGIDO** (`year_sunk=None`); `core_ok=False` correcto (satélite) | `external_fr_shom` (`share_alike`: 4.787) |
| 7 | `no_ra_kulturminner` | Noruega (Riksantikvaren) | 3.722 | 3.722 | 3.722 | 3.625 | 0 | 0 | 3.702 | NLOD 1.0 (`0/3.722`) | **NLOD 1.0** (compatible §9 con OGL 1.0 / ODC-BY / CC BY ≤3.0) | **CORREGIDO** (`year_sunk=None`, 1.340 fechas espurias purgadas) | `external_no_ra_kulturminner` (`rights_or_pub_review`: 3.722) |
| 8 | `ie_nms_wiid` | Irlanda (NMS WIID) | 3.564 | 3.564 | 0 | 1.740 | 1.950 | 0 | 3.564 | CC BY 4.0 (**`2.825/3.564`**) | **CC BY 4.0** (NMS), con **739** filas de procedencia secundaria (`632` `wrecksite.eu` + `107` solo `uboat.net`) | **CORREGIDO** (`739` filas marcadas `core_ok=False` y `WIID_Secondary_Provenance_*`; espejo) | `MIRROR` (`WIID`) |
| 9 | `jp_jcg_msil` | Japón (JCG MSIL ENC) | 1.870 | 1.870 | 77 | 0 | 0 | 0 | 1.870 | Japan Govt Std Terms v2.0 + Art. 25 (`0/1.870`) | **Japan Govt Std Terms v2.0 + Ley Act. Hidrográficas Art. 25** | `core_ok=False` **correcto** (autorización JCG para productos tipo carta) | `external_jp_jcg_msil` (`rights_or_pub_review`: 1.870) |
| 10 | `no_kartverket_vrak` | Noruega (Kartverket) | 1.471 | 1.471 | 18 | 50 | 0 | 906 | 1.471 | CC BY 4.0 (`1.471/1.471`) | **CC BY 4.0** (verificado en Geonorge API) | **CORREGIDO** (`representative_point()` en polígonos) | `KART`: **1.471** adm. |
| 11 | `au_wa_wam` | Australia (WA) | 958 | 958 | 0 | 957 | 826 | 39 | 927 | CC BY 4.0 (`958/958`) | **CC BY 4.0** (`WAM-022` Beta XML; `WAM-002` corroborado en web) | **CORREGIDO** (`flag=None`, 3 años imposibles purgados, `Sources:` purgado, `713.0` marcada `Secondary_Source_Wrecksite`, URLs saneadas) | `WAM`: **897** adm. (`61` excluidos) |
| 12 | `fi_museovirasto` | Finlandia | 945 | 945 | 0 | 945 | 0 | 0 | 945 | CC BY 4.0 (`945/945`) | **CC BY 4.0** (web Museovirasto + WFS sin restricciones) | **CORREGIDO** (`year_sunk=None`) | `FHA`: **945** adm. |
| 13 | `baltic_helcom` | Mar Báltico (**8 estados, sin Alemania**) | 877 | 877 | 0 | 741 | 396 | 423 | 645 | CC BY (`877/877`) | **CC-BY** (sin versión en Policy §5.2; cita obligatoria en ISO XML) | **CORREGIDO** (ámbito sin Alemania, oil limpio, `flag` purgado a `150` códigos válidos) | `HELCOM`: **877** adm. |
| 14 | `au_vic_vhd` | Australia (Victoria) | 781 | **0** | 781 | 781 | 0 | 0 | 781 | CC BY 4.0 (`781/781`) | **CC BY 4.0** (DataVic CKAN) | `core_ok` legalmente válido, **0 coord.** y URLs HTTP 404 | `VHD`: **0** con pos. (`781 no_position` en `normalize.py`) |
| 15 | `uk_ni_hed` | UK (Irlanda del Norte) | 474 | 474 | 91 | 237 | 228 | 336 | 474 | OGL v3.0 (`474/474`) | **OGL v3.0** (`data.gov.uk` CKAN) | `core_ok` válido (13 aeronaves excluidas, 10 `PMRA 1986` señalados) | `HED`: **447** adm. (`27 non_vessel`) |
| 16 | `gl_michigan_dnr` | Grandes Lagos (MI: 4 lagos) | 334 | 334 | 270 | 334 | 312 | 322 | 334 | Custom Public Record Terms + MUPC (`0/334`) | **Registro público MI (custom)** con cláusula indemnización + terceros MUPC (**NO CC-BY-SA**) | **CORREGIDO** (`F__OBJECTID` recupera 4 filas; `270` no verificadas marcadas `coord_generalized=True`; sin falsa etiqueta BY-SA; 4 lagos en `summary.json`) | `external_gl_michigan_dnr` (`rights_or_pub_review`: 334) |
| 17 | `ee_muinsuskaitse` | Estonia | 116 | 116 | 115 | 116 | 0 | 0 | 116 | **CC BY 4.0 (`116/116`)** | **CC BY 4.0** (verificado en WFS `GetCapabilities` primario + INSPIRE `noLimitations`) | **CORREGIDO Y ELEGIBLE** (evidencia primaria guardada; `115` pecios + `1` estructura `Structure (shipwreck-built)`; `109/116` a ≤500 m de pecios públicos) | Listo para añadir a `admission.POLICY` (`external_ee_muinsuskaitse`: 116) |
| 18 | `adriatic_adrireef` | Adriático (Italia, Aguas Int., Croacia) | 109 | 109 | 0 | 107 | 0 | 109 | 109 | CC BY 4.0 (`109/109`) | **CC BY 4.0** (Zenodo `10.5281/zenodo.24761809`) | **CORREGIDO** (`year_sunk=None`; **4 aeronaves** clasificadas `ship_type="Aircraft"` / `ADRIREEF_Aircraft`; 3 regiones en `summary.json`) | `ADRI`: **105** adm. (`4 non_vessel`) |
| 19 | `nl_zuidholland` | Países Bajos (Holanda Merid.) | 79 | 79 | 0 | 79 | 0 | 0 | 79 | Public Domain Mark 1.0 (`79/79`) | **Public Domain Mark 1.0** (`data.overheid.nl` + WFS abierto) | `core_ok` válido (3 fragmentos filtrados) | `ZUID`: **76** adm. (`3 fragment`) |
| 20 | `gl_wisconsin_dnr` | Grandes Lagos (WI: Lago Michigan) | 76 | 76 | 0 | 76 | 54 | 53 | 76 | WI DNR Legal Disclaimer + WHS (`0/76`) | **Sin licencia abierta explícita** (disclaimer DNR + crédito WHS; **NO CC-BY-SA**) | **CORREGIDO** (evidencias `dnr.wisconsin.gov/legal` y `MapServer` guardadas; sin falsa etiqueta BY-SA) | `external_gl_wisconsin_dnr` (`rights_or_pub_review`: 76) |
| 21 | `uk_england_he` | UK (Inglaterra — PWA 1973) | 57 | 57 | 57 | 57 | 0 | 0 | 57 | OGL v3.0 (`57/57`) | **OGL v3.0** (`data.gov.uk` + `copyrightText` capa; + crédito OS) | `core_ok` válido (centroides de zonas PWA 1973) | `NHLE`: **57** adm. |
| 22 | `gl_lake_ontario` | Grandes Lagos (Lago Ontario) | 44 | 44 | 0 | 44 | 0 | 0 | 44 | CC BY 4.0 (`44/44`) | **CC BY 4.0** (Borealis `doi:10.5683/SP3/Y2LHA1`) | `core_ok` legalmente válido (puntos anónimos s. XIX; decisión pendiente en `admission.POLICY`) | `external_gl_lake_ontario` (`rights_or_pub_review`: 44) |
| 23 | `carib_bermuda` | Bermudas (Atlántico NO) | 24 | 24 | 0 | 24 | 21 | 24 | 24 | Disclaimer sin licencia (`0/24`) | **Disclaimer Gobierno Bermudas** (*Historic Wrecks Act 2001*, sin CC/OGL/PD) | `core_ok=False` **correcto** | `external_carib_bermuda` (`rights_or_pub_review`: 24) |
| 24 | `es_galicia_ideg` | España (Galicia) | 20 | 20 | 0 | 20 | 0 | 0 | 20 | IDEG/PGCIX vs. Abertos 0541 conflict (`0/20`) | **CONFLICTO LEGAL VERIFICADO:** PGCIX §11.1 (`compatible CC-BY 4.0 INT`) vs. `abertos.xunta.gal` dataset `0541` RDF (**`CC BY-SA 4.0`**) + `MapServer/11` vacío | **CORREGIDO (`OBJECTID_1` recupera `Pecio de Punta Udra` → 20/20) · NO ELEGIBLE PARA CORE LIMPIO** (permanece `core_ok=False` con evidencias guardadas) | `external_es_galicia_ideg` (`rights_or_pub_review`: 20) |
| 25 | `carib_noaa_sanctuaries` | EE. UU. (Cayos de Florida) | 11 | 11 | 0 | 11 | 0 | 11 | 11 | Public Domain (`11/11`) | **Dominio Público (17 U.S.C. §105)** (AGOL NOAA FKNMS `bd358a25...`) | **CORREGIDO** (`license_url` primaria AGOL, región `USA (Florida Keys — NOAA FKNMS)`, `9` primarios + `2` `Subsite`) | `FKNMS`: **11** emitidas (`9` pecios distintos) |
| **Total** | **25 fuentes** | — | **71.029** | **69.512** | **33.840** | **53.101** | **11.221** | **5.356** | **62.223** | **`59.457 True` / `11.572 False`** | — | — | **0 errores en `admission.rows()`** |

*\*Nota AUCHD: en el KMZ regional `coord_generalized` queda en `False` porque el KML no incluye `manageStatusCode`; el pipeline principal sustituye `au_auchd` por `pipeline/australia.py` usando `mapSearch/results` (`1.245` localizados vs. `5.912` sin localizar).*

---

## 3. Verificación Detallada de Discrepancias, Correcciones Aplicadas y Evidencias Primarias

### 3.1. Licencias Primarias Verificadas y Decisiones de Elegibilidad (`Estonia`, `Galicia`, `MI`, `WI`, `WIID`, `AUCHD`, `FKNMS`)

1. **`ee_muinsuskaitse` — VERIFICADA `CC BY 4.0` Y ELEGIBLE PARA `allowlist` (`core_ok=True`, `116` registros):**
   - **Evidencias primarias guardadas en `data/raw/regional/ee_muinsuskaitse/`** (eliminando la página errónea de Ortofotos `license_maaamet.html`):
     - `license_wfs_muinsuskaitse_capabilities.xml` (`137.647` B, SHA-256 `f77b8a0aa07b08cf5d31dd7f6a1352ea6a7f778cdcfd402026931229eed6501d`) — `https://gsavalik.envir.ee/geoserver/muinsuskaitse/wfs?service=WFS&version=2.0.0&request=GetCapabilities`: declara `Fees: puudub`, `AccessConstraints: puudub` y en `Abstract` verbatim: *"Juhul kui kihi kohta pole eraldi tingimusi määratud, on siinolevad andmed avaldatud CC-BY 4.0 https://creativecommons.org/licenses/by/4.0/ litsentsi alusel viitega Regionaal- ja põllumajandusministeeriumile kui andmete allikale."* El bloque `<FeatureType>` de `muinsuskaitse:kpo_malestised` no establece ninguna restricción adicional.
     - `license_wfs_root_capabilities.xml` (`1.345.737` B, SHA-256 `e8c303dde99579b344a247e59eec2913cc55cb6baec37540d5e5f159ff2b17cd`) — `https://gsavalik.envir.ee/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities`: declaración bilingüe (EST + ENG) verbatim: *"If not specified otherwise for a specific layer all data is published under the CC-BY 4.0 https://creativecommons.org/licenses/by/4.0/ license..."*, `Fees: NONE`, `AccessConstraints: NONE`.
     - `license_geonetwork_muinas.xml` (`26.341` B, SHA-256 `f408b391307c9a8c6915ad29423cfafee76fc7643ed4f7497f1020a006f375b3`) — `https://metadata.geoportaal.ee/geonetwork/srv/api/records/0315d899-05e5-4635-bb2b-26f7fe6e03d1/formatters/xml` (*Eesti kultuurimälestiste register*, INSPIRE ISO 19139): confirma `otherConstraints: tingimusi ei rakendata` («no se aplican condiciones») y `LimitationsOnPublicAccess/noLimitations` («sin limitaciones de acceso público»).
   - **Comprobación de registros efectivamente públicos y cartografiados (`116` de `168` entidades WFS):**
     - Los `52` registros descartados corresponden a edificios/astilleros terrestres (`49` `Ehitismälestis`, `1` `Ajaloo- ja ehitismälestis`), un cementerio (`4246` `Laeva kalmistu`) y un antiguo puerto terrestre (`12645` `Muistne sadamakoht "Laevasild"`).
     - Los **`116` registros conservados** son monumentos nacionales oficialmente designados (`Kinnismälestis`) publicados en abierto sin restricciones en el Registro Nacional de Monumentos Culturales de Estonia:
       - `100` `KPO_LIIK_ARHEOLOOGIAMALESTIS:Shipwreck` (`Shipwreck (Protected Monument)`), incluyendo la recuperación del monumento `27871` (*`Laevavarakk nn Suure paadi augu laev`*, errata ortográfica oficial `varakk` por `vrakk`, situado a `5 m` de un pecio ya cartografiado en UKHO).
       - `14` `KPO_LIIK_ARHEOLOOGIAMALESTIS:Submarine` (`Submarine wreck`).
       - `1` `KPO_LIIK_MUINSUSKAITSEALA:Shipwreck` (`31111` *`Purjelaeva vrakk`*, polígono marino de `502 m²` en el estrecho de Väinameri).
       - `1` `KPO_LIIK_ARHEOLOOGIAMALESTIS:Wreck_Structure` (`30952` *`Laevavrakkidest rajatis`*, estructura construida con pecios, `287 m²`), etiquetada con `ship_type="Structure (shipwreck-built)"` para que `NONSHIP` (`^structure`) la excluya automáticamente como no-buque.
     - **Validación cartográfica:** **`109/116` (94,0 %)** caen a ≤500 m y **`111/116` (95,7 %)** a ≤2 km de pecios ya públicos cartografiados en `observations.parquet` (UKHO / HELCOM / FHA). Los 5 restantes son monumentos públicos marinos/fluviales oficialmente gazeteados (incluido el bergantín sueco *Carolus* de 1704, monumento `12867`, y 4 polígonos de veleros de `28–57 m` de envergadura en aguas de Saaremaa/Hiiumaa/Väinameri). Mediana de área de los 115 polígonos: `1.304 m²` (`p10 = 265 m²`, `p90 = 5.035 m²`), marcados con `coord_generalized=True` (`115` polígonos) y `False` (`1` punto `12867`). `year_sunk` fijado a `None`.

2. **`es_galicia_ideg` — CONFLICTO DE LICENCIA VERIFICADO: NO ELEGIBLE PARA `CC BY 4.0` LIMPIA (`core_ok=False`, `20` registros):**
   - **Clave corregida:** usar `clean_str(ID_IPAGA) or clean_str(OBJECTID_1) or clean_str(OBJECTID)` corrige el fallo de cadena en blanco (`ID_IPAGA = ' '`) y recupera `Pecio de Punta Udra` (Bueu, `OBJECTID_1 = 61327`) → **`20/20` registros completos** (todos con `PUBLICACIO` oficial en el DOG).
   - **Hallazgo legal crítico (evidencias primarias guardadas en `data/raw/regional/es_galicia_ideg/`):**
     - `license_aviso_legal.html` (`https://mapas.xunta.gal/aviso-legal`) y **`license_pgcix_2022_2025.pdf`** (`855.702` B, SHA-256 `48060966f02ca02e04525a864949281a26a8dd92288e46d83b63865fc89b4d51`, *Plan Galego de Cartografía e Información Xeográfica*, §11.1 pp. 62–63) establecen una licencia autonómica personalizada *"compatible con Creative Commons Attribution International 'CC-BY 4.0 INT'"* (permitiendo uso comercial y derivados citando `«Cartografía cedida por © [departamento ou organismo]. Xunta de Galicia»`), pero remitiendo expresamente a *"as condicións da licenza de uso particular de cada produto"*.
     - **SIN EMBARGO**, la ficha oficial del **propio portal de Datos Abiertos de la Xunta (`abertos.xunta.gal`)** para exactamente este servicio (**dataset `0541`: *Plan Básico Autonómico de Galicia. Afeccións do patrimonio cultural***, actualizado `15-12-2026`, apuntando a `PBA/Afeccions_PatrimonioCultural/MapServer/WMSServer`) declara explícitamente **`Creative Commons BY SA 4.0`** (share-alike):
       - **`license_abertos_0541.rdf`** (`5.009` B, SHA-256 `2045dd70f988d7ff336c1315c0dac215495d04e7f21ebac065f07f6e724efddd`): `<dct:license rdf:resource="https://creativecommons.org/licenses/by-sa/4.0/deed.gl"/>`.
       - **`license_abertos_0541.html`** (`185.105` B, SHA-256 `23b3b21f0c616e457dc4c28ba2545e773f4160b8d34d105d0e9f33d16a1d3cce`): `Licenza: Creative Commons BY SA 4.0`, `Fonte de datos: IET - Instituto de Estudos do Territorio`.
     - Además, **`license_layer11_metadata.xml`** (`362` B, SHA-256 `edf16a4ac8bbbdc7ea0d8fb31e691b39653ee7315e4ba35c8624ecb08e1e58c8`) y el JSON de `MapServer/11` presentan `copyrightText=""`, `<idCredit/>` y `<idAbs/>` vacíos (sin licencia a nivel de capa).
   - **Veredicto:** Debido al conflicto directo entre dos publicaciones primarias de la Xunta de Galicia —donde la ficha específica del conjunto de datos `0541` declara **CC BY-SA 4.0**— **NO puede incorporarse al núcleo `CC BY 4.0` no-copyleft**. Permanece en `core_ok=False` con etiqueta explícita de conflicto (`"Xunta de Galicia IDEG/PGCIX (compatible CC-BY 4.0 INT; abertos.xunta.gal 0541 Share-Alike 4.0 conflict)"`), enrutada a `rights_or_publication_review`.

3. **`gl_michigan_dnr` y `gl_wisconsin_dnr` — CORREGIDAS (eliminada la falsa etiqueta `CC-BY-SA`):**
   - Verificado en vivo en los catálogos DCAT completos (`8,18 MB` MI, `1,40 MB` WI): **0 menciones a `by-sa` y 0 a `creative commons`**.
   - **Michigan (`gl_michigan_dnr`):** reetiquetado a `"Michigan GIS Open Data Custom Public Record Terms (indemnification clause; third-party MUPC)"` con `license_url` apuntando al JSON primario cacheado (`ccd21f038f474d8c8bbb0dd7f158fbf2?f=json`). Permanece `core_ok=False` y ahora cae correctamente en `rights_or_publication_review` (no `share_alike`).
   - **Wisconsin (`gl_wisconsin_dnr`):** evidencias primarias guardadas en `data/raw/regional/gl_wisconsin_dnr/`: `license_wi_dnr_legal.html` (`115.286` B, SHA-256 `5a05b6ac0eddaccbfe8348a0413cf5c9ad517d6dba856300563c4a9fddd2efed`) y `license_mapserver_meta.json` (`4.078` B, SHA-256 `cdb51202974c9d008c6b55cf4ddca97d05a3bfb238f70dbbdd902777b27c77ce`). Reetiquetado a `"Wisconsin DNR Legal Disclaimer (no explicit open reuse license; WHS attribution)"` con `license_url="https://dnr.wisconsin.gov/legal"`. Permanece `core_ok=False` en `rights_or_publication_review`.

4. **`ie_nms_wiid` — CORREGIDA LA ELEGIBILIDAD SECUNDARIA FILA A FILA:**
   - El análisis completo de atributos de las `3.564` filas reveló **`739` filas** con procedencia secundaria propietaria en `Source_of_Co_ordinate`, `Record_Source` o `Description`: **`632`** citando `wrecksite.eu` (`601` en coordenada) y **`107` adicionales** citando únicamente `uboat.net` / `uboats.net` (`164` en total mencionan `uboat.net`; `0` mencionan `gmwd`). Otras `3` filas (`W11709`, `W11711`, `W11712`) solo mencionan en `Place_of_Loss` que el pecio *no* fue encontrado en `wrecksite.eu` (procedencia `UKHO2`) y se conservan como primarias.
   - `pipeline/regional/normalize.py` marca ahora esas **`739` filas como `core_ok=False`** (`640` `WIID_Secondary_Provenance_Coord` + `99` `WIID_Secondary_Provenance_Text`) y deja las **`2.825` filas primarias** como `core_ok=True` (`WIID_Located`).

5. **`au_auchd` — CORREGIDO:**
   - Licencia actualizada a **`CC BY 3.0 Australia`** (`https://creativecommons.org/licenses/by/3.0/au/`) y `source_url` corregido al patrón HTTP 200 verificado `https://auchd.dcceew.gov.au/public/wreck/wreck?key={id}` para `SHIPWRECK`. Sustituido en producción por `pipeline/australia.py`.

6. **`carib_noaa_sanctuaries` (`FKNMS`) — CORREGIDO:**
   - `license_url` reemplazada de la página divulgativa por la ficha primaria de metadatos NOAA AGOL `https://www.arcgis.com/sharing/rest/content/items/bd358a25df514ec69a87da5e16383ead?f=json` (cacheada en `license_fknms_item.json`, Dominio Público EE. UU. 17 U.S.C. §105).
   - `country_region` corregido a **`USA (Florida Keys — NOAA FKNMS)`**.
   - Los `11` puntos correspondientes a `9` pecios del trail quedan diferenciados en `raw_category`: **`9` `FKNMS_Shipwreck_Trail`** y **`2` `FKNMS_Shipwreck_Trail_Subsite`** (`Adelaide Baker (Cluster B)` y `Amesbury (Bow)`).

### 3.2. Correcciones de Claves, Cobertura, Campos y Calidad de Datos

1. **Recuperación de las `24` filas perdidas silenciosamente (`71.005 → 71.029`):**
   - **`uk_scotland_hes` (`HMPA_scotland.zip`):** clave corregida a `ENT_REF` (con fallback `DES_REF` y preservación de `DES_REF` en `status`/`narrative`) → **`27/27` HMPA** (`+17` entidades de *Scapa Flow* y *Out Skerries*; total Escocia `23.623`).
   - **`gl_michigan_dnr`:** clave corregida a `F__OBJECTID` (con fallback `OBJECTID`) → **`334/334` filas** (`+4` recuperadas: *Harriet A. Hart*, *Florida*, *Kelly's Dock Ruins - Detour*, *Mystery Barge - Detour Preserve*). Además, las **`270` filas no verificadas** (`257 No`, `9 NA`, `4` nulas frente a `64 Yes`) pasan a `coord_generalized=True`, `coord_precision="Unverified (...)"` y `status="Unverified location"`.
   - **`es_galicia_ideg`:** fallback whitespace-safe a `OBJECTID_1` → **`20/20` filas** (`+1` recuperada: *Pecio de Punta Udra*, `61327`).
   - **`ee_muinsuskaitse`:** recuperación de `27871` (*Laevavarakk*, errata ortográfica) y `31111` (*Purjelaeva vrakk*) → **`116` filas** (`+2`).
   - *(Las diferencias de `1` fila en `se_raa_fornsok` [`L1937:7579` duplicado intercondal] y `ca_ns_marine` [CSV Socrata 4.939 vs. ArcGIS 4.940] son legítimas de origen.)*
2. **`baltic_helcom` (ámbito y banderas limpiados):**
   - `country_region` corregido de `"Baltic Sea (HELCOM — 9 states)"` a **`"Baltic Sea (HELCOM — 8 states, Germany withheld)"`** conforme al ISO XML oficial.
   - `flag` (`NATIONALIT`) purgado de `248` `'teadmata'` (estonio «desconocido») y `323` valores de tonelaje desplazados (`'499'`, `'686 brt'`, `'5995 dwt'`, etc.) → **`150` códigos de bandera verificados** (`RUS` 98, `GER` 24, `UK` 9, `NED` 4, `EST`/`GRE`/`FIN` 2 c/u, y 9 países con 1). Conservada la limpieza previa de oil en `narrative`/`status`.
3. **`adriatic_adrireef` (categorización completa de aeronaves):**
   - La inspección exhaustiva de los 109 registros detectó **4 aeronaves** (2 más de las 2 inicialmente reseñadas): *Boing B-17 Wreck* (`flying fortress bomber`), *Consolidated B-24 Liberator Wreck* (`flying fortress bomber`), *Consolidated B-24H/ J Liberator* (`American air force heavy bomber`) y *Douglas C-47 skytrain (Dakota) MM.61770* (`transport plane and navigation training, Italian air force`).
   - Todas quedan normalizadas con **`ship_type="Aircraft"`** y **`raw_category="ADRIREEF_Aircraft"`** (conservando la tipología original en `narrative`), permitiendo su exclusión automática como `non_vessel` vía `NONSHIP` (`105` pecios + `4` aeronaves).
4. **`au_wa_wam` (años imposibles y referencias espurias purgados):**
   - Conservados el `flag=None` y los campos oficiales (`official_city`, `official_owner`, `official_deaths`, `engine_hint`).
   - Purgados los **3 años imposibles/contradictorios** (`829 → 826`): `572.0` *Mildura* (`when_lost='1166'`, serial Excel Mac 1904 para 1907-03-11), `645.0` *Edith* (`when_lost='1207'`, serial Excel Mac 1904 para 1907-04-21) y `57.0` *Cock of the North* (`when_lost='1879/05/07'` contradictorio con `when_built='1903'` y motor de gasolina).
   - Eliminada la concatenación `Sources:` de `narrative` para evitar falsos positivos de extracción regex sobre títulos bibliográficos y evitar la filtración de `http://www.wrecksite.eu`; la fila **`713.0` (*Lady Joyous*)**, cuya única fuente citada es `http://www.wrecksite.eu`, queda marcada como **`raw_category="WAM-022:Secondary_Source_Wrecksite"`** (excluida automáticamente por `admission.py`).
   - Saneado `source_url` para resolver el enlace doble en `606.0` (*HMAS Sydney*) y sustituir URLs de terceros no oficiales (`tripod.com`, `ozatwar.com`, `images.slsa.sa.gov.au`) por la URL oficial de WA Museum.
   - *(Observación adicional para uso analítico: `522` filas de `WAM-022` poseen bounding boxes `latmax_dec != latmin_dec` con `position` mayoritariamente en blanco; se conserva `coord_generalized=False` para no alterar inesperadamente `admission.py`/`link.py`, dejándolo documentado.)*
5. **Eliminación integral de años espurios en texto libre (`year_sunk=None`):**
   - Conservada la corrección previa en `se_raa_fornsok`, `fi_museovirasto`, `adriatic_adrireef` y `fr_shom`, y extendida ahora a **`no_ra_kulturminner`** (`1.340 → 0` años falsos de inspección/hallazgo `1040..2026`) y **`ee_muinsuskaitse`** (`year_sunk=None`).
6. **`summary.json` multi-región y cobertura parcial (`country_region` / `country_regions`):**
   - Corregido el truncamiento `recs[0]["country_region"]`: ahora `summary.json` lista todas las regiones por frecuencia en `country_region` y desglosa `country_regions`:
     - `adriatic_adrireef`: `Italy (87) | International waters (13) | Croatia (9)`.
     - `gl_michigan_dnr`: `Lake Huron (154) | Lake Superior (97) | Lake Michigan (80) | Lake Portage (3)`.
   - Añadidos `core_ok_records`, `non_core_records` y `core_ok_partial` por fuente para reflejar con transparencia casos mixtos como `ie_nms_wiid` (`2.825/3.564`).

---

## 4. Inventario Completo por Jurisdicción Objetivo

A continuación se documentan **todas** las jurisdicciones del objetivo (tanto las ingeridas en `records.parquet` como las rastreadas y excluidas/bloqueadas o cubiertas por el catálogo principal), con sus fuentes, URLs verificadas, licencias precisas, conteos comprobados y limitaciones.

### 4.1. España

| Ámbito / Organismo | Fuente y URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **Galicia (Xunta / IDEG)** | `es_galicia_ideg` · [PBA Afeccions_PatrimonioCultural/MapServer/11](https://ideg.xunta.gal/servizos/rest/services/PBA/Afeccions_PatrimonioCultural/MapServer/11) · [Aviso Legal](https://mapas.xunta.gal/aviso-legal) · [Abertos 0541 RDF](https://abertos.xunta.gal/catalogo/territorio-vivienda-transporte/-/dataset/0541/plan-basico-autonomico-galicia-afeccions-patrimonio.rdf) | **Ingerido (`core_ok=False` — conflicto legal)** | **20** en parquet (**20/20** tras fix `OBJECTID_1`) | **Conflicto verificado:** PGCIX §11.1 (`compatible CC-BY 4.0 INT`) vs. ficha específica `abertos.xunta.gal` dataset `0541` (**`CC BY-SA 4.0`**) + `MapServer/11` vacío. | Pecios catalogados en Galicia con publicación oficial DOG (`20/20`, incluido `Pecio de Punta Udra` en Bueu). Sin año, profundidad ni eslora estructurados. **No elegible** para el núcleo limpio hasta resolver el conflicto share-alike de `0541`. |
| **España Nacional (Armada / IHM)** | [IDEIHM WMS `cartaENCp5`](https://ideihm.covam.es/wms/cartaENCp5?service=WMS&request=GetCapabilities) (y `cartaENCp2..p5`) | **Excluido (`WMS_ONLY_NO_VECTOR`)** | 0 | Servicio WMS público de visualización | Comprobado en vivo (HTTP 200 XML WMS 1.3.0): las capas `Wreck_P` y `Wreck_A` se publican únicamente como ráster WMS de visualización, sin WFS ni descarga vectorial abierta. |
| **España Nacional (Ministerio de Cultura / ARQUA / Armada)** | Plan Nacional de Protección del Patrimonio Cultural Subacuático (*CARTAsub*, ARQUA Cartagena) y Base de Datos de Naufragios de la Armada · [`datos.gob.es`](https://datos.gob.es/) | **Excluido (`NO_OPEN_COORDS`)** | 0 | Restringido institucionalmente anti-expolio | Verificación en vivo en `datos.gob.es`: **0 inventarios geoespaciales de pecios** (únicamente 1 dataset arqueométrico de cerámicas del galeón *San Diego* de 1600). Restricción conforme a la Convención UNESCO 2001. |
| **Andalucía (IAPH / CAS)** | [IAPH WFS Patrimonio (`wfs/patrimonio`)](https://www.iaph.es/ide/wfs/patrimonio?service=WFS&version=2.0.0&request=GetCapabilities) / SIPHA / SIGNauta | **Excluido (`NO_UNDERWATER_COORDS`)** | 0 subacuáticos (9.222 terrestres) | CC BY (WFS público `AccessConstraints: NONE`) | Comprobado en vivo (HTTP 200): el WFS público excluye intencionadamente las coordenadas subacuáticas del CAS (SIGNauta) para evitar saqueos. |
| **Baleares, C. Valenciana, Canarias, Cataluña, Murcia y resto de CCAA** | [IDEIB `GOIB_Patrimoni_IB`](https://ideib.caib.es/geoserveis/services/public/GOIB_Patrimoni_IB/MapServer/WFSServer), ICV, GRAFCAN, Transparència Catalunya | **Excluido (`UNAVAILABLE_OR_NO_WRECKS`)** | 0 | — | IDEIB devuelve **HTTP 499 (`Token Required`)**; ICV 502; GRAFCAN 404; sin capas vectoriales abiertas de coordenadas subacuáticas. *(Aguas españolas cubiertas parcialmente en el catálogo principal vía UKHO OGL, EMODnet Heritage y DARMC/OXREP.)* |

### 4.2. Australia y Oceanía (incluido Queensland y todos los estados/territorios)

| Ámbito / Organismo | Fuente y URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **Federal — Australia, NZ y Oceanía (DCCEEW)** | `au_auchd` · [Búsqueda AUCHD](https://auchd.dcceew.gov.au/public/wreck/search) · [Ficha válida `wreck?key=1`](https://auchd.dcceew.gov.au/public/wreck/wreck?key=1) · [KMZ Shipwreck](https://auchd.dcceew.gov.au/public/wreck/mapSearch/kml?mchType=SHIPWRECK) | **Ingerido (`core_ok=True`, reemplazado por `australia.py`)** | **7.555** en parquet (`7.157 SHIPWRECK`, `240 AIRCRAFT`, `158 OTHER`); **7.157** en `australia.py` | **CC BY 3.0 Australia** (`https://creativecommons.org/licenses/by/3.0/au/`) | Cobertura exacta de los `7.157 SHIPWRECK` (`australia.json`): **WA `1.710`**, **QLD `1.234`**, **NZ `1.012`** (solo 5 loc.), **TAS `994`**, **SA `752`**, **VIC `748`**, **NSW `491`**, **AUSTGOV `124`**, **NT `92`**. Total: `1.245` localizados (17,4 %) vs. `5.912` sin localizar (82,6 %). Licencia y URL `wreck?key=` ya alineados también en `records.parquet`. |
| **Queensland (DETSI / `data.qld.gov.au` / Spatial-GIS)** | [CKAN `data.qld.gov.au` (`q=wreck`)](https://www.data.qld.gov.au/api/3/action/package_search?q=wreck) · [QLD `CulturalHeritage/MapServer`](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Society/CulturalHeritage/MapServer?f=json) | **Excluido portal estatal (`BLOCKED_403_OR_AGGREGATE`); cubierto vía AUCHD** | 0 estatal directo (**1.234** pecios QLD en AUCHD) | CC BY 4.0 en CKAN SoE | `data.qld.gov.au` solo publica recuentos agregados SoE; `Society/CulturalHeritage/MapServer` devuelve **HTTP 499 (`Token Required`)**. Los **1.234** pecios QLD se cubren vía **AUCHD**. |
| **Australia Occidental (WA Museum / SLIP)** | `au_wa_wam` · [SLIP `MapServer/11` (`WAM-022`)](https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/People_and_Society/MapServer/11) · [`MapServer/0` (`WAM-002`)](https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/People_and_Society/MapServer/0) · [Metadato XML 11](https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/People_and_Society/MapServer/11/metadata) | **Ingerido (`core_ok=True`)** | **958** en parquet (**`897`** adm. en dry-run; `61` excluidos) | **CC BY 4.0** (en XML `WAM-022`; `WAM-002` corroborado en `data.wa.gov.au`) | Combina `WAM-022` (943 «Live Sync Beta») + 15 suplementarias `WAM-002`. **Corregido:** `flag=None`, 3 años imposibles purgados (`826` años válidos `1622..2018`), `Sources:` retirado de `narrative`, `713.0` (*Lady Joyous*, única fuente `wrecksite.eu`) marcada `WAM-022:Secondary_Source_Wrecksite` y URLs saneadas. |
| **Victoria (Heritage Council Victoria — VHD)** | `au_vic_vhd` · [API VHD `/v1/shipwrecks`](https://api.heritagecouncil.vic.gov.au/v1/shipwrecks) · [DataVic CKAN](https://discover.data.vic.gov.au/api/3/action/package_show?id=victorian-heritage-database-api) | **Ingerido (`core_ok=True`, `0` con posición)** | **781** en parquet (**0** con coordenadas) | **CC BY 4.0** (DataVic CKAN) | `/v1/shipwrecks` no devuelve coordenadas (`sw_location` textual) y las URLs `/ships/{id}` devuelven HTTP 404. Los 748 sitios VIC con coordenadas se cubren vía **AUCHD**. |
| **Australia Meridional (SA DEW)** | [`data.sa.gov.au` South Australian Shipwrecks Database](https://data.sa.gov.au/data/dataset/south-australian-shipwrecks-database) | **Excluido descarga directa (`BLOCKED_403_OR_AGGREGATE`); cubierto vía AUCHD** | 0 directo (**752** pecios SA en AUCHD) | CC BY (portal `data.sa.gov.au`) | Bloqueo HTTP 403 WAF; cubierto a nivel federal vía **AUCHD**. |
| **Nueva Gales del Sur (NSW), Tasmania (TAS) y Territorio del Norte (NT)** | Heritage NSW · LISTmap Tasmania · federal **AUCHD** | **Cubierto vía AUCHD** | **491 NSW**, **994 TAS**, **92 NT**, **124 AUSTGOV** en AUCHD | CC BY 3.0 Australia (vía AUCHD) | Consolidados en el registro federal AUCHD bajo la *Underwater Cultural Heritage Act 2018*. |

### 4.3. Nueva Zelanda

| Ámbito / Organismo | Fuente y URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **Australasia federal (AUCHD — subconjunto `NZ`)** | `au_auchd` / `pipeline/australia.py` · [AUCHD](https://auchd.dcceew.gov.au/public/wreck/search) | **Ingerido (vía AUCHD)** | **1.012** pecios `stateOrTerritory='NZ'` | **CC BY 3.0 Australia** | **1.007 (99,5 %)** constan sin localizar (`LCTNUNKN`/nulo) y solo **5** confirmados como localizados. Ya reflejado en `EXCLUDED_SOURCES.json`. |
| **LINZ Data Service (Hydro & Topo)** | [API metadatos capa 50633](https://data.linz.govt.nz/services/api/v1/layers/50633/) (11 capas) | **Excluido (`BLOCKED_API_KEY`)** | **412** entidades verificadas en vivo (11 capas) | **CC BY 4.0** (verificado en API metadatos) | Hydro `50633` (133), `50518` (126), `50763` (68), `50424` (9), polígonos `50764` (12) y `51790` (1); Topo `50379` (51), Auckland Is. `50971` (8), Kermadec `50923` (2), Chatham `50118` (1), Niue `52198` (1). Requiere clave API autenticada. |
| **NIWA (ArcGIS Online)** | [FeatureServer/400](https://services3.arcgis.com/fp1tibNcN9mbExhG/arcgis/rest/services/Wrecks/FeatureServer/400?f=json) | **Excluido (`EXCLUDED_LICENSE`)** | 0 | Sin licencia abierta (`"Need to protect individual addresses"`) | Mezcla datos comerciales/terceros (`Visitor Solutions`) y restringe ubicaciones individuales. |
| **Heritage New Zealand / NZAA ArchSite** | ArchSite | **Excluido (`RESTRICTED_AUTH`)** | 0 | Acceso registrado / suscripción NZAA | Sin descarga abierta masiva. |

### 4.4. Japón

| Ámbito / Organismo | Fuente y URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **Japan Coast Guard (JCG / JHOD — MSIL *Umi-Shiru*)** | `jp_jcg_msil` · [FeatureServer/20](https://www.msil.go.jp/arcgis/rest/services/Hosted/wreck/FeatureServer/20) · [FeatureServer/1](https://www.msil.go.jp/arcgis/rest/services/Hosted/wreck/FeatureServer/1) · [Derechos JCG](https://www1.kaiho.mlit.go.jp/copyright.html) | **Ingerido (`core_ok=False`)** | **1.870** (`1.793` puntos + `77` polígonos) | **Japan Govt Standard Terms v2.0 + reserva expresa Art. 25 Ley de Actividades Hidrográficas** | Exige permiso del Comandante de JCG para productos tipo carta náutica; permanece `core_ok=False` (`external_jp_jcg_msil`). 0 nombres, 0 años, 0 profundidades. |
| **Agency for Cultural Affairs (*Bunka-chō*) / ARIUA** | Patrimonio Cultural Subacuático (*Maizō Bunkazai*) | **Excluido (`NO_OPEN_CATALOG`)** | 0 | — | Sin catálogo nacional abierto descargable con coordenadas. |

### 4.5. Sudáfrica

| Ámbito / Organismo | Fuente y URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **SAHRA (SAHRIS) y SANHO** | [`https://sahris.sahra.org.za/sites`](https://sahris.sahra.org.za/sites) | **Excluido (`UNAVAILABLE_TIMEOUT`)** | 0 | *National Heritage Resources Act* (Act 25 of 1999) | Timeout persistente en `sahris.sahra.org.za`; SANHO sin descarga vectorial abierta; OpenAFRICA devuelve 0 datasets de naufragios. |

### 4.6. Grandes Lagos (Estados Unidos y Canadá)

| Ámbito / Organismo | Fuente y URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **Lago Ontario (Conolly & Robertson 2025 · Trent Univ.)** | `gl_lake_ontario` · [Borealis `doi:10.5683/SP3/Y2LHA1`](https://borealisdata.ca/api/datasets/:persistentId/?persistentId=doi:10.5683/SP3/Y2LHA1) | **Ingerido (`core_ok=True`; pendiente decisión en `admission.POLICY`)** | **44** | **CC BY 4.0** (verificado en API Borealis) | 44 puntos verificados de pecios anónimos del s. XIX en el Lago Ontario (`Lake Ontario Shipwreck #1..#44`). Legalmente elegible para `POLICY` si se aceptan puntos anónimos. |
| **Michigan (MI DNR / MUPC)** | `gl_michigan_dnr` · [FeatureServer/0](https://services3.arcgis.com/Jdnp1TjADvSDxMAX/arcgis/rest/services/MUPC_Shipwreck_Locations_2020_view/FeatureServer/0) · [Item AGOL](https://www.arcgis.com/sharing/rest/content/items/ccd21f038f474d8c8bbb0dd7f158fbf2?f=json) | **Ingerido (`core_ok=False`)** | **334** (**334/334** tras fix `F__OBJECTID`) | **Custom Public Record Terms MI** (cláusula de indemnización + terceros MUPC; **NO CC-BY-SA**) | **4 lagos** ahora reflejados en `summary.json`: Hurón (154), Superior (97), Michigan (80) y Portage (3). `270` no verificados marcados `coord_generalized=True` (`64` `Verified=Yes`). Clasificado ahora como `rights_or_publication_review`. |
| **Wisconsin (WI DNR / Wisconsin Historical Society)** | `gl_wisconsin_dnr` · [MapServer/2](https://dnrmaps.wi.gov/arcgis/rest/services/PR_TRAILS/PR_LAKE_MICHIGAN_STATE_WATER_TRAIL_Ext/MapServer/2) · [Aviso Legal WI DNR](https://dnr.wisconsin.gov/legal) | **Ingerido (`core_ok=False`)** | **76** | **Sin licencia abierta explícita** (disclaimer DNR + crédito WHS; **NO CC-BY-SA**) | Evidencias cacheadas (`license_wi_dnr_legal.html` y `license_mapserver_meta.json`). Clasificado ahora como `rights_or_publication_review`. |
| **Federal EE. UU. (NOAA Thunder Bay NMS, AWOIS/ENC)** | Catálogo principal (`AWOIS`, `ENC`) | **Cubierto en catálogo principal** | En `ENC` / `AWOIS` | **Dominio Público (17 U.S.C. §105)** | Columna vertebral abierta de Dominio Público en aguas estadounidenses de los Grandes Lagos. |
| **Ontario (Canadá) y OH/NY/PA/MN** | [`open.canada.ca`](https://open.canada.ca/data/api/3/action/package_search?q=shipwreck) / SHPOs | **Excluido (`NO_OPEN_NATIONAL_CATALOG`)** | 0 regional adicional | *Ontario Heritage Act* / NHPA §304 | Sin descarga abierta masiva de ubicaciones arqueológicas. |

### 4.7. Caribe y Atlántico Noroccidental

| Ámbito / Organismo | Fuente y URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **EE. UU. — Cayos de Florida (NOAA ONMS)** | `carib_noaa_sanctuaries` · [FeatureServer/4 (`ShipwreckTrail_FKNMS`)](https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/ShipwreckTrail_FKNMS/FeatureServer/4) · [Item AGOL](https://www.arcgis.com/sharing/rest/content/items/bd358a25df514ec69a87da5e16383ead?f=json) | **Ingerido (`core_ok=True`)** | **11** puntos (`9` `FKNMS_Shipwreck_Trail` + `2` `FKNMS_Shipwreck_Trail_Subsite`) | **Dominio Público (17 U.S.C. §105)** (`license_url` corregida al ítem NOAA AGOL) | **Corregido:** `country_region="USA (Florida Keys — NOAA FKNMS)"` y diferenciados los 2 sub-puntos (*Adelaide Baker (Cluster B)* y *Amesbury (Bow)*). |
| **Bermudas (Dept. of Environment & Natural Resources)** | `carib_bermuda` · [FeatureServer/0](https://services5.arcgis.com/YFNj7IqppWGZsn5o/arcgis/rest/services/Historic_Wrecks_Open_2024/FeatureServer/0) · [Item AGOL](https://www.arcgis.com/sharing/rest/content/items/3dd9ab265da1436ca4021d6ed7c10243?f=json) | **Ingerido (`core_ok=False`)** | **24** | **Sin licencia abierta explícita** (*Historic Wrecks Act 2001*) | Solo los 24 pecios *open* de la revisión octubre 2024; `core_ok=False` correcto. |
| **Puerto Rico, Islas Vírgenes EE. UU., Antillas FR/NL y Caribe insular independiente** | NOAA `ENC`/`AWOIS`, `fr_shom`, `MASS` | **Cubierto en principal / satélite o sin catálogo abierto (`NO_OPEN_GOV_VECTOR`)** | 0 regional adicional | PD-US / CC BY-SA 4.0 (satélites) | Sin catálogos gubernamentales abiertos (CC BY/CC0/OGL/PD) verificados en el Caribe insular independiente. |

### 4.8. Naval WWI / WWII, Pecios Militares y Pecios Potencialmente Contaminantes (PPW)

Ya incorporado en `data/raw/regional/EXCLUDED_SOURCES.json` y `pipeline/regional/acquire.py`:

| Organismo / Recurso | Ámbito y URL / Referencia | Estado | Volumen de referencia | Marco legal / Licencia | Limitaciones críticas |
|---|---|---|---|---|---|
| **US Navy — NHHC** | Buques y aeronaves militares de EE. UU. · [`history.navy.mil`](https://www.history.navy.mil) | **Excluido (`RESTRICTED_STATUTORY_OR_NO_OPEN_GEODATASET`)** | ~1.700–2.500+ buques y >14.000 aeronaves | ***Sunken Military Craft Act* (SMCA, 2004, §1406(j))** | Retención estatutaria de coordenadas exactas; sin descarga bulk abierta. |
| **UK MOD / PMRA 1986 & 3H Consulting** | Tumbas de guerra militares británicas (`PMRA 1986`) · [3H PDF](https://www.3hconsulting.com/rnshipwrecks.html) | **Restringido por ley** | 115 buques PDF (sin coord.); 10 sitios `PMRA 1986` en `uk_ni_hed` | ***Protection of Military Remains Act 1986*** | Los pecios navales ya cartografiados públicamente entran exclusivamente vía **UKHO OGL** y `uk_scotland_hes` (*Scapa Flow*, 27 HMPA completas). |
| **SPREP PACPOL & Project Tangaroa (PPW)** | WWII Pacífico y PPWs globales (Michel 2005; Monfils 2006) | **Excluido (`RESTRICTED_STATUTORY_OR_NO_OPEN_GEODATASET`)** | ~3.855 WWII Pacífico / ~8.569 PPWs globales | Informes agregados no liberados como geodataset abierto | El proyecto deriva un proxy abierto reproducible desde `GlobalWrecks`. |
| **`uboat.net`** | Submarinos alemanes WWI/WWII y bajas Aliadas | **Excluido (`EXCLUDED_POLICY`)** | ~1.100 U-boats | **Propietario / copyright**, prohibido scraping | **Higiene aplicada:** las `164` filas de `ie_nms_wiid` que citan `uboat.net` (`107` exclusivas + `57` solapadas con `wrecksite.eu`) quedan marcadas `core_ok=False` en `records.parquet`. |

### 4.9. Países Nórdicos y Mar Báltico

| Jurisdicción / Fuente | URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **Suecia — RAÄ Fornsök** (`se_raa_fornsok`) | [Índice 21 condados `.gpkg`](https://pub.raa.se/nedladdning/datauttag/lamningar_v1/lan/) · [DCAT](https://admin.dataportal.se/store/search) | **Ingerido (`core_ok=True`)** | **8.416** → **8.139** adm. | **CC0 1.0** | `year_sunk=None` y códigos `raa_nummer` purgados de `name`. |
| **Noruega — Kartverket** (`no_kartverket_vrak`) | [Geonorge `a5821b74...`](https://kartkatalog.geonorge.no/metadata/vrak-og-hefter-i-sjoekart/a5821b74-096d-4923-aa3c-387cfa0e6218) | **Ingerido (`core_ok=True`)** | **1.471** → **1.471** adm. | **CC BY 4.0** | Polígonos normalizados con `representative_point()`. |
| **Noruega — Riksantikvaren** (`no_ra_kulturminner`) | [Geonorge `c72906a0...`](https://kartkatalog.geonorge.no/api/getdata/c72906a0-2bc2-41d7-bea2-c92d368e3c49) · [NLOD 1.0](https://data.norge.no/nlod/en/1.0) | **Ingerido (`core_ok=False`)** | **3.722** (`2.016` lok + `1.706` enk) | **NLOD 1.0** | **Corregido:** `year_sunk=None` (1.340 fechas espurias purgadas); conserva `vernetype` (`196 FJE`). |
| **Finlandia — Museovirasto** (`fi_museovirasto`) | [WFS `geoserver.museovirasto.fi`](https://geoserver.museovirasto.fi/geoserver/ows?service=WFS&version=2.0.0&request=GetCapabilities) | **Ingerido (`core_ok=True`)** | **945** → **945** adm. | **CC BY 4.0** | `year_sunk=None` (88 fechas espurias purgadas). |
| **Estonia — Muinsuskaitseamet** (`ee_muinsuskaitse`) | [WFS `muinsuskaitse`](https://gsavalik.envir.ee/geoserver/muinsuskaitse/wfs?service=WFS&version=2.0.0&request=GetCapabilities) · [INSPIRE GeoNetwork `0315d899...`](https://metadata.geoportaal.ee/geonetwork/srv/api/records/0315d899-05e5-4635-bb2b-26f7fe6e03d1/formatters/xml) | **Ingerido (`core_ok=True` — PROMOVIDA Y ELEGIBLE)** | **116** (`115` pecios + `1` estructura `Structure (shipwreck-built)`) | **CC BY 4.0** (`https://creativecommons.org/licenses/by/4.0/`, verificado en WFS primario + INSPIRE `noLimitations`) | **109/116** a ≤500 m (`111/116` a ≤2 km) de pecios públicos cartografiados; `115` polígonos (`coord_generalized=True`) + `1` punto (`12867`). Lista para añadir a `admission.POLICY`. |
| **Dinamarca — Slots- og Kulturstyrelsen** | [`kulturarv.dk/ffgeoserver/public/wfs`](https://www.kulturarv.dk/ffgeoserver/public/wfs) | **Excluido (`UNAVAILABLE_TIMEOUT`)** | 0 directo (parcial en HELCOM) | — | Timeout en `kulturarv.dk` y `wfs2-miljoegis.mim.dk`; `dataforsyningen.dk` 401. |
| **Mar Báltico multilateral — HELCOM** (`baltic_helcom`) | [ArcGIS `MADS/Pressures/MapServer/219`](https://maps.helcom.fi/arcgis/rest/services/MADS/Pressures/MapServer/219) · [ISO XML](https://metadata.helcom.fi/geonetwork/srv/api/records/f3cfc0d8-d28b-4c5d-b9eb-f456d294e720) | **Ingerido (`core_ok=True`)** | **877** → **877** adm. | **CC BY** (sin versión en Policy §5.2) | **Corregido:** `country_region` indica explícitamente **`8 states, Germany withheld`**; `flag` limpiado a **`150`** códigos válidos (sin `'teadmata'` ni tonelajes). |

### 4.10. Islas Británicas e Irlanda

| Jurisdicción / Fuente | URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **UK Escocia — HES (Canmore + HMPA)** (`uk_scotland_hes`) | [`Canmore_Points.zip`](https://inspire.hes.scot/AtomService/DATA/Canmore_Points.zip) · [`HMPA_scotland.zip`](https://inspire.hes.scot/AtomService/DATA/HMPA_scotland.zip) | **Ingerido (`core_ok=True`; `MIRROR`)** | **23.623** (`23.596` Canmore + **`27/27` HMPA**) | **OGL v3.0** (+ crédito OS) | **Corregido:** `ENT_REF` recupera las 17 sub-entidades HMPA de *Scapa Flow* y *Out Skerries*. |
| **UK Gales — RCAHMW (NMRW)** (`uk_wales_rcahmw`) | [FeatureServer/0](https://services7.arcgis.com/YFaBqL5jL3y8fq7s/arcgis/rest/services/NMRW/FeatureServer/0) | **Ingerido (`core_ok=True`; `MIRROR`)** | **6.176** (`6.163` con coord.) | **OGL v3.0** (solo vector NMRW) | Espejo de `NMRW`; 78 % documentales. |
| **UK Inglaterra — Historic England (NHLE)** (`uk_england_he`) | [FeatureServer/9](https://services-eu1.arcgis.com/ZOdPfBS3aqqDYPUQ/arcgis/rest/services/National_Heritage_List_for_England_NHLE_v02_VIEW/FeatureServer/9) | **Ingerido (`core_ok=True`)** | **57** → **57** adm. (`NHLE`) | **OGL v3.0** (+ crédito OS) | 57 sitios PWA 1973 (`coord_generalized=True`). |
| **UK Irlanda del Norte — DfC HED** (`uk_ni_hed`) | [FeatureServer/5](https://services2.arcgis.com/BdBkthNLO9mzGAMO/arcgis/rest/services/Historic_Environment_Division_GIS_Data/FeatureServer/5) y [`/12`](https://services2.arcgis.com/BdBkthNLO9mzGAMO/arcgis/rest/services/Historic_Environment_Division_GIS_Data/FeatureServer/12) | **Ingerido (`core_ok=True`)** | **474** (`461` pecios + `13` aeronaves) → **447** adm. (`HED`) | **OGL v3.0** | Incluye 10 `PMRA 1986`, 3 `HMAOO 1995`, 1 `PWA 1973`. |
| **Irlanda — NMS WIID** (`ie_nms_wiid`) | [FeatureServer/3](https://services3.arcgis.com/ArIWe98F0BECP9pn/arcgis/rest/services/Wrecks/FeatureServer/3) | **Ingerido (`2.825 True` / `739 False`; `MIRROR`)** | **3.564** (`2.825` primarios + `640` `Coord` + `99` `Text`) | **CC BY 4.0** (NMS) con `739` filas de procedencia secundaria excluidas de `core_ok` | **Corregido:** segregación completa de citas de `wrecksite.eu` (`632`) y `uboat.net` (`107` adicionales). |

### 4.11. Europa Occidental, Central y Mediterráneo

| Jurisdicción / Fuente | URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **Francia — SHOM** (`fr_shom`) | [`EPAVES_PACK.7z`](https://services.data.shom.fr/INSPIRE/telechargement/prepackageGroup/EPAVES-PACK_DL/prepackage/EPAVES_PACK/file/EPAVES_PACK.7z) · [`data.gouv.fr`](https://www.data.gouv.fr/api/1/datasets/epaves-et-obstructions-repertoriees-par-le-shom/) | **Ingerido (`core_ok=False`)** | **4.787** | **CC BY-SA 4.0** | `year_sunk=None`. Aislado correctamente como satélite `share_alike`. |
| **Francia — DRASSM / Patriarche** | [`atlas.patrimoines.culture.fr`](https://atlas.patrimoines.culture.fr/atlas/trunk/) | **Excluido (`UNAVAILABLE_RESTRICTED`)** | 0 | *Code du patrimoine L.532* | HTTP 502; sin descarga abierta de coordenadas arqueológicas. |
| **Países Bajos — Zuid-Holland** (`nl_zuidholland`) | [WFS `geodata.zuid-holland.nl`](https://geodata.zuid-holland.nl/geoserver/cultuur/wfs?service=WFS&version=2.0.0&request=GetCapabilities) | **Ingerido (`core_ok=True`)** | **79** → **76** adm. (`ZUID`) | **Public Domain Mark 1.0** | `76 SCHIP` + `3` fragmentos excluidos. |
| **Bélgica y Flandes (VLIZ / Onroerend Erfgoed)** | [VLIZ WFS](https://geo.vliz.be/geoserver/wfs?service=WFS&version=2.0.0&request=GetCapabilities) · [OE WFS](https://geo.onroerenderfgoed.be/geoserver/vioe_geoportaal/wfs?service=WFS&version=2.0.0&request=GetCapabilities) | **Excluido (`EXCLUDED_LICENSE` / `EXCLUDED_ACCESS`)** | 0 | Sin licencia abierta / `"Niet voor publieke doeleinden"` | Exclusión confirmada. |
| **Alemania (BSH DUWHAS)** | [`gdi.bsh.de` DUWHAS WFS](https://gdi.bsh.de/en/mapservice/Underwater-Obstructions-CONTIS-Symbolisation-WFS) | **Excluido (`BLOCKED_AUTH`)** | 0 | Restringido por cuenta (`de.conterra.security`) | Además, Alemania retuvo sus aguas del conjunto HELCOM. |
| **Mar Adriático — ADRIREEF** (`adriatic_adrireef`) | [Zenodo `10.5281/zenodo.24761809`](https://zenodo.org/api/records/24761809) | **Ingerido (`core_ok=True`)** | **109** (`87` IT, `13` Int., `9` HR) → **`105`** adm. (`4 non_vessel`) | **CC BY 4.0** | **Corregido:** `year_sunk=None`, `4` aeronaves reclasificadas a `ship_type="Aircraft"` / `ADRIREEF_Aircraft` y las 3 regiones listadas en `summary.json`. |

### 4.12. Canadá (Atlántico, Pacífico y Federal)

| Jurisdicción / Fuente | URL verificada | Estado | Conteo comprobado | Licencia verificada | Cobertura y limitaciones |
|---|---|---|---:|---|---|
| **Nueva Escocia — Maritime Museum of the Atlantic** (`ca_ns_marine`) | [ArcGIS `CUL_NS_Shipwrecks_WM84_PROD/FeatureServer/0`](https://services7.arcgis.com/guiEgv5T1fmjU8SW/arcgis/rest/services/CUL_NS_Shipwrecks_WM84_PROD/FeatureServer/0) · [Open Canada CKAN](https://open.canada.ca/data/api/3/action/package_show?id=ed58bd7e-fdd1-66b0-8c75-f7296af091b1) | **Ingerido (`core_ok=True`)** | **4.940** (`4.217` con coord.) → **4.043** adm. con pos. (`190` no pérdida total) | **Open Government Licence - Nova Scotia** | Conserva campos oficiales estructurados (`official_deaths`, `official_city`, `engine_hint`, `year_built`, puertos, causas). |
| **Columbia Británica (BC)** | [BC `MapServer/8`](https://maps.gov.bc.ca/arcgis/rest/services/whse/bcgw_pub_whse_environmental_monitoring/MapServer/8?f=json) | **Excluido (`EXCLUDED_LICENSE`)** | 0 | **`Access Only`** | Prohíbe copia y redistribución abierta. |
| **Canadá Federal (`open.canada.ca`)** | [Open Canada CKAN (`q=shipwreck`)](https://open.canada.ca/data/api/3/action/package_search?q=shipwreck) | **Excluido (`NO_OPEN_NATIONAL_CATALOG`)** | 0 federal adicional | — | Sin catálogo federal equivalente a NOAA ENC/UKHO. |

---

## 5. Estado de Acciones Correctivas y Contrato para `pipeline/admission.py`

### 5.1. Matriz de Cierre de Incidencias en `pipeline/regional/`

| Incidencia original | Estado | Verificación post-ejecución |
|---|---|---|
| Años espurios `FI`, `SE`, `ADRI`, `FR`, `NO RA` y `EE` | **RESUELTO** | `year_sunk = 0` en las 6 fuentes (`no_ra_kulturminner` bajó `1.340 → 0`) |
| Bandera `WAM` (`country_bu`) + campos oficiales `NS`/`WAM` | **RESUELTO (conservado)** | `WAM flag = 0`; columnas `official_deaths`, `official_city`, `official_owner`, `engine_hint` intactas |
| Licencia y URL `AUCHD` | **RESUELTO (conservado)** | `CC BY 3.0 Australia` (`by/3.0/au/`) + `wreck?key={id}` |
| `HELCOM` oil + ámbito + banderas sucias | **RESUELTO** | `country_region="Baltic Sea (HELCOM — 8 states, Germany withheld)"`; `flag` reducido a `150` códigos válidos (0 `'teadmata'`, 0 tonelajes) |
| Centroides `KART` (`representative_point()`) | **RESUELTO (conservado)** | `1.471` filas, `18` `vrak_omrade` con punto representativo interno |
| Clave `es_galicia_ideg` (`OBJECTID_1`) y verificación CC BY 4.0 | **RESUELTO** | `20/20` filas (recupera `Pecio de Punta Udra`, `61327`); **no elegible** para CC BY 4.0 por conflicto verificado con `abertos.xunta.gal` `0541` (`CC BY-SA 4.0`), 4 evidencias nuevas guardadas |
| Clave `uk_scotland_hes` HMPA (`ENT_REF`) | **RESUELTO** | `27/27` entidades HMPA (`23.623` filas totales Escocia) |
| Clave `gl_michigan_dnr` (`F__OBJECTID`) y `Verified` | **RESUELTO** | `334/334` filas; `270` no verificadas marcadas `coord_generalized=True` (`64` verificadas) |
| Falsas etiquetas `CC-BY-SA` en `MI` y `WI` | **RESUELTO** | Ambas enrutadas a `rights_or_publication_review` (sin `"BY-SA"` en `license`); evidencias primarias WI guardadas |
| Referencias espurias y erratas `WAM` | **RESUELTO** | `1166`, `1207` y `1879<1903` purgados (`826` años `1622..2018`); `Sources:` retirado de `narrative`; `713.0` (*Lady Joyous*, `wrecksite.eu`) marcada `WAM-022:Secondary_Source_Wrecksite`; URLs saneadas |
| Categorías de bombarderos/aeronaves `ADRI` | **RESUELTO** | Las **4 aeronaves** (B-17, dos B-24, C-47) marcadas `ship_type="Aircraft"` y `raw_category="ADRIREEF_Aircraft"` (`ADRI`: `105` adm. + `4 non_vessel` en dry-run) |
| `FKNMS` (`carib_noaa_sanctuaries`) | **RESUELTO** | `license_url` primaria AGOL NOAA (`bd358a25...`), región `USA (Florida Keys — NOAA FKNMS)`, `9` `FKNMS_Shipwreck_Trail` + `2` `FKNMS_Shipwreck_Trail_Subsite` |
| `country_region` multi-región en `summary.json` | **RESUELTO** | Lista completa por frecuencia + desglose `country_regions` en `summary.json` (`adriatic_adrireef` 3 regiones, `gl_michigan_dnr` 4 lagos) |
| `ie_nms_wiid` elegibilidad secundaria | **RESUELTO** | `739` filas marcadas `core_ok=False` (`640` `WIID_Secondary_Provenance_Coord` + `99` `WIID_Secondary_Provenance_Text`), `2.825` primarias `core_ok=True` |
| Licencia primaria WFS Estonia (`ee_muinsuskaitse`) | **RESUELTO** | 3 evidencias primarias guardadas (`GetCapabilities` workspace + root + INSPIRE XML); promovida a **`CC BY 4.0` (`core_ok=True`, `116` registros)** |
| Sincronización de `EXCLUDED_SOURCES.json` | **RESUELTO** | `18` entradas (incluye Naval WWI/WWII, España nacional, Canadá federal, Caribe insular, LINZ `412` y AUCHD `CC BY 3.0 Australia`) |

### 5.2. Especificación Exacta de Nuevas Fuentes Elegibles para `admission.POLICY`

| `source` | `license` exacta en parquet | `license_url` exacta | `core_ok` | `raw_category` exactas (conteo) | `ship_type` exactos | Atribución sugerida | Elegibilidad |
|---|---|---|---|---|---|---|---|
| **`ee_muinsuskaitse`** | `"CC BY 4.0"` | `"https://creativecommons.org/licenses/by/4.0/"` | `True` (`116/116`) | `KPO_LIIK_ARHEOLOOGIAMALESTIS:Shipwreck` (`100`), `KPO_LIIK_ARHEOLOOGIAMALESTIS:Submarine` (`14`), `KPO_LIIK_MUINSUSKAITSEALA:Shipwreck` (`1`), `KPO_LIIK_ARHEOLOOGIAMALESTIS:Wreck_Structure` (`1`) | `Shipwreck (Protected Monument)` (`101`), `Submarine wreck` (`14`), `Structure (shipwreck-built)` (`1`, capturado por `NONSHIP`) | `"Estonian National Heritage Board (Muinsuskaitseamet) / Regionaal- ja põllumajandusministeerium, Cultural Monuments Register (kpo_malestised), CC BY 4.0"` | **SÍ ELEGIBLE** (`115` pecios + `1` estructura excluida por `NONSHIP`; `115` polígonos `generalized`, `1` punto) |
| **`gl_lake_ontario`** | `"CC BY 4.0"` | `"http://creativecommons.org/licenses/by/4.0"` | `True` (`44/44`) | `LakeOntario_Conolly2025` (`44`) | `Historical Shipwreck` (`44`) | `"Conolly & Robertson (2025), Journal of Maritime Archaeology / Borealis doi:10.5683/SP3/Y2LHA1, CC BY 4.0"` | **SÍ ELEGIBLE LEGALMENTE** (decisión editorial en `admission.py` por tratarse de 44 puntos anónimos `#1..#44`) |
| **`es_galicia_ideg`** | `"Xunta de Galicia IDEG/PGCIX (compatible CC-BY 4.0 INT; abertos.xunta.gal 0541 Share-Alike 4.0 conflict)"` | `"https://mapas.xunta.gal/aviso-legal"` | `False` (`0/20`) | `SUB` (`16`), `GRA` (`2`), `LIT` (`1`), `PECIO` (`1`) | `Pecio arqueológico` (`20`) | — | **NO ELEGIBLE** para núcleo limpio (conflicto directo con `abertos.xunta.gal` `0541` RDF `CC BY-SA 4.0`) |

---

## 6. Verificación de Artefactos y Reproducibilidad

- `data/interim/regional/records.parquet`: `5.231.998` bytes · SHA-256 `ff82f0a2fa997a058e9cf0604425dfbea27f6f82cb0a9313ef04c328151ab412` (coincidencia exacta con `data/interim/regional/summary.json`).
- `data/interim/regional/summary.json`: `15.487` bytes (`25` fuentes, `71.029` filas totales, `59.457` `core_ok=True`, `11.572` `core_ok=False`).
- `data/raw/regional/EXCLUDED_SOURCES.json`: `18` entradas sincronizadas con `pipeline/regional/acquire.py`.
- Nuevas evidencias primarias cacheadas con recibos `.meta.json` SHA-256:
  - `data/raw/regional/ee_muinsuskaitse/license_wfs_muinsuskaitse_capabilities.xml` (`f77b8a0a...`)
  - `data/raw/regional/ee_muinsuskaitse/license_wfs_root_capabilities.xml` (`e8c303dd...`)
  - `data/raw/regional/ee_muinsuskaitse/license_geonetwork_muinas.xml` (`f408b391...`)
  - `data/raw/regional/es_galicia_ideg/license_abertos_0541.rdf` (`2045dd70...`)
  - `data/raw/regional/es_galicia_ideg/license_abertos_0541.html` (`23b3b21f...`)
  - `data/raw/regional/es_galicia_ideg/license_layer11_metadata.xml` (`edf16a4a...`)
  - `data/raw/regional/es_galicia_ideg/license_pgcix_2022_2025.pdf` (`48060966...`)
  - `data/raw/regional/gl_wisconsin_dnr/license_wi_dnr_legal.html` (`5a05b6ac...`)
  - `data/raw/regional/gl_wisconsin_dnr/license_mapserver_meta.json` (`cdb51202...`)
- Verificación ejecutada con `PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.regional.run --normalize-only` y dry-run de solo lectura contra `pipeline.admission.rows()`.

## 7. Integración posterior al control regional

La ejecución de `pipeline.admission` admite 115 monumentos cartografiados de Estonia y nueve posiciones primarias de Florida. Se excluyen la estructura compuesta con restos de pecios y dos partes de sitios ya representados. Para WIID el control principal se aplica a todas las columnas del registro recibido. Australia entra desde el catálogo oficial y sus fichas bajo CC BY 3.0 Australia. Los polígonos sensibles conservan la etiqueta de posición representativa.

El conjunto de [Ontario, Borealis](https://doi.org/10.5683/SP3/Y2LHA1) es una muestra anónima de investigación. Entre sus 44 localizaciones solo dos quedan a menos de 500 m de una referencia hidrográfica enlazada y tres a menos de 2 km. Se conserva únicamente como control agregado. La proximidad no confirma la identidad ni convierte el resto en hallazgos. Las fuentes de Riksantikvaren se conservan en una tabla documental NLOD separada, sin puntos. Se mantiene en revisión el conflicto de términos de Galicia. La comprobación reproducible de descargas y solapamiento vive en [source_audit.py](../../pipeline/source_audit.py).
