"""Exchange a verified local release with its predecessor, retaining both on disk."""

import argparse
import ctypes
import json
import os
import re
import shutil
import sys

from pipeline.acquire import sha
from pipeline.phase1b.package import DEPLOY, ROOT, METRICS, V1, inventory, check
from pipeline.phase1b.privacy import permissions, check_exclusion, scan


def swap(a, b):
    """Atomic directory exchange on macOS or Linux. Fail closed on other systems."""
    lib = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename = lib.renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        result = rename(os.fsencode(a), os.fsencode(b), 2)  # RENAME_SWAP
    elif sys.platform == "linux":
        rename = lib.renameat2
        rename.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        result = rename(
            -100, os.fsencode(a), -100, os.fsencode(b), 2
        )  # RENAME_EXCHANGE
    else:
        raise OSError("Missing atomic directory exchange")
    if result:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def validate(root):
    path = root / "manifest.json"
    data = json.loads(path.read_bytes())
    check(data.pop("trial", None) is False, "Trial build")
    proof = json.loads((METRICS / "release.json").read_bytes())
    check(
        proof["manifest"] == sha(path) and proof["wasm"],
        "Run phase1b.verify on this exact build first",
    )
    check(data == inventory(root), "Release changed after validation")
    return proof["manifest"]


def digest_tree(folder):
    result = {}
    for obj in folder.rglob("*"):
        check(not obj.is_symlink(), "Unexpected symlink")
        if obj.is_file():
            result[str(obj.relative_to(folder))] = sha(obj)
    return result


def promote(name):
    os.umask(0o077)
    check(re.fullmatch("[a-z0-9_-]+", name), "Use staging folder name")
    root = ROOT / name
    for path in (root, DEPLOY, V1):
        check(path.resolve() == path.absolute() and path.is_dir(), "Invalid folder")
    check(
        root != V1 and shutil.disk_usage(".").free > 32 * 1024**3,
        "Staging or disk space",
    )
    wanted = validate(root)
    old = sha(DEPLOY / "manifest.json")
    prior = ROOT / ("archive-" + old[:16])
    check(not prior.exists() and old != wanted, "Duplicate promotion")
    if old == sha(V1 / "manifest.json"):
        check(digest_tree(DEPLOY) == digest_tree(V1), "V1 changed since staging")
    else:
        previous = json.loads((DEPLOY / "manifest.json").read_bytes())
        check(
            previous.pop("trial", None) is False and previous == inventory(DEPLOY),
            "Unknown predecessor",
        )
    permissions()
    status, ids, points = check_exclusion(True)
    check(not status["disclosure"], "Disclosure policy")
    scan(root, ids, points)
    swap(root, DEPLOY)
    try:
        check(
            sha(DEPLOY / "manifest.json") == wanted
            and sha(root / "manifest.json") == old,
            "Identity drift",
        )
        root.rename(prior)
    except BaseException:
        swap(root, DEPLOY)
        raise
    print("Local delivery", wanted, "previous", prior)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage")
    promote(parser.parse_args().stage)
