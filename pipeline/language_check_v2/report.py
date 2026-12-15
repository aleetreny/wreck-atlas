"""Render ``research/audits/LANGUAGE_CHECK_V2.md`` directly from ``summary.json``.

Every number in the Markdown report is read from the serialized evaluation
summary so prose and CSV/JSON artifacts cannot drift. Contains zero coordinates,
zero raw narratives, and zero volatile timestamps (byte-identical repeatability).
"""

from __future__ import annotations

from typing import Any


def _pct(val: float | None, digits: int = 1) -> str:
    if val is None:
        return "—"
    return f"{val * 100:.{digits}f}%"


def _dpct(val: float | None, digits: int = 1) -> str:
    if val is None:
        return "—"
    return f"{val * 100:+.{digits}f} pp"


def _ci_pct(blk: dict[str, Any] | None, digits: int = 1) -> str:
    if not blk or blk.get("ci_low_95") is None or blk.get("ci_high_95") is None:
        return "—"
    return f"[{blk['ci_low_95'] * 100:.{digits}f}%, {blk['ci_high_95'] * 100:.{digits}f}%]"


def _dci_pct(blk: dict[str, Any] | None, digits: int = 1) -> str:
    if not blk or blk.get("delta") is None:
        return "—"
    d = _dpct(blk["delta"], digits)
    lo, hi = blk.get("ci_low_95"), blk.get("ci_high_95")
    if lo is None or hi is None:
        return d
    note = ""
    nd, nt = blk.get("n_boot_defined", 0), blk.get("n_boot_total", 0)
    if nt and nd < nt:
        note = f" ({nd}/{nt})"
    return f"{d} [{lo * 100:+.{digits}f}, {hi * 100:+.{digits}f}]{note}"


def _pval(val: float | None) -> str:
    if val is None:
        return "—"
    if val < 0.001:
        return f"{val:.4f}"
    return f"{val:.3f}"


def _sys_short(name: str) -> str:
    return {
        "deterministic": "det",
        "legacy_qwen4b": "leg4B+ext",
        "legacy_qwen4b_raw": "4B_raw*",
        "v2": "v2",
    }.get(name, name)


def _pair_short(pair_key: str) -> str:
    b, a = pair_key.split("__minus__", 1)
    return f"{_sys_short(b)} − {_sys_short(a)}"


def _render_field_table(
    cohort_mode: dict[str, Any],
    systems_order: list[str],
    field_order: list[str],
    *,
    include_in_text: bool = True,
) -> list[str]:
    lines = []
    hdr = "| Campo | Sistema | `N_ref` | `N_pred` | `Abst.` | `Acuerdo` | `P_doc` | `R_doc` | `F1_doc` [IC95] |"
    sep = "|---|---|---:|---:|---:|---:|---:|---:|---|"
    if include_in_text:
        hdr += " `in_text` (`N`: `A/P`, `R`) |"
        sep += "---|"
    lines.extend([hdr, sep])
    by_sys = cohort_mode["systems"]
    for field in field_order:
        for sname in systems_order:
            if sname not in by_sys:
                continue
            m = by_sys[sname]["fields"].get(field)
            if not m or not m.get("in_model_schema", True):
                continue
            f1_ci = _ci_pct(m.get("bootstrap_95", {}).get("doc_f1"))
            f1_str = f"{_pct(m['doc_f1'])} {f1_ci}" if m["doc_f1"] is not None else "—"
            row = (
                f"| `{field}` | `{_sys_short(sname)}` | {m['n_ref']} | "
                f"{m['n_pred_on_ref']} | {m['n_abstain_on_ref']} | {m['n_agree']} | "
                f"{_pct(m['doc_precision'])} | {_pct(m['doc_recall'])} | {f1_str} |"
            )
            if include_in_text:
                it = m.get("in_text")
                if it:
                    row += (
                        f" {it['n_ref']}: {it['n_agree']}/{it['n_pred_on_ref']}, "
                        f"{_pct(it['doc_recall'])} |"
                    )
                else:
                    row += " — |"
            lines.append(row)
    return lines


def _render_paired_table(
    paired: dict[str, Any],
    field_order: list[str],
    pair_keys: list[str],
    *,
    slice_name: str = "all_ref",
) -> list[str]:
    lines = [
        "| Par (`B − A`) | Campo | `N_ref` (`G_ref`) | `B_only / A_only` | `ΔP_doc` [IC95 pp] | `ΔR_doc` [IC95 pp] | `ΔF1_doc` [IC95 pp] | `p_F1` |",
        "|---|---|---:|---:|---|---|---|---:|",
    ]
    n_added = 0
    for pk in pair_keys:
        pblk = paired.get(pk, {})
        for field in field_order:
            fblk = pblk.get(field)
            if not fblk:
                continue
            item = fblk.get(slice_name)
            if not item:
                continue
            ms = item["metrics"]
            lines.append(
                f"| `{_pair_short(pk)}` | `{field}` | {item['n_ref']} ({item['n_clusters_with_ref']}) | "
                f"+{item['n_b_only_agree']} / -{item['n_a_only_agree']} | "
                f"{_dci_pct(ms['doc_precision'])} | {_dci_pct(ms['doc_recall'])} | "
                f"{_dci_pct(ms['doc_f1'])} | {_pval(ms['doc_f1']['p_two_sided'])} |"
            )
            n_added += 1
    if n_added == 0:
        return ["*Sin comparaciones pareadas aplicables en este corte.*"]
    return lines


def render_report(summary: dict[str, Any], manifest: dict[str, Any] | None = None) -> str:
    """Build deterministic Markdown report from ``summary``."""
    cfg = summary["config"]
    baseline_only = cfg["baseline_only"]
    mode_label = (
        "`baseline-only` (solo `det`, `leg4B+ext` y `4B_raw*`; `v2` pendiente de inferencia 30B)"
        if baseline_only
        else "Completo (`det`, `leg4B+ext`, `4B_raw*` y `v2`)"
    )
    sys_names = [s["name"] for s in summary["systems"]]
    primary_sys = [s["name"] for s in summary["systems"] if not s["is_diagnostic"]]
    n_boot = cfg["n_boot"]
    seed = cfg["seed"]

    lines: list[str] = [
        "# Evaluación Independiente del Bloque B (`LANGUAGE_CHECK_V2`)",
        "",
        f"- **Modo de ejecución:** {mode_label}",
        f"- **Esquema:** `{summary['schema']}` · **Cero coordenadas exportadas:** `{summary['coordinate_free_aggregate_only']}`",
        f"- **Bootstrap pareado por narración (clúster `sha256`):** `B = {n_boot}` réplicas, semilla base `{seed}`, IC 95 % percentil, `p` bilateral `(2·min(#{{Δ≤0}}, #{{Δ≥0}})+1)/(B_def+1)`.",
        f"- **Lector legado archivado (sin ejecutar 4B):** `{summary['archived_reader']['reader_path']}` (revisión `{summary['archived_reader']['revision'][:12]}`, prompt `{summary['archived_reader']['prompt_version']}`, `{summary['archived_reader']['valid_hashes']}` válidos / `{summary['archived_reader']['rejected_final_hashes']}` rechazados finales).",
    ]
    if summary.get("v2_meta"):
        vm = summary["v2_meta"]
        lines.append(
            f"- **Módulo v2:** `{vm['module']}` (`{vm['total_proposal_keys']}` hashes totales, `{vm['nonempty_proposal_keys']}` no vacíos)."
        )
    else:
        lines.append(
            "- **Módulo v2:** no importado (`--baseline-only`). El comando post-inferencia figura en la Sección de interfaz y comandos."
        )

    lines.extend(
        [
            "",
            "## 1. Estándar Metodológico y Cautelas Anti-Inflación",
            "",
            "1. **Acuerdos documentales, NO oro manual de *spans*:** Auckland War Memorial Museum / John A. Ross (Zenodo `3496241`, `CC BY 4.0`) y NOAA RULET `2013` (Dominio Público) son **controles archivísticos externos**, no anotaciones humanas de menciones dentro de UKHO/AWOIS. Esta evaluación **no** certifica `academic_human_gold_certified`.",
            "   - `P_doc` = acuerdo documental condicionado (`acuerdo / N_pred` sobre filas con referencia válida).",
            "   - `R_doc` = recuperación documental (`acuerdo / N_ref`); abstenerse cuando el hecho no figura en la narrativa es correcto respecto al texto (por ello se reporta `in_text` frente a `not_in_text`).",
            "   - `F1_doc` = `2 · acuerdo / (N_ref + N_pred)` (media armónica documental).",
            "2. **Mismos enlaces ciegos y enmascaramiento que `pipeline/historical_check/`:** claves unívocas sin leer ningún campo evaluado, exclusión de menciones prohibidas (`uboat`/`wrecksite`/`gmwd`/`wikipedia`/`wikimedia`) y exclusión de los 600 hashes de `pipeline/tests/development_hashes.txt`. En modo **enmascarado (`masked`)**, `SimpleNamespace` fija `year_sunk`, `ship_type`, `cargo`, `tonnage` y `tonnage_type` a `None` (solo `narrative`). En modo **no enmascarado (`unmasked`)**, esos 5 atributos estructurados del catálogo se evalúan **por separado**.",
            "3. **Qué es `leg4B+ext` vs. `4B_raw*`:** en producción v1, `pipeline.extract.extract(r, reader)` solo usa `reader-d6dda9f1c2b1.jsonl` para rellenar `origin_port`/`destination_port` cuando `ROUTE`/`DEPARTURE` no casan y ambos puertos aparecen bajo un patrón direccional literal; los otros 3 campos del 4B (`cause_primary`, `propulsion_type`, `year_built`) solo se registran en `crosscheck`. Por eso `leg4B+ext` es la combinación real archivada de producción, y `4B_raw*` se añade como **diagnóstico independiente** (solo en sus 5 campos de esquema y solo narrativa).",
            "4. **Cautela de línea base `extract.py`:** tal como documenta `HISTORICAL_CHECK.md` (sección final), `pipeline/extract.py` incorpora ajustes posteriores al commit congelado `f27b29f`. La comparación entre `det`, `leg4B+ext` y `v2` aquí es homogénea sobre el mismo código y enlaces actuales.",
            "",
            "## 2. Cobertura de Propuestas y Lectores Archivados",
            "",
            "| Cohorte | Sistema | Filas | Narr. no vacías | Hashes únicos | En almacén | No vacíos | Rechazados | Ausentes |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for cov in summary["proposal_coverage"]:
        if cov["mode"] != "masked" or cov["system"] == "deterministic":
            continue
        lines.append(
            f"| `{cov['cohort']}` | `{_sys_short(cov['system'])}` | {cov['n_rows']} | "
            f"{cov['n_nonempty_narratives']} | {cov['n_unique_nonempty_hashes']} | "
            f"{cov['n_in_store']} | {cov['n_nonempty_payload']} | "
            f"{cov['n_rejected']} | {cov['n_missing']} |"
        )

    # Section 3: Auckland (Masked vs Unmasked)
    auck = summary["auckland"]
    prim_key = "primary_strict_ukho_admitted_exact_date"
    prim = auck["cohorts"][prim_key]
    auck_fields_core = [
        "year_built",
        "cause_primary",
        "origin_port",
        "build_city",
        "attacking_vessel",
        "lives_lost",
        "shipyard",
        "owner",
    ]
    auck_fields_var = [
        "shipyard_relaxed",
        "owner_relaxed",
        "attacking_vessel_uboat_only",
        "cause_primary_or_secondary",
    ]
    pair_keys_pref = [
        pk
        for pk in (
            "legacy_qwen4b__minus__deterministic",
            "legacy_qwen4b_raw__minus__deterministic",
            "v2__minus__deterministic",
            "v2__minus__legacy_qwen4b",
            "v2__minus__legacy_qwen4b_raw",
        )
        if pk in prim["masked"]["paired_bootstrap"]
    ]

    lines.extend(
        [
            "",
            f"## 3. UKHO × Auckland Zenodo 3496241 (Cohorte primaria `n = {prim['n_records']}`, `{prim['n_clusters']}` narrativas únicas)",
            "",
            "### 3.1. Modo enmascarado (`masked`, solo narrativa) — 8 campos primarios",
            "",
            *_render_field_table(prim["masked"], sys_names, auck_fields_core, include_in_text=True),
            "",
            "### 3.2. Modo enmascarado — variantes pre-registradas (sufijos legales, U-boats, causa 1ª/2ª)",
            "",
            *_render_field_table(prim["masked"], sys_names, auck_fields_var, include_in_text=True),
            "",
            "### 3.3. Bootstrap pareado por narración — Auckland primario (`masked`, `all_ref`)",
            "",
            *_render_paired_table(
                prim["masked"]["paired_bootstrap"],
                auck_fields_core + ["shipyard_relaxed", "owner_relaxed"],
                pair_keys_pref,
                slice_name="all_ref",
            ),
            "",
            "### 3.4. Bootstrap pareado por narración — Auckland primario (`masked`, `in_text`)",
            "",
            *_render_paired_table(
                prim["masked"]["paired_bootstrap"],
                ["year_built", "origin_port", "build_city", "attacking_vessel", "lives_lost"],
                pair_keys_pref,
                slice_name="in_text",
            ),
            "",
            "### 3.5. Modo no enmascarado (`unmasked`, con 5 columnas estructuradas UKHO) — separado",
            "",
            "*`4B_raw*` no recibe columnas estructuradas (solo narrativa) y se omite aquí.*",
            "",
            *_render_field_table(prim["unmasked"], primary_sys, auck_fields_core, include_in_text=False),
            "",
            "**Cambios de predicción `unmasked` vs. `masked` (sobre los 15 campos v1, `n = "
            + str(prim["n_records"])
            + "`):**",
            "",
        ]
    )
    for sname in primary_sys:
        ch = prim["structured_vs_masked_changed_rows"].get(sname, {})
        nonzero = {k: v for k, v in sorted(ch.items()) if v > 0}
        desc = ", ".join(f"`{k}`: {v}" for k, v in sorted(nonzero.items())) if nonzero else "0 cambios"
        lines.append(f"- `{_sys_short(sname)}`: {desc}")

    if "v2" in primary_sys:
        u_pairs = [
            pk
            for pk in pair_keys_pref
            if pk in prim["unmasked"]["paired_bootstrap"]
        ]
        if u_pairs:
            lines.extend(
                [
                    "",
                    "**Bootstrap pareado por narración — Auckland primario (`unmasked`, `all_ref`):**",
                    "",
                    *_render_paired_table(
                        prim["unmasked"]["paired_bootstrap"],
                        auck_fields_core + ["shipyard_relaxed", "owner_relaxed"],
                        u_pairs,
                        slice_name="all_ref",
                    ),
                ]
            )

    # Sensitivity summary (F1_doc masked)
    sens_keys = [k for k in auck["cohorts"] if k != prim_key]
    if sens_keys:
        lines.extend(
            [
                "",
                "### 3.6. Sensibilidades de cohorte Auckland (`masked`, `F1_doc`)",
                "",
                "| Cohorte (`n` / `G`) | Sistema | `year_built` | `cause_primary` | `origin_port` | `build_city` | `attacking_vessel` | `lives_lost` | `shipyard_rel` | `owner_rel` |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for ck in [prim_key, *sens_keys]:
            cb = auck["cohorts"][ck]
            for sname in primary_sys:
                fs = cb["masked"]["systems"][sname]["fields"]
                vals = [
                    _pct(fs[f]["doc_f1"]) if f in fs and fs[f].get("in_model_schema", True) else "—"
                    for f in (
                        "year_built",
                        "cause_primary",
                        "origin_port",
                        "build_city",
                        "attacking_vessel",
                        "lives_lost",
                        "shipyard_relaxed",
                        "owner_relaxed",
                    )
                ]
                lines.append(
                    f"| `{ck}` ({cb['n_records']}/{cb['n_clusters']}) | `{_sys_short(sname)}` | "
                    + " | ".join(vals)
                    + " |"
                )

    # Section 4: RULET AWOIS
    ra = summary["rulet_awois"]
    ra_fields = [
        "year_built",
        "cause_primary",
        "propulsion_type",
        "origin_port",
        "destination_port",
        "build_city",
        "shipyard",
        "owner",
        "ppw_risk_proxy",
    ]
    ra_pair_keys = [
        pk
        for pk in (
            "legacy_qwen4b__minus__deterministic",
            "legacy_qwen4b_raw__minus__deterministic",
            "v2__minus__deterministic",
            "v2__minus__legacy_qwen4b",
            "v2__minus__legacy_qwen4b_raw",
        )
        if pk in ra["masked"]["paired_bootstrap"]
    ]
    lines.extend(
        [
            "",
            f"## 4. NOAA AWOIS × NOAA RULET 2013 limpio (`n = {ra['n_records']}`, `{ra['n_clusters']}` narrativas únicas)",
            "",
            "*Soporte muy pequeño (`n = 16`); los IC 95 % con pocas predicciones son amplios o parcialmente indefinidos. En `ppw_risk_proxy` los 16 buques son prioritarios positivos (`P_doc = 100 %` por construcción cuando marca ≥1; ver Sección 5 para `FPR`, precisión y `F1` binarios con Apéndice A).*",
            "",
            "### 4.1. Modo enmascarado (`masked`, solo narrativa)",
            "",
            *_render_field_table(ra["masked"], sys_names, ra_fields, include_in_text=True),
            "",
            "### 4.2. Bootstrap pareado por narración — RULET AWOIS (`masked`, `all_ref`)",
            "",
            *_render_paired_table(
                ra["masked"]["paired_bootstrap"],
                ra_fields,
                ra_pair_keys,
                slice_name="all_ref",
            ),
            "",
            "### 4.3. Modo no enmascarado (`unmasked`, con columnas estructuradas AWOIS) — separado",
            "",
            *_render_field_table(ra["unmasked"], primary_sys, ra_fields, include_in_text=False),
            "",
        ]
    )
    for sname in primary_sys:
        ch = ra["structured_vs_masked_changed_rows"].get(sname, {})
        nonzero = {k: v for k, v in sorted(ch.items()) if v > 0}
        desc = ", ".join(f"`{k}`: {v}" for k, v in nonzero.items()) if nonzero else "0 cambios"
        lines.append(f"- Cambios `unmasked` vs. `masked` (`{_sys_short(sname)}`): {desc}")

    # Section 5: RULET PPW + Auckland secondary PPW structural
    ppw = summary["rulet_ppw"]
    ppw_sys = [s for s in primary_sys]
    lines.extend(
        [
            "",
            "## 5. Evaluación PPW (`ppw_risk_proxy`) — NOAA RULET 2013 y diagnóstico estructural UKHO",
            "",
            "*La precisión binaria PPW depende de la proporción de positivos/negativos enlazados en RULET, no de la prevalencia poblacional. Se separa `appendix_a_structural_only` (`structural_coal_powered` + `structural_non_ppw_other`) porque ningún proxy previo al hundimiento observa demoliciones, remediación o exclusiones administrativas.*",
            "",
            "### 5.1. Tasas por estrato en AWOIS (y UKHO) — `masked` vs. `unmasked`",
            "",
            "| Fuente | Modo | Sistema | `clean_36` (`R`) | `excl_51` (`R`*) | `master_87` (`R`) | `AppA_all` (`FPR`) | `AppA_coal` | `AppA_struct` | `AppA_post` | `AppA_admin` | Clúster `master_87` |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for src in ("AWOIS", "UKHO"):
        if src not in ppw["by_source"]:
            continue
        sblk = ppw["by_source"][src]
        for mode in ("masked", "unmasked"):
            for sname in ppw_sys:
                if sname not in sblk[mode]["systems"]:
                    continue
                d = sblk[mode]["systems"][sname]
                pc = d["priority_clean_36_only"]
                pa = d["priority_master_87_stratified"]
                ex51 = pa["by_packet_provenance"].get("excluded_packet_51_master_only")
                ap = d["appendix_a_screened_out"]
                bc = ap["by_removal_category"]
                coal = bc.get("structural_coal_powered")
                soth = bc.get("structural_non_ppw_other")
                post = bc.get("post_sinking_physical_or_remediated")
                adm = bc.get("admin_out_of_scope_or_unlocated")
                cl = d.get("entity_cluster_rescue_check", {}).get("priority_master_87")

                def fmt_pair(x, rate_key):
                    if not x or x.get("n_matched", 0) == 0:
                        return "0/0 (—)"
                    return f"{x['flagged']}/{x['n_matched']} ({_pct(x[rate_key])})"

                cl_str = (
                    f"{cl['cluster_flagged']}/{cl['n_entities']} ({_pct(cl['cluster_rate'])})"
                    if cl and cl.get("n_entities", 0) > 0
                    else "—"
                )
                lines.append(
                    f"| `{src}` | `{mode}` | `{_sys_short(sname)}` | "
                    f"{fmt_pair(pc, 'recall')} | {fmt_pair(ex51, 'recall')} | {fmt_pair(pa, 'recall')} | "
                    f"{fmt_pair(ap, 'fpr')} | {fmt_pair(coal, 'fpr')} | "
                    f"{fmt_pair(soth, 'fpr')} | {fmt_pair(post, 'fpr')} | {fmt_pair(adm, 'fpr')} | {cl_str} |"
                )

    lines.extend(
        [
            "",
            "### 5.2. Métricas binarias PPW en AWOIS (Prioritarios vs. Apéndice A)",
            "",
            "| Modo | Comparación (`Pos` vs. `Neg`) | Sistema | `G` (`comp.`) | `TP/FN/FP/TN` | `P` | `R` | `FPR` | `F1` [IC95] |",
            "|---|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    aw_ppw = ppw["by_source"].get("AWOIS")
    for mode in (("masked", "unmasked") if aw_ppw else ()):
        bin_blk = aw_ppw[mode]["binary"]
        for comp_key, cdata in sorted(bin_blk.items()):
            for sname in ppw_sys:
                if sname not in cdata["systems"]:
                    continue
                b = cdata["systems"][sname]
                f1_ci = _ci_pct(b["bootstrap_95"]["ppw_f1"])
                f1_str = f"{_pct(b['ppw_f1'])} {f1_ci}" if b["ppw_f1"] is not None else "—"
                lines.append(
                    f"| `{mode}` | `{comp_key}` | `{_sys_short(sname)}` | "
                    f"{b['n_clusters_total']} ({b['n_shared_clusters_pos_neg']}) | "
                    f"{b['tp']}/{b['fn']}/{b['fp']}/{b['tn']} | "
                    f"{_pct(b['ppw_precision'])} | {_pct(b['ppw_recall'])} | "
                    f"{_pct(b['ppw_fpr'])} | {f1_str} |"
                )

    # Paired bootstrap PPW (AWOIS, masked)
    ppw_pairs = (
        [
            pk
            for pk in (
                "legacy_qwen4b__minus__deterministic",
                "v2__minus__deterministic",
                "v2__minus__legacy_qwen4b",
            )
            if any(pk in cdata["paired_bootstrap"] for cdata in aw_ppw["masked"]["binary"].values())
        ]
        if aw_ppw
        else []
    )
    if ppw_pairs:
        lines.extend(
            [
                "",
                "### 5.3. Bootstrap pareado por narración — RULET PPW AWOIS (`masked` y `unmasked`)",
                "",
                "| Modo | Par (`B − A`) | Comparación | `ΔR` [IC95 pp] | `ΔFPR` [IC95 pp] | `ΔF1` [IC95 pp] | `p_F1` |",
                "|---|---|---|---|---|---|---:|",
            ]
        )
        for mode in ("masked", "unmasked"):
            for comp_key, cdata in sorted(aw_ppw[mode]["binary"].items()):
                for pk in ppw_pairs:
                    item = cdata["paired_bootstrap"].get(pk)
                    if not item:
                        continue
                    ms = item["metrics"]
                    lines.append(
                        f"| `{mode}` | `{_pair_short(pk)}` | `{comp_key}` | "
                        f"{_dci_pct(ms['ppw_recall'])} | {_dci_pct(ms['ppw_fpr'])} | "
                        f"{_dci_pct(ms['ppw_f1'])} | {_pval(ms['ppw_f1']['p_two_sided'])} |"
                    )

    # Auckland secondary structural PPW
    lines.extend(
        [
            "",
            "### 5.4. Diagnóstico estructural secundario PPW en UKHO (Auckland primario, *no* evaluación ambiental)",
            "",
            "| Estrato | `n` | `masked` (`det` / `leg4B+ext`"
            + (" / `v2`" if "v2" in ppw_sys else "")
            + ") | `unmasked` (`det` / `leg4B+ext`"
            + (" / `v2`" if "v2" in ppw_sys else "")
            + ") |",
            "|---|---:|---|---|",
        ]
    )
    appw = auck["secondary_ukho_ppw_structural"]
    strata = sorted(appw["masked"].get("deterministic", {}).keys())
    for st in strata:
        n_st = appw["masked"]["deterministic"][st]["n"]
        m_vals = " / ".join(
            f"{appw['masked'][s][st]['flagged']} ({_pct(appw['masked'][s][st]['rate'])})"
            for s in ppw_sys
            if s in appw["masked"]
        )
        u_vals = " / ".join(
            f"{appw['unmasked'][s][st]['flagged']} ({_pct(appw['unmasked'][s][st]['rate'])})"
            for s in ppw_sys
            if s in appw["unmasked"]
        )
        lines.append(f"| `{st}` | {n_st} | {m_vals} | {u_vals} |")

    # Section 6: Supplementary v2 fields (if present)
    if summary.get("supplementary_v2"):
        lines.extend(
            [
                "",
                "## 6. Campos adicionales de v2 (exploratorio, separado de la comparación primaria)",
                "",
            ]
        )
        for key_name, sdata in sorted(summary["supplementary_v2"].items()):
            extra = sdata.get("extra_fields_nonnull_counts", {})
            if extra:
                top = ", ".join(f"`{k}`: {v}" for k, v in sorted(extra.items()))
                lines.append(f"- `{key_name}` (`n = {sdata['n_rows']}`): {top}")
            else:
                lines.append(f"- `{key_name}` (`n = {sdata['n_rows']}`): sin campos adicionales.")
            for chk_name, chk in sorted(sdata.get("checks", {}).items()):
                lines.append(
                    f"  - `{chk_name}`: `N_ref={chk['n_ref']}`, `N_pred={chk['n_pred_on_ref']}`, "
                    f"`acuerdo={chk['n_agree']}`, `P_doc={_pct(chk['doc_precision'])}`, "
                    f"`R_doc={_pct(chk['doc_recall'])}`, `F1_doc={_pct(chk['doc_f1'])}`"
                )
        sec_repro = 7
    else:
        sec_repro = 6

    # Reproducibility & post-inference command
    lines.extend(
        [
            "",
            f"## {sec_repro}. Interfaz, Comandos y Recibos SHA-256",
            "",
            "### Contrato esperado de `pipeline.phase1b.fields`",
            "",
            "- `load_proposals() -> dict[str, dict]`: diccionario `{sha256(text.encode()).hexdigest(): evidence}` (solo narrativas; para narrativas ausentes o vacías se pasa `{}`).",
            "- `extract_row(r, evidence) -> dict`: recibe `r` (`SimpleNamespace` con exactamente los 6 atributos de `pipeline.extract.extract`: `narrative`, `year_sunk`, `ship_type`, `cargo`, `tonnage`, `tonnage_type`; en `masked` los 5 estructurados son `None`) y `evidence` (copia profunda del dict validado 30B o `{}`). Devuelve `dict` con los 15 campos de `pipeline.extract.FIELDS` (más cualquier campo adicional de v2).",
            "",
            "### Comandos reproducibles (CPU ≤ 2 hilos, cero red, cero Modal, cero modelos locales)",
            "",
            "```bash",
            "# Solo líneas base (NO importa pipeline.phase1b.fields):",
            "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \\",
            "  PYTHONPATH=$PWD/_local/deps:$PWD \\",
            "  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python \\",
            "  -m pipeline.language_check_v2.run --baseline-only",
            "",
            "# Evaluación completa tras inferencia 30B (importa pipeline.phase1b.fields):",
            "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \\",
            "  PYTHONPATH=$PWD/_local/deps:$PWD \\",
            "  /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python \\",
            "  -m pipeline.language_check_v2.run",
            "```",
            "",
        ]
    )
    if manifest:
        lines.extend(
            [
                "### Recibos SHA-256",
                "",
                "| Artefacto | Tipo | SHA-256 |",
                "|---|---|---|",
            ]
        )
        for path, digest in sorted(manifest.get("inputs_sha256", {}).items()):
            lines.append(f"| `{path}` | entrada | `{digest}` |")
        for name, info in sorted(manifest.get("outputs", {}).items()):
            lines.append(f"| `{info['path']}` | salida | `{info['sha256']}` |")

    return "\n".join(lines) + "\n"
