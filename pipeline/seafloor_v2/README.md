# Seafloor v2 · integración C y D

El orquestador padre controla el Volume, la facturación y el ledger. El paquete de entrenamiento funciona sin red ni SDK de Modal. Copiar únicamente `pipeline/__init__.py` y `pipeline/seafloor_v2/` al PYTHONPATH de la imagen. Para entrenar bastan Python ≥3.11, NumPy y PyTorch actual con CUDA. Se propone un proceso, una GPU L40S, A100 o H100 con BF16, dos CPU y 8–16 GiB de RAM del host con ficheros de hasta 8.192 recortes. No enviar el resto del repositorio.

## Pilotos y ejecución en GPU

```python
from pipeline.seafloor_v2.train import pretrain, finetune

# En dos llamadas sucesivas del orquestador, con el mismo Volume
ssl = pretrain(
    root="/work",
    seconds=90,
    seed=2743,
    batch=256,
    steps=20000,
    commit=volume.commit,
    experiment="pilot",
)
fit = finetune(
    root="/work",
    seconds=90,
    seed=2743,
    batch=128,
    steps=1000,
    commit=volume.commit,
    experiment="pilot",
)
```

Para el lote definitivo se omite `experiment` y se fija un objetivo de pasos a partir del rendimiento del piloto. Los valores anteriores sirven de ejemplo. Dimensionar cada piloto por debajo de 0,80 USD y las etapas a 5–7 USD cada una según coste medido y saldo. Aplicar el límite externo de duración y contabilizar el tiempo de arranque, E/S y persistencia. El reloj interno solo comprueba el tiempo entre iteraciones completas. Reservar margen adicional en el proceso que ejecuta la llamada.

* `seconds` limita cada invocación. `steps` es el objetivo total acumulado. En ajuste, cada paso incluye los cinco modelos LOBO y un sexto para transferencia externa. Por defecto se entrenan también los seis controles con inicialización aleatoria, en total doce actualizaciones por paso. Se pueden desactivar con `scratch=False` antes de comenzar una serie.
* La reanudación es automática con los mismos datos, rutas, semilla, lote, objetivo y configuración. Cambiar solo `seconds` y, si procede, `checkpoint_seconds` (120 por defecto). Un único escritor por ruta. Para una configuración o corpus distinto, elegir otra ruta de salida con `experiment="pilot2"`. El ajuste busca el encoder del experimento y, si falta, usa el canónico del mismo Volume. Esperar al encoder definitivo antes de iniciar el ajuste definitivo.
* `commit` es un callback opcional sin argumentos que se ejecuta después de cada guardado completo. Asegurar la persistencia final desde el orquestador. Cada llamada devuelve el resumen JSON con `step`, `steps_this_call`, `completed`, `samples`, `updates`, `setup_s`, `call_s`, `curve`, `weights_sha256`, `checkpoint_sha256` y configuración. `samples` cuenta las exposiciones del lote compartido entre brazos. `updates` incluye ambos brazos. Para el coste usar duración y facturación externas.
* El SSL informa además de ficheros abiertos, duplicados exactos entre ficheros, filas en ficheros abiertos, épocas completas y huella de sus hashes. La identidad previa a la lectura se calcula con nombres, tamaños y tiempos de modificación. Cada fichero abierto se verifica por SHA-256 y se vuelve a comprobar cuando se relee tras una pausa. Mantener el corpus inmutable. El recuento de exposiciones puede superar el número de recortes únicos.

| Objeto | Ruta dentro del Volume | Contenido |
|---|---|---|
| SSL | `/work/ssl/*.npz` | Solo `z` float32 [N,64,64], elevaciones en metros y NaN para huecos, ≥95 % medido por recorte, `res` float32 [N] en metros por píxel y `basin` cadena escalar. Recomendados 1.024–8.192 recortes por fichero. |
| Supervisado | `/work/supervised.npz` | Copiar exclusivamente `data/restricted/seafloor_v2/supervised.npz`. Incluye `z`, `res`, `fold` uint8 [N] e `y` int8 [N], barajados. Sin coordenadas, identificadores, predicciones, nombres de campañas ni regiones de transferencia externa. |
| Preentrenamiento | `/work/seafloor_v2/` | `ssl_resume.pt`, `encoder.pt`, `ssl.json`. |
| Ajuste | `/work/seafloor_v2/` | `fit_resume.pt`, `detectors.pt`, `fit.json`. |
| Experimento aislado | `/work/seafloor_v2/pilot/` | Mismos nombres si se usa `experiment="pilot"`. |

El padre verifica separación geográfica y de campañas del SSL respecto a **todas** las regiones evaluadas, incluida Florida. Un nombre de cuenca en los NPZ carece de evidencia espacial suficiente. Las entradas de entrenamiento son privadas incluso cuando se han eliminado los identificadores.

## Reproducción local

Desde la raíz del proyecto, con el entorno científico del Mac, dos hilos y los originales privados ya disponibles.

```sh
bash pipeline/seafloor_v2/run.sh test
bash pipeline/seafloor_v2/run.sh prepare
bash pipeline/seafloor_v2/run.sh prepare --verify
bash pipeline/seafloor_v2/run.sh evaluate --baseline-only --check-grids
# Tras descargar detectors.pt, fit.json y ssl.json a data/interim/seafloor_v2/
bash pipeline/seafloor_v2/run.sh evaluate --batch 96
```

El archivo supervisado ya está preparado. `prepare --verify` regenera y contrasta su SHA-256 sin sustituirlo. `test` usa ejemplos sintéticos. La ruta de entrenamiento CPU rechaza ejecuciones superiores a cinco pasos o lotes de más de 16. El evaluador usa exclusivamente CPU. Se midieron 281 recortes/s en una prueba corta con 480 filas y dos brazos de inferencia en el Mac. Reservar del orden de 35–45 minutos para las 586.775 propuestas. La estimación depende de la carga del equipo.

Descargar solo los tres archivos indicados para evaluar. Conservar el encoder final para reutilización. Los estados de reanudación permanecen en el Volume. En `data/interim/seafloor_v2/` se generan `supervised.json`, `baseline.json` y, tras inferencia, `metrics.json`. Los resultados individuales permanecen en memoria. La malla temporal de Florida se crea en `data/restricted/seafloor_v2/` con directorios 0700 y archivos 0600. El proceso comprueba la exclusión de Git, la reserva de 30 GiB y el límite adicional de 5 GiB. El pico local observado al reconstruir Florida fue de unos 2,6 GiB incluido el supervisado.

## Transferencia posterior a UK, Nueva Zelanda, Irlanda y Australia

Usar regiones independientes de las superficies de referencia. Congelar primero huellas de campaña, máscaras, referencias agrupadas, celdas excluidas y áreas. Excluir solapamientos con el SSL y entrenamiento del modelo correspondiente. Si no se puede demostrar independencia, etiquetar el resultado como exploratorio. Irlanda requiere el modelo que dejó fuera Irlanda. UK, Nueva Zelanda y Australia utilizan el modelo entrenado en las cinco regiones.

```python
from pipeline.seafloor_v2.local import guard
from pipeline.seafloor_v2.evaluate import (
    Scorer,
    load_weights,
    profile_scores,
    score_batches,
    summarize,
)

guard()
held = "external"  # usar "ireland" para Irlanda
scorer = Scorer(load_weights(), held, batch=96)
scores = score_batches(scorer, batches, len(xy))
scores["profiles"] = profile_scores(X, held)
aggregate = summarize(xy, chart, area_km2, scores)
```

* Preparar localmente la malla métrica a 4 m, con NaN en huecos, y aplicar `pipeline.refine.profiles.scan` con margen de 40 píxeles. Conservar el orden original de todas las propuestas, sin supresión previa. `X` son sus 311 descriptores y `xy` los centros proyectados [N,2]. `batches` entrega pares de índices de fila y recortes float32 [B,64,64] con el centro en [32,32]. `local.extract` recorta la malla con su margen. Para otras resoluciones, construir primero el mismo soporte métrico de 4 m.
* `chart` contiene centros de referencia independientes [M,2] en la misma proyección. `area_km2` es la superficie realmente evaluable corregida por escala. Cada píxel interior se cuenta una vez. Para combinar proyecciones independientes, separar sus coordenadas mediante traslaciones rígidas como en `region`. Los umbrales y la fusión se aplican al conjunto regional entero. Si faltan referencias, el resultado deja la curva indefinida.
* Solo `aggregate` puede salir del entorno privado tras revisar su granularidad. Nunca registrar ni exportar `xy`, predicciones, matrices individuales o recortes. No se consultan galerías. Los recortes centrados en referencias sin fondo continuo no permiten FROC. Ver el [protocolo de método y controles](../../research/audits/SEAFLOOR_V2.md).
