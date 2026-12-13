# Protocolo Ético, Legal y de Licencias (OBLIGATORIO)

Este documento define las **líneas rojas legales y éticas** del proyecto `wreck-atlas`. Su incumplimiento puede impedir la publicación en revistas de alto impacto, bloquear colaboraciones con arqueólogos/hidrógrafos o vulnerar leyes nacionales de patrimonio marítimo.

---

## 1. Marco Legal de Patrimonio Cultural Subacuático (Detección de Nuevos Pecios)

1. **Convención de la UNESCO de 2001 sobre la Protección del Patrimonio Cultural Subacuático:**
   - Establece la **preservación *in situ*** como prioridad y prohíbe la explotación comercial (Regla 2 del Anexo).
   - Publicar abiertamente coordenadas precisas de pecios históricos no cartografiados ni protegidos facilita el saqueo ilegal (*looting*) y contraviene las buenas prácticas científicas internacionales.
2. **Legislación del Reino Unido (crítica operando desde UCL / Londres):**
   - ***Protection of Wrecks Act 1973***: protege sitios designados con zonas de exclusión.
   - ***Protection of Military Remains Act 1986 (PMRA)***: protege buques y aeronaves militares hundidos como tumbas de guerra **incluso antes de que se conozca o publique su localización exacta**.
3. **Legislación de Estados Unidos:**
   - ***Sunken Military Craft Act (SMCA, 2004)***: protege naves militares estadounidenses en todo el mundo y extranjeras en aguas de EE. UU.
   - ***National Historic Preservation Act (NHPA), Sección 304***: faculta a las agencias federales a **retener coordenadas exactas** de sitios arqueológicos para evitar el expolio.

---

## 2. Protocolo de Divulgación Responsable (Estándar Validado en Noviembre 2026)

Siguiendo el precedente real validado por Dev D. Goyal (`10.5281/zenodo.24118474`, nov 2026, con 2 registros aceptados por el Maryland Historical Trust):

1. **Separación física estricta de dos capas:**
   - **Capa Pública (`data/processed/`, GitHub, `BathyWreck-Bench`, web `WreckAtlas`):** contiene **EXCLUSIVAMENTE** pecios ya publicados abiertamente en fuentes oficiales (UKHO OGL, NOAA ENC/AWOIS, EMODnet Heritage, INFOMAR, OXREP con coordenadas generalizadas).
   - **Capa Restringida (`data/restricted/`, siempre en `.gitignore`):** contiene todos los **candidatos nuevos no cartografiados** detectados por el modelo MBES. **NUNCA** subir coordenadas exactas a GitHub, papers abiertos ni a la web pública.
2. **Divulgación coordinada previa a la publicación:**
   - Depositar los dossiers de evidencia de candidatos nuevos en un repositorio de **acceso restringido verificable** (Zenodo Restricted Access o archivo institucional de UCL).
   - Notificar los candidatos antes de publicar a las autoridades competentes: **UKHO**, **Historic England**, **NOAA Office of Coast Survey**, **SHPOs estatales** e **INFOMAR**.
   - Buscar colaboración/coautoría temprana con arqueólogos marinos (**UCL Institute of Archaeology** o el grupo de **Fraser Sturt en la Univ. of Southampton**) para co-validar detecciones y avalar el protocolo ético ante revisores.
3. **Cómo reportar en el paper público y en la web:**
   - En el paper: métricas agregadas, curvas FROC, perfiles de altura/batimetría **sin coordenadas exactas** (o agregados a celdas ≥10–25 km) y las confirmaciones oficiales recibidas de las agencias.
   - En la web (`El Océano Invisible`): mostrar exclusivamente **hexágonos macro de probabilidad** del modelo espacial LGCP, nunca puntos exactos de posibles hallazgos inéditos.

---

## 3. Higiene de Licencias para el Dataset Citable (`GlobalWrecks`)

Para que `GlobalWrecks` sea libremente reutilizable y citable (incluido uso comercial / educativo sin contaminación *copyleft*):

- **Núcleo principal (`GlobalWrecks-Core`, licencia CC BY 4.0 + atribuciones OGL/PD):**
  - UKHO *Wrecks & Obstructions* y UKHO CHP MBES → **Open Government Licence v3.0 (OGL)** (permite uso comercial y derivación con atribución expresa: *«Contains public sector information, licensed under the Open Government Licence v3.0, from the UK Hydrographic Office»*).
  - NOAA AWOIS/ENC, NOAA BlueTopo, NOAA S-102, IHO DCDB → **Dominio Público**.
  - INFOMAR Irlanda, AusSeabed → **CC BY 4.0**.
  - Wikidata → **CC0**.
  - EMODnet / OXREP / MaSS → atribución académica estándar (verificar licencia exacta de cada subtabla antes de empaquetar).
- **Aislamiento obligatorio de CC BY-SA y fuentes propietarias:**
  - **NUNCA** incluir datos raspados de `wrecksite.eu` ni de `GMWD` (propietarios/paywall).
  - Si se añade cualquier enriquecimiento textual procedente de **Wikipedia (CC BY-SA 4.0)** o **OSM (ODbL)**, mantenerlo en un **archivo satélite opcional separado** (`globalwrecks_wiki_enrichment.parquet` bajo CC BY-SA 4.0) para no forzar *share-alike* sobre el núcleo limpio OGL/PD/CC-BY.
