# Oleada 3 · Batimetría y detección de pecios

## Corte 1B · Superficies y evaluación del detector

El [inventario por proveedor](metrics/v2/coverage.json) distingue solicitudes, unidades físicas, recortes previos a la selección y ventanas de evaluación. Las áreas de campañas distintas pueden solaparse. No se suman para atribuirlas al ensayo LOBO.

- **NOAA BlueTopo.** De las 10.867 teselas inspeccionadas de 2 y 4 m, 4.699 contenían aportaciones multihaz medidas y acreditadas CC0. Se cotejaron geometrías, resolución y huellas de TIFF y XML. La intersección con las posiciones admitidas para recorte dio 12.480 cruces de 12.469 registros en 1.762 teselas. Las colas contienen exactamente esos pares, incluidos 80 cruces en la pasada suplementaria de 46 teselas. Sobre el total elegible se midieron 58.276,41 km² proyectados. La selección produjo 4.653 recortes de centro válido. La elevación de los Grandes Lagos se trata según el datum de la superficie.
- **NOAA BAG.** Se procesaron 734 archivos con 3.621 recortes nativos antes de resolver solapamientos. Se conservaron las huellas de las entregas y los recortes compactos. No se contabilizó área continua de los BAG a partir de lecturas por ventana.
- **Reino Unido.** Se conciliaron 4.213 entradas de 65 proyectos con 4.025 nombres distintos de archivo. Las 534 unidades nuevas de descarga se procesaron, incluidas las 145 con intersecciones cartográficas. Se obtuvo superficie sumergida en 413 de las 534 unidades. Al contar también la campaña anterior se aceptaron 4.083 entradas y faltaron o resultaron inválidas 130, incluidas 23 con cruce en el inventario anterior. Seis mosaicos complementarios de SurfZone devolvieron HTTP 404. El protocolo excluía SurfZone de la evaluación. [CHP](UK_SURVEY.md) mantiene una vía de importación local opcional.
- **Otras regiones.** Se procesaron 270 unidades de INFOMAR, 49 de AusSeabed y 128 de Nueva Zelanda. Se separan multihaz, productos híbridos, topobatimetría LiDAR y superficies sin medición útil. Ver la [selección de campañas](SURVEY_V2.md) y el [inventario adicional](EXTRA_SURVEY_V2.md). Los cruces geográficos por sí solos no acreditan visibilidad arqueológica.
- **Francia y Países Bajos.** Se terminaron las 403 unidades seleccionadas. De los 391 paquetes de Litto3D, 386 aportaron una superficie sumergida y 347 permitieron extraer 2.365 recortes de contexto antes de la selección. Los doce paquetes de Rijkswaterstaat produjeron 221 recortes. Ninguno de estos lotes adicionales intervino en el entrenamiento ni en la prueba regional congelada.

### Entrenamiento y controles de separación

Se excluyeron campañas y huellas de evaluación antes de obtener el [corpus](metrics/v2/corpus.json). Se conservaron 498.623 parches de 64 × 64 a 4 m, en 133 particiones cuya identidad con la entrada GPU se comprobó por SHA-256 después de la compresión y la recuperación. Se verificaron además los 64.142 ejemplos de ajuste, el codificador y los doce detectores, con sus estados de reanudación. Los 7.320 negativos difíciles se seleccionaron por relieve. Su tipología geológica o artificial carece de anotación independiente. La posición ajustada por prominencia se usa para la etiqueta de entrenamiento. La evaluación y el paquete local conservan los centros de catálogo.

[SeafloorSSL](SEAFLOOR_V2.md) completó 350.600 pasos en H100 y 180 pasadas enteras. Los ajustes acumularon 120.000 actualizaciones. Las entradas físicas se calculan en float32 y las operaciones compatibles usan BF16. El modelo usa los canales disponibles en común y carece de retrodispersión y de una incertidumbre vertical uniforme. La [prueba de cómputo](metrics/v2/compute.json) incluye la duración, las huellas de los pesos y los controles de inicialización.

### Sensibilidad a 100 falsas alarmas aparentes por 1.000 km²

La [evaluación LOBO](metrics/v2/vision.json) comprende cinco regiones, 6.005,16 km² y 1.242 referencias. Con 598 falsas alarmas aparentes se recuperaron 117 referencias desde inicialización aleatoria, 129 con SSL, 237 con perfiles y 249 al combinar modelos. La mejora de la combinación frente a perfiles fue de 0,97 puntos porcentuales. Nueve de las doce recuperaciones adicionales proceden del Pacífico. La prueba exploratoria por regiones dio una fracción bilateral de 0,375. Con 598 revisiones totales los perfiles recuperan 174 y la combinación 181.

El [ensayo externo congelado](SURFACE_CHECK.md) se repitió dos veces con identidad de soporte y métricas. La combinación recuperó 9/19 en Reino Unido, 12/85 en Irlanda y 4/14 en Australia. Las tres superficies multihaz reúnen 461,16 km² de ventanas fragmentadas, muchas seleccionadas por su cruce con cartas. En los 95,87 km² LiDAR de Nueva Zelanda ningún método recuperó las seis referencias al presupuesto fijado. Las [curvas por sensor](metrics/v2/surface.json) separan los casos sin cobertura. La evidencia permite usar la galería cartográfica. No demuestra superioridad general ni justifica activar prospección autónoma.

---

## Archivo de la fase 1A

15 de diciembre de 2026 · Ejecución local en CPU y preentrenamiento adicional en Modal · **NO-GO para prospección automática**. Los modelos, las evaluaciones y la galería se ejecutaron con datos reales. El alcance es regional. Quedan pendientes la validación humana y una campaña CHP británica independiente. Australia ya tiene ocho referencias evaluables. Gasto en Modal para los dos trabajos de aprendizaje, 0,01914656 USD. Ver el libro consolidado para incluir el inventario de metadatos.

## Ampliación con prueba australiana independiente

Se reconstruyeron 963 bloques a partir de 342 superficies. Hay **6.005,16 km² y 1.242 referencias en cinco regiones LOBO** y otros **408,08 km² y ocho referencias** en la prueba externa. En conjunto se procesaron 111.737 máximos sobre 6.413,24 km². Los recuentos ampliados incluyen los fondos del piloto. No se deben sumar a los de la evaluación anterior.

* Se fijaron las variantes antes de consultar los resultados de la ampliación. Cada una procesa exactamente los mismos máximos. El modelo radial reproduce la receta de árboles del piloto, reentrenada con cobertura continua en la muestra ampliada. El modelo con contexto añade contraste entre centro y periferia, textura y momentos axiales a distintas alturas. Promedia las puntuaciones de un HistGradientBoosting y 180 ExtraTrees con clases equilibradas. No se usan datos de ubicación, fuente, identidad ni metadatos del sensor como predictores.
* Cada región de prueba queda excluida del ajuste, el emparejamiento de entrenamiento y la selección de negativos. Los modelos que prueban Australia usan únicamente las cinco regiones no australianas. Nunca se incorporan puntos australianos al entrenamiento de los otros modelos. Se comprueban claves disjuntas y separación geográfica. Los tres sistemas de coordenadas australianos se mantienen separados al agrupar puntuaciones para un solo presupuesto nacional.
* Se mantuvieron el radio de 75 m, el ajuste de etiquetas de entrenamiento hasta 150 m y el margen de 500 m para negativos débiles. Las CNN previas no forman parte de esta comparación. Su preentrenamiento incluía fondos sin etiquetas de Australia. Los resultados de los cinco pliegues son exploratorios porque se conocían los resultados del piloto. Solo la evaluación externa utiliza etiquetas nuevas de otro país y tiene muy poca potencia.

### Sensibilidad por región y carga de revisión

Con hasta 100 FP aparentes por 1.000 km² el modelo con contexto recuperó **175/1.242 (14,09 %) frente a 127/1.242 (10,23 %)** del radial en las cinco regiones. La diferencia se concentra en el Atlántico de EE. UU., que aporta 41 de las 48 coincidencias adicionales. Hay empate en Irlanda y una coincidencia menos en el Golfo. La prueba independiente australiana recuperó **1/8** con contexto y **0/8** con el radial. Solo cuatro de las ocho referencias tienen alguna propuesta emparejable a 75 m. Ocho observaciones y una semilla no establecen generalización ni superioridad.

| Región reservada | km² | Referencias | LRM | Radial | Contexto | FP contexto |
|---|---:|---:|---:|---:|---:|---:|
| Atlántico de EE. UU. | 1.990,23 | 864 | 36 | 88 | 129 | 199 |
| Golfo | 802,46 | 123 | 6 | 22 | 21 | 80 |
| Irlanda | 656,12 | 21 | 2 | 5 | 5 | 65 |
| Grandes Lagos | 1.039,55 | 78 | 3 | 6 | 10 | 103 |
| Pacífico de EE. UU. | 1.516,81 | 156 | 0 | 6 | 10 | 151 |
| Australia externa | 408,08 | 8 | 0 | 0 | 1 | 40 |
| **Conjunto** | **6.413,24** | **1.250** | **47** | **127** | **176** | **638** |

| Límite de FP aparentes por 1.000 km² | LRM | Radial | Contexto | Sensibilidad contexto |
|---:|---:|---:|---:|---:|
| 5 | 1 | 12 | 17 | 1,36 % |
| 10 | 13 | 23 | 25 | 2,00 % |
| 100 | 47 | 127 | 176 | 14,08 % |
| 1.000 | 245 | 442 | 482 | 38,56 % |

La tabla describe curvas FROC por región, con empates completos y umbrales dependientes de las etiquetas de prueba. En el Pacífico las 303 puntuaciones LRM saturadas a 10 m entran juntas y superan el presupuesto 100. Al variar el radio a 35/75/150 m con ese presupuesto se obtienen 158/176/192 coincidencias de contexto y 114/127/136 radiales.

Para medir una política aplicable sin consultar etiquetas, `review100` limita el **total** de propuestas a 100 por 1.000 km² en cada región, redondeando hacia abajo y rompiendo empates por orden estable. En 638 revisiones el modelo con contexto recupera 125/1.250 (10,00 %) con 513 FP aparentes. El radial recupera 99 y el LRM 45. Esta diferencia entre la curva y la cola de revisión importa al planificar la carga real. Aún no se han verificado manualmente las referencias o los negativos.

La separación mínima entre las referencias de las mallas regionales con etiquetas es de 648,88 km en distancia de cuerda. El ajuste externo usó 894 positivos débiles y 86.944 negativos débiles. Las huellas y curvas se guardan en [metrics.json](../../pipeline/mbes/metrics.json), en `regions_ext`, `extension.folds` y `extension.summary`. No se aplicó la CNN del piloto a los nuevos fondos australianos.

## Piloto original de cinco regiones

Sobre 3.859,71 km² de fondo evaluable hay **994 posiciones agrupadas** de catálogo. Son referencias débiles. Una detección sin coincidencia cuenta como falso positivo aparente incluso si corresponde a un objeto real sin catalogar. Puede haber posiciones históricas inexactas, cascos enterrados o retirados y objetos registrados por varias fuentes. La sensibilidad mide coincidencias con el inventario y no certifica identificación arqueológica.

Se aplicó *leave-one-basin-out* en cinco regiones. Los cuatro modelos recorren el mismo fondo y reciben las mismas propuestas. Se empareja por puntuación descendente con el punto disponible más próximo en 75 m, una sola vez. Los empates de puntuación entran juntos en la curva. Cada presupuesto selecciona el último umbral admisible de **cada curva de prueba**. La tabla suma detecciones con umbrales distintos por región. Es una descripción de las curvas FROC y no proporciona un umbral operativo para otra campaña.

| Región excluida | km² | Referencias | LRM | CNN desde cero | CNN con SSL | Árboles con rasgos de relieve |
|---|---:|---:|---:|---:|---:|---:|
| Atlántico de EE. UU. | 1.156,90 | 703 | 34 | 29 | 45 | 92 |
| Golfo | 533,30 | 82 | 6 | 13 | 19 | 14 |
| Irlanda | 656,12 | 21 | 2 | 2 | 0 | 7 |
| Grandes Lagos | 532,46 | 57 | 4 | 3 | 3 | 5 |
| Pacífico de EE. UU. | 980,93 | 131 | 5 | 12 | 9 | 10 |
| **Total a ≤100 FP aparentes por 1.000 km²** | **3.859,71** | **994** | **51** | **59** | **76** | **128** |

| Presupuesto por 1.000 km² | LRM | CNN desde cero | CNN con SSL | Árboles |
|---:|---:|---:|---:|---:|
| 5 | 11 | 4 | 8 | 9 |
| 10 | 15 | 9 | 12 | 16 |
| 100 | 51 | 59 | 76 | 128 |
| 1.000 | 221 | 250 | 250 | 370 |

* Los árboles alcanzan 128/994 (12,88 %) con 384 FP aparentes, la CNN con SSL 76/994 (7,65 %). Los árboles se añadieron tras ver resultados preliminares de la CNN. Es una comparación exploratoria con una semilla. Faltan una nueva cuenca ciega, réplicas e intervalos por campaña. En Irlanda la CNN con SSL no recupera ninguna de las 21 referencias al presupuesto 100.
* Con radios de 35, 75 y 150 m y presupuesto 100, los recuentos son 119/128/133 para árboles y 68/76/85 para SSL. El *snapping* del entrenamiento queda fuera de la referencia de prueba.
* El barrido produce 55.094 máximos. El LRM sin reclasificación da 54.458 FP aparentes (14.109/1.000 km²). Con puntuación fija ≥0, los árboles recuperan 363 referencias con 4.064 FP aparentes (1.053/1.000 km²). Excluir incertidumbre central conocida >1 m deja 352 y 3.998 (1.036/1.000 km²). Se conservan las celdas sin banda. En SSL a umbral 0 se pasa de 312 y 9.972 a 302 y 9.738. Las puntuaciones de modelos entrenados con rebalanceo carecen de calibración probabilística.
* Los recortes se detectan sobre todo el fondo admisible, sin muestrear negativos para el cálculo de FP. Se reproyectó a 4 m en una malla por región y se evitó contabilizar dos veces zonas solapadas. El área se corrige por el factor de escala areal en el centro de cada bloque. Son zonas separadas. La mayor componente evaluable unida por cuatro vecinos del Pacífico mide **556,63 km² proyectados**. No se acreditó una división geológica mitad rocosa y mitad sedimentaria.
* Auditoría recursiva. La primera pasada omitía bordes internos de 48 m. Dio 966 referencias y 3.745,89 km², con 74 coincidencias SSL y 124 de árboles a presupuesto 100. Se volvieron a cargar los pesos y se reprodujeron las curvas originales. La pasada principal añadió 160 m de contexto de bloques vecinos, puntuando una sola vez el interior. El área se mide después de aplicar las máscaras. La mayor componente en la primera pasada no superaba 36,58 km².

Curvas, umbrales, recuentos y versiones en [metrics.json](../../pipeline/mbes/metrics.json), con el piloto en `seamless` y `pooled_per_fold_budgets`. `benchmark`, `checks` y `continuity` describen entrenamiento y primera pasada. [inputs.json](../../pipeline/mbes/inputs.json) fija 823 ficheros, incluidos los 597 del piloto, mediante URL, bytes y SHA-256.

## Fuentes y licencias comprobadas

* [NOAA BlueTopo](https://nauticalcharts.noaa.gov/data/bluetopo_faq.html). Se verificaron SHA-256 del índice para los TIFF y tablas RAT, 331 tablas y 213 teselas distintas de 4 m en el piloto. El muestreo incluye bloques geográficos prefijados y teselas enriquecidas por densidad de catálogo. Hay sesgo de selección. Solo se admitió contribución con `coverage=1`, `bathy_coverage=1`, licencia `cc0-1.0`, identificador con `_MB_` o `MULTIBEAM` y sin indicación de interpolación. Esto es un filtro conservador de procedencia, sin garantía independiente de sensor para cada sondeo. Los fondos lacustres pueden tener elevación NAVD88 positiva. Se corrigió su exclusión antes de entrenar. Crédito de derivados a NOAA Office of Coast Survey BlueTopo.
* [NCEI H11709](https://www.ngdc.noaa.gov/nos/H10001-H12000/H11709.html) y [H12604](https://www.ngdc.noaa.gov/nos/H12001-H14000/H12604.html). Un BAG de 1 m y otro de 0,5 m, con declaración de dominio público o renuncia de NOAA en las fichas. Se usaron para 12 y 8 viñetas respectivamente. Pueden solaparse con BlueTopo. Se excluyeron del barrido para evitar duplicaciones.
* [NOAA S-102](https://registry.opendata.aws/noaa-s102/). Acceso abierto NODD. Tras el piloto de 4 m se verificaron las 19 teselas de 2 m del índice de navegación del 11 de diciembre. Hay 99 intersecciones registro-píxel sumergido a 2 m. El producto compuesto puede tener interpolación y quedó separado del MBES atribuible. No se usa para navegación.
* [INFOMAR batimetría](https://data.gov.ie/dataset/infomar-seabed-survey-bathymetry-multi-beam-and-lidar) y [retrodispersión](https://data.gov.ie/dataset/infomar-seabed-survey-acoustic-backscatter-seafloor-hardness). Catorce campañas, quince rásteres y seis archivos de retrodispersión. Se usó la transformación de cada archivo para medir sus dos pasos, que pueden diferir del nominal de 2 m. Se recortó y transformó la información original. Contains Irish Public Sector Data (Geological Survey Ireland & Marine Institute) licensed under a Creative Commons Attribution 4.0 International (CC BY 4.0) licence. [Licencia](https://creativecommons.org/licenses/by/4.0/).
* [UKHO](https://seabed.admiralty.co.uk/) y [CHP](https://www.gov.uk/guidance/share-hydrographic-data-with-maritime-and-coastguard-agency-mca). El [índice público](https://seabedmappingservice-live.azurewebsites.net/api/featuremetadata) devolvió 7.452 registros. Se cruzaron los identificadores de archivo GSI con los de los cuatro levantamientos GEO14_04, KRY16_01, GEO16_04 y KRY17_02. Son cinco entradas de archivo, una campaña con dos resoluciones. Se procesaron los originales que distribuye GSI una sola vez bajo su licencia. El portal de descargas UKHO pide inicio de sesión. **No se obtuvo una malla CHP británica independiente**. El cruce de identificadores no demuestra equivalencia binaria. El catálogo de puntos UKHO solo se utiliza desde el inventario público común.
* AusSeabed, [Sydney Harbour](https://pid.geoscience.gov.au/dataset/ga/151176) y [Fremantle](https://pid.geoscience.gov.au/dataset/ga/151175). El WFS oficial identifica multihaz y CC BY 4.0 en las dos entregas de 2004. Se transformaron los COG de profundidad. Atribución a Coastal CRC y Commonwealth of Australia (Geoscience Australia) en Sydney y a Commonwealth of Australia (Geoscience Australia) en Fremantle. Uso excluido para navegación. El servicio [WAM-002](https://catalogue.data.wa.gov.au/dataset/shipwrecks), CC BY 4.0, devolvió 305 registros en esta consulta. Diez dentro de la envolvente de Fremantle, cero en celdas medidas. El catálogo compartido tampoco tiene referencias en esos dos mosaicos. En el piloto ambas zonas aportaron parches SSL. Esos pesos se excluyeron por completo de la ampliación.

### Ampliación de fuentes

* El cruce de la tabla NOAA validada localmente con el inventario ENC/AWOIS añadió 108 teselas y sus 108 tablas de contribuyentes. Se exigieron al menos 500.000 píxeles admisibles por tesela y se ordenó por registros, píxeles y código. Las cuatro zonas recibieron 36, 32, 16 y 24 teselas respectivamente para Atlántico, Golfo, Grandes Lagos y Pacífico. En las 321 teselas hay 854 identificadores de contribuyente admisibles distintos, sin cadenas compartidas entre regiones. Esto no descarta variantes de nombre de una misma campaña.
* [AUCHD, búsqueda oficial](https://auchd.dcceew.gov.au/public/wreck/search). Se reutilizaron el [KMZ federal de pecios](https://auchd.dcceew.gov.au/public/wreck/mapSearch/kml?mchType=SHIPWRECK) y la página de origen desde el inventario regional, verificando sus huellas. Son 7.157 identificadores únicos. La página muestra CC BY 3.0 Australia, sin declaración individual en el KMZ. Uso limitado a contraste interno y resultados agregados. No se redistribuyen puntos de ese KMZ en la galería o el catálogo. La rama de ingestión consulta por separado el [mapa oficial](https://auchd.dcceew.gov.au/public/wreck/mapSearch?mchType=SHIPWRECK) y sus fichas bajo CC BY 3.0 Australia.
* Geoscience Australia. Los enlaces S3 de cuatro productos devolvieron 403. Se recuperaron los ZIP por nombre desde el distribuidor público `files.ausseabed.gov.au`. El WFS identifica multihaz, CC BY 4.0, con el campo `EMBARGO=No` y exclusión de navegación. Se transformaron las profundidades de Deakin University en [Peterborough–Port Fairy](https://pid.geoscience.gov.au/dataset/ga/147281), [Port Fairy–Portland](https://pid.geoscience.gov.au/dataset/ga/147365) y [St Leonards](https://pid.geoscience.gov.au/dataset/ga/150706), junto con las del Department of Planning and Environment NSW en [Shellharbour](https://pid.geoscience.gov.au/dataset/ga/146307). Se excluyeron las imágenes sombreadas, la retrodispersión a 5 m y los otros productos del mismo ZIP. Los pasos son de 2 m salvo St Leonards, de 0,5 m.
* En las seis superficies hay 14 cruces AUCHD con profundidad central válida en la malla nativa. Se reparten entre Fremantle (0), Sídney (4), Shellharbour (1), Peterborough (5), Portland (2) y St Leonards (2). Nueve sobreviven a la máscara a 4 m y ocho al agrupamiento. Se miden dos en Nueva Gales del Sur y seis en Victoria. La selección de campañas favorece el solapamiento con el inventario.
* Reino Unido. Se localizaron 726 entradas con identificador HI y paso nominal entre 0,5 y 2 m. Se excluyeron 640 huellas con CRS 0. De las 86 con CRS 4326, 63 intersectan en conjunto 626 registros distintos del catálogo. `data/interim/mbes/uk_footprints.json` ordena las entregas por cobertura nominal. [HI1366 Poole Bay](https://www.data.gov.uk/dataset/ac3d9d08-7fe1-43c0-bc09-612721a0bc5d/hi-1366-2012-mcz-chp-multibeam-survey-poole-bay) figura a 2 m con 40 registros en la huella. La ficha de Natural England ofrece hábitats, [BGS](https://metadata.bgs.ac.uk/geonetwork/srv/api/records/c35db9dd-2a07-6c2d-e044-0003ba9b0d98) distribuye retrodispersión y el [portal de UKHO](https://seabed.admiralty.co.uk/) exige autenticación para descargar las superficies. La campaña conjunta JIBS de GSI/MCA encontrada en el índice irlandés ofrece 5 m. Ninguna de estas comprobaciones se ha contabilizado como cobertura CHP efectiva.

En la comprobación adicional de HI1366, [Natural England](https://www.data.gov.uk/dataset/ac3d9d08-7fe1-43c0-bc09-612721a0bc5d/hi-1366-2012-mcz-chp-multibeam-survey-poole-bay) seguía ofreciendo cartografía de hábitats. El [registro de retrodispersión del BGS](https://ogcapi.bgs.ac.uk/collections/offshorebackscatterareas/items/65477192?f=html) enlazaba un ZIP que devolvió HTTP 404 tanto a HEAD como a GET parcial. Ninguno aporta una malla de profundidades utilizable.

## Modelos, control de fugas y límites del piloto

1. Se usa un tensor `float32` de 12 canales, LRM frente a media local de radio nominal 60 m, TPI a radios nominales de 10, 30 y 100 m redondeados a celdas, pendiente, laplaciano, dos iluminaciones, incertidumbre, retrodispersión y dos indicadores de disponibilidad. Se recortan y escalan entradas. No hay latitud, longitud, nombre, ID ni profundidad absoluta en la CNN.
2. Parches de 24 × 24 píxeles. Centros medidos, vecindad 3 × 3 completa y ≥80 % de cobertura. Propuestas mediante máximos LRM de al menos 0,6 m en vecindades de 21 × 21. El entrenamiento empareja una sola vez por prominencia penalizada por distancia a ≤150 m. Se protegen 500 m alrededor de todas las referencias frente al minado negativo. Los máximos lejanos son negativos débiles. Se vuelven a muestrear los de mayor puntuación a mitad del ajuste. No se han etiquetado manualmente rocas, cables, dunas o costuras.
3. Se separaron regiones antes de entrenar cada encoder. En cada prueba quedan fuera la supervisión, el minado y el SSL de la región reservada. Se comprueba que no hay IDs compartidos con el entrenamiento. Se unen por proximidad posiciones a ≤75 m con prioridad de fuente. Esto puede fusionar barcos próximos o retener duplicados desplazados. La separación mínima entre referencias de regiones distintas en la primera pasada fue 648,88 km en distancia de cuerda terrestre. Los pliegues son regiones de evaluación, no cinco proveedores independientes.
4. Se entrenan una CNN compacta desde cero y otra con reconstrucción enmascarada del 50 % de los bloques de 4 × 4 de los ocho canales topográficos. Se realizan 300 pasos de preentrenamiento y 300 de ajuste con lotes de 96. El ajuste conjunto posterior a las pruebas usó 6.821 parches sin etiqueta, 706 positivos débiles y 24.847 negativos. Los árboles usan estadísticas radiales y segundos momentos. El modelo conjunto queda separado de las métricas.
5. No se satisface el objetivo de 2.000–4.000 cascos verificados ni el de SSL continental. En la primera pasada hay 12 referencias con eslora conocida ≥25 m, todas en Irlanda. Sin esloras comparables de NOAA ni revisión humana de visibilidad, la prueba de alineación por eslora queda abierta. La distancia al máximo elegido tampoco mide error respecto al centro del casco.
6. Se preservan como privados todos los datos intermedios de inferencia, parches, posiciones ajustadas y expedientes de revisión. Las colas privadas se basan en la primera pasada. El filtro de distancia se refiere al catálogo disponible y no certifica que algo esté sin cartografiar. No se afirma ningún descubrimiento. No se contactó a terceros.

## Galería y verificación

`data/processed/gallery/index.json` contiene 2.030 registros de fuente unidos por `(source, source_id)`. Corresponden a 1.221 ENC, 774 AWOIS, 20 UKHO y 15 INFOMAR. Pueden representar el mismo sitio. De 5.361 registros dentro de envolventes, 2.558 tenían medición central elegible. Se exige además ≥50 % de cobertura del recorte. Se prioriza el paso de menor área. Resultan 1.975 BlueTopo, 20 NCEI y 35 INFOMAR. No se valida que cada casco sea visible.

Cada ficha contiene procedencia y SHA-256, COG georreferenciado de una banda float32, PNG RGBA con huecos transparentes y JSON con dos transectos en los ejes de la cuadrícula. `step_m` es el paso nativo, `elevation_m` respeta el datum vertical de cada fuente, `relative_m` resta la media local y los datos ausentes son `null`. La viñeta solo ilustra el entorno del punto publicado. No se desplaza su centro según detecciones. Se omiten metadatos geográficos del PNG. La comprobación valida todas las claves contra el catálogo oficial permitido, formatos, ficheros, hashes, centros comunes de los perfiles y ausencia de contenido restringido en Git.

Se verificaron los 2.030 COG contra la profundidad original filtrada por licencia y cobertura, incluyendo los huecos NaN. El centro contiene el punto oficial y se comprueban transformación afín, estructura COG, pirámides para imágenes de más de 128 píxeles, banda y metadatos. Para dos BAG la codificación del datum NAD83 se normaliza al EPSG 26918. Se exige concordancia de la transformación inferior a un milímetro en nueve puntos de cada ventana. Se regeneraron ambos perfiles y cada PNG desde el COG. Las imágenes georreferenciadas contienen únicamente contexto de registros oficiales, sin resultados del detector.

Véase la [reproducción local](../../pipeline/mbes/README.md). Todos los objetos pesados están en las carpetas de datos excluidas de Git. Las campañas de esta sección se procesaron en CPU local.

## Réplica adicional con SeafloorSSL en Modal

Se verificó por separado la transferencia de representaciones con los mismos 3.859,705 km² del piloto, 994 referencias y cinco regiones con etiquetas. [Métricas y huellas reproducibles](../../pipeline/ssl_metrics.json). El paquete remoto se limitó a matrices de 12 canales de 24 × 24 píxeles de fondo aleatorio. No incluyó ubicaciones, claves de los levantamientos ni propuestas del detector. La preparación local selecciona las últimas k muestras aleatorias de cada bloque y comprueba las dimensiones. Se mezclan las filas de cada región con semilla 67541.

La A10 entrenó ocho codificadores durante 1.200 pasos cada uno, siete excluyendo una región y otro con los 6.821 recortes para reutilización. El objetivo reconstruye ocho canales normalizados mediante una máscara aleatoria del 50 %. La pérdida media de los primeros y últimos diez pasos del ajuste conjunto pasó de 0,20574 a 0,10231. Esta pérdida solo describe entrenamiento. El ajuste supervisado posterior excluyó la región de prueba, combinó estadísticas radiales y representaciones congeladas promediadas en cuatro rotaciones, y aplicó los mismos criterios de distancia del piloto. El verificador exige coincidencia exacta de área, píxeles, referencias y propuestas con la inferencia continua sin costuras. Los pesos específicos de entrenamiento conjunto nunca se utilizan en validación.

Con presupuestos regionales de 10, 50, 100 y 250 FP aparentes por 1.000 km² se obtuvieron respectivamente 24, 76, 122 y 220 asociaciones. A 100 se observaron 384 FP y un recall del 12,27 %. El modelo radial del mismo piloto obtuvo 128. La variante de transferencia no justifica reemplazarlo. Esta prueba carece de etiquetas australianas en evaluación y no se debe mezclar con el denominador de la ampliación. Los pesos se releyeron en CPU para la evaluación y se verificaron por SHA-256.

## Control externo británico después de congelar los pesos

La [campaña PM_1531](UK_SURVEY.md) de Environment Agency aporta una prueba separada, con 21,36 km² evaluables y 22 registros UKHO. A 100 falsos positivos aparentes por 1.000 km², los seis métodos recuperan 0 de 22. El máximo alcanzable con las 342 propuestas es 5 de 22. El área deja margen para tan solo dos falsos positivos, por lo que la curva es muy discreta. Ni la campaña de Environment Agency ni la comparación con Australia prueban generalización a CHP.

La galería combinada contiene 2.052 fichas de fuente. Las 22 nuevas se verificaron a 0,5 m contra los dos mosaicos oficiales, con elevaciones referidas a ODN. La repetición de la verificación base reconstruye los 2.030 recortes anteriores, usa su huella original y comprueba automáticamente la extensión británica. La segunda prueba externa volvió a dar 342 propuestas al recargar los pesos. Las métricas congeladas están en [external_metrics.json](../../pipeline/uk_survey/external_metrics.json). Se mantiene **NO-GO** para prospección.

## Iteración con perfiles y negativos difíciles

La [comparación de perfiles](MBES_REFINEMENT.md) mantiene la misma superficie de 6.005,16 km² y las 1.242 referencias de las cinco regiones LOBO. En el corte de 100 falsas alarmas aparentes por 1.000 km² hay 598 alarmas y se recuperan 237 referencias (19,08 %) frente a las 175 del modelo de contexto. Con un cupo de revisión fijo de 598 propuestas, las asociaciones aumentan de 124 a 174. Estos dos presupuestos responden a preguntas diferentes. Australia obtiene 1 de 8 y la campaña británica 1 de 22 con la nueva variante.

Se verificaron de nuevo `scan`, `report`, `ablation`, `uk` y `shifts` desde sus entradas y pesos. Las siete pruebas de esta variante pasaron. Los ficheros individuales permanecen en el área restringida. La comparación es exploratoria por reutilización de regiones y referencias débiles. La galería procede de recortes sobre posiciones oficiales y no depende del detector. El dictamen es **NO-GO** para prospección.

## Transferencia con pesos congelados y entrega integrada

El [protocolo](../../pipeline/transfer/PROTOCOL.md) reservó la costa atlántica de Florida antes de consultar el detector. La [prueba independiente](TRANSFER.md) evaluó 2.265,95 km² con 87 referencias, a una distancia mínima conservadora de 201,85 km de las mallas anteriores. Es otra subregión del mismo proveedor. Con las primeras 226 revisiones, los perfiles recuperaron 23 referencias y el contexto 18. En la mayor superficie continua, de 949,47 km², ambos recuperaron 12 de 14. La diferencia no demuestra superioridad general. Las curvas secundarias por radio y presupuesto están en [las métricas reproducidas](../../pipeline/transfer/metrics.json).

El conjunto de superficies evaluadas suma aproximadamente 8.700,55 km² entre las cinco regiones, Australia, Environment Agency y Florida. El piloto se solapa con la ampliación y no suma superficie adicional. Las 149 viñetas de Florida elevan la entrega a **2.201 tríos COG, PNG y perfil**. Se verificaron las huellas y se unieron a observaciones oficiales. Esta cobertura corresponde a los recortes y campañas procesados, sin pretensión de cubrir todos los fondos multihaz abiertos del mundo.

Los [expedientes privados](DOSSIERS.md) son propuestas pendientes de interpretación, excluidas de todos los productos. No se inició comunicación externa. Se mantiene **NO-GO para detección autónoma**.

## Cierre de cobertura de los rásteres aptos

La segunda pasada [extra_charts](../../pipeline/extra_charts.py) conservó los dos índices originales y cruzó los rásteres de la evaluación con las observaciones admitidas antes de consolidar entidades. Se mantuvo la exclusión de S-102 compuesto sin procedencia multihaz demostrada. Los píxeles ausentes siguen siendo nulos. El script no lee resultados del detector ni desplaza el centro. Se limitaron las altas a cartas de las cuatro fuentes originales, WIID sin procedencia secundaria, puntos primarios FKNMS y registros situados según el estado oficial del mapa federal AUCHD. No se tomaron puntos del KMZ de la prueba australiana.

El índice adicional contiene 771 observaciones. Otras 203 tienen cobertura de al menos el 50 %, incluidas 161 de NOAA que el piloto agrupaba por coordenada y nombre. Los 568 recortes parciales incluyen los márgenes del piloto, el nuevo catálogo y Florida. El mínimo medido es 0,32 %. Una fracción tan baja permite documentar la disponibilidad del dato, sin justificar una imagen interpretativa del fondo.

| Producto | Recortes de la entrega combinada |
|---|---:|
| BlueTopo | 2.836 |
| INFOMAR | 82 |
| NCEI | 30 |
| EA | 22 |
| AusSeabed | 2 |
| Total | 2.972 |

La galería contiene 2.404 recortes con al menos media superficie medida y 568 con indicador de cobertura parcial. Los 2.972 tríos pertenecen a 2.383 entidades inferidas. Los activos adicionales se reconstruyeron comprobando la banda y sus huecos, la transformación afín, el formato COG, el sombreado, los perfiles y el índice de huella `cbc61c716c34c3e29d129818fd83d904a3189bd421e31142f3d0d45888d20130`. Estos recuentos son de disponibilidad documental. No modifican la referencia, el entrenamiento o la evaluación de detección.
