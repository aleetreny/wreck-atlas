"""Unit and simulated v2 integration tests for ``pipeline.language_check_v2``.

Runs offline with zero network, zero Modal, zero models, zero access to
``data/restricted/``, and zero dependence on ``pipeline.phase1b.fields`` existing.
"""

from __future__ import annotations

import hashlib
import importlib.abc
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace

import numpy as np
import pandas as pd

from pipeline.extract import FIELDS, extract
from pipeline.historical_check.acquire_rulet import sha256_file
from pipeline.language_check_v2.adapters import (
    LEGACY_RAW_FIELDS,
    ArchivedReader,
    build_systems,
    is_ppw_flagged,
    load_archived_reader,
    load_v2_hooks,
    make_stub,
    sha256_text,
)
from pipeline.language_check_v2.cohorts import CohortsBundle, attach_cluster_keys
from pipeline.language_check_v2.metrics import (
    FieldEvalArrays,
    build_bootstrap_design,
    coerce_int_array,
    compare_field_pair,
    evaluate_auckland_predictions,
    prepare_auckland_references,
    score_field_arrays,
)
from pipeline.language_check_v2.run import (
    COORD_PAIR_RE,
    RESTRICTED_PATH_RE,
    assert_coordinate_free_payload,
    run_evaluation,
)
from pipeline.llm import REV as LEGACY_REV
from pipeline.llm import VERSION as LEGACY_VERSION


class _BlockImportFinder(importlib.abc.MetaPathFinder):
    def __init__(self, blocked_prefix: str) -> None:
        self.blocked_prefix = blocked_prefix
        self.attempted: list[str] = []

    def find_spec(self, fullname: str, path=None, target=None):
        if fullname == self.blocked_prefix or fullname.startswith(self.blocked_prefix + "."):
            self.attempted.append(fullname)
            raise AssertionError(f"Forbidden import attempted: {fullname}")
        return None


def _synthetic_bundle() -> tuple[CohortsBundle, list[str], str, str, str]:
    # 12 Auckland-like rows across 10 unique narratives (2 duplicate pairs)
    narr_dup = "TORPEDOED AND SUNK BY GERMAN RAIDER."
    narrs = [
        "BUILT 1924 BY WORKMAN, CLARK & CO, BELFAST. PASSAGE CARDIFF FOR BREST. TORPEDOED BY U-47. 3 CREW LOST.",
        "BUILT 1930 BY HARLAND & WOLFF, BELFAST. PASSAGE LIVERPOOL FOR HALIFAX. MINED. NO LOSS OF LIFE.",
        narr_dup,
        narr_dup,
        "CONSTRUCTED 1919 AT GLASGOW BY CLYDE YARD LTD. SAILED FROM LONDON TO NEW YORK. BOMBED BY AIRCRAFT. 5 MEN DROWNED.",
        "SHELLED AND SUNK BY U-99. MASTER AND 2 CREW KILLED.",
        "STRUCK A MINE AND SANK. ALL HANDS SAVED.",
        "VESSEL BUILT IN 1938 BY SWAN HUNTER, WALLSEND. TORPEDOED. 12 LOST.",
        "LOST BY COLLISION IN FOG. 1 KILLED.",
        "CARRYING CRUDE OIL. DESTROYED BY FIRE.",
        "FOUNDERED IN HEAVY GALE.",
        "TANKER SUNK BY U-100.",
    ]
    auck_rows = []
    specs = [
        (1924, "Torpedo", "Cardiff", "Belfast", "U-47", "3", None, "Workman, Clark & Co", "Alpha Line", "Cargo", 3000, None),
        (1930, "Mine", "Liverpool", "Belfast", None, None, "all", "Harland & Wolff", "Beta Line", "Coal Boat", 2500, "STEAM"),
        (None, "Torpedo", None, None, "Atlantis", "10", "15", None, None, "Cargo", 4000, "MOTOR"),
        (None, "Torpedo", None, None, "Atlantis", "10", "15", None, None, "Cargo", 4000, "MOTOR"),
        (1919, "Bomb", "London", "Glasgow", None, "5", "20", "Clyde Yard Ltd", "Gamma Co", "Cargo", 2000, "STEAM"),
        (None, "Shelling", None, None, "U-99", "Master and 2 crew", None, None, None, "Cargo", 1800, "STEAM"),
        (None, "Mine", None, None, None, None, "all", None, None, "Fishing", 200, "MOTOR"),
        (1938, "Torpedo", None, "Wallsend", None, "12", "30", "Swan Hunter", "Delta Ltd", "Cargo", 5000, "STEAM"),
        (None, "Collision", None, None, None, "1", "10", None, None, "Cargo", 1500, "STEAM"),
        (None, "Fire", None, None, None, None, None, None, None, "Tanker", 6000, "STEAM TANKER"),
        (None, "Accident", None, None, None, None, None, None, None, "Cargo", 300, None),
        (None, "Torpedo", None, None, "U-100", None, None, None, None, "Tanker", 7000, "MOTOR TANKER"),
    ]
    for i, (narr, sp) in enumerate(zip(narrs, specs)):
        yb, cause, op, bc, atk, killed, surv, yard, owner, vtype, gt, stype = sp
        auck_rows.append(
            {
                "Record ID": f"A{i}",
                "rid": f"UKHO:{i}",
                "wreck_id": f"W{i}",
                "source": "UKHO",
                "narrative": narr,
                "Year Built": yb,
                "Destroyed damaged by": cause,
                "Departure ports 1": op,
                "Departure ports 2": None,
                "Departure ports ALL": op,
                "Date of Attack": "1942-05-01",
                "Place Built": bc,
                "Attacker name": atk,
                "Killed": killed,
                "Survivors": surv,
                "Builders Yard": yard,
                "Owner date of loss": owner,
                "Management Company": None,
                "Type of Vessel": vtype,
                "Gross Tonnage": gt,
                "year_sunk": 1942,
                "ship_type": stype,
                "cargo": "OIL" if vtype == "Tanker" else None,
                "tonnage": gt,
                "tonnage_type": "gross",
            }
        )
    auck_df = attach_cluster_keys(pd.DataFrame(auck_rows))

    # RULET AWOIS: 4 rows
    rulet_pos_tanker = "OIL TANKER, 6500 GT, BUILT 1928, SUNK BY TORPEDO."
    rulet_pos_plain = "SURVEY REPORT 1970. WRECK CLEARED."
    rulet_neg_coal = "WOODEN COAL BARGE, 250 GT, BUILT 1898."
    rulet_rows = [
        {
            "rid": "AWOIS:1",
            "wreck_id": "WA1",
            "source": "AWOIS",
            "match_method": "explicit_awois_id",
            "narrative": rulet_pos_tanker,
            "year_sunk": None,
            "ship_type": None,
            "cargo": None,
            "tonnage": None,
            "tonnage_type": None,
            "ref_year_built": 1928,
            "ref_cause_primary": "torpedo",
            "ref_cause_kind": "unambiguous",
            "ref_propulsion_type": "steam",
            "ref_origin_port": "HOUSTON",
            "ref_destination_port": "NEW YORK",
            "ref_shipyard": "SUN SB",
            "ref_build_city": "CHESTER",
            "ref_owner": "OIL CO",
            "ref_owner_relaxed": "OIL",
            "ref_shipyard_relaxed": "SUN",
            "ref_gross_tonnage_raw": "6,500 GT",
        },
        {
            "rid": "AWOIS:2",
            "wreck_id": "WA2",
            "source": "AWOIS",
            "match_method": "univocal_cname_district",
            "narrative": rulet_pos_plain,
            "year_sunk": None,
            "ship_type": None,
            "cargo": None,
            "tonnage": None,
            "tonnage_type": None,
            "ref_year_built": 1935,
            "ref_cause_primary": "grounding",
            "ref_cause_kind": "unambiguous",
            "ref_propulsion_type": "motor",
            "ref_origin_port": None,
            "ref_destination_port": None,
            "ref_shipyard": None,
            "ref_build_city": None,
            "ref_owner": None,
            "ref_owner_relaxed": None,
            "ref_shipyard_relaxed": None,
            "ref_gross_tonnage_raw": None,
        },
    ]
    ra_df = attach_cluster_keys(pd.DataFrame(rulet_rows))

    pri_df = attach_cluster_keys(
        pd.DataFrame(
            [
                {
                    "rid": "AWOIS:1",
                    "wreck_id": "WA1",
                    "source": "AWOIS",
                    "narrative": rulet_pos_tanker,
                    "year_sunk": None,
                    "ship_type": None,
                    "cargo": None,
                    "tonnage": None,
                    "tonnage_type": None,
                    "match_how": "explicit_awois_id",
                    "stratum": "clean_packet_36",
                },
                {
                    "rid": "AWOIS:2",
                    "wreck_id": "WA2",
                    "source": "AWOIS",
                    "narrative": rulet_pos_plain,
                    "year_sunk": None,
                    "ship_type": None,
                    "cargo": None,
                    "tonnage": None,
                    "tonnage_type": None,
                    "match_how": "1to1_cname_district",
                    "stratum": "clean_packet_36",
                },
            ]
        )
    )
    app_df = attach_cluster_keys(
        pd.DataFrame(
            [
                {
                    "rid": "AWOIS:3",
                    "wreck_id": "WA3",
                    "source": "AWOIS",
                    "narrative": rulet_neg_coal,
                    "year_sunk": None,
                    "ship_type": None,
                    "cargo": None,
                    "tonnage": None,
                    "tonnage_type": None,
                    "match_how": "1to1_cname_district",
                    "stratum": "structural_coal_powered",
                },
                {
                    "rid": "AWOIS:4",
                    "wreck_id": "WA4",
                    "source": "AWOIS",
                    "narrative": rulet_pos_plain,  # shared boilerplate with positive!
                    "year_sunk": None,
                    "ship_type": None,
                    "cargo": None,
                    "tonnage": None,
                    "tonnage_type": None,
                    "match_how": "1to1_cname_district",
                    "stratum": "structural_non_ppw_other",
                },
                {
                    "rid": "AWOIS:5",
                    "wreck_id": "WA5",
                    "source": "AWOIS",
                    "narrative": None,  # empty narrative -> singleton cluster
                    "year_sunk": None,
                    "ship_type": None,
                    "cargo": None,
                    "tonnage": None,
                    "tonnage_type": None,
                    "match_how": "1to1_cname_district",
                    "stratum": "post_sinking_physical_or_remediated",
                },
            ]
        )
    )
    empty_ppw = attach_cluster_keys(pd.DataFrame(columns=pri_df.columns))
    rulet_ppw = {
        "AWOIS": {
            "priority_clean_36": (pri_df, {"final_matched_n": len(pri_df)}),
            "priority_master_87": (pri_df, {"final_matched_n": len(pri_df)}),
            "appendix_a": (app_df, {"final_matched_n": len(app_df)}),
            "clusters": {
                "priority_clean_36": pri_df.drop(columns=["match_how", "stratum", "narrative_hash", "cluster_id"]),
                "priority_master_87": pri_df.drop(columns=["match_how", "stratum", "narrative_hash", "cluster_id"]),
                "appendix_a_486": app_df.drop(columns=["match_how", "stratum", "narrative_hash", "cluster_id"]),
            },
        },
        "UKHO": {
            "priority_clean_36": (empty_ppw, {"final_matched_n": 0}),
            "priority_master_87": (empty_ppw, {"final_matched_n": 0}),
            "appendix_a": (empty_ppw, {"final_matched_n": 0}),
            "clusters": {},
        },
    }
    bundle = CohortsBundle(
        inputs_sha256={"synthetic": "0" * 64},
        auckland_audit={"total_rows": len(auck_df)},
        auckland_funnels={},
        auckland_cohorts={"primary_strict_ukho_admitted_exact_date": auck_df},
        rulet_master_meta={"priority_total": 2, "appendix_a_total": 3},
        rulet_prov_summary={"unique_clean_2013_vessels": 2},
        rulet_awois_df=ra_df,
        rulet_awois_linkage={"final_evaluated_n": len(ra_df)},
        rulet_awois_cues={},
        rulet_ppw=rulet_ppw,
        rulet_catalog_base_rates={},
    )
    return bundle, narrs, rulet_pos_tanker, rulet_pos_plain, rulet_neg_coal


def _make_archived_reader(entries: dict[str, dict], rejected: set[str] | None = None) -> ArchivedReader:
    rej = frozenset(rejected or set())
    return ArchivedReader(
        responses=entries,
        rejected_hashes=rej,
        stats={
            "reader_path": "synthetic.jsonl",
            "revision": LEGACY_REV,
            "prompt_version": LEGACY_VERSION,
            "lines_read": len(entries) + len(rej),
            "truncated_tail_ignored": False,
            "unique_hashes": len(entries) + len(rej),
            "valid_hashes": len(entries),
            "rejected_final_hashes": len(rej),
            "retried_hashes": 0,
            "text_index_rows": 0,
        },
        text_index={},
    )


class LanguageCheckV2Tests(unittest.TestCase):
    def test_baseline_only_never_imports_phase1b_fields(self) -> None:
        saved = {
            k: sys.modules.pop(k)
            for k in list(sys.modules)
            if k == "pipeline.phase1b.fields" or k.startswith("pipeline.phase1b.fields.")
        }
        blocker = _BlockImportFinder("pipeline.phase1b.fields")
        sys.meta_path.insert(0, blocker)
        try:
            bundle, narrs, _, _, _ = _synthetic_bundle()
            reader = _make_archived_reader(
                {
                    sha256_text(narrs[0]): {
                        "cause_primary": "torpedo",
                        "propulsion_type": None,
                        "year_built": 1924,
                        "origin_port": "CARDIFF",
                        "destination_port": "BREST",
                    }
                }
            )
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                summary, manifest = run_evaluation(
                    baseline_only=True,
                    reader_path=tmp / "missing_unused.jsonl",
                    text_index_path=None,
                    out_dir=tmp / "out",
                    report_path=tmp / "REPORT.md",
                    n_boot=200,
                    seed=42,
                    skip_sensitivities=True,
                    bundle=bundle,
                    archived_reader=reader,
                )
                self.assertEqual(blocker.attempted, [])
                self.assertNotIn("pipeline.phase1b.fields", sys.modules)
                self.assertTrue(summary["config"]["baseline_only"])
                self.assertIsNone(summary["v2_meta"])
                sys_names = [s["name"] for s in summary["systems"]]
                self.assertNotIn("v2", sys_names)
                self.assertIn("deterministic", sys_names)
                self.assertIn("legacy_qwen4b", sys_names)
                self.assertIn("legacy_qwen4b_raw", sys_names)
                self.assertTrue((tmp / "REPORT.md").is_file())
                self.assertIn("report", manifest)
        finally:
            sys.meta_path.remove(blocker)
            sys.modules.update(saved)

    def test_v2_integration_with_fixture_module_and_mutation_isolation(self) -> None:
        bundle, narrs, rulet_pos_tanker, _, _ = _synthetic_bundle()
        h_dup = hashlib.sha256(narrs[2].encode()).hexdigest()
        h_raider_ref = hashlib.sha256(narrs[5].encode()).hexdigest()
        h_tanker = hashlib.sha256(rulet_pos_tanker.encode()).hexdigest()

        proposals_data = {
            h_dup: {
                "attacking_vessel": "ATLANTIS",
                "lives_lost": 10,
                "survivors": 15,
                "tonnage": 4000,
                "confidence": 0.95,
                "spans": {"attacking_vessel": "RAIDER"},
            },
            h_raider_ref: {
                "lives_lost": 3,
                "confidence": 0.92,
                "spans": {"lives_lost": "MASTER AND 2 CREW KILLED"},
            },
            h_tanker: {
                "year_built": 1928,
                "cause_primary": "torpedo",
                "ppw_risk_proxy": "oil_cargo",
                "tonnage": 6500.0,
                "hull_material": "steel",
                "confidence": 0.97,
                "spans": {"ppw_risk_proxy": "OIL TANKER"},
            },
        }
        seen_calls: list[dict] = []

        def fake_load_proposals():
            return proposals_data

        def fake_extract_row(r, evidence):
            self.assertIsInstance(r, SimpleNamespace)
            self.assertEqual(
                set(vars(r).keys()),
                {"narrative", "year_sunk", "ship_type", "cargo", "tonnage", "tonnage_type"},
            )
            self.assertIsInstance(evidence, dict)
            # Mutate evidence deliberately to verify adapter passes an isolated copy.
            atk_ev = evidence.pop("attacking_vessel", None)
            ll_ev = evidence.pop("lives_lost", None)
            yb_ev = evidence.pop("year_built", None)
            cp_ev = evidence.pop("cause_primary", None)
            ppw_ev = evidence.pop("ppw_risk_proxy", None)
            seen_calls.append(
                {
                    "narr": r.narrative,
                    "masked": all(
                        getattr(r, k) is None
                        for k in ("year_sunk", "ship_type", "cargo", "tonnage", "tonnage_type")
                    ),
                    "had_atk": atk_ev is not None,
                    "year_sunk": r.year_sunk,
                }
            )
            base = extract(r, reader=None)
            if atk_ev is not None:
                base["attacking_vessel"] = atk_ev
            if ll_ev is not None:
                base["lives_lost"] = ll_ev
            if yb_ev is not None:
                base["year_built"] = yb_ev
            if cp_ev is not None:
                base["cause_primary"] = cp_ev
            if ppw_ev is not None:
                base["ppw_risk_proxy"] = ppw_ev
            base["tonnage"] = evidence.get("tonnage")
            base["survivors"] = evidence.get("survivors")
            base["hull_material"] = evidence.get("hull_material")
            return base

        fake_mod = ModuleType("pipeline.language_check_v2._fake_fields_fixture")
        fake_mod.load_proposals = fake_load_proposals
        fake_mod.extract_row = fake_extract_row
        sys.modules[fake_mod.__name__] = fake_mod
        try:
            reader = _make_archived_reader({})
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                summary, manifest = run_evaluation(
                    baseline_only=False,
                    v2_module=fake_mod.__name__,
                    reader_path=tmp / "unused.jsonl",
                    text_index_path=None,
                    out_dir=tmp / "out",
                    report_path=tmp / "REPORT.md",
                    n_boot=250,
                    seed=123,
                    skip_sensitivities=True,
                    bundle=bundle,
                    archived_reader=reader,
                )
                self.assertFalse(summary["config"]["baseline_only"])
                self.assertEqual(summary["v2_meta"]["total_proposal_keys"], 3)
                # Both duplicate Auckland rows must have seen attacking_vessel despite pop()
                dup_masked_calls = [
                    c for c in seen_calls if c["narr"] == narrs[2] and c["masked"]
                ]
                self.assertEqual(len(dup_masked_calls), 2)
                self.assertTrue(all(c["had_atk"] for c in dup_masked_calls))
                # Original proposals_data must remain untouched
                self.assertIn("attacking_vessel", proposals_data[h_dup])
                # Unmasked calls must pass structured year_sunk=1942 on Auckland
                dup_unmasked_calls = [
                    c for c in seen_calls if c["narr"] == narrs[2] and not c["masked"]
                ]
                self.assertEqual([c["year_sunk"] for c in dup_unmasked_calls], [1942, 1942])

                # Check v2 improved attacking_vessel over deterministic by +2 agrees (both dup rows)
                prim = summary["auckland"]["cohorts"]["primary_strict_ukho_admitted_exact_date"]
                pair = prim["masked"]["paired_bootstrap"]["v2__minus__deterministic"]["attacking_vessel"]["all_ref"]
                self.assertEqual(pair["n_b_only_agree"], 2)
                self.assertEqual(pair["n_a_only_agree"], 0)
                self.assertGreater(pair["metrics"]["doc_recall"]["delta"], 0)

                # Check legacy_qwen4b_raw is skipped for attacking_vessel paired comparison
                self.assertNotIn(
                    "attacking_vessel",
                    prim["masked"]["paired_bootstrap"]["v2__minus__legacy_qwen4b_raw"],
                )
                self.assertIn(
                    "origin_port",
                    prim["masked"]["paired_bootstrap"]["v2__minus__legacy_qwen4b_raw"],
                )

                # Check v2 PPW label ("oil_cargo") flagged on RULET AWOIS
                ra_v2_ppw = summary["rulet_awois"]["masked"]["systems"]["v2"]["fields"]["ppw_risk_proxy"]
                self.assertEqual(ra_v2_ppw["n_agree"], 1)
                self.assertEqual(ra_v2_ppw["diagnostics"]["label_counts"], {"oil_cargo": 1})

                # Check shared boilerplate cluster in RULET PPW was detected
                ppw_bin = summary["rulet_ppw"]["by_source"]["AWOIS"]["masked"]["binary"][
                    "clean_36__vs__appendix_a_all"
                ]["systems"]["v2"]
                self.assertEqual(ppw_bin["n_shared_clusters_pos_neg"], 1)
                self.assertEqual(ppw_bin["n_clusters_total"], 4)  # 5 rows, 1 shared pair

                # Check supplementary v2 fields tracked
                supp = summary["supplementary_v2"]["auckland:primary_strict_ukho_admitted_exact_date:masked"]
                self.assertEqual(supp["extra_fields_nonnull_counts"]["survivors"], 2)
                self.assertEqual(supp["checks"]["tonnage_exact"]["n_agree"], 2)
                self.assertEqual(supp["checks"]["survivors_exact_numeric_only"]["n_agree"], 2)

                # Check report & manifest integrity
                md = (tmp / "REPORT.md").read_text(encoding="utf-8")
                self.assertIn("Campos adicionales de v2", md)
                self.assertEqual(sha256_file(tmp / "REPORT.md"), manifest["report"]["sha256"])
        finally:
            sys.modules.pop(fake_mod.__name__, None)

    def test_v2_contract_validation_rejects_bad_hooks(self) -> None:
        bad_props_mod = ModuleType("pipeline.language_check_v2._bad_props")
        bad_props_mod.load_proposals = lambda: []
        bad_props_mod.extract_row = lambda r, e: {}
        sys.modules[bad_props_mod.__name__] = bad_props_mod
        try:
            with self.assertRaises(TypeError):
                load_v2_hooks(bad_props_mod.__name__)
        finally:
            sys.modules.pop(bad_props_mod.__name__, None)

        reader = _make_archived_reader({})
        systems = build_systems(
            reader,
            include_raw_4b=False,
            v2_hooks=(lambda r, e: {"year_built": 1920}, {}),
        )
        v2 = [s for s in systems if s.name == "v2"][0]
        with self.assertRaises(ValueError):
            v2.predict_row({"narrative": "BUILT 1920."}, masked=True)

    def test_masked_vs_unmasked_stub_and_ppw_separation(self) -> None:
        row = {
            "narrative": "SANK IN 1942.",
            "year_sunk": 1942,
            "ship_type": "STEAM TANKER",
            "cargo": "CRUDE OIL",
            "tonnage": 5000,
            "tonnage_type": "gross",
            "lat": 50.12345,
            "lon": -1.54321,
        }
        sm = make_stub(row, masked=True)
        su = make_stub(row, masked=False)
        self.assertFalse(hasattr(sm, "lat"))
        self.assertFalse(hasattr(su, "lon"))
        self.assertIsNone(sm.ship_type)
        self.assertEqual(su.ship_type, "STEAM TANKER")
        self.assertIsNone(extract(sm, None)["ppw_risk_proxy"])
        self.assertEqual(extract(su, None)["ppw_risk_proxy"], "oil_cargo_or_tanker")

    def test_int_bool_and_ppw_guards(self) -> None:
        arr = coerce_int_array([1920, 1920.0, 1920.5, True, False, None, "1935", "1,940", "abc", ""])
        self.assertEqual(arr[0], 1920.0)
        self.assertEqual(arr[1], 1920.0)
        self.assertTrue(np.isnan(arr[2]))
        self.assertTrue(np.isnan(arr[3]))
        self.assertTrue(np.isnan(arr[4]))
        self.assertTrue(np.isnan(arr[5]))
        self.assertEqual(arr[6], 1935.0)
        self.assertEqual(arr[7], 1940.0)
        self.assertTrue(np.isnan(arr[8]))
        self.assertTrue(np.isnan(arr[9]))

        self.assertTrue(is_ppw_flagged("oil_cargo"))
        self.assertTrue(is_ppw_flagged("tanker"))
        self.assertTrue(is_ppw_flagged("fuel_reported"))
        self.assertTrue(is_ppw_flagged("oil_cargo_or_tanker"))
        self.assertFalse(is_ppw_flagged(None))
        self.assertFalse(is_ppw_flagged(""))
        self.assertFalse(is_ppw_flagged("none"))
        self.assertFalse(is_ppw_flagged(False))

    def test_paired_cluster_bootstrap_properties(self) -> None:
        # 20 rows, 10 clusters (each duplicated twice)
        clusters = [f"c{i // 2}" for i in range(20)]
        d1 = build_bootstrap_design(clusters, n_boot=500, base_seed=7, label="t")
        d2 = build_bootstrap_design(clusters, n_boot=500, base_seed=7, label="t")
        self.assertEqual(d1.n_clusters, 10)
        np.testing.assert_array_equal(d1.weights, d2.weights)

        ref = np.ones(20, dtype=bool)
        pred_a = np.array([i < 4 for i in range(20)], dtype=bool)
        agree_a = pred_a.copy()
        pred_b = np.ones(20, dtype=bool)
        agree_b = pred_b.copy()
        fa = FieldEvalArrays("f", "f", False, ref, pred_a, agree_a, None, list(pred_a), {})
        fb = FieldEvalArrays("f", "f", False, ref, pred_b, agree_b, None, list(pred_b), {})

        same = compare_field_pair(fa, fa, d1)
        self.assertEqual(same["metrics"]["doc_f1"]["delta"], 0.0)
        self.assertEqual(same["metrics"]["doc_f1"]["ci_low_95"], 0.0)
        self.assertEqual(same["metrics"]["doc_f1"]["ci_high_95"], 0.0)
        self.assertEqual(same["metrics"]["doc_f1"]["p_two_sided"], 1.0)

        better = compare_field_pair(fa, fb, d1)
        self.assertGreater(better["metrics"]["doc_f1"]["delta"], 0.5)
        self.assertGreater(better["metrics"]["doc_f1"]["ci_low_95"], 0.0)
        self.assertLess(better["metrics"]["doc_f1"]["p_two_sided"], 0.01)

        # Sparse predictions: only 1 cluster predicts -> some replicates have P undefined
        pred_sparse = np.array([i < 2 for i in range(20)], dtype=bool)
        fs = FieldEvalArrays("f", "f", False, ref, pred_sparse, pred_sparse, None, list(pred_sparse), {})
        sc = score_field_arrays(fs, d1)
        self.assertLess(sc["bootstrap_95"]["doc_precision"]["n_boot_defined"], 500)
        self.assertGreater(sc["bootstrap_95"]["doc_precision"]["n_boot_defined"], 0)

    def test_archived_reader_retry_and_truncation(self) -> None:
        h1 = sha256_text("TEXT ONE")
        h2 = sha256_text("TEXT TWO")
        h3 = sha256_text("TEXT THREE")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "reader.jsonl"
            lines = [
                json.dumps({"hash": h1, "revision": LEGACY_REV, "prompt": LEGACY_VERSION, "rejected": "schema"}),
                json.dumps({
                    "hash": h1,
                    "revision": LEGACY_REV,
                    "prompt": LEGACY_VERSION,
                    "retry": "abc",
                    "fields": {"cause_primary": "mine", "propulsion_type": None, "year_built": None, "origin_port": None, "destination_port": None},
                }),
                json.dumps({"hash": h2, "revision": LEGACY_REV, "prompt": LEGACY_VERSION, "rejected": "code"}),
            ]
            # Append truncated trailing line without newline
            p.write_text("\n".join(lines) + "\n" + f'{{"hash": "{h3}", "trunc', encoding="utf-8")
            ar = load_archived_reader(p, text_index_path=None)
            self.assertTrue(ar.stats["truncated_tail_ignored"])
            self.assertEqual(ar.stats["valid_hashes"], 1)
            self.assertEqual(ar.stats["rejected_final_hashes"], 1)
            self.assertEqual(ar.lookup("TEXT ONE")[0]["cause_primary"], "mine")
            self.assertEqual(ar.lookup("TEXT TWO")[1], "rejected")
            self.assertEqual(ar.lookup("TEXT THREE")[1], "missing")

    def test_coordinate_guard(self) -> None:
        with self.assertRaises(ValueError):
            assert_coordinate_free_payload({"nested": {"lat": 10.0}})
        with self.assertRaises(ValueError):
            assert_coordinate_free_payload({"note": "51.5007, -0.1246"})
        with self.assertRaises(ValueError):
            assert_coordinate_free_payload({"note": "data/restricted/dossiers/x.json"})
        assert_coordinate_free_payload({"doc_f1": 0.903123, "n_ref": 587})

    def test_legacy_raw_fields_constant_and_bool_attacker(self) -> None:
        self.assertEqual(
            LEGACY_RAW_FIELDS,
            {"cause_primary", "propulsion_type", "year_built", "origin_port", "destination_port"},
        )
        bundle, _, _, _, _ = _synthetic_bundle()
        df = bundle.auckland_cohorts["primary_strict_ukho_admitted_exact_date"]
        refs = prepare_auckland_references(df)
        preds = pd.DataFrame([{k: (True if k == "attacking_vessel" else None) for k in FIELDS} for _ in range(len(df))])
        fa = evaluate_auckland_predictions(refs, preds, df)
        self.assertEqual(int(fa["attacking_vessel"].pred_valid.sum()), 0)

    def test_real_baseline_outputs_parity_and_safety(self) -> None:
        old_p = Path("data/interim/historical_check/summary.json")
        new_p = Path("data/interim/language_check_v2/summary.json")
        man_p = Path("data/interim/language_check_v2/MANIFEST.json")
        rep_p = Path("research/audits/LANGUAGE_CHECK_V2.md")
        if not (old_p.is_file() and new_p.is_file() and man_p.is_file()):
            self.skipTest("Baseline artifacts not present")

        old = json.loads(old_p.read_text(encoding="utf-8"))
        new = json.loads(new_p.read_text(encoding="utf-8"))
        manifest = json.loads(man_p.read_text(encoding="utf-8"))

        # Verify manifest SHA-256 receipts match every file on disk
        for info in manifest["outputs"].values():
            fp = Path(info["path"])
            self.assertTrue(fp.is_file(), f"Missing output {fp}")
            self.assertEqual(sha256_file(fp), info["sha256"])
        if "report" in manifest:
            self.assertEqual(sha256_file(rep_p), manifest["report"]["sha256"])

        # Coordinate-free and restricted-path-free checks
        assert_coordinate_free_payload(new)
        if rep_p.is_file():
            md = rep_p.read_text(encoding="utf-8")
            self.assertIsNone(COORD_PAIR_RE.search(md))
            self.assertIsNone(RESTRICTED_PATH_RE.search(md))

        # Exact parity of deterministic masked/unmasked against historical_check
        oa = old["auckland_zenodo_3496241"]
        na = new["auckland"]
        for ck, oev in [("primary_strict_ukho_admitted_exact_date", oa["primary_evaluation"]), *oa["sensitivity_evaluations"].items()]:
            nev = na["cohorts"][ck]
            self.assertEqual(oev["n_records"], nev["n_records"])
            for f, om in oev["fields"].items():
                nm = nev["masked"]["systems"]["deterministic"]["fields"][f]
                for k in ("n_ref", "n_pred_on_ref", "n_abstain_on_ref", "n_agree", "n_mismatch", "cond_agreement", "doc_recovery"):
                    self.assertEqual(om[k], nm[k], f"{ck}.{f}.{k}")
                self.assertEqual(om["doc_f1_caution_not_span"], nm["doc_f1"])

        ora = old["noaa_rulet_2013"]["clean_rulet_awois_masked_extraction"]
        nra = new["rulet_awois"]
        self.assertEqual(ora["linkage"]["final_evaluated_n"], nra["n_records"])
        for of, om in ora["fields"].items():
            nf = "ppw_risk_proxy" if of == "ppw_risk_proxy_masked_narrative_only" else of
            nm = nra["masked"]["systems"]["deterministic"]["fields"][nf]
            for k in ("n_ref", "n_pred_on_ref", "n_agree", "cond_agreement", "doc_recovery"):
                self.assertEqual(om[k], nm[k], f"rulet_awois.{nf}.{k}")

        for src in ("AWOIS", "UKHO"):
            ob = old["noaa_rulet_2013"]["ppw_evaluation"]["by_source"][src]
            nb = new["rulet_ppw"]["by_source"][src]
            for grp in ("priority_clean_36_only", "priority_master_87_stratified", "appendix_a_screened_out"):
                self.assertEqual(ob[grp]["linkage"]["final_matched_n"], nb["linkage"][grp]["final_matched_n"])
                self.assertEqual(ob[grp]["masked_flagged"], nb["masked"]["systems"]["deterministic"][grp]["flagged"])
                self.assertEqual(ob[grp]["unmasked_flagged"], nb["unmasked"]["systems"]["deterministic"][grp]["flagged"])


if __name__ == "__main__":
    unittest.main()
