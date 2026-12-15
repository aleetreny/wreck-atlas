"""Static H3 extracts and additive explanations of the fitted linear predictors."""

import h3
import numpy as np
import pandas as pd

from pipeline.product import CORE, OUT, WORK, save
from pipeline.spatial import context
from pipeline.spatial.models_lgcp import Standardizer

OCEAN = OUT / "ocean"


def summarize(delta, names, label):
    if not np.isfinite(delta).all():
        raise ValueError("Non-finite model term")
    rows = np.arange(len(delta))
    major = np.argmax(np.abs(delta), axis=1)
    return {
        label + "_feature": np.array(names)[major],
        label + "_contribution": delta[rows, major].astype("float32"),
    }


def components(coef):
    frames = {}
    for level in (4, 5):
        frame = context.features(level)
        if not frame.h3_index.is_unique:
            raise ValueError("Duplicate features")
        frames[level] = frame.set_index("h3_index")
    from pipeline.spatial.state import load

    model = load(WORK / "spatial/weights/full.npz")
    if set(frames[4].index) != set(model.h3_index_to_pos_):
        raise ValueError("State/grid mismatch")
    frames[5] = frames[5].loc[
        [h3.cell_to_parent(c, 4) in model.h3_index_to_pos_ for c in frames[5].index]
    ]
    output = {level: {} for level in range(2, 6)}
    for group in ["hazard", "effort"]:
        use = coef[
            (coef.model == "thinned_lgcp_full")
            & (coef.component == group)
            & ~coef.feature.str.startswith("intercept_")
        ]
        if not use.feature.is_unique or use.empty:
            raise ValueError("Invalid coefficient table")
        names = list(use.feature)
        scale = model.haz_scaler if group == "hazard" else model.eff_scaler
        ref = Standardizer(names).fit(frames[4])
        if (
            names != scale.cols
            or not np.allclose(ref.mean_, scale.mean_)
            or not np.allclose(ref.std_, scale.std_)
        ):
            raise ValueError("Unexpected feature order or fitted scaling")
        for level, frame in frames.items():
            delta = scale.transform(frame) * use["mean"].to_numpy()
            output[level][group] = pd.DataFrame(
                summarize(delta, names, group), index=frame.index
            )
            if level == 5:
                continue
            # Attribute a parent by area-weighted mean *component* of its
            # fine cells, not by assuming that log(sum) = sum(log).
            for l in [2, 3]:
                parent = pd.Index(
                    [h3.cell_to_parent(c, l) for c in frame.index], name="h3_index"
                )
                weighted = pd.DataFrame(
                    delta * frame.ocean_area_km2.to_numpy()[:, None], index=parent
                )
                score = weighted.groupby(level=0).sum()
                score = score.div(frame.ocean_area_km2.groupby(parent).sum(), axis=0)
                output[l][group] = pd.DataFrame(
                    summarize(score.to_numpy(), names, group), index=score.index
                )
    return {l: pd.concat(t.values(), axis=1) for l, t in output.items()}


def read_level(level):
    tag = "5_coastal" if level == 5 else str(level)
    return pd.read_parquet(OCEAN / f"ocean_h3_r{tag}_lgcp.parquet").set_index(
        "h3_index"
    )


def check_level(d, l):
    if l in (4, 5):
        context.validate(d)
    if not (
        d.index.is_unique
        and all(h3.is_valid_cell(c) and h3.get_resolution(c) == l for c in d.index)
        and d.h3_res.eq(l).all()
        and d.ocean_area_km2.gt(0).all()
        and d.n_obs_dedup.ge(0).all()
        and d.p_detect_mean.between(0, 1).all()
        and d.blind_spot_score.between(0, 100).all()
        and d.expected_true_q05.le(d.expected_true_q50).all()
        and d.expected_true_q50.le(d.expected_true_q95).all()
        and d.expected_true_q05.ge(0).all()
        and d.expected_unfound_mean.ge(0).all()
        and np.allclose(
            d.expected_true_mean,
            d.expected_obs_mean + d.expected_unfound_mean,
            rtol=2e-5,
        )
        and np.isfinite(
            d.drop(columns=list(context.NULLABLE), errors="ignore").select_dtypes(
                "number"
            )
        )
        .all()
        .all()
    ):
        raise ValueError(f"Inconsistent spatial product r{l}")


def build():
    explanation = components(pd.read_parquet(OCEAN / "lgcp_coefficients.parquet"))
    child = read_level(4)
    for l in [2, 3, 4, 5]:
        d = child if l == 4 else read_level(l)
        check_level(d, l)
        if not d.index.sort_values().equals(explanation[l].index.sort_values()):
            raise ValueError("Missing cells in explanation")
        if l < 4:
            sums = (
                child.groupby("h3_r" + str(l) + "_parent")
                .n_obs_dedup.sum()
                .reindex(d.index)
            )
            if not sums.eq(d.n_obs_dedup).all():
                raise ValueError("Nonconservative roll-up")
        per_area = 1000 / d.ocean_area_km2
        out = pd.DataFrame(
            dict(
                observed_count=d.n_obs_dedup,
                observed_density=d.n_obs_dedup * per_area,
                true_risk_lambda=d.lambda_true_per_1000km2_mean,
                detect_prob=d.p_detect_mean,
                blindspot_score=d.blind_spot_score,
                uncertainty=(d.expected_true_q95 - d.expected_true_q05) * per_area,
                ocean_area_km2=d.ocean_area_km2,
            )
        ).join(explanation[l], validate="1:1")
        if (
            out.isna().any().any()
            or not np.isfinite(out.select_dtypes("number")).all().all()
        ):
            raise ValueError("Incomplete cell attributes")
        out = out.rename_axis("h3").reset_index().sort_values("h3")
        save(out, CORE / f"ocean_r{l}.parquet")
        print(f"Validated H3 r{l}", len(d), int(d.n_obs_dedup.sum()))


if __name__ == "__main__":
    build()
