"""Generate complete structured disposition audit of regional & extra_na EXCLUDED_SOURCES.json."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.unified.policy import OUT_DIR, ROOT

REGIONAL_EXCL = ROOT / "data" / "raw" / "regional" / "EXCLUDED_SOURCES.json"
EXTRA_NA_EXCL = ROOT / "data" / "raw" / "extra_na" / "EXCLUDED_SOURCES.json"

# Exact disposition overrides keyed by (origin_file, source_name)
DISPOSITIONS: dict[tuple[str, str], dict[str, str]] = {
    (
        "regional",
        "Province of BC — Shipwreck Point Locations",
    ): {
        "decision": "KEPT_EXCLUDED",
        "reason_v2": "Explicit 'Access Only' license (ID 22) prohibits copying/redistribution; explicitly excluded by GOAL_SPEC_V2 §1.1.11.",
    },
    (
        "regional",
        "VLIZ GeoServer — NorthSea:scheepswrakken_20150922 & Kustportaal:bathy_vliz_wrecks",
    ): {
        "decision": "PARTIALLY_INTEGRATED",
        "integrated_as": "BE_VLIZ",
        "license_status": "presumed_open_unlabeled",
        "reason_v2": "NorthSea:scheepswrakken_20150922 (309 wrecks, Fees: NONE, based on maritieme-archeologie.be, no explicit prohibition of access) integrated as BE_VLIZ with core_strict_open=False and verbatim AccessConstraints notice ('Please contact VLIZ if you want to use a layer') for review before commercial launch. Kustportaal:bathy_vliz_wrecks (70 MBES survey footprints) skipped because it is survey geometry, not a wreck catalog.",
    },
    (
        "regional",
        "Onroerend Erfgoed WFS (vioe_geoportaal)",
    ): {
        "decision": "KEPT_EXCLUDED",
        "reason_v2": "Explicit 'Niet voor publieke doeleinden' restriction in WFS GetCapabilities; explicitly excluded by GOAL_SPEC_V2 §1.1.11.",
    },
    (
        "regional",
        "BSH — DUWHAS Underwater Obstructions WFS",
    ): {
        "decision": "KEPT_EXCLUDED",
        "reason_v2": "Login-gated ('Account Log in', de.conterra.security); no credential bypass allowed.",
    },
    (
        "regional",
        "LINZ Data Service — Hydrographic & Topo Wreck layers (50633, 50518, 50763, 50424, 50379, 51790, 50764, 50118, 50923, 50971, 52198)",
    ): {
        "decision": "INTEGRATED",
        "integrated_as": "NZ_LINZ",
        "license_status": "verified_open",
        "reason_v2": "User-supplied download already on disk at data/raw/regional/nz_linz/ (412 wreck features + 13 hulks across 17 layers, CC BY 4.0). Integrated with antimeridian [180,360]->[-180,0] wrap (+89 Pacific features recovered), 3 aircraft excluded (2 planes, 1 helicopter), yielding 409 wreck_site + 13 hulk rows.",
    },
    (
        "regional",
        "NIWA ArcGIS Online — Wrecks (FeatureServer/400)",
    ): {
        "decision": "KEPT_EXCLUDED",
        "reason_v2": "Metadata states 'Need to protect individual addresses' and mixes commercial third-party Visitor Solutions Ltd dataset.",
    },
    (
        "regional",
        "Slots- og Kulturstyrelsen — Fund og Fortidsminder WFS & Distribution",
    ): {
        "decision": "KEPT_EXCLUDED",
        "reason_v2": "Re-probed live on 2026-12-15: kulturarv.slks.dk timed out (ReadTimeout), and primary SLKS rights page declares CC BY-NC-ND 4.0 for documentation.",
    },
    (
        "regional",
        "SAHRA — SAHRIS & SANHO",
    ): {
        "decision": "KEPT_EXCLUDED",
        "reason_v2": "Re-probed live on 2026-12-15: sahris.sahra.org.za timed out (ReadTimeout).",
    },
    (
        "extra_na",
        "Stellwagen Shipwreck Sites 2020 (AGOL 8a5f384811db41aba608c256fc222ce9)",
    ): {
        "decision": "INTEGRATED",
        "integrated_as": "NOAA_SBNMS",
        "license_status": "verified_open",
        "reason_v2": "Explicit U.S. Government Public Domain verified in AGOL item licenseInfo (NOAA NMFS GARFO). Previously excluded only for having 0 narrative text; 11 approximate geolocated shipwreck sites integrated with narrative=NULL.",
    },
    (
        "extra_na",
        "Wisconsin's Great Lakes Shipwrecks (WI Historical Society & UW Sea Grant)",
    ): {
        "decision": "KEPT_EXCLUDED",
        "reason_v2": "Explicit copyright footer ('© 2026 - Wisconsin Sea Grant, Wisconsin Historical Society'), Cloudflare EU DSM Art. 4 Content-Signal header in robots.txt, and JS-rendered /Shipwrecks index without a bulk public table. Official 76 Wisconsin DNR shipwrecks are already integrated via external_gl_wisconsin_dnr.",
    },
    (
        "extra_na",
        "CA State Lands Commission, FL Museums in the Sea / BAR, TX THC, VA DHR, MA BUAR, alaskashipwreck.com",
    ): {
        "decision": "PARTIALLY_INTEGRATED",
        "integrated_as": "FL_MITS",
        "license_status": "presumed_open_unlabeled",
        "reason_v2": "Florida's Museums in the Sea (museumsinthesea.fpan.us, 12 official state Underwater Archaeological Preserves, empty robots.txt, no All Rights Reserved prohibition) integrated as FL_MITS (documentary, presumed_open_unlabeled, core_strict_open=False). CA SLC (no bulk download; email request to Shipwreck.Database@slc.ca.gov + Crawl-delay: 10), TX THC (no bulk open catalog), VA DHR (All Rights Reserved), FL BAR / MA BUAR / alaskashipwreck.com (HTTP 403) remain excluded.",
    },
}


def build_review() -> dict[str, Any]:
    reg = json.loads(REGIONAL_EXCL.read_bytes())
    na = json.loads(EXTRA_NA_EXCL.read_bytes())
    entries: list[dict[str, Any]] = []
    for origin, items in [("regional", reg), ("extra_na", na)]:
        for item in items:
            key = (origin, item["source"])
            disp = DISPOSITIONS.get(key)
            if not disp:
                status = item.get("status", "")
                if status in {"ALREADY_IN_CORE_NO_DUPLICATE", "ALREADY_IN_REPO_NO_DUPLICATE"}:
                    disp = {
                        "decision": "ALREADY_COVERED",
                        "reason_v2": f"Already covered in repository ({status}).",
                    }
                elif status == "EXCLUDED_POLICY":
                    disp = {
                        "decision": "PROHIBITED_OR_SECONDARY",
                        "reason_v2": "Prohibited proprietary source or secondary Wikipedia scrape; zero requests sent.",
                    }
                else:
                    disp = {
                        "decision": "KEPT_EXCLUDED",
                        "reason_v2": f"Retained exclusion from prior live audit ({status}): {item.get('reason', '')}",
                    }
            entries.append(
                {
                    "origin": origin,
                    "region": item.get("region"),
                    "source": item.get("source"),
                    "prior_status": item.get("status"),
                    **disp,
                }
            )

    # Also record the 2 extra open-catalog datasets from EXTRA_EU.md §4 (excluded before only for lack of prose/small size)
    additional_open = [
        {
            "origin": "extra_eu_audit",
            "region": "Poland (Baltic Sea — Gdynia & Szczecin)",
            "source": "dane.gov.pl dataset 592 — Wykaz wraków statków morskich",
            "prior_status": "SKIPPED_NO_NARRATIVE_IN_EXTRA_EU",
            "decision": "INTEGRATED",
            "integrated_as": "PL_GDYNIA",
            "license_status": "verified_open",
            "reason_v2": "Official Polish Maritime Office spreadsheets (5 XLSX files: Gdynia >50m, <=50m, diving-prohibited; Szczecin open, diving-prohibited), verified CC0 1.0 via api.dane.gov.pl/1.4/datasets/592.",
        },
        {
            "origin": "extra_eu_audit",
            "region": "Norway",
            "source": "Riksantikvaren — Kulturminner Brukerminner (api.ra.no/brukerminner)",
            "prior_status": "SKIPPED_SMALL_COLLABORATIVE_IN_EXTRA_EU",
            "decision": "INTEGRATED",
            "integrated_as": "NO_BRUKERMINNER",
            "license_status": "verified_open",
            "reason_v2": "Verified CC BY 4.0 citizen-science API (OGC API Features). Vessel-matching entries filtered for non-vessels and integrated with is_primary_official=False and coord_precision='approximate'.",
        },
    ]
    entries.extend(additional_open)

    counts: dict[str, int] = {}
    for e in entries:
        counts[e["decision"]] = counts.get(e["decision"], 0) + 1

    review = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "regional_entries_reviewed": len(reg),
        "extra_na_entries_reviewed": len(na),
        "additional_extra_eu_entries": len(additional_open),
        "decision_counts": dict(sorted(counts.items())),
        "entries": entries,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "EXCLUDED_SOURCES_REVIEW.json"
    out.write_text(json.dumps(review, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return review


if __name__ == "__main__":
    r = build_review()
    print(r["decision_counts"])
