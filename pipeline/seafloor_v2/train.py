"""Single-GPU bounded training. Named entry points never create or bill a cloud job."""

import json
import math
import os
import re
import time
from pathlib import Path

import torch
from torch.nn import functional as F

from .data import Labeled, Ocean, digest
from .model import VERSION, Detector, MaskedContrast, augment, physical


def _atomic(path, content):
    tmp = path.with_suffix(".tmp")
    if path.suffix == ".json":
        tmp.write_text(json.dumps(content, allow_nan=False, indent=2) + "\n")
    else:
        torch.save(content, tmp)
    os.replace(tmp, path)


def _load(path):
    return torch.load(path, map_location="cpu", weights_only=True)


def _lr(step, total):
    warm = min(500, max(1, total // 12))
    if step < warm:
        return (step + 1) / warm
    return 0.05 + 0.95 * math.cos(0.5 * math.pi * (step - warm) / (total - warm)) ** 2


def _supervised(model, x, y):
    logits = model(x)
    loss = F.binary_cross_entropy_with_logits(logits, (y > 0).float(), reduction="none")
    # Weak positives are downweighted. OHEM adds weight only to training negatives.
    weight = torch.where(y == 1, 0.35, 1.0)
    top = torch.topk(loss.masked_fill(y > 0, -1), len(y) // 8).values
    value = (weight * loss).mean() + 0.12 * top.mean()
    return value, torch.stack((loss.mean(), top.mean())).detach()


def _train(
    kind,
    root,
    seconds,
    seed,
    batch,
    steps,
    commit,
    checkpoint_seconds,
    device,
    scratch,
    experiment,
):
    start = time.monotonic()
    ssl = kind == "ssl"
    if not (
        0 < seconds < math.inf
        and 0 < checkpoint_seconds < math.inf
        and isinstance(batch, int)
        and batch >= (2 if ssl else 8)
        and isinstance(steps, int)
        and steps > 0
        and isinstance(seed, int)
        and seed >= 0
    ):
        raise ValueError("Invalid time, step, seed or batch configuration")
    dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    gpu = dev.type == "cuda"
    if not gpu and (dev.type != "cpu" or steps > 5 or batch > 16):
        raise ValueError(
            "Production training requires CUDA. CPU is limited to smoke tests"
        )
    if gpu and not torch.cuda.is_bf16_supported():
        raise RuntimeError("This training configuration requires BF16 on CUDA")
    torch.set_num_threads(2)
    torch.manual_seed(seed)
    base = Path(root)
    out = base / "seafloor_v2"
    if experiment is not None:
        if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,47}", experiment):
            raise ValueError("Invalid experiment name")
        out = out / experiment
    out.mkdir(parents=True, exist_ok=True)
    checkpoint = out / f"{kind}_resume.pt"
    final = out / ("encoder.pt" if ssl else "detectors.pt")
    info = out / f"{kind}.json"
    dataset = (
        Ocean(base / "ssl", seed, dev) if ssl else Labeled(base / "supervised.npz", dev)
    )
    cfg = {
        "kind": kind,
        "version": VERSION,
        "seed": seed,
        "batch": batch,
        "steps": steps,
        "input_sha256": dataset.identity,
        "scratch": scratch,
    }
    if not ssl:
        encoder = out / "encoder.pt"
        if experiment and not encoder.exists():
            encoder = base / "seafloor_v2" / "encoder.pt"
        pretrained = _load(encoder)
        if pretrained["version"] != VERSION or pretrained["step"] <= 0:
            raise ValueError("Invalid or incompatible SSL checkpoint")
        cfg.update(
            encoder_sha256=digest(encoder),
            ssl_steps=pretrained["step"],
            encoder_lr=0.0004,
            head_lr=0.001,
        )
    state = _load(checkpoint) if checkpoint.exists() else None
    if state is not None and state["config"] != cfg:
        raise ValueError(
            "Resume mismatch. Restore identical inputs/configuration or use a fresh root"
        )
    if state is None and (final.exists() or info.exists()):
        raise ValueError("Output exists without its training checkpoint")
    arms = ["ssl", "scratch"] if scratch else ["ssl"]
    folds = 1 if ssl else 6
    networks = {}
    opts = {}
    for i in range(folds):
        for arm in arms:
            name = f"{arm}_{i}"
            torch.manual_seed(seed + i)
            model = MaskedContrast() if ssl else Detector()
            if not ssl and arm == "ssl":
                model.encoder.load_state_dict(pretrained["encoder"])
            model.to(device=dev, memory_format=torch.channels_last)
            rates = [0.0015] if ssl else [cfg["encoder_lr"], cfg["head_lr"]]
            layers = [model] if ssl else [model.encoder, model.head]
            groups = [
                {"params": layer.parameters(), "base_lr": rate, "lr": rate}
                for layer, rate in zip(layers, rates)
            ]
            opt = torch.optim.AdamW(groups, weight_decay=0.025, fused=gpu)
            if state is not None:
                model.load_state_dict(state["models"][name])
                opt.load_state_dict(state["optimizers"][name])
            networks[name], opts[name] = model, opt
    step, curve, previous_s = 0, [], 0.0
    if state is not None:
        step, curve, previous_s = state["step"], state["curve"], state["elapsed_s"]
        if ssl:
            dataset.restore(state["data"])
        torch.random.set_rng_state(state["rng"])
        if gpu:
            torch.cuda.set_rng_state(state["cuda_rng"], dev)
        del state
    first_step = step
    initial_s = time.monotonic() - start
    labels = (
        ["loss", "reconstruction", "contrast", "pair_top1"]
        if ssl
        else ["loss", "bce", "hard_bce"]
    )
    count = 0
    averages = torch.zeros((len(arms), len(labels)), device=dev)
    last_save = time.monotonic()

    def save():
        elapsed = time.monotonic() - start
        elapsed_s = previous_s + elapsed
        weights = {key: net.state_dict() for key, net in networks.items()}
        resume = {
            "config": cfg,
            "step": step,
            "curve": curve,
            "elapsed_s": elapsed_s,
            "models": weights,
            "optimizers": {key: opt.state_dict() for key, opt in opts.items()},
            "rng": torch.random.get_rng_state(),
            "cuda_rng": torch.cuda.get_rng_state(dev) if gpu else None,
            "data": dataset.state() if ssl else None,
        }
        _atomic(checkpoint, resume)
        payload = {"version": VERSION, "config": cfg, "step": step}
        if ssl:
            payload.update(encoder=networks["ssl_0"].encoder.state_dict())
        else:
            payload.update(models=weights)
        _atomic(final, payload)
        result = dict(
            **cfg,
            step=step,
            completed=step == steps,
            folds=folds,
            arms=arms,
            elapsed_s=round(elapsed_s, 3),
            call_s=round(elapsed, 3),
            setup_s=round(initial_s, 3),
            steps_this_call=step - first_step,
            samples=step * folds * batch,
            updates=step * folds * len(arms),
            experiment=experiment,
            curve=curve,
            device=dev.type,
            torch_version=str(torch.__version__),
            weights_sha256=digest(final),
            checkpoint_sha256=digest(checkpoint),
        )
        if ssl:
            result.update(dataset.stats())
        else:
            result["strata_by_fold"] = dataset.counts
        if gpu:
            result.update(
                gpu=torch.cuda.get_device_name(dev),
                peak_allocated_bytes=torch.cuda.max_memory_allocated(dev),
            )
        _atomic(info, result)
        if commit is not None:
            commit()
        return result

    # One complete iteration touches every requested fold/arm. No time-starved last fold.
    while step < steps and time.monotonic() - start < seconds:
        rate = _lr(step, steps)
        for i in range(folds):
            if ssl:
                z, r = dataset.next(batch)
            else:
                z, r, y = dataset.sample(i, batch)
                x = physical(augment(z, 1), r)
            for j, arm in enumerate(arms):
                key = f"{arm}_{i}"
                net, opt = networks[key], opts[key]
                for group in opt.param_groups:
                    group["lr"] = group["base_lr"] * rate
                opt.zero_grad(set_to_none=True)
                with torch.autocast(
                    device_type=dev.type, dtype=torch.bfloat16, enabled=gpu
                ):
                    loss, values = net(z, r) if ssl else _supervised(net, x, y)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(net.parameters(), max_norm=2.0)
                opt.step()
                averages[j, 0] += loss.detach()
                averages[j, 1:] += values
        count += folds
        step += 1
        now = time.monotonic()
        due = now - last_save >= checkpoint_seconds
        done = step == steps or now - start >= seconds
        if step == 1 or step % (100 if ssl else 25) == 0 or done or due:
            values = (averages / count).tolist()
            if not all(math.isfinite(v) for row in values for v in row):
                raise FloatingPointError(
                    "Nonfinite loss, retaining previous checkpoint"
                )
            entry = {
                "step": step,
                "lr_factor": rate,
                "elapsed_s": round(previous_s + now - start, 3),
            }
            for arm, row in zip(arms, values):
                entry[arm] = dict(zip(labels, row))
            curve.append(entry)
            averages.zero_()
            count = 0
        if due and not done:
            result = save()
            last_save = time.monotonic()
            if last_save - start >= seconds:
                return result
    if step == 0:
        raise TimeoutError("No updates within the training budget")
    return save()


def pretrain(
    root="/work",
    seconds=90,
    seed=2743,
    batch=256,
    steps=20000,
    *,
    commit=None,
    checkpoint_seconds=120,
    device=None,
    experiment=None,
):
    """Accumulate up to steps SSL updates. Repeat same root/configuration to resume."""
    return _train(
        "ssl",
        root,
        seconds,
        seed,
        batch,
        steps,
        commit,
        checkpoint_seconds,
        device,
        False,
        experiment,
    )


def finetune(
    root="/work",
    seconds=90,
    seed=2743,
    batch=128,
    steps=1000,
    *,
    commit=None,
    checkpoint_seconds=120,
    device=None,
    scratch=True,
    experiment=None,
):
    """Accumulate steps in EACH fold. Optional paired random-init control, enabled by default."""
    return _train(
        "fit",
        root,
        seconds,
        seed,
        batch,
        steps,
        commit,
        checkpoint_seconds,
        device,
        scratch,
        experiment,
    )
