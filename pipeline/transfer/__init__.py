"""Closed external evaluation. Legacy MBES modules use script-local imports."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mbes"))
