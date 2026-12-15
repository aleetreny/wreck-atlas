"""Evaluate ports_v2 against the full v1 fields/linked dataset and run v1 route checks.

Writes audit artifacts strictly inside data/interim/ports_v2/.
Does NOT modify data/interim/fields.parquet, data/interim/ports.parquet, or data/processed/.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import pandas as pd

from pipeline.acquire import atomic
from pipeline.extract import (
    DEFAULT_COUNTRY,
    normport,
    port as clean_port,
    ports as load_v1_ports,
)
from pipeline.normalize import clean
from pipeline.ports_v2 import CACHE_DIR, SCHEMA_COLUMNS, Locator
from pipeline.product import assemble

FLAGSHIP_PORTS = [
    "LONDON",
    "LIVERPOOL",
    "GLASGOW",
    "HULL",
    "TYNE",
    "ROTTERDAM",
    "SINGAPORE",
    "HOBART TAS",
    "SYDNEY",
    "BELFAST",
    "MARSEILLES",
    "BATAVIA",
]
REGIONAL_BAD_HINT_RE = re.compile(
    r"\?|\b(?:UNKNOWN|VARIOUS|HULK|ORDER[S]?|UNSPECIFIED|LOCAL|NOT KNOWN|FISHING)\b",
    re.I,
)


def simulate_fixed_id(source: str, hint_raw, by_country: dict) -> str | bool | None:
    """Replicate regional_fields()'s exact fixed_id calculation (str, False, or None)."""
    if source not in ("NS", "WAM", "AUCHD"):
        return None
    raw = clean(hint_raw)
    if not raw or "," not in raw:
        return None
    if raw.upper() in {"NA", "N/A", "NIL", "NOT APPLICABLE"} or REGIONAL_BAD_HINT_RE.search(raw):
        return None
    city = clean_port(raw.upper())
    if not city:
        return None
    country = normport(raw.split(",")[-1])
    match = by_country.get((normport(city), DEFAULT_COUNTRY.get(country, country)))
    return match if match else False


def verify_schema_and_preservation(loc: Locator) -> dict:
    v1_ports_disk = pd.read_parquet("data/interim/ports.parquet")
    v1_ports_fn, _, v1_by_country = load_v1_ports()
    actual = loc.ports
    if list(actual.columns) != list(v1_ports_disk.columns) or list(actual.columns) != SCHEMA_COLUMNS:
        raise ValueError(f"Column mismatch: {list(actual.columns)} vs {list(v1_ports_disk.columns)}")
    for col in SCHEMA_COLUMNS:
        if actual[col].dtype != v1_ports_disk[col].dtype:
            raise ValueError(
                f"Dtype mismatch on {col}: {actual[col].dtype} vs {v1_ports_disk[col].dtype}"
            )
    if not actual.port_id.is_unique or actual.port_id.isna().any():
        raise ValueError("Non-unique or null port_id in loc.ports")
    if not (actual.lat.between(-90.0, 90.0).all() and actual.lon.between(-180.0, 180.0).all()):
        raise ValueError("Out-of-range coordinates in loc.ports")
    missing_keys = set(v1_ports_disk.port_id) - set(actual.port_id)
    if missing_keys:
        raise ValueError(f"Lost {len(missing_keys)} v1 port keys")
    preserved = actual.set_index("port_id").loc[v1_ports_disk.port_id]
    pd.testing.assert_frame_equal(
        preserved,
        v1_ports_disk.set_index("port_id"),
        check_dtype=False,
        check_exact=True,
    )
    if loc.country != v1_by_country:
        raise ValueError("loc.country differs from extract.ports()[2]")
    extra = actual[~actual.port_id.isin(set(v1_ports_disk.port_id))]
    return {
        "v1_ports": len(v1_ports_disk),
        "v2_ports": len(actual),
        "added_ports": len(extra),
        "added_features": extra.feature.value_counts().to_dict(),
        "added_licenses": extra.license.value_counts().to_dict(),
        "by_country_keys": len(loc.country),
        "schema_exact_match": True,
        "v1_rows_verbatim_match": True,
        "v1_fn_matches_disk": len(v1_ports_fn) == len(v1_ports_disk),
    }


def run_route_checks(core_df: pd.DataFrame, ports_df: pd.DataFrame, label: str) -> dict:
    """Apply the exact same route construction and integrity assertions as v1 product.graph + verify.py."""
    routes = core_df.loc[
        core_df.origin_id.notna()
        & core_df.destination_id.notna()
        & core_df.origin_id.ne(core_df.destination_id),
        ["wreck_id", "origin_id", "destination_id", "lat", "lon", "year_sunk"],
    ].copy()
    valid_ports = set(ports_df.port_id)
    for slot in ("origin", "destination"):
        orphans = set(core_df[slot + "_id"].dropna()) - valid_ports
        if orphans:
            raise ValueError(f"[{label}] Orphan {slot}_id in core: {list(orphans)[:5]}")
    used = set(routes.origin_id) | set(routes.destination_id)
    if ports_df.port_id.duplicated().any() or (used - valid_ports):
        raise ValueError(f"[{label}] Broken port reference in routes")
    # Same-port pairs rejected from routes.
    same_port = int(
        (
            core_df.origin_id.notna()
            & core_df.destination_id.notna()
            & core_df.origin_id.eq(core_df.destination_id)
        ).sum()
    )
    # DuckDB SQL join parity identical to pipeline/verify.py:272.
    with duckdb.connect(":memory:") as con:
        con.register("routes", routes)
        con.register("globalwrecks", core_df[["wreck_id", "origin_id", "destination_id"]])
        con.register("ports", ports_df[["port_id", "name", "country", "lat", "lon"]])
        n_join = con.execute(
            "SELECT count(*) FROM routes "
            "JOIN globalwrecks USING(wreck_id) "
            "JOIN ports a ON a.port_id=routes.origin_id "
            "JOIN ports b ON b.port_id=routes.destination_id "
            "WHERE a.port_id<>b.port_id"
        ).fetchone()[0]
        if n_join != len(routes):
            raise ValueError(f"[{label}] DuckDB route join mismatch: {n_join} != {len(routes)}")
        # Check no duplicate wreck_id in routes and valid JSON round-trip.
        if not routes.wreck_id.is_unique:
            raise ValueError(f"[{label}] Duplicate wreck_id in routes")
        n_json = len(json.loads(routes.to_json(orient="records")))
        if n_json != len(routes):
            raise ValueError(f"[{label}] JSON route count mismatch: {n_json} != {len(routes)}")
    return {
        "entities": int(len(core_df)),
        "origin_port_nonnull": int(core_df.origin_port.notna().sum()),
        "destination_port_nonnull": int(core_df.destination_port.notna().sum()),
        "origin_id_nonnull": int(core_df.origin_id.notna().sum()),
        "destination_id_nonnull": int(core_df.destination_id.notna().sum()),
        "both_ports_nonnull": int((core_df.origin_port.notna() & core_df.destination_port.notna()).sum()),
        "both_ids_nonnull": int((core_df.origin_id.notna() & core_df.destination_id.notna()).sum()),
        "same_port_excluded": same_port,
        "routes": int(len(routes)),
        "unique_ports_used_in_routes": int(len(used)),
        "unique_od_pairs": int(routes[["origin_id", "destination_id"]].drop_duplicates().shape[0]),
        "tier1_v1_rule": int((core_df.tier == 1).sum()),
        "tier2_v1_rule": int((core_df.tier == 2).sum()),
        "tier3_v1_rule": int((core_df.tier == 3).sum()),
        "duckdb_join_verified": True,
        "json_roundtrip_verified": True,
        "orphan_ports": 0,
    }


def evaluate(out_dir: Path = CACHE_DIR) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    loc = Locator(out_dir)
    init_sec = time.monotonic() - t0
    preservation = verify_schema_and_preservation(loc)

    fields = pd.read_parquet("data/interim/fields.parquet")
    obs = pd.read_parquet(
        "data/interim/observations.parquet",
        columns=[
            "rid",
            "source",
            "exclusion",
            "origin_hint",
            "destination_hint",
            "year_sunk",
            "narrative",
            "lat",
            "lon",
        ],
    )
    merged = fields.merge(obs, on="rid", how="left", validate="1:1")
    port_lookup = loc.ports.set_index("port_id")[["name", "country", "gazetteer", "feature", "lat", "lon"]].to_dict("index")

    v2_orig_id = [None] * len(merged)
    v2_dest_id = [None] * len(merged)
    v2_orig_m = [None] * len(merged)
    v2_dest_m = [None] * len(merged)
    v2_orig_c = [0.0] * len(merged)
    v2_dest_c = [0.0] * len(merged)

    methods_all = Counter()
    methods_ok = Counter()
    fixed_false_ok = Counter()
    by_source_ok = defaultdict(Counter)
    flagship_ok = {k: Counter() for k in FLAGSHIP_PORTS}
    unmatched_ok = Counter()
    unmatched_ok_reason = defaultdict(Counter)
    newly_matched_rows = []
    changed_rows = []
    dropped_rows = []
    ambiguous_rows = []
    conf_bins_ok = Counter()

    t1 = time.monotonic()
    for i, r in enumerate(merged.itertuples(index=False)):
        is_ok = pd.isna(r.exclusion)
        has_struct = r.source in ("NS", "WAM", "AUCHD") and (
            bool(clean(r.origin_hint)) or bool(clean(r.destination_hint))
        )
        for slot in ("origin", "destination"):
            pname = getattr(r, slot + "_port")
            if pd.isna(pname) or not str(pname).strip():
                continue
            pname_s = str(pname)
            v1_id = getattr(r, slot + "_id")
            v1_id_s = None if pd.isna(v1_id) else str(v1_id)
            hint_val = getattr(r, slot + "_hint") if has_struct else None
            # Only pass fixed_id when the slot actually came from regional_fields.
            fixed = simulate_fixed_id(str(r.source), hint_val, loc.country) if has_struct else None
            pid, method, conf = loc.resolve(
                pname_s,
                source=r.source,
                text=r.narrative,
                hint=hint_val,
                fixed_id=fixed,
                year=r.year_sunk,
            )
            # Contract sanity assertions on every single call.
            if pid is not None and not isinstance(pid, str):
                raise TypeError(f"Bad port_id type: {type(pid)} for {pname_s!r}")
            if not isinstance(method, str) or not method:
                raise TypeError(f"Bad method: {method!r}")
            if not isinstance(conf, float) or not (0.0 <= conf <= 1.0):
                raise ValueError(f"Bad confidence {conf!r} for {pname_s!r}")
            if (pid is None) != (conf == 0.0):
                raise ValueError(f"Inconsistent (pid={pid!r}, conf={conf!r}) for {pname_s!r}")
            if pid is not None and pid not in port_lookup:
                raise ValueError(f"Returned unknown port_id {pid!r} for {pname_s!r}")

            if slot == "origin":
                v2_orig_id[i], v2_orig_m[i], v2_orig_c[i] = pid, method, conf
            else:
                v2_dest_id[i], v2_dest_m[i], v2_dest_c[i] = pid, method, conf

            methods_all[method] += 1
            if not is_ok:
                continue

            methods_ok[method] += 1
            if fixed is False:
                fixed_false_ok["total"] += 1
                fixed_false_ok["resolved" if pid else "unresolved"] += 1
                fixed_false_ok[f"method:{method}"] += 1

            src = str(r.source)
            by_source_ok[src]["mentions"] += 1
            by_source_ok[src]["v1_matched" if v1_id_s else "v1_unmatched"] += 1
            by_source_ok[src]["v2_matched" if pid else "v2_unmatched"] += 1

            pu = pname_s.upper().strip()
            if pu in flagship_ok:
                flagship_ok[pu]["total"] += 1
                if v1_id_s:
                    flagship_ok[pu]["v1_matched"] += 1
                if pid:
                    flagship_ok[pu]["v2_matched"] += 1
                    flagship_ok[pu][f"v2:{pid}"] += 1
                else:
                    flagship_ok[pu][f"rej:{method}"] += 1

            if pid is not None:
                if conf >= 0.95:
                    conf_bins_ok["0.95-1.00"] += 1
                elif conf >= 0.90:
                    conf_bins_ok["0.90-0.94"] += 1
                elif conf >= 0.85:
                    conf_bins_ok["0.85-0.89"] += 1
                elif conf >= 0.80:
                    conf_bins_ok["0.80-0.84"] += 1
                else:
                    conf_bins_ok["<0.80"] += 1
            else:
                unmatched_ok[pu] += 1
                unmatched_ok_reason[pu][method] += 1
                if method.startswith("ambiguous") or method == "conflicting_inline_qualifier":
                    ambiguous_rows.append(
                        dict(
                            rid=r.rid,
                            source=src,
                            slot=slot,
                            name=pname_s,
                            hint=clean(hint_val) or "",
                            method=method,
                            year=None if pd.isna(r.year_sunk) else int(r.year_sunk),
                            text_snippet=(clean(r.narrative) or "")[:180],
                        )
                    )

            if v1_id_s is None and pid is not None:
                info = port_lookup[pid]
                newly_matched_rows.append(
                    dict(
                        rid=r.rid,
                        source=src,
                        slot=slot,
                        name=pname_s,
                        hint=clean(hint_val) or "",
                        v2_id=pid,
                        v2_name=info["name"],
                        v2_country=info["country"],
                        v2_feature=info["feature"],
                        method=method,
                        confidence=round(conf, 4),
                        fixed_was_false=(fixed is False),
                        year=None if pd.isna(r.year_sunk) else int(r.year_sunk),
                        text_snippet=(clean(r.narrative) or "")[:180],
                    )
                )
            elif v1_id_s is not None and pid is None:
                v1i = port_lookup[v1_id_s]
                dropped_rows.append(
                    dict(
                        rid=r.rid,
                        source=src,
                        slot=slot,
                        name=pname_s,
                        hint=clean(hint_val) or "",
                        v1_id=v1_id_s,
                        v1_name=v1i["name"],
                        v1_country=v1i["country"],
                        method=method,
                        year=None if pd.isna(r.year_sunk) else int(r.year_sunk),
                        text_snippet=(clean(r.narrative) or "")[:180],
                    )
                )
            elif v1_id_s is not None and pid is not None and v1_id_s != pid:
                v1i = port_lookup[v1_id_s]
                v2i = port_lookup[pid]
                changed_rows.append(
                    dict(
                        rid=r.rid,
                        source=src,
                        slot=slot,
                        name=pname_s,
                        hint=clean(hint_val) or "",
                        v1_id=v1_id_s,
                        v1_name=v1i["name"],
                        v1_country=v1i["country"],
                        v2_id=pid,
                        v2_name=v2i["name"],
                        v2_country=v2i["country"],
                        method=method,
                        confidence=round(conf, 4),
                        year=None if pd.isna(r.year_sunk) else int(r.year_sunk),
                        text_snippet=(clean(r.narrative) or "")[:180],
                    )
                )

    resolve_sec = time.monotonic() - t1

    fields_v2 = fields.copy()
    fields_v2["origin_id"] = pd.Series(v2_orig_id, dtype=fields["origin_id"].dtype)
    fields_v2["destination_id"] = pd.Series(v2_dest_id, dtype=fields["destination_id"].dtype)

    # Observation-level metrics across ALL fields, exclusion.isna(), no_position, historical_event.
    def obs_stats(f_df: pd.DataFrame, mask: pd.Series) -> dict:
        s = f_df.loc[mask]
        op = s.origin_port.notna()
        dp = s.destination_port.notna()
        oi = s.origin_id.notna()
        di = s.destination_id.notna()
        both = oi & di
        diff = both & s.origin_id.ne(s.destination_id)
        return {
            "rows": int(mask.sum()),
            "mentions": int(op.sum() + dp.sum()),
            "matched": int(oi.sum() + di.sum()),
            "match_rate": round(float((oi.sum() + di.sum()) / max(int(op.sum() + dp.sum()), 1)), 4),
            "both_ports": int((op & dp).sum()),
            "both_matched": int(both.sum()),
            "obs_routes_distinct": int(diff.sum()),
            "obs_same_port": int((both & ~diff).sum()),
        }

    slices = {
        "all_fields": pd.Series(True, index=merged.index),
        "admitted_excl_na": merged.exclusion.isna(),
        "excluded_any": merged.exclusion.notna(),
        "no_position": merged.exclusion.eq("no_position").fillna(False),
        "historical_event": merged.exclusion.eq("historical_event").fillna(False),
        "withdrawn_or_uncertain": merged.exclusion.eq("withdrawn_or_uncertain").fillna(False),
    }
    obs_summary = {
        k: {"v1": obs_stats(fields, m), "v2": obs_stats(fields_v2, m)}
        for k, m in slices.items()
    }

    # Exact v1 entity assembly + route verification (strictly filtered to exclusion.isna() via linked.parquet).
    linked = pd.read_parquet("data/interim/linked.parquet")
    if linked.exclusion.notna().any():
        raise ValueError("linked.parquet contains excluded rows")
    v1_ports_disk = pd.read_parquet("data/interim/ports.parquet")
    core_v1 = assemble(linked.merge(fields, on="rid", how="left", validate="1:1"))
    core_v2 = assemble(linked.merge(fields_v2, on="rid", how="left", validate="1:1"))
    routes_v1 = run_route_checks(core_v1, v1_ports_disk, "v1")
    routes_v2 = run_route_checks(core_v2, loc.ports, "v2")

    # Sanity check against published core/routes.parquet for v1 parity.
    pub_routes = pd.read_parquet("data/processed/core/routes.parquet")
    if routes_v1["routes"] != len(pub_routes):
        raise ValueError(f"v1 baseline mismatch vs published routes: {routes_v1['routes']} vs {len(pub_routes)}")

    # Save audit CSVs inside data/interim/ports_v2/.
    new_df = pd.DataFrame(newly_matched_rows)
    chg_df = pd.DataFrame(changed_rows)
    drp_df = pd.DataFrame(dropped_rows)
    amb_df = pd.DataFrame(ambiguous_rows)

    new_summary = (
        new_df.groupby(["name", "source", "v2_id", "v2_name", "v2_country", "method", "confidence"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
        if not new_df.empty
        else pd.DataFrame()
    )
    chg_summary = (
        chg_df.groupby(["name", "source", "v1_id", "v1_name", "v1_country", "v2_id", "v2_name", "v2_country", "method"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
        if not chg_df.empty
        else pd.DataFrame()
    )
    drp_summary = (
        drp_df.groupby(["name", "source", "v1_id", "v1_name", "v1_country", "method"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
        if not drp_df.empty
        else pd.DataFrame()
    )
    rem_rows = [
        dict(
            name=nm,
            count=cnt,
            top_reason=unmatched_ok_reason[nm].most_common(1)[0][0],
            reasons=json.dumps(dict(unmatched_ok_reason[nm]), sort_keys=True),
        )
        for nm, cnt in unmatched_ok.most_common(300)
    ]

    for fname, df in [
        ("newly_matched_summary.csv", new_summary),
        ("changed_v1_to_v2.csv", chg_summary),
        ("dropped_v1_to_none.csv", drp_summary),
        ("top_remaining_unmatched.csv", pd.DataFrame(rem_rows)),
    ]:
        atomic(out_dir / fname, df.to_csv(index=False).encode("utf-8"))

    # Stratified audit sample (deterministic) of newly matched & ambiguous mentions.
    if not new_df.empty:
        sample_parts = []
        for method_name, grp in new_df.groupby("method", sort=True):
            n_take = min(len(grp), 20 if len(grp) >= 50 else 10)
            sample_parts.append(grp.sort_values(["rid", "slot"]).sample(n=n_take, random_state=20261215))
        sample_new = pd.concat(sample_parts, ignore_index=True)
    else:
        sample_new = pd.DataFrame()
    atomic(out_dir / "audit_sample_newly_matched.csv", sample_new.to_csv(index=False).encode("utf-8"))
    if not amb_df.empty:
        sample_amb = amb_df.sort_values(["rid", "slot"]).sample(
            n=min(len(amb_df), 120), random_state=20261215
        )
    else:
        sample_amb = pd.DataFrame()
    atomic(out_dir / "audit_sample_ambiguous.csv", sample_amb.to_csv(index=False).encode("utf-8"))
    atomic(out_dir / "audit_all_changed_rows.csv", chg_df.to_csv(index=False).encode("utf-8"))
    atomic(out_dir / "audit_all_dropped_rows.csv", drp_df.to_csv(index=False).encode("utf-8"))

    # Save exact resolved v2 ports & route preview inside data/interim/ports_v2/ (compact, <1 MB).
    loc.ports.to_parquet(out_dir / "ports_v2_preview.parquet", index=False, compression="zstd")

    total_calls = int(sum(methods_all.values()))
    report = {
        "timing_sec": {
            "init": round(init_sec, 3),
            "resolve_all_mentions": round(resolve_sec, 3),
            "total_calls": total_calls,
            "us_per_call": round(resolve_sec * 1e6 / max(total_calls, 1), 1),
        },
        "preservation": preservation,
        "observation_slices": obs_summary,
        "routes_v1_core": routes_v1,
        "routes_v2_core": routes_v2,
        "route_delta": routes_v2["routes"] - routes_v1["routes"],
        "route_multiplier": round(routes_v2["routes"] / max(routes_v1["routes"], 1), 3),
        "diff_counts_admitted": {
            "newly_matched": int(len(new_df)),
            "changed_port_id": int(len(chg_df)),
            "dropped_to_none": int(len(drp_df)),
            "same_port_id": int(
                obs_summary["admitted_excl_na"]["v1"]["matched"] - len(chg_df) - len(drp_df)
            ),
            "still_unmatched": int(
                obs_summary["admitted_excl_na"]["v1"]["mentions"]
                - obs_summary["admitted_excl_na"]["v1"]["matched"]
                - len(new_df)
            ),
        },
        "methods_admitted": dict(methods_ok.most_common()),
        "methods_all": dict(methods_all.most_common()),
        "confidence_bins_admitted": dict(sorted(conf_bins_ok.items())),
        "fixed_id_false_admitted": dict(fixed_false_ok.most_common()),
        "by_source_admitted": {
            k: dict(v) for k, v in sorted(by_source_ok.items(), key=lambda x: -x[1]["mentions"])
        },
        "flagship_ports_admitted": {k: dict(v) for k, v in flagship_ok.items()},
    }
    atomic(
        out_dir / "eval_v1_metrics.json",
        (json.dumps(report, indent=2, sort_keys=False) + "\n").encode("utf-8"),
    )
    return report


if __name__ == "__main__":
    rep = evaluate()
    print(
        json.dumps(
            {
                "timing_sec": rep["timing_sec"],
                "preservation": rep["preservation"],
                "admitted": rep["observation_slices"]["admitted_excl_na"],
                "all_fields": rep["observation_slices"]["all_fields"],
                "routes_v1": rep["routes_v1_core"]["routes"],
                "routes_v2": rep["routes_v2_core"]["routes"],
                "route_delta": rep["route_delta"],
                "route_multiplier": rep["route_multiplier"],
                "diff_counts_admitted": rep["diff_counts_admitted"],
                "fixed_id_false_admitted": rep["fixed_id_false_admitted"],
                "confidence_bins_admitted": rep["confidence_bins_admitted"],
                "methods_admitted": rep["methods_admitted"],
            },
            indent=2,
        )
    )
