"""Integrity tests linking the deployed summaries to the fitted spatial model."""

import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from pipeline.acquire import sha
from pipeline.product import CORE, OUT, WORK


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_spatial(files):
    from pipeline.spatial import context

    ocean = OUT / "ocean"
    manifest = json.loads((ocean / "MANIFEST.json").read_bytes())
    require(
        all(
            source in manifest["verified_covariate_sources"]
            for source in context.provenance()
        ),
        "Environmental credits or hashes changed",
    )
    points = manifest["input_points_summary"]
    require(
        points.get("already_deduplicated")
        and points.get("points_sha256") == sha(WORK / "model_points.parquet"),
        "Spatial model not fitted to this catalogue",
    )
    for info in manifest["exported_artifacts"]:
        f = files["ocean/" + info["filename"]]
        require(
            f["sha256"] == info["sha256"] and f["bytes"] == info["bytes"],
            "Outdated ocean submanifest",
        )
    from pipeline.spatial.integrity import current

    validation = current(ocean / "validation_summary.json")
    if sha(ocean / "validation_summary.json") != sha(
        WORK / "spatial/validation_results.json"
    ):
        raise ValueError("Outdated validation report")
    global_count = validation["total_wrecks_dedup"]
    coefficients = pd.read_parquet(ocean / "lgcp_coefficients.parquet")
    names = {
        c: set(d.feature)
        for c, d in coefficients[coefficients.model.eq("thinned_lgcp_full")].groupby(
            "component"
        )
    }
    for l in range(2, 6):
        v = pd.read_parquet(CORE / f"ocean_r{l}.parquet").set_index("h3")
        tag = "5_coastal" if l == 5 else str(l)
        key = "h3_index"
        ref = pd.read_parquet(ocean / f"ocean_h3_r{tag}_lgcp.parquet").set_index(key)
        require(
            ref.index.is_unique
            and v.index.is_unique
            and len(ref) == len(v)
            and ref.index.isin(v.index).all(),
            "H3 primary keys",
        )
        ref = ref.reindex(v.index)
        if l >= 4:
            context.validate(ref)
            for group, columns in (
                ("reefs", context.REEF_DETAILS),
                ("era5", context.WIND_FEATURES),
            ):
                native = pd.read_parquet(
                    WORK / group / f"r{l}.parquet", columns=[key, *columns]
                ).set_index(key)
                pd.testing.assert_frame_equal(
                    ref[columns].rename_axis(key),
                    native.loc[ref.index],
                    check_exact=True,
                    check_dtype=False,
                    check_index_type=False,
                )
        require(
            np.array_equal(v.observed_count, ref.n_obs_dedup)
            and (l == 5 or global_count == v.observed_count.sum()),
            "H3 count discrepancy",
        )
        require(
            np.allclose(v.observed_density * v.ocean_area_km2 / 1000, ref.n_obs_dedup),
            "H3 density denominator",
        )
        for a, b in [
            ("true_risk_lambda", "lambda_true_per_1000km2_mean"),
            ("detect_prob", "p_detect_mean"),
            ("blindspot_score", "blind_spot_score"),
        ]:
            require(np.array_equal(v[a], ref[b]), "H3 projection mismatch")
        require(
            v.uncertainty.ge(0).all()
            and np.allclose(
                v.uncertainty * v.ocean_area_km2 / 1000,
                ref.expected_true_q95 - ref.expected_true_q05,
            ),
            "Invalid uncertainty interval",
        )
        for label in ["effort", "hazard"]:
            require(
                set(v[label + "_feature"]) <= names[label],
                "Unknown explanatory feature",
            )
        if l == 4:
            eras = pd.read_parquet(ocean / "ocean_era_models_h3_r4.parquet").set_index(
                key
            )
            require(
                eras.index.is_unique and set(eras.index) == set(v.index),
                "Era key discrepancy",
            )
            require(
                eras.filter(regex="_obs$")
                .sum(axis=1)
                .reindex(v.index)
                .le(v.observed_count)
                .all(),
                "Era count above total",
            )
    return global_count


def compare_formats(stem):
    table = pd.read_parquet(stem.with_suffix(".parquet")).reset_index(drop=True)
    records = json.loads(stem.with_suffix(".json").read_bytes())
    require(
        isinstance(records, list)
        and len(records) == len(table)
        and all(
            isinstance(x, dict) and x.keys() == set(table.columns) for x in records
        ),
        "JSON schema or cardinality drift",
    )
    frame = pd.DataFrame(records, columns=table.columns)
    for field in table.columns:
        a, b = table[field], frame[field]
        require(a.isna().equals(b.isna()), "JSON null drift")
        m = a.notna()
        if pd.api.types.is_float_dtype(a.dtype):
            require(
                np.allclose(
                    a[m].to_numpy(dtype=float),
                    b[m].to_numpy(dtype=float),
                    # product.records serializes eight digits after the decimal.
                    # Coefficients have a full-precision serializer.
                    rtol=2 * np.finfo(float).eps,
                    atol=0 if stem.name == "lgcp_coefficients" else 5.01e-9,
                ),
                "JSON numeric drift",
            )
        else:
            require(a[m].eq(b[m]).all(), "JSON field drift")


def check_assets(files):
    def invalid_number(_):
        raise ValueError("Nonstandard JSON number")

    for key in files:
        file = OUT / key
        if key.endswith(".json"):
            data = file.read_bytes()
            require(
                not any(
                    term in data
                    for term in [
                        b"data/restricted",
                        b"/Users/",
                        b"X-Amz-Signature=",
                        b"Authorization: Bearer",
                    ]
                ),
                "Private path or signed URL in JSON",
            )
            json.loads(data, parse_constant=invalid_number)
        if key.startswith("satellites/") and key.endswith(".parquet"):
            require(
                not set(pq.read_schema(file).names)
                & {"lat", "lon", "latitude", "longitude", "geometry"},
                "Unexpected satellite position",
            )
    for stem in (
        "core/routes",
        "core/ports",
        "abyss/column",
        "abyss/models",
        "ocean/lgcp_coefficients",
    ):
        compare_formats(OUT / stem)
    credits = json.loads((CORE / "credits.json").read_bytes())["sources"]
    obs = pd.read_parquet(CORE / "observations.parquet")
    require(
        obs.source.map({k: s["license"] for k, s in credits.items()})
        .eq(obs.license)
        .all(),
        "Source credit drift",
    )
    require(
        not obs.source_url.str.contains(
            r"wrecksite[.]eu|gmwd", case=False, na=False
        ).any(),
        "Invalid catalogue source",
    )
    require(
        not obs.license.str.contains("BY-SA|ODbL", case=False, na=False).any(),
        "Share-alike in core",
    )
    chart = pd.read_parquet(CORE / "gallery.parquet")
    full = pd.DataFrame(json.loads((CORE / "gallery.json").read_bytes()))
    require(
        set(full.rid) == set(chart.rid) and len(full) == len(chart),
        "Gallery JSON subset",
    )
    for col in [
        "directory",
        "partial_coverage",
        "wreck_id",
        "rid",
        "profile",
        "cog",
        "png",
        "product",
        "chart_context_only",
    ]:
        require(full[col].eq(chart[col]).all(), "Gallery JSON mismatch")
    for k in ["coverage", "dx_m", "dy_m"]:
        require(
            np.allclose(full[k], chart[k], atol=1e-12, rtol=1e-12),
            "Sampling or coverage mismatch",
        )
    selected = obs[obs.rid.isin(chart.rid) & obs.source.eq("AUCHD")]
    require(
        selected.position_quality.eq("official_status").all(),
        "Unlocated Australian preview",
    )
    merged = chart.merge(
        obs[["rid", "wreck_id", "source"]], on=["rid", "wreck_id"], validate="1:1"
    )
    require(
        len(chart) == len(merged)
        and merged.source.isin(
            ["UKHO", "AWOIS", "ENC", "INFOMAR", "AUCHD", "WIID", "FKNMS"]
        ).all()
        and merged.partial_coverage.eq(merged.coverage.lt(0.5)).all()
        and merged.loc[merged.partial_coverage, "directory"].eq("gallery_extra").all()
        and chart.chart_context_only.eq(True).all(),
        "Gallery catalogue join",
    )
