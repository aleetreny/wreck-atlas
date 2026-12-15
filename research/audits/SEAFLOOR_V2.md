# Seafloor v2 · Método y controles de visión

15 de diciembre de 2026 · Bloques C y D · Evaluación sobre referencias hidrográficas débiles

**Estado de la verificación local.** El paquete supervisado se regeneró con igualdad byte a byte. Se reprodujo la referencia de perfiles de las cinco regiones LOBO y las pruebas de Australia, Environment Agency y Florida. Las pruebas de CPU del nuevo modelo usan datos sintéticos. Los resultados del entrenamiento GPU y la evaluación de sus pesos se consignan por separado. La validación humana sigue pendiente.

## Población y etiquetas

Se conserva el soporte de [perfiles](MBES_REFINEMENT.md) y del [ensayo de transferencia](TRANSFER.md). Las mallas tienen 4 m por píxel. Una propuesta corresponde a un máximo del generador original de relieve, antes de la supresión de vecinos. El clasificador nuevo solo puede reordenar propuestas dentro de este conjunto. Las referencias que carecen de máximo próximo siguen en el denominador de sensibilidad.

Para entrenamiento, `pipeline.refine.fit.train_labels` asigna cada referencia como máximo a una propuesta dentro de 75 m. Ordena los pares por distancia menos 12 veces el logaritmo de uno más la prominencia, acotada entre 0 y 8 m. Conserva la asignación uno a uno. La fuerza de la etiqueta es `0,12 + 0,88 exp(−0,5 (d/20)²)` con distancia en metros. El archivo de entrenamiento solo distingue dos categorías positivas según el umbral de 0,5. El evaluador conserva los centros oficiales sin desplazamiento.

| Código y región omitida | Referencias | Positivos asignados | Desplazamiento p50 / p95 en m | Negativos aleatorios | Negativos de relieve alto |
|---|---:|---:|---:|---:|---:|
| 0 · Atlántico estadounidense | 864 | 747 | 5,33 / 52,76 | 16.688 | 2.190 |
| 1 · Golfo | 123 | 80 | 8,27 / 51,29 | 4.005 | 525 |
| 2 · Irlanda | 21 | 19 | 11,95 / 36,96 | 7.030 | 922 |
| 3 · Grandes Lagos | 78 | 56 | 25,62 / 61,12 | 14.307 | 1.877 |
| 4 · Pacífico estadounidense | 156 | 127 | 12,69 / 55,50 | 13.763 | 1.806 |
| **Total** | **1.242** | **1.029** | | **55.793** | **7.320** |

Los percentiles corresponden al centro asignado, que puede diferir de la referencia más cercana. El muestreo de negativos exige más de 500 m al catálogo de exclusión, toma el 16 % al azar en cada región y añade el 2,5 % de mayor relieve entre los restantes. La prioridad es el máximo del relieve fino y 0,58 veces el intermedio. Ninguna predicción histórica selecciona ejemplos. Estos negativos proceden de datos reales y pueden contener elementos ausentes del inventario. Se desconoce cuántos pertenecen a cada clase de roca, duna, cable, arrecife o costura. Solo la revisión independiente permitiría etiquetar esa tipología.

Los 64.142 recortes tienen 64 × 64 píxeles y se barajaron con semilla 2743. Los hashes de los 64.142 bloques de elevación son distintos. Este control permite detectar copias exactas. La separación geográfica se apoya además en las huellas, esferas de cobertura, claves y exclusiones del benchmark congelado. Las referencias externas no se usan para ajustar la red, normalizar los recortes o seleccionar modelos.

**Archivo de transferencia al entrenador.** `supervised.npz`, 443.366.699 bytes, SHA-256 `b27c5cbf3bc9255168a6e8a94e73ce36c24f587ab6de990a6445f790cf26b88a`. El esquema cerrado contiene elevaciones `z`, resolución `res`, partición `fold` y etiqueta `y` (−1 difícil, 0 fondo aleatorio, 1 positiva débil, 2 positiva de mayor confianza). Los tensores conservan su carácter privado. El manifiesto local está en `data/interim/seafloor_v2/supervised.json`.

## Preentrenamiento y ajuste

* **Entrada física.** Se elimina el nivel medio por recorte y se conservan las celdas ausentes mediante máscara. Se calculan en float32 tres diferencias respecto al entorno de 7, 17 y 31 píxeles, rugosidad local, pendiente, laplaciano métrico, cuatro iluminaciones sobre la normal, validez y logaritmo de resolución. Los promedios ponderan solo píxeles medidos. La estimación intermedia y amplia usa pasos 2 y 4 e interpolación bilineal de sumas y recuentos. La pendiente y curvatura usan resolución física. Las iluminaciones exageran la componente vertical cuatro veces. Se usa el soporte común de elevación y resolución. Este ensayo no incorpora retrodispersión o incertidumbre vertical ausentes del contrato SSL.
* **SSL.** Red residual convolucional con escalas de 16 × 16, 8 × 8 y 4 × 4 tras el primer descenso de resolución. El modelo de entrenamiento incluye 1.842.630 parámetros. En la primera vista se oculta aleatoriamente el 50 % esperado de los bloques de 8 × 8 píxeles. Se vuelven a calcular los canales sobre las elevaciones visibles para impedir que las derivadas filtren el objetivo. El decodificador combina las tres escalas y reconstruye seis variables físicas agregadas a 4 × 4 píxeles por celda. La pérdida Smooth L1 pondera los huecos artificiales por cobertura original y se suma a 0,15 veces la pérdida contrastiva simétrica entre vistas con temperatura 0,15. Las vistas usan rotaciones y reflexiones del cuadrado, ganancias verticales de 0,85 a 1,15 y una traslación de hasta dos píxeles en la segunda. La exactitud de recuperación entre pares se mide dentro del lote de entrenamiento.
* **Separación SSL.** El orquestador debe documentar las exclusiones geográficas y de campañas antes de retirar la georreferencia. El entrenador verifica forma, tipo, ≥95 % de cobertura, resolución y hashes de ficheros abiertos. La cadena de cuenca por sí sola no acredita independencia geográfica. Informar recortes, épocas, exposiciones y superficie medida por separado. El solapamiento de ventanas impide inferir el área sumando sus superficies nominales.
* **Detector.** Cada red de 1.693.889 parámetros concatena la media global y la del centro en las tres escalas y produce una puntuación por propuesta. Se comparan inicialización SSL e inicialización aleatoria con la misma arquitectura, lotes, transformaciones, tasas de aprendizaje y número de pasos. Cada partición tiene red, estadísticas de normalización y optimizador propios. Se reserva un cuarto del lote para positivos, un octavo para negativos de gran relieve y el resto para fondo aleatorio. La entropía cruzada binaria asigna peso 0,35 a los positivos más débiles y añade 0,12 veces la media de las mayores pérdidas negativas del lote, hasta un octavo de su tamaño. Este segundo minado depende exclusivamente del entrenamiento.
* **Optimización.** AdamW con descenso cosenoidal tras calentamiento, decaimiento de pesos 0,025 y norma de gradiente limitada a 2. Tasas máximas de 0,0015 para SSL, 0,0004 para el encoder supervisado y 0,001 para su cabeza. GPU con autocast BF16 y parámetros float32. Se registra la curva de entrenamiento. Los pesos de evaluación corresponden al último paso común guardado, sin seleccionar el mejor punto según las etiquetas de prueba. La reanudación carga modelos, optimizadores, estado aleatorio y posición del lector. La igualdad bit a bit solo se comprobó en CPU sintética.
* **Fusión fija.** En cada región, antes de suprimir vecinos, se promedian empates en los rangos descendentes. Se ordena por `−(2 log r_perfiles + log r_SSL)/3`. La ponderación 2 a 1 da mayor peso al comparador histórico, sin estimarla sobre los resultados nuevos. Es una regla relativa a la distribución de propuestas de cada región y carece de calibración probabilística. Se publican también ambos componentes y el control aleatorio por separado.

## Evaluación y reproducción del comparador

El comparador de perfiles promedia tres modelos en cada una de tres semillas. Se reutilizan las predicciones verificadas por SHA-256 cuando se conservan todas las propuestas. En Florida se restauran localmente las 244 mallas a partir de los 131 originales y se vuelven a generar las propuestas y descriptores. Se comprobaron igualdad de orden, máscara de supresión y puntuaciones retenidas contra la caché anterior. La componente conexa mayor conserva la supresión calculada en el conjunto.

Cada método usa supresión a 60 m por orden de puntuación y asociación uno a uno de cardinalidad máxima con radio de 75 m. Se comprueba la asignación con un segundo solucionador disperso. Los radios de 35 y 150 m son análisis de sensibilidad. Las curvas FROC permiten 0, 1, 5, 10, 25, 50, 100, 250, 500 y 1.000 FP aparentes por 1.000 km², con empates indivisibles. Los puntos FROC dependen de etiquetas de prueba. La regla de trabajo a coste fijo toma la parte entera de 100 revisiones por cada 1.000 km² antes de consultar referencias. El resumen LOBO suma por separado los cupos de las cinco regiones.

| Perfiles históricos verificados | km² evaluables | Propuestas iniciales | Referencias | Aciertos a 100 FP | FP aparentes | Aciertos a 100 revisiones |
|---|---:|---:|---:|---:|---:|---:|
| LOBO | 6.005,16 | 387.769 | 1.242 | 237 | 598 | 174 |
| Australia | 408,08 | 40.898 | 8 | 1 | 40 | 1 |
| UK EA PM_1531 | 21,36 | 1.732 | 22 | 1 | 2 | 1 |
| Florida | 2.265,95 | 156.376 | 87 | 23 | 226 | 23 |
| Componente mayor de Florida | 949,47 | 61.192 | 14 | 12 | 94 | 12 |

Estas cifras corresponden al método histórico. Las pruebas externas se muestran separadas y la componente de Florida ya está incluida en el conjunto de Florida. En las cinco regiones LOBO, la sensibilidad histórica es 237/1.242 (19,08 %) a un máximo de 100 FP aparentes por 1.000 km². La galería queda fuera del ensayo. Una coincidencia espacial no acredita la naturaleza arqueológica de una elevación y un FP aparente puede reflejar omisiones del inventario.

## Registro de la nueva ejecución

La [guía de integración](../../pipeline/seafloor_v2/README.md) define las llamadas, los permisos y el contrato de transferencia. Para cerrar esta sección hacen falta los resúmenes `ssl.json`, `fit.json` y `metrics.json` de la misma ejecución, con sus SHA-256, cómputo real, recortes y separación de campañas. Informar todos los brazos, incluidas diferencias desfavorables, los diez puntos FROC, las revisiones fijas y cada prueba externa. Indicar por separado cualquier campaña adicional de UK, Irlanda, Australia o Nueva Zelanda que disponga de fondo continuo.

El juicio de revisión humana se mantiene en `pending_human_review`. Las etiquetas de entrenamiento y las métricas automáticas son provisionales. UKHO CHP es opcional. Ninguna inferencia individual ni coordenada de candidato forma parte del informe.
