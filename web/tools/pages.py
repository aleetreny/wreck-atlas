"""Build an allowlisted static site. Uses only stdlib and a pinned data release on CI."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

WEB = Path(__file__).resolve().parents[1]
MANIFEST = WEB / "pages-data.json"
DIST = WEB / "dist"
STATIC = """index.html assets/paper.jpg assets/chart.jpg assets/rose.svg fonts/OFL.txt
css/atlas.css css/plates.css css/fonts.css js/archive.js js/atlas.js js/coast.js
js/figures.js js/render.js js/seafloor.js js/soundings.js js/voyage.js
cite/atlas.bib cite/atlas.ris cite/core.bib cite/core.ris""".split()
DATA = re.compile(
    r"data/(?:meta|wrecks|coast/(?:index|p\d+_\d+_\d+)|sea/(?:index|model|cells|p\d+_\d+_\d+)"
    r"|details/(?:d|sa)\d+|plates/(?:index|places|credits|abyss|words(?:-sa)?|(?:bed|page|sapage)\d+))\.js"
)
MAX_SIZE = 980_000_000


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def referenced(root):
    """Check every tile pack and detail chunk against its index."""
    def index(key):
        s = (root / "data" / (key + ".js")).read_text(encoding="utf-8")
        return json.loads(s[s.index("{"):s.rindex("}") + 1])

    names = {"data/meta.js", "data/wrecks.js", "data/sea/model.js", "data/sea/cells.js"}
    for layer in ["coast", "sea"]:
        names.add(f"data/{layer}/index.js")
        names.update(f"data/{layer}/p{k}.js" for k in index(layer + "/index")["packs"])
    marks, stats = index("wrecks"), index("meta")["stats"]
    require(marks["n"] == stats["sites"], "Chart mismatch")
    names.update(f"data/details/d{k}.js" for k in range((marks["n"] - 1) // marks["chunk"] + 1))
    names.update(f"data/plates/{key}.js" for key in ["index", "places", "credits", "abyss", "words", "words-sa"])
    names.update(f"data/plates/page{k}.js" for k in range((stats["records"] - 1) // 256 + 1))
    return names


def pack(directory, tag):
    require(re.fullmatch(r"chart-[\d.-]+", tag), "Invalid release tag")
    directory.mkdir(parents=True, exist_ok=True)
    require(not list(directory.glob("chart-*.zip")), "Use a new directory for each snapshot")
    data = WEB / "data"
    files = sorted(p for p in data.rglob("*.js") if DATA.fullmatch(p.relative_to(WEB).as_posix()))
    names = {p.relative_to(WEB).as_posix() for p in files}
    require(referenced(WEB) <= names, "Missing data packs")
    manifest = {"tag": tag, "files": len(files), "bytes": 0, "archives": {}}
    # Fixed order, timestamps and modes. Independent parts can be retried on slow connections.
    while files:
        path = directory / f"chart-{len(manifest['archives']) + 1:02d}.zip"
        size = 0
        with ZipFile(path, "x") as z:
            while files and size < 135_000_000:
                p = files.pop()
                rel = p.relative_to(WEB).as_posix()
                require(p.resolve() == p, "Symlink in web data")
                raw = p.read_bytes()
                require(b"data/restricted" not in raw and b"/Users/" not in raw, "Private reference in " + rel)
                z.writestr(ZipInfo(rel), raw, compress_type=ZIP_DEFLATED, compresslevel=2)
                size += len(raw)
        manifest["bytes"] += size
        manifest["archives"][path.name] = digest(path)
        print(path.name, path.stat().st_size, flush=True)
    require(manifest["bytes"] < MAX_SIZE, "Site too large")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    print(MANIFEST, manifest["files"], "files", manifest["bytes"], "bytes")


def build(directory):
    manifest = json.loads(MANIFEST.read_text())
    require(not DIST.is_symlink() and not DIST.exists(), "Move web/dist aside before building")
    archives = []
    for filename, expected in manifest["archives"].items():
        require(re.fullmatch(r"chart-\d+\.zip", filename), "Bad archive name")
        path = directory / filename
        require(digest(path) == expected, f"Checksum mismatch in {filename}")
        archives.append(path)
    DIST.mkdir()
    size = 0
    seen = set()
    for path in archives:
        with ZipFile(path) as z:
            for info in z.infolist():
                name = info.filename
                require(DATA.fullmatch(name) and name not in seen and not info.is_dir(), "Unexpected data member")
                seen.add(name)
                size += info.file_size
                require(size < MAX_SIZE, "Site too large")
                dest = DIST / name
                dest.parent.mkdir(exist_ok=True, parents=True)
                with z.open(info) as src, dest.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    require(len(seen) == manifest["files"] and size == manifest["bytes"], "Incomplete snapshot")
    require(referenced(DIST) <= seen, "Missing indexed files")
    for name in STATIC + ["CITATION.cff"]:
        src = (WEB.parent if name == "CITATION.cff" else WEB) / name
        require(src.resolve() == src and src.is_file(), "Invalid site asset " + name)
        dest = DIST / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(src, dest)
        size += dest.stat().st_size
    require(size < MAX_SIZE, "Site too large")
    print(f"Pages · {len(seen) + len(STATIC) + 1:,} files · {size:,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Directory containing the private release archives")
    parser.add_argument("--pack", metavar="TAG", help="Package audited web/data for a new data release")
    args = parser.parse_args()
    if args.pack:
        pack(args.directory, args.pack)
    else:
        build(args.directory)
