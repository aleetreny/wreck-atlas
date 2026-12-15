# Evaluación Independiente del Bloque B (`LANGUAGE_CHECK_V2`)

- **Modo de ejecución:** Completo (`det`, `leg4B+ext`, `4B_raw*` y `v2`)
- **Esquema:** `language-check-v2/1.0` · **Cero coordenadas exportadas:** `True`
- **Bootstrap pareado por narración (clúster `sha256`):** `B = 2000` réplicas, semilla base `20261215`, IC 95 % percentil, `p` bilateral `(2·min(#{Δ≤0}, #{Δ≥0})+1)/(B_def+1)`.
- **Lector legado archivado (sin ejecutar 4B):** `data/interim/reader-d6dda9f1c2b1.jsonl` (revisión `50d427756c6b`, prompt `d6dda9f1c2b1`, `66579` válidos / `2196` rechazados finales).
- **Módulo v2:** `pipeline.phase1b.fields` (`94253` hashes totales, `94253` no vacíos).

## 1. Estándar Metodológico y Cautelas Anti-Inflación

1. **Acuerdos documentales, NO oro manual de *spans*:** Auckland War Memorial Museum / John A. Ross (Zenodo `3496241`, `CC BY 4.0`) y NOAA RULET `2013` (Dominio Público) son **controles archivísticos externos**, no anotaciones humanas de menciones dentro de UKHO/AWOIS. Esta evaluación **no** certifica `academic_human_gold_certified`.
   - `P_doc` = acuerdo documental condicionado (`acuerdo / N_pred` sobre filas con referencia válida).
   - `R_doc` = recuperación documental (`acuerdo / N_ref`); abstenerse cuando el hecho no figura en la narrativa es correcto respecto al texto (por ello se reporta `in_text` frente a `not_in_text`).
   - `F1_doc` = `2 · acuerdo / (N_ref + N_pred)` (media armónica documental).
2. **Mismos enlaces ciegos y enmascaramiento que `pipeline/historical_check/`:** claves unívocas sin leer ningún campo evaluado, exclusión de menciones prohibidas (`uboat`/`wrecksite`/`gmwd`/`wikipedia`/`wikimedia`) y exclusión de los 600 hashes de `pipeline/tests/development_hashes.txt`. En modo **enmascarado (`masked`)**, `SimpleNamespace` fija `year_sunk`, `ship_type`, `cargo`, `tonnage` y `tonnage_type` a `None` (solo `narrative`). En modo **no enmascarado (`unmasked`)**, esos 5 atributos estructurados del catálogo se evalúan **por separado**.
3. **Qué es `leg4B+ext` vs. `4B_raw*`:** en producción v1, `pipeline.extract.extract(r, reader)` solo usa `reader-d6dda9f1c2b1.jsonl` para rellenar `origin_port`/`destination_port` cuando `ROUTE`/`DEPARTURE` no casan y ambos puertos aparecen bajo un patrón direccional literal; los otros 3 campos del 4B (`cause_primary`, `propulsion_type`, `year_built`) solo se registran en `crosscheck`. Por eso `leg4B+ext` es la combinación real archivada de producción, y `4B_raw*` se añade como **diagnóstico independiente** (solo en sus 5 campos de esquema y solo narrativa).
4. **Cautela de línea base `extract.py`:** tal como documenta `HISTORICAL_CHECK.md` (sección final), `pipeline/extract.py` incorpora ajustes posteriores al commit congelado `f27b29f`. La comparación entre `det`, `leg4B+ext` y `v2` aquí es homogénea sobre el mismo código y enlaces actuales.

## 2. Cobertura de Propuestas y Lectores Archivados

| Cohorte | Sistema | Filas | Narr. no vacías | Hashes únicos | En almacén | No vacíos | Rechazados | Ausentes |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `auckland:primary_strict_ukho_admitted_exact_date` | `leg4B+ext` | 683 | 683 | 671 | 663 | 663 | 20 | 0 |
| `auckland:primary_strict_ukho_admitted_exact_date` | `4B_raw*` | 683 | 683 | 671 | 663 | 663 | 20 | 0 |
| `auckland:primary_strict_ukho_admitted_exact_date` | `v2` | 683 | 683 | 671 | 683 | 683 | 0 | 0 |
| `auckland:ultra_clean_no_style_no_idqual` | `leg4B+ext` | 565 | 565 | 553 | 551 | 551 | 14 | 0 |
| `auckland:ultra_clean_no_style_no_idqual` | `4B_raw*` | 565 | 565 | 553 | 551 | 551 | 14 | 0 |
| `auckland:ultra_clean_no_style_no_idqual` | `v2` | 565 | 565 | 553 | 565 | 565 | 0 | 0 |
| `auckland:unique_narrative_hash` | `leg4B+ext` | 671 | 671 | 671 | 651 | 651 | 20 | 0 |
| `auckland:unique_narrative_hash` | `4B_raw*` | 671 | 671 | 671 | 651 | 651 | 20 | 0 |
| `auckland:unique_narrative_hash` | `v2` | 671 | 671 | 671 | 671 | 671 | 0 | 0 |
| `auckland:ukho_all_observations_exact_date` | `leg4B+ext` | 782 | 782 | 755 | 763 | 763 | 19 | 0 |
| `auckland:ukho_all_observations_exact_date` | `4B_raw*` | 782 | 782 | 755 | 763 | 763 | 19 | 0 |
| `auckland:ukho_all_observations_exact_date` | `v2` | 782 | 782 | 755 | 782 | 782 | 0 | 0 |
| `auckland:ukho_admitted_date_pm1d` | `leg4B+ext` | 768 | 768 | 751 | 747 | 747 | 21 | 0 |
| `auckland:ukho_admitted_date_pm1d` | `4B_raw*` | 768 | 768 | 751 | 747 | 747 | 21 | 0 |
| `auckland:ukho_admitted_date_pm1d` | `v2` | 768 | 768 | 751 | 768 | 768 | 0 | 0 |
| `rulet_awois:rulet_awois_clean` | `leg4B+ext` | 16 | 16 | 15 | 15 | 15 | 1 | 0 |
| `rulet_awois:rulet_awois_clean` | `4B_raw*` | 16 | 16 | 15 | 15 | 15 | 1 | 0 |
| `rulet_awois:rulet_awois_clean` | `v2` | 16 | 16 | 15 | 16 | 16 | 0 | 0 |
| `rulet_ppw:AWOIS:clean_36` | `leg4B+ext` | 16 | 16 | 15 | 15 | 15 | 1 | 0 |
| `rulet_ppw:AWOIS:master_87` | `leg4B+ext` | 46 | 46 | 45 | 45 | 45 | 1 | 0 |
| `rulet_ppw:AWOIS:appendix_a` | `leg4B+ext` | 182 | 180 | 170 | 175 | 175 | 5 | 0 |
| `rulet_ppw:AWOIS:clean_36` | `v2` | 16 | 16 | 15 | 16 | 16 | 0 | 0 |
| `rulet_ppw:AWOIS:master_87` | `v2` | 46 | 46 | 45 | 46 | 46 | 0 | 0 |
| `rulet_ppw:AWOIS:appendix_a` | `v2` | 182 | 180 | 170 | 180 | 180 | 0 | 0 |
| `rulet_ppw:UKHO:clean_36` | `leg4B+ext` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `rulet_ppw:UKHO:master_87` | `leg4B+ext` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `rulet_ppw:UKHO:appendix_a` | `leg4B+ext` | 2 | 1 | 1 | 1 | 1 | 0 | 0 |
| `rulet_ppw:UKHO:clean_36` | `v2` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `rulet_ppw:UKHO:master_87` | `v2` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `rulet_ppw:UKHO:appendix_a` | `v2` | 2 | 1 | 1 | 1 | 1 | 0 | 0 |

## 3. UKHO × Auckland Zenodo 3496241 (Cohorte primaria `n = 683`, `671` narrativas únicas)

### 3.1. Modo enmascarado (`masked`, solo narrativa) — 8 campos primarios

| Campo | Sistema | `N_ref` | `N_pred` | `Abst.` | `Acuerdo` | `P_doc` | `R_doc` | `F1_doc` [IC95] | `in_text` (`N`: `A/P`, `R`) |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `year_built` | `det` | 611 | 386 | 225 | 352 | 91.2% | 57.6% | 70.6% [66.7%, 74.1%] | 354: 352/352, 99.4% |
| `year_built` | `leg4B+ext` | 611 | 386 | 225 | 352 | 91.2% | 57.6% | 70.6% [66.7%, 74.1%] | 354: 352/352, 99.4% |
| `year_built` | `4B_raw*` | 611 | 377 | 234 | 339 | 89.9% | 55.5% | 68.6% [64.7%, 72.2%] | 354: 339/339, 95.8% |
| `year_built` | `v2` | 611 | 389 | 222 | 352 | 90.5% | 57.6% | 70.4% [66.5%, 73.9%] | 354: 352/352, 99.4% |
| `cause_primary` | `det` | 587 | 527 | 60 | 503 | 95.4% | 85.7% | 90.3% [88.1%, 92.4%] | — |
| `cause_primary` | `leg4B+ext` | 587 | 527 | 60 | 503 | 95.4% | 85.7% | 90.3% [88.1%, 92.4%] | — |
| `cause_primary` | `4B_raw*` | 587 | 557 | 30 | 514 | 92.3% | 87.6% | 89.9% [87.3%, 92.3%] | — |
| `cause_primary` | `v2` | 587 | 546 | 41 | 522 | 95.6% | 88.9% | 92.1% [90.0%, 93.9%] | — |
| `origin_port` | `det` | 460 | 330 | 130 | 278 | 84.2% | 60.4% | 70.4% [66.3%, 74.3%] | 306: 278/283, 90.8% |
| `origin_port` | `leg4B+ext` | 460 | 332 | 128 | 278 | 83.7% | 60.4% | 70.2% [66.1%, 74.1%] | 306: 278/284, 90.8% |
| `origin_port` | `4B_raw*` | 460 | 343 | 117 | 234 | 68.2% | 50.9% | 58.3% [53.7%, 62.8%] | 306: 234/283, 76.5% |
| `origin_port` | `v2` | 460 | 336 | 124 | 282 | 83.9% | 61.3% | 70.9% [66.7%, 74.7%] | 306: 282/287, 92.2% |
| `build_city` | `det` | 538 | 98 | 440 | 68 | 69.4% | 12.6% | 21.4% [17.0%, 25.7%] | 121: 68/79, 56.2% |
| `build_city` | `leg4B+ext` | 538 | 98 | 440 | 68 | 69.4% | 12.6% | 21.4% [17.0%, 25.7%] | 121: 68/79, 56.2% |
| `build_city` | `v2` | 538 | 118 | 420 | 84 | 71.2% | 15.6% | 25.6% [21.0%, 30.0%] | 121: 84/97, 69.4% |
| `attacking_vessel` | `det` | 385 | 210 | 175 | 199 | 94.8% | 51.7% | 66.9% [62.1%, 71.2%] | 252: 199/199, 79.0% |
| `attacking_vessel` | `leg4B+ext` | 385 | 210 | 175 | 199 | 94.8% | 51.7% | 66.9% [62.1%, 71.2%] | 252: 199/199, 79.0% |
| `attacking_vessel` | `v2` | 385 | 281 | 104 | 241 | 85.8% | 62.6% | 72.4% [68.1%, 76.7%] | 252: 241/246, 95.6% |
| `lives_lost` | `det` | 532 | 155 | 377 | 112 | 72.3% | 21.1% | 32.6% [27.9%, 37.4%] | 156: 107/110, 68.6% |
| `lives_lost` | `leg4B+ext` | 532 | 155 | 377 | 112 | 72.3% | 21.1% | 32.6% [27.9%, 37.4%] | 156: 107/110, 68.6% |
| `lives_lost` | `v2` | 532 | 165 | 367 | 116 | 70.3% | 21.8% | 33.3% [28.7%, 37.8%] | 156: 111/114, 71.2% |
| `shipyard` | `det` | 578 | 279 | 299 | 40 | 14.3% | 6.9% | 9.3% [6.6%, 12.1%] | — |
| `shipyard` | `leg4B+ext` | 578 | 279 | 299 | 40 | 14.3% | 6.9% | 9.3% [6.6%, 12.1%] | — |
| `shipyard` | `v2` | 578 | 349 | 229 | 43 | 12.3% | 7.4% | 9.3% [6.7%, 12.0%] | — |
| `owner` | `det` | 608 | 320 | 288 | 22 | 6.9% | 3.6% | 4.7% [2.9%, 6.8%] | — |
| `owner` | `leg4B+ext` | 608 | 320 | 288 | 22 | 6.9% | 3.6% | 4.7% [2.9%, 6.8%] | — |
| `owner` | `v2` | 608 | 379 | 229 | 27 | 7.1% | 4.4% | 5.5% [3.6%, 7.5%] | — |

### 3.2. Modo enmascarado — variantes pre-registradas (sufijos legales, U-boats, causa 1ª/2ª)

| Campo | Sistema | `N_ref` | `N_pred` | `Abst.` | `Acuerdo` | `P_doc` | `R_doc` | `F1_doc` [IC95] | `in_text` (`N`: `A/P`, `R`) |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `shipyard_relaxed` | `det` | 578 | 279 | 299 | 140 | 50.2% | 24.2% | 32.7% [28.3%, 36.8%] | — |
| `shipyard_relaxed` | `leg4B+ext` | 578 | 279 | 299 | 140 | 50.2% | 24.2% | 32.7% [28.3%, 36.8%] | — |
| `shipyard_relaxed` | `v2` | 578 | 349 | 229 | 170 | 48.7% | 29.4% | 36.7% [32.5%, 40.8%] | — |
| `owner_relaxed` | `det` | 608 | 320 | 288 | 145 | 45.3% | 23.8% | 31.2% [27.3%, 35.5%] | — |
| `owner_relaxed` | `leg4B+ext` | 608 | 320 | 288 | 145 | 45.3% | 23.8% | 31.2% [27.3%, 35.5%] | — |
| `owner_relaxed` | `v2` | 608 | 379 | 229 | 158 | 41.7% | 26.0% | 32.0% [28.0%, 36.3%] | — |
| `attacking_vessel_uboat_only` | `det` | 322 | 208 | 114 | 199 | 95.7% | 61.8% | 75.1% [70.5%, 79.3%] | 234: 199/199, 85.0% |
| `attacking_vessel_uboat_only` | `leg4B+ext` | 322 | 208 | 114 | 199 | 95.7% | 61.8% | 75.1% [70.5%, 79.3%] | 234: 199/199, 85.0% |
| `attacking_vessel_uboat_only` | `v2` | 322 | 245 | 77 | 230 | 93.9% | 71.4% | 81.1% [77.1%, 84.8%] | 234: 230/231, 98.3% |
| `cause_primary_or_secondary` | `det` | 587 | 527 | 60 | 506 | 96.0% | 86.2% | 90.8% [88.7%, 92.9%] | — |
| `cause_primary_or_secondary` | `leg4B+ext` | 587 | 527 | 60 | 506 | 96.0% | 86.2% | 90.8% [88.7%, 92.9%] | — |
| `cause_primary_or_secondary` | `4B_raw*` | 587 | 557 | 30 | 514 | 92.3% | 87.6% | 89.9% [87.3%, 92.3%] | — |
| `cause_primary_or_secondary` | `v2` | 587 | 546 | 41 | 526 | 96.3% | 89.6% | 92.9% [90.9%, 94.5%] | — |

### 3.3. Bootstrap pareado por narración — Auckland primario (`masked`, `all_ref`)

| Par (`B − A`) | Campo | `N_ref` (`G_ref`) | `B_only / A_only` | `ΔP_doc` [IC95 pp] | `ΔR_doc` [IC95 pp] | `ΔF1_doc` [IC95 pp] | `p_F1` |
|---|---|---:|---:|---|---|---|---:|
| `leg4B+ext − det` | `year_built` | 611 (603) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `cause_primary` | 587 (576) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `origin_port` | 460 (456) | +0 / -0 | -0.5 pp [-1.3, +0.0] | +0.0 pp [+0.0, +0.0] | -0.2 pp [-0.5, +0.0] | 0.287 |
| `leg4B+ext − det` | `build_city` | 538 (530) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `attacking_vessel` | 385 (380) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `lives_lost` | 532 (523) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `shipyard` | 578 (570) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `owner` | 608 (599) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `shipyard_relaxed` | 578 (570) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `owner_relaxed` | 608 (599) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `4B_raw* − det` | `year_built` | 611 (603) | +1 / -14 | -1.3 pp [-2.3, -0.4] | -2.1 pp [-3.4, -1.0] | -2.0 pp [-3.1, -1.0] | 0.0005 |
| `4B_raw* − det` | `cause_primary` | 587 (576) | +46 / -35 | -3.2 pp [-5.3, -1.0] | +1.9 pp [-2.0, +5.4] | -0.4 pp [-3.0, +2.0] | 0.780 |
| `4B_raw* − det` | `origin_port` | 460 (456) | +10 / -54 | -16.0 pp [-19.9, -12.1] | -9.6 pp [-13.0, -6.5] | -12.1 pp [-15.6, -8.9] | 0.0005 |
| `v2 − det` | `year_built` | 611 (603) | +0 / -0 | -0.7 pp [-1.6, +0.0] | +0.0 pp [+0.0, +0.0] | -0.2 pp [-0.5, +0.0] | 0.114 |
| `v2 − det` | `cause_primary` | 587 (576) | +19 / -0 | +0.2 pp [+0.1, +0.3] | +3.2 pp [+1.9, +4.6] | +1.8 pp [+1.0, +2.6] | 0.0005 |
| `v2 − det` | `origin_port` | 460 (456) | +4 / -0 | -0.3 pp [-1.4, +0.7] | +0.9 pp [+0.2, +1.7] | +0.5 pp [-0.2, +1.3] | 0.234 |
| `v2 − det` | `build_city` | 538 (530) | +16 / -0 | +1.8 pp [-1.8, +5.4] | +3.0 pp [+1.6, +4.5] | +4.2 pp [+2.2, +6.4] | 0.0005 |
| `v2 − det` | `attacking_vessel` | 385 (380) | +42 / -0 | -9.0 pp [-12.8, -5.6] | +10.9 pp [+8.0, +14.2] | +5.5 pp [+2.7, +8.5] | 0.0005 |
| `v2 − det` | `lives_lost` | 532 (523) | +4 / -0 | -2.0 pp [-4.3, +0.1] | +0.8 pp [+0.2, +1.5] | +0.7 pp [-0.2, +1.8] | 0.148 |
| `v2 − det` | `shipyard` | 578 (570) | +4 / -1 | -2.0 pp [-3.7, -0.4] | +0.5 pp [-0.2, +1.4] | -0.1 pp [-1.0, +1.0] | 0.892 |
| `v2 − det` | `owner` | 608 (599) | +5 / -0 | +0.2 pp [-0.9, +1.6] | +0.8 pp [+0.2, +1.6] | +0.7 pp [-0.0, +1.7] | 0.072 |
| `v2 − det` | `shipyard_relaxed` | 578 (570) | +31 / -1 | -1.5 pp [-4.3, +1.2] | +5.2 pp [+3.4, +7.2] | +4.0 pp [+2.0, +6.2] | 0.0005 |
| `v2 − det` | `owner_relaxed` | 608 (599) | +14 / -1 | -3.6 pp [-5.7, -1.5] | +2.1 pp [+1.0, +3.5] | +0.8 pp [-0.6, +2.3] | 0.262 |
| `v2 − leg4B+ext` | `year_built` | 611 (603) | +0 / -0 | -0.7 pp [-1.6, +0.0] | +0.0 pp [+0.0, +0.0] | -0.2 pp [-0.5, +0.0] | 0.114 |
| `v2 − leg4B+ext` | `cause_primary` | 587 (576) | +19 / -0 | +0.2 pp [+0.1, +0.3] | +3.2 pp [+1.9, +4.6] | +1.8 pp [+1.0, +2.6] | 0.0005 |
| `v2 − leg4B+ext` | `origin_port` | 460 (456) | +4 / -0 | +0.2 pp [-0.8, +1.2] | +0.9 pp [+0.2, +1.7] | +0.7 pp [-0.1, +1.5] | 0.119 |
| `v2 − leg4B+ext` | `build_city` | 538 (530) | +16 / -0 | +1.8 pp [-1.8, +5.4] | +3.0 pp [+1.6, +4.5] | +4.2 pp [+2.2, +6.4] | 0.0005 |
| `v2 − leg4B+ext` | `attacking_vessel` | 385 (380) | +42 / -0 | -9.0 pp [-12.8, -5.6] | +10.9 pp [+8.0, +14.2] | +5.5 pp [+2.7, +8.5] | 0.0005 |
| `v2 − leg4B+ext` | `lives_lost` | 532 (523) | +4 / -0 | -2.0 pp [-4.3, +0.1] | +0.8 pp [+0.2, +1.5] | +0.7 pp [-0.2, +1.8] | 0.148 |
| `v2 − leg4B+ext` | `shipyard` | 578 (570) | +4 / -1 | -2.0 pp [-3.7, -0.4] | +0.5 pp [-0.2, +1.4] | -0.1 pp [-1.0, +1.0] | 0.892 |
| `v2 − leg4B+ext` | `owner` | 608 (599) | +5 / -0 | +0.2 pp [-0.9, +1.6] | +0.8 pp [+0.2, +1.6] | +0.7 pp [-0.0, +1.7] | 0.072 |
| `v2 − leg4B+ext` | `shipyard_relaxed` | 578 (570) | +31 / -1 | -1.5 pp [-4.3, +1.2] | +5.2 pp [+3.4, +7.2] | +4.0 pp [+2.0, +6.2] | 0.0005 |
| `v2 − leg4B+ext` | `owner_relaxed` | 608 (599) | +14 / -1 | -3.6 pp [-5.7, -1.5] | +2.1 pp [+1.0, +3.5] | +0.8 pp [-0.6, +2.3] | 0.262 |
| `v2 − 4B_raw*` | `year_built` | 611 (603) | +14 / -1 | +0.6 pp [+0.2, +1.2] | +2.1 pp [+1.0, +3.4] | +1.8 pp [+0.8, +2.8] | 0.0005 |
| `v2 − 4B_raw*` | `cause_primary` | 587 (576) | +39 / -31 | +3.3 pp [+1.2, +5.4] | +1.4 pp [-1.9, +5.1] | +2.3 pp [-0.1, +4.8] | 0.061 |
| `v2 − 4B_raw*` | `origin_port` | 460 (456) | +56 / -8 | +15.7 pp [+11.8, +19.6] | +10.4 pp [+7.3, +13.9] | +12.6 pp [+9.3, +15.9] | 0.0005 |

### 3.4. Bootstrap pareado por narración — Auckland primario (`masked`, `in_text`)

| Par (`B − A`) | Campo | `N_ref` (`G_ref`) | `B_only / A_only` | `ΔP_doc` [IC95 pp] | `ΔR_doc` [IC95 pp] | `ΔF1_doc` [IC95 pp] | `p_F1` |
|---|---|---:|---:|---|---|---|---:|
| `leg4B+ext − det` | `year_built` | 354 (354) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `origin_port` | 306 (306) | +0 / -0 | -0.3 pp [-1.1, +0.0] | +0.0 pp [+0.0, +0.0] | -0.2 pp [-0.5, +0.0] | 0.760 |
| `leg4B+ext − det` | `build_city` | 121 (121) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `attacking_vessel` | 252 (248) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `lives_lost` | 156 (156) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `4B_raw* − det` | `year_built` | 354 (354) | +1 / -14 | +0.0 pp [+0.0, +0.0] | -3.7 pp [-5.8, -1.6] | -1.9 pp [-3.0, -0.8] | 0.0005 |
| `4B_raw* − det` | `origin_port` | 306 (306) | +10 / -54 | -15.5 pp [-20.0, -11.4] | -14.4 pp [-19.5, -9.9] | -14.9 pp [-19.4, -10.9] | 0.0005 |
| `v2 − det` | `year_built` | 354 (354) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `origin_port` | 306 (306) | +4 / -0 | +0.0 pp [-1.0, +1.0] | +1.3 pp [+0.3, +2.6] | +0.7 pp [-0.1, +1.7] | 0.081 |
| `v2 − det` | `build_city` | 121 (121) | +16 / -0 | +0.5 pp [-2.9, +3.4] | +13.2 pp [+7.5, +19.6] | +9.1 pp [+4.6, +14.2] | 0.0005 |
| `v2 − det` | `attacking_vessel` | 252 (248) | +42 / -0 | -2.0 pp [-3.9, -0.4] | +16.7 pp [+12.2, +21.5] | +8.5 pp [+5.7, +11.7] | 0.0005 |
| `v2 − det` | `lives_lost` | 156 (156) | +4 / -0 | +0.1 pp [+0.0, +0.3] | +2.6 pp [+0.6, +5.3] | +1.8 pp [+0.4, +3.8] | 0.040 |
| `v2 − leg4B+ext` | `year_built` | 354 (354) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − leg4B+ext` | `origin_port` | 306 (306) | +4 / -0 | +0.4 pp [-0.7, +1.5] | +1.3 pp [+0.3, +2.6] | +0.9 pp [-0.1, +2.0] | 0.071 |
| `v2 − leg4B+ext` | `build_city` | 121 (121) | +16 / -0 | +0.5 pp [-2.9, +3.4] | +13.2 pp [+7.5, +19.6] | +9.1 pp [+4.6, +14.2] | 0.0005 |
| `v2 − leg4B+ext` | `attacking_vessel` | 252 (248) | +42 / -0 | -2.0 pp [-3.9, -0.4] | +16.7 pp [+12.2, +21.5] | +8.5 pp [+5.7, +11.7] | 0.0005 |
| `v2 − leg4B+ext` | `lives_lost` | 156 (156) | +4 / -0 | +0.1 pp [+0.0, +0.3] | +2.6 pp [+0.6, +5.3] | +1.8 pp [+0.4, +3.8] | 0.040 |
| `v2 − 4B_raw*` | `year_built` | 354 (354) | +14 / -1 | +0.0 pp [+0.0, +0.0] | +3.7 pp [+1.6, +5.8] | +1.9 pp [+0.8, +3.0] | 0.0005 |
| `v2 − 4B_raw*` | `origin_port` | 306 (306) | +56 / -8 | +15.6 pp [+11.4, +20.0] | +15.7 pp [+11.1, +20.6] | +15.7 pp [+11.6, +20.0] | 0.0005 |

### 3.5. Modo no enmascarado (`unmasked`, con 5 columnas estructuradas UKHO) — separado

*`4B_raw*` no recibe columnas estructuradas (solo narrativa) y se omite aquí.*

| Campo | Sistema | `N_ref` | `N_pred` | `Abst.` | `Acuerdo` | `P_doc` | `R_doc` | `F1_doc` [IC95] |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `year_built` | `det` | 611 | 386 | 225 | 352 | 91.2% | 57.6% | 70.6% [66.7%, 74.1%] |
| `year_built` | `leg4B+ext` | 611 | 386 | 225 | 352 | 91.2% | 57.6% | 70.6% [66.7%, 74.1%] |
| `year_built` | `v2` | 611 | 389 | 222 | 352 | 90.5% | 57.6% | 70.4% [66.5%, 73.9%] |
| `cause_primary` | `det` | 587 | 527 | 60 | 503 | 95.4% | 85.7% | 90.3% [88.1%, 92.4%] |
| `cause_primary` | `leg4B+ext` | 587 | 527 | 60 | 503 | 95.4% | 85.7% | 90.3% [88.1%, 92.4%] |
| `cause_primary` | `v2` | 587 | 546 | 41 | 522 | 95.6% | 88.9% | 92.1% [90.0%, 93.9%] |
| `origin_port` | `det` | 460 | 330 | 130 | 278 | 84.2% | 60.4% | 70.4% [66.3%, 74.3%] |
| `origin_port` | `leg4B+ext` | 460 | 332 | 128 | 278 | 83.7% | 60.4% | 70.2% [66.1%, 74.1%] |
| `origin_port` | `v2` | 460 | 336 | 124 | 282 | 83.9% | 61.3% | 70.9% [66.7%, 74.7%] |
| `build_city` | `det` | 538 | 98 | 440 | 68 | 69.4% | 12.6% | 21.4% [17.0%, 25.7%] |
| `build_city` | `leg4B+ext` | 538 | 98 | 440 | 68 | 69.4% | 12.6% | 21.4% [17.0%, 25.7%] |
| `build_city` | `v2` | 538 | 118 | 420 | 84 | 71.2% | 15.6% | 25.6% [21.0%, 30.0%] |
| `attacking_vessel` | `det` | 385 | 210 | 175 | 199 | 94.8% | 51.7% | 66.9% [62.1%, 71.2%] |
| `attacking_vessel` | `leg4B+ext` | 385 | 210 | 175 | 199 | 94.8% | 51.7% | 66.9% [62.1%, 71.2%] |
| `attacking_vessel` | `v2` | 385 | 281 | 104 | 241 | 85.8% | 62.6% | 72.4% [68.1%, 76.7%] |
| `lives_lost` | `det` | 532 | 155 | 377 | 112 | 72.3% | 21.1% | 32.6% [27.9%, 37.4%] |
| `lives_lost` | `leg4B+ext` | 532 | 155 | 377 | 112 | 72.3% | 21.1% | 32.6% [27.9%, 37.4%] |
| `lives_lost` | `v2` | 532 | 165 | 367 | 116 | 70.3% | 21.8% | 33.3% [28.7%, 37.8%] |
| `shipyard` | `det` | 578 | 279 | 299 | 40 | 14.3% | 6.9% | 9.3% [6.6%, 12.1%] |
| `shipyard` | `leg4B+ext` | 578 | 279 | 299 | 40 | 14.3% | 6.9% | 9.3% [6.6%, 12.1%] |
| `shipyard` | `v2` | 578 | 349 | 229 | 43 | 12.3% | 7.4% | 9.3% [6.7%, 12.0%] |
| `owner` | `det` | 608 | 320 | 288 | 22 | 6.9% | 3.6% | 4.7% [2.9%, 6.8%] |
| `owner` | `leg4B+ext` | 608 | 320 | 288 | 22 | 6.9% | 3.6% | 4.7% [2.9%, 6.8%] |
| `owner` | `v2` | 608 | 379 | 229 | 27 | 7.1% | 4.4% | 5.5% [3.6%, 7.5%] |

**Cambios de predicción `unmasked` vs. `masked` (sobre los 15 campos v1, `n = 683`):**

- `det`: `cargo_category`: 305, `ppw_risk_proxy`: 595, `propulsion_type`: 268
- `leg4B+ext`: `cargo_category`: 305, `ppw_risk_proxy`: 595, `propulsion_type`: 268
- `v2`: `cargo_category`: 294, `ppw_risk_proxy`: 582, `propulsion_type`: 259

**Bootstrap pareado por narración — Auckland primario (`unmasked`, `all_ref`):**

| Par (`B − A`) | Campo | `N_ref` (`G_ref`) | `B_only / A_only` | `ΔP_doc` [IC95 pp] | `ΔR_doc` [IC95 pp] | `ΔF1_doc` [IC95 pp] | `p_F1` |
|---|---|---:|---:|---|---|---|---:|
| `leg4B+ext − det` | `year_built` | 611 (603) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `cause_primary` | 587 (576) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `origin_port` | 460 (456) | +0 / -0 | -0.5 pp [-1.3, +0.0] | +0.0 pp [+0.0, +0.0] | -0.2 pp [-0.5, +0.0] | 0.287 |
| `leg4B+ext − det` | `build_city` | 538 (530) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `attacking_vessel` | 385 (380) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `lives_lost` | 532 (523) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `shipyard` | 578 (570) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `owner` | 608 (599) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `shipyard_relaxed` | 578 (570) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `owner_relaxed` | 608 (599) | +0 / -0 | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `year_built` | 611 (603) | +0 / -0 | -0.7 pp [-1.6, +0.0] | +0.0 pp [+0.0, +0.0] | -0.2 pp [-0.5, +0.0] | 0.114 |
| `v2 − det` | `cause_primary` | 587 (576) | +19 / -0 | +0.2 pp [+0.1, +0.3] | +3.2 pp [+1.9, +4.6] | +1.8 pp [+1.0, +2.6] | 0.0005 |
| `v2 − det` | `origin_port` | 460 (456) | +4 / -0 | -0.3 pp [-1.4, +0.7] | +0.9 pp [+0.2, +1.7] | +0.5 pp [-0.2, +1.3] | 0.234 |
| `v2 − det` | `build_city` | 538 (530) | +16 / -0 | +1.8 pp [-1.8, +5.4] | +3.0 pp [+1.6, +4.5] | +4.2 pp [+2.2, +6.4] | 0.0005 |
| `v2 − det` | `attacking_vessel` | 385 (380) | +42 / -0 | -9.0 pp [-12.8, -5.6] | +10.9 pp [+8.0, +14.2] | +5.5 pp [+2.7, +8.5] | 0.0005 |
| `v2 − det` | `lives_lost` | 532 (523) | +4 / -0 | -2.0 pp [-4.3, +0.1] | +0.8 pp [+0.2, +1.5] | +0.7 pp [-0.2, +1.8] | 0.148 |
| `v2 − det` | `shipyard` | 578 (570) | +4 / -1 | -2.0 pp [-3.7, -0.4] | +0.5 pp [-0.2, +1.4] | -0.1 pp [-1.0, +1.0] | 0.892 |
| `v2 − det` | `owner` | 608 (599) | +5 / -0 | +0.2 pp [-0.9, +1.6] | +0.8 pp [+0.2, +1.6] | +0.7 pp [-0.0, +1.7] | 0.072 |
| `v2 − det` | `shipyard_relaxed` | 578 (570) | +31 / -1 | -1.5 pp [-4.3, +1.2] | +5.2 pp [+3.4, +7.2] | +4.0 pp [+2.0, +6.2] | 0.0005 |
| `v2 − det` | `owner_relaxed` | 608 (599) | +14 / -1 | -3.6 pp [-5.7, -1.5] | +2.1 pp [+1.0, +3.5] | +0.8 pp [-0.6, +2.3] | 0.262 |
| `v2 − leg4B+ext` | `year_built` | 611 (603) | +0 / -0 | -0.7 pp [-1.6, +0.0] | +0.0 pp [+0.0, +0.0] | -0.2 pp [-0.5, +0.0] | 0.114 |
| `v2 − leg4B+ext` | `cause_primary` | 587 (576) | +19 / -0 | +0.2 pp [+0.1, +0.3] | +3.2 pp [+1.9, +4.6] | +1.8 pp [+1.0, +2.6] | 0.0005 |
| `v2 − leg4B+ext` | `origin_port` | 460 (456) | +4 / -0 | +0.2 pp [-0.8, +1.2] | +0.9 pp [+0.2, +1.7] | +0.7 pp [-0.1, +1.5] | 0.119 |
| `v2 − leg4B+ext` | `build_city` | 538 (530) | +16 / -0 | +1.8 pp [-1.8, +5.4] | +3.0 pp [+1.6, +4.5] | +4.2 pp [+2.2, +6.4] | 0.0005 |
| `v2 − leg4B+ext` | `attacking_vessel` | 385 (380) | +42 / -0 | -9.0 pp [-12.8, -5.6] | +10.9 pp [+8.0, +14.2] | +5.5 pp [+2.7, +8.5] | 0.0005 |
| `v2 − leg4B+ext` | `lives_lost` | 532 (523) | +4 / -0 | -2.0 pp [-4.3, +0.1] | +0.8 pp [+0.2, +1.5] | +0.7 pp [-0.2, +1.8] | 0.148 |
| `v2 − leg4B+ext` | `shipyard` | 578 (570) | +4 / -1 | -2.0 pp [-3.7, -0.4] | +0.5 pp [-0.2, +1.4] | -0.1 pp [-1.0, +1.0] | 0.892 |
| `v2 − leg4B+ext` | `owner` | 608 (599) | +5 / -0 | +0.2 pp [-0.9, +1.6] | +0.8 pp [+0.2, +1.6] | +0.7 pp [-0.0, +1.7] | 0.072 |
| `v2 − leg4B+ext` | `shipyard_relaxed` | 578 (570) | +31 / -1 | -1.5 pp [-4.3, +1.2] | +5.2 pp [+3.4, +7.2] | +4.0 pp [+2.0, +6.2] | 0.0005 |
| `v2 − leg4B+ext` | `owner_relaxed` | 608 (599) | +14 / -1 | -3.6 pp [-5.7, -1.5] | +2.1 pp [+1.0, +3.5] | +0.8 pp [-0.6, +2.3] | 0.262 |

### 3.6. Sensibilidades de cohorte Auckland (`masked`, `F1_doc`)

| Cohorte (`n` / `G`) | Sistema | `year_built` | `cause_primary` | `origin_port` | `build_city` | `attacking_vessel` | `lives_lost` | `shipyard_rel` | `owner_rel` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `primary_strict_ukho_admitted_exact_date` (683/671) | `det` | 70.6% | 90.3% | 70.4% | 21.4% | 66.9% | 32.6% | 32.7% | 31.2% |
| `primary_strict_ukho_admitted_exact_date` (683/671) | `leg4B+ext` | 70.6% | 90.3% | 70.2% | 21.4% | 66.9% | 32.6% | 32.7% | 31.2% |
| `primary_strict_ukho_admitted_exact_date` (683/671) | `v2` | 70.4% | 92.1% | 70.9% | 25.6% | 72.4% | 33.3% | 36.7% | 32.0% |
| `ultra_clean_no_style_no_idqual` (565/553) | `det` | 70.3% | 91.0% | 68.0% | 19.4% | 67.0% | 31.2% | 30.9% | 33.1% |
| `ultra_clean_no_style_no_idqual` (565/553) | `leg4B+ext` | 70.3% | 91.0% | 67.8% | 19.4% | 67.0% | 31.2% | 30.9% | 33.1% |
| `ultra_clean_no_style_no_idqual` (565/553) | `v2` | 70.1% | 92.7% | 68.6% | 23.9% | 72.7% | 32.1% | 35.4% | 33.9% |
| `unique_narrative_hash` (671/671) | `det` | 71.3% | 90.1% | 70.8% | 21.7% | 66.4% | 33.1% | 33.1% | 31.6% |
| `unique_narrative_hash` (671/671) | `leg4B+ext` | 71.3% | 90.1% | 70.6% | 21.7% | 66.4% | 33.1% | 33.1% | 31.6% |
| `unique_narrative_hash` (671/671) | `v2` | 71.1% | 92.0% | 71.3% | 26.0% | 72.1% | 33.8% | 37.1% | 32.3% |
| `ukho_all_observations_exact_date` (782/755) | `det` | 70.7% | 89.3% | 68.5% | 20.6% | 65.3% | 32.0% | 31.7% | 30.6% |
| `ukho_all_observations_exact_date` (782/755) | `leg4B+ext` | 70.7% | 89.3% | 68.4% | 20.6% | 65.3% | 32.0% | 31.7% | 30.6% |
| `ukho_all_observations_exact_date` (782/755) | `v2` | 70.5% | 91.1% | 69.0% | 25.2% | 70.9% | 33.0% | 35.7% | 31.5% |
| `ukho_admitted_date_pm1d` (768/751) | `det` | 70.8% | 89.9% | 70.0% | 21.3% | 66.8% | 31.5% | 31.2% | 31.3% |
| `ukho_admitted_date_pm1d` (768/751) | `leg4B+ext` | 70.8% | 89.9% | 69.9% | 21.3% | 66.8% | 31.5% | 31.2% | 31.3% |
| `ukho_admitted_date_pm1d` (768/751) | `v2` | 70.6% | 91.7% | 70.8% | 25.4% | 71.7% | 32.4% | 34.9% | 31.9% |

## 4. NOAA AWOIS × NOAA RULET 2013 limpio (`n = 16`, `15` narrativas únicas)

*Soporte muy pequeño (`n = 16`); los IC 95 % con pocas predicciones son amplios o parcialmente indefinidos. En `ppw_risk_proxy` los 16 buques son prioritarios positivos (`P_doc = 100 %` por construcción cuando marca ≥1; ver Sección 5 para `FPR`, precisión y `F1` binarios con Apéndice A).*

### 4.1. Modo enmascarado (`masked`, solo narrativa)

| Campo | Sistema | `N_ref` | `N_pred` | `Abst.` | `Acuerdo` | `P_doc` | `R_doc` | `F1_doc` [IC95] | `in_text` (`N`: `A/P`, `R`) |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `year_built` | `det` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/0, 0.0% |
| `year_built` | `leg4B+ext` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/0, 0.0% |
| `year_built` | `4B_raw*` | 15 | 1 | 14 | 1 | 100.0% | 6.7% | 12.5% [0.0%, 35.3%] | 1: 1/1, 100.0% |
| `year_built` | `v2` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/0, 0.0% |
| `cause_primary` | `det` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `cause_primary` | `leg4B+ext` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `cause_primary` | `4B_raw*` | 15 | 7 | 8 | 0 | 0.0% | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `cause_primary` | `v2` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `propulsion_type` | `det` | 15 | 1 | 14 | 1 | 100.0% | 6.7% | 12.5% [0.0%, 33.3%] | 4: 1/1, 25.0% |
| `propulsion_type` | `leg4B+ext` | 15 | 1 | 14 | 1 | 100.0% | 6.7% | 12.5% [0.0%, 33.3%] | 4: 1/1, 25.0% |
| `propulsion_type` | `4B_raw*` | 15 | 1 | 14 | 1 | 100.0% | 6.7% | 12.5% [0.0%, 33.3%] | 4: 0/0, 0.0% |
| `propulsion_type` | `v2` | 15 | 1 | 14 | 1 | 100.0% | 6.7% | 12.5% [0.0%, 33.3%] | 4: 1/1, 25.0% |
| `origin_port` | `det` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/0, 0.0% |
| `origin_port` | `leg4B+ext` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/0, 0.0% |
| `origin_port` | `4B_raw*` | 11 | 1 | 10 | 0 | 0.0% | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/1, 0.0% |
| `origin_port` | `v2` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/0, 0.0% |
| `destination_port` | `det` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 0: 0/0, — |
| `destination_port` | `leg4B+ext` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 0: 0/0, — |
| `destination_port` | `4B_raw*` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 0: 0/0, — |
| `destination_port` | `v2` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 0: 0/0, — |
| `build_city` | `det` | 10 | 0 | 10 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/0, 0.0% |
| `build_city` | `leg4B+ext` | 10 | 0 | 10 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | 1: 0/0, 0.0% |
| `build_city` | `v2` | 10 | 1 | 9 | 1 | 100.0% | 10.0% | 18.2% [0.0%, 50.0%] | 1: 1/1, 100.0% |
| `shipyard` | `det` | 14 | 0 | 14 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `shipyard` | `leg4B+ext` | 14 | 0 | 14 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `shipyard` | `v2` | 14 | 1 | 13 | 0 | 0.0% | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `owner` | `det` | 16 | 0 | 16 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `owner` | `leg4B+ext` | 16 | 0 | 16 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `owner` | `v2` | 16 | 0 | 16 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] | — |
| `ppw_risk_proxy` | `det` | 16 | 1 | 15 | 1 | 100.0% | 6.2% | 11.8% [0.0%, 33.3%] | — |
| `ppw_risk_proxy` | `leg4B+ext` | 16 | 1 | 15 | 1 | 100.0% | 6.2% | 11.8% [0.0%, 33.3%] | — |
| `ppw_risk_proxy` | `v2` | 16 | 3 | 13 | 3 | 100.0% | 18.8% | 31.6% [0.0%, 57.1%] | — |

### 4.2. Bootstrap pareado por narración — RULET AWOIS (`masked`, `all_ref`)

| Par (`B − A`) | Campo | `N_ref` (`G_ref`) | `B_only / A_only` | `ΔP_doc` [IC95 pp] | `ΔR_doc` [IC95 pp] | `ΔF1_doc` [IC95 pp] | `p_F1` |
|---|---|---:|---:|---|---|---|---:|
| `leg4B+ext − det` | `year_built` | 15 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `cause_primary` | 15 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `propulsion_type` | 15 (15) | +0 / -0 | +0.0 pp [+0.0, +0.0] (1271/2000) | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `origin_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `destination_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `build_city` | 10 (9) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `shipyard` | 14 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `owner` | 16 (15) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `leg4B+ext − det` | `ppw_risk_proxy` | 16 (15) | +0 / -0 | +0.0 pp [+0.0, +0.0] (1298/2000) | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `4B_raw* − det` | `year_built` | 15 (14) | +1 / -0 | — | +6.7 pp [+0.0, +21.4] | +12.5 pp [+0.0, +35.3] | 0.701 |
| `4B_raw* − det` | `cause_primary` | 15 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `4B_raw* − det` | `propulsion_type` | 15 (15) | +1 / -1 | +0.0 pp [+0.0, +0.0] (800/2000) | +0.0 pp [-20.0, +20.0] | +0.0 pp [-33.3, +33.3] | 1.000 |
| `4B_raw* − det` | `origin_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `4B_raw* − det` | `destination_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `year_built` | 15 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `cause_primary` | 15 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `propulsion_type` | 15 (15) | +0 / -0 | +0.0 pp [+0.0, +0.0] (1271/2000) | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `origin_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `destination_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `build_city` | 10 (9) | +1 / -0 | — | +10.0 pp [+0.0, +33.3] | +18.2 pp [+0.0, +50.0] | 0.701 |
| `v2 − det` | `shipyard` | 14 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `owner` | 16 (15) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − det` | `ppw_risk_proxy` | 16 (15) | +2 / -0 | +0.0 pp [+0.0, +0.0] (1298/2000) | +12.5 pp [+0.0, +31.2] | +19.8 pp [+0.0, +44.6] | 0.242 |
| `v2 − leg4B+ext` | `year_built` | 15 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − leg4B+ext` | `cause_primary` | 15 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − leg4B+ext` | `propulsion_type` | 15 (15) | +0 / -0 | +0.0 pp [+0.0, +0.0] (1271/2000) | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − leg4B+ext` | `origin_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − leg4B+ext` | `destination_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − leg4B+ext` | `build_city` | 10 (9) | +1 / -0 | — | +10.0 pp [+0.0, +33.3] | +18.2 pp [+0.0, +50.0] | 0.701 |
| `v2 − leg4B+ext` | `shipyard` | 14 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − leg4B+ext` | `owner` | 16 (15) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − leg4B+ext` | `ppw_risk_proxy` | 16 (15) | +2 / -0 | +0.0 pp [+0.0, +0.0] (1298/2000) | +12.5 pp [+0.0, +31.2] | +19.8 pp [+0.0, +44.6] | 0.242 |
| `v2 − 4B_raw*` | `year_built` | 15 (14) | +0 / -1 | — | -6.7 pp [-21.4, +0.0] | -12.5 pp [-35.3, +0.0] | 0.701 |
| `v2 − 4B_raw*` | `cause_primary` | 15 (14) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − 4B_raw*` | `propulsion_type` | 15 (15) | +1 / -1 | +0.0 pp [+0.0, +0.0] (800/2000) | +0.0 pp [-20.0, +20.0] | +0.0 pp [-33.3, +33.3] | 1.000 |
| `v2 − 4B_raw*` | `origin_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `v2 − 4B_raw*` | `destination_port` | 11 (11) | +0 / -0 | — | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |

### 4.3. Modo no enmascarado (`unmasked`, con columnas estructuradas AWOIS) — separado

| Campo | Sistema | `N_ref` | `N_pred` | `Abst.` | `Acuerdo` | `P_doc` | `R_doc` | `F1_doc` [IC95] |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `year_built` | `det` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `year_built` | `leg4B+ext` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `year_built` | `v2` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `cause_primary` | `det` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `cause_primary` | `leg4B+ext` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `cause_primary` | `v2` | 15 | 0 | 15 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `propulsion_type` | `det` | 15 | 1 | 14 | 1 | 100.0% | 6.7% | 12.5% [0.0%, 33.3%] |
| `propulsion_type` | `leg4B+ext` | 15 | 1 | 14 | 1 | 100.0% | 6.7% | 12.5% [0.0%, 33.3%] |
| `propulsion_type` | `v2` | 15 | 1 | 14 | 1 | 100.0% | 6.7% | 12.5% [0.0%, 33.3%] |
| `origin_port` | `det` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `origin_port` | `leg4B+ext` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `origin_port` | `v2` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `destination_port` | `det` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `destination_port` | `leg4B+ext` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `destination_port` | `v2` | 11 | 0 | 11 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `build_city` | `det` | 10 | 0 | 10 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `build_city` | `leg4B+ext` | 10 | 0 | 10 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `build_city` | `v2` | 10 | 1 | 9 | 1 | 100.0% | 10.0% | 18.2% [0.0%, 50.0%] |
| `shipyard` | `det` | 14 | 0 | 14 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `shipyard` | `leg4B+ext` | 14 | 0 | 14 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `shipyard` | `v2` | 14 | 1 | 13 | 0 | 0.0% | 0.0% | 0.0% [0.0%, 0.0%] |
| `owner` | `det` | 16 | 0 | 16 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `owner` | `leg4B+ext` | 16 | 0 | 16 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `owner` | `v2` | 16 | 0 | 16 | 0 | — | 0.0% | 0.0% [0.0%, 0.0%] |
| `ppw_risk_proxy` | `det` | 16 | 1 | 15 | 1 | 100.0% | 6.2% | 11.8% [0.0%, 33.3%] |
| `ppw_risk_proxy` | `leg4B+ext` | 16 | 1 | 15 | 1 | 100.0% | 6.2% | 11.8% [0.0%, 33.3%] |
| `ppw_risk_proxy` | `v2` | 16 | 3 | 13 | 3 | 100.0% | 18.8% | 31.6% [0.0%, 57.1%] |

- Cambios `unmasked` vs. `masked` (`det`): 0 cambios
- Cambios `unmasked` vs. `masked` (`leg4B+ext`): 0 cambios
- Cambios `unmasked` vs. `masked` (`v2`): 0 cambios

## 5. Evaluación PPW (`ppw_risk_proxy`) — NOAA RULET 2013 y diagnóstico estructural UKHO

*La precisión binaria PPW depende de la proporción de positivos/negativos enlazados en RULET, no de la prevalencia poblacional. Se separa `appendix_a_structural_only` (`structural_coal_powered` + `structural_non_ppw_other`) porque ningún proxy previo al hundimiento observa demoliciones, remediación o exclusiones administrativas.*

### 5.1. Tasas por estrato en AWOIS (y UKHO) — `masked` vs. `unmasked`

| Fuente | Modo | Sistema | `clean_36` (`R`) | `excl_51` (`R`*) | `master_87` (`R`) | `AppA_all` (`FPR`) | `AppA_coal` | `AppA_struct` | `AppA_post` | `AppA_admin` | Clúster `master_87` |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `AWOIS` | `masked` | `det` | 1/16 (6.2%) | 17/30 (56.7%) | 18/46 (39.1%) | 20/182 (11.0%) | 0/43 (0.0%) | 0/48 (0.0%) | 17/78 (21.8%) | 3/13 (23.1%) | 18/46 (39.1%) |
| `AWOIS` | `masked` | `leg4B+ext` | 1/16 (6.2%) | 17/30 (56.7%) | 18/46 (39.1%) | 20/182 (11.0%) | 0/43 (0.0%) | 0/48 (0.0%) | 17/78 (21.8%) | 3/13 (23.1%) | 18/46 (39.1%) |
| `AWOIS` | `masked` | `v2` | 3/16 (18.8%) | 19/30 (63.3%) | 22/46 (47.8%) | 24/182 (13.2%) | 0/43 (0.0%) | 0/48 (0.0%) | 21/78 (26.9%) | 3/13 (23.1%) | 22/46 (47.8%) |
| `AWOIS` | `unmasked` | `det` | 1/16 (6.2%) | 17/30 (56.7%) | 18/46 (39.1%) | 20/182 (11.0%) | 0/43 (0.0%) | 0/48 (0.0%) | 17/78 (21.8%) | 3/13 (23.1%) | 18/46 (39.1%) |
| `AWOIS` | `unmasked` | `leg4B+ext` | 1/16 (6.2%) | 17/30 (56.7%) | 18/46 (39.1%) | 20/182 (11.0%) | 0/43 (0.0%) | 0/48 (0.0%) | 17/78 (21.8%) | 3/13 (23.1%) | 18/46 (39.1%) |
| `AWOIS` | `unmasked` | `v2` | 3/16 (18.8%) | 19/30 (63.3%) | 22/46 (47.8%) | 24/182 (13.2%) | 0/43 (0.0%) | 0/48 (0.0%) | 21/78 (26.9%) | 3/13 (23.1%) | 22/46 (47.8%) |
| `UKHO` | `masked` | `det` | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/2 (0.0%) | 0/0 (—) | 0/1 (0.0%) | 0/1 (0.0%) | 0/0 (—) | — |
| `UKHO` | `masked` | `leg4B+ext` | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/2 (0.0%) | 0/0 (—) | 0/1 (0.0%) | 0/1 (0.0%) | 0/0 (—) | — |
| `UKHO` | `masked` | `v2` | 0/0 (—) | 0/0 (—) | 0/0 (—) | 0/2 (0.0%) | 0/0 (—) | 0/1 (0.0%) | 0/1 (0.0%) | 0/0 (—) | — |
| `UKHO` | `unmasked` | `det` | 0/0 (—) | 0/0 (—) | 0/0 (—) | 1/2 (50.0%) | 0/0 (—) | 0/1 (0.0%) | 1/1 (100.0%) | 0/0 (—) | — |
| `UKHO` | `unmasked` | `leg4B+ext` | 0/0 (—) | 0/0 (—) | 0/0 (—) | 1/2 (50.0%) | 0/0 (—) | 0/1 (0.0%) | 1/1 (100.0%) | 0/0 (—) | — |
| `UKHO` | `unmasked` | `v2` | 0/0 (—) | 0/0 (—) | 0/0 (—) | 1/2 (50.0%) | 0/0 (—) | 0/1 (0.0%) | 1/1 (100.0%) | 0/0 (—) | — |

### 5.2. Métricas binarias PPW en AWOIS (Prioritarios vs. Apéndice A)

| Modo | Comparación (`Pos` vs. `Neg`) | Sistema | `G` (`comp.`) | `TP/FN/FP/TN` | `P` | `R` | `FPR` | `F1` [IC95] |
|---|---|---|---:|---:|---:|---:|---:|---|
| `masked` | `clean_36__vs__appendix_a_all` | `det` | 186 (1) | 1/15/20/162 | 4.8% | 6.2% | 11.0% | 5.4% [0.0%, 16.7%] |
| `masked` | `clean_36__vs__appendix_a_all` | `leg4B+ext` | 186 (1) | 1/15/20/162 | 4.8% | 6.2% | 11.0% | 5.4% [0.0%, 16.7%] |
| `masked` | `clean_36__vs__appendix_a_all` | `v2` | 186 (1) | 3/13/24/158 | 11.1% | 18.8% | 13.2% | 14.0% [0.0%, 29.3%] |
| `masked` | `clean_36__vs__appendix_a_structural_only` | `det` | 100 (1) | 1/15/0/91 | 100.0% | 6.2% | 0.0% | 11.8% [0.0%, 35.3%] |
| `masked` | `clean_36__vs__appendix_a_structural_only` | `leg4B+ext` | 100 (1) | 1/15/0/91 | 100.0% | 6.2% | 0.0% | 11.8% [0.0%, 35.3%] |
| `masked` | `clean_36__vs__appendix_a_structural_only` | `v2` | 100 (1) | 3/13/0/91 | 100.0% | 18.8% | 0.0% | 31.6% [0.0%, 58.8%] |
| `masked` | `master_87__vs__appendix_a_all` | `det` | 216 (1) | 18/28/20/162 | 47.4% | 39.1% | 11.0% | 42.9% [28.6%, 54.8%] |
| `masked` | `master_87__vs__appendix_a_all` | `leg4B+ext` | 216 (1) | 18/28/20/162 | 47.4% | 39.1% | 11.0% | 42.9% [28.6%, 54.8%] |
| `masked` | `master_87__vs__appendix_a_all` | `v2` | 216 (1) | 22/24/24/158 | 47.8% | 47.8% | 13.2% | 47.8% [34.1%, 59.0%] |
| `masked` | `master_87__vs__appendix_a_structural_only` | `det` | 130 (1) | 18/28/0/91 | 100.0% | 39.1% | 0.0% | 56.2% [39.3%, 69.2%] |
| `masked` | `master_87__vs__appendix_a_structural_only` | `leg4B+ext` | 130 (1) | 18/28/0/91 | 100.0% | 39.1% | 0.0% | 56.2% [39.3%, 69.2%] |
| `masked` | `master_87__vs__appendix_a_structural_only` | `v2` | 130 (1) | 22/24/0/91 | 100.0% | 47.8% | 0.0% | 64.7% [50.0%, 76.5%] |
| `unmasked` | `clean_36__vs__appendix_a_all` | `det` | 186 (1) | 1/15/20/162 | 4.8% | 6.2% | 11.0% | 5.4% [0.0%, 16.7%] |
| `unmasked` | `clean_36__vs__appendix_a_all` | `leg4B+ext` | 186 (1) | 1/15/20/162 | 4.8% | 6.2% | 11.0% | 5.4% [0.0%, 16.7%] |
| `unmasked` | `clean_36__vs__appendix_a_all` | `v2` | 186 (1) | 3/13/24/158 | 11.1% | 18.8% | 13.2% | 14.0% [0.0%, 29.3%] |
| `unmasked` | `clean_36__vs__appendix_a_structural_only` | `det` | 100 (1) | 1/15/0/91 | 100.0% | 6.2% | 0.0% | 11.8% [0.0%, 35.3%] |
| `unmasked` | `clean_36__vs__appendix_a_structural_only` | `leg4B+ext` | 100 (1) | 1/15/0/91 | 100.0% | 6.2% | 0.0% | 11.8% [0.0%, 35.3%] |
| `unmasked` | `clean_36__vs__appendix_a_structural_only` | `v2` | 100 (1) | 3/13/0/91 | 100.0% | 18.8% | 0.0% | 31.6% [0.0%, 58.8%] |
| `unmasked` | `master_87__vs__appendix_a_all` | `det` | 216 (1) | 18/28/20/162 | 47.4% | 39.1% | 11.0% | 42.9% [28.6%, 54.8%] |
| `unmasked` | `master_87__vs__appendix_a_all` | `leg4B+ext` | 216 (1) | 18/28/20/162 | 47.4% | 39.1% | 11.0% | 42.9% [28.6%, 54.8%] |
| `unmasked` | `master_87__vs__appendix_a_all` | `v2` | 216 (1) | 22/24/24/158 | 47.8% | 47.8% | 13.2% | 47.8% [34.1%, 59.0%] |
| `unmasked` | `master_87__vs__appendix_a_structural_only` | `det` | 130 (1) | 18/28/0/91 | 100.0% | 39.1% | 0.0% | 56.2% [39.3%, 69.2%] |
| `unmasked` | `master_87__vs__appendix_a_structural_only` | `leg4B+ext` | 130 (1) | 18/28/0/91 | 100.0% | 39.1% | 0.0% | 56.2% [39.3%, 69.2%] |
| `unmasked` | `master_87__vs__appendix_a_structural_only` | `v2` | 130 (1) | 22/24/0/91 | 100.0% | 47.8% | 0.0% | 64.7% [50.0%, 76.5%] |

### 5.3. Bootstrap pareado por narración — RULET PPW AWOIS (`masked` y `unmasked`)

| Modo | Par (`B − A`) | Comparación | `ΔR` [IC95 pp] | `ΔFPR` [IC95 pp] | `ΔF1` [IC95 pp] | `p_F1` |
|---|---|---|---|---|---|---:|
| `masked` | `leg4B+ext − det` | `clean_36__vs__appendix_a_all` | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `masked` | `v2 − det` | `clean_36__vs__appendix_a_all` | +12.5 pp [+0.0, +31.2] | +2.2 pp [+0.5, +4.7] | +8.5 pp [-1.1, +21.5] | 0.261 |
| `masked` | `v2 − leg4B+ext` | `clean_36__vs__appendix_a_all` | +12.5 pp [+0.0, +31.2] | +2.2 pp [+0.5, +4.7] | +8.5 pp [-1.1, +21.5] | 0.261 |
| `masked` | `leg4B+ext − det` | `clean_36__vs__appendix_a_structural_only` | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `masked` | `v2 − det` | `clean_36__vs__appendix_a_structural_only` | +12.5 pp [+0.0, +30.8] | +0.0 pp [+0.0, +0.0] | +19.8 pp [+0.0, +44.4] | 0.289 |
| `masked` | `v2 − leg4B+ext` | `clean_36__vs__appendix_a_structural_only` | +12.5 pp [+0.0, +30.8] | +0.0 pp [+0.0, +0.0] | +19.8 pp [+0.0, +44.4] | 0.289 |
| `masked` | `leg4B+ext − det` | `master_87__vs__appendix_a_all` | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `masked` | `v2 − det` | `master_87__vs__appendix_a_all` | +8.7 pp [+2.1, +18.4] | +2.2 pp [+0.5, +4.8] | +5.0 pp [-1.2, +13.0] | 0.137 |
| `masked` | `v2 − leg4B+ext` | `master_87__vs__appendix_a_all` | +8.7 pp [+2.1, +18.4] | +2.2 pp [+0.5, +4.8] | +5.0 pp [-1.2, +13.0] | 0.137 |
| `masked` | `leg4B+ext − det` | `master_87__vs__appendix_a_structural_only` | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `masked` | `v2 − det` | `master_87__vs__appendix_a_structural_only` | +8.7 pp [+2.0, +18.0] | +0.0 pp [+0.0, +0.0] | +8.5 pp [+1.9, +18.2] | 0.036 |
| `masked` | `v2 − leg4B+ext` | `master_87__vs__appendix_a_structural_only` | +8.7 pp [+2.0, +18.0] | +0.0 pp [+0.0, +0.0] | +8.5 pp [+1.9, +18.2] | 0.036 |
| `unmasked` | `leg4B+ext − det` | `clean_36__vs__appendix_a_all` | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `unmasked` | `v2 − det` | `clean_36__vs__appendix_a_all` | +12.5 pp [+0.0, +31.2] | +2.2 pp [+0.5, +4.7] | +8.5 pp [-1.1, +21.5] | 0.261 |
| `unmasked` | `v2 − leg4B+ext` | `clean_36__vs__appendix_a_all` | +12.5 pp [+0.0, +31.2] | +2.2 pp [+0.5, +4.7] | +8.5 pp [-1.1, +21.5] | 0.261 |
| `unmasked` | `leg4B+ext − det` | `clean_36__vs__appendix_a_structural_only` | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `unmasked` | `v2 − det` | `clean_36__vs__appendix_a_structural_only` | +12.5 pp [+0.0, +30.8] | +0.0 pp [+0.0, +0.0] | +19.8 pp [+0.0, +44.4] | 0.289 |
| `unmasked` | `v2 − leg4B+ext` | `clean_36__vs__appendix_a_structural_only` | +12.5 pp [+0.0, +30.8] | +0.0 pp [+0.0, +0.0] | +19.8 pp [+0.0, +44.4] | 0.289 |
| `unmasked` | `leg4B+ext − det` | `master_87__vs__appendix_a_all` | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `unmasked` | `v2 − det` | `master_87__vs__appendix_a_all` | +8.7 pp [+2.1, +18.4] | +2.2 pp [+0.5, +4.8] | +5.0 pp [-1.2, +13.0] | 0.137 |
| `unmasked` | `v2 − leg4B+ext` | `master_87__vs__appendix_a_all` | +8.7 pp [+2.1, +18.4] | +2.2 pp [+0.5, +4.8] | +5.0 pp [-1.2, +13.0] | 0.137 |
| `unmasked` | `leg4B+ext − det` | `master_87__vs__appendix_a_structural_only` | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | +0.0 pp [+0.0, +0.0] | 1.000 |
| `unmasked` | `v2 − det` | `master_87__vs__appendix_a_structural_only` | +8.7 pp [+2.0, +18.0] | +0.0 pp [+0.0, +0.0] | +8.5 pp [+1.9, +18.2] | 0.036 |
| `unmasked` | `v2 − leg4B+ext` | `master_87__vs__appendix_a_structural_only` | +8.7 pp [+2.0, +18.0] | +0.0 pp [+0.0, +0.0] | +8.5 pp [+1.9, +18.2] | 0.036 |

### 5.4. Diagnóstico estructural secundario PPW en UKHO (Auckland primario, *no* evaluación ambiental)

| Estrato | `n` | `masked` (`det` / `leg4B+ext` / `v2`) | `unmasked` (`det` / `leg4B+ext` / `v2`) |
|---|---:|---|---|
| `cargo_or_other__gt_ge_400=False` | 34 | 0 (0.0%) / 0 (0.0%) / 0 (0.0%) | 13 (38.2%) / 13 (38.2%) / 13 (38.2%) |
| `cargo_or_other__gt_ge_400=True` | 520 | 3 (0.6%) / 3 (0.6%) / 10 (1.9%) | 487 (93.7%) / 487 (93.7%) / 487 (93.7%) |
| `coal_boat__gt_ge_400=True` | 41 | 1 (2.4%) / 1 (2.4%) / 1 (2.4%) | 37 (90.2%) / 37 (90.2%) / 38 (92.7%) |
| `fishing_or_tug__gt_ge_400=False` | 24 | 0 (0.0%) / 0 (0.0%) / 0 (0.0%) | 0 (0.0%) / 0 (0.0%) / 0 (0.0%) |
| `fishing_or_tug__gt_ge_400=True` | 5 | 0 (0.0%) / 0 (0.0%) / 0 (0.0%) | 0 (0.0%) / 0 (0.0%) / 0 (0.0%) |
| `tanker__gt_ge_400=True` | 59 | 0 (0.0%) / 0 (0.0%) / 12 (20.3%) | 59 (100.0%) / 59 (100.0%) / 59 (100.0%) |

## 6. Campos adicionales de v2 (exploratorio, separado de la comparación primaria)

- `auckland:primary_strict_ukho_admitted_exact_date:masked` (`n = 683`): `cargo_detail`: 84, `concise_summary_en`: 540, `confidence`: 683, `crew_count`: 80, `event_or_storm_name`: 1, `historical_significance`: 40, `hull_material`: 12, `model_fields`: 538, `nationality_flag`: 34, `quote`: 682, `survivors`: 20, `tonnage`: 16, `vessel_type`: 42, `year_sunk`: 4
  - `survivors_exact_numeric_only`: `N_ref=28`, `N_pred=1`, `acuerdo=1`, `P_doc=100.0%`, `R_doc=3.6%`, `F1_doc=6.9%`
  - `tonnage_exact`: `N_ref=668`, `N_pred=16`, `acuerdo=0`, `P_doc=0.0%`, `R_doc=0.0%`, `F1_doc=0.0%`
  - `tonnage_within_1pct`: `N_ref=668`, `N_pred=16`, `acuerdo=0`, `P_doc=0.0%`, `R_doc=0.0%`, `F1_doc=0.0%`
- `auckland:primary_strict_ukho_admitted_exact_date:unmasked` (`n = 683`): `cargo_detail`: 84, `concise_summary_en`: 540, `confidence`: 683, `crew_count`: 80, `event_or_storm_name`: 1, `historical_significance`: 40, `hull_material`: 12, `model_fields`: 531, `nationality_flag`: 34, `quote`: 682, `survivors`: 20, `tonnage`: 682, `vessel_type`: 681, `year_sunk`: 683
  - `survivors_exact_numeric_only`: `N_ref=28`, `N_pred=1`, `acuerdo=1`, `P_doc=100.0%`, `R_doc=3.6%`, `F1_doc=6.9%`
  - `tonnage_exact`: `N_ref=668`, `N_pred=667`, `acuerdo=531`, `P_doc=79.6%`, `R_doc=79.5%`, `F1_doc=79.6%`
  - `tonnage_within_1pct`: `N_ref=668`, `N_pred=667`, `acuerdo=597`, `P_doc=89.5%`, `R_doc=89.4%`, `F1_doc=89.4%`
- `rulet_awois:rulet_awois_clean:masked` (`n = 16`): `concise_summary_en`: 2, `confidence`: 13, `hull_material`: 1, `length_m`: 1, `model_fields`: 10, `nationality_flag`: 2, `quote`: 13, `tonnage`: 5, `vessel_type`: 2, `year_sunk`: 1
  - `tonnage_exact`: `N_ref=16`, `N_pred=5`, `acuerdo=5`, `P_doc=100.0%`, `R_doc=31.2%`, `F1_doc=47.6%`
  - `tonnage_within_1pct`: `N_ref=16`, `N_pred=5`, `acuerdo=5`, `P_doc=100.0%`, `R_doc=31.2%`, `F1_doc=47.6%`
- `rulet_awois:rulet_awois_clean:unmasked` (`n = 16`): `concise_summary_en`: 2, `confidence`: 13, `hull_material`: 1, `length_m`: 1, `model_fields`: 10, `nationality_flag`: 2, `quote`: 13, `tonnage`: 5, `vessel_type`: 2, `year_sunk`: 3
  - `tonnage_exact`: `N_ref=16`, `N_pred=5`, `acuerdo=5`, `P_doc=100.0%`, `R_doc=31.2%`, `F1_doc=47.6%`
  - `tonnage_within_1pct`: `N_ref=16`, `N_pred=5`, `acuerdo=5`, `P_doc=100.0%`, `R_doc=31.2%`, `F1_doc=47.6%`

## 7. Interfaz, Comandos y Recibos SHA-256

### Contrato esperado de `pipeline.phase1b.fields`

- `load_proposals() -> dict[str, dict]`: diccionario `{sha256(text.encode()).hexdigest(): evidence}` (solo narrativas; para narrativas ausentes o vacías se pasa `{}`).
- `extract_row(r, evidence) -> dict`: recibe `r` (`SimpleNamespace` con exactamente los 6 atributos de `pipeline.extract.extract`: `narrative`, `year_sunk`, `ship_type`, `cargo`, `tonnage`, `tonnage_type`; en `masked` los 5 estructurados son `None`) y `evidence` (copia profunda del dict validado 30B o `{}`). Devuelve `dict` con los 15 campos de `pipeline.extract.FIELDS` (más cualquier campo adicional de v2).

### Comandos reproducibles (CPU ≤ 2 hilos, cero red, cero Modal, cero modelos locales)

```bash
# Solo líneas base (NO importa pipeline.phase1b.fields):
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  PYTHONPATH=$PWD/_local/deps:$PWD \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python \
  -m pipeline.language_check_v2.run --baseline-only

# Evaluación completa tras inferencia 30B (importa pipeline.phase1b.fields):
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  PYTHONPATH=$PWD/_local/deps:$PWD \
  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python \
  -m pipeline.language_check_v2.run
```

### Recibos SHA-256

| Artefacto | Tipo | SHA-256 |
|---|---|---|
| `/Users/alejandrotreny/Proyectos/wreck-atlas/pipeline/phase1b/fields.py` | entrada | `bf3de167125ad4eb797f3eef88c7aee803aa300395ef463df20e4763942b269a` |
| `data/interim/linked.parquet` | entrada | `9532281f1a97cd6c2dce82968314f1d92782034f6f7cd456c22bc02172655920` |
| `data/interim/observations.parquet` | entrada | `4ed2f4b68ca65374af164598d119bf5477ca803c0732e2c2128aae401fbdeba3` |
| `data/interim/reader-d6dda9f1c2b1.jsonl` | entrada | `9ff2fb8e171574c2f284986877bc5238285df9c4ed3f67661ed04f9ee2785600` |
| `data/interim/text_index.parquet` | entrada | `d70c5d9c516db9d4aeae027691f4aae82c0ead28fe5345c4f141a7d328319795` |
| `data/interim/validation/narratives.jsonl` | entrada | `8e4ee9ff714a6fad03e2c84085b6943a3b8f8deceea565cebc137f7722cb6602` |
| `data/raw/gold_search/SHA256SUMS_RULET_CLEAN.txt` | entrada | `eb6d78d564ce60a25c665f6e6d8458254cb915f7cba9fb4c6153539aad362025` |
| `data/raw/gold_search/noaa_rulet_2013_potentiallypollutingwrecks.pdf` | entrada | `9130a5ca013cf257c7a6611236c88d6368401d9bd6a47b9d3509c6ddf3845188` |
| `data/raw/gold_search/noaa_rulet_wrecks_index.html` | entrada | `ace2085bc71288ca8bed0f67e5eb8e230910c6919c31fb478d37ea295da84293` |
| `data/raw/gold_search/rulet_provenance_screening.json` | entrada | `1d824ca27d71fabdbee717e8dc4fffd126e64d070adc9a9e40ca586d57e5797d` |
| `data/raw/gold_search/zenodo_3496241_Ships_Lost_and_Damaged-WWII.xlsx` | entrada | `50c798f61211dc7524ee097cfea366c5c8eec4ed68ad3f06abd0e4d8098923f6` |
| `data/raw/gold_search/zenodo_3496241_record.json` | entrada | `f8daaa8a8db620884d0a28d729ba3eea49077a5cd5f82248e1bd6e55024d630f` |
| `pipeline/tests/development_hashes.txt` | entrada | `d41dae2ae10b4645ab956c52c99e229d5245dee9d9b4588d4c601f138b241346` |
| `data/interim/language_check_v2/auckland_field_metrics.csv` | salida | `71f40e1d3f0c7544f211ea8756c3672f6cd2370c8d68bbcc2552f9c73d2a6147` |
| `data/interim/language_check_v2/auckland_paired_bootstrap.csv` | salida | `526af5a3791f5c7293ea84c446fb19f4dfa02535e3553f414b1d1de1011d045e` |
| `data/interim/language_check_v2/auckland_ppw_structural.csv` | salida | `eac141d289915e972bfba5fdeb7534021c7c9a8ce9e72e5a92f6ba1ba828b04c` |
| `data/interim/language_check_v2/proposal_coverage.csv` | salida | `20a70229beadd9bb37fd3fb90924f64274e981c4084543e24730d71e09e2b8cb` |
| `data/interim/language_check_v2/rulet_awois_field_metrics.csv` | salida | `5b02be08a2889b5235291ce97648ac6b2f3c5f82faa3329e8071ebaa53bc0d8c` |
| `data/interim/language_check_v2/rulet_awois_paired_bootstrap.csv` | salida | `d86e2851a99facb1ef7bd0bf6b1fae459b48d1b4fccffcc5a0261885d084a509` |
| `data/interim/language_check_v2/rulet_ppw_binary_metrics.csv` | salida | `ddb1b57b1e32f2b67c0e08b20dcd78eeb36a4693c2e30b7bea653f453b5add7a` |
| `data/interim/language_check_v2/rulet_ppw_metrics.csv` | salida | `76a1fcbc9be3e0acb19c97e841c1e07dff038b2fd25ae42ee0c03fc6e184adaa` |
| `data/interim/language_check_v2/rulet_ppw_paired_bootstrap.csv` | salida | `53f0aa5f63acfe2c02e4d993681fabb7ba5a849e1c9c483fed22cd11fcd53b5f` |
| `data/interim/language_check_v2/summary.json` | salida | `d31f3db9b0e3777946e5d242a16a69adb67c39bc4404210365b39b588875e5eb` |
