"""Quantify fragmentation of the measured and scorable regions without exporting geometry."""

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio as rio
from acquire import PRIVATE, WORK, save
from features import RADIUS, SIDE
from grid import GRID, METRES, secure
from scipy import ndimage as ndi


def component(data):
    labels, n = ndi.label(data)
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    sizes[0] = 0
    return sizes, [
        e.copy() for e in [labels[0], labels[:, -1], labels[-1], labels[:, 0]]
    ]


def inspect(file):
    with rio.open(GRID / file) as src:
        valid = np.isfinite(src.read(1))
    mask = valid.astype("f4")
    score = valid & (ndi.uniform_filter(mask, SIDE, mode="constant") >= 0.8)
    score &= ndi.minimum_filter(mask, 3, mode="constant") > 0
    score[:RADIUS] = score[-RADIUS:] = False
    score[:, :RADIUS] = score[:, -RADIUS:] = False
    return component(valid), component(score)


def summarize(items):
    # Only edge labels can connect two different source windows.
    parent = {}
    sizes = {}
    largest = total = 0

    def root(a):
        while a in parent:
            a = parent[a]
        return a

    for (col, row), (count, edges) in items.items():
        total += int(count.sum())
        largest = max(largest, int(count.max()))
        for side, neighbor in enumerate(((col, row + 1), (col + 1, row))):
            if neighbor not in items:
                continue
            other, edge = items[neighbor]
            left, right = edges[side], edge[side + 2]
            common = (left != 0) & (right != 0)
            for a, b in set(zip(left[common], right[common])):
                x = root(((col, row), a))
                y = root((neighbor, b))
                if x != y:
                    parent[y] = x
                    sizes[x] = sizes.get(x, int(count[a])) + sizes.get(y, int(other[b]))
                    largest = max(largest, sizes[x])
    return {
        "pixels": total,
        "largest_4_connected_projected_km2": largest * METRES**2 / 1e6,
    }


def run():
    secure()
    files = json.loads((PRIVATE / "cells.json").read_bytes())
    results = defaultdict(dict)
    with ThreadPoolExecutor(3) as pool:
        for filename, counts in zip(files, pool.map(inspect, files)):
            basin, col, row = filename[:-4].split("_")
            results[basin][int(col), int(row)] = counts
    output = {}
    for basin, region in results.items():
        output[basin] = {
            name: summarize({k: v[i] for k, v in region.items()})
            for i, name in enumerate(["measured", "scored"])
        }
    save(WORK / "continuity.json", output)


if __name__ == "__main__":
    run()
