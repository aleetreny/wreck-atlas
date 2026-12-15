"""Read only the frozen, public EA/UKHO intersection. Run scripts from the project root."""

import json
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pyproj
import rasterio as rio

from pipeline.uk_survey import survey

HERE = Path(__file__).resolve().parent
MBES = HERE.parent / "mbes"
# The original benchmark uses script-local imports.
sys.path.insert(0, str(MBES))


def read(path):
    return json.loads(path.read_bytes())


def require(test, message):
    if not test:
        raise ValueError(message)


def approved():
    pins = read(HERE / "snapshot.json")
    m = read(survey.OUT / "manifest.json")
    overlap = survey.OUT / "public_overlap.json"
    require(
        survey.sha(survey.POINTS) == pins["points_sha256"] == m["points_sha256"]
        and survey.sha(overlap) == pins["overlap_sha256"] == m["overlap_sha256"]
        and survey.sha(survey.RAW / survey.PROJ_GRID) == pins["ostn15_sha256"]
        and survey.PROJ_GRID in m["transform"],
        "EA inputs changed",
    )
    pyproj.datadir.append_data_dir(str(survey.RAW.resolve()))
    transform = pyproj.Transformer.from_pipeline(m["transform"])
    public = pq.read_table(
        survey.POINTS, columns=["source", "source_id", "lon", "lat"]
    ).to_pandas()
    hits = read(overlap)
    ids = {h["source_id"] for h in hits}
    require(
        len(hits) == len(ids) == 22 and all(h["source"] == "UKHO" for h in hits),
        "Unexpected EA public intersection",
    )
    records = public[(public.source == "UKHO") & public.source_id.isin(ids)].copy()
    require(
        len(records) == len(ids) and set(records.source_id) == ids, "UKHO key mismatch"
    )
    records["x"], records["y"] = transform.transform(
        records.lon.values, records.lat.values
    )
    records = records.set_index("source_id")
    result = {}
    for region, bounds in survey.REGIONS.items():
        path = survey.OUT / f"ea_PM_1531_{region}.tif"
        require(
            survey.sha(path)
            == m["rasters"][region]["sha256"]
            == pins["rasters"][region],
            "EA mosaic changed",
        )
        rows = [h for h in hits if h["raster"] == path.name]
        selected = records.loc[sorted(h["source_id"] for h in rows)]
        with rio.open(path) as src:
            require(
                src.crs.to_epsg() == 27700
                and src.bounds == bounds
                and src.res == (0.5, 0.5)
                and src.nodata == survey.NODATA
                and src.dtypes == ("float32",),
                "Invalid EA grid",
            )
            values = {h["source_id"]: h["elevation_m_odn"] for h in rows}
            for p in selected.itertuples():
                z = next(src.sample([(p.x, p.y)]))[0]
                require(
                    np.isfinite(z)
                    and survey.NODATA < z < 0
                    and float(z) == values[p.Index],
                    "UKHO centre mismatch",
                )
        result[region] = (path, selected)
    require(sum(len(v) for _, v in result.values()) == len(ids), "Missing EA mosaic")
    return result
