"""Run explicitly bounded CPU jobs on the public geometry only."""

import h3
import numpy as np
import pandas as pd
import pyarrow as pa
import torch

from pipeline.spatial import context, models_lgcp

from . import catalog, models
from .io import report, save


def resources():
    torch.set_num_threads(3)
    torch.set_num_interop_threads(1)
    pa.set_cpu_count(3)
    pa.set_io_thread_count(3)


def grids(a):
    grid = context.features(4)
    detail = context.features(5)
    detail["h3_r4_parent"] = detail.h3_index.map(lambda k: h3.cell_to_parent(k, 4))
    n = len(detail)
    detail = detail[detail.h3_r4_parent.isin(grid.h3_index)].reset_index(drop=True)
    support = {4: grid.h3_index, 5: detail.h3_index}
    for r in (2, 3):
        parent = grid.h3_index.map(lambda k, res=r: h3.cell_to_parent(k, res))
        grid[f"h3_r{r}_parent"] = parent
        support[r] = pd.Index(sorted(parent.unique()), name="h3_index")
    counts, cubes = {}, []
    for r in range(2, 6):
        rows = a[a.h4.isin(support[4])] if r < 4 else a
        counts[r], cube = catalog.count_layers(rows, r, support[r])
        cubes.append(cube)
        if r in (2, 3):
            continue
        target = grid if r == 4 else detail
        if not counts[r].index.equals(pd.Index(target.h3_index)):
            raise ValueError("Misaligned spatial counts")
    for r in (2, 3):
        grouped = counts[4].groupby(grid[f"h3_r{r}_parent"].to_numpy()).sum()
        if not np.array_equal(grouped.to_numpy(), counts[r].to_numpy()):
            raise ValueError("Count rollup failed")
    grid = pd.concat([grid, counts[4].reset_index(drop=True)], axis=1)
    detail = pd.concat([detail, counts[5].reset_index(drop=True)], axis=1)
    return (
        grid,
        detail,
        support,
        counts,
        pd.concat(cubes, ignore_index=True),
        n - len(detail),
    )


def build(dest, trial):
    from . import historical, layers

    ocean = dest / "ocean"
    core = dest / "core"
    weights = ocean / "weights"
    print("Reading", catalog.input_paths(trial), flush=True)
    d, a = catalog.load_catalog(trial)
    grid, detail, support, counts, cube, orphans = grids(a)
    population = catalog.populations(d, a, {4: support[4], 5: support[5]})
    population["r5_orphans"] = orphans
    report(ocean / "populations.json", population)
    save(ocean / "causes.parquet", cube)
    del cube
    print("Constructing r4 adjacency", flush=True)
    edges = models_lgcp.build_h3_edge_index(grid.h3_index.tolist())
    y = grid.n_obs_dedup.to_numpy(float)
    refs, validation = models.spatial(grid, y, edges, weights)
    report(ocean / "validation_summary.json", validation)
    layers.export(grid, detail, counts, edges, refs, ocean, core)
    historical.run(d, a, ocean)
