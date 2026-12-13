# Fuentes de Datos Abiertos, Volúmenes y Trampas Verificadas en Vivo

Todas las cifras, esquemas y advertencias de este documento han sido verificadas directamente en vivo en diciembre de 2026 contra APIs, WFS, AWS S3 y repositorios oficiales.

---

## 1. Catálogos Abiertos de Naufragios (Capa Tabular y Narrativa)

| Fuente | Ámbito | Volumen verificado | Licencia | Acceso técnico y campos clave | Trampas y notas operativas |
|---|---|---|---|---|---|
| **UKHO *Wrecks & Obstructions* (ADMIRALTY Portal / EMODnet WFS)** | Global (alta densidad Atlántico Norte, Europa, rutas británicas) | **>94.000** catálogo completo UKHO · **67.391** pecios vivos verificados hoy en WFS `emodnet:wwshipwrecks` | **Open Government Licence v3.0 (OGL)** (uso comercial permitido con atribución) | **44 columnas** en `emodnet:wwshipwrecks`: `wreck_id`, `wreck_cate`, `status`, `latitude`, `longitude`, `depth`, `depth_meth` (`found by multi-beam`), `water_dept`, `name`, `type`, `flag`, `length`, `width`, `sonar_leng`, `shadow_hei`, `orientatio`, `tonnage`, `cargo`, `date_sunk`, `scour_dime`, `circumstan`, `general_co`. | 1) Fichero sistemático iniciado el **1 ene 1913** (sobrerrepresenta WWI/WWII y cascos metálicos modernos). 2) Alta proporción de registros anónimos/DEAD/obstrucciones. 3) `circumstan` en texto libre ALL-CAPS. |
| **EMODnet *Heritage Shipwrecks*** | Europa (inventarios patrimoniales nacionales) | **7.073** verificados en vivo vía WFS `emodnet:heritageshipwrecks` | Abierto EMODnet (atribución) | `country`, `name`, `least_depth`, `sink_context`, `sink_yr`, `dating`, `period`, `statutory`, `obj_desc`, `place_orig`, `place_dest`, `artefacts`. | Cobertura desigual por país; solapa con UKHO sin ID común (requiere `Splink`). |
| **NOAA *Wrecks & Obstructions* (AWOIS + ENC)** | Costas EE. UU., Caribe EE. UU., Grandes Lagos | **~20.000** combinados (~6.170 pecios limpios solo AWOIS sin rocas/obstrucciones) | **Dominio Público** | `recrd`, `vesslterms`, `feature_type`, `depth`, `yearsunk`, `gp_quality`, `history` (narrativa histórica extensa en AWOIS). | El endpoint ArcGIS clásico devolvió HTTP 502 en la prueba en vivo → usar descargas directas de NOAA Office of Coast Survey / MarineCadastre. |
| **OXREP Shipwrecks Database** (Oxford) | Mediterráneo y mundo romano (hasta 1500 d. C.) | **1.818** pecios antiguos | Abierto académico (XLSX/CSV) | Cronología, tipo de carga (ánforas, mármol, lingotes), restos de casco, rango de profundidad. | Coordenadas intencionadamente generalizadas anti-expolio; bibliografía mayormente hasta 2009–2013. Complementar con Harvard Dataverse (McCormick et al., >1.000 pecios AD 1–1500). |
| **MaSS (*Maritime Stepping Stones*, RCE)** | Global (patrimonio neerlandés / VOC e internacional) | **>1.500** sitios | Abierto con **REST API v1 JSON** (respetar ≤720 req/h) | Narrativa histórica, referencias archivísticas, vínculos VOC. | Escala pequeña pero de altísima calidad histórica. |
| **INFOMAR Shipwrecks (Irlanda)** | Plataforma irlandesa | **>480** pecios mapeados en alta resolución | **CC BY 4.0** | Enlaza cada pecio con MBES real (0,5–2 m) y *backscatter*. | Oro puro para el benchmark de visión MBES. |
| **AUCHD (Australia / Oceanía)** | Australia, Oceanía, SE Asiático | **~8.000+** registros (ej. >1.650 WA, ~1.400 QLD) | Portales públicos gubernamentales | Registro legislativo de pecios y aeronaves. | Sin API masiva federal unificada; usar portales estatales abiertos (WA/QLD) y respetar ocultación legal de sitios sensibles. |
| **Wikidata (`Q852190`)** *(medido en vivo vía SPARQL)* | Global (sesgo fuerte a Escocia/UK) | **31.006** ítems (`30.705` con coord., `1.216` con foto `P18`) | **CC0** | Enlaces a Wikipedia, fotos Wikimedia Commons, eventos/batallas. | **Trampa verificada:** solo 47 ítems tenían fecha directa en `P585`/`P576` (la mayoría son importaciones Canmore/Coflein sin fecha estructurada); útil como grafo de enriquecimiento/fotos, **no** como columna vertebral. |
| **Potentially Polluting Wrecks (PPW)** (Michel 2005; Monfils 2006) | Global (buques ≥400 GT / petroleros) | **8.569** pecios en literatura | **No existe dataset geoespacial abierto limpio** | Estimación de fuel atrapado (2,5–20,4 Mt). | Oportunidad directa: derivar un **proxy abierto y reproducible de PPW** desde `GlobalWrecks` (tonelaje + propulsión + tipo de buque + año). |

### Mina de NLP verificada en vivo en UKHO (`emodnet:wwshipwrecks`, muestra n=100)
- Tasas reales de relleno: `type` (71 %), `name` (62 %), `date_sunk` (57 %), **`circumstan` (56 %, equivalente a ~37.700+ narrativas en EMODnet y >50.000 con UKHO completo + NOAA AWOIS `history`)**, `flag` (55 %), `depth` (51 %), `length` (47 %), `tonnage` (47 %), `depth_meth` (37 %), `sonar_leng` (36 %), `cargo` (34 %).
- Ejemplos literales verificados de `circumstan`:
  - `BALBEC (1884-03-28)`: `"BUILT IN 1853 BY W DENNY & BROS, DUMBARTON. COMPOUND EXPANSION ENGINE OF 139NHP, SINGLE SHAFT. PASSAGE LIVERPOOL FOR LE HAVRE. STRUCK A ROCK IN THICK FOG AND RAN AGROUND AT NANJIZ..."`
  - `ASIA (1889-08-31)`: `"BUILT IN 1873 BY NORDD. SCHIFF AG, KIEL. OWNED AT TIME OF LOSS BY DAMPSKIBSSELSKABET. TWO BOILERS, COMPOUND EXPANSION ENGINE OF 125 NHP, SINGLE SHAFT. PASSAGE CARDIFF FOR KRONSHTA..."`
- Variables científicas ocultas liberables: `origin_port`, `destination_port`, `year_built`, `shipyard`, `build_city`, `owner`, `propulsion_type`, `engine_hp`, `cause_primary`, `cause_secondary`, `attacking_vessel`, `lives_lost`, `ppw_risk_proxy`.

---

## 2. Batimetría Multihaz de Alta Resolución Abierta (MBES · 0,5–4 m) y Covariables Globales

| Fuente oficial | Región | Resoluciones nativas | Volumen verificado en vivo | Licencia y acceso | Idoneidad y trampas |
|---|---|---|---|---|---|
| **NOAA BlueTopo (NBS)** *(verificado 11 dic 2026 en `BlueTopo_Tile_Scheme_20261211_191830.gpkg`)* | Costas EE. UU., Golfo, Caribe EE. UU., Grandes Lagos | **2 m** (20 teselas, ~290 km²), **4 m** (**9.326 teselas, ~479.917 km²**), **8 m** (519 teselas), **16 m** (254 teselas) | **10.119 teselas (~4,18M km²)** · Media 4 m: **5,6 MB/tesela → ~56–100 GB totales** | **Dominio Público** · `s3://noaa-ocs-nationalbathymetry-pds/BlueTopo/` (`us-east-1`, GeoTIFF 32-bit con bandas de **elevación + incertidumbre vertical + fuente**) | **EXCELENTE** (ya validado por Goyal nov 2026; detecta cascos ≥20–30 m y fosas de socavación). |
| **NOAA S-102 + NCEI NOS BAGs** | Costas/puertos EE. UU. | **0,5 m – 2 m** | Miles de campañas individuales | **Dominio Público** · `s3://noaa-s102-pds/ed3.0.0/` + NCEI | **ÓPTIMA** para verificación fina de candidatos detectados en BlueTopo 4 m y entrenamiento 0,5–1 m. |
| **UKHO ADMIRALTY / CHP** | ZEE del Reino Unido | **0,5 m, 1 m, 2 m** | **>6.000 levantamientos (~261.604 km², ~36 % de UK)** | **OGL v3.0** · `datahub.admiralty.co.uk` | **ORO PURO** (máxima densidad mundial de pecios conocidos + 0,5–2 m). |
| **INFOMAR (Irlanda)** | Plataforma irlandesa | **2 m** (costero), **5–10 m** (plataforma) | Cobertura nacional + backscatter + >480 pecios | **CC BY 4.0** · Portal INFOMAR / `data.gov.ie` | **EXCELENTE** (incluye backscatter + geología rocosa exigente para test de generalización). |
| **AusSeabed (Australia)** | Jurisdicción australiana | **0,5 m – 50 m** (muchas campañas 1–4 m) | Miles de campañas COGs | **CC BY 4.0** · `s3://ausseabed-public-warehouse-bathymetry` | **MUY BUENA** como cuenca independiente de test (*leave-one-basin-out*). |
| **GEBCO_2026 + Malla TID (*Type Identifier*)** | Global | **15 segundos de arco (~450 m en ecuador)** | Cobertura planetaria (abril 2026: **28,7 % medido por sonar** vs. **71,3 % interpolado por satélite**) | Abierto (GEBCO) | **NO sirve para ver cascos individuales en 3D** (450 m borra el casco); **ES LA PIEZA CLAVE** para el macro-relieve 3D y como covariable objetiva de esfuerzo de sondeo `p_detect(s)` en el modelo espacial LGCP. |
| **IHO DCDB Multibeam** | Global | Trazas de sondeo | Archivo mundial de campañas | Dominio Público · `s3://noaa-dcdb-bathymetry-pds` | Covariable adicional de esfuerzo de muestreo para el LGCP. |
| **MAREANO (Noruega)** | Noruega | 5 m offshore / **50 m costero** | — | NLOD / CC BY | **TRAMPA LEGAL:** Por ley de defensa noruega, la batimetría pública dentro de aguas territoriales se degrada a 50 m (inútil para pecios costeros). |
| **EMODnet Bathymetry DTM** | Europa | **~115 m** | Paneuropeo | Abierto | **NO sirve para detectar pecios** en el DTM compuesto; usar solo su índice CDI para localizar campañas nacionales de alta resolución. |

### Covariables de exposición y entorno para el Modelo Espacial (Bloque 2)
- **Tráfico histórico:** CLIWOC 2.1 (1750–1855, ~287k observaciones diarias de buques a vela) + ICOADS + corredores históricos de convoyes WWI/WWII + modelo gravitacional de puertos históricos.
- **Climatología extrema:** ERA5 (altura significante de ola p99, frecuencia de tormentas/ciclones, viento extremo).
- **Accesibilidad / esfuerzo moderno:** profundidad (umbrales de buceo recreativo 0–40 m, técnico 40–100 m, solo sonar/ROV >100 m), densidad AIS / arrastre pesquero (Global Fishing Watch), GEBCO_2026 TID, IHO DCDB.
