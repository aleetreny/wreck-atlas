# AGENTS.md — Contexto Maestro y Protocolo para Agentes (`wreck-atlas`)

Este repositorio aloja el ecosistema **WreckAtlas / GlobalWrecks / BathyWreck-Bench** de **Alejandro Treny**: un proyecto de **Triple Salida** que combina (1) el mayor dataset abierto y citable de naufragios históricos del mundo, (2) innovación científica real en Estadística Espacial + Machine Learning / Computer Vision sobre batimetría multihaz (MBES), y (3) un atlas web interactivo de nivel museo que **NO parezca generado por IA**.

---

## 1. Mapa de Lectura Obligatoria para Cualquier Agente

Lee los documentos en este orden antes de proponer arquitectura, descargar datos o escribir código:

1. `README.md` — Visión ejecutiva, arquitectura modular y resumen de los 3 frentes.
2. `docs/CONTEXTO_Y_VISION.md` — ADN de producto de Alejandro (*web de banderas* + *FireScope 3D*), decisiones de diseño editorial anti-*AI slop* y cómo el ML alimenta silenciosamente la web.
3. `docs/AUDITORIA_COMPETITIVA.md` — Estado real de competidores (Ronda 1 + Ronda 2 adversarial, incluyendo `wrecksite.eu`, `offshoredataatlas.com` y el lanzamiento reciente de Tristan Hotham el 31 oct 2026).
4. `docs/FUENTES_Y_DATOS_VERIFICADOS.md` — Inventario verificado en vivo de catálogos abiertos (UKHO OGL, EMODnet WFS, NOAA AWOIS/ENC, OXREP, MaSS, INFOMAR, AUCHD, Wikidata) y batimetría MBES abierta (NOAA BlueTopo AWS S3, UKHO CHP, INFOMAR, AusSeabed, GEBCO_2026 TID) + trampas reales detectadas.
5. `docs/ARQUITECTURA_ML_Y_PAPERS.md` — Especificación técnica de los 3 ángulos publicables (Dataset `Splink`+LLM, Proceso Puntual Adelgazado LGCP con GEBCO_2026 TID, y `BathyWreck-Bench` + `SeafloorSSL`) + matriz de asignación de cómputo (CPU vs. Modal vs. clúster GPU UCL CS).
6. `docs/PROTOCOLO_ETICO_Y_LEGAL.md` — **LECTURA CRÍTICA OBLIGATORIA:** Convención UNESCO 2001, *UK Protection of Military Remains Act 1986*, *US SMCA / NHPA §304*, separación de licencias (OGL/PD/CC-BY vs. CC BY-SA) y protocolo de divulgación coordinada de candidatos nuevos.
7. `docs/PLAN_VALIDACION_SEMANA_1.md` — Plan Go/No-Go de 7 días con umbrales cuantitativos exactos antes de escalar.
8. `research/00_literature_and_ml_audit.md` — Informe íntegro de auditoría científica/literatura con las 30+ referencias verificadas (DOIs, arXiv IDs, métricas exactas).
9. `research/01_comparative_decision_context.md` — Comparativa maestra frente al proyecto hermano `pharos-atlas` (Faros Históricos).

---

## 2. Reglas Operativas y Estándar Científico

1. **Estándar Red-Team Anti-Inflación:** Nunca afirmar superioridad de un modelo ni declarar descubrimientos sin validación rigurosa:
   - En **NLP / `Splink`**: reportar Precisión/Recall/F1 contra un conjunto dorado anotado a mano (mín. 200–500 muestras estratificadas).
   - En **Predicción Espacial (LGCP)**: usar validación por bloques espaciales y *holdout* temporal sobre hallazgos post-2015 en zonas recién barridas por multihaz; nunca confundir densidad observada con peligrosidad real.
   - En **Computer Vision MBES**: prohibido presumir de `mAP` en recortes balanceados como única métrica; reportar siempre **Leave-One-Basin-Out** y curvas **FROC (Recall vs. Falsos Positivos por 1.000 km² de fondo marino continuo)**.
2. **Regla Ética y Legal Inviolable (Cero Expolio):**
   - **NUNCA** subir a GitHub, incluir en un paper público ni mostrar en `web/` coordenadas precisas de anomalías o pecios candidatos **no cartografiados previamente**.
   - Todo candidato nuevo vive exclusivamente en `data/restricted/` (ignorado por Git) y se gestiona mediante el protocolo de divulgación coordinada (Zenodo Restricted + UKHO / Historic England / NOAA OCS / SHPOs / arqueólogos de UCL o Southampton).
   - No mezclar textos CC BY-SA (Wikipedia) en la tabla principal OGL/PD/CC-BY sin capa de licencia separada para evitar contaminación *share-alike*.
3. **Separación Estricta de Capas:**
   - `research/` → Auditorías bibliográficas, notas experimentales, validación científica y manuscritos (en subcarpetas fechadas/por oleada).
   - `pipeline/` → Descarga reproducible, limpieza, `Splink`, extracción LLM, modelos espaciales LGCP, preentrenamiento SSL y detección MBES (con hashes SHA-256 de artefactos).
   - `web/` → Atlas interactivo estático (PMTiles + Parquet / DuckDB-WASM + COG estáticos en Cloudflare Pages/R2). **No diseñar ni tocar `web/` durante las oleadas científicas iniciales** salvo que Alejandro lo pida explícitamente. Cero GPUs en producción.
4. **Cero Citas Alucinadas:** Toda referencia académica, URL, DOI o conteo de dataset debe haber sido verificado en vivo.
5. **Entorno de Cómputo Disponible (usar con cabeza, no por inercia):**
   - **Local (CPU):** Python 3.12 científico compartido en `/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python` (suficiente para `Splink`, DuckDB/Polars, pre-filtrado topográfico clásico y preparación web).
   - **Modal (serverless GPU/CPU):** CLI configurado bajo perfil `alejandrotreny100`. Ideal para fan-out paralelo en `region="us-east"` (ojo: Modal rechaza `"us-east-1"`) junto al bucket AWS S3 de NOAA BlueTopo (`$0` de transferencia de datos; registrar siempre el coste real).
   - **Clúster de GPUs de UCL Computer Science (A100/H100):** Ideal para preentrenamiento autosupervisado (`SeafloorSSL`), ejecución de LLMs abiertos 27B–72B (`vLLM`, coste `$0` en APIs, 100 % reproducible) y procesos puntuales bayesianos/neurales pesados.
   - **Potencial de colaboración académica inmediata:** UCL Institute of Archaeology y grupo de arqueología computacional de la Univ. of Southampton (Fraser Sturt / Cal Pols / Alexandra Karamitrou).

---

## Entrega 1B · 15 de diciembre de 2026

| Vista | Observaciones | Entidades | Sitios | Museo | Rutas | Viñetas |
|---|---:|---:|---:|---:|---:|---:|
| Unified | 243.293 | 208.094 | 130.463 | 13.512 | 9.886 | 11.659 |
| Core | 159.839 | 145.464 | 98.801 | 11.140 | 5.830 | 10.765 |

La galería compartida cubre 8.104 entidades. 8.434 viñetas proceden exclusivamente de multihaz. Core se reconstruye con las observaciones de licencia abierta verificada. Hay grupos con miembros de varias licencias. Las dos vistas se solapan.

El paquete de `data/processed/` contiene 46.736 archivos y 2.863.635.354 bytes, incluidos los dos índices raíz.

| Índice | SHA-256 |
|---|---|
| `manifest.json` | `c52db8d08d95a6655a082448e989def2d6fc582a59bd867822709df4cf7c8ecb` |
| `SHA256SUMS` | `8d6bf93d3bd0dcc83eaeef3ac677a3bfc8173dfa4e51e59fa6fab37139d917dc` |

Consultar [el contrato](docs/FRONTEND_DATA_CONTRACT.md), [la auditoría](research/audits/FINAL_COMPLETENESS_AUDIT.md) y [los comandos de comprobación](pipeline/phase1b/README.md). Git conserva los programas y las evidencias agregadas. Los datos, los pesos y los paquetes de anotación se conservan en la copia local. La preparación del backend no autoriza publicar el catálogo mixto ni realizar prospección automática.

Para una fase web autorizada por Alejandro, empezar por el contrato, validar los archivos locales y leer las vistas de consumo. No ejecutar de nuevo la ingestión, el entrenamiento, el generador de 1A ni la promoción para consultar los datos. Modal tiene 32,50678777 USD conciliados y cero reservas. El cortafuegos impide nuevos trabajos GPU. Los recursos temporales de Modal y Daytona se eliminaron. La interfaz queda fuera de la fase 1B.

---

## Edición pública 1.0.0 · 17 de diciembre de 2026

Alejandro autorizó la [carta ampliada](https://aleetreny.github.io/wreck-atlas/) con créditos y avisos y el [depósito Core](https://doi.org/10.5281/zenodo.25254271). El repositorio sigue privado. La carta incluye 187.231 fichas, 76.370 de ellas dibujadas. El DOI corresponde a las 145.464 entidades de Core sin posiciones individuales. Para trabajar en la carta, consultar la [guía web](web/README.md) y conservar la separación de licencias. La publicación de Pages usa el manifiesto de la versión y un flujo manual. El backend completo, sus datos de trabajo y los candidatos privados quedan excluidos.

## 3. Mandato histórico de la fase 1 · Backend, datos y modelos

Los límites de presupuesto y protección del patrimonio se mantienen. Las restricciones de interfaz que siguen se aplicaban a las oleadas científicas iniciales.

- **Alcance estricto de esta fase:**
  - **SÍ hacer (al 100 %):** revisión extra de literatura/novedad (para descubrir datasets, covariables, métodos y huecos no cubiertos), descarga masiva e ingestión completa de todas las fuentes abiertas de internet, resolución probabilística de entidades (`Splink`), extracción NLP/LLM sobre narrativas históricas, modelo espacial global de peligrosidad/sesgo (LGCP + GEBCO_2026 TID), entrenamiento y evaluación completa de modelos de Computer Vision sobre batimetría multihaz abierta (`BathyWreck-Bench` + `SeafloorSSL` / detector multicanal `float32` + FROC `FPs/1000 km²`), auditorías intermedias recursivas y **empaquetado de todos los artefactos backend listos para enchufar la web** (Parquet / GeoParquet / PMTiles / DuckDB / JSON indexes / viñetas COG / manifiestos SHA-256).
  - **NO hacer todavía:** **CERO frontend / diseño de interfaz / CSS / componentes en `web/`** (solo dejar el contrato de datos y artefactos backend listos para construir la web después, como en *flags*, *where-the-science-goes*, *arraigo* y *FireScope 3D*).
  - **NO hacer todavía:** **CERO redacción de papers ni manuscritos académicos** (el objetivo principal es construir las mejores bases de datos y modelos entrenados del mundo listos para el producto; la revisión extra de literatura sirve para mejorar ciencia, fuentes y modelos, no para redactar un manuscrito).
- **Actualización activa (Fase 1B · `docs/GOAL_SPEC_V2.md`):** prevalece `docs/GOAL_SPEC_V2.md` para (a) presunción de disponibilidad abierta en fuentes públicas sin cabecera de licencia explícita (unificando en `GlobalWrecks-Unified` con columnas `license_status` + `core_strict_open`, manteniendo siempre prohibidos `wrecksite.eu`/`GMWD`/`uboat.net` y cualquier bypass de login/WAF), (b) uso obligatorio de Modal GPU (`region="us-east"`, objetivo ~$26–$32, cortafuegos GPU en `$32,50`, tope duro `$35,00`) y Daytona si renta — **prohibidos los modelos locales enanos (nada de Qwen3 4B local)** — procesando rasters crudos en Modal Volumes / Daytona para mantener **≥ 30 GiB libres** en el Mac, (c) pivote a fuentes multihaz abiertas masivas (UK EA 4.213 teselas, NOAA BlueTopo/NCEI BAGs, INFOMAR, AusSeabed, `s3://nz-coastal`) sin bloquearse por UKHO CHP, (d) ingestión de `data/raw/regional/nz_linz/` (412 pecios CC BY 4.0 ya descargados), y (e) rediseño editorial de `tier 1` + separación entre `product_backend_ready` y `academic_human_gold_certified`.
- **Presupuesto estricto en Modal:** **MÁXIMO $35,00 USD totales** para todo este repositorio (`alejandrotreny100`). Prohibido superarlo bajo ningún concepto. Mantener un registro acumulativo obligatorio en `pipeline/MODAL_BUDGET_LEDGER.md` antes y después de cada job en Modal (coste estimado antes, coste real al terminar, saldo restante). Usar `region="us-east"` (no `"us-east-1"`). Cortafuegos duro GPU en `$32,50` acumulados.
- **Límite estricto de subagentes concurrentes (via `delegate_task` tras llamar `orchestrator_capabilities`):**
  - Máximo **2 agentes Antigravity simultáneos**, EXCLUSIVAMENTE con **`providerInstanceId: "antigravity_antigravity_lex"`, `model: "gemini-4-neon"`, `options: { "thought_level": "xhigh" }`** (PROHIBIDO usar `gemini-4-carbon` ni bajar de `xhigh`) para extracción masiva de internet, APIs, descargas, limpieza y optimización.
  - Máximo **1 agente GPT extra simultáneo** de la misma cuenta **Codex Noa** (`providerInstanceId: "codex"`, `gpt-6.3-astra`) para apoyo en ML, modelado, auditoría o ingeniería paralela.
- **Modo Goal y bucle recursivo obligatorio:** No dar por terminado el proyecto hasta completar el 100 % de las fuentes, modelos, métricas, auditorías intermedias de completitud/calidad/fugas y artefactos finales listos para frontend, con todo versionado y commiteado limpiamente (manteniendo `data/restricted/` y pesos/rasters pesados fuera de Git según `.gitignore`).
