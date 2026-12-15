# Mallas británicas de Anglian Coastal Monitoring · PM_1531

15 de diciembre de 2026 · CPU local · 0 USD · 1,08 GiB de datos y resultados.

**La campaña CHP sigue pendiente.** Se verificó una alternativa británica oficial de la Environment Agency (EA) en la costa inglesa del mar del Norte. Los dos mosaicos proceden del mismo proyecto PM_1531 de 2014. En la prueba externa que se documenta abajo se reservaron juntos. El muestreo favoreció las zonas con registros públicos en el índice de cobertura. El cruce de cobertura por sí solo no demuestra visibilidad de cascos.

## Procedencia y derechos

El [informe de Anglian Coastal Monitoring 2014/15, apartado 4](https://www.coastalmonitoring.org/anglian/analysis_programme/Anglian%20Coastal%20Monitoring%202014-15%20programme%20report%20RP045A2015.pdf#page=16) identifica PM_1531, las zonas Gorleston–Kessingland y Minsmere–Aldeburgh, la embarcación Sentry III de EA, un multihaz RESON SeaBat 7101 y la entrega en mallas de 0,5 m. La copia de consulta `data/raw/uk_survey/RP045A2015.pdf` tiene SHA-256 `a201e8b6426ca7128fedb6deb0189ef57d9879f5164ad0c7ca056f939bf98356`.

La [ficha de Defra](https://environment.data.gov.uk/dataset/5fa53736-11f5-417b-b160-9ac98bd012f5) enlaza la [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). La [ficha nacional](https://www.data.gov.uk/dataset/52b3a813-69c6-4b6f-8684-fd0bdc4aa71b/multibeam-bathymetry) corrobora procedencia, licencia, datum y proyección. La atribución de las mallas es **© Environment Agency copyright and/or database right 2019. All rights reserved.** Los TIFF son mosaicos locales derivados de los ASCII de EA. El cruce con el catálogo requiere conservar además los créditos de sus respectivas fuentes.

* [Índice multihaz de EA](https://environment.data.gov.uk/KB6uNVj5ZcJr7jUP/ArcGIS/rest/services/Bathymetry_Catalogues/FeatureServer/0). Se verificaron 4.213 filas, de ellas 109 para PM_1531, con 84 nombres de ASCII distintos. Se contrastaron el proyecto, el tipo de sensor y el paso con las cabeceras y la geometría por nombre de cuadrícula.
* [Descarga pública de Defra](https://environment.data.gov.uk/DefraDataDownload/?Mode=survey). Ejemplos de ZIP originales del [norte, TM5590](https://environment.data.gov.uk/tiles/collections/survey/bathymetry_coastal_multibeam/2014/0.5/TM5590) y [sur, TM4560](https://environment.data.gov.uk/tiles/collections/survey/bathymetry_coastal_multibeam/2014/0.5/TM4560). El [inventario congelado](../../pipeline/uk_survey/snapshot.json) incluye URL y SHA-256 de cada ASCII aceptado. El [manifiesto local](../../data/interim/uk_survey/manifest.json) incluye las 34 descargas de 13 URL contando reintentos, las posiciones de los miembros dentro de los ZIP y sus hashes.

## Cobertura comprobada

Los GeoTIFF tienen una banda de elevación en metros sobre Ordnance Datum Newlyn, `float32`, norte arriba, paso **0,5 × 0,5 m**, sin remuestreo, `NoData=-9999`. El CRS horizontal **EPSG:27700** se asignó a partir de los metadatos oficiales. El ASCII carece de CRS incrustado. Las áreas corresponden al plano de esa proyección.

| Mosaico | Celdas válidas | km² válidos | Registros en envolvente, todas las fuentes | Centro válido | Ventana 100 × 100 m completa |
|---|---:|---:|---:|---:|---:|
| [Norte](../../data/interim/uk_survey/ea_PM_1531_north.tif) | 60.819.054 | 15,2048 | 71 | 20 | 6 |
| [Sur](../../data/interim/uk_survey/ea_PM_1531_south.tif) | 33.350.341 | 8,3376 | 7 | 2 | 0 |
| Total | 94.169.395 | 23,5423 | 78 | 22 | 6 |

De los 78 registros de la envolvente, 77 son de UKHO y uno de HERITAGE, este último en un hueco del sur. El proceso principal limita el cruce a las cuatro fuentes admitidas en la oleada 3. La comprobación independiente recorrió las 78.425 filas de [public_points.parquet](../../data/interim/public_points.parquet) y confirmó los mismos **22 registros UKHO** con elevación central negativa. Solo uno tiene eslora informada ≥25 m. Las 22 ventanas tienen al menos 84 % de cobertura. El [cruce local](../../data/interim/uk_survey/public_overlap.json) contiene claves públicas y cobertura, sin posiciones inferidas. Una clave de fuente no garantiza un casco distinto.

La operación WGS84 → British National Grid emplea [OSTN15 de Ordnance Survey distribuida por PROJ](https://cdn.proj.org/uk_os_OSTN15_NTv2_OSGBtoETRS.tif), [licencia BSD de dos cláusulas](https://cdn.proj.org/uk_os_README.txt). PROJ indica una precisión nominal de 1 m para la operación con WGS84, superior en magnitud a una celda. No se ajustaron posiciones. La prueba independiente leyó directamente los tokens ASCII en cada punto y coincidió con todos los valores y huecos del TIFF.

## Integridad y reproducción

Los ZIP de Defra pueden cambiar entre solicitudes a la misma URL. Algunos miembros pasan CRC pero contienen filas incompletas o repetidas. Solo se aceptaron 77 de los 84 nombres con exactamente 2.000 filas de 2.000 valores, cabecera y emplazamiento coherentes y valores dentro del rango de control costero. Los siete excluidos figuran en `missing` del manifiesto. No se reconstruyeron filas dañadas ni se interpolaron huecos. En los solapes se conserva la medición válida con fecha de fin más reciente del nombre de archivo. Así se evitó contar dos veces 1.327.495 aportaciones de celda. No se certifica la continuidad de las zonas.

| Fichero | SHA-256 |
|---|---|
| `ea_PM_1531_north.tif` | `b919b4ee0dcaf7b5908d7746cf65f61b89443f2a52d81ae48d9564c88bea7927` |
| `ea_PM_1531_south.tif` | `df4c3cba5fb3f80ca64e7d49ef24df80bab148d82a24b486734099a584840d61` |
| `public_points.parquet` | `e432af7cca5d9dcd52776dd0fc4254be7ae87c365c7ac1d2b0c9c15d1454a191` |
| `public_overlap.json` | `4d5e9a58fc3d5cfd852bd4edf6c5267e6e8d08aa79c146f42b56b0105859a1e6` |
| `manifest.json` local | `418c6e44da8c0bc4fdacaa090a10935ce45306eb63907fa9017e48eff6cb97ab` |

Se reprodujeron los hashes de ambos GeoTIFF y del cruce en dos ejecuciones con Python 3.12.14, Rasterio 1.5.2, GDAL 3.12.2, PyProj 3.8.0 y PyArrow 26.0.1. Desde la raíz, con los ZIP guardados en `data/raw/uk_survey/`, se puede verificar sin red con la segunda orden de Python.

```sh
export PYTHONPATH="$PWD/_local/deps:$PWD" PROJ_NETWORK=OFF GDAL_NUM_THREADS=1
p=../exploracion/.venv/bin/python
"$p" -B pipeline/uk_survey/survey.py
"$p" -B pipeline/uk_survey/check.py
```

En una carpeta de datos nueva, `survey.py --download` intenta obtener las copias que coincidan con los hashes fijados. Puede fallar por cambios en la distribución, daños en la respuesta o cambios de versión. Conservar las copias locales para reproducción exacta. No se ha validado una reposición completa desde cero.

## Límite de la búsqueda CHP

La [MCA](https://www.gov.uk/guidance/share-hydrographic-data-with-maritime-and-coastguard-agency-mca) documenta la OGL del programa y remite a UKHO. El enlace legado del atlas KMZ no resolvió por DNS y su descripción corresponde a una visualización. La [ruta oficial UKHO](https://www.admiralty.co.uk/access-data/seabed-mapping) apunta al servicio cuya descarga con inicio de sesión consta en la [auditoría anterior](AUDIT_WAVE_3.md). No se intentó acceder a una cuenta. Las búsquedas adicionales en catálogos nacionales, MEDIN, CEFAS, BODC, Escocia, repositorios científicos y Marine Data Exchange no permitieron verificar una copia anónima de una malla británica CHP de 0,5–2 m. [BGS](https://metadata.bgs.ac.uk/geonetwork/srv/api/records/c35db9dd-2a07-6c2d-e044-0003ba9b0d98) ofrece retrodispersión. Que UKHO catalogue sondeos de la misma zona o fecha no demuestra identidad de levantamiento ni de fichero. PM_1531 se mantiene como **EA / Anglian Coastal Monitoring**. La primera fase se limitó al cruce de cobertura.

## Complemento del 15 de diciembre · prueba externa EA PM_1531

**Con un presupuesto de 100 falsos positivos por 1.000 km², ninguno de los seis métodos recuperó un registro en la evaluación principal.** La superficie evaluable admite dos falsos positivos a ese presupuesto. Incluso reteniendo los 342 máximos del prefiltro, solo 5 de los 22 registros tienen una asociación a 75 m (22,7 %). El resto de los máximos da 337 falsas alarmas aparentes, equivalentes a 15.778 por 1.000 km². Una ausencia de asociación puede deberse a un catálogo incompleto. Una coincidencia espacial tampoco confirma un casco.

### Separación y escala

[Evaluación](../../pipeline/uk_survey/external.py) de la campaña inglesa completa disponible como una única reserva externa, adicional al [LOBO original](AUDIT_WAVE_3.md). Se conservaron fuera de entrenamiento, preentrenamiento y ajuste ambos mosaicos. No se incorporan al promedio LOBO. Reino Unido es el país del sondeo, con código GB. UKHO es la fuente de referencia y EA es el productor del multihaz. La nacionalidad del buque no interviene.

* Se comprobaron hashes de los pesos locales y procedencia de los pliegues. Las cinco regiones supervisadas corresponden a EE. UU. e Irlanda. Los dos codificadores con preentrenamiento ven también fondo australiano de Fremantle y Sídney. Los pesos de la ampliación con prefijo `australia_` son los que dejaron Australia fuera del ajuste supervisado. Se comprobaron los identificadores UKHO frente a las referencias de entrenamiento y las envolventes de teselas frente al rectángulo de exclusión 0–4° E, 50–55° N, sin intersecciones. Compartir proveedor de catálogo con el entrenamiento limita la independencia de las etiquetas. No se reajustaron modelos, posiciones ni radios con los resultados británicos.
* Se promediaron bloques alineados de 8 × 8 celdas para obtener los 4 m del entrenamiento. Se excluyeron huecos y 77 celdas con elevación no negativa sobre ODN. En la prueba principal basta una medición admisible por bloque, como en el promedio de los TIFF del benchmark. La verificación independiente con GDAL obtuvo idéntica máscara y diferencia máxima inferior a 0,000001 m. Se usaron 12 canales `float32`, con incertidumbre y retrodispersión ausentes y sus indicadores a cero.
* El barrido comprende toda la malla, con 160 m de margen sin datos al exterior. Requiere vecindad 3 × 3 completa y cobertura ≥80 % en 24 × 24 celdas (96 × 96 m). Se buscaron máximos de relieve local ≥0,6 m en vecindad 21 × 21, sin consultar las etiquetas. Se corrigió el área por el factor de escala superficial en el centro de cada mosaico. Se evalúa fondo continuo dentro de una cobertura fragmentada. La mayor componente conexa por cuatro vecinos mide 4,032 km² proyectados en el norte y 2,799 en el sur.
* Los 22 centros oficiales entran en la máscara y sobreviven a la agrupación a 75 m. El norte aporta 20 en 13,7339 km² y el sur 2 en 7,6249 km². Se ordenaron las puntuaciones conjuntamente y se asignó cada máximo a lo sumo a una referencia y viceversa, con radio de 75 m. El control independiente por distancias directas verificó las cuentas y el siguiente umbral para cada presupuesto, manteniendo los empates juntos.

### FROC sobre 21,3588 km²

Cada celda muestra referencias recuperadas **de 22**. Las cabeceras indican el presupuesto máximo de FP por 1.000 km². En los cuatro cortes entran respectivamente 2, 5, 10 y 21 FP. Son puntos descriptivos obtenidos con las etiquetas de prueba. Las [curvas completas, umbrales, hashes y versiones](../../pipeline/uk_survey/external_metrics.json) incluyen el desglose de cobertura y una segunda máscara.

| Método congelado o referencia | 100 | 250 | 500 | 1.000 |
|---|---:|---:|---:|---:|
| Relieve local, LRM | 0 | 1 | 1 | 2 |
| Relieve radial del piloto | 0 | 1 | 2 | 2 |
| CNN con reconstrucción enmascarada del piloto | 0 | 1 | 1 | 1 |
| Transferencia SeafloorSSL y clasificador radial | 0 | 1 | 2 | 3 |
| Relieve radial ampliado | 0 | 1 | 2 | 3 |
| Contexto ampliado, combinación de dos clasificadores | 0 | 2 | 3 | 5 |

Con 35 o 150 m de tolerancia tampoco hubo coincidencias en el corte de 100 FP de la prueba principal. Al exigir **52 de 64** mediciones válidas por bloque quedaron 21,0089 km², 20 referencias y 333 máximos. Con esa máscara el contexto ampliado y el radial del piloto alcanzaron 1/20 a 100 FP por 1.000 km², con dos FP y tres revisiones. Si se limita de antemano el **total de revisiones** a 100 por 1.000 km², solo caben dos. En ambas máscaras todos los métodos obtuvieron cero aciertos bajo ese límite. El tamaño de muestra, la selección por cobertura de catálogo, el único registro con eslora informada ≥25 m y la sensibilidad al tratamiento de huecos impiden inferir superioridad o extrapolar estas tasas a todo el mar del Norte.

### Galería y reproducción

El [generador de viñetas](../../pipeline/uk_survey/previews.py) solo consulta los centros originales de las 22 claves UKHO verificadas con OSTN15. No lee propuestas ni puntuaciones. Las 22 viñetas a 0,5 m ocupan 20.819.873 bytes en 66 archivos. Cada COG de 577 × 577 celdas conserva elevación en m ODN y huecos NaN. El PNG tiene transparencia en los huecos y los perfiles JSON oeste–este y norte–sur tienen paso de 0,5 m y huecos nulos. El valor relativo se mide frente a la media local de 110 m. Las coberturas van de 58,49 % a 99,97 %. Las viñetas muestran contexto cartográfico sin atribuir orientación, morfología o visibilidad a un pecio.

Para cada entrada `product=EA`, la URL corresponde a la ficha de Defra y `raster_sha256` al mosaico derivado que identifica `survey`. Mostrar ambos créditos íntegros. **© Environment Agency copyright and/or database right 2019. All rights reserved.** Anglian Coastal Monitoring, PM_1531 (2014), derivado bajo Open Government Licence v3.0. **Contains public sector information, licensed under the Open Government Licence v3.0, from the UK Hydrographic Office.**

El [índice combinado](../../data/processed/gallery/index.json) tiene 2.052 entradas. Al retirar solo EA se recupera el SHA-256 anterior `18cd09778d9d47a1c18c5c6eb2bef27064404cbf1e391d858bfe8d320da31c12`. Se verificaron los hashes de todos los archivos, las claves únicas y el contenido de los nuevos COG, PNG y perfiles. El SHA-256 combinado es `3e269cfe6a7c757c96498ffecaa4a4513c72784ce86f243d0b189827d4e49ebd`. El [recibo local](../../data/interim/uk_survey/gallery.json) registra ambos hashes.

Ejecutar **después** de generar y verificar la galería base de la oleada 3. Su generador reconstruye el índice y elimina archivos ajenos a su selección. Su verificador original solo reconoce los productos de aquella versión. Para el conjunto ampliado usar la última orden de abajo. Se necesitan los pesos locales de confianza de la oleada 3 y de la transferencia, las cachés de particiones, los dos mosaicos comprobados y la instantánea pública original. CPU local, sin red ni gasto de cómputo remoto.

```sh
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps"
export PROJ_NETWORK=OFF GDAL_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
p=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$p" -B pipeline/uk_survey/check.py
"$p" -B -m pipeline.uk_survey.external
"$p" -B -m pipeline.uk_survey.previews
"$p" -B -m pipeline.uk_survey.external --verify
"$p" -B -m pipeline.uk_survey.previews --verify
```

La repetición con `--verify` contrasta las matrices privadas, puntuaciones y métricas agregadas y reconstruye las viñetas en memoria. El SHA-256 de `external_metrics.json` es `e8bfd26a7734b3f1941c2311dcf5fded8c58b8d9d15f745189a5efd618f3310c`. Toda posición derivada y toda puntuación individual permanece en `data/restricted/uk_survey/`, excluida de Git y del paquete público.
