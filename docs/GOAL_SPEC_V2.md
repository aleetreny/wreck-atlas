# GOAL_SPEC_V2.md — Fase 1B: Expansión Real en GPU (Modal/Daytona), Catálogo Unificado y Cierre Product-Ready (`wreck-atlas`)

Este documento actualiza y prevalece sobre `docs/GOAL_SPEC.md` en todo lo relativo a licencias de fuentes públicas sin etiqueta explícita, uso real de cómputo en la nube (Modal y Daytona), fuentes batimétricas alternativas a UKHO CHP, niveles editoriales (`tier 1`) y criterios de cierre autónomo.

**Estado base heredado (15 dic 2026, tras run ordinal 2 en `1befa61`):**
- Catálogo: 22 fuentes admitidas, 135.933 observaciones → 123.676 entidades (`tier 1`: 100; `tier 2`: 50.065; `tier 3`: 73.511).
- NLP: 64.797 narrativas procesadas con regex + Qwen3 4B cuantizado local → 2.136 rutas completas.
- Espacial: H3 r2–r5, XGBoost+effort AUC `0,9592` vs. LGCP `0,9484`.
- MBES: ~8.700,55 km² evaluados (321 teselas BlueTopo + ~15 ZIPs INFOMAR + 6 encuestas Australia + 1 proyecto UK EA `PM_1531`), 2.972 viñetas reales, LOBO `237/1.242` (`19,08 %`) a 100 FP / 1.000 km².
- Privacidad: 22 expedientes privados en `data/restricted/dossiers/queue/` (`0700/0600`, 0 fugas).
- **Modal gastado:** **`$0,02244843 USD`** (quedan **`$34,97755157 USD`** de los `$35,00`).
- **Disco libre en el Mac:** **~86 GiB libres** (91 % ocupado). **Regla dura: mantener siempre ≥ 30 GiB libres en el Mac.**

---

## 1. Decisiones Directas de Alejandro (Obligatorias)

### 1.1 Política de licencias: presunción de disponibilidad abierta en fuentes públicas sin etiqueta explícita
- **Ya NO descartes ni ocultes** conjuntos de datos públicos (gubernamentales, hidrográficos, académicos o museísticos) simplemente porque carezcan de cabecera explícita `CC BY` / `OGL` / `PD` o porque sean `share-alike` / `distinct_license`.
- Mantén **ambas vistas/banderas en cada fila** para permitir filtrado instantáneo antes de cualquier lanzamiento comercial:
  - `license_status`: uno de `verified_open`, `share_alike`, `presumed_open_unlabeled`, `distinct_license_review`, `nc_nd_restricted`, `enrichment_only`.
  - `core_strict_open`: booleano (`true` solo para `OGL/PD/CC-BY/CC0` verificados; mantiene limpia la vista estricta `GlobalWrecks-Core`).
  - `license_raw`, `attribution` y `source_url` obligatorios en toda observación/entidad.
- **Catálogo principal de producto (`GlobalWrecks-Unified`):** debe integrar y fusionar **todo lo ya descargado en `data/raw/`** que quedó fuera o aislado:
  1. `data/raw/catalog/oxrep.xlsx` (**OXREP**, 1.818 pecios antiguos; antes `rights_unresolved`).
  2. `data/raw/catalog/mass/` (**MaSS**, 2.586; `share_alike`).
  3. `data/raw/regional/fr_shom/` (**Francia SHOM**, 4.787; `share_alike`).
  4. `data/raw/regional/no_ra_kulturminner/` (**Noruega Kulturminner**, 3.722; `distinct_license`).
  5. `data/raw/regional/jp_jcg_msil/` (**Japón JCG MSIL**, 1.870; `rights_or_publication_review`).
  6. `data/raw/regional/gl_michigan_dnr/` (334), `gl_wisconsin_dnr/` (76), `gl_lake_ontario/` (44), `carib_bermuda/` (24), `es_galicia_ideg/` (20).
  7. `data/raw/extra_eu/uk_england_nmhr_unpathd/` (**50.679 registros / ~15.148 narrativas geo netas nuevas**), más `se_raa_ksamsok_offshore/`, `nl_dans_scheepswrak/`, `uk_ads_unpathd_ccby/`. **Importante:** marcar explícitamente las ubicaciones agrupadas de NMHR con `coord_precision="named_location"` y `record_kind="documentary"` para no confundirlas con coordenadas exactas de casco en el fondo marino.
  8. `data/raw/extra_na/` (`boem_alaska_pd` 6.368 sucesos, `ca_crhp_ogl`, `nhhc_danfs_gpo_pd`, `noaa_onms_pd`, `nps_shipwrecks_pd`): unificar sin perder narrativas, etiquetando `record_kind` (`wreck_site` vs `historical_event` vs `unlocated`) y `has_exact_coords`.
  9. **Nueva descarga ya lista en disco — `data/raw/regional/nz_linz/`:** **11 capas oficiales de LINZ Nueva Zelanda (412/412 registros, 100 % CC BY 4.0)** + `MANIFEST.json`. En `data/raw/regional/nz_linz/hulks/` hay **6 capas extra de *hulks* (13 registros)**: ingerirlas etiquetadas como `record_kind="hulk"` (separadas de naufragios hundidos en conteos de pecios).
  10. **Wikidata (`31.006` filas):** enriquecer entidades enlazadas y exponer registros verificados de pecios con coordenadas en la vista unificada (etiquetados como `wikidata`, con `is_primary_official=false`).
  11. **Revisión de `EXCLUDED_SOURCES.json` (regional y `extra_na`):** volver a revisar fuentes públicas accesibles sin login/WAF que se descartaron **solo** por falta de licencia explícita (p. ej. museos/bibliotecas/proyectos públicos abiertos) e incorporarlas como `presumed_open_unlabeled` siempre que **no** prohíban explícitamente la copia/acceso (respetar `Access Only` de BC y `Niet voor publieke doeleinden` de Flandes).
- **Límites duros que SIGUEN siendo inviolables:**
  - **PROHIBIDO** raspar o acceder a webs de pago/propietarias prohibidas (`wrecksite.eu`, `GMWD`, `uboat.net`).
  - **PROHIBIDO** saltarse logins, WAFs, CAPTCHAs, HTTP 401/403 o controles de acceso (`seabed.admiralty.co.uk`, `BSH DUWHAS`, etc.).
  - **PROHIBIDO** exponer o subir a Git coordenadas de `data/restricted/` (los 22+ expedientes de anomalías inéditas). Mantener permisos `0700/0600`, auditoría elipsoidal de exclusión y respetar UNESCO 2001 / UK PMRA 1986 / US SMCA.

### 1.2 Cómputo real: gastar el presupuesto de Modal (`$34,98` restantes) y usar Daytona si renta — PROHIBIDOS los modelos locales enanos
- **PROHIBIDO** usar modelos locales pequeños en el Mac para inferencia/entrenamiento serio (nada de Qwen3 4B cuantizado local, nada de ejecuciones SSL de juguete de 65 segundos).
- **Meta de uso real de Modal (`alejandrotreny100`):** aprovechar de verdad el presupuesto disponible (**objetivo de gasto real: ~$26–$32 USD**; cortafuegos duro para nuevos jobs GPU en **`$32,50 USD`**; **NUNCA superar `$35,00 USD` acumulados** incluyendo los `$0,02244843` ya gastados).
  - **Región Modal verificada:** usar **`region="us-east"`** (NO `"us-east-1"`, que falla en Modal).
  - **Almacenamiento en la nube:** usar **`modal.Volume`** / disco efímero de contenedores (o **Daytona**) para descargar y procesar las teselas multihaz crudas (BlueTopo, BAGs, EA, AusSeabed, INFOMAR, NZ). **NO** descargar decenas de GB crudos al Mac; traer al Mac solo artefactos compactos (Parquet, DuckDB, PMTiles, viñetas COG/PNG, perfiles JSON, pesos finales `.pt`/`.safetensors`, métricas).
  - **Daytona:** si las herramientas MCP o CLI de Daytona están disponibles y salen más rápidas/baratas para ETL CPU pesado, descargas masivas o almacenamiento temporal, úsalas (y limpia los sandboxes temporales al terminar). Si no están expuestas directamente en Codex, usa Modal CPU/GPU + Volumes (o apoya con subagentes).
  - **Ledger obligatorio:** actualizar `pipeline/MODAL_BUDGET_LEDGER.md` y `.json` antes y después de cada job en Modal (contrastando con la facturación real de Modal), siempre haciendo un piloto corto (`<$1`) para medir *throughput* y coste antes de lanzar cada batch grande.

### 1.3 UKHO CHP (`seabed.admiralty.co.uk`) deja de ser bloqueante — Pivote a fuentes abiertas masivas
- La descarga manual desde `seabed.admiralty.co.uk` no carga para el usuario y `datahub.admiralty.co.uk` no ofrece espejo abierto de los `HI*` (`total: 0` para `HI1580`).
- **NO te bloquees por UKHO CHP** ni intentes saltarte su login. Mantén `data/raw/ukho_chp/` y `data/interim/mbes/uk_footprints.json` como un *hook* opcional de 1 comando por si en el futuro se depositan archivos ahí.
- **Compensa y multiplica la cobertura con fuentes abiertas de alta resolución (0,5–4 m) sin login:**
  1. **UK Environment Agency / Defra (0,5–2 m, OGL v3.0):** `data/raw/uk_survey/ea_index_*.json` ya contiene **4.213 teselas en 65 proyectos** (**2.679 `COASTAL MULTIBEAM`** + **1.534 `RIVERINE MULTIBEAM`**) y antes solo se bajó 1 proyecto (`PM_1531`). Cruza **todas** las 4.213 teselas contra el catálogo británico e ingiere todas las que intersecten pecios (más fondo continuo representativo para LOBO/FROC en Reino Unido).
  2. **UK Channel Coast Observatory / Regional Coastal Monitoring (`coastalmonitoring.org`):** comprobar si hay DEMs multihaz costeros descargables directamente sin login.
  3. **NOAA BlueTopo + NOAA NCEI BAGs / S-102 (`s3://noaa-ocs-nationalbathymetry-pds`, 0,5–4 m, S3 anónimo):** escalar drásticamente en Modal `us-east` (`$0` egress) mucho más allá de las 321 teselas / 8.700 km² actuales (objetivo: **cubrir todas las teselas BlueTopo que intersecten pecios públicos + decenas de miles de km² de fondo continuo**, idealmente **50.000–100.000+ km²**, más **NCEI BAGs de 0,5–2 m** para viñetas de altísima definición de pecios icónicos).
  4. **Nueva Zelanda `s3://nz-coastal` (`https://nz-coastal.s3.ap-southeast-2.amazonaws.com/`, S3 anónimo):** verificado `200 OK` con 14 regiones y carpetas `dem_1m/` / `dem_2m/` (2024–2026). Comprobar primero si contienen batimetría sumergida real (elevaciones negativas / metadatos STAC) y cruzar contra los 412 pecios de `data/raw/regional/nz_linz/`. (Referencia adicional: `data/raw/regional/nz_linz/multibeam_catalog_index.json` con 59 modelos multihaz de LINZ.)
  5. **Irlanda INFOMAR (1–5 m):** ampliar mucho más allá de los ~15 ZIPs previos (`data/raw/mbes/ie_*.zip`).
  6. **Australia AusSeabed (`files.ausseabed.gov.au` / bucket público AWS, 0,5–4 m, CC BY 4.0):** ampliar mucho más allá de las 6 encuestas previas (`data/raw/mbes/au_*.zip`).
  7. **Barrido abierto adicional (opcional si rinde alto):** Noruega (Kartverket/Mareano), Francia (SHOM Litto3D/Bathyelli), Países Bajos (Rijkswaterstaat), Canadá (CHS NONNA-10), siempre por vías públicas oficiales sin login.

---

## 2. Plan de Expansión y Presupuesto Sugerido (Sobre los `$34,98` Restantes)

### Bloque A · Ingestión Unificada + Resolución de Entidades (`Splink` + LLM Adjudicator)
- Unificar todas las fuentes de la Sección 1.1 (`GlobalWrecks-Unified`) conservando `core_strict_open` y `license_status`.
- Re-ejecutar deduplicación `Splink` y **usar un LLM abierto fuerte en Modal** (o *embeddings* + LLM) para adjudicar los pares dudosos (`0,55 ≤ p < 0,95`), atacando especialmente la caída previa de F1 en Gales/UK/transferencia regional. Validar contra los benchmarks documentales/históricos existentes (`auckland`, `rulet_awois`, `rulet_ppw`, Irlanda, NI, Gales).

### Bloque B · Extracción NLP/LLM Masiva en GPU de Modal (~`$7–$11`)
- Sustituir por completo la pasada local de Qwen3 4B cuantizado.
- Lanzar en Modal GPU (**H100 / A100-80GB / L40S con `vLLM` + salida JSON guiada/estructurada**) un modelo abierto potente **27B–72B** (p. ej. `Qwen/Qwen2.5-72B-Instruct-AWQ` o `FP8`, `Qwen/Qwen3-32B`, o `google/gemma-3-27b-it` — elegir el mejor tras un piloto de 500 narrativas `<$0,50`).
- Procesar **TODAS las narrativas distintas** (las 64.797 previas + las ~15.148 netas nuevas de NMHR + MaSS + SHOM + Noruega Kulturminner + Japón JCG + OXREP + NZ LINZ + BOEM Alaska + `extra_na` + `extra_eu` → objetivo ~85.000–100.000+ narrativas).
- Extraer con rigor (esquema estricto + `confidence` + citas/evidencia breve cuando aplique):
  `origin_port`, `destination_port`, `intermediate_ports`, `year_built`, `shipyard`, `build_city`, `owner`, `nationality_flag`, `vessel_type`, `propulsion_type`, `hull_material`, `tonnage`, `length_m`, `engine_hp`, `cause_primary`, `cause_secondary`, `attacking_vessel`, `event_or_storm_name`, `lives_lost`, `survivors`, `crew_count`, `cargo_category`, `cargo_detail`, `ppw_risk_proxy`, `historical_significance`, `concise_summary_en`.
- Pasar un **control de consistencia / juez LLM** (2.ª pasada sobre muestra estratificada y/o casos de baja confianza) y medir precisión/recall frente a `auckland`, `rulet_awois` y `rulet_ppw` (demostrando mejora clara sobre Qwen3 4B local).
- Mejorar el geocodificador de puertos (alias históricos, puertos coloniales, abrev. UKHO/NOAA) para multiplicar el grafo **`origin → wreck → destination`** muy por encima de las 2.136 rutas previas.

### Bloque C · Batimetría Multihaz Masiva + `BathyWreck-Bench` + Galería Real (~`$4–$6` CPU/Modal Volumes)
- Ejecutar ingestión y recorte directamente en Modal (`us-east`) sobre las fuentes de la Sección 1.3.
- Ensamblar **`BathyWreck-Bench` v2** multicuenca con:
  - *Centroid snapping* sobre prominencia LRM (documentando el desplazamiento y conservando intactas las coordenadas originales del catálogo).
  - Tensores `float32` multicanal (LRM, BPI/TPI multiescala, pendiente, curvatura, rugosidad, *hillshades* multi-azimut, incertidumbre vertical y *backscatter* cuando exista).
  - Minado de negativos difíciles reales (rocas, dunas submarinas, cables, arrecifes, costuras de franja).
  - **250.000–1.000.000+ recortes reales de fondo marino continuo** para preentrenamiento SSL.
- Generar **viñetas batimétricas reales** (COG + PNG *hillshade*/LRM + perfil transversal métrico JSON + malla de altura compacta lista para 3D web) para **TODOS los pecios públicos cubiertos** (objetivo: **5.000–15.000+ viñetas** frente a 2.972 antes).

### Bloque D · Entrenamiento Real en GPU de `SeafloorSSL` + Detector `float32` (~`$12–$16`)
- Sustituir la corrida de 65 segundos por **preentrenamiento autosupervisado real** en GPU (A100/H100/L40S, horas de entrenamiento con *checkpointing* periódico en Modal Volume, p. ej. MAE / ConvNeXtV2 FCMAE / DINOv2-style sobre `float32` multicanal).
- Afinar y comparar detectores modernos `float32` (p. ej. ConvNeXtV2 / Swin / ResNet50-FPN / UNet++ / arquitectura multiescala parche+contexto + *ensemble* calibrado con *hard-negative mining*).
- Evaluar honestamente con **Leave-One-Basin-Out (LOBO)** y **curvas FROC (`Recall` vs. `FPs / 1.000 km²` en fondo continuo)** incluyendo la transferencia a UK EA (65 proyectos), Irlanda, Australia y NZ (si aplica).
- Objetivo: mejorar de forma sustancial y verificada la sensibilidad LOBO frente al baseline previo (`19,08 %`, 237/1.242 a 100 FP / 1.000 km²), manteniendo **todos** los candidatos nuevos no cartografiados aislados en `data/restricted/` (con verificación elipsoidal completa de 0 fugas).

### Bloque E · Modelo Espacial «El Océano Invisible» v2 (~`$0–$2`)
- Re-entrenar sobre el catálogo unificado expandido (con las nuevas fechas y causas extraídas por el LLM de 27B–72B y las nuevas regiones OXREP/NMHR/SHOM/MaSS/LINZ/Kulturminner/JCG).
- Comparar `XGBoost + effort`, **Thinned LGCP (`λ_obs = λ_true × p_detect`)** y un modelo neural/bayesiano calibrado (en GPU si aporta). Exportar mallas H3 r2–r5 con incertidumbre, `blindspot_score`, explicabilidad y **capas por época histórica** (Antigüedad, Vela, Vapor/Industrial, WWI–WWII, Moderno) + riesgo PPW.
- Re-evaluar el *holdout* temporal aprovechando las nuevas fechas/fuentes.

### Bloque F · Arreglo de `tier 1`, Empaquetado Backend y Auditoría Final
- **Rediseñar la jerarquía editorial** (antes `tier 1` solo tenía 100 barcos porque exigía simultáneamente origen, destino, año, eslora, bandera, causa y víctimas al 100 %):
  - Calcular un `richness_score` continuo (0–100) + *facets* booleanos (`has_mbes_vignette`, `has_complete_route`, `has_narrative`, `has_photo`, `has_3d_model`, `core_strict_open`, `has_exact_coords`, `is_flagship_complete`).
  - **`tier 1` (Museo / Destacados):** objetivo **3.000–15.000+ pecios** genuinamente ricos (p. ej. nombrados + año/época + narrativa sustancial O viñeta batimétrica real O ruta completa O alta riqueza de atributos), para que la web tenga miles de fichas espectaculares (y que los ~100–1.000 ultra-completos queden marcados con `is_flagship_complete=true`).
  - **`tier 2` (Documentados)** y **`tier 3` (Masa Oceánica / Registro Básico)** bien calibrados y documentados.
- Reconstruir todo `data/processed/` (Parquet/GeoParquet, DuckDB indexada, PMTiles por niveles, rutas, H3, Columna Abisal 1:1, galería MBES real, modelos 3D abiertos, hashes SHA-256) y actualizar `docs/FRONTEND_DATA_CONTRACT.md`.
- **Dos veredictos separados en `research/audits/FINAL_COMPLETENESS_AUDIT.md`:**
  1. `product_backend_ready`: **`true`** cuando todo lo autónomo (datos unificados, LLM 27B–72B, MBES masivo, SSL/detector GPU, H3, `tier 1` editorial, `data/processed/`, `FRONTEND_DATA_CONTRACT.md`, 0 fugas de `data/restricted/`, Modal `≤ $35`, tests verdes, disco Mac `≥ 30 GiB` libres) esté completo. **NO marcar `NO-GO` por falta de anotación humana o de UKHO CHP.**
  2. `academic_human_gold_certified`: `pending_human_review` hasta que Alejandro anote manualmente los paquetes ciegos (mantenerlos actualizados y listos en `research/`).

---

## 3. Reglas Inalteradas de Alcance y Orquestación
- **CERO frontend / UI / CSS** en `web/`.
- **CERO redacción de papers ni manuscritos.**
- **Subagentes concurrentes máximos** (tras llamar `orchestrator_capabilities`):
  - Máximo **2** Antigravity simultáneos, **EXCLUSIVAMENTE** `providerInstanceId: "antigravity_antigravity_lex"`, `model: "gemini-4-neon"`, `options: { "thought_level": "xhigh" }` (PROHIBIDO `gemini-4-carbon`).
  - Máximo **1** GPT extra simultáneo (`providerInstanceId: "codex"`, `model: "gpt-6.3-astra"`).
- **Git:** `git ls-files data` debe seguir siendo `0`. Commits limpios en `main` con todo el código, auditorías, ledgers y contratos. Al terminar, si `gh` falla por TLS en macOS, dejar todo commiteado limpiamente (y no imprimir jamás tokens).
