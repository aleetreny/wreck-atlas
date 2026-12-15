# Oleada 3 · Perfiles de relieve en fondo continuo

15 de diciembre de 2026 · CPU local · Evaluación exploratoria · **NO-GO para prospección automática**

**En las cinco regiones LOBO, con los mismos 598 falsos positivos aparentes, el detector pasa de 175 a 237 asociaciones entre 1.242 referencias (14,09 % a 19,08 %).** La ganancia es de 4,99 puntos porcentuales. Si se fijan de antemano 598 revisiones en total, recupera 174 frente a 124. La segunda comparación describe mejor el trabajo de un equipo que debe decidir cuánto fondo revisar antes de consultar el catálogo.

El **14,08 %** publicado en la [auditoría anterior](AUDIT_WAVE_3.md) incluía Australia. Para ese mismo conjunto de 6.413,24 km² y 1.250 referencias el resultado pasa de **176 a 238 (19,04 %)** con 638 FP aparentes, o de 125 a 175 con 638 revisiones. La [campaña británica EA](UK_SURVEY.md) sigue separada.

## Resultados a igual superficie

Se volvieron a puntuar los máximos originales con los pesos congelados de contexto para las seis evaluaciones de la ampliación. En EA se reutilizaron las puntuaciones privadas verificadas por SHA-256. El emparejamiento histórico reprodujo los diez puntos FROC, los totales y las revisiones de cada evaluación. Los siguientes recuentos usan emparejamiento de cardinalidad máxima a 75 m. A presupuesto 100 coinciden con el método histórico para ambos modelos.

| Región | km² | Referencias | Contexto | Perfiles | FP en ambos | Aciertos con revisiones fijas, contexto → perfiles |
|---|---:|---:|---:|---:|---:|---:|
| Atlántico estadounidense | 1.990,23 | 864 | 129 | 168 | 199 | 82 → 110 |
| Golfo | 802,46 | 123 | 21 | 26 | 80 | 18 → 26 |
| Irlanda | 656,12 | 21 | 5 | 12 | 65 | 5 → 12 |
| Grandes Lagos | 1.039,55 | 78 | 10 | 14 | 103 | 10 → 13 |
| Pacífico estadounidense | 1.516,81 | 156 | 10 | 17 | 151 | 9 → 13 |
| **LOBO** | **6.005,16** | **1.242** | **175** | **237** | **598** | **124 → 174** |
| Australia externa | 408,08 | 8 | 1 | 1 | 40 | 1 → 1 |
| EA externa | 21,36 | 22 | 0 | 1 | 2 | 0 → 1 |

Cada región aporta como máximo la parte entera de su área multiplicada por el presupuesto y dividida por 1.000. En FROC el límite se aplica a detecciones sin asociación. Se elige por separado el último umbral admisible de cada curva con sus etiquetas de prueba. En la comparación de revisiones fijas el límite se aplica a todas las propuestas ordenadas antes del cruce, con desempate estable. En LOBO los 598 FP corresponden a 99,58 por 1.000 km² y requieren 835 revisiones con perfiles. Al fijar 598 revisiones quedan 424 FP frente a 474 con contexto.

| FP máximos por 1.000 km² | 0 | 1 | 5 | 10 | 25 | 50 | 100 | 250 | 500 | 1.000 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Contexto, aciertos LOBO | 2 | 4 | 17 | 25 | 61 | 100 | 175 | 296 | 394 | 481 |
| Perfiles, aciertos LOBO | 4 | 7 | 36 | 60 | 111 | 174 | 237 | 358 | 477 | 575 |

A tolerancias de **35 / 75 / 150 m**, los recuentos LOBO a presupuesto 100 son **157 / 175 / 191** con contexto y **211 / 237 / 241** con perfiles. El incremento persiste a 35 m. El Atlántico aporta 39 de los 62 aciertos adicionales a 75 m. Las semillas 2743, 10519 y 77431 por separado dan 240, 237 y 239 aciertos. Se conserva la media de puntuaciones de las tres. Estas réplicas miden variación del ajuste sobre la misma muestra.

## De dónde sale la mejora

| Evaluación LOBO | Propuestas puntuadas o retenidas | Asociaciones sin límite | Con 100 FP por 1.000 km² | Con 100 revisiones por 1.000 km² |
|---|---:|---:|---:|---:|
| Contexto previo | 96.730 | 775 | 175 | 124 |
| Puntuación nueva sobre máximos originales | 96.730 | 775 | 231 | 171 |
| Puntuación nueva sobre todos los máximos | 387.769 | 1.029 | 226 | 167 |
| Perfiles con supresión a 60 m | 222.134 | 1.011 | 237 | 174 |

La mayor ganancia ya aparece al reordenar los máximos originales con el ajuste nuevo entrenado sobre propuestas ampliadas. Ampliar por sí solo el conjunto de inferencia reduce los aciertos de 231 a 226 a presupuesto 100. La supresión de vecinos eleva esa cifra a 237. Aplicar solo la supresión al contexto histórico da 175. Estos contrastes separan cambios de inferencia. El ajuste nuevo cambia simultáneamente los descriptores, las etiquetas débiles, el muestreo y los clasificadores.

**Negativos difíciles.** Se repitieron las tres semillas, conservando primer clasificador, positivos, 42.000 negativos iniciales, cantidad y peso de los negativos adicionales e hiperparámetros. La [selección aleatoria de los adicionales](../../pipeline/refine/ablation.json) da 233 aciertos LOBO frente a 237 al elegir los difíciles y 164 frente a 174 con revisiones fijas. Por región el cambio a presupuesto 100 es −3, −1, 0, +2 y +6 en el orden de la tabla. A presupuesto 1.000 el muestreo aleatorio gana 582 a 575. El beneficio del minado es pequeño y variable.

**Control de coincidencia espacial.** Tras congelar la inferencia se trasladaron las referencias 300 m en 32 direcciones. En cada dirección se conservaron únicamente los pares cuyos dos centros pertenecían a la máscara evaluable y se repitió el emparejamiento uno a uno en ambos lados. En los [27.199 pares dirección–referencia LOBO](../../pipeline/refine/shifts.json), los máximos originales cubren 66,71 % de los centros reales y 25,84 % de los desplazados. Con todas las propuestas nuevas cubren 83,99 % y 56,85 %. El aumento bruto de cobertura es en buena parte compatible con mayor densidad de propuestas. En cambio, con revisiones fijas, contexto obtiene 10,94 % y 0,71 % y perfiles obtiene **15,27 % y 0,90 %**. Los pares repetidos dependen entre sí, sobrerrepresentan el fondo bien cubierto y pueden caer cerca de otras referencias. Es un control descriptivo local y carece de interpretación como prueba estadística o tasa de falsos descubrimientos.

**Pruebas externas.** Los máximos británicos pasan de 342 a 1.732 y permiten asociar 19/22 referencias frente a 5/22 sin límite de FP. La revisión de los dos primeros máximos tras supresión alcanza un acierto y uno de esos dos queda sin asociación. Al exigir [52 de 64 mediciones por celda](../../pipeline/refine/uk_strict.json) quedan 21,01 km² y 20 referencias. Ambos modelos alcanzan 1/20 a presupuesto 100 de FP. Con dos revisiones fijas se obtienen 0 y 1 respectivamente. Australia pasa de 4/8 a 7/8 sin límite y permanece en 1/8 a presupuesto 100. Estos tamaños impiden sostener una mejora de transferencia.

## Protocolo y comprobaciones

* **Mismo fondo.** Se verificaron hashes y geometría de los 963 bloques de la ampliación. Se puntuó una sola vez el interior a 4 m con 160 m de margen, centro medido, vecindad 3 × 3 completa y al menos 80 % de cobertura en 24 × 24. Se recuperaron los 375.750.199 píxeles LOBO, 401.247.060 incluyendo Australia y 1.335.947 adicionales en EA, con corrección de escala por bloque o mosaico. EA promedia mediciones negativas en grupos alineados de 8 × 8. Se exigió igualdad exacta de todos los máximos heredados y del recuento por malla. Las referencias siguen agrupadas a 75 m conforme al benchmark, sin desplazar centros de prueba.
* **Separación.** Cada ajuste LOBO usa exclusivamente las otras cuatro regiones. Para EA y las tres mallas australianas se congeló un ajuste con las cinco regiones. No hay SSL en esta variante. Se verificaron claves disjuntas, ausencia de referencias externas en el margen de exclusión negativa de 500 m, envolventes amplias de selección y ausencia de intersección entre esferas conservadoras alrededor de los bloques incluidos sus márgenes. La separación mínima entre centros de bloques de grupos distintos fue 434,18 km y la holgura conservadora 415,90 km. La cuerda mínima entre referencias fue 648,88 km en la ampliación y 510,89 km incluyendo EA. Los 854 identificadores NOAA admisibles y 523 prefijos anteriores a `_MB_` no se comparten entre regiones. Tres prefijos no siguen el patrón habitual. Los filtros geográficos históricos usan rectángulos y reglas de latitud y longitud. Las cinco unidades son regiones operativas que pueden compartir cuenca oceánica o proveedor. No se certifican fronteras oceanográficas ni identidad de campañas con nombres diferentes.
* **Propuestas.** Se conservan los máximos de relieve local a radio nominal 60 m de al menos 0,6 m en ventanas 21 × 21. Se añade el máximo entre los residuos a 12 m y a 32 m multiplicado este último por 0,58, con umbral 0,12 m, máximo local 11 × 11 y exclusión de un entorno 7 × 7 alrededor del primer grupo. Cada bloque admite hasta 65 adicionales por km² proyectado redondeando hacia arriba, ordenados por respuesta relativa a la textura local. El tope por bloque puede introducir variación entre bloques contiguos.
* **Descriptores.** La única entrada física es elevación. Se construyen 311 variables de relieve relativo, perfiles de caída en 16 diámetros a 11 radios nominales de 4 a 152 m, contraste longitudinal y transversal, textura en cinco anillos y momentos de masa por altura. Las muestras se redondean a píxeles. Un dato ausente en un perfil aporta caída cero. Los anillos resumen celdas medidas, aunque las ventanas de tendencia más externas pueden truncarse al borde del margen. La forma de los huecos y las diferencias de adquisición pueden seguir siendo informativas. No se alimenta al clasificador con ubicación, profundidad absoluta, identidad, proveedor, catálogo ni distancias a registros.
* **Ajuste.** Solo en entrenamiento se enlaza como máximo una propuesta a cada referencia y viceversa hasta 75 m, por distancia menos 12 veces el logaritmo de uno más el relieve a 32 m recortado entre 0 y 8 m. El peso relativo de un positivo es `0.12 + 0.88 exp(−0.5 (d/20)²)`. Se excluye del fondo débil cualquier máximo a 500 m o menos del catálogo aplicable. Un primer HistGradientBoosting selecciona el 2,5 % superior del resto de negativos de entrenamiento. Un segundo HistGradientBoosting y 180 ExtraTrees se ajustan incluyendo esos casos con peso 0,55. Las puntuaciones se promedian entre modelos y semillas antes de suprimir a 60 m en orden descendente. Carecen de calibración probabilística.
* **FROC.** El procedimiento previo elige la referencia libre más cercana en orden de puntuación. Puede perder asociaciones si un máximo admite dos referencias y el siguiente solo admite una. El nuevo evaluador busca caminos aumentantes, mantiene cada empate de puntuación entero y verifica los cortes principales con un segundo solucionador de emparejamiento bipartito de SciPy. Sin límite de FP el contexto LOBO pasa de 773 a 775 por esta corrección, ambas adicionales en el Atlántico. A presupuesto 100 el cambio es cero. Los sistemas de referencia australianos se separan al agrupar, las dos zonas EA se evalúan en una sola cuadrícula nacional y las superficies no se suman entre experimentos repetidos.

## Límites y reproducción

**La comparación es exploratoria.** Las métricas anteriores se conocían al diseñar la variante. Las regiones y las etiquetas ya se habían usado para medir otros modelos, incluidas Australia y EA. La selección de teselas favoreció la presencia de referencias. Faltan una campaña realmente ciega, revisión humana de visibilidad, confirmación de negativos y réplicas por campañas independientes. Una asociación métrica puede ser fortuita y una alarma sin referencia puede corresponder a un objeto real. El resultado respalda ensayar la ordenación de una cola privada de revisión. No acredita hallazgos ni uso operativo autónomo.

Se conservan procedencia y atribuciones de las [mallas originales](AUDIT_WAVE_3.md) y [EA](UK_SURVEY.md). Los productos individuales, pesos y matrices permanecen en `data/restricted/refine/` bajo exclusión de Git. El código y los [agregados con huellas y versiones](../../pipeline/refine/metrics.json) están en `pipeline/refine/`. El cálculo usó CPU local, hasta cuatro hilos de cálculo y 2,56 GiB privados adicionales. Sin descargas ni coste remoto. Requiere las instantáneas locales y pesos de confianza de las evaluaciones anteriores.

Desde la raíz se pueden verificar los resultados existentes sin volver a entrenar.

```sh
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps"
export PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO GDAL_NUM_THREADS=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1 ARROW_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$PWD/data/restricted/refine"
p=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$p" -B -m unittest pipeline.refine.test_refine
for stage in scan report ablation uk shifts; do
  "$p" -B -m "pipeline.refine.$stage" --verify || break
done
```

Para reconstruir solo esta variante, después de las exportaciones anteriores, ejecutar en orden las siguientes etapas. La reconstrucción sustituye los archivos propios de `refine`. Conservar los agregados existentes para contrastar las huellas si cambia el entorno.

```sh
git check-ignore -q data/restricted/refine/test && mkdir -p -m 700 data/restricted/refine
"$p" -B -m pipeline.refine.scan
for seed in 2743 10519 77431; do
  "$p" -B -m pipeline.refine.fit "$seed" && "$p" -B -m pipeline.refine.control "$seed" || break
done
for stage in report ablation uk shifts; do
  "$p" -B -m "pipeline.refine.$stage" || break
done
```
