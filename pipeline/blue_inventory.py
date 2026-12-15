"""Validate BlueTopo contributor tables against the publisher's tile checksums on AWS."""

import json
import os
import sys
from pathlib import Path

ROOT = Path("data/interim/blue_inventory")
JOBS = {"pilot": (64, 90), "inventory": (14000, 840)}


def prepare():
    import geopandas as gpd

    frame = gpd.read_file("data/raw/mbes/scheme.gpkg")
    frame = frame[frame.RAT_Link.notna() & frame.Resolution.isin(["2m", "4m"])]
    if frame.tile.duplicated().any() or frame.RAT_SHA256_Checksum.isna().any():
        raise ValueError("Invalid tile scheme")
    items = sorted(
        (r.tile, r.Resolution, r.RAT_Link, r.RAT_SHA256_Checksum)
        for r in frame.itertuples()
    )
    ROOT.mkdir(exist_ok=True, parents=True)
    (ROOT / "manifest.json").write_text(json.dumps(items))
    print(len(items), "delivered 2/4 m tables")


def inspect(items):
    import hashlib
    import re
    import ssl
    import time
    import urllib.request
    import xml.etree.ElementTree as ET
    from concurrent.futures import ThreadPoolExecutor

    context = ssl.create_default_context()

    def process(entry):
        tile, res, url, digest = entry
        if not re.fullmatch(
            r"https://noaa-ocs-nationalbathymetry-pds\.s3\.amazonaws\.com/BlueTopo/[A-Z0-9]+/BlueTopo_[A-Z0-9]+_\d{8}\.tiff\.aux\.xml",
            url,
        ):
            return [tile, res, "unexpected_url", 0, 0, 0]
        for _ in range(2):
            try:
                with urllib.request.urlopen(url, timeout=10, context=context) as stream:
                    data = stream.read(2**23)
                if hashlib.sha256(data).hexdigest() != digest.lower():
                    return [tile, res, "hash_mismatch", 0, 0, 0]
                table = ET.fromstring(data)
                keys = [n.text for n in table.findall(".//FieldDefn/Name")]
                seen = covered = eligible = 0
                for row in table.findall(".//Row"):
                    f = dict(zip(keys, [c.text or "" for c in row], strict=True))
                    n = int(f["count"])
                    seen += n
                    if f["bathy_coverage"] == "1" and f["coverage"] == "1":
                        covered += n
                        sensor = f["source_survey_id"].upper()
                        if (
                            f["license_name"].lower() == "cc0-1.0"
                            and re.search("(_MB_|MULTIBEAM)", sensor)
                            and "INTERPOLAT" not in sensor
                        ):
                            eligible += n
                return [tile, res, "ok" if seen else "empty", seen, covered, eligible]
            except Exception as exc:
                error = type(exc).__name__
                time.sleep(0.4)
        return [tile, res, error, 0, 0, 0]

    with ThreadPoolExecutor(10) as pool:
        return list(pool.map(process, items))


def run(mode):
    import modal

    if os.environ.get("MODAL_PROFILE") != "alejandrotreny100":
        raise RuntimeError("Unexpected account")
    max_items, seconds = JOBS[mode]
    name = "wreck-atlas-blue-" + mode + "-useast"
    ledger = json.loads(Path("pipeline/MODAL_BUDGET_LEDGER.json").read_text())
    job = ledger["jobs"][-1]
    if not (
        job["job"] == name
        and job["actual_usd"] is None
        and job["hardware"] == "CPU"
        and job["max_seconds"] >= seconds + 60
        and float(job["reserved_usd"]) >= 0.25
        and float(ledger["available_usd"]) >= 0
    ):
        raise ValueError("No matching budget reservation")
    manifest = json.loads((ROOT / "manifest.json").read_bytes())
    if mode == "pilot":
        items = manifest[:: max(1, len(manifest) // max_items)][:max_items]
    else:
        pilot = json.loads((ROOT / "pilot.json").read_text())
        if len(pilot) != 64 or any(row[2] != "ok" for row in pilot):
            raise ValueError("Pilot failed")
        done = {row[0] for row in pilot}
        items = [entry for entry in manifest if entry[0] not in done]
    if not 0 < len(items) <= max_items:
        raise ValueError("Size outside plan")
    # Exclusive launch marker. A replay needs its own budget reservation.
    with (ROOT / (name + ".launch")).open("x") as f:
        f.write(job["started"])
    app = modal.App(name, include_source=False)
    remote = app.function(
        serialized=True,
        include_source=False,
        cpu=(1, 1),
        memory=(1024, 1024),
        retries=0,
        min_containers=0,
        max_containers=1,
        timeout=seconds,
        startup_timeout=60,
        scaledown_window=2,
        region="us-east",
    )(inspect)
    with app.run():
        print(app.app_id, flush=True)
        (ROOT / (mode + ".app")).write_text(app.app_id)
        out = remote.remote(items)
        (ROOT / (mode + ".json")).write_text(json.dumps(out))
    from collections import Counter

    print(Counter(r[2] for r in out), sum(r[-1] for r in out))


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "prepare":
        prepare()
    else:
        run(mode)
