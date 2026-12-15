"""4 m elevation-only proposals and physical descriptors. No catalogue inputs."""

import numpy as np
from scipy import ndimage as ndi

PAD = 40
STEP = 4


def mean(z, radius):
    mask = np.isfinite(z)
    n = ndi.uniform_filter(mask.astype("f4"), radius * 2 + 1, mode="constant")
    total = ndi.uniform_filter(np.where(mask, z, 0), radius * 2 + 1, mode="constant")
    return total / np.maximum(n, 1e-4)


def mask_and_relief(z):
    ok = np.isfinite(z)
    m = ok.astype("f4")
    valid = ok & (ndi.uniform_filter(m, 24, mode="constant") >= 0.80)
    valid &= ndi.minimum_filter(m, 3, mode="constant") > 0
    valid[:PAD] = valid[-PAD:] = False
    valid[:, :PAD] = valid[:, -PAD:] = False
    return valid, np.where(ok, z - mean(z, 15), 0)


def propose(z, valid, lrm, fine, mid):
    baseline = valid & (lrm >= 0.6) & (lrm == ndi.maximum_filter(lrm, 21))
    # A shoulder on a large ridge need not dominate its whole 84 m neighbourhood.
    response = np.maximum(fine, mid * 0.58)
    possible = (
        valid & (response >= 0.12) & (response == ndi.maximum_filter(response, 11))
    )
    possible &= ~ndi.maximum_filter(baseline, 7)
    # Reserve additional capacity for locally isolated relief, not whole fields of dunes.
    more = np.flatnonzero(possible)
    limit = int(np.ceil(valid.sum() * STEP**2 * 65 / 1e6))
    if len(more) > limit:
        texture = ndi.uniform_filter(np.abs(fine), 39)
        priority = response.flat[more] / (0.045 + texture.flat[more])
        more = more[np.argsort(-priority, kind="stable")[:limit]]
    chosen = baseline.copy()
    chosen.flat[more] = True
    y, x = np.nonzero(chosen)
    return y, x, baseline[y, x]


def transects(z, y, x, peak):
    # 16 diameters centred on the summit. Opposite pairs cancel a planar trend.
    angles = np.arange(32) * np.pi / 16
    radii = np.array([1, 2, 3, 4, 6, 8, 12, 16, 22, 30, 38])[:, None]
    dy = np.rint(radii * np.sin(angles)).astype(int)
    dx = np.rint(radii * np.cos(angles)).astype(int)
    p = z[y[:, None, None] + dy, x[:, None, None] + dx]
    delta = z[y, x, None, None] - p
    delta = np.nan_to_num(delta)
    left, right = np.split(delta, 2, axis=-1)
    drop = (left + right) * 0.5
    small = np.minimum(left, right)
    results = [
        drop.mean(2),
        drop.std(2),
        drop.min(2),
        drop.max(2),
        small.mean(2),
        small.max(2),
        (small > peak[:, None, None] * 0.45).mean(2),
    ]
    # Joint signature along the most persistent ridge and perpendicular to it.
    for a, b in [(1, 5), (3, 8)]:
        i = drop[:, a:b].mean(1).argmin(1)
        ix = np.arange(len(y))
        longitudinal = drop[ix, :, i]
        transverse = drop[ix, :, (i + 8) % 16]
        results.extend(
            [longitudinal, transverse, (transverse - longitudinal) / peak[:, None]]
        )
    return results


def describe(z, y, x, lrm, fine, mid):
    # Batched indexing keeps cost proportional to the number of peaks.
    peak = np.maximum(0.1, mid[y, x])
    out = [a[y, x] for a in [lrm, fine, mid]]
    out.extend(transects(z, y, x, peak))
    dy, dx = np.mgrid[-30:31, -30:31]
    radius = np.hypot(dx, dy)
    # Dense in the core, sparse at range. Use measured cells only.
    lattice = (radius <= 10) | ((dx % 2 == 0) & (dy % 2 == 0))
    for lo, hi in [(0, 2.5), (2.5, 5), (5, 10), (10, 18), (18, 30)]:
        index = lattice & (radius >= lo) & (radius < hi)
        r, c = y[:, None] + dy[index], x[:, None] + dx[index]
        ok = np.isfinite(z[r, c])
        count = ok.sum(1).clip(1)
        for layer in (fine, mid, lrm):
            a = layer[r, c]
            center = layer[y, x]
            avg = (a * ok).sum(1) / count
            sigma = np.sqrt((((a - avg[:, None]) * ok) ** 2).sum(1) / count)
            high = np.where(ok, a, -np.inf).max(1)
            low = np.where(ok, a, np.inf).min(1)
            high[~np.isfinite(high)] = low[~np.isfinite(low)] = 0
            mad = (np.abs(a) * ok).sum(1) / count
            out += [
                avg,
                sigma,
                high,
                low,
                mad,
                (center - avg) / (0.025 + sigma),
                (center - high) / (0.025 + sigma),
                center / (0.025 + mad),
                -low / (0.1 + np.abs(center)),
            ]
    # Weighted horizontal moments at several contour levels.
    for layer in [fine, mid, lrm]:
        for fraction in [0.2, 0.55]:
            index = radius < 11
            u, v = dx[index].astype("f4"), dy[index].astype("f4")
            w = layer[y[:, None] + dy[index], x[:, None] + dx[index]]
            w = np.maximum(0, w - np.maximum(0.05, fraction * layer[y, x, None]))
            mass = w.sum(1)
            w /= mass[:, None].clip(1e-6)
            cx, cy = (w * u).sum(1), (w * v).sum(1)
            xx = (w * u**2).sum(1) - cx**2
            yy = (w * v**2).sum(1) - cy**2
            xy = (w * u * v).sum(1) - cx * cy
            out += [
                mass,
                np.hypot(cx, cy),
                xx + yy,
                np.hypot(xx - yy, 2 * xy) / (xx + yy + 0.01),
                (w**2).sum(1),
            ]
    return np.column_stack(out).astype("f4")


def scan(z):
    valid, lrm = mask_and_relief(z)
    total = int(valid.sum())
    if not total:
        return total, None
    fine = np.nan_to_num(z - mean(z, 3))
    mid = np.nan_to_num(z - mean(z, 8))
    y, x, base = propose(z, valid, lrm, fine, mid)
    if not len(y):
        return total, None
    F = np.vstack(
        [
            describe(z, y[i : i + 384], x[i : i + 384], lrm, fine, mid)
            for i in range(0, len(y), 384)
        ]
    )
    assert np.isfinite(F).all()
    return total, (y - PAD, x - PAD, base, F)
