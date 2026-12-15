"""NLP of survey histories. No survey locations, source quotations or new fixes are exported."""

import csv
import hashlib
import io
import json
import re
import zipfile

import pandas as pd

from pipeline.acquire import atomic
from pipeline.normalize import RAW, WORK, clean, num, year
from pipeline.product import CORE, save

TERMS = {
    "multibeam": r"\b(?:MBES|MULTI[ -]?BEAM|M/B ECHO SOUNDER|SWATH BATHYMETRY)\b",
    "side_scan": r"\b(?:SSS|SIDE[ -]?SCAN|SIDE SCANNING)\b",
    "wire_sweep": r"\b(?:WIRE[- ]?(?:SWEPT|SWEEP|DRAG)|SWEPT CLEAR)\b",
    "diver": r"\b(?:DIVERS?|DIVED|DIVING INSPECTION)\b",
    "magnetic": r"\bMAGNET(?:OMETER|IC ANOMALY)\b",
    "not_found": r"\b(?:NOT (?:FOUND|LOCATED|DETECTED|SEEN|TRACED|CONFIRMED)|NO (?:TRACE|SIGN|EVIDENCE) OF)\b",
    "dispersal": r"\b(?:REMOVED|DISPERSED|BROKEN UP|LIFTED|SALVAGED)\b",
    "burial": r"\b(?:BURIED|SANDED (?:UP|OVER)|SILTED (?:UP|OVER)|COVERED (?:IN|BY) SAND)\b",
    "debris": r"\b(?:WRECKAGE|DEBRIS|SCATTERED|FRAGMENTS)\b",
    "intact": r"\b(?:INTACT|IN ONE PIECE)\b",
}
PATTERNS = {k: re.compile(v, re.I) for k, v in TERMS.items()}


def mentions(text):
    if not text:
        return dict.fromkeys(PATTERNS)
    return {k: bool(p.search(text)) for k, p in PATTERNS.items()}


def fields(rid, r):
    survey = clean(r.get("surveying_details", r.get("surveying_")))
    comment = clean(r.get("general_comments", r.get("general_co")))
    text = " ".join(t for t in [survey, comment] if t)
    if re.search(
        r"wrecksite|gmwd|uboat[.]net|wikipedia[.]org|wikimedia[.]org", text, re.I
    ):
        text = ""

    def positive(k, limit):
        v = num(r.get(k))
        return v if v and 0 < v <= limit else None

    return dict(
        rid=rid,
        chars=len(text),
        survey_sha256=hashlib.sha256(text.encode()).hexdigest() if text else None,
        original_sensor=clean(r.get("original_sensor", r.get("original_s"))),
        last_sensor=clean(r.get("last_sensor", r.get("last_senso"))),
        original_year=year(r.get("original_detection_year", r.get("original_d"))),
        last_year=year(r.get("last_detection_year", r.get("last_detec"))),
        least_depth_quality=clean(r.get("depth_quality", r.get("depth_qual"))),
        vertical_datum=clean(r.get("vertical_datum", r.get("vertical_d"))),
        water_depth_m=positive("water_depth", 11000),
        sonar_length_m=positive("sonar_length", 500),
        sonar_width_m=positive("sonar_width", 120),
        shadow_height_m=positive("shadow_height", 100),
        **mentions(text),
    )


def run():
    obs = pd.read_parquet(WORK / "observations.parquet")
    rows = obs[obs.source.eq("UKHO")]
    all_records = []
    with zipfile.ZipFile(RAW / "ukho.zip") as z, z.open("Wrecks.txt") as f:
        records = csv.DictReader(
            io.TextIOWrapper(f, encoding="utf8", newline=""), delimiter="\t"
        )
        for u, r in zip(rows.itertuples(), records, strict=True):
            if r["wreck_id"] != u.original_id:
                raise ValueError("UKHO record drift")
            all_records.append(fields(u.rid, r))
    for feat in json.loads((RAW / "wwshipwrecks.json").read_bytes())["features"]:
        all_records.append(fields("EMOD_WW:" + feat["id"], feat["properties"]))
    a = pd.DataFrame(all_records)
    for k in ("original_year", "last_year"):
        a[k] = a[k].astype("Int32")
    save(a, WORK / "hydro.parquet")
    current = pd.read_parquet(
        CORE / "observations.parquet", columns=["rid", "wreck_id"]
    )
    b = current.merge(a, on="rid", validate="1:1")
    if not b.rid.str.startswith("UKHO:").all():
        raise ValueError("Historical duplicate in public evidence")
    save(b, CORE / "surveys.parquet")
    historic = obs[obs.exclusion.isna() & obs.narrative.str.len().ge(80)]
    survey = b.loc[b.chars.ge(80)]
    report = dict(
        input_rows=len(a),
        admitted=len(b),
        unique_survey80=survey.survey_sha256.nunique(),
        unique_records_with_80=len(set(historic.rid) | set(survey.rid)),
        repeated_dates_out_of_order=int(b.last_year.lt(b.original_year).sum()),
        mentions={k: int(b[k].sum()) for k in PATTERNS},
    )
    atomic(WORK / "hydro_summary.json", json.dumps(report, indent=2).encode())
    print(report)


if __name__ == "__main__":
    run()
