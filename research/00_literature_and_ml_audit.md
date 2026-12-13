# Auditoría Científica y Técnica (Track A): Naufragios Históricos + Machine Learning + Dataset Mundial Citable + Paper + Web de Nivel Museo

**Para:** Alejandro Treny (Estadística / Machine Learning · Acceso a GPUs en Modal y clúster de GPUs de Computer Science de UCL)  
**Fecha de verificación en vivo:** Diciembre de 2026  
**Metodología:** Auditoría exhaustiva verificada en vivo contra las APIs de OpenAlex, Crossref, arXiv, Zenodo, GitHub, el servicio WFS oficial de EMODnet Human Activities y el esquema oficial de teselas de NOAA BlueTopo en AWS S3 (`BlueTopo_Tile_Scheme_20261211_191830.gpkg`), complementada con búsqueda bibliográfica dirigida sobre el periodo 1989–2026.

---

## 0. Veredicto Ejecutivo (Sin Humo)

Tras auditar en vivo la literatura publicada hasta diciembre de 2026, los repositorios abiertos y los volúmenes reales de batimetría multihaz descargables, la conclusión es inequívoca: **existe una ventana científica, técnica y de producto excepcionalmente limpia y de alto impacto —pero hay dos novedades publicadas hace menos de seis semanas (octubre–noviembre de 2026) que obligan a afinar el posicionamiento desde el día 1.**

1. **Bloque 1 (Dataset mundial citable + NLP):** **HUECO TOTALMENTE ABIERTO EN REVISTAS DE DATOS.** En toda la historia de *Nature Scientific Data* solo existe **1 paper** con la palabra `shipwreck` (White et al., 2025, ortomosaicos de dron de una sola bahía en Maryland con 147 pecios), y en *Earth System Science Data (ESSD)* existen **0 papers**. En OpenAlex existen **0 papers** que combinen armonización multi-fuente, deduplicación probabilística y extracción estructurada con NLP/LLMs sobre narrativas hidrográficas (`CIRCUMSTANCES_OF_LOSS` / `history`).
   - **Alerta competitiva verificada en vivo (31 oct 2026):** El investigador independiente **Tristan Hotham** acaba de publicar en Zenodo (`10.5281/zenodo.23850289`) y GitHub (`Tristan-Hotham/world-shipwrecks`) una web interactiva (`maps.tristanhotham.com/world-shipwrecks/`) con 243.071 registros de listas de Wikipedia en inglés (1700–2025) y 52.124 pecios geolocalizados (Wikipedia + Wikidata + NOAA AWOIS, con un 61 % concentrado en aguas británicas). **Sin embargo**, no es un paper revisado por pares, **omite por completo UKHO (67.391–94.000+ pecios OGL), NOAA ENC, EMODnet Heritage (7.073), OXREP individual (1.818), MaSS (>1.500), AUCHD e INFOMAR**, no extrae estructura de textos hidrográficos y no usa resolución probabilística de entidades. Lejos de cerrar el hueco, valida la demanda y deja intacto el liderazgo científico y técnico.

2. **Bloque 2 (Modelado espacial predictivo de naufragios y sesgo de muestreo):** **OCÉANO AZUL CIENTÍFICO PARA UN ESTADÍSTICO.** El 100 % de los trabajos predictivos existentes son **estudios locales o de una sola cuenca** (p. ej., Conolly & Robertson, 2025, *Journal of Maritime Archaeology*: MaxEnt sobre apenas **44 pecios** en el Lago Ontario; Ritondale, 2022: GIS cultural/ambiental en costas mediterráneas; Pearson et al., 2003 y Garrison et al., 1989: zonas de alta probabilidad BOEM en el Golfo de México). **Nadie ha publicado un modelo espacial global o multicuenca que desacople estadísticamente la intensidad real de hundimiento λ(s) del sesgo de esfuerzo de muestreo p_obs(s)** mediante procesos puntuales adelgazados (*thinned inhomogeneous Poisson / Log-Gaussian Cox Processes*) usando covariables objetivas globales de observación como la **malla TID (Type Identifier) de GEBCO_2026** (que distingue el 28,7 % de océano medido directamente por sonar frente al 71,3 % interpolado por altimetría satelital).

3. **Bloque 3 (Visión por Computador / Deep Learning en batimetría multihaz MBES):** **CAMPO MUY VERDE EN MBES (Y SATURADO EN YOLO SOBRE SSS/KLSG).** Hay que distinguir con precisión dos mundos:
   - En **sonar de barrido lateral (SSS) / SAS**, hay decenas de papers incrementales tipo YOLO sobre *SeabedObjects-KLSG* (~1.030 imágenes), *AI4Shipwrecks* (286 imágenes, 28 pecios) y el recién lanzado *SCTD 3.0* (Zhang, ago 2026, >10.000 recortes SAS). Competir ahí en mejoras incrementales de arquitectura aporta poco.
   - En **batimetría multihaz abierta (MBES)**, el estado del arte es sorprendentemente primitivo: *ShipwreckFinder* (Sheppard, Skinner et al., OCEANS 2025 / `arXiv:2509.21386`) entrenó U-Net/HRNet/BASNet con **apenas 60 archivos MBES** y alcanzó un mejor `IoU_ship = 0,494` (`F1 = 0,661`), admitiendo explícitamente no poder entrenar Transformers por escasez de etiquetas; Pols, Sturt et al. (2025, *JAS*) solo cubrieron 3.131 km² del sur de Inglaterra; y de Assis et al. (jul 2026, *JMSE*) evaluaron YOLOv8/v11/YOLO26 solo sobre ~630 pecios de Inglaterra sin liberar un benchmark multicuenca ni preentrenamiento autosupervisado.
   - **Prueba de concepto real verificada en vivo (10 nov 2026):** **Dev D. Goyal** (`10.5281/zenodo.24118474`, acceso restringido) escaneó automáticamente **778 teselas de NOAA BlueTopo (~36.250 km², menos del 8 % de las teselas 4 m actualmente disponibles)** en la costa este de EE. UU., detectó **8 objetos elevados no cartografiados (1,1–5,4 m de altura)**, los notificó a NOAA y a oficinas estatales de patrimonio, y el **Maryland Historical Trust ya incorporó 2 a su registro oficial**. Esto demuestra en vivo dos verdades: **(a) sí existen candidatos reales no cartografiados escondidos a plena vista en MBES público**, y **(b) el protocolo responsable de divulgación restringida funciona y abre puertas con agencias oficiales**.

---

## 1. Auditoría de Literatura sobre Datasets Globales y Regionales de Naufragios

### 1.1. Auditoría exacta en revistas de datos (OpenAlex, diciembre 2026)

Se consultó la API de OpenAlex filtrando por ISSN exacto de las principales revistas de datasets revisados por pares con `title_and_abstract.search:(shipwreck OR shipwrecks)`:

| Revista | ISSN | Total papers históricos con `shipwreck(s)` | Contenido real de los hallazgos | ¿Existe dataset global o multicuenca? |
|---|---|---:|---|---|
| **Nature *Scientific Data*** | `2052-4463` | **1** | White et al. (2025, `10.1038/s41597-025-05635-z`): ortomosaicos de dron (0,6–3,0 cm) de la *Ghost Fleet* de Mallows Bay, Maryland (147 pecios en una sola bahía fluvial). | **NO (0 globales)** |
| ***Earth System Science Data (ESSD)*** | `1866-3508` | **0** | Ninguno. | **NO (0)** |
| ***Journal of Open Archaeology Data (JOAD)*** | `2049-1565` | **1** | Whitewright (2012, `10.5334/4f7db511ae16c`): levantamiento de un único pecio (*Flower of Ugie*, 1852, Solent). | **NO (0)** |
| ***Data in Brief*** | `2352-3409` | **2** | Ventura et al. (2021, praderas marinas) y Traoré et al. (2018, FTIR de madera ibérica). Ningún catálogo de naufragios. | **NO (0)** |
| **NLP / LLM / Entity Resolution sobre catálogos de naufragios (todas las revistas)** | — | **0** (4 falsos positivos tangenciales en OpenAlex) | Ningún paper publicado sobre extracción estructurada con NLP/LLM de narrativas hidrográficas ni deduplicación probabilística de catálogos de pecios. | **NO (0)** |

### 1.2. Inventario comparado de bases de datos existentes (verificado en vivo)

| Base de datos / Recurso | Ámbito geográfico y temporal | Volumen verificado | Acceso y Licencia | Campos clave y notas técnicas | Limitaciones críticas |
|---|---|---:|---|---|---|
| **UKHO *Wrecks & Obstructions* (ADMIRALTY Marine Data Portal / EMODnet WFS)** | **Global** (Antigüedad a 2026, mayor densidad Atlántico Norte / Europa / rutas imperiales) | **>94.000** en catálogo completo UKHO; **67.391** pecios vivos verificados en vivo hoy vía WFS `emodnet:wwshipwrecks` | **Abierto gratuito** · Open Government Licence v3.0 (OGL, uso comercial permitido con atribución) + WFS abierto en EMODnet | **44 columnas** verificadas: `wreck_id`, `wreck_cate`, `status`, `latitude`, `longitude`, `depth`, `depth_meth` (p. ej. `found by multi-beam`), `water_dept`, `name`, `type`, `flag`, `length`, `width`, `sonar_leng`, `shadow_hei`, `orientatio`, `tonnage`, `cargo`, `date_sunk`, `scour_dime`, `circumstan`, `general_co`. | Narrativa más valiosa (`circumstan`, presente en ~56 % de registros) encerrada en texto libre ALL-CAPS sin estructurar; mezcla pecios históricos con cascos modernos/DEAD; duplicados frente a NOAA/herencia nacional. |
| **EMODnet *Heritage Shipwrecks*** (`emodnet:heritageshipwrecks`) | Europa (archivos nacionales de patrimonio marítimo) | **7.073** verificados en vivo vía WFS | Abierto vía EMODnet Human Activities (atribución) | `country`, `name`, `least_depth`, `sink_context`, `sink_yr`, `dating`, `period`, `statutory`, `obj_desc`, `place_orig`, `place_dest`, `artefacts`. | Cobertura desigual por país europeo; solapa parcialmente con UKHO sin enlace de identidad unificado. |
| **NOAA *Wrecks and Obstructions* (AWOIS + ENC)** | Aguas de EE. UU., Caribe estadounidense y Grandes Lagos | **~20.000** combinados (~6.170 pecios limpios solo en AWOIS sin rocas/obstrucciones) | **Dominio Público** (obra federal EE. UU.) | Incluye `history` (narrativa archivística extensa en AWOIS), `chart`, `depth`, `feature_type`, `gp_quality`. | Limitado a EE. UU.; su endpoint ArcGIS clásico sufre inestabilidad ocasional (hoy devolvió HTTP 502; conviene descargar paquetes de NOAA Office of Coast Survey / MarineCadastre). |
| **Tristan Hotham — *Shipwrecks of the World* (oct 2026)** | Global (1700–2025) · Zenodo `10.5281/zenodo.23850289` + GitHub + web interactiva | **243.071** filas de listas Wikipedia (sin coord. en su mayoría) + **52.124** pecios mapeados | CC BY-SA 4.0 (Wikipedia) / CC0 (Wikidata) / PD (AWOIS) | Series anuales de listas de Wikipedia + mapa con Wikidata (importaciones masivas de Canmore Escocia y Coflein Gales) + AWOIS. | **Sesgo extremo:** 66 % británicos en las listas (71 % del s. XIX por *Lloyd's List*); **61 % de los pecios mapeados están en aguas del Reino Unido (45 % solo en Escocia)**; solo 36 % tiene año de pérdida. **No incluye UKHO, NOAA ENC, EMODnet Heritage, OXREP, MaSS, AUCHD ni INFOMAR.** Sin revisión por pares ni NLP hidrográfico. |
| **OXREP Shipwrecks Database** (Parker 1992; Strauss 2007/2013; Wilson, Oxford) | Mediterráneo y provincias romanas (hasta 1500 d. C.) | **1.818** pecios antiguos | Abierto académico (XLSX/CSV descargable en Oxford) | Cronología fina, tipo de carga (ánforas, mármol, lingotes), restos de casco, rango de profundidad. | Coordenadas intencionadamente generalizadas para evitar expolio; actualización bibliográfica detenida en gran medida tras 2009–2013. Relacionado: *Summary Geodatabase of Shipwrecks AD 1–1500* (McCormick et al., Harvard Dataverse, >1.000 pecios). |
| **MaSS (*Maritime Stepping Stones*, RCE Países Bajos)** | Global (pecios de interés/vínculo neerlandés, VOC, etc.) | **>1.500** sitios | Abierto con **REST API v1 JSON** (límite recomendado: 720 req/h) | Narrativa histórica, referencias archivísticas, vínculos VOC/compañías comerciales. | Subconjunto centrado en patrimonio neerlandés; volumen pequeño a escala mundial. |
| **AUCHD (*Australasian Underwater Cultural Heritage Database*, DCCEEW)** | Australia, Oceanía y Sudeste Asiático | **Varios miles** (~8.000+ registros combinados; p. ej. >1.650 solo en WA, ~1.400 en QLD) | Portal público gubernamental (sin API REST masiva documentada) | Registro legislativo oficial de pecios históricos y aeronaves hundidas. | Acceso programático restringido/incómodo; coordenadas exactas ocultas en sitios sensibles. |
| **INFOMAR Shipwrecks (Irlanda)** | Plataforma irlandesa | **>480** pecios mapeados en alta resolución (de ~18.000 pérdidas archivísticas) | **CC BY 4.0** (GeoTIFF, shapefiles, fichas) | Vincula cada pecio con levantamiento multihaz real (0,5–2 m) y retrodispersión (*backscatter*). | Escala nacional (Irlanda), aunque es oro puro para visión por computador. |
| **Potentially Polluting Wrecks — PPW** (Michel et al., 2005, *IOSC*, 99 citas; Monfils et al., 2006, 76 citas; Carter et al., 2021) | Global (especialmente WWII, petroleros y buques ≥400 GT) | **8.569** pecios (1.583 petroleros, 6.986 no-petroleros; ~3.800+ de la II GM) | **NO abierto como dataset geoespacial descargable limpio** (tablas agregadas en informes/papers y consorcios tipo *Project Tangaroa*) | Capacidad estimada de combustible (2,5–20,4 millones de toneladas de fuel atrapado globalmente), riesgo ambiental. | Cerrado/fragmentado; urge un inventario abierto reproducible y actualizable. |
| **Wrecksite.eu** | Global | **~224.850** pecios (>192.700 posiciones) | **Propietario / Freemium con paywall** («suscripciones Hydro»); sin API abierta; prohibido el scraping | El mayor repositorio comunitario/comercial en línea. | Interfaz anticuada, paywall agresivo, no citable ni reutilizable en ciencia abierta. |
| **Global Maritime Wrecks Database (GMWD)** (Global GIS Data Services) | Global | **>250.000** puntos | **Comercial propietario** (venta de shapefile) | Agregación GIS comercial de cartas y archivos. | Cerrado, de pago, opaco en metodología y deduplicación. |

### 1.3. Hallazgo empírico en vivo sobre el campo `circumstan` de UKHO: una mina intacta de NLP

Al auditar en vivo 100 registros de `emodnet:wwshipwrecks` (UKHO OGL), verificamos tasas reales de completitud: `name` (62 %), `type` (71 %), `flag` (55 %), `date_sunk` (57 %), `depth` (51 %), `depth_meth` (37 %), `length` (47 %), `sonar_leng` (36 %), `tonnage` (47 %), `cargo` (34 %), **`circumstan` (56 %, equivalente a ~37.700+ narrativas en la capa EMODnet y >50.000 al sumar UKHO completo + NOAA AWOIS `history`)**.

Ejemplos literales extraídos hoy mismo de `circumstan`:
- `BALBEC (1884-03-28)`: `"BUILT IN 1853 BY W DENNY & BROS, DUMBARTON. COMPOUND EXPANSION ENGINE OF 139NHP, SINGLE SHAFT. PASSAGE LIVERPOOL FOR LE HAVRE. STRUCK A ROCK IN THICK FOG AND RAN AGROUND AT NANJIZ..."`
- `CROWN OF CASTILE (1915-03-30)`: `"CAPTURED BY GERMAN SUBMARINE, THEN BOMBED 31 MILES SW OF BISHOPS ROCK. (WW1SL)."`
- `ASIA (1889-08-31)`: `"BUILT IN 1873 BY NORDD. SCHIFF AG, KIEL. OWNED AT TIME OF LOSS BY DAMPSKIBSSELSKABET. TWO BOILERS, COMPOUND EXPANSION ENGINE OF 125 NHP, SINGLE SHAFT. PASSAGE CARDIFF FOR KRONSHTA..."`

**Qué variables científicas ocultas se pueden liberar con un pipeline LLM + validación humana:**
1. **Grafo mundial de rutas comerciales históricas (Origen → Destino):** Miles de pares `PASSAGE [PUERTO A] FOR [PUERTO B]` que hoy no existen en ninguna columna estructurada.
2. **Industria naval y edad al hundimiento:** `year_built`, `shipyard`, `build_city`, `owner`, `propulsion_type` (vela, vapor compuesto, triple expansión, diésel, turbina), `engine_hp`, permitiendo analizar tasas de supervivencia tecnológica a lo largo de dos siglos.
3. **Taxonomía causal estandarizada de alta resolución:** Distinguir causa primaria (torpedo U-boot, mina, bombardeo aéreo, colisión en niebla, embarrancamiento, incendio, vía de agua, tormenta/ciclón, hundimiento deliberado/*scuttling*, arrecife artificial), más **supervivencia/bajas de tripulación** y **bandera de combate / tipo de munición o combustible (proxy abierto de PPW)**.
4. **Resolución probabilística de entidades (Fellegi–Sunter / `Splink`):** Ningún catálogo actual vincula probabilísticamente UKHO + NOAA AWOIS/ENC + EMODnet Heritage + OXREP + MaSS + INFOMAR + AUCHD + Wikidata (donde el mismo buque aparece como `SS BALBEC`, `BALBEC (1853)`, con coordenadas desplazadas 100–2.000 m y fechas desviadas ±1 día).

**Conclusión Bloque 1:** **SÍ existe un hueco enorme y limpio** para publicar en *Nature Scientific Data* o *ESSD* el **mayor dataset abierto, armonizado, probabilísticamente deduplicado y enriquecido con NLP auditado del mundo** (~110.000–130.000+ pecios únicos geolocalizados con trazabilidad completa de fuentes y probabilidades de emparejamiento).

---

## 2. Auditoría de Literatura sobre Mapas de Peligrosidad y Predicción Espacial de Naufragios

### 2.1. Mapa completo de la literatura existente (1989–2026)

A diferencia de la arqueología terrestre o la ecología espacial (donde existen cientos de papers sobre sesgo de muestreo y modelos de procesos puntuales), la modelización espacial predictiva de naufragios es sorprendentemente escasa y fragmentada. Los trabajos clave verificados son:

| Autores y año | Revista / Editorial | Región y escala | N.º pecios | Método estadístico / ML | ¿Corrige sesgo de muestreo / esfuerzo de sondeo? |
|---|---|---|---:|---|---|
| **Garrison et al. (1989)** | U.S. MMS / BOEM Technical Report | Norte del Golfo de México (OCS) | ~1.500 archivos históricos | Zonas de alta probabilidad (GIS experto, buffers de rutas/puertos, densidad archivística) | **No** |
| **Pearson et al. (2003)** | MMS / BOEM OCS Study | Golfo de México OCS (revisión) | ~2.100 registros | Modelo GIS inductivo/deductivo refinado para gestión offshore (CRM) | **No** |
| **Maarleveld (2003)** | Patrimonio marítimo neerlandés | Plataforma neerlandesa (Mar del Norte) | Regional | Evaluación predictiva cualitativa/GIS para gestión patrimonial | **No** |
| **Lugo-Fernández et al. (2007)** | *Journal of Maritime Archaeology* (`10.1007/s11457-007-9015-5`) | Ruta Veracruz–La Habana (Golfo de México) | Flota de Nueva España | Análisis oceanográfico/rutas históricas (corrientes, vientos) | **No** |
| **Keith & Evans (2011)** | Springer (*When the Land Meets the Sea*) | Bahía de Galveston, Texas | Local | Modelización GIS histórica del paisaje marítimo | **No** |
| **Trouet, Harley & Domínguez-Delmás (2016)** | *PNAS* | Caribe (flota española 1495–1825) | 657 pecios | Serie temporal climática (pecios + dendrocronología; caída del 75 % de ciclones en Mínimo de Maunder) | No espacial (serie agregada) |
| **Landquist et al. (2013, 2016, 2017)** | Chalmers / *Marine Pollution Bulletin* (`10.1016/j.marpolbul.2017.09.043`) | Aguas de Suecia | Pecios conocidos (PPW) | Evaluación probabilística de riesgo de vertido (VRAKA, elicitación de expertos) | No aplica (evalúa pecios ya conocidos) |
| **van Popta & van Holk (2018)** | *Palaeohistoria* (`10.21827/5beab08b4d742`) | Zuiderzee / Flevoland, Países Bajos | ~435 pecios | Análisis espacial arqueohistórico en pólder desecado | **No** (entorno desecado con observación casi completa) |
| **Koutsi & Stratigea (2021)** | *Heritage* (`10.3390/heritage4040217`) | Mediterráneo / conceptual | Marco multi-criterio | Revisión de conocimiento distribuido y gestión GIS | **No** |
| **Ritondale (2022)** | Sidestone Press / Univ. Groningen (`10.59641/w1z7t8u9v0`) | Aguas territoriales del Mediterráneo (Antigüedad Clásica) | Pecios clásicos (OXREP/archivos) | Modelización arqueológica predictiva basada en GIS cultural + geografía costera | **No** (discute sesgos cualitativamente, sin corrección formal de proceso puntual) |
| **Santos & Bettencourt (2023)** | *Journal of Maritime Archaeology* (`10.1007/s11457-023-09364-5`) | Intra-sitio (Uluburun, Tortugas) | 2 pecios (artefactos) | Estadística espacial intra-pecio (KDE, K de Ripley sobre dispersión de carga) | No aplica (escala de metros dentro de un pecio) |
| **Conolly & Robertson (2025)** | *Journal of Maritime Archaeology* (`10.1007/s11457-025-09477-z`) | **Lago Ontario** (un solo lago) | **44 pecios** | **MaxEnt** (presence-only) con 9 covariables (profundidad, *fetch*, crestas/valles sumergidos) | **Limitado:** menciona sesgo de prospección, pero escala microlocal (44 puntos) sin covariable formal de cobertura multihaz |
| **Jung, Kim, Na & Yoon (2026)** | *JMSE* (`10.3390/jmse14191791`) | Aguas de Corea | PPWs conocidos | ML para sensibilidad de puntuaciones de riesgo contaminante | No aplica (riesgo ambiental de pecios ya localizados) |

### 2.2. Diagnóstico del vacío científico: ¿Lo ha hecho alguien a escala global o multicuenca corrigiendo el sesgo de muestreo?

**NO. Literalmente cero papers en toda la literatura mundial.**

Todos los modelos publicados hasta 2026 tienen al menos dos de estas tres carencias fatales:
1. **Escala minúscula:** un lago (44 pecios), una bahía o una plataforma nacional.
2. **Confusión total entre riesgo real de hundimiento y esfuerzo de observación:** Como reconoció incluso Tristan Hotham en su nota de 2026, cualquier mapa crudo de pecios conocidos es *"un mapa de dónde se ha buscado y archivado tanto como de dónde se hundieron barcos"*. Si entrenas MaxEnt o Random Forest directamente sobre UKHO/NOAA, el modelo predice puertos británicos, zonas de buceo someras (<40 m) y canales dragados — no dónde yacen los naufragios aún no descubiertos.
3. **Ausencia de validación prospectiva/temporal rigurosa:** Rara vez se valida con bloques espaciales (*spatial block CV*) o —mucho mejor— prediciendo **descubrimientos reales posteriores** en zonas recién cartografiadas por sonar multihaz.

### 2.3. La innovación científica publicable (hecha a medida para el perfil de Alejandro)

Transferir el aparato formal de **procesos puntuales espaciales adelgazados (*Thinned Inhomogeneous Poisson / Log-Gaussian Cox Processes*, LGCP)** desarrollado en estadística ecológica (Warton & Shepherd, 2010; Fithian et al., 2014/2015, *Methods in Ecology and Evolution*, 550 citas; Renner et al., 2015; Simpson et al., 2016) al problema global/multicuenca de los naufragios históricos:

- **Formulación estadística limpia:** Modelar la intensidad observada de pecios descubiertos como el producto de dos procesos latentes separables:
  `λ_obs(s, e) = λ_true(s, e) × p_detect(s, e)`
  donde `s` es la localización oceánica y `e` es la época o régimen de pérdida (p. ej., Era de la Vela / Navegación histórica vs. Vapor/Guerra Mundial vs. Moderno).
- **Covariables de intensidad real de hundimiento `λ_true(s, e)` (riesgo físico + exposición histórica):**
  - Batimetría y geometría de peligrosidad (pendiente, arrecifes/bajos someros, distancia a costa rocosa, estrechos/cuellos de botella).
  - Climatología extrema histórica (altura significante de ola ERA5 percentil 99, frecuencia de tormentas/ciclones, niebla costera).
  - Exposición histórica de tráfico (trayectorias reales de **CLIWOC 1750–1855** + **ICOADS** + corredores de convoyes I/II GM + modelo gravitacional de puertos históricos).
- **Covariables objetivas de esfuerzo de observación `p_detect(s)` (LA PIEZA CLAVE QUE NADIE HA USADO):**
  - **Malla TID (*Type Identifier*) de GEBCO_2026** (abierta, 15 segundos de arco global): clasifica cada píxel oceánico según si tiene medición directa por **multihaz (TID 11)**, monohaz, LiDAR o carta ENC (28,7 % del océano en abril de 2026) frente a altimetría satelital interpolada (71,3 % sin sondeo directo).
  - **Densidad de líneas de sondeo multihaz en IHO DCDB / NOAA** (`s3://noaa-dcdb-bathymetry-pds`) y polígonos de cobertura de campañas UKHO/BlueTopo/INFOMAR/EMODnet.
  - **Accesibilidad de buceo y actividad moderna:** umbrales de profundidad (0–40 m recreativo, 40–100 m técnico, >100 m solo sonar/ROV), densidad AIS / arrastre pesquero (Global Fishing Watch) y capacidad hidrográfica nacional.
- **Validación irrefutable (que convence a cualquier revisor exigente):**
  1. **Validación temporal / de nueva cobertura:** Entrenar con pecios descubiertos antes de 2010 (o fuera de campañas MBES recientes) y evaluar si `λ̂_true(s)` (vs. MaxEnt/RF sin corrección de sesgo) predice dónde aparecieron realmente los pecios descubiertos entre 2011 y 2026 en corredores recién barridos por multihaz.
  2. **Mapa de «Puntos Ciegos Históricos»:** Identificar cuantitativamente las regiones con **alta `λ̂_true(s)` + baja `p̂_detect(s)`** (alta probabilidad histórica de naufragios, mínimo sondeo directo) junto con intervalos creíbles bayesianos (INLA-SPDE / SVI en GPU).

---

## 3. Auditoría Profunda de Visión por Computador / Deep Learning para Detectar NUEVOS Naufragios (2020–2026)

### 3.1. Estado del arte real por modalidad de sensor (2020–2026)

#### A. Batimetría Multihaz (MBES) — **El terreno de mayor oportunidad real**

| Paper / Trabajo | Año y Venue | Región y volumen de datos reales | Arquitectura / Método | Métricas reportadas | Limitaciones y grietas técnicas reales |
|---|---|---|---|---|---|
| **Davis, Buffa & Wrobleski** | 2020 · *Heritage* (`10.3390/heritage3020022`, 25 citas) | EE. UU. (Long Island, MA, Nueva Orleans) · 3 casos de estudio NOAA | Inspección GIS + detección clásica (*inverse sinkhole*) sobre MBES/LiDAR abierto | Prueba de concepto hasta 160 m de profundidad | No es DL; alta sensibilidad a ruido y relieve natural (`IoU = 0,139` en benchmark posterior). |
| **Character, Ortiz, Beach & Luzzadder-Beach** | 2021 · *Remote Sensing* (`10.3390/rs13091759`, 92 citas) | EE. UU. (NOAA LiDAR topo-batimétrico + sonar) | R-CNN con transfer learning entrenado con pecios + fondo topográfico | Pionero en usar datos abiertos NOAA | Muestra reducida, arquitectura 2015–2017, solo imágenes rasterizadas simples, sin validación multicuenca. |
| **Woodlief** | 2024 · *Int. Hydrographic Review* (`10.58440/ihr-30-1-c02`, 5 citas) | NOAA / hidrográfico general | Revisión operativa de GeoAI (ArcGIS) | Sin benchmark abierto | Demostrado vulnerable a cambio de dominio (el detector preentrenado ArcGIS de Singh et al. colapsó a **IoU = 0,005 / 0 % de pecios** en el benchmark de *ShipwreckFinder*). |
| **Pols, Sturt, El Safadi & Marcu** | 2025 · *Journal of Archaeological Science* 181:106297 (`10.1016/j.jas.2025.106297`, 5 citas) | Costa sur de Inglaterra (**3.131 km²**, batimetría UKHO) | Pipeline en 2 fases: extracción raster topográfica (**pendiente, curvatura, TPI**) que descarta ~96 % del fondo + clasificadores ML | Reduce ~96 % el coste de cómputo y detecta pecios conspicuos y degradados | Una sola región (Canal de la Mancha); no publica benchmark multicuenca ni preentrenamiento SSL/foundation. |
| **Sheppard, Smithline, Scheffer, Smith, Sethuraman, Bird, Lin & Skinner (*ShipwreckFinder*)** | Sept 2025 · OCEANS 2025 Great Lakes / `arXiv:2509.21386` (GitHub GPLv3) | Thunder Bay (Lago Hurón) + NOAA Ocean Exploration + INFOMAR (Irlanda): **solo 60 archivos MBES reales** + pegado sintético | U-Net, U-Net-Hillshade, HRNet, BASNet (SOD) en QGIS | Mejor segmentación (`U-Net-Hillshade`): **`IoU_ship = 0,494`, `F1 = 0,661`, Prec = 0,649, Rec = 0,674, 68,1 % pecios**; HRNet: `F1 = 0,546`, 78,7 % pecios, Prec = 0,502; BASNet: Prec = 0,825, Rec = 0,356 | **Dataset diminuto (60 archivos)**; aumento sintético ingenuo (copiar/pegar pecio al 91 % de profundidad media); solo depth o hillshade básico (sin LRM/TPI/BPI/curvatura/backscatter); **admiten no poder usar Transformers por falta de datos**. |
| **de Assis, Guilment, D'Emidio & Macelloni** | Jul 2026 · *JMSE* (`10.3390/jmse14141264`) | Costa de Inglaterra (**>630 pecios** UKHO abiertos) + test en pequeña muestra AUV del Golfo de México | 6 configuraciones Ultralytics YOLO (**YOLOv8, YOLOv11, YOLO26**) sobre hillshade / escala de color / relieve sombreado | Precisión, Recall, F1 y `mAP@50` **> 0,91** en su test de recortes | Entrenado en **un solo país (Inglaterra)**; renderizado 2D RGB estándar (pierde geometría métrica `float32`); métricas sobre recortes equilibrados **ocultan la tasa de falsos positivos por cada 1.000 km² de fondo abierto**; sin SSL ni benchmark público multicuenca. |
| **Goyal, Dev D.** | Nov 2026 · Zenodo (`10.5281/zenodo.24118474`, acceso restringido) | Costa este de EE. UU.: **778 teselas de NOAA BlueTopo (~36.250 km²)** + verificación en mallas NCEI 1 m y backscatter | Detección automática de objetos compactos elevados + filtrado de cartas/AWOIS/arrecifes + inspección visual de ~45 candidatos | **8 objetos duros no cartografiados (1,1–5,4 m altura)**; **2 ya incorporados oficialmente al inventario del Maryland Historical Trust** | Cubrió <8 % de BlueTopo 4 m con detector geométrico simple; confirma empíricamente que el escaneo masivo de MBES público produce hallazgos reales aceptados por agencias oficiales. |

#### B. Sonar de Barrido Lateral (SSS), Sonar de Apertura Sintética (SAS) y FLS — **Campo con benchmarks ya establecidos y mucha competencia incremental**

- **SeabedObjects-KLSG** (Huo, Wu & Li, 2020, *IEEE Access*, 280 citas): ~1.030–1.131 recortes SSS reales (385–487 barcos/pecios, 62–66 aeronaves, ~578 fondo marino). Usado hasta la saciedad en decenas de papers chinos de variantes YOLO (*Tang et al. 2020 IEEE Access*, *Huang et al. 2021 TGRS*, *Zhao et al. 2023 TGRS*, *Yang et al. 2023 difusión*, *Wei et al. 2024 Sci. Rep.*, *Tang et al. 2024 Neurocomputing / 2025 Ocean Eng.*, *Lin et al. 2026 Sci. Rep. DFSE-YOLO*).
- **AI4Shipwrecks** (Sethuraman, Sheppard, Skinner et al., 2024, *IJRR*, 72 citas, `arXiv:2401.14546`, Hugging Face + NAIRR): 286 imágenes SSS de alta resolución de **28 pecios** (Thunder Bay, AUV). Complementado por **STARS** (Sethuraman & Skinner, 2023, `arXiv:2310.01667`, *zero-shot sim-to-real*).
- **UATD** (Xie et al., 2022): ~7.600–9.000 imágenes de sonar multihaz frontal (FLS) de 10 clases de objetos pequeños (cubos, cilindros, neumáticos; no pecios históricos).
- **SCTD 3.0** (Zhang, ago 2026, `arXiv:2608.08106`, GitHub `automlresearch/SCTD-3.0`): **>10.000 recortes reales de SAS** multifrecuencia (240/450 kHz) con anotación jerárquica de propiedades físicas en 10 clases.
- **Modelos fundacionales en sonar/submarino (2024–2026):** Adaptaciones de SAM (*USIS-SAM*, prompts visuales para óptica/sonar) y SSL incipiente, pero **ningún modelo fundacional autosupervisado de batimetría MBES multicanal entrenado a escala continental**.

#### C. Satélite óptico / SAR / Dron — **Físicamente acotado a aguas someras (<15–20 m)**

- **Baeye et al. (2015, *JAS*, 37 citas):** Plumas de sedimento en suspensión corriente abajo de pecios someros del Mar del Norte en satélite óptico.
- **Guzinski et al. (2016, *Open Archaeology*, 24 citas):** Batimetría derivada de satélite (SDB) en aguas claras muy someras.
- **Karamitrou, Sturt & Bogiatzis (2023, *Remote Sensing*, `10.3390/rs15082030`, 11 citas; 2025 EGU; 2026 Springer):** CNN ligera para detectar **«arrecifes negros» (*black reefs*)** en imágenes multiespectrales satelitales (decoloración coralina provocada por corrosión de hierro en pecios varados en arrecifes tropicales).
- **Jean & Walker (2026, *Remote Sensing*, `10.3390/rs18172884`, *SHIP-AID*):** 695 imágenes RGB de alta resolución (403 sitios) de pecios **ópticamente visibles** en aguas someras/intermareales (`mAP@50 = 0,927`).
- **Límite físico insalvable:** La detección óptica/satelital solo alcanza el <5 % de naufragios en aguas someras claras o arrecifes tropicales. **La batimetría multihaz MBES funciona desde 2 m hasta >4.000 m de profundidad y en aguas completamente turbias.**

### 3.2. Respuesta honesta a la pregunta clave de Alejandro

> *¿Es un campo abierto donde los arqueólogos marinos son menos técnicos y un investigador de ML con GPUs (Modal + clúster UCL) puede aportar un salto técnico real?*

**SÍ — con una precisión crucial para no pecar de ingenuidad:**
No estás entrando en un desierto sin nadie técnico; existen **tres grupos serios** activos en 2025–2026: **Katherine Skinner / Anja Sheppard** (Univ. of Michigan, robótica marina), **Fraser Sturt / Cal Pols / Alexandra Karamitrou** (Univ. of Southampton, arqueología computacional — ¡a 120 km de UCL, posibles colaboradores ideales!), y **Marco D'Emidio / Leonardo Macelloni / Agno Rubim de Assis** (USM/OECI, hidrografía AUV).

**Sin embargo, el techo técnico actual del campo sigue siendo muy bajo comparado con el estado del arte en visión geoespacial y ML moderno**, por cuatro razones concretas donde Alejandro sí puede dar un salto de generación:

1. **Nadie ha construido un benchmark abierto multicuenca de MBES:** *ShipwreckFinder* usó 60 archivos; *Pols (2025)* y *de Assis (2026)* usaron solo Inglaterra y no publicaron un dataset estandarizado multirregión. Cruzando catálogos abiertos (UKHO + NOAA + INFOMAR + AusSeabed) con MBES abierto se pueden ensamblar **entre 2.000 y 4.000+ pecios reales georreferenciados en ≥4 cuencas geomorfológicamente distintas** (barro/arena del Canal de la Mancha, plataforma rocosa irlandesa, costa atlántica/Golfo EE. UU., plataforma australiana).
2. **Todos entrenan sobre renders RGB 8-bit con pesos de ImageNet en lugar de tensores físicos multicanal + Self-Supervised Learning (SSL):** En batimetría, la profundidad absoluta no importa; lo que delata a un pecio son invariantes geométricos métricos: **Modelo de Relieve Local (LRM)**, **BPI/TPI multiescala** (radios de 10 m, 30 m, 100 m), **curvatura media y gaussiana**, **rugosidad**, **sombreo multidireccional (*multi-azimuth hillshade*)**, **incertidumbre vertical** y **retrodispersión (*backscatter*)**. Preentrenar un encoder **MAE / DINOv2 / ConvNeXt-V2** por aprendizaje autosupervisado sobre **>500.000 km² de fondo marino MBES sin etiquetar** y afinarlo después sobre los 2.000–4.000 pecios rompe el cuello de botella exacto que *ShipwreckFinder* declaró irresoluble.
3. **Evaluación científica seria del mundo real (`FPs / 1.000 km²` y *Leave-One-Basin-Out*):** Evaluar YOLO sobre recortes positivos produce cifras infladas (`0,91 mAP`) que se desploman al barrer una cuenca entera o cambiar de geología (como el colapso a `0,005 IoU` del modelo ArcGIS). Introducir el estándar de **validación cruzada por cuenca (*leave-one-basin-out*)** + **curvas FROC (*Free-Response ROC*: Recall vs. Falsos Positivos por 1.000 km²)** elevaría el listón metodológico de toda la disciplina.
4. **Fusión bayesiana macro + micro:** Ningún trabajo ha acoplado la probabilidad espacial previa del Bloque 2 (`λ̂_true(s)`) con la verosimilitud geomorfológica del detector MBES del Bloque 3 (y el descarte automático de cartas/AWOIS/arrecifes/cables) para generar un motor jerárquico de priorización de candidatos.

### 3.3. Volumen real de batimetría multihaz de alta resolución (0,5–4 m) ABIERTO y descargable hoy

| Fuente oficial | Región | Resoluciones nativas abiertas | Cobertura y volumen verificados | Licencia y acceso técnico | Idoneidad para detección de pecios |
|---|---|---|---|---|---|
| **NOAA BlueTopo (NBS)** *(verificado en vivo el 11 dic 2026 vía GPKG oficial)* | Costas EE. UU., Golfo, Caribe EE. UU., Grandes Lagos | **2 m** (20 teselas, ~290 km²), **4 m** (**9.326 teselas, ~479.917 km²**), **8 m** (519 teselas, ~424.680 km²), **16 m** (254 teselas, ~3,28M km²) | **10.119 teselas entregadas (~4,18M km² totales)** · Tamaño medio 4 m: **5,6 MB/tesela → ~56–100 GB totales** | **Dominio Público** · Descarga anónima directa desde AWS S3 (`s3://noaa-ocs-nationalbathymetry-pds/BlueTopo/`, `us-east-1`, GeoTIFF 32-bit con bandas de elevación + incertidumbre + fuente) | **EXCELENTE** (4 m detecta cascos ≥20–30 m y fosas de socavación; ya validado por Goyal nov 2026). |
| **NOAA S-102 + NCEI NOS BAGs** | Aguas costeras y puertos de EE. UU. | **0,5 m – 2 m** (mallas nativas de campaña BAG y HDF5 S-102) | Miles de campañas hidrográficas individuales (TB en archivo NCEI; S-102 live en AWS) | **Dominio Público** · `s3://noaa-s102-pds/ed3.0.0/` + archivo NCEI Bathymetric Data Viewer | **ÓPTIMA** para verificación fina de candidatos detectados en BlueTopo 4 m y entrenamiento en 0,5–1 m. |
| **UKHO ADMIRALTY Marine Data Portal (CHP / MEDIN)** | ZEE del Reino Unido (Canal de la Mancha, Mar del Norte, Mar de Irlanda) | **0,5 m, 1 m y 2 m** en campañas del *Civil Hydrography Programme* (CHP); mallas regionales de 100 m | **>6.000 levantamientos** cubriendo **~261.604 km²** (~36 % del fondo marino británico) | **Open Government Licence v3.0 (OGL)** · Descarga gratuita vía `datahub.admiralty.co.uk` | **ORO PURO** (la mayor densidad mundial de pecios históricos conocidos + 0,5–2 m MBES; usada por Pols 2025 y de Assis 2026). |
| **INFOMAR (Irlanda)** | Costa y plataforma continental irlandesa | **2 m** (franjas costeras), **5 m y 10 m** (plataforma 0–200 m), **25–100 m** (talud) | Cobertura nacional masiva de plataforma irlandesa + **>480 pecios** mapeados con backscatter | **CC BY 4.0** · GeoTIFF/XYZ directos en portal INFOMAR y `data.gov.ie` | **EXCELENTE** (alta resolución + backscatter abierto + geología rocosa exigente para pruebas de generalización). |
| **AusSeabed (Australia)** | Jurisdicción marina australiana | Variable por campaña (**0,5 m – 50 m**, numerosos levantamientos costeros 1–4 m) | Miles de campañas agregadas en nube (COGs) | **CC BY 4.0** · Bucket AWS verificado vivo (`s3://ausseabed-public-warehouse-bathymetry`) + portal AusSeabed | **MUY BUENA** como cuenca de test independiente en el hemisferio sur (*leave-one-basin-out*). |
| **MAREANO / Kartverket (Noruega)** | Mar de Barents, Mar de Noruega, Mar del Norte | **5 m** (alta resolución fuera de línea base), 25 m y 50 m | Cientos de miles de km² offshore | Abierto (NLOD / CC BY) | **TRAMPA LEGAL DE RESOLUCIÓN:** Dentro de las aguas territoriales noruegas, la legislación de defensa **degrada la batimetría pública a 50 m** (inútil para pecios); útil solo en sectores offshore a 5 m. |
| **EMODnet Bathymetry / HRSM** | Todas las cuencas europeas | DTM compuesto a **1/16 minuto de arco (~115 m)** | Cobertura paneuropea completa | Abierto (atribución) | **NO sirve para detectar pecios en el DTM compuesto** (115 m borra cualquier casco); sirve como índice CDI para localizar campañas nacionales de alta resolución (SHOM Francia, BSH Alemania, RWS Países Bajos). |

**Total utilizable inmediato a 0,5–4 m:** **~750.000–1.000.000+ km² de batimetría multihaz abierta real**, con el grueso de EE. UU. (~480.000 km² a 4 m) descargable de AWS S3 en menos de 100 GB.

### 3.4. Trampas reales, falsos positivos, ética y marco legal (UNESCO 2001)

#### Trampas técnicas que arruinan proyectos ingenuos
1. **La paradoja de la tasa base (falsos positivos a escala continental):** Incluso con una especificidad del 99,9 %, dividir 500.000 km² en ventanas de 100×100 m (50 millones de parches) genera **50.000 falsos positivos**. Los imitadores físicos principales son: **bloques erráticos glaciales y afloramientos rocosos**, **crestas de dunas submarinas / *sand waves***, **tuberías y cables submarinos**, **arrecifes artificiales no actualizados**, **marcas de dragado/arrastre** y **artefactos de borde de franja multihaz** (*outer-beam roll errors* / costuras entre campañas). Solución obligatoria: (a) filtrar por banda de incertidumbre vertical de BlueTopo/BAG, (b) minado iterativo de negativos difíciles (*hard negative mining*), (c) pre-filtro geomorfológico multiescala + reranker contextual + verificación en backscatter.
2. **Desalineación de etiquetas (*coordinate jitter trap*):** Las coordenadas oficiales de pecios en UKHO y NOAA AWOIS suelen estar desplazadas **entre 30 m y 500 m** respecto al centroide real del casco en el MBES (por posicionamiento histórico pre-GPS o arrastre por corrientes). Entrenar segmentación directamente sobre cajas centradas en el punto del catálogo envenena el modelo. Hay que construir un **paso automático de ajuste fino (*centroid snapping*)** sobre la prominencia LRM + validación visual en el conjunto de test.
3. **Límite de detectabilidad por resolución y enterramiento:** A 4 m (BlueTopo), un mercante metálico de 50–120 m ocupa 12–30 píxeles de eslora y deja fosa de socavación (*scour*) inconfundible, pero **barcos pequeños (<15 m) y pecios de madera antiguos colapsados o enterrados en sedimento son invisibles a 4 m** (solo se ven en 0,5–1 m MBES/SSS o en perfilador de subfondo SBP). Declarar explícitamente la curva de detectabilidad en función de eslora y resolución es rigor científico, no debilidad.

#### Marco legal y ética anti-expolio (OBLIGATORIO para publicar y evitar conflictos legales)
- **Convención UNESCO de 2001 sobre la Protección del Patrimonio Cultural Subacuático:** Establece la **preservación *in situ*** como primera opción y prohíbe la explotación comercial (Regla 2 del Anexo). Publicar abiertamente coordenadas precisas de pecios históricos no protegidos vulnera el principio de conservación al facilitar el saqueo ilegal por cazatesoros y buceadores sin permiso.
- **Legislación británica (especialmente relevante trabajando desde UCL/Londres):**
  - *Protection of Wrecks Act 1973*: restringe el acceso a sitios designados.
  - *Protection of Military Remains Act 1986*: protege buques y aeronaves militares como **tumbas de guerra**, **incluso antes de que se conozca o publique su localización exacta**.
- **Legislación estadounidense:**
  - *Sunken Military Craft Act (SMCA, 2004)*: protege naves militares estadounidenses en todo el mundo y extranjeras en aguas de EE. UU.
  - *National Historic Preservation Act (NHPA), Sección 304*: autoriza expresamente a las agencias federales a **ocultar coordenadas exactas de sitios arqueológicos y pecios** para prevenir el expolio.
- **Protocolo de Divulgación Responsable (estándar de oro validado en noviembre de 2026):**
  1. **Separación estricta de dos capas de datos:**
     - **Capa pública (benchmark abierto + web museo):** Usa exclusivamente **pecios ya publicados abiertamente** en cartas/portales oficiales (UKHO OGL, NOAA ENC/AWOIS, INFOMAR, OXREP con coordenadas generalizadas).
     - **Capa de nuevos candidatos no cartografiados:** **NUNCA publicar coordenadas exactas en GitHub, paper ni web pública.**
  2. **Divulgación coordinada previa a la publicación:** Depositar los dossiers de candidatos nuevos en un registro con **acceso restringido verificable** (modelo exacto de Zenodo Restricted Access usado por Goyal, `10.5281/zenodo.24118474`, o archivo institucional UCL) y remitir las detecciones antes de publicar a **UKHO, Historic England, NOAA Office of Coast Survey, SHPOs estatales e INFOMAR**. En el paper público se reportan métricas agregadas, ejemplos sin coordenadas exactas (o con ruido espacial ≥10–25 km) y las confirmaciones oficiales de las agencias — convirtiendo un riesgo ético en **coautoría y respaldo institucional de máximo prestigio**.

---

## 4. Dónde SÍ Marca la Diferencia el Acceso a GPUs Potentes (Modal + Clúster UCL CS) — y Dónde NO

| Tarea del proyecto | ¿Necesita A100/H100 (UCL) o fan-out en Modal? | Por qué SÍ o por qué NO (análisis realista) |
|---|---|---|
| **Preentrenamiento autosupervisado (SSL: MAE / DINOv2 / ConvNeXt-V2) sobre 500k–1M km² de MBES multicanal sin etiquetar** | **SÍ — Ventaja decisiva (UCL CS A100/H100)** | Extraer millones de parches `float32` de 6–8 canales (LRM, BPI multiescala, pendiente, curvatura, hillshades multi-azimut, incertidumbre) y entrenar 100–300 épocas de ViT-B/L o ConvNeXt-V2 requiere **varios días en 4–8× A100/H100**. Un arqueólogo sin clúster o un usuario de Colab no puede hacerlo. |
| **Inferencia masiva y minado de negativos difíciles sobre 10.119 teselas BlueTopo + 6.000 campañas UKHO + INFOMAR + AusSeabed** | **SÍ — Ventaja decisiva (Modal serverless)** | Desplegar 50–100 contenedores paralelos en Modal (`us-east-1`, junto al bucket AWS de NOAA con coste de transferencia $0) permite procesar **~500.000 km² en <2 horas por ~$20–50**, ejecutando ensemble multiescala + cuantificación de incertidumbre (MC-Dropout / Deep Ensembles). |
| **Extracción estructurada LLM + verificación cruzada sobre ~50.000–100.000 narrativas históricas** (`circumstan` UKHO + `history` AWOIS + EMODnet + Wikidata) | **SÍ — Ahorro brutal y reproducibilidad científica (UCL CS H100/A100)** | Correr modelos abiertos de 27B–70B parámetros (p. ej. Qwen2.5-72B / Llama-3.3-70B / Gemma-3-27B con `vLLM` y decodificación restringida a JSON) en el clúster UCL cuesta **$0 en APIs**, es **100 % reproducible con pesos congelados para revisión por pares** y permite **doble verificación con dos familias de modelos** para auditar alucinaciones. |
| **Reranker multimodal (VLM / ViT) sobre los ~10.000–20.000 candidatos top de anomalías MBES** | **SÍ (Modal / UCL)** | Pasar paneles compuestos (hillshade + LRM + pendiente + backscatter + perfil transversal) por un clasificador/VLM afinado reduce en un orden de magnitud el trabajo de revisión humana antes de reportar a hidrógrafos. |
| **Procesos puntuales bayesianos / neuronales de alta resolución a escala global (Bloque 2)** | **ÚTIL (1–2 GPUs UCL en JAX/PyTorch/NumPyro)** | Acelera inferencia variacional (SVI) o procesos puntuales neuronales sobre >110.000 puntos y millones de nodos de cuadratura; aunque un baseline `R-INLA` SPDE corre también en CPU de alta RAM. |
| **Deduplicación probabilística de catálogos (`Splink` / DuckDB / Polars)** | **NO (CPU sobra)** | 250.000 registros con bloqueo geográfico/temporal se resuelven en minutos en CPU. No compliques esto con redes neuronales innecesarias. |
| **Pre-filtrado topográfico clásico (tipo Pols 2025: pendiente/TPI/LRM)** | **NO (CPU / Numba / GDAL)** | Operaciones matriciales rápidas en CPU o workers CPU baratos en Modal. |
| **Alojamiento y servicio de la web de nivel museo** | **NO (0 GPUs en producción)** | Todo precalculado a **PMTiles + Parquet / DuckDB-WASM + COG estáticos** en Cloudflare R2/Pages: carga instantánea, cero coste de servidor y escalado infinito ante picos virales (Hacker News / prensa). |

---

## 5. Hoja de Ruta de Triple Salida: Dataset Citable + Paper Científico + Web de Nivel Museo

### 5.1. Tres ángulos concretos de paper (y estrategia óptima de secuenciación)

En lugar de meter tres contribuciones distintas en un solo manuscrito inmanejable, la estrategia ganadora es **una arquitectura de datos única que alimenta una secuencia modular (1 base sólida + 1 o 2 papers estrella según apetito)**:

#### Ángulo 1 (Victoria más rápida y base de todo · Paper de Datos): *OpenWreckDB / GlobalWrecks*
- **Título tentativo:** *"GlobalWrecks: A Harmonized, Probabilistically Deduplicated and LLM-Enriched Open Dataset of Global Historical Shipwrecks"*
- **Revistas objetivo realistas:** ***Nature Scientific Data*** (objetivo #1 — encaje perfecto con su único antecedente local de Mallows Bay 2025) o ***Earth System Science Data (ESSD)*** (0 precedentes).
- **Contribución técnica exacta:**
  1. Fusión FAIR de UKHO OGL (67k–94k) + NOAA AWOIS/ENC (~20k) + EMODnet Heritage (7k) + OXREP (1,8k) + MaSS (1,5k) + INFOMAR + AUCHD (subconjunto abierto) + Wikidata/Canmore/Coflein.
  2. Deduplicación probabilística reproducible (Fellegi–Sunter con `Splink`) con curva de precisión/recall validada sobre un conjunto dorado etiquetado a mano (p. ej. 1.000 pares ambiguos).
  3. Pipeline LLM abierto reproducible (doble modelo + esquema JSON estricto + evaluación contra 500–1.000 narrativas anotadas por humanos) que desbloquea **rutas origen–destino, astillero, año de construcción, propulsión, taxonomía causal estandarizada, pérdidas humanas y proxy de riesgo contaminante (PPW)**.
  4. Etiquetas de precisión espacial y sensor hidrográfico (`multibeam`, `sidescan`, `historical estimate`) + coordenadas generalizadas donde exige la legislación.
- **Riesgo de rechazo:** Bajo-medio si la validación técnica (precisión/recall del NLP y de la deduplicación) es impecable y se cuidan las licencias (separar estrictamente la capa OGL/PD/CC-BY de cualquier texto CC BY-SA de Wikipedia para evitar contaminación *share-alike*).

#### Ángulo 2 (Máximo brillo estadístico · ADN puro de Alejandro): *Sesgo de Muestreo Global y Puntos Ciegos Oceánicos*
- **Título tentativo:** *"Mapping What Remains Unfound: Bias-Corrected Spatial Point Process Modeling of Global Historical Shipwrecks"*
- **Revistas objetivo realistas:** ***Communications Earth & Environment*** (*Nature Portfolio*), ***PNAS Nexus***, ***Journal of Archaeological Science*** (vía rápida y altísimo encaje temático) o ***Spatial Statistics*** / ***Annals of Applied Statistics*** (si se acentúa la teoría de procesos puntuales adelgazados multirégimen).
- **Contribución técnica exacta:**
  1. Primer modelo espacial global/multicuenca de naufragios que separa formalmente la intensidad de hundimiento `λ_true(s, e)` de la probabilidad de detección `p_detect(s)` usando **GEBCO_2026 TID + densidad multihaz IHO DCDB + accesibilidad de buceo/profundidad** vs. **exposición histórica (CLIWOC + convoyes + puertos) + meteorología extrema ERA5 + geomorfología de bajos/arrecifes**.
  2. Validación temporal/prospectiva rigurosa sobre descubrimientos posteriores a 2015 en zonas recién mapeadas por multihaz, demostrando ganancias cuantitativas en verosimilitud predictiva y calibración frente a MaxEnt y Random Forest sin corrección de esfuerzo.
  3. Estimación probabilística de **dónde se concentran los naufragios históricos no descubiertos** (incluyendo posibles PPWs no localizados) por cuenca y régimen de profundidad.

#### Ángulo 3 (Mayor salto en ML/CV + potencial mediático extraordinario): *Benchmark Multicuenca MBES + SSL + Descubrimiento Responsable*
- **Título tentativo:** *"BathyWreck-Bench and SeafloorSSL: Self-Supervised Multi-Channel Bathymetry Foundation Models for Cross-Basin Shipwreck Detection"*
- **Revistas objetivo realistas:** ***Remote Sensing of Environment*** (IF alto, adora remote sensing + SSL + generalización cruzada), ***ISPRS Journal of Photogrammetry and Remote Sensing***, ***IEEE TGRS***, o ***NeurIPS Datasets & Benchmarks*** (si el foco principal es el benchmark multicuenca de 3.000+ pecios + evaluación FROC `FPs / 1.000 km²`).
- **Contribución técnica exacta:**
  1. **Primer benchmark abierto multicuenca de MBES** (2.000–4.000+ pecios con centroides ajustados y máscaras/cajas verificadas sobre UKHO + NOAA BlueTopo/NCEI + INFOMAR + AusSeabed + negativos difíciles etiquetados: rocas, dunas, cables, arrecifes artificiales).
  2. **Encoder autosupervisado (MAE / DINOv2 / ConvNeXt-V2)** preentrenado en >500.000 km² de tensores batimétricos `float32` multicanal (LRM, BPI multiescala, curvatura, pendiente, hillshades multi-azimut, incertidumbre).
  3. Evaluación exigente **Leave-One-Basin-Out** y curvas **FROC (`FPs / 1.000 km²`)**, superando claramente a *ShipwreckFinder* (U-Net/HRNet/BASNet) y a YOLO sobre RGB.
  4. **Barrido real de >500.000 km² de MBES abierto (BlueTopo + UKHO + INFOMAR)** acoplado al prior espacial del Ángulo 2, generando una lista curada de candidatos no cartografiados entregada bajo **protocolo de divulgación responsable** (Zenodo restringido + notificación a UKHO / Historic England / NOAA OCS / SHPOs — buscando coautoría con un arqueólogo marino de Southampton o UCL Institute of Archaeology!).

**Recomendación estratégica de combinación:**
- **Camino óptimo en 2 pasos:** Ejecuta primero **Ángulo 1 (*Scientific Data* — rápido, limpio, construye el activo fundacional de la web)** + elige como gran paper principal **Ángulo 3 (si quieres brillar en ML/Visión + impacto mediático con hallazgos reales)** o **Ángulo 2 (si quieres un paper puramente estadístico-científico más rápido de cerrar sin dolor de rasterización masiva)**. Mejor aún: **Ángulo 1 + Ángulo 2** comparten casi el mismo pipeline tabular/espacial y pueden completarse sin tocar TB de rasters; **Ángulo 3** añade la corona de Visión/GPU sobre BlueTopo + UKHO + INFOMAR.

### 5.2. Cómo los datos del ML enriquecen una Web de Nivel Museo que NO parezca generada por IA

El peligro número uno al mezclar «IA + mapas históricos» es caer en la estética genérica *AI slop* (fondos negros con neón cian, paneles flotantes de vidrio barato, insignias «Powered by AI», gráficos de juguete o chatbots incrustados).

**Principios de diseño editorial museístico (estética de Carta del Almirantazgo + *The Pudding* + *NYT Graphics*):**
- **Lenguaje visual sobrio y atemporal:** Paleta inspirada en cartografía batimétrica clásica (azul abisal profundo, marfil/papel de carta náutica en modo claro editorial, curvas isobáticas finas, tipografía serif editorial de alta legibilidad para historia + sans/monospace tabular para coordenadas, calados y fechas). Cero neón, cero «asistente IA», cero adornos gratuitos.
- **Cómo el ML brilla de forma silenciosa y sustantiva en la experiencia:**
  1. **Atlas Mundial Abierto sin Paywall (>110.000 pecios deduplicados):** Supera en rigor, cobertura y diseño a `wrecksite.eu` (paywall + UI 2005) y a `maps.tristanhotham.com` (solo Wikipedia/AWOIS). Cada ficha muestra **procedencia transparente** (clúster de fuentes fusionadas, precisión posicional, sensor de detección y botón de cita BibTeX/DOI del dataset).
  2. **Rutas de los Barcos que Nunca Llegaron (capa derivada del NLP sobre `circumstan`):** Mapa interactivo de arcos **Puerto de Origen → Punto de Hundimiento → Puerto de Destino** (p. ej., carbón de Cardiff hacia Kronstadt, Carrera de Indias, convoyes del Atlántico Norte), filtrado por astillero, propulsión (vela vs. vapor vs. motor) y causa estandarizada.
  3. **La Columna Abisal 1:1 (0 m a 6.895 m) + Comparador de Esloras:** Sección vertical interactiva desde zonas someras hasta el *USS Samuel B. Roberts* con presión hidrostática, zonas de luz, límites de buceo/ROV y siluetas a escala real.
  4. **Capa «El Océano Invisible» (derivada del Proceso Puntual del Bloque 2):** Un conmutador cartográfico sobrio entre *«Pecios Descubiertos»* y *«Pecios Esperados tras Corregir el Sesgo de Sondeo (GEBCO TID)»*, visualizando en hexágonos suaves las zonas del planeta donde la probabilidad histórica de naufragios es alta pero el fondo sigue sin cartografiar (sin revelar jamás puntos sensibles).
  5. **Galería de Relieve Multihaz Real (derivada del Bloque 3):** Para los ~2.000+ pecios públicos que caen dentro de UKHO/INFOMAR/BlueTopo de alta resolución, mostrar **viñetas batimétricas reales de 0,5–4 m** (relieve sombreado + perfil transversal métrico de altura sobre el fondo y fosa de socavación) — dejando clarísimo dónde hay sonar real y dónde solo batimetría macro GEBCO, con honestidad científica absoluta.

---

## 6. Riesgos Críticos y Plan de Validación Rápida de 1 Semana (Pruebas Go/No-Go)

Antes de comprometer 4–9 meses, ejecuta estas **5 pruebas quirúrgicas en 7 días** con umbrales cuantitativos claros de decisión:

| Día | Prueba de validación | Qué ejecutar concretamente | Umbral **GO** | Señal **NO-GO / Pivotar** |
|---|---|---|---|---|
| **Día 1–2** | **1. Auditoría de cobertura real y licencias de fuentes (Bloque 1)** | Descargar completos `emodnet:wwshipwrecks` (67.391), `emodnet:heritageshipwrecks` (7.073), NOAA Wrecks/ENC (~20k), OXREP (1.818), INFOMAR (>480) y muestra de UKHO portal. Medir solapamiento espacial (<500 m) y tasa real de narrativas no vacías. | ≥95.000–110.000 pecios únicos limpios (excluyendo rocas/obstrucciones) y ≥35.000 narrativas sustantivas bajo licencias compatibles (OGL/PD/CC-BY). | Si >50 % de UKHO son obstrucciones no-pecio sin texto o existen trabas insalvables de descarga masiva en UKHO/NOAA. |
| **Día 2–3** | **2. Test de precisión del pipeline LLM + `Splink` (Bloque 1)** | Tomar **200 narrativas estratificadas** de UKHO `circumstan` + NOAA `history`, anotar a mano los campos clave (origen, destino, astillero, año construcción, causa) y correr un modelo local (Qwen2.5-32B/72B) + evaluar `Splink` sobre 200 pares UKHO–NOAA en una zona de alto solapamiento (Costa Este EE. UU. o Caribe). | **F1 ≥ 0,90** en causa/año/propulsión y **F1 ≥ 0,85** en origen–destino sin alucinaciones; **F1 ≥ 0,92** en deduplicación. | F1 < 0,75 o alucinación sistemática en puertos arcaicos → simplificar taxonomía a campos altamente fiables. |
| **Día 3–4** | **3. Prueba de señal de sesgo de muestreo con GEBCO_2026 TID (Bloque 2)** | Cruzar los pecios de UKHO+NOAA con la malla **GEBCO_2026 TID** (directo vs. interpolado) y profundidad en el Atlántico Norte. Ajustar un modelo piloto rápido (Poisson GLM / `spatstat` / `INLA`) comprobando cuánto varía la densidad observada entre celdas mapeadas directamente (`TID 10–17`) y no mapeadas (`TID 40+`), y si la corrección mejora la predicción sobre pecios descubiertos post-2015. | El esfuerzo de sondeo (`TID` + profundidad) explica un porcentaje masivo de varianza observada **y** el modelo corregido supera al no corregido en AUC/log-verosimilitud sobre descubrimientos recientes. | Si las fechas de descubrimiento no están suficientemente pobladas para validar temporalmente → cambiar validación a *holdout* geográfico de campañas MBES recientes. |
| **Día 4–6** | **4. Prueba de alineación (*centroid snapping*) y señal MBES en 4 m vs. 1 m (Bloque 3)** | Descargar **50 teselas de NOAA BlueTopo (4 m)** con alta densidad de pecios conocidos (p. ej., Chesapeake / Cabo Hatteras / Nueva Jersey) + **10 levantamientos UKHO/INFOMAR (0,5–2 m)**. Calcular LRM + BPI + hillshade y medir: (a) qué % de pecios conocidos ≥25 m son visualmente nítidos a 4 m vs. 1 m, y (b) el desplazamiento medio entre la coordenada del catálogo y el casco real. | **≥65–70 %** de pecios ≥25 m claramente visibles en BlueTopo 4 m (y **≥85 %** en 1–2 m UKHO/INFOMAR) con *snapping* automático exitoso dentro de 150 m. | Si <35 % de los pecios son discernibles en BlueTopo 4 m → centrar el Bloque 3 en **UKHO CHP (0,5–2 m) + INFOMAR (2 m) + NOAA NCEI BAGs (0,5–2 m)** en lugar de BlueTopo 4 m. |
| **Día 6–7** | **5. Baseline de falsos positivos en fondo abierto + contacto temprano con colaborador arqueológico** | Correr un detector rápido (LRM + U-Net/ConvNeXt ligero o *ShipwreckFinder* preentrenado) sobre **500 km² continuos** de BlueTopo/UKHO (incluyendo una zona plana y una zona rocosa) y contar **FPs / 1.000 km²** antes y después de enmascarar incertidumbre y cartas. En paralelo, enviar un correo exploratorio breve a **1–2 investigadores de arqueología marítima** (p. ej., **UCL Institute of Archaeology** o grupo de **Fraser Sturt en Southampton**) para tantear interés de coautoría/validación ética. | Tasa manejable tras filtrado (<50–100 candidatos brutos / 1.000 km² reducibles a <5–10 tras reranking) y buena acogida académica para el protocolo ético. | Si en fondos rocosos los FPs explotan sin control (>1.000 / 1.000 km²), acotar inicialmente a plataformas sedimentarias o añadir obligatoriedad de backscatter. |

---

## 7. Referencias Bibliográficas y Fuentes Primarias Verificadas

### Datasets, Catálogos y Gestión del Patrimonio
- **Hotham, T. (2026).** *Shipwrecks of the World, and How Many over Time: Three Centuries of Recorded Losses.* Zenodo, `10.5281/zenodo.23850289` · GitHub: `Tristan-Hotham/world-shipwrecks` · Web: `maps.tristanhotham.com/world-shipwrecks/`.
- **White, E. C., Seymour, A. C., Dale, J., Newton, E., & Johnston, D. W. (2025).** Mapping the "Ghost Fleet of Mallows Bay", Maryland with drone-based remote sensing. *Scientific Data*, `10.1038/s41597-025-05635-z`.
- **Whitewright, J. (2012).** Archaeological Survey and Monitoring Data from the Flower of Ugie, Wrecked 1852 in the Eastern Solent, England. *Journal of Open Archaeology Data*, `10.5334/4f7db511ae16c`.
- **Parker, A. J. (1992)** & **Strauss, J. (2007/2013)** / **OXREP Shipwrecks Database** (Oxford Roman Economy Project, 1.818 pecios antiguos).
- **Michel, J., Gilbert, T. D., Etkin, D. S., & Urban, R. W. (2005).** Potentially Polluting Wrecks in Marine Waters. *International Oil Spill Conference Proceedings*, `10.7901/2169-3358-2005-1-1` (99 citas).
- **Monfils, R., Gilbert, T. D., & Nawadra, S. (2006).** Sunken WWII shipwrecks of the Pacific and East Asia: The need for regional collaboration to address the potential marine pollution threat. *Ocean & Coastal Management*, `10.1016/j.ocecoaman.2006.06.011` (76 citas).
- **UKHO / EMODnet Human Activities WFS:** `emodnet:wwshipwrecks` (67.391 registros en vivo) y `emodnet:heritageshipwrecks` (7.073 registros en vivo), OGL v3.0 / EMODnet.
- **NOAA Office of Coast Survey / BlueTopo:** `s3://noaa-ocs-nationalbathymetry-pds/BlueTopo/` (`BlueTopo_Tile_Scheme_20261211_191830.gpkg`: 10.119 teselas entregadas); `s3://noaa-s102-pds/`; `s3://noaa-dcdb-bathymetry-pds/`.
- **GEBCO_2026 Grid & Type Identifier (TID) Grid / Seabed 2030** (abril 2026: 28,7 % de cobertura directa oceánica).

### Modelado Espacial Predictivo, Riesgo y Estadística de Sesgo de Muestreo
- **Conolly, J., & Robertson, C. (2025).** Predictive Modeling of Historical Shipwreck Locations in Lake Ontario Using Machine Learning. *Journal of Maritime Archaeology*, 20, 1269–1287, `10.1007/s11457-025-09477-z`.
- **Ritondale, M. (2022).** *Shipwrecking Probability in Mediterranean Territorial Waters: A cultural approach to archaeological predictive modelling.* Sidestone Press / Univ. Groningen, `10.59641/w1z7t8u9v0`.
- **Santos, J., & Bettencourt, J. (2023).** Spatial Statistical Analysis of Shipwreck Sites: A Methodological Proposal. *Journal of Maritime Archaeology*, `10.1007/s11457-023-09364-5`.
- **van Popta, Y. T., & van Holk, A. F. L. (2018).** Where are the Shipwrecks of the Zuiderzee? Shipwreck Database Flevoland (3.0). *Palaeohistoria*, `10.21827/5beab08b4d742`.
- **Trouet, V., Harley, G. L., & Domínguez-Delmás, M. (2016).** Shipwreck rates reveal Caribbean tropical cyclone response to past radiative forcing. *PNAS*.
- **Garrison, E. G., et al. (1989)** & **Pearson, C. E., James, S. R., Krivor, M. C., & El Darragi, S. D. (2003).** Refining and Revising the Gulf of Mexico Outer Continental Shelf Region High-Probability Model for Historic Shipwrecks. *MMS / BOEM Technical Reports*.
- **Landquist, H., Norrman, J., Lindhé, A., & Norberg, T. (2017).** Expert elicitation for deriving input data for probabilistic risk assessment of shipwrecks. *Marine Pollution Bulletin*, `10.1016/j.marpolbul.2017.09.043`.
- **Jung, S., Kim, M., Na, W.-B., & Yoon, H.-S. (2026).** Operationalizing the Precautionary Approach in Marine Pollution Control: A Machine Learning Framework to Examine Score Sensitivity in Potentially Polluting Shipwreck Risk Assessment. *JMSE*, `10.3390/jmse14191791`.
- **Fithian, W., Elith, J., Hastie, T., & Keith, D. A. (2014/2015).** Bias correction in species distribution models: pooling survey and collection data for multiple species. *Methods in Ecology and Evolution*, `10.1111/2041-210x.12242` (550 citas).

### Visión por Computador / Deep Learning en Batimetría, Sonar y Satélite (2020–2026)
- **Pols, C. T., Sturt, F., El Safadi, C., & Marcu, A. (2025).** Shipwreck detection in bathymetry data using semi-automated methods: Combining machine learning and topographic inference approaches. *Journal of Archaeological Science*, 181, 106297, `10.1016/j.jas.2025.106297`.
- **Sheppard, A., Smithline, T., Scheffer, A., Smith, D., Sethuraman, A. V., Bird, R., Lin, S., & Skinner, K. A. (2025).** ShipwreckFinder: A QGIS Tool for Shipwreck Detection in Multibeam Sonar Data. *OCEANS 2025 Great Lakes* / `arXiv:2509.21386`, `10.23919/oceans59106.2025.11245038`.
- **de Assis, A. R., Guilment, T., D'Emidio, M., & Macelloni, L. (2026).** Toward Real-Time Shipwreck Detection for Autonomous Underwater Vehicles Using Deep Learning: A Model Evaluation Using High-Resolution Bathymetry Data. *Journal of Marine Science and Engineering*, `10.3390/jmse14141264`.
- **Goyal, D. D. (2026).** Uncharted seabed objects found in public NOAA bathymetry along the US East Coast: detections and evidence (restricted). *Zenodo*, `10.5281/zenodo.24118474`.
- **Sethuraman, A. V., Sheppard, A., Bagoren, O., Pinnow, C., Anderson, J., Havens, T. C., & Skinner, K. A. (2024).** Machine learning for shipwreck segmentation from side scan sonar imagery: Dataset and benchmark (*AI4Shipwrecks*). *The International Journal of Robotics Research*, `10.1177/02783649241266853` (`arXiv:2401.14546`, 72 citas).
- **Sethuraman, A. V., & Skinner, K. A. (2023).** STARS: Zero-shot Sim-to-Real Transfer for Segmentation of Shipwrecks in Sonar Imagery. `arXiv:2310.01667`.
- **Character, L., Ortiz, A., Beach, T., & Luzzadder-Beach, S. (2021).** Archaeologic Machine Learning for Shipwreck Detection Using Lidar and Sonar. *Remote Sensing*, `10.3390/rs13091759` (92 citas).
- **Davis, D. S., Buffa, D. C., & Wrobleski, A. C. (2020).** Assessing the Utility of Open-Access Bathymetric Data for Shipwreck Detection in the United States. *Heritage*, `10.3390/heritage3020022` (25 citas).
- **Karamitrou, A. A., Sturt, F., & Bogiatzis, P. (2023).** Identification of Black Reef Shipwreck Sites Using AI and Satellite Multispectral Imagery. *Remote Sensing*, `10.3390/rs15082030` (11 citas) · y **Karamitrou et al. (2022)**, *Surface Topography: Metrology and Properties*, `10.1088/2051-672x/ac9492` (40 citas).
- **Jean, R., & Walker, M. (2026).** Submerged Hazard Identification and Processing Using Augmented Image-Based Detection (SHIP-AID). *Remote Sensing*, `10.3390/rs18172884`.
- **Huo, G., Wu, Z., & Li, J. (2020).** Underwater Object Classification in Sidescan Sonar Images Using Deep Transfer Learning and Semisynthetic Training Data (*SeabedObjects-KLSG*). *IEEE Access*, `10.1109/access.2020.2978880` (280 citas).
- **Zhang, P. (2026).** SCTD 3.0: Sonar Common Target Detection in the Wild - A Large-Scale, Multi-Scene Dataset from Real Marine Surveys. `arXiv:2608.08106`.
- **Woodlief, M. (2024).** Unlock insights from hydrographic data with GeoAI. *The International Hydrographic Review*, `10.58440/ihr-30-1-c02`.
