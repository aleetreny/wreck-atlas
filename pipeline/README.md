# Reproducción del backend

Ejecutar en la raíz del repositorio. Los scripts de este documento no publican contenido. Las métricas científicas y sus límites se documentan en [las auditorías](../research/audits/). El [contrato](../docs/FRONTEND_DATA_CONTRACT.md) describe el formato de lectura. La reproducción exacta requiere conservar el corte de datos y las versiones de los modelos localmente. Los portales cambian y Git omite las copias, rásteres, pesos y datos sensibles.

**La entrega en uso es la [fase 1B](phase1b/README.md).** Las instrucciones que siguen reproducen el corte histórico 1A. El lector MLX, la publicación y el ajuste anteriores quedan fuera de la ejecución actual.

## Entorno local

El contraste con NOAA y la transcripción de Alaska necesitan `pdftotext` de Poppler, probado con 26.12.0. El cálculo se verificó en macOS Apple Silicon con CPython 3.12.14. Las dependencias directas tienen versiones fijadas. La instalación auxiliar evita modificar el entorno científico compartido. En una instalación limpia, instalar todas las dependencias listadas en un entorno separado. En el entorno ya preparado basta con establecer las variables.

```sh
set -e
p=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps:$PWD/_local/pdfdeps"
export DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
export OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=2
export NODE_PATH="$PWD/_local/wasm/node_modules"
export HF_HOME="$PWD/_local/hf"
git check-ignore -q data/restricted/test
mkdir -p data/raw data/interim data/processed
mkdir -p -m 700 data/restricted
umask 077
```

En un entorno nuevo, instalar `requirements.txt`, preparar el lector MLX y el comprobador de formatos. El decodificador adicional para archivos Deflate64 se indica en la [guía de MBES](mbes/README.md). El lector MLX usa otro proceso y su propio entorno.

```sh
uv pip install --python "$p" --target _local/deps -r pipeline/requirements.txt
uv pip install --python "$p" --target _local/pdfdeps pdfplumber==0.11.11 pdfminer.six==20260107
uv venv --python "$p" _local/llm
uv pip install --python _local/llm/bin/python -r pipeline/requirements-mlx.txt
npm install --prefix "$PWD/_local/wasm" --ignore-scripts --no-fund --no-audit @duckdb/duckdb-wasm@1.33.1-dev57.0 pmtiles@4.5.0
env -u PYTHONPATH HF_HOME="$PWD/_local/hf" _local/llm/bin/python -m pipeline.llm download
```

## Adquisición y enlace

La lectura de MaSS y AUCHD dura varias horas por las pausas entre peticiones. Los recibos guardan SHA-256, URL de procedencia y fecha. AUCHD conserva los campos históricos elegidos y las huellas del HTML y del objeto reducido. Para retomar se repite el comando. Las dos tareas de fichas pueden convivir porque usan servicios distintos. Mantener un solo lector por servicio. El flujo sueco descarga y procesa cada provincia por separado, guarda la extracción y las huellas de ambas capas. Un cambio de versión o de licencia requiere revisar antes de publicar.

```sh
"$p" -m pipeline.acquire
"$p" -m pipeline.wiid
"$p" -m pipeline.extra_na.run --acquire-only
"$p" -m pipeline.gazetteer
"$p" -m pipeline.historic_ports
"$p" -m pipeline.regional.run
"$p" -m pipeline.extra_eu.acquire
"$p" -m pipeline.acquire mass_details
"$p" -m pipeline.australia
```

Alaska se lee desde el PDF con hash fijado. La primera normalización reconstruye los límites físicos de las celdas con pdfplumber y exige que coincidan con la huella de la malla. Las ejecuciones siguientes reutilizan `data/interim/alaska/grid.json`. Poppler extrae las palabras en cada ejecución.

Para repetir únicamente desde la caché regional usar `python -m pipeline.regional.run --normalize-only`. La normalización conserva las exclusiones en la tabla interna. La primera construcción verifica y fija los puntos de referencia del experimento de visión, ajenos al catálogo público final. No reutilizar un conjunto de puntos alternativo con esos mismos pesos y métricas.

```sh
"$p" -m pipeline.normalize
"$p" -m pipeline.llm prepare
for attempt in first retry; do
  if [ "$attempt" = first ]; then
    env -u PYTHONPATH HF_HUB_OFFLINE=1 _local/llm/bin/python -m pipeline.llm run --batch 32
  else
    env -u PYTHONPATH HF_HUB_OFFLINE=1 _local/llm/bin/python -m pipeline.llm run --retry-rejected --batch 24
  fi
done
for step in link extract product hydro validation; do
  "$p" -m "pipeline.$step"
done
```

Tras completar el lector, verificar cada entrada de la cola y el contraste histórico. La primera vez se obtienen el libro histórico, sus metadatos y los PDF oficiales filtrados por procedencia. En repeticiones sin red añadir `--offline` al último comando.

```sh
"$p" -m pipeline.extra_na.run --verify-only
"$p" -m pipeline.extra_eu.audit
"$p" -m pipeline.documentary
"$p" -m pipeline.documentary --verify
"$p" -m pipeline.reader_audit
"$p" -m pipeline.link_transfer
"$p" -m pipeline.link_transfer --verify
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 "$p" -m pipeline.historical_check.run_all
```

Los resultados de Qwen se conservan por huella del texto, modelo y versión de instrucciones. Un valor rechazado por el esquema no se importa. Los patrones y campos estructurados siguen disponibles. Una salida nula no se convierte en etiqueta negativa. [La guía de revisión](../research/audits/REVIEW_PROTOCOL.md) explica cómo incorporar anotaciones humanas ciegas.

## Superficies, validación temporal y visión

Preparar el entorno de [ERA5](../research/audits/ERA5.md) con los tres paquetes de descompresión locales. La descarga conserva los hashes por bloque y requiere espacio temporal además de la caché. Repetir la proyección de ERA5 y arrecifes cuando cambien las claves de las celdas.

```sh
"$p" -m pipeline.spatial.acquire_covariates
"$p" -m pipeline.spatial.build_h3_grid
"$p" -m pipeline.redteam_spatial.native
for step in acquire build_grid verify; do
  OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 "$p" -m "pipeline.reefs.$step"
done
for step in fetch check_native build; do
  "$p" -m "pipeline.era5.$step"
done
"$p" -m pipeline.spatial.run_all --points data/interim/model_points.parquet --already-deduplicated --skip-download --skip-grid
"$p" -m pipeline.ocean
"$p" -m pipeline.reference
"$p" -m pipeline.redteam_spatial.distance
"$p" -m pipeline.redteam_spatial.campaigns
"$p" -m pipeline.redteam_spatial.dating
"$p" -m pipeline.redteam_spatial.dating --verify
```

El [análisis de fechas ausentes](redteam_spatial/DATING.md) usa las predicciones guardadas y las trazas fechadas de DCDB. Genera `data/interim/redteam_spatial/dating.json` con límites agregados y contrasta cada extremo por enumeración directa. La opción `--verify` reproduce el cálculo y exige coincidencia byte a byte. La auditoría de entrega repite ese control y conserva la huella en `metrics/gates.json`. Si aparecen pérdidas anteriores documentadas en el soporte estricto, el análisis se detiene para que se revise su definición.

La orden `run_all` verifica las huellas antes de reutilizar la rejilla. Repetir el cruce de [arrecifes](reefs/README.md) si cambia la base de celdas. La validación ejecuta internamente `relief` y las dos configuraciones de `temporal`. La agregación nativa requiere compilador C++17 con la API H3 de la versión fijada. El control temporal con relieve usa la edición antigua ETOPO1 a propósito. En el ajuste espacial, una parte de PyTorch puede ejecutarse sobre Metal. Conviene comparar resultados y tolerancias en otra plataforma antes de asumir identidad numérica. Los parámetros se guardan en `data/interim/spatial/weights/` y `data/interim/temporal/weights/`, se recargan sin pickle y se repiten predicciones en una muestra antes de exportar.

El [protocolo de campañas](redteam_spatial/CAMPAIGNS.md) define el contraste geográfico adicional. La comparación exploratoria de tres ajustes anteriores se conserva en [environment.json](../research/audits/metrics/environment.json). La orden `python -m pipeline.redteam_spatial.environment base.json arrecifes.json arrecifes_viento.json` lee tres resúmenes de validación guardados sobre la misma población y rechaza cambios de malla o de soporte entre regiones.

El orden de ejecución de visión es [MBES base y ampliación](mbes/README.md), [prueba británica y ampliación de galería](../research/audits/UK_SURVEY.md) y [refinamiento de perfiles](../research/audits/MBES_REFINEMENT.md). Instalar primero las dependencias indicadas en la guía MBES. Los experimentos guardan datos derivados de inferencia exclusivamente bajo `data/restricted/`. Cargar únicamente pesos y cachés locales con procedencia verificada.

La prueba independiente de Florida sigue el [protocolo congelado](transfer/PROTOCOL.md). Desde la raíz se ejecuta la serie completa antes de montar el paquete.

```sh
for step in fetch trial test gallery verify; do
  pipeline/transfer/run.sh "$step"
done
"$p" -m pipeline.uk_survey.previews --verify
PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO "$p" -B -m pipeline.extra_charts
PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO "$p" -B -m pipeline.extra_charts --verify
```

Repetir la galería británica después de cualquier reconstrucción base. El ensamblador solo acepta los tres índices revisados y copia las viñetas oficiales de Florida y de la ampliación en directorios separados. El [control de expedientes](../research/audits/DOSSIERS.md) requiere el catálogo final y conserva únicamente resultados privados.

El experimento complementario de aprendizaje autosupervisado se puede volver a puntuar con los pesos ya existentes.

```sh
for stage in train test report; do
  PYTHONPATH="$PWD/pipeline/mbes:$PYTHONPATH" "$p" -m pipeline.ssl_probe "$stage"
done
```

Este recorrido local no lanza trabajos en Modal. Los trabajos de inventario y preentrenamiento originales se conservan en [el libro de gasto](MODAL_BUDGET_LEDGER.md). Una repetición remota requiere primero comprobar el saldo acumulado y registrar una reserva con `pipeline.budget reserve` para el trabajo concreto. Después de cada ejecución hay que conciliar el informe de facturación por aplicación, incluidas las revisiones posteriores. Una reserva abierta bloquea el siguiente lanzamiento. El máximo absoluto del proyecto es 35 USD y los nuevos trabajos GPU se bloquean al alcanzar 32 USD.

## Cola de revisión privada

Después de inmovilizar el catálogo, ejecutar el [procedimiento privado](../research/audits/DOSSIERS.md) con la carpeta de destino aislada y sin seguir enlaces simbólicos. El modo de verificación necesita una cola que ya corresponda al mismo corte. Si cambia el catálogo, conservar la anterior dentro del perímetro restringido. Repetir la verificación cuando estén listos los artefactos y el índice de Git. No incluir la cola en la distribución.

## Montaje y pruebas de consumo

```sh
for step in source_audit tiles abyss bundle verify contract; do
  "$p" -m "pipeline.$step"
done
"$p" -m pipeline.contract --check
"$p" -m unittest discover -s pipeline/tests
"$p" pipeline/mbes/test_mbes.py
"$p" -m unittest pipeline.refine.test_refine pipeline.refine.test_dossiers
"$p" -m unittest pipeline.reefs.test_reefs pipeline.era5.test_era5
node pipeline/tests/consumer.cjs
"$p" -m pipeline.audit_release
PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO "$p" -B -m pipeline.refine.dossiers --verify
git diff --check
git status --short
```

El control de integridad recorre todas las teselas, contrasta cada punto con su fuente, verifica las huellas, la correspondencia con el entrenamiento y los índices de la base. La [auditoría final](../research/audits/FINAL_COMPLETENESS_AUDIT.md) decide qué afirmaciones son defendibles. Una comprobación de formato exitosa no es un aval científico.
