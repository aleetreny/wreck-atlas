"""Authorize bounded single-container runs and reconcile per-application charges."""

import argparse
from datetime import datetime, timezone, timedelta
import fcntl
import json
import os
import re
import shutil
import subprocess
import time
from decimal import Decimal as D
from pathlib import Path

from pipeline import budget
from pipeline.acquire import atomic
from pipeline.cloud import worker

PROFILE = "alejandrotreny100"
LOCAL = Path("data/interim/phase1b")
LEDGER = budget.BASE.with_suffix(".json")
RATE = {
    "CPU": 0,
    "H100": 0.001192,
    "H200": 0.001386,
    "A100-80GB": 0.000747,
    "L40S": 0.000553,
}
HARDWARE = {
    "weights": ("CPU", 4, 16),
    "read": ("H100", 6, 40),
    "judge": ("H100", 6, 40),
    "challenge": ("H100", 6, 40),
    "pairs": ("H100", 6, 40),
    "blue": ("CPU", 8, 24),
    "bag": ("CPU", 6, 24),
    "survey": ("CPU", 8, 32),
    "extra": ("CPU", 8, 32),
    "ssl": ("H100", 3, 16),
    "fit": ("H100", 3, 16),
}


def report():
    data = json.loads(
        subprocess.check_output(
            [
                "modal",
                "billing",
                "report",
                "--start",
                "2026-12-15",
                "--end",
                (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat(),
                "--resolution",
                "h",
                "--json",
            ],
            timeout=90,
        )
    )
    return [r for r in data if str(r.get("description", "")).startswith("wreck-atlas-")]


def usable(r):
    if "processed" in r:
        return r["processed"] > r["failed"] and (r["charts"] or r["ssl"]) > 0
    if "rows" in r:
        return (
            r.get("accepted", 0) > 0 and r["seconds"] > 0 and r["rows"] >= r["accepted"]
        )
    if "shards" in r and "bytes" in r:
        return bool(r["shards"]) and r["bytes"] > 0
    return (
        r.get("device") == "cuda"
        and r.get("steps_this_call", 0) > 0
        and r.get("samples", 0) > 0
        and r.get("call_s", 0) > 0
        and bool(r.get("weights_sha256"))
    )


def late_charges(jobs, now=None):
    """Withhold estimated residual compute for ten minutes after a settlement.

    The hardware, RAM and CPU line items may arrive in different billing cycles.
    Use the full reserved ceiling for interrupted jobs. This does not alter the
    provider's observed charge in the ledger.
    """
    now = now or datetime.now(timezone.utc)
    reserve = D(0)
    for j in jobs:
        if not j.get("stage") or j.get("actual_usd") is None:
            continue
        end = datetime.fromisoformat(j["ended"])
        if (now - end).total_seconds() >= 600:
            continue
        limit = D(j["reserved_usd"])
        if j.get("success"):
            sec = D(str(j["worker_seconds"])) + 90
            rate = D("1.75") * (
                D(str(RATE[j["hardware"]]))
                + D("0.0000131") * j["cores"]
                + D("0.00000222") * j["ram_gib"]
            )
            limit = min(
                limit,
                sec * rate * D("1.06")
                + (D(".025") if j["hardware"] != "CPU" else D(".60")),
            )
        reserve += max(D(0), limit - D(j["actual_usd"]))
    return reserve.quantize(D(".0001"), rounding="ROUND_UP")


def save(jobs):
    budget.render(jobs)


def settle(jobs, wait=0):
    for run in jobs:
        if run.get("success") and "useful" not in run:
            r = json.loads((LOCAL / (run["job"] + ".json")).read_bytes())["result"]
            run["useful"] = usable(r)
            if not run["useful"]:
                run["result"] = "Sin resultados utilizables, no habilita el lote."
    j = jobs[-1]
    deadline = time.monotonic() + wait
    while True:
        data = report()
        if j["actual_usd"] is not None:
            break
        charges = [r for r in data if r["description"] == j["job"]]
        expected_gpu = (
            D("1.75")
            * D(str(RATE.get(j["hardware"], 0)))
            * D(str(j.get("worker_seconds", 0)))
        )
        if charges and sum(D(r["cost"]) for r in charges) >= expected_gpu * D(".97"):
            ids = set(r["object_id"] for r in charges)
            if len(ids) != 1 or (j.get("app_id") and j["app_id"] not in ids):
                raise ValueError("Unexpected application")
            j["app_id"] = ids.pop()
            budget.close(
                jobs,
                j["job"],
                sum(D(r["cost"]) for r in charges),
                j["app_id"] + " modal billing report -r h (UTC)",
            )
            break
        if time.monotonic() >= deadline:
            raise RuntimeError("Invoice pending. Reservation held. Repeat --settle.")
        time.sleep(35)
    budget.reconcile(jobs, data)
    save(jobs)
    print(
        "Reconciled",
        j["job"],
        j["actual_usd"],
        "USD, total",
        budget.total(jobs),
        flush=True,
    )


def image(stage):
    import modal

    if stage == "weights":
        im = modal.Image.debian_slim(python_version="3.12").pip_install(
            "huggingface_hub[hf_xet]==0.36.0"
        )
    elif stage in ("read", "judge", "pairs", "challenge"):
        im = (
            modal.Image.debian_slim(python_version="3.12")
            .apt_install("libgl1", "libglib2.0-0", "libgomp1", "build-essential")
            .uv_pip_install(
                "vllm==0.11.2",
                "huggingface-hub==0.36.0",
                "transformers==4.57.3",
                "numpy==2.2.6",
            )
            .env(
                {
                    "VLLM_NO_USAGE_STATS": "1",
                    "HF_HUB_OFFLINE": "1",
                    "TOKENIZERS_PARALLELISM": "false",
                    "OMP_NUM_THREADS": "3",
                    "VLLM_LOGGING_LEVEL": "WARNING",
                }
            )
        )
    elif stage in ("ssl", "fit"):
        im = modal.Image.from_registry(
            "pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime"
        ).add_local_python_source("pipeline.seafloor_v2")
    else:
        im = (
            modal.Image.debian_slim(python_version="3.12")
            .apt_install("libexpat1", "libgomp1", "libstdc++6", "libsqlite3-0")
            .pip_install(
                "numpy==2.2.6",
                "scipy==1.15.3",
                "rasterio==1.4.3",
                "requests",
                "pyproj",
                "shapely",
                "pandas",
                "pillow",
                "h5py",
            )
            .env(
                {
                    "OMP_NUM_THREADS": "1",
                    "OPENBLAS_NUM_THREADS": "1",
                    "GDAL_PAM_ENABLED": "NO",
                    "PROJ_NETWORK": "OFF",
                    "GDAL_CACHEMAX": "96",
                }
            )
        )
        if stage == "extra":
            im = im.apt_install("p7zip-full").add_local_python_source(
                "pipeline.survey_v2", "pipeline.extra_survey_v2"
            )
        if stage == "survey":
            im = im.pip_install("zipfile-deflate64>=0.2.0").add_local_python_source(
                "pipeline.survey_v2"
            )
    return im.add_local_python_source("pipeline.cloud")


def run(jobs, stage, suffix, seconds, options):
    import modal

    if not re.fullmatch("[a-z0-9-]{1,30}", suffix) or not 60 <= seconds <= 18000:
        raise ValueError("Invalid run limits")
    name = f"wreck-atlas-{stage}-{suffix}"
    gpu, cpu, ram = HARDWARE[stage]
    info = dict(stage=stage, name=name, seconds=seconds, options=options)
    # https://modal.com/docs/guide/region-selection — us-east is a narrow region.
    rate = D("1.75") * (
        D(str(RATE[gpu])) + D("0.0000131") * cpu + D("0.00000222") * ram
    )
    traffic = D("0.025") if gpu != "CPU" or "pilot" in suffix else D("0.60")
    cap = ((seconds + 90) * rate * D("1.06") + traffic).quantize(
        D("0.0001"), rounding="ROUND_UP"
    )
    if "pilot" not in suffix and not any(
        j.get("stage") == stage
        and j.get("success")
        and j.get("useful")
        and "pilot" in j["job"]
        and D(j["actual_usd"]) < 1
        for j in jobs
    ):
        raise ValueError("Missing successful pilot for stage")
    if shutil.disk_usage(".").free < 32 * 1024**3:
        raise RuntimeError("Disk headroom too low")
    app = modal.App(name, include_source=False)
    vol = modal.Volume.from_name(worker.VOLUME, create_if_missing=True)
    fn = app.function(
        image=image(stage),
        volumes={"/work": vol},
        region="us-east",
        gpu=None if gpu == "CPU" else gpu,
        cpu=(cpu, cpu),
        memory=(ram * 1024, ram * 1024),
        max_containers=1,
        min_containers=0,
        timeout=seconds,
        startup_timeout=60,
        retries=0,
        scaledown_window=2,
        include_source=False,
    )(worker.dispatch)
    delayed = late_charges(jobs)
    limit = budget.LIMIT if gpu == "CPU" else budget.STOP_GPU
    if budget.total(jobs) + cap + delayed > limit:
        raise ValueError("Insufficient headroom including delayed charges")
    budget.reserve(
        jobs,
        name,
        gpu,
        seconds + 90,
        (rate * seconds * D(".85")).quantize(D(".0001")),
        cap,
    )
    j = jobs[-1]
    j.update(
        late_charge_allowance_usd=str(delayed),
        stage=stage,
        region="us-east",
        cores=cpu,
        ram_gib=ram,
        success=False,
    )
    atomic(LOCAL / (name + ".config.json"), json.dumps(info, sort_keys=True).encode())
    save(jobs)
    print("Reserved", name, cap, flush=True)
    start = time.monotonic()
    try:
        with app.run():
            j["app_id"] = app.app_id
            save(jobs)
            print(app.app_id, flush=True)
            receipt = fn.remote(info)
            atomic(
                LOCAL / (name + ".json"),
                json.dumps(receipt, allow_nan=False, indent=2).encode(),
            )
            r = receipt["result"]
            j.update(
                success=True, useful=usable(r), worker_seconds=receipt["duration_s"]
            )
            print("Worker", receipt["duration_s"], "s", flush=True)
    finally:
        j["runtime_s"] = round(time.monotonic() - start)
        j["result"] = (
            "Finalizó la tarea y se conservó el recibo."
            if j["success"]
            else "Interrumpido, comprobar recibo y facturación."
        )
        if j.get("useful") is False:
            j["result"] = "Sin resultados utilizables, no habilita el lote."
        save(jobs)
    settle(jobs, 900)


def main():
    if os.environ.get("MODAL_PROFILE") != PROFILE:
        raise RuntimeError("Specify the authorized profile")
    p = argparse.ArgumentParser()
    p.add_argument("--settle", action="store_true")
    p.add_argument("stage", choices=HARDWARE, nargs="?")
    p.add_argument("suffix", nargs="?")
    p.add_argument("seconds", type=int, nargs="?")
    p.add_argument("options", nargs="?", type=json.loads, default={})
    args = p.parse_args()
    with Path(budget.__file__).open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        jobs = json.loads(LEDGER.read_bytes())["jobs"]
        if not args.settle and jobs[-1]["actual_usd"] is None:
            raise ValueError("Unsettled reservation")
        settle(jobs, 600 if args.settle else 0)
        if not args.settle:
            run(jobs, args.stage, args.suffix, args.seconds, args.options)


if __name__ == "__main__":
    main()
