"""Publish aggregate metrics only. Hash the restricted inventory in place."""

import json
from importlib.metadata import version
from pathlib import Path

from acquire import PRIVATE, WORK, save, sha
from gallery import base_digest
from grid import secure


def run():
    secure()
    report = {
        k: json.loads((WORK / (k + ".json")).read_bytes())
        for k in [
            "benchmark",
            "sources",
            "gallery",
            "training",
            "checks",
            "continuity",
            "seamless",
            "coverage_ext",
            "survey_screen",
            "regions_ext",
            "extension",
        ]
    }
    if (
        not report["checks"]["weight_replay"]
        or report["checks"]["index_sha256"] != base_digest()
    ):
        raise ValueError("Rerun check.py --rescore before release")
    folds = report["seamless"]
    area = sum(f["km2"] for f in folds.values())
    n = sum(f["n"] for f in folds.values())
    summary = {
        "n": n,
        "km2": area,
        "proposals": sum(f["proposals"] for f in folds.values()),
    }
    assert set(folds) == {"atlantic", "gulf", "ireland", "lakes", "pacific"}
    for kind in ("lrm", "scratch", "ssl", "terrain"):
        curves = [v[kind]["curve"] for v in folds.values()]
        pooled = []
        for pts in zip(*curves, strict=True):
            tp = sum(p["tp"] for p in pts)
            fp = sum(p["fp"] for p in pts)
            assert len({v["budget"] for v in pts}) == 1
            assert all(v["fp_per_1000"] <= v["budget"] for v in pts)
            pooled.append(
                {
                    "budget": pts[0]["budget"],
                    "tp": tp,
                    "fp": fp,
                    "recall": tp / n,
                    "fp_per_1000": fp * 1000 / area,
                }
            )
        summary[kind] = pooled
    report["pooled_per_fold_budgets"] = summary
    extension = report["extension"]
    assert report["checks"]["extension_sha256"] == sha(WORK / "extension.json")
    assert extension["meta_sha256"] == sha(WORK / "regions_ext.json")
    assert report["regions_ext"]["coverage_sha256"] == sha(WORK / "coverage_ext.json")
    assert (
        report["coverage_ext"]["points_sha256"] == report["benchmark"]["points_sha256"]
    )
    folds = extension["folds"]
    assert set(folds) == set(report["seamless"]) | {"australia"}
    for k, v in folds.items():
        assert set(v["train"]) == set(report["seamless"]) - {k}
        for m in ("terrain", "context"):
            assert v[m]["training"]["weights_sha256"] == sha(
                PRIVATE / "evaluation" / (k + "_" + m + ".pkl")
            )
    extension["summary"] = {}
    for group, items in (
        ("lobo", [v for k, v in folds.items() if k != "australia"]),
        ("with_external", list(folds.values())),
    ):
        n = sum(v["n"] for v in items)
        area = sum(v["km2"] for v in items)
        totals = {"n": n, "km2": area, "proposals": sum(v["proposals"] for v in items)}
        for kind in ("lrm", "terrain", "context"):
            rows = []
            for pts in zip(*(v[kind]["curve"] for v in items), strict=True):
                tp = sum(p["tp"] for p in pts)
                fp = sum(p["fp"] for p in pts)
                assert all(
                    p["fp_per_1000"] <= p["budget"] == pts[0]["budget"] for p in pts
                )
                rows.append(
                    {
                        "budget": pts[0]["budget"],
                        "tp": tp,
                        "fp": fp,
                        "recall": tp / n,
                        "fp_per_1000": 1000 * fp / area,
                    }
                )
            totals[kind] = {
                "curve": rows,
                "review100": {
                    k: sum(v[kind]["review100"][k] for v in items) for k in ("tp", "fp")
                },
            }
        extension["summary"][group] = totals
    report["environment"] = {
        name: version(name)
        for name in [
            "geopandas",
            "shapely",
            "rasterio",
            "pandas",
            "numpy",
            "scipy",
            "pyproj",
            "scikit-learn",
            "pillow",
            "requests",
            "pyarrow",
            "torch",
        ]
    }
    report["input_manifest_sha256"] = sha(Path(__file__).with_name("inputs.json"))
    report["gallery_index_sha256"] = base_digest()
    save(Path(__file__).with_name("metrics.json"), report)
    save(
        PRIVATE / "manifest.json",
        {
            str(p.relative_to(PRIVATE)): sha(p)
            for p in sorted(PRIVATE.rglob("*"))
            if p.is_file() and p.name != "manifest.json"
        },
    )
    save(
        WORK / "manifest.json",
        {
            p.name: sha(p)
            for p in sorted(WORK.iterdir())
            if p.is_file()
            and p.suffix in (".json", ".tif")
            and p.name != "manifest.json"
        },
    )


if __name__ == "__main__":
    run()
