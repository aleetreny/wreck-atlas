# Auditoría Competitiva Completa (Ronda 1 + Ronda 2 Adversarial · Dic 2026)

## 1. Ecosistema de Webs y Bases de Datos Existentes

| Plataforma / Proyecto | Tipo y Volumen | Qué hace bien | Debilidades y hueco que deja libre |
|---|---|---|---|
| **`wrecksite.eu`** | Base comunitaria/comercial (~224.850 pecios, >192.700 posiciones) | El mayor directorio comercial en línea para buceadores e historiadores. | Interfaz anticuada de mediados de los 2000; **paywall («suscripciones Hydro» por región)** para mapas completos y capas hidrográficas; sin API abierta; prohibido scraping; sin batimetría 3D, sin NLP ni comparadores; no citable en ciencia abierta. |
| **Tristan Hotham — *Shipwrecks of the World*** (`maps.tristanhotham.com/world-shipwrecks/`, Zenodo `10.5281/zenodo.23850289`, **31 oct 2026**) | Preprint/web indie reciente (243.071 filas de listas Wikipedia 1700–2025 + 52.124 pecios geolocalizados) | Lanzamiento moderno, rápido y abierto (CC BY-SA / CC0 / PD) con series temporales de Wikipedia + Wikidata + NOAA AWOIS. | **No revisado por pares.** Sesgo británico extremo (66 % en listas, **61 % de pecios mapeados en UK y 45 % solo en Escocia** por importación de Canmore; solo 36 % tiene año de pérdida). **Omite por completo UKHO OGL (67k–94k), EMODnet Heritage (7k), NOAA ENC, OXREP (1,8k), MaSS, AUCHD e INFOMAR.** Sin deduplicación probabilística (`Splink`), sin NLP hidrográfico, sin ML ni MBES. |
| **`offshoredataatlas.com` (*Wreck Explorer*)** | Web 3D moderna (cazada en Ronda 2) | Renderiza modelos 3D multihaz reales (0,5 m) de **varias decenas de pecios de Reino Unido** con carga progresiva desde datos públicos de UKHO. | **Solo Reino Unido y solo varias decenas de pecios.** Confirma además que la batimetría multihaz pública de UKHO permite generar visualizaciones 3D espectaculares sin restricciones legales. |
| **`uboat.net`** | Enciclopedia naval WWI/WWII (~1.100 U-boats, ~765 perdidos + bajas Aliadas) | Rigor histórico extraordinario en submarinos alemanes. | HTML clásico de los 90, nicho restringido a guerras mundiales, sin atlas 3D ni datos abiertos descargables. |
| **OXREP Shipwrecks (`oxrep.classics.ox.ac.uk`)** | Base académica Oxford (~1.818 pecios antiguos hasta 1500 d. C.) | Referencia mundial en comercio romano/antiguo (ánforas, mármol, tonelaje). | Tabla web austera + ZIP congelado; actualización bibliográfica frenada desde ~2009–2013; coordenadas generalizadas anti-expolio. |
| **Global Maritime Wrecks Database (GMWD)** | Shapefile comercial propietario (>250.000 puntos) | Agregación GIS comercial amplia. | De pago, cerrada, metodología opaca y no utilizable en ciencia abierta ni web pública gratuita. |
| **NOAA Wrecks Map / BDV / Living Shipwrecks 3D / Sketchfab** | Visores institucionales y colecciones fotogramétricas puntuales | Datos oficiales abiertos (Dominio Público) y escaneos 3D precisos en ~100–200 pecios emblemáticos. | Fragmentados, UX de visor ArcGIS gubernamental pesado, sin fusión global ni capa estadística/ML. |

---

## 2. Auditoría de Revistas de Datos y Literatura Académica (OpenAlex, Dic 2026)

Se verificó por ISSN exacto en OpenAlex el espacio real para publicar el dataset y los modelos:

| Venue / Categoría | Precedentes encontrados | Veredicto de oportunidad |
|---|---|---|
| ***Nature Scientific Data*** (`2052-4463`) | **Solo 1 paper en toda su historia** (White et al. 2025, `10.1038/s41597-025-05635-z`: ortomosaicos de dron de 147 pecios en una sola bahía, Mallows Bay, Maryland). | **OCÉANO AZUL (0 datasets globales).** |
| ***Earth System Science Data (ESSD)*** (`1866-3508`) | **0 papers.** | **OCÉANO AZUL.** |
| ***Journal of Open Archaeology Data*** (`2049-1565`) | **1 paper** (un único pecio: *Flower of Ugie*, Whitewright 2012). | **OCÉANO AZUL.** |
| **NLP / LLM + Entity Resolution sobre catálogos de naufragios** | **0 papers publicados** en toda la literatura indexada. | **CAMPO TOTALMENTE VIRGEN.** |
| **Predicción espacial / Mapa de peligrosidad de naufragios** | **0 papers globales o multicuenca corrigiendo sesgo de muestreo.** Solo estudios microlocales: Conolly & Robertson (2025, *JMA*, MaxEnt sobre **44 pecios** en Lago Ontario), Ritondale (2022, GIS Mediterráneo clásico), BOEM Golfo de México (Garrison 1989 / Pearson 2003). | **OCÉANO AZUL PARA UN ESTADÍSTICO.** |
| **Visión por Computador en Sonar Lateral (SSS/SAS)** | **SATURADO** de mejoras incrementales YOLO sobre *SeabedObjects-KLSG* (~1.030 img), *AI4Shipwrecks* (286 img, 28 pecios) y *SCTD 3.0* (Zhang ago 2026, >10k recortes SAS). | **NO competir aquí.** |
| **Visión por Computador en Batimetría Multihaz Abierta (MBES)** | **MUY VERDE Y CON ALTO TECHO:** *ShipwreckFinder* (Sheppard/Skinner, sept 2025) usó solo **60 archivos MBES** (`IoU = 0,494`, sin Transformers); Pols et al. (2025, *JAS*) cubrieron 3.131 km² del sur de Inglaterra; de Assis et al. (jul 2026, *JMSE*) evaluaron YOLO en recortes RGB de ~630 pecios de Inglaterra sin benchmark multicuenca ni `FPs/1000 km²`. **Prueba viva (10 nov 2026):** Dev D. Goyal (`10.5281/zenodo.24118474`) escaneó <8 % de BlueTopo 4 m (778 teselas) y halló **8 objetos no cartografiados (2 ya registrados por el Maryland Historical Trust)**. | **MEJOR OPORTUNIDAD ML/CV DEL PROYECTO.** |

---

## 3. Posicionamiento Definitivo Frente a Todos los Actores

- **Frente a `wrecksite.eu`:** Gratuito, abierto, reproducible, estéticamente de nivel museo, con rutas NLP, Columna Abisal 1:1 y batimetría real donde exista.
- **Frente a Hotham (oct 2026):** Rigor hidrográfico global real (UKHO OGL + NOAA ENC + EMODnet Heritage + OXREP + MaSS + INFOMAR + AUCHD), deduplicación probabilística `Splink`, NLP auditado sobre >50k narrativas, corrección formal de sesgo de muestreo y revisión por pares (*Scientific Data*).
- **Frente a *ShipwreckFinder* (2025) y de Assis (2026):** Salto de 60 archivos / 1 país a **2.000–4.000+ pecios en ≥4 cuencas (`BathyWreck-Bench`)**, preentrenamiento **SSL sobre >500.000 km² de tensores `float32`** (`SeafloorSSL`) y evaluación dura **Leave-One-Basin-Out + FROC (`FPs / 1.000 km²`)**.
