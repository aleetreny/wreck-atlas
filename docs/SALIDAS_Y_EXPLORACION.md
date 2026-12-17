# WreckAtlas · El viaje que quedó a medias

**Nota editorial anterior a la [primera edición pública](https://aleetreny.github.io/wreck-atlas/).** La pregunta de entrada es «¿Adónde iba este barco?». La pregunta que queda al salir es «¿Cuántas historias se pierden si solo miro el mapa?». Esta nota propone contenido y acciones. La estética y el diseño quedan abiertos.

## Qué tomaría de tus otros atlas

| Referencia | Lo que hace el visitante | Qué aprovecharía en WreckAtlas |
|---|---|---|
| [Pharos Atlas](https://aleetreny.github.io/pharos-atlas/) | Escoge una luz, reconoce su ritmo y comprueba hasta dónde alcanzaría al cambiar la visibilidad. | Una acción física por barco. Pasar de la superficie a un corte medido del fondo. |
| [Flags, Year by Year](https://aleetreny.github.io/Computational-Vexillology/) | Cambia de año y reconoce qué ha cambiado en un mapa que ya entiende. | Mantener el lugar y cambiar la pregunta. ¿Qué pérdidas se documentaron en esta época? ¿Cuáles tienen posición conocida? |
| [Fireline Atlas](https://fireline-atlas.pages.dev/) | Sigue un incendio y contrasta lo que cada sensor pudo ver en cada momento. | Dejar que el visitante compare el relato del viaje, la ficha hidrográfica y el sondeo. Aclarar la fecha y el alcance de cada evidencia. |

Una diferencia decisiva es que un naufragio puede tener una historia muy precisa y ninguna posición fiable. Ese caso merece aparecer en el atlas. Es una buena razón para empezar por puertos además de costas.

## Los primeros noventa segundos

1. **Elegir.** Una carta mundial basta para entrar. Tocar una costa abre un caso con historia, o se puede buscar un puerto o un barco. Si el visitante no sabe por dónde empezar, basta una invitación a seguir un viaje. Los recuentos regionales solo usan sitios cartografiables permitidos. Los relatos sin posición siguen accesibles desde el archivo.
2. **Salir de Liverpool.** El Tayleur zarpó el 19 de enero de 1854 rumbo a Melbourne. Se perdió junto a Irlanda. El destino al otro lado del planeta da sentido a lo poco que duró el viaje. El atlas conoce los extremos y el lugar de pérdida. Con esos tres hechos no se puede trazar la navegación real. [Relato de la Universidad de Liverpool](https://www.liverpool.ac.uk/~cmi/books/emigrant/tayleur.html) y [catálogo de Greenwich](https://www.rmg.co.uk/collections/library/rmgl-126571).
3. **Descender.** La misma historia continúa en un perfil de INFOMAR. Se midió un 58,7 % de la ventana elegida. Dejar las lagunas visibles. Cambiar de eje permite leer un relieve distinto sin atribuir automáticamente una forma al barco. El archivo da 76,2 m de eslora según UKHO y 71 m según INFOMAR. Conservar ambas cifras y su procedencia. Se desconoce si se midió lo mismo.
4. **Decidir por dónde seguir.** Elegir Liverpool lleva al Queen Victoria, que iba a Dublín un año antes, según la [crónica de The Irish Times](https://www.irishtimes.com/news/raising-history-up-from-the-depths-1.695373). Seguir la conexión Liverpool–Dublín lleva al Marlay, perdido en 1902. Elegir Melbourne lleva al Cheviot, que salía de Hobart el mismo año que el Tayleur. Un lugar o una fecha bastan para hilar una visita sin volver al inicio. Conservar el caso, la pregunta y el punto de retorno al compartir el enlace.

Los últimos tres enlaces son propuestas basadas en el catálogo. Revisar sus fuentes antes de convertirlos en relato firmado. En Core hay 139 viajes con salida normalizada en Liverpool y sitio clasificado como exacto, hacia 71 destinos. Trece cuentan además con multihaz suficiente. El nombre actual de un puerto puede designar un complejo o una ciudad.

## Qué hace posible la exploración libre

He comprobado el grafo de puertos. En los 4.169 viajes de Core con sitio exacto, 4.129 están conectados entre sí por cadenas de puertos compartidos. En la selección más exigente con fondo medido todavía se enlazan 112 de 127. Para esta comprobación permito saltar entre dos viajes por cualquier extremo. Cada buque conserva la dirección original de su viaje. Compartir puerto no supone que hubiera transbordo, encuentro o simultaneidad.

Eso permite un reto concreto. **¿Se puede ir de Bilbao a Melbourne con dos historias?** El Heathmore salió de Bilbao hacia Londres en 1897. En Londres se puede saltar al British Commerce, que iba a Melbourne en 1883. La fuente de ambos pares es el relato hidrográfico UKHO. El salto hacia atrás en el tiempo deja claro que se está recorriendo un archivo. Después se puede saltar por Melbourne al Tayleur y de ahí a Liverpool.

He preparado cinco recorridos en `data/deposits/1.0.0/editorial/pilot.csv`. Son trece barcos distintos y una repetición intencionada, el Cheviot. La columna via indica el puerto compartido, comprobado por identificador. Sirven para revisión editorial antes de hacerlos públicos.

| Pregunta del recorrido | Barcos enlazados |
|---|---|
| ¿Cómo se pasa de Dublín a Hobart? | Marlay, Queen Victoria, Tayleur, Cheviot y Tasman |
| ¿Cuándo se convierte el destino de un barco en la salida de otro? | SS Brisbane y Booya, por Darwin |
| ¿Cómo conecta Amberes un viaje de 1968 con otro de 1911? | Marco y Redwood |
| ¿Qué conecta Gales con Limerick pasando por Hamburgo? | Hohenlinden y Premier |
| ¿Se puede llegar a la misma historia desde otro continente? | Bulli, Lady Mildred y Cheviot, pasando por Newcastle y Melbourne |

El 80 % de las ventanas editoriales elegidas procede de INFOMAR (102 de 127). Un sorteo uniforme sobre esa lista parecería una visita a Irlanda. Alternaría regiones y admitiría historias sin sondeo para que las demás costas tengan presencia, con material adecuado a lo que se conoce. La actividad perdería el sentido si se rellenaran los huecos con una recreación presentada como medida.

## Cuánto hay para jugar

- **El puerto que faltaba.** Antes de revelar el destino, elegir entre puertos documentados para el mismo origen y periodo. Al final explicar la pista y consultar la ficha. Ofrecer esta actividad solo en pares de viaje revisados. Omitir datos de víctimas como elemento de juego.
- **Misma costa, dos épocas.** Conservar el lugar y cambiar la época de las pérdidas. Una segunda acción permite distinguir fechas de archivo y mediciones posteriores. La fecha de detección administrativa puede coincidir con la pérdida. Evitar simular una expedición a partir de ese campo.
- **Leer el fondo.** Diferenciar relieve medido y huecos. Comparar la anchura en metros de dos cortes y preguntar qué sostienen de verdad. Se puede acertar respondiendo «no se sabe». Un perfil no equivale a un escaneo tridimensional del casco.
- **La columna abisal.** Al abrir un caso con profundidad, situarlo dentro de una escala común de 0 a 6.895 m. La columna calcula la presión idealizada por metro. No implica que haya sitios documentados en todo el intervalo. Antes de comparar, distinguir profundidad mínima sobre un obstáculo, fondo y datum.
- **El archivo que falta en el mapa.** Proponer una predicción sobre dos épocas antes de alternar las fichas fechadas con las localizadas. Las fichas sin posición se cuentan en su inventario y jamás se sitúan sobre un centroide inventado. La observación y la incertidumbre del modelo espacial deben poder consultarse por separado.

Empezaría con una docena de casos tras revisar los enlaces, con varios puertos, siglos y calidades de evidencia. Cada caso necesita al menos una conexión posterior, una fuente legible y una decisión de derechos para cada activo. Ofrecer las capas analíticas bajo demanda. Guardar para más adelante los retos, las escenas tridimensionales externas y los cruces con faros, que exigirían vigencia histórica y posición verificada de la luz.

## Material para empezar

El [contrato](FRONTEND_DATA_CONTRACT.md) describe el backend del ensayo previo a la interfaz. La [selección reproducible](../pipeline/editorial_cases.py) genera `data/deposits/1.0.0/editorial/voyages.csv` para curación interna. Exige un sitio Core exacto, nombre, año filtrable, dos puertos y un recorte multihaz con centro de catálogo exacto y al menos la mitad de los píxeles medidos. La ventana se elige prefiriendo el ancla. Los totales proceden del corte 1B.

- 127 candidatos editoriales entre 1804 y 1983, 10 con identidad matizada. 126 disponen de ventana admisible sobre la propia ancla. 76 tienen profundidad de catálogo.
- 42 tienen enlace a imagen y 28 a imagen y modelo 3D. En estos casos concretos el catálogo no registra términos de reutilización del activo. Partir del perfil propio y verificar la licencia antes de incorporar cualquier archivo externo.
- 101 aparecen en el complemento de perfiles. Solo en 51 coincide el registro de la ventana editorial con el elegido por el complemento. Para superponer evidencias, exigir también la misma superficie y muestreo. Si no coinciden, tratarlas como observaciones diferentes.

El catálogo interno Unified contiene 208.094 entidades de 48 fuentes, de las que 130.463 son sitios. Hay 13.512 fichas de nivel Museo, 9.886 pares de puertos, 4.290 con sitio exacto, y 11.659 recortes de 8.104 entidades. Las obligaciones de derechos son heterogéneas. La primera selección usa [Core](../pipeline/deposit/START_HERE.md) para reducir dependencias. Un barco documentado no equivale a un barco localizado, y un barco localizado no equivale a una forma visible en el fondo.

## El resultado que pondría a prueba

Al comparar dos periodos de cincuenta años en los registros fechados de Core, la historia cambia al filtrar por localización.

| Inventario | Todas 1850–1899 | Todas 1900–1949 | Localizadas 1850–1899 | Localizadas 1900–1949 |
|---|---:|---:|---:|---:|
| WIID, Irlanda | 6.277 | 2.642 | 347 | 648 |
| AUCHD, Australasia | 2.874 | 1.921 | 346 | 399 |

La comparación toma una fila por observación de la fuente, con el año indicado por el inventario y previo al enriquecimiento. WIID exige posición consignada. En AUCHD se usa el estado de localización del registro, ya que existen puntos de referencia sin ubicación confirmada. Ambas exportaciones originales conservan la inversión. La magnitud cambia mucho en Irlanda porque hay exclusiones de procedencia, especialmente en los registros posteriores. Los originales irlandeses dan 355 de 6.285 y 1.315 de 3.318. Ver la [práctica](../pipeline/deposit/CLASSROOM.md).

Al retirar 1914–1918 y 1939–1945 y los mismos intervalos cincuenta años antes, las fichas localizadas pasan de 254 a 209 en Irlanda y de 265 a 296 en Australasia. La inversión de recuentos desaparece en Irlanda y persiste en Australasia. Esas exclusiones también cambian la composición de las flotas.

Una exploración posterior desplaza el comienzo del segundo periodo de 1880 a 1920, año por año. En los 41 cortes, la proporción localizada es mayor en el periodo reciente en los dos inventarios. La inversión de recuentos ocurre en 38 cortes irlandeses y 20 australasianos. Las cifras se reproducen en los originales y en Core. Las ventanas solapan y se escogieron después de ver los datos. No son 41 réplicas independientes. Véase `data/deposits/1.0.0/editorial/windows.csv`. Este análisis adicional queda fuera del depósito 1.0.0.

## Qué salida merece cada evidencia

1. **Ahora, un recurso de datos con una práctica reproducible.** Historiadores y periodistas pueden recorrer las fuentes y discutir discrepancias. Docentes pueden enseñar selección de muestra con CSV. Analistas SIG disponen de polígonos agregados y Parquet. Museos pueden reutilizar la práctica de archivo y relieve. Los perfiles se entregan sin georreferencias de sitio. La edición no redistribuye textos, modelos ni fotos de terceros.
2. **Como pieza divulgativa, qué se pierde al pedir una coordenada.** La [cartografía de Hotham](https://tristanhotham.com/data/world-shipwrecks/) y el [visor irlandés](https://www.archaeology.ie/advice-and-support/locate-a-monument-or-wreck/wreck-viewer/) ya distinguen coberturas. La oportunidad es dejar que cualquiera pruebe la inversión y sus límites sobre dos fuentes distintas.
3. **Como investigación, fijar el contraste antes de ensayar una tercera jurisdicción.** Elegir un registro con pérdidas localizadas y sin localizar del mismo universo. Definir años y reglas de inclusión por adelantado, estratificar por tipo de barco y periodo bélico, y revisar errores de fecha o posición en una muestra humana. Separar efecto del catálogo y del filtrado de licencias. Si el patrón se sostiene, habría una contribución sobre cómo se escribe historia marítima con mapas. Un descriptor de datos tiene sentido tras la validación humana de enlaces y extracción.
4. **En visión, mantener el banco de pruebas.** Ya hay [trabajo de detección con topografía y aprendizaje automático](https://www.sciencedirect.com/science/article/pii/S0305440325001463). El valor específico aquí es medir lo que se recupera al limitar la carga de revisión sobre fondo continuo. La combinación recupera 249 de 1.242 referencias frente a 237 del método físico a 100 falsos positivos aparentes por 1.000 km². La mejora no demuestra superioridad general. La prueba temporal estricta del modelo espacial tampoco permite validar predicciones de nuevos hallazgos. [Auditoría completa](../research/audits/FINAL_COMPLETENESS_AUDIT.md).
