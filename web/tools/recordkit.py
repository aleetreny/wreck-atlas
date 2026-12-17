"""Record helpers shared by the world atlas build: display names, loss dates, vessel classes,
causes and plain-text excerpts. Taken over from the plate I builder (Ireland), unchanged."""
from __future__ import annotations

import math
import re

from textkit import clean_space, split_sentences

# ---------------------------------------------------------------- names, dates, classes
PREFIXES = ["HMS", "HMT", "HMY", "HMCS", "HMAS", "RMS", "SS", "MV", "MS", "TSS", "PS", "SV", "USS",
            "ML", "HMD", "HMSM", "FV", "MFV", "SY", "LE", "RNLB"]
SMALL = {"of", "the", "de", "la", "del", "le", "les", "van", "von", "der", "du", "y", "and", "en", "di", "da"}
ROMAN = re.compile(r"^(?=[IVXLC]+$)C{0,3}(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")
QUALIFIER = re.compile(r"\s*\((?:possibly|probably|poss\.?|prob\.?|\?)\)\s*$|\s+\?$", re.I)


def title_word(w, first):
    if not w:
        return w
    u = w.upper()
    if u in PREFIXES or ROMAN.match(u) or re.match(r"^U[BC]?-?\d+$", u) or re.match(r"^[A-Z]\.$", u):
        return u
    if any(ch.isdigit() for ch in w):
        return u
    low = w.lower()
    if not first and low in SMALL:
        return low
    parts = re.split(r"([-'’])", low)
    return "".join(p[:1].upper() + p[1:] if i % 2 == 0 else p for i, p in enumerate(parts))


def display_name(raw: str):
    name = clean_space(raw)
    name = re.sub(r"\s*\(\+\s*\d{1,4}\??\)\s*$", "", name)      # MaSS adds the year of loss: "Gier (+1799)"
    questionable = bool(QUALIFIER.search(name))
    name = QUALIFIER.sub("", name).strip()
    m = re.match(r"^(.*?)\s*\(([A-Za-z]{1,5})\)$", name)
    prefix = ""
    if m and m.group(2).upper() in PREFIXES:
        name, prefix = m.group(1).strip(), m.group(2).upper()
    letters = [c for c in name if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8:
        words = name.split(" ")
        name = " ".join(title_word(w, i == 0) for i, w in enumerate(words))
    if prefix in ("SV",):
        prefix = ""
    if prefix and not name.upper().startswith(prefix + " "):
        name = f"{prefix} {name}"
    return name, questionable


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def parse_date(raw, year):
    """Return a display string for the loss date, never contradicting the filter year."""
    if not raw:
        return (str(year) if year is not None else None), None
    s = str(raw).strip()
    circa = s.lower().startswith(("circa", "c.", "ca"))
    s2 = re.sub(r"^(circa|ca\.?|c\.)\s*", "", s, flags=re.I)
    y = mo = d = None
    if re.fullmatch(r"\d{8}", s2):
        y, mo, d = int(s2[:4]), int(s2[4:6]), int(s2[6:])
    elif m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{3,4})", s2):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    elif m := re.fullmatch(r"(\d{1,2})/(\d{3,4})", s2):
        mo, y = int(m.group(1)), int(m.group(2))
    elif m := re.fullmatch(r"(\d{3,4})", s2):
        y = int(m.group(1))
    elif m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s2):
        y, mo, d = (int(g) for g in m.groups())
    if y is None or (year is not None and y != year):
        return (str(year) if year is not None else None), None
    iso = None
    if mo and 1 <= mo <= 12:
        if d and 1 <= d <= 31:
            txt = f"{MONTHS[mo - 1]} {d}, {y}"
            iso = f"{y:04d}-{mo:02d}-{d:02d}"
        else:
            txt = f"{MONTHS[mo - 1]} {y}"
    else:
        txt = str(y)
    if circa:
        txt = "c. " + txt
    return txt, iso


def vessel_class(vtype, stype, prop, name):
    t = " ".join(x for x in (vtype, stype) if x).lower()
    p = (prop or "").lower()
    has = lambda *ks: any(k in t for k in ks)  # noqa: E731
    if has("unknown", "wreck, non", "obstruction", "debris", "logboat", "dugout", "currach", "raft"):
        return "unknown"
    steam = p in ("steam", "motor", "turbine", "diesel") or has(
        "steam", "motor", "trawler", "drifter", "tanker", "liner", "submarine", "tug", "ferry",
        "dredger", "collier", "carrier", "destroyer", "cruiser", "corvette", "minesweeper", "trawl",
        "paddle", "screw", "coaster", "landing craft", "torpedo", "u-boat", "hopper", "lightship",
        "patrol", "battleship", "drifter", "turbine", "diesel", "ferry", "bulk")
    sail_kw = has("barque", "bark", "brig", "schooner", "ketch", "smack", "sloop", "cutter", "yawl",
                  "lugger", "full-rigged", "full rigged", "clipper", "galleon", "galley", "man o",
                  "east indiaman", "sailing", "sail", "snow", "hooker", "nobby", "jacht", "fluyt", "carrack",
                  "frigate", "ship of the line", "pinnace", "hulk", "nao", "urca", "zabra", "patache")
    if steam and (p == "sail" or has("auxiliary", "steam barque", "steam schooner", "(schooner)")):
        return "motorsail"
    if steam and not has("sailing"):
        return "motor"
    if p == "sail" or sail_kw:
        if has("barque", "bark"):
            return "barque"
        if has("brigantine", "brig", "snow"):
            return "brig"
        if has("schooner", "ketch", "smack", "sloop", "cutter", "yawl", "lugger", "hooker", "nobby", "dandy"):
            return "schooner"
        if has("full-rigged", "full rigged", "clipper", "galleon", "man o", "east indiaman", "frigate",
               "ship of the line", "carrack", "nao", "urca", "jacht", "fluyt"):
            return "ship"
        return "sail"
    return "unknown"


CAUSES = {
    "storm": "Storm", "grounding": "Stranded", "collision": "Collision", "torpedo": "Torpedoed",
    "mine": "Mined", "scuttled": "Scuttled", "gunfire": "Gunfire", "air_attack": "Air attack",
    "foundered": "Foundered", "fire": "Fire", "explosion": "Explosion", "fog": "Fog",
    "abandoned": "Abandoned", "capsized": "Capsized", "structural_failure": "Structural failure",
    "ice": "Ice", "leak": "Sprang a leak", "war_loss": "War loss", "sabotage": "Sabotage",
    "wrecked": "Wrecked", "sunk": "Sunk",
}


def tidy(v):
    if v is None:
        return None
    if isinstance(v, float):
        if math.isnan(v):
            return None
        return int(v) if v.is_integer() else round(v, 1)
    if isinstance(v, str):
        v = clean_space(v)
        return v or None
    return v


def port_name(v):
    if not v:
        return None
    v = clean_space(v)
    letters = [c for c in v if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8:
        v = " ".join(title_word(w, i == 0) for i, w in enumerate(v.split(" ")))
    return v


def excerpt(text, keep):
    sents = split_sentences(text)
    picked = [sents[i] for i in keep]
    out = " ".join(picked)
    out = re.sub(r"^\(SII\)\.?\s*", "", out)
    out = re.sub(r"\s*\(W\d{5}\)", "", out)          # cross-references to other inventory rows
    out = re.sub(r"(?<=\d)\.(?=[A-Z][a-z])", ". ", out)
    out = re.sub(r"\(SII\)\.", "", out)
    return clean_space(out)


def keep_value(key, v):
    if v is None or v == "" or v == []:
        return False
    if v is False and key not in ("mbes",):
        return False
    return True




# words that show a port field caught a phrase of the text instead of a place
NOT_A_PLACE = frozenset("PREVIOUSLY DAYS WEEKS BEEN WITH EITHER REDUCE SAIL VESSEL DATE UNKNOWN WAS WERE WHICH "
                        "BOUND FROM WHEN WHILE AFTER BEFORE CARGO LADEN BALLAST POSSIBLY PROBABLY NOT".split())


def voyage_port(name, method=None):
    """A port as the voyage line may tell it, or None where the record's words are no place: legs
    that the register withheld as ambiguous, and phrases caught from the text ("A few days
    previously", "Reduce sail"). La Have, a port, stays."""
    if not name or method == "withheld_ambiguous_leg":
        return None
    up = str(name).upper()
    if set(re.findall(r"[A-Z']+", up)) & NOT_A_PLACE or up.startswith(("HAVE ", "HAD ", "OR ")):
        return None
    return name
