#!/usr/bin/env python3
"""Generate the static assets of the atlas page.

* web/assets/paper.jpg: a seamless laid-paper tile (periodic noise, no external image).
* web/css/fonts.css: IM FELL types (SIL Open Font License, Igino Marini) subset to Latin
  and embedded as WOFF data URIs, so the page also renders when opened from disk.

The TTF sources are read from --fonts (the OFL originals); the licence text is copied
to web/fonts/OFL.txt.
"""
from __future__ import annotations

import argparse
import base64
import io
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"

FACES = [
    # family, file, style
    ("IM Fell English", "IMFeENrm28P.ttf", "normal"),
    ("IM Fell English", "IMFeENit28P.ttf", "italic"),
    ("IM Fell English SC", "IMFeENsc28P.ttf", "normal"),
    ("IM Fell French Canon", "IMFeFCrm28P.ttf", "normal"),
    ("IM Fell French Canon", "IMFeFCit28P.ttf", "italic"),
    ("IM Fell Great Primer", "IMFeGPrm28P.ttf", "normal"),
]


def periodic_noise(n, beta, rng):
    """Gaussian noise with a 1/f^beta spectrum; periodic, hence seamless when tiled."""
    f = np.fft.fftfreq(n)
    fx, fy = np.meshgrid(f, f)
    r = np.hypot(fx, fy)
    r[0, 0] = 1
    spec = (rng.normal(size=(n, n)) + 1j * rng.normal(size=(n, n))) / r ** beta
    spec[0, 0] = 0
    out = np.real(np.fft.ifft2(spec))
    return (out - out.mean()) / out.std()


def paper(path: Path, n=1024, seed=7):
    rng = np.random.default_rng(seed)
    base = np.array([244, 237, 217], float)          # sampled from the reference sheet
    mott = periodic_noise(n, 1.9, rng)                 # broad, soft clouding
    grain = periodic_noise(n, 0.6, rng)                # fine tooth
    lum = 2.6 * mott + 1.3 * grain
    img = base[None, None, :] + lum[..., None] * np.array([1.0, 1.0, 1.15])[None, None, :]
    # warm foxing: a few very faint, large, warm blotches
    fox = periodic_noise(n, 2.6, rng)
    img += np.clip(fox - 1.4, 0, None)[..., None] * np.array([-1.5, -3.2, -6.0])
    # sparse fibres and specks, drawn on their own layer and softened
    from scipy import ndimage
    fib = np.zeros((n, n))
    for _ in range(150):
        cx, cy = rng.uniform(0, n, 2)
        ang = rng.uniform(0, np.pi)
        length = rng.uniform(4, 22)
        t = np.linspace(-length / 2, length / 2, 40)
        px = (cx + t * np.cos(ang) + 0.5 * np.sin(t / 3)) % n
        py = (cy + t * np.sin(ang)) % n
        shade = rng.uniform(3, 9)
        for x, y in zip(px.astype(int), py.astype(int)):
            fib[y, x] = max(fib[y, x], shade)
    for _ in range(700):
        x, y = rng.integers(0, n, 2)
        fib[y, x] = max(fib[y, x], rng.uniform(4, 14))
    fib = ndimage.gaussian_filter(fib, 0.7, mode="wrap") * 2.2
    img -= fib[..., None] * np.array([0.85, 0.92, 1.0])
    img = np.clip(img, 0, 255).astype(np.uint8)
    Image.fromarray(img).save(path, quality=90, optimize=True, progressive=True)


def fonts(src: Path, css: Path):
    from fontTools import subset
    from fontTools.ttLib import TTFont

    unicodes = list(range(0x20, 0x7F)) + list(range(0xA0, 0x180)) + [
        0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026, 0x2022, 0x2032, 0x2033, 0x00B0,
        0x2190, 0x2192, 0x2212, 0x00D7, 0x2009, 0x200A, 0x2116, 0x0100, 0x0101]
    rules = ["/* IM FELL types by Igino Marini, SIL Open Font License 1.1 (web/fonts/OFL.txt). */"]
    for family, fname, style in FACES:
        f = TTFont(src / fname)
        opts = subset.Options()
        opts.flavor = "woff"
        opts.layout_features = ["*"]
        opts.name_IDs = ["*"]
        opts.notdef_outline = True
        sub = subset.Subsetter(opts)
        sub.populate(unicodes=unicodes)
        sub.subset(f)
        buf = io.BytesIO()
        f.flavor = "woff"
        f.save(buf)
        b64 = base64.b64encode(buf.getvalue()).decode()
        rules.append(
            f"@font-face{{font-family:'{family}';font-style:{style};font-weight:400;font-display:block;"
            f"src:url(data:font/woff;base64,{b64}) format('woff');}}")
        print(f"  {fname}: {len(buf.getvalue()) / 1024:.0f} KiB woff")
    css.write_text("\n".join(rules) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonts", type=Path, required=True, help="folder with the OFL IM FELL .ttf files")
    a = ap.parse_args()
    (WEB / "assets").mkdir(parents=True, exist_ok=True)
    (WEB / "css").mkdir(parents=True, exist_ok=True)
    (WEB / "fonts").mkdir(parents=True, exist_ok=True)
    paper(WEB / "assets" / "paper.jpg")
    print("  paper.jpg")
    fonts(a.fonts, WEB / "css" / "fonts.css")
    lines = (a.fonts / "OFL.txt").read_text().splitlines()
    (WEB / "fonts" / "OFL.txt").write_text("\n".join(s.rstrip() for s in lines).rstrip() + "\n")


if __name__ == "__main__":
    main()
