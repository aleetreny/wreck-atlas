"""One invocation per reservation, private project volume, no access to local data."""

import json
from pathlib import Path
import time

MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507-FP8"
REV = "5a5a776300a41aaa681dd7ff0106608ef2bc90db"
VOLUME = "wreck-atlas-phase1b-c3c96b0"


def weights(volume):
    from huggingface_hub import snapshot_download
    import hashlib

    p = Path(
        snapshot_download(
            MODEL,
            revision=REV,
            local_dir="/work/qwen",
            allow_patterns=["*.json", "*.txt", "*.safetensors", "*.jinja"],
            max_workers=6,
        )
    )
    names = set(
        json.loads((p / "model.safetensors.index.json").read_bytes())[
            "weight_map"
        ].values()
    )
    proof = {
        name: hashlib.file_digest((p / name).open("rb"), "sha256").hexdigest()
        for name in sorted(names)
    }
    volume.commit()
    return dict(
        model=MODEL,
        revision=REV,
        shards=proof,
        bytes=sum((p / n).stat().st_size for n in names),
    )


def dispatch(config):
    import modal

    start = time.monotonic()
    volume = modal.Volume.from_name(VOLUME)
    out = Path("/work/runs") / config["name"]
    out.mkdir(parents=True, exist_ok=False)
    (out / "started").write_text(str(time.time()))
    volume.commit()
    stage = config["stage"]
    if stage == "weights":
        result = weights(volume)
    elif stage in ("read", "judge", "pairs", "challenge"):
        from pipeline.cloud.language import infer

        result = infer(config, out, volume)
    elif stage == "bag" and config["options"].get("bounded"):
        from pipeline.cloud.bag import process

        result = process(config, out, volume)
    elif stage in ("blue", "survey", "bag", "extra"):
        from pipeline.cloud.sea import process

        result = process(config, out, volume)
    elif stage in ("ssl", "fit"):
        from pipeline.seafloor_v2.train import pretrain, finetune

        method = pretrain if stage == "ssl" else finetune
        result = method(
            root="/work",
            seconds=config["seconds"] - 60,
            commit=volume.commit,
            **config["options"],
        )
    else:
        raise ValueError("Unknown workload")
    receipt = {
        "stage": stage,
        "duration_s": round(time.monotonic() - start, 2),
        "result": result,
    }
    (out / "receipt.json").write_text(json.dumps(receipt, allow_nan=False))
    volume.commit()
    return receipt
