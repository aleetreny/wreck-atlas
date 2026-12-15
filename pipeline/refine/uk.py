"""Strict 52/64 EA support sensitivity with the identical external models."""

import json
import pickle
import sys
from pathlib import Path

import numpy as np

from .fit import predict
from .matching import suppress
from .profiles import PAD, scan
from .report import DEST, SEEDS, summarize
from .scan import EA, OUT, STEP, ea_grids, guard, read, sha

TARGET = DEST.with_name("uk_strict.json")


def run():
    guard()
    prior = Path("data/restricted/uk_survey/min_52_of_64.npz")
    assert (
        sha(prior) == "9b34359966b257e5a0b12e336535bf2f65bd1d4764d2777e0dc1717aa394bfe3"
    )
    original = dict(np.load(prior))
    stats = read(EA)["min_52_of_64"]
    area = 0.0
    coords, feats, base = [], [], []
    for key, z, scale, left, top in ea_grids(52):
        pixels, (y, x, b, X) = scan(np.pad(z, PAD, constant_values=np.nan))
        assert pixels == stats["mosaics"][key]["pixels"]
        area += pixels * STEP**2 / 1e6 / scale
        coords.append(
            np.column_stack([left + (x + 0.5) * STEP, top - (y + 0.5) * STEP])
        )
        feats.append(X)
        base.append(b)
    xy = np.vstack(coords)
    assert np.array_equal(xy[np.concatenate(base)], original["xy"])
    assert abs(area - stats["km2"]) < 1e-8
    preds = []
    for s in SEEDS:
        p = OUT / f"external_{s}.pkl"
        assert sha(p) == read(OUT / f"fit_{s}.json")["external"]["weights"]
        preds.append(predict(pickle.loads(p.read_bytes()), np.vstack(feats)))
    scores = np.mean(preds, axis=(0, 1))
    keep = suppress(xy, scores)
    chart = original["chart"]
    context = summarize(original["xy"], chart, original["context"], area, True)
    profiles = summarize(xy[keep], chart, scores[keep], area, True)
    result = {
        "km2": area,
        "n": len(chart),
        "proposals": len(xy),
        "context": context,
        "profiles": profiles,
    }
    if "--verify" in sys.argv:
        assert result == read(TARGET)
    else:
        TARGET.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(
        "EA strict",
        len(chart),
        [(v["curve"][6]["tp"], v["review100"]["tp"]) for v in (context, profiles)],
    )


if __name__ == "__main__":
    run()
