"""UKHO uses both bare years and real compact calendar dates in detection columns."""

import pandas as pd


def parse(s):
    s = s.str.strip()
    dates = pd.to_datetime(
        s.where(s.str.fullmatch(r"\d{8}")), format="%Y%m%d", errors="coerce"
    )
    years = pd.to_numeric(s.where(s.str.fullmatch(r"\d{4}")), errors="coerce").fillna(
        dates.dt.year
    )
    return years.where(years.between(1500, 2026)).astype("Int32"), dates


def archive(path):
    raw = pd.read_csv(
        path,
        sep="\t",
        dtype=str,
        keep_default_na=False,
        usecols=[
            "wreck_id",
            "last_amended_date",
            "last_detection_year",
            "original_detection_year",
        ],
    )
    g = raw.groupby("wreck_id")
    raw["source_id"] = raw.wreck_id.where(
        g.wreck_id.transform("size").eq(1),
        raw.wreck_id + "." + (g.cumcount() + 1).astype(str),
    )
    raw["amended"] = pd.to_datetime(
        raw.last_amended_date, format="%Y%m%d", errors="coerce"
    ).dt.year
    original, start = parse(raw.original_detection_year)
    last, end = parse(raw.last_detection_year)
    bad = last.lt(original).fillna(False) | end.lt(start)
    raw["first_valid"] = original.mask(bad)
    raw["latest"] = last.mask(bad)
    raw["detection_conflict"] = bad
    return raw
