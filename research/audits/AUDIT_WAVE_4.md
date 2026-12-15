# Oleada 4 · Verificación del paquete estático

El directorio `data/processed/` se destina exclusivamente a pruebas locales de consumo. La versión `wreck-atlas/0.3` tiene estado `research_preview`, sin autorización de publicación ni uso para navegación. El [contrato](../../docs/FRONTEND_DATA_CONTRACT.md) contiene los tamaños, esquemas, rangos, claves, unidades, atribuciones, ejemplos de consulta y límites de lectura. El [recibo del corte](metrics/release.json) identifica el manifiesto raíz por SHA-256, registra los artefactos de la reconstrucción y resume las pruebas del paquete. Los ficheros grandes se conservan fuera de Git.

## Criterios de aceptación técnica

| Objeto | Comprobación | Evidencia |
|---|---|---|
| Pertenencia y procedencia | Unicidad de claves, igualdad de conjuntos tras exclusiones, pertenencia de anclas y origen de cada grupo de campos a la misma entidad. Coordenadas sin movimiento respecto al ancla. Atribución y licencia de cada observación | [Verificador](../../pipeline/verify.py) y [control de activos](../../pipeline/check_ocean.py) |
| Parquet, GeoParquet y DuckDB | Lectura de geometría, índices, cardinalidad e igualdad multiconjunto de cada tabla con el Parquet que la originó. La base se construye a partir de tablas explícitas | [Montaje](../../pipeline/bundle.py) y [verificación](../../pipeline/verify.py) |
| PMTiles | Decodificación de las cinco capas vectoriales, comprobación de coordenadas proyectadas y conteos por zoom. Lectura de la cabecera y capas desde JavaScript | [Prueba de lectura](../../pipeline/tests/consumer.cjs) |
| Grafo | Puerto de salida y llegada distintos, relación con la misma entidad y diccionario de puertos completo, independiente de la selección de narrativas | [Pruebas del contrato](../../pipeline/tests/test_release.py) |
| Columna | 6.896 niveles enteros desde 0 hasta 6.895 m con presión absoluta creciente. Seis contornos métricos esquemáticos. Enlaces externos conservan creador, editor, método y licencia | [Constructor](../../pipeline/abyss.py) |
| Mallas oceánicas | Correspondencia con el ajuste, claves únicas, sumas de recuentos, superficies, contribuciones y denominadores. Igualdad de los campos ambientales con las entradas verificadas. Se conservan predicciones de referencia fuera del entrenamiento y ajustes completos | [Pruebas espaciales](../../pipeline/check_ocean.py) y [recarga](../../pipeline/reference.py) |
| Galería | Índices de origen y archivos por hash, contexto oficial, unión por `rid` y `wreck_id`, distinción entre centro medido y cobertura del recorte. Solo sitios ya registrados | [Índices](../../pipeline/chart_assets.py), [prueba de Florida](TRANSFER.md) y [control multihaz](AUDIT_WAVE_3.md) |
| Aislamiento | Lista explícita de archivos admisibles, rechazo de enlaces simbólicos, exclusión de coordenadas de tablas satélite y comparación del material privado con archivos públicos y Git | [Esquema](../../pipeline/schema.py) y [control de expedientes](DOSSIERS.md) |

Se comparan también las representaciones JSON y Parquet de rutas, puertos, columna, modelos enlazados y coeficientes. Se conserva el orden, el conjunto completo de campos y la posición de los nulos. Los números serializados a ocho decimales admiten el error de redondeo correspondiente. El verificador rechaza nombres inesperados en el directorio de entrega aun si tienen una extensión admitida.

## Alcance real

La prueba de DuckDB-Wasm se ejecuta bajo Node con archivos locales. No comprueba CORS, caché, límites de memoria de un móvil, respuestas HTTP 206 ni un despliegue concreto en R2. El [procedimiento de reconstrucción](../../pipeline/README.md) incluye las pruebas repetibles. La futura distribución exige conservar los créditos de fuentes y revisar cada capa por separado. No se transfirieron credenciales, pesos, imágenes privadas ni datos del catálogo a un servidor de publicación.

Los recuentos de cobertura y la evaluación de los modelos constan en las oleadas [1](AUDIT_WAVE_1.md), [2](AUDIT_WAVE_2.md) y [3](AUDIT_WAVE_3.md). El empaquetado puede superar los controles técnicos aunque siga pendiente la validación científica.

## Medidas finales

**Controles técnicos superados. Publicación pendiente.** El manifiesto cubre 8.968 archivos por 432.833.490 bytes. El propio manifiesto ocupa otros 1.510.800 bytes. Se leyeron 98.754 teselas con 920.617 objetos acumulados entre niveles de zoom. Hay 1.797 agrupaciones r5 que cumplen el criterio de concentración. Los 123.676 registros de entidades y los 2.136 viajes coincidieron al leerse como Parquet y desde DuckDB-Wasm. Se validaron los 13.689 puertos, las cuatro resoluciones oceánicas, las 211.667 filas de las predicciones de referencia y los 2.404 perfiles con cobertura de al menos el 50 %. Las otras 568 entradas están marcadas como parciales. Se comprobaron 26 enlaces de modelos con atribución y licencia CC BY 4.0. Los enlaces no contienen los archivos tridimensionales.

Las 107 pruebas automatizadas incluyen 69 del catálogo, del contrato y de la parte espacial, siete del conjunto MBES inicial, 26 de refinamiento, cola privada, arrecifes y clima, y cinco de transferencia. Los verificadores sobre datos completos y la lectura de Node son comprobaciones adicionales a esas pruebas unitarias. La auditoría reproduce también el [análisis de fechas ausentes](metrics/dating.json) por dos métodos, comprueba su identidad byte a byte y registra la huella del informe en [el control de umbrales](metrics/gates.json). Las asignaciones hipotéticas permanecen fuera de los resultados temporales observados.

La comprobación de lectura en DuckDB-Wasm cubre además las 15.900 fichas sin ubicación. Se verificaron la ausencia de identificadores compartidos con observaciones cartografiadas, la atribución irlandesa y la integridad referencial de ambos puertos. También se contrastaron 6.368 sucesos de Alaska con el PDF y 892 referencias bibliográficas en cinco tablas, cada una con una licencia. Las 545 altas suecas activaron una nueva ejecución de Splink y la validación espacial. Los 69.616 puntos hidrográficos conservaron exactamente sus bytes. El control de identidad entre territorios permanece fuera del paquete estático.

El lector rechaza el manifiesto de este corte si no declara explícitamente `public_release_approved = false`, `navigation = false` y `release = research_preview`. Las decisiones científicas y las comparaciones con valores nulos cuando faltan eventos se registran en [el control de umbrales](metrics/gates.json). El [recibo bibliográfico](metrics/documentary.json) corresponde a una evaluación de texto separada. Las menciones extraídas localmente de estos documentos pueden describir varias embarcaciones y no alimentan las fichas individuales del mapa.
