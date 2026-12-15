# Oleada 2 · Exposición al viento de ERA5

## Qué mide

El periodo va del 1 de enero de 1981 a las 00 UTC al 31 de diciembre de 2010 a las 18 UTC. Se usan las cuatro horas sinópticas de todos los días, incluidos siete días bisiestos. Son 43.828 instantes por nodo. Es una climatología retrospectiva anterior al corte de 2015. No representa las condiciones meteorológicas del día de un siniestro ni demuestra que el producto de reanálisis estuviera disponible en tiempo real.

La fuente es [ERA5 de ECMWF y Copernicus](https://doi.org/10.24381/cds.adbb2d47), distribuida por [Google Research en ARCO-ERA5](https://github.com/google-research/arco-era5). Se descarga la variable escalar `10m_wind_speed` de la [malla global de 1,5°](https://storage.googleapis.com/gcp-public-data-arco-era5/ar/1959-2022-6h-240x121_equiangular_with_poles_conservative.zarr/.zmetadata) con dos conexiones HTTPS anónimas. El campo cubre 240 longitudes y 121 latitudes, incluidos ambos polos, tierra y mar. No intervienen WW3, los catálogos ni las respuestas del modelo. La independencia se refiere al cálculo. El viento y el oleaje pueden estar físicamente correlacionados.

| Columna | Definición |
|---|---|
| `h3_index` | Única clave, mismo tipo y orden que la malla de entrada |
| `era5_wind10_p99_ms` | Percentil 99 de la rapidez del viento a 10 m, en m/s |
| `era5_wind10_ge17p2_frac` | Fracción de instantes con rapidez de al menos 17,2 m/s, de 0 a 1 |

Los dos campos numéricos son `float32`. Se calcula cada estadístico en el nodo de ERA5 y se interpola bilinealmente al centro H3 con longitud periódica. Se lee exclusivamente la columna `h3_index` de cada entrada y se obtiene la posición con H3. El valor de cada hexágono representa su centro. Interpolar percentiles difiere de obtener el percentil de una serie interpolada. La resolución meteorológica sigue siendo 1,5°, incluso en r5. Las costas mezclan contribuciones de tierra y mar. Las islas pequeñas y los canales pueden quedar sin resolver.

El umbral sigue la [referencia de fuerza 8 de Beaufort](https://www.ncei.noaa.gov/sites/default/files/2025-08/Advances%20in%20the%20Application%20of%20Marine%20Climatology%20-%20ICOADS.pdf#page=24). La fracción cuantifica excedencias en los instantes de análisis. No cuenta tormentas independientes, rachas, horas continuas ni alturas de ola. La frecuencia de seis horas y la agregación espacial pueden suavizar los extremos de corta duración. Un cero de frecuencia significa que no se alcanzó el umbral en los nodos contribuyentes. Se detiene el proceso ante cualquier dato ausente o valor no físico.

## Resultados verificados el 15 de diciembre de 2026

Los 5.479 bloques de viento contienen los 1.272.765.120 valores necesarios. Los seis tests pasaron en dos ejecuciones con los mismos SHA-256 para ambos Parquet. La caché, los resultados y las dependencias ocuparon en conjunto unos 3,74 GiB. Los cuatro comandos se ejecutaron en CPU local. No hubo peticiones autenticadas.

| Salida en `data/interim/era5/` | Claves únicas | Ausentes | Rango p99 (m/s) | Rango de fracción | Fracciones cero |
|---|---:|---:|---:|---:|---:|
| `r4.parquet` | 211.667 | 0 | 1,490–26,455 | 0–0,110184 | 56.032 |
| `r5.parquet` | 352.378 | 0 | 1,490–26,611 | 0–0,111918 | 88.451 |

Se conserva la totalidad de las claves de ambas entradas, sin duplicados ni imputaciones. No se necesita máscara de ausencia. La diferencia absoluta máxima respecto a la reconstrucción a partir del viento de 0,25° fue 0,000529 m/s al inicio y 0,000265 m/s al final, sobre 29.040 nodos en cada fecha.

### Sensibilidad

Cada fila resume diferencias absolutas entre dos cálculos, con el mismo peso por celda. Las mitades son 1981–1995 y 1996–2010. El contraste espacial compara interpolación bilineal y nodo más cercano. La frecuencia se expresa aquí en puntos porcentuales.

| Malla | Contraste | Mediana del cambio en p99 (m/s) | P95 del cambio en p99 (m/s) | P95 del cambio de frecuencia (pp) |
|---|---|---:|---:|---:|
| r4 | Mitades | 0,187 | 0,524 | 0,397 |
| r4 | Nodo más cercano | 0,077 | 0,928 | 0,208 |
| r5 | Mitades | 0,177 | 0,537 | 0,253 |
| r5 | Nodo más cercano | 0,202 | 1,990 | 0,270 |

El mayor cambio en p99 al sustituir la interpolación por el nodo más cercano llegó a 11,36 m/s en r5. Como diagnóstico se interpoló también la [fracción terrestre de ERA5](https://confluence.ecmwf.int/pages/viewpage.action?pageId=488287070) con los mismos pesos. Alcanzó al menos el 50 % en 5.247 celdas r4 (2,48 %) y 19.808 r5 (5,62 %). En el mínimo del p99 fue del 91,4 %. Esta fracción caracteriza el entorno meteorológico de baja resolución, no la superficie terrestre dentro de cada hexágono. No interviene en el valor del viento. Conviene tratar el resultado como exposición regional y evitar interpretaciones de detalle en costas complejas.

### Huellas SHA-256

| Recurso | SHA-256 |
|---|---|
| Concatenación binaria de los SHA-256 de los objetos de viento en orden de índice | `286ab9e84fbe44e6c85cffbebb4ba467415bd4bbcef60f7f60a359ad8dde8ee3` |
| `r4.parquet` | `d0d8d852ecebacc4f14fc921f2fe3795545d699fc1785c1941ba5cc71eab490a` |
| `r5.parquet` | `04587e174d3b78a67a717c61c94315449c3e40aab256059baae17a815a1d210c` |
| `manifest.json` del corte local | `a01550410e93095eb73ad67b54c11c76a079fd7ca2c98a4fa2dde9dc50e655d4` |

## Reconstrucción

Desde la raíz del proyecto, con el entorno Python indicado para la oleada y `uv` disponible, ejecutar la instalación local solo la primera vez.

```sh
export PYTHONPATH="$PWD/_local/deps:$PWD"
export PYTHONDONTWRITEBYTECODE=1
py=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
mkdir -p data/interim/era5
TMPDIR="$PWD/data/interim/era5" uv pip install --no-cache --no-deps --only-binary=:all: \
  --python "$py" --target data/interim/era5/deps \
  numcodecs==0.15.1 deprecated==1.2.18 wrapt==1.17.3
```

```sh
"$py" -m pipeline.era5.fetch &&
"$py" -m pipeline.era5.check_native &&
"$py" -m pipeline.era5.build &&
"$py" -m unittest -v pipeline.era5.test_era5
```

La descarga se reanuda con el primer comando. Cada bloque se contrasta con el MD5 de Google Cloud Storage, se registra su SHA-256 original y se recomprime sin pérdida con Blosc/Zstd. El inventario `data/raw/era5/chunks.jsonl` conserva por objeto la generación GCS y las huellas SHA-256 del objeto recibido, de los bytes numéricos y de la caché. Los originales comprimidos con LZ4 se descartan después de comprobar los bytes numéricos. Los dos últimos comandos trabajan sin red. El manifiesto `data/interim/era5/manifest.json` contiene las huellas de inventarios, metadatos, claves H3, programas y resultados. Los datos y las dependencias quedan fuera de Git.

## Controles

- El origen CF es el 1 de enero de 1959, pero el primer instante almacenado está 24 horas después. Se verifican contra el calendario los 43.828 valores del eje temporal en el intervalo Zarr `[32140, 75968)`. El primer bloque físico incluye cuatro observaciones de diciembre de 1980 que se descartan.
- El percentil utiliza interpolación lineal de tipo 7. Para 43.828 valores el índice desde cero es 43.388,73. Guardar los 440 mayores por nodo en cada mitad y combinar sus colas conserva exactamente los dos estadísticos de orden necesarios. Las excedencias se cuentan antes de truncar cada bloque.
- Se reconstruye la primera y la última superficie desde los componentes U y V a 10 m del [archivo horario de 0,25°](https://storage.googleapis.com/gcp-public-data-arco-era5/ar/full_37-1h-0p25deg-chunk-1.zarr-v3/.zmetadata). Se calcula primero la rapidez y luego su media por solape de áreas esféricas. Es un contraste del procesamiento de la misma fuente meteorológica.
- Se compara la serie completa con un cálculo directo en NumPy en cuatro nodos por cada una de 21 celdas de cada resolución. También se comprueban los extremos del calendario, los polos, los pasos por 0° y ±180°, el umbral inclusivo, la unicidad de las claves y la correspondencia exacta de todas las filas.

## Crédito y redistribución

El [catálogo oficial](https://cds.climate.copernicus.eu/api/catalogue/v1/collections/reanalysis-era5-single-levels) identifica [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). La ficha se conserva en `data/raw/era5/cds.json`. Al redistribuir, conservar la atribución del manifiesto, el enlace de licencia y la descripción de los cambios. Los cambios son la selección del periodo, el cálculo de extremos y la interpolación a H3. La licencia Apache del código de ARCO es independiente de los datos.

Hersbach et al. (2017), Complete ERA5, ECMWF / Copernicus Climate Change Service (C3S) Climate Data Store. C3S (2018), [ERA5 single levels](https://doi.org/10.24381/cds.adbb2d47). Distribución de Google Research, Carver y Merose (2023), [ARCO-ERA5](https://ams.confex.com/ams/103ANNUAL/meetingapp.cgi/Paper/415842). Acceso el 15 de diciembre de 2026. Contiene información modificada del Servicio de Cambio Climático de Copernicus (2022). Ni la Comisión Europea ni ECMWF son responsables del uso que se haga de los datos.
