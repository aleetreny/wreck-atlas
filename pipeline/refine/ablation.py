"""Compare hard vs random additional training examples, same folds and seeds."""

import json
import pickle
import sys

import numpy as np

from .fit import FOLDS, matrices, original, predict
from .matching import suppress
from .report import DEST, SEEDS, pooled, predictions, summarize
from .scan import OUT, TRAIN, guard, read, sha

TARGET = DEST.with_name("ablation.json")


def run(replay):
    guard()
    data = matrices()
    folds = {}
    meta = {str(s): read(OUT / f"control_{s}.json") for s in SEEDS}
    for held, keys in FOLDS.items():
        group = held if held in TRAIN else "external"
        scout = predictions(held, data, False)[:, 0:1]
        control = []
        for seed in SEEDS:
            item = meta[str(seed)][group]
            path = OUT / f"control_{group}_{seed}.pkl"
            assert sha(path) == item["weights"]
            if replay:
                models = pickle.loads(path.read_bytes())
            parts = []
            for k in keys:
                p = OUT / f"control_{k}_{seed}.npy"
                assert sha(p) == item["scores"][k]
                score = np.load(p)
                if replay:
                    assert np.array_equal(score, predict(models, data[k]["X"]))
                parts.append(score)
            control.append(np.hstack(parts))
        rank = np.concatenate([scout, np.stack(control)], axis=1).mean((0, 1))
        xy = np.vstack([data[k]["xy"] + [i * 1e8, 0] for i, k in enumerate(keys)])
        chart = np.vstack(
            [original(k)["chart"] + [i * 1e8, 0] for i, k in enumerate(keys)]
        )
        keep = suppress(xy, rank)
        ref = read(DEST)["folds"][held]
        results = {
            "random_extra": summarize(xy[keep], chart, rank[keep], ref["km2"], True),
            "hard": ref["models"]["profiles"],
        }
        folds[held] = dict(
            **{k: v for k, v in ref.items() if k != "models"}, models=results
        )
        print(held, [v["curve"][6]["tp"] for v in results.values()], flush=True)
    result = {"folds": folds, "lobo": pooled(folds, TRAIN), "replicas": meta}
    if replay:
        assert result == read(TARGET)
    else:
        TARGET.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    run("--verify" in sys.argv)
