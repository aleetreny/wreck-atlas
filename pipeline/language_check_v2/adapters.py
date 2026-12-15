"""Extractor adapters, strict masking stubs, and archived/v2 payload loaders.

Never executes Qwen3 4B or any local/remote model. Never imports
``pipeline.phase1b.fields`` unless explicitly requested (e.g. when running
without ``--baseline-only``).
"""

from __future__ import annotations

import copy
import hashlib
import importlib
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import numpy as np
import pandas as pd

from pipeline.extract import FIELDS, extract
from pipeline.llm import REV as LEGACY_REV
from pipeline.llm import VERSION as LEGACY_VERSION

V1_FIELDS: tuple[str, ...] = tuple(FIELDS)
V1_META_KEYS: frozenset[str] = frozenset({"evidence", "crosscheck"})
STRUCTURED_ATTRS: tuple[str, ...] = (
    "year_sunk",
    "ship_type",
    "cargo",
    "tonnage",
    "tonnage_type",
)
LEGACY_RAW_FIELDS: frozenset[str] = frozenset(
    {
        "cause_primary",
        "propulsion_type",
        "year_built",
        "origin_port",
        "destination_port",
    }
)
DEFAULT_READER_PATH = Path("data/interim/reader-d6dda9f1c2b1.jsonl")
DEFAULT_TEXT_INDEX_PATH = Path("data/interim/text_index.parquet")
DEFAULT_V2_MODULE = "pipeline.phase1b.fields"


def sha256_text(text: str) -> str:
    """Content hash matching ``pipeline.llm.key`` and ``load_proposals()``."""
    return hashlib.sha256(text.encode()).hexdigest()


def normalize_narrative(val: Any) -> str:
    """Return narrative string or empty string when missing."""
    if val is None or (not isinstance(val, str) and pd.isna(val)):
        return ""
    return str(val)


def _scalar(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (list, dict, tuple, set)):
        return val
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(val, np.generic):
        return val.item()
    return val


def is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return val.strip() == ""
    if isinstance(val, (list, tuple, dict, set)):
        return len(val) == 0
    try:
        return bool(pd.isna(val))
    except (TypeError, ValueError):
        return False


def is_ppw_flagged(val: Any) -> bool:
    """Treat non-empty, non-negative-sentinel proxy outputs as flagged.

    Supports both v1 labels (``oil_cargo_or_tanker``, ``powered_gross_400_plus``)
    and v2 labels (``oil_cargo``, ``tanker``, ``fuel_reported``).
    """
    if is_missing(val):
        return False
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, str) and val.strip().lower() in {"none", "null", "false", "no"}:
        return False
    return True


def make_stub(row: Any, masked: bool) -> SimpleNamespace:
    """Build the exact 6-attribute ``SimpleNamespace`` accepted by ``extract.extract``.

    Never attaches coordinates, identifiers, or external reference columns.
    When ``masked=True``, asserts all 5 non-narrative attributes are ``None``.
    """
    if isinstance(row, dict):
        get = row.get
    else:
        get = lambda k: getattr(row, k, None)  # noqa: E731

    narr = normalize_narrative(get("narrative"))
    if masked:
        stub = SimpleNamespace(
            narrative=narr,
            year_sunk=None,
            ship_type=None,
            cargo=None,
            tonnage=None,
            tonnage_type=None,
        )
        for attr in STRUCTURED_ATTRS:
            assert getattr(stub, attr) is None, f"Masking violation on {attr}"
        return stub

    return SimpleNamespace(
        narrative=narr,
        year_sunk=_scalar(get("year_sunk")),
        ship_type=_scalar(get("ship_type")),
        cargo=_scalar(get("cargo")),
        tonnage=_scalar(get("tonnage")),
        tonnage_type=_scalar(get("tonnage_type")),
    )


@dataclass(frozen=True)
class ArchivedReader:
    """Read-only archived Qwen3 4B responses from ``reader-<version>.jsonl``."""

    responses: dict[str, dict[str, Any]]
    rejected_hashes: frozenset[str]
    stats: dict[str, Any]
    text_index: dict[str, str]

    def lookup(self, narrative: str, rid: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """Return ``(fields_or_none, status)`` where status is valid|rejected|missing|empty."""
        if not narrative.strip():
            return None, "empty"
        digest = sha256_text(narrative)
        if rid and rid in self.text_index:
            digest = self.text_index[rid]
        if digest in self.responses:
            return self.responses[digest], "valid"
        if digest in self.rejected_hashes:
            return None, "rejected"
        return None, "missing"


def load_archived_reader(
    reader_path: Path = DEFAULT_READER_PATH,
    text_index_path: Path | None = DEFAULT_TEXT_INDEX_PATH,
) -> ArchivedReader:
    """Load archived Qwen3 4B JSONL without executing any model.

    Follows ``pipeline.extract.process`` truncation handling (stops if the final
    line lacks a trailing newline) and ``pipeline.reader_audit`` latest-record
    semantics (a successful retry replaces an earlier rejection).
    """
    if not reader_path.is_file():
        raise FileNotFoundError(f"Missing archived legacy reader log: {reader_path}")

    latest: dict[str, dict[str, Any]] = {}
    lines_read = 0
    truncated_tail = False
    unknown_version = 0
    with reader_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            if not line.endswith("\n"):
                truncated_tail = True
                break
            lines_read += 1
            obj = json.loads(line)
            if obj.get("revision") != LEGACY_REV or obj.get("prompt") != LEGACY_VERSION:
                unknown_version += 1
            digest = obj["hash"]
            latest[digest] = obj

    if unknown_version:
        raise ValueError(
            f"Archived reader {reader_path} has {unknown_version} rows with "
            f"unexpected revision/prompt (expected {LEGACY_REV}/{LEGACY_VERSION})"
        )

    responses: dict[str, dict[str, Any]] = {}
    rejected: set[str] = set()
    retried = 0
    for digest, obj in latest.items():
        if "retry" in obj:
            retried += 1
        fields = obj.get("fields")
        if isinstance(fields, dict):
            responses[digest] = fields
        else:
            rejected.add(digest)

    text_index: dict[str, str] = {}
    if text_index_path is not None and text_index_path.is_file():
        ti = pd.read_parquet(text_index_path, columns=["rid", "text_hash"])
        text_index = dict(zip(ti["rid"].astype(str), ti["text_hash"].astype(str)))

    stats = {
        "reader_path": str(reader_path),
        "revision": LEGACY_REV,
        "prompt_version": LEGACY_VERSION,
        "lines_read": lines_read,
        "truncated_tail_ignored": truncated_tail,
        "unique_hashes": len(latest),
        "valid_hashes": len(responses),
        "rejected_final_hashes": len(rejected),
        "retried_hashes": retried,
        "text_index_rows": len(text_index),
    }
    return ArchivedReader(
        responses=responses,
        rejected_hashes=frozenset(rejected),
        stats=stats,
        text_index=text_index,
    )


def load_v2_hooks(
    module_name: str = DEFAULT_V2_MODULE,
) -> tuple[Callable[[SimpleNamespace, dict[str, Any]], dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    """Lazily import ``extract_row`` and ``load_proposals`` from ``module_name``.

    Only called when ``--baseline-only`` is False.
    """
    mod = importlib.import_module(module_name)
    extract_row = getattr(mod, "extract_row", None)
    load_proposals = getattr(mod, "load_proposals", None)
    if not callable(extract_row) or not callable(load_proposals):
        raise AttributeError(
            f"Module {module_name!r} must expose callable extract_row(r, evidence) "
            "and load_proposals()"
        )
    proposals = load_proposals()
    if not isinstance(proposals, dict):
        raise TypeError(
            f"{module_name}.load_proposals() must return a dict, got {type(proposals).__name__}"
        )
    nonempty = 0
    for k, v in proposals.items():
        if not isinstance(k, str):
            raise TypeError(
                f"{module_name}.load_proposals() keys must be str SHA-256 hex digests, "
                f"got {type(k).__name__}"
            )
        if v is not None and not isinstance(v, dict):
            raise TypeError(
                f"{module_name}.load_proposals()[{k!r}] must be dict or None, "
                f"got {type(v).__name__}"
            )
        if v:
            nonempty += 1
    meta = {
        "module": module_name,
        "module_file": str(getattr(mod, "__file__", "")),
        "total_proposal_keys": len(proposals),
        "nonempty_proposal_keys": nonempty,
        "empty_proposal_keys": len(proposals) - nonempty,
    }
    return extract_row, proposals, meta


@dataclass(frozen=True)
class SystemAdapter:
    """Unified invocation interface for an extraction system."""

    name: str
    label: str
    is_diagnostic: bool
    schema_fields: frozenset[str]
    supports_structured: bool
    predict_row: Callable[[Any, bool], tuple[dict[str, Any], str]]


def build_systems(
    archived_reader: ArchivedReader,
    *,
    include_raw_4b: bool = True,
    v2_hooks: tuple[Callable, dict[str, dict[str, Any]]] | None = None,
) -> list[SystemAdapter]:
    """Construct system adapters in canonical comparison order."""
    all_v1 = frozenset(V1_FIELDS)

    def run_det(row: Any, masked: bool) -> tuple[dict[str, Any], str]:
        stub = make_stub(row, masked=masked)
        out = extract(stub, reader=None)
        if masked:
            assert out["crosscheck"] is None
        return out, "not_applicable"

    def run_legacy(row: Any, masked: bool) -> tuple[dict[str, Any], str]:
        stub = make_stub(row, masked=masked)
        rid = row.get("rid") if isinstance(row, dict) else getattr(row, "rid", None)
        reader_val, status = archived_reader.lookup(
            stub.narrative, str(rid) if rid is not None and not pd.isna(rid) else None
        )
        out = extract(stub, reader=reader_val)
        return out, status

    def run_legacy_raw(row: Any, masked: bool) -> tuple[dict[str, Any], str]:
        # Standalone 4B only ever read the narrative; still construct stub for mask check.
        stub = make_stub(row, masked=True if masked else False)
        rid = row.get("rid") if isinstance(row, dict) else getattr(row, "rid", None)
        reader_val, status = archived_reader.lookup(
            stub.narrative, str(rid) if rid is not None and not pd.isna(rid) else None
        )
        out = dict.fromkeys(V1_FIELDS)
        if reader_val:
            for k in LEGACY_RAW_FIELDS:
                if k in reader_val:
                    out[k] = reader_val[k]
        out["evidence"] = None
        out["crosscheck"] = None
        return out, status

    systems = [
        SystemAdapter(
            name="deterministic",
            label="Determinista (extract.extract, reader=None)",
            is_diagnostic=False,
            schema_fields=all_v1,
            supports_structured=True,
            predict_row=run_det,
        ),
        SystemAdapter(
            name="legacy_qwen4b",
            label="Legado Qwen3-4B archivado + extract.extract",
            is_diagnostic=False,
            schema_fields=all_v1,
            supports_structured=True,
            predict_row=run_legacy,
        ),
    ]
    if include_raw_4b:
        systems.append(
            SystemAdapter(
                name="legacy_qwen4b_raw",
                label="Legado Qwen3-4B archivado bruto (5 campos, diagnóstico)",
                is_diagnostic=True,
                schema_fields=LEGACY_RAW_FIELDS,
                supports_structured=False,
                predict_row=run_legacy_raw,
            )
        )

    if v2_hooks is not None:
        extract_row_fn, proposals = v2_hooks

        def run_v2(row: Any, masked: bool) -> tuple[dict[str, Any], str]:
            stub = make_stub(row, masked=masked)
            if not stub.narrative.strip():
                evidence: dict[str, Any] = {}
                status = "empty"
            else:
                digest = sha256_text(stub.narrative)
                if digest in proposals:
                    raw_ev = proposals[digest]
                    if raw_ev:
                        evidence = copy.deepcopy(raw_ev)
                        status = "valid_nonempty"
                    else:
                        evidence = {}
                        status = "valid_empty"
                else:
                    evidence = {}
                    status = "missing"
            out = extract_row_fn(stub, evidence)
            if not isinstance(out, dict):
                raise TypeError(
                    f"extract_row(r, evidence) must return dict, got {type(out).__name__}"
                )
            missing_keys = [k for k in V1_FIELDS if k not in out]
            if missing_keys:
                raise ValueError(
                    f"extract_row() output missing v1 FIELDS keys: {missing_keys}"
                )
            return out, status

        systems.append(
            SystemAdapter(
                name="v2",
                label="Fase 1B v2 (pipeline.phase1b.fields.extract_row)",
                is_diagnostic=False,
                schema_fields=all_v1,
                supports_structured=True,
                predict_row=run_v2,
            )
        )
    return systems


def predict_dataframe(
    df: pd.DataFrame,
    system: SystemAdapter,
    *,
    masked: bool,
    cohort_name: str,
) -> tuple[pd.DataFrame, dict[str, Any], list[str]]:
    """Run ``system`` over every row of ``df`` and return ``(preds_df, coverage, extra_keys)``."""
    n_rows = len(df)
    if n_rows == 0:
        empty_cov = {
            "system": system.name,
            "cohort": cohort_name,
            "mode": "masked" if masked else "unmasked",
            "n_rows": 0,
            "n_nonempty_narratives": 0,
            "n_unique_nonempty_hashes": 0,
            "n_in_store": 0,
            "n_nonempty_payload": 0,
            "n_empty_payload": 0,
            "n_rejected": 0,
            "n_missing": 0,
        }
        return pd.DataFrame(columns=list(V1_FIELDS)), empty_cov, []

    rows_out: list[dict[str, Any]] = []
    extra_keys_seen: set[str] = set()
    status_counts: dict[str, int] = {}
    unique_hashes: set[str] = set()
    n_nonempty_narr = 0

    for rec in df.itertuples(index=False):
        narr = normalize_narrative(getattr(rec, "narrative", None))
        if narr.strip():
            n_nonempty_narr += 1
            unique_hashes.add(sha256_text(narr))
        pred, status = system.predict_row(rec, masked)
        status_counts[status] = status_counts.get(status, 0) + 1
        row_clean = {k: pred.get(k) for k in V1_FIELDS}
        for k, v in pred.items():
            if k not in V1_FIELDS and k not in V1_META_KEYS:
                extra_keys_seen.add(k)
                row_clean[k] = v
        rows_out.append(row_clean)

    preds_df = pd.DataFrame(rows_out)
    n_valid = status_counts.get("valid", 0)
    n_valid_nonempty = status_counts.get("valid_nonempty", 0)
    n_valid_empty = status_counts.get("valid_empty", 0)
    coverage = {
        "system": system.name,
        "cohort": cohort_name,
        "mode": "masked" if masked else "unmasked",
        "n_rows": n_rows,
        "n_nonempty_narratives": n_nonempty_narr,
        "n_unique_nonempty_hashes": len(unique_hashes),
        "n_in_store": n_valid + n_valid_nonempty + n_valid_empty,
        "n_nonempty_payload": n_valid + n_valid_nonempty,
        "n_empty_payload": n_valid_empty,
        "n_rejected": status_counts.get("rejected", 0),
        "n_missing": status_counts.get("missing", 0),
    }
    return preds_df, coverage, sorted(extra_keys_seen)
