# Batimetría · ejecución desde la raíz

[Auditoría de la oleada 3](../../research/audits/AUDIT_WAVE_3.md) · [Inventario de entradas](inputs.json) · [Resultados agregados](metrics.json)

La evaluación ampliada está en `extension.py`. Conserva el contexto de las ventanas vecinas de `seamless.py` y deja Australia fuera de todo ajuste. Los resultados de las CNN pertenecen al piloto inicial. No hay llamadas de pago, servidores, envío de datos ni acceso a cuentas.

## Reproducir la ejecución del 15 de diciembre de 2026

Usar el intérprete compartido, el entorno de la oleada 1 y el mismo `data/interim/public_points.parquet` (SHA-256 en `metrics.json → benchmark → points_sha256`). Las versiones de bibliotecas usadas figuran en `metrics.json → environment`. El catálogo debe contener puntos ya divulgados oficialmente. El filtro permite solo ENC, AWOIS, UKHO e INFOMAR. La columna de eslora se interpreta en metros.

Los ZIP de GSI incluyen Deflate64. La extensión de lectura está instalada solo en la carpeta de trabajo MBES. Si se reconstruye el entorno en macOS, instalarla así.

```sh
p=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
export PYTHONPATH="$PWD/_local/deps:$PWD"
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 GDAL_NUM_THREADS=1
CFLAGS="-include stdio.h" uv pip install --no-cache --python "$p" \
  --target data/interim/mbes/deps zipfile-deflate64==0.2.0
```

Usar el inventario congelado si se quiere repetir la muestra. `--replay` usa las copias locales si existen y verifica el hash de cada fichero. Si un índice dinámico cambia, una entrega se retira o un proveedor deja de servirla, la descarga con hash original falla. Para reproducción exacta deben conservarse las copias originales. No sustituirlas por entradas nuevas bajo los hashes anteriores. En una ejecución nueva se debe partir de un directorio de datos MBES independiente de otras versiones para evitar mezclar cachés y ventanas.

```sh
set -e
d=pipeline/mbes
"$p" "$d/evidence.py" --replay
"$p" "$d/prepare.py"
"$p" "$d/evidence.py"
"$p" "$d/grid.py"
"$p" "$d/continuity.py"
"$p" "$d/features.py"
"$p" "$d/test_mbes.py"
"$p" "$d/train.py" --pilot
"$p" "$d/train.py"
"$p" "$d/terrain.py"
"$p" "$d/gallery.py"
"$p" "$d/seamless.py"
"$p" "$d/survey_screen.py"
"$p" "$d/grid.py" --expanded
"$p" "$d/extension.py"
"$p" "$d/check.py" --rescore
"$p" "$d/report.py"
```

Para explorar una muestra nueva, `acquire.py` inicia los pilotos de metadatos, BAG, S-102, Irlanda y Australia. `blue.py pilot` obtiene la primera tesela de NOAA, `blue.py blocks` usa zonas prefijadas y `blue.py survey` selecciona por densidad de catálogo. Son utilidades de selección, no sustituyen a `evidence.py --replay` para reproducir todos los archivos de esta oleada. `evidence.py --freeze` actualiza el inventario versionable a partir de recibos locales y debe usarse únicamente al cambiar de muestra. La copia de trabajo conserva 823 archivos originales con sus recibos. El verificador suma el almacenamiento de trabajo en `checks.total_bytes`. Se descomprime un único miembro temporal cada vez.

## Ampliación y reproducción

* `pilot_tiles.json` fija la muestra BlueTopo del piloto. El entrenamiento antiguo y `seamless.py` usan únicamente esa selección y las campañas del piloto. La galería procesa el conjunto ampliado elegible de NOAA e Irlanda.
* `expand.py` sirve para reconstruir la selección adicional si existen los inventarios locales completos `data/interim/blue_inventory/{pilot,inventory}.json` y las copias originales de `data/raw/regional/au_auchd/`. Solo lee esos ficheros. La ruta de reproducción normal utiliza `evidence.py --replay` con sus propios hashes. No hace falta ejecutar ningún job remoto. Las cuatro entregas nuevas de AusSeabed se extraen por producto y licencia. Los catálogos públicos australianos se usan solo en evaluación.
* `survey_screen.py` distingue coberturas nominales de mediciones físicas. No obtiene ni intenta desbloquear descargas británicas autenticadas. `grid.py --expanded` reconstruye las mallas separadas de la ampliación. `extension.py` extrae los rasgos en cada región, los guarda bajo `data/restricted/mbes/evaluation/` y entrena dos modelos de relieve por pliegue. `extension.py --evaluate` vuelve a entrenarlos usando los rasgos locales tras validar sus hashes. `check.py --rescore` recarga los modelos de confianza y reproduce las curvas. Solo cargar pesos del entorno local de confianza.
* En `metrics.json`, `extension.folds` contiene los resultados por región y `extension.summary.lobo` suma cinco regiones. `extension.summary.with_external` incorpora la prueba australiana. Cada curva usa umbrales de prueba descriptivos. `review100` conserva como máximo 100 propuestas por 1.000 km² antes del cruce de etiquetas, redondeando hacia abajo por región.
* En `index.json`, `cog` y `cog_sha256` se refieren a una elevación nativa de una banda float32 con NaN fuera de cobertura. Solo se georreferencia la ventana centrada en la celda del punto oficial. La imagen y los perfiles se reproducen desde esa ventana. El datum vertical sigue siendo el de la campaña. No usar para navegación.

## Límites de salida

* La galería se genera exclusivamente desde superficies oficiales y posiciones publicadas. `data/processed/gallery/index.json` se une mediante `source` y `source_id` de tipo cadena. Los nombres de PNG, JSON y COG son relativos a la carpeta de la galería. Los perfiles no tienen orientación de casco. Mostrar el crédito de catálogo y el del ráster juntos. Consultar la [auditoría](../../research/audits/AUDIT_WAVE_3.md) para la semántica de altura y cobertura.
* `data/interim/mbes/` contiene comprobantes agregados, mallas de origen recodificadas, control de cobertura y manifiesto. `metrics.json` recoge los resultados agregados que se pueden compartir. `pooled_per_fold_budgets` agrupa los presupuestos por región. Las curvas de `seamless` incluyen el umbral observado para cada presupuesto, el punto a umbral fijo 0, el filtro de incertidumbre y la sensibilidad al radio de asociación.
* `data/restricted/mbes/` mantiene todas las coordenadas derivadas, recortes de inferencia, colas de revisión interna, pesos por región, modelos ajustados conjuntamente y su manifiesto. Los pesos `.pt` se cargan en CPU con `weights_only=True`. Los `.pkl` se leen exclusivamente desde la ejecución local de confianza. No incorporar el manifiesto privado ni el contenido restringido al paquete público.
* El verificador requiere que Git siga ignorando la carpeta restringida y que no haya archivos rastreados en ella. Ejecutar sin `python -O` para que las aserciones de consistencia estén activas.

## Transferencia del codificador en GPU

Desde la raíz, con las dependencias del entorno científico. El paquete de entrenamiento de fondo se reconstruye con `python -m pipeline.ssl_gpu prepare`. El comando `smoke` verifica tres pasos locales. El código de cómputo remoto exige una reserva previa en ambos libros, un identificador de ejecución único, perfil autorizado y piloto convergente. No se lanza automáticamente al reproducir la evaluación. Los pesos y recibos están en `data/interim/seafloorssl`. La orden remota para una nueva reserva tiene la forma `python pipeline/ssl_gpu.py pilot wreck-atlas-ssl-pilot-IDENTIFICADOR` en el entorno de Modal con el perfil fijado. Para el ajuste se sustituye pilot por fit en ambos argumentos y se concilia primero el piloto. Consultar [el registro](../MODAL_BUDGET_LEDGER.md).

```sh
export PYTHONPATH="$PWD/pipeline/mbes:$PWD/_local/deps:$PWD"
"$p" -m pipeline.ssl_probe train
"$p" -m pipeline.ssl_probe test
"$p" -m pipeline.ssl_probe report
```

El lector usa la instantánea inicial reconstruible con `pipeline.normalize.replay_pilot`. La ejecución MBES solo lee los cuatro catálogos previstos. Se verificó que los 70.029 identificadores y las coordenadas que consumió son los mismos tras aplicar los filtros de admisión actualizados. La validación espacial de producción debe usar `model_points.parquet`, que incorpora el enlace posterior.

Para añadir las viñetas y la evaluación británica de Environment Agency se ejecutan los [pasos de UK_SURVEY](../../research/audits/UK_SURVEY.md) después de crear la galería base. El control de integridad del paquete base sigue usando la huella SHA-256 solo de las primeras 2.030 fichas. Si ya hay registros EA, el generador los conserva y el verificador lanza también `python -m pipeline.uk_survey.previews --verify`. Un cambio en la base requiere reconstruir una versión independiente.
