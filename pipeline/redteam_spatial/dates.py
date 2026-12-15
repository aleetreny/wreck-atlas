"""Count event/date errors, coverage overlap and archival lag on the same records."""
from pathlib import Path

import h3.api.basic_int as h3
import netCDF4
import numpy as np
import pandas as pd
import shapely

from pipeline.redteam_spatial.coverage import ENT, F4, WORK, digest, read, write
from pipeline.redteam_spatial.hindcast import PHYSICAL, UK

DC = Path("data/raw/spatial/dcdb/dcdb_multibeam_surveys.parquet")
WW = Path("data/raw/spatial/waves/ww3_global_swh_climatology_2017_2026.nc")
LINK = WORK / "linked.parquet"
if F4.parent.name=="original":
    LINK=F4.parent/LINK.name
    WW=F4.parent/WW.name


def tracks(d, dc):
    """Replay the DCDB midpoint algorithm and check km against the feature store."""
    start = dc.survey_year.to_numpy(float)
    end = pd.to_datetime(dc.end_time_ms, unit="ms", utc=True).dt.year.to_numpy(float)
    entry = pd.to_datetime(dc.entered_date_ms, unit="ms", utc=True).dt.year.to_numpy(float)
    results = {}
    idx = pd.Index([int(k, 16) for k in d.index])
    n = len(idx)
    km = {y: np.zeros(n) for y in [2015, 2020]}
    strict = {y: np.zeros(n) for y in km}
    late = {y: np.zeros(n) for y in km}
    first = np.full(n, 9999, dtype=int)
    assert dc.objectid.is_unique
    for i, raw in enumerate(dc.geometry_wkb):
        year = start[i]
        if not (1960 <= year <= 2026):
            continue
        pieces = shapely.get_parts(shapely.from_wkb(raw))
        xy, line = shapely.get_coordinates(pieces, return_index=True)
        delta = np.diff(xy, axis=0)
        length = np.hypot(*delta.T)
        sel = (np.diff(line) == 0) & (np.abs(delta[:, 0]) <= 180) & (length >= 1e-6)
        src = xy[:-1][sel]
        delta = delta[sel]
        coslat = np.maximum(.05, np.cos(np.radians(src[:, 1] + .5 * delta[:, 1])))
        sub = np.ceil(length[sel] / .05).astype(int)
        weight = 111.195 * np.hypot(delta[:, 1], delta[:, 0] * coslat) / sub
        j = np.repeat(np.arange(len(sub)), sub)
        pos = (np.arange(len(j)) - (np.cumsum(sub) - sub)[j] + .5) / sub[j]
        x, y = (src[j] + delta[j] * pos[:, None]).T
        ok = (np.abs(y) <= 85) & (np.abs(x) <= 180)
        ids = np.fromiter((h3.latlng_to_cell(a, b, 4) for a, b in zip(y[ok], x[ok])), dtype=np.int64)
        bins = idx.get_indexer(ids)
        hit = bins >= 0
        k, w = bins[hit], weight[j[ok][hit]]
        np.minimum.at(first, k, int(year))
        for cut in km:
            if year < cut:
                np.add.at(km[cut], k, w)
                if end[i] < cut and year <= entry[i] < cut:
                    np.add.at(strict[cut], k, w)
                if entry[i] >= cut:
                    np.add.at(late[cut], k, w)
    for cut in km:
        prior = (start >= 1960) & (start < cut)
        v = d[f"dcdb_mbes_km_pre{cut}"].to_numpy()
        assert np.allclose(km[cut], v, rtol=1e-5, atol=1e-5)
        results[cut] = dict(prior=int(prior.sum()), entered_later=int((prior & (entry >= cut)).sum()),
                            entry_missing=int((prior & np.isnan(entry)).sum()),
                            anomalous_early=int((prior & (entry < start)).sum()),
                            crossed_cut=int((prior & (end >= cut)).sum()),
                            pre_cells=int((v > 0).sum()), cells_with_late=int((late[cut] > 0).sum()),
                            pre_km=float(km[cut].sum()), late_km=float(late[cut].sum()),
                            provable_pre_cells=int((strict[cut] > 0).sum()), provable_pre_km=float(strict[cut].sum()))
    d["first"] = first
    return dict(surveys=len(dc), undated=int(np.isnan(start).sum()), max_survey_year=int(np.nanmax(start)),
                splits=results)


def audit():
    hashes = {str(k): digest(k) for k in [DC, LINK, UK, ENT, F4, WW, Path(__file__)]}
    e = read(ENT)
    d = read(F4, ["h3_index", "tid19_direct_frac", "tid19_indirect_frac",
                  "tid_new_direct_19_26_frac", "tid26_mbes_frac",
                  "dcdb_mbes_km_pre2015", "dcdb_mbes_km_post2015", "dcdb_mbes_km_pre2020",
                  "dcdb_mbes_km_post2020"]).set_index("h3_index")
    result = {"dcdb": tracks(d, read(DC)), "dates": {}}
    with netCDF4.Dataset(WW) as f:
        valid = np.asarray(f["valid_n"][:])
        incomplete = (valid >= 100) & (valid < f.n_snapshots)
        result["ww"] = dict(snapshots=int(f.n_snapshots), accepted=int((valid >= 100).sum()),
                            incomplete=int(incomplete.sum()), minimum=int(valid[incomplete].min()),
                            less_half=int((incomplete & (valid < f.n_snapshots / 2)).sum()))
    r = pd.read_csv(UK, sep="\t", dtype=str, keep_default_na=False,
                    usecols=["wreck_id", "last_amended_date", "last_detection_year"])
    g = r.groupby("wreck_id")
    r["source_id"] = r.wreck_id.where(g.wreck_id.transform("size").eq(1),
                                       r.wreck_id + "." + (g.cumcount()+1).astype(str))
    r["amend"] = pd.to_datetime(r.last_amended_date, format="%Y%m%d", errors="coerce").dt.year
    r["last"] = pd.to_numeric(r.last_detection_year, errors="coerce")
    u = read(LINK, ["source", "source_id", "original_id", "sensor", "discovery_year", "year_sunk", "wreck_id",
                    "lat", "lon", "survey_method"])
    u = u[u.source.eq("UKHO")].merge(r[["source_id", "amend", "last"]], on="source_id", validate="1:1")
    u["cell"] = [format(h3.latlng_to_cell(a,b,4),"x") for a,b in zip(u.lat,u.lon)]
    v = e[e.has_ukho].set_index("entity_id").loc[u.wreck_id].reset_index()
    assert len(u) == e.has_ukho.sum() == u.wreck_id.nunique() and (u.cell == v.h3_r4).all()
    assert u.discovery_year.equals(v.discovery_year)
    result["cohort"] = dict(ukho=len(u), dates_missing=int(u.discovery_year.isna().sum()),
                            discovered_before_loss=int((u.discovery_year < u.year_sunk).sum()),
                            merged_before_loss=int((v.discovery_year < v.year_sunk).sum()),
                            original_id_duplicates=int(u.original_id.duplicated().sum()),
                            augmented_loss=int((u.year_sunk.isna() & v.year_sunk.notna()).sum()),
                            dated_by_source=e.groupby("source").year_sunk.count().to_dict(),
                            total_by_source=e.source.value_counts().to_dict())
    inside = u.cell.isin(d.index)
    observed = u.sensor.isin(PHYSICAL)
    dy = u.discovery_year
    ys = u.year_sunk
    for cut in [2015, 2020]:
        pre = dy.between(1500, cut-1)
        train = pre & (ys.isna() | ys.le(dy))
        known = ys.lt(cut).fillna(False)
        future = dy.between(cut, 2026) & observed & (known | ys.isna())
        broad = v[f"ukho_post{cut}_hist"] & inside
        dc = d[f"dcdb_mbes_km_post{cut}"].gt(0) & d[f"dcdb_mbes_km_pre{cut}"].eq(0)
        assert ((d["first"] >= cut) & (d["first"] < 9999)).equals(dc)
        new = dc.copy()
        if cut == 2020:
            tid = d.tid_new_direct_19_26_frac.ge(.05) & d.tid19_direct_frac.lt(.5)
            new |= tid
            in_tid = u.cell.isin(d.index[tid])
            past = inside & observed & pre
            residual = u.cell.map(d.tid19_direct_frac + d.tid19_indirect_frac).lt(.05)
            result["tid_control"] = {
                "pre_physical": int(past.sum()),
                "pre_physical_in_tid": int((past & in_tid).sum()),
                "post_physical_in_tid": int((future & in_tid).sum()),
                "post_t19_little_direct_or_indirect": int((future & in_tid & residual).sum()),
                "post_no_t26_mbes": int((future & in_tid & u.cell.map(d.tid26_mbes_frac).eq(0)).sum()),
                "post_no_t26_mbes_known": int((future & known & in_tid & u.cell.map(d.tid26_mbes_frac).eq(0)).sum()),
            }
        overlap = u.cell.isin(d.index[dc])
        union = u.cell.isin(d.index[new])
        after = u.cell.map(d["first"]).gt(dy)
        case = future & inside
        result["dates"][cut] = {
            "pre_in":int((pre & inside).sum()), "pre_in_bad_merged":int((pre & inside & v.discovery_year.lt(v.year_sunk)).sum()),
            "pre_in_bad_native":int((pre & inside & dy.lt(ys)).sum()), "dated_train":int((train & inside).sum()),
            "dated_train_amended_since":int((train & inside & u.amend.ge(cut)).sum()),
            "dated_train_missing_amend":int((train & inside & u.amend.isna()).sum()),
            "dated_train_last_since":int((train & inside & u["last"].ge(cut)).sum()),
            "broad":int(broad.sum()), "broad_unknown":int((broad & v.year_sunk.isna()).sum()),
            "broad_sensor_unspecified":int((broad & u.sensor.eq("None reported")).sum()),
            "broad_dcdb_new":int((broad & overlap).sum()),"broad_dcdb_predate_track":int((broad & overlap & after).sum()),
            "sensor_off":int((future & ~inside).sum()), "sensor_in":int(case.sum()),
            "sensor_known":int((case & known).sum()), "sensor_known_off":int((future & known & ~inside).sum()),
            "sensor_new_slice":int((case & union).sum()), "sensor_new_known":int((case & union & known).sum()),
            "sensor_dcdb_new":int((case & overlap).sum()),"sensor_dcdb_known":int((case & overlap & known).sum()),
            "sensor_dcdb_predate_track":int((case & overlap & after).sum()),
            "sensor_new_without_mbes_or_dcdb":int((case & union & ~overlap & u.cell.map(d.tid26_mbes_frac).eq(0)).sum()),
            "sensor_by_type":u.loc[case,"sensor"].value_counts().to_dict(),
            "known_by_type":u.loc[case & known,"sensor"].value_counts().to_dict(),
            "train_test_shared_original_ids":len(set(u.loc[train & inside,"original_id"]) & set(u.loc[case,"original_id"])),
            "strict_dy_since_2024":int((case & known & dy.ge(2024)).sum()),
        }
    write("dates.json", result, hashes)


if __name__ == "__main__":
    audit()
