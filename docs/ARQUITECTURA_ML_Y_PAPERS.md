# Arquitectura de Machine Learning, Estadística Espacial, Uso de GPUs y Estrategia de Papers

## 1. Tres Ángulos Publicables sobre un Mismo Pipeline Modular

La estrategia óptima no es embutir tres contribuciones distintas en un solo manuscrito inmanejable, sino construir **una infraestructura de datos limpia que desbloquea 3 salidas escalonadas** (cada una con valor independiente):

### Ángulo 1 (Base rápida y activo fundacional · Meses 1–2): *GlobalWrecks*
- **Revista objetivo:** ***Nature Scientific Data*** (objetivo #1) o ***Earth System Science Data (ESSD)***.
- **Título tentativo:** *"GlobalWrecks: A Harmonized, Probabilistically Deduplicated and LLM-Enriched Open Dataset of Global Historical Shipwrecks"*.
- **Ingeniería y rigor:**
  1. Fusión FAIR de UKHO OGL + NOAA AWOIS/ENC + EMODnet Heritage + OXREP + MaSS + INFOMAR + AUCHD (subconjunto abierto) + Wikidata (en capa de licencia separada de Wikipedia CC BY-SA).
  2. **Resolución probabilística de entidades (Fellegi–Sunter con `Splink`):** vinculación reproducible con bloqueo espaciotemporal (un mismo barco suele aparecer con nombre variante `SS BALBEC` vs `BALBEC (1853)`, coordenada desplazada 100–2.000 m y fecha ±1 día), validada contra **1.000 pares ambiguos etiquetados manualmente**.
  3. **Extracción estructurada LLM en clúster UCL (`vLLM` + JSON estricto):** dos familias de modelos abiertos 27B–72B (p. ej. Qwen2.5-72B + Llama-3.3-70B / Gemma-3-27B) con doble verificación sobre **>50.000 narrativas** (`circumstan` + `history`), evaluadas contra **500–1.000 narrativas anotadas por humanos** (reportando Precisión/Recall/F1 por campo).
  4. Campos derivados de alto valor: grafo mundial **Origen → Destino**, astillero/propulsión/edad al hundimiento, taxonomía causal unificada, precisión posicional y sensor, y **proxy abierto de Potentially Polluting Wrecks (PPW)**.

### Ángulo 2 (ADN estadístico puro · Meses 2–4): *El Océano Invisible*
- **Revista objetivo:** ***Communications Earth & Environment*** (*Nature Portfolio*), ***PNAS Nexus***, ***Journal of Archaeological Science*** o ***Spatial Statistics*** / ***Annals of Applied Statistics***.
- **Título tentativo:** *"Mapping What Remains Unfound: Bias-Corrected Spatial Point Process Modeling of Global Historical Shipwrecks"*.
- **Innovación matemática (0 precedentes globales):**
  - Formular los naufragios conocidos como un **proceso puntual espacial adelgazado (*Thinned Inhomogeneous Poisson / Log-Gaussian Cox Process*, LGCP)** siguiendo a Fithian et al. (2014/2015, *MEE*) y Simpson et al. (2016):
    `λ_obs(s, e) = λ_true(s, e) × p_detect(s, e)`
  - Desacoplar el riesgo real `λ_true(s, e)` (pendiente/bajos GEBCO, costa rocosa, oleaje p99 ERA5, exposición histórica CLIWOC/ICOADS/convoyes/puertos) del sesgo de esfuerzo `p_detect(s, e)` usando la **malla TID de GEBCO_2026** + **densidad multihaz IHO DCDB** + **profundidad/buceo** + **capacidad hidrográfica**.
  - **Validación irrefutable:** entrenar sobre pecios descubiertos antes de 2010–2015 y evaluar si `λ̂_true(s)` supera a MaxEnt y Random Forest sin corrección al predecir **descubrimientos reales posteriores en corredores recién mapeados por multihaz**.
  - **Salida pública:** mapa global de **«Puntos Ciegos Históricos»** (alta `λ̂_true` + baja `p̂_detect`) con incertidumbre bayesiana (INLA-SPDE o SVI en JAX/NumPyro en GPU).

### Ángulo 3 (Salto ML/CV + impacto mediático · Meses 4–8): *BathyWreck-Bench* + *SeafloorSSL*
- **Revista objetivo:** ***Remote Sensing of Environment***, ***ISPRS Journal of Photogrammetry and Remote Sensing***, ***IEEE TGRS*** o ***NeurIPS Datasets & Benchmarks***.
- **Título tentativo:** *"BathyWreck-Bench and SeafloorSSL: Self-Supervised Multi-Channel Bathymetry Foundation Models for Cross-Basin Shipwreck Detection"*.
- **Por qué rompe el estado del arte actual (*ShipwreckFinder* 2025 `IoU=0,494` con 60 archivos; de Assis 2026 solo Inglaterra):**
  1. **`BathyWreck-Bench` (2.000–4.000+ pecios reales en ≥4 cuencas):** cruzar UKHO + NOAA + INFOMAR + AusSeabed con MBES abierto, resolviendo el **coordinate jitter (30–500 m)** mediante un algoritmo automático de ***centroid snapping*** sobre prominencia LRM + verificación humana en el conjunto de test + **negativos difíciles etiquetados** (rocas, dunas submarinas, cables, arrecifes artificiales, costuras de franja multihaz).
  2. **Tensores físicos multicanal `float32` (NO renders RGB 8-bit):** entrada de 6–8 canales métricos: **Modelo de Relieve Local (LRM)**, **BPI/TPI multiescala** (10 m, 30 m, 100 m), **pendiente**, **curvatura media/gaussiana**, **hillshades multi-azimut**, **incertidumbre vertical** y **backscatter** donde exista.
  3. **`SeafloorSSL` (Preentrenamiento autosupervisado en A100/H100 de UCL):** entrenar **MAE / DINOv2 / ConvNeXt-V2** sobre millones de parches sin etiquetar extraídos de **>500.000 km² de MBES abierto**, y afinar sobre `BathyWreck-Bench`.
  4. **Estándar de evaluación duro:** validación **Leave-One-Basin-Out** (entrenar en UK + EE. UU., testar en Irlanda rocosa + Australia) + **curvas FROC (Recall vs. Falsos Positivos por 1.000 km² de fondo continuo)**.
  5. **Fusión jerárquica macro + micro y barrido responsable:** combinar el prior espacial `λ̂_true(s)` (Ángulo 2) con el detector `SeafloorSSL` + filtro de incertidumbre y cartas sobre >500.000 km² de BlueTopo + UKHO + INFOMAR, entregando los candidatos nuevos bajo el protocolo de `docs/PROTOCOLO_ETICO_Y_LEGAL.md`.

---

## 2. Matriz de Asignación Óptima de Cómputo (CPU vs. Modal vs. Clúster UCL CS)

| Componente | Hardware óptimo | Justificación técnica y coste estimado |
|---|---|---|
| Deduplicación probabilística (`Splink`) + ETL tabular (`DuckDB`/`Polars`) | **CPU local** | 250k filas con bloqueo geográfico/temporal corren en minutos; usar GPU aquí no aporta nada. |
| Pre-filtrado topográfico clásico (pendiente/TPI/LRM tipo Pols 2025) | **CPU local o workers CPU en Modal** | Operaciones matriciales rápidas y baratas en CPU/Numba/GDAL. |
| **Extracción LLM sobre 50k–100k narrativas (`circumstan` + `history`)** | **Clúster GPU UCL CS (H100/A100)** | Correr Qwen2.5-72B + Llama-3.3-70B/Gemma-3-27B con `vLLM` cuesta **$0 en APIs** y ofrece **100 % reproducibilidad con pesos congelados** para revisión por pares. |
| **Preentrenamiento `SeafloorSSL` (MAE / DINOv2 / ConvNeXt-V2 sobre >500k km²)** | **Clúster GPU UCL CS (4–8× A100/H100)** | Varios días de preentrenamiento multi-GPU; ventaja decisiva que casi ningún grupo de arqueología marítima tiene. |
| **Barrido masivo e inferencia sobre 10.119 teselas BlueTopo + 6.000 campañas UKHO + INFOMAR** | **Modal serverless (`us-east-1`)** | Co-localizado con el bucket AWS S3 de NOAA (`$0` egress): 50–100 contenedores paralelos barren **~500.000 km² en <2 horas por ~$20–$50**. |
| **Reranker multimodal (VLM/ViT) sobre top 10k–20k candidatos MBES** | **Modal o UCL CS** | Reduce en un orden de magnitud la revisión humana antes de reportar a hidrógrafos. |
| **LGCP espacial bayesiano/variacional global** | **1–2 GPUs UCL (JAX/NumPyro/PyTorch) o CPU alta RAM (`R-INLA`)** | Acelera SVI y validación cruzada espacial sobre >110k puntos y millones de nodos de cuadratura. |
| **Servicio web en producción (`WreckAtlas`)** | **0 GPUs (Cloudflare Pages + R2)** | Todo precalculado a PMTiles + Parquet/DuckDB-WASM + COGs estáticos. |
