"""CLI entrypoint for isolated extra_na acquisition and verification.

Usage:
  PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.extra_na.run
  PYTHONPATH=$PWD/_local/deps:$PWD /Users/alejandrotreny/Proyectos/exploracion/.venv/bin/python -m pipeline.extra_na.run --verify-only
"""

from __future__ import annotations

import argparse

from pipeline.extra_na.acquire import run_acquire
from pipeline.extra_na.verify import run_verify


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acquire-only", action="store_true", help="Only download raw files & write MANIFEST/SHA256SUMS.")
    parser.add_argument("--verify-only", action="store_true", help="Offline verification of hashes, licenses, and >79-char counts.")
    parser.add_argument("--only", nargs="*", help="Optional subset of source keys to acquire.")
    args = parser.parse_args()

    if not args.verify_only:
        run_acquire(only=set(args.only) if args.only else None)
    if not args.acquire_only:
        run_verify()


if __name__ == "__main__":
    main()
