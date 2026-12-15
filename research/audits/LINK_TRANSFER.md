# Transferencia territorial del enlace de fichas

Se ajustaron seis regresiones logísticas locales sobre comparaciones enmascaradas de Splink y competencia espacial. Cada evaluación retira por completo el territorio de destino. El [protocolo](LINK_TRANSFER_PROTOCOL.md) se fijó en `8f10cc9` y se amplió en `67673b0` tras observar el primer resultado irlandés. Se conservaron todos los coeficientes, denominadores, controles y remuestreos en el [recibo](metrics/link_transfer.json). Las ejecuciones de verificación reconstruyen los indicadores a partir de los pesos guardados.

## Control inicial

Cada fila británica exige una referencia unívoca a un destino admitido. Irlanda aporta también consultas sin destino. El criterio principal es el máximo recíproco único con puntuación de al menos 0,5.

| Prueba | Consultas | Positivos reales del cruce | TP / FP / FN | F1 Splink ≥0,95 | F1 vecino ≤40 m | F1 nuevo | IC 95 % por bloques |
|---|---:|---:|---:|---:|---:|---:|---:|
| Gales | 346 | 346 | 317 / 1 / 29 | 0,3237 | 0,9854 | 0,9548 | 0,9272 a 0,9763 |
| Irlanda del Norte | 184 | 184 | 181 / 1 / 3 | 0,7329 | 0,9086 | 0,9891 | 0,9704 a 1,0000 |
| Irlanda | 1.334 | 1.292 | 1.122 / 10 / 170 | 0,9247 | 0,8808 | 0,9257 | 0,9033 a 0,9458 |

Se recuperaron todos los destinos de referencia en el bloqueo. En Gales, 336/346 aparecen a 20 m o menos. El resultado del vecino en una dirección muestra cuánto explica la copia o transformación de posiciones. El método principal pierde entre 0,009 y 0,058 puntos de F1 frente a ese control según el intervalo emparejado. En Irlanda los 1.292 destinos están a 20 m o menos. En la exploración inicial hubo 15 asignaciones de 81 consultas sin destino frente a tres de Splink. Ese hallazgo motivó la ampliación. Una comprobación posterior de procedencia retiró de ambos experimentos 39 consultas irlandesas que replicaban las posiciones de un tercero. Las tablas presentan los dos ajustes repetidos en el corte depurado. El primer modelo asigna diez de las 42 consultas sin destino y Splink asigna una. El [recibo anterior](metrics/link_transfer_pre_filter.json) conserva los resultados de la población inicial.

## Control ampliado con consultas sin destino admitido

Se incorporaron 239 claves británicas con destino ausente del núcleo, de las cuales 154 corresponden a fichas retiradas o dudosas y 85 a tipos excluidos. Los datos retirados solo determinan la etiqueta de ausencia. Los predictores no leen el motivo, la clave o el estado de publicación. Los seis ajustes excluyen cualquier consulta de entrenamiento con destino compartido y mantienen al menos 25 km entre las consultas de entrenamiento y evaluación. Los márgenes consideran todos los rivales de ambos catálogos, incluso los que no tienen etiqueta.

| Territorio reservado | TP / FP / FN | Precisión | Recall | F1 | IC 95 % | Asignaciones sin destino | Mínimo km |
|---|---:|---:|---:|---:|---:|---:|---:|
| Gales | 314 / 3 / 32 | 0,9905 | 0,9075 | 0,9472 | 0,9161 a 0,9721 | 2/60 | 25,74 |
| Irlanda del Norte | 177 / 1 / 7 | 0,9944 | 0,9620 | 0,9779 | 0,9552 a 0,9946 | 0/179 | 25,29 |
| Irlanda | 1.122 / 3 / 170 | 0,9973 | 0,8684 | 0,9284 | 0,9061 a 0,9486 | 3/42 | 25,08 |

El modelo se abstuvo ante las 154 referencias retiradas. En Irlanda se redujeron las asignaciones sin destino de diez a tres sin perder aciertos. En Gales el vecino en una dirección mantiene F1 de 0,9825. A más de 20 m el modelo principal recupera solo 5 de 10 allí y 38 de 43 en Irlanda del Norte. Los intervalos usan 2.000 remuestreos de 114, 53 y 458 bloques de consulta respectivamente. No reflejan incertidumbre sobre el sesgo de selección de las referencias ni el entrenamiento.

**Decisión de conservar el agrupamiento operativo.** Los tres valores puntuales rebasan 0,92 en esta prueba documental. Dos límites inferiores caen por debajo. Además, las claves no prueban que las fichas identifiquen correctamente el mismo buque. La falta de ejemplos UKHO–NOAA verificados impide extrapolar a la población mundial. El modelo solo se incorpora a la evaluación reproducible. Los controles de vecindad y las asignaciones con claves de producción siguen separados.

```sh
python -m pipeline.link_transfer
python -m pipeline.link_transfer --verify
python -m unittest pipeline.tests.test_link_transfer
```
