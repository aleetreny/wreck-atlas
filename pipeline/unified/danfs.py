"""High-precision structural parser for NHHC DANFS (Vols. I-VIII, GPO 1959-1981, PD-US)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pipeline.unified.policy import (
    FORBIDDEN_PROVENANCE_RE,
    ROOT,
    SOURCE_POLICY,
    WIKI_TEXT_RE,
    collapse_ws,
    empty_v1_row,
)

DANFS_ROOT = ROOT / "data" / "raw" / "extra_na" / "nhhc_danfs_gpo_pd"

VOL_INFO = {
    "dictionaryofamer01wash": ("Vol. I", 1959, "A-B"),
    "dictionaryofamer02wash": ("Vol. II", 1963, "C-F"),
    "dictionaryofamer03wash": ("Vol. III", 1968, "G-K"),
    "dictionaryofamer04wash": ("Vol. IV", 1969, "L-M"),
    "dictionaryofamer05wash": ("Vol. V", 1970, "N-Q"),
    "dictionaryofamer06wash": ("Vol. VI", 1976, "R-S"),
    "dictionaryofamer07wash": ("Vol. VII", 1981, "T-V"),
    "dictionaryofamer08wash": ("Vol. VIII", 1981, "W-Z"),
}

SPEC_LINE_RE = re.compile(
    r"(?i)^\(\s*(?:([A-Z][A-Za-z0-9/\.\-]{0,18})\s*[:;]\s*)?"
    r"(?:dp|t|ton|tons|disp|bm|dph|l|1|b|dr|s|cpl|a|cl|sc|st|sw)\.\s*[\d,\.]"
    r"(?:[^()]|\([^()]{1,24}\)){4,420}\)?\s*$"
)

# Standalone next-ship or cross-reference boundary inside an entry body.
ROMAN_HEAD_RE = re.compile(r"^(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)$")
SEE_ALSO_RE = re.compile(r"^[A-Z][A-Za-z0-9'\.\-\s]{1,36}\s+see\s+(?:also\s+)?[A-Z]", re.I)
BIO_START_RE = re.compile(
    r"^(?:[A-Z][a-z]+(?:,|\s+[A-Z]\.?\s|\s+was\s+born|\s+is\s+a\b|\s+owes\s+|\s+entered\s+|\s+joined\s+|\s+enlisted\s+|\s+graduated\s+|\s+was\s+appointed)|"
    r"A\s+(?:city|town|county|river|bay|island|mountain|state|bird|fish|lake|creek|tribe|cape|point|sound|harbor|port|fort|battle|village|borough|parish|flower|tree|star|genus|species|small|large|former|native|common|bright|seaport|coastal|peak|volcano|planet|constellation|pass|strait|reef|shoal|channel|mineral|metal|gem|wind|storm|snake|lizard|turtle|duck|goose|gull|hawk|owl|whale|shark|eel|crab|clam|shell)|"
    r"An?\s+(?:[a-z]+\s+){0,2}(?:in|of|near|off|island|river|city|town|county|fish|bird|indian|tribe|star|flower|tree|genus|mountain|lake|bay|cape|creek)|"
    r"One\s+of\s+the|Named\s+(?:for|after)|Born\s+(?:in|on|at)|See\s+|Also\s+known\s+as)",
)
# Clear end-of-entry DANFS boilerplate sentence (battle stars, struck from Navy list, Medal of Honor).
END_SENTENCE_RE = re.compile(
    r"(?:received|earned|was awarded)\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+|a|the)\s+battle\s+stars?[^.]{0,160}\.|"
    r"struck\s+from\s+the\s+Navy\s+[Ll]ist[^.]{0,120}\.|"
    r"stricken\s+from\s+the\s+Navy\s+[Ll]ist[^.]{0,120}\.",
    re.I,
)

# Strictly passive/intransitive loss of the subject ship itself (never "she sank a Japanese ship").
SUBJECT_LOSS_RE = re.compile(
    r"(?i)\b(?:"
    r"was\s+(?:torpedoed\s+and\s+)?sunk|was\s+mined\s+and\s+sunk|was\s+bombed\s+and\s+sunk|"
    r"was\s+(?:shelled|rammed|kamikazed|scuttled|burned|burnt|blown\s+up|wrecked|destroyed)\s+and\s+(?:sank|sunk|lost)|"
    r"she\s+(?:sank|went\s+down|foundered|capsized\s+and\s+sank|broke\s+in\s+two\s+and\s+sank|blew\s+up\s+and\s+sank|rolled\s+over\s+and\s+sank)|"
    r"sank\s+(?:on|off|in|near|at|shortly|within|by\s+the\s+(?:bow|stern)|rapidly|quickly|with\s+(?:the\s+loss|all\s+hands|\d+)|after\s+(?:being|striking|hitting|a\s+collision|colliding))|"
    r"went\s+down\s+(?:on|off|in|near|at|with|shortly|within|after|burning|fighting)|"
    r"foundered\s+(?:on|off|in|near|at|in\s+a|during|after|with)|"
    r"capsized\s+and\s+(?:sank|went\s+down)|"
    r"struck\s+a\s+(?:mine|reef|rock|shoal|submerged)\s+and\s+(?:sank|went\s+down|was\s+(?:lost|wrecked|destroyed|abandoned))|"
    r"(?:ran\s+aground|grounded|stranded)\s+(?:[^.]{0,60})?and\s+(?:was\s+)?(?:lost|wrecked|destroyed|broken\s+up|abandoned|burned|burnt|declared\s+a\s+total\s+loss)|"
    r"(?:was\s+)?destroyed\s+to\s+prevent\s+capture|(?:was\s+)?(?:burned|burnt|scuttled)\s+to\s+prevent\s+capture|"
    r"was\s+scuttled\s+(?:on|off|in|near|at|by\s+her\s+(?:crew|own))|"
    r"overdue\s+and\s+presumed\s+lost|presumed\s+lost\s+(?:on|in|with|by)|"
    r"was\s+lost\s+(?:on|off|in\s+action|with\s+all\s+hands|in\s+a\s+(?:storm|gale|hurricane|typhoon|collision|fire)|at\s+sea|to\s+enemy)|"
    r"sunk\s+by\s+(?:enemy|japanese|german|italian|confederate|union|british|spanish|u-boat|submarine|mine|torpedo|bomb|kamikaze|gunfire|shellfire|coastal\s+batter|shore\s+batter|air\s+attack|friendly\s+fire|collision)|"
    r"was\s+wrecked\s+(?:on|off|near|at|in\s+a\s+(?:storm|gale|hurricane|typhoon))|"
    r"was\s+blown\s+up\s+(?:on|off|in|at|near|by|to\s+prevent)"
    r")\b"
)

TARGET_OR_DELIB_RE = re.compile(
    r"(?i)\b(?:sunk\s+as\s+(?:a\s+|an\s+)?(?:\w+\s+)?targets?|expended\s+as\s+(?:a\s+|an\s+)?(?:\w+\s+)?targets?|"
    r"used\s+as\s+(?:a\s+|an\s+)?(?:\w+\s+)?targets?|as\s+a\s+(?:\w+\s+)?target\b|became\s+targets?\b|"
    r"(?:bombing|test|gunnery|torpedo|missile|aerial|atomic|surface)\s+targets?|"
    r"(?:weapons?|explosive|shock|ordnance|missile|underwater|nuclear)\s+test|result\s+of\s+tests\b|"
    r"target\s+(?:ship|vessel|hulk)|training\s+hulk|"
    r"sunk\s+as\s+(?:a\s+)?(?:breakwater|blockship|obstruction|barricade|barrier)|"
    r"blockship|stone\s+fleet|artificial\s+reef|operation\s+crossroads|bikini\s+atoll|"
    r"destroyed\s+as\s+(?:a\s+|an\s+)?(?:\w+\s+)?target|target\s+for\s+(?:aerial|gunfire|bombing|torpedo|atomic)|"
    r"sunk\s+to\s+(?:obstruct|block|close|form))\b"
)

SOLD_OR_SURVIVED_RE = re.compile(
    r"(?i)\b(?:sold\s+for\s+scrap|sold\s+for\s+scrapping|scrapped|broken\s+up\s+for\s+scrap|"
    r"was\s+(?:subsequently\s+)?sold\s+(?:on|at|in|to|there)|sold\s+to\s+[A-Z]|"
    r"transferred\s+to\s+(?:the\s+)?(?:Maritime|War\s+Shipping|State|Coast\s+Guard|Army|Britain|United\s+Kingdom|U\.S\.S\.R|Soviet|China|France|Greece|Italy|Japan|Turkey|Brazil|Chile|Argentina|Peru|Spain|Netherlands|Norway|Taiwan|Korea|Philippines|Maritime\s+Administration|Foreign\s+Liquidation)|"
    r"returned\s+to\s+(?:her\s+)?(?:former\s+)?owner|returned\s+to\s+(?:the\s+)?Maritime|"
    r"remained\s+in\s+(?:the\s+)?(?:Atlantic|Pacific|National\s+Defense)?\s*(?:Reserve\s+)?Fleet|"
    r"remains\s+in\s+service|still\s+in\s+service|into\s+19(?:5\d|6\d|7\d|8\d)|"
    r"contract\s+(?:was\s+)?cancel|construction\s+(?:was\s+)?cancel|"
    r"sold\s+for\s+(?:merchant|nontransportation|commercial)|sold\s+out\s+of\s+service)\b"
)

SALVAGED_RE = re.compile(
    r"(?i)\b(?:later\s+raised|subsequently\s+raised|was\s+raised\s+and|refloated\s+and\s+(?:repaired|returned|towed|sold|scrapped)|"
    r"raised\s+and\s+(?:repaired|sold|returned|scrapped|towed)|salvaged\s+and\s+(?:returned|sold|repaired|scrapped)|"
    r"raised,?\s+repaired|recommissioned\s+after|repaired\s+and\s+returned\s+to\s+(?:service|duty))\b"
)

AIRSHIP_RE = re.compile(r"(?i)\b(?:rigid\s+airship|nonrigid\s+airship|dirigible|zrs-\d+|zr-\d+|blimp|balloon)\b|\(\s*zrs?-")
YEAR_RE = re.compile(r"\b(17[7-9]\d|18\d{2}|19[0-7]\d)\b")
COORD_IN_TEXT_RE = re.compile(
    r"\b\d{1,3}\s*[°º]\s*\d{1,2}(?:[.,]\d+)?['’]?(?:\s*\d{1,2}[\"”]?)?\s*[NS]\.?\s*[,;]?\s*\d{1,3}\s*[°º]\s*\d{1,2}(?:[.,]\d+)?['’]?(?:\s*\d{1,2}[\"”]?)?\s*[EW]\.?(?=\s|$|[,;])",
    re.I,
)
MONTH_YEAR_RE = re.compile(
    r"\b(?:(\d{1,2})\s+(Jan(?:uary|\.)?|Feb(?:ruary|\.)?|Mar(?:ch|\.)?|Apr(?:il|\.)?|May|June?|July?|Aug(?:ust|\.)?|Sept?(?:ember|\.)?|Oct(?:ober|\.)?|Nov(?:ember|\.)?|Dec(?:ember|\.)?)\s+(17[7-9]\d|18\d{2}|19[0-7]\d))\b"
)


def _trim_body_lines(body_lines: list[str], next_name: str) -> list[str]:
    """Stop body before the next vessel heading, cross-reference, or namesake bio."""
    # Scan from the END backwards for the heading of next_name or a bio paragraph.
    n = len(body_lines)
    cut = n
    next_first = next_name.split()[0].casefold() if next_name and not next_name.startswith("_L") else ""
    for k in range(2, n):
        s = collapse_ws(body_lines[k]) or ""
        if not s:
            continue
        if s.upper().startswith("APPENDIX "):
            cut = min(cut, k)
            break
        if SEE_ALSO_RE.match(s):
            # Preceded by blank line or sentence end -> new entry cross-ref!
            prev = _prev_nonempty(body_lines, k)
            if prev.endswith((".", '"', "”", ")")):
                cut = min(cut, k)
                break
        if ROMAN_HEAD_RE.fullmatch(s):
            prev = _prev_nonempty(body_lines, k)
            if prev.endswith((".", '"', "”", ")")):
                cut = min(cut, k)
                break
        if len(s) <= 42 and not s.endswith((".", ",", ";", ":", "!")) and re.match(r"^[A-Z][A-Za-z0-9'\.\-\s]{1,40}$", s):
            prev = _prev_nonempty(body_lines, k)
            nxt = _next_nonempty(body_lines, k)
            # Standalone heading surrounded by blank lines after a finished sentence
            has_blank_before = k > 0 and not (body_lines[k - 1] or "").strip()
            has_blank_after = k + 1 < n and not (body_lines[k + 1] or "").strip()
            if not prev.endswith((".", '"', "”", ")")):
                continue
            if has_blank_before and has_blank_after and len(s.split()) <= 4 and not re.match(r"^(?:The|In|On|At|By|For|After|During|Before|From|To|She|He|It|As|But|And|Or)\b", s):
                # Avoid cutting rare standalone short lines unless next starts a bio or new ship or matches next_name
                if (
                    (next_first and s.split()[0].casefold() == next_first and len(next_first) >= 3)
                    or (nxt and BIO_START_RE.match(nxt))
                    or (nxt and re.match(r"^(?:The\s+(?:first|second|third|fourth|fifth)|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+(?:was\s+born|was\s+a\s+|,|\())", nxt))
                    or k >= n - 12
                ):
                    cut = min(cut, k)
                    break
    return body_lines[:cut]


def _prev_nonempty(lines: list[str], k: int) -> str:
    for i in range(k - 1, max(-1, k - 6), -1):
        t = collapse_ws(lines[i])
        if t:
            return t
    return ""


def _next_nonempty(lines: list[str], k: int) -> str:
    for i in range(k + 1, min(len(lines), k + 6)):
        t = collapse_ws(lines[i])
        if t:
            return t
    return ""


def parse_danfs_losses() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return high-precision DANFS vessel loss records + parser diagnostics."""
    vol_dir = DANFS_ROOT / "volumes"
    stats: dict[str, Any] = {
        "volumes": 0,
        "spec_starts": 0,
        "kept_losses": 0,
        "dropped_airship": 0,
        "dropped_target": 0,
        "dropped_sold_survived": 0,
        "dropped_salvaged": 0,
        "dropped_no_loss_verb": 0,
        "dropped_low_ocr": 0,
        "dropped_name_mismatch": 0,
        "dropped_prohibited": 0,
        "dropped_short": 0,
        "coords_redacted_in_prose": 0,
    }
    if not vol_dir.is_dir():
        return [], stats

    pol = SOURCE_POLICY["NHHC_DANFS"]
    records: list[dict[str, Any]] = []

    for vid, (vlabel, vyear, _vletters) in sorted(VOL_INFO.items()):
        tp = vol_dir / f"{vid}_djvu.txt"
        if not tp.is_file():
            continue
        stats["volumes"] += 1
        raw = tp.read_text(encoding="utf-8", errors="replace")
        # Skip front matter / contents before actual dictionary entries (first 300 lines)
        lines = raw.splitlines()
        # Strip trailing appendix starting at a standalone APPENDIX heading
        starts: list[tuple[int, str, str | None, str]] = []
        last_heading = ""
        for i, ln in enumerate(lines):
            if i < 120:
                continue
            s = collapse_ws(ln) or ""
            if not s:
                continue
            if re.fullmatch(r"APPENDIX\s+[IVX]+.*", s):
                # Stop at first major appendix beyond halfway point of the volume
                if i > len(lines) * 0.45:
                    break
            if s.startswith("("):
                cand = s
                spec_end = i
                for extra_off in range(1, 5):
                    if cand.endswith(")") or i + extra_off >= len(lines):
                        break
                    nxt = collapse_ws(lines[i + extra_off]) or ""
                    if not nxt:
                        # DANFS sometimes inserts a blank OCR line inside a wrapped spec line
                        continue
                    if len(nxt) < 160:
                        cand = cand + " " + nxt
                        spec_end = i + extra_off
                    else:
                        break
                m = SPEC_LINE_RE.match(cand)
                if m and any(k in cand.lower() for k in ("dp.", " t.", "; t.", "(t.", "bm.", "cl.", "cpl.", "l.", "1.", "b.", "dr.", "s.")):
                    hull = m.group(1)
                    if hull:
                        hull = hull.strip()
                    name_cand = ""
                    saw_roman = False
                    for back in range(1, 6):
                        if i - back < 0:
                            break
                        prev = collapse_ws(lines[i - back]) or ""
                        if not prev:
                            continue
                        if ROMAN_HEAD_RE.fullmatch(prev):
                            saw_roman = True
                            continue
                        if prev.isdigit():
                            continue
                        if len(prev) <= 40 and not prev.endswith((".", ",", ";", ":")) and re.match(r"^[A-Z][A-Za-z0-9'\.\-\s]{1,38}$", prev):
                            name_cand = prev
                            break
                        break
                    if name_cand:
                        last_heading = name_cand
                    elif saw_roman and last_heading:
                        name_cand = last_heading
                    else:
                        name_cand = f"_L{i}"
                    starts.append((spec_end, name_cand, hull, cand[:200]))

        stats["spec_starts"] += len(starts)
        for si, (spec_end, vname, hull, spec) in enumerate(starts):
            nxt_end = starts[si + 1][0] - 2 if si + 1 < len(starts) else min(len(lines), spec_end + 150)
            nxt_name = starts[si + 1][1] if si + 1 < len(starts) else ""
            raw_body_lines = lines[spec_end + 1 : max(spec_end + 1, nxt_end)]
            # Skip up to 1 leftover spec continuation line
            if raw_body_lines and ")" in raw_body_lines[0] and "(" not in raw_body_lines[0] and len(raw_body_lines[0].strip()) < 100:
                raw_body_lines = raw_body_lines[1:]
            trimmed = _trim_body_lines(raw_body_lines, nxt_name)
            body = "\n".join(trimmed)
            body = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", body)
            body = re.sub(r"\n\s*\d{1,3}\s*\n", "\n", body)
            body = collapse_ws(body) or ""
            # Trim after the last official end-of-entry sentence if followed by another ship's text (>120 chars after)
            end_matches = list(END_SENTENCE_RE.finditer(body))
            if end_matches:
                # Truncate after the first terminal "battle stars" or "struck from the Navy list" sentence
                # (keeping the second if it is right after the first, within 180 chars)
                cut_pos = end_matches[0].end()
                for em in end_matches[1:]:
                    if em.start() - cut_pos <= 180:
                        cut_pos = em.end()
                    else:
                        break
                body = body[:cut_pos].strip()

            # Strip any leftover trailing next-entry heading after the final sentence-ending period/quote
            m_last_dot = re.search(r"^(.*[.!\"”)])\s+[A-Z][A-Za-z0-9'\.\-\s]{1,42}$", body)
            if m_last_dot and not body.endswith((".", "!", '"', "”")):
                tail_frag = body[m_last_dot.end(1) :].strip()
                if len(tail_frag.split()) <= 4 and not re.search(r"[.;:!?]", tail_frag):
                    body = m_last_dot.group(1).strip()
            body = re.sub(
                r"(?<=[.!?\"”])\s+(?:St\.|Ste\.|Mt\.|Ft\.|Pt\.|USS|HMS|U\.S\.)$",
                "",
                body,
            ).strip()

            # Drop any leftover leading spec-continuation fragment ending with ')'
            if ")" in body[:90] and "(" not in body[: body.find(")")]:
                body = body[body.find(")") + 1 :].strip()

            if len(body) < 120:
                stats["dropped_short"] += 1
                continue

            # Recover or verify vessel name matches opening of the entry body
            if vname.startswith("_L"):
                nm_m = re.match(
                    r"^(?:The\s+)?(?:(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth)\s+)?([A-Z][A-Za-z0-9'\.\-]+(?:\s+[A-Z][A-Za-z0-9'\.\-]+){0,2})\s*(?:\(|,|was\b|—|–)",
                    body,
                )
                if nm_m:
                    vname = nm_m.group(1).strip()
            first_tok = re.sub(r"[^A-Za-z0-9]", "", vname.split()[0]).casefold() if vname and not vname.startswith("_L") else ""
            opening = re.sub(r"[^A-Za-z0-9\s]", " ", body[:140]).casefold()
            if len(first_tok) < 3 or first_tok not in opening.split():
                stats["dropped_name_mismatch"] += 1
                continue

            # Cut at any embedded next-ship spec line like "( DD-832 : dp."
            emb_spec = re.search(r"\(\s*[A-Z]{1,5}\s*-\s*\d{1,4}\s*[:;]\s*(?:dp|t|disp|l|1)\.", body)
            if emb_spec and emb_spec.start() > 100:
                body = body[: emb_spec.start()].strip()
            # Cut at any inline cross-reference or trailing namesake bio
            inline_cut = re.search(
                r"(?<=[.!\"”])\s+(?:[A-Z][A-Za-z0-9'\.\-]+(?:,?\s+(?:and\s+)?[A-Z][A-Za-z0-9'\.\-]+){0,3})\s*,?\s+"
                r"(?:see\s+(?:also\s+)?[A-Z0-9]|is\s+the\s+name\s+of|The\s+\d+(?:st|nd|rd|th)\s+State|A\s+(?:noted|famous|city|town|county|river|bay|island|parrot|bird|fish|Greek|Roman|tribe|mountain|lake|flower|tree|star)\b)",
                body,
            )
            if inline_cut and inline_cut.start() > 100:
                body = body[: inline_cut.start()].strip()
            # Cut if a person's biographical spillover crept into the end
            bio_spill = re.search(r"\.\s+(?:[A-Z][A-Za-z'\.\-]+\s+){1,3}(?:was born|born in|born at|A Greek|A Roman|entered the Navy|graduated from)\b", body)
            if bio_spill and bio_spill.start() > 150:
                body = body[: bio_spill.start() + 1].strip()
            if re.search(r"\b(?:He died|He was lost|was born|graduated from the Naval Academy|entered the Naval Academy|was appointed midshipman|served in the Quasi-War|plane crashed)\b", body[-500:]):
                stats["dropped_name_mismatch"] += 1
                continue

            good = sum(ch.isalnum() or ch in " .,;:'\"-()!?" for ch in body)
            if good / len(body) < 0.90:
                stats["dropped_low_ocr"] += 1
                continue

            if AIRSHIP_RE.search(spec + " " + body[:300]):
                stats["dropped_airship"] += 1
                continue

            if FORBIDDEN_PROVENANCE_RE.search(body) or WIKI_TEXT_RE.search(body):
                stats["dropped_prohibited"] += 1
                continue

            # Evaluate fate strictly on the final 450 chars of the trimmed entry
            tail = body[-450:]
            if TARGET_OR_DELIB_RE.search(body[-650:]):
                stats["dropped_target"] += 1
                continue
            if SALVAGED_RE.search(body[-700:]):
                stats["dropped_salvaged"] += 1
                continue
            loss_m = list(SUBJECT_LOSS_RE.finditer(tail))
            if not loss_m:
                stats["dropped_no_loss_verb"] += 1
                continue
            last_loss = loss_m[-1]
            # Extract exact sentence containing last_loss and ensure it describes the ship, not a person
            s_start = tail.rfind(". ", 0, last_loss.start())
            s_start = 0 if s_start < 0 else s_start + 2
            s_end = tail.find(".", last_loss.end())
            s_end = len(tail) if s_end < 0 else s_end + 1
            loss_sent = tail[s_start:s_end]
            ls_low = loss_sent.casefold()
            if re.search(r"\b(?:he\b|his\s+plane|lt\.|lieut\.|commander\b|comdr\.|admiral\b|capt\.|captain\b|ens\.|when\s+that\s+(?:cruiser|ship|destroyer|vessel|submarine)\s+was\s+sunk)\b", ls_low):
                stats["dropped_name_mismatch"] += 1
                continue
            if not (first_tok in ls_low or re.search(r"\b(?:she|her|the\s+(?:ship|vessel|steamer|schooner|tug|tugboat|submarine|destroyer|cruiser|carrier|minesweeper|gunboat|frigate|cutter|barge|boat|hulk|tanker|transport|corvette|sloop|craft|ferry|yacht|trawler|liner))\b", ls_low)):
                stats["dropped_name_mismatch"] += 1
                continue
            sold_m = list(SOLD_OR_SURVIVED_RE.finditer(body[-600:]))
            if sold_m:
                stats["dropped_sold_survived"] += 1
                continue

            # Extract conservative year strictly from loss_sent (use last_loss window to avoid C. Z. abbreviations)
            m_prev = list(re.finditer(r"(?<=[a-z0-9])\.\s+", tail[: last_loss.start()]))
            s_start = m_prev[-1].end() if m_prev else 0
            m_next = re.search(r"(?<=[a-z0-9])\.(?:\s|$)", tail[last_loss.end() :])
            s_end = last_loss.end() + m_next.start() + 1 if m_next else len(tail)
            loss_sent = tail[s_start:s_end]
            # Prefer date immediately after the loss verb if present
            ym = MONTH_YEAR_RE.search(tail[last_loss.start() : s_end]) or MONTH_YEAR_RE.search(loss_sent)
            yr: int | None = None
            ldate: str | None = None
            if ym:
                yr = int(ym.group(3))
                ldate = f"{ym.group(1)} {ym.group(2)} {ym.group(3)}"
            else:
                ys = [int(y) for y in YEAR_RE.findall(tail[last_loss.start() : s_end])] or [int(y) for y in YEAR_RE.findall(loss_sent)]
                if ys:
                    yr = ys[0]
            if yr is not None and yr > vyear:
                yr = None

            if COORD_IN_TEXT_RE.search(body):
                # SMCA 2004 caution: redact explicit historical coordinates from prose of unlocated naval entries
                body = COORD_IN_TEXT_RE.sub("[historical coordinates omitted; see GPO source]", body)
                stats["coords_redacted_in_prose"] += 1

            display_name = vname
            if hull and re.fullmatch(r"[A-Z]{1,5}-?\d{1,4}", hull):
                display_name = f"{vname} ({hull})"

            sid = f"{vid}:L{spec_end + 1}"
            rec = empty_v1_row()
            rec.update(
                source="NHHC_DANFS",
                source_id=sid,
                rid=f"NHHC_DANFS:{sid}",
                original_id=hull if hull and re.fullmatch(r"[A-Z]{1,5}-?\d{1,4}", hull) else None,
                name=display_name,
                narrative=body,
                year_sunk=yr,
                loss_date=ldate,
                ship_type="naval vessel",
                flag="US",
                status=f"danfs_loss_entry ({vlabel})",
                license="PD-US",
                license_url=f"https://archive.org/details/{vid}",
                source_url=f"https://archive.org/details/{vid}",
                provider="nhhc_danfs_gpo_pd",
                exclusion="historical_event",
                text_withheld=False,
                license_status=pol["status"],
                core_strict_open=pol["core"],
                license_raw=pol["license_raw"],
                attribution=pol["attribution"],
                has_exact_coords=False,
                is_primary_official=pol["official"],
                record_kind="historical_event",
                coord_precision="unlocated",
            )
            records.append(rec)
            stats["kept_losses"] += 1

    return records, stats
