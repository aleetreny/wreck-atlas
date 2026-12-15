# Revisión independiente de la oleada espacial · 15 de diciembre de 2026

> Informe del piloto inicial. Las referencias de línea y los recuentos de esta revisión corresponden a la versión anterior a la reconstrucción nativa. El [contraste tras las correcciones](AUDIT_WAVE_2.md) indica qué objeciones permanecen.

**Dictamen. Hay que corregir la malla y repetir el ajuste antes de interpretar densidades o publicar estimaciones de pecios sin observar.** El error de superficie afecta al denominador de 41.436 de las 68.579 entidades que entran en r4. La evidencia temporal permite estudiar dónde se incorporan registros UKHO bajo supuestos explícitos. Sigue sin demostrarse que el modelo recupere la intensidad histórica o anticipe hallazgos en campañas multihaz nuevas.

He revisado el código de `pipeline/spatial/`, `temporal.py`, `relief.py` y `ocean.py` y comprobado las entradas intermedias. La muestra es `data/interim/model_points.parquet`, SHA-256 `2c6a677a8f83bff12f9d5bc7dc5daa6142fbe6e14447743a25dc9b0e48218a1d`. Son 69.616 entidades hidrográficas únicas. No he evaluado los resultados del reentrenamiento en curso, la carpeta de distribución ni el informe del piloto. Las referencias cortas a módulos espaciales parten de `pipeline/spatial/`.

## 1. Bloqueante · Superficie de agua y universo observado

**Error reproducido en `build_h3_grid.py:287–295,341–349,403–434`.** Cada bloque de 12 × 12 píxeles se asigna por su centro. Antes de contar el denominador se eliminan los bloques sin agua. El cociente utilizado es la fracción de agua de los bloques que contienen agua. Multiplicarlo por toda la superficie de la celda sobrestima la superficie mojada y reduce la densidad observada. También afecta al término de exposición de Poisson, a la fracción terrestre de los vecinos y a las agregaciones ponderadas.

Reconstruí los **25.920.000 centros** a 3 minutos de arco, incluidos los secos. Para aislar el error mantuve el numerador guardado, la asignación por centro y el área H3 del código. El denominador de control es 144 por el número total de bloques en la celda. Reproduje la fracción original con el número entero de bloques retenidos y comprobé que nunca supera el total. Es un diagnóstico de esa discretización, no una medición geodésica de referencia.

| Comprobación en r4 | Resultado |
|---|---:|
| Bloques secos omitidos dentro de celdas con agua | 675.505 |
| Celdas afectadas / ocupadas afectadas | 12.884 / 3.582 |
| Entidades con área inflada ≥2× / ≥5× / ≥10× | 10.315 / 2.796 / 1.172 |
| Área de todas las celdas, original → control | 367.161.128 → 361.989.598 km² |
| Área de las ocupadas, original → control | 14.501.917 → 13.178.808 km² |
| Celdas ahora por debajo del umbral de 0,5 km² / entidades | 318 / 95 |

En r5 se añade otra selección en `build_h3_grid.py:383–393,1134–1138`. Se descartan también bloques profundos antes de resumir profundidad, TID y superficie. Las celdas cercanas a costa compuestas solo por bloques profundos pueden desaparecer antes del filtro final. No extrapolar las cifras r4 a r5.

**Corrección.** Seleccionar primero las claves de interés y agregar todos sus bloques. Ponderar por superficie esférica de píxel y comprobar en una muestra costera contra asignación nativa, especialmente en r5. Separar mar conectado, aguas interiores y depresiones bajo cero, pues `elev < 0` no distingue esos casos. Invalidar los cuatro cachés GEBCO de `build_h3_grid.py:1114–1130`. Recalcular vecindarios, soporte, covariables, modelos, validación y derivados. Fijar el umbral en km² o porcentaje de forma explícita. La línea 462 usa km² aunque el comentario dice porcentaje.

**Pérdidas por cobertura.** El cruce izquierdo de `validate_spatial.py:199–208` omite 1.037 entidades en r4, de ellas 637 ENC, 237 UKHO y 163 AWOIS. En r5 faltan 4.290, donde sí se espera cobertura parcial. Registrar por fuente las entradas admitidas, fuera de máscara y fuera de banda, con conservación de totales. Mantener fuera de la intensidad marina las posiciones sin soporte verificable. El agregado de recuentos r2/r3 aplicado en `ocean.py:106–113` solo verifica lo que sobrevivió al cruce.

## 2. Bloqueante · Fechas de detección, cobertura y disponibilidad real

### Qué mide cada etiqueta

`prepare_points.py:197–225` acepta pérdidas de fecha desconocida en `_hist` y no excluye detecciones anteriores al hundimiento al entrenar. `pipeline/temporal.py:120–173,218–233` sí filtra esa inversión y distingue la pérdida previa conocida. Usa las observaciones originales UKHO de `linked.parquet`. Verifiqué correspondencia uno a uno de las 46.793 entidades UKHO, celda r4 y año de detección con el catálogo de modelado. Este último añade 647 años de pérdida por enlace. Las dos evaluaciones responden a poblaciones diferentes.

| Dentro de la malla, hasta 2026 incluido | Corte 2015 | Corte 2020 |
|---|---:|---:|
| Registros anteriores con detección previa a la pérdida en la tabla fusionada | 64 | 65 |
| Etiqueta amplia `_hist` / pérdida desconocida | 9.244 / 9.189 | 5.285 / 5.257 |
| De la amplia, sensor «None reported» | 7.982 | 4.594 |
| Cinco sensores de `temporal.py` / pérdida previa conocida | 1.102 / 16 | 593 / 13 |
| En celdas DCDB nuevas, cinco sensores / pérdida previa conocida | 89 / 0 | 36 / 0 |
| De los anteriores, detectados antes del primer año DCDB de la celda | 31 | 0 |

**En ambos cortes hay cero casos con sensor y pérdida previa conocida en el subconjunto exclusivamente DCDB nuevo.** Un año de detección y una traza dentro de la misma celda no prueban que esa campaña encontrara el pecio. En 2015, incluso en la etiqueta amplia, 94 de 340 detecciones preceden la primera traza. Los cinco sensores incluyen vídeo, buceo y láser. La categoría acústica tampoco identifica por sí sola el multihaz. El campo original es `original_detection_year` y el año de pérdida procede de `date_sunk` según `pipeline/normalize.py:166–196`.

En `temporal.py:176–193`, la unión de DCDB con el cambio TID de 2020 recoge **los mismos 593 positivos** que el conjunto global. Solo cambia el conjunto de comparación. La condición TID sola recoge además **5.849 de 6.036** detecciones de esos sensores anteriores a 2020 dentro de malla, sin exigir antigüedad de la pérdida en este control. De las 593 posteriores, 222 están en celdas con fracción TID 11 de 2026 igual a cero. Esto indica ausencia de ese código en el agregado y no descarta un sondeo real.

`build_h3_grid.py:323–338` trata la transición a cualquier código 10–17 como cobertura directa nueva. El código 70 de 2019 puede incluir multihaz previo en una cuadrícula mixta, según el HTML incluido en el ZIP local de 2019. El atributo `comment` del NetCDF TID de 2026 distingue el 11 de mediciones ópticas, cartas y combinaciones. En 231 de las 593 detecciones la suma de fracciones directa e indirecta de 2019 es inferior al 5 %. Una reclasificación de procedencia es compatible con los datos.

**Corrección.** Nombrar por separado detección UKHO, pérdida anterior documentada, cambio TID y primera traza en DCDB. Exigir para el objetivo de campaña un polígono de barrido, tecnología y fechas compatibles, historial de cobertura previa y evidencia de vinculación. Si falta, informar el contraste como no estimable. Usar `original_id` en los controles además de `rid`. Hay un ID original compartido entre entrenamiento y prueba física de 2015, con dos nombres y posiciones distintas en la misma celda. Requiere revisión, sin asumir identidad. En los modelos por época solo 14.576 de 69.616 entidades tienen año de pérdida, 14.339 de ellas UKHO. ENC y KART no aportan años. Informar composición por fuente y zona antes de comparar épocas.

### Qué se podía conocer en la fecha de corte

Reproduje la longitud DCDB por celda de `build_h3_grid.py:536–616` con las geometrías locales y comprobé concordancia numérica en ambos cortes. El programa usa el año inicial del sondeo. `acquire_covariates.py:225–238` guarda también final e ingreso, que no intervienen en el filtro.

| DCDB | Antes de 2015 | Antes de 2020 |
|---|---:|---:|
| Campañas consideradas anteriores | 2.732 | 3.450 |
| Ingresadas desde el corte / sin fecha de ingreso | 454 / 1.040 | 444 / 1.046 |
| Campañas que cruzan el corte | 1 | 3 |
| Celdas que incluyen alguna traza ingresada desde el corte | 13.333 | 16.605 |
| Celdas con esfuerzo positivo original → con final e ingreso previos acreditados | 75.618 → 39.733 | 84.297 → 52.007 |

La última campaña fechada en esta descarga es de 2023 y dos carecen de año. La fecha de ingreso sirve como control de disponibilidad en este archivo, sin garantizar cuándo se hizo público el dato. Diferenciar esfuerzo físico pasado y esfuerzo disponible para pronosticar. Exigir final e ingreso previos como mínimo en el segundo caso, separar los desconocidos y censurar seguimiento incompleto.

En `temporal.py:86–104` persisten estos kilómetros, y TID 2019 usa el denominador de agua de 2026. El grafo y la selección de celdas de `relief.py:62–85` dependen también de la malla moderna. La utilización de área H3 completa sí evita el error de fracción de agua como exposición en ese ensayo. De 36.214 y 40.274 filas de entrenamiento UKHO, **17.928 y 14.759** tienen última enmienda desde el corte respectivo. Esa cifra no prueba que hayan cambiado las coordenadas. Para verificar disponibilidad histórica hacen falta ediciones archivadas y reproducir el enlace a cada fecha.

La otra ruta, `validate_spatial.py:376–443,473–520`, reutiliza `models_lgcp.py:46–73,124–142` con relieve GEBCO 2026, olas 2017–2026, meteorología hasta 2020 y ciclones de toda la serie. Hasta `tid19_shallow_direct` usa profundidad de 2026 en `build_h3_grid.py:1184–1186`. La variante `unfound_x_new_tid` introduce además el incremento realizado en el propio predictor. Reservar esta ruta para análisis retrospectivo de escenarios. Aplicar una lista fechada de variables y registrar huellas de predictores, soporte, catálogo y código. Las dos ventanas acumulativas originales comparten años y casos.

## 3. Alta · Métricas, particiones y posterior

1. **Calibración circular en el ensayo temporal antiguo.** `validate_spatial.py:456–461,532–537` iguala la suma al total de prueba antes de calcular todas las métricas. En el control sintético, multiplicar cada predicción por 100 da exactamente el mismo informe y razón predicho/observado 1. Es válido comparar forma condicional, como hace `temporal.py:41–56`. Eliminar allí las etiquetas de calibración absoluta, Brier, PIT y verosimilitud incondicional o estimar una escala por horizonte solo con años anteriores. El campo `pr_auc` es precisión media según la línea 163. La captura superior mide fracción de celdas, no superficie barrida.
2. **Contaminación de la calibración espacial entre pliegues.** `validate_spatial.py:278–284` sustituye las dispersiones NB2 por su mediana. Cuatro ajustes de los cinco han visto cada pliegue. Esto afecta a NB2, PIT y probabilidades de presencia, sin afectar al orden por media. Calcularlos fila a fila con la dispersión de su propio entrenamiento. Para la logística se ignora `prob_presence` y se reconstruye otra probabilidad a partir de la media reescalada en `models_lgcp.py:678–684`. Evaluar explícitamente ambas o conservar la original.
3. **No hay una franja de separación de 600–900 km.** `build_h3_grid.py:115–130` agrupa por padre r1 pero 40.260 celdas r4 tocan otro pliegue. De 68.579 entidades, 9.884 tienen una celda vecina ocupada de otro pliegue. `models_lgcp.py:309–318,373–377` conserva esas aristas. Es interpolación con vecinos disponibles. No encontré entrada directa de etiquetas de prueba en la verosimilitud del ajuste. Repetir excluyendo anillos de entrenamiento y medir distancia al ejemplo entrenado más cercano. `validate_spatial.py:313–329` prueba siete de trece zonas geométricas. Omite, entre otras, Pacífico NE con 3.617 entidades, Atlántico Sur con 1.594 y Ártico con 928. Predefinir la regla para todas las zonas.
4. **La sensibilidad NB2 no cambia la verosimilitud de ajuste.** `models_lgcp.py:368–372,466–472,503–508` siempre optimiza Poisson. Solo se estima una dispersión posterior al ajuste salvo en `poisson_strict`. Con semillas distintas en `validate_spatial.py:562–570` una diferencia en intensidad entre variantes puede proceder del optimizador. Repetir con semillas emparejadas, variar un factor y distinguir distribución predictiva de objetivo de entrenamiento. El prior del intercepto, los recortes y la aproximación variacional tampoco imponen conservación exacta del total. Medir el residuo.
5. **La escala latente sigue dependiendo de supuestos.** Los datos informan el producto de intensidad y detección. La penalización de proyección afecta a la media de `u`, y la aproximación variacional factoriza por celda y separa campo y parámetros globales (`models_lgcp.py:406–448,570–595`). El muestreo conjunto de parámetros y la suma por realización r4 → r3/r2 en `export_ocean_artifacts.py:77–98` son apropiados para esa aproximación. Los cuantiles describen medias latentes, sin ruido de conteo ni toda la covarianza espacial. No equivalen a intervalos del número real de pecios. Para el total realizado bajo adelgazamiento Poisson, conservar el observado y simular el componente ausente condicional a cada realización. Validar en simulaciones con verdad conocida, campañas repetidas o fuentes independientes antes de interpretar detección absoluta.
6. **Campo r5.** Hay 209 celdas r5 con 10 entidades sin padre modelado. `models_lgcp.py:559–568,588` deja media y desviación espacial en cero. Además, hijos del mismo padre reciben perturbaciones independientes. Con dos hijos sintéticos idénticos, coeficientes fijos y 4.096 realizaciones, la correlación fue −0,0007. Esto importa al agregar incertidumbre, aunque las marginales individuales de hijos con padre sean útiles. Muestrear una innovación por padre y realización, marcar huérfanos y excluirlos o especificar una distribución de respaldo. En 4.585 entidades cubiertas a ambas escalas difiere la celda r4 directa del padre lógico r5. H3 admite esa diferencia geométrica. No exigir conservación por esa vía. También difieren 146.066 asignaciones de pliegue r5 de las de sus padres presentes al recalcular el orden sobre el subconjunto (`build_h3_grid.py:1093–1099`). Reutilizar un mapa común si se valida a varias escalas.

## 4. Media · Ingestión e integración

* `acquire_covariates.py:351–371` convierte NaN en falso antes de promediar excedencias. De 37.428 píxeles WW3 admitidos, 7.047 carecen de alguna de las 1.203 observaciones y 2.805 tienen menos de la mitad. Dividir superaciones por `valid_n` y guardar cobertura por año. El título de 24 h en la línea 375 contradice el paso declarado de 72 h. Validar las fechas efectivas y todos los años antes de consolidar.
* `build_h3_grid.py:981–1009` promedia AIS solo sobre bloques de media positiva. Los ceros válidos se pierden y los faltantes se tratan como ceros dentro del bloque. Separar máscara y valor, acumular numerador y denominador válidos. Afecta a la ablación AIS. La aproximación de 0,125 días por posición de ciclón de la línea 846 también requiere comprobar intervalos antes de tratarla como duración.
* `run_all.py:28–53` permite omitir validación, y `export_ocean_artifacts.py:457–475` copia resultados anteriores si existen. `pipeline/check_ocean.py:18–58` comprueba huellas del catálogo y archivos y el total, sin vincular los pliegues a la versión de sus entradas. Con idéntico total puede sobrevivir una validación obsoleta. Bloquear la copia si no coinciden huellas de recuentos, mallas, configuración y código. `acquire_covariates.py:52–64` solo contrasta URL y tamaño. Comprobar SHA-256 ante reutilización y exigir igualdad de conjuntos de IDs en DCDB.
* `state.py:47–65` comprueba recarga sobre una muestra, un buen control. En `pipeline/ocean.py:35–46` la escala se vuelve a ajustar sobre las covariables presentes. Coincide con el ajuste global si los datos son idénticos. Preferir el escalador guardado, verificar su identidad y probar contribuciones firmadas. La lista de supuestas zonas «sin sondeo» de `export_ocean_artifacts.py:434–439` admite hasta casi el 25 % de cobertura directa. Etiquetarla como cobertura directa baja.

## 5. Experimento adicional · Localización condicional en dos ventanas

El [protocolo fijado antes de calcular métricas](../../pipeline/redteam_spatial/PROTOCOL.md) responde a una pregunta más acotada. Dada la región H3 r2 de una detección, ¿añade información local el historial UKHO a una referencia de plataforma continental? No seleccioné modelos usando los resultados. Esta prueba tiene otro soporte y objetivo que la comparación LGCP/XGB.

Construí las 288.122 celdas r4 del globo sin usar la máscara de 2026. Para cada padre normalicé el área y, por separado, el área multiplicada por la fracción con profundidad de 1–200 m en centros r6 de ETOPO1 más 0,01. El archivo local conserva fecha de modificación de 2013. La referencia física no usa catálogo para entrenar. El tercer predictor suma a los recuentos anteriores diez observaciones repartidas según esa referencia por padre y vuelve a normalizar.

Solo admití para entrenamiento detecciones UKHO con última enmienda válida previa, última detección anterior si consta y cronología coherente. Quedaron 18.246 y 24.273 fichas. Comprobé igualdad exacta de las predicciones al eliminar del origen todas las filas sin detección y enmienda anteriores al corte. No intervienen productos del reentrenamiento, TID, DCDB ni pérdidas futuras como predictores. Sigue existiendo selección por supervivencia y revisión del archivo actual. El corte conservador descarta también registros que pudieron conocerse en su momento.

| Cohorte y periodo | Eventos | Bloques r1 | Historial menos relieve | Relieve menos área |
|---|---:|---:|---:|---:|
| Pérdida previa conocida 2015–19 | 3 | 2 | −0,308 | +0,610 |
| Pérdida previa conocida 2020–24 | 8 | 3 | +0,560 | +1,145 |
| Pérdida previa conocida, conjunto | 11 | 4 | +0,323 | +0,999 |
| Incluidas desconocidas 2015–19 | 509 | 33 | +0,230 | +0,592 |
| Incluidas desconocidas 2020–24 | 471 | 20 | +0,037 | +0,482 |
| Incluidas desconocidas, conjunto | 980 | 40 | +0,137 | +0,539 |

Cada diferencia es el cambio en logaritmo de probabilidad condicional, en nats por evento. **El contraste principal queda inconcluso.** Hay 11 eventos en cuatro bloques y cambia el signo entre ventanas. No procede estimar un intervalo por bloques con esta muestra. En la sensibilidad ampliada, el intervalo percentil pareado del 95 % para el historial es [−0,153, +0,345] y para el relieve frente al área [+0,264, +1,222]. Se usaron 2.000 remuestreos, manteniendo juntos los años de cada bloque. Un bloque aporta 470 de 980 eventos. Al retirarlo, el incremento del historial en el conjunto baja a +0,064 y en 2020–24 pasa a −0,123. Los 40 bloques equivalen a unos cuatro de igual peso según el inverso de la suma de cuotas cuadradas. Estos intervalos son descriptivos. La señal de plataforma justifica conservar la referencia física en la próxima evaluación. No hay base para declarar superioridad ni inferir pérdidas antiguas de fecha desconocida.

## Reproducción local

Desde la raíz, sin red, GPU ni escritura en artefactos de distribución. Los cuatro programas generan únicamente resúmenes y huellas en `data/interim/redteam_spatial/`. La descompresión temporal de ETOPO1 se elimina al terminar. El protocolo, los scripts y las pruebas sintéticas quedan en [pipeline/redteam_spatial](../../pipeline/redteam_spatial/).

```zsh
export PYTHONPATH="$PWD/_local/deps:$PWD" DYLD_FALLBACK_LIBRARY_PATH="$PWD/_local/deps/torch/lib"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 POLARS_MAX_THREADS=1 ARROW_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
mkdir -p data/interim/redteam_spatial
export TMPDIR="$PWD/data/interim/redteam_spatial"
export XDG_CACHE_HOME="$TMPDIR"
for check in coverage dates posterior hindcast
do
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B -m "pipeline.redteam_spatial.$check" || break
done
```
