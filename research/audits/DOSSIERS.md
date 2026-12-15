# Revisión patrimonial privada de anomalías batimétricas

**22 expedientes sin validar.** El recuento mide carga de revisión. Se desconoce si corresponden a pecios, objetos ya registrados en otros inventarios, infraestructura, relieve natural o artefactos de medida. No acredita novedad, precisión, tasas de falsos positivos ni aptitud para navegación o prospección.

## Corte y exclusiones

El cálculo local reproduce la [evaluación de perfiles](MBES_REFINEMENT.md) en cinco regiones LOBO y dos pruebas externas, Australia y EA británica. Se congelan las tres semillas, los tres estimadores por semilla, su media y la supresión de vecinos a 60 m antes de consultar el catálogo. Australia mantiene un único ranking con las tres cuadrículas proyectadas separadas. Se cotejan con la evaluación previa las curvas y los recuentos de asociaciones. No se ajustan pesos ni se deserializan modelos.

En cada grupo se admiten a lo sumo `floor(10 × km² evaluables / 1000)` revisiones, sin romper empates en la frontera ni reponer exclusiones. El cupo de EA es cero por superficie. Se verifican igualmente sus entradas y su ranking. El límite se aplica a propuestas, independientemente de sus coincidencias con cartas.

| Etapa | Total |
|---|---:|
| Propuestas congeladas | 430.399 |
| Tras supresión de vecinos | 245.679 |
| Dentro del cupo inicial | 62 |
| Excluidas por proximidad o área de carta | 35 |
| Excluidas por calidad de la evidencia | 5 |
| Pendientes de revisión | 22 |

El veto se aplica al centro, con margen de **525 m**. La cuerda geocéntrica WGS84 a altura cero es una cota inferior de la distancia sobre el elipsoide. Una comprobación independiente calcula distancias geodésicas para todos los controles dentro de una franja de ±0,01° de latitud. Se conserva también el veto de las cartas en su proyección original y de las distancias previas donde existen. Para las áreas ENC se excluyen las envolventes rectangulares completas ampliadas de forma conservadora.

Se usan los **310.800 pares finitos** de las 313.089 observaciones del corte, sin filtrar admisión, identidad, estado ni licencia. Se añaden registros regionales, puntos públicos, modelados, enlazados y puertos, AUCHD federal completo, AWOIS actual e histórico, obstrucciones, puntos y áreas ENC y referencias de las cachés originales, piloto y EA estricta. Hay duplicados deliberados. Solo se usan posiciones para el veto, sin copiar textos, atributos ni relaciones de fuentes con licencia separada al núcleo. Persisten lagunas de inventario, localizaciones generalizadas y posibles desplazamientos superiores al margen.

Se requiere al menos un 90 % de celdas medidas en la ventana, relieve central de 0,6 m o más y, cuando consta incertidumbre vertical central válida, relieve de al menos dos veces ese valor. Son reglas de selección exploratorias. Una incertidumbre ausente queda explícitamente desconocida. La dispersión entre semillas y entre estimadores describe la estabilidad del ajuste y carece de calibración probabilística.

## Custodia y revisión

- La única salida es `data/restricted/dossiers/queue/`, con directorios 0700 y archivos 0600, fuera del índice de Git. El programa rechaza enlaces simbólicos, archivos de salida con varios enlaces físicos, permisos inesperados y diferencias de contenido. Escribe primero en un directorio privado temporal y conserva intacta una cola preexistente.
- El índice privado fija referencias deterministas por versión, cuadrícula y fila de origen. Cada expediente conserva el rango dentro del grupo, procedencia, mapa, elevación, relieve sobre la media válida de 31 × 31 celdas, incertidumbre y retrodispersión si existen. Las matrices son de 73 × 73 celdas a 4 m, con norte de cuadrícula arriba. Dos perfiles métricos recorren los ejes oeste–este y sur–norte hasta 144 m del centro. Los huecos son nulos o NaN. El mapa utiliza límites visuales de los percentiles 1 y 99, simétricos para el relieve. Las medidas se leen de la matriz o los perfiles.
- La revisión humana debe contrastar cobertura, costuras, datum, incertidumbre, morfología, infraestructura, registros históricos y levantamientos independientes. Mantener cualquier anotación fuera de la cola congelada y bajo custodia restringida. Ante duda patrimonial o posible tumba de guerra, mantener la reserva. Aplicar el [protocolo del proyecto](../../docs/PROTOCOLO_ETICO_Y_LEGAL.md) y solicitar autorización expresa antes de cualquier comunicación o depósito restringido. No se ha efectuado contacto, depósito ni difusión.
- El manifiesto privado cubre los archivos por SHA-256. La verificación reconstruye en memoria cada byte, incluido el manifiesto. Se comprueban huellas de rankings, pesos, matrices, mallas y controles. En las tablas se firma el multiconjunto ordenado de posiciones finitas, preservando repeticiones. Una actualización puramente textual o de orden conserva la verificación. Un cambio de geometría, código o entorno puede invalidarla.
- La auditoría comprueba la exclusión Git, el índice local, los archivos versionados, los tres archivos de esta tarea y la entrega local en `data/processed/`. Busca referencias privadas y pares decimales exactos en formatos habituales, además de copias íntegras por huella en disco. No detectaría necesariamente valores redondeados, transformados o recomprimidos. No se han generado derivados públicos ni modificado originales.

## Comprobación local del 15 de diciembre de 2026

Pasaron las 13 pruebas de la cola y de la evaluación de perfiles. Tras integrar el catálogo y el diccionario completo de 13.689 puertos se reconstruyó la cola. Un caso anteriormente descartado por calidad se excluye ahora antes por proximidad. Se mantienen los 22 expedientes. El corte anterior permanece separado dentro del área restringida. La comprobación independiente abrió todos los PNG y tensores y calculó 7.138.758 distancias elipsoidales contra las 310.800 observaciones finitas y los 13.689 puertos sin preselección por latitud. Todas superaron 525 m. El contenido actual ocupa 3.090.543 bytes. No se realizó ninguna divulgación.

## Reproducción desde la raíz

Requiere las instantáneas y dependencias locales de la evaluación. Sin acceso de red, GPU ni espacio temporal fuera de la carpeta privada para los expedientes.

```sh
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/data/interim/mbes/deps"
export PROJ_NETWORK=OFF GDAL_PAM_ENABLED=NO GDAL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
p=/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python
"$p" -B -m unittest pipeline.refine.test_dossiers pipeline.refine.test_refine &&
"$p" -B -m pipeline.refine.dossiers &&
"$p" -B -m pipeline.refine.dossiers --verify
```

Con una cola existente basta la última orden tras definir el entorno. Un fallo detiene la ejecución sin imprimir rutas ni valores individuales. No eliminar la versión conservada para forzar la coincidencia.

El control final `--verify` reprodujo exactamente los 3.090.543 bytes y los recuentos de las tres exclusiones del corte. Se comprobó el árbol privado con permisos 0700/0600 y se contrastaron las referencias internas contra los objetos del índice de Git y los ficheros de la entrega. No se detectaron coincidencias bajo esas pruebas. No se generaron ni copiaron posiciones para el informe.
