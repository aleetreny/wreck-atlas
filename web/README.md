# WreckAtlas · Shipwrecks of the World

Es una carta impresa del mundo que muestra los **76.370 pecios** que GlobalWrecks sitúa con posición exacta: 24.528 con nombre y 51.842 sin identificar. Detrás de la carta hay un archivo de **187.231 registros**: los 145.464 de GlobalWrecks Core y 41.767 de fuentes públicas del registro Unified que Core aún no incluye (Historic England, MaSS, el patrimonio noruego, Oxford OXREP, el Shom y otras tres; véase [Fuentes añadidas de Unified](#fuentes-añadidas-de-unified)). Los 110.861 que no tienen un sitio exacto se leen como documentos y nunca se mueven al mapa. El [contrato de lectura](../docs/FRONTEND_DATA_CONTRACT.md) describe las vistas locales que alimentan la selección web.

La página tiene cuatro puertas:

1. **La carta.** Al acercarse, los puntos de tinta se convierten en barcos. Un clic o un toque abre la ficha.
2. **El buscador** («Search a ship, port or sea») encuentra barcos, puertos y mares. También busca palabras dentro de los relatos.
3. **La leyenda**, común a toda la carta: clases de barco, años de pérdida y el apartado «Beneath the water», con cuatro maneras de mostrar el mar.
4. **How to read this chart**, la única página de ayuda: cómo se usa, qué es cada clase y cada capa, qué contiene la carta, las fuentes y los límites. En móvil se abre desde la botonera («How to read»).

**La ficha de un pecio es autocontenida.** Todo lo que se sabe de ese barco está en ella, de arriba abajo, sin saltar a otra página: su relato, su último viaje, dónde yace (profundidad, medición del fondo, pecios cercanos, estimación del modelo), el relieve del fondo medido y el propio barco. Donde algo puede dibujarse, se dibuja con una figura estándar que se adapta a cada ficha; el texto la acompaña en frases cortas. No hay secciones aparte, marcas numeradas, iconos ni paneles de herramientas.

## Edición pública 1.0.0

[Abrir la carta](https://aleetreny.github.io/wreck-atlas/) · [Citar](https://aleetreny.github.io/wreck-atlas/#cite) · [Descargar GlobalWrecks Core en Zenodo](https://doi.org/10.5281/zenodo.25254271)

El pie de la carta y la ayuda llevan al apartado de cita del atlas y del conjunto de datos. Cada referencia tiene copia al portapapeles, BibTeX y RIS. Cada ficha, incluso sin posición, tiene un enlace con su identificador y una cita propia. Al reutilizar un texto hay que conservar el autor, el crédito y los términos de origen.

El DOI identifica las 145.464 entidades de la edición científica. La carta ampliada incorpora otras fuentes con sus propias condiciones. En la selección web hay 36.464 fichas con alguna licencia declarada pendiente de verificación y 1.532 con disponibilidad presunta. La licencia CC BY 4.0 del depósito cubre la compilación original. Los términos de las fuentes se conservan.

La [publicación inicial](https://github.com/aleetreny/wreck-atlas/actions/runs/50101426495) se construyó desde `e9589a3` con la [entrega privada de datos](https://github.com/aleetreny/wreck-atlas/releases/tag/chart-2026-12-17). Son 4.020 archivos y 878.292.472 bytes en total. Las teselas, fichas y mallas se cargan a medida que se consultan.

### Recuperar la edición de Pages

Desde la raíz del repositorio privado, con GitHub CLI autenticado y Python 3.11 o posterior, se puede reconstruir la carta publicada sin la base de investigación. Hay que partir de una ruta `web/dist` libre. El proceso falla si una de las siete huellas de [pages-data.json](pages-data.json) difiere, si faltan índices o si hay archivos fuera de la lista permitida.

```sh
gh release download chart-2026-12-17 --pattern 'chart-*.zip' --dir _local/pages/20261217
python3 web/tools/pages.py _local/pages/20261217
open web/dist/index.html
```

El [flujo manual de Pages](../.github/workflows/pages.yml) usa la misma receta sobre `main`. Se lanza con `gh workflow run pages.yml --ref main`. Al actualizar solo el código web se reutiliza el paquete fijado. Para revertir una edición, restaura los archivos de interfaz y el manifiesto del mismo corte y despliega de nuevo.

Para una **edición de datos nueva**, genera y valida primero los datos como se describe más abajo. Ejecuta `python3 web/tools/pages.py _local/pages/FECHA --pack chart-AAAA-MM-DD` sustituyendo las fechas. Crea una entrega privada de ese nombre con los ZIP generados. Revisa y versiona el manifiesto con la interfaz, nunca los ZIP ni los árboles generados. La publicación incluye las mallas y cortes usados por las fichas. Las miniaturas de comprobación y los archivos de trabajo permanecen en local.

## Abrir en local

Basta abrir [index.html](index.html) con doble clic, o ejecutar `open web/index.html` desde la raíz en macOS. El navegador necesita WebGL 2 y `DecompressionStream`. Las tipografías van incrustadas.

Los datos se leen del disco a medida que hacen falta. La vista inicial no carga el archivo, el fondo marino ni los textos. Los enlaces a terceros (fuentes, imágenes y modelos) solo se abren cuando el lector los pide. Un enlace con `#w=<id>` abre la ficha de ese pecio.

Los datos generados (`web/data/`, alrededor de 1 GiB) no entran en Git por la regla `data/` del `.gitignore`. En una copia nueva se pueden regenerar o recuperar desde la entrega de Pages. Si faltan, la página lo indica.

Un recorrido de ejemplo:

1. Escribir **Titanic** y pulsar Intro.
2. La ficha muestra, en este orden: la fecha y el barco en una línea, su año entre todas las pérdidas fechadas, el relato, la carta de su viaje entre Southampton y Nueva York, la columna de agua hasta 3.790 m, la medición del fondo, los pecios a menos de 10 km, la estimación del modelo y su eslora a escala. «Show it on the chart» lleva el viaje a la carta grande.
3. Escribir **Southampton** en el buscador y elegir el puerto abre la lista de los barcos que salieron de él o se dirigían a él.
4. En la leyenda, arrastrar los punteros de **Years of loss**: la carta y los recuentos cambian mientras se arrastra.
5. Elegir **Wrecks per area** y hacer clic en el agua abre la lectura de ese punto.

## Cómo se lee

### La carta

- **Pecios.** Cada pecio empieza como un punto de tinta que crece con el zoom. Los puntos más claros son registros sin nombre.
  - Desde el zoom 5,5 aparecen siluetas de barco donde hay sitio, empezando por las fichas mejor documentadas.
  - El umbral se calcula una vez para cada barco. Al arrastrar la carta, los símbolos conservan tamaño y posición.
  - Los 25 textos escogidos en la versión anterior ya no tienen número, marca ni prioridad. Su extracto, sus créditos y el texto completo forman parte de la ficha del barco (`tools/featured_world.json`).
- **Nombres al pasar el puntero.** La carta no rotula barcos. Al pasar el puntero aparecen un anillo rojo y el nombre con el año.
- **Costa, mares y poblaciones.**
  - Costa sombreada, líneas de agua y punteado, calculados desde GEBCO 2026.
  - Nombres de océanos y mares de Natural Earth, colocados donde sus letras caen en el agua.
  - Poblaciones costeras de GeoNames de más de 25.000 habitantes.

### El buscador

El buscador ignora acentos y mayúsculas, y responde mientras se escribe.

- **Barcos** de todo el archivo. Tras las siete primeras sugerencias, «Show all … ships with a name like this» abre la lista completa. También se puede pegar el identificador de catálogo de una ficha, incluso si carece de nombre, lugar y relato. Una ficha sin sitio exacto («not on map») se abre como documento, sin mover la carta.
- **Puertos** («port, Australia · N ships»): se distinguen por su identificador del nomenclátor de Core. Así, Sydney (Australia) y Sydney (Canadá) son entradas distintas.
- **Mares** («sea · N wrecks»): los mares y aguas que nombran los registros.
- **Find “…” in the stories** busca la palabra en las 91.485 fichas con texto, incluidas las 26.215 de los pecios de la carta. Los textos pueden ser relatos o notas técnicas breves. Los que están en francés, neerlandés, noruego, sueco o finés se buscan en su lengua.

Las listas solo se abren desde el buscador: una ficha nunca manda a una lista para saber más de su barco.

### Listas

Un puerto, un mar, un nombre compartido o una palabra de los relatos abren una lista.

- La primera frase dice cuántos pecios hay, cuántos están en el mapa y cuántos no tienen posición exacta («754 wrecks had sailed from this port or were heading for it. 349 are on the map…»).
- Mientras está abierta, la carta encuadra sus miembros y muestra solo esos barcos.
- Se ordena con «Oldest first» o «Most details first». En los puertos se elige también «All», «Leaving here» o «Heading here».
- Al volver de una ficha, la lista recuerda la última entrada leída.

### La ficha

Una sola columna, siempre en el mismo orden. Cada apartado aparece solo si hay datos para él.

1. **Cabecera.** Nombre, «Lost on April 15, 1912» (o «Lost in 1976», «Date of loss unknown») y una línea con tipo, bandera y toneladas. Sin fecha, la cabecera dice lo que da la fuente:
   - un periodo con nombre: «Lost in the post-medieval period, 1540 to 1901» o «Lost during the First World War». Historic England registra así 21.006 pérdidas. El periodo nunca se dibuja como si fuera un año;
   - un intervalo: «Lost sometime between 150 BC and AD 400»;
   - un solo año, como el que MaSS pone en sus nombres («Gier (+1799)»): «Lost in 1799».
2. **En la historia.** Una franja con todas las pérdidas fechadas de la carta, en barras de cinco años, con una marca roja en el año del naufragio y, si se conoce, el año de construcción («built 1864, lost 1870»).
3. **El relato** con sus créditos («From UK Hydrographic Office, 54309»). «Read the whole record» despliega el texto íntegro.
   - **Otros registros del mismo pecio.** Debajo van hasta tres textos de otras fuentes, cada uno con «Another record of this wreck, from …». Un texto ya contenido en otro no se repite. Si un texto de otra fuente repite el relato y añade algo, ocupa su lugar.
   - **Otras lenguas.** Los textos se muestran como los escribió la fuente. Si el registro tiene un resumen en inglés, va delante («In English, in short: …»), con el aviso de que lo escribió un ordenador y puede tener errores.
   - **MaSS** escribe sus títulos dentro del texto («History The Gier…»). Se separan en párrafos con su título en versalitas, sin cambiar las palabras, y las referencias quedan plegadas en «References».
   - **Créditos.** Cada texto nombra su fuente, su número de registro, su licencia y, en MaSS, su autor. Una licencia declarada sin verificar se dice así («OGL v3.0, as the source declares (not yet checked)»). Una fuente sin licencia, también («shared in public; no licence stated»). CC BY-SA 4.0 añade «Shared under the same licence».
4. **The last voyage.** «Sailing from Southampton to New York.» y la carta del viaje, grabada como un recuadro de la propia carta: costa local, puertos como poblaciones (⊙), trazos desde la salida hasta el naufragio, punteado hacia el destino no alcanzado y anillo rojo en el naufragio. «Show it on the chart» dibuja el mismo viaje sobre la carta grande. Las líneas son esquemáticas.
5. **Where it lies.** Posición y mar, y cuatro figuras:
   - **columna de agua** en escala de raíz cúbica hasta 6.000 m, con el barco a su profundidad y tres referencias conocidas (40 m, buceo deportivo; 200 m, donde se acaba la luz; 3.800 m, el Titanic). El texto dice la profundidad registrada o, si falta, la de GEBCO en ese punto, y cuántas veces más presiona el agua;
   - **medición del fondo**: una barra punteada con el porcentaje medido por barcos, de origen desconocido y estimado;
   - **pecios a menos de 10 km**: una rosa con cada vecino como un punto y, al lado, cuántos hay y los tres más cercanos con nombre, distancia y año (enlazan a su ficha). Si el pecio está en uno de los lugares más concurridos, se dice aquí;
   - **pecios nunca encontrados, según el modelo**: una barra de los conocidos y otra de la estimación, con el intervalo probable debajo. El texto recuerda que es una estimación para toda la zona y no señala ningún punto.
6. **The seabed up close**, si hay sondeos: el relieve del fondo medido, dentro de la ficha. Se gira arrastrando (en el móvil, deslizando a los lados), se ve desde arriba o en ángulo y con alturas reales o exageradas. Un anillo rojo marca la posición cartografiada o, en documentos sin posición exacta, el centro de la ventana. En 14 ventanas solo se pueden dibujar puntos separados. Debajo, un corte por esa posición (oeste–este o norte–sur) con profundidades a la izquierda, y una frase con el instrumento, el tamaño del cuadro, la resolución, la referencia vertical y la advertencia de que la forma del fondo no prueba que haya un casco. Con varias ventanas: «‹ previous · Survey 1 of 2 · next ›».
7. **The vessel.** Tipo, nombre en la fuente, construcción, tamaño, eslora, bandera, qué pasó, víctimas, supervivientes, tripulación, carga y otros datos cuando constan. Si hay eslora, el barco se dibuja sobre una regla de 0 a 300 m.
8. **Sources**, con licencia, notas breves y número de catálogo.

Las fichas sin posición exacta empiezan con «Not on the map, because the sources do not say exactly where this wreck lies.» y siguen el mismo orden, sin el apartado «Where it lies».

### Beneath the water

Son cuatro tintas de grabado. Solo hay una activa a la vez y un segundo clic devuelve el mar liso. Cada una muestra su clave y una frase sencilla en el mismo apartado. Ninguna dibuja la rejilla de celdas de la que procede.

| Tinta | Qué representa | Cómo se dibuja |
|---|---|---|
| **Depth** | GEBCO 2026 (15″), remuestreado a unos 2,4 km en el ecuador; al acercarse se amplía | bandas de tinte en 20, 50, 100, 200 y 500 m y cada 1.000 m, con isóbatas; la de 200 m va más marcada. Con esta tinta aparece la regla «Depth of the wreck», con un histograma de las 30.157 profundidades registradas, para quedarse solo con los pecios entre dos profundidades |
| **Surveyed** (antes *Soundings*) | esfuerzo de medición según el identificador de tipo de GEBCO (TID) | punteado: oscuro para ecosondas y multihaz, pálido para rejillas compiladas de origen no indicado, sin puntos donde el fondo está interpolado o estimado por gravimetría |
| **Wrecks per area** | los pecios visibles por 1.000 km², suavizados en pantalla; la leyenda dice a cuántos km a la escala actual | rayado de cinco clases desde 0,1: el trazo simple engrosa con cada clase y se cruza a partir de 100, con isolíneas por década. Sigue la leyenda, los años y cualquier lista abierta |
| **Undiscovered** (antes *Uncharted*) | el modelo regional de Unified: pecios probables nunca encontrados por 1.000 km² | puntos índigo cuyo tamaño crece con la estimación, con claves en 0,1 · 0,2 · 0,5 · 1 · 5 o más. La escala se ajusta a la distribución real (el 63 % del área está por debajo de 0,2), así que las diferencias regionales se ven. Las celdas H3 r3 se suavizan con un núcleo gaussiano de 70 km y se cortan en la costa |

Un clic (o un toque) en el agua, con cualquiera de las tintas activa, abre **«This spot in the sea»**. Usa las mismas figuras que el apartado «Where it lies» de la ficha: columna de agua con una cruz roja en lugar del barco («3,940 m to the seabed»), medición del fondo, pecios a menos de 10 km (que enlazan a su ficha y vuelven con «← Back to the spot at …») y la estimación del modelo para la zona.

La lectura insiste en que el modelo es un escenario descriptivo de su región y no una predicción para el lugar. Ninguna de estas medidas indica que un sitio sea peligroso: la densidad registra dónde hubo pérdidas notificadas, y el punteado registra dónde se ha medido.

### Leyenda

- **Kinds of vessel**: ocho entradas en dos columnas de cuatro, con su recuento. Las etiquetas que podrían confundir llevan una aclaración breve («Sail (rig unknown)», «Motor (steam or diesel)»). «Unknown (no name or type)» junta en una sola entrada los barcos con nombre pero sin tipo (un signo de interrogación al acercarse) y los pecios sin nombre (puntos), y se oculta o muestra de una vez. Un clic oculta o muestra la entrada y un doble clic la aísla.
- **Years of loss**: una regla grabada con el histograma de los 18.495 pecios fechados y dos punteros rojos. La carta, el recuento («Up to 1973 · 12,204 dated wrecks») y la zona sombreada cambian a cada movimiento del puntero, no al soltarlo. Una nota explica que los 57.875 pecios sin año solo aparecen con todos los años. Teclado: flechas, Re Pág/Av Pág, Inicio/Fin; doble clic para volver a todos los años.
- **Beneath the water**: las cuatro tintas, cada una con su muestra.

En ventanas bajas la leyenda nunca tapa el título ni el buscador: lo que no cabe se desplaza dentro de ella, con un fundido en el borde.

### How to read this chart

Una sola página en frases cortas: qué es la carta; seis pasos de uso; las clases de barco con su silueta y qué significa cada una (ship, barque, brig, schooner…); las cuatro tintas con su muestra, qué enseñan y de dónde salen; qué contiene la carta, con cifras reales; «Good to know» con los límites; y fuentes y licencias. El enlace «Sources and licences» del pie lleva directamente a las fuentes. Desaparece el enlace «Sources» del título, que llevaba a la misma página.

## Cobertura real

| Qué | Cuántos | Dónde se ve |
|---|---:|---|
| Registros (Core y fuentes añadidas) | 187.231 (145.464 + 41.767) | buscador, listas, fichas |
| Pecios con posición exacta en la carta | 76.370 | carta |
| Fichas con texto que se puede buscar | 91.485, 26.215 de ellas en la carta | ficha, búsqueda en textos |
| Viajes con ambos puertos identificados | 9.870 (5.830 de Core, 3.804 de Historic England) | carta de viaje, listas de puerto |
| Puertos del nomenclátor usados | 1.566 | buscador, listas |
| Pecios de la carta con año de pérdida | 18.495 | regla de años, franja de la ficha |
| Pecios de la carta con profundidad registrada | 30.157 | ficha, regla de Depth |
| Ventanas de sondeo con relieve y perfiles | 11.324 en 7.880 fichas | ficha («The seabed up close») |
| Lugares concurridos (H3 r5, ≥10 posiciones) | 1.567, con 33.761 pecios de la carta | ficha, lectura del mar |
| Celdas del modelo regional (H3 r3) | 31.123 | Undiscovered, ficha, lectura del mar |
| Fondo marino | 291 paquetes de teselas, niveles 0–6 | Depth, Surveyed |

## Fuentes añadidas de Unified

Core solo guarda observaciones con licencia abierta verificada. La carta añade las fuentes públicas del registro Unified que Core aún no incluye. Cada una se cita con su crédito y se respetan sus condiciones expresas y su precisión. Las fuentes públicas sin licencia indicada se presumen disponibles y se cita su procedencia.

| Fuente | Condiciones | Fichas nuevas | Qué añade |
|---|---|---:|---|
| Historic England, NMHR | OGL v3.0 declarada, sin verificar | 35.176 (14.604 con relato) | 3.804 viajes con ambos puertos; completa 1.295 pecios de Core, con 1.170 textos más y casco, causa, carga y viaje donde faltaban |
| MaSS (Países Bajos) | CC BY-SA 4.0, con autor | 2.556 (2.344 con relato) | relatos en inglés o en neerlandés (1.116, con resumen en inglés en 684) y el año de pérdida; completa 20 pecios |
| Riksantikvaren (Noruega) | NLOD 1.0 | 2.125 (1.706 con relato) | textos en noruego, con resumen en inglés en 475 |
| Oxford OXREP | pública, sin licencia | 1.040 (167 con relato) | periodo, carga y profundidad de pecios antiguos; completa 383 pecios de EMODnet y otros |
| Shom (Francia) | CC BY-SA 4.0 | 778 (169 en la carta) | 3.086 textos en francés y 218 relatos en 3.430 pecios de la carta; 248 profundidades, 96 esloras y 559 ventanas de relieve más |
| Wisconsin DNR, Bermudas, Florida MITS | públicas, sin licencia | 92 (80 en la carta) | sitios y datos de los Grandes Lagos, Bermudas y Florida |

**Cómo entran.** `build_atlas_view.py` elige los registros antes que los demás generadores:

- Un pecio de Core toma de una fuente añadida solo los valores que le faltan, y los atributos de un mismo grupo llegan juntos (por ejemplo, los dos puertos y su método). Nunca se sustituye un valor de Core. La única excepción es un relato que otra fuente repite y amplía: el texto más largo ocupa su lugar en 16 fichas.
- Un registro que solo existe en Unified entra si su fuente principal está admitida. Se borran los atributos que vienen de fuentes excluidas.
- Las posiciones no se mueven: solo se dibujan los sitios exactos.

**Reglas por fuente:**

- **Atributos que no se toman:**
  - de NMHR, el propietario, que suele ser una nacionalidad («English»), y el astillero, que suele ser un material («steel»);
  - del Shom y de Riksantikvaren, los atributos que Unified sacó de sus textos en francés o noruego (bandera, carga, propietario, astillero, casco). Suelen estar mal asignados, por ejemplo «LO 341 110 2002» como bandera. Sus textos se muestran completos y los recogen.
- **Tipos del Shom.** Se traducen al inglés con una tabla fija («Bateau à vapeur» → steamship). Un tipo que no está en la tabla se deja fuera, para que «débarquement» no se lea como «barque».
- **Notas del Shom.** Sus notas breves (fecha, causa, tipo) se cuentan desde 25 caracteres. Para las demás fuentes, un texto cuenta desde 80.
- **Lengua de MaSS.** Se decide en cada texto por sus palabras más frecuentes: 1.116 fichas tienen relato en neerlandés.
- **Puertos.** Se descartan los tramos que el registro retuvo por ambiguos y los puertos que en realidad son frases del texto («A FEW DAYS PREVIOUSLY», «REDUCE SAIL»). La regla vale para todas las fuentes.
- **CC BY-SA 4.0 (Shom y MaSS).** Ni sus textos ni los atributos que escriben con sus propias palabras (carga, causa secundaria, importancia histórica) entran en los archivos principales. Van en `data/details/sa*.js`, `data/plates/sapage*.js` y `words-sa.js`, que llevan la licencia, la fuente y la adaptación. La ficha los une al abrirse. `check_collections.py` comprueba que ninguno de sus 3.789 pasajes largos aparece en otro archivo, salvo si también lo publica una fuente abierta.

**Fuentes que quedan fuera**, con el motivo, en la ayuda:

- VLIZ: pide contacto antes de usar una capa.
- Japan Coast Guard: la reproducción necesita autorización.
- Michigan DNR: sus condiciones incluyen una cláusula de indemnización.
- IDE Galicia: sus dos licencias publicadas se contradicen.

## Generar los datos

Los generadores se ejecutan desde la raíz del repositorio con el intérprete del [entorno de análisis](../pipeline/phase1b/README.md). Necesitan PyArrow, NumPy, SciPy, Pillow y H3.

```bash
umask 077
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/web/tools"
cache="$PWD/_local/wreck-atlas-web-cache"
"$PYTHON" web/tools/build_atlas_view.py               # primero: los registros de la carta
"$PYTHON" web/tools/build_world_coast.py --cache "$cache"
"$PYTHON" web/tools/build_world_data.py  --cache "$cache"
"$PYTHON" web/tools/build_sea_floor.py   --cache "$cache"
"$PYTHON" web/tools/build_collections.py            # --keep-surfaces reutiliza los relieves
"$PYTHON" web/tools/check_collections.py
```

- **`build_atlas_view.py`** lee `data/processed/core` y `data/processed/unified`. Escribe la selección en una caché fuera de `web/` (`$TMPDIR/wreck-atlas-web-cache/view`, o `WA_VIEW`): registros, observaciones, ventanas de relieve, celdas, créditos y `added.json`, con lo que aporta cada fuente. Las reglas por fuente están en `tools/viewkit.py`.
- **`build_world_coast.py`** lee las rejillas GEBCO 2026 (elevación y TID, 15″) de `data/raw/spatial/gebco_2026/`. La primera vez las descomprime en la caché, unos 15 GiB. Escribe en `web/data/coast/` la pirámide de cobertura de tierra (niveles 0 a 9, 256 px).
- **`build_world_data.py`** lee la selección (`globalwrecks`, `observations`), los puertos y el resumen de Core, los mares de Natural Earth, GeoNames y la máscara de tierra. Escribe:
  - `wrecks.js`, con las columnas de los 76.370 pecios;
  - `meta.js`, con mares, poblaciones, fuentes y cifras;
  - `details/d*.js`, con las fichas en grupos de 256, y `details/sa*.js`, con lo que es CC BY-SA.

  Los textos de `featured_world.json` se comprueban palabra por palabra contra su registro y se incorporan a la ficha de su barco.
- **`build_sea_floor.py`** lee GEBCO, la máscara de tierra y `data/processed/analysis/ocean/ocean_h3_r3_lgcp.parquet`. Escribe en `web/data/sea/`:
  - las teselas RGBA de profundidad, medición directa, rejilla compilada y proporción de agua;
  - `model.js`, la superficie suavizada del modelo, de 2048 × 2048;
  - `cells.js`, las celdas del modelo para la lectura del mar.

  `--skip-tiles` rehace solo el modelo.
- **`build_collections.py`** escribe en `web/data/plates/`:
  - `index.js`, con una fila por registro, los lugares concurridos y el nomenclátor de puertos;
  - `page*.js`, con los campos adicionales;
  - `words.js`, con los textos para buscar en ellos (`words-sa.js` y `sapage*.js` guardan aparte lo que es CC BY-SA);
  - `bed*.js` y `relief/`, con los sondeos (las miniaturas ya no se muestran: el relieve se dibuja en la ficha);
  - `places.js`, `abyss.js` y `credits.js`.

  El navegador contrasta la huella SHA-256 del orden de los identificadores al abrir el índice.
- **`check_collections.py`** decodifica lo que recibe el navegador y lo concilia con la selección: los 187.231 registros, la pertenencia a la carta, los textos de cada ficha, los 823 enlaces multimedia, los lugares concurridos, el nomenclátor, los paquetes del fondo, los intervalos del modelo (q05 ≤ estimación ≤ q95), las 11.324 mallas y la separación de los textos CC BY-SA.

Todo se escribe con permisos solo para el propietario. Ningún generador lee `data/restricted/`.

## Uso

- **Moverse.** Se puede:
  - arrastrar, con inercia;
  - usar la rueda o pellizcar;
  - hacer doble clic o doble toque;
  - pulsar los botones + y −, las teclas + y − o las flechas.

  ↺ y la tecla 0 vuelven al mundo.
- **Elegir.** Un clic o un toque en un barco abre su ficha. Se cierra con ×, con Escape o tocando el agua: el primer toque cierra lo que está abierto y, con una tinta activa, el siguiente lee el mar.
- **Filtrar.**
  - Un clic en la leyenda alterna una clase y un doble clic la aísla.
  - El extremo izquierdo del periodo incluye lo anterior a 1500.
  - Los registros sin fecha solo aparecen con todos los años.
- Con «reducir movimiento» activo en el sistema no hay animaciones ni inercia.
- **Escritorio**: el título, el buscador y «How to read this chart» quedan arriba a la izquierda, la leyenda abajo a la izquierda y el panel a la derecha. **Menos de 760 px**: el título va en una línea con la pista «Tap a dot to read its story · pinch to zoom» (desaparece tras abrir la primera ficha), hay una botonera con «Legend» y «How to read», y el panel es una hoja inferior que se arrastra por el asa.

## Salvaguardas

- **Qué se dibuja.** Solo los sitios `wreck_site` con `has_exact_coords`, de Core y de las fuentes añadidas (249 nuevos: 169 del Shom, 76 de Wisconsin y 4 de Bermudas). Las posiciones se redondean a 0,001° (unos 100 m). No se muestran anomalías ni candidatos sin cartografiar ([protocolo ético](../docs/PROTOCOLO_ETICO_Y_LEGAL.md)).
- **Fuentes.**
  - Pecios: las fuentes de licencia abierta verificada de Core y las fuentes añadidas de Unified, cada una con sus condiciones. Cada texto dice su licencia y si está declarada sin verificar o no consta.
  - Costa, profundidad y sondeos: GEBCO 2026 (dominio público, con atribución).
  - Mares: Natural Earth.
  - Poblaciones: GeoNames (CC BY 4.0).
  - Modelo: análisis Unified de la entrega 1B.
- **Textos y enlaces.** Los textos de los datos se escriben con `textContent` o `fillText`. No hay peticiones automáticas a terceros. Los derechos de los 823 activos multimedia enlazados son independientes de los de Core.
- **No sirve para navegar.** La carta lo advierte en «How to read this chart», en cada ficha y en los créditos.

## Pruebas

Las pruebas necesitan Node, Playwright, Chrome y WebKit, y se ejecutan desde la raíz:

```bash
PLAYWRIGHT_PATH=… node web/tools/test_atlas.cjs ch           # Chrome, 1440 × 900 y 390 × 844
PLAYWRIGHT_PATH=… WEBKIT_PATH=… node web/tools/test_atlas.cjs wk
```

Con `PAGES=1` se prueba la carpeta de publicación, incluida la copia de citas y los enlaces permanentes de las fichas. Con un ancho como tercer argumento se prueba una sola disposición. `SHOTS=<dir>` guarda una captura de cada paso. Cada recorrido comprueba:

- la carga perezosa: sin archivo ni fondo marino al abrir; sin historias, pestañas, enlace «Sources» ni diálogos;
- las cuatro tintas con sus nombres (Depth, Surveyed, Wrecks per area, Undiscovered): clave, frase, segundo clic y coste mediano de `frameOnce` por debajo de 80 ms;
- la regla de años: en escritorio, el recuento cambia en cada paso del arrastre antes de soltar; el recuento coincide con los pecios dibujados;
- la regla de profundidad con teclado: los recuentos coinciden con los pecios dibujados y el filtro solo actúa con Depth;
- «This spot in the sea» en mar abierto (figuras y frases) y junto a Cornualles, con un vecino que abre su ficha y la vuelta al punto;
- el Titanic: ficha completa en una página (fecha, viaje, profundidad, vecinos, estimación, eslora, seis figuras), sin «Read the sea around it» ni «List them», y el viaje en la carta grande;
- Southampton desde el buscador: lista con «Leaving here», «Most details first» y vuelta a la última entrada;
- los dos Sydney, la paginación de nombres compartidos, la búsqueda por identificador («Unnamed wreck», «Not on the map…») y por palabras, y un documento que no mueve la carta;
- el relieve dentro de la ficha (superficie, corte, clave, anillo rojo), el lugar concurrido contado en la ficha y el cambio de corte a norte–sur;
- las fuentes añadidas: Gier (MaSS: año del nombre, autor, CC BY-SA, títulos separados y referencias plegadas), Bay of Panama (NMHR: periodo en vez de año, viaje y sin «Owner»), Ancona 3 (OXREP: periodo romano y un solo texto en lugar de dos casi iguales), Rutenfjell (Shom: texto en francés con resumen y licencia) y Klungerholmen (Riksantikvaren, NLOD);
- «How to read this chart»: pasos, clases, las cuatro muestras, todas las cifras de cobertura y el salto a las fuentes desde el pie.

La prueba local falla ante errores de página o cualquier petición HTTP.

Tras el despliegue, con la misma edición en `web/dist/`, ejecutar `node web/tools/test_pages.cjs` con Playwright y Chrome. Comprueba la web pública sin sesión, el portapapeles, once archivos en origen, una ficha con viaje, un documento sin posición, los créditos de licencia compartida y las dos secciones de un sondeo. El navegador de prueba solo admite peticiones al atlas.

## Estructura

```
index.html                 marcado, símbolos de los barcos y rosa de los vientos en SVG
css/atlas.css              maquetación, tintas, disposiciones compacta y de hoja inferior
css/plates.css             listas, fichas, figuras, carta de viaje, «Beneath the water» y relieve en la ficha
css/fonts.css              IM FELL incrustada (tools/make_assets.py)
js/coast.js                pirámide de costa y campos de distancia en trabajadores
js/seafloor.js             teselas del fondo y superficie del modelo, en trabajadores
js/render.js               WebGL 2: costa, cuatro tintas del fondo y pecios instanciados
js/voyage.js               carta del último viaje con costa local
js/figures.js              figuras de la ficha: historia, columna de agua, medición, vecinos, estimación y eslora
js/archive.js              lectura bajo demanda del archivo, listas, puertos y fichas de archivo
js/soundings.js            relieve WebGL dentro de la ficha, planta y corte métrico
js/atlas.js                cámara, gestos, rótulos, leyenda y reglas, buscador, ficha, lectura del mar y ayuda
tools/build_atlas_view.py    registros de la carta: Core y las fuentes añadidas de Unified
tools/viewkit.py             fuentes añadidas, condiciones, lenguas y reglas por fuente
tools/build_world_coast.py   costa desde GEBCO 2026
tools/build_world_data.py    pecios, fichas, mares y poblaciones
tools/build_sea_floor.py     profundidad, sondeos y modelo regional
tools/build_collections.py   archivo, textos, sondeos, lugares concurridos y puertos
tools/check_collections.py   conciliación con la selección y separación de lo CC BY-SA
tools/pages.py               publicación de archivos verificados desde la entrega privada
tools/test_atlas.cjs         recorridos desde disco en Chrome y WebKit
tools/test_pages.cjs         comprobación de la edición pública en Chrome
tools/featured_world.json    textos escogidos que se incorporan a la ficha de su barco
tools/recordkit.py, textkit.py   nombres, fechas, clases y frases de los registros
tools/make_assets.py       papel y tipografías
```

## Limitaciones

- **Registros imprecisos.** Los 110.861 registros sin sitio exacto (posiciones representativas, eventos, documentos, restos sin localizar) solo se leen en el archivo. No se dibujan ni se aproximan en la carta.
- **Costa.** Procede de una rejilla de 15″ (unos 460 m). Al máximo zoom se ve redondeada y algunos pecios de puerto pueden quedar sobre tierra dibujada.
  - GEBCO rellena los pólderes neerlandeses; el generador los dibuja como tierra.
  - Los lagos solo aparecen donde GEBCO tiene batimetría.
- **Fondo marino.**
  - Se remuestrea a unos 2,4 km en el ecuador (nivel 6). Al acercarse se amplía sin ganar detalle.
  - Mientras carga una tesela se ve la de menor detalle.
  - La profundidad de la lectura del mar es la del píxel y puede diferir de la profundidad registrada en la ficha, que además puede usar otra referencia vertical.
- **Densidad.** Cuenta pérdidas registradas y notificadas, que dependen de la intensidad de los levantamientos, de las fuentes y de la época. No mide peligro.
- **Modelo.** Es un escenario descriptivo por regiones, con intervalos amplios. No predice pecios concretos ni lugares.
  - Las celdas de unos 12.000 km² se suavizan a 70 km, así que no resuelve detalles más finos que eso.
  - Cada región oceánica tiene su propio modelo. Donde dos se tocan puede verse una costura, por ejemplo frente a África occidental, donde el modelo vecino tiene intervalos más amplios y la trama se aclara.
  - Donde no hay modelo, la tinta se interrumpe.
- **Fuentes añadidas.**
  - La licencia de Historic England está declarada en sus registros, pero las condiciones de Heritage Gateway aún no se han verificado. OXREP y las fuentes de Wisconsin, Bermudas y Florida se presumen disponibles porque son públicas, sin licencia indicada.
  - Historic England registra muchas pérdidas solo por periodo, y periodos muy amplios («post-medieval», de 1540 a 1901). Algunos de sus textos dan el año («Remains of 1891 wreck»), pero solo 240 siguen ese patrón y no se extrae.
  - Los resúmenes en inglés de textos en otras lenguas los escribió un ordenador y pueden tener errores.
  - Las 559 ventanas de relieve que aporta el Shom se suman a pecios que ya tenían relieve: el número de fichas con relieve no cambia.
- **Puertos.** Los nombres sin identificador solo se unen a un puerto cuando el nombre corresponde a uno solo. Los nombres ambiguos quedan como texto («place not identified»).
- **Viajes.** Las escalas son las previstas y las líneas son esquemáticas.
- **Teléfono.** A escala mundial casi cualquier toque cae sobre un pecio. Para leer el mar hay que acercarse. En una ficha, «Where it lies» ya da la misma lectura del lugar del pecio.
- **Fechas.** Solo 18.495 de los 76.370 pecios de la carta tienen año. Al estrechar el periodo desaparecen los que no lo tienen; la leyenda lo dice.
- **Figuras.** La columna de agua usa la profundidad registrada o, si falta, la de GEBCO para ese píxel. La rosa cuenta solo pecios de la carta. La estimación es la de la celda del modelo más cercana, no la del punto.
- **Idioma.** Nombres de mares y poblaciones en inglés o en la forma de GeoNames. Algunos campos conservan las irregularidades del registro original, y los campos extraídos automáticamente pueden contener errores.
- **Navegadores probados.** Chrome y WebKit, en escritorio y móvil emulado. Quedan por probar Safari, Firefox y un teléfono físico.
