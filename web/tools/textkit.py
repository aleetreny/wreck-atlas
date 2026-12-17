"""Plain-text helpers shared by the atlas data build.

Narratives are treated as unformatted text (see docs/FRONTEND_DATA_CONTRACT.md).
Sentence splitting is deterministic so that curated excerpts can be referenced by
sentence index and reproduced exactly from the source record.
"""
import re

_ABBREV = {
    "capt", "co", "st", "dr", "mr", "mrs", "no", "nos", "l", "b", "d", "ft", "c", "ca",
    "ltd", "lim", "bros", "approx", "e.g", "i.e", "vol", "fig", "lt", "cdr", "cmdr",
    "rev", "jr", "sr", "inc", "mt", "s.s", "h.m.s", "r.m.s", "u.s", "u.k", "p", "pp",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
    "w", "e", "n", "s", "nw", "ne", "sw", "se", "nhp", "hp", "kts", "km", "m", "lieut",
}


def clean_space(text: str) -> str:
    text = text.replace(" ", " ")
    text = re.sub(r"-{4,}", "", text)          # trailing separator rows in some records
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(?<=[a-z])\.(?=[0-9]{2,}\b)", ". ", text)  # "survivors.501" -> "survivors. 501"
    return text.strip()


def split_sentences(text: str) -> list[str]:
    text = clean_space(text)
    out, start = [], 0
    for m in re.finditer(r"[.!?](?=\s+[A-Z0-9‘“'\"(])", text):
        end = m.end()
        # word immediately before the full stop
        prev = re.search(r"([A-Za-z.]+)$", text[start:m.start()])
        word = (prev.group(1) if prev else "").lower().strip(".")
        if word in _ABBREV or (len(word) == 1 and word.isalpha()):
            continue
        out.append(text[start:end].strip())
        start = end
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out
