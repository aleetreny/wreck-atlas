"""Build the compact, SHA-256-verified v2 port cache from existing repo caches.

Inputs (read-only, already cached in the repository):
- data/interim/gazetteer/manifest.json
- data/interim/gazetteer/marine.parquet
- data/interim/gazetteer/places.parquet
- data/raw/catalog/gazetteer/allCountries.zip (GeoNames, CC-BY-4.0)
- data/raw/catalog/gazetteer/countryInfo.txt (GeoNames, CC-BY-4.0)
- data/raw/catalog/ports/ (NGA World Port Index, PD-US)

Outputs (written strictly to data/interim/ports_v2/):
- ports_extra.parquet   Curated verified GeoNames ports absent from WPI / PRT / HBR
- ports_meta.parquet    Per-port ISO cc, admin1, canonical country, WPI rank, city pop
- admin1.parquet        GeoNames A.ADM1 divisions (cc, admin1, name, ascii, alternates)
- gn_alternates.parquet Filtered Latin-script alternate names for GeoNames L.PRT/H.HBR
- cities_index.parquet  Populated places (pop >= 500 or PPLC/PPLA/PPLA2) for collision guard
- added_ports.csv       Human-auditable provenance table of added GeoNames rows
- manifest.json         Input and output SHA-256 digests, counts, schema version
"""

from __future__ import annotations

import csv
import json
import math
import re
import unicodedata
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from pipeline.acquire import RAW, atomic, sha
from pipeline.extract import normport, ports as load_v1_ports
from pipeline.normalize import arc_iter, clean
from pipeline.ports_v2.rules import (
    CITY_STATE_PORTS,
    CURATED_GN_ADDITIONS,
    REJECT_EXACT,
    canon_country,
)

VERSION = "ports_v2/1.0"
CACHE_DIR = Path("data/interim/ports_v2")
GAZ_DIR = Path("data/interim/gazetteer")
SCHEMA_COLUMNS = [
    "port_id",
    "wpi",
    "name",
    "country",
    "locode",
    "lat",
    "lon",
    "gazetteer",
    "license",
    "feature",
]
WPI_SIZE_RANK = {
    "Large": 4,
    "Medium": 3,
    "Small": 2,
    "Very Small": 1,
}
LATIN_ASCII_RE = re.compile(r"^[A-Za-z0-9'’\-\. /,()]+$")
# Skip non-toponym tokens inside GeoNames alternatenames (URLs, postal codes, IATA-like codes).
SKIP_ALT_RE = re.compile(r"(?:https?://|www\.|^[A-Z]{2,4}$|^\d+$|\bAIRPORT\b|\bSTATION\b|\bRAILWAY\b)")


def _unit_xyz(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    lat_r = np.deg2rad(lat)
    lon_r = np.deg2rad(lon)
    c = np.cos(lat_r)
    return np.column_stack((c * np.cos(lon_r), c * np.sin(lon_r), np.sin(lat_r)))


def _wpi_digest() -> str:
    import hashlib

    h = hashlib.sha256()
    root = RAW / "ports"
    for p in sorted(root.glob("*.json")):
        h.update(p.name.encode())
        h.update(b":")
        h.update(sha(p).encode())
        h.update(b"\n")
    return h.hexdigest()


def _input_digests() -> dict[str, str]:
    gaz_manifest = json.loads((GAZ_DIR / "manifest.json").read_bytes())
    all_zip = RAW / "gazetteer/allCountries.zip"
    cinfo = RAW / "gazetteer/countryInfo.txt"
    marine = GAZ_DIR / "marine.parquet"
    places = GAZ_DIR / "places.parquet"
    for path in (marine, places, cinfo):
        if sha(path) != gaz_manifest["sha256"][path.name]:
            raise ValueError(f"Changed GeoNames source: {path}")
    # Verify allCountries.zip against manifest only when building (or via size+mtime+sha).
    return {
        "gazetteer_manifest.json": sha(GAZ_DIR / "manifest.json"),
        "marine.parquet": gaz_manifest["sha256"]["marine.parquet"],
        "places.parquet": gaz_manifest["sha256"]["places.parquet"],
        "countryInfo.txt": gaz_manifest["sha256"]["countryInfo.txt"],
        "allCountries.zip": gaz_manifest["sha256"]["allCountries.zip"],
        "wpi_dir_sha256": _wpi_digest(),
        "rules.py": sha(Path(__file__).with_name("rules.py")),
        "build.py": sha(Path(__file__)),
    }


def _load_country_info(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    cc_to_name: dict[str, str] = {}
    canon_to_cc: dict[str, str] = {}
    with path.open(encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(row) > 4 and not row[0].startswith("#"):
                cc, cname = row[0].strip(), row[4].strip()
                cc_to_name[cc] = cname
                canon_to_cc[canon_country(cname)] = cc
    # Standard overrides for WPI country labels that differ from GeoNames countryInfo.
    overrides = {
        "UNITED STATES": "US",
        "UNITED KINGDOM": "GB",
        "NETHERLANDS": "NL",
        "CARIBBEAN NETHERLANDS": "BQ",
        "BAHAMAS": "BS",
        "GAMBIA": "GM",
        "MYANMAR": "MM",
        "IVORY COAST": "CI",
        "MACAO": "MO",
        "MICRONESIA": "FM",
        "FALKLAND ISLANDS": "FK",
        "SAINT HELENA": "SH",
        "SAINT VINCENT AND THE GRENADINES": "VC",
        "SOUTH GEORGIA AND THE SOUTH SANDWICH ISLANDS": "GS",
        "SVALBARD AND JAN MAYEN": "SJ",
        "REPUBLIC OF THE CONGO": "CG",
        "DR CONGO": "CD",
        "CABO VERDE": "CV",
        "TIMOR LESTE": "TL",
        "CURACAO": "CW",
        "SAINT MARTIN": "MF",
        "SINT MAARTEN": "SX",
        "SAINT BARTHELEMY": "BL",
        "REUNION": "RE",
        "ALAND ISLANDS": "AX",
        "SOUTH KOREA": "KR",
        "NORTH KOREA": "KP",
        "RUSSIA": "RU",
        "TAIWAN": "TW",
        "VIETNAM": "VN",
        "PALESTINIAN TERRITORY": "PS",
        "ESWATINI": "SZ",
        "NORTH MACEDONIA": "MK",
        "CZECHIA": "CZ",
        "TURKEY": "TR",
        "TURKIYE": "TR",
        "SAO TOME AND PRINCIPE": "ST",
        "SAMOA": "WS",
        "UNITED STATES MINOR OUTLYING ISLANDS": "UM",
        "WAKE ISLAND": "UM",
        "MIDWAY ISLANDS": "UM",
        "JOHNSON ATOLL": "UM",
        "BRITISH INDIAN OCEAN TERRITORY": "IO",
        "NORFOLK ISLAND": "NF",
        "COCOS ISLANDS": "CC",
        "CHRISTMAS ISLAND": "CX",
        "HONG KONG": "HK",
        "PUERTO RICO": "PR",
        "U S VIRGIN ISLANDS": "VI",
        "BRITISH VIRGIN ISLANDS": "VG",
        "SAINT PIERRE AND MIQUELON": "PM",
        "JERSEY": "JE",
        "GUERNSEY": "GG",
        "ISLE OF MAN": "IM",
        "FAROE ISLANDS": "FO",
        "GIBRALTAR": "GI",
        "GREENLAND": "GL",
        "BERMUDA": "BM",
        "ARUBA": "AW",
        "CAYMAN ISLANDS": "KY",
        "TURKS AND CAICOS ISLANDS": "TC",
        "FRENCH POLYNESIA": "PF",
        "NEW CALEDONIA": "NC",
        "GUAM": "GU",
        "NORTHERN MARIANA ISLANDS": "MP",
        "AMERICAN SAMOA": "AS",
        "COOK ISLANDS": "CK",
        "NIUE": "NU",
        "WALLIS AND FUTUNA": "WF",
        "WESTERN SAHARA": "EH",
        "ANTARCTICA": "AQ",
    }
    for k, v in overrides.items():
        if v in cc_to_name:
            canon_to_cc[k] = v
    return cc_to_name, canon_to_cc


def _clean_alt(raw: str) -> str | None:
    s = raw.strip()
    if len(s) < 4 or len(s) > 64 or SKIP_ALT_RE.search(s):
        return None
    if not LATIN_ASCII_RE.match(unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()):
        return None
    # Require mostly Latin characters in original string (skip pure CJK/Arabic/Cyrillic stripped to punctuation).
    latin_chars = sum(ch.isascii() and ch.isalpha() for ch in unicodedata.normalize("NFKD", s))
    alpha_chars = sum(ch.isalpha() for ch in s)
    if alpha_chars < 4 or latin_chars / max(alpha_chars, 1) < 0.75:
        return None
    nt = normport(s)
    if len(nt) < 4 or nt in REJECT_EXACT or nt in CITY_STATE_PORTS:
        return None
    return nt


def cache_is_fresh(cache_dir: Path = CACHE_DIR) -> bool:
    mpath = cache_dir / "manifest.json"
    if not mpath.is_file():
        return False
    try:
        manifest = json.loads(mpath.read_bytes())
        if manifest.get("version") != VERSION:
            return False
        if manifest.get("inputs") != _input_digests():
            return False
        for name, expected in manifest.get("outputs", {}).items():
            fp = cache_dir / name
            if not fp.is_file() or sha(fp) != expected:
                return False
        return True
    except Exception:
        return False


def build(cache_dir: Path = CACHE_DIR, force: bool = False) -> dict:
    """Build or refresh all derived cache tables in data/interim/ports_v2/."""
    if not force and cache_is_fresh(cache_dir):
        return json.loads((cache_dir / "manifest.json").read_bytes())

    cache_dir.mkdir(parents=True, exist_ok=True)
    # 1. Load v1 register (extract.ports() already checks SHA-256 of allCountries.zip).
    v1_ports, _, _ = load_v1_ports()
    if list(v1_ports.columns) != SCHEMA_COLUMNS:
        raise ValueError(f"Unexpected v1 ports schema: {list(v1_ports.columns)}")
    if not v1_ports.port_id.is_unique:
        raise ValueError("Non-unique v1 port_id")

    inputs = _input_digests()
    cc_to_name, canon_to_cc = _load_country_info(RAW / "gazetteer/countryInfo.txt")
    country_norm_set = {canon_country(v) for v in cc_to_name.values()} - CITY_STATE_PORTS

    existing_gn_nums = {
        pid.removeprefix("gn_")
        for pid in v1_ports.port_id
        if isinstance(pid, str) and pid.startswith("gn_")
    }
    wanted_add_nums = set(CURATED_GN_ADDITIONS.keys())
    overlap = existing_gn_nums & wanted_add_nums
    if overlap:
        raise ValueError(f"Curated GeoNames additions already in v1 ports: {sorted(overlap)}")

    # 2. Single streaming pass over GeoNames allCountries.zip (CC-BY-4.0).
    admin1_rows: list[dict] = []
    extra_rows: list[dict] = []
    added_audit: list[dict] = []
    gn_admin: dict[str, tuple[str, str]] = {}
    gn_alts: list[dict] = []
    city_rows: list[dict] = []

    ppl_codes = {"PPL", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPLC", "PPLX"}
    with (
        zipfile.ZipFile(RAW / "gazetteer/allCountries.zip") as z,
        z.open("allCountries.txt") as stream,
    ):
        for raw_line in stream:
            cols = raw_line.decode("utf-8", "replace").rstrip("\n").split("\t")
            if len(cols) < 15:
                continue
            gid = cols[0]
            name = cols[1]
            asciiname = cols[2]
            altnames = cols[3]
            lat_s = cols[4]
            lon_s = cols[5]
            fclass = cols[6]
            fcode = cols[7]
            cc = cols[8]
            adm1 = cols[10]
            pop_s = cols[14]

            if fclass == "A" and fcode == "ADM1" and cc in cc_to_name and adm1:
                admin1_rows.append(
                    dict(
                        cc=cc,
                        admin1=adm1,
                        name=name,
                        ascii=asciiname,
                        alternatenames=altnames[:600],
                    )
                )

            if gid in existing_gn_nums:
                gn_admin["gn_" + gid] = (cc, adm1)
                if altnames:
                    seen_alts = {normport(name), normport(asciiname)}
                    for tok in altnames.split(","):
                        nt = _clean_alt(tok)
                        if nt and nt not in seen_alts and nt not in country_norm_set:
                            seen_alts.add(nt)
                            gn_alts.append(dict(port_id="gn_" + gid, alt=nt))

            if gid in wanted_add_nums:
                if cc not in cc_to_name:
                    raise ValueError(f"Curated GeoNames ID {gid} has unknown country {cc}")
                lat_v = float(lat_s)
                lon_v = float(lon_s)
                if not (-90.0 <= lat_v <= 90.0 and -180.0 <= lon_v <= 180.0):
                    raise ValueError(f"Invalid coords for curated GeoNames ID {gid}")
                pid = "gn_" + gid
                expected_cc, rationale = CURATED_GN_ADDITIONS[gid]
                if cc != expected_cc:
                    raise ValueError(
                        f"Curated GeoNames ID {gid} expected cc={expected_cc}, got {cc} ({name})"
                    )
                gn_admin[pid] = (cc, adm1)
                extra_rows.append(
                    dict(
                        port_id=pid,
                        wpi=pd.NA,
                        name=name,
                        country=cc_to_name[cc],
                        locode=None,
                        lat=lat_v,
                        lon=lon_v,
                        gazetteer="GeoNames",
                        license="CC-BY-4.0",
                        feature=fcode,
                    )
                )
                added_audit.append(
                    dict(
                        port_id=pid,
                        geoname_id=gid,
                        name=name,
                        ascii=asciiname,
                        country=cc_to_name[cc],
                        cc=cc,
                        admin1=adm1,
                        feature_class=fclass,
                        feature=fcode,
                        lat=lat_v,
                        lon=lon_v,
                        population=int(pop_s) if pop_s.isdigit() else 0,
                        license="CC-BY-4.0",
                        rationale=rationale,
                    )
                )
                if altnames:
                    seen_alts = {normport(name), normport(asciiname)}
                    for tok in altnames.split(","):
                        nt = _clean_alt(tok)
                        if nt and nt not in seen_alts and nt not in country_norm_set:
                            seen_alts.add(nt)
                            gn_alts.append(dict(port_id=pid, alt=nt))

            if fclass == "P" and fcode in ppl_codes and cc in cc_to_name:
                pop = int(pop_s) if pop_s.isdigit() else 0
                if pop >= 500 or fcode in {"PPLC", "PPLA", "PPLA2"}:
                    city_rows.append(
                        dict(
                            ascii=asciiname,
                            norm=normport(asciiname),
                            cc=cc,
                            admin1=adm1,
                            lat=float(lat_s),
                            lon=float(lon_s),
                            pop=pop,
                            fcode=fcode,
                        )
                    )

    found_add_nums = {r["geoname_id"] for r in added_audit}
    missing_add = sorted(wanted_add_nums - found_add_nums)
    if missing_add:
        raise ValueError(f"Curated GeoNames IDs not found in allCountries.zip: {missing_add}")

    # 3. Collect WPI raw metadata (Harbor_Size, Harbor_Type, Region_Name).
    wpi_raw_meta: dict[str, dict] = {}
    for oid, r, _g in arc_iter(RAW / "ports"):
        pid = f"wpi_{r['World_Port_Index_Number']}_{oid}"
        wpi_raw_meta[pid] = dict(
            size=(clean(r.get("Harbor_Size")) or ""),
            htype=(clean(r.get("Harbor_Type")) or ""),
            region=(clean(r.get("Region_Name")) or ""),
        )

    # 4. Build per-country KD-tree of populated places to assign admin1 to WPI ports
    #    (strictly by verified coordinates within the same country) and estimate nearby city pop.
    cities_df = pd.DataFrame(city_rows)
    trees: dict[str, tuple[cKDTree, np.ndarray, np.ndarray]] = {}
    for cc, grp in cities_df[cities_df.admin1 != ""].groupby("cc", sort=False):
        xyz = _unit_xyz(grp.lat.to_numpy(float), grp.lon.to_numpy(float))
        trees[cc] = (
            cKDTree(xyz),
            grp.admin1.to_numpy(object),
            grp["pop"].to_numpy(np.int64),
        )
    # Also index by (norm, cc) for exact-name nearby city population.
    city_by_key: dict[tuple[str, str], list[tuple[float, float, int]]] = defaultdict(list)
    for row in cities_df.itertuples(index=False):
        if row.norm:
            city_by_key[(row.norm, row.cc)].append((row.lat, row.lon, int(row.pop)))

    # 5. Assemble extra ports with exact v1 dtypes and build ports_meta for all ports.
    extra_df = pd.DataFrame(extra_rows, columns=SCHEMA_COLUMNS)
    if extra_df.empty:
        extra_df = v1_ports.iloc[:0].copy()
    else:
        for col in SCHEMA_COLUMNS:
            extra_df[col] = extra_df[col].astype(v1_ports[col].dtype)
        extra_df = extra_df.sort_values("port_id").reset_index(drop=True)

    all_ports = pd.concat([v1_ports, extra_df], ignore_index=True)
    if not all_ports.port_id.is_unique:
        raise ValueError("Duplicate port_id after merging curated GeoNames ports")

    meta_rows: list[dict] = []
    earth_km = 6371.0088
    for r in all_ports.itertuples(index=False):
        pid = r.port_id
        ct_canon = canon_country(r.country) if pd.notna(r.country) else ""
        if pid in gn_admin:
            cc, adm1 = gn_admin[pid]
        else:
            cc = canon_to_cc.get(ct_canon, "")
            adm1 = ""
        if not adm1 and cc in trees:
            tree, adm_arr, _ = trees[cc]
            q = _unit_xyz(np.array([float(r.lat)]), np.array([float(r.lon)]))[0]
            dist_chord, idx = tree.query(q, k=1)
            dist_km = 2.0 * earth_km * math.asin(min(1.0, float(dist_chord) / 2.0))
            if dist_km <= 150.0:
                adm1 = str(adm_arr[int(idx)])
        wm = wpi_raw_meta.get(pid, {})
        size_rank = WPI_SIZE_RANK.get(wm.get("size", ""), 0)
        # Approximate nearby matching city population (within 25 km, same cc).
        n_base = normport(str(r.name))
        n_short = re.sub(
            r"^(?:PORT OF|PUERTO DE|PUERTO DEL|PORT DE|PORT DU|PORTO DI|PORTO DE|RADE DE|PELABUHAN|BAHIA DE) ",
            "",
            n_base,
        )
        n_short = re.sub(r" (?:HARBOUR|HARBOR|HARBOURS|HARBORS|PORT|KO|GANG|LUKA|CITY)$", "", n_short)
        near_pop = 0
        for cand_n in {n_base, n_short}:
            for clat, clon, cpop in city_by_key.get((cand_n, cc), ()):
                dlat = (float(r.lat) - clat) * 111.0
                dlon = (float(r.lon) - clon) * 111.0 * math.cos(math.radians(float(r.lat)))
                if dlat * dlat + dlon * dlon <= 30.0 * 30.0:
                    near_pop = max(near_pop, cpop)
        meta_rows.append(
            dict(
                port_id=pid,
                cc=cc,
                admin1=adm1,
                canon_country=ct_canon,
                wpi_size_rank=int(size_rank),
                harbor_type=wm.get("htype", ""),
                wpi_region=wm.get("region", ""),
                near_city_pop=int(near_pop),
            )
        )

    meta_df = pd.DataFrame(meta_rows)
    admin1_df = pd.DataFrame(admin1_rows).drop_duplicates(["cc", "admin1"]).sort_values(["cc", "admin1"]).reset_index(drop=True)
    alts_df = pd.DataFrame(gn_alts).drop_duplicates(["port_id", "alt"]).sort_values(["port_id", "alt"]).reset_index(drop=True)
    added_df = pd.DataFrame(added_audit).sort_values("port_id").reset_index(drop=True)
    # Keep cities_index compact (drop fcode if not needed? keep fcode, only 8 cols).
    cities_df = cities_df.sort_values(["cc", "norm", "pop"], ascending=[True, True, False]).reset_index(drop=True)

    outputs: dict[str, Path] = {
        "ports_extra.parquet": cache_dir / "ports_extra.parquet",
        "ports_meta.parquet": cache_dir / "ports_meta.parquet",
        "admin1.parquet": cache_dir / "admin1.parquet",
        "gn_alternates.parquet": cache_dir / "gn_alternates.parquet",
        "cities_index.parquet": cache_dir / "cities_index.parquet",
    }
    frames = {
        "ports_extra.parquet": extra_df,
        "ports_meta.parquet": meta_df,
        "admin1.parquet": admin1_df,
        "gn_alternates.parquet": alts_df,
        "cities_index.parquet": cities_df,
    }
    for fname, df in frames.items():
        target = outputs[fname]
        tmp = target.with_suffix(".tmp")
        df.to_parquet(tmp, index=False, compression="zstd")
        tmp.replace(target)

    added_csv = cache_dir / "added_ports.csv"
    atomic(added_csv, added_df.to_csv(index=False).encode("utf-8"))
    outputs["added_ports.csv"] = added_csv

    out_digests = {k: sha(p) for k, p in sorted(outputs.items())}
    out_bytes = {k: p.stat().st_size for k, p in sorted(outputs.items())}
    manifest = dict(
        version=VERSION,
        v1_ports=len(v1_ports),
        extra_ports=len(extra_df),
        total_ports=len(all_ports),
        extra_features=extra_df.feature.value_counts().to_dict(),
        admin1_rows=len(admin1_df),
        gn_alternates_rows=len(alts_df),
        cities_index_rows=len(cities_df),
        total_bytes=sum(out_bytes.values()),
        output_bytes=out_bytes,
        inputs=inputs,
        outputs=out_digests,
    )
    atomic(
        cache_dir / "manifest.json",
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    return manifest


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    res = build(force=parser.parse_args().force)
    print(json.dumps({k: v for k, v in res.items() if k not in {"inputs", "outputs"}}, indent=2))
