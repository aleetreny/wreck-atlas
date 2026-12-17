"""Reproduce the map-selection example without any non-standard packages."""

import csv
import sys
from collections import Counter
from pathlib import Path


def in_window(year, sample):
    if not 1850 <= year <= 1949:
        return False
    wartime = 1914 <= year <= 1918 or 1939 <= year <= 1945
    matching = 1864 <= year <= 1868 or 1889 <= year <= 1895
    if sample == "omit_war_years":
        return not wartime
    if sample == "matched_38_years":
        return not (wartime or matching)
    if sample != "full_50_years":
        raise ValueError(sample)
    return True


def contrast(records):
    counts = Counter()
    for source, year, located in records:
        if year is None or source not in {"WIID", "AUCHD"}:
            continue
        for sample in ("full_50_years", "omit_war_years", "matched_38_years"):
            if in_window(year, sample):
                start = year // 50 * 50
                counts[source, sample, start, "all"] += 1
                counts[source, sample, start, "located"] += int(located)
    for source, sample, start in sorted({k[:3] for k in counts}):
        n = counts[source, sample, start, "all"]
        m = counts[source, sample, start, "located"]
        yield {
            "source": source,
            "sample": sample,
            "start_year": start,
            "end_year": start + 49,
            "records": n,
            "located": m,
            "share_pct": round(100 * m / n, 3),
        }


def from_csv(root):
    with (root / "tables/observations.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["reported_year_sunk"]:
                yield (
                    row["source"],
                    int(row["reported_year_sunk"]),
                    row["coord_precision"] == "exact",
                )


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent
    result = list(contrast(from_csv(root)))
    with (root / "study/selection.csv").open(encoding="utf-8", newline="") as f:
        expected = list(csv.DictReader(f))
    if (
        len(result) != 12
        or [{k: str(v) for k, v in row.items()} for row in result] != expected
    ):
        raise SystemExit("The archived figures do not match observations.csv")
    for r in result:
        print(
            "{source:<6s} {sample:20s} {start_year}-{end_year} {located:4d} / {records:4d} ({share_pct:.1f}%)".format(
                **r
            )
        )
    print("All 12 counts reproduced. Records are not exposure-adjusted loss rates.")
