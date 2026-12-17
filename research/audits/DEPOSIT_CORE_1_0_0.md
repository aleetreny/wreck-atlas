# GlobalWrecks Core 1.0.0 · Control de depósito

**Publicado el 17 de diciembre de 2026** con autorización expresa del autor. El [DOI de versión](https://doi.org/10.5281/zenodo.25254271) identifica el corte del 15 de diciembre de 2026, fecha de la ficha bibliográfica. [DOI de la serie](https://doi.org/10.5281/zenodo.25254270). La compilación original lleva CC BY 4.0 y conserva los créditos y términos de cada origen. La revisión humana de los modelos sigue pendiente. No se modificó la entrega 1B.

## Alcance

La [receta](../../pipeline/deposit/README.md) lee el catálogo Core con huella de manifiesto 1B comprobada y dos inventarios oficiales para el contraste de selección. No reutiliza el subdirectorio espacial de análisis mixto. Cada una de las 159.839 fichas tiene atribución, referencia de derechos y URL de fuente. Los grupos heredan decisiones de asociación de la agrupación general, pero solo se aportan atributos de miembros con licencia abierta verificada.

Se publica una malla agregada de cobertura H3 r2 sin relación de sitio a celda. El mínimo de diez posiciones distintas conserva 73.611 de los 76.121 sitios clasificados como exactos. Se excluyen 2.510 del mapa agregado. Los índices conservan identificadores públicos que permiten volver al registro de origen. La omisión de coordenadas no garantiza anonimato ante un cruce con el inventario original.

Las 4.527 asociaciones de relieve corresponden a 1.865 BAG, 1.765 INFOMAR, 881 BlueTopo y 16 NCEI. Hay 4.394 pares distintos de cortes con 1.323.086 filas de muestreo, incluidos huecos. Las alturas se centran sobre la mediana de cada eje. No se incluyen rasters georreferenciados, texto de archivo, imágenes de terceros ni resultados de prospección.

## Comprobaciones

- Dos construcciones con los mismos cinco ficheros byte a byte. Extracción en un directorio vacío. Integridad de las tres descargas mediante CRC y SHA-256.
- Correspondencia bidireccional CSV y Parquet con multiplicidad en las seis tablas. Integridad de claves, anclas, puertos, créditos y donantes. Cinco ejemplos de DuckDB ejecutados. Diccionario cotejado y doce comparaciones replicadas con Python estándar.
- Geometrías GeoJSON y GeoParquet equivalentes en 595 celdas. Control de antimeridiano, orden de muestras, valores ausentes y correspondencia de claves. Siete pruebas unitarias superadas.
- Exclusión elipsoidal de observaciones sin incidencias. Escaneo local del material extraído, los cinco entregables, la selección editorial y Git sin coincidencias restringidas. Inventario de archivos y pruebas archivados en la carpeta local del depósito.
- Carga con la herramienta local de Zenodo. Tras errores HTTP 500 transitorios se comprobó el contenido existente antes de continuar. Los cinco objetos se verificaron por tamaño, MD5 del servicio y lectura remota con SHA-256. El estado observado fue `unsubmitted`, `submitted=false`, `doi=null`. Se conserva el recibo privado fuera de Git.
- El 17 de diciembre se repitió la descarga de verificación de los cinco archivos. Sus SHA-256 coincidieron con los de la tabla. Se verificaron los 37 archivos del CSV y las siete pruebas del módulo. La publicación se hizo sobre el borrador revisado. Zenodo devolvió `done` y `submitted=true`. El DOI de versión resolvió al [registro público](https://zenodo.org/records/25254271) con cinco ficheros en acceso abierto.

## Huellas de los 26.935.308 bytes

| Archivo | Bytes | SHA-256 |
|---|---:|---|
| `GlobalWrecks-CSV-1.0.0.zip` | 9336303 | `b5714dea83cc7adfa52e3b5d831752bdc038534e0cfadc888feece9c38ae15d8` |
| `GlobalWrecks-Parquet-1.0.0.zip` | 8117805 | `d62c1f3d04446e0a78e6352e6fd028312487db0ecd88c0bc8c34d23e71aa5454` |
| `GlobalWrecks-Relief-1.0.0.zip` | 9477775 | `3cd1876965a4bd16ae2e3cf5377ed4f3ee5c5d0d6124fbf8c484565a5558938f` |
| `SHA256SUMS.txt` | 366 | `9baab372d56657ce7b4e4f6adfe4d1d44ed78a2ba273e3e3a2be93c932efdb82` |
| `START_HERE.md` | 3059 | `4c19348380c49287e19219283da2c8c2f902294db82ee69532384a24a3dee217` |

La [selección editorial](../../docs/SALIDAS_Y_EXPLORACION.md) y las 164 filas de sensibilidad adicional se mantienen aparte. Para reproducirlas, ejecutar `python -m pipeline.editorial_cases` tras crear el corte local 1.0.0. No se depositaron.
