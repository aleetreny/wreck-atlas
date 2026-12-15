"""Frozen inputs and local output boundaries. Never import a training entry point."""

import json
import os
import subprocess
from importlib.metadata import version
from pathlib import Path

from pipeline.refine.scan import read, sha

HERE = Path("pipeline/transfer")
RAW = Path("data/raw/transfer")
WORK = Path("data/interim/transfer")
PRIVATE = Path("data/restricted/transfer")
INDEX = Path("data/raw/mbes/scheme.gpkg")
PRIOR = Path("pipeline/mbes/inputs.json")
LOCK = HERE / "lock.json"
MANIFEST = HERE / "inputs.json"


def guard():
    os.umask(0o077)
    if (
        not __debug__
        or sha(LOCK)
        != "5e019c4376e6d54576018b2147aa05f636003e05147f9f7220fd76f78b0635a7"
    ):
        raise RuntimeError("Run without -O and with the original preregistration")
    for root in (PRIVATE, WORK, RAW):
        assert root.resolve() == Path.cwd() / root and root.is_dir()
        assert not any(f.is_symlink() for f in root.rglob("*"))
        subprocess.run(["git", "check-ignore", "-q", str(root / "probe")], check=True)
    assert not subprocess.check_output(["git", "ls-files", "data/restricted/"])
    assert Path(os.environ["TMPDIR"]).resolve() == PRIVATE.resolve()
    for f in [PRIVATE, *PRIVATE.rglob("*")]:
        assert f.stat().st_mode & 0o777 == (0o700 if f.is_dir() else 0o600)
    pins = read(LOCK)
    for f, digest in pins["sha256"].items():
        assert sha(Path(f)) == digest, f
    for name, expected in pins["versions"].items():
        assert version(name) == expected, name
    assert (
        sum(
            f.stat().st_size
            for root in (PRIVATE, WORK, RAW, HERE)
            for f in root.rglob("*")
            if f.is_file()
        )
        < 6 * 2**30
    )


def save_once(path, data):
    content = (
        json.dumps(data, allow_nan=False, indent=2, sort_keys=True, ensure_ascii=False)
        + "\n"
    )
    if path.exists():
        assert path.read_text() == content, "Inconsistent replay of " + str(path)
    else:
        with path.open("x") as f:
            f.write(content)
