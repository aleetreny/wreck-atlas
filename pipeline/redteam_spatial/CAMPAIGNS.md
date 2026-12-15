# Prueba geográfica adicional · protocolo previo al cálculo

15 de diciembre de 2026. El contraste temporal original produjo cero descubrimientos instrumentales con pérdida previa documentada en las zonas nuevas de DCDB. Se activa la alternativa del plan de semana 1. Este protocolo se fija después de conocer el piloto, la validación por macrorregión y la escasez de fechas, antes del ajuste específico. El ejercicio es exploratorio.

## Población y separación

1. Probar primero el corte 2015 y repetir en 2020 como sensibilidad anidada. En H3 r4, reservar todas las celdas oceánicas con trazas multihaz DCDB desde el corte, ninguna anterior, primer año datado al menos igual al corte y sin longitud adicional sin fecha, con tolerancia numérica relativa de 0,00001. No filtrar por profundidad, intensidad de cobertura ni presencia de pecios. La existencia de una traza en DCDB no establece el primer levantamiento histórico ni garantiza cobertura del área completa.
2. Retirar también del entrenamiento todas las celdas a menos de 100 km de centro a centro de cualquier celda reservada. Congelar el dominio oceánico reconstruido. El grafo conoce vecindad y la geometría de evaluación. Enmascarar las respuestas reservadas y las del margen antes del ajuste. Verificar distancia por una segunda implementación geodésica esférica.
3. La respuesta geográfica es el número actual de anclas hidrográficas deduplicadas. Las respuestas de entrenamiento proceden también del catálogo actual, por lo que no es una predicción del futuro. No condicionar la prueba a un año de pérdida informado. Como diagnóstico secundario evaluar las mismas predicciones contra el subconjunto con pérdida documentada anterior al corte. Este subconjunto puede concentrarse en lugares mejor investigados.

## Especificación y decisión

Aplicar exposición de CLIWOC e ICOADS, posición esférica, ETOPO1 y área H3 completa de la prueba retrospectiva. El esfuerzo usa solo campañas terminadas y archivadas antes del corte. Excluir TID, relieve moderno, tráfico AIS, arrecifes, proxies administrativos, ERA5 y la extensión posterior de DCDB de ambos predictores. LGCP con 400 pasos de CPU, 96 muestras y semilla 5122015 + año, frente a XGBoost ingenuo, MaxEnt y Poisson. Comparación principal de la intensidad latente del LGCP con XGBoost. Informar también la intensidad esperada observada como referencia. No seleccionar el mejor resultado después de la prueba.

Medir AUC de presencia, precisión media, y log-probabilidad espacial condicional por ancla. Usar la misma rutina de remuestreo emparejado en bloques H3 r1 que en el control temporal. No interpretar superioridad ni siquiera geográfica sin ganancia en AUC y límite inferior del intervalo del 95 % mayor que cero en el contraste principal con al menos diez bloques efectivos. La transferencia a zonas con sondeos recientes no valida la fecha de descubrimiento ni el número de pecios aún invisibles. Los cortes no son réplicas independientes.
