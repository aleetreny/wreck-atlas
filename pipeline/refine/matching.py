"""One-to-one FROC with indivisible ties and per-region budgets."""

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_bipartite_matching
from scipy.spatial import cKDTree

BUDGETS = (0, 1, 5, 10, 25, 50, 100, 250, 500, 1000)


def suppress(xy, score, radius=60):
    """Greedy Euclidean NMS, independent of all chart information."""
    edges = cKDTree(xy).query_pairs(radius, output_type="ndarray")
    neighbours = [[] for _ in xy]
    for a, b in edges:
        neighbours[a].append(b)
        neighbours[b].append(a)
    keep = np.ones(len(xy), bool)
    for i in np.argsort(-score, kind="stable"):
        if keep[i] and neighbours[i]:
            keep[neighbours[i]] = False
    return keep


def graph(xy, chart, radius):
    sparse = cKDTree(xy).sparse_distance_matrix(
        cKDTree(chart), radius, output_type="coo_matrix"
    )
    links = {}
    for p, ref, distance in zip(sparse.row, sparse.col, sparse.data):
        links.setdefault(p, []).append((distance, ref))
    return {p: [j for _, j in sorted(v)] for p, v in links.items()}


def check_maximum(links, n, nchart, expected):
    """Independent sparse solver at operating thresholds. Omit isolated nodes."""
    edges = [(i, j) for i, row in links.items() if i < n for j in row]
    if not edges:
        assert expected == 0
        return
    rows, cols = np.array(edges).T
    rows = np.unique(rows, return_inverse=True)[1]
    matrix = csr_matrix(
        (np.ones(len(rows)), (rows, cols)), shape=(rows.max() + 1, nchart)
    )
    assert (
        np.count_nonzero(maximum_bipartite_matching(matrix, perm_type="column") >= 0)
        == expected
    )


def match(links, n, optimal):
    # Inserting one detection can augment a maximum matching by at most one.
    used, hit = {}, np.zeros(n, bool)

    def augment(i, seen):
        for j in links[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in used or (optimal and augment(used[j], seen)):
                used[j] = i
                return True
        return False

    for i in sorted(links):
        hit[i] = augment(i, set())
    return np.r_[0, np.cumsum(hit)]


def evaluate(xy, chart, score, area, radius=75, optimal=True, verify=False):
    assert (
        len(xy) == len(score) and np.isfinite(score).all() and len(chart) and area > 0
    )
    order = np.argsort(-score, kind="stable")
    scores = score[order]
    links = graph(xy[order], chart, radius)
    tp = match(links, len(xy), optimal)
    fp = np.arange(len(tp)) - tp
    ends = np.r_[0, np.flatnonzero(np.diff(scores)) + 1, len(xy)]
    curve = []
    for cap in BUDGETS:
        pos = np.searchsorted(fp[ends] * 1000 / area, cap, side="right") - 1
        n = int(ends[pos])
        assert fp[n] * 1000 / area <= cap
        if pos + 1 < len(ends):
            assert fp[ends[pos + 1]] * 1000 / area > cap
        if optimal and verify:
            check_maximum(links, n, len(chart), tp[n])
        curve.append(
            {
                "budget": cap,
                "tp": int(tp[n]),
                "fp": int(fp[n]),
                "fp_per_1000": fp[n] * 1000 / area,
                "recall": tp[n] / len(chart),
            }
        )
    reviews = min(len(scores), int(area * 100 / 1000))
    if optimal and verify:
        check_maximum(links, reviews, len(chart), tp[reviews])
        check_maximum(links, len(scores), len(chart), tp[-1])
    return {
        "curve": curve,
        "full_tp": int(tp[-1]),
        "full_fp": int(fp[-1]),
        "review100": {"tp": int(tp[reviews]), "fp": int(fp[reviews])},
        "ambiguous": sum(len(v) > 1 for v in links.values()),
    }
