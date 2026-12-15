# GOAL_SPEC.md — Especificación Completa de Ejecución Autónoma (Modo Goal · `wreck-atlas`)

Este documento amplía el objetivo `/goal` del hilo principal con el detalle completo de oleadas, auditorías intermedias, presupuestos y criterios de completitud al 100 %.

> **NOTA (15 dic 2026 — Fase 1B activa):** Leer también `docs/GOAL_SPEC_V2.md`, que actualiza y prevalece sobre este documento en política de licencias (`presumed_open_unlabeled` + `GlobalWrecks-Unified`), uso obligatorio de Modal GPU (`$34,98` restantes, `region="us-east"`, sin modelos locales enanos) y Daytona opcional, nuevas fuentes (LINZ NZ ya descargado, `s3://nz-coastal`, UK EA 4.213 teselas), desbloqueo de UKHO CHP y criterios de cierre (`product_backend_ready`).

---

## 1. Lectura Obligatoria Antes de Ejecutar
Lee íntegramente:
- `AGENTS.md` y `README.md`
- `docs/CONTEXTO_Y_VISION.md`
- `docs/AUDITORIA_COMPETITIVA.md`
- `docs/FUENTES_Y_DATOS_VERIFICADOS.md`
- `docs/ARQUITECTURA_ML_Y_PAPERS.md`
- `docs/PROTOCOLO_ETICO_Y_LEGAL.md` (**INVIOLABLE**)
- `docs/PLAN_VALIDACION_SEMANA_1.md`
- `research/00_literature_and_ml_audit.md`

---

## 2. Reglas Duras e Innegociables
1. **Objetivo 100 % Backend / Datos / Modelos listos para Web:** construir el mayor dataset abierto y armonizado de naufragios históricos del mundo + todos los modelos ML/estadísticos entrenados y auditados + todos los artefactos backend precalculados para que lo único que quede por hacer al final sea diseñar la estética y construir `web/` (mismo estándar que *flags*, *where-the-science-goes*, *arraigo* y *FireScope 3D*).
2. **Prohibiciones estrictas en esta fase:**
   - **CERO frontend / UI / CSS / componentes en `web/`** (solo dejar los datos precalculados y `docs/FRONTEND_DATA_CONTRACT.md`).
   - **CERO redacción de papers ni manuscritos académicos.**
   - **SÍ hacer una revisión extra de literatura y fuentes abiertas** al inicio para verificar novedad, localizar cualquier base abierta adicional y elegir los mejores métodos ML/estadísticos.
3. **Presupuesto estricto en Modal (`alejandrotreny100`): MÁXIMO $35,00 USD TOTALES.**
   - Mantener `pipeline/MODAL_BUDGET_LEDGER.md` (y `.json`) actualizado ANTES y DESPUÉS de cada job en Modal (job, hardware, coste estimado, coste real, acumulado, saldo restante).
   - **Cortafuegos duro en $32,00 USD:** al llegar a $32,00 acumulados, prohibido lanzar nuevos jobs GPU en Modal; terminar lo restante en CPU local (`/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python`) o CPU económica sin pasar jamás de $35,00.
   - Usar CPU local para ETL/`Splink`/DuckDB/Polars/pre-filtrado topográfico; usar Modal `us-east-1` junto al S3 de NOAA (`$0` egress) con *checkpointing* y pilotos pequeños (<$1) antes de escalar.
4. **Concurrencia máxima de subagentes (via `delegate_task` tras llamar `orchestrator_capabilities`):**
   - **Máximo 2 agentes Antigravity activos simultáneamente:** EXCLUSIVAMENTE `providerInstanceId: "antigravity_antigravity_lex"`, `model: "gemini-4-neon"`, `options: { "thought_level": "xhigh" }` (PROHIBIDO usar `gemini-4-carbon`) para extracción de internet, APIs, catálogos nacionales, limpieza y optimización.
   - **Máximo 1 agente extra de GPT activo simultáneamente de ESTA MISMA CUENTA (`Codex Noa`):** `providerInstanceId: "codex"`, `model: "gpt-6.3-astra"` (`reasoningEffort: "high"` o `"xhigh"`) para ML, modelado, ingeniería paralela o auditoría red-team.
5. **Ética y legalidad inviolable (UNESCO 2001 / UK PMRA 1986 / US SMCA & NHPA §304):**
   - **NUNCA** subir a GitHub ni poner en la capa pública coordenadas precisas de candidatos nuevos no cartografiados detectados en MBES; todo candidato inédito se guarda exclusivamente en `data/restricted/` (en `.gitignore`).
   - Aislar licencias: núcleo limpio `GlobalWrecks-Core` bajo OGL/PD/CC-BY/CC0; enriquecimientos CC BY-SA (Wikipedia) u ODbL (OSM) solo en tablas satélite separadas. Prohibido raspar `wrecksite.eu` o `GMWD`.

---

## 3. Oleadas Recursivas y Auditorías Intermedias Obligatorias

No cerrar el objetivo hasta que TODAS las oleadas completen su auditoría en `research/audits/AUDIT_WAVE_X.md` y pasen sus umbrales (iterando recursivamente si alguna auditoría detecta huecos, fugas o baja cobertura):

### OLEADA 0 · Revisión Extra de Literatura/Fuentes + Plan de Presupuesto ($35)
- Auditar en vivo TODAS las bases abiertas de naufragios y MBES en internet para no dejarnos ni un dato relevante: UKHO OGL / EMODnet WFS (`wwshipwrecks` y `heritageshipwrecks`), NOAA AWOIS + ENC, OXREP (1.818), Harvard Dataverse AD 1–1500, MaSS (API), INFOMAR Irlanda, AUCHD / WA / QLD Australia, Wikidata, y rastrear activamente **Canadá, Francia (SHOM/DRASSM), España (Armada/IAPH/Galicia), Suecia (Fornsök), Noruega (Kulturminnesøk), Dinamarca (Fund og Fortidsminder), Nueva Zelanda, Sudáfrica, Japón, Grandes Lagos, Caribe, listas abiertas de pérdidas WWI/WWII y fotogrametría abierta NOAA/Sketchfab CC**.
- Revisar literatura reciente 2025–2026 de procesos puntuales espaciales con sesgo de sondeo y detección MBES para fijar la arquitectura óptima dentro de los $35.
- Entregable: `research/audits/AUDIT_WAVE_0.md` + `pipeline/MODAL_BUDGET_LEDGER.md`.

### OLEADA 1 · `GlobalWrecks`: Ingestión Total, `Splink` y Extracción NLP/LLM
- Descargar e ingerir al 100 % todas las fuentes abiertas verificadas (con trazabilidad de fuente, licencia y SHA-256).
- Deduplicación probabilística reproducible (`Splink` / Fellegi–Sunter) validada sobre un conjunto dorado verificado (meta F1 ≥ 0,92).
- Extracción estructurada NLP/LLM sobre TODAS las narrativas hidrográficas (`circumstan` UKHO + `history` NOAA + EMODnet + MaSS + archivos nacionales): extraer `origin_port`, `destination_port`, `year_built`, `shipyard`, `build_city`, `owner`, `propulsion_type`, `engine_hp`, `cause_primary`, `cause_secondary`, `attacking_vessel`, `lives_lost`, `cargo_category` y **proxy abierto de Potentially Polluting Wrecks (PPW)** + geocodificación limpia de puertos para el grafo **Origen → Hundimiento → Destino**.
- Construir la jerarquía editorial de 3 niveles: **Nivel 1 Museo** / **Nivel 2 Documentados** / **Nivel 3 Masa Oceánica**.
- **Auditoría 1 (`research/audits/AUDIT_WAVE_1.md`):** cobertura mundial por cuenca/siglo, verificación de que no falta ninguna gran fuente abierta, Precisión/Recall/F1 de `Splink` y NLP en muestra estratificada ≥300, higiene de licencias.

### OLEADA 2 · Mapa Global de Peligrosidad y «El Océano Invisible» (LGCP + GEBCO_2026 TID)
- Ingerir covariables globales completas: **GEBCO_2026 + malla TID (*Type Identifier*)**, densidad multihaz IHO DCDB, pendiente/rugosidad/arrecifes/profundidad, **exposición histórica (CLIWOC 1750–1855 + ICOADS + corredores/puertos históricos)** y climatología extrema de oleaje/tormentas (ERA5 / open climatology).
- Entrenar y comparar baseline sin corrección (MaxEnt/XGBoost) frente a **Proceso Puntual Espacial Adelgazado (`λ_obs(s,e) = λ_true(s,e) × p_detect(s,e)`)** con incertidumbre y desglose SHAP/componentes por celda oceánica.
- **Auditoría 2 (`research/audits/AUDIT_WAVE_2.md`):** validación cruzada por bloques espaciales + *holdout* temporal/de nueva cobertura MBES, cero fugas, calibración y exportación a mallas H3 multi-resolución.

### OLEADA 3 · Computer Vision en Batimetría Multihaz Abierta (`BathyWreck-Bench` + Detector `float32`)
- Ensamblar benchmark multicuenca real desde **NOAA BlueTopo (4 m) / NOAA S-102 & NCEI BAGs (0,5–2 m) + UKHO CHP (0,5–2 m) + INFOMAR (2 m) + AusSeabed (1–4 m)** dentro del presupuesto Modal.
- Implementar **centroid snapping** automático sobre prominencia LRM (corrigiendo jitter de 30–500 m) + minado de negativos difíciles reales (rocas, dunas submarinas, cables, arrecifes, costuras de franja).
- Construir tensores `float32` multicanal (LRM, BPI/TPI multiescala, pendiente, curvatura, hillshades multi-azimut, incertidumbre vertical y backscatter donde exista).
- Entrenar/afinar y evaluar el modelo SOTA factible dentro de los $35 con **Leave-One-Basin-Out** y **curvas FROC (`Recall` vs. `FPs / 1.000 km²` en fondo continuo)**.
- Generar: (a) **viñetas batimétricas reales (0,5–4 m) y perfiles transversales métricos** para todos los pecios **públicos** cubiertos (listos para la galería web), y (b) dossiers de candidatos nuevos no cartografiados guardados **EXCLUSIVAMENTE en `data/restricted/`**.
- **Auditoría 3 (`research/audits/AUDIT_WAVE_3.md`):** FROC honesta, cero fugas entre cuencas, auditoría estricta de que `data/restricted/` no se filtra a capas públicas ni a Git.

### OLEADA 4 · Empaquetado Backend Listo para Web (Sin Frontend) y Auditoría Final
- Consolidar todos los artefactos optimizados para web estática (Cloudflare Pages/R2 + DuckDB-WASM + PMTiles):
  - `GlobalWrecks` (Parquet/GeoParquet + DuckDB indexada + PMTiles por niveles 1/2/3 + cementerios marinos).
  - Grafo de rutas perdidas (`origin → wreck → destination`) en JSON/Parquet optimizado.
  - Datos precalculados de la **Columna Abisal 1:1 (0–6.895 m)** (presión hidrostática, zonas fóticas, esloras/siluetas de barcos icónicos + catálogo de modelos 3D fotogramétricos abiertos NOAA/Sketchfab CC).
  - Malla H3 de **«El Océano Invisible»** (`observed_density`, `true_risk_lambda`, `detect_prob`, `blindspot_score`, `uncertainty`, explicabilidad).
  - Galería precalculada de **viñetas multihaz reales** (COGs/PNGs + perfiles transversales JSON) solo de pecios públicos.
  - `docs/FRONTEND_DATA_CONTRACT.md` (esquemas, rutas, tamaños, hashes SHA-256 y consultas de ejemplo).
  - `research/audits/FINAL_COMPLETENESS_AUDIT.md` (verificación 100 % de objetivos, métricas finales, gasto real total en Modal ≤ $35,00 y `git status` limpio con commits ordenados).
