#!/usr/bin/env python3
"""Build the wreck, place and record data of the WreckAtlas world map.

Reads only public inputs of the local delivery:
  * the records chosen by build_atlas_view.py (GlobalWrecks Core, completed, and the Unified
    sources listed in viewkit.ADDED, schema wreck-atlas/1b.1), and data/processed/core/ports.parquet;
  * data/raw/catalog/marine.geojson (Natural Earth 10m marine polygons, public domain), for the
    names of oceans, seas, gulfs and straits;
  * data/raw/catalog/gazetteer/allCountries.zip (GeoNames, CC BY 4.0), for coastal towns;
  * the 1' land shares cached by build_world_coast.py (from GEBCO 2026), to keep names off land.

Never reads data/restricted/. Writes, owner-only, under web/data/ (kept out of Git):
  * wrecks.js   every Core wreck site with an exact position, as compact columns;
  * details/d<k>.js   the record cards, in chunks of 256, loaded when a wreck is chosen;
  * details/sa<k>.js  the share-alike texts of the same records (CC BY-SA 4.0), kept apart;
  * meta.js     towns, water names, sources and figures.

Curated texts (tools/featured_world.json) belong to the records they quote: their sentence-case
excerpt, credits and full text go into the record card. They get no number, no mark and no
priority on the map.

Display safeguards: only `wreck_site` records flagged `has_exact_coords` are drawn,
positions are rounded to 0.001 degrees, narratives are passed on as plain text, and every
record keeps its source, licence and attribution.

Usage, from the repository root, after build_world_coast.py:
    python web/tools/build_world_data.py [--cache DIR]
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import io
import json
import math
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import duckdb
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from textkit import clean_space, split_sentences  # noqa: E402
from recordkit import (CAUSES, display_name, keep_value, parse_date, port_name, voyage_port,  # noqa: E402
                              tidy, vessel_class, excerpt)
from viewkit import ADDED, SHARE_ALIKE, VIEW, share_alike_prose  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "data" / "processed" / "core"
TOOLS = ROOT / "web" / "tools"
OUT = ROOT / "web" / "data"
MARINE = ROOT / "data" / "raw" / "catalog" / "marine.geojson"
GEONAMES = ROOT / "data" / "raw" / "catalog" / "gazetteer" / "allCountries.zip"

CHUNK = 256
UNNAMED = re.compile(r"^\s*(unknown|unidentified|unnamed|wreck\b|wreckage|obstruction|foul|no name|not known|n/?k\b|\?)", re.I)
CLASS_CODE = {"ship": 0, "barque": 1, "brig": 2, "schooner": 3, "sail": 4, "motor": 5, "motorsail": 6, "unknown": 7}

# icons: width in css px at zoom z, as drawn by the page (web/js/render.js iconWidth)
def icon_w(z):
    return min(24.0, max(11.0, 11.0 + 2.0 * (z - 5.5)))


def merc(lon, lat):
    lon = np.asarray(lon, float)
    lat = np.clip(np.asarray(lat, float), -85.0511, 85.0511)
    x = (lon + 180.0) / 360.0
    s = np.sin(np.radians(lat))
    y = 0.5 - np.log((1 + s) / (1 - s)) / (4 * np.pi)
    return x, y


def b64(a: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode("ascii")


# ---------------------------------------------------------------- reveal zooms
def reveal_zooms(x, y, order, z0=5.5, z1=12.5, step=0.125, wfun=icon_w, hfun=None, sep=(2.0, 2.5)):
    """Zoom from which each point (taken in `order`, most important first) can show its icon
    without touching an icon shown before it. Once shown, an icon stays shown at larger zooms
    (points only move apart). Returns float zooms, inf where never."""
    n = len(x)
    rz = np.full(n, np.inf)
    placed = np.zeros(n, bool)
    rank = np.empty(n, int)
    rank[order] = np.arange(n)
    zs = np.arange(z0, z1 + 1e-9, step)
    for z in zs:
        S = 256.0 * 2 ** z
        w = wfun(z) * sep[0]
        h = (hfun(z) if hfun else wfun(z) * 26 / 36) * sep[1]
        px, py = x * S / w, y * S / h          # in units of the exclusion box
        cand = np.nonzero(~placed)[0]
        if not len(cand):
            break
        if placed.any():
            pidx = np.nonzero(placed)[0]
            tree = cKDTree(np.column_stack([px[pidx], py[pidx]]))
            d, _ = tree.query(np.column_stack([px[cand], py[cand]]), k=1, p=np.inf, distance_upper_bound=1.0)
            cand = cand[~np.isfinite(d) | (d >= 1.0)]
        if not len(cand):
            continue
        # among the free candidates, keep greedily in order of importance
        cand = cand[np.argsort(rank[cand])]
        cx, cy = px[cand], py[cand]
        grid = {}
        keep = []
        for i, (a, b) in enumerate(zip(cx, cy)):
            gx, gy = int(math.floor(a)), int(math.floor(b))
            ok = True
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for j in grid.get((gx + dx, gy + dy), ()):
                        if abs(cx[j] - a) < 1.0 and abs(cy[j] - b) < 1.0:
                            ok = False
                            break
                    if not ok:
                        break
                if not ok:
                    break
            if ok:
                grid.setdefault((gx, gy), []).append(i)
                keep.append(cand[i])
        keep = np.array(keep, int)
        placed[keep] = True
        rz[keep] = z
    return rz


# ---------------------------------------------------------------- land shares (1')
def load_land(cache: Path):
    p = cache / "land1m_v2.npy"
    if not p.exists():
        raise SystemExit("Run web/tools/build_world_coast.py first (it caches the land shares).")
    return np.load(p)          # (10800, 21600), rows from the south, 1 = land


def land_at(frac, lon, lat):
    lon = np.asarray(lon, float)
    lat = np.asarray(lat, float)
    r = np.clip(((lat + 90) * 60).astype(int), 0, frac.shape[0] - 1)
    c = (((lon + 180) * 60).astype(int)) % frac.shape[1]
    return frac[r, c]


# ---------------------------------------------------------------- stories
def norm_words(s):
    s = re.sub(r"[`'‘’\"“”]", "", s)
    s = re.sub(r"\.{2,}", ".", s)           # a doubled full stop in the source
    return re.sub(r"\s+", " ", s).strip().upper()


def build_stories(con, obs_by_rid, details, rows_by_id):
    cfg = json.loads((TOOLS / "featured_world.json").read_text())["stories"]
    out = []
    for s in cfg:
        ob = obs_by_rid.get(s["rid"])
        if not ob:
            ob = con.execute("SELECT rid, wreck_id, source, license, source_url, narrative FROM o WHERE rid = ?",
                             [s["rid"]]).fetchone()
            if ob:
                ob = dict(zip(["rid", "wreck_id", "source", "license", "source_url", "narrative"], ob))
        if not ob or ob["wreck_id"] != s["id"]:
            raise SystemExit(f"Story {s['title']}: {s['rid']} does not belong to {s['id']}")
        if s["id"] not in rows_by_id:
            raise SystemExit(f"Story {s['title']}: {s['id']} is not a drawable Core site")
        sents = split_sentences(ob["narrative"])
        picked = excerpt(ob["narrative"], s["keep"])
        if "text" in s:
            want = norm_words(" ".join(sents[i] for i in s["keep"]))
            if norm_words(s["text"]) != want:
                raise SystemExit(f"Story {s['title']}: retyped text differs from {s['rid']}:\n{norm_words(s['text'])}\n{want}")
            text = clean_space(s["text"])
        else:
            text = picked
        credits = [{"source": ob["source"], "record": s["rid"], "license": ob["license"], "url": ob["source_url"]}]
        for ap in s.get("append", []):
            ob2 = con.execute("SELECT wreck_id, source, license, source_url, narrative FROM o WHERE rid = ?", [ap["rid"]]).fetchone()
            if not ob2 or ob2[0] != s["id"]:
                raise SystemExit(f"Story {s['title']}: {ap['rid']} does not belong to {s['id']}")
            if norm_words(ap["text"]) not in norm_words(ob2[4] or ""):
                raise SystemExit(f"Story {s['title']}: appended text is not in {ap['rid']}")
            text = text + " " + clean_space(ap["text"])
            credits.append({"source": ob2[1], "record": ap["rid"], "license": ob2[2], "url": ob2[3]})
        det = details[s["id"]]
        r = rows_by_id[s["id"]]
        out.append({"id": s["id"], "title": s["title"], "cls": s["cls"],
                    "date": s.get("date") or det.get("date") or (str(r["year"]) if r["year"] else ""),
                    "dateNote": s.get("date_note"), "text": text, "ships": s.get("ships", []),
                    "credit": credits[0], "credits": credits, "lon": r["lon"], "lat": r["lat"],
                    "fullText": clean_space(ob["narrative"])})
    # numbered from west to east, as the eye reads the map
    out.sort(key=lambda s: (s["lon"], -s["lat"]))
    for i, s in enumerate(out):
        s["n"] = i + 1
    return out


# ---------------------------------------------------------------- water names
FEATURE_SIZE = {"ocean": 24, "sea": 14.5, "gulf": 12.5, "bay": 12, "strait": 11, "channel": 11.5, "sound": 10.5,
                "inlet": 10, "fjord": 10, "lagoon": 10, "reef": 10, "river": 10, "basin": 11, "generic": 11}
FEATURE_TRACK = {"ocean": 0.62, "sea": 0.42, "gulf": 0.34, "bay": 0.3, "strait": 0.3, "channel": 0.3}


def char_w(ch, size):
    """Approximate advance of IM Fell English capitals (em fractions measured on the font)."""
    if ch == " ":
        return size * 0.34
    wide = "MW"
    narrow = "IJ.'’,-"
    if ch in wide:
        return size * 0.92
    if ch in narrow:
        return size * 0.36
    return size * 0.7


def label_letters(text, size, track):
    widths = [char_w(c, size) for c in text]
    gap = size * track
    total = sum(widths) + gap * (len(text) - 1)
    return widths, gap, total


# the page draws water names at a size that grows with the zoom (web/js/atlas.js labelScale)
def label_scale(kind, z):
    if kind == "ocean":
        return min(1.0, max(0.5, 0.5 + 0.14 * (z - 2.0)))
    return min(1.0, max(0.8, 0.8 + 0.05 * (z - 4.0)))


# whole oceans on the opening map; the Natural Earth halves (North/South) take over from z 4.5
WORLD_OCEANS = [
    ("PACIFIC OCEAN", -132.0, 4.0, 0.0),
    ("PACIFIC OCEAN", 168.0, 20.0, 0.0),
    ("ATLANTIC OCEAN", -38.0, 27.0, -18.0),
    ("ATLANTIC OCEAN", -18.0, -22.0, 0.0),
    ("INDIAN OCEAN", 76.0, -18.0, 0.0),
]


def fit_zooms(text, cx, cy, ang, base, track, kind, frac, minz, maxz, half=None):
    """Zoom window in which every letter of a straight label stays on water with a margin."""
    dx, dy = math.cos(ang), math.sin(ang)
    zs = list(np.arange(minz, maxz + 1e-9, 0.25))
    ok = []
    for z in zs:
        S = 256 * 2 ** z
        size = base * label_scale(kind, z)
        widths, gap, total = label_letters(text, size, track)
        if half is not None and total / S > 2 * half * 1.05:
            ok.append(False)
            continue
        pos = -total / 2
        good = True
        for ch, wch in zip(text, widths):
            cxp = pos + wch / 2
            pos += wch + gap
            if ch == " ":
                continue
            wx = cx + dx * cxp / S
            wy = cy + dy * cxp / S
            m = size * 0.75 / S
            for ox, oy in ((0, 0), (m, 0), (-m, 0), (0, m), (0, -m)):
                lo2 = (wx + ox) * 360 - 180
                la2 = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (wy + oy)))))
                if land_at(frac, lo2, la2) > 0.35:
                    good = False
                    break
            if not good:
                break
        ok.append(good)
    best, cur, start = None, 0, 0
    for i, v in enumerate(ok + [False]):
        if v:
            if cur == 0:
                start = i
            cur += 1
        else:
            if cur and (best is None or cur > best[1]):
                best = (start, cur)
            cur = 0
    if not best:
        return None
    return float(zs[best[0]]), float(zs[best[0] + best[1] - 1]) + 0.25


def fit_label(text, base, track, kind, frac, poly, cands, angles, minz, maxz):
    """Choose the anchor and angle that let a straight label show from the lowest zoom with every
    letter on water, inside its own water body, with a margin. Returns (x, y, angle, z0, z1) or None."""
    from shapely import contains_xy
    zs = np.arange(minz, maxz + 1e-9, 0.25)
    chars = [c for c in text]
    keep = np.array([c != " " for c in chars])

    def ok(cx, cy, ang, z):
        S = 256 * 2 ** z
        size = base * label_scale(kind, z)
        w = np.array([char_w(c, size) for c in chars])
        gap = size * track
        total = w.sum() + gap * (len(chars) - 1)
        pos = -total / 2 + np.cumsum(np.concatenate([[0], w[:-1] + gap])) + w / 2
        pos = pos[keep]
        wx = cx + math.cos(ang) * pos / S
        wy = cy + math.sin(ang) * pos / S
        if not contains_xy(poly, wx, wy).all():
            return False
        m = size * 0.75 / S
        px = np.concatenate([wx, wx + m, wx - m, wx, wx])
        py = np.concatenate([wy, wy, wy, wy + m, wy - m])
        lon = px * 360 - 180
        lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * py))))
        return not (land_at(frac, lon, lat) > 0.35).any()

    best = None
    need = 12          # a label must hold for three zoom levels in a row (or up to its last zoom)
    for (cx, cy) in cands:
        for ang in angles:
            run, start, found = 0, None, None
            for k, z in enumerate(zs):
                if best is not None and start is None and z > best[3]:
                    break
                if ok(cx, cy, ang, z):
                    if run == 0:
                        start = k
                    run += 1
                    if run >= need or k == len(zs) - 1:
                        found = start
                        break
                else:
                    run, start = 0, None
            if found is None:
                continue
            k1 = found + run - 1
            while k1 + 1 < len(zs) and ok(cx, cy, ang, zs[k1 + 1]):
                k1 += 1
            cand = (cx, cy, ang, float(zs[found]), float(zs[k1]) + 0.25)
            if best is None or cand[3] < best[3] or (cand[3] == best[3] and cand[4] > best[4]):
                best = cand
    return best


def water_labels(frac):
    from shapely.geometry import shape, MultiPolygon
    from shapely.ops import polylabel, transform
    from shapely import contains_xy, distance, points, prepare
    gj = json.loads(MARINE.read_text())
    out = []
    for f in gj["features"]:
        p = f["properties"]
        name = p.get("label") or p.get("name")
        if not name or p.get("min_label") is None:
            continue
        cla = (p.get("featurecla") or "generic").lower()
        if cla in ("river", "lagoon", "reef", "inlet"):
            continue
        g = shape(f["geometry"])

        def to_m(x, y, z=None):
            mx, my = merc(x, np.clip(y, -84, 84))
            return mx, my
        gm = transform(to_m, g)
        parts = list(gm.geoms) if isinstance(gm, MultiPolygon) else [gm]
        part = max(parts, key=lambda q: q.area)
        if part.area <= 0:
            continue
        prepare(part)
        try:
            c = polylabel(part, tolerance=math.sqrt(part.area) / 200)
        except Exception:
            c = part.representative_point()
        # candidate anchors: the pole of inaccessibility and the most open points of a grid inside
        minx, miny, maxx, maxy = part.bounds
        gx, gy = np.meshgrid(np.linspace(minx, maxx, 44), np.linspace(miny, maxy, 44))
        gx, gy = gx.ravel(), gy.ravel()
        inside = contains_xy(part, gx, gy)
        pts = np.column_stack([gx[inside], gy[inside]])
        cands = [(c.x, c.y)]
        if len(pts):
            dist = distance(points(pts), part.boundary)
            for k in np.argsort(-dist)[:22]:
                cands.append((float(pts[k, 0]), float(pts[k, 1])))
        # the principal axis of the water body
        ang = 0.0
        if len(pts) > 8:
            cov = np.cov((pts - pts.mean(0)).T)
            w, v = np.linalg.eigh(cov)
            ax = v[:, np.argmax(w)]
            ang = math.atan2(ax[1], ax[0])
            if math.sqrt(max(w) / max(1e-12, min(w))) < 1.6:
                ang = 0.0
        # screen y points down: keep the text readable, within 40 degrees of level
        if ang > math.pi / 2:
            ang -= math.pi
        if ang < -math.pi / 2:
            ang += math.pi
        lim = math.radians(40)
        angles = sorted({round(max(-lim, min(lim, a)), 4) for a in (ang, 0.0, ang + math.radians(15), ang - math.radians(15))},
                        key=lambda a: abs(a - ang))
        size = FEATURE_SIZE.get(cla, 11)
        if cla == "ocean" and p.get("scalerank", 9) > 1:
            size = 19
        track = FEATURE_TRACK.get(cla, 0.3)
        text = name.upper().replace("  ", " ")
        minz = max(1.5, float(p["min_label"]) - 1.0)
        if cla == "ocean" and (any(k in text for k in ("NORTH", "SOUTH")) or text in {t[0] for t in WORLD_OCEANS}):
            minz = max(minz, 4.25)
        maxz = float(p.get("max_label") or 9) + 1.5
        fit = fit_label(text, size, track, cla, frac, part, cands, angles, minz, maxz)
        if not fit:
            continue
        cx, cy, a, za, zb = fit
        lon = cx * 360 - 180
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * cy))))
        out.append({"name": text, "lon": round(lon, 3), "lat": round(lat, 3), "a": round(math.degrees(a), 1),
                    "size": size, "track": track, "z0": round(za, 2), "z1": round(zb, 2),
                    "rank": int(p.get("scalerank", 9)), "kind": cla})
    for text, lon, lat, a in WORLD_OCEANS:
        mx, my = merc(lon, lat)
        fz = fit_zooms(text, float(mx), float(my), math.radians(a), 24, 0.62, "ocean", frac, 1.0, 4.5)
        if not fz:
            print("   world ocean label does not fit:", text, lon, lat)
            continue
        out.append({"name": text, "lon": lon, "lat": lat, "a": a, "size": 24, "track": 0.62,
                    "z0": round(fz[0], 2), "z1": min(4.75, round(fz[1], 2)), "rank": -1, "kind": "ocean"})
    out.sort(key=lambda s: (s["rank"], -s["size"]))
    return out


# ---------------------------------------------------------------- towns
def towns(frac):
    """GeoNames populated places near the sea, with the zoom from which each name fits."""
    water = frac < 0.5
    near = ndimage.binary_dilation(water, structure=np.ones((3, 3), bool), iterations=6)   # about 10 km
    rows = []
    with zipfile.ZipFile(GEONAMES) as z, z.open("allCountries.txt") as f:
        for line in io.TextIOWrapper(f, encoding="utf-8"):
            parts = line.split("\t")
            if len(parts) < 15 or parts[6] != "P":
                continue
            try:
                pop = int(parts[14] or 0)
            except ValueError:
                continue
            code = parts[7]
            if pop < 25000 and code not in ("PPLC",):
                continue
            if code in ("PPLX", "PPLH", "PPLQ", "PPLW"):
                continue
            lat, lon = float(parts[4]), float(parts[5])
            r = min(frac.shape[0] - 1, int((lat + 90) * 60))
            c = int((lon + 180) * 60) % frac.shape[1]
            if not near[r, c] or frac[r, c] < 0.5:
                continue
            rows.append((parts[1], lat, lon, pop, code, parts[0]))
    rows.sort(key=lambda r: -(r[3] * (4 if r[4] == "PPLC" else 1)))
    # thin out places that sit on top of a larger one at any zoom
    names = [r[0] for r in rows]
    lat = np.array([r[1] for r in rows])
    lon = np.array([r[2] for r in rows])
    x, y = merc(lon, lat)
    order = np.arange(len(rows))

    def wfun_factory():
        return None
    # label box: symbol + name, set in 8.6 px capitals; measured per town below
    widths = np.array([10 + 6.4 * len(n) for n in names])
    rz = np.full(len(rows), np.inf)
    placed = np.zeros(len(rows), bool)
    for z in np.arange(3.0, 11.01, 0.125):
        S = 256 * 2 ** z
        px, py = x * S, y * S
        cand = np.nonzero(~placed)[0]
        # a town of fewer than 100k people waits for z 6, one under 50k for z 7
        popz = np.array([3.0 if rows[i][3] >= 2e6 else 4.0 if rows[i][3] >= 5e5 else 5.0 if rows[i][3] >= 2e5
                         else 6.0 if rows[i][3] >= 1e5 else 7.0 for i in cand])
        cand = cand[popz <= z]
        if not len(cand):
            continue
        pl = np.nonzero(placed)[0]
        boxes = {}
        def cell(a, b):
            return (int(a // 120), int(b // 24))
        for j in pl:
            boxes.setdefault(cell(px[j], py[j]), []).append(j)
        for i in cand:
            a, b = px[i], py[i]
            ok = True
            ca, cb = cell(a, b)
            for dx in (-2, -1, 0, 1, 2):
                for dy in (-1, 0, 1):
                    for j in boxes.get((ca + dx, cb + dy), ()):
                        # boxes: [x-5, x+w] x [y-7, y+7], with 6 px of air
                        if (a - 5 < px[j] + widths[j] + 6 and px[j] - 5 < a + widths[i] + 6
                                and abs(b - py[j]) < 20):
                            ok = False
                            break
                    if not ok:
                        break
                if not ok:
                    break
            if ok:
                placed[i] = True
                rz[i] = z
                boxes.setdefault((ca, cb), []).append(i)
    keep = np.isfinite(rz)
    out = []
    for i in np.nonzero(keep)[0]:
        out.append([rows[i][0], round(rows[i][1], 3), round(rows[i][2], 3), round(float(rz[i]), 3)])
    out.sort(key=lambda t: t[3])
    return out


# ---------------------------------------------------------------- main
SA_NOTICE = ("/* Share-alike texts. From Shom, Base nationale des epaves et obstructions (doi:10.17183/EPAVES_OBSTRUCTIONS), "
             "and from Maritime Stepping Stones (MaSS), Cultural Heritage Agency of the Netherlands (RCE) and the authors named "
             "in each record. Licensed CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/); spacing adapted by "
             "WreckAtlas, and this file is shared under the same licence. Generated by web/tools/build_world_data.py. */\n")


def credit_of(ob):
    """The credit of one source record; share-alike and added sources also carry the record's own attribution."""
    c = {"source": ob["source"], "record": ob["rid"], "license": ob["license"], "url": ob["source_url"]}
    if ob["source"] in ADDED and ob.get("attribution"):
        c["by"] = clean_space(ob["attribution"])
    return c


def account(a):
    """A further text on the same wreck, from another source."""
    out = {"text": tidy(a["text"]), "credit": credit_of({"source": a["source"], "rid": a["rid"], "license": a["license"],
                                                         "source_url": a.get("url"), "attribution": a.get("attribution")})}
    if a.get("lang"):
        out["lang"] = a["lang"]
        if a.get("summary"):
            out["summary"] = tidy(a["summary"])
    if a.get("sa"):
        out["sa"] = True
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", type=Path, default=Path(tempfile.gettempdir()) / "wreck-atlas-web-cache")
    args = ap.parse_args()
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    OUT.chmod(0o700)
    (OUT / "details").mkdir(exist_ok=True)
    (OUT / "details").chmod(0o700)
    frac = load_land(args.cache)

    con = duckdb.connect()
    con.execute(f"CREATE VIEW g AS SELECT * FROM read_parquet('{VIEW / 'globalwrecks.parquet'}')")
    con.execute(f"CREATE VIEW o AS SELECT * FROM read_parquet('{VIEW / 'observations.parquet'}')")
    con.execute(f"CREATE VIEW ports AS SELECT * FROM read_parquet('{CORE / 'ports.parquet'}')")
    cols = ["wreck_id", "name", "lat", "lon", "year_for_filter", "loss_date", "vessel_type", "ship_type",
            "propulsion_type", "hull_material", "tonnage", "tonnage_type", "length_m", "depth_m", "year_built",
            "shipyard", "build_city", "nationality_flag", "flag", "origin_port", "destination_port", "origin_id",
            "destination_id", "origin_method", "destination_method", "has_route_conflict", "cause_primary", "cause_secondary", "attacking_vessel",
            "lives_lost", "survivors", "crew_count", "cargo", "cargo_detail", "narrative", "lineage", "source",
            "sources", "source_url", "attribution", "license_raw", "tier", "richness_score", "mbes_supported",
            "has_photo", "has_3d_model", "identity_qualified", "n_sources", "year_disagreement", "anchor", "sea", "region",
            "concise_summary_en", "accounts", "text_lang", "text_sa"]
    rows = con.execute(f"""SELECT {', '.join(cols)} FROM g
        WHERE record_kind = 'wreck_site' AND has_exact_coords
          AND lat IS NOT NULL AND lon IS NOT NULL ORDER BY wreck_id""").fetchall()
    print("· wreck sites with an exact position", len(rows))
    obs_rows = con.execute("""SELECT rid, wreck_id, source, license, source_url, narrative, attribution FROM o
                              WHERE narrative IS NOT NULL""").fetchall()
    obs = {r[0]: dict(zip(["rid", "wreck_id", "source", "license", "source_url", "narrative", "attribution"], r)) for r in obs_rows}
    port_pos = {r[0]: (r[1], r[2]) for r in con.execute("SELECT port_id, lat, lon FROM ports").fetchall()}

    W, details, shared = [], {}, {}
    used_sources = set()
    for r in rows:
        rec = dict(zip(cols, r))
        raw = rec["name"]
        named = bool(raw) and not UNNAMED.match(raw)
        if named:
            name, questionable = display_name(raw)
        else:
            name, questionable = "", False
        year = rec["year_for_filter"]
        year = int(year) if year is not None and not (isinstance(year, float) and math.isnan(year)) else 0
        date_txt, date_iso = parse_date(rec["loss_date"], year or None)
        cls = vessel_class(rec["vessel_type"], rec["ship_type"], rec["propulsion_type"], raw or "")
        cls_inferred = False
        if cls == "unknown" and year and not (rec["vessel_type"] or rec["ship_type"]):
            if year < 1830:
                cls, cls_inferred = "sail", True
            elif year >= 1950:
                cls, cls_inferred = "motor", True
        lineage = json.loads(rec["lineage"]) if rec["lineage"] else {}
        nar_rid = lineage.get("narrative") or rec["anchor"]
        nar_obs = obs.get(nar_rid)
        narrative = tidy(rec["narrative"])
        nar_credit = None
        if narrative and nar_obs:
            nar_credit = credit_of(nar_obs)
        srcs = [s.strip() for s in re.split(r"[|,;]", rec["sources"] or rec["source"] or "") if s.strip()]
        used_sources.update(srcs)
        lives = rec["lives_lost"]
        lives = None if lives is None or (isinstance(lives, float) and math.isnan(lives)) else lives
        prio = float(rec["richness_score"] or 0)
        prio += 18 if narrative else 0
        prio += 8 if rec["tier"] == 1 else 0
        prio += 6 if year else -15
        prio += min(12, math.log1p(lives) * 2.5) if lives else 0
        prio += 0 if named else -200
        depth_m = rec["depth_m"]
        depth_m = None if depth_m is None or (isinstance(depth_m, float) and math.isnan(depth_m)) else float(depth_m)
        W.append({"id": rec["wreck_id"], "name": name, "named": named, "q": questionable, "year": year, "cls": cls,
                  "lat": round(rec["lat"], 3), "lon": round(rec["lon"], 3), "prio": prio, "depth": depth_m})
        # a voyage tells only the ports that are places, and never a leg the register withheld
        from_port = None if rec["has_route_conflict"] else voyage_port(rec["origin_port"], rec["origin_method"])
        to_port = None if rec["has_route_conflict"] else voyage_port(rec["destination_port"], rec["destination_method"])
        from_id = rec["origin_id"] if from_port else None
        to_id = rec["destination_id"] if to_port else None
        cause = rec["cause_primary"]
        d = {
            "clsInferred": cls_inferred,
            "raw": clean_space(raw) if raw else None,
            "date": date_txt, "iso": date_iso,
            "type": tidy(rec["vessel_type"] or rec["ship_type"]),
            "prop": tidy(rec["propulsion_type"]), "hull": tidy(rec["hull_material"]),
            "built": tidy(rec["year_built"]), "yard": tidy(rec["shipyard"]), "buildCity": tidy(rec["build_city"]),
            "tons": tidy(rec["tonnage"]), "tonsType": tidy(rec["tonnage_type"]),
            "length": tidy(rec["length_m"]), "depth": tidy(rec["depth_m"]),
            "flag": tidy(rec["nationality_flag"] or rec["flag"]),
            "from": port_name(from_port),
            "to": port_name(to_port),
            "fromPos": [round(v, 3) for v in port_pos[from_id]] if from_id in port_pos and None not in port_pos[from_id] else None,
            "toPos": [round(v, 3) for v in port_pos[to_id]] if to_id in port_pos and None not in port_pos[to_id] else None,
            "cause": CAUSES.get(cause, cause.replace("_", " ").capitalize() if cause else None),
            "cause2": tidy(rec["cause_secondary"]), "attacker": tidy(rec["attacking_vessel"]),
            "lost": tidy(rec["lives_lost"]), "saved": tidy(rec["survivors"]), "crew": tidy(rec["crew_count"]),
            "cargo": tidy(rec["cargo_detail"] or rec["cargo"]),
            "text": narrative, "textCredit": nar_credit,
            "textLang": rec["text_lang"] if narrative else None,
            "textSummary": tidy(rec["concise_summary_en"]) if narrative and rec["text_lang"] else None,
            "accounts": [account(a) for a in json.loads(rec["accounts"] or "[]")],
            "sources": srcs, "url": rec["source_url"], "attribution": tidy(rec["attribution"]),
            "licence": tidy(rec["license_raw"]), "tier": rec["tier"],
            "richness": tidy(rec["richness_score"]), "mbes": bool(rec["mbes_supported"]),
            "photo": bool(rec["has_photo"]), "model": bool(rec["has_3d_model"]),
            "qualified": bool(rec["identity_qualified"]), "yearConflict": bool(rec["year_disagreement"]),
            "nSources": rec["n_sources"], "sea": tidy(rec["sea"]),
        }
        # share-alike texts go to their own files; the card keeps a mark that they exist
        sa = {}
        if rec["text_sa"] and d["text"]:
            sa.update(text=d.pop("text"), textCredit=d.pop("textCredit"), textLang=d.pop("textLang"),
                      textSummary=d.pop("textSummary"))
        # so do the attributes a share-alike source wrote in its own words
        prose = share_alike_prose(rec, lineage)
        if d["cargo"] and ("cargo_detail" in prose if rec["cargo_detail"] else "cargo" in prose):
            sa["cargo"] = d.pop("cargo")
        if d["cause2"] and "cause_secondary" in prose:
            sa["cause2"] = d.pop("cause2")
        sa_acc = [a for a in d["accounts"] if a.pop("sa", False)]
        d["accounts"] = [a for a in d["accounts"] if a not in sa_acc]
        if sa_acc:
            sa["accounts"] = sa_acc
        if sa:
            d["sa"] = 1
            shared[rec["wreck_id"]] = {k: v for k, v in sa.items() if keep_value(k, v)}
        details[rec["wreck_id"]] = {k: v for k, v in d.items() if keep_value(k, v)}
    rows_by_id = {w["id"]: w for w in W}

    print("· curated texts")
    stories = build_stories(con, obs, details, rows_by_id)
    for s in stories:
        # The record keeps the curated excerpt, its credits and the full text it quotes.
        w = rows_by_id[s["id"]]
        w["cls"] = s["cls"]
        w["name"] = s["title"]
        w["named"] = True
        det = details[s["id"]]
        det["lede"] = s["text"]
        det["ledeCredits"] = s["credits"]
        if s.get("dateNote"):
            det["dateNote"] = s["dateNote"]
        if s.get("date"):
            det["date"] = s["date"]
        det["text"] = s.pop("fullText")
        det["textCredit"] = s["credit"]
        used_sources.update(c["source"] for c in s["credits"])

    # draw order and reveal zooms: the most documented named wrecks first, for every record alike
    W.sort(key=lambda w: w["prio"])          # least important first: drawn first, under the rest
    n = len(W)
    lon = np.array([w["lon"] for w in W])
    lat = np.array([w["lat"] for w in W])
    x, y = merc(lon, lat)
    named = np.array([w["named"] for w in W])
    print("· reveal zooms for", int(named.sum()), "named wrecks")
    t1 = time.time()
    idx = np.nonzero(named)[0]
    order = np.argsort([-W[i]["prio"] for i in idx], kind="stable")
    rz = np.full(n, np.inf)
    rz[idx] = reveal_zooms(x[idx], y[idx], order)
    print(f"  ({time.time() - t1:.0f}s)  icons by z5: {(rz <= 5).sum()}, z8: {(rz <= 8).sum()}, z11: {(rz <= 11).sum()}")

    # columns
    lat_i = np.round(lat * 1000).astype(np.int32)
    lon_i = np.round(lon * 1000).astype(np.int32)
    cls_u = np.array([CLASS_CODE[w["cls"]] for w in W], np.uint8)
    flags = np.array([(1 if w["named"] else 0) | (2 if w["q"] else 0) for w in W], np.uint8)
    year_i = np.array([w["year"] for w in W], np.int16)
    rev = np.where(np.isfinite(rz), np.clip(np.round(rz * 16), 0, 254), 255).astype(np.uint8)
    # recorded depth in quarter metres (uint16); 65535 when the record gives none
    depth_q = np.array([65535 if w["depth"] is None else min(65534, max(0, round(w["depth"] * 4))) for w in W], np.uint16)
    ids = [w["id"] for w in W]
    assert all(re.fullmatch(r"gw_[0-9a-f]{20}", i) for i in ids)
    wrecks = {
        "n": n, "chunk": CHUNK,
        "lat": b64(lat_i), "lon": b64(lon_i), "cls": b64(cls_u), "flags": b64(flags), "year": b64(year_i),
        "reveal": b64(rev), "depth": b64(depth_q),
        "ids": "".join(i[3:] for i in ids),
        "names": [w["name"] for w in W],
    }

    print("· details")
    for f in list((OUT / "details").glob("d*.js")) + list((OUT / "details").glob("sa*.js")):
        f.unlink()
    nchunks = (n + CHUNK - 1) // CHUNK
    n_sa = 0
    for k in range(nchunks):
        part = [details[ids[i]] for i in range(k * CHUNK, min(n, (k + 1) * CHUNK))]
        txt = "WA_DETAILS(" + str(k) + "," + json.dumps(part, ensure_ascii=False, separators=(",", ":")) + ");\n"
        p = OUT / "details" / f"d{k}.js"
        p.write_text(txt, encoding="utf-8")
        p.chmod(0o600)
        sa = {str(i - k * CHUNK): shared[ids[i]] for i in range(k * CHUNK, min(n, (k + 1) * CHUNK)) if ids[i] in shared}
        if sa:
            n_sa += len(sa)
            p = OUT / "details" / f"sa{k}.js"
            p.write_text(SA_NOTICE + "WA_DETAILS_SA(" + str(k) + "," + json.dumps(sa, ensure_ascii=False, separators=(",", ":")) + ");\n",
                         encoding="utf-8")
            p.chmod(0o600)
    print("  share-alike texts kept apart for", n_sa, "records")

    print("· water names")
    seas = water_labels(frac)
    print("  ", len(seas))
    print("· towns")
    t1 = time.time()
    town_list = towns(frac)
    print(f"   {len(town_list)} ({time.time() - t1:.0f}s)")

    credits = json.loads((VIEW / "credits.json").read_text())
    src_credit = {}
    # every source a record names, drawn or not
    every = {s for (v,) in con.execute("SELECT DISTINCT unnest(string_split(sources, ' | ')) FROM g").fetchall() for s in [v.strip()] if s}
    for code in sorted(used_sources | every):
        c = credits["sources"][code]
        # A provider may have several licences in Core but only one in this map.
        if c["license"] == "multiple" and code in used_sources:
            variants = con.execute("""SELECT DISTINCT o.license, o.attribution
                FROM o JOIN g USING (wreck_id)
                WHERE g.record_kind = 'wreck_site' AND g.has_exact_coords
                  AND g.lat IS NOT NULL AND g.lon IS NOT NULL AND o.source = ?""", [code]).fetchall()
            if len(variants) != 1:
                raise ValueError(f"{code} requires per-record credit and licence")
            licence, credit = variants[0]
            terms = next(v["terms"] for v in c["variants"]
                         if v["license"] == licence and credit in v["credit"])
            c = {**c, "credit": credit, "license": licence, "terms": terms}
        src_credit[code] = {"credit": c["credit"], "license": c["license"],
                            "terms": c.get("terms"), "source": c.get("bulk") or c.get("source")}
        if code in ADDED:
            src_credit[code]["atlas"] = ADDED[code]["terms"]
            if code in SHARE_ALIKE:
                src_credit[code]["credit"] = c["credit"].split("; ", 1)[-1] if code == "MASS" else c["credit"]
    summary = json.loads((VIEW / "added.json").read_text())
    years = [w["year"] for w in W if w["year"]]
    stats = {
        "sites": n, "named": int(named.sum()), "curated": len(stories),
        "withDepth": int((depth_q != 65535).sum()),
        "records": summary.get("entities"), "coreRecords": summary.get("core_entities"),
        "addedRecords": summary.get("added_entities"),
        "yearMin": min(years), "yearMax": max(years),
        "classes": {c: int((cls_u == CLASS_CODE[c]).sum() - ((cls_u == CLASS_CODE[c]) & ~named).sum()) for c in CLASS_CODE},
        "unnamed": int((~named).sum()),
    }
    meta = {
        "built": dt.date.today().isoformat(),
        "snapshot": "GlobalWrecks Core with selected sources of GlobalWrecks Unified, delivery 1B (schema wreck-atlas/1b.1)",
        "stats": stats, "seas": seas, "towns": town_list, "sources": src_credit,
        "gebco": "GEBCO Compilation Group (2026) GEBCO 2026 Grid. doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa",
        "naturalEarth": "Natural Earth, 1:10m marine areas (public domain)",
        "geonames": "GeoNames (CC BY 4.0), populated places",
        "ports": credits.get("ports"),
        "excluded": credits.get("excluded"),
    }

    def write_js(name, var, obj):
        txt = f"/* generated by web/tools/build_world_data.py — do not edit */\nwindow.{var}=" + \
              json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + ";\n"
        path = OUT / name
        path.write_text(txt, encoding="utf-8")
        path.chmod(0o600)
        print(f"  wrote web/data/{name}  {len(txt.encode()) / 1024:.0f} KiB")

    write_js("wrecks.js", "WA_WRECKS", wrecks)
    write_js("meta.js", "WA_META", meta)
    print(f"· done ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
