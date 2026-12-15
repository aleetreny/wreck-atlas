"""Audit the installed spatial analysis against its inputs and physical denominators."""

import json

import duckdb
import numpy as np

from pipeline.acquire import atomic, sha
from pipeline.phase1b.package import FIELDS, LINKED, METRICS, OCEAN, check


def themes(ocean):
    import pandas as pd

    stats = json.loads((ocean / "scenarios.json").read_bytes())
    hydro = pd.read_parquet(ocean / "ocean_h3_r4_lgcp.parquet").set_index("h3_index")
    result = {}
    for group, file in (
        ("hydro_r4", "ocean_era_models_h3_r4"),
        ("sites_r2", "site_era_models_h3_r2"),
    ):
        table = pd.read_parquet(ocean / (file + ".parquet")).set_index("h3_index")
        check(table.index.is_unique, "Repeated cell in " + group)
        if group == "hydro_r4":
            check(set(table.index) == set(hydro.index), "Support by era")
            hydro = hydro.loc[table.index]
        active = []
        out = result[group] = {}
        for name, data in stats[group].items():
            cols = [f for f in table if f.startswith(name + "_") and f != name + "_obs"]
            check(
                len(cols) == 6 and table[name + "_obs"].sum() == data["n"],
                "Unexpected thematic schema or count",
            )
            if data["status"] == "insufficient_support":
                check(
                    table[cols].isna().all().all() and data["cells"] < 10,
                    "Missing support",
                )
                out[name] = None
                continue
            active.append(name)
            total = float(table[name + "_expected_obs_mean"].astype(float).sum())
            check(
                np.isfinite(table[cols]).all().all()
                and (table[cols] >= 0).all().all()
                and np.isclose(total, data["n"], rtol=2e-6)
                and (table[name + "_p_detect_mean"] <= 1).all()
                and (
                    table[name + "_expected_true_q05"]
                    <= table[name + "_expected_true_q95"]
                ).all(),
                "Invalid posterior " + name,
            )
            out[name] = dict(
                n=data["n"],
                raw=data["raw_expected_obs_sum"],
                adjusted=total,
                svi_change=data["svi_relative_change"],
            )
        if group == "hydro_r4":
            for fields in (["ppw"], [x for x in active if x != "ppw"]):
                for label in [
                    "expected_true_mean",
                    "expected_obs_mean",
                    "expected_unfound_mean",
                ]:
                    summed = sum(
                        table[name + "_" + label].astype(float) for name in fields
                    )
                    check(
                        (summed <= hydro[label] * (1 + 2e-6) + 1e-8).all(),
                        "Themes exceed baseline",
                    )
    return result


def separation(root, v):
    """Reconstruct folds and measure actual held-out anchor distances on a sphere."""
    import h3
    import pandas as pd
    from scipy.spatial import cKDTree

    from pipeline.ocean_v2.catalog import load_catalog

    def sphere(points):
        lat, lon = np.radians(points).T
        return np.column_stack(
            [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)]
        )

    def nearest(training, test):
        return 12742.0176 * np.arcsin(
            np.clip(cKDTree(training).query(test)[0] / 2, 0, 1)
        )

    cells = pd.read_parquet(root / "core/observed_reference_r4.parquet").set_index("h3")
    check(
        cells.index.is_unique
        and (cells.bayes_presence_oof <= cells.bayes_expected_oof + 1e-7).all(),
        "Bayesian presence",
    )
    centres = sphere(np.array([h3.cell_to_latlng(c) for c in cells.index]))
    _, a = load_catalog(False)
    anchors = a[a.population.eq("hydro") & a.h4.isin(cells.index)]
    points = sphere(anchors[["lat", "lon"]].to_numpy(float))
    ids = cells.index.get_indexer(anchors.h4)
    check(
        np.array_equal(np.bincount(ids, minlength=len(cells)), cells.observed_count),
        "Anchor reconciliation",
    )
    distances = []
    for fold in v["folds"]:
        test = cells.fold.eq(fold["fold"]).to_numpy()
        train = nearest(centres[test], centres) >= v["buffer_km"]
        check(
            train.sum() == fold["n_train"]
            and train[ids].sum() == fold["train_anchors"]
            and test[ids].sum() == fold["test_anchors"],
            "Fold replay",
        )
        distances.append(float(nearest(points[train[ids]], points[test[ids]]).min()))
    check(min(distances) >= 100, "Proximity across folds")
    return distances


def audit(root):
    ocean = root / "ocean"

    def read(name):
        return json.loads((ocean / (name + ".json")).read_bytes())

    m, p, v, t = map(
        read, ["MANIFEST", "populations", "validation_summary", "temporal"]
    )
    check(
        m["input_mode"] == "phase1b" and m["ocean_backend_ready"], "Provisional model"
    )
    for path in (LINKED, FIELDS):
        check(sha(path) == m["inputs_sha256"][str(path)], "Wrong input")
    check(p["repeated_linz_original_ids_among_anchors"] == 0, "Repeated LINZ")
    for name, proof in m["files"].items():
        check(sha(root / name) == proof["sha256"], "Spatial artifact checksum")
    db = duckdb.connect(config={"threads": 2})
    result = {}
    for res, declared in m["summary"].items():
        q = root / f"core/ocean_{res}.parquet"
        rows = db.execute(
            """
          SELECT count(*) AS cells, count(distinct h3) AS unique_cells,
            sum(n_hydro) AS anchors, sum(observed_count) AS observed,
            sum(n_ppw) AS ppw, sum(n_cause_known) AS with_cause,
            count(*) FILTER(WHERE coalesce(
             observed_count=n_hydro AND n_ppw BETWEEN 0 AND n_hydro AND
             isfinite(ocean_area_km2) AND ocean_area_km2>0 AND
             isfinite(observed_density) AND
             abs(observed_density*ocean_area_km2/1000-observed_count) < 0.0002 AND
             isfinite(true_risk_lambda) AND true_risk_lambda>=0 AND
             detect_prob BETWEEN 0 AND 1 AND isfinite(blindspot_score) AND
             isfinite(uncertainty) AND uncertainty>=0,false)) AS supported
          FROM read_parquet(?)
        """,
            [str(q)],
        )
        row = dict(
            zip([col[0] for col in rows.description], rows.fetchone(), strict=True)
        )
        check(all(row[k] == n for k, n in declared.items()), "Spatial counts")
        check(
            row["cells"] == row["unique_cells"] == row["supported"]
            and row["anchors"] == row["observed"],
            "Spatial support " + res,
        )
        result[res] = row
    check(set(result) == {"r2", "r3", "r4", "r5"}, "Missing H3 layer")
    for k in ["anchors", "observed", "ppw", "with_cause"]:
        check(
            len({result[r][k] for r in ("r2", "r3", "r4")}) == 1, "Global rollup " + k
        )
    check(sum(p["hydro_by_era"].values()) == result["r4"]["anchors"], "Era coverage")
    check(
        len(v["folds"]) == 5
        and min(f["min_km"] for f in v["folds"]) >= 100
        and sum(f["n_test"] for f in v["folds"]) == result["r4"]["cells"],
        "Spatial folds",
    )
    check(set(v["methods"]) == {"bayes", "naive", "both", "lgcp"}, "Missing model")
    check(
        {c["cut"] for c in t["checks"]} == {2015, 2020}
        and all(
            c["entity_overlap"] == 0
            and c["latest_amendment"] < c["cut"]
            and c["training_replay_without_future"]
            and c["calibration_gap_km"] >= 100
            for c in t["checks"]
        ),
        "Retrospective validation",
    )
    report = dict(
        min_anchor_gap_km=separation(root, v),
        themes=themes(ocean),
        inputs={str(k): sha(k) for k in (LINKED, FIELDS)},
        h3=result,
        eras=p["hydro_by_era"],
        min_gap_km=min(f["min_km"] for f in v["folds"]),
        methods={
            k: {
                f: d[f]
                for f in [
                    "roc_auc",
                    "average_precision",
                    "brier",
                    "ece_10bin",
                    "nb2_ll",
                ]
            }
            for k, d in v["methods"].items()
        },
        temporal={
            str(c["cut"]): {
                k: c["holdouts"][k]["events"]
                for k in (
                    "dcdb_structured",
                    "dcdb_with_linked_or_extracted",
                    "structured",
                    "unknown_included",
                )
            }
            for c in t["checks"]
        },
        manifest_files=len(m["files"]),
        validation_sha256=sha(ocean / "validation_summary.json"),
    )
    return report


if __name__ == "__main__":
    result = audit(OCEAN)
    atomic(
        METRICS / "spatial.json",
        (json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n").encode(),
    )
    print(result["h3"])
