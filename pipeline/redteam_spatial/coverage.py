"""Checks on inputs only. Reconstruct the r4 denominator on the same 3' tiling."""
import hashlib
import json
from collections import Counter
from pathlib import Path

import h3.api.basic_int as h3
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

pa.set_cpu_count(1)
pa.set_io_thread_count(1)
WORK = Path("data/interim")
OUT = WORK / "redteam_spatial"
S = OUT / "original" if (OUT / "original").is_dir() else WORK / "spatial"
F4 = S / "h3_r4_ocean_features.parquet"
F5 = S / "h3_r5_coastal_features.parquet"
ENT = S / "prepared_entities.parquet"
MP = (S if S.name=="original" else WORK) / "model_points.parquet"


def read(path, columns=None):
    return pq.ParquetFile(path).read(columns=columns, use_threads=False).to_pandas(use_threads=False)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write(name, values, hashes):
    if hashes != {k: digest(Path(k)) for k in hashes}:
        raise RuntimeError("Input changed during audit")
    OUT.mkdir(exist_ok=True)
    result = json.dumps({"sha256": hashes, **values}, indent=2, allow_nan=False)
    (OUT / name).write_text(result + "\n", encoding="utf8")
    print(result)


def audit():
    hashes = {str(k): digest(k) for k in (F4, F5, ENT, MP, Path(__file__))}
    e = read(ENT)
    m = read(MP)
    assert m.cluster_id.is_unique and set(e.entity_id) == set(m.cluster_id)
    d = read(F4, ["h3_index", "cell_area_km2", "ocean_area_km2", "ocean_frac",
                  "n_ocean_pixels", "spatial_fold", "basin_id", "tid26_direct_frac",
                  "tid26_mbes_frac", "tid19_mbes_frac", "tid19_direct_frac",
                  "tid_new_direct_19_26_frac"])
    d.index = [int(k, 16) for k in d.h3_index]
    z = read(F5, ["h3_index", "spatial_fold"])
    z["parent"] = [h3.cell_to_parent(int(k, 16), 4) for k in z.h3_index]
    assert d.index.is_unique and z.h3_index.is_unique
    e["c"] = e.h3_r4.map(lambda k: int(k, 16))
    e["parent"] = e.h3_r5.map(lambda k: h3.cell_to_parent(int(k, 16), 4))
    counts = e.c.value_counts().reindex(d.index, fill_value=0)
    folds = d.spatial_fold.to_dict()
    adj = np.array([any(folds.get(j, f) != f for j in h3.grid_disk(i, 1)) for i, f in folds.items()])
    adj_occ = np.array([any(folds.get(j, f) != f and counts.get(j, 0) for j in h3.grid_disk(i, 1))
                        if counts[i] else False for i, f in folds.items()])
    inside = e.c.isin(d.index)
    inside5 = e.h3_r5.isin(z.h3_index)
    tid = (d.tid19_direct_frac < 0.5) & (d.tid_new_direct_19_26_frac >= 0.05)
    res = dict(n=len(e), r4_in=int(inside.sum()), r5_in=int(inside5.sum()),
               off_r4_by_source=e.loc[~inside, "source"].value_counts().to_dict(),
               off_r5_by_source=e.loc[~inside5, "source"].value_counts().to_dict(),
               r5_missing_parent=int((~z.parent.isin(d.index)).sum()),
               r5_missing_parent_entities=int((~e.parent.isin(d.index) & inside5).sum()),
               r5_different_fold=int((z.parent.isin(d.index) & z.parent.map(folds).ne(z.spatial_fold)).sum()),
               different_r4_vs_parent_even_when_both_in=int((inside & inside5 & e.c.ne(e.parent)).sum()),
               n_cells=len(d), n_adjacent_other_fold=int(adj.sum()),
               occupied_cells=int((counts > 0).sum()), occupied_adjacent=int(((counts > 0) & adj).sum()),
               entities_adjacent=int(counts[adj].sum()), entities_adjacent_occupied=int(counts[adj_occ].sum()),
               by_basin=counts.groupby(d.basin_id).sum().to_dict(),
               tid_2020_slice_cells=int(tid.sum()),
               tid_2020_slice_no_mbes=int((tid & (d.tid26_mbes_frac == 0)).sum()),
               tid_2020_slice_no_net_increase_mbes=int((tid & (d.tid26_mbes_frac <= d.tid19_mbes_frac)).sum()))
    # With no extraction of full GEBCO rasters, recover the missing dry block counts.
    blocks = Counter()
    lng = [(i + .5) / 20 - 180 for i in range(7200)]
    for j in range(3600):
        lat = (j + .5) / 20 - 90
        blocks.update(h3.latlng_to_cell(lat, lon, 4) for lon in lng)
    assert sum(blocks.values()) == 25920000 and len(blocks) == h3.get_num_cells(4)
    total = np.array([blocks[k] for k in d.index])
    retained = np.rint(d.n_ocean_pixels / (144 * d.ocean_frac)).astype(int)
    assert np.all(retained <= total) and np.allclose(d.n_ocean_pixels / (144 * retained), d.ocean_frac)
    frac = d.n_ocean_pixels / (144 * total)
    corrected = d.cell_area_km2 * frac
    delta = total - retained
    ratio = total / retained
    res["area"] = dict(
        dry_blocks_removed_from_wet_cells=int(delta.sum()),
        affected_cells=int((delta > 0).sum()), affected_occupied=int(((delta > 0) & (counts > 0)).sum()),
        affected_entities=int(counts[delta > 0].sum()), entities_factor_ge_2=int(counts[ratio >= 2].sum()),
        entities_factor_ge_5=int(counts[ratio >= 5].sum()), entities_factor_ge_10=int(counts[ratio >= 10].sum()),
        original_km2=float(d.ocean_area_km2.astype(float).sum()), corrected_km2=float(corrected.sum()),
        original_occupied_km2=float(d.ocean_area_km2[counts > 0].astype(float).sum()),
        corrected_occupied_km2=float(corrected[counts > 0].sum()),
        direct_pct=float(100 * np.average(d.tid26_direct_frac, weights=corrected)),
        corrected_cells_under_half_km2=int((corrected < .5).sum()),
        entities_under_half_km2=int(counts[corrected < .5].sum()))
    write("coverage.json", res, hashes)


if __name__ == "__main__":
    audit()
