"""Historical casualty reports in the public-domain BOEM table. No point geometry."""

import bisect
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from pipeline.acquire import atomic, sha

PDF = Path("data/raw/extra_na/boem_alaska_pd/2011_Shipwreck.pdf")
SHA = "38e4df55e5fc31b940b53d84e918030048063326ce3d930241f492168257b157"
WORK = Path("data/interim/alaska")
COLUMNS = [
    "name",
    "kind",
    "length_or_tons",
    "date",
    "built",
    "place",
    "narrative",
    "official_number",
    "sources",
]


def boundaries():
    """The footer on each table row consists of nine heavy grey horizontal strokes."""
    import pdfplumber

    layout = []
    with pdfplumber.open(PDF) as pdf:
        for i, pg in enumerate(pdf.pages, 1):
            bottom = Counter()
            left = Counter()
            for r in pg.rects:
                if (
                    r["height"] < 1.4
                    and r["width"] > 40
                    and r["non_stroking_color"] == 0.754
                ):
                    bottom[round(r["top"], 1)] += 1
                    left[round(r["x0"], 1)] += 1
            layout.append([sorted(bottom.items()), sorted(left.items())])
            pg.close()
            if i % 100 == 0:
                print(i, flush=True)
    return layout


def cached_grid():
    if sha(PDF) != SHA:
        raise ValueError("Reinspect BOEM grid for changed PDF")
    target = WORK / "grid.json"
    if not target.exists():
        atomic(target, json.dumps(boundaries()).encode())
    return json.loads(target.read_bytes())


def parse(pdf, layout):
    blocks = []
    for i, (pg, (lower, left)) in enumerate(
        zip((v for v in pdf.iter() if v.tag.endswith("page")), layout, strict=True), 1
    ):
        if not lower:
            if i != 610:
                raise ValueError("Missing page")
            continue
        ys = [r[0] for r in lower]
        xs = [r[0] for r in left]
        rows = [[[] for _ in COLUMNS] for _ in ys[1:]]
        for w in pg:
            a = w.attrib
            x = (float(a["xMin"]) + float(a["xMax"])) / 2
            y = (float(a["yMin"]) + float(a["yMax"])) / 2
            if y <= ys[0] or y >= ys[-1]:
                continue
            j = bisect.bisect(ys, y) - 1
            k = bisect.bisect(xs, x) - 1
            rows[j][k].append((round(y / 3), float(a["xMin"]), w.text))
        for j, r in enumerate(rows, 1):
            texts = [" ".join(v[2] for v in sorted(cell)) for cell in r]
            blocks.append({"page": i, "row": j, **dict(zip(COLUMNS, texts))})
    return blocks


URL = "https://www.boem.gov/regions/alaska-ocs-region/alaska-shipwrecks-1729-2000"
DOCUMENT = "https://www.boem.gov/sites/default/files/uploadedFiles/BOEM/About_BOEM/BOEM_Regions/Alaska_Region/Ships/2011_Shipwreck.pdf"
GRID_SHA = "d359ba19cb1336172097045aeb5d87a66dff5327bfd9a491e764047a257e948a"
SOURCE = "BOEM_AK"
BANNED = re.compile(r"wrecksite|gmwd|uboat[.]net|wikipedia|wikimedia", re.IGNORECASE)
RECOVERY = re.compile(
    r"\b(?:not (?:a )?total loss|salvaged|refloated|re-floated|got off|saved the vessel|towed (?:it )?(?:back )?to|raised the (?:tug|vessel)|returned to service|repaired)\b",
    re.IGNORECASE,
)


def stitch(fragments):
    combined = []
    for r in fragments:
        p, j = r["page"], r["row"]
        if r["date"]:
            if not r["name"]:
                raise ValueError("Date with no vessel")
            combined.append(r.copy())
        elif p == 609 and j in {4, 5}:
            if (j == 4 and any(r[k] for k in COLUMNS)) or (
                j == 5 and not r["name"].startswith("End BOEMRE File")
            ):
                raise ValueError("Unexpected table footer")
        elif (
            j == 1
            and combined
            and combined[-1].get("end_page", combined[-1]["page"]) == p - 1
        ):
            prev = combined[-1]
            for k in COLUMNS:
                prev[k] = (prev[k] + " " + r[k]).strip()
            prev["end_page"] = p
        else:
            raise ValueError("Unexplained row without date")
    return combined


def read():
    info = json.loads(PDF.with_suffix(".pdf.meta.json").read_bytes())
    if (
        info["url"] != DOCUMENT
        or info["sha256"] != SHA
        or info["license_id"] != "PD-US"
        or info["license_url"] != URL
    ):
        raise ValueError("Unverified Alaska table")
    grid = cached_grid()
    if sha(WORK / "grid.json") != GRID_SHA:
        raise ValueError("Table borders changed")
    xml = subprocess.check_output(["pdftotext", "-bbox", str(PDF), "-"])
    tree = ET.fromstring(xml)
    parts = parse(tree, grid)
    records = stitch(parts)
    if len(parts) != 6842 or len(records) != 6409 or len(grid) != 610:
        raise ValueError("Missing Alaska table rows")
    return records


def event_year(r):
    raw = r["date"]
    if (
        raw == "10/4/42"
        and r["page"] == 266
        and r["row"] == 4
        and r["name"] == "Camden"
    ):
        return 1942
    if (
        not re.fullmatch(r"(?:\d{1,2}/){0,2}\d{4}", raw)
        or not 1729 <= int(raw[-4:]) <= 2000
    ):
        raise ValueError("Check event year")
    return int(raw[-4:])


def classify(r):
    if BANNED.search("".join(r["sources"].split())) or any(
        BANNED.search(r[k]) for k in COLUMNS
    ):
        return "third_party"
    if "drilling platform" in r["kind"].lower():
        return "non_vessel"
    return "historical_event"


def identifier(r):
    return f"p{r['page']:03d}-r{r['row']:02d}"


def observations():
    from pipeline.normalize import row

    for r in read():
        exclusion = classify(r)
        yield row(
            SOURCE,
            identifier(r),
            None,
            None,
            license="PD-US",
            source_url=DOCUMENT + "#page=" + str(r["page"]),
            name=r["name"],
            ship_type=r["kind"],
            status="casualty_report",
            narrative=r["narrative"] if exclusion == "historical_event" else None,
            exclusion=exclusion,
        )


def metadata(r):
    y = event_year(r)
    raw = r["built"]
    built = int(raw) if re.fullmatch(r"\d{4}", raw) else None
    return {
        "source_id": identifier(r),
        "page": r["page"],
        "end_page": r.get("end_page", r["page"]),
        "row_on_page": r["row"],
        "date_as_reported": r["date"],
        "event_year": y,
        "construction": built,
        "recovery_mentioned": bool(RECOVERY.search(r["narrative"])),
    }


def reconcile(d):
    doc = d.pop("construction").astype("Int32")
    inferred = d.year_built
    y = doc.fillna(inferred)
    # Divergent years can refer to different ships involved in an incident.
    conflict = doc.notna() & inferred.notna() & doc.ne(inferred)
    d["year_built"] = y.where(~conflict & y.between(1000, d.event_year)).astype("Int32")
    return d


def table(obs, fields):
    import pandas as pd

    from pipeline.extract import FIELDS

    raw = obs.loc[obs.source.eq(SOURCE)]
    if not (
        raw.source_id.is_unique
        and raw.license.eq("PD-US").all()
        and raw.rid.eq(SOURCE + ":" + raw.source_id).all()
        and raw[["lat", "lon", "loss_date", "year_sunk"]].isna().all(axis=None)
    ):
        raise ValueError("Alaska history appeared as wrecks or changed provenance")
    events = raw.loc[
        raw.exclusion.eq("historical_event"),
        ["rid", "source", "source_id", "license", "source_url", "name", "ship_type"],
    ]
    meta = pd.DataFrame(
        metadata(r) for r in read() if classify(r) == "historical_event"
    )
    if set(meta.source_id) != set(events.source_id):
        raise ValueError("Missing or inadmissible casualty")
    keep = [f for f in FIELDS if f != "ppw_risk_proxy"]
    d = events.merge(meta, on="source_id", validate="1:1").merge(
        fields[["rid", *keep, "origin_id", "destination_id"]],
        on="rid",
        how="left",
        validate="1:1",
    )
    for col in ["page", "end_page", "row_on_page", "event_year"]:
        d[col] = d[col].astype("int16")
    return reconcile(d)


def receipt():
    import pandas as pd

    from pipeline.normalize import NAMELESS
    from pipeline.normalize import WORK as ROOT

    frame = pd.read_parquet(
        ROOT / "observations.parquet", filters=[("source", "=", SOURCE)]
    )
    expected = pd.DataFrame(observations())
    expected.loc[expected.name.str.fullmatch(NAMELESS, na=False), "name"] = None
    cols = [
        "source_id",
        "name",
        "ship_type",
        "source_url",
        "license",
        "narrative",
        "exclusion",
    ]
    pd.testing.assert_frame_equal(
        frame[cols].reset_index(drop=True), expected[cols], check_dtype=False
    )
    if frame.exclusion.value_counts().to_dict() != {
        "historical_event": 6368,
        "third_party": 39,
        "non_vessel": 2,
    }:
        raise ValueError("Alaska coverage drift")
    text = frame.narrative.dropna()
    long = set(text[text.str.len().ge(80)])
    admitted = pd.read_parquet(
        ROOT / "observations.parquet", columns=["narrative", "exclusion"]
    )
    active = set(admitted.loc[admitted.exclusion.isna(), "narrative"].dropna())

    events = pd.read_parquet("data/processed/satellites/alaska_events.parquet")
    if len(events) != 6368:
        raise ValueError("Incomplete casualty archive")
    return {
        "source": URL,
        "license": "PD-US",
        "pdf_sha256": SHA,
        "grid_sha256": GRID_SHA,
        "rows": len(frame),
        "decisions": frame.exclusion.value_counts().to_dict(),
        "narratives": len(text),
        "distinct": text.nunique(),
        "distinct80": text[text.str.len().ge(80)].nunique(),
        "new80_vs_active": len(long - active),
        "date_range": [int(events.event_year.min()), int(events.event_year.max())],
        "page_breaks_admitted": int((events.end_page - events.page).sum()),
        "recovery_mentioned": int(events.recovery_mentioned.sum()),
        "complete": {k: int(events[k].count()) for k in events},
    }
