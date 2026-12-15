# Auditoría Externa Reproducible con Referencias Históricas Independientes (`HISTORICAL_CHECK`)

**Fecha de ejecución:** 2026-12-15 UTC
**Ámbito:** Evaluación externa reproducible y estrictamente agregada (cero ubicaciones/coordenadas exportadas) del extractor basado en reglas [`pipeline.extract.extract()`](../../pipeline/extract.py) —**enmascarando TODOS los campos estructurados salvo `narrative`, sin `regional_fields()` ni LLM (`reader=None`)**— frente a dos referencias documentales humanas independientes bajo licencias abiertas permisivas:
1. **Auckland War Memorial Museum / John A. Ross (Zenodo `3496241`, `CC BY 4.0`)** sobre narrativas **UKHO** (`linked.parquet` y `observations.parquet`) y diagnóstico de solape con **NOAA AWOIS/ENC**.
2. **NOAA ONMS & OR&R — *RULET* (marzo 2013, `Dominio Público`, 17 U.S.C. § 105)** con control estricto de procedencia sobre narrativas **NOAA AWOIS** y evaluación del indicador de pecios potencialmente contaminantes (**`ppw_risk_proxy`**) en **AWOIS**, **UKHO** y entidades enlazadas (`linked.parquet`).

---

## 1. Separación Metodológica Obligatoria: Referencias Documentales vs. Anotaciones de Texto

Esta auditoría **NO es oro manual propio ni una anotación de menciones textuales (*span annotation*)** de `circumstances_of_loss` (UKHO) o `HISTORY` (NOAA AWOIS), y **no sustituye** el protocolo de revisión humana ciega de [`REVIEW_PROTOCOL.md`](REVIEW_PROTOCOL.md):

1. **Qué mide una referencia documental externa:** Auckland (`3496241`) y NOAA RULET (`2013`) registran hechos históricos sobre el **buque o siniestro** procedentes de archivos independientes, no lo que está literalmente escrito dentro de la narrativa hidrográfica UKHO/AWOIS.
2. **Por qué la recuperación documental (`acuerdo / N_ref`) NO es *recall* de extracción textual:** si Auckland registra `Year Built = 1924` pero la narrativa UKHO solo dice `"MINED."`, la abstención del extractor (`None`) es **correcta respecto del texto**; tratar la tabla documental como oro textual infravalora sistemáticamente el *recall* del extractor. Por eso, en todos los campos léxicamente verificables (`year_built`, `origin_port`, `build_city`, `attacking_vessel`, `lives_lost`), se desglosa **siempre** el subconjunto **`in_text`** (el valor de referencia aparece literalmente en la narrativa) frente a **`not_in_text`** (ausente del texto hidrográfico).
3. **Por qué los desacuerdos condicionados (`acuerdo / N_pred`) mezclan errores del extractor y divergencia archivística:** cuando UKHO escribe literalmente `"BUILT IN 1909"` y Auckland registra `1939`, o UKHO atribuye el torpedo a `U-30` y Auckland a `U-130`, la discrepancia es **divergencia histórica entre fuentes primarias**, no alucinación del extractor. Se audita explícitamente en qué fracción de desacuerdos el valor extraído está literalmente presente en la cláusula fuente.
4. **Cero fugas y enmascaramiento estricto:** el cruce se realiza únicamente por clave unívoca de nombre y fecha (o `AWOIS Database No.` oficial / distrito USCG para RULET), **sin leer jamás ningún campo evaluado**; al invocar `extract()`, todos los argumentos estructurados (`year_sunk`, `ship_type`, `cargo`, `tonnage`, `tonnage_type`) se fijan a `None` y `reader=None` (excepto el modo no enmascarado declarado por separado en la evaluación de `ppw_risk_proxy`).

---

## 2. Veredicto Ejecutivo (Cifras Agregadas Clave)

1. **UKHO × Auckland Zenodo `3496241` (`n = 683` narrativas UKHO admitidas, cruce exacto 1-a-1 `(nombre_canónico, fecha_exacta)`, fuera de `development_hashes.txt` y limpias de procedencia):**
   - **Alta fiabilidad condicionada en campos estructurales discretos** cuando el extractor responde: **`cause_primary` `95,4 %`** (`503/527`, `96,0 %` admitiendo `cause_secondary`), **`attacking_vessel` `94,8 %`** (`199/210`; `95,7 %` = `199/208` en U-boats; **`100,0 %` [`199/199`] cuando el valor está en el texto**), **`year_built` `91,2 %`** (`352/386`; **`100,0 %` [`352/352`] y `99,4 %` [`352/354`] de recuperación cuando el año aparece en el texto**, con el `100 %` [`34/34`] de los desacuerdos presentes literalmente en la cláusula `BUILT` de UKHO).
   - **Rendimiento intermedio con fallos de regla concretos y medibles:** **`origin_port` `81,5 %`** (`278/341` en viajes de puerto de salida único; **`94,9 %` [`278/293`] en texto**, revelando `9` casos donde `ROUTE` traga `"AND <puerto>"`), **`lives_lost` `71,8 %`** (`112/156`; **`98,2 %` [`112/114`] en texto**, revelando que `DEATH` ignora `"Master and N crew"` y cláusulas compuestas: solo `55,9 %` [`19/34`] en registros con `Master`), y **`build_city` `66,0 %`** (`68/103`; **`86,1 %` [`68/79`] en texto**, con `4` fugas léxicas de `YARD` hacia frases no geográficas como `"WITH TRIPLE EXPANSION ENGINES"` o flotas).
   - **Baja coincidencia exacta en entidades nominales largas:** **`shipyard` `11,2 %`** (`28/249`) y **`owner` `6,2 %`** (`20/320`) por variación ortográfica/abreviaturas (`49,0 %` y `45,3 %` al normalizar sufijos legales), **más un fallo estructural verificado en `extract.YARD`:** **`74/221` (`33,5 %`)** de los desacuerdos estrictos en `shipyard` se deben a **truncamiento por coma** en nombres de astillero (`WORKMAN, CLARK & CO` → `WORKMAN`).
   - **Estabilidad de sensibilidad:** las tasas condicionadas apenas cambian (`≤ 3 pp`) al excluir estilos `At HH.MM hours on ...`, altas tardías `AL`/`DB` 2009–2010 e identidades calificadas UKHO (`ultra_clean`, `n = 565`), al deduplicar textos repetidos (`n = 671`), al incluir UKHO retirados (`observations.parquet`, `n = 782`) o al permitir `±1` día (`n = 768`).
2. **NOAA AWOIS × NOAA RULET 2013 limpio (`n = 16` narrativas AWOIS con enlace limpio de procedencia: `7` por `AWOIS Database No.` oficial + `9` unívocos en distrito USCG, fuera de `development_hashes.txt`):**
   - **Abstención del `100 %` (`0` predicciones en los 9 campos evaluados)** bajo `extract()` enmascarado. Causa dual: la prosa `HISTORY` de AWOIS consiste mayoritariamente en notas hidrográficas de sondeo (`14/15` años de construcción y `10/11` puertos de salida no figuran en el texto), **pero además** `extract.py` omite sintaxis propia de AWOIS presente en las narrativas (`7/16` citan tonelaje `GT`, `2/16` citan `TANKER`, `2/16` citan `OIL`/`FUEL`, `2/16` citan `S/S`/`M/V` y `1/16` cita `EXPLODING, BURNING`).
3. **Evaluación de `ppw_risk_proxy` frente a NOAA RULET 2013 (procedencia controlada) + contraste estructural UKHO:**
   - **Cribado de procedencia de los `89` PDFs individuales oficiales de NOAA RULET:** **`51` PDFs excluidos sin almacenar ni extraer datos** por citar fuentes secundarias prohibidas o *copyleft* (`46` `uboat.net`, `3` `uboat.net+wrecksite.eu`, `1` `uboat.net+wikipedia`, `1` `wrecksite.eu`); **`38` PDFs limpios retenidos** (`36` buques únicos de 2013 + `2` adendas 2014 deduplicadas, `0` menciones prohibidas). El informe maestro `noaa_rulet_2013_potentiallypollutingwrecks.pdf` tiene **`0` menciones prohibidas** (`87` prioritarios en Tabla 3-7 + `486` descartados en Apéndice A).
   - **Colapso de sensibilidad en aguas de EE. UU. (AWOIS):** sobre prioritarios RULET enlazados 1-a-1 en AWOIS, `ppw_risk_proxy` marca **`0/16` (`0,0 %`)** en el estrato limpio de `36` fichas y **`1/46` (`2,2 %`)** en la Tabla 3-7 completa (`0/16` limpios + `1/30` sensibilidad de fichas excluidas), **tanto en modo enmascarado como no enmascarado y a nivel de clúster `wreck_id`**, porque AWOIS tiene `0/6.191` valores estructurados en `ship_type`, `cargo`, `tonnage` y `tonnage_type`. Sobre `182` descartados del Apéndice A en AWOIS, marca `2/182` (`1,1 %`, ambos en descartados físicos/remediados post-hundimiento; `0/43` en carbón y `0/48` en vela/madera/pequeños).
   - **Contraste estructural secundario en UKHO (Auckland `n = 683`, *no* evaluación ambiental):** en modo enmascarado solo narrativa, `ppw_risk_proxy` marca **`0/59` (`0,0 %`)** petroleros (`4/683` totales). En modo no enmascarado (usando columnas estructuradas UKHO), marca **`59/59` (`100,0 %`)** petroleros (`56` `oil_cargo_or_tanker` + `3` `powered_gross_400_plus`), **pero también marca `37/41` (`90,2 %`) carboneros (`Coal Boat`)** como `powered_gross_400_plus` al no distinguir calderas de carbón frente a fuelóleo.

---

## 3. Auditoría de Procedencia, No Pérdidas, Ambigüedad/Triples y Fugas (`Auckland Zenodo 3496241`)

### 3.1. Higiene de procedencia y no pérdidas en el registro Auckland (`3.205` filas × `53` columnas originales)

| Control de higiene / campo | Filas | % sobre 3.205 | Tratamiento en la evaluación |
|---|---:|---:|---|
| Mención explícita a `uboat` / `uboat.net` (`22`) / `uboatwaffe` (`6`) / `Image` `uboatnet` (`2`) | `27` | `0,84 %` | **Excluidas** (en primario y todas las sensibilidades) |
| Mención explícita a `Wikipedia` / `Wikimedia` | `1` | `0,03 %` | **Excluida** (evita contaminación *copyleft* CC BY-SA) |
| Mención a `wrecksite`, `GMWD`, `UKHO`, `AWOIS` | `0` | `0,00 %` | Verificado `0` en las 53 columnas |
| Unión de exclusiones explícitas de procedencia (`prov_explicit`) | `28` | `0,87 %` | Restan `3.177` filas sin citas prohibidas explícitas |
| Firma estilística `At HH.MM hours on DD Mon, YYYY` sin mención explícita | `67` | `2,09 %` | Auditada aparte; **excluida** en sensibilidad `ultra_clean` |
| Altas tardías 2009–2010 (`Data Entered by` `AL`/`DB` o `yr_entered ≥ 2009`) | `170` | `5,30 %` | Auditada aparte; **excluida** en sensibilidad `ultra_clean` |
| `Destroyed = 'Yes'` (pérdidas confirmadas) | `2.708` | `84,49 %` | **Requisito obligatorio** para el cruce primario |
| `Destroyed = 'No'` (buques dañados, **no pérdidas**) | `277` | `8,64 %` | **Excluidas** (`7` contienen `Date Destroyed` pese a `No`) |
| `Destroyed` vacío (`MISSING`) | `220` | `6,86 %` | **Excluidas** (`48` contienen `Date Destroyed`) |
| Fechas `Date Destroyed` con día exacto válido (`datetime` `2.710`, `dmy` `24`, `approx_text` `2`) | `2.736` | `85,37 %` | Exactas; `8` fechas no exactas (`4` solo año, `2` mes-año, `2` inválidas/errata: `29 Feb 1942`, `12 Debember 1942`) excluidas de clave exacta |
| Duplicados internos en Auckland por `(cname, exact_date)` / `(cname, loss_year)` | `6` / `10` | `0,19 %` / `0,31 %` | **Excluidos** (ej. duplicado `ANGELUS`; homónimos mismo año `DEVONIA` 1940 y `EMERALD` 1944) |

### 3.2. Embudo de cruce unívoco `(nombre_canónico, fecha_exacta)`, triples y fugas

El cruce por año `(cname, loss_year)` en `UKHO_admitted` genera `918` pares (`895` barcos Auckland, `917` `rid` UKHO) e introduce **`18` discrepancias de fecha `> 31` días** que mezclan homónimos reales distintos (p. ej. mercante `MARCONI` vs. `HMS MARCONI`, `ALERT` vs. `HMS ALERT ?`, `KAI`, y colisión 2-a-1 de dos buques `EMERALD` de 1944 sobre `UKHO:20403`), además de `98` desfases de exactamente `1` día (cruces de medianoche/huso horario, evaluados por separado en la sensibilidad `±1d`). Por ello la clave primaria exige **fecha exacta `YYYY-MM-DD` y unicidad estricta 1-a-1 en ambos lados**:

| Paso del embudo | `UKHO_admitted` (`linked.parquet`) | `UKHO_all` (`observations.parquet`) | Nota metodológica |
|---|---:|---:|---|
| Registros totales en catálogo UKHO | `46.793` | `103.244` | Lectura de solo lectura |
| Con `cname` válido y `loss_date` exacta (`YYYYMMDD`) | `13.168` | `20.097` | Sin usar ningún campo evaluado |
| Con narrativa no vacía (`text_withheld` / menciones prohibidas en todo UKHO) | `13.447` (`62` / `32`) | `20.965` (`73` / `36`) | `normalize.py` retuvo `wrecksite`/`gmwd`, no `uboat.net` |
| Pool Auckland elegible (`Destroyed='Yes'`, limpio, `cname` + `exact_date`) | `2.653` | `2.653` | `4` filas con `(cname, exact_date)` duplicado interno excluidas |
| Coincidencias de no-pérdidas (`Destroyed ≠ 'Yes'`) excluidas | `4` | `6` | Buques sin pérdida confirmada descartados antes del cruce |
| Pares brutos exactos `(cname, exact_date)` (`buques Auckland` / `rids UKHO`) | `756` (`739` / `756`) | `938` (`878` / `938`) | Antes de descartar multiplicidad |
| Multiplicidad por buque Auckland: `k=1` / `k=2` (dobles) / `k=3` (triples) / `k=4` (cuádruples) | `723` / `15` / `1` / `0` | `822` / `53` / `2` / `1` | Multiples: proa/popa (`9` / `22` filas), `POSSIBLY`/`PROBABLY` (`14` / `56`), `withdrawn` (`0` / `48`). **Todos `k > 1` excluidos** |
| **Pares estrictos 1-a-1 por `(cname, exact_date)`** | **`723`** | **`822`** | `0` `rid` UKHO con `>1` barco Auckland |
| Excluidos por narrativa UKHO ausente | `-19` | `-20` | Restan `704` / `802` |
| **Excluidos por fuga con `pipeline/tests/development_hashes.txt` (600 textos dev)** | **`-18`** | **`-16`** | Control estricto de fuga (*held-out* limpio) |
| **Excluidos por mención prohibida (`uboat.net`/etc.) dentro de la narrativa UKHO** | **`-3`** | **`-4`** | Higiene bilateral de procedencia |
| **Cohorte evaluada final (`N`)** | **`683`** | **`782`** | `0` fechas aproximadas (`approx_date = 0`) |
| Narrativas únicas por hash (`filas con narrativa compartida`) | `671` (`18`) | `755` (`35`) | Textos telegráficos breves repetidos (p. ej. `"MINED."`) |
| Solape con paquete ciego congelado `validation/narratives.jsonl` | `16` | `14` | Paquete no anotado ni usado en entrenamiento (sin fuga) |
| UKHO con calificador de identidad (`POSSIBLY`/`PROBABLY`/`PART OF`/`?`) | `107` | `95` | Excluidos en la sensibilidad `ultra_clean` (`n = 565`) |
| Filas Auckland con estilo `At HH.MM` / cohorte `AL`/`DB` 2009–2010 en cohorte final | `4` / `11` | `6` / `13` | Excluidas en la sensibilidad `ultra_clean` (`n = 565`) |

**Diagnóstico de solape Auckland × NOAA (`observations.parquet` / `linked.parquet`):** `AWOIS` tiene **`0`** fechas exactas `loss_date`, solo `197/6.191` registros admitidos (`198/6.329` totales) poseen `year_sunk` y apenas **`15`** caen en `1939–1945`, produciendo **`1` única coincidencia** con Auckland (`ENC` tiene `0` fechas y `0` coincidencias). Auckland no permite evaluar NOAA de forma informativa; la evaluación sobre NOAA AWOIS se realiza mediante NOAA RULET 2013 (Sección 5).

---

## 4. Evaluación Enmascarada (`extract()` Solo Narrativa) sobre UKHO × Auckland (`n = 683`)

Todos los resultados de esta sección ejecutan `pipeline.extract.extract(SimpleNamespace(narrative=..., year_sunk=None, ship_type=None, cargo=None, tonnage=None, tonnage_type=None), reader=None)` sin `regional_fields()` ni LLM.

### 4.1. Tabla principal de soporte, abstenciones, acuerdos condicionados y separación `in_text` vs. `not_in_text`

| Campo (`pipeline.extract`) | Columna Auckland (regla de denominador) | `N_ref` | `N_pred \| ref` | `Abst.` (`%`) | `Acuerdo` | `Error` | **Acuerdo cond. (`acuerdo / pred`)** | Recup. doc. (`acuerdo / ref`) | `Pred` sin ref. | **En texto (`in_text`):** `N_ref` · `acuerdo / pred` · `recup.` | **Fuera de texto (`not_in_text`):** `N_ref` · `pred` · `abst.` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| **`year_built`** | `Year Built` (entero 1800–1946) | `611` | `386` | `225` (`36,8 %`) | `352` | `34` | **`91,2 %`** (`352/386`) | `57,6 %` | `29` | `354` · **`100,0 %`** (`352/352`) · **`99,4 %`** (`352/354`) | `257` · `34` · `223` |
| **`cause_primary`** | `Destroyed damaged by` (causa única inequívoca) | `587` | `527` | `60` (`10,2 %`) | `503` | `24` | **`95,4 %`** (`503/527`) | `85,7 %` | `73` | — *(mapa taxonómico, no literal)* | — |
| **`origin_port`** | `Departure ports 1` (puerto único, ataque único) | `460` | `341` | `119` (`25,9 %`) | `278` | `63` | **`81,5 %`** (`278/341`) | `60,4 %` | `139` | `306` · **`94,9 %`** (`278/293`) · **`90,8 %`** (`278/306`) | `154` · `48` · `106` |
| **`build_city`** | `Place Built` (ciudad sin país/condado) | `538` | `103` | `435` (`80,9 %`) | `68` | `35` | **`66,0 %`** (`68/103`) | `12,6 %` | `35` | `121` · **`86,1 %`** (`68/79`) · **`56,2 %`** (`68/121`) | `417` · `24` · `393` |
| **`attacking_vessel`** | `Attacker name` (atacante único, `U\d+` can.) | `385` | `210` | `175` (`45,5 %`) | `199` | `11` | **`94,8 %`** (`199/210`) | `51,7 %` | `11` | `252` · **`100,0 %`** (`199/199`) · **`79,0 %`** (`199/252`) | `133` · `11` · `122` |
| **`lives_lost`** | `Killed` + `Survivors='all'` (parseo estricto) | `532` | `156` | `376` (`70,7 %`) | `112` | `44` | **`71,8 %`** (`112/156`) | `21,1 %` | `42` | `156` · **`98,2 %`** (`112/114`) · **`71,8 %`** (`112/156`) | `376` · `42` · `334` |
| **`shipyard`** | `Builders Yard` (normalización estricta) | `578` | `249` | `329` (`56,9 %`) | `28` | `221` | **`11,2 %`** (`28/249`) | `4,8 %` | `38` | — *(razón social variable; ver relajada)* | — |
| **`owner`** | `Owner date of loss` (normalización estricta) | `608` | `320` | `288` (`47,4 %`) | `20` | `300` | **`6,2 %`** (`20/320`) | `3,3 %` | `24` | — *(razón social variable; ver relajada)* | — |

### 4.2. Anatomía de errores, denominadores excluidos y cautelas por campo

- **`year_built` (`N_ref = 611`):** los **`34/34` (`100 %`)** desacuerdos aparecen **literalmente en la cláusula `BUILT ...` de UKHO** (`14` difieren en exactamente `±1` año por botadura frente a entrega; `20` difieren en `>1` año por discrepancia archivística UKHO vs. Auckland). Cuando el año de Auckland figura en el texto UKHO (`n = 354`), `extract()` acierta `352/352` (`100,0 %`) y solo se abstiene en `2` (`99,4 %` de recuperación).
- **`cause_primary` (`N_ref = 587`; `96` filas excluidas del denominador estricto):** exclusiones exactas: `67` etiquetas solo de plataforma (`E Boat` `27`, `Submarine` `23`, `German Warship` `12`, `German Raider` `3`, `Japanese Warship` `1`, `Midget Submarine` `1`), `17` multicausa / `Air launched torpedo`, `8` `Accident` genérico, `2` `Unknown` y `2` vacías. Por clase: `mine` `98,2 %` (`110/112`, recup. `85,9 %`), `torpedo` `96,0 %` (`288/300`, recup. `90,0 %`), `air_attack` `92,6 %` (`88/95`, recup. `77,9 %`), `collision` `100,0 %` (`11/11`), `gunfire` `71,4 %` (`5/7`), `fire` `100,0 %` (`1/1`), `explosion` `0/1`, `scuttled` `0/0` (`N_ref=1`). El principal desacuerdo es `torpedo → gunfire` (`9` casos), frecuentemente narrativas `"SHELLED AND TORPEDOED"` donde `extract()` ordena empates por posición en el texto (`3/24` errores se cubren con `cause_secondary`, subiendo el acuerdo a `96,0 %` = `506/527`). En las plataformas excluidas, `E Boat` predice mayoritariamente `torpedo` (`24/27`) y `Submarine` predice `torpedo` (`15/23`) o `gunfire` (`6/23`).
- **`attacking_vessel` (`N_ref = 385`; `15` multi-atacante con `|` excluidos):** en el subconjunto **`uboat_only` (`N_ref = 322`)**, el acuerdo condicionado es **`95,7 %`** (`199/208`), la recuperación documental `61,8 %` (`199/322`) y en texto **`100,0 %`** (`199/199`, recuperación `85,0 %` = `199/234`). Los **`11/11`** desacuerdos contienen el submarino extraído literalmente en UKHO (discrepancia archivística de identificación de U-boot). Los `63` atacantes no U-boot (corsarios de superficie, acorazados, E-boats) apenas son recuperables porque `extract.ATTACK` solo reconoce prefijos `U/UB/UC/HMS/USS`.
- **`origin_port` (`N_ref = 460` de salida única; excluidos `145` viajes multi-escala y `27` multi-ataque):** en los `63` desacuerdos sobre salida única se identifican **`9` errores reales del patrón `ROUTE`** que absorbe escalas conjuntas (`"LIVERPOOL AND DURBAN"`), `2` calificadores geográficos sin coma (`"CHATHAM NB"`), `2` inversiones origen/destino y diferencias de grafía/puerto de convoy (`CLYDE` vs. `GLASGOW`, `SEVEILL` vs. `SEVILLE`). En los `145` viajes multi-escala auditados aparte (`107` predichos), el valor extraído coincide en `48,6 %` (`52/107`) con algún puerto de `Departure ports ALL` (`37,4 %` `DP1`, `9,3 %` último puerto `DP_last`), confirmando que `Departure ports 1..5` codifica escalas sucesivas previas al hundimiento, no destino.
- **`lives_lost` (`N_ref = 532`; `151` excluidos: `49` vacíos, `41` `'all'` sin suma segura, `29` cláusulas no estándar, `27` multi-ataque, `5` rangos/ambiguos):** por subtipo de referencia: `zero_all_survived` **`91,7 %`** (`11/12`; `11/11` en texto, `148` abstenciones donde UKHO no dice `"ALL SAVED"`), `exact_int` `75,0 %` (`12/16`; `12/12` en texto), `sum_numeric` `74,5 %` (`70/94`; `70/71` en texto), **`sum_with_master` `55,9 %`** (`19/34`; `14` casos totales difieren en `±1`). Este último expone una limitación real de `extract.DEATH`: captura una sola cifra (`"31 CREW LOST"` → `31`) sin sumar `"MASTER AND ..."` ni desgloses `"crew + passengers"`.
- **`build_city` (`N_ref = 538`):** alta abstención (`80,9 %`) porque la mayoría de las narrativas UKHO omiten la ciudad tras el astillero; en texto (`n = 121`) el acuerdo condicionado es `86,1 %` (`68/79`) y la recuperación `56,2 %` (`68/121`). Se detectan **`4` fugas léxicas no geográficas** causadas por `YARD` al emparejar `OF`/`WITH` con frases de flota o maquinaria, además de variantes locales/idiomáticas (`Copenhagen`/`Kobenhavn`, `Jarrow`/`Newcastle`).
- **`shipyard` (`N_ref = 578`) y `owner` (`N_ref = 608`):** la comparación exacta es severa (`11,2 %` y `6,2 %`) por abreviaturas y sufijos legales (`LTD`, `CO`, `S.B.`, `THE`). Bajo normalización pre-registrada sin sufijos legales, el acuerdo condicionado sube a **`49,0 %`** (`122/249`) en `shipyard` y **`45,3 %`** (`145/320`) en `owner` (`+7` desacuerdos de `owner` coinciden con `Management Company` en Auckland). Más importante aún, la auditoría descubre un **fallo sistemático del extractor**: **`74/221` (`33,5 %`)** de los desacuerdos estrictos de `shipyard` corresponden a **truncamiento por coma** en `extract.YARD` (`WORKMAN, CLARK & CO` → `WORKMAN`).
- **Campos de `pipeline.extract.FIELDS` NO evaluables en Auckland (7 de 15):** `destination_port` (`469` predichos en `n = 683`), `propulsion_type` (`332`), `engine_hp` (`283`), `engine_hp_unit` (`283`), `cargo_category` (`83`), `cause_secondary` (`53`) y `ppw_risk_proxy` (`4` enmascarados; evaluado en NOAA RULET 2013 y en el diagnóstico estructural de la Sección 5.3).

### 4.3. Sensibilidad entre cohortes (`auckland_sensitivity_metrics.csv`)

| Cohorte (`N`) | `year_built` cond. (rec.) | `cause_primary` cond. (rec.) | `origin_port` cond. (rec.) | `build_city` cond. (rec.) | `attacking_vessel` cond. (rec.) | `lives_lost` cond. (rec.) | `shipyard` estricto | `owner` estricto |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`primary_strict` (`683`)** | **`91,2 %`** (`57,6 %`) | **`95,4 %`** (`85,7 %`) | **`81,5 %`** (`60,4 %`) | **`66,0 %`** (`12,6 %`) | **`94,8 %`** (`51,7 %`) | **`71,8 %`** (`21,1 %`) | `11,2 %` | `6,2 %` |
| `ultra_clean` sin estilo/`AL-DB`/`id_qual` (`565`) | `90,8 %` (`57,4 %`) | `95,7 %` (`86,8 %`) | `80,5 %` (`57,2 %`) | `63,0 %` (`11,1 %`) | `95,2 %` (`51,7 %`) | `68,8 %` (`19,9 %`) | `11,7 %` | `6,4 %` |
| `unique_narrative_hash` (`671`) | `91,2 %` (`58,6 %`) | `95,3 %` (`85,4 %`) | `81,5 %` (`61,1 %`) | `66,0 %` (`12,9 %`) | `94,6 %` (`51,2 %`) | `71,8 %` (`21,5 %`) | `11,2 %` | `6,2 %` |
| `ukho_all_observations` (`782`) | `91,8 %` (`57,5 %`) | `94,2 %` (`84,8 %`) | `81,0 %` (`58,3 %`) | `64,7 %` (`12,6 %`) | `94,6 %` (`49,9 %`) | `70,5 %` (`20,5 %`) | `11,9 %` | `5,9 %` |
| `ukho_admitted_date_pm1d` (`768`) | `90,8 %` (`58,0 %`) | `94,8 %` (`85,6 %`) | `81,4 %` (`60,0 %`) | `66,1 %` (`12,6 %`) | `93,4 %` (`52,0 %`) | `70,8 %` (`20,1 %`) | `11,2 %` | `7,0 %` |

---

## 5. Evaluación Externa sobre NOAA AWOIS y PPW con NOAA RULET 2013 (Procedencia Controlada)

### 5.1. Control estricto de procedencia sobre NOAA RULET 2013

- **Informe maestro (`noaa_rulet_2013_potentiallypollutingwrecks.pdf`, Dominio Público):** verificado con **`0` menciones** a `uboat`, `wrecksite`, `gmwd`, `wikipedia` o `wikimedia`. Contiene `87/87` pecios prioritarios (Tabla 3-7 y tablas por distrito USCG) y `486/486` pecios descartados del cribado inicial (Apéndice A), clasificados en 4 grupos excluyentes: `post_sinking_physical_or_remediated` (`239`), `structural_non_ppw_other` (`100`), `admin_out_of_scope_or_unlocated` (`80`) y `structural_coal_powered` (`67`).
- **Cribado de los `89` paquetes PDF oficiales individuales en `noaa_rulet_wrecks_index.html`:** descargados en memoria desde el repositorio oficial de NOAA (`nmssanctuaries.blob.core.windows.net`) y filtrados **antes de persistir en disco**:
  - **`51` PDFs excluidos** (jamás escritos en disco ni parseados para evaluación; solo recibo de cribado en `data/raw/gold_search/rulet_provenance_screening.json`): `46` citan `uboat.net`, `3` `uboat.net + wrecksite.eu`, `1` `uboat.net + wikipedia` y `1` `wrecksite.eu`.
  - **`38` PDFs limpios retenidos** en `data/raw/gold_search/rulet_pdfs/` con recibos SHA-256 individuales (`0` menciones prohibidas): corresponden a **`36` buques únicos de marzo 2013** más `2` adendas de 2014 deduplicadas (`fernstream2014.pdf`, `usns_san_miguel.pdf`). `8` fichas limpias citan explícitamente `AWOIS Database No.` (resolviendo truncamientos como `DREXEL VICTOR` → `AWOIS:50091` y desambiguando pares proa/popa como `Bunker Hill` → `AWOIS:50436`). *Cautela de referencias:* aunque los 38 PDFs limpios no citan ningún sitio prohibido ni Wikipedia, además de fuentes federales (`uscg.mil` `9`, `noaa.gov` `3`) algunos citan prensa histórica o portales locales de buceo/Grandes Lagos (`boatnerd.com` `3`, `njscuba.net` `3`, `wreckhunter.net` `2`), auditados en `summary.json`.

### 5.2. Extracción enmascarada (solo narrativa) sobre NOAA AWOIS frente a los `36` RULET limpios

- **Enlace sin fugas (`36` buques limpios):** `7` enlazados por `AWOIS Database No.` oficial + `9` por `(cname, distrito USCG)` 1-a-1 = **`16` narrativas AWOIS evaluadas** (`1` excluida por fuga con `development_hashes.txt`, `1` excluida por ambigüedad múltiple en distrito, `18` no presentes en AWOIS dentro del distrito, `0` narrativas prohibidas).
- **Resultado en los `9` campos comunes (`rulet_awois_field_metrics.csv`):** **`0` predicciones (`100 %` abstención; `0,0 %` recuperación documental)** en `year_built` (`N_ref=15`, `in_text=1`), `cause_primary` (`15`, `1` excluido multicausa), `propulsion_type` (`15`, `in_text_cue=4`), `origin_port` (`11`, `in_text=1`), `destination_port` (`11`, `in_text=0`), `build_city` (`10`, `in_text=1`), `shipyard` (`14`), `owner` (`16`) y `ppw_risk_proxy` (`16`).
- **Diagnóstico de señales en texto AWOIS (`n = 16`):** además de que las fichas AWOIS son en gran medida registros hidrográficos (`2/16` tienen `≤ 60` caracteres tipo `"SURVEY REQUIREMENTS INFORMATION"` y casi todas omiten constructor/puertos), **hay señales reales presentes en el texto que `extract()` no captura**: `7/16` indican tonelaje bruto (`6653 GT`, `3286 GT`, `7607 GT`), `2/16` mencionan `TANKER`, `2/16` mencionan `OIL`/`FUEL` (`"OIL SLICK"`), `2/16` usan prefijos `S/S` o `M/V` y `1/16` describe `"EXPLODING, BURNING"`.

### 5.3. Evaluación de `ppw_risk_proxy` frente a NOAA RULET 2013 y contraste estructural UKHO

El enlace geográfico por distrito USCG (usado únicamente en memoria; cero coordenadas exportadas) bloquea el `100 %` de los falsos homónimos fuera de la ZEE estadounidense (en UKHO pasan de `7` coincidencias nominales espurias a `0/87` prioritarios reales en distrito):

| Catálogo | Grupo de referencia NOAA RULET 2013 | Estrato | `N` enlazados (1-a-1, no-dev) | Enmascarado (solo narrativa) | No enmascarado (`extract(r)`) | Lectura / cautela |
|---|---|---|---:|---:|---:|---|
| **AWOIS** | Prioritarios PPW (fichas limpias `36`) | `clean_packet_36` | `16` | **`0`** (`0,0 %`) | **`0`** (`0,0 %`) | **Colapso total de *recall*:** AWOIS tiene `0/6.191` columnas `ship_type`/`cargo`/`tonnage`/`tonnage_type` |
| **AWOIS** | Prioritarios PPW (Tabla 3-7 completa `87`) | `all_87` (`16` limpios + `30` sensib. excluidos) | `46` | **`1`** (`2,2 %`) | **`1`** (`2,2 %`) | `0/16` limpios + `1/30` (`3,3 %`) en estrato cuyas fichas individuales citan `uboat.net` |
| **AWOIS** | Clúster `wreck_id` (`linked.parquet`) | `clean_36` / `all_87` | `16` / `46` | — | **`0`** (`0,0 %`) / **`1`** (`2,2 %`) | El enlace `Splink` (`1` entidad multiregistro) no rescata ningún PPW adicional |
| **AWOIS** | Apéndice A descartados (`486`, `394` con distrito) | Todos los descartados | `182` | **`2`** (`1,1 %`) | **`2`** (`1,1 %`) | `2/78` (`2,6 %`) en `post_sinking_physical_or_remediated`; `0/43` carbón; `0/48` vela/madera/pequeños; `0/13` admin |
| **UKHO** | Prioritarios PPW (`36` / `87`) | En distrito USCG | `0` / `0` | `0` (—) | `0` (—) | UKHO no cubre estos pecios prioritarios en la ZEE de EE. UU. |
| **UKHO** | Apéndice A descartados (`394` con distrito) | `post_sinking` / `structural_other` | `1` / `1` | `0` / `0` | `1` (`100 %`) / `0` (`0 %`) | Soporte mínimo (`n = 2`), solo ilustrativo |

**Diagnóstico estructural secundario en UKHO (`Auckland n = 683`; *NO* evaluación ambiental de retención de hidrocarburos):** mientras AWOIS tiene `0` valores de `powered_gross_400_plus` en todo el catálogo (`6/6.191` `oil_cargo_or_tanker`), en UKHO admitido `extract()` no enmascarado marca `5.463/46.793` filas. Cruzado frente a la clase documental de buque en Auckland:
- **Modo enmascarado (solo narrativa):** marca **`0/59` (`0,0 %`)** petroleros (`Tanker`), `3/520` `Cargo/Other ≥400 GT` y `1/41` `Coal Boat` (`4/683` totales) — confirmando que `ppw_risk_proxy` depende casi íntegramente de metadatos estructurados, no del texto.
- **Modo no enmascarado (`extract(r, reader=None)`):** marca **`59/59` (`100,0 %`)** petroleros (`56` `oil_cargo_or_tanker` + `3` `powered_gross_400_plus`), `487/520` (`93,7 %`) `Cargo/Other ≥400 GT` y `0/29` pesqueros/remolcadores, **pero también marca `37/41` (`90,2 %`) carboneros (`Coal Boat`)** como `powered_gross_400_plus`, porque la regla `steam + ≥400 GT + ≥1900` no separa buques de carbón frente a buques de fuelóleo (exactamente el criterio por el que NOAA RULET descartó `67` buques de carbón en su Apéndice A).

---

## 6. Reproducibilidad, Acceso a Crudos, Comandos y Recibos SHA-256

### 6.1. Fuentes crudas y verificación de recibos (sin sobrescribir descargas previas)

Los 4 archivos previos de `data/raw/gold_search/` se reutilizaron intactos sin modificación (`SHA256SUMS.txt` original intacto). Solo se añadieron los 38 PDFs oficiales limpios de NOAA en `data/raw/gold_search/rulet_pdfs/` junto con sus `.meta.json`, `SHA256SUMS_RULET_CLEAN.txt` y `rulet_provenance_screening.json`.

| Artefacto de entrada (solo lectura) | Origen oficial / licencia | SHA-256 verificado |
|---|---|---|
| `data/raw/gold_search/zenodo_3496241_Ships_Lost_and_Damaged-WWII.xlsx` | `https://zenodo.org/api/records/3496241/files/Ships_Lost_and_Damaged-WWII.xlsx/content` (`CC BY 4.0`) | `50c798f61211dc7524ee097cfea366c5c8eec4ed68ad3f06abd0e4d8098923f6` |
| `data/raw/gold_search/zenodo_3496241_record.json` | `https://zenodo.org/api/records/3496241` (`CC BY 4.0`) | `f8daaa8a8db620884d0a28d729ba3eea49077a5cd5f82248e1bd6e55024d630f` |
| `data/raw/gold_search/noaa_rulet_2013_potentiallypollutingwrecks.pdf` | `https://sanctuaries.noaa.gov/protect/ppw/pdfs/2013_potentiallypollutingwrecks.pdf` (`Dominio Público`) | `9130a5ca013cf257c7a6611236c88d6368401d9bd6a47b9d3509c6ddf3845188` |
| `data/raw/gold_search/noaa_rulet_wrecks_index.html` | `https://sanctuaries.noaa.gov/protect/ppw/wrecks.html` (`Dominio Público`) | `ace2085bc71288ca8bed0f67e5eb8e230910c6919c31fb478d37ea295da84293` |
| `data/raw/gold_search/SHA256SUMS_RULET_CLEAN.txt` (`38` PDFs limpios) | `https://nmssanctuaries.blob.core.windows.net/sanctuaries-prod/media/archive/protect/ppw/pdfs/*.pdf` (`Dominio Público`) | `eb6d78d564ce60a25c665f6e6d8458254cb915f7cba9fb4c6153539aad362025` |
| `data/raw/gold_search/rulet_provenance_screening.json` | Recibo de cribado de los `89` PDFs oficiales NOAA (`38` limpios / `51` excluidos) | `1d824ca27d71fabdbee717e8dc4fffd126e64d070adc9a9e40ca586d57e5797d` |
| `data/interim/observations.parquet` | Corte interno de solo lectura | `69770e374dd5ccba4190095dd306c4a30f4b9c814bc2a596f8ca42c2fdadc446` |
| `data/interim/linked.parquet` | Corte interno de solo lectura | `4def66daf640a53f0db347357da503971aaca6944d37e860636e4fde87aa2727` |
| `pipeline/tests/development_hashes.txt` | Exclusión de fuga (600 narrativas de desarrollo) | `d41dae2ae10b4645ab956c52c99e229d5245dee9d9b4588d4c601f138b241346` |
| `data/interim/validation/narratives.jsonl` | Paquete ciego congelado (solo control de solape) | `47f3eb19b89c2062391df3545fcb086ece0c56090d64cbb8e531640167dccf39` |

### 6.2. Comandos reproducibles (CPU ≤ 2 hilos, RAM ≤ 1 GiB) y prueba de repetición

```bash
# 1. Verificar integridad de todos los crudos locales (originales + 38 fichas limpias RULET)
(cd data/raw/gold_search && shasum -a 256 -c SHA256SUMS.txt && shasum -a 256 -c SHA256SUMS_RULET_CLEAN.txt)

# 2. Regenerar desde cero (reutiliza descargas existentes sin sobrescribirlas; usar --offline sin red)
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  PYTHONPATH=$PWD/_local/deps:$PWD \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python \
  -m pipeline.historical_check.run_all --offline
```

**Prueba de repetición verificada:** se ejecutó `run_all --offline` dos veces consecutivas (`9,21 s`, `1` hilo, pico de memoria `390 MiB`, RSS máx. `466 MiB`) obteniendo **identidad byte a byte (`BYTE_IDENTICAL_REPEATABILITY_OK`)** en los 7 artefactos de `data/interim/historical_check/`:

| Artefacto generado (`data/interim/historical_check/`) | Bytes | Filas | SHA-256 (idéntico en Ejecución 1 y Ejecución 2) |
|---|---:|---:|---|
| `MANIFEST.json` | `2.714` | — | `4f5c1f27bfbb3f907eaed2d7d5786e53b5066659e45a47ff5fea70c24e5cdee5` |
| `summary.json` | `122.268` | — | `96d3b0d3c25082f9230d643135507cd37d4c1c69eaaff5120265e53c7d9da6a0` |
| `auckland_linkage_funnel.csv` | `824` | `2` | `8daec832b7c70797928946ad0f8e790c658e6afe3fee006537e787e385343ab7` |
| `auckland_field_metrics.csv` | `1.404` | `8` | `ca7cd53c127f55b0a74f838a1b7849e421ec504e3d97b84c65c07e89f7efce76` |
| `auckland_sensitivity_metrics.csv` | `3.174` | `40` | `910fe9d94fd8c632122e1a3dd660618e0a4ee8c1203af84fb19c42db43a51481` |
| `rulet_awois_field_metrics.csv` | `675` | `9` | `6182f77200d6e5e9c27be380e8420478978e3b391fe3527ef74c2ef42fdd5be2` |
| `rulet_ppw_metrics.csv` | `1.165` | `14` | `e7a580c2cd91f63bde6a2b6d3354b1504e802cf952eba205b2408348bcf5eb6d` |

---

## 7. Limitaciones Abiertas (Sin Declarar Oro Manual Propio)

1. **Sesgo temporal y de flota:** Auckland `3496241` cubre casi exclusivamente mercantes británicos/aliados perdidos en **1939–1945**; sus tasas no extrapolan automáticamente a naufragios del s. XIX, WWI, posguerra o registros patrimoniales no anglófonos.
2. **Soporte reducido en NOAA AWOIS limpio:** tras excluir las `51` fichas RULET que citan `uboat.net`/`wrecksite.eu`/`wikipedia`, el cruce estricto con AWOIS aporta `n = 16` buques (`46` si se usa la Tabla 3-7 del informe maestro sin citas prohibidas). Aunque el soporte es pequeño, el patrón de abstención total (`0/16` y `1/46` en `ppw_risk_proxy`) se confirma estructuralmente en todo el catálogo AWOIS (`6/6.191` marcados).
3. **Campos sin cobertura documental externa suficiente:** `destination_port`, `propulsion_type`, `engine_hp`, `engine_hp_unit`, `cargo_category` y `cause_secondary` en UKHO —así como el rendimiento real sobre texto libre de `AWOIS`, `WIID` y `HERITAGE` y el enlace `UKHO ↔ AWOIS ↔ ENC`— **permanecen sin oro humano externo** y siguen requiriendo la revisión humana ciega descrita en [`REVIEW_PROTOCOL.md`](REVIEW_PROTOCOL.md).
4. **Alcance de `ppw_risk_proxy`:** ningún proxy documental previo al hundimiento puede observar demoliciones, colapso estructural de tanques, drenaje o remediación posterior (`239/486` descartes del Apéndice A de RULET), por lo que el indicador debe interpretarse estrictamente como **criba documental preliminar** con grave infracobertura actual en AWOIS/ENC y sobredetección en vapores carboneros de UKHO.

## Correcciones después de abrir las comparaciones

La [versión inicial](metrics/historical_baseline/auckland_field_metrics.csv) y el [diagnóstico inicial RULET](metrics/historical_baseline/rulet_ppw_metrics.csv) conservan las cifras anteriores. El código y la evaluación inicial corresponden al commit `f27b29f`. Las cifras posteriores son de desarrollo. La ampliación reconoce empresas con comas internas, evita usar como ciudad cláusulas sobre el hundimiento, conserva separadas escalas múltiples y exige un tonelaje junto a una mención de petrolero en un campo descriptivo. Se impide interpretar como petrolero al buque que colisionó con uno.

En las mismas 683 fichas, los orígenes concordantes se mantienen en 278 y las respuestas con referencia pasan de 341 a 330. Las coincidencias de astillero pasan de 28/249 a 40/279 y las de propietario de 20/320 a 22/320. En AWOIS el indicador marca 18/46 prioridades NOAA y 20/182 registros excluidos por NOAA. Entre las 16 fichas prioritarias con documento individual sin las menciones excluidas marca una. Este último contraste y las diferencias entre subgrupos impiden usar el indicador para priorizar intervenciones. Un documento sobre la carga o propulsión en el momento del siniestro no permite determinar el estado actual.
