# Bloque E · El Océano Invisible v2

## Estado del ensayo de integración del 15 de diciembre de 2026

**Ensayo local con enlaces y campos v1, más observaciones públicas provisionales.** Las cifras de esta sección sirven para comprobar el flujo. El enlace 1B y su extracción final aún estaban en preparación. Para reemplazar el ensayo se ejecuta `bash pipeline/ocean_v2/run.sh` desde la raíz. El [contrato de integración](../../pipeline/ocean_v2/README.md) indica los archivos, su significado y las comprobaciones de entrega.

La versión de ensayo se identifica por los primeros doce dígitos SHA-256 de `linked.parquet` v1 (`9532281f1a97`), `fields.parquet` v1 (`58d6a7f4650a`) y `unified/observations.parquet` (`e641b14889db`). Se reutilizan los enlaces de 135.933 filas v1. Las demás observaciones se dejan como entidades independientes. Las etiquetas v1 se cruzan por identificador, sin ejecutar ningún modelo local de lenguaje o visión. El ensayo no mide el efecto del nuevo extractor.

El manifiesto de `data/interim/ocean_v2/export/ocean/` incluye las huellas completas del código, fuentes y productos, las versiones y el modo de ejecución. El ensayo queda marcado con `ocean_backend_ready=false`. Solo la reconstrucción final satisfactoria marca la entrega espacial como disponible. La decisión `product_backend_ready` corresponde al integrador del paquete. `academic_human_gold_certified` queda en `pending_human_review`.

## Qué se cuenta

Se acepta una sola ancla del catálogo por entidad. La tasa principal exige simultáneamente un sitio, fuente hidrográfica admitida, autoridad primaria, posición válida marcada como exacta o representativa de polígono de carta, y licencia distinta de enriquecimiento exclusivo o restricción NC/ND. LINZ topográfico se conserva aparte. El atributo de exactitud procede del catálogo y no garantiza precisión métrica. La consulta estricta de `n_obs_strict` exige que todas las observaciones de la entidad superen el filtro estricto.

De 243.293 observaciones resultaron 231.036 entidades **provisionales**. Las 71.998 anclas hidrográficas incluyen 96 repeticiones de identificador original LINZ que conviene cotejar en `repeated_linz_original_ids_among_anchors` tras el enlace definitivo. Se conserva la identidad suministrada por el productor. De las anclas admitidas en r4, 46.493 son UKHO, 14.119 ENC, 3.203 SHOM, 2.814 AWOIS, 1.870 JCG, 845 KART, 338 LINZ, 214 INFOMAR y 78 PL_GDYNIA.

| Población provisional | Entidades | Con posición | Dentro de r4 | Dentro de r5 |
|---|---:|---:|---:|---:|
| Sitios, incluidos los aproximados | 153.276 | 153.276 | 148.297 | 143.738 |
| De ellos, anclas hidrográficas | 71.998 | 71.998 | 69.974 | 67.582 |
| Documentos | 54.460 | 53.666 | 53.155 | 52.637 |
| Sucesos históricos | 6.458 | 0 | 0 | 0 |

Las 16.672 entidades de clase `unlocated` y 170 `hulk` quedan fuera de las cuatro filas. Las posiciones documentales de NMHR o NRHE pueden concentrarse en un topónimo. Los 53.155 documentos con soporte r4 y los 6.458 sucesos históricos sin posición ilustran por qué se necesita conservar el contraste, también fuera del mapa. Las ubicaciones imprecisas de OXREP, MaSS y Kulturminner se contabilizan en la distribución de sitios. Los registros documentales pueden aportar atributos a un enlace existente sin crear anclas. Las celdas sin soporte no se aproximan al centro marino más próximo.

| Malla | Celdas | Anclas | Anclas con proxy PPW |
|---|---:|---:|---:|
| r2 | 4.684 | 69.974 | 5.495 |
| r3 | 31.123 | 69.974 | 5.495 |
| r4 | 211.667 | 69.974 | 5.495 |
| r5 | 352.222 | 67.582 | 4.893 |

El modelo usa la reconstrucción nativa en superficie de agua conectada descrita en la [auditoría de oleada 2](AUDIT_WAVE_2.md). R2 y r3 suman las realizaciones de r4 antes de calcular cuantiles. R5 vuelve a evaluar los predictores costeros con el efecto espacial compartido del padre. Se omiten 156 celdas sin padre admisible. Un punto puede pertenecer a distintas ramas H3 al indexarlo directamente en r4 y r5. La conservación del recuento se exige de r4 a sus padres.

## Épocas, causas y contaminación potencial

Se prioriza el año estructurado, después el año de extracción y finalmente intervalos cerrados íntegramente contenidos en una época. Dentro de cada prioridad se elige primero el ancla, luego las autoridades primarias, la apertura estricta y el identificador en orden léxico. Los intervalos que cruzan varios cortes no se convierten en años puntuales. Los años negativos se conservan y el cero se considera ausente. Las discrepancias entre épocas dentro del nivel utilizado quedan sin asignar. La elección de causa y PPW sigue la misma prioridad de procedencia. Hubo 39 grupos con varias causas propuestas en el ensayo.

| Época editorial | Sitios regionales r2 | Anclas r4 |
|---|---:|---:|
| Antigüedad, hasta 500 | 1.994 | 0 |
| Vela, 501–1849 | 1.753 | 128 |
| Vapor e industrial, 1850–1913 | 7.703 | 917 |
| Periodo de las guerras mundiales, 1914–1945 | 10.284 | 6.117 |
| Moderna, 1946–2026 | 10.248 | 7.230 |

Las cinco épocas tienen un LGCP descriptivo regional de sitios, con covariables ponderadas por superficie. El ajuste hidrográfico r4 por época o PPW requiere al menos diez celdas ocupadas para no ajustar sobre evidencia aislada. Es una regla de soporte operativo. La Antigüedad carece de anclas en este ensayo, por lo que sus predicciones finas quedan nulas. Las anclas r4 sin época son 55.582. El sesgo de datación limita las comparaciones entre periodos. Cada ajuste conserva los predictores de tráfico asociados a su época y prescinde de ellos para la Antigüedad. El entorno y el esfuerzo de archivo son contemporáneos.

Se acepta el indicador PPW de carga de hidrocarburos, petrolero, combustible declarado o el proxy de propulsión y tonelaje. El estado desconocido no equivale a ausencia de combustible. El modelo PPW estima la distribución de anclas con indicios registrados bajo los supuestos del proceso. No permite inferir volumen, corrosión ni probabilidad de vertido. La tabla larga de causas preserva la clase desconocida y usa una lista cerrada de categorías para evitar introducir texto libre.

## Validación espacial

Se estima un proceso observado con media igual al producto del área en miles de km², intensidad latente y fracción logística de detección. El LGCP reutiliza el campo gaussiano de vecinos H3 y la inferencia variacional de [models_lgcp.py](../../pipeline/spatial/models_lgcp.py). La detección y la intensidad no están identificadas por separado. Los intervalos del 90 % sobre medias condicionales dependen de las restricciones, el prior de detección y la aproximación variacional. El percentil `blindspot_score` facilita la comparación regional de escenarios. Ningún valor acredita una detección.

Los controles XGBoost de Poisson usan el mismo desplazamiento de área. Uno incorpora esfuerzo y otro solo entorno y exposición. La alternativa bayesiana es una regresión de Poisson con priors gaussianos centrados, desviación 5 en el intercepto y 1 en los demás coeficientes, aproximación de Laplace e integración lognormal de la media. La probabilidad de presencia se calibra sobre el logaritmo de esa media usando una logística regularizada. Se reserva para ello el pliegue siguiente dentro del entrenamiento y se separa de los datos de ajuste interno por 100 km. Después se reestima la regresión con todo el entrenamiento exterior.

Se reservan cinco pliegues por padres H3 r1, excluyendo centros de entrenamiento a menos de 100 km del pliegue exterior. Para cada método se estima una dispersión NB2 exclusivamente en su entrenamiento. Las métricas se calculan reuniendo las predicciones externas con sus dispersiones respectivas. El orden se evalúa por recuento esperado. Brier y el error de calibración ECE de diez grupos usan probabilidad de presencia. AP es precisión media.

| Método | AUC | AP | Log Poisson por celda | Log NB2 por celda | Brier | ECE | Predicho / observado |
|---|---:|---:|---:|---:|---:|---:|---:|
| XGBoost sin esfuerzo | 0,9594 | 0,6376 | −0,38525 | −0,19500 | 0,02563 | 0,01067 | 0,9363 |
| XGBoost con esfuerzo | 0,9611 | 0,6538 | −0,35518 | −0,19136 | 0,02488 | 0,00968 | 0,9353 |
| Bayesiano calibrado | 0,9549 | 0,6239 | −0,38324 | −0,19444 | 0,02581 | 0,00208 | 1,0471 |
| LGCP adelgazado | 0,9513 | 0,6210 | −0,40809 | −0,21309 | 0,02700 | 0,02046 | 0,8678 |

XGBoost con esfuerzo consigue la mayor AUC y el menor Brier de este ensayo sobre el inventario. El bayesiano tiene el menor ECE. Estos resultados están condicionados a la población provisional y a la partición. No permiten concluir superioridad para hallazgos futuros.

## Cortes temporales y controles de fuga

Se reutilizan la auditoría de fechas, el criterio de entrenamiento y la puntuación condicional de [temporal.py](../../pipeline/temporal.py). El dominio se reconstruye independientemente de la malla de producto. Se enumeran las celdas H3 r4 del globo y se conserva cada una con al menos una elevación negativa de ETOPO1 en los centros de sus hijos r6. El fichero de relieve local conserva metadatos de 2013. Se usan 212.058 celdas y el área completa del hexágono como exposición. Puede haber aguas interiores y se pueden perder entrantes estrechos.

El modelo histórico solo recibe profundidad, relieve, fracción de plataforma, fracción terrestre, posición esférica y kilómetros DCDB cuya campaña empezó, terminó e ingresó en el archivo antes del corte y en ese orden. No recibe la máscara o TID de 2026, las campañas posteriores, la fecha de pérdida extraída, atributos del enlace actual ni resultados batimétricos privados. Las nuevas trazas intervienen únicamente como estrato de evaluación. Los modelos se vuelven a entrenar por corte y las puntuaciones se congelan antes de incorporar los casos de prueba.

- Entrenamiento UKHO por identificador original. Se exige primera detección anterior, enmienda anterior, última detección anterior cuando consta y cronología compatible con la pérdida. Se comprueba que eliminar las filas posteriores conserva los identificadores de entrenamiento.
- Prueba principal en 2015–2019 y 2020–2024 con sensor físico y pérdida anterior al inicio. Se retira cualquier identificador original o entidad UKHO con detección previa, incluso cuando la ficha anterior quedó fuera del entrenamiento por revisión tardía. Se eliminan duplicados dentro de la ventana y se comprueba la disyunción por fila, identificador original y entidad.
- Las fechas de pérdida enlazadas o extraídas se evalúan aparte. No sustituyen la fecha de descubrimiento. Se informa además de la sensibilidad con pérdida desconocida, de los años 2025–2026 por separado con el modelo y el umbral de pérdida de 2020, y de las fechas de descubrimiento arqueológico de MaSS y DARMC con posición aproximada. El campo SORDAT de LINZ es fecha de fuente y queda excluido.
- La métrica espacial condicionada normaliza las puntuaciones sobre el dominio sin ajustar el total a los sucesos de prueba. La diferencia se expresa en nats por detección entre intensidad latente y XGBoost sin esfuerzo. Se remuestrean bloques H3 r1 emparejados. Con menos de diez bloques positivos se omite el intervalo. La presencia de trazas en el año de detección no permite atribuir el hallazgo a una campaña.

| Prueba en el ensayo | 2015–2019 | 2020–2024 |
|---|---:|---:|
| Registros de entrenamiento dentro del dominio | 17.988 | 23.867 |
| Última enmienda de entrenamiento | 2014 | 2019 |
| Casos retirados por identidad anterior | 1 | 0 |
| Detecciones con pérdida previa estructurada | 3 | 8 |
| Bloques efectivos de esas detecciones | 1,80 | 2,91 |
| Diferencia LGCP latente frente a XGBoost sin esfuerzo, nats por detección | −0,151 | −0,536 |
| Detecciones al incorporar pérdidas sin fecha | 499 | 466 |
| Celdas con primeras trazas DCDB en la ventana | 8.679 | 3.236 |
| Pérdida previa y detección compatible con la nueva traza | 0 | 0 |
| Incluidas las pérdidas sin fecha en esas celdas | 4 | 29 |
| Casos arqueológicos con pérdida previa, exploratorios | 3 | 6 |

En 2025–2026 hay cinco detecciones con pérdida estructurada anterior a 2020. Se mantienen separadas por censura. Las extracciones de año no están disponibles en el ensayo. Las pruebas sintéticas comprueban que una fecha adicional solo cambia la respuesta ampliada. En el corte real, consultar `additional_only` y `extracted_only` en cada ventana.

**No hay evidencia para declarar que la corrección de esfuerzo prediga mejor hallazgos históricos.** Los casos estrictos con trazas nuevas son cero y sus métricas permanecen nulas. Los 29 casos de la segunda ventana que dependen de admitir pérdidas sin fecha se concentran en un solo bloque. La instantánea actual introduce selección de supervivientes y revisiones. Se necesita una huella de campaña vinculada a detecciones y cobertura anterior para atribuir descubrimientos. Ni los años de sensor ni una coincidencia de celda resuelven esa falta de evidencia.

## Comprobaciones de entrega

Se ejecutó dos veces la ruta integral de ensayo con CPU local y tres hilos. La última ejecución superó ocho pruebas unitarias, incluidos el contrato Parquet de fase 1B con datos sintéticos, años y límites temporales, exclusión por identidad, denominadores y aislamiento de calibración. También se verificaron la recarga de los estados LGCP y árboles, la conservación por padres, la coincidencia de las capas temáticas, las filas PPW, las claves H3 y la conciliación de la referencia fuera de muestra con el mapa. El control estático de Ruff terminó sin incidencias.

Los ajustes repetidos con la misma población hidrográfica reprodujeron las métricas de la tabla espacial al redondeo indicado. El total LGCP fuera de muestra pasó de 60.721,7 a 60.722,2 entre ejecuciones. Las huellas identifican una compilación concreta y no garantizan identidad binaria entre ajustes. Se cotejaron 39 huellas de entradas y código y 52 de productos en la segunda compilación. La entrega local ocupa unos 238 MiB y el SHA-256 de su manifiesto de ensayo es `7d906dede2a65eeda86da0fc9909f740dd8f780f7040e684bb0fb9c964f8274e`. El comando no publica el paquete ni actualiza este documento al ejecutar la fase definitiva.
