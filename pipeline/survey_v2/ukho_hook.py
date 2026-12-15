"""Optional 1-command offline hook for manually deposited UKHO CHP surveys.

Never makes network requests or touches authenticated UKHO endpoints.
Reads `data/interim/mbes/uk_footprints.json` strictly read-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

RAW_DIR = Path("data/raw/ukho_chp")
FOOTPRINTS = Path("data/interim/mbes/uk_footprints.json")
OUT_DIR = Path("data/interim/survey_v2")
STATUS_PATH = OUT_DIR / "ukho_chp_status.json"
JOBS_PATH = OUT_DIR / "ukho_chp_jobs.jsonl"
RASTER_DIR = OUT_DIR / "ukho_chp_rasters"

SUPPORTED_EXTS = {".tif", ".tiff", ".bag", ".asc", ".zip", ".h5"}
UNSUPPORTED_WARN_EXTS = {".csar", ".xyz", ".txt", ".csv", ".s57", ".000"}
IGNORE_NAMES = {"readme.md", "ingest.sh", ".gitkeep", ".ds_store"}
HI_RE = re.compile(r"(?:^|[^A-Za-z0-9])(HI\d{3,6})(?:[^A-Za-z0-9]|$)", re.IGNORECASE)
SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")

UKHO_CREDIT = (
    "Contains public sector information, licensed under the Open Government "
    "Licence v3.0, from the UK Hydrographic Office."
)
OGL_URL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"


def _safe_id(text: str) -> str:
    cleaned = SAFE_RE.sub("_", text).strip("_.-")
    return cleaned[:96] or "ukho"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _infer_uk_basin(title: str | None) -> str:
    t = (title or "").lower()
    if any(k in t for k in ("dover", "english channel", "solent", "poole", "wight", "cornwall", "devon", "plymouth", "dorset", "sussex", "kent", "scilly", "falmouth", "torbay", "start bay", "lyme")):
        return "uk_channel"
    if any(k in t for k in ("irish sea", "cardigan", "wales", "bristol", "severn", "liverpool", "mersey", "anglesey", "cumbria", "morecambe", "solway", "pembroke", "swansea", "celtic")):
        return "uk_irish_celtic"
    if any(k in t for k in ("scotland", "hebrides", "orkney", "shetland", "forth", "clyde", "moray", "aberdeen", "minch", "pentland", "firth")):
        return "uk_scotland"
    if any(k in t for k in ("north sea", "thames", "humber", "yarmouth", "suffolk", "norfolk", "essex", "wash", "lincoln", "yorkshire", "tyne", "tees", "dogger", "haisborough", "goodwin")):
        return "uk_north_sea"
    return "uk_other"


def _load_footprints(path: Path) -> tuple[list[dict], dict[str, list[dict]], dict[str, dict]]:
    if not path.is_file():
        return [], {}, {}
    rows = json.loads(path.read_bytes())
    by_hi: dict[str, list[dict]] = defaultdict(list)
    by_id: dict[str, dict] = {}
    for row in rows:
        by_id[str(row.get("id", "")).lower()] = row
        m = HI_RE.search(str(row.get("title", "")))
        if m:
            by_hi[m.group(1).upper()].append(row)
    return rows, by_hi, by_id


def _discover_files(raw_dir: Path) -> tuple[list[Path], list[dict]]:
    supported: list[Path] = []
    warnings: list[dict] = []
    if not raw_dir.is_dir():
        return supported, warnings
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(raw_dir)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if p.name.lower() in IGNORE_NAMES or p.suffix.lower() in {".json", ".md", ".sh", ".xml", ".txt", ".part"}:
            if p.suffix.lower() == ".txt" and "xyz" in p.name.lower():
                warnings.append({"path": rel.as_posix(), "reason": "unsupported_xyz_text"})
            continue
        ext = p.suffix.lower()
        if ext in SUPPORTED_EXTS:
            supported.append(p)
        elif ext in UNSUPPORTED_WARN_EXTS:
            warnings.append({"path": rel.as_posix(), "reason": f"unsupported_format_{ext.lstrip('.')}_export_to_geotiff_or_bag"})
    return supported, warnings


def scan(
    raw_dir: Path = RAW_DIR,
    footprints_path: Path = FOOTPRINTS,
    out_dir: Path = OUT_DIR,
    compute_hash: bool = False,
    normalize: bool = False,
    top_n: int = 10,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, by_hi, by_id = _load_footprints(footprints_path)
    files, warnings = _discover_files(raw_dir)

    jobs: list[dict] = []
    seen_ids: set[str] = set()
    for p in files:
        rel = p.relative_to(raw_dir).as_posix()
        abs_p = p.resolve()
        st = abs_p.stat()
        m_hi = HI_RE.search(rel)
        hi_num = m_hi.group(1).upper() if m_hi else None
        matched = None
        if hi_num and hi_num in by_hi:
            # Choose highest public record count among matching blocks.
            matched = max(by_hi[hi_num], key=lambda r: (r.get("public_ukho_records", 0), r.get("listed_bytes", 0)))
        else:
            for uid, row in by_id.items():
                if uid and uid in rel.lower():
                    matched = row
                    break
        digest = _sha256(abs_p) if (compute_hash or normalize) else None
        short_hash = (digest or hashlib.sha256(rel.encode()).hexdigest())[:8]
        base_id = f"ukho_chp_{_safe_id(hi_num or p.stem)}_{short_hash}"
        job_id = base_id
        idx = 2
        while job_id in seen_ids:
            job_id = f"{base_id}_{idx}"
            idx += 1
        seen_ids.add(job_id)

        title = matched.get("title") if matched else p.stem
        steps = matched.get("steps") if matched else []
        jobs.append({
            "product": "UKHO_CHP",
            "id": job_id,
            "basin": _infer_uk_basin(title),
            "url": abs_p.as_uri(),
            "local_path": str(abs_p),
            "rel_path": rel,
            "format": p.suffix.lower().lstrip("."),
            "n_points": int(matched.get("public_ukho_records", 0)) if matched else 0,
            "n_public_points": int(matched.get("public_ukho_records", 0)) if matched else 0,
            "res_m": float(min(steps)) if steps else None,
            "bytes": int(st.st_size),
            "mtime_utc": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
            "sha256": digest,
            "hi_number": hi_num,
            "ukho_id": matched.get("id") if matched else None,
            "matched_title": matched.get("title") if matched else None,
            "license": "OGL-3.0",
            "license_status": "verified_open",
            "core_strict_open": True,
            "license_url": OGL_URL,
            "credit": UKHO_CREDIT,
            "source_kind": "multibeam",
            "vertical_sign": "auto",
            "already_processed": False,
        })

    jobs_path = out_dir / "ukho_chp_jobs.jsonl"
    tmp_jobs = jobs_path.with_suffix(".jsonl.tmp")
    with tmp_jobs.open("w", encoding="utf-8") as fh:
        for j in jobs:
            fh.write(json.dumps(j, ensure_ascii=False, allow_nan=False) + "\n")
    tmp_jobs.replace(jobs_path)

    normalized: list[dict] = []
    if normalize and jobs:
        from pipeline.survey_v2.cloud import iter_rasters

        raster_dir = out_dir / "ukho_chp_rasters"
        raster_dir.mkdir(parents=True, exist_ok=True)
        scratch = out_dir / "_ukho_scratch"
        for j in jobs:
            job_scratch = scratch / j["id"]
            if job_scratch.exists():
                shutil.rmtree(job_scratch)
            job_scratch.mkdir(parents=True, exist_ok=True)
            produced = []
            try:
                for out_tif in iter_rasters(j, str(job_scratch), receipt_dir=str(raster_dir)):
                    src_p = Path(out_tif)
                    dst_p = raster_dir / f"{j['id']}__{src_p.name}"
                    shutil.copy2(src_p, dst_p)
                    produced.append(str(dst_p))
            finally:
                shutil.rmtree(job_scratch, ignore_errors=True)
            normalized.append({"id": j["id"], "rasters": produced})
        if scratch.exists() and not any(scratch.iterdir()):
            scratch.rmdir()

    status = {
        "generated_utc": datetime.now(tz=timezone.utc).isoformat(),
        "raw_dir": str(raw_dir),
        "footprints_path": str(footprints_path),
        "footprints_count": len(rows),
        "files_found": len(files),
        "jobs_written": len(jobs),
        "matched_footprints": sum(1 for j in jobs if j["ukho_id"] is not None),
        "total_bytes": sum(j["bytes"] for j in jobs),
        "warnings": warnings,
        "jobs_path": str(jobs_path),
        "normalized": normalized,
        "network_calls": 0,
        "note": (
            "No UKHO CHP files deposited yet; non-blocking per GOAL_SPEC_V2 §1.3."
            if not jobs
            else f"Indexed {len(jobs)} local UKHO CHP file(s)."
        ),
        "top_priority_footprints": [
            {
                "id": r.get("id"),
                "title": r.get("title"),
                "public_ukho_records": r.get("public_ukho_records"),
                "steps": r.get("steps"),
                "listed_bytes": r.get("listed_bytes"),
            }
            for r in rows[:top_n]
        ],
    }
    status_path = out_dir / "ukho_chp_status.json"
    tmp_st = status_path.with_suffix(".json.tmp")
    tmp_st.write_text(json.dumps(status, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    tmp_st.replace(status_path)
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--footprints", type=Path, default=FOOTPRINTS)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--hash", action="store_true", help="Compute SHA-256 of deposited files")
    parser.add_argument("--normalize", action="store_true", help="Normalize deposited rasters via cloud.iter_rasters")
    parser.add_argument("--top", type=int, default=10, help="Include top N priority UKHO footprints in summary")
    args = parser.parse_args(argv)
    status = scan(
        raw_dir=args.raw_dir,
        footprints_path=args.footprints,
        out_dir=args.out_dir,
        compute_hash=args.hash,
        normalize=args.normalize,
        top_n=args.top,
    )
    print(json.dumps({k: v for k, v in status.items() if k != "top_priority_footprints"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
