"""Local cross-basin transfer of the Modal masked encoder. Positions stay on this machine."""

import json
import pickle

import numpy as np
import torch
from grid import secure
from sklearn.ensemble import HistGradientBoostingClassifier
from terrain import radial

# Use PYTHONPATH=$PWD/pipeline/mbes:$PWD/_local/deps:$PWD to import benchmark modules.
from train import EXCLUDE, PRIVATE, WORK, froc, load, snap

from pipeline.ssl_gpu import ROOT, SEED, STEPS, digest, encoder


def read(path):
    return json.loads(path.read_bytes())


def network(basin):
    info = read(ROOT / "fit.json")
    i = info["folds"].index(basin) if basin else -1
    stem = ROOT / f"fit-{i}"
    model = stem.with_suffix(".pt")
    meta = read(stem.with_suffix(".result"))
    if (
        meta["input_digest"] != info["sha256"]
        or digest(model.read_bytes()) != meta["digest"]
        or meta["steps"] != STEPS["fit"]
        or meta["train"]
        != ["b" + str(j) for j, k in enumerate(info["folds"]) if k != basin]
    ):
        raise ValueError("Incorrect pretraining split or checkpoint")
    net = encoder()
    net.load_state_dict(torch.load(model, weights_only=True, map_location="cpu"))
    return net.eval()


@torch.inference_mode()
def features(net, x):
    blocks = []
    for part in x.split(256):
        # Rotation invariance over the four image axes, without giving away survey ID.
        # Exclude azimuth-specific hillshades and ancillary availability in this probe.
        subset = part.clone()
        subset[:, 6:] = 0
        views = []
        for quarter in range(4):
            z = net(subset.rot90(quarter, (-2, -1)))
            views.append(torch.cat([z.mean((2, 3)), z.amax((2, 3))], dim=1))
        blocks.append(torch.stack(views).mean(0).numpy())
    return np.column_stack([radial(x), np.vstack(blocks)])


def train():
    secure()
    torch.set_num_threads(3)
    torch.use_deterministic_algorithms(True)
    split = read(WORK / "folds.json")
    trainsets = {}
    for b in split:
        d = load(b)
        ix, _ = snap(d)
        labels = np.zeros(len(d["x"]), dtype=np.int32)
        labels[ix] = 1
        use = (labels == 1) | (d["distance"] > EXCLUDE)
        trainsets[b] = (d["x"][use], labels[use], set(d["ids"]))
    log = {}
    for held in [*split, None]:
        net = network(held)
        crops = []
        targets = []
        for b, (x, y, ids) in trainsets.items():
            if b == held:
                continue
            if held and (ids & trainsets[held][2]):
                raise ValueError("Chart ID leak")
            crops.append(x)
            targets.append(y)
        X = features(net, torch.cat(crops))
        Y = np.concatenate(targets)
        model = HistGradientBoostingClassifier(
            max_iter=125,
            max_leaf_nodes=12,
            min_samples_leaf=30,
            l2_regularization=3,
            class_weight="balanced",
            early_stopping=False,
            random_state=SEED,
        ).fit(X, Y)
        key = held or "all"
        payload = pickle.dumps(model, protocol=5)
        (PRIVATE / (key + "_probe.pkl")).write_bytes(payload)
        log[key] = dict(
            positive=int(Y.sum()),
            total=len(Y),
            supervised=[b for b in split if b != held],
            sha256=digest(payload),
        )
        (ROOT / "training.json").write_text(json.dumps(log, indent=2))
        print(key, log[key], flush=True)


def evaluate(basin, d, area, fold, terrain):
    meta = read(ROOT / "training.json")[basin]
    payload = (PRIVATE / (basin + "_probe.pkl")).read_bytes()
    if digest(payload) != meta["sha256"] or basin in meta["supervised"]:
        raise ValueError("Invalid fold")
    model = pickle.loads(payload)
    scores = model.decision_function(features(network(basin), d["x"]))
    curve, _ = froc(d, scores, area)
    return {"transfer": curve}


def test():
    from seamless import run

    run(evaluator=evaluate, output_path=ROOT / "continuous.json")


def report():
    baseline = read(WORK / "seamless.json")
    log = read(ROOT / "continuous.json")
    meta = read(ROOT / "training.json")
    if set(log) != set(baseline):
        raise ValueError("Regions differ")
    for basin, row in log.items():
        for item in ["km2", "n", "proposals", "pixels"]:
            if row[item] != baseline[basin][item]:
                raise ValueError("Evaluation masks differ")
    info = read(ROOT / "fit.json")
    weights = []
    for i in [*range(len(info["folds"])), -1]:
        r = read(ROOT / f"fit-{i}.result")
        if digest((ROOT / f"fit-{i}.pt").read_bytes()) != r["digest"]:
            raise ValueError("Weight drift")
        if i != -1 and "b" + str(i) in r["train"]:
            raise ValueError("SSL leakage")
        weights.append(r)
    total = sum(r["n"] for r in log.values())
    area = sum(r["km2"] for r in log.values())
    pooled = []
    for i in range(len(next(iter(log.values()))["transfer"]["curve"])):
        c = [r["transfer"]["curve"][i] for r in log.values()]
        tp = sum(a["tp"] for a in c)
        fp = sum(a["fp"] for a in c)
        pooled.append(
            dict(
                budget=c[0]["budget"],
                tp=tp,
                fp=fp,
                recall=tp / total,
                fp_per_1000=fp * 1000 / area,
            )
        )
    data = dict(
        ssl=weights,
        probe=meta,
        regions=log,
        area_km2=area,
        anchors=total,
        pooled_per_fold_budgets=pooled,
    )
    (ROOT / "metrics.json").write_text(json.dumps(data, indent=2) + "\n")
    print(total, area, pooled[6])


if __name__ == "__main__":
    import sys

    if sys.argv[1] == "train":
        train()
    elif sys.argv[1] == "test":
        test()
    elif sys.argv[1] == "report":
        report()
    else:
        raise ValueError("train, test or report")
