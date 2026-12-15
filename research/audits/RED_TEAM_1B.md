# Revisión independiente de Fase 1B · trial-a

## Repetición de los controles sobre 1B

El primer diagnóstico se conserva más abajo como registro de la maqueta. La entrega se contrasta con [verify.py](../../pipeline/phase1b/verify.py), [lineage.py](../../pipeline/phase1b/lineage.py) y [test_contract.py](../../pipeline/phase1b/test_contract.py). Los [recuentos de entrega](metrics/v2/release.json) usan los denominadores del producto instalado.

- Las 1.575 parejas noruegas con coincidencia documental inequívoca conservan sus dos procedencias y comparten entidad. Se exige que una ubicación exacta tenga precisión explícita. Los 1.291 polígonos de carta mantienen su geometría representativa. Los cementerios requieren diez posiciones distintas. Se reconstruyen sus recuentos por clave H3 desde las anclas.
- La prueba positiva sintética altera una posición y valida el rechazo. Se cotejan los componentes de las coordenadas por clave en las tablas, geometrías GeoParquet, JSON analizado y PMTiles decodificado. Se compara cada recorte con la altura original y la posición del registro cartográfico, y se valida cada puerto contra el registro. El [control privado](metrics/v2/privacy.json) añade la comparación de bytes, nombres, permisos y distancias elipsoidales. Ninguna de estas pruebas certifica la realidad arqueológica de una propuesta.
- Las ocho etiquetas administrativas y el literal `hulk` del ensayo anterior se excluyen del tipo naval. Los 13 cascos LINZ y los clasificados expresamente por NMHR siguen aparte. Se comprueban las fechas de carta LINZ, el orden temporal y el enmascaramiento del siglo cuando la fecha no es fiable.
- Cada combinación de licencia y URL se contrasta con sus atribuciones y número de registros, incluidos ADS y DANS. Las facetas fotográfica y 3D acreditan enlaces accesibles al verificarlos. Se distingue el número de enlaces con derechos documentados. Los modelos NOAA con identificador se comprueban contra el registro de atribuciones.
- La galería informa de recortes, objetos de contenido distinto, entidades únicas, superficies suficientes y modalidad del sensor. La segunda intersección de BlueTopo produjo 46 solicitudes adicionales para MaSS y los Grandes Lagos. La [revisión de rutas](ROUTE_REVIEW_1B.md) conserva los casos dudosos. Las estadísticas de viajes se separan por tipo y precisión.
- Los casos sintéticos de profundidad, supervivientes, años de inspección y fechas antiguas forman parte de las pruebas. El muestreo del juez incluye textos largos y segmentos de documentos divididos. La [evaluación de afirmaciones](metrics/v2/challenge.json) es un control adicional sobre textos de un segmento. Los resultados del juez siguen sujetos a error.
- El controlador de Modal exige un piloto útil y considera cargos tardíos. La conciliación verifica los recibos, parámetros, salidas aceptadas, costes por trabajo y reservas contra el [libro acumulado](../../pipeline/MODAL_BUDGET_LEDGER.md).

---

## Hallazgos iniciales de trial-a

**Corte del 15 de diciembre de 2026.** Revisión local de código y de las vistas Core, Unified y galería. Los recuentos se refieren a Unified salvo indicación expresa. La maqueta usa fechas por reglas, puertos anteriores y un piloto NLP. Falta la adjudicación LLM. Estos datos permiten comprobar el contrato, pero todavía no permiten atribuir mejoras a los modelos.

## P0 · Corregir antes de congelar el catálogo y certificar la entrega

1. **Dos capas noruegas producen 1.575 pares con dos entidades por ficha.** En `pipeline/regional/normalize.py` L771–777 y L821–830 se comparan claves de dos campos diferentes. `pipeline/unified/sources_local.py` L372–384 conserva ambas capas. `pipeline/phase1b/transfer.py` L61–78 solo consolida escalas de LINZ y `pipeline/link.py` L315–316 impide reunir filas de la misma fuente. En los 1.575 pares coinciden sufijo de ID, enlace, nombre, texto limpio, posición, estado y clase. Hay **1.505 pares de sitios y 70 documentales**. En 1.481 pares de sitios ambas entidades son de una sola observación. Conservar ambos registros y formar un único grupo por correspondencia documental inequívoca antes de enlazar con terceros. Revisar las demás componentes por contradicciones.

2. **Se exportan 1.291 posiciones representativas de polígonos como exactas.** Véanse `pipeline/unified/policy.py` L525–532, L558–561 y L577–578 y `pipeline/unified/sources_local.py` L524–526. La regla alcanza 1.105 entidades de sitio y 7 hulks. `pipeline/phase1b/package.py` L132–154 incluye los sitios en H3. Al exigir `coord_precision='exact'`, **25 de 1.705** celdas de cementerio bajan de diez entidades. Además, 100 de esas 1.705 tienen menos de diez posiciones distintas, contando todos los sitios actuales. Conservar la geometría representativa con su propia categoría y auditar ubicaciones compartidas. Una coincidencia espacial por sí sola no demuestra duplicación.

3. **El escaneo binario no basta para certificar ausencia de fugas.** En `pipeline/phase1b/privacy.py` L97–108 y L137–155 se buscan pares contiguos y se fija `leaks=0`. Control positivo con datos exclusivamente públicos de la maqueta. Los patrones de pares de texto del escáner recuperan **0/2.963** posiciones de Unified y **0/2.117** de Core en sus propios JSON de rutas. Las claves JSON separan los dos valores. El cotejo elipsoidal L49–94 opera sobre insumos. Añadir controles sintéticos positivos por formato, decodificar las columnas y geometrías de salida y verificar que cada una deriva de la fuente aprobada con la tolerancia correspondiente. No se accedió a material privado ni se ha demostrado una fuga.

## P1 · Calidad de los campos y derechos

| Hallazgo reproducible | Efecto y corrección |
|---|---|
| `phase1b/fields.py` L170–195 copia `ship_type` sobre `vessel_type`. Los ocho valores del control SQL inferior suman **15.086 entidades**, 630 con donante distinto del ancla. | Se presentan categorías de inventario, protección o riesgo de navegación como clases de buque. Retener el valor original en una columna de catálogo y exigir una tipología naval para puntuar riqueza. Por separado, 185 sitios tienen tipo literal `hulk`, incluidos 37 de nivel 1. Distinguir por evidencia los cascos hundidos de los flotantes. Los 13 hulks explícitos de LINZ sí están separados. |
| `unified/sources_local.py` L521–522 y L554 convierte `sordat` en año del hallazgo. Hay 93 filas LINZ afectadas, 46 posteriores a 2015. `phase1b/catalogue.py` L229–248 y L320–370 utiliza el año bruto para siglo y clasificación. | Guardar el año de la fuente aparte hasta acreditar el descubrimiento. Hay 62 entidades con `discovery_year < year_for_filter`, 41 por más de un año. Otras 71 con fecha disputada conservan siglo, 32 son nivel 1 y una figura como completa. Aplicar la máscara de fecha al siglo, riqueza, filtros y evaluación temporal. |
| `phase1b/package.py` L226–246 toma una sola licencia y crédito por fuente. Comparar `credits.json` con `observations.license`. | ADS muestra BY 3.0 aunque 122 de 123 filas son BY 4.0. DANS muestra BY 4.0 aunque 4 son CC0. Enumerar variantes y remitir al crédito de cada registro. La bandera estricta y el estado agregado sí concuerdan con las observaciones en las 212.020 entidades. |
| `phase1b/media.py` L173–196 y `catalogue.py` L281–297 usan disponibilidad para activar la faceta multimedia. | En Core las 572 imágenes y los 217 modelos verificados carecen de licencia de activo. Son 216 URL de modelos distintas. Mantener separado el enlace verificado del permiso de reutilización. No contar esos 217 como modelos abiertos acreditados. |
| `phase1b/ground.py` L74–128 y L192–197. Pruebas unitarias aisladas de `valid_number` con texto sintético. | Acepta 35 como eslora en `Depth 35 m.` y 4 muertes en `Ship lost. All 4 crew rescued.`. Rechaza el año en `Vessel sank in 572.` y cualquier año negativo pese a `cloud/language.py` L23. Exigir vínculo local entre cifra, atributo y negación. Hay 902 observaciones con narrativa, límite superior anterior a 1000 y año ausente en OXREP y DARMC. La cifra delimita exposición, no fechas recuperables. |

## P1 · Cobertura, rendimiento y coste

- **Galería.** `phase1b/verify.py` L305–307 compara el objetivo con filas. `package.py` L344–347 cuenta 4.842 viñetas y 3.872 con cobertura suficiente. Son **4.050 COG distintos, 3.932 entidades y 3.116 entidades con cobertura de al menos el 50 %**. De estas últimas, 423 tienen posición aproximada. Publicar los cuatro denominadores. `chart_context_only` es verdadero en todas. La cobertura del recorte no acredita visibilidad del casco.
- **Fuentes.** `cloud/blue_jobs.py` L37–60 y `phase1b/bags.py` L29–46 usan la selección anterior de ocho fuentes. Los tres catálogos de los Grandes Lagos aportan **184** observaciones calificadas de exactas en 184 entidades sin viñeta. Cruzarlas con las huellas antes de decidir otra descarga. Su cobertura efectiva queda por verificar.
- **Rutas.** `phase1b/catalogue.py` L314–319 y `verify.py` L307 cuentan **2.963** completas. Agrupar por clase y precisión da 1.502 sitios exactos, 783 aproximados y 678 documentales, 677 de estos últimos en ubicaciones nominales. Mantener las rutas documentales identificadas y comparar la mejora sobre la misma población. El piloto no demuestra aún una mejora frente al modelo anterior.
- **NLP.** En 245 observaciones hay 574 campos atribuidos al modelo. Todos tienen evidencia presente en el texto normalizado, pero 20 observaciones carecen de cita y seis de confianza. `phase1b/queues.py` L153–173 excluye del juez **615 textos distintos** de más de 3.300 bytes, incluidos los 208 de más de 5.150 bytes sujetos a fusión por `fields.py` L35–64. Añadir un estrato largo y comprobar el resultado fusionado, incluidas las contradicciones entre segmentos.
- **GPU.** `cloud/runner.py` L63–68, L89–105 y L200–208 y `cloud/language.py` L165–189. El piloto acepta un diccionario válido aunque no termine en `stop`. `phase1b/queues.py` L47–52 lo descartaría. Los resultados sin `rows` ni `processed` pasan por defecto. Exigir salidas aceptadas, segundos por salida y validación específica del entrenamiento antes del lote. El registro local muestra dos pilotos de lectura exitosos por **0,2627 y 0,2401 USD** redondeados tras ajustes, frente a importes iniciales de 0,0090 y 0,1285. Son antecedentes de retraso, no una prueba de sobrecoste con el código actual. Mantener reserva hasta conciliar también CPU, memoria y tráfico. No se consultó facturación externa.

## Reproducción mínima

Usar DuckDB en memoria con dos hilos, límite de 1.500 MB y sin volcado temporal. Leer las tablas homónimas en Parquet bajo `data/interim/phase1b/trial-a/unified/`. Los campos espaciales solo intervienen en agrupaciones.

```sql
WITH pairs AS (
  SELECT record_kind, substr(source_id, 5) AS suffix, source_url, name,
         narrative, lat, lon, status
  FROM observations
  WHERE source = 'external_no_ra_kulturminner'
  GROUP BY ALL
  HAVING count(*) = 2 AND count(DISTINCT wreck_id) = 2
     AND count(DISTINCT split_part(source_id, ':', 1)) = 2
)
SELECT record_kind, count(*) FROM pairs GROUP BY 1;

SELECT count(*), countif(contains(lineage, '"vessel_type"'))
FROM globalwrecks WHERE vessel_type IN (
  'Skipsfunn (Enkeltminne)', 'Skipsfunn (Lokalitet)', 'Charted Wreck (ENC)',
  'Fartygs-/båtlämning', 'ikkeFarligVrak', 'farligVrak', 'strandetVrak',
  'Shipwreck (Protected Monument)');

SELECT count(*), countif(points < 10), countif(positions < 10)
FROM (SELECT h3_5, countif(coord_precision='exact') AS points,
             count(DISTINCT (lat,lon)) AS positions
      FROM globalwrecks WHERE has_exact_coords AND record_kind='wreck_site'
      GROUP BY 1 HAVING count(*) >= 10);

SELECT count(*), count(DISTINCT cog_sha256), count(DISTINCT wreck_id),
       count(DISTINCT wreck_id) FILTER (WHERE NOT partial_coverage)
FROM gallery;
```

**Controles que pasaron.** Las 159.839 observaciones de Core se corresponden con filas estrictas de Unified. Las 18.759 entidades mixtas se reconstruyen en Core con sus miembros aptos. Se comprobaron 19.368 SHA-256 y la coherencia de mallas con perfiles, 312.451 geometrías GeoParquet entre ambas vistas, claves y extremos de rutas, recuentos de las ocho tablas comunes en DuckDB y valores de sus tres índices JSON por vista. Coinciden los tipos de columnas entre vistas. Se inspeccionaron cabeceras y metadatos de PMTiles. No se ejecutaron el consumidor WASM, la decodificación completa de teselas ni trabajos de inferencia o entrenamiento.
