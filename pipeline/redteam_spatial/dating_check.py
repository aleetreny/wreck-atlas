"""Check the date bounds by explicitly scoring each vector of positive counts."""

import math
from collections import defaultdict

import numpy as np


def enumerate_cells(counts, blocks, lgcp, naive, expected):
    # Collapsing the binary labels by H3 cell preserves both metrics exactly.
    active = np.flatnonzero(counts)
    steps = 1 + counts[active]
    states = math.prod(map(int, steps))
    if states > 5_000_000:
        raise ValueError("Re-evaluate direct enumeration budget after data change")
    labels = np.asarray(blocks)[active]
    cells = (labels[:, None] == np.unique(labels)).astype("int64")

    # Explicit pairwise AUC credits, including ties, against all cells and against
    # the variable positive subset. No ranks or precomputed class statistics.
    def comparisons(values):
        score = np.maximum(np.asarray(values, dtype="float64"), 1e-12)
        order = np.sign(score[active, None] - score)
        credit = (order + 1) / 2
        return (
            credit.sum(axis=1),
            credit[:, active],
            np.log(score[active] / score.sum()),
        )

    l1, l2, lp = comparisons(lgcp)
    b1, b2, bp = comparisons(naive)
    series = defaultdict(list)
    total = len(counts)
    # Compute a fixed number of count configurations in each chunk.
    for start in range(1, states, 32768):
        rows = np.column_stack(
            np.unravel_index(np.arange(start, min(start + 32768, states)), tuple(steps))
        )
        n = rows.sum(axis=1)
        pos = (rows > 0).astype("float64")
        u = pos.sum(axis=1)
        # Remove the positive-positive pairs. The denominator includes all non-positive cells.
        delta = ((pos @ (l1 - b1)) - ((pos @ (l2 - b2)) * pos).sum(axis=1)) / (
            u * (total - u)
        )
        nats = rows @ (lp - bp) / n
        effective = n * n / np.square(rows @ cells).sum(axis=1)
        paired = (delta > 0) & (nats > 0)
        for k in np.unique(n):
            s = n == k
            series[int(k)].append(
                (
                    delta[s].min(),
                    delta[s].max(),
                    nats[s].min(),
                    nats[s].max(),
                    effective[s].max(),
                    paired[s].any(),
                    paired[s].all(),
                )
            )
    if set(series) != {r["events"] for r in expected}:
        raise ValueError("Missing event totals")
    for r in expected:
        observations = np.asarray(series[r["events"]])
        names = (
            "min_auc",
            "max_auc",
            "min_nats",
            "max_nats",
            "max_effective_blocks",
            "possible_gain_both",
            "certain_gain_both",
        )
        for col, name in enumerate(names):
            fn = min if name.startswith("min") or name == "certain_gain_both" else max
            if not np.isclose(fn(observations[:, col]), r[name], atol=1e-12, rtol=0):
                raise ValueError("Date bounds mismatch for " + name)
    return states - 1
