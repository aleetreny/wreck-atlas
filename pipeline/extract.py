"""Extract supported mentions from narrative records. Never impute a port from proximity."""

import json
import re
import unicodedata
from collections import defaultdict

import pandas as pd

from pipeline.llm import VERSION
from pipeline.normalize import RAW, WORK, arc_iter, clean, year

FIELDS = [
    "origin_port",
    "destination_port",
    "year_built",
    "shipyard",
    "build_city",
    "owner",
    "propulsion_type",
    "engine_hp",
    "engine_hp_unit",
    "cause_primary",
    "cause_secondary",
    "attacking_vessel",
    "lives_lost",
    "cargo_category",
    "ppw_risk_proxy",
]
PORT = r"[A-ZÀ-Ž][A-ZÀ-Ž'’&\- /,]{1,68}?"
ROUTE = re.compile(
    r"\b(?:PASSAGE|EN[ -]?ROUTE|BOUND|VOYAGE|SAILED|SAILING)(?: WAS)?(?: FROM)? +("
    + PORT
    + r") +(?:BOUND +)?(?:FOR|TO) +("
    + PORT
    + r")(?=[.;:,(]|$| +(?:VIA|IN (?!FURNESS|MAKERFIELD)|WITH|WAS|WH[AIE]|CARRY|SANK|AND |UNDER|STRUCK|WHEN|LOADED|ON |AT |DURING|HAVING|CARGO|& |SHE |THEN ))"
)
# Narrative prose in state registers usually uses a departure verb rather than
# the telegraphic PASSAGE notation of a chart.
DEPARTURE = re.compile(
    r"\b(?:DEPARTED|LEFT|LEAVING|SAILING FROM|TRIP FROM|TRAVELLING FROM|STEAMING FROM|CARRYING [A-Z ]{2,24} FROM|CARGO OF [A-Z ]{2,24} FROM) +(?:FROM +)?("
    + PORT
    + r") +(?:BOUND +)?(?:TO|FOR) +("
    + PORT
    + r")"
    + r"(?=[.;:,(]|$| +(?:IN (?!FURNESS|MAKERFIELD)|WHEN|DURING|VIA|WITH|ON|WHILE|AND|AT|BUT|UNDER|WHERE|LOADED|CARRYING|HAVING|AFTER|BEFORE)\b)"
)
BAD_PORT = re.compile(
    r"\b(?:UNKNOWN|UNSPECIFIED|SEA|OFF|GROUND[S]?|FISHING|TRIALS|ORDER[S]?|HOME|WATER[S]?|DESTINATION|ANOTHER|PORTS|PATROL|TRAINING|DUTY|SHIP|SHE|THAT|THIS|AGAIN|CREW|PORT OF DEPARTURE|REPAIRS?|SAFETY|TOW|RETURN|RESCUE|BALLAST|POSITION|WRECK|CARGO|HARBOUR ENTRANCE|NORTH ATLANTIC)\b"
)
BUILD = re.compile(r"\bBUILT\b[^.;]{0,85}?\b((?:1[2-9]|20)\d{2})\b")
# A last comma may delimit a city. Earlier commas belong to the builder
# unless the legal designator already ended the name.
YARD = re.compile(
    r"\bBUILT\b(?:(?!\b(?:SUNK|TAKEN|CAPTURED|HIT|LOST|BOUGHT|ATTACKED|OWNED|SOLD|ACQUIRED|RAMMED|TORPEDOED)\b)[^.;]){0,38}?\bBY +([A-ZÀ-Ž0-9'’&() /\-,]{2,104}?)(?=[.;]|$| +(?:FOR |FITTED |POWERED |OWNED |DELIVERED |LAUNCHED |REBUILT |SOLD |WITH |BY |DURING |AS |IN \d))"
)
COMPANY_END = re.compile(
    r"\b(?:LTD|LIMITED|CO|CORP|INC|SONS?|BROS?|COMPANY|SHIPBUILDERS?|YARD|WORKS|SHIPBUILDING|WOLFF|GEMMELL?)$"
)
NON_CITY = re.compile(
    r"\b(?:TIME|OWNED|LOSS|LTD|LIMITED|CO|COMPANY|CORP|INC|SONS?|BROS?|ENGINE|BOILER|SHAFT|STEEL|IRON|CREW|TWO|HULL OF|STEAM|WORKS|TAKEN|OVER|SOLD|FITTED|LAUNCHED|HER|SINGLE|DOUBLE|ORIGINALLY|REBUILT|REPAIRED|LATER|MASTER|CAPTAIN|RENAMED|PROPULSION|SPEED|TONS|SCREW|POWERED|VESSEL|TRIPLE|ONE|THREE|FOUR|PASSAGE|MOTOR|DIESEL|HAD|WAS|HAS|WITH|AND|FOR|OF WHICH|COMPLETED|ORDER|BOUGHT|ENGINES|BOILERS|COMPOUND|DELIVERED|CONVERTED|WHILE|WHILST|OFF|TORPEDOED|AS|TO|IN|FROM|BAY OF|CARGO|SANK|ROUTE|SUNK|GROUND|COLLISION|WEATHER)\b"
)


def builder(raw):
    parts = [
        v.strip() for v in re.split(r",\s*| +AT +| +IN +", raw.strip(" ,")) if v.strip()
    ]
    if not parts:
        return None, None
    stop = next((i + 1 for i, t in enumerate(parts) if COMPANY_END.search(t)), None)
    if stop is None:
        if len(parts) == 1:
            return None, None
        stop = len(parts) - 1
    company = ", ".join(parts[:stop])
    if re.search(
        r"\b(?:OWNED|VESSEL|ENGINE|FITTED|SOLD|REBUILT|MACHINERY|LATER|WHILST|CAPTURED|STRUCK|ABANDONED|SHIFTED|WAS|SUNK|TORPEDOED|E-BOAT|SANK|CARGO|SPEED|BOARD)\b",
        company,
    ):
        return None, None
    city = parts[stop] if stop < len(parts) else ""
    if not re.fullmatch(r"[A-ZÀ-Ž'’ \-]{3,46}", city) or NON_CITY.search(city):
        city = None
    return company, city


OWNER = re.compile(
    r"\bOWNED (?:AT (?:THE )?TIME OF (?:HER )?LOSS )?BY ([^;()]{2,90}?)(?=\.(?: |$)|, (?:CAPTAIN|AND |BUILT)|$)"
)
HP = re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d{1,5}) *(NHP|IHP|BHP|SHP|HP|H\.P\.)\b")
ATTACK = re.compile(
    r"\b(?:TORPEDOED|SUNK|ATTACKED|SHELLED|BOMBED|CAPTURED) BY (?:THE )?(?:GERMAN )?(?:SUBMARINE |U-BOAT )?((?:U[BC]?|HMS|USS)[ -]?(?:\d{1,4}| [A-Z-]{3,25}))\b"
)
CAUSES = {
    "grounding": r"RAN (?:HARD )?AGROUND|GROUNDED|STRAND(?:ED|ING)|STRUCK (?:A |THE )?(?:REEF|ROCK|SHOAL|SANDBANK)|WENT ASHORE",
    "collision": r"COLLI(?:SION|DED)|RAMMED|R(?:AN|UN) DOWN (?:AND SUNK )?BY|STRUCK BY (?:SS|MV|HMS|ANOTHER)",
    "storm": r"STORM|GALE|TYPHOON|HURRICANE|BAD WEATHER|HEAVY WEATHER|H[E]?AVY SEAS|FOUL WEATHER|CYCLONE",
    "fire": r"CAUGHT FIRE|CAUGHT ALIGHT|FIRE BROKE OUT|ON FIRE|BURNT OUT|BURNED OUT|DESTROYED BY FIRE|FIRE ON BOARD",
    "mine": r"MINED|(?:HIT|STRUCK|STRIKING|EXPLODED|SUNK BY|DET[O]?NATED) (?:ON |BY )?(?:A |AN |FLOATING |GERMAN |ENEMY |CONTACT |MAGNETIC )*MINE|MINE EXPLOSION",
    "torpedo": r"TORPEDOED|STRUCK BY (?:A )?TORPEDO|SUNK BY (?:A )?TORPEDO",
    "air_attack": r"(?:BOMBED|ATTACKED|SUNK|DAMAGED|STRAFED) BY (?:AN? |GERMAN |BRITISH |ALLIED |ENEMY |JAPANESE |ITALIAN |US |RUSSIAN )*(?:AIRCRAFT|PLANE[S]?|BOMBER[S]?)|AIR (?:RAID|ATTACK)|AERIAL BOMB(?:ING)?",
    "gunfire": r"GUNFIRE|SHELLED|SHELL FIRE|GUN FIRE|BOMBARDMENT",
    "scuttled": r"SCUTTLED|DELIBERATELY SUNK|SUNK AS (?:A )?TARGET|SUNK FOR TARGET PRACTICE",
    "capsized": r"CAPSIZED|CAPSIZING|OVERTURNED",
    "flooding": r"SPRANG A LEAK|LEAK(?:ED|ING)?|FLOODING|TAKING (?:IN |ON )?WATER|TOOK (?:IN |ON )?WATER",
    "explosion": r"EXPLOSION|EXPLODED",
    "foundered": r"FOUNDERED|FOUNDERING",
    "artificial_reef": r"ARTIFICIAL REEF|SUNK AS (?:A )?REEF",
}
PROPULSION = {
    "turbine": r"TURBINES?",
    "steam": r"STEAM(?:ER|SHIP|SHIPS| POWERED)?|BOILERS?|(?:TRIPLE|QUADRUPLE|COMPOUND|DOUBLE) EXPANSION|COMPOUND ENGINE",
    "motor": r"DIESEL|OIL ENGINE|MOTOR (?:SHIP|VESSEL|ENGINE)|INTERNAL COMBUSTION",
    "sail": r"SAILING (?:SHIP|VESSEL|CRAFT)|UNDER SAIL|SAIL POWERED",
}
CARGO = {
    "petroleum": r"OIL|PETROL|KEROSENE|GASOLINE|DIESEL|FUEL|NAPHTHA",
    "coal": r"COAL|COKE|ANTHRACITE",
    "metals": r"IRON|STEEL|COPPER|LEAD|ORE|TIN|INGOTS?",
    "timber": r"TIMBER|LUMBER|WOOD|LOGS?|PIT PROPS",
    "food": r"GRAIN|WHEAT|FLOUR|SUGAR|FOOD|MAIZE|BARLEY|RICE|FISH|FRUIT|SALT|WINE",
    "ceramics": r"AMPHORA[E]?|CERAMICS|POTTERY",
    "ballast": r"BALLAST",
    "general": r"GENERAL|MIXED",
    "stone": r"MARBLE|STONE|GRANITE|SLATE",
}
QUANTITIES = {
    v: i
    for i, v in enumerate(
        "ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN FOURTEEN FIFTEEN SIXTEEN SEVENTEEN EIGHTEEN NINETEEN TWENTY".split()
    )
}
DEATH = re.compile(
    r"\b(\d{1,4}|"
    + "|".join(QUANTITIES)
    + r") (?:OF (?:THE )?CREW (?:OF \d+ )?|(?:CREW MEMBERS|MEN|PERSONS|LIVES|PEOPLE|CREW|SAILORS|PASSENGERS|HANDS) )?(?:WERE |WAS )?(?:LOST|DROWNED|KILLED|DIED|DEAD)\b"
)
CAUSE_PATTERNS = {k: re.compile(r"\b(?:" + v + r")\b") for k, v in CAUSES.items()}


def matches(text, patterns):
    for key, pattern in patterns.items():
        m = re.search(r"\b(?:" + pattern + r")\b", text)
        if m:
            return key, m[0]
    return None, None


def port(s):
    if not s:
        return None
    t = re.sub("^(?:FROM |THE )", "", s, flags=re.I).split(",")[0].strip(" -")
    if (
        t.upper() in {"NA", "N/A", "NIL", "NOT APPLICABLE", "UNK", "N K", "N.K."}
        or len(t) < 2
        or BAD_PORT.search(t)
        or re.search(r" (?:AND|&) ", t.upper())
        or t.startswith(("FOR ", "TO "))
    ):
        return None
    return t


def extract(r, reader=None):
    text = (clean(r.narrative) or "").upper()
    result = dict.fromkeys(FIELDS)
    spans = {}

    def put(k, v, s):
        if v is not None:
            result[k] = v
            spans[k] = s

    route = ROUTE.search(text) or DEPARTURE.search(text)
    if route:
        for i, k in enumerate(["origin_port", "destination_port"], 1):
            put(k, port(route[i]), route[0])
    built = BUILD.search(text)
    if built:
        y = year(built[1])
        if y and (pd.isna(r.year_sunk) or y <= r.year_sunk):
            put("year_built", y, built[0])
    # Company initials and legal suffixes can contain dots. A new sentence about
    # the owner or engine must never become part of the shipbuilder's address.
    construction = re.split(
        r"\. +(?=OWNED|ONE |TWO |THREE |FOUR |PASSAGE|TRIPLE|COMPOUND|MACHINERY|REPORTED|SINGLE |ON |SUNK|VESSEL)",
        text,
    )[0]
    yard = YARD.search(construction)
    if yard:
        company, city = builder(yard[1])
        put("shipyard", company, yard[0])
        put("build_city", city, yard[0])
    owner = OWNER.search(text)
    if owner:
        org = owner[1].strip().rstrip(".")
        # Drop a comma-separated address only after the organisation has
        # an explicit legal ending. Keep commas inside the name.
        org = re.split(
            r"(?<= LTD), |(?<= LIMITED), |(?<= CO), |(?<= INC), |(?<= CORP), ", org
        )[0]
        if len(org) >= 3:
            put("owner", org, owner[0])
    hp = HP.search(text)
    if hp:
        put("engine_hp", int(hp[1].replace(",", "")), hp[0])
        put("engine_hp_unit", hp[2], hp[0])
    prop, span = matches(text, PROPULSION)
    if not prop:
        designation = re.search(r"(?:^|[;:]\s*)(S/S|M/V|S/V) (?=[0-9,A-Z]|\x22)", text)
        if designation:
            prop = {"S/S": "steam", "M/V": "motor", "S/V": "sail"}[designation[1]]
            span = designation[1]
    if not prop:
        prop, span = matches((clean(r.ship_type) or "").upper(), PROPULSION)
        if prop:
            span = "ship_type:" + span
    put("propulsion_type", prop, span)
    possible = []
    for k, pat in CAUSE_PATTERNS.items():
        m = pat.search(text)
        if not m:
            continue
        if re.search(
            "(?:NOT |NO |NEVER |DID NOT |DENIED )$",
            text[max(0, m.start() - 16) : m.start()],
        ):
            continue
        priority = {
            "artificial_reef": -1,
            "foundered": 3,
            "explosion": 2,
            "capsized": 2,
            "flooding": 2,
            "storm": 1,
        }.get(k, 0)
        possible.append((priority, m.start(), k, m[0]))
    possible.sort()
    for name, (_, _, cause, span) in zip(
        ["cause_primary", "cause_secondary"], possible
    ):
        put(name, cause, span)
    atk = ATTACK.search(text)
    if atk:
        put("attacking_vessel", atk[1], atk[0])
    lost = next(
        (
            m
            for m in DEATH.finditer(text)
            if not re.search(
                r"(?:\d[./-]|(?:IN|ON|BUILT|OF|TONS|HMS|U) )$", text[: m.start()]
            )
            and not re.match(r"(?:1[0-9]{3}|20[0-2][0-9]) (?:WAS )?LOST$", m[0])
            and not re.search(
                r"^(?:\d{1,4}|ONE|TWO|THREE) (?:WAS )?LOST (?:ON|IN|AT|OFF|WHILST)",
                text[m.start() :],
            )
        ),
        None,
    )
    saved = re.search(
        r"\b(?:NO (?:LOSS OF LIFE|LIVES LOST|CASUALTIES)|ALL (?:HANDS |CREW )?(?:SAVED|SURVIVED|RESCUED))\b",
        text,
    )
    # Avoid silently counting only the last component of a casualty list.
    total = re.search(
        r"\b(?P<master>(?:THE )?MASTER(?:, | AND | & ))?(?P<crew>\d{1,3}|"
        + "|".join(QUANTITIES)
        + ") (?:CREW(?: MEMBERS)?|MEN)"
        r"(?P<extra>(?:, | AND | & )\d{1,3} (?:PASSENGERS?|GUNNERS?|OFFICERS?|SAILORS?)){0,1}"
        r" (?:WERE )?(?:LOST|KILLED|DROWNED|DIED|PERISHED)\b",
        text,
    )
    if (
        total
        and (total["master"] or total["extra"])
        and (not lost or total.start() <= lost.start())
    ):
        put(
            "lives_lost",
            (
                int(total["crew"])
                if total["crew"].isdigit()
                else QUANTITIES[total["crew"]]
            )
            + int(bool(total["master"]))
            + (int(re.search(r"\d+", total["extra"])[0]) if total["extra"] else 0),
            total[0],
        )
    elif lost and re.search(
        r"\b(?:MASTER|CREW|GUNNERS?|OFFICERS?|MEN|PASSENGERS?) *(?:AND|&|,) *$",
        text[: lost.start()],
    ):
        pass
    elif lost:
        put(
            "lives_lost",
            int(lost[1]) if lost[1].isdigit() else QUANTITIES[lost[1]],
            lost[0],
        )
    elif saved:
        put("lives_lost", 0, saved[0])
    cargo = clean(r.cargo)
    cargo_text = re.search(
        r"\b(?:CARGO(?: OF)?|CARRYING|LADEN WITH|IN BALLAST)\b[^.;]{0,110}", text
    )
    typ, span = matches(
        cargo.upper() if cargo else cargo_text[0] if cargo_text else "", CARGO
    )
    put("cargo_category", typ, ("cargo:" if cargo else "") + str(span))
    is_tanker = "TANKER" in (clean(r.ship_type) or "").upper()
    manifest_tanker = re.search(
        r"(?:^|[;:]\s*|\bNO\.?\s*\d+[, ]+)(?:OIL |STEAM |MOTOR )?TANKER[,; ]+\d[\d,]*\s*(?:GRT|GT|NT)\b",
        text,
    )
    large = (
        not pd.isna(r.tonnage)
        and r.tonnage >= 400
        and str(r.tonnage_type).lower() == "gross"
    )
    if typ == "petroleum" or is_tanker:
        put("ppw_risk_proxy", "oil_cargo_or_tanker", "cargo_category|ship_type")
    elif manifest_tanker:
        put("ppw_risk_proxy", "oil_cargo_or_tanker", manifest_tanker[0])
    elif (
        large
        and prop in ("motor", "steam", "turbine")
        and pd.notna(r.year_sunk)
        and r.year_sunk >= 1900
    ):
        put(
            "ppw_risk_proxy",
            "powered_gross_400_plus",
            "tonnage|tonnage_type|propulsion_type|year_sunk",
        )
    # Keep the model independent. A grounded second reading can supply a missed port pair
    # only where both mentions and a direction marker occur in the source in that order.
    agreement = {}
    if reader:
        for k, v in reader.items():
            if v is not None or result[k] is not None:
                agreement[k] = str(v).upper() == str(result[k]).upper()
        if not route and reader["origin_port"] and reader["destination_port"]:
            a, b = [
                port(reader[k].upper()) for k in ("origin_port", "destination_port")
            ]
            if a and b and a != b and a in text and b in text:
                m = re.search(
                    r"\b(?:FROM|PASSAGE|BOUND|SAILING|EN ROUTE) +"
                    + re.escape(a)
                    + r" +(?:TO|FOR) +"
                    + re.escape(b)
                    + r"\b",
                    text,
                )
                if m:
                    put("origin_port", a, m[0])
                    put("destination_port", b, m[0])
    result["evidence"] = json.dumps(spans, ensure_ascii=False, sort_keys=True)
    result["crosscheck"] = json.dumps(agreement, sort_keys=True) if reader else None
    return result


def normport(s):
    s = unicodedata.normalize("NFKD", s.upper()).encode("ascii", "ignore").decode()
    return " ".join(re.sub("[^A-Z0-9]+", " ", s).split())


def ports():
    values = []
    lookup = defaultdict(set)
    for oid, r, g in arc_iter(RAW / "ports"):
        num = r["World_Port_Index_Number"]
        pid = f"wpi_{num}_{oid}"
        values.append(
            dict(
                port_id=pid,
                wpi=num,
                name=r["Main_Port_Name"],
                country=r["Country_Code"],
                locode=clean(r["UN_LOCODE"]),
                lat=g["y"],
                lon=g["x"],
            )
        )
        for k in ("Main_Port_Name", "Alternate_Port_Name"):
            if not clean(r[k]):
                continue
            for alias in r[k].split(";"):
                short = re.sub(
                    r"^(?:Port Of |Puerto De |Port De |Rade De )",
                    "",
                    alias.strip(),
                    flags=re.I,
                )
                candidates = [alias, short]
                if r[k] == "New York City":
                    candidates.append("New York")
                if r[k] == "Mumbai (Bombay)":
                    candidates.extend(["Mumbai", "Bombay"])
                if r[k] == "Kingston Upon Hull":
                    candidates.append("Hull")
                if r[k] == "Jakarta":
                    candidates.append("Batavia (Jakarta)")
                if r[k] == "Genova":
                    candidates.append("Genoa")
                if r[k] == "Piraievs":
                    candidates.append("Piraeus")
                for t in candidates:
                    lookup[normport(t)].add(pid)
    from pipeline.gazetteer import matches as match_ports

    blocked = {
        "NEWCASTLE",
        "VICTORIA",
        "SAINT JOHN",
        "ST JOHN",
        "KINGSTON",
        "GEORGETOWN",
        "SAN JOSE",
        "ALEXANDRIA",
        "COLUMBIA",
        "PORTLAND",
        "KINGSTOWN",
        "HULL",
        "DUNKIRK",
        "BATAVIA",
        "WARKWORTH",
        "RAMSAY",
        "PORT STEPHENS",
        "KEIL",
        "DUNGENESS",
        "SHIELDS",
        "CHANNEL ISLANDS",
        "JERSEY",
        "MALTA",
        "WALES",
        "PENANG",
        "NEWHAVEN",
    }
    return match_ports(pd.DataFrame(values), lookup, blocked)


DEFAULT_COUNTRY = {
    "ENGLAND": "UNITED KINGDOM",
    "SCOTLAND": "UNITED KINGDOM",
    "WALES": "UNITED KINGDOM",
    "NSW": "AUSTRALIA",
    "N S W": "AUSTRALIA",
    "NEW SOUTH WALES": "AUSTRALIA",
    "QUEENSLAND": "AUSTRALIA",
    "VIC": "AUSTRALIA",
    "UNITED STATES OF AMERICA": "UNITED STATES",
    "UK": "UNITED KINGDOM",
    "QUEBEC": "CANADA",
    "NEWFOUNDLAND": "CANADA",
    "PRINCE EDWARD ISLAND": "CANADA",
    "NEWFOUNDLAND AND LABRADOR": "CANADA",
    "QLD": "AUSTRALIA",
    "SOUTH AUSTRALIA": "AUSTRALIA",
    "WESTERN AUSTRALIA": "AUSTRALIA",
    "TASMANIA": "AUSTRALIA",
    "NOVA SCOTIA": "CANADA",
    "NEW BRUNSWICK": "CANADA",
    "BRITISH COLUMBIA": "CANADA",
    "USA": "UNITED STATES",
    "U S A": "UNITED STATES",
}


def regional_fields(r, result, by_country):
    if r.source not in ("NS", "WAM", "HELCOM", "RAA", "AUCHD"):
        return
    evidence = json.loads(result["evidence"])
    if r.source in {"AUCHD", "NS", "WAM"}:
        for k, value in [
            ("owner", r.official_owner),
            ("shipyard", r.official_yard),
            ("build_city", r.official_city),
            ("engine_hp", r.official_hp),
            ("lives_lost", r.official_deaths),
        ]:
            if pd.isna(value) or str(value).strip().upper() in {
                "NA",
                "NOT APPLICABLE",
                "NIL",
            }:
                continue
            if k in ["engine_hp", "lives_lost"]:
                if (
                    not float(value).is_integer()
                    or value < 0
                    or value > 500000
                    or (k == "engine_hp" and value == 0)
                ):
                    continue
                value = int(value)
            result[k] = value
            evidence[k] = r.source + ":" + k
            if k == "engine_hp":
                result["engine_hp_unit"] = "HP (individual)"
                evidence["engine_hp_unit"] = "AUCHD:Individual horsepower"
        prop, _ = matches((clean(r.engine_hint) or "").upper(), PROPULSION)
        if r.source == "AUCHD":
            code = (clean(r.engine_hint) or "").split(" ", 1)[0].upper()
            prop = {
                "TRPLEXPN": "steam",
                "COMPOUND": "steam",
                "QDRPEXPN": "steam",
                "DIESEL": "motor",
                "STMTRBNE": "turbine",
            }.get(code, prop)
            if code == "REMOVED":
                prop = None
        if prop:
            evidence["propulsion_type"] = r.source + ":propulsion"
            result["propulsion_type"] = prop
    built = year(r.structured_built)
    if built and built >= 500 and (pd.isna(r.year_sunk) or built <= r.year_sunk):
        result["year_built"] = built
        evidence["year_built"] = "source:year_built"
    if r.source in ("NS", "WAM", "AUCHD") and (
        clean(r.origin_hint) or clean(r.destination_hint)
    ):
        # A one-sided structured record must not be spliced with another voyage.
        for slot in ["origin", "destination"]:
            raw = clean(getattr(r, slot + "_hint"))
            k = slot + "_port"
            result[k] = result[slot + "_id"] = None
            evidence.pop(k, None)
            if (
                not raw
                or raw.upper() in {"NA", "N/A", "NIL", "NOT APPLICABLE"}
                or re.search(
                    r"\?|\b(?:UNKNOWN|VARIOUS|HULK|ORDER[S]?|UNSPECIFIED|LOCAL|NOT KNOWN|FISHING)\b",
                    raw,
                    re.I,
                )
            ):
                continue
            city = port(raw.upper())
            if not city:
                continue
            result[k] = city
            evidence[k] = "source:" + k
            if "," in raw:
                country = normport(raw.split(",")[-1])
                match = by_country.get(
                    (normport(city), DEFAULT_COUNTRY.get(country, country))
                )
                # Do not drop a country qualifier to force a modern match.
                result[slot + "_id"] = match if match else False
    hint = clean(r.cause_hint)
    text = (hint or "").upper()
    if r.source == "RAA":
        text = (clean(r.narrative) or "").upper()
    options = {
        **CAUSES,
        "grounding": CAUSES["grounding"]
        + r"|GRUNDSTÖTNING|GRUNDSTÖTTE|GICK PÅ GRUND|STRANDNING",
        "collision": CAUSES["collision"] + r"|KOLLISION|KOLLIDERADE",
        "fire": CAUSES["fire"] + r"|BURNT|BRAND|BRANN|FIRE",
        "storm": CAUSES["storm"] + r"|STRESS OF WEATHER|STORMEN",
        "capsized": CAUSES["capsized"] + r"|KANTRING|KANTRADE",
        "flooding": CAUSES["flooding"] + r"|LÄCK|LÄCKA",
        "mine": CAUSES["mine"] + r"|MIIN|MINSPRÄNGNING",
        "torpedo": CAUSES["torpedo"] + r"|TORPEDERAD|TORPEDERADES",
    }
    hits = [k for k, v in options.items() if re.search(r"\b(?:" + v + r")\b", text)]
    if hits:
        for k in ["cause_primary", "cause_secondary"]:
            result[k] = None
            evidence.pop(k, None)
        for k, val in zip(["cause_primary", "cause_secondary"], hits):
            result[k] = val
            evidence[k] = "source:cause_loss" if hint else "source:description"
    result["evidence"] = json.dumps(evidence, sort_keys=True)


def process():
    index = pd.read_parquet(WORK / "text_index.parquet").set_index("rid").text_hash
    responses = {}
    log = WORK / f"reader-{VERSION}.jsonl"
    if log.exists():
        for line in log.open():
            if not line.endswith("\n"):
                break
            obj = json.loads(line)
            if obj.get("fields"):
                responses[obj["hash"]] = obj["fields"]
    gaz, lookup, by_country = ports()
    d = pd.read_parquet(WORK / "observations.parquet")
    out = []
    for r in d.itertuples():
        if str(r.exclusion) == "third_party":
            continue
        if (
            pd.isna(r.narrative)
            and pd.isna(r.cargo)
            and pd.isna(r.ship_type)
            and pd.isna(getattr(r, "structured_built", None))
            and not clean(r.origin_hint)
            and not clean(r.destination_hint)
            and r.source != "AUCHD"
        ):
            continue
        fields = extract(r, responses.get(index.get(r.rid)))
        regional_fields(r, fields, by_country)
        for slot in ["origin", "destination"]:
            v = fields[slot + "_port"]
            fixed = fields.get(slot + "_id")
            fields[slot + "_id"] = (
                (fixed or None)
                if fixed is not None
                else (lookup.get(normport(v)) if v else None)
            )
        out.append(dict(rid=r.rid, **fields))
    result = pd.DataFrame(out)
    # The dictionary is independent of narrative selection. In particular, a
    # share-alike record must never determine membership in this core table.
    if not gaz.port_id.is_unique:
        raise ValueError("Non-unique port identifier")
    gaz.to_parquet(WORK / "ports.parquet", index=False)
    for k in ["engine_hp", "year_built", "lives_lost"]:
        result[k] = result[k].astype("Int32")
    result.to_parquet(WORK / "fields.parquet", index=False, compression="zstd")
    print(result.count().to_dict())


if __name__ == "__main__":
    process()
