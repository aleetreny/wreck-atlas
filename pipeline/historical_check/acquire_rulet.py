"""Download and provenance-screen official NOAA RULET 2013 individual assessment PDFs.

Strict provenance & non-overwrite rules:
- Never overwrite existing raw files in data/raw/gold_search/ (reuses valid local copies).
- Only fetches official US Federal Government Public Domain PDFs indexed in
  data/raw/gold_search/noaa_rulet_wrecks_index.html from NOAA's official archive host
  (nmssanctuaries.blob.core.windows.net/sanctuaries-prod/media/archive/protect/ppw/pdfs/).
- Never visits wrecksite.eu, GMWD, uboat.net, or any restricted/third-party site.
- Scans full PDF text in memory BEFORE persisting: any official NOAA PDF citing
  uboat / uboat.net / uboatwaffe / wrecksite / gmwd / wikipedia / wikimedia is
  STRICTLY EXCLUDED (never written to disk, never parsed for evaluation fields);
  only its NOAA URL, byte size, SHA-256, and exclusion reason are logged in
  data/raw/gold_search/rulet_provenance_screening.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

RAW_DIR = Path("data/raw/gold_search")
RULET_INDEX_HTML = RAW_DIR / "noaa_rulet_wrecks_index.html"
RULET_MASTER_PDF = RAW_DIR / "noaa_rulet_2013_potentiallypollutingwrecks.pdf"
AUCKLAND_XLSX = RAW_DIR / "zenodo_3496241_Ships_Lost_and_Damaged-WWII.xlsx"
AUCKLAND_RECORD = RAW_DIR / "zenodo_3496241_record.json"
RULET_CLEAN_DIR = RAW_DIR / "rulet_pdfs"
SCREENING_RECEIPT = RAW_DIR / "rulet_provenance_screening.json"
CLEAN_SHA_FILE = RAW_DIR / "SHA256SUMS_RULET_CLEAN.txt"

NOAA_ARCHIVE_BASE = (
    "https://nmssanctuaries.blob.core.windows.net/"
    "sanctuaries-prod/media/archive/protect/ppw/pdfs/"
)
NOAA_PUBLIC_BASE = "https://sanctuaries.noaa.gov/protect/ppw/pdfs/"

EXISTING_EXPECTED_SHA256 = {
    "zenodo_3496241_Ships_Lost_and_Damaged-WWII.xlsx": (
        "50c798f61211dc7524ee097cfea366c5c8eec4ed68ad3f06abd0e4d8098923f6"
    ),
    "zenodo_3496241_record.json": (
        "f8daaa8a8db620884d0a28d729ba3eea49077a5cd5f82248e1bd6e55024d630f"
    ),
    "noaa_rulet_2013_potentiallypollutingwrecks.pdf": (
        "9130a5ca013cf257c7a6611236c88d6368401d9bd6a47b9d3509c6ddf3845188"
    ),
    "noaa_rulet_wrecks_index.html": (
        "ace2085bc71288ca8bed0f67e5eb8e230910c6919c31fb478d37ea295da84293"
    ),
}

PROHIBITED_RE = re.compile(
    r"uboat(?:\.net|waffe(?:\.net)?|net)?|wrecksite(?:\.eu)?|gmwd|wikipedia|wikimedia",
    re.I,
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_existing_raws() -> dict[str, str]:
    """Verify integrity of pre-existing raw files without modifying or overwriting them."""
    verified = {}
    for fname, expected in EXISTING_EXPECTED_SHA256.items():
        p = RAW_DIR / fname
        if not p.is_file():
            raise FileNotFoundError(f"Missing required pre-existing raw file: {p}")
        got = sha256_file(p)
        if got != expected:
            raise ValueError(
                f"SHA-256 mismatch for {p}: got {got}, expected {expected}"
            )
        verified[fname] = got
    return verified


def parse_index_pdfs() -> list[dict[str, str]]:
    """Extract unique official NOAA RULET PDF filenames from local noaa_rulet_wrecks_index.html."""
    html = RULET_INDEX_HTML.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href.lower().endswith(".pdf"):
            continue
        fn = href.split("/")[-1]
        if fn in seen:
            continue
        seen.add(fn)
        entries.append(
            {
                "index_label": a.get_text(" ", strip=True),
                "filename": fn,
                "source_url": NOAA_PUBLIC_BASE + fn,
                "archive_url": NOAA_ARCHIVE_BASE + fn,
            }
        )
    return entries


def pdftotext_bytes(data: bytes) -> str:
    proc = subprocess.run(
        ["pdftotext", "-layout", "-", "-"],
        input=data,
        capture_output=True,
        check=True,
    )
    return proc.stdout.decode("utf-8", errors="replace")


def scan_prohibited(text: str) -> list[str]:
    return sorted({m.lower() for m in PROHIBITED_RE.findall(text)})


def acquire_clean_rulet_pdfs(offline: bool = False) -> dict:
    """Download/reuse and provenance-screen all 89 official NOAA RULET PDFs.

    Clean PDFs (0 prohibited/copyleft secondary hits) are stored in
    data/raw/gold_search/rulet_pdfs/ with individual .meta.json files and
    SHA256SUMS_RULET_CLEAN.txt. Existing clean PDFs are reused without overwrite.
    """
    if not offline:
        from requests.adapters import HTTPAdapter
        from urllib3.util import Retry

        from pipeline.acquire import atomic

        sources = {
            AUCKLAND_RECORD: "https://zenodo.org/api/records/3496241",
            AUCKLAND_XLSX: "https://zenodo.org/api/records/3496241/files/Ships_Lost_and_Damaged-WWII.xlsx/content",
            RULET_INDEX_HTML: "https://sanctuaries.noaa.gov/protect/ppw/wrecks.html",
            RULET_MASTER_PDF: NOAA_ARCHIVE_BASE + "2013_potentiallypollutingwrecks.pdf",
        }
        with requests.Session() as session:
            session.mount(
                "https://",
                HTTPAdapter(
                    max_retries=Retry(
                        total=3,
                        backoff_factor=1,
                        status_forcelist=(429, 500, 502, 503, 504),
                    )
                ),
            )
            for file, url in sources.items():
                if file.exists():
                    continue
                response = session.get(url, timeout=90)
                response.raise_for_status()
                digest = sha256_bytes(response.content)
                if digest != EXISTING_EXPECTED_SHA256[file.name]:
                    raise ValueError("Source revision changed, recheck provenance")
                atomic(file, response.content)
                atomic(
                    file.with_suffix(file.suffix + ".meta.json"),
                    json.dumps(
                        dict(sha256=digest, final_url=url, bytes=len(response.content))
                    ).encode(),
                )
    verify_existing_raws()
    RULET_CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    entries = parse_index_pdfs()

    existing_screening: dict[str, dict] = {}
    if SCREENING_RECEIPT.is_file():
        prev = json.loads(SCREENING_RECEIPT.read_text(encoding="utf-8"))
        for rec in prev.get("records", []):
            existing_screening[rec["filename"]] = rec

    sess = requests.Session() if not offline else None
    records = []
    sha_lines = []

    for item in entries:
        fn = item["filename"]
        dest = RULET_CLEAN_DIR / fn
        meta_path = RULET_CLEAN_DIR / (fn + ".meta.json")

        # 1) Reuse already-saved clean PDF without overwriting
        if dest.is_file():
            raw = dest.read_bytes()
            digest = sha256_bytes(raw)
            txt = pdftotext_bytes(raw)
            hits = scan_prohibited(txt)
            if hits:
                raise ValueError(
                    f"Integrity violation: saved file {dest} contains prohibited hits {hits}"
                )
            prev_meta = (
                json.loads(meta_path.read_text(encoding="utf-8"))
                if meta_path.is_file()
                else {}
            )
            rec = {
                "index_label": item["index_label"],
                "filename": fn,
                "source_url": item["source_url"],
                "archive_url": item["archive_url"],
                "http_status": prev_meta.get("http_status", 200),
                "bytes": len(raw),
                "sha256": digest,
                "status": "retained_clean",
                "prohibited_hits": [],
                "local_path": str(dest),
                "license": "Public Domain (US Federal Government work, 17 U.S.C. 105)",
            }
            records.append(rec)
            sha_lines.append(f"{digest}  rulet_pdfs/{fn}")
            continue

        # 2) In offline mode, reuse prior screening receipt for excluded records
        if offline:
            if fn in existing_screening:
                records.append(existing_screening[fn])
                continue
            raise FileNotFoundError(
                f"Offline mode requested but {fn} is neither cached clean nor in {SCREENING_RECEIPT}"
            )

        # 3) If previously screened and excluded, do not re-download unnecessarily
        if (
            fn in existing_screening
            and existing_screening[fn].get("status") == "excluded_prohibited_citation"
        ):
            records.append(existing_screening[fn])
            continue

        # 4) Fetch official NOAA PDF into memory and screen BEFORE persisting
        assert sess is not None
        resp = sess.get(item["archive_url"], timeout=30)
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if resp.status_code != 200:
            records.append(
                {
                    "index_label": item["index_label"],
                    "filename": fn,
                    "source_url": item["source_url"],
                    "archive_url": item["archive_url"],
                    "http_status": resp.status_code,
                    "bytes": len(resp.content),
                    "sha256": sha256_bytes(resp.content),
                    "status": "http_error",
                    "prohibited_hits": [],
                    "local_path": None,
                }
            )
            continue

        raw = resp.content
        digest = sha256_bytes(raw)
        txt = pdftotext_bytes(raw)
        hits = scan_prohibited(txt)

        if hits:
            # NEVER persist PDFs that cite prohibited/copyleft secondary sources
            records.append(
                {
                    "index_label": item["index_label"],
                    "filename": fn,
                    "source_url": item["source_url"],
                    "archive_url": item["archive_url"],
                    "http_status": resp.status_code,
                    "retrieved_utc": now_utc,
                    "bytes": len(raw),
                    "sha256": digest,
                    "status": "excluded_prohibited_citation",
                    "prohibited_hits": hits,
                    "local_path": None,
                    "license": "Public Domain (US Federal Government work, 17 U.S.C. 105)",
                }
            )
        else:
            # Persist clean official NOAA PDF and metadata receipt
            tmp = dest.with_suffix(".pdf.tmp")
            tmp.write_bytes(raw)
            tmp.replace(dest)
            meta = {
                "filename": fn,
                "index_label": item["index_label"],
                "source_url": item["source_url"],
                "final_url": resp.url,
                "http_status": resp.status_code,
                "retrieved_utc": now_utc,
                "bytes": len(raw),
                "sha256": digest,
                "content_type": resp.headers.get("content-type"),
                "last_modified": resp.headers.get("last-modified"),
                "license": "Public Domain (US Federal Government work, 17 U.S.C. 105)",
                "license_url": "https://sanctuaries.noaa.gov/protect/ppw/",
                "prohibited_hits": [],
                "provenance_verified": "0 mentions of uboat/wrecksite/gmwd/wikipedia/wikimedia",
            }
            meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
            rec = {
                "index_label": item["index_label"],
                "filename": fn,
                "source_url": item["source_url"],
                "archive_url": item["archive_url"],
                "http_status": resp.status_code,
                "bytes": len(raw),
                "sha256": digest,
                "status": "retained_clean",
                "prohibited_hits": [],
                "local_path": str(dest),
                "license": "Public Domain (US Federal Government work, 17 U.S.C. 105)",
            }
            records.append(rec)
            sha_lines.append(f"{digest}  rulet_pdfs/{fn}")

    records.sort(key=lambda r: r["filename"])
    sha_lines.sort(key=lambda s: s.split("  ", 1)[1])

    summary = {
        "index_file": str(RULET_INDEX_HTML),
        "index_sha256": EXISTING_EXPECTED_SHA256["noaa_rulet_wrecks_index.html"],
        "total_indexed_pdfs": len(records),
        "retained_clean": sum(r["status"] == "retained_clean" for r in records),
        "excluded_prohibited_citation": sum(
            r["status"] == "excluded_prohibited_citation" for r in records
        ),
        "http_error": sum(r["status"] == "http_error" for r in records),
        "records": records,
    }
    SCREENING_RECEIPT.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    CLEAN_SHA_FILE.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Verify local cached clean PDFs and screening receipt without network access.",
    )
    args = parser.parse_args()
    res = acquire_clean_rulet_pdfs(offline=args.offline)
    print(
        json.dumps(
            {k: v for k, v in res.items() if k != "records"},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
