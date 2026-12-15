"""Field-level acceptance for multilingual LLM proposals. Never trust a bare number."""

import re

from pipeline import extract
from pipeline.cloud.language import FLOAT, INT, TEXT

UNKNOWN = re.compile(
    r"^(?:\W*|\?+|nil|none|inconnu[e]?|desconocid[oa]|n/a|unknown|not (?:known|recorded|stated|specified)|unspecified|unidentified|n k|na|null|n\.?k\.?|various|n\.a\.|0|vessel|ship)$",
    re.I,
)
LOC = re.compile(
    r"(?:\d{1,3}[°º]|\b\d{1,3}\.\d{4,}\b|\b\d{1,3}[- :]\d\d(?:\.\d+|[- :]\d\d)\s*[NESW]\b|https?://|www\.|[<>]|wrecksite\.eu|uboat\.net|\bGMWD\b)",
    re.I,
)
LOSS = r"\b(?:lost|sank|sunk|sinking|wrecked|wreck of|torpedoed|stranded|foundered|scuttled|grounded|capsized|collision|mined|naufrag\w*|naufrágio|hundid\w*|sænket|förlist\w*|forlis\w*|zonk|vergaan|coul[ée]\w*|sombr[ée]\w*|verging|untergegangen|förl[io]\w*|沈没)\b"
DATE_CONTEXT = r"\b(?:survey\w*|reported|report|inspected|charted|locat\w+|found|detect\w*|discover\w*|dived?|recorded|noted|observed|built|launched|constructed|amended)\b"
CONTEXT = {
    "year_built": r"built|launch\w*|construct\w*|construit\w*|byg[gdt]\w*|bouw\w*|gebouwd|färdigställd|造船",
    "engine_hp": r"bhp|ihp|shp|nhp|hp|h\.p\.|horsepower",
    "tonnage": r"tons?|tonnes?|tonnage|[gnd]rt|[gn]t|gross|tonnel\w*|brt",
    "length_m": r"metres?|m[èe]tres?|m\b|length|längd|lengte",
    "crew_count": r"crew|besättning\w*|équipage|tripulación|bemanning|personer",
    "survivors": r"surviv\w*|saved|rescued|sauvé\w*|överlev\w*|rädd\w*",
    "lives_lost": r"lives|men|crew|dead|death\w*|killed|lost|drowned|perish\w*|mort\w*|péri|omkom\w*|omgekomen|disparu\w*| погиб\w*",
}
EXTRA_CAUSE = {
    "torpedo": r"torped\w*|torpill\w*",
    "storm": r"storm\w*|heavy weather|tempête|tempor[aá]l|orkan|gale",
    "collision": r"abordage|collision|kollisi\w*|aanvaring|kollider\w*",
    "grounding": r"échou\w*|échouage|stranding|strandad|strandade|gestrand|vastgelopen|grundstöt\w*|gick på grund",
    "fire": r"burnt|caught fire|incend\w*|brand|brann|burned",
    "mine": r"mined|mine|mina|minspräng\w*",
    "scuttled": r"sabord\w*|scuttl\w*",
    "capsized": r"chavir\w*|kantrad\w*|kapseiz\w*",
    "explosion": r"explod\w*|explosion",
    "foundered": r"foundered|sombr[ée]\w*",
}
CAUSES = {
    k: re.compile(r"\b(?:" + v + "|" + EXTRA_CAUSE.get(k, r"(?!)") + r")\b", re.I)
    for k, v in extract.CAUSES.items()
}
DRIVE = {
    "steam": r"steam\w*|vapeur|s/s|s\.s\.|ång\w*|stoom\w*|boiler\w*|expansion|damp\w*",
    "motor": r"motor\w*|diesel|m/v|m\.v\.|oil engine",
    "sail": r"sail\w*|brig|barq\w*|schooner|ketch|sloop|zeil\w*|segel\w*|voilier",
    "turbine": r"turbine\w*",
}
PROXY = {
    "oil_cargo": r"\b(?:crude oil|oil|petroleum|kerosene|gasoline|petrol|fuel oil)\b",
    "tanker": r"\b(?:tanker|pétrolier|tankship|tankfartyg)\b",
    "fuel_reported": r"\b(?:fuel|diesel oil|bunker oil|gasoline)\b",
}


def textval(v, n=150):
    if not isinstance(v, str):
        return None
    v = " ".join(v.split())
    if not (2 <= len(v) <= n) or UNKNOWN.fullmatch(v) or LOC.search(v):
        return None
    return v


def verbatim(v, t, n=150):
    value = textval(v, n)
    if not value:
        return None
    # Keep the exact case and spelling from the source, not the model.
    m = re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", t, re.I)
    return m[0] if m else None


def valid_number(k, v, t):
    if type(v) not in (int, float) or (k in INT and type(v) != int):
        return
    if v == 0:
        if k == "lives_lost":
            return re.search(
                r"\b(?:no (?:loss of life|lives (?:were )?lost|casualties|deaths)|all (?:crew |hands )?(?:saved|rescued|survived))\b",
                t,
                re.I,
            )
        return
    if k.startswith("year_"):
        if not (-5000 <= v <= 2026 if k == "year_sunk" else 1000 <= v <= 2026):
            return
    elif (
        not 0 < v <= dict(length_m=500, tonnage=800000, engine_hp=500000).get(k, 20000)
    ):
        return
    digits = str(abs(v)).removesuffix(".0")
    pat = rf"(?<![\d.]){re.escape(digits)}(?!\d|[.]\d)"
    for m in re.finditer(pat, t):
        a = t[max(0, m.start() - 58) : m.start()]
        b = t[m.end() : m.end() + 58]
        span = a + m[0] + b
        if k == "year_sunk":
            bce = re.match(r"^\s*(?:B\.?C\.?(?:E\.?)?|a\.\s*C\.?)(?!\w)", b, re.I)
            if (v < 0) != bool(bce):
                continue
            # Avoid turning a measurement or number of people into an early date.
            if abs(v) < 1000 and not (
                bce
                or re.match(r"^\s*(?:AD|CE)\b", b, re.I)
                or re.search(r"\b(?:in|year|AD|CE|anno|en|im)\s*$", a, re.I)
            ):
                continue
            if re.match(
                r"^\s*(?:m|men|people|crew|passengers?|ft|fms?|fathoms?|ftm[s]?|metres?|meters?|tonnes?|t|hp)\b",
                b,
                re.I,
            ):
                continue
            if re.search(DATE_CONTEXT, span, re.I):
                continue
            if re.search(LOSS, span, re.I):
                return re.search(re.escape(span), t)
        else:
            if k == "length_m":
                if not re.match(r"^\s*(?:meters?|m[èe]tres?|m)\b", b, re.I):
                    continue
                before = re.search(
                    r"\b(?:length|longueur|loa|lengte|längd|longitud|l\.o\.a\.)\s*(?:of|about|approx\.?|overall|[=:\-])?\s*$",
                    a,
                    re.I,
                )
                after = re.match(
                    r"^\s*(?:meters?|m[èe]tres?|m)\s*(?:in\s+)?(?:long|length|de long|lang|lång|de eslora)\b",
                    b,
                    re.I,
                )
                if not (before or after):
                    continue
            if (
                k in ("crew_count", "lives_lost", "survivors")
                and v > 1800
                and v <= 2026
            ):
                continue
            local = a[-30:] + m[0] + b[:30]
            if k == "year_built" and not re.search(
                r"(?:built|launch\w*|construct\w*|byg[gdt]\w*|bouw\w*|gebouwd)[^\d]{0,24}$",
                a,
                re.I,
            ):
                continue
            if k == "lives_lost":
                after = re.match(
                    r"^\s*(?:of (?:the )?)?(?:(?:crew(?: members)?|lives|men|hands|sailors|people|passengers|persons)\s+)?(?:(?:were|was)\s+)?(?:killed|lost|drown\w*|died|dead|omkom\w*|perish\w*|mort\w*|deaths?)\b",
                    b,
                    re.I,
                )
                before = re.search(
                    r"\b(?:killing|killed|deaths?|loss of|omkom|drowned)\s*[:=]?\s*$",
                    a,
                    re.I,
                )
                if not after and not (
                    before
                    and not re.search(
                        r"\b(?:rescued|saved|survived|injured|wounded)\b", b[:22], re.I
                    )
                ):
                    continue
            if re.search(r"\b(?:" + CONTEXT[k] + ")", local, re.I):
                return re.search(re.escape(local), t)


def named_event(s):
    # A generic sea state, survey code or point of the compass is not a named event.
    return bool(
        re.search(
            r"\b(?:battle of|operation|convoy|great storm of|cyclone|hurricane|typhoon|tropical storm|tempête|orkan|huracán)\s+(?!in\b|of\b|at\b|on\b|off\b|winds?\b|force\b)[\w'-]{2,}|\b(?:WWI{1,2}|world war (?:I{1,2}|one|two|1|2)|(?:first|second) world war|[\w'-]+ hurricane of (?:1|2)\d{3})\b",
            s,
            re.I,
        )
    )


def named_vessel(s):
    if re.search(
        r"\b(?:aircraft|bomber\w*|planes?|air force|luftwaffe|navy|fighter\w*|aeroplane\w*)\b",
        s,
        re.I,
    ):
        return False
    if re.search(r"\b(?:U[BC]?|E|S)[ -]?\d{1,4}\b", s, re.I):
        return True
    return not re.fullmatch(
        r"(?:(?:the|an?|unknown|unidentified|enemy|japanese|british|american|french|german|italian|russian|us|allied|dutch|naval|u|e|torpedo|merchant|armed|auxiliary|sailing|surface|motor|patrol|submarine|raider|privateer|destroyer|warship|cruiser|ship|boat|vessel|craft|boats|submarines|ships|destroyers)[ .-]*)+",
        s,
        re.I,
    )


def validate(obj, t):
    if not isinstance(obj, dict) or set(obj) - set(
        TEXT + INT + FLOAT + ["confidence", "intermediate_ports"]
    ):
        raise ValueError("Invalid generated keys")
    t = " ".join(t.split())
    out = {}
    support = {}
    for k, v in obj.items():
        val = span = None
        if k in INT or k in FLOAT:
            m = valid_number(k, v, t)
            if m:
                val, span = v, m[0]
        elif k == "confidence":
            if type(v) in (int, float) and 0 <= v <= 1:
                out[k] = float(v)
        elif k == "intermediate_ports":
            if isinstance(v, list):
                found = [item for name in v if (item := verbatim(name, t, 72))]
                if found:
                    val, span = found, " | ".join(found)
        elif k == "evidence":
            v = textval(v, 250)
            if v and v.casefold() in t.casefold():
                out["quote"] = v
        elif k == "concise_summary_en":
            v = textval(v, 225)
            if v and all(
                re.search(r"(?<!\d)" + num + r"(?!\d)", t)
                for num in re.findall(r"\d+", v)
            ):
                out[k] = v
        elif k.startswith("cause_"):
            m = CAUSES[v].search(t) if isinstance(v, str) and v in CAUSES else None
            if m:
                val, span = v, m[0]
        elif k in ("propulsion_type", "ppw_risk_proxy"):
            lex = DRIVE if k == "propulsion_type" else PROXY
            m = (
                re.search(r"\b(?:" + lex[v] + r")\b", t, re.I)
                if isinstance(v, str) and v in lex
                else None
            )
            if m:
                val, span = v, m[0]
        else:
            val = span = verbatim(v, t, 220 if k == "historical_significance" else 125)
            if k == "event_or_storm_name" and val and not named_event(val):
                val = None
            if k == "attacking_vessel" and val and not named_vessel(val):
                val = None
            if k.endswith("_port") and val:
                val = extract.port(val.upper())
                if val and re.search(
                    r"\b(?:UNKNOWN|UNSPECIFIED|VARIOUS|LOCAL|NOT KNOWN|ORDERS|POSSIBLY)\b",
                    val,
                ):
                    val = None
        if val is not None:
            out[k] = val
            support[k] = span
    if out.get("cause_secondary") and not out.get("cause_primary"):
        out["cause_primary"] = out.pop("cause_secondary")
        support["cause_primary"] = support.pop("cause_secondary")
    if not out.get("quote") or not support or out.get("confidence", 0) < 0.75:
        out.pop("concise_summary_en", None)
    if out.get("crew_count") and out.get("survivors", 0) > out["crew_count"]:
        out.pop("crew_count")
        support.pop("crew_count")
    if support and "confidence" not in out:
        # Retain no uncalibrated model assertions. Native catalogue values and explicit
        # rule extractions remain available via the independent extraction path.
        return {"spans": {}}
    if support and "quote" not in out:
        for literal in support.values():
            if literal in t and not LOC.search(literal):
                out["quote"] = literal[:200]
                break
    if support and "quote" not in out:
        return {"spans": {}}
    out["spans"] = support
    return out
