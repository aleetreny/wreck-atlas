"""Masked relief reconstruction. Remote worker sees unordered random seafloor patches only."""

import hashlib
import io
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path("data/interim/seafloorssl")
IMAGE = "pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime"
SEED = 67541
STEPS = {"pilot": 20, "fit": 1200}
LIMIT = {"pilot": 150, "fit": 960}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def background():
    import numpy as np

    private = Path("data/restricted/mbes")
    counts = json.loads(Path("data/interim/mbes/benchmark.json").read_text())["basins"]
    data = {}
    rng = np.random.default_rng(SEED)
    keys = sorted(counts)
    for i, basin in enumerate(keys):
        raw = json.loads((private / (basin + "_slices.json")).read_text())
        parts = []
        for name, n, k in raw:
            if not k:
                continue
            x = np.load(
                private / "patches" / (name + ".npy"), mmap_mode="r", allow_pickle=False
            )
            if x.shape != (n + k, 12, 24, 24) or x.dtype != "float32":
                raise ValueError("Schema")
            # The last k are simple random samples. Never send proposal tensors or locations.
            parts.append(x[n : n + k].copy())
        arr = np.concatenate(parts)
        if len(arr) != counts[basin]["ssl_random"] or not np.isfinite(arr).all():
            raise ValueError("Count")
        data["b" + str(i)] = arr[rng.permutation(len(arr))]
    ROOT.mkdir(exist_ok=True, parents=True)
    for mode in STEPS:
        f = ROOT / (mode + ".npz")
        np.savez_compressed(
            f, **{k: v[:32] if mode == "pilot" else v for k, v in data.items()}
        )
        info = {
            "sha256": digest(f.read_bytes()),
            "folds": keys,
            "rows": [len(a) for a in data.values()],
        }
        (ROOT / (mode + ".json")).write_text(json.dumps(info))
        print(mode, info, f.stat().st_size)


def encoder():
    from torch import nn

    layers = []
    for c, h in [(12, 24), (24, 48), (48, 64)]:
        layers.extend(
            [
                nn.Conv2d(c, h, 3, 2, 1, bias=False),
                nn.GroupNorm(8, h),
                nn.GELU(),
                nn.Conv2d(h, h, 3, 1, 1, bias=False),
                nn.GroupNorm(8, h),
                nn.GELU(),
            ]
        )
    return nn.Sequential(*layers)


def worker(blob, mode, device="cuda"):
    import time

    import numpy as np
    import torch
    from torch import nn
    from torch.nn import functional as F

    t = time.monotonic()
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    archive = np.load(io.BytesIO(blob), allow_pickle=False)
    if any(
        a.dtype != np.float32 or a.shape[1:] != (12, 24, 24) for a in archive.values()
    ):
        raise ValueError("Invalid patches")
    steps = STEPS[mode]
    if device == "cpu":
        steps = 3
    folds = [0] if mode == "pilot" else [*range(len(archive.files)), -1]
    for held in folds:
        torch.manual_seed(SEED + held)
        train = [k for k in archive.files if k != "b" + str(held)]
        bg = torch.as_tensor(np.concatenate([archive[k] for k in train]), device=device)
        net = encoder().to(device)
        decoder = nn.Sequential(
            nn.Conv2d(64, 128, 3, 1, 1),
            nn.GELU(),
            nn.Conv2d(128, 8 * 64, 1),
            nn.PixelShuffle(8),
        ).to(device)
        opt = torch.optim.AdamW([*net.parameters(), *decoder.parameters()], lr=0.001)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps)
        error = []
        for _ in range(steps):
            x = bg[torch.randint(len(bg), (96,), device=device)]
            mask = F.interpolate(
                (torch.rand((len(x), 1, 6, 6), device=device) < 0.5).float(),
                scale_factor=4,
            )
            # Instance-level loss stops the roughest backgrounds from dominating.
            scale = x[:, :8].square().mean((2, 3), keepdim=True).sqrt().clamp_min(0.08)
            z = x * (1 - mask)
            z[torch.rand(len(x), device=device) < 0.50, 8:] = 0
            pred = decoder(net(z))
            losses = F.smooth_l1_loss(pred, x[:, :8] / scale, reduction="none")
            loss = (losses * mask).sum() / (8 * mask.sum())
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            scheduler.step()
            error.append(loss.detach())
        a = torch.stack(error).cpu().numpy()
        if not np.isfinite(a).all():
            raise ValueError("Nonfinite reconstruction loss")
        out = io.BytesIO()
        torch.save(net.cpu().state_dict(), out)
        payload = out.getvalue()
        yield (
            dict(
                fold=held,
                train=train,
                steps=steps,
                n=len(bg),
                initial=float(a[: min(10, steps)].mean()),
                final=float(a[-min(10, steps) :].mean()),
                seconds=time.monotonic() - t,
                torch=str(torch.__version__),
                gpu=torch.cuda.get_device_name(0) if device == "cuda" else "cpu",
                digest=digest(payload),
                input_digest=digest(blob),
            ),
            payload,
        )


def remote(mode, job):
    import modal

    if os.environ.get("MODAL_PROFILE") != "alejandrotreny100":
        raise RuntimeError("Unapproved profile")
    ledger = json.loads(Path("pipeline/MODAL_BUDGET_LEDGER.json").read_text())
    last = ledger["jobs"][-1]
    if not (
        job.startswith("wreck-atlas-ssl-" + mode + "-")
        and job.replace("-", "").isalnum()
        and last["job"] == job
        and last["actual_usd"] is None
        and last["hardware"] == "A10"
        and last["max_seconds"] >= LIMIT[mode] + 180
        and Decimal(last["reserved_usd"])
        >= Decimal("0.65" if mode == "pilot" else "1.20")
        and Decimal(ledger["spent_usd"]) + Decimal(ledger["pending_usd"]) <= Decimal(32)
    ):
        raise ValueError("No safe reservation")
    f = ROOT / (mode + ".npz")
    cfg = json.loads((ROOT / (mode + ".json")).read_text())
    data = f.read_bytes()
    if len(data) > 240_000_000 or digest(data) != cfg["sha256"]:
        raise ValueError("Input mismatch")
    if mode == "fit":
        pilot = json.loads((ROOT / "pilot-0.result").read_text())
        if pilot["steps"] != STEPS["pilot"] or not pilot["final"] < pilot["initial"]:
            raise ValueError("Pilot did not converge")
    with (ROOT / (job + ".launch")).open("x") as f:
        f.write(last["started"])
    image = modal.Image.from_registry(IMAGE).add_local_python_source("ssl_gpu")
    app = modal.App(job, include_source=False)
    import ssl_gpu

    fn = app.function(
        image=image,
        gpu="A10",
        cpu=(2, 2),
        memory=(8192, 8192),
        max_containers=1,
        min_containers=0,
        timeout=LIMIT[mode],
        startup_timeout=180,
        scaledown_window=2,
        include_source=False,
    )(ssl_gpu.worker)
    with app.run():
        print(app.app_id, flush=True)
        (ROOT / (job + ".app")).write_text(app.app_id)
        for report, weights in fn.remote_gen(data, mode):
            if (
                report["digest"] != digest(weights)
                or report["input_digest"] != cfg["sha256"]
            ):
                raise ValueError("Checksum")
            name = mode + "-" + str(report["fold"])
            (ROOT / (name + ".pt")).write_bytes(weights)
            (ROOT / (name + ".result")).write_text(json.dumps(report, indent=2))
            print(report, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        background()
    elif sys.argv[1] == "smoke":
        print(next(worker((ROOT / "pilot.npz").read_bytes(), "pilot", "cpu"))[0])
    else:
        remote(*sys.argv[1:])
