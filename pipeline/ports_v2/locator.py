"""Locator: extended port geocoder (v2) built on WPI + GeoNames caches.

Public interface:
    from pipeline.ports_v2 import Locator
    loc = Locator()
    loc.ports    # pandas DataFrame with exact columns of data/interim/ports.parquet
    loc.country  # exact by_country dict from pipeline.extract.ports()
    loc.resolve(name, *, source, text, hint=None, fixed_id=None, year=None)
        -> tuple[str | None, str, float]
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from pipeline.acquire import RAW
from pipeline.extract import normport, ports as load_v1_ports
from pipeline.normalize import arc_iter, clean
from pipeline.ports_v2.build import CACHE_DIR, SCHEMA_COLUMNS, build, cache_is_fresh
from pipeline.ports_v2.rules import (
    ADMIN1_ALIASES,
    ALLOWED_SLASH_PAIRS,
    BAD_SOURCE_ALIASES,
    CITY_STATE_PORTS,
    COUNTRY_ALIASES,
    COUNTRY_GROUPS,
    EXACT_ALIASES,
    HISTORICAL_QUALIFIER_REMAP,
    HOMONYM_RULES,
    NON_PORT_SUBSTR_RE,
    PROTECTED_FULL_NAMES,
    QUALIFIED_OVERRIDES,
    REJECT_EXACT,
    REQUIRE_QUALIFIER,
    SAFE_AND_QUALIFIERS,
    SPELLING_REWRITES,
    TRAILING_QUALIFIERS,
    canon_country,
    source_group,
)

# Prefix/suffix patterns for extracting bare port names from official registers.
PREFIX_RE = re.compile(
    r"^(?:PORT OF|PUERTO DE|PUERTO DEL|PORT DE|PORT DU|PORTO DI|PORTO DE|"
    r"RADE DE|PELABUHAN|BAHIA DE|HARBOUR OF|HARBOR OF|MINA AL|MINA|LUKA|"
    r"PORTUL|GRAND PORT MARITIME DE|GRAND PORT MARITIME DU|OFFSHORE) "
)
SUFFIX_RE = re.compile(
    r" (?:HARBOUR|HARBOR|HARBOURS|HARBORS|PORT|KO|GANG|LUKA|CITY|"
    r"OIL TERMINAL|CONTAINER TERMINAL|FERRY TERMINAL|TERMINAL|DOCKS|DOCK|WHARF|JETTY|PIER)$"
)
GENERIC_SHORT = frozenset(
    {
        "NORTH", "SOUTH", "WEST", "EAST", "NEW", "OLD", "OUTER", "INNER", "MAIN",
        "GRAND", "LITTLE", "NATURAL", "PORT", "BAY", "RIVER", "CAPE", "ISLAND",
        "HARBOUR", "HARBOR", "CHANNEL", "COAST", "SEA", "CITY", "TOWN", "POINT",
        "HEAD", "SPAIN", "FRANCE", "ITALY", "ENGLAND", "CHINA", "JAPAN", "INDIA",
    }
)
VIA_SPLIT_RE = re.compile(r"\s*,?\s*\bVIA\b.*$", re.I)
PAREN_RE = re.compile(r"\(([^()]{1,40})\)")
LEADING_ARTICLE_RE = re.compile(r"^(?:FROM |TO |FOR |AT |OF |THE )+")
TRAILING_PURPOSE_RE = re.compile(
    r" (?:FOR ORDERS|TO ORDERS|FOR SCRAPPING|FOR SCRAP|FOR BREAKING UP|"
    r"FOR BREAKING|FOR REPAIRS|FOR BUNKERS|FOR COAL|AND RETURN)$"
)
# Passage-clause cue regex for scoping inline qualifiers in narrative prose.
# Preserves dotted abbreviations (e.g. N.S., N.B., U.S.A., St., Pt.) inside a sentence.
PASSAGE_CUE_RE = re.compile(
    r"\b(?:PASSAGE|EN[ -]?ROUTE|VOYAGE|BOUND|SAILED|SAILING|DEPARTED|LEFT|"
    r"LEAVING|TRANSIT|TRAVELLING|TRAVELING|STEAMING|TOWED)\b"
    r"(?:(?<![A-Za-z])(?:[A-Za-z]\.){2,4}|\b(?:ST|STE|MT|FT|PT|GT)\.|[^.]){0,180}",
    re.I,
)
# Stopwords that terminate an inline post-comma qualifier capture.
INLINE_QUAL_STOP = (
    r"FOR|TO|VIA|IN|ON|AT|BY|WITH|AND|OR|WHEN|WHILE|WHILST|WHERE|WAS|WERE|WHO|"
    r"WHICH|THAT|THE|UNDER|FROM|AFTER|BEFORE|DURING|BEING|HAVING|CARRYING|"
    r"LOADED|LADEN|CARGO|SANK|STRUCK|TORPEDOED|MINED|BOMBED|SHELLED|GROUNDED|"
    r"STRANDED|WRECKED|LOST|CAPSIZED|FOUNDERED|BURNT|BURNED|ABANDONED|COLLIDED|"
    r"CAPTURED|PROCEEDING|CALLING|BOUND|EN|ALL|NO|ONE|TWO|THREE|FOUR|CREW|"
    r"CAUSE|SHE|HE|IT|IS|AS|BE|SO|IF|OF|BUT|NOT|NEAR|OFF|ABOUT|APPROACHING|"
    r"LEAVING|ENTERING|SAILING|STEAMING|OWNED|BUILT|LAUNCHED|EX|REPORTED|"
    r"DEVELOPED|STARTED|MADE|TOOK|BROKE|DROVE|RAN|WENT|HIT|DRIFTED|"
    r"PARTICIPATING|ACTING|INTO|UPON|THROUGH|THEN|THERE|HERE|HER|HIS|THEY|WE|"
    r"POST|MISSING|GENERAL|STEEL|IRON|WOOD|SINGLE|TWIN|TRIPLE|COMPOUND|OIL|"
    r"COAL|GRAIN|TIMBER|WHEAT|A|AN"
)
INLINE_QUAL_STOP_SET = frozenset(INLINE_QUAL_STOP.split("|"))
BARE_PREFIX_STEMS = frozenset(
    {
        "PORT", "PUERTO", "PORTO", "SAN", "SANTA", "SAINT", "ST", "NEW",
        "NORTH", "SOUTH", "EAST", "WEST", "POINT", "CAPE", "FORT", "MOUNT",
        "BAHIA", "RIO", "ISLA", "ISLE", "LA", "EL", "LE", "LES", "LOS", "LAS",
        "GRAND", "GREAT", "LITTLE", "OLD", "UPPER", "LOWER", "BAY", "GULF",
    }
)
NON_PASSAGE_PREFIX_RE = re.compile(
    r"\b(?:BUILT|LAUNCHED|CONSTRUCTED|OWNED|REGISTERED|MASTER|CAPTAIN|"
    r"MACHINERY|ENGINES?|BOILERS?|EX|ORIGINALLY|WRECKED|STRANDED|GROUNDED|"
    r"SANK|LOST|AGROUND)\b[^.;]{0,70}$",
    re.I,
)
NON_PASSAGE_CLAUSE_RE = re.compile(
    r"(?:^|[.|])\s*(?:BUILT|LAUNCHED|CONSTRUCTED|OWNED|REGISTERED|MASTER|"
    r"CAPTAIN|MACHINERY|ENGINES?|BOILERS?)\b[^.|]*",
    re.I,
)


@dataclass(frozen=True, slots=True)
class _PortInfo:
    port_id: str
    name: str
    country: str
    canon_country: str
    cc: str
    admin1: str
    lat: float
    lon: float
    gazetteer: str
    feature: str
    size_rank: int
    near_city_pop: int


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, bool):
        return False
    if isinstance(val, str):
        return val.strip() == ""
    try:
        return bool(pd.isna(val))
    except (TypeError, ValueError):
        return False


def _clean_text(val: Any) -> str:
    if _is_missing(val):
        return ""
    return " ".join(str(val).split())


def _approx_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _norm_variants(raw_norm: str) -> list[str]:
    """Generate canonical spelling variants (apostrophes, ST/SAINT, HARBOUR/HARBOR, hyphens)."""
    if not raw_norm:
        return []
    out: list[str] = []
    seen: set[str] = set()

    def add(s: str) -> None:
        s = " ".join(s.split())
        if s and s not in seen:
            seen.add(s)
            out.append(s)

    add(raw_norm)
    # Collapse possessive "'S" tokenized as trailing " S" (e.g. "ST JOHN S" -> "ST JOHNS").
    if " S" in f" {raw_norm}":
        add(re.sub(r"\b([A-Z]{2,}) S\b", r"\1S", raw_norm))
    # Collapse "L " / "D " elision? Only for safe French forms like "L ARDOISE".
    if raw_norm.startswith(("L ", "D ")):
        add(raw_norm[0] + raw_norm[2:])
    # Expand/contract leading ST <-> SAINT, STE <-> SAINTE, MT <-> MOUNT, FT <-> FORT, GT <-> GREAT.
    for base in list(out):
        if base.startswith("ST "):
            add("SAINT " + base[3:])
        elif base.startswith("SAINT "):
            add("ST " + base[6:])
        if base.startswith("STE "):
            add("SAINTE " + base[4:])
        elif base.startswith("SAINTE "):
            add("STE " + base[7:])
        if base.startswith("MT "):
            add("MOUNT " + base[3:])
        elif base.startswith("MOUNT "):
            add("MT " + base[6:])
        if base.startswith("FT "):
            add("FORT " + base[3:])
        elif base.startswith("FORT "):
            add("FT " + base[5:])
        if base.startswith("GT "):
            add("GREAT " + base[3:])
        elif base.startswith("GREAT "):
            add("GT " + base[6:])
        if base.startswith("PT "):
            add("PORT " + base[3:])
    # UK <-> US harbour/harbor, centre/center.
    for base in list(out):
        if "HARBOUR" in base:
            add(base.replace("HARBOUR", "HARBOR"))
        if "HARBOR" in base:
            add(base.replace("HARBOR", "HARBOUR"))
        if "CENTRE" in base:
            add(base.replace("CENTRE", "CENTER"))
    return out


def _canon_key(s: str) -> str:
    """Normalize a string and collapse trailing spaced possessive S."""
    n = normport(s)
    if not n:
        return ""
    return re.sub(r"\b([A-Z]{2,}) S\b", r"\1S", n)


def _name_pattern(raw_name: str) -> re.Pattern[str]:
    """Build a flexible regex matching raw_name inside narrative text (tolerant of dots/apostrophes)."""
    tokens = re.findall(r"[A-Za-zÀ-Ž0-9]+", raw_name)
    if not tokens:
        return re.compile(r"(?!)")
    # Allow optional apostrophe/dot/hyphen/whitespace between tokens.
    parts: list[str] = []
    for i, tok in enumerate(tokens):
        if tok.upper() in {"ST", "SAINT"} and i == 0:
            parts.append(r"(?:ST\.?|SAINT)")
        elif tok.upper() == "S" and i > 0 and len(tokens[i - 1]) >= 2:
            # Handle John's / Johns / John
            parts[-1] = parts[-1] + r"['’]?S"
            continue
        else:
            parts.append(re.escape(tok) + r"\.?")
    body = r"[\s'\-’.,]*".join(parts)
    # Match word boundary at start and end.
    return re.compile(r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])", re.I)


class Locator:
    """Self-contained v2 port geocoder. Instantiate once and call resolve()."""

    def __init__(self, cache_dir: str | Path = CACHE_DIR, *, auto_build: bool = True) -> None:
        self._cache_dir = Path(cache_dir)
        if auto_build and not cache_is_fresh(self._cache_dir):
            build(self._cache_dir)

        v1_ports, _v1_lookup, v1_by_country = load_v1_ports()
        if list(v1_ports.columns) != SCHEMA_COLUMNS:
            raise ValueError(f"Unexpected v1 ports schema: {list(v1_ports.columns)}")

        extra_df = pd.read_parquet(self._cache_dir / "ports_extra.parquet")
        if extra_df.empty:
            ports_df = v1_ports.reset_index(drop=True).copy()
        else:
            extra_df = extra_df[SCHEMA_COLUMNS].copy()
            for col in SCHEMA_COLUMNS:
                if extra_df[col].dtype != v1_ports[col].dtype:
                    extra_df[col] = extra_df[col].astype(v1_ports[col].dtype)
            ports_df = pd.concat([v1_ports, extra_df], ignore_index=True)

        if not ports_df.port_id.is_unique:
            raise ValueError("Duplicate port_id in ports_v2 register")
        if not (ports_df.lat.between(-90.0, 90.0).all() and ports_df.lon.between(-180.0, 180.0).all()):
            raise ValueError("Invalid coordinates in ports_v2 register")

        self.ports: pd.DataFrame = ports_df
        # Exact by_country dict from extract.ports() consumed by regional_fields.
        self.country: dict[tuple[str, str], str] = dict(v1_by_country)
        self._v1_ids: frozenset[str] = frozenset(v1_ports.port_id)

        meta_df = pd.read_parquet(self._cache_dir / "ports_meta.parquet").set_index("port_id")
        self._info: dict[str, _PortInfo] = {}
        self._known_countries: set[str] = set()
        self._cc_to_country: dict[str, str] = {}
        self._country_to_cc: dict[str, str] = {}
        for r in ports_df.itertuples(index=False):
            m = meta_df.loc[r.port_id]
            cc = str(m["cc"]) if pd.notna(m["cc"]) else ""
            adm1 = str(m["admin1"]) if pd.notna(m["admin1"]) else ""
            ct_c = str(m["canon_country"]) if pd.notna(m["canon_country"]) else ""
            info = _PortInfo(
                port_id=str(r.port_id),
                name=str(r.name),
                country=str(r.country) if pd.notna(r.country) else "",
                canon_country=ct_c,
                cc=cc,
                admin1=adm1,
                lat=float(r.lat),
                lon=float(r.lon),
                gazetteer=str(r.gazetteer),
                feature=str(r.feature),
                size_rank=int(m["wpi_size_rank"]),
                near_city_pop=int(m["near_city_pop"]),
            )
            self._info[info.port_id] = info
            if ct_c:
                self._known_countries.add(ct_c)
                if cc:
                    self._cc_to_country.setdefault(cc, ct_c)
                    self._country_to_cc.setdefault(ct_c, cc)

        self._valid_ids: frozenset[str] = frozenset(self._info.keys())
        self._country_reject: frozenset[str] = (
            frozenset(self._known_countries) - CITY_STATE_PORTS
        )

        # Validate every curated port_id in rules.py at startup (fail fast).
        self._validate_rules()

        # Build admin1 name lookup: (canon_country, norm_admin) -> admin1_code,
        # and global unique norm_admin -> set[(canon_country, admin1_code)].
        self._admin1_by_ct: dict[tuple[str, str], str] = {}
        self._admin1_global: dict[str, set[tuple[str, str]]] = defaultdict(set)
        for tok, (ct_c, code) in ADMIN1_ALIASES.items():
            if code:
                self._admin1_by_ct[(ct_c, tok)] = code
                self._admin1_global[tok].add((ct_c, code))
        adm1_df = pd.read_parquet(self._cache_dir / "admin1.parquet")
        for r in adm1_df.itertuples(index=False):
            ct_c = self._cc_to_country.get(str(r.cc), "")
            code = str(r.admin1)
            if not ct_c or not code:
                continue
            for val in (r.name, r.ascii):
                if pd.isna(val):
                    continue
                nt = normport(str(val))
                if len(nt) >= 3:
                    self._admin1_by_ct.setdefault((ct_c, nt), code)
                    # Only expose unambiguous global admin1 names from GeoNames (len >= 4, not a port/country).
                    if len(nt) >= 4 and nt not in self._known_countries:
                        self._admin1_global[nt].add((ct_c, code))

        # Build multi-tier candidate index: norm_key -> dict[port_id, best_tier].
        # Tiers: 0=exact WPI, 1=exact GN PRT, 2=exact GN HBR/extra, 3=stripped WPI, 4=stripped GN, 5=GN alt.
        self._cand: dict[str, dict[str, int]] = defaultdict(dict)
        self._build_candidate_index()

        # Build compact cities index for homonym-collision guard.
        cities_df = pd.read_parquet(self._cache_dir / "cities_index.parquet")
        self._cities_by_name_cc: dict[tuple[str, str], list[tuple[float, float, int]]] = defaultdict(list)
        self._cities_big: dict[str, list[tuple[str, float, float, int]]] = defaultdict(list)
        for r in cities_df.itertuples(index=False):
            nm = str(r.norm)
            if not nm:
                continue
            cc = str(r.cc)
            pop = int(r.pop)
            lat = float(r.lat)
            lon = float(r.lon)
            if pop >= 1000:
                self._cities_by_name_cc[(nm, cc)].append((lat, lon, pop))
            if pop >= 10000:
                self._cities_big[nm].append((cc, lat, lon, pop))

        # Cache compiled regexes for inline qualifier matching.
        self._pat_cache: dict[str, re.Pattern[str]] = {}

        # Canonical alias maps indexed with normalized keys.
        self._exact_aliases: dict[str, tuple[str, str, float]] = {}
        for k, v in EXACT_ALIASES.items():
            for kv in _norm_variants(normport(k)):
                self._exact_aliases.setdefault(kv, v)
        self._qual_overrides: dict[tuple[str, str, str | None], tuple[str, float]] = {}
        for (pk, ct, adm), val in QUALIFIED_OVERRIDES.items():
            for kv in _norm_variants(normport(pk)):
                self._qual_overrides.setdefault((kv, ct, adm), val)
        self._homonyms: dict[str, dict] = {}
        for k, v in HOMONYM_RULES.items():
            for kv in _norm_variants(normport(k)):
                self._homonyms.setdefault(kv, v)
        self._require_qual: frozenset[str] = frozenset(
            kv for k in REQUIRE_QUALIFIER for kv in _norm_variants(normport(k))
        )

        # Source-group -> home ISO country codes (for competing-city guard only).
        self._home_ccs: dict[str, frozenset[str]] = {
            "UK_IE": frozenset({"GB", "IE", "IM", "JE", "GG"}),
            "AU_NZ": frozenset({"AU", "NZ"}),
            "NS_CA": frozenset({"CA"}),
            "US": frozenset({"US"}),
            "JP": frozenset({"JP"}),
        }

    def _validate_rules(self) -> None:
        bad: list[tuple[str, str]] = []
        for k, (pid, _, conf) in EXACT_ALIASES.items():
            if pid not in self._valid_ids:
                bad.append((f"EXACT_ALIASES[{k}]", pid))
            if not (0.0 < conf <= 1.0):
                raise ValueError(f"Invalid confidence for EXACT_ALIASES[{k}]: {conf}")
        for k, (pid, conf) in QUALIFIED_OVERRIDES.items():
            if pid not in self._valid_ids:
                bad.append((f"QUALIFIED_OVERRIDES[{k}]", pid))
            if not (0.0 < conf <= 1.0):
                raise ValueError(f"Invalid confidence for QUALIFIED_OVERRIDES[{k}]: {conf}")
        for k, spec in HOMONYM_RULES.items():
            d = spec.get("default")
            if d and d[0] not in self._valid_ids:
                bad.append((f"HOMONYM_RULES[{k}].default", d[0]))
            for g, entry in spec.get("by_group", {}).items():
                if entry is not None and entry[0] not in self._valid_ids:
                    bad.append((f"HOMONYM_RULES[{k}].{g}", entry[0]))
        if bad:
            raise ValueError(f"Rules reference unknown port_ids: {bad[:10]}")

    def _add_cand(self, key: str, pid: str, tier: int) -> None:
        if not key or len(key) < 3:
            return
        if (key, pid) in BAD_SOURCE_ALIASES or (_canon_key(key), pid) in BAD_SOURCE_ALIASES:
            return
        if key in GENERIC_SHORT:
            return
        bucket = self._cand[key]
        prev = bucket.get(pid)
        if prev is None or tier < prev:
            bucket[pid] = tier

    def _index_surface(self, raw: str, pid: str, exact_tier: int, strip_tier: int, is_wpi: bool) -> None:
        s = raw.strip()
        if not s:
            return
        # Handle parenthetical alternates like "Chennai (Madras)" or "Al Iskandariyh (Alexandria)"
        # while never turning a country tag like "(Canada)" into a standalone port key.
        surfaces = [s]
        for m in PAREN_RE.finditer(s):
            inner = m.group(1).strip()
            ni = normport(inner)
            if ni and len(ni) >= 4 and ni not in self._known_countries and ni not in COUNTRY_ALIASES and ni not in ADMIN1_ALIASES:
                surfaces.append(inner)
        no_paren = PAREN_RE.sub(" ", s).strip()
        if no_paren and no_paren != s:
            surfaces.append(no_paren)

        for surf in surfaces:
            nt = normport(surf)
            if not nt or len(nt) < 3:
                continue
            for v in _norm_variants(nt):
                if len(v) >= 3:
                    self._add_cand(v, pid, exact_tier)
            # Strip leading/trailing generic port qualifiers (avoiding country/generic words).
            short = PREFIX_RE.sub("", nt)
            short = SUFFIX_RE.sub("", short).strip()
            if short != nt and len(short) >= (3 if is_wpi else 4):
                if short not in self._country_reject and short not in GENERIC_SHORT and short not in COUNTRY_ALIASES:
                    for v in _norm_variants(short):
                        self._add_cand(v, pid, strip_tier)
            # Also handle hyphen-joined spelling (e.g. "Kao-Hsiung" -> "KAOHSIUNG") for WPI.
            if is_wpi and "-" in surf:
                joined = normport(surf.replace("-", ""))
                if joined and joined != nt and len(joined) >= 5:
                    self._add_cand(joined, pid, strip_tier)

    def _build_candidate_index(self) -> None:
        # 1. WPI Main_Port_Name and Alternate_Port_Name (exact + parentheticals + stripped).
        for oid, r, _g in arc_iter(RAW / "ports"):
            pid = f"wpi_{r['World_Port_Index_Number']}_{oid}"
            if pid not in self._valid_ids:
                continue
            for col in ("Main_Port_Name", "Alternate_Port_Name"):
                val = clean(r.get(col))
                if not val:
                    continue
                for piece in val.split(";"):
                    self._index_surface(piece, pid, exact_tier=0, strip_tier=3, is_wpi=True)
                    if "/" in piece:
                        # Handle paired WPI names like "Jabal Az Zannah/ruways".
                        for sub in piece.split("/"):
                            if len(normport(sub)) >= 4:
                                self._index_surface(sub, pid, exact_tier=3, strip_tier=3, is_wpi=True)

        # 2. GeoNames (v1 marine + curated additions).
        for r in self.ports.itertuples(index=False):
            if r.gazetteer != "GeoNames":
                continue
            et = 1 if r.feature == "PRT" else 2
            self._index_surface(str(r.name), str(r.port_id), exact_tier=et, strip_tier=4, is_wpi=False)

        # 3. GeoNames marine ascii names.
        marine = pd.read_parquet("data/interim/gazetteer/marine.parquet", columns=["port_id", "ascii", "feature"])
        for r in marine.itertuples(index=False):
            et = 1 if r.feature == "PRT" else 2
            if pd.notna(r.ascii):
                self._index_surface(str(r.ascii), str(r.port_id), exact_tier=et, strip_tier=4, is_wpi=False)

        # 4. GeoNames filtered Latin alternatenames (lowest priority tier 5, >= 4 chars).
        alts_df = pd.read_parquet(self._cache_dir / "gn_alternates.parquet")
        for r in alts_df.itertuples(index=False):
            pid = str(r.port_id)
            alt = str(r.alt)
            if pid not in self._valid_ids or len(alt) < 4:
                continue
            if alt in self._country_reject or alt in COUNTRY_ALIASES or alt in GENERIC_SHORT:
                continue
            # Do not let a GeoNames alternate name overwrite a different country's major WPI port.
            self._add_cand(alt, pid, 5)
            short = PREFIX_RE.sub("", alt)
            short = SUFFIX_RE.sub("", short).strip()
            if short != alt and len(short) >= 5 and short not in self._country_reject and short not in GENERIC_SHORT:
                self._add_cand(short, pid, 5)

    # -----------------------------------------------------------------------
    # Qualifier parsing
    # -----------------------------------------------------------------------

    def _match_country_token(self, tok: str) -> str | None:
        if not tok:
            return None
        if tok in COUNTRY_GROUPS:
            return tok
        c = COUNTRY_ALIASES.get(tok, tok)
        if c in self._known_countries or c in COUNTRY_GROUPS:
            return c
        return None

    def _parse_qualifier_parts(
        self, parts: list[str], source_grp: str
    ) -> tuple[str | None, str | None, bool]:
        """Parse comma-separated qualifier segments right-to-left.

        Returns (country_or_group, admin1_code, recognized).
        """
        normed = [normport(p) for p in parts if normport(p)]
        if not normed:
            return None, None, False
        # Special case: ", Georgia, United States" vs ", Georgia".
        last = normed[-1]
        country: str | None = None
        admin1: str | None = None

        # Handle explicit sovereign-territory precedence like
        # "St. Pierre and Miquelon, France", "Puerto Rico, United States",
        # "Jersey, Channel Islands, England", "Guernsey, Channel Islands",
        # "Isle of Man, United Kingdom", "Norfolk Island, Australia", "Newfoundland, United Kingdom".
        joined = " | ".join(normed)
        if "SAINT PIERRE" in joined or "ST PIERRE" in joined:
            if any("MIQUELON" in p for p in normed):
                return "SAINT PIERRE AND MIQUELON", None, True
        if any(p == "PUERTO RICO" for p in normed):
            return "PUERTO RICO", None, True
        if any(p == "JERSEY" for p in normed):
            return "JERSEY", None, True
        if any(p == "GUERNSEY" for p in normed):
            return "GUERNSEY", None, True
        if any(p == "ISLE OF MAN" for p in normed):
            return "ISLE OF MAN", None, True
        if any(p == "NORFOLK ISLAND" for p in normed):
            return "NORFOLK ISLAND", None, True
        if any(p in {"NEWFOUNDLAND", "NEWFOUNDLAND AND LABRADOR", "NEWFOUNDLAND LABRADOR", "NFLD", "LABRADOR"} for p in normed):
            if last in {"UNITED KINGDOM", "UK", "U K", "ENGLAND", "GREAT BRITAIN", "CANADA", "NEWFOUNDLAND", "NEWFOUNDLAND AND LABRADOR", "NEWFOUNDLAND LABRADOR", "NFLD", "LABRADOR"}:
                return "CANADA", "05", True
        if any(p in {"BERMUDA"} for p in normed):
            return "BERMUDA", None, True
        if any(p in {"HONG KONG"} for p in normed):
            return "HONG KONG", None, True
        if any(p in {"GIBRALTAR"} for p in normed):
            return "GIBRALTAR", None, True

        # Check ambiguous WA / WI tokens when alone or trailing.
        if last == "WA":
            if source_grp == "AU_NZ":
                return "AUSTRALIA", "08", True
            if source_grp in {"US", "NS_CA"}:
                return "UNITED STATES", "WA", True
            return None, None, False
        if last == "WI":
            if len(normed) >= 2 and self._match_country_token(normed[0]) == "UNITED STATES":
                return "UNITED STATES", "WI", True
            if source_grp == "US":
                return "UNITED STATES", "WI", True
            return "WEST INDIES", None, True

        # 1. Try matching last token as a country or country group.
        if last in COUNTRY_GROUPS:
            country = last
            rest = normed[:-1]
        elif last in self._known_countries or last in COUNTRY_ALIASES:
            country = self._match_country_token(last)
            if last in ADMIN1_ALIASES and ADMIN1_ALIASES[last][0] == country:
                admin1 = ADMIN1_ALIASES[last][1]
            rest = normed[:-1]
        elif last in ADMIN1_ALIASES:
            country, admin1 = ADMIN1_ALIASES[last]
            if admin1 == "":
                admin1 = None
            rest = normed[:-1]
        elif last in self._admin1_global and len(self._admin1_global[last]) == 1:
            country, admin1 = next(iter(self._admin1_global[last]))
            rest = normed[:-1]
        else:
            return None, None, False

        # 2. Scan preceding qualifier segments (from right to left) for admin1.
        for seg in reversed(rest):
            if seg == "GEORGIA" and country == "UNITED STATES":
                admin1 = "GA"
                break
            if seg == "WA" and country == "UNITED STATES":
                admin1 = "WA"
                break
            if seg == "WA" and country == "AUSTRALIA":
                admin1 = "08"
                break
            if seg == "WI" and country == "UNITED STATES":
                admin1 = "WI"
                break
            if country in COUNTRY_GROUPS:
                sub_ct = self._match_country_token(seg)
                if sub_ct and sub_ct in COUNTRY_GROUPS[country]:
                    country = sub_ct
                    continue
            if country and (country, seg) in self._admin1_by_ct:
                admin1 = self._admin1_by_ct[(country, seg)]
                break
            if seg in ADMIN1_ALIASES:
                act, acode = ADMIN1_ALIASES[seg]
                if act == country and acode:
                    admin1 = acode
                    break
            # Check if a segment is a country/sovereign territory overriding an outer empire
            # (e.g. "Scotland, United Kingdom" -> ENG/SCT already caught above;
            #  "Nova Scotia, Canada" -> 07 already caught above).
            # Guard against multi-port lists like "Portland, Port Fairy, Warrnambool" (already
            # rejected because "Warrnambool" is not a country/admin1).

        return country, admin1, True

    def _extract_inline_qualifier(
        self, raw_name: str, text: str, source_grp: str
    ) -> tuple[str | None, str | None, str]:
        """Extract inline post-comma or parenthetical qualifier for raw_name in text.

        Returns (country_or_group, admin1, status) where status in
        {"none", "ok", "conflict"}.
        """
        if not text or not raw_name:
            return None, None, "none"
        key = raw_name.upper()
        pat = self._pat_cache.get(key)
        if pat is None:
            pat = _name_pattern(raw_name)
            self._pat_cache[key] = pat

        # Prefer matches inside explicit passage/voyage clauses (never shipyard/owner).
        windows = [m.group(0) for m in PASSAGE_CUE_RE.finditer(text)]
        search_spans: list[tuple[str, bool]] = [(w, True) for w in windows]
        if not search_spans:
            search_spans = [(text, False)]

        found: set[tuple[str | None, str | None]] = set()
        # Check whether the passage contains BOTH a qualified and an unqualified mention
        # (e.g. "PASSAGE TRIPOLI, LEBANON, FOR TRIPOLI, LIBYA").
        unqual_in_passage = False
        qual_after_re = re.compile(
            r"^\s*(?:,\s*(?!(?:" + INLINE_QUAL_STOP + r")\b)([A-Za-zÀ-Ž][A-Za-zÀ-Ž.'& \-]{0,42}?)"
            r"(?=[.;:()]|\s+(?:" + INLINE_QUAL_STOP + r")\b|,|\Z)"
            r"(?:\s*,\s*(?!(?:" + INLINE_QUAL_STOP + r")\b)([A-Za-zÀ-Ž][A-Za-zÀ-Ž.'& \-]{0,36}?)"
            r"(?=[.,;:()]|\s+(?:" + INLINE_QUAL_STOP + r")\b|\Z))?"
            r"|\(\s*(?!(?:" + INLINE_QUAL_STOP + r")\b)([A-Za-zÀ-Ž][A-Za-zÀ-Ž.'& \-]{1,32}?)\s*\))",
            re.I,
        )
        text_is_mixed_case = any(ch.islower() for ch in text)
        # Compact dotted-abbreviation check right after comma (e.g. ", N.S.", ", N.B.", ", U.S.A.", ", N.S.W.").
        dotted_re = re.compile(
            r"^\s*(?:,\s*([A-Z](?:\.[A-Z]){1,3}\.?)(?=[\s.,;:()]|\Z)|\(\s*([A-Z](?:\.[A-Z]){1,3}\.?)\s*\))",
            re.I,
        )
        for span, is_passage in search_spans:
            for m in pat.finditer(span):
                prefix = span[: m.start()]
                if not is_passage and NON_PASSAGE_PREFIX_RE.search(prefix):
                    continue
                tail = span[m.end() :]
                dm = dotted_re.match(tail)
                matched_here = False
                if dm:
                    d_tok = dm.group(1) or dm.group(2)
                    if d_tok:
                        c, a, ok = self._parse_qualifier_parts([d_tok], source_grp)
                        if ok:
                            found.add((c, a))
                            matched_here = True
                if not matched_here:
                    qm = qual_after_re.match(tail)
                    if qm:
                        if qm.group(3):
                            parts = [qm.group(3)]
                        else:
                            parts = [p for p in (qm.group(1), qm.group(2)) if p]
                        # Try 2-part first, then 1-part (in case 2nd comma starts a new clause like ", FOR ...").
                        c, a, ok = (None, None, False)
                        if len(parts) == 2:
                            c, a, ok = self._parse_qualifier_parts(parts, source_grp)
                        if not ok and parts:
                            # Do not mistake a city-name in a list (e.g. "LONDON, LIVERPOOL")
                            # or "PLYMOUTH, CHANNEL ISLANDS" (Wait: Channel Islands IS a country group;
                            # handle safely: PLYMOUTH is not in Channel Islands, so it rejects as unresolved!).
                            p0 = parts[0].strip()
                            n0 = normport(p0)
                            # Ignore stopwords, common non-qualifier nouns that happen to be ADM1 codes,
                            # and bare 2-letter lowercase words inside mixed-case prose (e.g. ", in ballast", ", on the").
                            if (
                                n0 not in INLINE_QUAL_STOP_SET
                                and not (text_is_mixed_case and len(p0) <= 2 and p0.islower())
                                and n0 not in {"PORT", "SEA", "BAY", "NEW", "OLD", "NORTH", "SOUTH", "EAST", "WEST", "SHIP", "LAND", "MAY", "MARCH", "APRIL", "JUNE", "JULY", "AUGUST"}
                            ):
                                c, a, ok = self._parse_qualifier_parts([p0], source_grp)
                        if ok:
                            found.add((c, a))
                            matched_here = True
                if not matched_here and is_passage:
                    unqual_in_passage = True

        if not found:
            return None, None, "none"
        if len(found) > 1:
            return None, None, "conflict"
        c, a = next(iter(found))
        # If the passage repeated the same bare name without a qualifier (rare, e.g.
        # "SYDNEY, NOVA SCOTIA FOR SYDNEY"), treat as conflict.
        if unqual_in_passage and len(list(pat.finditer(text))) >= 2:
            # Verify whether the passage itself contains two occurrences of the port name.
            for w in windows:
                if len(list(pat.finditer(w))) >= 2:
                    return None, None, "conflict"
        return c, a, "ok"

    # -----------------------------------------------------------------------
    # Candidate clustering & filtering
    # -----------------------------------------------------------------------

    def _matches_qualifier(self, info: _PortInfo, q_country: str | None, q_admin1: str | None) -> bool:
        if q_country is None:
            return True
        if q_country in COUNTRY_GROUPS:
            if info.canon_country not in COUNTRY_GROUPS[q_country]:
                return False
        elif info.canon_country != q_country:
            return False
        if q_admin1:
            if info.admin1 and info.admin1 != q_admin1:
                return False
            if not info.admin1:
                # If a port lacked admin1 assignment (e.g. >150 km from nearest city), don't match blindly.
                return False
        return True

    def _cluster_candidates(self, pid_tiers: dict[str, int]) -> list[tuple[_PortInfo, int, bool]]:
        """Group nearby duplicate port records inside the same canonical country.

        Returns list of (representative_info, best_tier, has_wpi) sorted by priority.
        """
        by_ct: dict[str, list[tuple[_PortInfo, int]]] = defaultdict(list)
        for pid, tier in pid_tiers.items():
            info = self._info.get(pid)
            if info is not None and info.canon_country:
                by_ct[info.canon_country].append((info, tier))

        clusters: list[tuple[_PortInfo, int, bool]] = []
        for _ct, items in by_ct.items():
            wpi_items = [(inf, t) for inf, t in items if inf.gazetteer == "WPI"]
            # Special verified rule: if there is a SINGLE WPI port in the country and all
            # GeoNames candidates lie within 70 km (e.g. Rotterdam 16.7 km, Osaka 15.7 km,
            # London 33.7 km, Durban 37.7 km, Bordeaux 41.2 km, Gladstone 64.0 km, Guayaquil 68.2 km),
            # collapse to the single WPI port.
            if len(wpi_items) == 1:
                w0, wt = wpi_items[0]
                if all(
                    _approx_km(w0.lat, w0.lon, inf.lat, inf.lon) <= 70.0
                    or (inf.gazetteer == "GeoNames" and inf.feature == "HBR" and inf.near_city_pop < 5000 and t >= 4 and w0.size_rank >= 2 and w0.admin1 == inf.admin1 and _approx_km(w0.lat, w0.lon, inf.lat, inf.lon) <= 300.0)
                    for inf, t in items
                ):
                    clusters.append((w0, wt, True))
                    continue

            # Otherwise, greedy clustering within 25 km (same admin1 up to 45 km for WPI+GN).
            # Sort by (not WPI, tier, -size_rank, -near_city_pop, port_id).
            ordered = sorted(
                items,
                key=lambda x: (
                    0 if x[0].gazetteer == "WPI" else (1 if x[0].feature == "PRT" else (2 if x[0].feature == "HBR" else 3)),
                    x[1],
                    -x[0].size_rank,
                    -x[0].near_city_pop,
                    x[0].port_id,
                ),
            )
            groups: list[list[tuple[_PortInfo, int]]] = []
            for inf, t in ordered:
                placed = False
                for g in groups:
                    rep, _ = g[0]
                    d = _approx_km(rep.lat, rep.lon, inf.lat, inf.lon)
                    same_adm = bool(rep.admin1 and inf.admin1 and rep.admin1 == inf.admin1)
                    limit = 50.0 if (same_adm and rep.gazetteer == "WPI" and inf.gazetteer == "GeoNames") else 25.0
                    if d <= limit:
                        g.append((inf, t))
                        placed = True
                        break
                if not placed:
                    groups.append([(inf, t)])
            for g in groups:
                rep, rt = g[0]
                best_t = min(t for _, t in g)
                has_wpi = any(x.gazetteer == "WPI" for x, _ in g)
                clusters.append((rep, min(rt, best_t), has_wpi))

        clusters.sort(
            key=lambda c: (
                c[1],
                0 if c[2] else 1,
                -c[0].size_rank,
                -c[0].near_city_pop,
                c[0].port_id,
            )
        )
        return clusters

    def _collect_candidates(self, base_norm: str) -> dict[str, int]:
        merged: dict[str, int] = {}
        for v in _norm_variants(base_norm):
            bucket = self._cand.get(v)
            if bucket:
                for pid, tier in bucket.items():
                    prev = merged.get(pid)
                    if prev is None or tier < prev:
                        merged[pid] = tier
        # Also try stripping leading "PORT OF " / trailing " HARBOUR" on query if no exact hit.
        if not merged and base_norm not in PROTECTED_FULL_NAMES:
            q_short = PREFIX_RE.sub("", base_norm)
            q_short = SUFFIX_RE.sub("", q_short).strip()
            if q_short and q_short != base_norm and len(q_short) >= 4 and q_short not in self._country_reject and q_short not in REJECT_EXACT and q_short not in self._require_qual:
                for v in _norm_variants(q_short):
                    bucket = self._cand.get(v)
                    if bucket:
                        for pid, tier in bucket.items():
                            # Demote stripped-query match slightly.
                            t = max(tier, 3)
                            prev = merged.get(pid)
                            if prev is None or t < prev:
                                merged[pid] = t
        return merged

    def _has_competing_city(self, base_norm: str, info: _PortInfo, source_grp: str) -> bool:
        """Detect an unindexed populated place colliding with a small/GeoNames candidate."""
        # Exact Large/Medium WPI ports are world-class seaports (not blocked by inland towns).
        if info.gazetteer == "WPI" and info.size_rank >= 3:
            return False
        # Curated GeoNames ports are handled explicitly via rules / qualifiers.
        if info.port_id not in self._v1_ids:
            return False
        # If the source is from the port's own country, no cross-country collision.
        home_ccs = self._home_ccs.get(source_grp, frozenset())
        # Check populous city (>= 1,000) in the source's home country when port is elsewhere.
        if home_ccs and info.cc not in home_ccs:
            for hcc in home_ccs:
                for clat, clon, cpop in self._cities_by_name_cc.get((base_norm, hcc), ()):
                    if _approx_km(info.lat, info.lon, clat, clon) > 40.0:
                        if info.gazetteer == "GeoNames" or info.size_rank <= 2:
                            if cpop >= 1500 or info.size_rank <= 1:
                                return True
        # For GeoNames entries, mirror v1 gazetteer guard against any >= 10k city > 40 km away.
        if info.gazetteer == "GeoNames":
            for _cc, clat, clon, _cpop in self._cities_big.get(base_norm, ()):
                if _approx_km(info.lat, info.lon, clat, clon) > 40.0:
                    return True
        return False

    # -----------------------------------------------------------------------
    # Public resolve()
    # -----------------------------------------------------------------------

    def resolve(
        self,
        name: Any,
        *,
        source: Any,
        text: Any,
        hint: Any = None,
        fixed_id: Any = None,
        year: Any = None,
    ) -> tuple[str | None, str, float]:
        """Resolve a port mention to (port_id | None, method, confidence in [0, 1])."""
        # 1. Handle fixed_id from regional_fields.
        unresolved_fixed = False
        if fixed_id is False:
            unresolved_fixed = True
        elif isinstance(fixed_id, str) and fixed_id.strip():
            fid = fixed_id.strip()
            if fid not in self._valid_ids:
                return None, "invalid_fixed_id", 0.0
            # regional_fields indexed just city and country. A finer qualifier
            # must agree too. Unknown qualifiers go through the full parser.
            raw = _clean_text(hint) or ""
            if raw.count(",") < 2:
                return fid, "fixed_id", 0.99
            parts = [p.strip(" .") for p in raw.split(",")[1:] if p.strip(" .")]
            if parts:
                c, a, ok = self._parse_qualifier_parts(parts, source_group(_clean_text(source)))
                if ok and a and self._matches_qualifier(self._info[fid], c, a):
                    return fid, "fixed_id", 0.99
            unresolved_fixed = True
        elif fixed_id is not None and not _is_missing(fixed_id) and fixed_id is not True:
            return None, "invalid_fixed_id", 0.0

        raw_name = _clean_text(name)
        raw_hint = _clean_text(hint)
        raw_text = _clean_text(text)
        src = _clean_text(source)
        sgrp = source_group(src)

        yr: int | None = None
        if not _is_missing(year):
            try:
                yv = float(year)
                if math.isfinite(yv) and yv.is_integer():
                    yr = int(yv)
            except (TypeError, ValueError):
                yr = None

        if not raw_name and not raw_hint:
            return None, "empty", 0.0

        # 2. Parse hint / name and inspect for junk, via-clauses, multi-port lists, and qualifiers.
        surface = raw_hint if raw_hint else raw_name
        # Strip 'via ...' clause before qualifier splitting (e.g. 'Batavia, via Melbourne').
        surface_no_via = VIA_SPLIT_RE.sub("", surface).strip(" ,;-.")
        if not surface_no_via:
            return None, "rejected_non_port", 0.0
        if "?" in surface_no_via or (raw_name and "?" in raw_name):
            return None, "rejected_non_port", 0.0

        q_country: str | None = None
        q_admin1: str | None = None
        qual_source: str | None = None
        had_explicit_qual = False

        if "," in surface_no_via:
            parts = [p.strip(" .") for p in surface_no_via.split(",") if p.strip(" .")]
            if len(parts) < 2:
                return None, "rejected_non_port", 0.0
            city_part = parts[0]
            qual_parts = parts[1:]
            # Check for multi-port '&'/'and' inside city_part.
            if re.search(r"\s+(?:AND|&)\s+", city_part, re.I):
                return None, "rejected_multi_port", 0.0
            # Check for multi-port '&'/'and' inside qual_parts unless it is a safe polity name.
            for qp in qual_parts:
                if re.search(r"\s+(?:AND|&)\s+", qp, re.I):
                    nqp = normport(qp.replace("&", " AND "))
                    if nqp not in SAFE_AND_QUALIFIERS:
                        return None, "rejected_multi_port", 0.0
            c, a, ok = self._parse_qualifier_parts(qual_parts, sgrp)
            if not ok:
                # Could be a multi-port list like "Portland, Port Fairy, Warrnambool" or unknown qualifier.
                if len(parts) >= 3:
                    return None, "rejected_multi_port", 0.0
                return None, "unresolved_qualifier", 0.0
            q_country, q_admin1, qual_source = c, a, "hint" if raw_hint else "name"
            had_explicit_qual = True
            base_raw = city_part
        else:
            if unresolved_fixed and not raw_hint:
                return None, "unresolved_qualifier", 0.0
            if unresolved_fixed and raw_hint and "," not in raw_hint:
                return None, "unresolved_qualifier", 0.0
            # Note: if raw_hint was "Batavia, via Melbourne", stripping via removed the comma —
            # clear unresolved_fixed because the comma was a 'via' marker, not a country qualifier!
            base_raw = surface_no_via
            if re.search(r"\s+(?:AND|&)\s+", base_raw, re.I):
                return None, "rejected_multi_port", 0.0

        # Handle slash pairs (allow only verified co-port pairs like APAPA/LAGOS).
        if "/" in base_raw:
            slash_norm = normport(base_raw)
            if slash_norm in ALLOWED_SLASH_PAIRS:
                base_raw = ALLOWED_SLASH_PAIRS[slash_norm]
            else:
                return None, "rejected_multi_port", 0.0

        # Check parenthetical qualifier inside base_raw (e.g. "BOSTON (LINCS)", "SYDNEY (NSW)").
        if not had_explicit_qual and "(" in base_raw and ")" in base_raw:
            for pm in PAREN_RE.finditer(base_raw):
                inner = pm.group(1).strip()
                c, a, ok = self._parse_qualifier_parts([inner], sgrp)
                if ok and normport(inner) not in {"JAKARTA", "BOMBAY", "MADRAS", "COCHIN"}:
                    q_country, q_admin1, qual_source = c, a, "paren"
                    had_explicit_qual = True
                    base_raw = (base_raw[: pm.start()] + " " + base_raw[pm.end() :]).strip()
                    break

        if NON_PORT_SUBSTR_RE.search(base_raw):
            return None, "rejected_non_port", 0.0

        base_norm = normport(base_raw)
        base_norm = LEADING_ARTICLE_RE.sub("", base_norm).strip()
        base_norm = TRAILING_PURPOSE_RE.sub("", base_norm).strip()
        # Handle "PORT OF ..." unless it's a protected name like "PORT OF SPAIN".
        if base_norm.startswith("PORT OF ") and base_norm not in PROTECTED_FULL_NAMES:
            rem = base_norm[8:].strip()
            if rem and rem not in self._country_reject and rem not in GENERIC_SHORT:
                base_norm = rem

        if not base_norm or len(base_norm) < 2:
            return None, "rejected_non_port", 0.0

        # Check trailing space-separated qualifier (e.g. "HOBART TAS", "HALIFAX N S", "PORTLAND OREGON").
        base_ck = _canon_key(base_norm)
        if (
            not had_explicit_qual
            and base_norm not in PROTECTED_FULL_NAMES
            and base_ck not in PROTECTED_FULL_NAMES
            and base_norm not in self._exact_aliases
            and base_ck not in self._exact_aliases
            and base_norm not in self._homonyms
            and base_ck not in self._homonyms
            and base_norm not in self._require_qual
            and base_ck not in self._require_qual
            and base_norm not in REJECT_EXACT
            and base_ck not in REJECT_EXACT
        ):
            # Handle trailing " WA" (AU-08 vs US-WA).
            if base_norm.endswith(" WA") and len(base_norm) > 5:
                stem = base_norm[:-3].strip()
                if sgrp == "AU_NZ":
                    base_norm, q_country, q_admin1, qual_source, had_explicit_qual = stem, "AUSTRALIA", "08", "suffix", True
                elif sgrp in {"US", "NS_CA"}:
                    base_norm, q_country, q_admin1, qual_source, had_explicit_qual = stem, "UNITED STATES", "WA", "suffix", True
                else:
                    # Check whether stem exists in AU-08 or US-WA uniquely.
                    cands_stem = self._collect_candidates(stem)
                    in_au = any(self._matches_qualifier(self._info[p], "AUSTRALIA", "08") for p in cands_stem)
                    in_us = any(self._matches_qualifier(self._info[p], "UNITED STATES", "WA") for p in cands_stem)
                    if in_au and not in_us:
                        base_norm, q_country, q_admin1, qual_source, had_explicit_qual = stem, "AUSTRALIA", "08", "suffix", True
                    elif in_us and not in_au:
                        base_norm, q_country, q_admin1, qual_source, had_explicit_qual = stem, "UNITED STATES", "WA", "suffix", True
                    else:
                        return None, "unresolved_qualifier", 0.0
            else:
                # Try 3-, 2-, then 1-word trailing qualifiers.
                toks = base_norm.split()
                for ntok in (3, 2, 1):
                    if len(toks) > ntok:
                        tail_tok = " ".join(toks[-ntok:])
                        if tail_tok in TRAILING_QUALIFIERS:
                            stem = " ".join(toks[:-ntok]).strip()
                            if len(stem) >= 2 and not stem.endswith(" OF") and stem not in BARE_PREFIX_STEMS:
                                c, a = TRAILING_QUALIFIERS[tail_tok]
                                base_norm = stem
                                q_country, q_admin1, qual_source = c, a, "suffix"
                                had_explicit_qual = True
                                break

        # Reject bare non-ports / countries / broad waterways / regions (after stripping trailing code,
        # so "NEW ZEALAND NZ" and "WEST COAST TAS" are rejected cleanly!).
        base_ck = _canon_key(base_norm)
        if base_norm in REJECT_EXACT or base_ck in REJECT_EXACT or base_norm in self._country_reject:
            # Exception: "VICTORIA, CAMEROON" / "VICTORIA, BC" / "VICTORIA, SEYCHELLES" when qualified!
            if not (had_explicit_qual and base_norm in {"VICTORIA", "GEORGIA", "ST THOMAS"}):
                return None, "rejected_non_port", 0.0
        if NON_PORT_SUBSTR_RE.search(base_norm):
            return None, "rejected_non_port", 0.0

        # Apply verified deterministic spelling rewrites.
        rewritten = False
        if base_norm in SPELLING_REWRITES:
            base_norm = SPELLING_REWRITES[base_norm]
            rewritten = True

        # 3. If no qualifier yet, inspect inline post-comma / parenthetical qualifier in `text`.
        if not had_explicit_qual and raw_text:
            probe = raw_name if raw_name else base_raw
            ic, ia, status = self._extract_inline_qualifier(probe, raw_text, sgrp)
            if status == "conflict":
                return None, "conflicting_inline_qualifier", 0.0
            if status == "ok":
                q_country, q_admin1, qual_source = ic, ia, "inline"
                had_explicit_qual = True

        # Re-check rejection if base_norm was e.g. 'VICTORIA' with no qualifier.
        if base_norm in REJECT_EXACT and not had_explicit_qual:
            return None, "rejected_non_port", 0.0

        # 4. Apply explicit historical qualifier remap (e.g. Swansea, England -> Wales; Belfast, Ireland pre-1925 -> NIR).
        if had_explicit_qual:
            remap = HISTORICAL_QUALIFIER_REMAP.get((base_norm, q_country or "", q_admin1))
            if remap is not None:
                if q_country == "IRELAND" and yr is not None and yr > 1925:
                    pass
                else:
                    q_country, q_admin1 = remap

        # 5. QUALIFIED RESOLUTION (bound qualifier must NEVER be dropped!).
        if had_explicit_qual:
            return self._resolve_qualified(
                base_norm,
                q_country,
                q_admin1,
                qual_source or "hint",
                rewritten=rewritten,
            )

        # 6. UNQUALIFIED RESOLUTION.
        return self._resolve_unqualified(
            base_norm,
            sgrp=sgrp,
            raw_text=raw_text,
            year=yr,
            rewritten=rewritten,
        )

    def _resolve_qualified(
        self,
        base_norm: str,
        q_country: str | None,
        q_admin1: str | None,
        qual_source: str,
        *,
        rewritten: bool,
    ) -> tuple[str | None, str, float]:
        # 5a. Explicit qualified override (exact admin1 first, then country-only).
        bkeys = _norm_variants(base_norm)
        if q_country:
            if q_admin1:
                for bk in bkeys:
                    ov = self._qual_overrides.get((bk, q_country, q_admin1))
                    if ov:
                        return ov[0], f"{qual_source}_qualified", ov[1]
            for bk in bkeys:
                ov = self._qual_overrides.get((bk, q_country, None))
                if ov:
                    if not q_admin1 or self._matches_qualifier(self._info[ov[0]], q_country, q_admin1):
                        return ov[0], f"{qual_source}_qualified", ov[1]

        # 5b. Unambiguous exact alias, accepted ONLY if it matches the bound qualifier.
        alias = None
        for bk in bkeys:
            alias = self._exact_aliases.get(bk)
            if alias:
                break
        if alias and self._matches_qualifier(self._info[alias[0]], q_country, q_admin1):
            return alias[0], f"{qual_source}_qualified_alias", min(0.98, max(alias[2], 0.94))

        # 5c. Candidate lookup filtered strictly to (q_country, q_admin1).
        raw_cands = self._collect_candidates(base_norm)
        if not raw_cands:
            return None, "unresolved_qualifier", 0.0

        # Prefer exact (q_country, q_admin1) match.
        filtered = {
            pid: t
            for pid, t in raw_cands.items()
            if self._matches_qualifier(self._info[pid], q_country, q_admin1)
        }
        # If admin1 was set and gave 0 hits, allow fallback to country-only ONLY when:
        #   - q_admin1 was an explicit sub-national admin1 AND country is NOT UK/US/CA/AU
        #     (since in US/CA/AU/UK, e.g. "Swansea, TAS" or "Newhaven, SCT" or "Queenstown, ENG"
        #      must NEVER cross admin1 boundaries!).
        if not filtered and q_admin1 and q_country not in {"UNITED KINGDOM", "UNITED STATES", "CANADA", "AUSTRALIA"}:
            filtered = {
                pid: t
                for pid, t in raw_cands.items()
                if self._matches_qualifier(self._info[pid], q_country, None)
            }
        if not filtered:
            return None, "unresolved_qualifier", 0.0

        clusters = self._cluster_candidates(filtered)
        if len(clusters) == 1:
            rep, tier, _ = clusters[0]
            conf = 0.96 if tier <= 1 else (0.94 if tier <= 3 else 0.90)
            if rewritten:
                conf = min(conf, 0.91)
            return rep.port_id, f"{qual_source}_qualified", conf

        # Multiple clusters inside the same bound qualifier:
        # 1) If exactly 1 is a WPI port and all others are tiny GeoNames HBR/PRT with pop < 5000:
        wpi_clusters = [c for c in clusters if c[2]]
        if len(wpi_clusters) == 1:
            others = [c for c in clusters if not c[2]]
            if all(o[0].near_city_pop < 5000 and o[1] >= 2 for o in others):
                rep = wpi_clusters[0][0]
                return rep.port_id, f"{qual_source}_qualified_wpi", 0.93
        # 2) If exactly 1 cluster is an exact-name WPI match (tier 0) and others are stripped (tier >= 3):
        exact_wpi = [c for c in clusters if c[1] == 0]
        if len(exact_wpi) == 1 and all(c[1] >= 3 for c in clusters if c is not exact_wpi[0]):
            return exact_wpi[0][0].port_id, f"{qual_source}_qualified_exact", 0.93

        return None, "ambiguous_qualified", 0.0

    def _resolve_unqualified(
        self,
        base_norm: str,
        *,
        sgrp: str,
        raw_text: str,
        year: int | None,
        rewritten: bool,
    ) -> tuple[str | None, str, float]:
        bkeys = _norm_variants(base_norm)
        # 6a. Curated unambiguous alias (checked before generic lookup).
        alias = None
        for bk in bkeys:
            alias = self._exact_aliases.get(bk)
            if alias:
                break
        if alias:
            pid, method, conf = alias
            if rewritten and method != "alias_spelling":
                method = "alias_spelling"
                conf = min(conf, 0.91)
            return pid, method, conf

        # 6b. Explicit context-required homonyms (must not resolve bare).
        if any(bk in self._require_qual for bk in bkeys):
            # Special case: explicit context mention for GRAND HARBOUR (Malta/Gozo/Comino/Valletta).
            if base_norm == "GRAND HARBOUR" and raw_text:
                tu = raw_text.upper()
                if any(k in tu for k in ("MALTA", "VALLETTA", "GOZO", "COMINO")):
                    return "wpi_40330_268", "homonym_context", 0.90
            return None, "ambiguous_homonym", 0.0

        # 6c. Explicit homonym disambiguation rules (with veto checks).
        hrule = None
        for bk in bkeys:
            hrule = self._homonyms.get(bk)
            if hrule is not None:
                break
        if hrule is not None:
            max_yr = hrule.get("max_year")
            if max_yr is not None and year is not None and year > max_yr:
                return None, "ambiguous_homonym", 0.0
            choice = None
            is_default = False
            by_grp = hrule.get("by_group", {})
            if sgrp in by_grp:
                choice = by_grp[sgrp]
            elif "default" in hrule and hrule["default"] is not None:
                choice = hrule["default"]
                is_default = True
            if choice is None:
                return None, "ambiguous_homonym", 0.0
            pid, conf = choice
            tu = raw_text.upper()
            if tu:
                # Scope veto checks to passage clauses when present so shipyard/owner text
                # (e.g. "built in England", "built in Nova Scotia") cannot veto a voyage port.
                p_windows = [m.group(0).upper() for m in PASSAGE_CUE_RE.finditer(raw_text)]
                veto_haystack = " | ".join(p_windows) if p_windows else NON_PASSAGE_CLAUSE_RE.sub(" ", tu)
                vetoes = list(hrule.get("veto", ()))
                vetoes.extend(hrule.get("veto_by_group", {}).get(sgrp, ()))
                for kw in vetoes:
                    if kw and re.search(r"(?<![A-Z0-9])" + re.escape(kw) + r"(?![A-Z0-9])", veto_haystack):
                        return None, "ambiguous_homonym", 0.0
            method = "homonym_dominant" if is_default else "homonym_source_prior"
            if rewritten:
                conf = min(conf, 0.89)
            return pid, method, conf

        # 6d. General indexed lookup.
        raw_cands = self._collect_candidates(base_norm)
        if not raw_cands:
            return None, "unmatched", 0.0

        clusters = self._cluster_candidates(raw_cands)

        # Disambiguate a single exact WPI port (tier 0) against strictly lower-tier
        # stripped or GeoNames alternate-name-only entries (never overriding peer exact matches).
        if len(clusters) > 1:
            exact_wpi = [c for c in clusters if c[1] == 0 and c[2]]
            if len(exact_wpi) == 1:
                rep = exact_wpi[0][0]
                others = [c for c in clusters if c is not exact_wpi[0]]
                # 1) Single exact WPI alongside only GeoNames alternate names (tier 5, pop < 5000).
                if all((not o[2]) and o[1] == 5 and o[0].near_city_pop < 5000 for o in others):
                    if not self._has_competing_city(base_norm, rep, sgrp):
                        method = "homonym_dominant" if rep.size_rank >= 3 else "exact_wpi"
                        conf = 0.94 if rep.size_rank >= 3 else 0.92
                        if rewritten:
                            method, conf = "alias_spelling", min(conf, 0.90)
                        return rep.port_id, method, conf
                # 2) Single exact WPI (size_rank >= 2) alongside strictly lower-tier stripped/alt
                #    entries of strictly smaller rank (e.g. Rosario vs Puerto del Rosario, Doha vs Doha Harbor, Bar vs Bar Harbor).
                if rep.size_rank >= 2 and all(
                    o[1] >= 3
                    and o[0].size_rank < rep.size_rank
                    and not (o[2] and o[0].size_rank >= 3)
                    and not (o[1] <= 4 and o[0].near_city_pop >= 50000 and rep.size_rank <= 2)
                    for o in others
                ):
                    if not self._has_competing_city(base_norm, rep, sgrp):
                        conf = 0.92 if rep.size_rank >= 3 else 0.89
                        method = "alias_spelling" if rewritten else "homonym_dominant"
                        return rep.port_id, method, (min(conf, 0.90) if rewritten else conf)
                # 3) Single exact WPI alongside only a stripped terminal in the same country & admin1
                #    (e.g. Forcados vs Forcados Oil Terminal).
                if all(
                    o[1] >= 3
                    and o[0].canon_country == rep.canon_country
                    and rep.admin1
                    and o[0].admin1 == rep.admin1
                    and "TERMINAL" in o[0].name.upper()
                    and _approx_km(rep.lat, rep.lon, o[0].lat, o[0].lon) <= 60.0
                    for o in others
                ):
                    if not self._has_competing_city(base_norm, rep, sgrp):
                        method = "alias_spelling" if rewritten else "exact_wpi"
                        return rep.port_id, method, (0.90 if rewritten else 0.95)

        if len(clusters) != 1:
            return None, "ambiguous_homonym", 0.0

        rep, tier, _ = clusters[0]
        # Reject short GeoNames-only matches (< 4 chars).
        if rep.gazetteer == "GeoNames" and len(base_norm) < 4:
            return None, "ambiguous_short", 0.0
        # Reject generic "ANCHORAGE" / "SORT OF" hits in AU/NZ.
        if base_norm == "ANCHORAGE" and sgrp == "AU_NZ":
            return None, "rejected_non_port", 0.0
        # Competing populated-place collision guard.
        if self._has_competing_city(base_norm, rep, sgrp):
            return None, "ambiguous_city_collision", 0.0

        method_map = {
            0: ("exact_wpi", 0.98),
            1: ("exact_gn", 0.96),
            2: ("exact_gn", 0.93),
            3: ("stripped_wpi", 0.95),
            4: ("stripped_gn", 0.92),
            5: ("alt_gn", 0.88),
        }
        method, conf = method_map.get(tier, ("alt_gn", 0.86))
        if rep.port_id not in self._v1_ids:
            method = "exact_curated" if tier <= 2 else "alt_curated"
            conf = min(conf, 0.91)
        if rewritten:
            method = "alias_spelling"
            conf = min(conf, 0.90)
        return rep.port_id, method, conf
