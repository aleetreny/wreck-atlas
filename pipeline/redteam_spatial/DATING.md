# Sensibilidad a la falta de fechas en zonas recién sondeadas

15 de diciembre de 2026. Análisis exploratorio posterior a la validación temporal y al recuento de zonas con información. Ya se conocen los resultados de incluir todas las pérdidas sin fecha, incluidos el signo del contraste y la concentración en tres bloques como máximo. Se fijan las reglas antes de calcular extremos o seleccionar subconjuntos. Este análisis no modifica el umbral ni el veredicto de la [prueba geográfica](CAMPAIGNS.md).

## Población y predicciones

Reproducir exactamente los cortes 2015 y 2020 de `pipeline.temporal`. Restringir a la población de `dcdb_only_unknown_loss_included` y exigir además que el soporte coincida con las trazas fechadas de `campaigns.support`. Cotejar recuentos, entrenamiento, exclusiones por identidad y métricas contra los informes congelados. Verificar duplicados de identificador, entidad y posición. Comprobar si las entidades tienen fechas en las demás fuentes enlazadas y separar referencias anteriores a la detección. Una coincidencia de celda no demuestra que un sondeo haya descubierto el objeto.

Comparar las intensidades ya estimadas de LGCP latente y XGBoost sin esfuerzo, con ETOPO1 y sin relieve, sin reentrenar ni escoger la configuración por el resultado. Usar toda la población admisible como soporte negativo de presencia, sin retirar las celdas en que se desconoce la pérdida. Para cada escenario se consideran positivas solo las celdas con al menos una detección atribuida a una pérdida anterior al corte. No se hacen suposiciones de independencia espacial ni de representatividad de las fechas conocidas.

## Extremos y criterio

1. Tratar cada fecha ausente como una decisión binaria desconocida. Para cada total posible de pérdidas anteriores calcular los extremos exactos de la diferencia de AUC por celda con medio crédito por empate y de la diferencia de log-probabilidad condicional por evento. Con cero pérdidas, ambas métricas permanecen nulas.
2. Dentro de cada conjunto de celdas positivas la diferencia de AUC es fija. Minimizar y maximizar la segunda métrica con la capacidad de cada celda. Registrar si existe una misma asignación favorable en ambas métricas y si todas lo son. No asignar probabilidades a los escenarios ni elegir asignaciones para alimentar el catálogo.
3. Calcular el techo del número de bloques efectivos para cada total de eventos con la concentración mínima posible por bloque. Comparar con el mínimo de diez del protocolo geográfico. Es una prueba de suficiencia de la cobertura, sin sustituir la confirmación independiente de fechas y detecciones ni el intervalo por bloques.
4. Validar las fórmulas con enumeración exhaustiva de ejemplos pequeños, con empates y varias observaciones por celda, y reproducir el extremo de inclusión total con las funciones originales. Conservar únicamente agregados y huellas en Git.
