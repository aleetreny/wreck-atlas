"""Check every frozen private file against the full expanded gazetteer. Aggregates only."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import numpy as np
import pandas as pd
from pyproj import Geod

from pipeline.acquire import atomic, sha
from pipeline.phase1b.queues import OBS, ROOT

PRIVATE = Path("data/restricted")
FROZEN = PRIVATE / "dossiers" / "queue"
REVIEW = PRIVATE / "review-v2.json"
REPORT = Path("research/audits/metrics/v2/privacy.json")


def check(value):
    if not value:
        raise ValueError("Check failed")


def git(*args, payload=None):
    return subprocess.run(
        ["git", *args],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    ).stdout


def permissions():
    check(not git("ls-files", "-z", "data"))
    check(git("check-ignore", "data/restricted/v2-proof").strip())
    for p in [PRIVATE, *PRIVATE.rglob("*")]:
        mode = p.lstat()
        check(not p.is_symlink() and mode.st_uid == os.getuid())
        check(p.is_dir() or (p.is_file() and mode.st_nlink == 1))
        check(mode.st_mode & 0o777 == (0o700 if p.is_dir() else 0o600))


def check_exclusion(ports):
    d = pd.read_parquet(OBS, columns=["lon", "lat"])
    sources = [d.dropna()]
    if ports:
        sources.append(
            pd.read_parquet(ROOT / "ports.parquet", columns=["lon", "lat"]).dropna()
        )
    xy = pd.concat(sources).to_numpy(dtype="f8")
    check(np.isfinite(xy).all() and len(xy) >= 219369)
    q = json.loads((FROZEN / "queue.json").read_bytes())
    check(q["veto_m"] >= 525 and not q["disclosure_allowed"] and len(q["queue"]) == 22)
    eligible = []
    quarantine = []
    names = []
    positions = []
    ell = Geod(ellps="WGS84")
    for item in q["queue"]:
        ref = item["ref"]
        check(re.fullmatch("[a-f0-9]{32}", ref))
        record = json.loads((FROZEN / (ref + ".json")).read_bytes())
        check(
            not record["disclosure_allowed"]
            and not record["validated"]
            and record["ref"] == ref
        )
        x, y = record["position"]["wgs84_lon_lat"]
        names.append(ref.encode())
        positions.append((x, y))
        _, _, distance = ell.inv(
            np.full(len(xy), x), np.full(len(xy), y), xy[:, 0], xy[:, 1]
        )
        check(np.isfinite(distance).all())
        (eligible if np.min(distance) > q["veto_m"] else quarantine).append(ref)
    summary = dict(
        buffer_m=q["veto_m"],
        distances=len(xy) * len(names),
        eligible=len(eligible),
        quarantine=len(quarantine),
        disclosure=False,
        observations=sha(OBS),
        ports=sha(ROOT / "ports.parquet") if ports else None,
    )
    if ports:
        state = dict(eligible=eligible, quarantine=quarantine, **{"checks": summary})
        atomic(REVIEW, (json.dumps(state, sort_keys=True) + "\n").encode())
    return summary, names, positions


def scan(folder, names, positions):
    # Full-precision text, rounded coordinate pairs, both axis orders, and binary64.
    vals = list(names)
    for x, y in positions:
        for pair in ((x, y), (y, x)):
            vals += [np.asarray(pair, dtype=dt).tobytes() for dt in ("<f8", ">f8")]
            for precision in (None, 7, 6, 5):
                raw = [
                    str(t) if precision is None else str(round(t, precision))
                    for t in pair
                ]
                vals.extend(sep.join(raw).encode() for sep in (",", ", ", "\t"))
    tracked = git("ls-files", "-z")
    check(not any(v in tracked for v in names))
    objects = [
        v.split(b" ", 2)[1] for v in git("ls-files", "--stage", "-z").split(b"\0") if v
    ]
    blobs = git("cat-file", "--batch", payload=b"\n".join(objects) + b"\n")
    check(not any(v in blobs for v in vals))
    private = {sha(p) for p in FROZEN.iterdir()}
    sizes = {p.stat().st_size for p in FROZEN.iterdir()}
    # Aho-Corasick is linear in bytes, independent of candidate multiplicity.
    import ahocorasick

    lookup = ahocorasick.Automaton()
    for v in vals:
        lookup.add_word(v.decode("latin1"), True)
    lookup.make_automaton()
    check(folder.is_dir() and not folder.is_symlink())
    n = 0
    for p in [
        *(Path(os.fsdecode(s)) for s in tracked.split(b"\0") if s),
        *folder.rglob("*"),
    ]:
        check(not p.is_symlink() and not any(v in os.fsencode(p) for v in names))
        if p.is_dir():
            continue
        check(p.is_file())
        if p.stat().st_size in sizes:
            check(sha(p) not in private)
        with p.open("rb") as f:
            tail = b""
            for b in iter(lambda: f.read(2**20), b""):
                check(next(lookup.iter((tail + b).decode("latin1")), None) is None)
                tail = b[-120:]
        n += 1
    return n


def run(final=False):
    os.umask(0o077)
    permissions()
    summary, names, positions = check_exclusion(final)
    if final:
        permissions()
        summary.update(
            files_checked=scan(Path("data/processed"), names, positions),
            leaks=0,
            permissions=True,
        )
        atomic(REPORT, (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode())
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--final", action="store_true")
    try:
        print(json.dumps(run(p.parse_args().final)))
    except Exception:
        sys.exit("Private exclusion or release inspection failed. Details withheld.")
