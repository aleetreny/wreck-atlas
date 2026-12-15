"""Reference indexes for documentary collections. No position, prose, or entity join."""

import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import pandas as pd

from pipeline.acquire import atomic, sha
from pipeline.extra_eu import audit as eu
from pipeline.extra_na.common import COORD_RE, RAW_ROOT
from pipeline.extract import FIELDS, extract
from pipeline.normalize import WORK, row
from pipeline.product import SAT, save

RECEIPT = WORK / "validation/documentary.json"
SOURCES = {
    "pd_us": "PD-US",
    "ogl_ca": "OGL-Canada",
    "cc0": "CC0-1.0",
    "by3": "CC-BY-3.0",
    "by4": "CC-BY-4.0",
}
TERMS = {
    "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
    "CC-BY-3.0": "https://creativecommons.org/licenses/by/3.0/",
    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
    "OGL-Canada": "https://open.canada.ca/en/open-government-licence-canada",
}
US = {
    "noaa_onms_pd": (
        "NOAA Office of National Marine Sanctuaries",
        "noaa.gov",
        "1f78578248e46f72c43125624ac69b4a1bc7b52bee89e7598b18160806f818a7",
    ),
    "nps_shipwrecks_pd": (
        "National Park Service",
        "nps.gov",
        "93aa56fe4043424740c84829b84a644b432d9263a3164a44877d85475b930e14",
    ),
}
VETO = re.compile(
    r"wrecksite|gmwd|uboat[.]net|wiki(?:media|pedia|data)|all rights reserved|©",
    re.IGNORECASE,
)
DENY_TITLE = re.compile(
    r"vliegtuig|aircraft|bomber|autowrak|bureauonderzoek|booronderzoek|archeologisch vooronderzoek",
    re.IGNORECASE,
)
SHIP = re.compile(
    r"\b(?:scheepswrak|shipwreck|scheepsrest|scheepsvondst|polderwrak|wrakopgraving|scheepsopgraving)\w*\b",
    re.IGNORECASE,
)
MEASURES = [k for k in FIELDS if k not in ("ppw_risk_proxy", "engine_hp_unit")]


def hashtext(s):
    return hashlib.sha256(s.encode()).hexdigest()


def documented(url, kind, title, author, license, text):
    """Only use a bibliographic title as a label. It is not a ship name."""
    p = urlparse(url)
    if p.scheme != "https" or p.username or not p.hostname or p.query or p.fragment:
        raise ValueError("Unstable document link")
    if license not in SOURCES.values() or (license == "PD-US") != (kind in US):
        raise ValueError("Unapproved document licence")
    credit = eu.collapse_ws(author)
    if (
        not credit
        or not title
        or not text
        or VETO.search(f"{url} {credit} {title} {text}")
    ):
        return None
    if (
        COORD_RE.search(title)
        or COORD_RE.search(credit)
        or re.search(r"@|https?://", credit)
    ):
        return None
    return {
        "doc_id": hashtext(url),
        "collection": kind,
        "title": title,
        "credit": credit,
        "source_url": url,
        "license": license,
        "terms": {
            "nps_shipwrecks_pd": "https://www.nps.gov/aboutus/disclaimer.htm",
            "noaa_onms_pd": "https://sanctuaries.noaa.gov/about/policies.html",
        }.get(kind, TERMS.get(license)),
        "text_sha256": hashtext(text),
        "characters": len(text),
    }


def records(path):
    with gzip.open(path) as stream:
        for line in stream:
            yield json.loads(line)


def ads_body(d):
    title = eu.clean_html_text(eu.extract_unpathd_title(d))
    body = eu.strip_summary_prefix(
        eu.clean_html_text(eu.extract_unpathd_desc(d)).strip('"')
    )
    tags = [
        eu.extract_unpathd_labels(d, k) for k in ("nativeSubject", "derivedSubject")
    ]
    if eu.classify_unpathd_record(*tags, title, body) != "wreck_vessel":
        return None
    if body.startswith(
        "The Welsh Wreck Research Project is a volunteer effort"
    ) or VETO.search(title + " " + body):
        return None
    return title, body


def europe():
    for path in sorted(eu.STAGED.glob("uk_ads*/ads*jsonl.gz")):
        for r in records(path):
            d = r["data"]
            license = r["canonical_license"]
            if (
                license not in {"CC-BY-3.0", "CC-BY-4.0"}
                or d["accessRights"] != TERMS[license]
            ):
                raise ValueError("ADS licence drift")
            parsed = ads_body(d)
            if not parsed:
                continue
            title, text = parsed
            url = d.get("landingPage") or ""
            if not url.startswith("https://doi.org/10.5284/") or eu.SENSITIVE_RE.search(
                text
            ):
                continue
            authors = ", ".join(
                v["name"] for v in d.get("creator", []) if v.get("name")
            )
            if authors:
                yield documented(url, "ADS", title, authors, license, text), text
    for path in sorted(eu.STAGED.glob("nl_dans*/dans*jsonl.gz")):
        for d in records(path):
            license = d["license"]
            if (
                license not in {"CC0-1.0", "CC-BY-4.0"}
                or TERMS[license] != d["license_uri"]
            ):
                raise ValueError("DANS licence drift")
            meta = d["metadataBlocks"]
            cit = eu._dv_fields(meta.get("citation"))
            rights = eu._dv_fields(meta.get("dansRights"))
            title = eu.clean_html_text(cit.get("title") or d.get("search_name"))
            if DENY_TITLE.search(title) or not (
                "Batavialand" in (rights.get("dansRightsHolder") or [])
                or SHIP.search(title)
            ):
                continue
            if not d["persistentUrl"].startswith("https://doi.org/10."):
                raise ValueError("Unexpected DANS DOI")
            text = " ".join(
                eu.clean_html_text(x.get("dsDescriptionValue", {}).get("value"))
                for x in cit.get("dsDescription", [])
            ).strip() or eu.clean_html_text(d.get("search_description"))
            credit = ", ".join(
                dict.fromkeys(
                    (d.get("search_authors") or [])
                    + (rights.get("dansRightsHolder") or [])
                )
            )
            yield (
                documented(d["persistentUrl"], "DANS", title, credit, license, text),
                text,
            )


def america():
    for kind, (authority, host, digest) in US.items():
        p = RAW_ROOT / kind / "parsed_vessels_nocoords.jsonl"
        if sha(p) != digest:
            raise ValueError("Review changed government pages")
        for line in p.read_text().splitlines():
            d = json.loads(line)
            if d["license_id"] != "PD-US" or not urlparse(d["url"]).hostname.endswith(
                "." + host
            ):
                raise ValueError("Unexpected publisher")
            if (
                d.get("has_prose_cpy_marker")
                or d.get("has_prose_copyright_marker")
                or d["url"].endswith("/alicia.htm")
            ):
                continue
            text = d["narrative"]
            yield (
                documented(
                    d["url"], kind, eu.collapse_ws(d["title"]), authority, "PD-US", text
                ),
                text,
            )
    root = RAW_ROOT / "ca_crhp_ogl"
    package = json.loads((root / "license_open_canada_package.json").read_bytes())[
        "result"
    ]
    if (
        package["license_url"] != TERMS["OGL-Canada"]
        or package["license_id"] != "ca-ogl-lgo"
    ):
        raise ValueError("Canada terms changed")
    frame = pd.read_excel(next(root.glob("rclp*.xlsx")), dtype=str).fillna("")
    for _, r in frame.iterrows():
        key = r["Numéro d'URL"]
        if key not in {"15149", "15164", "15926", "19683", "14941", "15957", "17341"}:
            continue
        url = "https://open.canada.ca/data/en/dataset/" + package["id"] + "#" + key
        text = " ".join(
            r["Énoncé d'importance - " + k + " (Anglais)"]
            for k in ["Description du lieu patrimonial", "Valeur patrimoniale"]
        )
        info = documented(
            url.split("#")[0],
            "CRHP",
            r["Nom (Anglais)"],
            "Parks Canada, Canadian Register of Historic Places",
            "OGL-Canada",
            text,
        )
        if info:
            info.update(doc_id=hashtext(url), register_id=key)
            yield info, text


def measure(text):
    fields = extract(
        SimpleNamespace(**row("REFERENCE", "1", None, None, narrative=text))
    )
    return {k: fields[k] for k in MEASURES if fields[k] is not None}


def receipts():
    out = {}
    for root, n in [(eu.STAGED, 37), (RAW_ROOT, 661)]:
        files = json.loads((root / "MANIFEST.json").read_bytes())["files"]
        if len(files) != n or len({r["path"] for r in files}) != n:
            raise ValueError("Reconcile expanded document inventory")
        for r in files:
            path = root / r["path"]
            if (
                not path.resolve().is_relative_to(root.resolve())
                or sha(path) != r["sha256"]
            ):
                raise ValueError("Document receipt mismatch")
        out[root.name] = {
            "verified": len(files),
            "inventory": sha(root / "MANIFEST.json"),
        }
    return out


def evaluate(verify=False):
    stats = receipts()
    metrics = {}
    docs = []
    extracted = []
    for generate in [europe, america]:
        for item, text in generate():
            if item is None:
                continue
            docs.append(item)
            extracted.append(dict(doc_id=item["doc_id"], **measure(text)))
    idx = pd.DataFrame(docs).sort_values("doc_id").reset_index(drop=True)
    if not idx.doc_id.is_unique:
        raise ValueError("Non-unique citation")
    for kind, license in SOURCES.items():
        path = SAT / f"documents_{kind}.parquet"
        frame = (
            idx[idx.license.eq(license)]
            .dropna(axis=1, how="all")
            .reset_index(drop=True)
        )
        if frame.empty:
            raise ValueError("Missing document class")
        if verify:
            pd.testing.assert_frame_equal(
                pd.read_parquet(path), frame, check_exact=True
            )
        else:
            save(frame, path)
    # The local parser can conflate vessels on multi-ship pages. Only a citation index is exported.
    mentions = pd.DataFrame(extracted).set_index("doc_id").reindex(columns=MEASURES)
    for kind, part in idx.groupby("collection"):
        metrics[kind] = {
            "records": len(part),
            "distinct80": part[part.characters.ge(80)].text_sha256.nunique(),
            "fields": mentions.loc[part.doc_id].count().to_dict(),
        }
    # Quarantine the entire English collection from redistribution and location analysis.
    nmhr = Counter()
    unique = set()
    for r in records(next(eu.STAGED.glob("uk_england*/nmhr*jsonl.gz"))):
        d = r["data"]
        parsed = ads_body(d)
        if not parsed:
            continue
        _, text = parsed
        if len(text) < 80:
            continue
        nmhr["rows80"] += 1
        digest = hashtext(text.casefold())
        if digest not in unique:
            unique.add(digest)
            nmhr.update(measure(text).keys())
    stats.update(
        indexes=metrics,
        nmhr_review_only=dict(distinct80=len(unique), **nmhr),
        extract_sha256=sha(Path("pipeline/extract.py")),
    )
    payload = json.dumps(stats, indent=2, sort_keys=True).encode()
    if verify:
        if RECEIPT.read_bytes() != payload:
            raise ValueError("Document audit drift")
        pd.testing.assert_frame_equal(
            pd.read_parquet(WORK / "document_mentions.parquet"),
            mentions.reset_index(),
            check_exact=True,
        )
    else:
        save(mentions.reset_index(), WORK / "document_mentions.parquet")
        atomic(RECEIPT, payload)
    return stats


if __name__ == "__main__":
    import sys

    print(evaluate("--verify" in sys.argv))
