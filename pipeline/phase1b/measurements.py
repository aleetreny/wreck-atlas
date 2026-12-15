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
    ukho = d.source.eq("UKHO")
    if ukho.any():
        from pipeline.ukho_dates import archive

        dates = archive("data/raw/catalog/ukho.zip").set_index(
            "source_id", verify_integrity=True
        )
        ids = d.loc[ukho, "source_id"]
        if not ids.map(dates.wreck_id).eq(d.loc[ukho, "original_id"]).all():
            raise ValueError("UKHO provenance mismatch")
        first = ids.map(dates.first_valid)
        invalid = first.lt(d.loc[ukho, "year_sunk"]).fillna(False)
        d.loc[ukho, "discovery_year"] = first.mask(invalid).astype(float)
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


def enc_repeats(d):
    """Identical chart marks repeated across charts, without within-chart ambiguity."""
    enc = d[
        d.source.eq("ENC")
        & d.has_exact_coords
        & d.coord_precision.eq("exact")
        & d.position_quality.eq("chart_point")
        & d.chart.notna()
    ].sort_values("rid")
    keys = [
        "lat",
        "lon",
        "name",
        "depth_m",
        "narrative",
        "status",
        "position_quality",
        "record_kind",
    ]
    g = enc.groupby(keys, dropna=False, sort=False)
    n = g.rid.transform("size")
    keep = n.gt(1) & n.eq(g.chart.transform("nunique"))
    parents = g.rid.transform("first")
    child = keep & enc.rid.ne(parents)
    return dict(zip(enc.loc[child, "rid"], parents[child], strict=True))
