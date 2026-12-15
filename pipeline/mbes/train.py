"""Masked patch reconstruction, supervised tuning and one-to-one continuous FROC."""

import argparse
import json

import numpy as np
import torch
from acquire import POINTS, PRIVATE, WORK, save, sha
from features import CHANNELS, EXCLUDE, PATCHES, RADIUS, SIDE, SNAP_RADIUS, TEST_RADIUS
from grid import REGIONS, secure
from scipy.spatial import cKDTree
from torch import nn
from torch.nn import functional as F

SEED = 2743
BUDGETS = (0, 1, 5, 10, 25, 50, 100, 250, 500, 1000)
LIMIT = 96


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Conv2d(len(CHANNELS), 12, 3, 2, 1),
            nn.GroupNorm(3, 12),
            nn.GELU(),
            nn.Conv2d(12, 24, 3, 2, 1),
            nn.GroupNorm(4, 24),
            nn.GELU(),
            nn.Conv2d(24, 32, 3, 2, 1),
            nn.GroupNorm(4, 32),
            nn.GELU(),
        )
        self.decoder = nn.Sequential(nn.Conv2d(32, 8 * 64, 1), nn.PixelShuffle(8))
        self.head = nn.Sequential(
            nn.Flatten(),
            nn.Linear(32 * 9, 32),
            nn.GELU(),
            nn.Dropout(0.20),
            nn.Linear(32, 1),
        )

    def forward(self, x):
        return self.head(self.encoder(x)).flatten()


def load(basin):
    array = []
    background = []
    for name, n, k in json.loads((PRIVATE / f"{basin}_slices.json").read_text()):
        patches = np.load(PATCHES / (name + ".npy"))
        assert patches.shape == (n + k, len(CHANNELS), SIDE, SIDE)
        array.append(patches[:n])
        background.append(patches[n:])
    d = dict(np.load(PRIVATE / f"{basin}.npz"))
    d["x"] = torch.from_numpy(np.concatenate(array))
    d["ssl"] = torch.from_numpy(np.concatenate(background))
    assert len(d["x"]) == len(d["xy"])
    return d


def snap(d, height=None):
    """One-to-one distance-penalised LRM matching, only used for training."""
    links = []
    tree = cKDTree(d["xy"])
    if height is None:
        height = d["x"][:, 0, RADIUS, RADIUS].numpy() * 2
    for j, anchor in enumerate(d["chart"]):
        for i in tree.query_ball_point(anchor, SNAP_RADIUS):
            distance = float(np.linalg.norm(d["xy"][i] - anchor))
            links.append((distance / 60 - np.log1p(height[i]), i, j, distance))
    seen = set()
    taken = set()
    offsets = []
    for _, i, j, distance in sorted(links):
        if i not in taken and j not in seen:
            taken.add(i)
            seen.add(j)
            offsets.append(distance)
    return np.array(sorted(taken), dtype=int), offsets


def draw(x, n):
    return x[torch.randint(len(x), (n,))]


def pretrain(model, background, steps):
    opt = torch.optim.AdamW(model.parameters(), lr=0.002)
    losses = []
    for _ in range(steps):
        x = draw(background, LIMIT)
        mask = F.interpolate(
            (torch.rand(len(x), 1, 6, 6) < 0.50).float(), scale_factor=4
        )
        pred = model.decoder(model.encoder(x * (1 - mask)))
        error = F.smooth_l1_loss(pred, x[:, :8], reduction="none")
        loss = (error * mask).sum() / (8 * mask.sum())
        opt.zero_grad()
        loss.backward()
        opt.step()
        losses.append(loss.item())
    return [float(np.mean(losses[:20])), float(np.mean(losses[-20:]))]


@torch.inference_mode()
def score(model, patches):
    model.eval()
    return torch.cat([model(batch) for batch in patches.split(256)]).numpy()


def fine_tune(model, positive, negative, steps):
    opt = torch.optim.AdamW(model.parameters(), lr=0.001, weight_decay=0.03)
    losses = []
    hard = None
    for i in range(steps):
        if i == steps // 2:
            pool = draw(negative, min(10000, len(negative)))
            hard = pool[np.argsort(score(model, pool))[-max(100, len(pool) // 10) :]]
        model.train()
        pos = draw(positive, LIMIT // 2)
        neg = (
            draw(negative, LIMIT // 2)
            if hard is None
            else torch.cat([draw(negative, LIMIT // 4), draw(hard, LIMIT // 4)])
        )
        x = torch.cat([pos, neg])
        # Channel dropout prevents fixed availability from becoming the only cue.
        x[torch.rand(len(x)) < 0.4, 8:] = 0
        logits = model(x)
        target = torch.cat((torch.ones(len(pos)), torch.zeros(len(neg))))
        loss = F.binary_cross_entropy_with_logits(logits, target)
        opt.zero_grad()
        loss.backward()
        opt.step()
        losses.append(loss.item())
    return [float(np.mean(losses[:20])), float(np.mean(losses[-20:]))]


def froc(d, scores, area, radius=TEST_RADIUS):
    """Greedy detection matching. Threshold ties enter as a group, no interpolation."""
    chart = d["chart"]
    tree = cKDTree(chart)
    order = np.argsort(-scores, kind="stable")
    matched = np.zeros(len(chart), bool)
    hit = np.zeros(len(scores), bool)
    for i in order:
        links = tree.query_ball_point(d["xy"][i], radius)
        eligible = [j for j in links if not matched[j]]
        if eligible:
            j = min(eligible, key=lambda j: np.linalg.norm(d["xy"][i] - chart[j]))
            matched[j] = True
            hit[i] = True
    totals = np.arange(1, len(order) + 1)
    tp = np.cumsum(hit[order])
    fp = totals - tp
    last = np.r_[scores[order[:-1]] != scores[order[1:]], True]
    curve = []
    for budget in BUDGETS:
        idx = np.flatnonzero(last & (fp * 1000 / area <= budget))
        i = idx[-1] if len(idx) else None
        count = int(tp[i]) if i is not None else 0
        false = int(fp[i]) if i is not None else 0
        curve.append(
            {
                "budget": budget,
                "tp": count,
                "fp": false,
                "fp_per_1000": false * 1000 / area,
                "recall": count / len(chart),
                "threshold": float(scores[order[i]]) if i is not None else None,
            }
        )
    return {
        "curve": curve,
        "full_tp": int(hit.sum()),
        "full_fp": int((~hit).sum()),
        "full_recall": float(hit.sum() / len(chart)),
        "full_fp_per_1000": float((~hit).sum() * 1000 / area),
    }, hit


def fit(data, held, ssl, short):
    torch.manual_seed(SEED)
    train = [b for b in data if b != held and len(data[b]["chart"])]
    bg = [b for b in data if b != held]
    assert held not in train and held not in bg
    if held:
        for b in train:
            assert not set(data[b]["ids"]) & set(data[held]["ids"])
    model = Net()
    report = {"train": train, "ssl_regions": bg if ssl else []}
    if ssl:
        background = torch.cat([data[b]["ssl"] for b in bg])
        report["ssl_n"] = len(background)
        report["ssl_loss"] = pretrain(model, background, 8 if short else 300)
    positives = []
    negatives = []
    for b in train:
        d = data[b]
        ix, _ = snap(d)
        positives.append(d["x"][ix])
        far = np.flatnonzero(d["distance"] > EXCLUDE)
        negatives.append(
            d["x"][far]
            if len(far) < 6000
            else d["x"][far[torch.randperm(len(far))[:6000].numpy()]]
        )
    positive = torch.cat(positives)
    negative = torch.cat(negatives)
    report.update(weak_positive=len(positive), weak_negative=len(negative))
    report["bce"] = fine_tune(model, positive, negative, 12 if short else 300)
    if not short:
        path = PRIVATE / f"{held or 'all'}_{'ssl' if ssl else 'scratch'}.pt"
        torch.save(
            {"channels": CHANNELS, "report": report, "state": model.state_dict()}, path
        )
        report["weights_sha256"] = sha(path)
    return model, report


def evaluate(short=False):
    secure()
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True)
    benchmark = json.loads((WORK / "benchmark.json").read_bytes())
    assert sha(POINTS) == benchmark["points_sha256"]
    data = {b: load(b) for b in benchmark["basins"]}
    folds = {}
    for held, d in data.items():
        if not len(d["chart"]):
            continue
        area = benchmark["basins"][held]["km2"]
        result = {"area": area, "n": len(d["chart"])}
        height = d["x"][:, 0, RADIUS, RADIUS].numpy() * 2
        result["lrm"], _ = froc(d, height, area)
        _, offsets = snap(d)
        result["train_label_diagnostic"] = {
            "n": len(offsets),
            "mean_m": float(np.mean(offsets)) if offsets else None,
        }
        for ssl in (False, True):
            model, report = fit(data, held, ssl, short)
            ranks = score(model, d["x"])
            assert np.isfinite(ranks).all()
            kind = "ssl" if ssl else "scratch"
            result[kind], hit = froc(d, ranks, area)
            result[kind]["training"] = report
            if ssl:
                result["ssl150"], _ = froc(d, ranks, area, 150)
                if not short:
                    # Private review queue. A missed catalogue association is not evidence of a wreck.
                    keep = np.flatnonzero((~hit) & (d["distance"] > EXCLUDE))
                    keep = keep[np.argsort(-ranks[keep])[:50]]
                    np.savez_compressed(
                        PRIVATE / f"{held}_review.npz",
                        crs=REGIONS[held],
                        xy=d["xy"][keep],
                        logit=ranks[keep],
                        distance=d["distance"][keep],
                        patches=d["x"][keep].numpy(),
                        status="unverified terrain anomaly",
                    )
        folds[held] = result
        print(held, len(d["chart"]), result["ssl"]["curve"][6], flush=True)
        if short:
            return
        save(WORK / "folds.json", folds)
    _, final = fit(data, None, True, False)
    save(
        WORK / "training.json",
        {
            "seed": SEED,
            "torch": torch.__version__,
            "final": final,
            "benchmark_sha256": sha(WORK / "benchmark.json"),
            "folds_sha256": sha(WORK / "folds.json"),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    evaluate(parser.parse_args().pilot)
