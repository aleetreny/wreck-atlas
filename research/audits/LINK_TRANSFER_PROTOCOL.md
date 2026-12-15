# Protocolo de transferencia del enlace documental

Fijado antes de ajustar el nuevo modelo. Ya se conocen los resultados de desarrollo de [Gran Bretaña e Irlanda del Norte](GB_PROTOCOL.md) y del [cruce irlandés](AUDIT_WAVE_1.md). Se evalúa la recuperación de referencias documentales. No se presupone que dos fuentes sean independientes ni que se haya observado el estado físico del pecio. La prueba no puede acreditar el oro humano.

## Poblaciones

Se conservan el bloqueo de Splink, sus pesos y los conjuntos de referencia anteriores. NMRW y HED se evalúan contra UKHO solo donde consta una referencia unívoca y admitida. En Irlanda se incluyen todas las fichas Heritage con clave W numérica frente a WIID. Una clave de esa serie sin correspondencia admitida en WIID es una consulta sin destino conocido. Se cuentan las asignaciones aparentemente falsas a estas consultas. Se desglosa el rendimiento condicional a tener destino. Un destino válido ausente del bloqueo siempre cuenta como omisión.

## Separación y ajuste

Se reserva cada jurisdicción completa y se entrena en la otra jurisdicción británica. El control irlandés se predice desde ambas británicas juntas. Se excluyen del entrenamiento consultas con un candidato compartido con la evaluación o con un punto de consulta a menos de 25 km de cualquier consulta de evaluación, usando distancias esféricas. Se comprueba la separación efectiva. El ajuste de Splink ya excluyó las fichas de los dos catálogos británicos, sus destinos citados, WIID y las fichas W de Heritage. El objetivo de transferencia es el segundo clasificador, sin afirmar independencia geográfica de todos los datos sin etiquetar que vio Splink.

Se ajusta una regresión logística L2 (C = 1, sin pesos, intercepto libre) con las comparaciones enmascaradas de Splink de nombre, profundidad y año, su peso dividido entre diez, logaritmo de uno más distancia en metros y, en ambos sentidos, margen logarítmico respecto al competidor más próximo y marca de mínimo único. El margen se limita a ±5, con +5 si no hay competidor. Se calculan los márgenes sobre la población completa de candidatos del par de catálogos, antes de consultar etiquetas. Se excluyen identificadores como predictores, texto, campos de producción, estado de fusión, claves originales, coordenadas absolutas y nombres en claro. Las claves solo definen la referencia, los grupos y la separación.

## Decisión

El criterio principal exige máxima puntuación única recíproca con puntuación logística ≥0,5. Controles fijados de antemano:

* Splink ≥0,95 y vecino recíproco a ≤40 m según el protocolo anterior.
* Vecino más cercano único a ≤40 m en dirección de consulta.
* Decisión logística en dirección de consulta únicamente a ≥0,5 y alternativa recíproca a ≥0,9.

Un empate en el máximo causa abstención. Cada destino equivocado produce un falso positivo y, cuando hay referencia, un falso negativo. Se informa de precisión, recuperación y F1 en total, con destino a ≤20 m y a >20 m, con nombre comparable o sin él y sin destino conocido. Se estiman intervalos percentiles del 95 % mediante 2.000 remuestreos por bloque H3 r5 de consulta y cambios emparejados frente a Splink y al vecino en una dirección. El objetivo descriptivo de 0,92 se examina por territorio. Estos resultados no sustituyen la verificación de identidades difíciles o anónimas. La falta de ejemplos negativos de consulta en Gales e Irlanda del Norte impide desplegar el clasificador como generador de fusiones allí.

## Extensión tras abrir el primer ajuste

Motiva esta extensión el recuento inicial de 15 asignaciones de 81 sin destino conocido en Irlanda. Antes de ver los resultados de las consultas adicionales británicas se han contado 134 y 20 referencias a fichas retiradas o dudosas en HED y NMRW, respectivamente, y otras 45 y 40 excluidas por tipo. Se conservan los modelos y resultados anteriores. Se ensaya además la misma receta de entrenamiento, con la misma barrera de separación, añadiendo en cada jurisdicción británica las consultas con clave unívoca y destino UKHO presente una sola vez en el registro bruto pero excluido del núcleo. Los destinos excluidos no entran en el bloqueo. Se repite la transferencia a Irlanda, sin añadir ni eliminar allí fichas. Por construcción, cualquier asignación a estas consultas es un error de recuperación del identificador. Si la administración reasignó un buque a otra ficha, la correspondencia de entidad podría ser válida. Las claves sin correspondencia bruta verificable se omiten. Sigue prohibido usar la causa de exclusión como predictor.
