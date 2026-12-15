"""Independent admission controls for the regional copy. Never trust a download flag alone."""

import re
from pathlib import Path

import pandas as pd

SOURCE = Path("data/interim/regional/records.parquet")
# Compact code, expected publisher declaration, normalized license, attribution, evidence type.
CC = "CC BY 4.0"
OGL = "Open Government Licence v3.0"
POLICY = {
    "se_raa_fornsok": (
        "RAA",
        "CC0 1.0",
        "CC0-1.0",
        "Riksantikvarieämbetet, Kulturmiljöregistret / Fornsök",
        "heritage",
    ),
    "au_auchd": (
        "AUCHD",
        "CC BY 3.0 Australia",
        "CC-BY-3.0-AU",
        "Commonwealth of Australia, DCCEEW, Australasian Underwater Cultural Heritage Database",
        "heritage",
    ),
    "au_wa_wam": (
        "WAM",
        CC,
        "CC-BY-4.0",
        "Western Australian Museum, maritime archaeology, WAM-022 / WAM-002",
        "heritage",
    ),
    "au_vic_vhd": (
        "VHD",
        CC,
        "CC-BY-4.0",
        "State of Victoria, Victorian Heritage Database",
        "heritage",
    ),
    "ca_ns_marine": (
        "NS",
        "Open Government Licence - Nova Scotia",
        "OGL-NS",
        "Contains information licensed under the Open Government Licence – Nova Scotia. Maritime Museum of the Atlantic.",
        "generalized",
    ),
    "no_kartverket_vrak": (
        "KART",
        CC,
        "CC-BY-4.0",
        "© Kartverket, nautical wrecks, 2026",
        "hydrographic",
    ),
    "fi_museovirasto": (
        "FHA",
        CC,
        "CC-BY-4.0",
        "Finnish Heritage Agency, archaeological sites, 2026",
        "heritage",
    ),
    "baltic_helcom": (
        "HELCOM",
        "CC BY",
        "CC-BY",
        "HELCOM, Baltic Sea hazardous wrecks and contributing states",
        "heritage",
    ),
    "uk_england_he": (
        "NHLE",
        OGL,
        "OGL-3.0",
        "Historic England, National Heritage List for England, © Historic England 2026. Contains OS data © Crown copyright and database right 2026.",
        "generalized",
    ),
    "uk_ni_hed": (
        "HED",
        OGL,
        "OGL-3.0",
        "Department for Communities NI, Historic Environment Division, © Crown copyright and database right 2026.",
        "heritage",
    ),
    "nl_zuidholland": (
        "ZUID",
        "Public Domain Mark 1.0",
        "PDM-1.0",
        "Provincie Zuid-Holland, Cultuurhistorische Hoofdstructuur, scheepsrestanten",
        "heritage",
    ),
    "adriatic_adrireef": (
        "ADRI",
        CC,
        "CC-BY-4.0",
        "ADRIREEF project, natural and artificial reefs and wrecks of the Adriatic Sea, Zenodo 24761809",
        "heritage",
    ),
    "ee_muinsuskaitse": (
        "MKA",
        CC,
        "CC-BY-4.0",
        "Estonian National Heritage Board (Muinsuskaitseamet) / Regionaal- ja põllumajandusministeerium, Cultural Monuments Register (kpo_malestised)",
        "heritage",
    ),
    "carib_noaa_sanctuaries": (
        "FKNMS",
        "Public Domain",
        "PD-US",
        "NOAA Florida Keys National Marine Sanctuary Shipwreck Trail",
        "heritage",
    ),
}
MIRRORS = {"uk_scotland_hes", "uk_wales_rcahmw", "ie_nms_wiid"}
LICENSE = {v[0]: v[2] for v in POLICY.values()}
CREDIT = {v[0]: v[3] for v in POLICY.values()}
KIND = {v[0]: v[4] for v in POLICY.values()}
GENERAL = {k for k, v in KIND.items() if v == "generalized"}


def decision(code, cat, status):
    if code == "MKA" and not cat.endswith((":Shipwreck", ":Submarine")):
        return "non_vessel"
    if code == "FKNMS" and cat != "FKNMS_Shipwreck_Trail":
        return "subsite"
    if code == "AUCHD" and cat != "SHIPWRECK":
        return "non_vessel"
    if code == "WAM" and not cat.endswith(":Shipwreck"):
        return "non_wreck_or_refloated"
    if code == "HED" and cat != "Shipwreck":
        return "non_vessel"
    if code == "ZUID" and cat != "SCHIP":
        return "fragment"
    if code == "NS" and re.match("partial|incident|dismasted", status, re.I):
        return "not_total_loss"
    if code == "RAA":
        if cat != "Fartygs-/båtlämning":
            return "area"
        if re.search("utgår|överförd|förstörd|felregistrering", status, re.I):
            return "withdrawn_or_uncertain"
    return None


def rows():
    from pipeline.australia import records
    from pipeline.normalize import NONSHIP, clean, num, row, year

    yield from records()
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)
    frame = pd.read_parquet(SOURCE)
    for r in frame.itertuples():
        if r.source in MIRRORS or r.source == "au_auchd":
            continue
        status = clean(r.status) or ""
        cat = clean(r.raw_category) or ""
        if r.source in POLICY:
            code, expected, license, credit, kind = POLICY[r.source]
            if not r.core_ok or r.license != expected or not clean(r.license_url):
                raise ValueError(f"License drift in {code}")
            exclusion = decision(code, cat, status)
            if code == "RAA" and "ej bekräftad" in status.casefold():
                kind = "report"
            elif r.coord_generalized:
                kind = "generalized"
        else:
            code = "external_" + r.source
            license = r.license
            kind = "external"
            exclusion = (
                "share_alike" if "BY-SA" in license else "rights_or_publication_review"
            )
        if not exclusion and NONSHIP.match(clean(r.ship_type) or ""):
            exclusion = "non_vessel"
        if r.source == "gl_lake_ontario":
            exclusion = "anonymous_academic_control"
        if r.source == "no_ra_kulturminner":
            exclusion = "distinct_license"
        if r.source == "es_galicia_ideg":
            exclusion = "license_conflict"
        text = clean(r.narrative)
        if code in ("FKNMS", "KART", "NHLE") or (
            code == "FHA" and (text or "").startswith("Municipality:")
        ):
            text = None
        if (
            code == "NS"
            and text
            and text.startswith(("Location:", "Built at:", "Lives lost:"))
        ):
            text = None
        if code == "RAA" and text and text.startswith(("County:", "Placement:")):
            text = None
        # Dates inferred from the first year mentioned in free text are not loss years.
        loss = None if code in {"RAA", "FHA", "ADRI"} else year(r.year_sunk)
        yield row(
            code,
            r.source_id,
            r.lat,
            r.lon,
            license=license,
            source_url=r.source_url,
            name=r.name,
            year_sunk=loss,
            depth_m=r.depth_m,
            length_m=r.length_m,
            flag=None if code == "WAM" else r.flag,
            ship_type=r.ship_type,
            cargo=r.cargo,
            tonnage=r.tonnage,
            status=status,
            narrative=text,
            position_quality=r.coord_precision,
            provider=r.source,
            license_url=clean(r.license_url),
            regional_kind=kind,
            structured_built=year(r.year_built),
            official_deaths=num(r.official_deaths),
            official_city=clean(r.official_city),
            official_owner=clean(r.official_owner),
            engine_hint=clean(r.engine_hint),
            origin_hint=r.origin_port,
            destination_hint=r.destination_port,
            cause_hint=clean(r.cause_loss),
            exclusion=exclusion,
        )
