# Contrato de datos de WreckAtlas

## Versión y frontera de publicación

El directorio local de entrega es `data/processed/`. El manifiesto raíz declara `schema = wreck-atlas/0.3`, `release = research_preview`, `public_release_approved = false` y `navigation = false`. Cada clave de `files` es una ruta relativa en UTF-8. Cada valor contiene `bytes` y `sha256` hexadecimal. En Parquet añade `rows`, `fields` con tipos Arrow y `statistics` con recuentos de nulos y extremos numéricos cuando el escritor los proporciona. Las huellas se calculan sobre bytes sin transformaciones HTTP. El índice no se incluye a sí mismo. La huella de ese índice y las dimensiones de esta entrega figuran al final.

Esta versión permite probar consumo estático local. La aprobación de difusión y los límites científicos se registran en la [auditoría final](../research/audits/FINAL_COMPLETENESS_AUDIT.md). No emplear para navegar, identificar objetivos de buceo, inferir nuevas localizaciones o estimar la probabilidad de accidente en un viaje actual. Las capas modeladas son hipótesis sujetas a supuestos y cobertura desigual. Una ficha no garantiza que sobreviva un casco. No existe una capa pública de predicciones puntuales del detector.

La futura distribución se limita a las claves expresamente aprobadas del manifiesto, bajo un prefijo inmutable por versión. Nunca sincronizar la raíz de `data/`. Los originales, los emparejamientos experimentales, los pesos y los expedientes quedan fuera. Una ruta que contiene segmentos ascendentes, esquemas externos o enlaces simbólicos no es un recurso del paquete. Resolver cada imagen o perfil de la galería respecto de su campo `directory`. Todas las demás rutas parten de la raíz. Los enlaces documentales externos son referencias y pueden cambiar.

## Catálogo, procedencia y calidad

- `core/globalwrecks.parquet` contiene una fila por entidad inferida. La variante `globalwrecks.geo.parquet` añade geometría Point WKB con metadatos GeoParquet y CRS EPSG:4326. Las coordenadas están en grados decimales, con orden x = longitud e y = latitud. El par de la fuente elegida se conserva íntegro. Los centroides administrativos, puntos aproximados y pérdidas documentales se distinguen de las observaciones hidrográficas.
- `wreck_id` es la clave textual de la versión. Un cambio en las fuentes o el enlace puede cambiar la entidad. Conservar también `anchor`, que apunta al `rid` del registro elegido. `n_records` y `n_sources` son conteos de observaciones y catálogos. Varios catálogos pueden compartir procedencia. Nunca sumar las filas de ambos niveles como pecios distintos.
- `kind` admite `hydrographic` (marca en un catálogo hidrográfico), `heritage` (inventario patrimonial), `report` (pérdida o localización sin confirmar) y `generalized` (posición aproximada o representativa). Conservar siempre `source`, `status`, `position_quality` e `identity_qualified`. Estos atributos no expresan permiso de acceso ni certeza arqueológica.
- `tier` es un entero de 1 a 3. Museo exige registro hidrográfico, nombre sin reservas detectadas, año, eslora, causa, bandera, bajas y dos puertos geocodificados distintos. Documentados exige nombre utilizable y al menos un descriptor entre fechas, dimensiones, tipo y causa. Masa oceánica cubre el resto. Son criterios de disponibilidad, pendientes de revisión curatorial individual.
- `year_sunk` es distinto de `year_built`, `discovery_year` y de los límites `year_min` y `year_max`. Conservar los intervalos sin imputar su centro. `loss_date` conserva texto original. Nulos significan ausencia, ambigüedad o exclusión. Cero muertes requiere evidencia. Las longitudes y profundidades se dan en metros. El valor de carta puede ser sonda mínima sobre el pecio y su datum depende de la fuente. Interpretar `tonnage` y `engine_hp` solo junto a sus respectivos campos de tipo y unidad.
- `owner` y los fragmentos de evidencia pueden contener nombres de personas y transcripciones imperfectas. Mantener estos campos en revisión local antes de decidir su difusión. Una licencia de reutilización no acredita por sí sola que sea adecuado mostrar cada dato personal.
- `lineage` es JSON serializado que asigna el nombre del primer campo de cada grupo a un `rid`. Los grupos definidos en [product.py](../pipeline/product.py) preservan, por ejemplo, ambos extremos del viaje y sus dos códigos juntos. La fila de `core/observations.parquet` aporta procedencia, URL y licencia, así como `evidence` y `crosscheck`, dos objetos JSON serializados y anulables. Las coincidencias entre lectores no certifican veracidad.
- `core/surveys.parquet` aporta eventos y menciones técnicas del historial UKHO, con hash del texto y enlace por `rid` y `wreck_id`. Una mención no confirma la presencia actual del objeto. `ppw_risk_proxy` es un indicador documental por cargamento, tipo de nave o propulsión y tonelaje. Carece de medición ambiental o estimación de vertido.
- `sea` y `ne_ocean` emplean polígonos Natural Earth. `basin` y `woa_basin_id` usan el centro marino más cercano de la máscara superficial a 0,25° del [World Ocean Atlas 2023, apéndice 1](https://www.ncei.noaa.gov/data/oceans/woa/WOA23/DOCUMENTATION/WOA23_Product_Documentation.pdf), con límite de 25 km y distancia explícita. El nombre regional prioriza el mar local, luego el océano de Natural Earth y la cuenca de NOAA. `Unassigned` preserva los casos sin cobertura.
- `core/credits.json` contiene `notice` y `sources`, con crédito, licencia y referencia por código de fuente. Conservar la atribución completa de todas las observaciones contribuyentes, los avisos de modificación y las atribuciones propias de las imágenes y modelos. Las fuentes pueden tener condiciones diferentes.

## Índices, agrupaciones y rutas

`core/wrecks.pmtiles` es un archivo PMTiles v3 con teselas MVT gzip, proyección Web Mercator y extensión 4.096. Conserva en Parquet los registros fuera del límite de ±85,05112878°. Las posiciones en MVT están cuantizadas. La única unión exacta con el catálogo se hace por identificador.

| Capa | Zoom | Propiedades | Interpretación |
|---|---|---|---|
| `clusters` | 0–5 | `h3` texto, `n` entero | Agregados por resolución H3 1, 1, 2, 3, 4 y 5 |
| `cemeteries` | 4–12 | `h3`, `n` | Celdas r5 con al menos diez marcas hidrográficas o patrimoniales |
| `tier1`, `tier2`, `tier3` | 6–12 | `wreck_id`, `kind` | Una entidad por marca y nivel de zoom |

`core/clusters.parquet` agrega únicamente `hydrographic` y `heritage`. Las posiciones son centros H3. La densidad usa el área total del hexágono, incluida la porción terrestre. Los llamados cementerios son concentraciones descriptivas. Todas las claves H3 se tratan como texto hexadecimal para conservar precisión.

`core/ports` y `core/routes` se entregan en Parquet y como arrays de objetos JSON. La ruta usa `origin_id → wreck_id → destination_id`. Los dos identificadores de puerto apuntan a `port_id`. El prefijo `wpi_` designa el World Port Index y `gn_` identifica registros H.HBR o L.PRT de [GeoNames](https://www.geonames.org/export/) bajo CC BY 4.0. El diccionario contiene las 3.804 entradas WPI y 9.885 de GeoNames, aunque no estén en una ruta. Su composición es independiente de las tablas satélite. Conservar `gazetteer`, `feature` y `license`. La coincidencia geográfica entre fuentes da prioridad al WPI. El país declarado puede resolver homónimos. Nunca se deduce del lugar del hundimiento. Los topónimos ambiguos pueden quedar como texto sin vínculo. Una ruta describe extremos documentados y una posición de referencia. El trazado preciso y las escalas son desconocidos. Los puertos modernos solo representan equivalencias aproximadas de nombres históricos.

## Columna abisal y patrimonio digital

`abyss/column` tiene una fila por metro de 0 a 6.895, inclusive. La presión absoluta se aproxima mediante `101325 + 1025 × 9,80665 × depth_m` Pa y se divide entre 101.325 para atmósferas. Las transiciones convencionales de luz se sitúan a 200 y 1.000 m. Las zonas oceánicas añaden 4.000 y 6.000 m. Las condiciones reales dependen de la hidrografía local.

`abyss/ships.json` contiene un array con nombre, profundidad, eslora, manga, referencias, indicación de récord y `schematic_outline_m`, anillo cerrado de pares longitudinales y transversales en metros. Las siluetas son esquemáticas. La escala alcanza 6.895 m. Para USS Samuel B. Roberts se usa la [profundidad documentada de 6.865 m](https://www.guinnessworldrecords.com/world-records/deepest-shipwreck). `abyss/models` enlaza obras CC BY 4.0. Atribuir creador y editor, mostrar fuente y licencia. `method = unspecified` significa que la ficha no confirma fotogrametría.

## Galería multihaz

`core/gallery.parquet` enlaza cada viñeta con una entidad y un registro oficial. Una entidad puede tener varias. El índice conjunto `core/gallery.json` incluye `directory`, que vale `gallery` en el lote original y británico, `gallery_fl` para la prueba de Florida o `gallery_extra` para el resto de mediciones. Los índices de cada carpeta (`index.json`) conservan los nombres relativos a su propia carpeta. La clave compuesta es `(source, source_id)`. Cada objeto incluye producto, campaña, fuente, créditos, `raster_sha256`, tamaños de píxel en metros, fracción de cobertura, el indicador obligatorio `chart_context_only = true` y tres nombres relativos con sus SHA-256.

- `cog` designa un GeoTIFF optimizado para lectura parcial, banda de elevación `float32` en metros y huecos NaN. Obtener CRS, transformación y resolución del fichero. Los datums cambian entre campañas. Los mosaicos británicos de Environment Agency están referidos a ODN.
- `png` designa el sombreado relativo RGBA con huecos transparentes. No estimar profundidad a partir del color.
- `profile` contiene `west_east` y `north_south`. Cada eje guarda `step_m`, `elevation_m` y `relative_m`. El centro es el índice entero medio. La distancia firmada es la diferencia de índices multiplicada por el paso. Semiancho nominal de 144 m, valores redondeados a milímetros y huecos JSON nulos. El relieve relativo resta la media local válida en una ventana de unos 110 m.

Para la selección predeterminada usar `WHERE NOT partial_coverage`. La bandera equivale a `coverage < 0.5`. Una medición aislada puede proporcionar un perfil muy incompleto. No prolongar transectos, rellenar huecos ni inferir el contorno de un casco en zonas sin medición. El lote adicional incluye observaciones de Wreck Inventory of Ireland, Florida Keys National Marine Sanctuary y AUCHD. Solo se admite AUCHD con estado oficial localizado y dato cartográfico del mapa federal. Los mosaicos de AusSeabed llevan su atribución por campaña.

La posición de referencia es el píxel de la carta original. Los ajustes automáticos de centro se excluyen del paquete y una forma del relieve no constituye identificación.

## Capas independientes

Los recursos de `satellites/` no se incorporan al archivo DuckDB principal ni se usan para rellenar atributos del núcleo.

- `mass_by_sa.parquet` y `shom_by_sa.parquet` mantienen separadas las adaptaciones de [MaSS](https://mass.cultureelerfgoed.nl/en/credits) y [Shom](https://doi.org/10.17183/EPAVES_OBSTRUCTIONS) bajo [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Conservar atribución, enlace y cambios, respetando la licencia de la adaptación. Se omiten posiciones.
- `norway_nlod.parquet` conserva las fichas del registro noruego Riksantikvaren y su crédito bajo [NLOD 1.0](https://data.norge.no/nlod/en/1.0), sin localizaciones ni registros retirados.
- `wikidata.parquet` relaciona enlaces de Wikidata con `wreck_id` por coincidencia no ambigua de nombre y proximidad. La licencia del enlace no cubre el texto de Wikipedia ni las imágenes de Commons. Consultar sus condiciones antes de reproducirlos.
- `retired_ukho.parquet` conserva antecedentes documentales retirados con nombre y fecha. `unlocated.parquet` reúne fichas admitidas por derechos que carecen de coordenadas válidas. Ambas omiten posiciones. No sumar estas filas al total de entidades. El archivo sin posición añade `loss_date`, las 15 variables históricas y los identificadores opcionales de puerto `origin_id` y `destination_id`. Estos se consultan por `port_id` en `core/ports.parquet`. Pueden existir puertos documentados sin lugar de hundimiento. Nunca dibujar el viaje como si hubiera un tercer punto. Las filas de Irlanda con `source = 'WIID'` en este archivo proceden del [CSV del inventario nacional](https://data.gov.ie/dataset/national-monuments-service-wreck-inventory-of-ireland) y se identifican mediante `source_id`. La normalización elimina la posición centinela y las descripciones sin publicar. Crédito a National Monuments Service, Government of Ireland, CC BY 4.0. Las referencias con geometría se consultan por separado en el núcleo.

- `alaska_events.parquet` reúne **sucesos**, incluso accidentes de buques que se recuperaron. La unidad es una fila lógica de [BOEM, Alaska Shipwreck Table](https://www.boem.gov/regions/alaska-ocs-region/alaska-shipwrecks-1729-2000), edición de abril de 2011, dominio público de EE. UU. `source_url` abre el PDF en la primera página. `page`, `row_on_page` (desde 1, sin cabecera, contando continuaciones) y `end_page` conservan el tramo físico. `date_as_reported` es texto original, que puede incluir fechas convencionales. Para agrupar usar `event_year`. `recovery_mentioned` registra una mención léxica de recuperación o reparación, sin confirmar el desenlace. Los años de construcción contradictorios se devuelven nulos. Los demás campos extraídos requieren contraste con la ficha. Se omiten posición, lugar del incidente, texto íntegro, indicador PPW e identificador de pecio. Los puertos opcionales usan las mismas claves de `core/ports.parquet`. No agregar a pérdidas, rutas cartografiadas ni recuentos de restos.

- Los índices `documents_*.parquet` tienen una fila por documento o ficha y no contienen coordenadas, texto histórico ni asignaciones a pecios. Se consultan por separado según la licencia indicada en `license`. Los sufijos `by3`, `by4`, `cc0`, `pd_us` y `ogl_ca` corresponden a CC BY 3.0, CC BY 4.0, CC0 1.0, publicaciones federales estadounidenses y licencia abierta de Canadá. Mostrar `credit`, `title`, `source_url` y `terms`. Para las fichas canadienses consultar `register_id` en el recurso enlazado. `doc_id` deriva de la URL y, en Canadá, del número de registro. `text_sha256` y `characters` describen el texto consultado durante la extracción local. Un título puede referirse a varios barcos. El índice bibliográfico no concede derechos sobre imágenes ni documentos adjuntos.

Los GeoParquet de `context_by_sa/` pertenecen a la [colección histórica del UK Data Service](https://reshare.ukdataservice.ac.uk/853711/) de Alvarez-Palau y colaboradores, 2019. La adaptación conserva [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) y queda fuera de la base principal y de los modelos. Mostrar el crédito de `credit`, el DOI de `source` y la licencia de `license_url`. La geometría usa EPSG:4326, WKB y orden longitud, latitud.

- `ports.geo.parquet` reúne puntos históricos de Inglaterra y Gales. `Name` es el nombre del archivo original. Los campos fechados indican presencia en una fuente concreta, sin suponer funcionamiento continuo entre cortes.
- `routes.geo.parquet` contiene tramos LineString y MultiLineString con su clase original `Type` y longitud original `Length`. Son reconstrucciones de la red de navegación, sin relación individual demostrada con los naufragios. En ambos ficheros `row_id` corresponde a la posición original desde 1 y solo es único dentro de su tabla.

## El Océano Invisible

<!-- OCEAN -->
El estado estadístico y la interpretación de cada capa se rigen por la [auditoría espacial](../research/audits/AUDIT_WAVE_2.md). Las agrupaciones observadas del catálogo y las intensidades estimadas del modelo utilizan poblaciones y denominadores distintos.


La ruta de lectura ligera es `core/ocean_rN.parquet`, con N entre 2 y 5, o la tabla DuckDB homónima. Las resoluciones 2 y 3 agregan hijos r4 por jerarquía H3. La resolución 4 es global sobre la máscara oceánica. La 5 vuelve a evaluar las covariables en la franja costera y de plataforma, con el campo espacial de su padre. Es una capa de detalle parcial. No sumar resoluciones ni asumir que los hijos r5 cubren por completo la celda r4.

| Campo | Interpretación |
|---|---|
| `h3` | Clave hexadecimal que corresponde a `h3_index` en los archivos analíticos |
| `observed_count` | Número de entidades con referencia hidrográfica en la malla |
| `ocean_area_km2` | Área de la parte de la celda clasificada como agua |
| `observed_density` | Recuento por 1.000 km² de agua |
| `true_risk_lambda` | Media posterior de la intensidad latente por 1.000 km², acumulada sobre el periodo del catálogo. El nombre no implica que el riesgo sea conocido |
| `detect_prob` | Media posterior de la probabilidad modelada de aparición en el catálogo, entre cero y uno. Incluye sesgo de archivo |
| `blindspot_score` | Rango percentil del cuantil 5 % del recuento latente sin observar dentro de esa resolución. Un percentil alto no implica una localización confirmada |
| `uncertainty` | Ancho del intervalo entre cuantiles 5 % y 95 % del recuento latente, normalizado por 1.000 km² de agua |
| `hazard_feature`, `hazard_contribution` | Covariable de mayor término absoluto y su contribución firmada a la logintensidad |
| `effort_feature`, `effort_contribution` | Covariable de mayor término absoluto y su contribución firmada al logit de detección |

### Referencia de inventario observado

`core/observed_reference_r4.parquet` y la tabla DuckDB `observed_reference_r4` se unen por `h3` con `ocean_r4`. Cada fila conserva `observed_count` y el bloque de validación `fold` de 0 a 4. Los prefijos `naive_` y `both_` identifican XGBoost Poisson con exposición y entorno, y la misma arquitectura añadiendo covariables del sondeo.

- `expected_oof` es el número esperado de anclas de catálogo en la celda cuando esta y las celdas a menos de 100 km de cualquier centro reservado se excluyeron del ajuste. `presence_oof` es la probabilidad de que haya al menos un registro en la celda según la predictiva binomial negativa. Usar estas columnas para contrastar predicción y observación.
- `expected_fitted` es la media ajustada con todo el catálogo. No estima rendimiento fuera de muestra. Las tres columnas describen el proceso de registro. No son probabilidades de encontrar un pecio sin cartografiar. La discrepancia con `observed_count` no constituye un candidato arqueológico.
- Las medidas en esta tabla son recuentos por celda. Para expresarlas por 1.000 km² se debe dividir el recuento por `ocean_area_km2` y multiplicar por 1.000. No aplicar esta transformación a probabilidades.

### Explicaciones y covariables

Las contribuciones usan el coeficiente medio por el valor normalizado con la escala de entrenamiento de r4. Excluyen intercepto y efecto espacial. En r2 y r3 se calcula la media de cada término ponderada por superficie y después se selecciona el de mayor valor absoluto. Son explicaciones del ajuste lineal, sin interpretación causal.

En las tablas analíticas r4 y r5, `era5_wind10_p99_ms` es el percentil 99 del viento a 10 m en m/s y `era5_wind10_ge17p2_frac` la fracción de instantes con viento de al menos 17,2 m/s. Se interpolaron al centro del hexágono los estadísticos de la malla de 1,5° para 1981–2010 con cuatro observaciones diarias. Cerca de la costa hay mezcla con tierra. El valor describe el clima y no permite inferir el tiempo durante el naufragio. Conservar el crédito modificado de [ERA5](https://doi.org/10.24381/cds.adbb2d47) de `ocean/MANIFEST.json`, incluido el descargo, y la licencia CC BY 4.0. [Validación y sensibilidad](../research/audits/ERA5.md).

Las tablas analíticas r4 y r5 conservan `aca_in_mapped_region`, `aca_mapped_region_frac`, `reef_coverage_status` y `reef_mapped_area_frac`. La última mide la fracción de arrecifes de la superficie cartografiada, de cero a uno. Un nulo queda fuera de cobertura. Los estados de cobertura son `full_mapped_region`, `partial_mapped_region`, `tropical_shallow_unmapped`, `tropical_deep_outside_mapped_region` y `outside_tropical_domain`. Atribuir la adaptación al [Allen Coral Atlas](https://doi.org/10.5281/zenodo.3833242), con los créditos de `ocean/MANIFEST.json` bajo CC BY 4.0. Los arrecifes intervienen en los modelos descriptivos. Las validaciones con cortes históricos los excluyen.

La carpeta `ocean/` permite profundizar en el análisis.

- `ocean_h3_r{2,3,4}_lgcp.parquet` y `ocean_h3_r5_coastal_lgcp.parquet` contienen identificadores, centros, esfuerzo, covariables y predicciones. Los campos con sufijos `q05`, `q50` y `q95` son cuantiles marginales. Para sumar incertidumbre usar las realizaciones conjuntas que dieron lugar a los agregados. `expected_obs_mean` se obtiene promediando el producto de intensidad y detección en cada simulación. Los recuentos `n_obs_raw` de la versión enlazada cuentan observaciones hidrográficas contribuyentes en el ancla de la entidad. Las zonas estadísticas `basin_id` son agrupaciones de validación distintas de la clasificación WOA del catálogo.
- `ocean_era_models_h3_r4.parquet` describe tres ajustes sobre pérdidas fechadas, antes de 1914, de 1914 a 1945 y desde 1946. Las fechas desconocidas no pertenecen a ninguna era.
- `lgcp_coefficients` contiene coeficientes de intensidad y esfuerzo de los modelos completo y físico en JSON y Parquet. `ocean_basin_summary.json` agrega resultados globales y por zona. `ocean_top_blind_spots.json` resume celdas de interés estadístico a escala regional.
- `validation_summary.json` documenta validación espacial, exclusión de regiones, comparación retrospectiva y sensibilidad. `MANIFEST.json` guarda la procedencia de las covariables y la muestra. El análisis adicional con predictores fechados se conserva en la auditoría científica.
<!-- END OCEAN -->

## Consulta estática y entrega

La base `core/globalwrecks.duckdb` se genera con compatibilidad de almacenamiento `v1.2.0`. Contiene las tablas Parquet de `core` y `abyss` salvo la copia espacial duplicada. Los índices cubren claves de entidad, observación, puerto, ruta, celda, profundidad y modelo. Hay índices adicionales de nombre, año, H3 y enlaces. La alternativa de lectura selectiva emplea los Parquet directamente. El [control de consumo](../pipeline/tests/consumer.cjs) carga los binarios reales en DuckDB-Wasm y comprueba el lector JavaScript de PMTiles sin una interfaz gráfica.

Con los archivos registrados por nombre en el sistema virtual de DuckDB-Wasm se puede consultar la versión de base completa.

```sql
ATTACH 'globalwrecks.duckdb' AS atlas (READ_ONLY);
SELECT w.wreck_id, w.name, w.year_sunk, o.name AS origin, d.name AS destination
FROM atlas.globalwrecks w
JOIN atlas.routes r USING (wreck_id)
JOIN atlas.ports o ON o.port_id = r.origin_id
JOIN atlas.ports d ON d.port_id = r.destination_id
WHERE w.tier = 1 ORDER BY w.year_sunk, w.wreck_id LIMIT 25;
```

Para lectura selectiva registrar los recursos con sus rutas relativas y pasar parámetros al motor.

```sql
SELECT w.name, w.kind, g.rid, g.directory, g.png, g.profile, g.cog
FROM read_parquet('core/globalwrecks.parquet') w
JOIN read_parquet('core/gallery.parquet') g USING (wreck_id)
WHERE w.wreck_id = ? AND NOT g.partial_coverage;
```

Servir los objetos pesados por separado de la futura aplicación, respetando los [límites de Pages](https://developers.cloudflare.com/pages/platform/limits/). Configurar [CORS de R2](https://developers.cloudflare.com/r2/buckets/cors/) para el origen previsto, permitir GET y HEAD con Range, exponer Content-Range, Content-Length, Accept-Ranges y ETag. Verificar respuesta 206 y consistencia de ETag antes de activar lectura remota. Para [PMTiles](https://docs.protomaps.com/pmtiles/cloud-storage) y otros binarios con offsets, conservar los bytes y desactivar recompresión o transformación en tránsito. JSON usa UTF-8. Publicar el manifiesto solo cuando todos los objetos estén verificados. La validación local no certifica un despliegue remoto.

<!-- GENERATED -->

## Medidas de la entrega local

El manifiesto contiene 8.968 archivos y 432.833.490 bytes de contenido. El índice raíz ocupa 1.510.800 bytes adicionales. Su SHA-256 es `94fc327ca017b6bdfb4c4acadde703a5da10de8d5f2e22aef0d00151ce7e2a58`.

Los activos de galería se agrupan por formato. El manifiesto especifica cada ruta y huella individual.

| Ruta | Bytes | Filas o activos |
|---|---:|---:|
| `abyss/column.json` | 827.769 | — |
| `abyss/column.parquet` | 149.654 | 6.896 |
| `abyss/models.json` | 9.386 | — |
| `abyss/models.parquet` | 7.439 | 26 |
| `abyss/ships.json` | 8.652 | — |
| `context_by_sa/ports.geo.parquet` | 32.617 | 479 |
| `context_by_sa/routes.geo.parquet` | 1.478.348 | 2.652 |
| `core/clusters.parquet` | 1.553.800 | 38.274 |
| `core/credits.json` | 11.491 | — |
| `core/gallery.json` | 2.990.912 | 2.972 |
| `core/gallery.parquet` | 189.488 | 2.972 |
| `core/globalwrecks.duckdb` | 131.084.288 | — |
| `core/globalwrecks.geo.parquet` | 9.390.410 | 123.676 |
| `core/globalwrecks.parquet` | 7.746.038 | 123.676 |
| `core/observations.parquet` | 3.696.544 | 135.933 |
| `core/observed_reference_r4.parquet` | 8.708.871 | 211.667 |
| `core/ocean_r2.parquet` | 189.877 | 4.684 |
| `core/ocean_r3.parquet` | 1.176.591 | 31.123 |
| `core/ocean_r4.parquet` | 7.777.035 | 211.667 |
| `core/ocean_r5.parquet` | 13.638.700 | 352.222 |
| `core/ports.json` | 2.547.718 | — |
| `core/ports.parquet` | 440.847 | 13.689 |
| `core/routes.json` | 318.340 | — |
| `core/routes.parquet` | 72.540 | 2.136 |
| `core/surveys.parquet` | 2.603.445 | 46.793 |
| `core/wrecks.pmtiles` | 29.165.718 | — |
| `gallery/index.json` | 2.040.239 | 2.052 |
| `gallery_extra/index.json` | 779.583 | 771 |
| `gallery_fl/index.json` | 147.064 | 149 |
| `ocean/MANIFEST.json` | 22.779 | — |
| `ocean/lgcp_coefficients.json` | 21.379 | — |
| `ocean/lgcp_coefficients.parquet` | 8.642 | 83 |
| `ocean/ocean_basin_summary.json` | 8.686 | — |
| `ocean/ocean_era_models_h3_r4.parquet` | 11.012.364 | 211.667 |
| `ocean/ocean_h3_r2_lgcp.parquet` | 705.444 | 4.684 |
| `ocean/ocean_h3_r3_lgcp.parquet` | 4.626.040 | 31.123 |
| `ocean/ocean_h3_r4_lgcp.parquet` | 43.757.211 | 211.667 |
| `ocean/ocean_h3_r5_coastal_lgcp.parquet` | 42.826.837 | 352.222 |
| `ocean/ocean_top_blind_spots.json` | 317.452 | — |
| `ocean/validation_summary.json` | 162.840 | — |
| `satellites/alaska_events.parquet` | 157.550 | 6.368 |
| `satellites/documents_by3.parquet` | 6.671 | 1 |
| `satellites/documents_by4.parquet` | 69.227 | 643 |
| `satellites/documents_cc0.parquet` | 6.991 | 2 |
| `satellites/documents_ogl_ca.parquet` | 8.264 | 7 |
| `satellites/documents_pd_us.parquet` | 30.693 | 239 |
| `satellites/mass_by_sa.parquet` | 79.041 | 2.586 |
| `satellites/norway_nlod.parquet` | 51.496 | 3.526 |
| `satellites/retired_ukho.parquet` | 203.151 | 6.131 |
| `satellites/shom_by_sa.parquet` | 89.077 | 4.787 |
| `satellites/unlocated.parquet` | 296.627 | 15.900 |
| `satellites/wikidata.parquet` | 219.375 | 11.848 |
| `gallery/*.json` | 9.518.608 | 2.052 |
| `gallery/*.png` | 24.354.696 | 2.052 |
| `gallery/*.tif` | 42.880.906 | 2.052 |
| `gallery_extra/*.json` | 3.425.761 | 771 |
| `gallery_extra/*.png` | 5.237.827 | 771 |
| `gallery_extra/*.tif` | 10.747.603 | 771 |
| `gallery_fl/*.json` | 622.200 | 149 |
| `gallery_fl/*.png` | 1.061.917 | 149 |
| `gallery_fl/*.tif` | 1.512.731 | 149 |

## Esquemas físicos del corte

Rangos numéricos observados, redondeados a seis cifras significativas. El manifiesto conserva los extremos de los grupos de filas a la precisión recibida y el número de valores nulos. Los nombres de las columnas coinciden con las claves de los arrays JSON equivalentes.

### `abyss/column.parquet`

`depth_m int16` [0, 6895], `pressure_abs_pa double` [101325, 6.94086e+07], `pressure_abs_atm double` [1, 685.01], `light large_string`, `zone large_string`.

### `abyss/models.parquet`

`id large_string`, `name large_string`, `creator large_string`, `publisher large_string`, `source_url large_string`, `license large_string`, `license_url large_string`, `method large_string`.

### `context_by_sa/ports.geo.parquet`

`Name large_string`, `Sac1565 int64` [0, 1], `Wnk1575 int64` [0, 1], `Bog1603 int64` [0, 1], `Cpb1651 int64` [0, 1], `Har1680 int64` [0, 1], `Lan1780 int64` [0, 1], `Ste1826 int64` [0, 1], `Bot1830 int64` [0, 1], `Dan1842 int64` [0, 1], `Hop1903 int64` [0, 1], `Bpp1911 int64` [0, 1], `Bog_Acts int64` [0, 38], `Bog_First int64` [0, 1840], `geometry binary`, `row_id int64` [1, 479], `credit large_string`, `source large_string`, `license_url large_string`.

### `context_by_sa/routes.geo.parquet`

`Type large_string`, `ViNig1690 int32` [0, 1], `ViNig1830 int32` [0, 1], `ViDay int32` [0, 1], `Length double` [0.508421, 94278.4], `geometry binary`, `row_id int64` [1, 2652], `credit large_string`, `source large_string`, `license_url large_string`.

### `core/clusters.parquet`

`h3 large_string`, `n int64` [1, 10648], `named int64` [0, 4990], `first_year int32` [50, 2026], `last_year int32` [50, 2026], `resolution int64` [1, 5], `lat double` [-77.164, 80.3007], `lon double` [-179.942, 179.992], `area_km2 double` [153.766, 729487], `density_km2 double` [1.37083e-06, 1.66302], `cemetery bool`.

### `core/gallery.parquet`

`wreck_id large_string`, `rid large_string`, `directory large_string`, `png large_string`, `profile large_string`, `product large_string`, `dx_m double` [0.5, 4], `dy_m double` [0.5, 4], `coverage double` [0.00319009, 1], `partial_coverage bool`, `chart_context_only bool`, `cog large_string`.

### `core/globalwrecks.geo.parquet`

Mismos campos que `core/globalwrecks.parquet`, con `geometry binary` adicional.

### `core/globalwrecks.parquet`

`wreck_id large_string`, `anchor large_string`, `lat double` [-76.95, 80.0583], `lon double` [-180, 179.983], `source large_string`, `position_quality large_string`, `status large_string`, `kind large_string`, `n_sources int16` [1, 6], `n_records int16` [1, 6], `name large_string`, `ship_type large_string`, `length_m double` [0.5, 400.9], `depth_m double` [0.01, 4741], `tonnage double` [0.1, 400600], `tonnage_type large_string`, `flag large_string`, `year_sunk int32` [50, 2026], `loss_date large_string`, `year_min int32` [-500, 1560], `year_max int32` [-50, 1650], `discovery_year int32` [1576, 2026], `sensor large_string`, `origin_port large_string`, `destination_port large_string`, `origin_id large_string`, `destination_id large_string`, `shipyard large_string`, `build_city large_string`, `cause_primary large_string`, `cause_secondary large_string`, `attacking_vessel large_string`, `engine_hp int32` [3, 144000], `engine_hp_unit large_string`, `year_built int32` [1258, 2012], `owner large_string`, `propulsion_type large_string`, `lives_lost int32` [0, 4386], `cargo_category large_string`, `ppw_risk_proxy large_string`, `lineage large_string`, `identity_qualified bool`, `tier uint8` [1, 3], `ne_ocean large_string`, `sea large_string`, `woa_basin_id uint8` [1, 59], `woa_distance_km float` [-0, 24.9992], `basin large_string`, `region large_string`, `century int16` [1, 21], `h3_5 large_string`.

### `core/observations.parquet`

`wreck_id large_string`, `rid large_string`, `source large_string`, `source_id large_string`, `source_url large_string`, `license large_string`, `provider large_string`, `is_anchor bool`, `status large_string`, `position_quality large_string`, `history_version large_string`, `text_withheld bool`, `evidence large_string`, `crosscheck large_string`.

### `core/observed_reference_r4.parquet`

`h3 large_string`, `fold int16` [0, 4], `observed_count int32` [0, 624], `naive_expected_oof double` [9.61765e-06, 141.537], `naive_presence_oof double` [9.61754e-06, 0.970682], `naive_expected_fitted float` [7.56111e-06, 510.848], `both_expected_oof double` [6.65574e-06, 134.687], `both_presence_oof double` [6.65569e-06, 0.990925], `both_expected_fitted float` [6.01024e-06, 534.24].

### `core/ocean_r2.parquet`

`h3 large_string`, `observed_count int32` [0, 2879], `observed_density double` [-0, 775.348], `true_risk_lambda float` [0.0274356, 253.836], `detect_prob float` [0.0049212, 0.844283], `blindspot_score float` [0.0213493, 100], `uncertainty float` [0.0292405, 365.174], `ocean_area_km2 float` [0.79033, 104598], `hazard_feature large_string`, `hazard_contribution float` [-0.926549, 2.56495], `effort_feature large_string`, `effort_contribution float` [-1.86393, 2.71377].

### `core/ocean_r3.parquet`

`h3 large_string`, `observed_count int32` [0, 1994], `observed_density double` [-0, 1711.29], `true_risk_lambda float` [0.0237812, 2201.45], `detect_prob float` [0.00298801, 0.878773], `blindspot_score float` [0.00321306, 100], `uncertainty float` [0.0297238, 3136.97], `ocean_area_km2 float` [0.589186, 14950.7], `hazard_feature large_string`, `hazard_contribution float` [-0.940839, 2.56495], `effort_feature large_string`, `effort_contribution float` [-1.8888, 3.2426].

### `core/ocean_r4.parquet`

`h3 large_string`, `observed_count int32` [0, 624], `observed_density double` [-0, 90651.4], `true_risk_lambda float` [0.0169705, 11970.3], `detect_prob float` [0.00252123, 0.912314], `blindspot_score float` [0.00047244, 100], `uncertainty float` [0.0319605, 8897.52], `ocean_area_km2 float` [0.560698, 2135.99], `hazard_feature large_string`, `hazard_contribution float` [-1.02259, 2.56495], `effort_feature large_string`, `effort_contribution float` [-1.8888, 3.92987].

### `core/ocean_r5.parquet`

`h3 large_string`, `observed_count int32` [0, 287], `observed_density double` [-0, 18005.8], `true_risk_lambda float` [0.0187061, 6289.48], `detect_prob float` [0.00314405, 0.941612], `blindspot_score float` [0.000283912, 100], `uncertainty float` [0.0414779, 11314.7], `ocean_area_km2 float` [0.500661, 305.144], `hazard_feature large_string`, `hazard_contribution float` [-1.04815, 2.56495], `effort_feature large_string`, `effort_contribution float` [-1.8888, 3.93422].

### `core/ports.parquet`

`port_id large_string`, `wpi int64` [40, 63130], `name large_string`, `country large_string`, `locode large_string`, `lat double` [-77.85, 82.8521], `lon double` [-177.367, 179.75], `gazetteer large_string`, `license large_string`, `feature large_string`.

### `core/routes.parquet`

`wreck_id large_string`, `origin_id large_string`, `destination_id large_string`, `lat double` [-54.971, 74.15], `lon double` [-174.548, 177.45], `year_sunk int32` [1526, 2011].

### `core/surveys.parquet`

`rid large_string`, `wreck_id large_string`, `chars int64` [0, 11204], `survey_sha256 large_string`, `original_sensor large_string`, `last_sensor large_string`, `original_year int32` [1806, 2026], `last_year int32` [1910, 2026], `least_depth_quality large_string`, `vertical_datum large_string`, `water_depth_m double` [1, 7100], `sonar_length_m double` [3.7, 444], `sonar_width_m double` [0.9, 117], `shadow_height_m double` [0.1, 90], `multibeam bool`, `side_scan bool`, `wire_sweep bool`, `diver bool`, `magnetic bool`, `not_found bool`, `dispersal bool`, `burial bool`, `debris bool`, `intact bool`.

### `ocean/lgcp_coefficients.parquet`

`component large_string`, `feature large_string`, `sign_constraint int64` [-1, 1], `mean double` [-3.27086, 1.20338], `sd double` [0.0150052, 0.689265], `q05 double` [-3.97692, 0.695179], `q95 double` [-2.63681, 2.5319], `model large_string`.

### `ocean/ocean_era_models_h3_r4.parquet`

`h3_index large_string`, `pre1914_sail_steam_obs int32` [0, 67], `pre1914_sail_steam_expected_true_mean float` [8.3366e-07, 66.0867], `pre1914_sail_steam_expected_unfound_mean float` [5.95368e-07, 50.6945], `pre1914_sail_steam_p_detect_mean float` [0.0107756, 0.440838], `world_wars_1914_1945_obs int32` [0, 107], `world_wars_1914_1945_expected_true_mean float` [2.00809e-06, 21.7468], `world_wars_1914_1945_expected_unfound_mean float` [1.14428e-06, 15.0042], `world_wars_1914_1945_p_detect_mean float` [0.0141967, 0.690452], `modern_1946_plus_obs int32` [0, 36], `modern_1946_plus_expected_true_mean float` [1.576e-05, 3.13991], `modern_1946_plus_expected_unfound_mean float` [2.76463e-06, 1.33289], `modern_1946_plus_p_detect_mean float` [0.0107788, 0.92497].

### `ocean/ocean_h3_r2_lgcp.parquet`

`h3_index large_string`, `h3_res int8` [2, 2], `lat float` [-79.6497, 89.2415], `lon float` [-179.975, 179.939], `ocean_area_km2 float` [0.79033, 104598], `n_r4_children int16` [1, 49], `basin_id large_string`, `nearest_iso3 large_string`, `n_obs_dedup int32` [0, 2879], `n_obs_raw int32` [0, 3204], `n_obs_ukho int32` [0, 2879], `depth_mean_m float` [1, 6301.26], `dist_coast_km float` [-0, 2455.27], `ww3_swh_p99 float` [0.12, 10.7128], `tid26_direct_frac float` [-0, 1], `tid26_mbes_frac float` [-0, 1], `tid19_direct_frac float` [-0, 0.999992], `tid_new_direct_19_26_frac float` [-0, 1], `dcdb_mbes_km_all float` [-0, 206289], `expected_true_mean float` [0.00123465, 3683.64], `expected_true_sd float` [0.000711408, 2847.03], `expected_true_q05 float` [0.000220665, 1230.59], `expected_true_q50 float` [0.00101985, 3253.78], `expected_true_q95 float` [0.0025167, 7582.4], `lambda_true_per_1000km2_mean float` [0.0274356, 253.836], `p_detect_mean float` [0.0049212, 0.844283], `p_detect_sd float` [0.00346262, 0.317467], `p_detect_q05 float` [0.00155124, 0.467962], `p_detect_q95 float` [0.012705, 0.999313], `expected_obs_mean float` [0.000105237, 2845.35], `expected_unfound_mean float` [0.000703517, 973.716], `expected_unfound_sd float` [0.000564647, 2171.89], `expected_unfound_q05 float` [2.46052e-05, 162.805], `expected_unfound_q50 float` [0.000567867, 505.209], `expected_unfound_q95 float` [0.00178673, 4094.15], `blind_spot_score float` [0.0213493, 100], `blind_spot_tier large_string`.

### `ocean/ocean_h3_r3_lgcp.parquet`

`h3_index large_string`, `h3_res int8` [3, 3], `lat float` [-79.1867, 89.619], `lon float` [-179.996, 179.998], `ocean_area_km2 float` [0.589186, 14950.7], `n_r4_children int16` [1, 7], `basin_id large_string`, `nearest_iso3 large_string`, `n_obs_dedup int32` [0, 1994], `n_obs_raw int32` [0, 2262], `n_obs_ukho int32` [0, 805], `depth_mean_m float` [1, 7505.87], `dist_coast_km float` [-0, 2505.7], `ww3_swh_p99 float` [0.12, 11.0152], `tid26_direct_frac float` [-0, 1], `tid26_mbes_frac float` [-0, 1], `tid19_direct_frac float` [-0, 1], `tid_new_direct_19_26_frac float` [-0, 1], `dcdb_mbes_km_all float` [-0, 56765.5], `expected_true_mean float` [0.00101021, 2553.61], `expected_true_sd float` [0.000711408, 1729.05], `expected_true_q05 float` [0.000220665, 844.082], `expected_true_q50 float` [0.000768904, 2259.64], `expected_true_q95 float` [0.0025167, 5340.09], `lambda_true_per_1000km2_mean float` [0.0237812, 2201.45], `p_detect_mean float` [0.00298801, 0.878773], `p_detect_sd float` [0.00257859, 0.324405], `p_detect_q05 float` [0.000724179, 0.523909], `p_detect_q95 float` [0.00868989, 0.999827], `expected_obs_mean float` [4.29567e-05, 2027.42], `expected_unfound_mean float` [0.000560702, 526.195], `expected_unfound_sd float` [0.000564647, 1139.17], `expected_unfound_q05 float` [4.27385e-06, 42.4865], `expected_unfound_q50 float` [0.000373282, 334.467], `expected_unfound_q95 float` [0.00170104, 2028.07], `blind_spot_score float` [0.00321306, 100], `blind_spot_tier large_string`.

### `ocean/ocean_h3_r4_lgcp.parquet`

`h3_index large_string`, `h3_res int8` [4, 4], `h3_r3_parent large_string`, `h3_r2_parent large_string`, `lat float` [-78.886, 89.9586], `lon float` [-179.998, 179.999], `ocean_area_km2 float` [0.560698, 2135.99], `basin_id large_string`, `nearest_iso3 large_string`, `n_obs_dedup int32` [0, 624], `n_obs_raw int32` [0, 688], `n_obs_ukho int32` [0, 317], `n_era_sail_pre1850 int32` [0, 9], `n_era_steam_1850_1913 int32` [0, 67], `n_era_ww_1914_1945 int32` [0, 107], `n_era_modern_1946p int32` [0, 36], `depth_mean_m float` [1, 8939.49], `depth_min_m float` [1, 7448], `dist_coast_km float` [-0, 2535.82], `ww3_swh_p99 float` [0.12, 11.137], `tid26_direct_frac float` [-0, 1], `tid26_mbes_frac float` [-0, 1], `tid19_direct_frac float` [-0, 1], `tid_new_direct_19_26_frac float` [-0, 1], `dcdb_mbes_km_all float` [-0, 28891.1], `cliwoc_corridor_density float` [-0, 131.125], `icoads_nobs_hist_pre1946 float` [-0, 191268], `lambda_true_per_1000km2_mean float` [0.0169705, 11970.3], `lambda_true_per_1000km2_q05 float` [0.00462316, 5722.84], `lambda_true_per_1000km2_q95 float` [0.040729, 13359.7], `expected_true_mean float` [0.000243513, 770.042], `expected_true_sd float` [0.000199359, 509.518], `expected_true_q05 float` [4.85991e-05, 254.493], `expected_true_q50 float` [0.000178274, 709.709], `expected_true_q95 float` [0.000637394, 1594.02], `expected_true_cov_mean float` [0.000227668, 139.366], `p_detect_mean float` [0.00252123, 0.912314], `p_detect_sd float` [0.00230292, 0.329316], `p_detect_q05 float` [0.000530722, 0.590096], `p_detect_q95 float` [0.00759882, 0.999928], `expected_obs_mean float` [1.28912e-05, 650.094], `expected_unfound_mean float` [0.000128158, 163.317], `expected_unfound_sd float` [0.000147145, 327.704], `expected_unfound_q05 float` [2.40212e-07, 17.865], `expected_unfound_q50 float` [5.55203e-05, 124.117], `expected_unfound_q95 float` [0.000477701, 649.932], `u_spatial_mean float` [-2.31026, 5.77938], `u_spatial_sd float` [0.0605601, 0.472435], `blind_spot_score float` [0.00047244, 100], `blind_spot_tier large_string`, `phys_expected_true_mean float` [0.000203325, 813.936], `phys_p_detect_mean float` [0.00366436, 0.845006], `phys_expected_unfound_mean float` [0.000161339, 249.337], `aca_in_mapped_region bool`, `reef_mapped_area_frac float` [-0, 1], `aca_mapped_region_frac float` [-0, 1], `reef_coverage_status large_string`, `era5_wind10_p99_ms float` [1.49007, 26.455], `era5_wind10_ge17p2_frac float` [-0, 0.110184].

### `ocean/ocean_h3_r5_coastal_lgcp.parquet`

`h3_index large_string`, `h3_res int8` [5, 5], `h3_r4_parent large_string`, `lat float` [-78.8558, 86.0481], `lon float` [-179.999, 179.999], `ocean_area_km2 float` [0.500661, 305.144], `basin_id large_string`, `nearest_iso3 large_string`, `n_obs_dedup int32` [0, 287], `depth_mean_m float` [1, 9894.4], `depth_min_m float` [1, 9153], `dist_coast_km float` [-0, 2290.66], `ww3_swh_p99 float` [0.12, 10.4807], `tid26_direct_frac float` [-0, 1], `tid26_mbes_frac float` [-0, 1], `dcdb_mbes_km_all float` [-0, 9776.07], `lambda_true_per_1000km2_mean float` [0.0187061, 6289.48], `expected_true_mean float` [0.000187549, 268.647], `expected_true_q05 float` [4.75837e-05, 76.5903], `expected_true_q50 float` [0.000158592, 222.699], `expected_true_q95 float` [0.00041537, 521.292], `p_detect_mean float` [0.00314405, 0.941612], `p_detect_q05 float` [0.000568545, 0.665826], `p_detect_q95 float` [0.0092125, 0.999955], `expected_obs_mean float` [3.65089e-06, 215.008], `expected_unfound_mean float` [8.10438e-05, 53.6387], `expected_unfound_q05 float` [5.29284e-08, 3.80521], `expected_unfound_q50 float` [3.51625e-05, 22.9653], `expected_unfound_q95 float` [0.000275837, 309.464], `blind_spot_score float` [0.000283912, 100], `blind_spot_tier large_string`, `aca_in_mapped_region bool`, `reef_mapped_area_frac float` [-0, 1], `aca_mapped_region_frac float` [-0, 1], `reef_coverage_status large_string`, `era5_wind10_p99_ms float` [1.49007, 26.611], `era5_wind10_ge17p2_frac float` [-0, 0.111918].

### `satellites/alaska_events.parquet`

`rid large_string`, `source large_string`, `source_id large_string`, `license large_string`, `source_url large_string`, `name large_string`, `ship_type large_string`, `page int16` [1, 609], `end_page int16` [1, 609], `row_on_page int16` [1, 29], `date_as_reported large_string`, `event_year int16` [1729, 2000], `recovery_mentioned bool`, `origin_port large_string`, `destination_port large_string`, `year_built int32` [1794, 1996], `shipyard large_string`, `build_city large_string`, `owner large_string`, `propulsion_type large_string`, `engine_hp int32` [85, 2500], `engine_hp_unit large_string`, `cause_primary large_string`, `cause_secondary large_string`, `attacking_vessel large_string` (sin valores), `lives_lost int32` [0, 200], `cargo_category large_string`, `origin_id large_string`, `destination_id large_string`.

### `satellites/documents_by3.parquet`

`doc_id large_string`, `collection large_string`, `title large_string`, `credit large_string`, `source_url large_string`, `license large_string`, `terms large_string`, `text_sha256 large_string`, `characters int64` [1556, 1556].

### `satellites/documents_by4.parquet`

`doc_id large_string`, `collection large_string`, `title large_string`, `credit large_string`, `source_url large_string`, `license large_string`, `terms large_string`, `text_sha256 large_string`, `characters int64` [38, 6707].

### `satellites/documents_cc0.parquet`

`doc_id large_string`, `collection large_string`, `title large_string`, `credit large_string`, `source_url large_string`, `license large_string`, `terms large_string`, `text_sha256 large_string`, `characters int64` [592, 2015].

### `satellites/documents_ogl_ca.parquet`

`doc_id large_string`, `collection large_string`, `title large_string`, `credit large_string`, `source_url large_string`, `license large_string`, `terms large_string`, `text_sha256 large_string`, `characters int64` [1719, 4118], `register_id large_string`.

### `satellites/documents_pd_us.parquet`

`doc_id large_string`, `collection large_string`, `title large_string`, `credit large_string`, `source_url large_string`, `license large_string`, `terms large_string`, `text_sha256 large_string`, `characters int64` [144, 23332].

### `satellites/mass_by_sa.parquet`

`rid large_string`, `source_url large_string`, `author large_string`, `name large_string`, `year_min int32` [-7510, 2000], `year_max int32` [-2500, 2000], `license large_string`, `origin_port large_string`, `destination_port large_string`, `year_built int32` [1296, 2000], `shipyard large_string`, `build_city large_string`, `owner large_string`, `propulsion_type large_string`, `engine_hp int32` [12, 72000], `engine_hp_unit large_string`, `cause_primary large_string`, `cause_secondary large_string`, `attacking_vessel large_string`, `lives_lost int32` [0, 5620], `cargo_category large_string`, `ppw_risk_proxy large_string`, `origin_id large_string`, `destination_id large_string`.

### `satellites/norway_nlod.parquet`

`rid large_string`, `name large_string`, `ship_type large_string`, `status large_string`, `source_url large_string`, `license large_string`, `license_url large_string`, `credit large_string`.

### `satellites/retired_ukho.parquet`

`rid large_string`, `name large_string`, `ship_type large_string`, `year_sunk int32` [1526, 2026], `loss_date large_string`, `flag large_string`, `status large_string`, `source_url large_string`, `license large_string`, `origin_port large_string`, `destination_port large_string`, `year_built int32` [1727, 2007], `shipyard large_string`, `build_city large_string`, `owner large_string`, `propulsion_type large_string`, `engine_hp int32` [6, 152000], `engine_hp_unit large_string`, `cause_primary large_string`, `cause_secondary large_string`, `attacking_vessel large_string`, `lives_lost int32` [0, 5620], `cargo_category large_string`, `ppw_risk_proxy large_string`.

### `satellites/shom_by_sa.parquet`

`rid large_string`, `source_id large_string`, `source_url large_string`, `license large_string`, `name large_string`, `ship_type large_string`, `attribution large_string`, `terms large_string`, `origin_port large_string` (sin valores), `destination_port large_string` (sin valores), `year_built int32` (sin valores), `shipyard large_string` (sin valores), `build_city large_string` (sin valores), `owner large_string` (sin valores), `propulsion_type large_string`, `engine_hp int32` [155, 900], `engine_hp_unit large_string`, `cause_primary large_string`, `cause_secondary large_string`, `attacking_vessel large_string` (sin valores), `lives_lost int32` (sin valores), `cargo_category large_string`, `ppw_risk_proxy large_string`, `origin_id large_string` (sin valores), `destination_id large_string` (sin valores).

### `satellites/unlocated.parquet`

`rid large_string`, `name large_string`, `ship_type large_string`, `year_sunk int32` [690, 2013], `source large_string`, `source_id large_string`, `source_url large_string`, `license large_string`, `status large_string`, `loss_date large_string`, `origin_port large_string`, `destination_port large_string`, `year_built int32` [1564, 2002], `shipyard large_string`, `build_city large_string`, `owner large_string`, `propulsion_type large_string`, `engine_hp int32` [4, 200], `engine_hp_unit large_string`, `cause_primary large_string`, `cause_secondary large_string`, `attacking_vessel large_string`, `lives_lost int32` [0, 380], `cargo_category large_string`, `ppw_risk_proxy large_string`, `origin_id large_string`, `destination_id large_string`.

### `satellites/wikidata.parquet`

`wreck_id large_string`, `qid large_string`, `wiki_url large_string`, `photo_url large_string`.
