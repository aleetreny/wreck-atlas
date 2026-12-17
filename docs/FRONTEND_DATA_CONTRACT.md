# Contrato de datos · GlobalWrecks · fase 1B

Raíz local `data/processed/`. Esquema `wreck-atlas/1b.1`. Entrega estática de 46.736 objetos y 2.863.635.354 bytes. SHA-256 de `manifest.json`
`c52db8d08d95a6655a082448e989def2d6fc582a59bd867822709df4cf7c8ecb`.

La lista `SHA256SUMS` ocupa 4.964.765 bytes y tiene SHA-256 `8d6bf93d3bd0dcc83eaeef3ac677a3bfc8173dfa4e51e59fa6fab37139d917dc`. Incluye el manifiesto y cada objeto de datos. Desde la raíz del repositorio se comprueba con `(cd data/processed && shasum -a 256 -c SHA256SUMS)`.

El manifiesto enumera las rutas relativas, bytes y SHA-256 de los objetos de datos. Los dos índices raíz quedan fuera de ese inventario para evitar una dependencia circular. Cada Parquet incluye `rows`, `fields` con tipos Arrow y `statistics` con nulos y extremos numéricos disponibles por columna. Los valores ausentes son desconocidos. Los arrays y binarios anidados se describen con su tipo. Un cambio de hash obliga a invalidar los índices dependientes. Toda consulta debe usar una misma versión.

**Alcance**. Catálogo histórico de fuentes heterogéneas. No apto para navegación, búsqueda de restos o evaluación de peligros individuales. La entrega local no autoriza publicación. Están excluidas todas las propuestas del detector y todas las posiciones corregidas mediante relieve. No exponer directorios de trabajo, colas de revisión, pesos de visión ni historiales de inferencia.

## Entregas públicas derivadas · 17 de diciembre de 2026

La [web](https://aleetreny.github.io/wreck-atlas/) tiene su propia [selección de 187.231 fichas](../web/README.md#fuentes-añadidas-de-unified). El empaquetador solo sirve los recursos de lectura del atlas. Las posiciones de los 76.370 sitios se cotejan contra el catálogo y se redondean a 0,001°. Los enlaces con `#w=gw_…` resuelven también fichas sin punto. Los [archivos de investigación](https://doi.org/10.5281/zenodo.25254271) son un extracto independiente de Core de 145.464 entidades, sin posiciones individuales ni relatos. Ninguna entrega pública contiene el árbol local completo.

## Elegir vista

| Vista | Observaciones | Entidades | Sitios | Con posición | Museo | Rutas | Viñetas |
|---|---:|---:|---:|---:|---:|---:|---:|
| `unified/` | 243.293 | 208.094 | 130.463 | 184.170 | 13.512 | 9.886 | 11.659 |
| `core/` | 159.839 | 145.464 | 98.801 | 122.324 | 11.140 | 5.830 | 10.765 |

- Unified permite explorar registros con obligaciones distintas. `license_status` expresa el estado más restrictivo del grupo según el orden `verified_open`, `enrichment_only`, `presumed_open_unlabeled`, `distinct_license_review`, `share_alike`, `nc_nd_restricted`. La presunción indica disponibilidad pública sin etiqueta comprobada. No acredita un permiso comercial. Consultar cada licencia original en `observations`.
- Core recalcula los valores con los miembros de licencia abierta verificada de cada grupo. Un grupo mixto puede tener una versión Core con menos campos o con otra ancla. Filtrar `core_strict_open` en Unified solo devuelve los grupos íntegramente estrictos. Conservar `source_url`, `license_raw`, `attribution` y `credits.json` con todas las variantes. El ámbito de derechos de cada activo externo es independiente.
- `analysis/` se calcula sobre Unified. El subdirectorio `analysis/core/` contiene los extractos espaciales ligeros de ese análisis. La base de datos de GlobalWrecks-Core excluye el análisis mixto. `context_by_sa/` conserva en archivos separados el contexto histórico de puertos y trayectos ShareAlike.

## Entidades, tiempo y rutas

`observations.parquet` tiene una fila por `rid` original y el identificador `wreck_id` del grupo. `globalwrecks.parquet` tiene una fila por grupo. `anchor` apunta a su único `rid` con `is_anchor` verdadero en la misma vista. `wreck_id` tiene estabilidad dentro del corte. Utilizar `rid` para conciliar dos cortes. `globalwrecks.geo.parquet` es la proyección de las filas geolocalizadas con geometría Point en EPSG:4326, orden longitud y latitud en grados. `h3_5` es texto hexadecimal. No convertir identificadores en números de JavaScript.

- `record_kind` separa `wreck_site`, `documentary`, `historical_event`, `unlocated` y `hulk`. Para contar sitios usar el primero. Para mapas de precisión exigir además `has_exact_coords`. El indicador expresa la categoría del registro original. `chart_polygon`, `polygon_centroid`, `approximate` y `named_location` son posiciones representativas. Una referencia documental de NMHR puede apuntar a una localidad compartida. `as_ingested_exact` registra el estado previo al control de polígonos.
- `year_for_filter` excluye discrepancias e incompatibilidad con intervalos. Años a. C. negativos, sin año cero. `year_sunk` conserva el año seleccionado y `reported_year_sunk` el de origen en observaciones. No fechar el naufragio con `discovery_year` ni con `source_year` de LINZ. `depth_m` y `length_m` se expresan en metros. Consultar `tonnage_type` y `engine_hp_unit` antes de comparar magnitudes.
- `lineage` es una cadena JSON de excepciones por grupo de atributos. Si falta una entrada, consultar el ancla. Para los demás campos el nombre de la clave coincide con el del atributo. `evidence` y `crosscheck` son cadenas JSON en observaciones. `model_fields` lista aportes del modelo. `quote` identifica un fragmento literal. `confidence` es autodeclarada. `concise_summary_en` es una síntesis automática sujeta a revisión. Tratar la prosa como texto sin formato.
- `routes` enlaza por `wreck_id` y por `origin_id` y `destination_id` con `ports.port_id`. Cada viaje tiene dos extremos diferentes de una misma observación. Las escalas son menciones de paso previstas, sin garantía de que el buque llegara a ellas. En observaciones, `route_review_reason` identifica los pares retirados por ambigüedad. Sus nombres se conservan para revisión sin otorgarles una ruta. Si diferentes miembros de una entidad sostienen pares de puertos distintos, `has_route_conflict=true` y se retiran los extremos de la entidad. Cada vista calcula los conflictos sólo con sus observaciones. `origin_km` y `destination_km` miden distancias elipsoidales al punto registrado. No representan derrotas navegadas. Unified contiene 4.290 rutas con sitio exacto y 3.342 documentales. Filtrar por clase y precisión. Los puertos históricos pueden representar núcleos urbanos o complejos portuarios. Las puntuaciones de los métodos son heurísticas.
- `coverage` da denominadores y completitud por región, siglo, clase, nivel y fuente del ancla. No sumar dimensiones. `summary.json` ofrece totales por vista. Las dos vistas y sus conjuntos de rutas y viñetas se solapan.

| Clave en lineage | Atributos de una misma observación |
|---|---|
| `tonnage` | `tonnage`, `tonnage_type` |
| `loss_date` | `loss_date`, `year_sunk` |
| `year_min` | `year_min`, `year_max`, `period` |
| `discovery_year` | `discovery_year`, `sensor` |
| `origin_port` | `origin_port`, `destination_port`, `origin_id`, `destination_id`, `intermediate_ports`, `origin_method`, `destination_method`, `origin_confidence`, `destination_confidence` |
| `shipyard` | `shipyard`, `build_city` |
| `engine_hp` | `engine_hp`, `engine_hp_unit` |
| `cause_primary` | `cause_primary`, `cause_secondary`, `attacking_vessel` |
| `lives_lost` | `lives_lost`, `survivors`, `crew_count` |
| `cargo_category` | `cargo_category`, `cargo_detail`, `cargo` |
| `narrative` | `narrative`, `concise_summary_en`, `confidence`, `text_hash` |

## Niveles e índices de mapa

`richness_score` suma hasta 100 puntos por nombre (12), año (9) o intervalo acotado (4), texto (hasta 16), causa (5), tipo (4), ruta (13), multihaz con soporte (10), foto (4), modelo (5), atributos técnicos e históricos (2 por campo, hasta 20) y varias fuentes (2). Mide documentación. Los campos `has_narrative` (80 caracteres), `has_mbes_vignette`, `mbes_supported`, `has_bathymetry`, `has_photo`, `has_3d_model`, `has_complete_route`, `has_exact_coords`, `core_strict_open` e `is_flagship_complete` permiten filtros independientes.

El nivel 1 exige siempre un sitio con nombre y posición. Además debe cumplir al menos una de estas condiciones. Se admite un relato de 180 caracteres con fecha o periodo y 38 puntos, multihaz con soporte y fecha o contenido adicional, ruta completa con fecha o relato, un mínimo de 55 puntos o una ficha completa. Las fichas completas reúnen nombre, año, ruta, eslora, bandera, causa y víctimas. El nivel 2 cubre registros documentados y el 3 los básicos. El 0 aísla los hulks.

`wrecks.pmtiles` contiene MVT en Web Mercator, extensión 4096 y zoom 0–12. Las filas fuera de ±85,051129° o sin geometría permanecen en Parquet. Los niveles 0–5 muestran la capa `clusters` con resoluciones H3 1, 1, 2, 3, 4, 5. En 4–12 se suma `cemeteries`. Las dos capas contienen `h3` y `n`. `clusters.parquet` cuenta solo sitios exactos, informa de posiciones distintas y aplica el umbral editorial de diez posiciones distintas en r5. En 6–12 las capas `tier1`, `tier2` y `tier3` contienen `wreck_id` y `kind`. No sumar distintas escalas.

## Batimetría, columna y medios

`gallery.parquet` y `gallery.json` indexan un recorte por observación. `primary` marca el preferido por entidad y `gallery_rid` lo referencia. Resolver `cog`, `png`, `profile` y `mesh` bajo la raíz compartida `gallery/`. Unified contiene 11.659 juegos, 9.377 COG distintos y 8.104 entidades. La modalidad multihaz reúne 8.434 recortes para 6.071 entidades. En 5.537 entidades se midió al menos la mitad de los píxeles de un recorte multihaz. En 4.890 se cumple también la condición de posición exacta en la observación de origen. El centro de la viñeta se asocia a `rid` y puede diferir del ancla de la entidad. `source_kind` separa las modalidades y `partial_coverage` indica menos del 50 %. Un centro de catálogo con relieve medido no confirma un casco visible.

| Modalidad de la superficie | Recortes |
|---|---:|
| `blended_mbes_lidar_voidfilled` | 810 |
| `multibeam` | 8.434 |
| `multibeam_lidar` | 2.378 |
| `topobathy_lidar` | 37 |

En los análisis exclusivos de multihaz, exigir `source_kind = 'multibeam'` y `partial_coverage = false`. Los dos productos mixtos y el LiDAR quedan aparte. Para contar sitios, agrupar por `wreck_id` después de filtrar por soporte. Si se quiere además un centro preciso, filtrar por `has_exact_coords` en la fila de la galería antes de agrupar.

Cada COG conserva las elevaciones float32 en metros, NoData NaN, un CRS proyectado y el espaciado del recorte. En 2.399 recortes BAG que declaraban una transformación explícita a WGS84, el perfil JSON guarda `source_grid.wkt` y los seis coeficientes de `source_grid.affine` de la entrada. Con esos coeficientes en orden a, b, c, d, e, f, la esquina de columna i y fila j es (a·i + b·j + c, d·i + e·j + f). Para centros añadir 0,5 a ambos índices. El COG utiliza su propia georreferencia EPSG. Se ajustó únicamente el origen de 25 ventanas para conservar la posición geodésica al convertir el CRS. La verificación de todos sus centros de píxel y esquinas exige menos de 1 mm de diferencia en WGS84. No aplicar una segunda corrección al representar el COG. Esta tolerancia de conversión no determina la exactitud del levantamiento ni la posición del casco.

Consultar `datum`, `reprojected` y `credit` por activo. El datum puede ser desconocido y los lagos pueden tener cotas positivas. El PNG de relieve es RGBA con transparencia en lagunas. El JSON de perfil contiene `west_east` y `north_south`, paso `step_m`, `elevation_m` y `relative_m`, con valores ausentes nulos. Para `mesh` leer `rows × cols` enteros de 16 bits con signo, little endian, desde la esquina noroeste, por filas. Descartar −32768 antes de calcular `offset_m + scale_m × código`. Tomar dimensiones y escala de `profile.mesh`. Usar `dx_m` y `dy_m` para espaciar centros. No interpolar lagunas como cero.

`abyss/column` contiene 6.896 filas desde 0 hasta 6.895 m, con zonas de luz y profundidad. Presión absoluta idealizada en Pa igual a 101325 + 1025 × 9,80665 × profundidad. `ships.json` conserva referencias y perfiles ilustrativos. `abyss/models` contiene enlaces CC BY 4.0 con autor, editor y método. En `media`, `verified` indica disponibilidad comprobada del enlace. `asset_terms_known` informa de metadatos de licencia. Para NOAA, unir `media.asset_id` con `models.id`. `association` distingue enlace de origen, inserción oficial y título idéntico dentro de la colección geográfica de NOAA. En Unified, de 251 asociaciones verificadas a modelos, 17 cuentan con información de licencia. Son 17 URL distintas con CC BY 4.0. Las demás requieren comprobación individual antes de reutilizar contenido. Ningún archivo multimedia de terceros se redistribuye. `satellites/` conserva documentos por licencia y referencias de Alaska.

## El Océano Invisible

Unir `analysis/core/ocean_r2…r5.parquet` por `h3` con `h3_index` del mismo nivel en `analysis/ocean/ocean_h3_*_lgcp.parquet`. Las resoluciones 2 y 3 agregan r4. La r5 costera es parcial. Los huecos de cobertura no equivalen a cero. `observed_count` cuenta anclas hidrográficas seleccionadas. `observed_density` y `true_risk_lambda` se miden por 1.000 km² de agua. La segunda es una intensidad latente condicional al modelo. `detect_prob` es una probabilidad de detección modelada entre 0 y 1. `uncertainty` es la anchura q95−q05 de la intensidad. `blindspot_score` es un percentil 0–100 por resolución del q05 del recuento latente pendiente. Las contribuciones dominantes de peligro y esfuerzo tienen signo y se expresan en escala log y logit.

Las tablas de época por sitios r2 y por anclas r4 distinguen Antigüedad hasta 500, Vela hasta 1849, Vapor hasta 1913, guerras de 1914–1945 y era moderna hasta 2026. PPW indica señales documentales de contaminación potencial. En r4 la composición descriptiva de épocas se calibra al total de cada época con un resto sin fecha. PPW se calibra aparte y se solapa con las épocas. Sus medias quedan bajo el techo del total hidrográfico de la celda. Los intervalos condicionan en la composición estimada sin propagar su error. Las predicciones sin soporte son nulas. En r2 se normaliza cada época al total de sitios de esa época. El diagnóstico bruto y la traza de optimización se resumen en `scenarios.json`. Los resultados de prueba no se recalibran con los totales de evaluación. `causes.parquet` exige seleccionar una resolución y población antes de agrupar. Consultar `populations.json` para denominadores y `scenarios.json` para sensibilidad. Los resultados fuera de muestra llevan el sufijo `_oof`. Los retrospectivos tienen su propio dominio. Ver [diccionario espacial](../pipeline/ocean_v2/README.md).

## Consulta sin servidor de inferencia

Los nombres siguientes suponen el directorio de una vista. Registrar los objetos remotos con [DuckDB-WASM](https://duckdb.org/docs/clients/wasm/data_ingestion) o abrir la base local en modo solo lectura. La base Unified incluye las tablas ligeras de análisis. El consumidor de prueba está en [consumer.cjs](../pipeline/phase1b/consumer.cjs).

```sql
SELECT wreck_id, name, year_for_filter, richness_score, gallery_rid
FROM 'globalwrecks.parquet'
WHERE tier = 1 AND has_exact_coords AND mbes_supported
ORDER BY richness_score DESC, wreck_id LIMIT 50;

SELECT r.wreck_id, r.origin_km, r.destination_km, a.port_id, b.port_id
FROM 'routes.parquet' r
JOIN 'ports.parquet' a ON a.port_id = r.origin_id
JOIN 'ports.parquet' b ON b.port_id = r.destination_id
WHERE r.record_kind = 'wreck_site' AND r.has_exact_coords;
```

Para un futuro alojamiento estático reservar un prefijo inmutable por versión en R2 y usar Pages solo como consumidor. Limitar CORS a orígenes autorizados con GET, HEAD y Range. Comprobar respuesta 206 y Content-Range, tamaño y ETag estables. Servir PMTiles, GeoTIFF, DuckDB y Parquet byte a byte, sin recompresión HTTP. Publicar únicamente objetos aprobados para el destino y sus créditos. Ver [almacenamiento de PMTiles](https://docs.protomaps.com/pmtiles/cloud-storage). No se ha desplegado esta entrega.

## Inventario del corte

| Ruta | Bytes | Filas Parquet |
|---|---:|---:|
| `abyss/column.json` | 827.769 | — |
| `abyss/column.parquet` | 149.654 | 6.896 |
| `abyss/models.json` | 9.386 | — |
| `abyss/models.parquet` | 7.439 | 26 |
| `abyss/ships.json` | 8.652 | — |
| `analysis/core/observed_reference_r4.parquet` | 33.520.230 | 211.667 |
| `analysis/core/ocean_r2.parquet` | 236.937 | 4.684 |
| `analysis/core/ocean_r3.parquet` | 1.264.922 | 31.123 |
| `analysis/core/ocean_r4.parquet` | 8.011.110 | 211.667 |
| `analysis/core/ocean_r5.parquet` | 14.104.665 | 352.222 |
| `analysis/ocean/MANIFEST.json` | 32.133 | — |
| `analysis/ocean/causes.parquet` | 437.640 | 120.979 |
| `analysis/ocean/hindcast_2015.parquet` | 8.283.470 | 212.058 |
| `analysis/ocean/hindcast_2020.parquet` | 8.294.514 | 212.058 |
| `analysis/ocean/lgcp_coefficients.parquet` | 17.224 | 316 |
| `analysis/ocean/ocean_era_models_h3_r4.parquet` | 55.569.014 | 211.667 |
| `analysis/ocean/ocean_h3_r2_lgcp.parquet` | 800.060 | 4.684 |
| `analysis/ocean/ocean_h3_r3_lgcp.parquet` | 4.945.425 | 31.123 |
| `analysis/ocean/ocean_h3_r4_lgcp.parquet` | 42.040.132 | 211.667 |
| `analysis/ocean/ocean_h3_r5_coastal_lgcp.parquet` | 62.800.226 | 352.222 |
| `analysis/ocean/populations.json` | 22.948 | — |
| `analysis/ocean/scenarios.json` | 6.770 | — |
| `analysis/ocean/site_era_models_h3_r2.parquet` | 770.160 | 4.684 |
| `analysis/ocean/temporal.json` | 35.330 | — |
| `analysis/ocean/validation_summary.json` | 97.591 | — |
| `context_by_sa/ports.geo.parquet` | 32.617 | 479 |
| `context_by_sa/routes.geo.parquet` | 1.478.348 | 2.652 |
| `core/clusters.parquet` | 1.541.872 | 37.560 |
| `core/coverage.parquet` | 30.787 | 273 |
| `core/credits.json` | 34.812 | — |
| `core/gallery.json` | 15.785.479 | — |
| `core/gallery.parquet` | 2.477.070 | 10.765 |
| `core/globalwrecks.duckdb` | 162.017.280 | — |
| `core/globalwrecks.geo.parquet` | 16.739.706 | 122.324 |
| `core/globalwrecks.parquet` | 17.776.242 | 145.464 |
| `core/media.parquet` | 49.693 | 825 |
| `core/observations.parquet` | 19.970.384 | 159.839 |
| `core/ports.json` | 2.561.823 | — |
| `core/ports.parquet` | 443.430 | 13.765 |
| `core/routes.json` | 2.831.798 | — |
| `core/routes.parquet` | 272.983 | 5.830 |
| `core/summary.json` | 688 | — |
| `core/wrecks.pmtiles` | 28.443.384 | — |
| `satellites/alaska_events.parquet` | 80.792 | 6.368 |
| `satellites/documents_by3.parquet` | 6.671 | 1 |
| `satellites/documents_by4.parquet` | 69.227 | 643 |
| `satellites/documents_cc0.parquet` | 6.991 | 2 |
| `satellites/documents_ogl_ca.parquet` | 8.264 | 7 |
| `satellites/documents_pd_us.parquet` | 30.693 | 239 |
| `unified/clusters.parquet` | 1.598.714 | 38.824 |
| `unified/coverage.parquet` | 32.058 | 296 |
| `unified/credits.json` | 53.501 | — |
| `unified/gallery.json` | 17.182.059 | — |
| `unified/gallery.parquet` | 2.620.903 | 11.659 |
| `unified/globalwrecks.duckdb` | 340.799.488 | — |
| `unified/globalwrecks.geo.parquet` | 28.765.596 | 184.170 |
| `unified/globalwrecks.parquet` | 29.476.488 | 208.094 |
| `unified/media.parquet` | 126.116 | 1.993 |
| `unified/observations.parquet` | 35.774.977 | 243.293 |
| `unified/ports.json` | 2.561.823 | — |
| `unified/ports.parquet` | 443.430 | 13.765 |
| `unified/routes.json` | 4.881.963 | — |
| `unified/routes.parquet` | 425.736 | 9.886 |
| `unified/summary.json` | 758 | — |
| `unified/wrecks.pmtiles` | 37.654.891 | — |

| Serie | Ficheros | Bytes totales | Bytes por objeto |
|---|---:|---:|---:|
| .i16 | 11.659 | 625.846.826 | 10.658–665.858 |
| .json | 11.659 | 56.619.961 | 1.691–15.385 |
| .png | 11.659 | 357.724.395 | 236–465.225 |
| .tif | 11.659 | 765.854.840 | 1.063–802.934 |
| pesos espaciales | 33 | 28.864.235 | 448–2.015.803 |

Cada elemento individual de las series figura en el manifiesto con su ruta, tamaño y suma de comprobación. El propio manifiesto ocupa 6.377.396 bytes.
