# Contexto, ADN de Producto y Visión Editorial (`wreck-atlas`)

## 1. Origen del Proyecto y ADN de Alejandro Treny

Este proyecto nace de un scouting competitivo riguroso sobre 7 ideas de webs ultra-nicho (+ 3 wildcards) buscando el próximo gran proyecto insignia de Alejandro tras:
1. **La web de las banderas (`computational-vexillology` / `flags-outlast-regimes`):** elegir un dominio histórico/cultural/visual apasionante, explotarlo hasta el límite absoluto y crear la mejor web de referencia posible con rigor enciclopédico.
2. **FireScope 3D (`fireline-atlas`):** fusión de múltiples bases científicas abiertas a gran escala (`12,5 M` incendios, 24 años de GlobFire + EFFIS, Sentinel-2 antes/después, relieve 3D real, tiles ligeros, fichas forenses descargables).

**Objetivo explícito fijado por Alejandro:**
- Crear **datos científicos de valor real** (el mayor dataset abierto del mundo en la temática, que la comunidad académica y divulgativa tenga que citar).
- Desarrollar **innovación científica genuina en Estadística y Machine Learning** (mapa de peligrosidad/riesgo de naufragios corrigiendo sesgo + detección de nuevos pecios en batimetría abierta con GPUs) con potencial real de **paper(s)** y colaboración con arqueólogos marinos.
- Exponer el resultado en una **web chula de nivel museo que NO parezca hecha con IA**.

---

## 2. Por qué Naufragios Sobresalió en la Segunda Ronda Competitiva

En la auditoría adversarial de Ronda 2 (revisando *Show HN*, Cloudflare Pages y lanzamientos 2023–2026):
- Metros (`metroteca.com` + `citylines.co` + `metrolinemap.com`), Fronteras (`Chronas`, `Omniatlas`, `Timelory`, `Historiqly`), Volcanes (`Smithsonian E3` + `volcanodiscovery.com` + solape con FireScope) y el truco simple de Faros (`mapped.earth/lighthouses` >200 pts en HN, `lighthouses.app`) ya tenían competidores modernos visibles.
- **Naufragios resultó ser el único gran tema masivo y universal donde NO existe todavía un atlas mundial moderno, gratuito y riguroso** que jubile el paywall y la interfaz de 2005 de `wrecksite.eu`.
- Al mismo tiempo, ofrece la **triple sinergia más fuerte con el perfil de Alejandro** (NLP/Entity Resolution + Procesos Puntuales Espaciales + Computer Vision SSL en batimetría multihaz) y con sus recursos de cómputo (**Modal** en `us-east-1` pegado al bucket AWS de NOAA + **clúster GPU de UCL CS** + proximidad al **UCL Institute of Archaeology** y a la **Univ. of Southampton**).

---

## 3. Realidad Estructural de los Datos: la «Pirámide de Naufragios»

Un error típico al diseñar un mapa de naufragios es volcar 100.000 puntos crudos sin jerarquía: el usuario pincha 5 puntos seguidos y todos dicen *"Unidentified wreck, depth 42 m"*. La web DEBE diseñarse conscientemente alrededor de la pirámide real de los datos:

1. **Nivel 1 — Pecios Museo (~1.000–2.500):** historia documentada rica, fecha exacta, bandera, eslora, víctimas, ruta origen–destino, causa verificada, y en ~150–2.000+ casos viñeta de relieve multihaz real (0,5–4 m) o modelo fotogramétrico abierto.
2. **Nivel 2 — Pecios Documentados (~25.000–50.000):** nombre, año, profundidad, tipo de buque, bandera y metadatos extraídos de las narrativas UKHO `circumstan` y NOAA `history` (astillero, propulsión, pasaje origen→destino, causa estandarizada).
3. **Nivel 3 — Masa Oceánica / Capa de Densidad (~60.000–70.000):** coordenada + profundidad + estado hidrográfico (*peligroso / no peligroso / desguazado / sin identificar*). Se muestran como **capa de densidad/cementerios marinos** y alimentan los modelos espaciales, sin ensuciar la exploración narrativa por defecto.

---

## 4. Principios de Diseño Web Museo (Anti-*AI Slop*)

**Prohibido:** fondos negros genéricos con neón cian/morado, tarjetas *glassmorphism* de plantilla, badges «Powered by AI», chats flotantes o gráficos decorativos vacíos.

**Dirección editorial inspirada en Carta Náutica del Almirantazgo + *The Pudding* + *NYT Graphics*:**
- **Estética sobria y atemporal:** paleta batimétrica clásica (azul abisal profundo, marfil/papel hidrográfico en modo editorial, curvas isobáticas finas, serif editorial para historia + monospace tabular para coordenadas, calados, tonelajes y fechas).
- **Cómo el ML enriquece la web de forma silenciosa y sustantiva:**
  1. **Atlas Mundial Abierto sin Paywall (>110.000 pecios deduplicados):** cada ficha muestra procedencia transparente (fuentes fusionadas, probabilidad de emparejamiento, precisión posicional, sensor de detección y botón de cita BibTeX/DOI).
  2. **«Rutas de los Barcos que Nunca Llegaron» (derivado del NLP sobre `circumstan`):** arcos interactivos **Puerto de Origen → Punto de Hundimiento → Puerto de Destino**, filtrables por época, propulsión (vela/vapor/motor), astillero y causa.
  3. **Columna Abisal 1:1 (0 m a 6.895 m) + Comparador de Esloras:** inmersión vertical continua desde aguas someras hasta el *USS Samuel B. Roberts* (6.895 m) con zonas de luz (fótica, crepuscular, batial, abisal, hadal), presión hidrostática en atmósferas, límites de buceo/ROV y siluetas 1:1 (corbita romana vs. galeón español vs. *Titanic* vs. *Bismarck* vs. *Yamato*).
  4. **Capa «El Océano Invisible» (derivado del Proceso Puntual LGCP):** conmutador sobrio entre *«Pecios Descubiertos»* y *«Pecios Esperados tras Corregir el Sesgo de Sondeo (GEBCO_2026 TID)»* con hexágonos agregados e intervalos de incertidumbre (sin revelar jamás puntos sensibles).
  5. **Galería de Relieve Multihaz Real (0,5–4 m):** para los ~2.000+ pecios públicos ya cartografiados dentro de UKHO/INFOMAR/BlueTopo, viñetas reales de relieve sombreado + perfil transversal métrico de altura sobre el fondo y fosa de socavación (*scour*), explicando honestamente la diferencia entre sonar real (0,5–4 m) y batimetría macro global GEBCO (~450 m).
  6. **Arquitectura 100 % estática en producción:** PMTiles + Parquet / DuckDB-WASM + COGs estáticos en Cloudflare R2/Pages (carga instantánea, 0 GPUs en producción, coste casi nulo ante picos virales).
