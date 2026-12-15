"""Freeze support before opening the canonical final models. Aggregate output only."""

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import numpy as np
import torch

from pipeline.refine.profiles import PAD, STEP, scan
from pipeline.refine.scan import read, sha
from pipeline.seafloor_v2 import evaluate as scoring
from pipeline.seafloor_v2.local import WORK, extract

from . import inputs, separation, surface
from .inputs import EPSG, KINDS, ROOT, local, require
from .separation import SPAN, held

DEST = Path("data/interim/surface_check")
LINKED = ROOT / "linked.parquet"


def encode(data):
    return (json.dumps(data, allow_nan=False, sort_keys=True, indent=2) + "\n").encode()


def save_once(path, data):
    # Never replace a previous freeze, even if a second invocation races this one.
    payload = encode(data)
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=DEST) as tmp:
            tmp.write(payload)
            tmp.flush()
            try:
                os.link(tmp.name, path)
            except FileExistsError:
                pass
    require(local(path).read_bytes() == payload, "Inconsistent replay")


def prepare(windows, counts, sites, known, veto=separation.negative_veto):
    regions, ready, seen = {}, {}, set()
    for region in EPSG:
        stats = counts[region]
        retained = separation.separated(region, windows.pop(region, []), known, stats)
        layers, owners = surface.merge(retained, stats)
        del retained
        valid, info, token = surface.support(region, layers, owners)
        del owners
        charts, keys = surface.references(region, sites, valid, info, stats, veto)
        require(seen.isdisjoint(keys), "Shared reference entities between regions")
        seen.update(keys)
        for row in info.values():
            row["status"] = (
                "no_support"
                if not row["pixels"]
                else ("no_references" if not row["n"] else "supported")
            )
        regions[region] = dict(
            held=held(region), coverage=stats, support_sha256=token, sensors=info
        )
        ready[region] = (layers, charts)
    return regions, ready


def freeze():
    inputs.check_lock()
    require(LINKED.is_file(), "Missing phase1b linked catalogue")
    known, shards = separation.history()
    linked = sha(local(LINKED))
    linkage = Path("research/audits/metrics/v2/linkage.json")
    if linkage.exists():
        require(read(local(linkage))["linked"] == linked, "Linkage digest mismatch")
    prior = separation.old_keys()
    sites = surface.catalogue(separation.table(LINKED, surface.COLUMNS), prior)
    require(sha(LINKED) == linked, "Linked table changed")
    windows, counts, receipts = inputs.load()
    regions, ready = prepare(windows, counts, sites, known)
    source = Path("pipeline/surface_check")
    code = {p.name: sha(p) for p in source.glob("*.py") if p.name != "test.py"}
    report = dict(
        protocol_lock_sha256=inputs.LOCK_SHA,
        evaluator_sha256=code,
        linked_sha256=linked,
        receipts_sha256=receipts,
        regions=regions,
        historical_key_veto_size=len(prior),
        shared_reference_keys=0,
        negative_veto_m=500,
        separation_margin_m=1000,
        selection="provider midpoint + chart stratum within selected surveys",
        cell_size_m=STEP,
        weak_references=True,
        academic_human_gold_certified="pending_human_review",
    )
    save_once(DEST / "support.json", report)
    return report, ready, shards


def final_config(fit, ssl):
    for kind, config in (("fit", fit), ("ssl", ssl)):
        require(
            config["kind"] == kind
            and config["device"] == "cuda"
            and config["experiment"] is None
            and config["completed"] is True
            and config["step"] == config["steps"] > 0,
            "Unfinished or experimental model",
        )
    require(
        fit["folds"] == 6
        and fit["encoder_sha256"] == ssl["weights_sha256"]
        and fit["ssl_steps"] == ssl["step"],
        "Inconsistent final models",
    )


def final_models(shards):
    require(
        all(
            (WORK / name).is_file() for name in ("fit.json", "ssl.json", "detectors.pt")
        ),
        "Missing final model files",
    )
    paths = [local(WORK / name) for name in ("fit.json", "ssl.json", "detectors.pt")]
    fit, ssl = map(read, paths[:2])
    final_config(fit, ssl)
    bundle = scoring.load_weights()
    require(
        fit == read(paths[0])
        and ssl == read(paths[1])
        and sha(paths[2]) == fit["weights_sha256"]
    )
    verified = separation.ssl_verified(ssl, shards)
    return bundle, dict(
        weights_sha256=fit["weights_sha256"],
        encoder_sha256=ssl["weights_sha256"],
        supervised_sha256=fit["input_sha256"],
        ssl_shards_verified=verified,
        exploratory=not verified,
        steps=fit["step"],
        ssl_steps=ssl["step"],
    )


def infer(layers, kind, charts, row, scorer):
    """Accumulate every proposal before ranking, suppressing, or comparing to references."""
    xy, matrices, pixels = [], [], 0
    values = {name: [] for name in scorer.models}
    for cell, group in sorted(layers):
        if KINDS[group[1]] != kind:
            continue
        z = surface.padded(layers, cell, group)
        total, part = scan(z)
        pixels += total
        if part is None:
            continue
        y, x, _, descriptors = part
        left, top = cell[0] * SPAN, (cell[1] + 1) * SPAN
        centers = np.column_stack([left + (x + 0.5) * STEP, top - (y + 0.5) * STEP])
        xy.append(centers)
        matrices.append(descriptors)
        batch = scorer.batch
        batches = (
            (idx, extract(z, centers[idx], left, top, PAD))
            for idx in (
                np.arange(i, min(i + batch, len(y))) for i in range(0, len(y), batch)
            )
        )
        for name, pred in scoring.score_batches(scorer, batches, len(y)).items():
            values[name].append(pred)
    require(pixels == row["pixels"], "Support changed between freeze and inference")
    positions = np.vstack(xy) if xy else np.empty((0, 2))
    require(len(np.unique(positions, axis=0)) == len(positions), "Duplicate proposals")
    X = np.vstack(matrices) if matrices else np.empty((0, 311), "f4")
    matrices.clear()
    scores = {
        k: np.concatenate(v) if v else np.empty(0, "f4") for k, v in values.items()
    }
    scores["profiles"] = scoring.profile_scores(X, scorer.held)
    all_sites, comparable = charts
    report = scoring.summarize(positions, all_sites, row["km2"], scores)
    report["comparable"] = scoring.summarize(positions, comparable, row["km2"], scores)
    return report


def evaluate(report, ready, bundle):
    for region, (layers, charts) in ready.items():
        scorer = None
        for kind, row in report["regions"][region]["sensors"].items():
            row["evaluation"] = None
            if row["status"] != "supported":
                continue
            if scorer is None:
                scorer = scoring.Scorer(bundle, held(region), batch=96)
            row["evaluation"] = infer(layers, kind, charts[kind], row, scorer)
        layers.clear()
        print("Verified region", region, flush=True)
    return report


def main(mode):
    os.umask(0o077)
    require(__debug__ and mode in ("freeze", "evaluate"))
    require(Path.cwd() == Path(__file__).resolve().parents[2])
    require(
        DEST.resolve() == Path.cwd() / DEST
        and shutil.disk_usage(".").free >= 30 * 2**30 + 2**24
    )
    DEST.mkdir(mode=0o700, exist_ok=True)
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    report, ready, shards = freeze()
    print("Verified frozen support", sha(DEST / "support.json"), flush=True)
    if mode == "evaluate":
        bundle, provenance = final_models(shards)
        report.update(provenance, support_file_sha256=sha(DEST / "support.json"))
        evaluate(report, ready, bundle)
        inputs.check_lock()
        save_once(DEST / "metrics.json", report)
        print("Verified aggregate report", sha(DEST / "metrics.json"), flush=True)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as error:
        # Never interpolate exceptions from data readers, PROJ or assertions.
        trace = error.__traceback__
        module = "evaluate"
        line = 0
        while trace:
            if Path(trace.tb_frame.f_code.co_filename).parent == Path(__file__).parent:
                if trace.tb_frame.f_code.co_name == "require":
                    break
                line = trace.tb_lineno
                module = Path(trace.tb_frame.f_code.co_filename).stem
            trace = trace.tb_next
        message = (
            str(error) if isinstance(error, inputs.CheckError) else type(error).__name__
        )
        print("Transfer halted", message, module, line, file=sys.stderr)
        sys.exit(1)
