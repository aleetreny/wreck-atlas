"""Audit actual training memberships against independent native H3 centre distances."""

import json
from pathlib import Path

import h3
import numpy as np
import pandas as pd
from sklearn.neighbors import BallTree

from pipeline.acquire import atomic, sha
from pipeline.spatial.validate_spatial import buffered_training
from pipeline.temporal import INPUT

PATH = Path("research/audits/metrics/distance.json")


def run():
    d = pd.read_parquet(
        INPUT, columns=["h3_index", "lat", "lon", "spatial_fold", "basin_id"]
    )
    rad = np.radians(np.array(d.h3_index.map(h3.cell_to_latlng).tolist()))
    report = {
        "grid_sha256": sha(INPUT),
        "method": "nearest native H3 centre by haversine, radius 6371.0088 km",
    }
    for col in ("spatial_fold", "basin_id"):
        rows = {}
        for k in sorted(d[col].unique()):
            te = d[col].eq(k).to_numpy()
            tr, info = buffered_training(d, te)
            nearest = BallTree(rad[tr], metric="haversine").query(rad[te])[0]
            closest = float(nearest.min() * 6371.0088)
            if (tr & te).any() or closest < 100 or not np.isfinite(closest):
                raise ValueError("Spatial overlap at native precision")
            rows[str(k)] = dict(info, haversine_km=closest)
        report[col] = rows
        print(col, len(rows), min(x["haversine_km"] for x in rows.values()))
    atomic(PATH, json.dumps(report, indent=2, sort_keys=True, allow_nan=False).encode())


if __name__ == "__main__":
    run()
