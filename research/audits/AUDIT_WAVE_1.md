# Oleada 1 · GlobalWrecks

**NO-GO para certificar cobertura mundial, identidad de cada naufragio y precisión humana del extractor.** Se pueden utilizar los datos para evaluación local con su procedencia. El número de entidades resume una hipótesis de enlace. Incluye posiciones no confirmadas e inventarios documentales y no equivale al número de cascos visibles.

## Del registro a la entidad

Los [recibos de entrada](metrics/source_receipts.json) incluyen hashes acumulativos de archivos y huellas de la normalización regional. La [tabla de admisión](metrics/catalogues.csv) distingue observaciones aceptadas, copias, bajas, licencias, falta de posición y otros motivos. No sumar las dos distribuciones de UKHO ni la copia regional de AUCHD. Una geometría de levantamiento, una ficha histórica y un símbolo de carta pueden describir el mismo casco. [Coincidencias a 500 m](metrics/overlap500m.csv) mide proximidad entre fuentes sin conceder identidad.

- [Fuentes y excepciones por jurisdicción](SOURCES_REGIONAL.md) y [decisión inicial](AUDIT_WAVE_0.md). Se verificó la tabla regional de 71.029 filas y 25 procedencias. El valor `core_ok` del descargador solo indica que un registro puede examinarse para admisión. Rigen la licencia concreta, la clase, la procedencia secundaria, la calidad espacial y los filtros de [normalización](../../pipeline/normalize.py) y [admisión](../../pipeline/admission.py). El núcleo admite OGL, dominio público, CC BY y CC0 de las fuentes enumeradas. Los 44 puntos de Ontario sin nombres ni identificadores de buque se usan solo como diagnóstico agregado.
- MaSS y SHOM se procesan como adaptaciones separadas. El grafo histórico británico con atribución compartida queda en otro directorio. Hay tablas independientes para datos noruegos, referencias a Wikidata, fichas retiradas y registros sin posición. Los vínculos a imágenes no transfieren licencia de reutilización. La descarga directa de Oxford de 1.818 filas queda fuera del producto por falta de permiso explícito para ese conjunto. Las fichas de EMODnet Heritage se evalúan conforme a su propia distribución. No se adquirieron contenidos de los dos catálogos prohibidos. Se excluyen atribuciones secundarias identificadas por los controles de procedencia.
- Las claves de las entidades proceden de anclas de catálogo. No se desplazan a máximos detectados. Se retienen los componentes de procedencia por grupo de campos, sin mezclar los extremos de viajes distintos. La calificación de un nombre y los niveles 1, 2 y 3 se calculan antes del empaquetado, con las reglas detalladas en el [contrato de datos](../../docs/FRONTEND_DATA_CONTRACT.md). El primer nivel selecciona fichas para revisión editorial.

## Enlace

Se estima un modelo Fellegi–Sunter con Splink. Se generan pares candidatos, se penalizan incompatibilidades de fecha y se aplican reglas de nombre, distancia y ambigüedad antes de agrupar. Las claves administrativas para producción se incorporan después de obtener las predicciones del contraste ciego. Las referencias disponibles condicionan la selección hacia sitios previamente investigados. El [protocolo británico](GB_PROTOCOL.md) identifica las revisiones exploratorias posteriores. [Resultados de todas las variantes](metrics/summary.json).

Las correspondencias documentales no cubren intercambios de identidad, falsos enlaces y omisiones fuera de sus poblaciones. En concreto, la [búsqueda independiente](GOLD_SEARCH.md) no localizó oro humano abierto del cruce UKHO–AWOIS–ENC. Un acierto forzado al reintroducir identificadores oficiales en producción no cuenta como acierto predictivo.

## Lectura de las narrativas

La lectura local combina patrones tipados, campos oficiales y una segunda lectura de Qwen3 4B Instruct cuantizado a cuatro bits. Se fijan modelo y prompt y se almacena cada lectura por huella del texto. El modelo contrasta causa, propulsión, año de construcción y dos puertos. Solo puede completar una pareja de puertos cuando ambos nombres aparecen en un contexto direccional admisible. El resto de campos se extrae con reglas y valores estructurados. Se validan tipos y vocabulario y se exigen menciones literales para año y topónimos. El [recibo](metrics/reader_receipts.json) da cuenta de las entradas, reintentos y abstenciones por fuente. Se conserva el rechazo tras el segundo intento. El lector local de 4B difiere del piloto de 32B o 72B propuesto en el plan semanal.

- Se trata un prefijo coincidente de EMODnet como la misma narración que su registro UKHO completo. Se apartan textos de terceros. Las [menciones técnicas de sondeo UKHO](metrics/hydro_summary.json) se procesan aparte. El indicador de texto sustantivo usa al menos 80 caracteres en un relato admitido distinto. Es un umbral de longitud, sin validación semántica. No se le suman partes técnicos ni duplicados para alcanzar la meta de 35.000.
- El [contraste histórico](HISTORICAL_CHECK.md) usa referencias documentales independientes y mide el efecto de los cambios en los patrones. Las fichas de Auckland se enlazan por nombre y fecha exacta de pérdida y se excluyen las usadas en desarrollo. Se mide el acuerdo solo donde el archivo proporciona un valor y se declara por separado la recuperación. Se preserva el contraste inicial en [las métricas originales](metrics/historical_baseline/) y el actualizado en [las métricas del corte](metrics/historical/). El control AUCHD evalúa solo identificadores posteriores a los examinados en desarrollo y oculta los datos estructurados para volver a inferirlos desde el relato.
- El indicador PPW señala textos o atributos compatibles con transporte de hidrocarburos o barcos motorizados de tonelaje bruto elevado. Omite numerosos casos prioritarios y puede marcar carboneros. No informa del combustible que queda, la corrosión o un vertido. Las fichas de referencia NOAA RULET con procedencia admitida son escasas.

## Control pendiente

Hay un [protocolo de revisión](REVIEW_PROTOCOL.md) y paquetes de pares y relatos en `data/interim/validation/`. Ninguna salida del modelo se atribuye a anotadores humanos. Sin etiquetas independientes de texto y de identidad para al menos 300 ejemplos estratificados no se puede emitir la certificación. Los objetivos son F1 de enlace ≥0,92, causa, año y propulsión ≥0,90 y ambos puertos ≥0,85. La concordancia con otro modelo y la recuperación de hechos de un archivo no sustituyen esas métricas.

## Resultados finales del corte

Se contrastaron 10.051 recibos de catálogo, 247 regionales y 26 de covariables base. Las series de detalle se completaron por identificador, con 7.157/7.157 AUCHD y 2.586/2.586 MaSS. Hay 3.421 relatos AUCHD y 2.492 de MaSS tras el control de textos. Una ficha descargada puede carecer de historia. Las 327.506 filas de trabajo incluyen copias, referencias auxiliares y registros que no se distribuyen.

El catálogo integra 135.427 observaciones de 22 procedencias en **123.168 entidades**. Hay 69.616 marcas hidrográficas, 13.901 entidades patrimoniales, 34.189 informes y 5.462 localizaciones generalizadas. De las 58.631 entidades con nombre, no todas se identifican sin reservas. Hay 28.404 años de pérdida. Se obtuvieron 102 perfiles de nivel 1, 50.100 de nivel 2 y 72.966 de nivel 3. Los 2.139 viajes con extremos resueltos corresponden a un subconjunto selectivo. La cobertura es muy desigual. El Atlántico concentra 65.454 entidades y 24.616 quedan sin cuenca asignada. No se fuerza la asignación de aguas interiores o puntos alejados del centro húmedo admisible.

La completitud porcentual por campo se conserva para [región](metrics/region.csv), [cuenca](metrics/basin.csv), [siglo](metrics/century.csv), [clase](metrics/kind.csv) y [nivel](metrics/tier.csv). El núcleo tiene 11.911 años de construcción, 6.454 astilleros, 8.430 localidades de construcción, 5.787 propietarios, 17.321 propulsiones, 2.890 potencias, 17.573 causas principales, 2.549 secundarias, 1.279 referencias al buque atacante, 4.766 cifras de fallecidos, 6.695 categorías de carga y 5.702 indicadores PPW. Son recuentos de disponibilidad. No se interpreta una ausencia de dato como cero.

### Control de identidad con referencias de archivo

| Población y método | Referencias | Precisión | Recuperación | F1 |
|---|---:|---:|---:|---:|
| Irlanda, Splink ≥0,95 | 1.292 | 0,9860 | 0,8692 | 0,9239 |
| Irlanda, híbrido ciego | 1.292 | 0,9992 | 0,9272 | 0,9619 |
| Irlanda del Norte, Splink ≥0,95 | 184 | 0,9907 | 0,5815 | 0,7329 |
| Irlanda del Norte, híbrido ciego | 184 | 0,9934 | 0,8207 | 0,8988 |
| Gales, Splink ≥0,95 | 346 | 0,9853 | 0,1936 | 0,3237 |
| Gales, híbrido ciego | 346 | 1,0000 | 0,1705 | 0,2914 |

La regla revisada de vecindad recíproca alcanza F1 de 0,9337 y 0,8928 en Irlanda del Norte y Gales, respectivamente. Esas dos mediciones son de desarrollo. El objetivo mundial de 0,92 queda sin acreditar.

### Transferencia tras el análisis de errores

Se conservan las referencias anteriores. Se añadieron dos pruebas de [transferencia por territorio](LINK_TRANSFER.md) con un modelo logístico que aprende a comparar la distancia a los rivales y las comparaciones de Splink. En la prueba ampliada se retiran los destinos comunes y se mantienen al menos 25 km entre consultas de ajuste y prueba. Sobre 406 consultas galesas se obtiene F1 de 0,9472, sobre 363 norirlandesas 0,9779 y sobre 1.373 irlandesas 0,9277. La referencia correcta no está disponible para 60, 179 y 81 consultas respectivamente. Hubo 2, 0 y 5 asignaciones a esas consultas. En Gales el vecino más cercano a 40 m obtiene 0,9825. Los límites inferiores por bloque caen por debajo de 0,92 en Gales e Irlanda. Se conserva el agrupamiento de producción. No se extrapolan las claves de estos archivos a UKHO–NOAA.

### Inventario completo de Irlanda

El [visor del National Monuments Service](https://www.archaeology.ie/advice-and-support/locate-a-monument-or-wreck/wreck-viewer/) distingue los documentos sin posición de las fichas del mapa. La [descarga oficial](https://data.gov.ie/dataset/national-monuments-service-wreck-inventory-of-ireland) contiene 17.981 claves. Las 3.564 conocidas coinciden con la capa geográfica con tolerancia de 0,000001 grados. Se apartaron 10 registros adicionales por referencias de terceros y dos por tipo de objeto. El archivo sin posición ganó 14.405 registros. De ellos, 11.100 tienen nombre, 13.829 año de pérdida y 3.061 descripción utilizable. La [licencia y la atribución](https://www.archaeology.ie/collections-and-publications/open-data/) se comprobaron también contra los metadatos CKAN de la entrega. El [recibo](metrics/source_receipts.json) enlaza el SHA-256 del CSV y los filtros. El exportador omite el lugar de pérdida, la prosa y las posiciones ficticias. Se excluyen estos registros del enlace geográfico, la galería, el entrenamiento espacial y los conteos de entidades.

El lector procesó los 2.859 textos distintos añadidos. Aceptó 2.789 en primera lectura y otros nueve de los 70 reintentados. Los 61 restantes se conservan como abstenciones. El archivo ofrece campos con valor para 1.551 causas principales, 223 cifras de fallecidos, 390 identificadores de salida y 544 de destino de estas fichas. Estas cantidades miden disponibilidad y no exactitud.

### Control documental del extractor

Se procesaron 85.903 relatos admitidos para lectura, incluidos los de las tablas externas separadas. Son 60.146 textos distintos. Hubo 2.242 reintentos. Al final quedaron 58.097 resultados válidos por esquema y 2.049 abstenciones del lector. Las reglas deterministas se aplicaron también a estos últimos. En el núcleo hay **30.732 relatos distintos de al menos 80 caracteres**, 4.268 por debajo del objetivo. Otros 38.637 textos técnicos de sondeo distintos con esa longitud se mantienen separados.

La [unión por igualdad exacta](metrics/summary.json) distingue el catálogo cartografiado de las colecciones documentales. Los 15.900 registros sin posición aportan 2.337 textos distintos de al menos 80 caracteres, incluidos 1.938 irlandeses. Junto con el núcleo suman 33.069. Al incorporar también las fichas UKHO retiradas, levantadas o dudosas con nombre y año se llega a 36.496 textos distintos. Este último total incluye referencias que pueden no corresponder a restos existentes. La prueba del núcleo conserva su denominador original.

En 2.960 historias australianas reservadas, 2.829 tuvieron una lectura válida. Las cifras siguientes miden recuperación de datos oficiales disponibles, incluso cuando no se mencionan en la narración. La precisión se condiciona a una predicción con referencia. La ausencia de una mención explícita reduce la recuperación. No miden por sí solas el rendimiento del catálogo enriquecido.

| Campo | Referencias | Aciertos / predicciones del lector | F1 lector | F1 reglas |
|---|---:|---:|---:|---:|
| Causa | 50 | 24 / 37 | 0,5517 | 0,6897 |
| Propulsión | 280 | 203 / 214 | 0,8219 | 0,8594 |
| Año de construcción | 2.046 | 716 / 792 | 0,5046 | 0,4522 |
| Origen | 2.100 | 443 / 1.677 | 0,2346 | 0,1622 |
| Destino | 1.982 | 378 / 1.417 | 0,2224 | 0,1460 |

En el [control de Auckland](metrics/historical/auckland_field_metrics.csv) de 683 pares UKHO, las reglas coinciden con la fuente en 503/527 causas, 352/386 años y 278/330 orígenes predichos con referencia. El acuerdo exacto baja a 40/279 astilleros y 22/320 propietarios. El [control PPW](metrics/historical/rulet_ppw_metrics.csv) señala 18/46 prioridades de NOAA RULET, solo 1/16 con ficha de procedencia limpia y 20/182 entradas descartadas. Estos datos desaconsejan interpretar el indicador como cribado ambiental validado.

Los paquetes congelados de 1.000 pares y 600 narrativas tienen cero adjudicaciones humanas. Sus huellas se guardan en el resumen. La ausencia de revisión, los resultados divergentes por territorio y el déficit de relatos mantienen abierto el control de calidad.
