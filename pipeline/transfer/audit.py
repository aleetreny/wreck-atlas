"""Audit eligibility and provenance without using any individual predictions as labels."""

from pathlib import Path

import numpy as np
from features import cluster
from grid import points
from pyproj import Transformer
from scipy.spatial import cKDTree

from pipeline.refine.fit import original
from pipeline.refine.scan import EPSG as OLD_EPSG
from pipeline.refine.scan import OUT, TRAIN

from .common import read, sha
from .surface import EPSG

REFINE = Path("pipeline/refine/metrics.json")


def positions():
    df = points()
    # A generous envelope avoids projecting distant catalogue records into the wrong hemisphere.
    df = df[df.lon.between(-83, -78) & df.lat.between(23, 32)].copy()
    df["priority"] = df.source.map({"ENC": 0, "AWOIS": 1, "UKHO": 2})
    df = df.dropna(subset=["priority"]).sort_values(["priority", "source_id"])
    xy = np.column_stack(
        Transformer.from_crs(4326, EPSG, always_xy=True).transform(
            df.lon.to_numpy(), df.lat.to_numpy()
        )
    )
    return df.reset_index(drop=True), xy


def check_overlap(df):
    assert len(df)
    names = set(df.source + "/" + df.source_id)
    metrics = read(REFINE)
    # Reuse the local UKHO keys, independently pinned by the EA snapshot.
    overlap = Path("data/interim/uk_survey/public_overlap.json")
    assert (
        sha(overlap) == read(Path("pipeline/uk_survey/snapshot.json"))["overlap_sha256"]
    )
    prior = {"UKHO/" + row["source_id"] for row in read(overlap)}
    margin = np.inf
    for key, crs in OLD_EPSG.items():
        if key != "uk":
            prior.update(original(key)["ids"])
        if key in TRAIN:
            p = OUT / (key + ".npz")
            assert sha(p) == metrics["inputs"]["features"][key]
            with np.load(p) as d:
                tree = cKDTree(d["xy"])
            xy = np.column_stack(
                Transformer.from_crs(4326, crs, always_xy=True).transform(
                    df.lon.to_numpy(), df.lat.to_numpy()
                )
            )
            valid = xy[np.isfinite(xy).all(axis=1)]
            if len(valid):
                margin = min(margin, tree.query(valid)[0].min())
    assert margin > 500 and prior.isdisjoint(names)
    return {
        "prior_reference_keys": len(prior),
        "shared_reference_keys": 0,
        "negative_veto_min_projected_m": float(margin),
    }


def references(df, xy, labels, membership):
    usable = np.flatnonzero(labels)
    selected = usable[cluster(xy[usable])]
    assert not cKDTree(xy[selected]).query_pairs(75)
    details = check_overlap(df.iloc[usable])
    details["before_grouping"] = len(usable)
    details["references"] = len(selected)
    details["sources"] = df.iloc[selected].source.value_counts().to_dict()
    return xy[selected], membership[labels[selected]], details
