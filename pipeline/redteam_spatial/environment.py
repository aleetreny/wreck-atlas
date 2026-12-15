"""Compare archived fits only after checking equality of their response and folds."""

import argparse
import json
from pathlib import Path

from pipeline.acquire import atomic, sha

TARGETS = (
    "xgb_poisson_naive",
    "xgb_effort_plugin",
    "thinned_lgcp_phys",
    "thinned_lgcp_full",
)
METRICS = ("nb2_ll", "poisson_ll", "roc_auc", "pr_auc", "brier", "capture_top_1pct")
MATCH = (
    "model_points.parquet",
    "linked.parquet",
    "prepared_entities.parquet",
    "h3_r4_ocean_features.parquet",
    "wreck_counts_h3_r4.parquet",
    "build_h3_grid.py",
    "native_grid.py",
    "aggregate.cpp",
)


def project(fit):
    return {m: {k: fit[m][k] for k in METRICS} for m in TARGETS}


def contrast(paths):
    studies = [json.loads(path.read_bytes()) for path in paths]

    def support(report):
        return dict(
            protocol=report["cv_protocol"],
            n=report["n_cells_r4"],
            y=report["total_wrecks_dedup"],
            common_inputs={k: report["input_sha256"][k] for k in MATCH},
            regions={k: v["support"] for k, v in report["leave_one_basin_out"].items()},
        )

    base = support(studies[0])
    if not all(support(study) == base for study in studies):
        raise ValueError("Incomparable response, grid or evaluation support")
    results = {}
    for path, report, name, layers in zip(
        paths,
        studies,
        ("base", "reef", "reef_wind"),
        (set(), {"reefs"}, {"reefs", "era5"}),
        strict=True,
    ):
        inputs = report["input_sha256"]
        if {
            prefix for prefix in ["reefs", "era5"] if prefix + "_r4.parquet" in inputs
        } != layers:
            raise ValueError("Unexpected environmental receipt")
        results[name] = dict(
            report_sha256=sha(path),
            fit_sha256={
                k: inputs[k] for k in ("models_lgcp.py", "validate_spatial.py")
            },
            layers={k: inputs[k + "_r4.parquet"] for k in sorted(layers)},
            blocked=project(report["spatial_block_cv"]),
            regions={
                k: project(v)
                for k, v in report["leave_one_basin_out"].items()
                if "excluded" not in v
            },
            omitted={
                k: v["excluded"]
                for k, v in report["leave_one_basin_out"].items()
                if "excluded" in v
            },
        )
    if any(v["omitted"] != results["base"]["omitted"] for v in results.values()):
        raise ValueError("Changed evaluation regions")
    if results["reef"]["layers"]["reefs"] != results["reef_wind"]["layers"]["reefs"]:
        raise ValueError("Different reef layers")
    return dict(
        scope="Exploratory intermediate catalogue, observed counts only",
        **base,
        fits=results,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs=3, help="base, reefs, reefs + wind")
    output = contrast(parser.parse_args().reports)
    atomic(
        Path("research/audits/metrics/environment.json"),
        json.dumps(output, indent=2, sort_keys=True, allow_nan=False).encode(),
    )
