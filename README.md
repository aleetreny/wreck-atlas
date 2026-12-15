# WreckAtlas · GlobalWrecks · BathyWreck-Bench

**Catálogo mundial de naufragios históricos, análisis del sesgo de sondeo y visión por computador sobre batimetría multihaz.** Las versiones de producto y los criterios de validación se documentan en [la especificación vigente](docs/GOAL_SPEC_V2.md).

> Si eres un agente entrando a este repositorio, **empieza por [`AGENTS.md`](AGENTS.md)**.

---

## Visión de Triple Salida

1. **GlobalWrecks** reúne 243.293 observaciones de 48 fuentes en 208.094 entidades enlazadas. El catálogo incluye registros documentales y sucesos sin localización. Para contar pecios cartografiados hay que seleccionar el tipo de registro y la precisión. Unified combina licencias y casos sujetos a revisión. Core calcula sus atributos con las observaciones de licencia abierta verificada. Las rutas enlazan dos puertos documentados con el lugar registrado del siniestro.
2. **El Océano Invisible y BathyWreck-Bench** estudian qué aparece en los catálogos y qué recuperan los detectores del relieve submarino. Las intensidades latentes dependen de los supuestos del modelo. Las curvas FROC miden coincidencias con referencias y falsas alarmas aparentes sobre áreas continuas. Los posibles hallazgos inéditos quedan fuera de Git y de los productos públicos.
3. **El futuro atlas** consumirá datos precalculados. El [contrato de datos](docs/FRONTEND_DATA_CONTRACT.md) describe los formatos, consultas y restricciones. La interfaz queda para una fase posterior.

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

## Estructura del Repositorio

```text
wreck-atlas/
├── AGENTS.md                           # Protocolo científico, ética UNESCO y guía para agentes
├── README.md                           # Este archivo
├── docs/
│   ├── GOAL_SPEC_V2.md               # Especificación vigente del backend
│   ├── FRONTEND_DATA_CONTRACT.md     # Esquemas y consultas de la entrega
│   ├── CONTEXTO_Y_VISION.md            # ADN del proyecto y principios editoriales anti-AI-slop
│   ├── AUDITORIA_COMPETITIVA.md        # Ronda 1 + Ronda 2 (wrecksite, Hotham oct 2026, offshoredataatlas)
│   ├── FUENTES_Y_DATOS_VERIFICADOS.md  # Inventario verificado en vivo de catálogos y MBES abierto
│   ├── ARQUITECTURA_ML_Y_PAPERS.md     # Diseño detallado de los 3 papers y uso óptimo de GPUs
│   ├── PROTOCOLO_ETICO_Y_LEGAL.md      # UNESCO 2001, UK PMRA 1986, US SMCA y divulgación coordinada
│   └── PLAN_VALIDACION_SEMANA_1.md     # 5 pruebas Go/No-Go ejecutables en 7 días
├── research/
│   ├── 00_literature_and_ml_audit.md   # Informe bibliográfico y técnico completo (30+ referencias DOI)
│   └── 01_comparative_decision_context.md # Comparativa maestra frente a pharos-atlas
├── pipeline/                           # Código reproducible de datos, NLP, LGCP y MBES CV
└── web/                                # Atlas interactivo estático PMTiles/DuckDB-WASM (fase posterior)
```

---

## Reproducción y auditoría

La [guía de ejecución de 1B](pipeline/phase1b/README.md) separa las verificaciones locales de las tareas facturables. Consultar la [auditoría final](research/audits/FINAL_COMPLETENESS_AUDIT.md) para conocer los resultados, límites y estado de entrega. Los [paquetes ciegos](research/review_1b/README.md) quedan preparados para anotación humana. La base, los modelos y las superficies se conservan fuera de Git.
