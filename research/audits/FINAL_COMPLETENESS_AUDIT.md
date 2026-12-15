# WreckAtlas · Auditoría final de la fase 1B

15 de diciembre de 2026 UTC · [Criterios de aceptación](../../docs/GOAL_SPEC_V2.md) · [Resultado comprobable](metrics/v2/completion.json)

```yaml
product_backend_ready: true
academic_human_gold_certified: pending_human_review
public_release_approved: false
automatic_detection_approved: false
```

El backend local está listo para construir la web a partir del [contrato de lectura](../../docs/FRONTEND_DATA_CONTRACT.md). La entrega no incorpora interfaz ni manuscritos. La certificación científica requiere revisar los [paquetes ciegos](../review_1b/README.md) de 880 pares y 1.103 textos. UKHO CHP queda como importación opcional. No se ha desplegado el producto ni se ha autorizado la difusión de anomalías.

## Entrega instalada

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

Las 208.094 entidades de Unified incluyen 54.331 registros documentales, 6.458 eventos, 16.672 registros sin localizar y 170 cascos, además de los 130.463 sitios de naufragio. Para acotar un análisis de ubicaciones, filtrar por tipo y precisión. De las rutas, 4.290 tienen un ancla exacta de sitio. El nivel Museo contiene 961 fichas con el conjunto completo de atributos. En galería hay 5.537 entidades con al menos la mitad de píxeles medidos en un recorte multihaz. Una viñeta muestra el relieve del entorno documentado. No demuestra que el casco sea visible.

## Auditorías de aceptación

| Control | Resultado | Límite de interpretación |
|---|---|---|
| [0 · Fuentes y costes](AUDIT_WAVE_0.md) | Conforme. 47 motivos de exclusión revisados, 48 fuentes incorporadas y costes por etapa conciliados | La disponibilidad de una fuente sin etiqueta no acredita derecho de explotación. Revisar la procedencia antes de difundir Unified |
| [1 · Catálogo y lenguaje](AUDIT_WAVE_1.md) | Conforme. Splink, adjudicación de los 15.525 pares ambiguos, 94.253 textos distintos de la unión histórica y actual, 94.570 segmentos procesados con Qwen3-30B en H100. Juez sobre 2.290 segmentos y contraste de 1.017 afirmaciones reales y 288 sintéticas | El F1 documental micro es 0,9521. Gales queda en 0,8987. El contraste con Auckland mejora causa, ciudad y atacante frente a 4B con reglas, con pérdidas en algunos campos. El juez comparte modelo con el extractor |
| [2 · Estadística espacial](AUDIT_WAVE_2.md) | Conforme. 64.014 anclas en r4, H3 r2–r5, épocas, causas y PPW. En bloques espaciales, AUC 0,9605 con XGBoost y esfuerzo, 0,9549 con el modelo bayesiano y 0,9511 con LGCP | El LGCP ofrece escenarios descriptivos. Los dos cortes temporales estrictos en nueva cobertura DCDB tienen cero positivos con pérdida previa documentada. No se acredita predicción de hallazgos ni contaminación medida |
| [3 · Batimetría y visión](AUDIT_WAVE_3.md) | Conforme. 58.276,41 km² medidos en BlueTopo, 734 BAG, 403 unidades europeas adicionales y 498.623 recortes SSL. La combinación recupera 249/1.242 frente a 237/1.242 a 100 FP aparentes por 1.000 km² en 6.005,16 km² LOBO. En las nuevas regiones multihaz recupera 25/118 frente a 21/118 | No hay evidencia de superioridad general. Seis teselas SurfZone devolvieron 404. De 4.213 entradas británicas de Environment Agency faltaron o fueron inválidas 130. No se rellenaron huecos. Nueva Zelanda se evaluó aparte como LiDAR |
| [4 · Consumo y privacidad](AUDIT_WAVE_4.md) | Conforme. Dos vistas, bases indexadas, consultas WASM, teselas decodificadas, rutas y puertos, columna, galería, mallas, perfiles e índices verificados tras la promoción | Core usa exclusivamente miembros verificados para sus atributos. Los productos mixtos, medios externos y activos ShareAlike tienen obligaciones propias |

## Presupuesto, privacidad y reproducción

- [Modal](../../pipeline/MODAL_BUDGET_LEDGER.md) registra 32,50678777 USD acumulados, incluidos 0,02244843 USD previos, con cero reserva y 2,49321223 USD disponibles bajo el máximo de 35. Fueron 29 aplicaciones en 1B, incluidos pilotos e intentos sin producción. El gasto quedó por encima de la orientación de 32 USD tras el procesamiento CPU. No se lanzó GPU después del cortafuegos de 32,50. Se verificaron los estados de reanudación, pesos y entradas de entrenamiento antes de retirar el volumen.
- [Daytona](metrics/v2/daytona.json) entregó 14 lotes desde un único entorno temporal. Su vida medida fue de 11.380,20 segundos. Se estiman 1,050734 USD antes de créditos según [tarifa publicada](https://www.daytona.io/pricing). La consulta de consumo devolvió un error de pasarela. El coste efectivo queda sin confirmar y separado de Modal. Se comprobó la baja y la ausencia de entornos del proyecto.
- [Privacidad](metrics/v2/privacy.json). Se calcularon 5.128.948 distancias elipsoidales WGS84 para 22 expedientes y el inventario completo de observaciones y puertos con un veto de 525 m. Quedaron 22 aptos únicamente para revisión interna y 0 en cuarentena. Se comprobaron permisos 0700/0600 y 47.125 archivos de entrega y Git. Cero fugas detectadas. Los controles semánticos se complementan con búsqueda de identificadores y pares de coordenadas en varios formatos.
- [Reproducción](../../pipeline/phase1b/README.md). Las siete baterías suman 196 pruebas superadas. El cierre coteja los resúmenes con las huellas de entradas, modelos, resultados, índices y contrato. Los archivos de entrenamiento, los datos y la copia 1A se conservan fuera de Git. La reserva mínima de 30 GiB de disco se comprobó en el cierre.
- [Higiene de Git](../../pipeline/phase1b/hygiene.py). Control del índice y de los objetos de los commits desde `c3c96b0` en `main`. Se excluyen `data/`, `_local/`, anotaciones, secretos y formatos pesados. Complementar con `git diff --check c3c96b0`, `git ls-files data _local` y `git status --porcelain`. El estado limpio y la sincronización de la rama se comprueban tras el último commit para no introducir una referencia circular.
