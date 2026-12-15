"""Serialise a single reservation, then reconcile with Modal billing. Never launches compute."""

import fcntl
import json
from argparse import ArgumentParser
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from pipeline.acquire import atomic

BASE = Path(__file__).with_name("MODAL_BUDGET_LEDGER")
LIMIT = Decimal("35.00")
STOP_GPU = Decimal("32.50")


def total(jobs):
    return sum(
        (Decimal(j["actual_usd"]) for j in jobs if j["actual_usd"] is not None),
        Decimal("0.00"),
    )


def reserve(jobs, name, hardware, seconds, estimate, ceiling):
    spent = total(jobs)
    if not hardware or not name or any(j["job"] == name for j in jobs):
        raise ValueError("Unique job and hardware required")
    if any(j["actual_usd"] is None for j in jobs):
        raise ValueError("Reconcile outstanding reservation first")
    if seconds <= 0 or not 0 < estimate <= ceiling:
        raise ValueError("Invalid reservation")
    cap = LIMIT if hardware == "CPU" else STOP_GPU
    if spent + ceiling > cap or ((not jobs or "pilot" in name) and ceiling >= 1):
        raise ValueError("Budget or pilot cap exceeded")
    jobs.append(
        dict(
            job=name,
            hardware=hardware,
            max_seconds=seconds,
            estimated_usd=str(estimate),
            reserved_usd=str(ceiling),
            actual_usd=None,
            started=datetime.now(timezone.utc).isoformat(),
        )
    )


def close(jobs, name, actual, billing_ref):
    if (
        not jobs
        or jobs[-1]["job"] != name
        or jobs[-1]["actual_usd"] is not None
        or actual < 0
        or not billing_ref.strip()
    ):
        raise ValueError("Reconcile the pending job once with provider evidence")
    jobs[-1].update(
        actual_usd=str(actual),
        billing_ref=billing_ref,
        ended=datetime.now(timezone.utc).isoformat(),
        remaining_usd=str(LIMIT - total(jobs) - actual),
    )


def reconcile(jobs, readings):
    """Recalculate all running balances after delayed provider adjustments."""
    from collections import defaultdict

    charges = defaultdict(Decimal)
    for row in readings:
        if row["object_id"] in {j.get("app_id") for j in jobs if j.get("app_id")}:
            charges[row["object_id"]] += Decimal(row["cost"])
        elif row.get("description", "").startswith("wreck-atlas-"):
            raise ValueError("Unrecorded application")
    spent = Decimal("0")
    for j in jobs:
        if j["actual_usd"] is None:
            raise ValueError("Pending run")
        if j.get("app_id") and j.get("runtime_s", 0) > 0:
            if j["app_id"] not in charges:
                raise ValueError("Incomplete provider report")
            amount = charges[j["app_id"]]
            if amount != Decimal(j["actual_usd"]):
                j.setdefault("adjustments", []).append(
                    dict(
                        previous_usd=j["actual_usd"],
                        at=datetime.now(timezone.utc).isoformat(),
                    )
                )
                j["actual_usd"] = str(amount)
        spent += Decimal(j["actual_usd"])
        j["remaining_usd"] = str(LIMIT - spent)


def render(jobs):
    used = total(jobs)
    pending = sum(
        (Decimal(j["reserved_usd"]) for j in jobs if j["actual_usd"] is None),
        Decimal("0.00"),
    )
    d = dict(
        profile="alejandrotreny100",
        limit_usd=str(LIMIT),
        gpu_cutoff_usd=str(STOP_GPU),
        spent_usd=str(used),
        pending_usd=str(pending),
        available_usd=str(LIMIT - used - pending),
        jobs=jobs,
    )
    md = f"""# Control de gasto de Modal

Perfil `alejandrotreny100`. Límite total de 35 USD. Los trabajos GPU requieren que el gasto y la nueva reserva juntos no superen {STOP_GPU} USD.

Gasto conciliado de {used} USD, reservas de {pending} USD y saldo disponible de {LIMIT - used - pending} USD.

| Trabajo | Recurso | Límite s | Estimación USD | Reserva USD | Real USD | Saldo USD |
|---|---|---:|---:|---:|---:|---:|
"""
    for j in jobs:
        md += (
            "| "
            + " | ".join(
                str(j.get(k) if j.get(k) is not None else "pendiente")
                for k in [
                    "job",
                    "hardware",
                    "max_seconds",
                    "estimated_usd",
                    "reserved_usd",
                    "actual_usd",
                    "remaining_usd",
                ]
            )
            + " |\n"
        )
    for j in jobs:
        for adj in j.get("adjustments", []):
            md += f"\nEl importe anterior de {j['job']} era {adj['previous_usd']} USD. Se actualizó el {adj['at']} al consolidarse el informe del proveedor.\n"
        if "runtime_s" in j:
            md += f"\n{j['job']} consumió {j['runtime_s']} segundos de aplicación. {j['result']}\n"
    if not jobs:
        md += "\nSin trabajos de cómputo en Modal.\n"
    md += """
## Plan máximo por concepto

Fase 1B. Presupuesto orientativo acumulado de 10 USD para lenguaje, 5 USD para batimetría y 15 USD para aprendizaje y evaluación de visión, con margen para contingencias y cargos tardíos. Los pilotos de cada línea se incluyen en esos importes. La barrera de 32,50 USD deja al menos 2,50 USD de seguridad para gastos posteriores a los lanzamientos GPU. El gasto real anterior está incluido en el límite total.

El libro registra una reserva a la vez. El techo debe incluir tiempo de arranque, construcción de imágenes, CPU, memoria, almacenamiento, transferencias y reintentos. Si el coste no se puede acotar, se reduce el lote antes de reservarlo. Los trabajos de Fase 1B usan us-east y un límite explícito de tiempo y concurrencia. Antes del siguiente trabajo se exige conciliación con facturación atribuible del proveedor. Este control opera en el proyecto y no modifica la cuenta compartida.
"""
    atomic(BASE.with_suffix(".json"), (json.dumps(d, indent=2) + "\n").encode())
    atomic(BASE.with_suffix(".md"), md.encode())


if __name__ == "__main__":
    p = ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("sync")
    sub.add_parser("reconcile")
    a = sub.add_parser("reserve")
    for k, t in [
        ("name", str),
        ("hardware", str),
        ("seconds", int),
        ("estimate", Decimal),
        ("ceiling", Decimal),
    ]:
        a.add_argument(k, type=t)
    c = sub.add_parser("close")
    c.add_argument("name")
    c.add_argument("actual", type=Decimal)
    c.add_argument("billing_ref")
    args = vars(p.parse_args())
    action = args.pop("action")
    with Path(__file__).open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = BASE.with_suffix(".json")
        if not path.exists() and (action != "sync" or BASE.with_suffix(".md").exists()):
            raise ValueError("Missing ledger")
        jobs = json.loads(path.read_text())["jobs"] if path.exists() else []
        if action == "reconcile":
            import sys

            reconcile(jobs, json.load(sys.stdin))
        if action == "reserve":
            reserve(jobs, **args)
        if action == "close":
            close(jobs, **args)
        render(jobs)
