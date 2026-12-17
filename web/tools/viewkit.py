"""What the atlas takes from GlobalWrecks, and on which terms. Shared by the web builders.

GlobalWrecks Core holds the observations whose open licence was verified. GlobalWrecks Unified
adds sources whose terms are declared but not yet verified, or presumed from public availability.
The atlas reads Core and adds the Unified sources below, each cited with its own credit and kept
to its own conditions:

  * Share-alike sources (CC BY-SA 4.0) never enter the main data files: their texts and summaries
    live in separate files that carry the licence, the credit and the author of each record.
  * A source whose terms ask for something the atlas cannot give is left out (EXCLUDED).
  * Positions keep the precision of their source: only exact wreck sites are drawn.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "data" / "processed" / "core"
UNIFIED = ROOT / "data" / "processed" / "unified"
# the chosen records, rebuilt from the delivery; never served
VIEW = Path(os.environ.get("WA_VIEW") or Path(tempfile.gettempdir()) / "wreck-atlas-web-cache" / "view")

# Unified sources added to Core: why each may be shown, and the language of its texts
ADDED = {
    "NMHR": dict(terms="declared", why="OGL v3.0 declared by the records; Heritage Gateway terms pending verification"),
    "external_no_ra_kulturminner": dict(terms="open", lang="no", why="Norwegian Licence for Open Government Data 1.0, an open licence with attribution"),
    "OXREP": dict(terms="presumed", why="public academic download without a licence header; cited as asked"),
    "external_gl_wisconsin_dnr": dict(terms="presumed", why="public state register without a reuse licence; WHS attribution"),
    "external_carib_bermuda": dict(terms="presumed", why="public government register without an explicit licence"),
    "FL_MITS": dict(terms="presumed", why="public state heritage programme, no licence and no reservation of rights"),
    "WD": dict(terms="open", enrich=True, why="CC0; only inside records that another source holds"),
    "external_fr_shom": dict(terms="share_alike", lang="fr", why="CC BY-SA 4.0"),
    "MASS": dict(terms="share_alike", why="CC BY-SA 4.0, with the author of each record"),
}
EXCLUDED = {
    "BE_VLIZ": "the provider asks to be contacted before any use of a layer",
    "external_jp_jcg_msil": "reproduction is subject to approval under article 25 of the Hydrographic Activities Act",
    "external_gl_michigan_dnr": "custom terms with an indemnification clause and third-party material",
    "external_es_galicia_ideg": "the two published licences of the dataset contradict each other",
}
SHARE_ALIKE = {k for k, v in ADDED.items() if v["terms"] == "share_alike"}
# the language of a source's texts, where it is not English; a summary in English is shown with them
LANG = {"RAA": "sv", "FHA": "fi", **{k: v["lang"] for k, v in ADDED.items() if v.get("lang")}}
LANG_NAME = {"sv": "Swedish", "fi": "Finnish", "fr": "French", "no": "Norwegian"}
LANG_NAME["nl"] = "Dutch"

# MaSS writes in English or in Dutch; a text's language is told from its commonest small words
_NL = frozenset("de het een en op te met die dat tot werd zijn naar niet door werden ook bij uit wordt schip haar hij voor als maar gebouwd vergaan werf".split())
_EN = frozenset("the was and of she her were with by from to this which ship that".split())


def text_lang(source, text):
    """The language of a text where it is not English, or None."""
    if source == "MASS":
        import re
        words = re.findall(r"[a-zà-ÿ]+", str(text or "").lower())
        nl = sum(w in _NL for w in words)
        en = sum(w in _EN for w in words)
        return "nl" if nl > en else None
    return LANG.get(source)

# attributes a source writes in its own words; from a share-alike source they stay with its texts,
# in the files that carry the licence (column: the lineage group that names its source)
PROSE = {"cargo_detail": "cargo_category", "cargo": "cargo_category",
         "historical_significance": "historical_significance", "cause_secondary": "cause_primary"}


def share_alike_prose(rec, lineage):
    """The prose attributes of a record that a share-alike source gave."""
    out = []
    for col, group in PROSE.items():
        rid = lineage.get(group) or rec["anchor"]
        if rec.get(col) and str(rid).split(":")[0] in SHARE_ALIKE:
            out.append(col)
    return out

# attributes an added source gives that the atlas leaves out: NMHR's owner holds a nationality and
# its shipyard a material; the free-text attributes read from French and Norwegian texts are often
# not what their column says ("LO 341 110 2002" as a flag). Their texts, shown whole, tell them.
_READ_FROM_TEXT = frozenset({"hull_material", "nationality_flag", "cargo_category", "owner", "shipyard",
                             "historical_significance", "origin_port", "engine_hp", "discovery_year"})
SKIP = {
    "NMHR": frozenset({"owner", "shipyard"}),
    "external_fr_shom": _READ_FROM_TEXT,
    "external_no_ra_kulturminner": _READ_FROM_TEXT,
}

# the vessel types of the Shom wreck register, in English; a type not listed is left out
FR_TYPES = {
    "bateau de pêche, chalutier": "fishing vessel, trawler", "coque, débris, carcasse": "hull or wreckage",
    "voilier": "sailing vessel", "bateau à moteur": "motor boat", "cargo, bâtiment de commerce": "cargo ship",
    "bateau à vapeur": "steamship", "barge ou gabare": "barge or lighter", "radeau, barge": "raft or barge",
    "dinghy (embarcation légère)": "dinghy", "bateau de plaisance, pêche-promenade": "pleasure boat",
    "chalutier": "trawler", "chaland de débarquement": "landing craft", "bâtiment de guerre": "warship",
    "sous-marin": "submarine", "barque ou trois-mâts": "barque or three-masted ship", "ketch": "ketch",
    "pousseur ou remorqueur": "pusher or tug", "tanker, navire citerne, pétrolier,cargo": "tanker",
    "hors-bord": "outboard motor boat", "barge": "barge", "yacht": "yacht", "goélette": "schooner",
    "petit voilier rapide ou petit bateau à bord d’un plus gros": "small sailing boat",
    "chasseur (ou dragueur) de mines": "minehunter or minesweeper", "cargo charbonnier": "collier",
    "conro": "container and ro-ro ship", "bermudienne": "Bermuda-rigged sailing boat",
    "voilier trois mâts": "three-masted sailing ship", "chaland": "lighter", "catamaran": "catamaran",
    "monocoque": "monohull sailing boat", "bateau d’approvisionnement": "supply vessel", "bay liner": "motor boat",
    "sablier": "sand dredger", "cargo": "cargo ship", "vedette": "motor launch", "pirogue": "dugout canoe",
    "caboteur": "coaster", "chaland-grue": "crane barge", "bateau de pêche avec filet dérivant": "drift-net fishing boat",
    "liberty ship (bateau américain de la 2nde guerre mondiale)": "Liberty ship", "porte cargo": "cargo ship",
    "sloop": "sloop", "ponton": "pontoon", "patrouilleur": "patrol boat", "barque ostréicole": "oyster boat",
    "ancien navire marchand": "former merchant ship", "ferry": "ferry", "baleinière": "whaleboat",
    "canot de pêche": "fishing boat", "grande barque motorisée (plaisance)": "motor launch",
    "remorqueur": "tug", "pétrolier": "tanker", "dragueur de mines": "minesweeper", "paquebot": "liner",
    "thonier": "tuna boat", "langoustier": "lobster boat", "trois-mâts": "three-masted ship",
}


def english_type(source, vtype):
    """A vessel type as the atlas shows it: the Shom's French types in English."""
    if source != "external_fr_shom" or not vtype:
        return vtype
    return FR_TYPES.get(" ".join(str(vtype).split()).lower())
