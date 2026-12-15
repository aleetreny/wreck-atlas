# Oleada 2 · El Océano Invisible

## Corte 1B · Validación espacial y temporal reproducida

El [ajuste final](OCEAN_V2.md) y la [revisión independiente](OCEAN_RED_TEAM_1B.md) sustituyen los ensayos anteriores. Se verificaron las cuatro resoluciones y las cinco particiones de entrenamiento, con un mínimo de 126,8 km entre anclas de particiones opuestas. La discriminación de registros observados favorece XGBoost con covariables de esfuerzo. El producto conserva el LGCP para analizar escenarios de sesgo. No se acredita capacidad predictiva de descubrimientos recientes en trazas DCDB nuevas. La prueba estricta tiene cero positivos en ambas ventanas y se conserva sin imputar resultados. La [verificación por celda](metrics/v2/spatial.json) exige coherencia de los márgenes de época y PPW, áreas no nulas y soporte explícito.

---

## Archivo de la fase 1A

Las siguientes cifras y decisiones corresponden a la entrega anterior. Sus enlaces a datos mutables se refieren a la copia local archivada de 1A.

**NO-GO para afirmar que la corrección descubre mejor los naufragios históricos.** El modelo reproduce patrones del inventario y permite comparar supuestos sobre la observación. La cantidad real de restos y la probabilidad absoluta de encontrarlos no quedan identificadas. La capa se entrega para evaluación local. Este informe sustituye al piloto, cuyas métricas prospectivas se retiraron tras la [revisión independiente](SPATIAL_REVIEW.md).

## Denominador y fuentes

- La malla anterior descartaba bloques secos antes de calcular la superficie de agua, con errores particularmente grandes junto a la costa. Ahora se asignan los 3.732.480.000 centros de 15 segundos de arco de GEBCO 2026 a H3 r4 y r5 en [el agregador nativo](../../pipeline/spatial/aggregate.cpp), ponderando por latitud. Se considera océano la componente principal de profundidad negativa con ocho vecinos y continuidad en la longitud ±180°. Se retienen 2.457.070.619 píxeles y se excluyen 6.521.899 píxeles negativos desconectados. La costa de esta malla es contemporánea y carece de resolución para muchas vías estrechas. No extrapolar a aguas interiores.
- Sobre 361.008.600 km², los píxeles clasificados como medición directa por TID pasan del 12,451 % en 2019 al 30,896 % en 2026. El código 11 multihaz cubre el 26,472 % en 2026. Los cambios de fuente, interpolación, resolución o compilación pueden cambiar el TID sin levantamiento nuevo. No se utilizó el cambio de TID como fecha del sonar.
- [Control independiente](metrics/native_grid_check.json) de 128 celdas por resolución mediante H3 en Python. Se rehicieron las asignaciones sobre 1.972.331 píxeles. La reconstrucción de la máscara con contexto local coincide en 125 de 128 celdas r4 y 126 de 128 r5. No se exige igualdad de conectividad local y global en bahías y lagunas. Las [pruebas](../../pipeline/tests/test_spatial.py) cubren la costura, conexiones diagonales, píxeles secos y límites entre celdas.
- [Inventario de fuentes y URLs](../../pipeline/spatial/config.py), [arrecifes](REEFS.md) y [ERA5](ERA5.md). Se revisaron 3.697 levantamientos IHO DCDB con trazas, 258.195 posiciones válidas de CLIWOC, observaciones ICOADS por época, 3.669 puertos con tamaño utilizable en el modelo, 13.640 ciclones IBTrACS, relieve y costa. Se emplea AIS moderno en sensibilidad. Una traza mide tránsito de campaña, sin información completa de ancho de barrido. Las posiciones de bitácoras y partes meteorológicos son muestras históricas de tráfico.
- Para oleaje se emplean 1.203 superficies WW3 de 2017 a 2026. Se cuenta el soporte válido de cada nodo. El muestreo nominal de 72 horas tiene huecos y puede perder extremos de corta duración. ERA5 aporta dos estadísticos del viento, calculados en 43.828 instantes de 1981 a 2010 por nodo de 1,5°. La interpolación de estos estadísticos no mejora la resolución meteorológica original. La superficie arrecifal desconocida permanece nula en las tablas. En el ajuste se centra y escala solo donde existe información dentro del entrenamiento y se añade un indicador de cobertura.

## Modelo e incertidumbre

Se estima un proceso de Cox loggaussiano discretizado con intensidad observada igual al producto de la intensidad latente por una fracción logística de detección. El área interviene en el recuento esperado. Se ajustan efectos del entorno y exposición, un campo gaussiano sobre vecinos H3 y un componente de observación con restricciones de signo. Se usan una estimación inicial y una aproximación variacional. La matriz de covarianza completa corresponde a los coeficientes globales. La aproximación factoriza los efectos por celda, por lo que puede subestimar la incertidumbre regional. Prior de detección, sesgo de archivo, estructura espacial y densidad latente pueden compensarse mutuamente.

Las simulaciones de r4 se suman por padre antes de tomar cuantiles en r2 y r3. En r5 se transfieren los coeficientes y el efecto espacial del padre r4. Los hermanos comparten la misma realización de ese efecto. Se omiten 156 celdas sin padre admisible. R5 cubre solo costa o plataforma y no constituye una medición independiente. Los intervalos del 90 % describen medias condicionales en el modelo y no la distribución del número de restos que aparecerá en una campaña. Los términos aditivos por celda excluyen el intercepto y el campo espacial. El [contrato](../../docs/FRONTEND_DATA_CONTRACT.md) fija unidades y agregaciones.

## Pruebas adversariales

1. Para las cinco particiones H3 r1 se excluyen del entrenamiento los centros a menos de 100 km de cualquier celda de prueba. Se repite dejando fuera una macrorregión cada vez. La [segunda comprobación](metrics/distance.json) usa centros nativos y distancia de haversine. Los mínimos fueron 100,064 y 100,015 km. De las trece regiones, se puntúan once. Se mantienen los denominadores de las dos restantes, que tienen menos de cincuenta referencias. Conocer la geometría de los nodos y el soporte oceánico está permitido. El campo no recibe los recuentos de prueba.
2. Las [pruebas temporales](../../pipeline/temporal.py) separan primera detección, última enmienda, última detección y año de pérdida. Se exige que la primera detección y la enmienda de entrenamiento sean anteriores al corte y coherentes con la última detección si se conoce. DCDB exige fin de campaña e ingreso en archivo anteriores al corte. Se excluyen relieve moderno, TID posterior, climatología moderna, arrecifes y AIS. Se evalúan versiones con y sin ETOPO1. Persiste selección de supervivientes al reconstruir el pasado con el registro actual y al exigir que una ficha no haya sido modificada. La máscara oceánica sigue siendo moderna. Por ello la prueba no acredita una reconstrucción histórica libre de sesgo.
3. Ante la escasez de pérdidas fechadas se añadió un [protocolo geográfico](../../pipeline/redteam_spatial/CAMPAIGNS.md) fijado en el commit `ed4a46b` antes del cálculo. Reserva zonas con trazas multihaz desde el corte y ninguna anterior en DCDB. La respuesta usa el catálogo contemporáneo también para entrenamiento. [Resultados completos](metrics/campaigns.json). No son descubrimientos prospectivos.
4. En el [contraste ambiental](metrics/environment.json) se compararon tres ajustes sobre una misma versión intermedia de 67.412 observaciones oceánicas y los mismos bloques. El LGCP completo alcanzó AUC de 0,9509 sin las dos extensiones, 0,9510 con arrecifes y 0,9484 al incorporar también viento. La precisión media pasó de 0,5975 a 0,5971 y 0,5850. Se conservó el ajuste con ambas fuentes para describir sus contribuciones, sin atribuirles una ganancia predictiva. En estos ajustes preliminares las referencias usaban varianza de Poisson. Evitar comparaciones de NB2 entre familias en ese archivo. El corte final corrige la asimetría.

## Resultados del corte con AUCHD completo

De las 69.616 anclas hidrográficas, 67.412 entran en r4 y 2.204 quedan fuera de la máscara. Se conservan las 69.616 en el catálogo. La [composición del soporte](metrics/prepared_points_summary.json) separa fuentes y resoluciones. La r4 contiene 211.667 celdas. R2 y r3 conservan los 67.412 eventos en 4.684 y 31.123 celdas respectivamente. La r5 conserva 64.942 eventos en 352.222 celdas tras limitar el dominio y excluir huérfanos.

Hay diferencias de densidad incluso al estratificar por profundidad. Entre 0 y 40 m se observan 10,625 registros por 1.000 km² en celdas con al menos un 50 % de medida directa y 1,229 en aquellas con menos del 10 %. Entre 40 y 100 m las cifras son 5,728 y 0,235. La proximidad portuaria, la selección de campañas y el interés por zonas con pecios conocidos pueden explicar parte de esa diferencia. El cociente no estima por sí solo la probabilidad de detección.

### Transferencia espacial y calibración

[Resultados completos](metrics/validation_summary.json). Se calcula la puntuación sobre las predicciones reunidas de los cinco pliegues. Mayor log-verosimilitud media por celda es mejor. La dispersión NB2 se ajusta por máxima verosimilitud con la media fija sobre el entrenamiento de cada modelo, sin consultar las etiquetas reservadas. No se reserva un tercer conjunto para calibración. El Brier mide el error cuadrático de presencia, menor es mejor. AP es precisión media. La clasificación logística conserva su probabilidad de presencia original.

| Modelo | AUC | AP | Log Poisson | Log NB2 | Brier | Predicho / observado |
|---|---:|---:|---:|---:|---:|---:|
| GLM Poisson | 0,9522 | 0,5911 | −0,39562 | −0,19721 | 0,02682 | 1,0108 |
| Logística tipo MaxEnt | 0,9548 | 0,5549 | −0,51436 | −0,20572 | 0,02706 | 1,0171 |
| XGBoost sin esfuerzo | 0,9577 | 0,6153 | −0,37281 | −0,19017 | 0,02572 | 0,9173 |
| XGBoost con esfuerzo | 0,9592 | 0,6315 | −0,34005 | −0,18691 | 0,02517 | 0,9333 |
| GLM adelgazado físico | 0,9515 | 0,5869 | −0,39485 | −0,19400 | 0,02663 | 0,9358 |
| LGCP físico | 0,9519 | 0,5984 | −0,41048 | −0,21145 | 0,02684 | 0,7480 |
| LGCP completo | 0,9484 | 0,5850 | −0,41351 | −0,21331 | 0,02755 | 0,7827 |

XGBoost con esfuerzo ofrece el mejor resultado global para reproducir el **catálogo observado** entre estas configuraciones. El LGCP completo subestima en torno a un 22 % la suma de registros fuera del entrenamiento. Gana a XGBoost ingenuo en tres de once regiones por AUC, en tres por AP y en una por log NB2. Los coeficientes de los controles lineales y los árboles de las dos variantes XGBoost se guardan en cinco pliegues y un ajuste completo. Tras recargarlos se rehicieron todas las medias y se cotejaron las métricas de los árboles con la validación. [Recibo de modelos](metrics/observed_reference.json).

### Pruebas de fechas y cobertura

- Con ETOPO1, los cortes 2015 y 2020 usan 18.105 y 24.077 registros de entrenamiento. Solo 16 y 13 detecciones posteriores tienen pérdida anterior documentada, en cinco y cuatro bloques. Las AUC de la intensidad latente son 0,9985 y 0,9990 frente a 0,9987 y 0,9992 de XGBoost ingenuo. Las diferencias de puntuación espacial condicional son −0,300 y −0,242 nats por detección. Una AUC mundial alta distingue con facilidad la costa de las regiones abisales y ofrece poca evidencia sobre el orden local.
- En el estrato estricto de nuevas trazas DCDB hay cero eventos fechados en ambos cortes. Las métricas quedan nulas. Admitir pérdidas sin fecha añade 58 y 36 casos, pero impide distinguir descubrimientos de naufragios recientes. El contraste de cambios en TID 11 a partir de 2020 tiene dos pérdidas previas documentadas en un solo bloque.
- La prueba geográfica adicional retira 11.915 y 3.236 celdas con 4.362 y 1.077 anclas contemporáneas. El LGCP obtiene AUC 0,9411 y 0,9247 frente a 0,9468 y 0,9307 de XGBoost ingenuo. Las ganancias por evento son −0,112 [−0,304, 0,194] y −0,012 [−0,417, 0,189] nats. En el subconjunto de 766 pérdidas conocidas anteriores a 2015, la diferencia es +0,218 [0,014, 0,434], con solo 6,06 bloques efectivos. El contraste principal y el mínimo de diez bloques efectivos del protocolo fallan. No se elige el subconjunto favorable.

### ¿Bastaría con recuperar las fechas de pérdida?

**No.** En el estrato de nuevas trazas DCDB, las 58 detecciones de 2015 en adelante se concentran en nueve celdas de tres bloques. Las 36 del corte de 2020 se concentran en tres celdas de un solo bloque. Son cortes solapados. Dentro de cada corte se descartaron duplicados de identificador, entidad y posición. Ningún caso tiene año de reporte de UKHO ni otra fuente enlazada que aporte la fecha. En el primer corte hay 57 registros acústicos y uno de buceo. En el segundo, los 36 son acústicos. La presencia de una traza en el año de detección no atribuye el hallazgo a esa campaña.

El [protocolo exploratorio](../../pipeline/redteam_spatial/DATING.md), fijado en `6427825` tras conocer los resultados agregados, mantiene los modelos y las 11.915 y 3.236 celdas de evaluación. Define *k* como el número hipotético de pérdidas anteriores al corte. Para cada *k* positivo se calculó la diferencia de AUC mediante sumas de rangos con empates y la diferencia de log-probabilidad por detección mediante asignaciones extremas dentro de cada conjunto de celdas ocupadas. La mejora conjunta exige que **la misma asignación** favorezca al LGCP latente sobre XGBoost ingenuo en ambas medidas. Los valores de la derecha suponen que todas las pérdidas son anteriores al corte.

| Corte y relieve | Alguna asignación mejora ambas | Todas las asignaciones mejoran ambas | ΔAUC con todas las pérdidas | Δnats por detección con todas las pérdidas |
|---|---|---|---:|---:|
| 2015 con ETOPO1 | k de 1 a 8 | Ningún k | −0,015128 | −0,253664 |
| 2015 sin relieve | k de 1 a 14 | Ningún k | −0,036107 | −0,201609 |
| 2020 con ETOPO1 | Ningún k | Ningún k | 0 | −0,109055 |
| 2020 sin relieve | k de 1 a 36 | k de 22 a 36 | +0,000103 | +0,159897 |

Por ejemplo, con ETOPO1 y 29 pérdidas anteriores a 2015, ΔAUC varía entre −0,044941 y +0,000056, pero la diferencia de log-probabilidad siempre es negativa, entre −0,368282 y −0,139046 nats. En 2020 con ETOPO1 todas las asignaciones empatan en AUC. Son extremos posibles, sin probabilidades asignadas ni fechas imputadas. Con cero pérdidas fechadas las métricas estrictas siguen sin poder calcularse.

La [enumeración independiente](../../pipeline/redteam_spatial/dating_check.py) cotejó los resultados de [la implementación por rangos](../../pipeline/redteam_spatial/dating.py) con 1.821.599 vectores de recuentos no vacíos para 2015 y 1.264 para 2020, en cada versión del relieve. Usó comparaciones por pares y sumas directas. La prueba unitaria verifica además las 127 asignaciones individuales no vacías de siete eventos sintéticos. Los [resultados por k](metrics/dating.json) incluyen las huellas y el máximo de bloques efectivos, calculado como el cuadrado del total dividido por la suma de cuadrados de los recuentos por bloque. Con todas las fechas favorables a la inclusión se obtienen 1,82 y 1,00 bloques efectivos. Incluso el máximo sobre cualquier subconjunto, tres y uno respectivamente, queda por debajo de los diez del criterio geográfico. Se necesita cobertura adicional en regiones independientes.

### Identificabilidad y decisión

Al variar el intercepto previo de detección de −2,5 a −0,5, la mediana del total latente se mueve entre aproximadamente 332.000 y 145.000. Los ajustes de sensibilidad tienen su propia configuración de muestreo. El cálculo de producción con el dominio completo da una mediana de 183.694 y cuantiles 0,05–0,95 de 122.392 a 285.771. La repetición de la inferencia en MPS con las mismas 69.616 anclas cambió la mediana anterior de 184.395 a 183.694. El archivo de resultados identifica el ajuste usado. Estas cifras dependen del supuesto de observación, de las decisiones de enlace y del soporte. **No publicar estos números como censo ni presentar la fracción latente como riesgo de navegación.** La decisión podría cambiar con campañas independientes que incluyan huella, fecha de sondeo, lista de detecciones y registro de pérdidas anteriores, con cobertura de suficientes bloques. No se usa información de anomalías privadas para validar el modelo.
