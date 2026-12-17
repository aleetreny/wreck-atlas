#!/usr/bin/env python3
"""Choose the records of the atlas from GlobalWrecks Core and Unified. Run before the other builders.

Reads only data/processed/core and data/processed/unified (never data/restricted/). Writes the
chosen records to the build cache (viewkit.VIEW), never under web/:

  globalwrecks.parquet   Core's records, completed, and the records Unified adds from the
                         sources in viewkit.ADDED, with the columns of Core and four more:
                           accounts    JSON list of further texts on the same wreck from added
                                       sources, each with its record, licence and credit;
                           text_lang   language of the main text where it is not English;
                           text_sa     the main text comes from a share-alike source;
                           atlas_terms open, declared, presumed or share_alike;
  observations.parquet   the observations behind them (Core and the added sources);
  gallery.parquet        Core's relief windows, and those Unified ties to a drawn Core wreck
                         through an added observation with an exact centre;
  clusters.parquet       resolution-5 cells of Core and Unified, for the crowded places;
  credits.json           Core's credits, with those of the added sources;
  added.json             what was added, by source, for the documentation.

How Core records are completed: a value missing in Core is taken from Unified when the
observation that gave it (lineage, else the anchor) belongs to an added source; the attributes of
one lineage group always come together. Core values are never replaced. A record that Unified
alone holds is added when its anchor is an added source; attributes given by excluded sources are
left out. Positions are never moved: only exact wreck sites are drawn by the later builders.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from viewkit import ADDED, CORE, EXCLUDED, SHARE_ALIKE, SKIP, UNIFIED, VIEW, english_type, text_lang  # noqa: E402

GROUPS = {
    "tonnage": ["tonnage", "tonnage_type"],
    "loss_date": ["loss_date", "year_sunk"],
    "year_min": ["year_min", "year_max", "period"],
    "discovery_year": ["discovery_year", "sensor"],
    "origin_port": ["origin_port", "destination_port", "origin_id", "destination_id", "intermediate_ports",
                    "origin_method", "destination_method", "origin_confidence", "destination_confidence"],
    "shipyard": ["shipyard", "build_city"],
    "engine_hp": ["engine_hp", "engine_hp_unit"],
    "cause_primary": ["cause_primary", "cause_secondary", "attacking_vessel"],
    "lives_lost": ["lives_lost", "survivors", "crew_count"],
    "cargo_category": ["cargo_category", "cargo_detail", "cargo"],
    "narrative": ["narrative", "concise_summary_en", "confidence", "text_hash"],
}
SINGLE = ["name", "nationality_flag", "vessel_type", "length_m", "depth_m", "owner", "year_built",
          "propulsion_type", "hull_material", "event_or_storm_name", "historical_significance"]
# normalised companions that follow the attribute they were derived from
FOLLOW = {"nationality_flag": ["flag"], "vessel_type": ["ship_type"]}
# what a Core record may take from an added source: all but the broad period buckets of NMHR
FILL = SINGLE + list(GROUPS)
MIN_TEXT = 80          # a text this long counts as an account of the wreck
MIN_NOTE = 25          # the Shom's short notes on a wreck (date, cause, type) are told from this length
MAX_ACCOUNTS = 3


def nullish(v):
    if v is None:
        return True
    if isinstance(v, float) and np.isnan(v):
        return True
    if isinstance(v, (list, np.ndarray)):
        return len(v) == 0
    if isinstance(v, str):
        return not v.strip()
    return False


def jload(x, empty=None):
    return json.loads(x) if isinstance(x, str) and x else ({} if empty is None else empty)


def text_or_none(v):
    return v if isinstance(v, str) and v.strip() else None


def slen(v):
    return len(v) if isinstance(v, str) else 0


def plain(v):
    """A text reduced to its letters and digits, to tell repeated texts apart from new ones."""
    return " ".join(re.findall(r"[0-9a-zà-ÿ]+", str(v or "").lower()))


def main():
    if VIEW.exists():
        shutil.rmtree(VIEW)
    VIEW.mkdir(parents=True)
    VIEW.chmod(0o700)

    core = pq.read_table(CORE / "globalwrecks.parquet").to_pandas()
    uni = pq.read_table(UNIFIED / "globalwrecks.parquet").to_pandas()
    schema = pq.read_schema(CORE / "globalwrecks.parquet")
    obs = pq.read_table(UNIFIED / "observations.parquet", columns=[
        "rid", "wreck_id", "source", "license", "attribution", "source_url", "narrative", "concise_summary_en",
        "text_withheld", "text_hash"]).to_pandas()
    core_obs_rids = set(pq.read_table(CORE / "observations.parquet", columns=["rid"]).column("rid").to_pylist())
    core_sources = set(pq.read_table(CORE / "observations.parquet", columns=["source"]).column("source").to_pylist())
    assert not core_sources & set(ADDED), core_sources & set(ADDED)
    allowed = core_sources | set(ADDED)
    unknown = set(obs.source) - allowed - set(EXCLUDED)
    assert not unknown, f"sources with no decision: {unknown}"
    src_of = dict(zip(obs.rid, obs.source))

    uni = uni.set_index("wreck_id", drop=False)
    core = core.set_index("wreck_id", drop=False)
    assert core.index.isin(uni.index).all()
    added_log = defaultdict(Counter)

    def provider(lin, anchor, group):
        return lin.get(group) or anchor

    # ---------------------------------------------------------------- Core records, completed
    u_core = uni.loc[core.index]
    u_lin = [jload(x) for x in u_core.lineage]
    c_lin = [jload(x) for x in core.lineage]
    contributed = [set() for _ in range(len(core))]
    core_cols = {c: core[c].tolist() for c in core.columns}
    u_cols = {c: u_core[c].tolist() for c in u_core.columns}
    for j in range(len(core)):
        ua = u_cols["anchor"][j]
        for g in FILL:
            cols = GROUPS.get(g, [g])
            if not all(nullish(core_cols[c][j]) for c in cols):
                continue
            if nullish(u_cols[cols[0]][j]):
                continue
            rid = provider(u_lin[j], ua, g)
            s = src_of.get(rid)
            if s not in ADDED or (g == "year_min" and s != "OXREP") or g in SKIP.get(s, ()):
                continue
            if g == "vessel_type" and not english_type(s, u_cols["vessel_type"][j]):
                continue
            if g == "origin_port" and u_cols["has_route_conflict"][j]:
                continue
            if g == "narrative" and slen(u_cols["narrative"][j]) < 1:
                continue
            for c in cols + FOLLOW.get(g, []):
                core_cols[c][j] = u_cols[c][j]
            if g == "vessel_type":
                core_cols["vessel_type"][j] = english_type(s, u_cols["vessel_type"][j])
            if g == "loss_date" and nullish(core_cols["year_for_filter"][j]):
                core_cols["year_for_filter"][j] = u_cols["year_for_filter"][j]
            if g == "origin_port":
                core_cols["has_complete_route"][j] = u_cols["has_complete_route"][j]
            if g == "narrative":
                core_cols["has_narrative"][j] = slen(core_cols["narrative"][j]) >= MIN_TEXT
            if rid != core_cols["anchor"][j]:
                c_lin[j][g] = rid
            contributed[j].add(s)
            added_log[s]["filled " + g] += 1
    core_cols["lineage"] = [json.dumps(l, sort_keys=True, separators=(",", ":")) for l in c_lin]
    core = pd.DataFrame(core_cols, index=core.index)

    # ---------------------------------------------------------------- records Unified alone holds
    new_ids = [w for w in uni.index if w not in core.index]
    newer = uni.loc[new_ids]
    keep = [src_of.get(a) in ADDED and not ADDED[src_of.get(a)].get("enrich") for a in newer.anchor]
    newer = newer[keep].copy()
    n_cols = {c: newer[c].tolist() for c in newer.columns}
    n_lin = [jload(x) for x in newer.lineage]
    for j in range(len(newer)):
        for g in FILL:
            cols = GROUPS.get(g, [g])
            s = src_of.get(provider(n_lin[j], n_cols["anchor"][j], g))
            if all(nullish(n_cols[c][j]) for c in cols):
                continue
            if g == "vessel_type":
                n_cols["vessel_type"][j] = english_type(s, n_cols["vessel_type"][j])
            if s not in allowed or g in SKIP.get(s, ()) or (g == "vessel_type" and nullish(n_cols["vessel_type"][j])):
                for c in cols + FOLLOW.get(g, []):
                    n_cols[c][j] = None
                n_lin[j].pop(g, None)
                added_log[src_of.get(n_cols["anchor"][j])]["dropped " + g] += 1
        n_cols["has_narrative"][j] = slen(n_cols["narrative"][j]) >= MIN_TEXT
    n_cols["lineage"] = [json.dumps(l, sort_keys=True, separators=(",", ":")) for l in n_lin]
    newer = pd.DataFrame(n_cols, index=newer.index)
    for a in newer.anchor:
        added_log[src_of[a]]["new records"] += 1

    view = pd.concat([core, newer[core.columns]])
    view["core_strict_open"] = view.index.isin(core.index[core.core_strict_open])

    # ---------------------------------------------------------------- further texts on the same wreck
    members = obs[obs.wreck_id.isin(view.index) & obs.source.isin(allowed)]
    texts = members[members.source.isin(ADDED) & ~members.source.map(lambda s: ADDED.get(s, {}).get("enrich", False))
                    & (members.narrative.str.len() >= np.where(members.source == "external_fr_shom", MIN_NOTE, MIN_TEXT))
                    & ~members.text_withheld.fillna(False).astype(bool)]
    by_entity = defaultdict(list)
    for r in texts.itertuples(index=False):
        by_entity[r.wreck_id].append(r)
    main_text = dict(zip(view.index, view.narrative))
    lin_of = dict(zip(view.index, view.lineage))
    anchor_of = dict(zip(view.index, view.anchor))
    accounts, langs, sa, longer = [], [], [], []
    for wid in view.index:
        lin = jload(lin_of[wid])
        main = main_text[wid] if not nullish(main_text[wid]) else None
        main_rid = lin.get("narrative") or anchor_of[wid]
        told = [plain(main)] if main else []
        acc, takes_over = [], False
        for r in sorted(by_entity.get(wid, []), key=lambda r: (-len(r.narrative), r.rid)):
            key = plain(r.narrative)
            # a text already told, word for word or inside a longer one, is not told again
            if r.rid == main_rid or any(key in t for t in told):
                continue
            a = {"rid": r.rid, "source": r.source, "license": text_or_none(r.license),
                 "attribution": text_or_none(r.attribution), "url": text_or_none(r.source_url), "text": r.narrative}
            lang = text_lang(r.source, r.narrative)
            if lang:
                a["lang"] = lang
                if text_or_none(r.concise_summary_en):
                    a["summary"] = r.concise_summary_en
            if r.source in SHARE_ALIKE:
                a["sa"] = True
            # a further text that repeats the main one and adds to it is told in its place
            if main and not takes_over and not acc and len(told[0]) >= 40 and told[0] in key:
                takes_over = True
            told.append(key)
            acc.append(a)
        acc = acc[:MAX_ACCOUNTS]
        for a in acc:
            added_log[a["source"]]["further texts"] += 1
        accounts.append(json.dumps(acc, ensure_ascii=False) if acc else None)
        longer.append(takes_over)
        s = src_of.get(main_rid) if main else None
        langs.append(text_lang(s, main) if s else None)
        sa.append(bool(s in SHARE_ALIKE) if s else False)
    view["accounts"] = accounts
    view["text_lang"] = langs
    view["text_sa"] = sa
    # a record whose own text was left out, or repeated at more length, tells the first further text
    promote = [j for j, (m, a, t) in enumerate(zip(view.narrative, accounts, longer))
               if isinstance(a, str) and (nullish(m) or t)]
    for j in promote:
        acc = json.loads(accounts[j])
        a = acc.pop(0)
        lin = jload(view.lineage.iat[j])
        lin["narrative"] = a["rid"]
        view.iat[j, view.columns.get_loc("narrative")] = a["text"]
        view.iat[j, view.columns.get_loc("concise_summary_en")] = a.get("summary")
        view.iat[j, view.columns.get_loc("has_narrative")] = len(a["text"]) >= MIN_TEXT
        view.iat[j, view.columns.get_loc("lineage")] = json.dumps(lin, sort_keys=True, separators=(",", ":"))
        view.iat[j, view.columns.get_loc("accounts")] = json.dumps(acc, ensure_ascii=False) if acc else None
        view.iat[j, view.columns.get_loc("text_lang")] = a.get("lang")
        view.iat[j, view.columns.get_loc("text_sa")] = bool(a.get("sa"))
        added_log[a["source"]]["texts told first" if not longer[j] else "longer texts told instead"] += 1
    accounts = view.accounts.tolist()
    lin_of = dict(zip(view.index, view.lineage))

    # the sources a record names: Core's, and the added ones that gave it something shown
    shown = []
    contrib_of = dict(zip(core.index, contributed))
    acc_src = {wid: {a["source"] for a in jload(x, [])} for wid, x in zip(view.index, accounts) if isinstance(x, str)}
    for wid, srcs, anchor in zip(view.index, view.sources, view.anchor):
        base = [s.strip() for s in str(srcs or "").split("|") if s.strip()]
        if wid in contrib_of:
            base = [s for s in base if s in core_sources]
            extra = contrib_of[wid] | acc_src.get(wid, set())
        else:
            lin = jload(lin_of[wid])
            given = {src_of.get(r) for r in lin.values()} | {src_of.get(anchor)}
            base = [s for s in base if s in given and s in allowed]
            extra = acc_src.get(wid, set())
        shown.append(" | ".join(base + sorted(extra - set(base))))
    view["sources"] = shown

    def terms(srcs):
        t = {ADDED[s]["terms"] if s in ADDED else "open" for s in srcs.split(" | ") if s}
        for k in ("share_alike", "declared", "presumed"):
            if k in t:
                return k
        return "open"
    view["atlas_terms"] = [terms(s) for s in view.sources]

    # ---------------------------------------------------------------- write
    out = pa.Table.from_pandas(view.reset_index(drop=True), preserve_index=False)
    cast = []
    for f in schema:
        cast.append(out.column(f.name).cast(f.type))
    extra_fields = [("accounts", pa.string()), ("text_lang", pa.string()), ("text_sa", pa.bool_()), ("atlas_terms", pa.string())]
    table = pa.Table.from_arrays(cast + [out.column(n).cast(t) for n, t in extra_fields],
                                 names=[f.name for f in schema] + [n for n, _ in extra_fields])
    pq.write_table(table, VIEW / "globalwrecks.parquet")

    o_all = pq.read_table(UNIFIED / "observations.parquet").to_pandas()
    o_keep = o_all[o_all.rid.isin(core_obs_rids) | (o_all.wreck_id.isin(view.index) & o_all.source.isin(ADDED))]
    pq.write_table(pa.Table.from_pandas(o_keep.reset_index(drop=True), preserve_index=False), VIEW / "observations.parquet")

    # relief windows: Core's, then those Unified ties to a drawn Core wreck through an added observation
    cg = pq.read_table(CORE / "gallery.parquet").to_pandas()
    ug = pq.read_table(UNIFIED / "gallery.parquet").to_pandas()
    drawn = set(core.index[(core.record_kind == "wreck_site") & core.has_exact_coords.astype(bool)])
    more = ug[~ug.rid.isin(set(cg.rid)) & ug.wreck_id.isin(drawn) & ug.rid.map(src_of).isin(ADDED)
              & (ug.coord_precision == "exact")].copy()
    have = set(cg.wreck_id)
    more = more.sort_values(["wreck_id", "primary", "rid"], ascending=[True, False, True])
    first = ~more.wreck_id.duplicated()
    more["primary"] = first & ~more.wreck_id.isin(have)
    for s in more.rid.map(src_of):
        added_log[s]["relief windows"] += 1
    gal = pd.concat([cg, more[cg.columns]], ignore_index=True)
    pq.write_table(pa.Table.from_pandas(gal, preserve_index=False).cast(pq.read_schema(CORE / "gallery.parquet")),
                   VIEW / "gallery.parquet")

    cl = pd.concat([pq.read_table(CORE / "clusters.parquet").to_pandas().assign(view="core"),
                    pq.read_table(UNIFIED / "clusters.parquet").to_pandas().assign(view="unified")], ignore_index=True)
    cl = cl[cl.resolution == 5]
    pq.write_table(pa.Table.from_pandas(cl, preserve_index=False), VIEW / "clusters.parquet")

    credits = json.loads((CORE / "credits.json").read_text())
    ucred = json.loads((UNIFIED / "credits.json").read_text())
    for s in ADDED:
        credits["sources"][s] = {**ucred["sources"][s], "atlas_terms": ADDED[s]["terms"], "atlas_why": ADDED[s]["why"]}
    credits["excluded"] = {s: {"credit": ucred["sources"][s]["credit"], "why": why} for s, why in EXCLUDED.items()}
    (VIEW / "credits.json").write_text(json.dumps(credits, ensure_ascii=False, indent=1))

    mapped = (view.record_kind == "wreck_site") & view.has_exact_coords.astype(bool) & view.lat.notna() & view.lon.notna()
    summary = {"entities": int(len(view)), "core_entities": int(len(core)), "added_entities": int(len(newer)),
               "sites_exact": int(mapped.sum()), "by_terms": Counter(view.atlas_terms).most_common(),
               "added": {k: dict(v) for k, v in sorted(added_log.items())}}
    (VIEW / "added.json").write_text(json.dumps(summary, indent=1, default=int))
    for p in VIEW.iterdir():
        p.chmod(0o600)
    print(json.dumps({k: v for k, v in summary.items() if k != "added"}, default=int))
    for k, v in summary["added"].items():
        print(" ", k, dict(v))


if __name__ == "__main__":
    main()
