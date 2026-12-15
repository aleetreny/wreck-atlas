"""All paths written by the runner live inside the block E workspace."""

import json
from pathlib import Path

from pipeline.acquire import sha

ROOT = Path("data/interim/ocean_v2")
EXPORT = ROOT / "export"


def save(path, frame):
    path.parent.mkdir(exist_ok=True, parents=True)
    frame.to_parquet(path, index=False, compression="zstd", row_group_size=16384)


def report(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n")


def hash_paths(paths):
    return {str(p): sha(p) for p in paths}
