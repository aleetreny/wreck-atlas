"""Generate the consumer contract from the exact, independently verified release."""

import json
from pathlib import Path
from collections import defaultdict

from pipeline.acquire import sha, atomic
from pipeline.phase1b.fields import METRICS
from pipeline.phase1b.catalogue import BUNDLES

TARGET = Path("docs/FRONTEND_DATA_CONTRACT.md")


def number(n):
    return f"{n:,}".replace(",", ".")


def render(directory):
    manifest = directory / "manifest.json"
    m = json.loads(manifest.read_bytes())
    r = json.loads((METRICS / "release.json").read_bytes())
    if (
        m["trial"]
        or sha(manifest) != r["manifest"]
        or sha(directory / "SHA256SUMS") != r["checksums"]
    ):
        raise ValueError("Unverified contract source")
    u, c, g = r["unified"], r["core"], r["gallery"]
    files = m["files"]
    grouped = defaultdict(list)
    lines = []
    for name, info in sorted(files.items()):
        if name.startswith("gallery/"):
            grouped[Path(name).suffix].append(info["bytes"])
            continue
        if "/weights/" in name:
            grouped["pesos espaciales"].append(info["bytes"])
            continue
        lines.append(
            f"| `{name}` | {number(info['bytes'])} | {number(info['rows']) if 'rows' in info else '—'} |"
        )
    inventory = "\n".join(lines)
    series = "\n".join(
        f"| {ext} | {number(len(sizes))} | {number(sum(sizes))} | {number(min(sizes))}–{number(max(sizes))} |"
        for ext, sizes in sorted(grouped.items())
    )
    bundles = "\n".join(
        "| `" + row[0] + "` | " + ", ".join(f"`{s}`" for s in row) + " |"
        for row in BUNDLES
        if len(row) > 1
    )
    return f"""# Contrato de datos · GlobalWrecks · fase 1B

Raíz local `data/processed/`. Esquema `{m["schema"]}`. Entrega estática de {number(r["objects"])} objetos y {number(r["bytes"])} bytes. SHA-256 de `manifest.json`\n`{r["manifest"]}`.

La lista `SHA256SUMS` ocupa {number((directory / "SHA256SUMS").stat().st_size)} bytes y tiene SHA-256 `{r["checksums"]}`. Incluye el manifiesto y cada objeto de datos. Desde la raíz del repositorio se comprueba con `(cd data/processed && shasum -a 256 -c SHA256SUMS)`.

El manifiesto enumera las rutas relativas, bytes y SHA-256 de los objetos de datos. Los dos índices raíz quedan fuera de ese inventario para evitar una dependencia circular. Cada Parquet incluye `rows`, `fields` con tipos Arrow y `statistics` con nulos y extremos numéricos disponibles por columna. Los valores ausentes son desconocidos. Los arrays y binarios anidados se describen con su tipo. Un cambio de hash obliga a invalidar los índices dependientes. Toda consulta debe usar una misma versión.

**Alcance**. Catálogo histórico de fuentes heterogéneas. No apto para navegación, búsqueda de restos o evaluación de peligros individuales. La entrega local no autoriza publicación. Están excluidas todas las propuestas del detector y todas las posiciones corregidas mediante relieve. No exponer directorios de trabajo, colas de revisión, pesos de visión ni historiales de inferencia.

## Elegir vista

| Vista | Observaciones | Entidades | Sitios | Con posición | Museo | Rutas | Viñetas |
|---|---:|---:|---:|---:|---:|---:|---:|
| `unified/` | {number(u["observations"])} | {number(u["entities"])} | {number(u["sites"])} | {number(u["geocoded"])} | {number(u["tiers"]["1"])} | {number(u["routes"])} | {number(u["vignettes"])} |
| `core/` | {number(c["observations"])} | {number(c["entities"])} | {number(c["sites"])} | {number(c["geocoded"])} | {number(c["tiers"]["1"])} | {number(c["routes"])} | {number(c["vignettes"])} |

- Unified permite explorar registros con obligaciones distintas. `license_status` expresa el estado más restrictivo del grupo según el orden `verified_open`, `enrichment_only`, `presumed_open_unlabeled`, `distinct_license_review`, `share_alike`, `nc_nd_restricted`. La presunción indica disponibilidad pública sin etiqueta comprobada. No acredita un permiso comercial. Consultar cada licencia original en `observations`.
- Core recalcula los valores con los miembros de licencia abierta verificada de cada grupo. Un grupo mixto puede tener una versión Core con menos campos o con otra ancla. Filtrar `core_strict_open` en Unified solo devuelve los grupos íntegramente estrictos. Conservar `source_url`, `license_raw`, `attribution` y `credits.json` con todas las variantes. El ámbito de derechos de cada activo externo es independiente.
- `analysis/` se calcula sobre Unified. El subdirectorio `analysis/core/` contiene los extractos espaciales ligeros de ese análisis. La base de datos de GlobalWrecks-Core excluye el análisis mixto. `context_by_sa/` conserva en archivos separados el contexto histórico de puertos y trayectos ShareAlike.

## Entidades, tiempo y rutas

`observations.parquet` tiene una fila por `rid` original y el identificador `wreck_id` del grupo. `globalwrecks.parquet` tiene una fila por grupo. `anchor` apunta a su único `rid` con `is_anchor` verdadero en la misma vista. `wreck_id` tiene estabilidad dentro del corte. Utilizar `rid` para conciliar dos cortes. `globalwrecks.geo.parquet` es la proyección de las filas geolocalizadas con geometría Point en EPSG:4326, orden longitud y latitud en grados. `h3_5` es texto hexadecimal. No convertir identificadores en números de JavaScript.

- `record_kind` separa `wreck_site`, `documentary`, `historical_event`, `unlocated` y `hulk`. Para contar sitios usar el primero. Para mapas de precisión exigir además `has_exact_coords`. El indicador expresa la categoría del registro original. `chart_polygon`, `polygon_centroid`, `approximate` y `named_location` son posiciones representativas. Una referencia documental de NMHR puede apuntar a una localidad compartida. `as_ingested_exact` registra el estado previo al control de polígonos.
- `year_for_filter` excluye discrepancias e incompatibilidad con intervalos. Años a. C. negativos, sin año cero. `year_sunk` conserva el año seleccionado y `reported_year_sunk` el de origen en observaciones. No fechar el naufragio con `discovery_year` ni con `source_year` de LINZ. `depth_m` y `length_m` se expresan en metros. Consultar `tonnage_type` y `engine_hp_unit` antes de comparar magnitudes.
- `lineage` es una cadena JSON de excepciones por grupo de atributos. Si falta una entrada, consultar el ancla. Para los demás campos el nombre de la clave coincide con el del atributo. `evidence` y `crosscheck` son cadenas JSON en observaciones. `model_fields` lista aportes del modelo. `quote` identifica un fragmento literal. `confidence` es autodeclarada. `concise_summary_en` es una síntesis automática sujeta a revisión. Tratar la prosa como texto sin formato.
- `routes` enlaza por `wreck_id` y por `origin_id` y `destination_id` con `ports.port_id`. Cada viaje tiene dos extremos diferentes de una misma observación. Las escalas son menciones de paso previstas, sin garantía de que el buque llegara a ellas. En observaciones, `route_review_reason` identifica los pares retirados por ambigüedad. Sus nombres se conservan para revisión sin otorgarles una ruta. Si diferentes miembros de una entidad sostienen pares de puertos distintos, `has_route_conflict=true` y se retiran los extremos de la entidad. Cada vista calcula los conflictos sólo con sus observaciones. `origin_km` y `destination_km` miden distancias elipsoidales al punto registrado. No representan derrotas navegadas. Unified contiene {number(u["exact_routes"])} rutas con sitio exacto y {number(u["routes_by_kind"].get("documentary", 0))} documentales. Filtrar por clase y precisión. Los puertos históricos pueden representar núcleos urbanos o complejos portuarios. Las puntuaciones de los métodos son heurísticas.
- `coverage` da denominadores y completitud por región, siglo, clase, nivel y fuente del ancla. No sumar dimensiones. `summary.json` ofrece totales por vista. Las dos vistas y sus conjuntos de rutas y viñetas se solapan.

| Clave en lineage | Atributos de una misma observación |
|---|---|
{bundles}

## Niveles e índices de mapa

`richness_score` suma hasta 100 puntos por nombre (12), año (9) o intervalo acotado (4), texto (hasta 16), causa (5), tipo (4), ruta (13), multihaz con soporte (10), foto (4), modelo (5), atributos técnicos e históricos (2 por campo, hasta 20) y varias fuentes (2). Mide documentación. Los campos `has_narrative` (80 caracteres), `has_mbes_vignette`, `mbes_supported`, `has_bathymetry`, `has_photo`, `has_3d_model`, `has_complete_route`, `has_exact_coords`, `core_strict_open` e `is_flagship_complete` permiten filtros independientes.

El nivel 1 exige siempre un sitio con nombre y posición. Además debe cumplir al menos una de estas condiciones. Se admite un relato de 180 caracteres con fecha o periodo y 38 puntos, multihaz con soporte y fecha o contenido adicional, ruta completa con fecha o relato, un mínimo de 55 puntos o una ficha completa. Las fichas completas reúnen nombre, año, ruta, eslora, bandera, causa y víctimas. El nivel 2 cubre registros documentados y el 3 los básicos. El 0 aísla los hulks.

`wrecks.pmtiles` contiene MVT en Web Mercator, extensión 4096 y zoom 0–12. Las filas fuera de ±85,051129° o sin geometría permanecen en Parquet. Los niveles 0–5 muestran la capa `clusters` con resoluciones H3 1, 1, 2, 3, 4, 5. En 4–12 se suma `cemeteries`. Las dos capas contienen `h3` y `n`. `clusters.parquet` cuenta solo sitios exactos, informa de posiciones distintas y aplica el umbral editorial de diez posiciones distintas en r5. En 6–12 las capas `tier1`, `tier2` y `tier3` contienen `wreck_id` y `kind`. No sumar distintas escalas.

## Batimetría, columna y medios

`gallery.parquet` y `gallery.json` indexan un recorte por observación. `primary` marca el preferido por entidad y `gallery_rid` lo referencia. Resolver `cog`, `png`, `profile` y `mesh` bajo la raíz compartida `gallery/`. Unified contiene {number(g["assets"])} juegos, {number(g["distinct_cogs"])} COG distintos y {number(g["distinct_entities"])} entidades. La modalidad multihaz reúne {number(u["multibeam"])} recortes para {number(g["distinct_multibeam"])} entidades. En {number(g["supported_multibeam_entities"])} entidades se midió al menos la mitad de los píxeles de un recorte multihaz. En {number(g["supported_exact_multibeam_entities"])} se cumple también la condición de posición exacta en la observación de origen. El centro de la viñeta se asocia a `rid` y puede diferir del ancla de la entidad. `source_kind` separa las modalidades y `partial_coverage` indica menos del 50 %. Un centro de catálogo con relieve medido no confirma un casco visible.

| Modalidad de la superficie | Recortes |
|---|---:|
{chr(10).join(f"| `{sensor}` | {number(count)} |" for sensor, count in sorted(g["sensors"].items()))}

En los análisis exclusivos de multihaz, exigir `source_kind = 'multibeam'` y `partial_coverage = false`. Los dos productos mixtos y el LiDAR quedan aparte. Para contar sitios, agrupar por `wreck_id` después de filtrar por soporte. Si se quiere además un centro preciso, filtrar por `has_exact_coords` en la fila de la galería antes de agrupar.

Cada COG conserva las elevaciones float32 en metros, NoData NaN, un CRS proyectado y el espaciado del recorte. En {number(g["bag_crs_reencoded"])} recortes BAG que declaraban una transformación explícita a WGS84, el perfil JSON guarda `source_grid.wkt` y los seis coeficientes de `source_grid.affine` de la entrada. Con esos coeficientes en orden a, b, c, d, e, f, la esquina de columna i y fila j es (a·i + b·j + c, d·i + e·j + f). Para centros añadir 0,5 a ambos índices. El COG utiliza su propia georreferencia EPSG. Se ajustó únicamente el origen de {number(g["bag_grid_adjustments"])} ventanas para conservar la posición geodésica al convertir el CRS. La verificación de todos sus centros de píxel y esquinas exige menos de 1 mm de diferencia en WGS84. No aplicar una segunda corrección al representar el COG. Esta tolerancia de conversión no determina la exactitud del levantamiento ni la posición del casco.

Consultar `datum`, `reprojected` y `credit` por activo. El datum puede ser desconocido y los lagos pueden tener cotas positivas. El PNG de relieve es RGBA con transparencia en lagunas. El JSON de perfil contiene `west_east` y `north_south`, paso `step_m`, `elevation_m` y `relative_m`, con valores ausentes nulos. Para `mesh` leer `rows × cols` enteros de 16 bits con signo, little endian, desde la esquina noroeste, por filas. Descartar −32768 antes de calcular `offset_m + scale_m × código`. Tomar dimensiones y escala de `profile.mesh`. Usar `dx_m` y `dy_m` para espaciar centros. No interpolar lagunas como cero.

`abyss/column` contiene 6.896 filas desde 0 hasta 6.895 m, con zonas de luz y profundidad. Presión absoluta idealizada en Pa igual a 101325 + 1025 × 9,80665 × profundidad. `ships.json` conserva referencias y perfiles ilustrativos. `abyss/models` contiene enlaces CC BY 4.0 con autor, editor y método. En `media`, `verified` indica disponibilidad comprobada del enlace. `asset_terms_known` informa de metadatos de licencia. Para NOAA, unir `media.asset_id` con `models.id`. `association` distingue enlace de origen, inserción oficial y título idéntico dentro de la colección geográfica de NOAA. En Unified, de {number(u["model_links"]["associations"])} asociaciones verificadas a modelos, {number(u["model_links"]["with_terms"])} cuentan con información de licencia. Son {number(u["model_links"]["cc_by_4_urls"])} URL distintas con CC BY 4.0. Las demás requieren comprobación individual antes de reutilizar contenido. Ningún archivo multimedia de terceros se redistribuye. `satellites/` conserva documentos por licencia y referencias de Alaska.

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
{inventory}

| Serie | Ficheros | Bytes totales | Bytes por objeto |
|---|---:|---:|---:|
{series}

Cada elemento individual de las series figura en el manifiesto con su ruta, tamaño y suma de comprobación. El propio manifiesto ocupa {number(manifest.stat().st_size)} bytes.
"""


if __name__ == "__main__":
    atomic(TARGET, render(Path("data/processed")).encode())
