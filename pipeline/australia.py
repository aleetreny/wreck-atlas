"""Public DCCEEW record pages. Retain selected historical fields only, no contact data or media."""

import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

from pipeline.acquire import AGENT, RAW, atomic, fetch, sha

ROOT = "https://auchd.dcceew.gov.au/public/wreck/"
FILES = RAW / "au_history"
NAMES = [
    "Shipwreck Id number",
    "Vessel name",
    "Type of vessel",
    "Gross tonnage (imperial tons)",
    "Year wrecked",
    "General History",
    "Date wrecked",
    "Date accuracy",
    "How vessel was wrecked",
    "Type of wreck",
    "Port of origin",
    "Destination",
    "Number of deaths",
    "Cargo",
    "Vessel length (feet)",
    "Year built",
    "Builder name",
    "Construction locality",
    "Engine types",
    "Individual horsepower",
    "Country of registry",
    "Owner",
    "Owner name",
]
LOCK = threading.Lock()
LOCAL = threading.local()
NEXT_TIME = 0.0


def parse(data, identifier):
    s = BeautifulSoup(data, "html.parser")
    if not s.select_one("a[href*='creativecommons.org/licenses/by/3.0/au/']"):
        raise ValueError("unexpected license")
    fields = {}
    for k in s.find_all("label"):
        name = k.get_text(strip=True).rstrip(":")
        if name not in NAMES:
            continue
        t = k.parent.find_next_sibling("div")
        if t:
            fields[name] = " ".join(t.stripped_strings)
    if fields.get("Shipwreck Id number") != identifier:
        raise ValueError("wrong shipwreck ID")
    return fields


def fetch_one(i):
    global NEXT_TIME
    ident = str(int(i))
    url = ROOT + "wreck?key=" + ident
    dest = FILES / (ident + ".json")
    receipt = dest.with_suffix(".json.meta")
    if dest.exists() and receipt.exists():
        meta = json.loads(receipt.read_bytes())
        if sha(dest) != meta["sha256"] or meta["url"] != url:
            raise ValueError("Cache mismatch")
        return True
    if not hasattr(LOCAL, "session"):
        LOCAL.session = requests.Session()
        LOCAL.session.headers.update({"User-Agent": AGENT})
    for attempt in range(4):
        with LOCK:
            time.sleep(max(0, NEXT_TIME - time.monotonic()))
            NEXT_TIME = time.monotonic() + 1.35
        try:
            r = LOCAL.session.get(url, timeout=(12, 30), allow_redirects=False)
            if r.status_code == 429:
                value = r.headers.get("Retry-After", "120")
                with LOCK:
                    NEXT_TIME = max(
                        NEXT_TIME,
                        time.monotonic() + (int(value) if value.isdigit() else 120),
                    )
                continue
            if r.status_code in {401, 403} or r.is_redirect:
                print("blocked", i, r.status_code, flush=True)
                with LOCK:
                    NEXT_TIME = max(NEXT_TIME, time.monotonic() + 100)
                return False
            if r.status_code == 404:
                return False
            r.raise_for_status()
            record = parse(r.content, ident)
            data = json.dumps(record, ensure_ascii=False, sort_keys=True).encode()
            atomic(dest, data)
            atomic(
                receipt,
                json.dumps(
                    dict(
                        url=url,
                        sha256=sha(dest),
                        bytes=len(data),
                        response_sha256=hashlib.sha256(r.content).hexdigest(),
                        attempts=attempt + 1,
                        fetched=datetime.now(timezone.utc).isoformat(),
                    ),
                    indent=2,
                ).encode(),
            )
            return True
        except requests.RequestException:
            time.sleep(3**attempt)
    return False


def run():
    index = fetch(
        "australia.json", ROOT + "mapSearch/results", {"mchType": "SHIPWRECK"}
    )
    ids = sorted(set(int(r["shipwreckId"]) for r in index))
    if len(ids) != len(index) or len(ids) < 7000:
        raise ValueError("Unexpected index")
    misses = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for start in range(0, len(ids), 24):
            group = ids[start : start + 24]
            misses.extend(
                i for i, ok in zip(group, pool.map(fetch_one, group)) if not ok
            )
            print(start + len(group), len(ids), len(misses), flush=True)
            if len(misses) > 8:
                raise RuntimeError("Too many unavailable records")
    if misses:
        raise RuntimeError(f"{len(misses)} missing pages, rerun to resume")


if __name__ == "__main__":
    run()


def records():
    from pipeline.normalize import NONSHIP, clean, num, row, year

    index = json.loads((RAW / "australia.json").read_bytes())
    for entry in index:
        ident = str(entry["shipwreckId"])
        f = FILES / (ident + ".json")
        detail = (
            json.loads(f.read_bytes())
            if f.is_file() and f.with_suffix(".json.meta").is_file()
            else {}
        )
        if detail and (
            detail.get("Shipwreck Id number") != ident
            or sha(f) != json.loads(f.with_suffix(".json.meta").read_bytes())["sha256"]
        ):
            raise ValueError("Unverified AUCHD history")
        status = entry.get("manageStatusCode")
        located = status in {"INSPCTED", "LOCATED", "SURVEYED", "EXCVATED"}
        length = num(detail.get("Vessel length (feet)"))
        vessel = clean(entry.get("vesselType"))
        cause = clean(detail.get("How vessel was wrecked"))
        yield row(
            "AUCHD",
            "shipwreck:" + ident,
            entry["latitude"],
            entry["longitude"],
            name=entry.get("vesselName"),
            status=status,
            position_quality="official_status" if located else "location_unconfirmed",
            license="CC-BY-3.0-AU",
            license_url="https://creativecommons.org/licenses/by/3.0/au/",
            source_url=ROOT + "wreck?key=" + ident,
            provider="au_auchd",
            ship_type=vessel,
            regional_kind="heritage" if located else "report",
            year_sunk=year(entry.get("yearWrecked")),
            loss_date=detail.get("Date wrecked"),
            length_m=length * 0.3048 if length else None,
            tonnage=detail.get("Gross tonnage (imperial tons)"),
            tonnage_type="gross (imperial)"
            if detail.get("Gross tonnage (imperial tons)")
            else None,
            cargo=detail.get("Cargo"),
            flag=detail.get("Country of registry"),
            narrative=detail.get("General History"),
            structured_built=year(detail.get("Year built")),
            origin_hint=detail.get("Port of origin"),
            destination_hint=detail.get("Destination"),
            cause_hint=cause,
            official_deaths=num(detail.get("Number of deaths")),
            official_yard=clean(detail.get("Builder name")),
            official_city=clean(detail.get("Construction locality")),
            official_hp=num(detail.get("Individual horsepower")),
            engine_hint=clean(detail.get("Engine types")),
            detail_received=bool(detail),
            exclusion="non_vessel" if NONSHIP.match(vessel or "") else None,
        )
