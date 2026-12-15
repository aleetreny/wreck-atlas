"""End-to-end runner: acquire verified regional catalogs + normalize + self-audit.

Run from repository root:
    PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.regional.run
"""

from __future__ import annotations

import sys

from pipeline.regional.acquire import run as acquire_run
from pipeline.regional.normalize import build_records


def main() -> None:
    if "--normalize-only" not in sys.argv:
        acquire_run()
    build_records()


if __name__ == "__main__":
    main()
