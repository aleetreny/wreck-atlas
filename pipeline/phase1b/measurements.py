"""Interpret positions and source dates after ingestion, preserving raw observations."""

import pandas as pd
from pipeline.phase1b.queues import OBS


def calibrated(d):
    d = d.copy()
    d["as_ingested_exact"] = d.has_exact_coords
    d["has_exact_coords"] = d.has_exact_coords & d.coord_precision.eq("exact")
    linz = d.source.eq("NZ_LINZ")
    d["source_year"] = d.discovery_year.where(linz)
    d.loc[linz, "discovery_year"] = pd.NA
    return d


def observations():
    return calibrated(pd.read_parquet(OBS))


def repeats(d):
    n = d[d.source.eq("external_no_ra_kulturminner")].copy()
    n["prefix"] = n.source_id.str[:4]
    n["suffix"] = n.source_id.str[4:]
    cols = [
        "suffix",
        "source_url",
        "name",
        "narrative",
        "lat",
        "lon",
        "status",
        "record_kind",
    ]
    loc = n[n.prefix.eq("lok:")]
    item = n[n.prefix.eq("enk:")]
    joined = item.merge(loc, on=cols, validate="1:1", suffixes=("_item", "_location"))
    if joined.suffix.eq("").any() or joined.source_url.isna().any():
        raise ValueError("Missing inventory reference")
    return dict(zip(joined.rid_item, joined.rid_location, strict=True))
