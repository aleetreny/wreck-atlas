# El Océano Invisible · Auditoría adversarial 1B

## Repetición después de las correcciones

La [auditoría de la entrega](OCEAN_V2.md) y el [recibo de comprobación](metrics/v2/spatial.json) recogen el nuevo ajuste. El informe independiente original se conserva debajo para que se puedan contrastar las versiones.

- El lector de UKHO ahora admite tanto años de cuatro dígitos como fechas válidas de ocho. Omite calendarios imposibles y 11 secuencias contradictorias. Se reconstruyeron los dos cortes.
- La regla conservadora de coincidencia entre cartas ENC consolida 2.359 marcas repetidas en el catálogo previo a elegir anclas. Exige concordancia de posición y atributos y mantiene los registros originales. Es una decisión de enlace con incertidumbre residual en nombres anónimos. Se conservan los identificadores UKHO repetidos cuando las posiciones difieren. Se verificó que no se repiten identificadores LINZ entre anclas.
- Se priorizan indicios explícitos de combustible sobre el proxy de propulsión. R4 incluye 733 señales directas. La capa de época y la de PPW se verifican contra el techo hidrográfico en cada celda. Los resultados antes del ajuste de márgenes siguen disponibles como diagnóstico.
- Se excluyen las brazas de la lectura de años. Los 1.107 polígonos de carta en r4 se contabilizan en el inventario de sitios aproximados.
- El margen de exclusión es ahora de 170 km entre centros. La reconstrucción independiente con las posiciones efectivas da mínimos de 127,57, 132,30, 126,80, 129,75 y 128,23 km en los cinco pliegues. Las probabilidades bayesianas ya no superan su media de conteo. La sobreestimación en el extremo alto sigue documentada.

## Informe original sobre el corte anterior de 210.307 entidades

**El inventario sirve para análisis descriptivo con reservas.** Corregir las fechas UKHO antes de reutilizar la validación temporal y mantener las predicciones temáticas como experimentales. Los datos no demuestran ventaja para anticipar hallazgos. `OCEAN_V2.md` documenta el ensayo provisional de 69.974 anclas.

## Hallazgos y correcciones mínimas

1. **Se pierden fechas completas.** En 46.793 filas UKHO, 729 primeras detecciones y 2.741 últimas tienen ocho dígitos y calendario válido. `normalize.py:87` descarta las primeras como años fuera de rango y `temporal.py:129` compara las últimas como enteros con el año de corte. La tabla compara la salida con una lectura adicional de fechas válidas `AAAAMMDD`, sin reentrenar.

   | Ventana | Entrenamiento en malla | Prueba física UKHO | Pérdida previa estructurada | Incluidas pérdidas sin fecha | Muestra ampliada en trazas nuevas |
   |---|---:|---:|---:|---:|---:|
   | 2015–19 | 17.988 → 17.999 | 500 → 911 | 3 → 3 | 499 → 909 | 4 → 4 |
   | 2020–24 | 23.867 → 25.457 | 467 → 649 | 8 → 8 | 466 → 648 | 29 → 47 |

   En uno de los registros recuperados, la última detección precede a la primera. Validar ambas fechas y aislar contradicciones antes de reajustar. Los 47 casos se concentran en **un solo bloque**. Con pérdida estructurada previa y trazas nuevas hay **cero en ambos cortes**. En el dominio completo, las diferencias LGCP latente menos XGBoost sin esfuerzo son −0,151 y −0,536 nats por detección estricta con las puntuaciones originales.

2. **Posible doble conteo entre cartas ENC.** En r4, agrupar las 13.524 anclas ENC por posición exacta, `name, depth_m, narrative, status, position_quality` conservando nulos y exigir más de una `chart` produce 3.439 anclas en 1.674 grupos. Contar una por grupo restaría 1.765 en 463 celdas (2,67 % del total). La coincidencia puede incluir pecios anónimos distintos. Revisar los enlaces antes de fusionar. LINZ registra cero repeticiones de `original_id`. En UKHO hay 44 anclas con 21 identificadores repetidos. Ninguno cruza pliegues.

3. **PPW y calibración temática.** Las 5.499 anclas con indicio cuadran con `fields`. Elegir el primer indicador por procedencia da 680 en `n_oil`, frente a 684 con evidencia en cualquier fila. Otras 45 entidades sin PPW merecen revisión. En 25 hay categoría `petroleum` o tipo `tanker` y en 20 coinciden tonelaje bruto ≥400, propulsión a motor, vapor o turbina y pérdida desde 1900. Recalcular el proxy tras el enriquecimiento y documentar la prioridad.

   En `ocean_era_models_h3_r4`, la suma de `ppw_expected_obs_mean` es **1.871,2 frente a 5.499**. Al unir por `h3_index` con `ocean_h3_r4_lgcp`, la media PPW supera `expected_obs_mean` de todas las anclas en 11.091 celdas (solo dos excesos >0,1). Los ajustes independientes permiten estos cruces. Por época, la razón entre suma ajustada y recuento va de 0,246 en guerras a 2,532 en vapor. Exigir diagnóstico de convergencia y calibración por capa antes de interpretar magnitudes o proporciones.

4. **Antigüedad y polígonos.** La única ancla r4 antigua procede de `IN 15 FMS`, una profundidad que se convirtió en año 15. Rechazar esa unidad en `phase1b/ground.py:98`. Las seis predicciones de Antigüedad r4 quedan correctamente nulas por falta de soporte. `n_chart_polygon` siempre vale cero porque `catalog.py:157,257` exige simultáneamente precisión exacta y polígono. Hay 1.107 sitios de polígono en r4. Contarlos entre sitios aproximados y mantenerlos fuera del objetivo hidrográfico.

## Controles replicados

- Manifiesto `phase1b` SHA-256 `121f8f77076473e8abb671f1be41e1990583f55c907a8b8e06bfb406b04c0cff`. Coinciden 38 huellas de entradas y código y 52 productos. Unión 1:1 por `rid` de 243.293 filas, 210.307 entidades. Al reconstruir por ancla y H3, cuadran los 120.811 grupos de `causes` y 35 contadores por celda en r2–r5. Hay 66.070 anclas r4 y 63.826 r5. Sin nulos en `core`. Los nulos de arrecife coinciden con la falta de cobertura.
- Dentro de cada corte no se repiten filas, identificadores UKHO ni entidades entre entrenamiento y prueba. Las últimas enmiendas de entrenamiento son de 2014 y 2019. Los pesos históricos usan relieve, posición y esfuerzo archivado al corte. La instantánea actual impide certificar que toda la información estuviera disponible entonces. Las diez pruebas vacías dejan métricas y ganancia nulas.
- Reconstruir los cinco pliegues por padre r1, buscar centros vecinos en esfera de radio 6.371,0088 km y reservar el pliegue siguiente para calibrar reproduce los tamaños, anclas y medias de estandarización LGCP. Mínimo exterior e interior de 100,064 km entre centros H3 nativos. Entre anclas, 2.328 de prueba quedan a menos de 100 km de alguna de entrenamiento (mínimo 65,12 km). El embargo prometido se cumple entre centros.
- En `observed_reference_r4` se reproducen las seis métricas de los cuatro métodos usando las columnas `*_oof` (AUC y AP por recuento esperado, log Poisson y NB2, Brier de presencia y ECE por deciles de probabilidad). Bayes obtiene ECE 0,00195, pero para las 2.025 celdas con probabilidad ≥0,8 predice 89,16 % y se observa 84,49 %. En el pliegue 2, 24.214 probabilidades superan su media de conteo (máximo exceso 0,00024135). Publicar la calibración por rango y tratar Platt y conteo como salidas separadas.

<details>
<summary>Prueba local desde la raíz · corte, fechas recuperadas, entrenamiento, prueba física y casos estrictos</summary>

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -B - <<'PY'
import pandas as pd, pyarrow as pa, pyarrow.parquet as pq, h3, json
pa.set_cpu_count(1)
pa.set_io_thread_count(1)
def read(p, cols):
    return pq.ParquetFile('data/interim/'+p+'.parquet').read(columns=cols.split(),use_threads=False).to_pandas(use_threads=False)
o='ocean_v2/export/ocean/'
t=json.load(open('data/interim/'+o+'temporal.json'))
x=read('phase1b/linked','source source_id original_id rid lat lon year_sunk discovery_year sensor wreck_id')
x=x[x.source=='UKHO'].rename(columns={'wreck_id':'entity'})
d=pd.read_csv('data/raw/catalog/ukho.zip',sep='\t',dtype=str,keep_default_na=False,
              usecols='wreck_id original_detection_year last_detection_year last_amended_date'.split())
g=d.groupby('wreck_id')
d['source_id']=d.wreck_id.where(g.wreck_id.transform('size')==1,d.wreck_id+'.'+(g.cumcount()+1).astype(str))
x=x.merge(d,on='source_id',validate='1:1')
assert len(x)==46793 and x.original_id.eq(x.wreck_id).all() and x.entity.is_unique
x['h']=[h3.latlng_to_cell(a,b,4) for a,b in zip(x.lat,x.lon)]
def date(s):
    return pd.to_datetime(s.where(s.str.fullmatch(r'\d{8}')),format='%Y%m%d',errors='coerce').dt.year
am=date(x.last_amended_date)
for c in (2015,2020):
    grid=read(o+f'hindcast_{c}','h3 n_train').set_index('h3')
    for fix in (False,True):
        y=x.discovery_year
        z=pd.to_numeric(x.last_detection_year,errors='coerce')
        if fix:
            y=y.fillna(date(x.original_detection_year))
            z=date(x.last_detection_year).fillna(z)
        y=y.mask(y<x.year_sunk)
        train=y.between(1500,c-1)&am.between(y,c-1)&((x.last_detection_year=='')|z.between(y,c-1))
        test=y.between(c,c+4)&x.sensor.isin(t['sensor_list'])&~x.wreck_id.isin(x.wreck_id[y<c])
        def sample(mask):
            q=x.assign(y=y)[mask].sort_values(['y','rid']).drop_duplicates('wreck_id')
            return q[q.h.isin(grid.index)]
        a,b=sample(train),sample(test)
        if not fix:
            assert a.h.value_counts().reindex(grid.index,fill_value=0).eq(grid.n_train).all()
        print(c,fix,len(a),len(b),sum(b.year_sunk<c))
PY
```

Para repetir la sensibilidad ampliada, aplicar `historical.py:161–180` a la muestra resultante con las pérdidas enlazadas y excluir los conflictos. Para las trazas, conservar el soporte de `redteam_spatial/campaigns.py:43` con primera traza en la ventana y año de detección igual o posterior a ella. Las comparaciones son agregadas y no ejecutan el entrenamiento.

</details>
