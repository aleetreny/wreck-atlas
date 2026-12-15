# Oleada 3 · Transferencia a Florida atlántica y cayos orientales

15 de diciembre de 2026 UTC · Evaluación externa de una subregión NOAA · CPU local

## Resultado principal

Con **226 revisiones en cada cola**, perfiles recuperó **23 de 87** posiciones de catálogo a 75 m (26,44 %) y contexto **18 de 87** (20,69 %). Son cinco asociaciones adicionales, una diferencia de 5,75 puntos porcentuales. La señal es favorable en el conjunto elegido. En la mayor componente ambos modelos empatan, y 203 de las 226 revisiones de perfiles quedan sin asociación conocida. **NO-GO para prospección automática.** Un único ensayo con etiquetas débiles no establece superioridad general, visibilidad del casco ni hallazgos.

| Fondo | Modelo congelado | Revisiones | Aciertos / referencias | FP aparentes | FP / 1.000 km² | Aciertos a 35 / 75 / 150 m |
|---|---|---:|---:|---:|---:|---:|
| Todo, 2.265,95 km² | Contexto | 226 | 18 / 87 | 208 | 91,79 | 15 / 18 / 20 |
| Todo, 2.265,95 km² | Perfiles | 226 | 23 / 87 | 203 | 89,59 | 21 / 23 / 23 |
| Mayor componente, 949,47 km² | Contexto | 94 | 12 / 14 | 82 | 86,36 | 12 / 12 / 12 |
| Mayor componente, 949,47 km² | Perfiles | 94 | 12 / 14 | 82 | 86,36 | 12 / 12 / 12 |

El cupo principal es la parte entera de 100 revisiones por 1.000 km², fijado sin etiquetas. La segunda zona está incluida en la primera y tiene una cola propia. No se pueden sumar ni restar sus aciertos para inferir el resultado del resto de la región.

## FROC descriptiva

Aciertos con emparejamiento 1:1 de cardinalidad máxima a 75 m. Cada columna admite el último corte de puntuación que respeta el límite de FP aparentes, con empates completos. Los umbrales dependen de etiquetas. El control a ≤100 FP por 1.000 km² requiere 249 revisiones con perfiles y 244 con contexto en el fondo completo. Coincide en aciertos con la política principal, pero cambia la carga de revisión.

| Máximo de FP aparentes / 1.000 km² | 0 | 1 | 5 | 10 | 25 | 50 | 100 | 250 | 500 | 1.000 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Todo · Contexto | 0 | 0 | 1 | 3 | 7 | 10 | 18 | 28 | 31 | 37 |
| Todo · Perfiles | 0 | 0 | 1 | 4 | 10 | 18 | 23 | 29 | 31 | 36 |
| Mayor componente · Contexto | 0 | 0 | 1 | 3 | 9 | 11 | 12 | 12 | 13 | 13 |
| Mayor componente · Perfiles | 0 | 0 | 1 | 5 | 10 | 12 | 12 | 13 | 14 | 14 |

A 500 FP hay empate en el conjunto y a 1.000 contexto recupera una referencia más. Sin límite de revisión se obtienen 68 asociaciones con 90.854 propuestas de perfiles tras supresión y 54 con 30.594 máximos originales. Ese contraste mezcla cobertura de propuestas y volumen de revisión. La [salida agregada](../../pipeline/transfer/metrics.json) incluye áreas, denominadores, FP, sensibilidad y huellas. Se comprobaron los 40 cortes y las doce comparaciones de radio a cupo fijo con una asignación lineal independiente de SciPy, además del segundo solucionador disperso de la rutina original.

## Diseño y límites

Se eligió la región con el índice nacional, coberturas tabulares y recuentos de ENC/AWOIS por envolvente. Esta elección enriquece la muestra de cartas. El [protocolo](../../pipeline/transfer/PROTOCOL.md) quedó fijado a las 03:07:06 UTC, antes de descargar las imágenes y de puntuar. La [primera huella](../../pipeline/transfer/lock.json) incluye pesos, funciones y versiones. Una [segunda huella](../../pipeline/transfer/before_inference.json) a las 03:13:04 UTC fija el código de transferencia, los insumos y la cobertura medida sin predicciones. Son registros locales, sin sello de tiempo externo. El resultado mide transferencia geográfica dentro del mismo proveedor. Las [cinco regiones LOBO](MBES_REFINEMENT.md) permanecen como evaluación anterior. No se agregan los resultados ni se cuentan las componentes como réplicas independientes.

* Se procesaron las 131 teselas prefijadas de 4 m. El [manifiesto](../../pipeline/transfer/inputs.json) conserva las URL y los SHA-256 de los 131 GeoTIFF y sus 131 tablas RAT. Los 1.132.708.496 bytes descargados coincidieron con el índice oficial. Cada contribución admitida lleva cobertura batimétrica y cobertura positivas, licencia CC0-1.0 e identificador multihaz sin indicación de interpolación. Es una atribución basada en metadatos. No se inspeccionó cada sondeo. Derived from NOAA Office of Coast Survey BlueTopo. CC0 contributors only. [Información del producto](https://nauticalcharts.noaa.gov/data/bluetopo_faq.html). Uso científico, excluida la navegación.
* Ninguna tesela pertenece a los rectángulos históricos ampliados ni al conjunto previo de 439 tablas BlueTopo, que incluye las 321 superficies descargadas anteriormente. Se verificó la separación con 20 superficies S-102 y dos BAG y se cruzaron los bloques nuevos con las mallas anteriores, incluidos sus márgenes. La holgura mínima entre esferas conservadoras fue 201,85 km. Los 55 prefijos admisibles actuales son disjuntos de los 539 previos. Los nombres podrían ocultar equivalencias de campaña. El inventario nacional anterior leyó tablas de cobertura y no puntuó estos fondos.
* Se retuvieron 155.809.635 píxeles medidos en 244 bloques, de los cuales 141.518.982 cumplieron la máscara de evaluación. Los 2.265,95 km² corregidos por escala tienen 21.734 componentes por cuatro vecinos. La mayor aporta 59.294.511 píxeles, 948,71 km² proyectados y **949,47 km² corregidos**. La conectividad se contrastó con un segundo algoritmo de unión por bordes.
* Había 151 centros oficiales evaluables antes de agrupar a 75 m y 87 después, 75 ENC y 12 AWOIS. Solo 14 pertenecen a la mayor componente. Se verificó que los centros admisibles carecían de claves comunes con las 1.272 referencias previas y que no activaron el veto de negativos de 500 m en ningún ajuste. La distancia mínima en las proyecciones originales del entrenamiento superó 236 km. Las posiciones pueden tener errores, duplicaciones o corresponder a restos sin relieve visible.
* Se promediaron las nueve puntuaciones de perfiles de los tres ajustes externos y se aplicó supresión a 60 m. El comparador usa los dos clasificadores de contexto externos de la prueba australiana sobre los máximos originales. Ambos recibieron el mismo fondo y se verificó la coincidencia de máximos comunes. Solo usan rasgos derivados de elevación. Ninguna etiqueta intervino en la puntuación, ordenación, supresión o cálculo del cupo. La componente mayor conserva la supresión global y usa su propio cupo.

## Galería aislada

Se generaron **149 viñetas de registros oficiales** (119 ENC, 29 AWOIS y una UKHO) en `data/interim/transfer/gallery/`. Cada centro aporta PNG, COG y perfil JSON. El índice contiene 149 claves de fuente e identificador verificadas en las observaciones del núcleo, sin coincidencias de claves ni nombres de archivos con la entrega al crear la extensión. La huella SHA-256 de `index.json` es `a6ba8c3783ff9685c03f4c5f7129d3fa957401302e8a2f2bcabfa07742632b03`. La cobertura mínima fue 50,03 %. El recorte exige centro válido y cobertura de viñeta ≥50 %, con criterios distintos de la agrupación y la máscara del ensayo. Estas son fichas de contexto de carta, sin identificación visual ni ajuste de centro. No se consultan puntuaciones. Se conservan los créditos por registro, incluido para UKHO “Contains public sector information, licensed under the Open Government Licence v3.0, from the UK Hydrographic Office”. La carpeta está separada de producción. Su índice es complementario y no debe sustituir el existente.

## Reproducción

Se requieren los originales y artefactos privados de confianza de las oleadas previas con las huellas indicadas, el entorno científico local y el índice NOAA de 14 de diciembre. Los originales nuevos se recuperan de las URL fijadas si siguen disponibles. Desde la raíz del repositorio se pueden ejecutar estas etapas.

```sh
set -e
p=pipeline/transfer/run.sh
"$p" test
"$p" fetch
"$p" gallery
"$p" trial --coverage
"$p" trial
"$p" verify
```

El modo `verify` reconstruye la malla desde los originales, vuelve a extraer rasgos y puntúa desde los pesos. Comprueba igualdad exacta de las matrices privadas, las huellas y los agregados. No entrena modelos. El ejecutor limita el cálculo numérico a un hilo y usa dos trabajadores para descargas. Los ficheros temporales de malla y todas las salidas individuales del detector quedan en `data/restricted/transfer/`, con directorios 0700, ficheros 0600 y exclusión de Git. Los originales y las viñetas también están ignorados. Sin jobs remotos, publicación ni coste en Modal.

**Verificación realizada.** Las cinco pruebas sintéticas pasaron. La reconstrucción completa reprodujo las matrices privadas elemento a elemento y el SHA-256 del archivo de métricas fue `00794a9e005513cabe6cccd7476555b11681e96bef5a1b89b1bc9ff053bc540e` en ambas ejecuciones. La segunda comprobación de galería contrastó el contenido de los tres formatos con los originales. En la reproducción se observaron 3,21 GiB con las 244 mallas temporales y se conservaron 1,06 GiB al retirarlas. La verificación de permisos pasó y Git no rastrea ninguna ruta restringida.
