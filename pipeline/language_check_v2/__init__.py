"""Independent Phase 1B Block B evaluation against Auckland (Zenodo 3496241) and NOAA RULET 2013.

Reuses the exact blind linkage keys, provenance screening, leakage exclusions,
and strict masking of ``pipeline.historical_check.{auckland_eval,rulet_eval}``.
Compares deterministic ``extract.extract(r, None)``, archived legacy Qwen3 4B
(``data/interim/reader-d6dda9f1c2b1.jsonl`` + ``extract.extract``, without running
the 4B model, plus standalone 5-field raw 4B diagnostic), and Phase 1B v2
(``pipeline.phase1b.fields.extract_row`` + ``load_proposals``).

All exported artifacts are strictly aggregated and coordinate-free.
"""

from pipeline.language_check_v2.adapters import (
    DEFAULT_READER_PATH,
    DEFAULT_V2_MODULE,
    LEGACY_RAW_FIELDS,
    STRUCTURED_ATTRS,
    V1_FIELDS,
)

__all__ = [
    "DEFAULT_READER_PATH",
    "DEFAULT_V2_MODULE",
    "LEGACY_RAW_FIELDS",
    "STRUCTURED_ATTRS",
    "V1_FIELDS",
]
