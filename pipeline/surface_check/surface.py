"""One owner per submerged pixel. Only compatible survey layers supply context."""

from collections import defaultdict
import hashlib

import numpy as np
from pyproj import Proj, Transformer
from scipy.spatial import cKDTree

from pipeline.refine.profiles import PAD, STEP, mask_and_relief
from pipeline.transfer.surface import Components

from .inputs import EPSG, KINDS, SENSORS, SIZE, STRATA, require
from .separation import SPAN

SOURCES = {
    "uk": ["UKHO"],
    "ireland": ["INFOMAR", "UKHO"],
    "australia": ["AUCHD"],
    "nz": ["NZ_LINZ"],
}
COLUMNS = "has_exact_coords is_primary_official record_kind lat lon source rid wreck_id".split()
CODES = [(kind, s) for kind in SENSORS for s in STRATA]


def merge(windows, counts):
    layers, owners = {}, {}
    counts["input_pixels"] = counts["overlapping_pixels"] = 0
    for w in sorted(windows, key=lambda item: item.priority):
        if w.cell not in owners:
            owners[w.cell] = np.zeros((SIZE, SIZE), "u1")
        owner = owners[w.cell]
        measured = np.isfinite(w.z)
        take = measured & (owner == 0)
        counts["input_pixels"] += int(measured.sum())
        counts["overlapping_pixels"] += int(measured.sum() - take.sum())
        if take.any():
            key = w.cell, w.group
            if key not in layers:
                layers[key] = np.full_like(w.z, np.nan)
            layers[key][take] = w.z[take]
            owner[take] = 1 + CODES.index((w.sensor, w.meta["stratum"]))
    require(
        sum(np.count_nonzero(a) for a in owners.values())
        == counts["input_pixels"] - counts["overlapping_pixels"]
    )
    return layers, owners


def padded(layers, cell, group):
    col, row = cell
    z = np.full((SIZE + PAD * 2,) * 2, np.nan, "f4")
    spans = [(-1, SIZE - PAD, 0, PAD), (0, 0, PAD, SIZE), (1, 0, SIZE + PAD, PAD)]
    for dc, x, i, width in spans:
        for dr, y, j, height in spans:
            part = layers.get(((col + dc, row - dr), group))
            if part is not None:
                z[j : j + height, i : i + width] = part[y : y + height, x : x + width]
    return z


def support(region, layers, owners):
    """Return regional aggregates and transient masks. Never run a proposal generator here."""
    proj = Proj(EPSG[region])
    info = {
        kind: {
            "pixels": 0,
            "km2": 0.0,
            "components": 0,
            "largest_km2": 0.0,
            "strata": {s: {"measured": 0, "pixels": 0, "km2": 0.0} for s in STRATA},
        }
        for kind in SENSORS
    }
    valid = {cell: np.zeros_like(a) for cell, a in owners.items()}
    pieces = defaultdict(Components)
    weights = {}
    for cell, group in sorted(layers):
        if cell not in weights:
            lon, lat = proj(*((np.asarray(cell) + 0.5) * SPAN), inverse=True)
            weights[cell] = STEP**2 / 1e6 / proj.get_factors(lon, lat).areal_scale
            require(0 < weights[cell] < np.inf)
        mask = mask_and_relief(padded(layers, cell, group))[0][PAD:-PAD, PAD:-PAD]
        if not mask.any():
            continue
        require(not valid[cell][mask].any() and owners[cell][mask].all())
        valid[cell][mask] = owners[cell][mask]
        pieces[group].add(cell, mask, weights[cell])

    for group, components in pieces.items():
        _, result = components.finish()
        row = info[KINDS[group[1]]]
        row["components"] += result["components"]
        row["pixels"] += result["pixels"]
        row["km2"] += result["km2"]
        row["largest_km2"] = max(row["largest_km2"], result["largest_km2"])

    digest = hashlib.sha256()
    for cell in sorted(valid):
        digest.update(valid[cell].tobytes())
        n = np.bincount(owners[cell].ravel(), minlength=len(CODES) + 1)
        v = np.bincount(valid[cell].ravel(), minlength=len(CODES) + 1)
        for i, (kind, s) in enumerate(CODES, 1):
            t = info[kind]["strata"][s]
            t["measured"] += int(n[i])
            t["pixels"] += int(v[i])
            t["km2"] += float(v[i] * weights[cell])
    for row in info.values():
        require(row["pixels"] == sum(t["pixels"] for t in row["strata"].values()))
        require(abs(row["km2"] - sum(t["km2"] for t in row["strata"].values())) < 1e-7)
        row["fp_budget_at_100"] = int(row["km2"] * 100 / 1000)
    return valid, info, digest.hexdigest()


def catalogue(d, prior):
    require(
        d.rid.is_unique and not d[["rid", "source", "wreck_id"]].isna().any(axis=None),
        "Invalid linked keys",
    )
    for flag in ("has_exact_coords", "is_primary_official"):
        require(
            d[flag].dtype.kind == "b" and not d[flag].isna().any(),
            "Expected boolean catalogue flags",
        )
    # Block aliases even when the old key itself is now classified as approximate.
    veto = set(d.loc[d.rid.isin(prior), "wreck_id"])
    eligible = (
        d.has_exact_coords & d.is_primary_official & d.record_kind.eq("wreck_site")
    )
    sites = d.loc[eligible].copy()
    require(sites.lat.between(-90, 90).all() and sites.lon.between(-180, 180).all())
    sites["prior"] = sites.wreck_id.isin(veto)
    return sites


def project(region, sites):
    projection = Transformer.from_crs(4326, EPSG[region], always_xy=True)
    x, y = projection.transform(sites.lon.to_numpy(), sites.lat.to_numpy())
    # Guard against a back-side alias of a projection far outside its intended area.
    lon, lat = projection.transform(x, y, direction="INVERSE")
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(lon) & np.isfinite(lat)
    idx = np.flatnonzero(ok)
    back = sites.iloc[idx]
    close = (np.abs((lon[idx] - back.lon.to_numpy() + 180) % 360 - 180) < 1e-4) & (
        np.abs(lat[idx] - back.lat.to_numpy()) < 1e-4
    )
    idx = idx[close]
    return sites.iloc[idx].assign(x=x[idx], y=y[idx]).reset_index(drop=True)


def on_support(points, valid):
    """Half-open ownership, including exact northern and western block edges."""
    labels = np.zeros(len(points), "u1")
    if len(points) and valid:
        x, y = points[["x", "y"]].to_numpy().T
        col, row = np.floor(x / SPAN), np.ceil(y / SPAN) - 1
        for cell, mask in valid.items():
            i = np.flatnonzero((col == cell[0]) & (row == cell[1]))
            if len(i):
                a = np.floor(((cell[1] + 1) * SPAN - y[i]) / STEP).astype(int)
                b = np.floor((x[i] - cell[0] * SPAN) / STEP).astype(int)
                labels[i] = mask[a, b]
    return points.loc[labels > 0].assign(code=labels[labels > 0]).copy()


def group_references(region, usable, counts):
    order = {s: i for i, s in enumerate(SOURCES[region])}
    ranked = usable.assign(priority=usable.source.map(order).fillna(len(order)))
    unique = ranked.sort_values(["priority", "source", "rid"]).drop_duplicates(
        "wreck_id"
    )
    xy = unique[["x", "y"]].to_numpy(dtype=float)
    tree = cKDTree(xy)
    keep = np.ones(len(xy), bool)
    for i, j in sorted(tree.query_pairs(75)):
        if keep[i]:
            keep[j] = False
    selected = unique.loc[keep]
    counts["reference_rows"] = len(usable)
    counts["repeated_entities"] = len(usable) - len(unique)
    counts["nearby_centres"] = len(unique) - len(selected)
    require(not cKDTree(xy[keep]).query_pairs(75))
    return selected


def references(region, sites, valid, info, counts, veto):
    supported = on_support(project(region, sites), valid)
    counts["reference_rows_vetoed"] = int(supported.prior.sum())
    usable = supported.loc[~supported.prior]
    veto(region, usable[["lon", "lat"]].to_numpy())
    selected = group_references(region, usable, counts)
    charts = {}
    for kind in SENSORS:
        for s in STRATA:
            code = 1 + CODES.index((kind, s))
            info[kind]["strata"][s]["references"] = int(selected.code.eq(code).sum())
        codes = [1 + CODES.index((kind, s)) for s in STRATA]
        subset = selected[selected.code.isin(codes)]
        comparable = subset[subset.source.isin(SOURCES[region])]
        charts[kind] = tuple(
            d[["x", "y"]].to_numpy(dtype=float) for d in (subset, comparable)
        )
        info[kind].update(n=len(subset), comparable_n=len(comparable))
    return charts, set(selected.wreck_id)
