"""Require the two ends to describe one voyage, before looking up any port."""

import re

from pipeline import extract

EXCL = re.compile(
    r"\b(?:orders|possibly|either|unknown|not stated|[ou]nknown|destination unknown|various|fishing grounds|ballast|the coast|no port|not given|vessel|belonged|owned|sold|wrecked|master)\b|[?\d]",
    re.I,
)
DEPART = re.compile(
    r"\b(?:from|frm|form|left|depart(?:ing|ed)|leaving|sailed|sailing|passage|voyage|en[ -]?route|bound|van|från|fra|desde|aus|de|salió de|parti de) (?:the )?$",
    re.I,
)
SHORT = re.compile(
    r"\s*,?\s*(?:(?:and )?(?:on passage |bound |en[ -]?route |destined ))?(?:to|for|towards|naar|till|til|à|vers|pour|para|nach|destino a|hasta|mot|do|→|[–—]) (?:the )?",
    re.I,
)
BAD = re.compile(
    r"\b(?:s[åa]ld\w*|köp\w*|inköpt\w*|hemort|ägare|redare|rederi\w*|skeppsredare|omdöpt|sold|purchased|owned|owner|belonging|company|ferry service|owned by|evacuat\w+|rescued|survivors?|taken|airlifted|crew|towed|salvage|repairs?|brought|return to|traded|built|transferred|service between|master)\b",
    re.I,
)
OTHER = re.compile(
    r"\b(?:engine|sank|sunk|torpedoed|mine|sailing vessel|sailed from|from|company|grounded|bought|previously|(?:18|19|20)\d\d)\b|[;!?]|(?<!\bst)\. ",
    re.I,
)
LAST = re.compile(r"^[, ]*(?:last from|or)\b", re.I)


def literal(v):
    return r"(?<!\w)" + re.escape(v) + r"(?!\w)"


def directed(text, a, b):
    """Check every occurrence, preferring a short, explicit navigation clause."""
    if not a or not b or EXCL.search(a) or EXCL.search(b) or a.upper() == b.upper():
        return None
    if re.search(r"\b(?:via|or)\b", a + " " + b, re.I):
        return None
    spans = []
    pattern = re.compile(literal(a) + r"(?P<gap>.{1,103}?)" + literal(b), re.I)
    for start in re.finditer(literal(a), text, re.I):
        m = pattern.match(text, start.start())
        if not m:
            continue
        gap = m["gap"]
        pre = text[max(0, m.start() - 58) : m.start()]
        departure = DEPART.search(pre)
        if LAST.match(text[m.end() :]) or OTHER.search(gap) or BAD.search(gap):
            continue
        if BAD.search(re.split(r"[.;!?]", pre)[-1]) and not (
            departure
            and re.search(
                r"\b(?:left|departed|sailed|passage|voyage|en[ -]?route)\b", pre, re.I
            )
        ):
            continue
        direct = SHORT.fullmatch(gap)
        if not direct and not (
            departure
            and (
                re.fullmatch(r" (?:a|→|[–—]) ", gap, re.I)
                or re.fullmatch(
                    r"[, ]+(?:(?:via|calling at|by way of) )?[\w'’ ,.-]{2,74}? (?:to|for|naar|till|til|vers|pour|para|nach|→) (?:the )?",
                    gap,
                    re.I,
                )
            )
        ):
            continue
        if not departure and not re.search(
            r"\b(?:passage|voyage|sailing|route|bound|reise|resa|färd|rejse|viaje|voyageur|resa från)\b",
            pre,
            re.I,
        ):
            continue
        spans.append(((not bool(departure), not bool(direct), len(gap)), m))
    return min(spans, key=lambda x: x[0])[1] if spans else None


def repair(t, out, ev):
    """Reparse the inside of a greedy 'sailing vessel, en route ...' match."""
    a, b = out.get("origin_port"), out.get("destination_port")
    span = ev.get("origin_port") or ev.get("destination_port", "")
    if not span or not (a == "VESSEL" or b == "ST" or "VESSEL," in span):
        return
    text = t.upper()
    pos = text.find(span)
    if pos < 0:
        return
    original = text[pos : pos + len(span) + 80]
    clause = re.search(r"\b(?:EN[ -]?ROUTE|BOUND|PASSAGE|VOYAGE) FROM ", original)
    if clause:
        # Preserve the same offsets to keep verbatim evidence, including 'St.'.
        phrase = original[clause.start() :]
        m = extract.ROUTE.match(re.sub(r"\bST\. ", "ST  ", phrase))
        if m:
            a, b = [extract.port(" ".join(s.split())) for s in m.groups()]
            span = phrase[: m.end()]
    if a == "VESSEL" or b == "ST":
        a = b = None
    for k, value in (("origin_port", a), ("destination_port", b)):
        out[k] = value
        if value:
            ev[k] = span
        else:
            ev.pop(k, None)


def review(text, a, b, span, source):
    if not a or not b or not span:
        return None
    if source == "NMHR" and any(re.search(r" DOCKS?$", x, re.I) for x in (a, b)):
        return "unverified_dock"
    if re.search(r"\b(?:via|or)\b", a + " " + b, re.I):
        return "compound_endpoint"
    if re.search(
        r"\b(?:from|passage|left|leaving|departed|sailed|en[ -]?route|voyage|bound) (?:the )?"
        + literal(b)
        + r",? (?:bound )?(?:to|for) (?:the )?"
        + literal(a),
        text,
        re.I,
    ):
        return "reverse_also_present"
    i = text.upper().find(span.upper())
    if i < 0:
        return "missing_span"
    if LAST.match(text[i + len(span) :]):
        return "alternative_leg"
    if BAD.search(span) or EXCL.search(a) or EXCL.search(b):
        return "ambiguous_role"
    return None


def waypoints(text, f, ev, source, loc):
    """Return verbatim planned calls in this clause, never infer an actual visit."""
    a, b = f["origin_id"], f["destination_id"]
    span = ev["origin_port"]
    start = text.upper().find(span.upper())
    if start < 0:
        return [], None
    suffix = text[start + len(span) :]
    more = re.match(
        r"[, ]*via ((?:[A-ZÀ-Ž'’-]+ ){0,3}?[A-ZÀ-Ž'’-]+)(?=$|[,.;:(]| (?:with|laden|in|carrying|on|when|while|whilst|she|for|at|and)\b)",
        suffix,
        re.I,
    )
    places = list(f.get("intermediate_ports") or [])
    if more:
        places.append(more[1])
    seen, result = {a, b}, []
    for place in places:
        pid, _, _ = loc.resolve(
            place, source=source, text=text, year=f.get("year_sunk")
        )
        if pid and pid not in seen:
            result.append(place)
            seen.add(pid)
    return result, span + (more[0] if more else "")
