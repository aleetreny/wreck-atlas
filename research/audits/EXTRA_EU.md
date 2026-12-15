# Auditoría de fuentes europeas adicionales de relatos históricos (`EXTRA_EU`)

**Fecha del corte:** 2026-12-15 (UTC)
**Estado:** **Solo descarga de prueba (*staging*) en `data/raw/extra_eu/` — CERO integración en producción.**
**Presupuesto de disco utilizado:** **16,18 MiB** de carga útil / **16,19 MiB** incluidos los `.meta.json` (`16.979.763` bytes en 37 archivos de manifiesto, más `AUDIT_SUMMARY.json`), muy por debajo del tope de **1 GiB** (`1.073.741.824` bytes; **1,58 %**).
**Alcance y exclusiones cumplidas:** Sin *scraping* de `wrecksite.eu`, `GMWD` ni `uboat.net`; sin credenciales ni claves; sin eludir WAF/CAPTCHA/timeouts; sin contactos externos, subagentes, Modal, `web/`, manuscritos ni *commits*; sin mezclar licencias dentro de un mismo archivo; **sin coordenadas sensibles ni ubicaciones exactas de pecios en este documento**.

---

El inventario corresponde al corte anterior a la incorporación de las 545 fichas suecas. Véanse las [decisiones de uso posteriores](AUDIT_WAVE_0.md) y el [recuento después del enlace y del control de metadatos](AUDIT_WAVE_1.md).

## 1. Resumen ejecutivo y línea base del núcleo

Según el corte vigente de [AUDIT_WAVE_1.md](AUDIT_WAVE_1.md) (verificado en vivo sobre `data/interim/observations.parquet`), el núcleo admitido de GlobalWrecks contiene **135.388 observaciones** (`31.999` filas con narrativa no oculta ≥ 80 caracteres) y **30.708 relatos distintos ≥ 80 caracteres** por igualdad exacta (**30.695** en `casefold`), es decir, un **déficit de 4.292** respecto al objetivo de **35.000** (`4.305` en `casefold`). Los **38.630** textos técnicos de sondeo UKHO ≥ 80 caracteres permanecen separados, y el satélite `unlocated` (`exclusion = 'no_position'`, `15.900` filas tras la carga completa de Irlanda) reúne `2.337` textos distintos ≥ 80 caracteres (`casefold`). *(Nota operativa: durante la auditoría, `observations.parquet` registró `333.915` filas totales frente a `327.506` en el texto previo de `AUDIT_WAVE_1.md` por filas no admitidas en curso fuera de este encargo; el núcleo admitido de `135.388` / `30.708` permaneció idéntico.)*

### Veredicto sobre las tres jurisdicciones prioritarias

1. **Dinamarca — BLOQUEADA (red inaccesible + conflicto de licencia primaria):** SLKS cierra los servicios heredados de `www.kulturarv.dk` a mediados de diciembre de 2026 y migró *Fund og Fortidsminder* (FF) a **Kulturarvskortet** (`kulturarv.slks.dk`), pero todos los *hosts* de descarga daneses devolvieron *timeout* o HTTP `502`. Además, aunque `data.europa.eu` replica `CC-BY-4.0`, la página oficial de derechos de SLKS (`rettigheder-til-data`) declara **`CC BY-NC-ND 4.0`** sobre toda la documentación y fotografías de Kulturarvskortet, lo que descalifica sus relatos para el Core mientras no se aclare.
2. **Escocia — SIN NUEVOS RELATOS ABIERTOS MASIVOS (0):** Los paquetes `Canmore_Maritime` (`25.913` filas, `22.083` admitidas) y `HMPA_scotland` ya están en el repositorio (OGL v3.0) sin descripciones narrativas. Los servicios Atom/ArcGIS de HES tienen el mismo esquema sin prosa; `Unpath'd Waters` y `ARIADNE` indexan `33.379` registros marítimos de HES bajo OGL v3.0 pero **con 0 relatos históricos** (solo etiquetas estructuradas tipo `SCHOONER, ... Council: FIFE`, mediana 45 caracteres). `trove.scot` bloquea con HTTP `403` (`Azure WAF`), `data.nls.uk` con HTTP `405` (`Human Verification`) y `SpatialHub Scotland` marca los HER como `other-closed` (`Restricted`).
3. **Noruega — SIN LICENCIA DISTINTA DE NLOD PARA ASKELADDEN:** Todas las distribuciones oficiales de Riksantikvaren (*Askeladden*, ya en `data/raw/regional/no_ra_kulturminner` con `3.109` `unique80`) siguen bajo **NLOD 1.0** (dataset y WFS) o **NLOD 2.0** (OGC API Features `47c7e832-...`). Únicamente la capa colaborativa **`Brukerminner`** (`bb9d0ad5-...`) lleva **`CC BY 4.0`**, pero solo arroja **77** textos ≥ 80 caracteres con aspecto de embarcación (no es un registro oficial ni una fuente sustancial; no descargada).

### Veredicto sobre alternativas europeas descargadas en *staging*

Se descargaron **4 fuentes abiertas nuevas** (7 archivos `.jsonl.gz` segregados estrictamente por licencia, más 23 archivos de evidencia legal, 4 facetas DANS y 3 resúmenes) mediante [acquire.py](../../pipeline/extra_eu/acquire.py), auditadas en modo solo lectura con [audit.py](../../pipeline/extra_eu/audit.py):

| Fuente (*staging* en `data/raw/extra_eu/`) | Licencia (única por archivo) | Registros guardados | Subconjunto estricto pecio/buque | `unique80` estricto neto vs. Core | Con coord. | Sin coord. (`unlocated`) | Estado previo a admisión |
|---|---|---:|---:|---:|---:|---:|---|
| **UK Historic England NMHR** (`uk_england_nmhr_unpathd/nmhr_ogl3.jsonl.gz`) | `OGL-UK-3.0` | 50.679 | 36.815 (`wreck_vessel`) | **15.053** *(15.148 bruto antes de quitar `"` y `Summary: `)* | **15.053** *(3.400 en punto único; 4.536 en clúster ≤ 5; 10.522 en > 5)* | 0 | **Pendiente de revisión legal y espacial:** Elemento 20 ISO y `accessPolicy` del registro padre citan URL de Heritage Gateway (HTTP `403` aquí); 110 menciones PMRA/PWA; > 70 % en puntos agrupados (*named location*) |
| **Suecia RAÄ offshore** (`se_raa_ksamsok_offshore/offshore_fartygs_cc0.jsonl.gz`) | `CC0-1.0` | 545 | 545 | **329** *(332 filas)* | **329** (WGS84) | 0 | **Limpia** (0 solapamiento con `RAA` en repo; 0 prohibidas; 1 cita a *Vragguiden*; 1 texto con palabra de estado) |
| **UK ADS vía Unpath'd** (`uk_ads_unpathd_ccby/ads_wrecks_ccby4.jsonl.gz`) | `CC-BY-4.0` | 306 | 268 (`wreck_vessel`) | **117** *(144 incl. `other_vessel_site`)* | **114** *(138)* | 3 *(6)* | **Requiere cribado y atribución:** ADS Terms ceden ante CC adjunta; excluir 37 con `wrecksite`/`uboat.net`, 106 con plantilla MADU y 6 con Wikipedia; conservar autores CC BY 4.0 |
| **UK ADS vía Unpath'd** (`uk_ads_unpathd_ccby/ads_wrecks_ccby3.jsonl.gz`) | `CC-BY-3.0` | 1 | 1 | **1** | **1** | 0 | Igual que ADS (1 archivo: *Mystery Wreck Project / Flower of Ugie*) |
| **Países Bajos DANS** (`nl_dans_scheepswrak/dans_ccby4.jsonl.gz`, solo metadatos) | `CC-BY-4.0` | 917 | 547 *(508 Batavialand + 39 título pecio)* | **536** *(499 Batavialand)* | **37** *(RD New / lat-lon; solo 2 Batavialand)* | **499** | **Mayormente `unlocated`:** excluir 337 sondeos terrestres (*bureauonderzoek*) y 34 aeronaves; solo metadatos (binarios bajo solicitud en 846/917); reproyectar `RD (in m.)` (EPSG:28992) |
| **Países Bajos DANS** (`nl_dans_scheepswrak/dans_cc0.jsonl.gz`, solo metadatos) | `CC0-1.0` | 42 | 3 | **3** | **2** *(RD New)* | **1** | Igual que DANS (excluir 30 sondeos terrestres y 5 aeronaves) |
| **Suecia RAÄ `stockbåt`** *(segregado)* (`se_raa_ksamsok_offshore/stockbat_fyndplats_cc0.jsonl.gz`) | `CC0-1.0` | 358 | 358 *(no naufragio marítimo)* | **287** *(340 sin restar aviso estándar)* | 287 (WGS84) | 0 | **Segregado:** hallazgos interiores de piraguas monóxilas (`Fyndplats`), no pecios marítimos |

### Balance combinado (sin mezclar licencias, solapamiento exacto = 0 entre fuentes nuevas)

- **Escenario inmediato sin NMHR (solo pecios marítimos, WGS84):** `SE offshore CC0` (`329`) + `ADS CC-BY-4.0` (`114`) + `ADS CC-BY-3.0` (`1`) = **444** relatos distintos netos nuevos (**483** si se suman los `39` puntos `RD New` de DANS). **No basta por sí solo** para cerrar el déficit de **4.292**.
- **Escenario con NMHR (`OGL-UK-3.0`, condicionado a validar el Elemento 20 / Heritage Gateway):**
  - Solo puntos **únicos (singleton)** de NMHR (`3.400`) + SE (`329`) + ADS WGS84 (`115`) = **3.844** (**3.883** con `39` DANS `RD New`).
  - Clúster **≤ 5** de NMHR (`4.536`) + SE (`329`) + ADS WGS84 (`115`) = **4.980** (**supera** el déficit de `4.292`).
  - Total NMHR `wreck_vessel` (`15.053`) + SE (`329`) + ADS WGS84 (`115`) = **15.497** geolocalizados (**3,61×** el déficit de `4.292`; **15.536** con `39` DANS `RD New`). Añadiendo los **503** `unlocated` estrictos (`3` ADS + `499` DANS `CC-BY-4.0` + `1` DANS `CC0-1.0`) se alcanzan **16.039** *(excluyendo `287` `stockbåt` y `317` filas `n80` de `NMHR other_vessel_site` sin estructuras costeras)*.

---

## 2. Jurisdicciones prioritarias

### 2.1. Dinamarca

- **Migración oficial (diciembre de 2026):** La página oficial de SLKS (`evidence/dk_slks_kulturarvskortet_migration.html`, HTTP 200, actualizada el 16 de noviembre de 2026) confirma la migración de *Fund og Fortidsminder* (FF) y *Fredede Bygninger* (FBB) a **Kulturarvskortet** (`kulturarv.slks.dk`) y señala literalmente sobre los antiguos servicios web: *«De forventes at lukke ned medio december 2026.»* Las nuevas rutas publicadas son:
  - WFS: `https://kulturarv.slks.dk/api/ows/ff/wfs?SERVICE=WFS&REQUEST=GetCapabilities`
  - Descarga masiva GeoPackage: `https://kulturarv.slks.dk/data`
  - Swagger REST: `https://kulturarv.slks.dk/api/ff/swagger/index.html`
- **Bloqueo de red (no eludido):** Todas las pruebas hacia `kulturarv.slks.dk`, `www.kulturarv.dk`, `datavejviser.dk`, `geodata-info.dk` y `digidata.rigsarkivet.dk` terminaron en `ReadTimeout` o HTTP `502`; `geo.data.gov.dk` devolvió NXDOMAIN; la ruta antigua `slks.dk/.../fund-og-fortidsminder/webservices/` devolvió HTTP `404`.
- **Conflicto crítico de licencia (descalificante en tanto no se resuelva):**
  - El cosechado en `data.europa.eu` desde el catálogo `datavejviser` declara `http://spdx.org/licenses/CC-BY-4.0` (`CC_BY_4_0`) tanto en `https-geo-data-gov-dk-dataset-b3baf937-1660-41f4-b2d3-3006201b93d6` (*Fund og Fortidsminder (FF)*, `modified: 2011-05-12`, `evidence/dk_data_europa_ff.json`) como en `urn-dmp-ds-fortidsminder-alle-punkt` (*Alle fortidsminder (punkt)*, `modified: 2026-11-25`, `evidence/dk_data_europa_alle_fortidsminder.json`).
  - Sin embargo, la **página primaria de derechos de SLKS** (`https://slks.dk/omraader/kulturarv/databaserne/rettigheder-til-data`, `evidence/dk_slks_rettigheder_til_data.html`, HTTP 200) establece textualmente:
    > *«Kulturarvskortet, der både giver adgang til Fredede Bygninger og Fund og Fortidsmnder, er en gratis tjeneste [...] Al dokumentation, herunder fotos, er udgivet under Creative Commons licensen: **Kreditering - IkkeKommerciel - IngenBearbejdelse 4.0 International** og kan derfor frit benyttes.»* (`CC BY-NC-ND 4.0`).
  - Por tanto, las narrativas/documentación no pueden admitirse en el Core solo por la etiqueta `CC-BY-4.0` de `data.europa.eu`.
- **Otras vías danesas descartadas:**
  - `ra_digidata_19493` (`10.5279/dk-ra-19493`, Rigsarkivet): `license=None` en `data.europa.eu` y *timeout*.
  - `arealeditering-dist-geo.miljoeportal.dk/geoserver/wfs`: HTTP 200, 25 capas medioambientales, 0 capas de FF/pecios.
  - `ARIADNE` / `Aarhus University` (`185.924` registros, hallazgos DIME): solo 1 coincidencia `skibsvrag` (una moneda), licencia **`CC BY-NC-SA`**.
  - `dataforsyningen.dk`: requiere autenticación (401 previo). `opendata.dk`: HTML 200, ruta CKAN 404.

### 2.2. Escocia

- **Ya en el repositorio:** `data/raw/catalog/scotland.zip` (`Canmore_Maritime`, `25.913` filas, `22.083` admitidas, 21 campos, **0 narrativas**; `ARCHITECTU` vacío, `ARCHAEOLOG` longitud máx. 1) y `HMPA_scotland.zip` (`27` polígonos, sin campo narrativo), bajo OGL v3.0.
- **Servicios de Historic Environment Scotland (HES):** El Atom service (`evidence/sc_hes_atom_service.xml`, 9 sub-feeds revisados) y ArcGIS REST (`Canmore_Points/MapServer/0,1`) exponen el mismo esquema de 23 campos sin descripciones. Los términos del portal (`evidence/sc_hes_portal_terms.html`) otorgan OGL únicamente a *Spatial Downloads* (excluyendo HLA), mientras que la sección *Use of Data* restringe el resto del sitio a *«private or non-commercial uses only. You are not permitted to modify, adapt, arrange, alter, adjust or make any additions to any material.»*
- **Unpath'd Waters y ARIADNE (HES):** Indexan **33.379** registros marítimos de HES (`evidence/unpathd_global_aggregations.json`; `334.636` totales en ARIADNE) con `accessRights = OGL v3.0` y `accessPolicy = https://www.trove.scot/terms-and-conditions`, pero **0 relatos históricos** (`foundered=0`, `stranded=0`, `wrecked=0`, `sank=0`, `torpedoed=0`, `en route=0` en Unpath'd; `foundered/stranded/wrecked=0` en ARIADNE). El campo `description` (idéntico en `/api/getRecord`) es únicamente una cadena estructurada (`SCHOONER, AUXILIARY SCHOONER, MARITIME<br/>Council: FIFE`, mediana 45 caracteres).
- **Otros portales escoceses:**
  - `trove.scot` (sucesor de Canmore/Scran/ScotlandsPlaces, incluido `nrhe_areas_october_2026.zip`): HTTP **`403` (`Azure WAF`)** — no eludido.
  - `SpatialHub Scotland` (`historic_environment_records-is`, `evidence/sc_spatialhub_her.json`): `license_id = "other-closed"` (`Restricted`).
  - `data.gov.uk` (`a3ee515c-d093-4e92-86d2-4987db880236`, `evidence/sc_datagovuk_canmore.json`): metadato NRHE con `license_id = None` (remite al portal HES).
  - `Marine Scotland NMPi WFS` (`msmap1.atkinsgeospatial.com/geoserver/nmpwfs/ows`): HTTP 200, 0 capas de pecios/patrimonio.
  - `data.nls.uk` (NLS Data Foundry): HTTP **`405` (`Human Verification`)** — no eludido.
  - HER locales: Aberdeenshire SMR HTTP `500`; Highland HER y WoSAS sin descarga masiva abierta OGL/CC BY; `scharp.co.uk` redirige a `/lander`.

### 2.3. Noruega

- **Askeladden oficial (Riksantikvaren) — permanece excluida:** Ya en `data/raw/regional/no_ra_kulturminner` (`3.722` filas, `3.109` `unique80`). Ninguna distribución oficial presenta licencia explícita distinta de NLOD:
  - Dataset Geonorge `c72906a0-2bc2-41d7-bea2-c92d368e3c49` (ya en repo): **NLOD 1.0** (`http://data.norge.no/nlod/no/1.0`, actualizado `2026-12-14`).
  - WFS Geonorge `247e750b-8cb5-477e-9bf0-7a3935ada10d` (`evidence/no_geonorge_wfs_247e750b.json`, actualizado `2022-03-11`): **NLOD 1.0** (`http://data.norge.no/nlod/no/1.0`).
  - OGC API Features Geonorge `47c7e832-d52d-459d-8c87-d4e157476e75` (`evidence/no_geonorge_oapi_47c7e832.json`, actualizado `2024-12-09`, `https://api.ra.no/LokaliteterEnkeltminnerOgSikringssoner`): **NLOD 2.0** (`https://data.norge.no/nlod/no/2.0`). Sigue siendo NLOD.
  - Especificaciones OpenAPI de `api.ra.no/LokaliteterEnkeltminnerOgSikringssoner` (`evidence/no_ra_openapi_lokaliteter.json`) y `api.ra.no/kulturminner` (`evidence/no_ra_openapi_kulturminner.json`): ambas `license = {"name": "NLOD", "url": "https://data.norge.no/nlod"}`.
  - Página informativa `kulturminnesok.no/praktisk-informasjon/om-kulturminnesok/` (`evidence/no_kulturminnesok_om.html`): cita literal *«NLOD: benyttes på tekster og innhold fra Askeladden, som er offentlig informasjon.»*
  - `data.norge.no` (`59adb4b1-6a91-3cea-856f-77226bc0db58`): solo NLOD.
- **`Kulturminner - Brukerminner` (`CC BY 4.0`, colaborativa, no sustancial):** Geonorge `bb9d0ad5-aaac-48bb-9a4f-29e99d0bd32a` (`evidence/no_geonorge_brukerminner_bb9d0ad5.json`, actualizado `2025-02-10`), OpenAPI (`evidence/no_ra_openapi_brukerminner.json`) y `kulturminnesok.no` (*«Creative Commons CC BY: brukes på bilder og på tekster fra brukere»*) confirman **`CC BY 4.0`** para las aportaciones ciudadanas (`https://api.ra.no/brukerminner`). De `29.262` elementos totales, el filtro amplio `vrak|skipsfunn|forlis` devolvió **122** registros → **82** con aspecto de embarcación (descartando aeronaves/vehículos) → **77** con `beskrivelse ≥ 80` caracteres. Por volumen (< 100) y carácter no oficial/colaborativo **no se descargó**; solo se conservan sus recibos legales.
- **Otras fuentes noruegas:** `Kartverket` (`a5821b74`, CC BY 4.0) ya está en el Core (`KART`, `1.471` filas, 0 narrativas). `Kystverket` en Geonorge: 0 conjuntos de pecios. `Museum of Cultural History (Univ. of Oslo)` en ARIADNE (`295.674` registros): `'open free access of the portal'`, 0 pecios, 0 descripciones.

---

## 3. Detalle forense de las fuentes nuevas descargadas (*staging*)

### 3.1. Reino Unido (Inglaterra) — Historic England NMHR vía Unpath'd Waters (`uk_england_nmhr_unpathd`)

- **Por qué no estaba en el repositorio:** El Core solo contenía `57` pecios protegidos de `NHLE` (0 texto). La API pública `https://unpathd.ads.ac.uk/api/search` (sin credenciales; `size=50`, ventana máx. de 10.000 resultados) expone el *National Marine Heritage Record (NMHR) of England* (`publisher="Historic England"`): **`50.680`** registros totales (`50.679` dentro del rectángulo marítimo inglés + `1` registro padre de colección `033cb2b68e0cfef8554c79347909d78632735f14183de517b7bab17269776429` guardado aparte en `evidence/unpathd_he_parent_033cb2b6.json`).
- **Completitud de la descarga:** Partición espacial binaria adaptativa en **14 hojas** (todas ≤ 7.500 registros). Suma esperada = `50.679`, descargados únicos = **`50.679 / 50.679`** (0 pérdidas, 0 duplicados, 0 `0,0` *null island*, `13,32 MiB` gzip).
- **Licencia y salvedad legal obligatoria:**
  - Los **50.679 / 50.679** registros hijos declaran `https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/` tanto en `accessRights` como en `accessPolicy` (`0` rechazados).
  - En los metadatos MEDIN ISO 19139 (`evidence/uk_medin_iso_nmhr_d6c7b0af.xml`, enlazados desde `evidence/uk_datagovuk_nmhr.json`, cuyo recurso apunta directamente al registro `033cb2b6...` en Unpath'd Waters):
    - **Elemento 21.2** (*Conditions applying for access and use*, `useConstraints = otherRestrictions`): `https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/`.
    - **Elemento 20.2** (*Limitations on public access*, `accessConstraints = otherRestrictions`): `https://www.heritagegateway.org.uk/gateway/termsandconditions/default.aspx?`. La misma URL figura como `accessPolicy` del registro padre `033cb2b6...`.
  - Esa URL redirige a `historicengland.org.uk/listing/heritage-gateway/`, que devolvió HTTP **`403`** a este cliente (no se eludió). Los resúmenes públicos consultados indican que los términos del portal *Heritage Gateway* son solo informativos / no comerciales. Por rigor (*red-team*), **antes de admitir NMHR en producción**, el mantenedor debe verificar que OGL v3.0 (Elemento 21 + 50.679/50.679 fichas hijas) prevalece para el volcado de NMHR vía Unpath'd/ADS frente al Elemento 20 de acceso del portal Heritage Gateway.
  - Los términos generales de ADS (`evidence/uk_ads_terms_of_use.html`) ceden explícitamente: *«Unless a form of Creative Commons or Open Government licence is clearly attached to a data collection and prominently displayed in that data collection’s left hand menu the following Terms of Use and Access apply»*.
- **Clasificación por categoría (50.679 registros):**

| Categoría (`audit.py`) | Total | `n80` bruto | `unique80` bruto (sin prohib.) | Mediana car. (≥ 80) | Observaciones |
|---|---:|---:|---:|---:|---|
| `wreck_vessel` | **36.815** | **15.795** | **15.148** | 194 | **15.673** filas / **15.053** `unique80` tras descomillar y quitar `Summary: ` (`p10=120`, `p90=434`, `p99=1.039`, `max=1.999`; solo **1** registro ≥ 1.990 car.) |
| `fastener_or_obstruction` | 7.256 | 7.073 | 437 | 112 | Incluye `6.783` `fishermens fastener` (texto repetitivo de 112 car.) |
| `other_heritage` | 4.241 | 3.272 | 3.239 | 348 | Presas, baterías costeras, drenajes, muelles, diques |
| `aircraft` | 1.595 | 678 | 674 | 139 | Incluye `378` etiquetados `wreck` que son aeronaves |
| `other_vessel_site` | 548 | 470 | 469 | 235 | Mezcla `hulk` (`157`) y `ship graveyard` (`164`) con `boat house` (`92`), `ferry crossing` (`29`), etc. Sin estructuras costeras: **353** (`317` `n80`) |
| `wreck_tagged_nonvessel_or_fastener` | 219 | 178 | 155 | 314 | `204` `fishermens fastener`, vehículos blindados/Mulberry |
| `aircraft_and_vessel_mixed` | 5 | 5 | 5 | 400 | Buques antiaéreos / globos de barrera y sitios mixtos |

- **Controles de calidad, procedencia y anomalías en `wreck_vessel` (`36.815`):**
  - **Cero contaminación prohibida:** `0` menciones a `wrecksite`/`gmwd`/`uboat.net`, `0` a `Wikipedia`/`Wikidata`, `0` a `copyright`/`©` en **los 50.679 registros**.
  - **Doble comillado y prefijo `Summary:`:** `36.815/36.815` vienen envueltos en comillas literales `"` con `\n` y `\"` escapados; `36.811` empiezan por `Summary: `. Al limpiarlos, el recuento neto pasa de `15.148` a **`15.053` `unique80`** (`15.673` filas). Los `21.142` restantes < 80 caracteres son etiquetas breves (`20.238` de 1–39 car., p. ej. `BRITISH SLOOP, 1803`; `903` de 40–79 car.; `1` vacío). Incluso la franja más corta (`80–95` car.) contiene prosa histórica real (p. ej., *HOUND*: bergantín inglés de madera varado en 1829; *ALBION*: embarcación británica hundida en 1828).
  - **Títulos `"null"` literales:** `6.796 / 36.815` (`3.523 / 15.673` con texto ≥ 80) traen la cadena literal `"null"` en `title`; deben convertirse a `NULL` si se ingiere.
  - **Solapamiento textual y de ID con el repositorio:** **0** coincidencias exactas o por prefijo UKHO de 80 caracteres contra el Core (`15.053 / 15.053` netos nuevos). `0` solapamientos de ID numérico con `HERITAGE` (`7.073`) ni `NHLE` (`57`); `52` coincidencias numéricas con `UKHO` (a revisar por ID completo `HOB UID:...`).
  - **Agrupación espacial (*Named Location* — hallazgo anti-inflación clave):** Los `36.815` registros `wreck_vessel` caen sobre solo **`8.956` puntos `(lat, lon)` distintos** (clúster máximo: **479**; cinco mayores: `479, 333, 249, 231, 226`). En el subconjunto `body_n80` (`15.673` filas), clasificando cada registro por el tamaño de su punto exacto en el conjunto completo de `36.815`:
    - Punto único (`== 1`): `3.432` filas / **`3.400` `unique80`** (sobre los `6.907` *singletons* totales, `4.298` están a < 500 m de `UKHO`).
    - Clúster `≤ 5`: `4.583` filas / **`4.536` `unique80`**.
    - Clúster `> 5`: `11.090` filas / **`10.522` `unique80`** (`7.896` filas / `7.460` `unique80` en clústeres `> 20`). *(5 textos repetidos de naufragios múltiples aparecen en ambos rangos: `4.536 + 10.522 = 15.058` frente a `15.053`.)*
    - Esto reproduce el patrón clásico de pérdidas documentales en posiciones generalizadas (*named location*, como `NRHE`). Si se admite en producción, los registros en clústeres compartidos **deben marcarse como posición generalizada y excluirse del entrenamiento espacial/enlace fino**.
  - **Proximidad agregada (< 500 m) al Core actual:** De las `15.673` filas `body_n80`, **`4.475`** están a < 500 m de un `UKHO` admitido (**`1.564`** cerca de un `UKHO` que hoy **carece** de narrativa ≥ 80 caracteres, y **`2.911`** cerca de uno que ya tiene). De las `15.795` filas brutas `n80`, `4.908` están a < 500 m de `ALL_CORE` (`159` `HERITAGE`, `157` `NHLE`, `34` `NMRW`, `275` satélite `MASS`).
  - **Sensibilidad legal:** **`110`** registros `wreck_vessel` + `other_vessel_site` (`129` en total) mencionan términos de `PMRA 1986`, `PWA 1973`, *protected wreck*, *war grave*, *human remains* o *controlled/designated site*; deben revisarse conforme a [PROTOCOLO_ETICO_Y_LEGAL.md](../../docs/PROTOCOLO_ETICO_Y_LEGAL.md) antes de cualquier exposición pública. `261` registros de buque (`293` totales) mencionan `UKHO`/`Admiralty`.

### 3.2. Suecia — RAÄ `Fartygs-/båtlämning` *offshore* vía K-samsök (`se_raa_ksamsok_offshore`)

- **Por qué faltaban:** `pipeline/regional/acquire.py` descargó los 21 GeoPackages provinciales (`lan/`), obteniendo `8.365` `Fartygs-/båtlämning` y omitiendo las fichas marinas/ZEE sin provincia asignada (`NOT countyName=*`). En `Område med fartygslämningar` no existe ninguna ficha `NOT countyName=*` (`0`).
- **Licencia y evidencia:** **`CC0-1.0`** (`http://kulturarvsdata.se/resurser/license#cc0`), confirmada por faceta `itemLicense` tanto para *offshore* (`545` CC0, `0` `pdmark`, `evidence/se_ksamsok_offshore_license_facet.xml`) como para `stockbåt` (`358` CC0, `0` `pdmark`, `evidence/se_ksamsok_stockbat_license_facet.xml`), y forzada dentro de la propia consulta SRU (`recordSchema=presentation`).
- **Resultados `offshore_fartygs_cc0.jsonl.gz` (`545 / 545`, `136,9 KiB`):**
  - **`545 / 545`** estrictamente ausentes de `RAA` en `observations.parquet` y `regional/records.parquet` (0 coincidencias por `idLabel`/`id` y **0** a < 500 m de `RAA`). Todas con fecha de compilación `2026-12-12`, `placeLabel = "Sverige, , , ,"`, y **100 % geolocalizadas** (`EPSG:4326`).
  - **`332`** filas con `len ≥ 80`, **`329` `unique80`** (100 % netos nuevos frente al Core y frente a NMHR; mediana `217` car., `p90=740`, `max=4.596`). **`0`** contienen el aviso estándar de RAÄ sin revisar.
  - **`0`** menciones a `wrecksite`/`gmwd`/`uboat.net` y **`0`** a Wikipedia.
  - **Matices verificados:** Los `2` aciertos del patrón de aeronaves (`L1934:3969` y `L1934:4295`) son **buques reales** (un carguero a motor de 1981 y un pesquero cuya mención corresponde al rescate/historial). `1` registro (`L1934:4248`, objeto no identificado de 20 × 8 m) disparó el filtro de palabra de estado (`överförd`/`saknas`). `1` registro (`L2024:107`) cita la base danesa *Vragguiden* (no está entre los 3 catálogos prohibidos, pero conviene registrar su procedencia).
  - **Proximidad (< 500 m):** De las `332` filas `n80`, `113` están a < 500 m de `UKHO` y `126` a < 500 m de `ALL_CORE`.
- **Resultados segregados `stockbat_fyndplats_cc0.jsonl.gz` (`358 / 358`, `98,7 KiB`):**
  - Hallazgos interiores de piraguas monóxilas (`itemName="Fyndplats"`, `text="stockbåt"`), **no** naufragios marítimos; se guardan aparte para no mezclarlos.
  - **`287 / 358`** incluyen el aviso estándar de RAÄ de ~118 caracteres (*«Beskrivningen är inte kvalitetssäkrad. Information kan saknas, vara felaktig eller inaktuell.»*). Al retirarlo, las narrativas ≥ 80 bajan de `354` (`340` `unique80`) a **`294` filas (`287` `unique80`)**. Solo `1` está a < 500 m de `ALL_CORE`.
- **Descarte adicional en K-samsök:** `smm-sm` (*Sjöhistoriska museet*, `1.046` resultados para `vrak/skeppsvrak/förliste`) corresponde mayoritariamente a fotografías (`634`, muchas con `mediaLicense: by-sa`) y objetos de museo (`399`), no a fichas geolocalizadas de pecios.

### 3.3. Reino Unido — Archaeology Data Service (ADS) vía Unpath'd Waters (`uk_ads_unpathd_ccby`)

- **Cobertura y filtro estricto de licencia:** Se escanearon `1.584` registros únicos de `publisher="Archaeology Data Service"` (unión de `derivedSubject="wrecks (sites)"` [`1.108`], `derivedSubject="wreck"` [`382`], `nativeSubject="wreck"` [`1.492`], `q="shipwreck"` [`119`] y `q="wreck"` [`1.574`]). Se **rechazaron y no se guardaron `1.277`** registros (`733` `ADS Terms of Use and Access`, `161` `termsOfUseAndAccess.xhtml`, `383` `CC BY NC ND`).
- **`ads_wrecks_ccby4.jsonl.gz` (`306` registros, `209,0 KiB`, `CC-BY-4.0`):**
  - Todos llevan `accessRights = https://creativecommons.org/licenses/by/4.0/` y `accessPolicy = https://archaeologydataservice.ac.uk/advice/termsOfUseAndAccess.xhtml` (los términos ADS en `evidence/uk_ads_terms_of_use.html` establecen expresamente que la licencia CC adjunta prevalece).
  - **Hallazgos anti-inflación críticos:**
    - **`37`** registros citan catálogos prohibidos (`25` `wrecksite`, `29` `uboat.net`, `0` `gmwd`; solapados en 17).
    - **`6`** citan `Wikipedia`/`Wikidata`; **`8`** mencionan `PMRA`/`PWA`/*war grave*; **`33`** citan `UKHO`/`Admiralty`.
    - **`106`** registros de la *Nautical Archaeology Society* comparten una **plantilla genérica idéntica de 232 caracteres** (*«The Welsh Wreck Research Project is a volunteer effort, co-ordinated by MADU...»*), no un relato individual.
    - En la categoría `other_vessel_site` (`30`) se cuelan informes de edificios/muelles (p. ej. *Beaumont Quay*).
  - **Recuento utilizable limpio (sin prohibidas, sin plantilla MADU, sin Wikipedia):**
    - Estricto `wreck_vessel`: **`117` `unique80`** (**`114`** con coordenadas).
    - Incluyendo `other_vessel_site`: **`144` `unique80`** (**`138`** con coordenadas).
    - Solapamiento exacto con Core y NMHR: **0**. Alta concentración en Gales: de las `244` filas `n80` de buques sin prohibidas, **`184`** están a < 500 m de `NMRW` (que actualmente tiene **0** narrativas en el Core) y `195` a < 500 m de `ALL_CORE`.
    - **Atribución / PII:** Los creadores principales incluyen voluntarios nombrados (*Graeme Perks* `81`, *Gareth J.S. Davies* `57`, *Chris Holden* `17`, junto a *Bangor University* `43` y *Nautical Archaeology Society* `240` como contribuidor); conservar la atribución obligatoria de CC BY 4.0.
- **`ads_wrecks_ccby3.jsonl.gz` (`1` registro, `2,0 KiB`, `CC-BY-3.0`):** *Mystery Wreck Project (Flower of Ugie)* (*Hampshire and Wight Trust for Maritime Archaeology*), `1.556` caracteres, geolocalizado, limpio, sin solapamiento con Core ni NMHR.

### 3.4. Países Bajos — DANS Data Station Archaeology (`nl_dans_scheepswrak`, solo metadatos)

- **Alcance y filtro de licencia:** Búsqueda en Dataverse API (`https://archaeology.datastations.nl/api/search`) sobre `scheepswrak` (`671`), `scheepswrakken` (`491`), `shipwreck` (`16`) y `wrak` (`300`), guardando las facetas completas sin filtrar en `evidence/nl_dans_facets_*.json` (excluyendo en origen `DANS Licence`, `CC-BY-SA-4.0`, `CC-BY-ND-4.0`, `CC-BY-NC-4.0` y `CC-BY-NC-SA-4.0`). Se descargó **únicamente** el JSON de metadatos (`/api/datasets/:persistentId/`, **0 binarios**) de los **`959`** DOI candidatos únicos, verificando `latestVersion.license.name` uno a uno (**0** errores, **0** discrepancias): **`917` `CC-BY-4.0`** (`974,5 KiB`) y **`42` `CC0-1.0`** (`70,6 KiB`).
- **Nota de acceso a archivos:** `fileAccessRequest = True` en `846/917` (`CC-BY-4.0`) y `34/42` (`CC0-1.0`); `termsOfAccess` está presente en `71` y `8`, respectivamente. Los metadatos (incluidos `dsDescription`) son públicos bajo la licencia declarada; **no** se descargó ningún fichero adjunto.
- **Hallazgo anti-inflación clave (sondeos terrestres vs. pecios reales):**
  - Un filtro léxico simple sobre `dsDescription` inflaba el recuento a `855` (`CC-BY-4.0`) + `35` (`CC0-1.0`) porque **`367` conjuntos** (`337` `CC-BY-4.0` + `30` `CC0-1.0`) son informes terrestres de *bureauonderzoek* / *booronderzoek* (p. ej. estudios de carreteras o parcelas en Flevoland/Gelderland) que solo mencionan la expectativa arqueológica de hallar pecios, más **`39` aeronaves** (`34` + `5`).
  - Aplicando el **filtro estricto** (titular `Batavialand` o término explícito de pecio en el título, excluyendo aeronaves y sondeos terrestres):
    - **`CC-BY-4.0`:** **`547`** datasets (`508` de `Batavialand` + `39` de otros depositantes, p. ej. *De Rooswijk*, *kavel GZ80*) → **`536` `unique80`** (`499` `Batavialand`), de los cuales solo **`37`** tienen punto espacial (`2` de `Batavialand`, `35` de otros) y **`499`** carecen de coordenadas puntuales (irían a `unlocated` salvo enlace con una fuente abierta).
    - **`CC0-1.0`:** solo **`3`** datasets estrictos → **`3` `unique80`** (`2` con punto espacial, `1` sin punto).
  - **Sistema de coordenadas:** Casi todos los puntos espaciales están en **`RD (in m.)`** (EPSG:28992: `527` puntos en `CC-BY-4.0` + `43` en `CC0-1.0`, frente a `1` único punto en `longitude/latitude (degrees)`). Requieren reproyección a WGS84 antes de cualquier uso.
  - **Independencia frente a `MaSS` (CC BY-SA 4.0):** `0` textos coinciden exactamente con `Core` ni con `MaSS`; en el conjunto amplio `CC-BY-4.0`, `258` títulos comparten un código de parcela (p. ej. `OG-29`, `NR-85-I-II`) con `MaSS`, por lo que DANS ofrece un texto alternativo independiente bajo `CC-BY-4.0` para unos ~500 pecios de los pólderes de Flevoland. `0` menciones a `wrecksite`/`gmwd`/`uboat.net`, Wikipedia ni `copyright`. *(El identificador ABR `https://data.cultureelerfgoed.nl/term/id/abr/ab0d0643-b026-4eb1-a5cf-e3ebfc0471be` aparece en `542` `CC-BY-4.0` y `4` `CC0-1.0`.)*

---

## 4. Otras alternativas europeas comprobadas y descartadas

| País / Agregador | Fuente comprobada | Licencia / acceso | Motivo de descarte (sin descarga masiva) |
|---|---|---|---|
| **Finlandia** | Museovirasto WFS (`muu_kohde_piste`, `mahdollinen_muinaisjaannos_piste`, `loytopaikka_piste`, `havaintokohde_piste`) y `tutkija.zip` (36,9 MiB, act. `2026-12-15`) | `CC BY 4.0` | `+1.039` puntos nuevos con palabra clave de pecio, pero **mismo campo `selite`, sin `kuvaus` histórico**. Solo `98` tienen `selite ≥ 80`, y las muestras son notas de localización (*«Paikannettu sanallisen selosteen mukaan...»*), no relatos históricos. |
| **Finlandia** | `api.finna.fi` | Bloqueado | HTTP `403` Cloudflare challenge (*Just a moment...*) — no eludido. |
| **Finlandia (Åland)** | `kartor.regeringen.ax` / `gis.regeringen.ax` | Inaccesible | HTTP `404` / *timeout*. |
| **UK (Gales)** | RCAHMW vía Unpath'd Waters (`8.285` reg., `5.865` `wrecks (sites)`) | **`CC BY NC ND`** (`coflein.gov.uk/en/legals/`) | Relatos ricos (mediana 988 car.), pero licencia no comercial / sin derivados (50/50 muestra). |
| **UK (Isla de Man)** | Manx National Heritage vía Unpath'd Waters (`1.916` reg.) | **`CC-BY-NC`** | Relatos ricos (mediana 516 car.), pero licencia no comercial (50/50 muestra). |
| **UK** | `iMarDIS` vía Unpath'd Waters (`359` reg.) + 1 reg. `publisher=""` (Bangor multihaz) | `IMarDIS Terms of Use for Data` | Licencia propia distinta de CC BY/OGL/PD/CC0. |
| **UK (Irlanda del Norte)** | OpenDataNI `protected-wreck-sites1`; ADS/DfC NI en Unpath'd (`627` contrib.) | `uk-ogl` / `CC BY NC ND` | OpenDataNI vacío (`res=[]`); registros ADS etiquetados `CC BY NC ND` y `0/50` `desc ≥ 80`. |
| **UK (ADS archivos directos)** | DOIs `10.5284/1000313`, `1000171`, `1000301`, `1000262` | `ADS Terms of Use and Access` | Informes PDF/CSV restringidos a *research, learning and teaching*; prohíbe venta a terceros. |
| **UK** | `Heritage Science Data Service` en Unpath'd (`1` reg.) | `CC-BY` | Registro padre de colección (*ADS and HSDS Archives*), no pecios individuales. |
| **Irlanda** | `Wrecks/FeatureServer`, `data.gov.ie` (`59581ea6`, `f2e61d95`), ARIADNE NMS | `CC BY 4.0` / URL propia | El inventario NMS completo (`17.981` claves, `14.405` `unlocated`) ya está en el repo; `FeatureServer` solo tiene capa 3 (`Wrecks_Located`); `59581ea6` es visor; `f2e61d95` es CSV de campaña (`CV16031`); ARIADNE NMS es SMR terrestre (`13` `shipwreck`). |
| **Estonia** | `muinsuskaitse` WFS, `avaandmed.eesti.ee`, `register.muinas.ee` | Bloqueado / ya en repo | WFS sin capa `vrakiregister` (solo `kpo_malestised`, ya en repo, `115` filas, 0 `unique80`); `avaandmed` con 0 conjuntos `vrakk`/`vrakiregister`; `register.muinas.ee` devuelve HTTP `403` Cloudflare challenge. |
| **Países Bajos (otros)** | `data.overheid.nl` `53990-historische-wrakarchieven`, `ARCH_NL_NCN` (`f3c40a82`), `kaarten.flevoland.nl`, RCE CHO SPARQL | `CC0` / sin licencia / inaccesible | `53990` solo distribuye un PNG; `ARCH_NL_NCN` sin URL ni licencia en XML NGR; `kaarten.flevoland.nl` NXDOMAIN; RCE SPARQL *timeout* (15 s). |
| **Polonia** | `dane.gov.pl/1.4/datasets/592` (*Wykaz wraków statków morskich*) | `CC0 1.0` | XLSX de Gdynia (`52` filas): solo coordenadas y profundidades, **0 texto narrativo**. |
| **Bélgica / Flandes** | `inventaris.onroerenderfgoed.be`, `www.wrakkendatabank.be`, `data.gov.be` | *Modellicentie Gratis Hergebruik* / inaccesible | Solo `10` `wrak` / `2` `scheepswrak` en API y licencia flamenca distinta de CC BY/CC0; `wrakkendatabank.be` NXDOMAIN; `data.gov.be` *timeout*. |
| **Francia** | `data.gouv.fr` (`epave`), `Mérimée`, `data.culture.gouv.fr`, ARIADNE Inrap | `cc-by-sa` / `lov2` / `notspecified` | SHOM ya está en el repo (`CC BY-SA 4.0`); otros 2 sin licencia; `Mérimée` usa `lov2` (Licence Ouverte 2.0, distinta de CC BY/OGL/PD/CC0); `data.culture.gouv.fr` devolvió SPA HTML (574 B); Inrap solo `30` `épave` con URL propia. |
| **Italia** | `gna.cultura.gov.it`, `dati.beniculturali.it/sparql`, `dati.gov.it`, ARIADNE Fasti Online (`AIAC`) | Inaccesible / `CC BY 4.0` / **`CC BY-SA 4.0`** | GNA y `dati.beniculturali.it` *timeout*/`502`; Liguria *Archeologia Subacquea* con `url: ""` (ordenanzas de prohibición); *Rimozione relitti* son retiradas municipales de vehículos en Florencia; Fasti Online (`183` `shipwrecks`) es **`CC BY-SA 4.0`** y mayormente < 80 car. |
| **Alemania** | `govdata.de` (`wrack`, 12 resultados) | `dl-by-de/2.0` / auth | Solo BSH DUWHAS (ya bloqueado por autenticación) y estaciones de agua subterránea; además `dl-by-de/2.0` es distinta de CC BY. |
| **Otros UE/EEE** | España (ARIADNE CEIPAC), Portugal (`dados.gov.pt`), Chipre (`49f4f56b`), Malta (`haleconnect`), Islandia (`gatt.lmi.is`), Eslovenia (`eVRD` 2018), Croacia, Grecia, Rumanía, Suiza (`Archäologie Schweiz`), `graphdb.ariadne.d4science.org` | Varias / sin licencia | Sin conjuntos abiertos sustanciales con narrativas: CEIPAC `0` `pecio`; PT `2` `notspecified`; CY `dists=[]`; MT áreas de conservación; IS solo visores; SI `license_id` en blanco; HR/RO 0 resultados CKAN (ARIADNE RO `6` informes de campo); GR 404; CH `2` registros; GraphDB *timeout*. |

---

## 5. Reproducibilidad, archivos creados y recibos SHA-256

### Scripts creados (únicos archivos nuevos rastreables además de este informe)

- [pipeline/extra_eu/acquire.py](../../pipeline/extra_eu/acquire.py) — Descargador reproducible con cachés por SHA-256, puerta estricta de licencia por registro, partición espacial adaptativa para Unpath'd Waters y límite duro de 1 GiB.
- [pipeline/extra_eu/audit.py](../../pipeline/extra_eu/audit.py) — Auditoría forense en solo lectura (escribe `data/raw/extra_eu/AUDIT_SUMMARY.json` sin emitir coordenadas de pecios).

Comandos de reproducción:
```bash
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python pipeline/extra_eu/acquire.py
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python pipeline/extra_eu/audit.py
```

### Manifiesto de archivos en `data/raw/extra_eu/` (ignorado por Git)

Manifiesto completo en [MANIFEST.json](../../data/raw/extra_eu/MANIFEST.json) (37 archivos, `16.964.626` bytes de carga útil; `16.979.763` bytes con sidecars `.meta.json`).

#### Datos descargados (segregados por licencia)

| Ruta relativa | Licencia | Registros | Bytes | SHA-256 |
|---|---|---:|---:|---|
| `uk_england_nmhr_unpathd/nmhr_ogl3.jsonl.gz` | `OGL-UK-3.0` | 50.679 | 13.968.071 | `03e79e8d41483b634b237bc8be51bca80a032b7326a25a59611b91faa4ef18c8` |
| `nl_dans_scheepswrak/dans_ccby4.jsonl.gz` | `CC-BY-4.0` | 917 | 997.841 | `cec4fdaabc2d2bec83b9b207b8712bbfe4e754e135f669f38842ee9d14bf772f` |
| `uk_ads_unpathd_ccby/ads_wrecks_ccby4.jsonl.gz` | `CC-BY-4.0` | 306 | 214.026 | `4f496c0f1bc328eaa62ca33c9f7e7fe0c53d7448d502fa18fe9cbe75d62f5ece` |
| `se_raa_ksamsok_offshore/offshore_fartygs_cc0.jsonl.gz` | `CC0-1.0` | 545 | 140.152 | `5f0abe250b45ca68a83ed7f60b9684631f2c82a5727b800ff79de87cfc36ce36` |
| `se_raa_ksamsok_offshore/stockbat_fyndplats_cc0.jsonl.gz` | `CC0-1.0` | 358 | 101.032 | `35b97db628a6d3d628619f0ac6862fb5263bd142c32135497d245beaa07b40f5` |
| `nl_dans_scheepswrak/dans_cc0.jsonl.gz` | `CC0-1.0` | 42 | 72.275 | `ff1f8f8a5d43ba759d9f84e0e40b85995d0570b430dd1e0fdb4d50c5a4fbbed0` |
| `uk_ads_unpathd_ccby/ads_wrecks_ccby3.jsonl.gz` | `CC-BY-3.0` | 1 | 2.079 | `70607a3c1760b074ab202a64570934f62de04c1deb373064493779c851747db2` |

#### Evidencia legal y de restricciones (27 archivos en `evidence/` + 3 `summary.json`)

| Ruta relativa | Bytes | SHA-256 |
|---|---:|---|
| `evidence/dk_slks_rettigheder_til_data.html` | 317.190 | `8accfbd084276e323e475c90c49fce413c73548da652fd9bed05e369deea74b1` |
| `evidence/dk_slks_kulturarvskortet_migration.html` | 316.518 | `206305ea603c4a7ff94b2a69f7fb2c2bfa4b7c6a692b0f9f9fbf0cd1280368ba` |
| `evidence/dk_data_europa_ff.json` | 12.203 | `80b324fa4ec263a87febc3766fb06a5803172e64fe1c6df09dd0feed99cb3157` |
| `evidence/dk_data_europa_alle_fortidsminder.json` | 35.343 | `e074ccc71fca8d0a7e9f5a1d3be2a3a2dc4c50c7e1739257421a3956120952f5` |
| `evidence/sc_hes_portal_terms.html` | 21.230 | `67cff10b443155c17d83f598d2388e2d662a5ac8c59cf85f1067f436d42a4b6b` |
| `evidence/sc_hes_atom_service.xml` | 32.221 | `7d3f1476816b707f77a496c8797cc911e0c134005b07cd418d097ae9b9094998` |
| `evidence/sc_spatialhub_her.json` | 19.440 | `49c683e0d8393ea9a9f7244c1b150d5d4261e8757fc2d76b4219f968331aca6e` |
| `evidence/sc_datagovuk_canmore.json` | 6.096 | `a7a11d82dcf723a00c10d43061459190e268bf96d4ddf11cb7b3ac404b594c85` |
| `evidence/no_geonorge_oapi_47c7e832.json` | 13.197 | `01d98ecb846cdb1ea76217d12fa09175471936baebaf2cf70da7c1f2e1635327` |
| `evidence/no_geonorge_wfs_247e750b.json` | 8.129 | `9948c420d779b35315caebe20efd60468fc43712eaa0cf37d6537cb13de796a6` |
| `evidence/no_geonorge_brukerminner_bb9d0ad5.json` | 7.807 | `d03cff38bfc03f0bc9421ba87204d7e06a87f168cfd3222d08291c9cda27e376` |
| `evidence/no_ra_openapi_lokaliteter.json` | 226.038 | `c08428dd788d2811c587be6b61f37c3b6cf3b835ba5090665e57b8512d750e09` |
| `evidence/no_ra_openapi_kulturminner.json` | 151.183 | `03641cf5807e17c5b1e22082f97ec547e1cafce293d87e0580a71097f4fa9e7b` |
| `evidence/no_ra_openapi_brukerminner.json` | 138.833 | `c8f785d3f0b057998ab24e6aff38ff24a10e3a7b7b6decff944c435f8eab9287` |
| `evidence/no_kulturminnesok_om.html` | 46.622 | `693b0bed6d26387529fd96304a5dcda59d9a19224e5b034b1af331afeba770c9` |
| `evidence/uk_datagovuk_nmhr.json` | 4.535 | `301fd7fbda9dd15bbe36d2cbef7327f4f5deb459a1a5bf4f87178419d931f658` |
| `evidence/uk_medin_iso_nmhr_d6c7b0af.xml` | 26.627 | `0032663e99e57caac2798ad47cf79c39f38013a0ed2ec8116724941f6346c674` |
| `evidence/uk_ads_terms_of_use.html` | 56.885 | `55f391dff725c5a937cd0b8a8773b272d290f644b4075b69378eaeab13e05836` |
| `evidence/unpathd_he_parent_033cb2b6.json` | 8.343 | `d45fcdd6cf0053d0595a89da47a25b56efa31ebb61a33fb96d984695af038e04` |
| `evidence/unpathd_global_aggregations.json` | 4.891 | `e7815a68adceb348fd77ccf9e346aff4c43d82cdecee31175c67e37089b454ff` |
| `evidence/unpathd_wrecks_sites_aggregations.json` | 4.437 | `ae4258816a1746476af00487864e4683002837f0eec55cfb8ebc551348f4b61a` |
| `evidence/se_ksamsok_offshore_license_facet.xml` | 610 | `699392832b40d0f8f85500038301ad1e421c8db5f7696c7428d39c144d772e8d` |
| `evidence/se_ksamsok_stockbat_license_facet.xml` | 598 | `659e9cf153e5ac307accaf1caee230a50b14ddb023c64a5cd91741f87070025e` |
| `evidence/nl_dans_facets_scheepswrak.json` | 332 | `32d97b1c6339bc36598243ae466e9957da4fbd84a1522642472f194877404f1b` |
| `evidence/nl_dans_facets_scheepswrakken.json` | 333 | `3c886c8d56ea419efe4c665580e458e3845adb1e1b45a762333212a42253c129` |
| `evidence/nl_dans_facets_shipwreck.json` | 280 | `a21476dd15b032ad5fd3b831d7a50f0d074a52d3554db83f7be4a94b6b732398` |
| `evidence/nl_dans_facets_wrak.json` | 331 | `ac51b14fd39a350c163105176d599795e8c66192b34c04f11c308487069fc5cc` |
| `uk_england_nmhr_unpathd/summary.json` | 3.875 | `6c9030810cb221dea123989deb832102acdf3a24f718eda04e984256f1e7c6de` |
| `nl_dans_scheepswrak/summary.json` | 3.248 | `74a2732481ea7bfe36bdc98420254529962eb5947728e1992e3d5041a4338b50` |
| `uk_ads_unpathd_ccby/summary.json` | 1.775 | `987fbe4b62be3cbabb3c491072a816916e9facaf71f05a605dc54679e7586adc` |

*(Los ficheros auxiliares `MANIFEST.json`, `AUDIT_SUMMARY.json` y los `.meta.json` se generaron en `data/raw/extra_eu/` y quedan fuera de Git.)*

---

## 6. Requisitos previos antes de cualquier futura integración en producción

1. **NMHR (`OGL-UK-3.0`):** (a) Confirmar con criterio legal/editorial la coexistencia entre el Elemento 21 ISO (`OGL v3.0`, replicado en 50.679/50.679 registros hijos) y el Elemento 20 ISO (`heritagegateway.org.uk/gateway/termsandconditions/`, HTTP 403 aquí); (b) descomillar y retirar `Summary: `, normalizar `title == "null"` a `NULL`; (c) filtrar estrictamente `wreck_vessel` (excluir `aircraft`, `fishermens fastener`, presas/baterías y estructuras costeras de `other_vessel_site`); (d) etiquetar los puntos en clústeres repetidos como `position_quality = generalized` y excluirlos del entrenamiento espacial y del enlace fino; (e) aplicar revisión ética/legal sobre las `110` fichas con menciones a `PMRA 1986` / `PWA 1973` / *war grave* y los `52` ID numéricos coincidentes con `UKHO`.
2. **Suecia RAÄ offshore (`CC0-1.0`):** Lista para admisión tras revisar `L1934:4248` (etiqueta de estado) y `L2024:107` (cita a *Vragguiden*). Mantener `stockbat_fyndplats_cc0.jsonl.gz` fuera del conjunto de naufragios marítimos (o en tabla separada de embarcaciones interiores, siempre retirando el aviso estándar de RAÄ).
3. **UK ADS (`CC-BY-4.0` / `CC-BY-3.0`):** Excluir las `37` fichas con menciones a `wrecksite`/`uboat.net`, las `106` con la plantilla genérica MADU, las `6` con Wikipedia y las que no correspondan a embarcaciones (`other_vessel_site` tipo muelles); revisar las `8` menciones `PMRA`/`PWA`; preservar atribución por creador y comprobar si la versión `CC-BY-3.0` (`1` ficha) encaja en `pipeline/admission.py`.
4. **Países Bajos DANS (`CC-BY-4.0` / `CC0-1.0`):** Mantener el filtro estricto (excluir los `367` sondeos terrestres y `39` aeronaves); reproyectar los `39` puntos desde EPSG:28992 (`RD (in m.)`) a WGS84; enrutar los `500` registros sin punto (`499` `CC-BY-4.0` + `1` `CC0-1.0`) a `satellites/unlocated.parquet` (o enlazarlos por código de parcela solo con una fuente compatible en licencia, nunca copiando coordenadas ni textos de `MaSS` CC BY-SA 4.0).
5. **Cumplimiento ético (cero expolio):** Todas las fuentes descargadas corresponden a catálogos patrimoniales públicos preexistentes, no a anomalías batimétricas nuevas. No se incluyeron coordenadas en este informe ni se modificó `data/restricted/`.
