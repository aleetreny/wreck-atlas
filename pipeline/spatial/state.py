"""Numeric LGCP states, reload without pickle and check the actual prediction path."""

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from pipeline.spatial.config import INTERIM_DIR
from pipeline.spatial.models_lgcp import ThinnedLGCP, ThinnedLGCPConfig


def dump(model, path):
    arrays = {
        k: getattr(model, k)
        for k in ["u_mean_", "u_sd_", "theta_mean_", "theta_chol_", "phi_"]
    }
    for key in ["eff_scaler", "haz_scaler"]:
        scaler = getattr(model, key)
        for field in ["mean_", "std_"]:
            arrays[f"{key}.{field}"] = getattr(scaler, field)
    levels = sorted(model.h3_index_to_pos_, key=model.h3_index_to_pos_.get)
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as stream:
        np.savez_compressed(
            stream,
            config=json.dumps(asdict(model.cfg)),
            h3=np.asarray(levels),
            **arrays,
        )
    tmp.replace(path)


def load(path):
    with np.load(path, allow_pickle=False) as state:
        model = ThinnedLGCP(ThinnedLGCPConfig(**json.loads(state["config"].item())))
        for field in ["u_mean_", "u_sd_", "theta_mean_", "theta_chol_"]:
            setattr(model, field, state[field])
        model.phi_ = float(state["phi_"])
        for key in ["eff_scaler", "haz_scaler"]:
            for field in ["mean_", "std_"]:
                setattr(getattr(model, key), field, state[f"{key}.{field}"])
        model.h3_index_to_pos_ = {v: i for i, v in enumerate(state["h3"].tolist())}
    return model


def checkpoint(model, grid, name, directory=INTERIM_DIR / "weights"):
    if not name.isidentifier():
        raise ValueError("Unsafe state name")
    path = Path(directory) / (name + ".npz")
    dump(model, path)
    restored = load(path)
    sample = grid.iloc[::307]
    if len(grid) != len(restored.h3_index_to_pos_):
        raise ValueError("Missing state rows")

    def predict(m):
        return m.predict_posterior(sample, n_samples=20, use_spatial_field=True)

    direct, rebuilt = predict(model), predict(restored)
    for k in direct:
        if not np.array_equal(direct[k], rebuilt[k]):
            raise ValueError(f"{name} reload changed {k}")
    return restored
