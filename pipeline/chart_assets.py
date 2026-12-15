"""Assemble independently frozen, chart-centred batches without altering either index."""

import json
from pathlib import Path

from pipeline.acquire import atomic, sha
from pipeline.product import OUT, WORK

# Reviewed indexes, not discoverable by glob. A change requires a new input audit.
INDEXES = {
    "gallery": "3e269cfe6a7c757c96498ffecaa4a4513c72784ce86f243d0b189827d4e49ebd",
    "gallery_extra": "cbc61c716c34c3e29d129818fd83d904a3189bd421e31142f3d0d45888d20130",
    "gallery_fl": "a6ba8c3783ff9685c03f4c5f7129d3fa957401302e8a2f2bcabfa07742632b03",
}
SUFFIX = {"cog": ".tif", "png": ".png", "profile": ".json"}


def load(folder, expected):
    index = folder / "index.json"
    if (
        folder.resolve() != folder.absolute()
        or index.is_symlink()
        or sha(index) != expected
    ):
        raise ValueError("Unknown gallery index")
    return json.loads(index.read_bytes())


def entries(stage=False):
    rows = []
    for batch, digest in INDEXES.items():
        directory = OUT / batch
        if directory.absolute() != directory.resolve():
            raise ValueError("Symlink in gallery path")
        staged = {
            "gallery_fl": WORK / "transfer/gallery",
            "gallery_extra": WORK / "extra_charts",
        }
        src = staged.get(batch, directory) if stage else directory
        raw = load(src, digest)
        files = {"index.json"}
        for item in raw:
            sources = {"UKHO", "AWOIS", "ENC", "INFOMAR"}
            if batch == "gallery_extra":
                sources.update(["AUCHD", "WIID", "FKNMS"])
            if (
                item.get("chart_context_only") is not True
                or item.get("source") not in sources
                or not 0 < item["coverage"] <= 1
            ):
                raise ValueError("Not a charted record")
            for tag, suffix in SUFFIX.items():
                name = item[tag]
                f = src / name
                if (
                    Path(name).name != name
                    or f.suffix != suffix
                    or name in files
                    or f.is_symlink()
                    or sha(f) != item[tag + "_sha256"]
                ):
                    raise ValueError("Invalid chart asset")
                files.add(name)
                if src != directory:
                    dest = directory / name
                    if dest.is_symlink() or (dest.exists() and sha(dest) != sha(f)):
                        raise ValueError("Chart asset collision")
                    if not dest.exists():
                        atomic(dest, f.read_bytes())
            rows.append(
                dict(**item, directory=batch, partial_coverage=item["coverage"] < 0.50)
            )
        if files != {f.name for f in src.iterdir()}:
            raise ValueError("Unindexed gallery asset")
        if src != directory:
            ix = directory / "index.json"
            if ix.is_symlink() or (ix.exists() and sha(ix) != digest):
                raise ValueError("Chart index collision")
            if not ix.exists():
                atomic(ix, (src / "index.json").read_bytes())
    if len({(r["source"], str(r["source_id"])) for r in rows}) != len(rows):
        raise ValueError("Repeated gallery reference")
    return rows
