# Reproducir GlobalWrecks 1B

El [contrato de lectura](../../docs/FRONTEND_DATA_CONTRACT.md) describe la copia entregada. La [auditoría final](../../research/audits/FINAL_COMPLETENESS_AUDIT.md) separa el uso del producto y la validación humana. Los comandos se ejecutan desde la raíz. Ningún paso de comprobación requiere abrir un puerto de red ni publicar datos.

## Entorno y comprobación de la entrega

La reconstrucción exacta requiere las instantáneas y recibos conservados bajo `data/`. Git contiene el código y los controles agregados. Las API de origen pueden cambiar. El entorno local usa CPython 3.12, las dependencias de [requirements.txt](../requirements.txt), Poppler para los PDF y Node para la prueba de lectura real. La instalación aislada de los clientes de prueba se hace con `npm install --prefix _local/wasm @duckdb/duckdb-wasm@1.33.1-dev57.0 pmtiles@4.5.0`. El directorio de dependencias del sistema de información geográfica contiene el complemento de lectura de los originales. No ejecutar el lector MLX histórico.

```bash
umask 077
export PYTHON=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps:$PWD/pipeline/mbes"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO PYTHONDONTWRITEBYTECODE=1
bash pipeline/phase1b/tests.sh
"$PYTHON" -m pipeline.phase1b.receipts
"$PYTHON" -m pipeline.phase1b.judge
"$PYTHON" -m pipeline.phase1b.coverage
"$PYTHON" -m pipeline.phase1b.verify
"$PYTHON" -m pipeline.phase1b.privacy --final
```

`verify` lee los dos catálogos, las teselas y geometrías decodificadas, la procedencia de los recortes, todos los perfiles, mallas y elevaciones y el manifiesto de archivos. El cliente Node carga las bases nativas y los Parquet en DuckDB WASM. La revisión privada compara las posiciones del registro de anomalías con las observaciones y los puertos mediante geodésicas WGS84. Los errores de esa revisión no deben volcar objetos privados en los registros de trabajo.

## Reconstrucción de entradas

1. Conservar la instantánea anterior verificada en `data/interim/phase1b/base_v1`. El [procedimiento anterior](../README.md) documenta el origen de sus datos. Se reutilizan el índice de textos de entrada, catálogos, controles documentales, covariables y superficies previas. El contraste retrospectivo lee las antiguas respuestas 4B únicamente para medir la diferencia.
2. Los inventarios [regional](../../research/audits/SOURCES_REGIONAL.md), [Europa](../../research/audits/EXTRA_EU.md), [Norteamérica](../../research/audits/EXTRA_NA.md) y [Unified](../../research/audits/UNIFIED.md) documentan los filtros y las fuentes de entrada. `python -m pipeline.unified.build --stage final` reconstruye el Parquet de observaciones. `pipeline.phase1b.measurements` corrige la precisión de los polígonos y distingue en LINZ el año de fuente del de descubrimiento antes del enlace, la publicación y el ajuste espacial.
3. `python -m pipeline.phase1b.entities train` ajusta Splink y genera las comparaciones sin referencias de validación textual. `python -m pipeline.phase1b.blind` prepara la [revisión independiente](../../research/review_1b/README.md). Preservar cualquier anotación iniciada. Los paquetes de respuestas permanecen fuera de Git.
4. El [índice de superficies](../survey_v2/README.md), [índice adicional](../extra_survey_v2/README.md), `python -m pipeline.cloud.blue_jobs`, `python -m pipeline.phase1b.surveys` y `python -m pipeline.phase1b.bags` preparan las listas. `python -m pipeline.phase1b.expand blue` añade las referencias de Unified sin generar ejemplos SSL. `python -m pipeline.phase1b.contributors` cruza las mediciones recuperadas de BlueTopo con el archivo BAG antes del piloto BAG. `python -m pipeline.phase1b.optional` prepara las campañas exclusivas de galería. El [protocolo de transferencia](../surface_check/PROTOCOL.md) conserva la selección y el código de evaluación congelados.
5. `bash pipeline/seafloor_v2/run.sh prepare` genera el conjunto etiquetado sin identificadores ni posiciones para el ajuste. Sólo sus cuatro tensores anónimos entran al volumen de trabajo. Los índices de propuestas y expedientes se mantienen locales en almacenamiento restringido.

## Ejecuciones facturables

No se inician al comprobar el producto. [compute.json](../../research/audits/metrics/v2/compute.json) enumera configuraciones, parámetros y huellas de los recibos. El [ledger](../MODAL_BUDGET_LEDGER.md) acumula el coste de ambas fases, también en pruebas fallidas. El saldo se comparte entre todas las ejecuciones, incluso si se vuelven a generar los archivos. Un cambio de nombre de trabajo no reinicia el saldo.

El entorno de control tiene `modal==1.6.3` bajo `_local/modal-deps`, con `MODAL_PROFILE=alejandrotreny100` y `PYTHONPATH="$PWD/_local/modal-deps:$PWD"`. La única entrada facturable es `python -m pipeline.cloud.runner ETAPA SUFIJO SEGUNDOS OPCIONES_JSON`. Cada ejecución reserva antes de arrancar y reconcilia automáticamente a partir del informe por aplicación. En caso de interrupción, esperar al cierre del contenedor y usar `python -m pipeline.cloud.runner --settle`. Nunca eliminar una reserva pendiente ni volver a lanzar una cola completa por un fallo de descarga local.

- En el volumen privado de la ejecución, las colas comprimidas se depositan en `/in/`, los pesos del lector en `/qwen`, las teselas de entrenamiento en `/ssl` y el archivo supervisado anónimo en `/supervised.npz`. Cada tarea comprueba la huella de su entrada. Los rásteres de origen se leen y descartan en el contenedor.
- Ejecutar por separado los pilotos y sólo entonces los lotes medidos. La región es `us-east`. Los límites de 32,50 USD para GPU y 35 USD para toda la cuenta del proyecto incluyen las reservas y una protección contra cargos tardíos.
- La etapa `weights` prepara la revisión de Qwen fijada en [worker.py](../cloud/worker.py). Para el piloto usar `python -c 'from pipeline.cloud.language import pilot; pilot()'`. Las colas posteriores se forman con `python -m pipeline.phase1b.queues MODO SUFIJO` y opcionalmente `--limit N`. Los modos son `base`, `complete`, `pairs` y `judge`. El juez necesita haber procesado todos los textos. Tras cada entrega de lectura, pares, revisión o batimetría, recuperar con `python -m pipeline.phase1b.queues fetch ETAPA-SUFIJO`. Sólo se aceptan respuestas JSON terminadas de la revisión y esquema correctos.
- El segundo control por campo se prepara con `python -m pipeline.phase1b.challenge revised` y se contrasta con `python -m pipeline.phase1b.challenge score`. Los controles sintéticos se mantienen separados de los casos documentales.
- Las etapas `blue`, `survey`, `bag` y `extra` entregan matrices compactas y recibos de píxeles. `pipeline.phase1b.expand` emite continuaciones acotadas por fallos transitorios. Para BAG la opción `bounded` comprueba la longitud inventariada de cada archivo antes de aceptar su huella y limita la suma de descargas temporales a 11 GiB. Las campañas francesas y neerlandesas no alteran el protocolo de transferencia.
- Las etapas `ssl` y `fit` se describen en [Seafloor v2](../seafloor_v2/README.md). Cada piloto escribe en su propio subdirectorio. Reanudar una ejecución canónica sólo con los parámetros y el corpus originales. Recuperar `encoder.pt`, `detectors.pt`, `ssl.json` y `fit.json` desde `/seafloor_v2/` en `data/interim/seafloor_v2/`. Comprobar las huellas antes de liberar el volumen.

## Reconstrucción local con recibos ya disponibles

```bash
"$PYTHON" -m pipeline.phase1b.fields
"$PYTHON" -m pipeline.phase1b.challenge score
"$PYTHON" -m pipeline.route_check_v2.audit --final
"$PYTHON" -m pipeline.phase1b.entities finish
"$PYTHON" -m pipeline.phase1b.judge
"$PYTHON" -m pipeline.language_check_v2.run
bash pipeline/ocean_v2/run.sh
"$PYTHON" -m pipeline.phase1b.spatial_audit
bash pipeline/seafloor_v2/run.sh evaluate
"$PYTHON" -m pipeline.phase1b.vision_report
bash pipeline/surface_check/run.sh evaluate
"$PYTHON" -m pipeline.phase1b.coverage
"$PYTHON" -m pipeline.phase1b.gallery
"$PYTHON" -m pipeline.phase1b.media
```

La prueba documental de los campos utiliza la misma función de fusión, con los valores estructurados enmascarados y después visibles por separado. El control de rutas opera sobre observaciones. El número de viajes publicables se cuenta tras resolver las entidades. La [evaluación oceánica](../ocean_v2/README.md) exige el catálogo definitivo para la entrega. Las viñetas sólo emplean posiciones cartografiadas, nunca centroides inferidos.

## Preparación y sustitución local

Elegir un nombre nuevo de directorio de preparación. El ejemplo utiliza `candidate-build`. La publicación externa queda fuera de este proceso.

```bash
"$PYTHON" -m pipeline.phase1b.package candidate-build
"$PYTHON" -m pipeline.phase1b.verify data/interim/phase1b/candidate-build
"$PYTHON" -m pipeline.phase1b.promote candidate-build
"$PYTHON" -m pipeline.phase1b.verify
"$PYTHON" -m pipeline.phase1b.contract
"$PYTHON" -m pipeline.phase1b.privacy --final
```

La sustitución local usa el intercambio atómico de directorios de macOS y conserva el antecesor bajo `data/interim/phase1b/archive-*`. Se rechazan entregas modificadas, idénticas o sin verificar. Repetir la verificación de la copia instalada antes de firmar el cierre.
