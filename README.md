# WreckAtlas · Shipwrecks of the World

[**Explorar el atlas**](https://aleetreny.github.io/wreck-atlas/) · [**Descargar GlobalWrecks Core**](https://doi.org/10.5281/zenodo.25254271) · [**Citar**](https://aleetreny.github.io/wreck-atlas/#cite)

El Titanic salió de Southampton rumbo a Nueva York. Su [ficha](https://aleetreny.github.io/wreck-atlas/#w=gw_ce321f997ea6ccf3966d) reúne el relato del archivo, la carta del viaje y una lectura del fondo marino. Las líneas unen los lugares documentados. El rumbo que siguió el barco puede haber sido distinto.

[![Carta mundial de naufragios con su leyenda y rosa de los vientos](web/assets/chart.jpg)](https://aleetreny.github.io/wreck-atlas/)

## Dos formas de explorar la colección

**La carta interactiva** reúne 187.231 fichas de 44 fuentes. Se dibujan los 76.370 pecios cuyo catálogo da una posición precisa, redondeada en pantalla a 0,001°. Los otros 110.861 registros también aparecen en el buscador. Hay 9.870 viajes con ambos puertos y 11.324 ventanas del fondo en 7.880 fichas. [Cobertura y criterios de selección](web/README.md#cobertura-real).

**La edición de investigación** reúne 145.464 entidades agrupadas a partir de 159.839 observaciones de 35 fuentes. En [Zenodo](https://zenodo.org/records/25254271) elige CSV para empezar con una hoja de cálculo o Parquet para trabajar en código. Las dos descargas contienen las mismas seis tablas. El complemento Relief incluye cortes del fondo vinculados a 4.527 sitios. Se omiten las posiciones individuales, los relatos de terceros y las propuestas del detector. [Guía de datos](pipeline/deposit/GUIDE.md) · [Actividad para clase](pipeline/deposit/CLASSROOM.md) · [Derechos y atribuciones](pipeline/deposit/RIGHTS.md).

## Cómo citar

**Si utilizas la carta**

> Treny Ortega, A. (2026). *WreckAtlas — Shipwrecks of the World* (v1.0.0) [Atlas interactivo]. https://aleetreny.github.io/wreck-atlas/

[Descargar BibTeX](https://aleetreny.github.io/wreck-atlas/cite/atlas.bib) · [Descargar RIS](https://aleetreny.github.io/wreck-atlas/cite/atlas.ris) · [CITATION.cff](CITATION.cff)

**Si analizas los archivos de Zenodo**

> Treny Ortega, A. (2026). *GlobalWrecks Core — Historical shipwreck records, intended voyages and seafloor profiles* (v1.0.0) [Conjunto de datos]. Zenodo. https://doi.org/10.5281/zenodo.25254271

[Descargar BibTeX](https://aleetreny.github.io/wreck-atlas/cite/core.bib) · [Descargar RIS](https://aleetreny.github.io/wreck-atlas/cite/core.ris) · [ORCID del autor](https://orcid.org/0009-0006-5270-0481)

Cada ficha incluye su propia cita y un enlace permanente. Al citar un relato o una medición, conserva también la referencia del proveedor. La licencia CC BY 4.0 del depósito cubre la compilación original. La carta ampliada incorpora otras fuentes con licencias propias, declaradas o sin especificar.

## Cómo interpretar el mapa

El archivo refleja tanto la historia marítima como las diferencias entre inventarios y campañas de sondeo. *Wrecks per area* cuenta pérdidas registradas. *Undiscovered* presenta un escenario estadístico regional cuya magnitud depende de los supuestos de detección. La batimetría muestra la forma del fondo. Identificar un casco requiere más evidencia. La revisión humana independiente de los modelos sigue pendiente.

La carta carece de uso náutico y no mide el peligro por travesía. Las propuestas de nuevos hallazgos se mantienen fuera de las entregas públicas. [Protocolo de protección del patrimonio](docs/PROTOCOLO_ETICO_Y_LEGAL.md).

## Guía del repositorio

| Para | Abrir |
|---|---|
| Consultar o reconstruir la web | [Guía web](web/README.md) · [Manifiesto de datos](web/pages-data.json) · [Publicación manual](.github/workflows/pages.yml) |
| Reproducir el depósito | [Receta de exportación](pipeline/deposit/README.md) · [Control del depósito](research/audits/DEPOSIT_CORE_1_0_0.md) |
| Trabajar con los datos locales | [Contrato de lectura](docs/FRONTEND_DATA_CONTRACT.md) · [Preparación del entorno](pipeline/phase1b/README.md) |
| Evaluar los modelos | [Auditoría del backend](research/audits/FINAL_COMPLETENESS_AUDIT.md) · [Revisión humana](research/review_1b/README.md) |
| Continuar el proyecto | [Instrucciones](AGENTS.md) · [Especificación científica](docs/GOAL_SPEC_V2.md) |

La web pública se genera desde una selección de archivos de este repositorio privado y paquetes de datos con SHA-256. Las fuentes completas, los pesos y las colas de revisión quedan fuera de Git y de Pages.

<details>
<summary>Inventario técnico de las dos vistas locales y huellas de la entrega 1B</summary>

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

</details>
