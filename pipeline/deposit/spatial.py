"""Coarse counts with no record-to-cell crosswalk, and centre-line relief only."""

import hashlib
import json
import math
from collections import defaultdict
from statistics import median

import h3
import pyarrow as pa
import pyarrow.parquet as pq
from shapely import affinity, to_wkb
from shapely.geometry import MultiPolygon, Polygon, box, mapping


def polygon(cell):
    ring = [(lon, lat) for lat, lon in h3.cell_to_boundary(cell)]
    if max(x for x, y in ring) - min(x for x, y in ring) <= 180:
        return MultiPolygon([Polygon(ring)])
    poly = Polygon([(x + 360 if x < 0 else x, y) for x, y in ring])
    low = poly.intersection(box(0, -90, 180, 90))
    high = affinity.translate(poly.intersection(box(180, -90, 360, 90)), xoff=-360)
    return MultiPolygon([low, high])


def grid(c, csv_dir, parquet_dir):
    groups = defaultdict(set)
    counts = defaultdict(int)
    for x, y in c.execute("""SELECT lon,lat FROM e WHERE record_kind='wreck_site'
                            AND coord_precision='exact'""").fetchall():
        key = h3.latlng_to_cell(y, x, 2)
        groups[key].add((x, y))
        counts[key] += 1
    features, records = [], []
    for cell in sorted(groups):
        if len(groups[cell]) < 10:
            continue
        p = polygon(cell)
        if not p.is_valid or any(g.bounds[2] - g.bounds[0] > 180 for g in p.geoms):
            raise ValueError("Invalid grid geometry")
        row = {"h3_r2": cell, "sites": counts[cell], "positions": len(groups[cell])}
        features.append({"type": "Feature", "properties": row, "geometry": mapping(p)})
        records.append(dict(**row, geometry=to_wkb(p, byte_order=1)))
    (csv_dir / "grid.geojson").write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": features}, separators=(",", ":")
        )
        + "\n"
    )
    meta = {
        "version": "1.0.0",
        "primary_column": "geometry",
        "columns": {
            "geometry": {"encoding": "WKB", "geometry_types": ["MultiPolygon"]}
        },
    }
    t = pa.Table.from_pylist(records).replace_schema_metadata(
        {b"geo": json.dumps(meta).encode()}
    )
    pq.write_table(t, parquet_dir / "grid.geo.parquet", compression="zstd")
    shown = sum(row["sites"] for row in records)
    return {
        "cells": len(records),
        "shown": shown,
        "omitted": sum(counts.values()) - shown,
    }


def section(values):
    valid = [x for x in values if x is not None]
    if not valid or len(valid) * 2 < len(values):
        return None
    if not all(math.isfinite(x) for x in valid):
        raise ValueError("Invalid measurement")
    centre = median(valid)
    return [None if x is None else round(x - centre, 4) for x in values]


def profiles(c, read_verified, root):
    # One usable pair per entity. Keep repeated measurement identity explicitly.
    options = c.execute("""
        SELECT g.wreck_id, g.rid, g.product, g.credit, g.coverage, g.profile,
               g.dx_m, g.dy_m
        FROM g JOIN e USING(wreck_id) JOIN o ON o.rid=g.rid AND o.wreck_id=g.wreck_id
        WHERE g.has_exact_coords AND g.source_kind='multibeam' AND g.coverage>=0.5
        AND NOT g.partial_coverage AND e.record_kind='wreck_site'
        AND e.has_exact_coords AND o.is_primary_official AND o.coord_precision='exact'
        AND g.product IN ('BAG','BlueTopo','NCEI','INFOMAR')
        ORDER BY g.wreck_id,g.coverage DESC, g.dx_m,g.rid,g.profile
    """).fetchall()
    written, ids = set(), set()
    links = []
    for wid, rid, product, credit, coverage, path, dx, dy in options:
        if wid in written:
            continue
        data = json.loads(read_verified("gallery/" + path))
        axes = [data[k] for k in ("west_east", "north_south")]
        values = [section(row["elevation_m"]) for row in axes]
        if None in values:
            continue
        if any(
            step <= 0 or abs(ax["step_m"] - step) > 1e-6
            for ax, step in zip(axes, (dx, dy), strict=True)
        ):
            raise ValueError("Inconsistent section spacing")
        body = ["axis,sample,offset_m,relief_m"]
        for axis, step, arr in zip(("WE", "NS"), (dx, dy), values, strict=True):
            for i, h in enumerate(arr):
                offset = (i - len(arr) // 2) * step
                body.append(f"{axis},{i},{offset:.6f},{'' if h is None else h}")
        encoded = ("\n".join(body) + "\n").encode()
        key = "p_" + hashlib.sha256(encoded).hexdigest()[:24]
        f = root / "sections" / (key + ".csv")
        if key not in ids:
            f.write_bytes(encoded)
            ids.add(key)
        elif f.read_bytes() != encoded:
            raise ValueError("Collision")
        links.append(
            {
                "wreck_id": wid,
                "rid": rid,
                "section_id": key,
                "product": product,
                "coverage": coverage,
                "credit": credit,
            }
        )
        written.add(wid)
    return links
