# Auditoría y Especificación del Geocodificador de Puertos v2 (`pipeline/ports_v2`)

**Estado:** listo para integración (autocontenido para integración en extracción LLM y rutas v2). No constituye certificación `academic_human_gold_certified` (requiere anotación humana independiente ciega antes de publicación académica).
**Versión de caché:** `ports_v2/1.0`
**Ámbito de escritura:** exclusivo en `pipeline/ports_v2/`, `data/interim/ports_v2/` y este informe (`research/audits/PORTS_V2.md`). No se ha modificado ningún fichero de v1 (`extract.py`, `gazetteer.py`, `data/interim/ports.parquet`, `data/interim/fields.parquet`, `data/processed/`), ni `web/`, ni `data/restricted/`.

---

## 1. Interfaz Pública y Contrato (Sin Cambios de Firma)

```python
from pipeline.ports_v2 import Locator

loc = Locator()          # construye/carga índices una sola vez (~1.33 s en CPU 2 hilos)
loc.ports                # pandas.DataFrame: columnas y dtypes EXACTOS de data/interim/ports.parquet
loc.country              # dict by_country EXACTO de pipeline.extract.ports() (16,159 claves)
port_id, method, conf = loc.resolve(
    name,
    *,
    source=source,
    text=text,
    hint=None,
    fixed_id=None,
    year=None,
)
```

- **Firma exacta:** `(name, *, source, text, hint=None, fixed_id=None, year=None)` — sin `lat`/`lon` del pecio (nunca se aproxima un puerto al pecio sin evidencia).
- **Retorno:** tupla `(str | None, str, float)` con `float` nativo de Python, `0.0 <= conf <= 1.0`, `conf == 0.0` si y solo si `port_id is None`, `method` no vacío y `port_id ∈ set(loc.ports.port_id)`.
- **Manejo de `fixed_id` (desde `regional_fields`):**
  - `str` presente en `loc.ports.port_id` → `(fixed_id, "fixed_id", 0.99)`.
  - `str` desconocido → `(None, "invalid_fixed_id", 0.0)`.
  - `False` (calificador tras coma no resuelto por `regional_fields`) → inspecciona `hint` con `admin1` y remaps históricos; **nunca** descarta un calificador vinculado para forzar un emparejamiento (p. ej., `London, Ontario, Canada` y `Queenstown, Southwark, England` permanecen en `None`). Si la coma corresponde a una cláusula `, via ...` (p. ej., `Batavia, via Melbourne`), se extrae el puerto primario `Batavia`. Si `fixed_id=False` y falta `hint` o no contiene coma, devuelve `(None, "unresolved_qualifier", 0.0)`.
- **Preservación de v1:** las primeras `13,689` filas de `loc.ports` coinciden byte a byte (`pandas.testing.assert_frame_equal(..., check_exact=True)`) con `pipeline.extract.ports()[0]` y con `data/interim/ports.parquet` en las 10 columnas (`port_id`, `wpi`, `name`, `country`, `locode`, `lat`, `lon`, `gazetteer`, `license`, `feature`) y sus dtypes exactos (pandas 3.0). `port_id.is_unique` es `True` y todas las coordenadas son válidas (`lat ∈ [-90, 90]`, `lon ∈ [-180, 180]`, sin nulos).

---

## 2. Fuentes, Licencias, Proveniencia SHA-256 y Tamaño en Disco

- **Cero descargas nuevas:** `data/raw/ports_v2/` no se creó. Todo procede exclusivamente de las cachés locales verificadas del proyecto:
  - **WPI** (`data/raw/catalog/ports/*.json`, `PD-US`) — `3,804` puertos en v1.
  - **GeoNames** (`data/raw/catalog/gazetteer/allCountries.zip`, `countryInfo.txt`, `data/interim/gazetteer/marine.parquet`, `CC-BY-4.0`) — `9,885` puertos en v1 (`6,218 HBR` + `3,667 PRT`) más **`76`** adiciones curadas en v2.
- **Exclusión `CC BY-SA`:** `data/raw/catalog/gazetteer/by_sa_HistoricPorts.zip` no se utiliza; toda la tabla `loc.ports` permanece estrictamente permisiva (`PD-US` + `CC-BY-4.0`).
- **Sonda UN/LOCODE:** `HEAD https://service.unece.org/trade/locode/loc242csv.zip` devolvió `HTTP/2 403` (Cloudflare); se abandonó de inmediato sin reintentos, sin bypass y sin espejos de terceros.
- **Sin sitios prohibidos:** cero consultas a `wrecksite.eu`, `GMWD` o `uboat.net`.
- **Adiciones curadas (`76` puertos, `13,689 → 13,765`):** todas registradas en `data/interim/ports_v2/added_ports.csv` con `geoname_id`, coordenadas literales de GeoNames y justificación (`CC-BY-4.0`). Se eliminó `gn_87205` (`Darnah`) durante la auditoría porque `wpi_45240_249` ya existe a `1.2 km`.
  - **11 rasgos marítimos explícitos:** `5 JTY` (`S.JTY`), `3 ANCH` (`H.ANCH`), `1 DCK` (`H.DCK`), `1 INSM` (`S.INSM`), `1 RDST` (`H.RDST`).
  - **65 puertos históricos con código poblacional (`P.PPL*`):** `52 PPL`, `8 PPLA2`, `2 PPLA3`, `2 PPLX`, `1 PPLA` (p. ej., `Middlesbrough`, `Garston`, `Penarth`, `Preston`, `Rochester`, `Port Morien`, `Strahan`, `Rockhampton`, `Maryborough`). El consumidor puede filtrar por `feature` si desea separar `WPI`/`PRT`/`HBR` de `P.PPL*`.
  - `admin1` en `ports_meta.parquet` se asigna desde GeoNames y, cuando falta (tanto en WPI como en entradas GeoNames sin `admin1`, p. ej. `gn_11102803` `Port Victoria Jetty` → `AU/05`), por `cKDTree` a la población con `admin1` más cercana **dentro del mismo código ISO de país** (`≤ 150 km`).
- **Hallazgo de bug en WPI (`Gloucester`):** `wpi_7210_356` tiene coordenadas `(39.90, -75.133)` (**New Jersey**) mientras que `wpi_8120_2756` tiene `(42.60, -70.667)` (**Massachusetts**), aunque ambos comparten `US GLC`. `build.py` asigna `admin1` por coordenadas y `QUALIFIED_OVERRIDES` mapea `Gloucester, MA → wpi_8120_2756` y `Gloucester, NJ → wpi_7210_356`.

### Huella en Disco y Rendimiento (CPU 2 hilos, tope `1 GiB`)

| Artefacto / Directorio | Ficheros | Tamaño |
|---|---:|---:|
| Caché núcleo (`manifest.json`, 6 salidas) | 6 | `7,531,827 B` (`7.18 MiB`) |
| `data/interim/ports_v2/` total (caché + auditorías/preview) | 17 | `8,261,976 B` (`7.88 MiB`) |
| `pipeline/ports_v2/` (código + tests) | 6 | `244,871 B` (`0.23 MiB`) |
| **Total adicional** | **23** | **`8.11 MiB` (< 0.8 % de 1 GiB)** |

- **Construcción de caché (`build.py`):** 1 pasada en streaming sobre `allCountries.zip` (`~12 s`): `3,865` filas `admin1`, `7,501` `gn_alternates`, `203,530` `cities_index`.
- **Inicialización `Locator()`:** `1.327 s`.
- **Inferencia completa (`42,796` llamadas en `fields.parquet`):** `2.372 s` (**`55.4 µs/llamada`**).

### Digests SHA-256 principales (`data/interim/ports_v2/manifest.json`)

| Entradas | SHA-256 (prefijo 16 hex) | Salidas | SHA-256 (prefijo 16 hex) |
|---|---|---|---|
| `allCountries.zip` | `2bbd4e6dd38f0db4` | `ports_extra.parquet` | `fbb56c6ec28e3554` |
| `countryInfo.txt` | `79f8f59ea01cbb40` | `ports_meta.parquet` | `50cde23d608b609c` |
| `wpi_dir_sha256` | `46cea38f908a789c` | `admin1.parquet` | `22d5f1a4096ddbe7` |
| `marine.parquet` | `d5ded85e36bd4e3c` | `gn_alternates.parquet` | `6b9814734a0b3815` |
| `places.parquet` | `999d121db34a47d8` | `cities_index.parquet` | `6b6d58d03554e0f5` |
| `build.py` | `0af96d64f400d872` | `added_ports.csv` | `825bf17a85d73497` |
| `rules.py` | `0bdb8e2cc02832e7` | | |

*(Nota: `locator.py` no se incluye en el hash de entradas de caché porque no altera los ficheros parquet generados por `build.py`.)*

---

## 3. Evaluación Completa sobre `fields.parquet` (v1)

Evaluación reproducible con `python -m pipeline.ports_v2.evaluate`, cruzando `data/interim/fields.parquet` (`161,215` filas) con `data/interim/unified/observations.parquet` y replicando el `fixed_id` de `regional_fields`.

### 3.1 Por Estrato de Observación

| Estrato | Filas | Menciones | v1 emparejadas | v2 emparejadas | Pares con ambos puertos | Rutas obs. distintas v1 → v2 | Mismo puerto v1 → v2 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`admitted_excl_na` (`exclusion.isna()`)** | **77,924** | **21,583** | **9,403 (43.57 %)** | **15,950 (73.90 %)** | **10,237** | **2,171 → 5,791** | **19 → 139** |
| `all_fields` (total) | 161,215 | 42,796 | 19,371 (45.26 %) | 31,798 (74.30 %) | 20,489 | 4,530 → 11,770 | 22 → 141 |
| `excluded_any` | 83,291 | 21,213 | 9,968 (46.99 %) | 15,848 (74.71 %) | 10,252 | 2,359 → 5,979 | 3 → 2 |
| `no_position` | 11,065 | 2,761 | 1,228 (44.48 %) | 2,094 (75.84 %) | 1,360 | 247 → 764 | 1 → 1 |
| `historical_event` | 6,364 | 273 | 150 (54.95 %) | 157 (57.51 %) | 127 | 49 → 53 | 0 → 0 |
| `withdrawn_or_uncertain` | 9,192 | 3,999 | 1,949 (48.74 %) | 3,145 (78.64 %) | 1,920 | 471 → 1,227 | 0 → 0 |

### 3.2 Por Fuente (`admitted_excl_na`, `21,583` menciones)

| Fuente | Menciones | v1 emparejadas | v2 emparejadas | Ganancia neta |
|---|---:|---:|---:|---:|
| `UKHO` | 12,032 | 5,759 (47.86 %) | 9,371 (77.88 %) | +3,612 |
| `AUCHD` | 6,219 | 1,657 (26.64 %) | 4,024 (64.70 %) | +2,367 |
| `NS` | 2,605 | 1,660 (63.72 %) | 2,061 (79.12 %) | +401 |
| `WAM` | 455 | 204 (44.84 %) | 294 (64.62 %) | +90 |
| `WIID` | 173 | 81 (46.82 %) | 137 (79.19 %) | +56 |
| `HERITAGE` | 79 | 36 (45.57 %) | 55 (69.62 %) | +19 |
| `AWOIS` | 16 | 5 (31.25 %) | 6 (37.50 %) | +1 |
| `RAA` | 2 | 1 (50.00 %) | 2 (100.00 %) | +1 |
| `DARMC` | 2 | 0 (0.00 %) | 0 (0.00 %) | 0 |

### 3.3 Prueba de Rutas Idéntica a v1 (Filtrado `exclusion.isna()`)

Se aplicó `pipeline.product.assemble()` sobre las `123,676` entidades admitidas (`exclusion.isna()`), excluyendo pares `origin_id == destination_id`, verificando `used <= set(loc.ports.port_id)`, el `LEFT JOIN` en DuckDB equivalente a `pipeline/verify.py:272` y round-trip JSON. La línea base v1 reproduce exactamente `data/processed/core/routes.parquet` (`2,136` rutas).

| Métrica | v1 | v2 | Delta |
|---|---:|---:|---:|
| Entidades admitidas | 123,676 | 123,676 | 0 |
| `origin_id` no nulo (de `10,763`) | 4,720 | 8,173 | +3,453 |
| `destination_id` no nulo (de `10,451`) | 4,513 | 7,523 | +3,010 |
| Ambos IDs no nulos (de `10,061`) | 2,155 | 5,837 | +3,682 |
| Excluidos por mismo puerto (`origin_id == destination_id`) | 19 | 138 | +119* |
| **Rutas core válidas** | **2,136** | **5,699** | **+3,563 (2.668×)** |
| Puertos únicos usados en rutas | 815 | 1,168 | +353 |
| Pares O–D dirigidos únicos | 1,678 | 3,880 | +2,202 |
| `tier1` (regla v1) | 100 | 361 | +261 |
| Puertos huérfanos / DuckDB join / JSON round-trip | 0 / OK / OK | 0 / OK / OK | — |

*\*El aumento de pares con mismo puerto (`19 → 138`) corresponde a viajes circulares/pesqueros reales en los que ahora ambos extremos se resuelven (p. ej. `HOBART TAS → HOBART TAS`: 27, `STRAHAN TAS`: 19, `BICHENO TAS`: 9, `ST HELENS TAS`: 6, `SYDNEY`: 5 en `AUCHD`).*

---

## 4. Los 12 Puertos Insignia

En `admitted_excl_na`, el conjunto pasa de **`218 / 2,870` (7.60 %)** en v1 a **`2,840 / 2,870` (98.95 %)** en v2; las 30 menciones restantes son rechazos conservadores deliberados (25 homónimos sin calificador + 5 calificadores subpuerto/multipuerto/contradictorios).

| Puerto | `admitted` v1 | `admitted` v2 | `all_fields` v1 → v2 | Resolución v2 / notas |
|---|---:|---:|---:|---|
| `LONDON` | 0 / 589 | 587 / 589 | 0/656 → 654/656 | `wpi_31470_1852` (2 `London, Tilbury` en `unresolved_qualifier`) |
| `LIVERPOOL` | 55 / 419 | 411 / 419 | 74/756 → 743/756 | `382` `wpi_34690_1039` (UK) + `29` `gn_6057863` (NS); 8 NS/US sin calificador rechazados |
| `GLASGOW` | 9 / 140 | 140 / 140 | 9/187 → 187/187 | `wpi_33490_1050` |
| `HULL` | 4 / 154 | 153 / 154 | 4/154 → 153/154 | `wpi_31660_1465` (1 `HULL, BANFFSHIRE` en `unresolved_qualifier`) |
| `TYNE` | 0 / 235 | 235 / 235 | 0/235 → 235/235 | `wpi_31765_2492` (`Tynemouth`, `port_complex_alias`, `0.86`) |
| `ROTTERDAM` | 1 / 125 | 125 / 125 | 1/147 → 147/147 | `wpi_31140_2363` (corrige `Netherlands` vs `The Netherlands` y offset 16.7 km) |
| `SINGAPORE` | 0 / 121 | 121 / 121 | 0/124 → 124/124 | `wpi_50000_300` (`Keppel - (East Singapore)`) |
| `HOBART TAS` | 0 / 312 | 312 / 312 | 0/312 → 312/312 | `wpi_54760_3408` (`suffix_qualified`) |
| `SYDNEY` | 129 / 660 | 641 / 660 | 148/679 → 660/679 | `509` `wpi_53650_3717` (AU) + `132` `wpi_6000_3527` (NS); 17 UKHO bare rechazados + 2 `unresolved_qualifier` (`Woolloomooloo Bay`, `Sydney, Newcastle`) |
| `BELFAST` | 0 / 73 | 73 / 73 | 0/104 → 104/104 | `wpi_33770_3541` |
| `MARSEILLES` | 20 / 20 | 20 / 20 | 22/22 → 22/22 | En v1 iba a `gn_12097133` (20/20 admitted, 22/22 all); v2 lo unifica con `MARSEILLE` en `wpi_38810_348` |
| `BATAVIA` | 0 / 22 | 22 / 22 | 0/94 → 94/94 | `wpi_50970_335` (`Jakarta`, `alias_historical`) |

---

## 5. Política de Homónimos, Calificadores, Métodos y Confianza

### 5.1 Política de Desambiguación y Seguridad
- **Sin cercanía al pecio:** `resolve()` no recibe coordenadas del naufragio.
- **Homónimos en 3 niveles (solo si no hay calificador vinculado):**
  1. **Dominancia global (`homonym_dominant`, `0.89–0.95`):** puertos globales frente a topónimos diminutos/recortados (p. ej. `London` vs Kiritimati, `Hamburg` vs PNG, `Glasgow` vs cala NS, `San Francisco` vs `Puerto San Francisco` alt, `Rosario` vs `Puerto Del Rosario`, `Beira` vs `Port Breïra` alt), con palabras de veto acotadas a cláusulas de travesía (`PASSAGE_CUE_RE`, preservando abreviaturas con puntos como `N.S.`, `N.B.`, `St.`) y excluyendo cláusulas `BUILT`/`OWNED`.
  2. **Prior calibrado por grupo de fuente (`homonym_source_prior`, `0.83–0.91`):** solo cuando el registro regional es fuertemente asimétrico (p. ej. `SYDNEY` en `AU_NZ`, `LIVERPOOL` en `UK_IE`/`AU_NZ`/`EU`, `NEWCASTLE` en `UK_IE` vs `AU_NZ`, `BIRKENHEAD`/`DUNDALK`/`WEYMOUTH`/`SAN REMO` en `UK_IE`/`EU`), con veto explícito y `source_group()` actualizado para cubrir las 48 fuentes de `observations.parquet` (incluyendo `ADS`, `DANS`, `BE_VLIZ`, `PL_GDYNIA`, `NO_BRUKERMINNER`, `NOAA_SBNMS`, `FL_MITS`).
  3. **Rechazo obligatorio sin calificador (`REQUIRE_QUALIFIER` → `ambiguous_homonym`):** homónimos equilibrados (`SYDNEY` en `UKHO`, `LIVERPOOL` en `NS`, `BOSTON` en `UKHO`, `PORTLAND` en `UKHO`, `TRIPOLI`, `KINGSTON`, `PORT ARTHUR`, `CARTAGENA`, `FREEPORT`, `GEORGETOWN`, `WILMINGTON`, `ST JOHN`/`ST JOHN'S`, `ST HELENS`/`ST HELEN'S`, `DEVONPORT`, `EREGLI`, `BATHURST`, `PORT ALFRED`, `PERTH`, `PORT STEPHENS`, `BLANCHE PORT`, `MORGAN`, etc.).
- **Complejos portuarios vs estuarios multipuerto:** `TYNE` (235) → `wpi_31765_2492` (`Tynemouth`, `0.86`) y `TEES` (23) → `wpi_31720_2455` (`Teesport`, `0.86`) se mapean como `port_complex_alias` porque designan puertos unificados (boca única). En cambio `CLYDE` (66), `THAMES` (12), `HUMBER`, `MERSEY`/`RIVER MERSEY`, `FORTH`, `SCAPA FLOW` (15), `SHARK BAY` (23), `LIVERPOOL BAY`, países (salvo ciudades-estado portuarias `SINGAPORE`, `GIBRALTAR`, `HONG KONG`, `DJIBOUTI`, `MONACO`, `MACAU`), estados/provincias (`TAS`, `GUANGDONG`, etc.) e islas (`TRINIDAD`, `MALTA`, `MAURITIUS`, `ARUBA`, `CURACAO`, `JERSEY`, `GUERNSEY`, `KANGAROO ISLAND`, `IBIZA`, `RHODES`, `TENERIFE`) se rechazan.
- **Recuperación de `fixed_id=False` (`admitted_excl_na`):** **`448 / 1,060` (42.26 %)** resueltos (`338` `hint_qualified`, `96` `hint_qualified_alias`, `4` `exact_wpi`, `4` `homonym_source_prior`, `2` `hint_qualified_wpi`, `1` `paren_qualified`, `1` `alias_canonical`, `1` `alias_historical`, `1` `homonym_dominant`). Los `612` restantes (`474` `unresolved_qualifier`, `117` `rejected_non_port`, `15` `rejected_multi_port`, `4` `unmatched`, `2` `ambiguous_qualified`) corresponden principalmente a puertos menores ausentes/ambiguos (`Cow Bay, Nova Scotia, Canada`: 14, ambiguo entre Halifax y Cape Breton/Port Morien), regiones (`St. Pierre Miquelon`, `Prince Edward Island`, `Magdalen Islands`, `Newfoundland`), fondeaderos (`At anchor, ...`) y corrupción de origen (`Queenstown, Southwark, England`: 5).

### 5.2 Bandas de Confianza y Métodos (`admitted_excl_na`)

- **Bandas de confianza (`15,950` emparejadas):** `0.95–1.00`: `11,351` (71.17 %) | `0.90–0.94`: `3,697` (23.18 %) | `0.85–0.89`: `893` (5.60 %) | `0.80–0.84`: `9` (0.06 %) | `< 0.80`: `0`.
- **Métodos emparejados (`15,950`):** `exact_wpi` (5,831), `homonym_source_prior` (2,132), `fixed_id` (1,715), `homonym_dominant` (1,449), `alias_canonical` (1,095), `suffix_qualified` (942), `stripped_wpi` (598), `alias_historical` (428), `inline_qualified` (347), `hint_qualified` (338), `port_complex_alias` (264), `city_state_port` (251), `stripped_gn` (136), `alias_spelling` (128), `suffix_qualified_alias` (111), `hint_qualified_alias` (96), `exact_gn` (38), `inline_qualified_alias` (28), `paren_qualified` (8), `alt_gn` (7), `alt_curated` (3), `hint_qualified_wpi` (2), `homonym_context` (1), `inline_qualified_wpi` (1), `paren_qualified_alias` (1).
- **Métodos no emparejados (`5,633`):** `rejected_non_port` (2,278), `unmatched` (2,041), `unresolved_qualifier` (888), `ambiguous_homonym` (269), `rejected_multi_port` (127), `ambiguous_city_collision` (22), `ambiguous_qualified` (5), `conflicting_inline_qualifier` (3).
- **Top 20 no emparejados restantes:** 18 son países/estados/islas/estuarios/bahías (`TAS`, `CLYDE`, `TRINIDAD`, `MALTA`, `WEST COAST TAS`, `JAPAN`, `ENGLAND`, `UK`, `MAURITIUS`, `INDIA`, `SHARK BAY`, `MALAYSIA`, `CHINA`, `ARUBA`, `FRANCE`, `KING ISLAND TAS`, `DERWENT RIVER TAS`, `TAIWAN`) y los otros 2 son homónimos bare (`BOSTON` 28, `SYDNEY` 19).

---

## 6. Auditoría de Precisión, Ambigüedad y Falsos Positivos de v1

Balance en `admitted_excl_na` (`21,583`): `same_port_id = 9,093`, `newly_matched = 6,652` (`651` grupos), `changed_port_id = 205` (`48` grupos), `dropped_to_none = 105` (`48` grupos), `still_unmatched = 5,528`.

### 6.1 Revisión exhaustiva (100 %) de `changed_v1_to_v2.csv` (`48` grupos, `205` menciones)
- **Unificaciones del mismo puerto (GeoNames → WPI, `≤ 12.7 km`):** `31` grupos (`119` menciones), p. ej. `ST MALO` (23), `FOWEY` (20), `MARSEILLES` (20), `RIJEKA` (10), `SHOREHAM` (9), `SUVA` (4), `YANGON` (4), `TOKYO` (3), `TRINCOMALEE` (3). `GENOA` (48), `PIRAEUS` (44), `RANGOON` (17) y `KINGSCOTE` (7) se preservan en sus `wpi_*` originales de v1.
- **Correcciones de falsos positivos de v1 (`2,099–17,029 km`):** `17` grupos (**`86` menciones**):
  - `TABLE BAY` (`UKHO`, 21): Ascension Island → `Cape Town` (`wpi_46770_1241`, 4,432 km).
  - `PORT VICTORIA` (`AUCHD`, 15): Seychelles → `Port Victoria Jetty`, AU (`gn_11102803`, 8,987 km).
  - `ROCHESTER` (`UKHO`, 13): NY, US → `Rochester`, UK (`gn_2639268`, 5,672 km).
  - `PRESTON` (`UKHO`, 12): Cuba → `Preston`, UK (`gn_2639912`, 7,047 km).
  - `PORT WAKEFIELD` (`AUCHD`, 4): Alaska → `Port Wakefield`, AU (`gn_2078450`, 12,075 km).
  - `CARNARVON` (`AUCHD` 2, `WAM` 2): Gales → `Carnarvon Jetty`, AU (`gn_8220503`, 14,037 km).
  - `NORWICH` (`UKHO`, 3): CT, US → `Norwich`, UK (`gn_2641181`, 5,443 km).
  - `PEARL HARBOUR` (`AUCHD`, 3): Canadá → `Naval Station Pearl Harbor`, HI (`gn_7267222`, 4,349 km).
  - `SYDNEY HARBOUR` (`AUCHD`, 3): Canadá → `Port Jackson`, AU (`gn_2162486`, 17,029 km).
  - `ST JOHNS` (`UKHO`, 2, `ST JOHNS, NB`): Antigua → `St John`, Canadá (`wpi_6550_2810`, 3,154 km).
  - `TRIPOLI` (`UKHO`, 2, `TRIPOLI, LEBANON`): Libia → `Tarabulus`, Líbano (`wpi_45025_1223`, 2,099 km).
  - `STOCKTON` (`UKHO`, 1): CA, US → `Stockton-on-Tees`, UK (`gn_2636876`, 8,248 km).
  - `GRAND HARBOUR` (`UKHO`, 1, Malta): Canadá → `Valletta Harbors`, Malta (`wpi_40330_268`, 6,674 km).
  - `LYNN` (`UKHO`, 1): MA, US → `King's Lynn`, UK (`wpi_31610_1468`, 5,243 km).
  - `BATHURST` (`UKHO`, 1, `BATHURST, NEW BRUNSWICK`): Gambia → `Bathurst Harbour`, Canadá (`wpi_5590_3034`, 5,898 km).
- **Regresiones detectadas en `changed`:** `0 / 205`.

### 6.2 Revisión exhaustiva (100 %) de `dropped_v1_to_none.csv` (`48` grupos, `105` menciones)
- **Falsos positivos de v1 eliminados:** `DEVONPORT` (`UKHO`, 17, v1 los enviaba a Tasmania en lugar de Plymouth/Devonport UK), `MATANZAS, VENEZUELA` (2, v1 → Cuba), `BALTIMORE, IRELAND` (2, v1 → US), `NEWBURGH` (2, v1 → NY), `DAVENPORT` (`AUCHD`, 2, v1 → CA), `NELSON, NEW BRUNSWICK` (1, v1 → NZ), `THURSO` (1, v1 → Canadá), `BALLINA` (1, v1 → AU), `IPSWICH` (`AUCHD`, 1, v1 → UK), `ST MARY'S` (1, v1 → Canadá), `SAN REMO` (`AUCHD`, 1, v1 → Italia), `SORRENTO` (1, v1 → Maine), `BRIGHTON` (1, v1 → Trinidad), `GREEN ISLAND` (2), `PENGUIN` (1), `SWAN ISLAND` (1), `LITTLE RIVER` (1), `ANCHORAGE` (1).
- **Islas rechazadas (15):** `KANGAROO ISLAND` (11), `IBIZA` (2), `RHODES` (1), `TENERIFFE` (1).
- **Calificadores conflictivos / multipuerto / corruptos (10):** `TRIPOLI, LEBANON, FOR TRIPOLI, LIBYA` (2), `SANTO DOMINGO, JAMAICA` (1), `VARNA, TURKEY` (1), `CIENFUEGOS, CHILE` (1), `BAHIA BLANCA, BRAZIL` (1), `TULEAR, REUNION AND MAURITIUS` (1), `LAS PALMAS, ITALY AND RUSSIA` (1), `BOCA GRANDE, SAVANNAH` (1), `MELBOURNE` (`AUCHD:shipwreck:6794`, 1 — rechazo conservador límite porque la narrativa dice literalmente `"Melbourne, Tasmania, King Island"`).
- **Homónimos equilibrados sin calificador (41):** `TRIPOLI` (12), `EREGLI` (6), `BATHURST` (4), `SAN JUAN` (3), `VITORIA` (2), `ST HELENS` (2), `ST JOHNS` (2), `LANCASTER` (2), `LA PAZ` (2), `ST. PIERRE` (1), `ST GEORGE` (1), `PORT VICTORIA` UKHO (1), `PORT ALFRED` (1), `COLCHESTER` (1), `POSO` (1).

### 6.3 Muestras Estratificadas Inspeccionadas (Auditoría Interna)
- **`audit_sample_newly_matched.csv` (`315` filas en `23` métodos):** las `315` filas se revisaron línea a línea. **`315 / 315` (100.0 %)** mapean correctamente el topónimo literal de entrada al puerto verificado correspondiente (`0` errores de geocodificador en la muestra). Matices obligatorios:
  - `40 / 315` filas tienen `text_snippet` vacío (solo `hint`/nombre y registro de origen).
  - Varias entradas heredan truncamiento multipuerto del extractor v1 `fields.parquet` (p. ej. `"FOR DELAGOA BAY AND MAURITIUS"` llega como `DELAGOA BAY`) o discrepancias del campo estructurado `AUCHD` respecto a la narrativa (`AUCHD:shipwreck:2484`, `AUCHD:shipwreck:7226`).
  - Durante el barrido completo de `homonym_dominant` (fuera de la muestra de 315) se detectó `UKHO:36232` (`BOMA`, en `"Talamone to Boma, Assab & Damman"`): geocodifica literalmente a Boma (RDC), posible errata de origen UKHO para un puerto del Mar Rojo.
- **`audit_sample_ambiguous.csv` (`120` filas:** `109` `ambiguous_homonym`, `7` `ambiguous_city_collision`, `3` `ambiguous_qualified`, `1` `conflicting_inline_qualifier`): las `120` filas corresponden a rechazos conservadores legítimos (homónimos bare como `SYDNEY`, `BOSTON`, `PORTLAND`, `LIVERPOOL`, `DEVONPORT`, `TRIPOLI`, colisiones como `WILLIAMSTOWN`, `WEXFORD`, `IPSWICH`, `TIANJIN`, o calificadores como `PORTLAND, USA` y `INDIAN HARBOUR, NS`). Nota de caso límite en `conflicting_inline_qualifier`: `UKHO:56810` (`PORTLAND, OREGON` navegando junto a la barca `'PORTLAND'`, 1 fila).

### 6.4 Bugs Detectados y Corregidos Durante la Auditoría Previa al Cierre
1. Palabras vacías tras coma en prosa (`", in ballast"`, `", on the"`) interpretadas como códigos de estado `IN`/`ON` → añadidas negativas anticipadas de `INLINE_QUAL_STOP` y filtro de minúsculas de 2 letras en texto mixto.
2. `PASSAGE_CUE_RE` cortaba la ventana en el primer punto de abreviaturas como `N.S.` y `N.B.` → regex actualizado para preservar abreviaturas con puntos (recuperó `UKHO:56366` `SYDNEY, N.S.`, `UKHO:21396`/`21397` `ST JOHN, N.B.`).
3. `HOOK OF HOLLAND` y `PUERTO MEXICO` se dividían por sufijo de país → protegidos en `PROTECTED_FULL_NAMES`, `EXACT_ALIASES` y guarda `BARE_PREFIX_STEMS` / `endswith(" OF")`.
4. `ST HELEN'S` (`normport → "ST HELEN S"`) esquivaba `REQUIRE_QUALIFIER["ST HELENS"]` → comprobación mediante `_norm_variants()`/`_canon_key()`.
5. Falsos positivos por recorte (`PORT STEPHENS` → Malvinas, `BLANCHE PORT` → Salomón, `PUERTO DE SANTA MARIA` → Córcega, `GUANGDONG` → terminal, `MORGAN` → `Morgan City`, `NORTH WEST` → `Northwest Harbor`, `LIVERPOOL BAY` → terminal) → bloqueados.
6. `gn_11102803` (`Port Victoria Jetty`) sin `admin1` en GeoNames → `cKDTree` de `build.py` extendido a toda fila con `admin1 == ""` (ahora `AU/05`).
7. Preservación de IDs WPI canónicos en `GENOA`, `GENOVA`, `PIRAEUS`, `RANGOON`, `KINGSCOTE`, `DERNA`, `PORT ALFRED`, y desempate `exact_wpi` frente a `alt_gn` / entradas recortadas de menor rango (`SAN FRANCISCO`, `ROSARIO`, `BEIRA`, `DOHA`, `BAR`, `FORCADOS`, `PUERTO DEL ROSARIO`).

---

## 7. Tests Ejecutados

```bash
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 POLARS_MAX_THREADS=2 \
PYTHONPATH=$PWD/_local/deps:$PWD \
/Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python \
-m unittest pipeline/ports_v2/test_ports_v2.py pipeline/tests/test_atlas.py -v
```

- **Resultado:** `Ran 16 tests in 2.090s — OK` (`12` en `pipeline/ports_v2/test_ports_v2.py`, `4` en `pipeline/tests/test_atlas.py`).

---

## 8. Notas de Integración para v2 (LLM y Rutas v2)

1. Instancia `loc = Locator()` **una sola vez** al arrancar el proceso (la caché en `data/interim/ports_v2/` se valida por SHA-256 en ~10 ms y se reconstruye solo si cambian las entradas).
2. Pasa `loc.country` directamente a `regional_fields` para mantener la compatibilidad exacta con el extractor de hints de v1, y reenvía el `fixed_id` resultante (incluyendo `False`), `hint`, `text` (narrativa completa), `source` y `year` a `loc.resolve(...)`.
3. Cuando integres salidas LLM v2, conserva `method` y `confidence` en la tabla intermedia para poder:
   - filtrar `confidence >= 0.90` o excluir `port_complex_alias` (`TYNE`/`TEES`) en análisis de alta precisión puntual;
   - separar opcionalmente `feature ∈ {"WPI", "PRT", "HBR"}` de los `65` puertos históricos `P.PPL*`;
   - emitir `origin_id`/`destination_id` únicamente tras filtrar registros excluidos (`exclusion.isna()`) y exigir `origin_id != destination_id`.
