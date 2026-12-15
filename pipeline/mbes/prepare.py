"""Stream ZIP members to one temporary file at a time and retile for random access."""

import json
import shutil
import sys

import numpy as np
import rasterio
from acquire import GALLERY, PRIVATE, RAW, WORK, setup
from rasterio.windows import Window

try:
    from zipfile_deflate64 import ZipFile
except ModuleNotFoundError:
    sys.path.append(str(WORK / "deps"))
    from zipfile_deflate64 import ZipFile


def guard(size):
    used = sum(
        p.stat().st_size
        for folder in (RAW, WORK, PRIVATE, GALLERY)
        for p in folder.rglob("*")
        if p.is_file()
    )
    if used + size > 26 * 1024**3:
        raise OSError("MBES disk reserve would be breached")


def convert(archive):
    scratch = WORK / "scratch.tif"
    with ZipFile(archive) as z:
        names = sorted(
            n
            for n in z.namelist()
            if n.lower().endswith((".tif", ".tiff")) and "__MACOSX" not in n
        )
        print(archive.name, len(names), flush=True)
        for i, name in enumerate(names):
            outfile = WORK / f"{archive.stem}_{i}.tif"
            if outfile.exists():
                continue
            tmp = outfile.with_suffix(".temp")
            guard(z.getinfo(name).file_size + 1024**3)
            try:
                with z.open(name) as src, scratch.open("wb") as dest:
                    shutil.copyfileobj(src, dest, 1024**2)
                with rasterio.open(scratch) as src:
                    print(
                        name,
                        src.shape,
                        src.res,
                        src.count,
                        src.dtypes,
                        src.nodata,
                        src.crs.to_epsg() if src.crs else None,
                        flush=True,
                    )
                    if not src.crs or src.count != 1:
                        continue
                    with rasterio.open(
                        tmp,
                        "w",
                        driver="GTiff",
                        width=src.width,
                        height=src.height,
                        count=1,
                        crs=src.crs,
                        transform=src.transform,
                        dtype="float32",
                        nodata=np.nan,
                        tiled=True,
                        blockxsize=256,
                        blockysize=256,
                        compress="deflate",
                        predictor=3,
                        sparse_ok=True,
                        BIGTIFF="IF_SAFER",
                    ) as dst:
                        dst.update_tags(member=name)
                        for row in range(0, src.height, 256):
                            w = Window(0, row, src.width, min(256, src.height - row))
                            x = src.read(
                                1, window=w, masked=True, out_dtype="float32"
                            ).filled(np.nan)
                            x[np.abs(x) > 12000] = np.nan
                            if np.isfinite(x).any():
                                dst.write(x, 1, window=w)
                tmp.replace(outfile)
            finally:
                scratch.unlink(missing_ok=True)
                tmp.unlink(missing_ok=True)


def extract_depth(archive):
    """Select only the named CC BY multibeam product, excluding co-packaged derivatives."""
    key = archive.stem[3:]
    props = json.loads((RAW / (key + ".geojson")).read_bytes())["features"][0][
        "properties"
    ]
    if (
        props["LEGAL_CONS"] != "Creative Commons - Attribution 4.0 International"
        or props["BATHY_TYPE"] != "Multibeam"
        or props["EMBARGO"] != "No"
        or not props["DATA_URL"].endswith(
            "/"
            + json.loads((RAW / (archive.name + ".json")).read_bytes())["url"].split(
                "/"
            )[-1]
        )
    ):
        raise ValueError("Australian product eligibility changed")
    with ZipFile(archive) as z:
        names = [
            n
            for n in z.namelist()
            if n.endswith(("_cog.tif", "_cog.tiff"))
            and "Backscatter" not in n
            and "Sandringham_Bathymetry" not in n
            and "_5m_" not in n
        ]
        if len(names) != 1:
            raise ValueError("Check archive members")
        name = names[0]
        dst = WORK / ("depth_" + key + ".tif")
        tmp = dst.with_suffix(".part")
        guard(z.getinfo(name).file_size)
        try:
            with z.open(name) as src, tmp.open("wb") as stream:
                shutil.copyfileobj(src, stream, 1024**2)
            with rasterio.open(tmp) as source:
                assert source.crs.is_projected and source.count == 1
                assert 0.5 <= min(source.res) <= max(source.res) <= 2
            tmp.replace(dst)
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    setup()
    with rasterio.Env(GDAL_CACHEMAX=128 * 1024**2):
        for p in sorted(RAW.glob("*.zip"), key=lambda p: p.stat().st_size):
            if p.name.startswith(
                ("au_Port_", "au_Peterborough", "au_NSW_Shellharbour")
            ):
                extract_depth(p)
            else:
                convert(p)
