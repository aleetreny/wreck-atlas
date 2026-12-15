# Transferencia regional a 4 m

## Resultado definitivo de 1B

El ensayo se registró localmente el 15 de diciembre de 2026 a las 09:47:08 UTC. Se procesaron las dos colas completas. De los 1.245 trabajos distintos, 1.239 produjeron recibos de éxito. Seis mosaicos de SurfZone devolvieron HTTP 404 y ya estaban excluidos del experimento por el protocolo. El verificador rechazó 18 ventanas por campaña ambigua. Permanecieron 614 ventanas antes de aplicar la separación espacial, combinar píxeles y exigir cobertura válida. El veto excluyó 38 celdas británicas, 48 irlandesas y una australiana por cercanía a áreas anteriores.

El fichero local [support.json](../../data/interim/surface_check/support.json) se congeló antes de cargar los pesos. Su SHA-256 es `e341580abeabcc229cd5f1cce42389c53105af81478b65d3717bfbf77083659b`. Se verificaron los 133 archivos de entrenamiento SSL por cadena de huellas. Ninguna entidad de referencia se repite entre regiones. El [resumen versionado](metrics/v2/surface.json) conserva todas las curvas a 75 m y las [métricas locales](../../data/interim/surface_check/metrics.json) incluyen los análisis de sensibilidad a 35 y 150 m. Una segunda ejecución completa desde los pesos guardados reprodujo tanto el soporte como las métricas byte a byte. El SHA-256 del resultado agregado es `75d718fa0d88ec318ce4db2e9f732bcf39f9086380ae8ccba5e997c43e7bafb3`. Solo se retienen agregados.

### Sensibilidad con hasta 100 falsas alarmas aparentes por 1.000 km²

Las cuatro últimas columnas dan aciertos con radio de 75 m frente a referencias de catálogo. Cada zona se ordena por separado. Los controles de inicialización aleatoria y de SSL tienen la misma arquitectura de ajuste.

| Región y sensor | km² útiles | Mayor componente en km² | Referencias | Cupo FP | Perfiles | Aleatorio | SSL | Fusión fija |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Reino Unido multihaz | 113,311 | 3,999 | 19 | 11 | 9 | 4 | 5 | 9 |
| Irlanda multihaz | 247,527 | 8,029 | 85 | 24 | 9 | 3 | 6 | 12 |
| Australia multihaz | 100,323 | 3,952 | 14 | 10 | 3 | 3 | 5 | 4 |
| Nueva Zelanda LiDAR | 95,869 | 4,047 | 6 | 9 | 0 | 0 | 0 | 0 |

En las tres regiones multihaz, la suma descriptiva de las asignaciones regionales da 25/118 con la fusión y 21/118 con perfiles, sobre 461,16 km². Al limitar también el número de revisiones totales a 11, 24 y 10, se obtienen 8, 8 y 4 aciertos con la fusión frente a 7, 7 y 2 con perfiles. Son dos criterios distintos de carga. En el estrato comparable de Irlanda la fusión recupera 11/40 y los perfiles 6/40 en FROC. La composición de las otras regiones permanece idéntica. Ninguno de los cuatro métodos recupera referencias neozelandesas al presupuesto registrado. Las modalidades sin cobertura figuran como `no_support`.

### Sesgo de selección

El estrato sistemático de punto medio aporta 101,46 km² y diez referencias británicas, 87,02 km² y seis irlandesas, 62,76 km² sin referencias en Australia y 84,85 km² sin referencias en Nueva Zelanda. El resto procede de ventanas seleccionadas por carta. En particular, 79 de las 85 referencias irlandesas y las 14 australianas caen en ese segundo estrato. Los metros cuadrados son medidos, pero las huellas están fragmentadas y condicionadas por la selección de campañas. Los resultados no justifican extrapolar el rendimiento al océano abierto ni activar prospección autónoma. Ningún resultado se usó para elegir el umbral de la galería.

El [protocolo](../../pipeline/surface_check/PROTOCOL.md) detalla las reglas. El [registro de huellas](../../pipeline/surface_check/lock.json) tiene SHA-256 `ccc4fa447fb6d5b2635010916cb18789311d95bbf0b27d2667a0c0627ea91f60`. Este sello es local y carece de certificación temporal externa.

## Cómo ejecutar

Desde la raíz y con las entregas cerradas, ejecutar una vez el siguiente comando. El propio evaluador congela el soporte antes de abrir pesos.

```sh
bash pipeline/surface_check/run.sh evaluate
```

* Para ejecutar únicamente las pruebas locales usar `bash pipeline/surface_check/run.sh test`. Con todos los datos ya recibidos se puede adelantar la congelación mediante `bash pipeline/surface_check/run.sh freeze`.
* En `data/interim/phase1b/` se esperan `linked.parquet`, las colas y cada directorio `wreck-atlas-survey-*` con sus pares vecinos `.json` y `.config.json`. Se verifica la cadena de hashes de la cola ejecutada, `tiles.gz` y cada `windows-*.npz`. No se leen `crops-*.npz`. Se conservan los fallos y trabajos ausentes en los recuentos. Una entrega sin su recibo, incompleta respecto a sus ventanas anunciadas o con discrepancias de integridad bloquea la ejecución.
* Se usan los artefactos históricos originales y `data/interim/seafloor_v2/{fit.json,ssl.json,detectors.pt}`. Ambas etapas deben ser canónicas, GPU, sin experimento y con `completed=true` y `step=steps`. La relación del encoder, el supervisado y los seis modelos se valida mediante `pipeline.seafloor_v2.evaluate`. El orden y las huellas de los archivos SSL abiertos se contrastan con los recibos BlueTopo. Si no coinciden, el resultado se identifica como exploratorio.
* Los únicos productos son `data/interim/surface_check/support.json` y `metrics.json`. La primera escritura fija el resultado de cada etapa. Las repeticiones deben reproducirlo byte a byte. Esperar al cierre de todas las entregas para evitar fijar una selección parcial. El ejecutor limita los hilos de cálculo a dos. Las superficies, posiciones, descriptores y puntuaciones individuales quedan en RAM.

## Universo fijado

Se contaron directamente los trabajos de las dos colas originales. Los habilitados tienen `evaluation=true`. La elegibilidad nominal precede a la comprobación de resolución real, cobertura y exclusiones. Ninguna de estas cifras equivale a un resultado del detector.

| Región | Trabajos seleccionados | Habilitados | Modalidad habilitada | Partición | Fuentes comparables en orden |
|---|---:|---:|---|---|---|
| UK EA | 798 | 534 | Multihaz | external | UKHO |
| Irlanda | 270 | 101 | Multihaz | ireland | INFOMAR, UKHO |
| Australia | 49 | 39 | Multihaz | external | AUCHD |
| Nueva Zelanda | 128 | 128 | LiDAR | external | NZ_LINZ |
| Total | 1245 | 802 | | | |

Dieciséis trabajos EA habilitados agrupan varios proyectos. Sus ventanas quedan excluidas por ambigüedad de campaña. El producto Surfzone con relleno está deshabilitado. La identidad de proyecto y el datum declarados proceden de la cola, ya que la ventana conserva el hash del ráster y omite el datum individual. Las superficies irlandesas y australianas se aíslan por hash de ráster. Cada región informa los tres estados de modalidad incluso si alguno carece de superficie.

## Interpretación del resultado

La selección incluye puntos medios sistemáticos y bloques adicionales por carta. El orden de trabajos y la presencia de levantamientos favorecen las zonas inventariadas. Cada píxel sumergido tiene un único propietario. La superficie efectiva procede de la máscara de evaluación con corrección de escala y contexto de campaña compatible. Se informan componentes, tamaño de la mayor, pérdida por solapamiento y aportación de ambos estratos. La separación de 1 km se mide entre envolventes conservadoras con márgenes. Puede descartar fondo válido próximo a las campañas antiguas.

En `regions.<región>.sensors.<modalidad>` se distingue `no_support`, `no_references` y `supported`. El campo `evaluation.models` incluye todas las referencias admisibles agrupadas y `evaluation.comparable.models` restringe el mismo ensayo a las fuentes indicadas. Cada brazo usa un orden regional único, supresión a 60 m y asociación uno a uno a 75 m. Examinar los diez presupuestos, en particular `curve[6]` a 100 FP aparentes por 1000 km² y el coste fijo `review100`. Cuando `fp_budget_at_100` vale cero, un único FP supera ese presupuesto. Con cero referencias la sensibilidad queda indefinida. La FROC depende de las etiquetas de prueba. No constituye una estimación de descubrimientos ni una nueva cifra LOBO.

## Comprobaciones locales previas al ensayo real

* Pasaron 14 pruebas, incluidas entregas sintéticas en memoria, alteración de hashes, máscaras y bordes entre campañas, atribución de solapamientos, veto a 500 m, entidades compartidas, modalidades, empates regionales y ausencia de soporte. El ensayo de integración usa un detector inicializado con semilla fija sobre entradas sintéticas y sustituye las puntuaciones de perfiles por valores constantes.
* El control geográfico verificó 133 archivos SSL declarados en los recibos, con 498 623 recortes en total. La lista de exclusión reúne 4041 claves anteriores incluida la envolvente amplia de Florida. Cuatro centros sintéticos, uno por región, pasaron también por los controles reales de huellas y de distancia a las propuestas de entrenamiento. Esto comprueba el funcionamiento de los controles antes de recibir las nuevas superficies.
* En PM_1531 se comprobaron los SHA-256 de los dos originales antes y después de la lectura. El extractor de puntos medios produjo una ventana con 84 503 píxeles sumergidos y 73 065 evaluables, unos 1,1682 km² en dos componentes. La exclusión espacial retiró la ventana completa. Se omitió toda inferencia sobre esta superficie.
* Sin la tabla enlazada, la congelación se detuvo sin escribir resultados. No se ejecutaron trabajos remotos, entrenamiento ni inferencia sobre datos reales.
