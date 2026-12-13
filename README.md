# WreckAtlas · GlobalWrecks · BathyWreck-Bench

**El mayor archivo abierto, científicamente validado y museístico de naufragios históricos del mundo — unido a modelización estadística de sesgo de sondeo y visión por computador sobre batimetría multihaz abierta.**

> Si eres un agente entrando a este repositorio, **empieza por [`AGENTS.md`](AGENTS.md)**.

---

## Visión de Triple Salida

Este proyecto se articula en tres salidas que se retroalimentan desde un único pipeline reproducible:

1. **Dataset Mundial Citable (`GlobalWrecks` · *Nature Scientific Data* / *ESSD*):**
   - Armonización y deduplicación probabilística (`Splink`) de **~110.000–130.000+ pecios únicos** (UKHO OGL 67k–94k + NOAA AWOIS/ENC ~20k + EMODnet Heritage 7k + OXREP 1,8k + MaSS + INFOMAR + AUCHD + Wikidata).
   - Extracción estructurada con LLMs abiertos auditados (clúster UCL) sobre **>50.000 narrativas hidrográficas** (`circumstan` de UKHO y `history` de NOAA), liberando el grafo mundial de **rutas origen → hundimiento → destino**, astilleros, propulsión, causa estandarizada y proxy de pecios potencialmente contaminantes (PPW).
2. **Innovación Científica en Estadística Espacial + Computer Vision MBES:**
   - **Paper Estadístico (*El Océano Invisible*):** Primer modelo global/multicuenca de **procesos puntuales espaciales adelgazados (LGCP)** que desacopla la intensidad real de naufragio `λ_true(s, e)` del esfuerzo de sondeo `p_detect(s)` usando la **malla TID de GEBCO_2026** (28,7 % medido por sonar vs. 71,3 % interpolado) + densidad multihaz IHO DCDB (*Communications Earth & Environment* / *PNAS Nexus* / *JAS*).
   - **Paper ML / Visión (*BathyWreck-Bench* + *SeafloorSSL*):** Primer benchmark abierto multicuenca de batimetría multihaz (2.000–4.000+ pecios en UKHO CHP + NOAA BlueTopo/NCEI + INFOMAR + AusSeabed), preentrenamiento autosupervisado sobre **>500.000 km² de tensores `float32`** (LRM, BPI multiescala, curvatura, hillshades multi-azimut, incertidumbre) y barrido responsable de candidatos no cartografiados (*Remote Sensing of Environment* / *ISPRS* / *NeurIPS D&B*).
3. **Web de Nivel Museo (*WreckAtlas*):**
   - Alternativa abierta, gratuita y de calidad editorial (*Carta del Almirantazgo* + *NYT Graphics*, **cero aire de IA**) frente al paywall y la UI de 2005 de `wrecksite.eu`.
   - Arcos de rutas de barcos que nunca llegaron, **Columna Abisal 1:1 (0 m a 6.895 m)** con presión hidrostática y siluetas de cascos, conmutador *«Pecios Descubiertos vs. Océano Invisible (corregido por sesgo)»* y galería de relieve multihaz real (0,5–4 m) para pecios públicos.

---

## Estructura del Repositorio

```text
wreck-atlas/
├── AGENTS.md                           # Protocolo científico, ética UNESCO y guía para agentes
├── README.md                           # Este archivo
├── docs/
│   ├── CONTEXTO_Y_VISION.md            # ADN del proyecto y principios editoriales anti-AI-slop
│   ├── AUDITORIA_COMPETITIVA.md        # Ronda 1 + Ronda 2 (wrecksite, Hotham oct 2026, offshoredataatlas)
│   ├── FUENTES_Y_DATOS_VERIFICADOS.md  # Inventario verificado en vivo de catálogos y MBES abierto
│   ├── ARQUITECTURA_ML_Y_PAPERS.md     # Diseño detallado de los 3 papers y uso óptimo de GPUs
│   ├── PROTOCOLO_ETICO_Y_LEGAL.md      # UNESCO 2001, UK PMRA 1986, US SMCA y divulgación coordinada
│   └── PLAN_VALIDACION_SEMANA_1.md     # 5 pruebas Go/No-Go ejecutables en 7 días
├── research/
│   ├── 00_literature_and_ml_audit.md   # Informe bibliográfico y técnico completo (30+ referencias DOI)
│   └── 01_comparative_decision_context.md # Comparativa maestra frente a pharos-atlas
├── pipeline/                           # Código reproducible de datos, NLP, LGCP y MBES CV (próximamente)
└── web/                                # Atlas interactivo estático PMTiles/DuckDB-WASM (fase posterior)
```

---

## Próximo Paso

Ejecutar las **5 pruebas Go/No-Go de la Semana 1** detalladas en [`docs/PLAN_VALIDACION_SEMANA_1.md`](docs/PLAN_VALIDACION_SEMANA_1.md) antes de escalar el cómputo masivo.
