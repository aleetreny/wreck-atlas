"""Project verified aggregate curves into the audit without serialising detections."""

import itertools
import json
from pathlib import Path

from pipeline.acquire import atomic, sha
from pipeline.phase1b.fields import METRICS
from pipeline.phase1b.package import check

BASE = Path("data/interim/seafloor_v2")
FOLDS = ("atlantic", "gulf", "ireland", "lakes", "pacific")
ARMS = ("profiles", "scratch", "ssl", "ensemble")
BUDGETS = (0, 1, 5, 10, 25, 50, 100, 250, 500, 1000)


def validate(region):
    check(region["km2"] > 0 and set(region["models"]) == set(ARMS), "Missing arm")
    for model in region["models"].values():
        check(tuple(r["budget"] for r in model["curve"]) == BUDGETS, "FROC grid")
        previous = -1
        for row in model["curve"]:
            check(
                previous <= row["tp"] <= region["n"]
                and 0 <= row["fp"] <= row["budget"] * region["km2"] / 1000 + 1e-6
                and abs(row["recall"] * region["n"] - row["tp"]) < 1e-5,
                "FROC budget",
            )
            previous = row["tp"]
        fixed = model["review100"]
        check(
            fixed["tp"] + fixed["fp"] == fixed["reviews"]
            and fixed["reviews"] <= region["km2"] * 0.1,
            "Review budget",
        )


def counts(r, arm, i=6):
    return r["models"][arm]["curve"][i]["tp"]


def aggregate():
    d = json.loads((BASE / "metrics.json").read_bytes())
    train = json.loads((BASE / "fit.json").read_bytes())
    pre = json.loads((BASE / "ssl.json").read_bytes())
    check(
        train["completed"]
        and pre["completed"]
        and d["weights_sha256"] == train["weights_sha256"] == sha(BASE / "detectors.pt")
        and train["encoder_sha256"]
        == pre["weights_sha256"]
        == sha(BASE / "encoder.pt"),
        "Inconsistent checkpoints",
    )
    pooled = d["lobo"]
    folds = d["folds"]
    regions = {
        **folds,
        "lobo": pooled,
        "florida": d["florida"],
        "florida_largest": d["florida"]["largest"],
    }
    for region in regions.values():
        validate(region)
    for arm, i in itertools.product(ARMS, range(len(BUDGETS))):
        for k in ("tp", "fp"):
            check(
                sum(folds[f]["models"][arm]["curve"][i][k] for f in FOLDS)
                == pooled["models"][arm]["curve"][i][k],
                "LOBO mismatch",
            )
    differences = {
        k: counts(folds[k], "ensemble") - counts(folds[k], "profiles") for k in FOLDS
    }
    delta = sum(differences.values())
    contrasts = [
        sum(s * x for s, x in zip(signs, differences.values(), strict=True))
        for signs in itertools.product((-1, 1), repeat=len(FOLDS))
    ]
    return dict(
        source_sha256={
            f: sha(BASE / f)
            for f in (
                "ssl.json",
                "fit.json",
                "metrics.json",
                "supervised.json",
                "detectors.pt",
                "encoder.pt",
            )
        },
        weak_references=True,
        training={
            r["kind"]: {
                k: r[k]
                for k in (
                    "steps",
                    "samples",
                    "updates",
                    "elapsed_s",
                    "batch",
                    "gpu",
                    "seed",
                )
            }
            for r in [pre, train]
        },
        delta_by_region=differences,
        delta_recall=delta / pooled["n"],
        sign_flip_two_sided=sum(abs(x) >= abs(delta) for x in contrasts)
        / len(contrasts),
        omit_one_delta={
            k: (delta - v) / (pooled["n"] - folds[k]["n"])
            for k, v in differences.items()
        },
        regions={
            k: {
                "km2": r["km2"],
                "n": r["n"],
                "curves": {
                    a: {
                        "tp": [i["tp"] for i in model["curve"]],
                        "fp": [i["fp"] for i in model["curve"]],
                        "fixed_tp": model["review100"]["tp"],
                        "reviews": model["review100"]["reviews"],
                    }
                    for a, model in r["models"].items()
                },
            }
            for k, r in regions.items()
        },
        budgets=list(BUDGETS),
    )


if __name__ == "__main__":
    info = aggregate()
    atomic(
        METRICS / "vision.json",
        (json.dumps(info, sort_keys=True, indent=2, allow_nan=False) + "\n").encode(),
    )
    print(info["delta_recall"], info["sign_flip_two_sided"], info["omit_one_delta"])
