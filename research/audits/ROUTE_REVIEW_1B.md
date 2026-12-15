# Auditoría independiente del último viaje · Fase 1B

15 de diciembre de 2026 · Primer ensayo parcial · Unidad de análisis `rid`

**Recomiendo revisar 118 de las 11.157 observaciones con dos puertos distintos antes de presentar el itinerario como último viaje.** La prioridad es comprobar a quién pertenece el viaje y si el puerto concuerda con la provincia indicada. Exigir 0,90 en ambos puertos excluiría 1.503 observaciones y dejaría pasar 111 de las 118 señales. La confianza geográfica por sí sola resuelve poco de este problema.

## Alcance y denominadores

El cruce por `rid` dio 243.293 filas únicas en cada entrada y 243.293 coincidencias. Hay 99.725 filas con huella de texto, 78.468 huellas distintas y 46.447 filas con `confidence` del modelo. El ensayo mezcla registros procesados de distintas formas. El número de segmentos de inferencia no se deduce de estas filas.

| Medida en este corte | Resultado |
|---|---:|
| Observaciones con dos nombres de puerto | 19.538 |
| Dos identificadores distintos y presentes en el registro de puertos | 11.157 de 19.538 (57,1 %) |
| Pares ordenados de puertos distintos entre sí | 6.035 |
| Pares con ambos extremos atribuidos al modelo en `model_fields` | 4.540 |
| Pares con ambos extremos estructurados según `evidence` | 2.122 |
| Otras extracciones textuales, incluidas las 4.034 de NMHR | 4.495 |
| Observaciones con ubicación del siniestro | 10.204 de 11.157 |
| Sin ubicación, útiles únicamente como relación entre puertos en este corte | 953 de 11.157 |

Los 13.765 identificadores del registro local son únicos. En los pares completos hay cero referencias huérfanas, cero pares con el mismo identificador y cero con un solo extremo atribuido al modelo. En el conjunto de entrada hay 140 destinos retirados por `round_trip_unresolved`. Estas comprobaciones de integridad no validan la interpretación del viaje.

De los 10.204 casos ubicados, 4.401 llevan precisión `exact`, 3.032 corresponden a lugares documentales agrupados, 2.751 a ubicaciones aproximadas y 20 a polígonos o centroides. `has_exact_coords` suma 4.402 porque incluye un `chart_polygon`. Separaría la existencia de un par, la disponibilidad de un punto y la precisión del siniestro. Conservaría los pares sin punto para el cruce posterior de entidades. En esta fase no se pueden contar barcos únicos ni comparar la cifra con una entrega deduplicada.

## 1. El texto acredita otro hecho o a otro protagonista

El control `inspect_text` busca primero una construcción inglesa directa con los dos extremos y el sentido asignado. Para los pares del modelo que no cumplen esa prueba, aplica señales locales por fuente. Los denominadores de la tercera columna son los pares de cada fuente con ambos extremos atribuidos al modelo. Las tasas describen el cribado, no estiman el error del modelo.

| Fuente | Pares totales | Señales / pares del modelo | Qué comprobar y ejemplos por `rid` |
|---|---:|---:|---|
| WIID | 789 | 30 / 762 | No se identifica una salida del supuesto origen. Se usa la adscripción del barco en `WIID:W00255`, el apellido del capitán en `WIID:W01579` y el desembarco de supervivientes como destino en `WIID:W01980`. |
| BOEM_AK | 80 | 13 / 78 | Los traslados son posteriores al accidente o corresponden a otra nave. `BOEM_AK:p041-r10` sigue a la tripulación y `BOEM_AK:p452-r13` incluye evacuación aérea. |
| RAA | 76 | 12 / 75 | El indicio de dirección aparece dentro de una compraventa en `RAA:L1937:7761` o de un historial de domicilio y propietarios en `RAA:L1955:2331`. |
| AUCHD | 1.198 | 12 / 46 | De los restantes, 1.152 vienen de campos estructurados. En `AUCHD:shipwreck:6181` se enlazan empresas y en `AUCHD:shipwreck:3137` se mezclan etapas de servicio. |
| UKHO | 3.897 | 14 / 3.517 | Se cruza información previa con la cláusula de viaje. En `UKHO:10594`, `UKHO:12281` y `UKHO:3849` la salida explícita contradice al origen elegido y `crosscheck.origin_port` es falso. |

En total son **81 de 4.540** pares del modelo, 38 de ellos con punto de pérdida. Las señales buscan problemas concretos y tienen falsos positivos. Por ejemplo, `UKHO:33883` sí enlaza una salida y un destino a través de una cláusula intermedia. Conviene conservar ese caso como prueba de regresión.

**Dónde corregirlo.** `ground.validate` comprueba que el nombre esté presente. `fields.directed` admite hasta 85 caracteres antes y 52 después de un conector, puede atravesar puntos y acepta palabras muy frecuentes en otros idiomas. `extract_row` permite que esa coincidencia sustituya a una pareja previa. En `UKHO:39549`, `UKHO:62262` y `UKHO:62439` se declara el destino y se completa el origen con una mención empresarial o de construcción. En `UKHO:30537` se conectan episodios de años diferentes.

1. Comparar todas las menciones del par y priorizar la cláusula de navegación más corta ligada al barco y al accidente. Conservar su posición en el texto. Una salida y un destino explícitos dentro de la misma cláusula deben prevalecer sobre un arco largo que cruza al propietario, el astillero o un rescate. Conservar sólo el extremo acreditado cuando falte el otro.
2. Tratar por separado compraventas, traslados posteriores y narrativas con varios barcos. Aplicar los conectores de cada idioma en su contexto. Revisar discrepancias con el extractor previo antes de sustituir el par completo.
3. Evitar una prohibición general de los puntos. En 188 de los 4.538 pares del modelo con evidencia compartida hay punto seguido de espacio. En 124 de esos 188 vuelve a aparecer, dentro de la misma evidencia y después de la primera mención de origen, el par literal unido por un conector inglés directo. Se puede acortar la evidencia sin cambiar esos extremos. Los otros dos pares del modelo usan evidencias separadas, `BOEM_AK:p380-r03` y `RAA:L2008:216`. Comprobar el episodio compartido también en esa vía de extracción.

## 2. El identificador fijo omite la provincia y algunos muelles cambian de continente

**Provincia.** De los 22.314 extremos completos, 1.441 llegan por `fixed_id`. En 1.025 se pudo cotejar el segundo componente de la pista estructurada con el nombre ASCII de una división administrativa del país asignado en los índices locales de Canadá, Estados Unidos, Australia y Reino Unido. Hay **21 discrepancias en 21 observaciones**, todas de NS (21 de 1.021 extremos comparables de NS, repartidos en 708 observaciones). Los 21 extremos reciben 0,99. En ocho, incluso la ciudad indexada más cercana de la división indicada queda a más de 1.000 km del puerto asignado. Ejemplos reproducibles en `NS:2313`, `NS:2650` y `NS:2764`.

`extract.regional_fields` busca por ciudad y país final. `Locator.resolve` devuelve inmediatamente el identificador válido antes de interpretar la división intermedia. **Validar la pista completa antes de aceptar ese atajo.** Ante contradicción, volver a resolver con la división obligatoria y dejar pendiente sólo ese extremo si persiste el conflicto. Las divisiones del registro pueden ser aproximadas y las fuentes pueden usar límites históricos. La distancia a ciudades es una prueba de plausibilidad, sin valor de frontera administrativa.

**Muelles.** En NMHR, once extremos de siete pares acaban en la designación inglesa de muelle. Ocho extremos de seis pares terminan fuera de Reino Unido al eliminar ese sufijo. En `NMHR:86f6f69efb49…` y `NMHR:c55d557f47c9…` se combinan dos muelles de un trayecto local como puertos de países diferentes. Conservar el nombre completo y buscar primero el puerto padre indicado en la misma cláusula. Si ambos muelles pertenecen al mismo complejo, conservar el traslado local por separado.

**Granularidad.** Hay 460 pares con al menos un `port_complex_alias`. Además, `gn_2637986` reúne 37 menciones de la margen norte, 63 de la sur y una sin especificar. Conservar la variante original y distinguir el complejo de la localidad. En 5.669 pares interviene alguna regla de homónimos. Rechazarlas todas sacrificaría más de la mitad del grafo.

## 3. Sentido del viaje, alternativas y duplicados

En 9.035 pares textuales, la búsqueda literal inglesa encuentra 8.397 con una expresión en el sentido asignado y **cuatro con una expresión inversa**. Los grupos pueden solaparse. En `WIID:W02910` el sentido opuesto es el del otro barco de una colisión. `AUCHD:shipwreck:2288` reúne versiones enfrentadas, `NMHR:6400d4a2d6c5…` deja abiertos ambos sentidos y `NMHR:60be23a38eee…` considera dos barcos y una posible confusión documental. No hay base para invertir automáticamente ninguno. En siete registros hay una disyuntiva justo después del fragmento retenido, incluido uno de esos cuatro. Marcar las alternativas y conservar la procedencia de cada versión.

Como contraste independiente, se formaron pares de observaciones con nombre normalizado de al menos cuatro caracteres, año coincidente y ubicación disponible a ≤25 km. Se usó el año de pérdida materializado o, en su ausencia, el año al inicio del relato. Entre fuentes distintas coincidieron ambos identificadores en el mismo sentido en **332 de 352** comparaciones. Dentro de una misma fuente coincidieron **74 de 78**. No hubo inversión exacta en esas 430 comparaciones. Al quitar el límite aparecen dos inversiones, a 36 y 51 km, entre ellas `UKHO:18936` y `NMHR:a69bd4bc19a1…`. Son candidatos a revisión de identidad. El bloqueo por nombre y año puede juntar homónimos o perder variantes, y distintas fuentes pueden compartir documentación. Los pares no equivalen a duplicados confirmados.

## 4. Separar el viaje previsto, el último tramo y las escalas

- **80 de 9.035 pares textuales** presentan una pista de itinerario y ninguno lleva escalas estructuradas. En 51 la marca de paso sigue inmediatamente al fragmento elegido, en 23 aparece dentro del nombre de un extremo y en seis se menciona la última salida después del fragmento. `UKHO:7005` ilustra la primera situación y `NMHR:25cb3b252737…` la tercera. Una vía marítima o una escala prevista tampoco demuestra que se alcanzara ese punto.
- Hay 189 pares con `intermediate_ports`. En 22 se sustituyeron los extremos por campos regionales y subsisten escalas del texto. `AUCHD:shipwreck:3008` repite el origen como escala y `AUCHD:shipwreck:2075` incorpora el nombre de otra nave. En el catálogo de entrada, nueve de las 373 filas con escalas carecen de al menos un nombre de extremo.
- `fields.extract_row` limita las escalas a la coincidencia que acaba en el destino. `regional_fields` puede reemplazar ambos extremos sin revalidar las escalas. Extender la lectura hasta el fin de la cláusula, separar las escalas previstas de la última salida documentada y revalidar o limpiar las escalas al sustituir el par. Se puede conservar el origen y destino global aunque el último tramo quede pendiente.

## 5. Coste del control y recuperación de cobertura

La unión por `rid` de las señales de rol (81), división administrativa (21), muelle (6), sentido inverso (4) y disyuntiva (7) suma **118 observaciones distintas**. Si se apartaran provisionalmente, quedarían 11.039 de 11.157 (98,94 %) y 10.131 de 10.204 con punto. Las señales de escalas se revisan aparte. Las 118 son una cola de revisión diseñada en este corte. Ni la ausencia de señales certifica una ruta ni su presencia demuestra un error.

**Prueba local de recuperación en NMHR.** Entre registros sin pareja completa pero con el otro identificador disponible, el extractor confunde en 102 casos un sustantivo de tipo de embarcación con el origen y corta 50 destinos en una abreviatura. La prueba vuelve a leer la construcción de salida anidada o recompone la abreviatura. Sólo propone candidatos cuando esa grafía tiene un único identificador observado en NMHR sin método de calificación explícita y diferente del otro extremo.

| Reparación | Elegibles | Relectura posible | Candidatos | Ejemplo |
|---|---:|---:|---:|---|
| Priorizar la salida dentro de la cláusula en `extract.ROUTE` | 102 | 93 | 68 | `NMHR:08f32f54015b…` |
| Proteger la abreviatura antes de cortar por punto | 50 | 47 | 32 | `NMHR:06f567fb39ab…` |

Son **100 candidatos distintos** para volver a geocodificar. El índice se deriva del mismo ensayo y puede reproducir errores. La prueba no ejecuta el localizador ni suma estas filas a la cobertura. Quedan además 226 casos de NMHR con el otro puerto resuelto y la designación ambigua del complejo `gn_2637986`, y 121 de WIID concentrados en tres topónimos. Conviene revisar estas familias con el registro local manteniendo la distinción entre complejo y puerto concreto.

## Reproducción

Desde la raíz, ejecutar el control independiente en memoria. El argumento opcional `--ids` muestra los identificadores completos de cada grupo de revisión y recuperación. Los ejemplos NMHR de arriba usan prefijos de `rid`.

```sh
PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 \
PYTHONPATH="$PWD/_local/deps:$PWD" /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python \
  -B pipeline/route_check_v2/audit.py --ids
```

DuckDB 2.0.1, dos hilos, sin importaciones del extractor ni del localizador. El control imprime las huellas SHA-256 de las seis entradas y comprueba que no cambien durante la lectura. Para este corte las entradas principales son `check-fields.parquet` (`462b7e25fe24e3bdd19283439287b740a572603e5dd84163455c10b1b96e4c89`) y `observations.parquet` (`e641b14889db0c067f5a960912679f476ea1dcc8dc4196b5a8b4bcc3a0ab49f6`). La referencia geográfica es el registro preliminar local `ports_v2_preview.parquet` con sus índices administrativos y de ciudades. Repetir el control si cambia alguna entrada.

El ensayo es parcial y el análisis es diagnóstico. No se usaron anotaciones ciegas ni se midieron precisión, exhaustividad o F1. El orden recomendado es corregir el atajo geográfico y la selección de cláusula, revalidar las escalas, volver a analizar las dos familias truncadas y repetir los denominadores por fuente tras la resolución de entidades.

## Repetición sobre el lote completo y conciliación con entidades

El comando `python -m pipeline.route_check_v2.audit --final` lee la tabla definitiva del extractor y el registro de puertos de 1B. El hash de `fields.parquet` es `f454f984a5cbed8cbb67fbdbb789f0a9d9878ee7dcbca3140c5aaccc1fb9f289`. Entraron 99.732 textos no nulos y resultaron 11.434 observaciones con puertos distintos, 6.076 pares ordenados distintos, 10.528 observaciones con ubicación y 906 sin ella. Las 8.805 extracciones atribuidas al modelo con dos extremos tienen evidencia compartida. No hubo contradicciones en los 990 extremos con división comprobable. El control de provincias sólo valida los extremos que permiten esa comparación.

Persisten dos alertas por la expresión de navegación intermedia en UKHO. En 33883 se menciona la salida del Tyne seguida de un viaje a Horsens y en 38171 la salida de Durres con destino a Porto Marghera. Se conserva el sentido declarado de ambos viajes. Cero alertas de dirección inversa dentro de una misma narrativa, alternativas inmediatas, muelles extrarregionales o escalas heredadas tras sustituir los extremos. De los 54 pares con indicación de paso posterior al tramo, 43 conservan una escala reconocida. Se trata de intención de viaje. Las reglas se diseñaron a partir del diagnóstico anterior, por lo que esta repetición comprueba la corrección de casos y no proporciona una estimación independiente de exactitud.

El contraste entre observaciones de distintas fuentes dentro de 25 km encuentra 467 coincidencias de sentido entre 510 pares y dos inversiones. Entre miembros de una entidad enlazada hay 51 grupos con extremos contradictorios en Unified, uno de ellos invertido, y cuatro grupos en Core. El generador excluye estas alternativas del grafo y conserva los testimonios por separado. Quedan 9.886 rutas Unified y 5.830 en Core. No sumar las dos vistas.
