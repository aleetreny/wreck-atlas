"""Refresh only the measured part of the delivery contract. Run after verification."""

import argparse
import json
from collections import Counter
from pathlib import Path

from pipeline.acquire import atomic, sha
from pipeline.bundle import MANIFEST, inventory
from pipeline.chart_assets import INDEXES
from pipeline.product import OUT
from pipeline.schema import FIXED

DOC = Path("docs/FRONTEND_DATA_CONTRACT.md")
MARKER = "<!-- GENERATED -->"


def count(n):
    return f"{n:,}".replace(",", ".")


def render():
    actual = inventory()
    if actual != json.loads(MANIFEST.read_bytes()):
        raise ValueError("Stale manifest")
    files = actual["files"]
    missing = {f"{k}/{name}" for k, values in FIXED.items() for name in values} - set(
        files
    )
    if missing:
        raise ValueError(f"Missing artifacts {sorted(missing)}")
    sizes = Counter()
    total = 0
    for name, v in files.items():
        total += v["bytes"]
        if Path(name).parent.name in INDEXES and Path(name).name != "index.json":
            sizes[(Path(name).parent.name, Path(name).suffix)] += v["bytes"]
    counts = {
        batch: len(json.loads((OUT / batch / "index.json").read_bytes()))
        for batch in INDEXES
    }
    lines = [
        "## Medidas de la entrega local",
        "",
        f"El manifiesto contiene {count(len(files))} archivos y {count(total)} bytes de contenido. El índice raíz ocupa {count(MANIFEST.stat().st_size)} bytes adicionales. Su SHA-256 es `{sha(MANIFEST)}`.",
        "",
        "Los activos de galería se agrupan por formato. El manifiesto especifica cada ruta y huella individual.",
        "",
        "| Ruta | Bytes | Filas o activos |",
        "|---|---:|---:|",
    ]
    for name, info in sorted(files.items()):
        if Path(name).parent.name in INDEXES and Path(name).name != "index.json":
            continue
        records = (
            count(info["rows"])
            if "rows" in info
            else count(sum(counts.values()))
            if name == "core/gallery.json"
            else count(counts[Path(name).parent.name])
            if Path(name).parent.name in INDEXES and Path(name).name == "index.json"
            else "—"
        )
        lines.append(f"| `{name}` | {count(info['bytes'])} | {records} |")
    for (directory, k), v in sorted(sizes.items()):
        lines.append(
            f"| `{directory}/*{k}` | {count(v)} | {count(counts[directory])} |"
        )
    lines.extend(
        [
            "",
            "## Esquemas físicos del corte",
            "",
            "Rangos numéricos observados, redondeados a seis cifras significativas. El manifiesto conserva los extremos de los grupos de filas a la precisión recibida y el número de valores nulos. Los nombres de las columnas coinciden con las claves de los arrays JSON equivalentes.",
            "",
        ]
    )
    for name, info in sorted(files.items()):
        if "fields" not in info:
            continue
        lines.extend([f"### `{name}`", ""])
        if name.endswith("globalwrecks.geo.parquet"):
            if {k: v for k, v in info["fields"].items() if k != "geometry"} != files[
                "core/globalwrecks.parquet"
            ]["fields"]:
                raise ValueError("GeoParquet schema drift")
            lines.extend(
                [
                    "Mismos campos que `core/globalwrecks.parquet`, con `geometry binary` adicional.",
                    "",
                ]
            )
            continue
        fields = []
        for k, t in info["fields"].items():
            stats = info["statistics"].get(k, {})
            if stats.get("nulls") == info["rows"]:
                detail = " (sin valores)"
            elif "min" in stats:
                detail = f" [{stats['min']:.6g}, {stats['max']:.6g}]"
            else:
                detail = ""
            fields.append(f"`{k} {t}`{detail}")
        lines.extend([", ".join(fields) + ".", ""])
    prefix = DOC.read_text().split(MARKER)[0].rstrip()
    if DOC.read_text().count(MARKER) != 1:
        raise ValueError("Missing or duplicate contract marker")
    return prefix + "\n\n" + MARKER + "\n\n" + "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = render().encode()
    if args.check:
        if payload != DOC.read_bytes():
            raise ValueError("Regenerate contract")
    else:
        atomic(DOC, payload)
