"""Prepare a catalogue of chart anchors and count source support at both H3 resolutions.

The product uses the linked catalogue. The distance-only mode is a historical control.
Years of loss and survey are never substituted for each other.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import h3
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from pipeline.spatial.config import (
    DEFAULT_POINTS_PATH,
    H3_COASTAL_RES,
    H3_PRIMARY_RES,
    INTERIM_DIR,
)

EARTH_RADIUS_M = 6_371_008.8
SURVEY_SENSORS = {
    "acoustic sensor",
    "LIDAR",
    "video sensor",
    "magnetic sensor",
    "diver sighting",
}
CONTEMPORARY_REPORT_SENSORS = {
    "Reported Sinking",
    "observed sinking",
    "Reported aground",
}


def latlon_to_ecef(lat_deg: np.ndarray, lon_deg: np.ndarray) -> np.ndarray:
    lat = np.deg2rad(lat_deg)
    lon = np.deg2rad(lon_deg)
    clat = np.cos(lat)
    return (
        np.column_stack([clat * np.cos(lon), clat * np.sin(lon), np.sin(lat)])
        * EARTH_RADIUS_M
    )


class UnionFind:
    def __init__(self, n: int):
        self.parent = np.arange(n, dtype=np.int32)

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = int(self.parent[x])
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def load_and_clean_points(points_path: Path) -> pd.DataFrame:
    if "restricted" in str(points_path.resolve()).lower() or points_path.is_symlink():
        raise ValueError(f"Refusing to read restricted data path: {points_path}")
    df = pd.read_parquet(points_path)
    n_in = len(df)

    # Normalize expected columns cleanly
    for col in ("source", "source_id", "name", "sensor"):
        if col not in df.columns:
            df[col] = None
    for col in ("lat", "lon", "length_m", "depth_m", "year_sunk", "discovery_year"):
        if col not in df.columns:
            df[col] = np.nan

    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
    df["depth_m"] = pd.to_numeric(df["depth_m"], errors="coerce")
    df["length_m"] = pd.to_numeric(df["length_m"], errors="coerce")
    df["year_sunk"] = pd.to_numeric(df["year_sunk"], errors="coerce")
    df["discovery_year"] = pd.to_numeric(df["discovery_year"], errors="coerce")

    valid = (
        df["lat"].between(-85.0, 85.0)
        & df["lon"].between(-180.0, 180.0)
        & ~(
            (df["lat"].abs() < 1e-6) & (df["lon"].abs() < 1e-6)
        )  # drop Null Island (0, 0)
    )
    df = df.loc[valid].copy().reset_index(drop=True)

    # Guard implausible years (do NOT fabricate or swap year_sunk <-> discovery_year)
    df.loc[~df["year_sunk"].between(-3000, 2026), "year_sunk"] = np.nan
    df.loc[~df["discovery_year"].between(1500, 2026), "discovery_year"] = np.nan
    df.loc[df["depth_m"] < 0, "depth_m"] = df.loc[df["depth_m"] < 0, "depth_m"].abs()
    df.loc[df["depth_m"] > 11000, "depth_m"] = np.nan

    print(
        f"[POINTS] Loaded {n_in:,} rows from {points_path} -> {len(df):,} valid geolocated public points",
        flush=True,
    )
    return df


def deduplicate_cross_source(
    df: pd.DataFrame, radius_m: float = 250.0, already_deduplicated: bool = False
) -> pd.DataFrame:
    """Collapse cross-source duplicates within radius_m (default 250 m) when input is raw multi-source."""
    if already_deduplicated or "cluster_id" in df.columns:
        out = df.copy()
        if "cluster_id" not in out.columns:
            out["entity_id"] = np.arange(len(out), dtype=np.int64)
            out["n_sources"] = 1
            out["sources_csv"] = out["source"].astype(str)
        else:
            out = out.rename(columns={"cluster_id": "entity_id"})
            if "n_sources" not in out.columns:
                out["n_sources"] = 1
            if "sources_csv" not in out.columns:
                out["sources_csv"] = out["source"].astype(str)
        out["has_ukho"] = out["sources_csv"].str.contains("UKHO", na=False)
        return out

    # Also collapse exact same-source coordinate duplicates (<10 m) and cross-source duplicates (<radius_m)
    xyz = latlon_to_ecef(
        df["lat"].to_numpy(dtype=np.float64), df["lon"].to_numpy(dtype=np.float64)
    )
    tree = cKDTree(xyz)
    pairs = tree.query_pairs(r=radius_m, output_type="ndarray")

    sources = df["source"].astype(str).to_numpy()
    uf = UnionFind(len(df))
    if len(pairs) > 0:
        i_idx = pairs[:, 0]
        j_idx = pairs[:, 1]
        # Compute exact chord distance for pair filtering
        dists = np.linalg.norm(xyz[i_idx] - xyz[j_idx], axis=1)
        cross_src = sources[i_idx] != sources[j_idx]
        # Merge cross-source within radius_m, or identical-source exact duplicates within 10 m
        merge_mask = cross_src | (dists <= 10.0)
        for a, b in pairs[merge_mask]:
            uf.union(int(a), int(b))

    roots = np.array([uf.find(i) for i in range(len(df))], dtype=np.int32)
    df = df.copy()
    df["_root"] = roots

    # Priority score for choosing canonical representative lat/lon/sensor (prefer INFOMAR/UKHO/ENC/HERITAGE)
    src_prio = {
        "INFOMAR": 5,
        "UKHO": 4,
        "HERITAGE": 3,
        "ENC": 2,
        "AWOIS": 2,
        "WIID": 1,
        "DARMC": 1,
    }
    df["_prio"] = df["source"].map(src_prio).fillna(0)
    df["_is_survey_sensor"] = df["sensor"].isin(SURVEY_SENSORS).astype(int)
    df["_has_ukho"] = (df["source"] == "UKHO").astype(int)

    # Sort so best representative is first in each group
    df_sorted = df.sort_values(
        ["_root", "_prio", "_is_survey_sensor", "discovery_year"],
        ascending=[True, False, False, True],
        na_position="last",
    )

    grp = df_sorted.groupby("_root", sort=False)
    agg = pd.DataFrame(
        {
            "entity_id": np.arange(grp.ngroups, dtype=np.int64),
            "lat": grp["lat"].first().to_numpy(),
            "lon": grp["lon"].first().to_numpy(),
            "primary_source": grp["source"].first().to_numpy(),
            "n_records": grp.size().to_numpy(dtype=np.int32),
            "n_sources": grp["source"].nunique().to_numpy(dtype=np.int32),
            "sources_csv": grp["source"]
            .apply(lambda s: ",".join(sorted(set(s.dropna().astype(str)))))
            .to_numpy(),
            "has_ukho": (grp["_has_ukho"].max() > 0).to_numpy(),
            "depth_m": grp["depth_m"].median().to_numpy(),
            "length_m": grp["length_m"].max().to_numpy(),
            "year_sunk": grp["year_sunk"].min().to_numpy(),
            "discovery_year": grp["discovery_year"].min().to_numpy(),
            "sensor": grp["sensor"].first().to_numpy(),
            "any_survey_sensor": (grp["_is_survey_sensor"].max() > 0).to_numpy(),
        }
    )

    print(
        f"[DEDUP] Proximity dedup ({radius_m:.0f} m cross-source / 10 m same-source): "
        f"{len(df):,} raw -> {len(agg):,} unique entities ({100 * (1 - len(agg) / len(df)):.1f}% collapsed)",
        flush=True,
    )
    return agg


def classify_entities(ent: pd.DataFrame) -> pd.DataFrame:
    ent = ent.copy()
    # Assign H3 res 4 and res 5 indices
    lats = ent["lat"].to_numpy(dtype=np.float64)
    lons = ent["lon"].to_numpy(dtype=np.float64)
    ent[f"h3_r{H3_PRIMARY_RES}"] = [
        h3.latlng_to_cell(float(la), float(lo), H3_PRIMARY_RES)
        for la, lo in zip(lats, lons)
    ]
    ent[f"h3_r{H3_COASTAL_RES}"] = [
        h3.latlng_to_cell(float(la), float(lo), H3_COASTAL_RES)
        for la, lo in zip(lats, lons)
    ]

    # Descriptors of the final catalogue. The separate temporal module applies
    # archive-date restrictions and uses the unlinked UKHO loss dates.
    ys = ent["year_sunk"]
    dy = ent["discovery_year"]
    if "any_survey_sensor" not in ent.columns:
        ent["any_survey_sensor"] = ent["sensor"].isin(SURVEY_SENSORS)
    for cut in [2015, 2020]:
        ent[f"ukho_pre{cut}"] = ent.has_ukho & dy.lt(cut) & (ys.isna() | ys.le(dy))
        losses = ent.has_ukho & dy.ge(cut) & ys.lt(cut)
        ent[f"ukho_post{cut}_hist"] = losses
        ent[f"ukho_post{cut}_sensor"] = losses & ent.any_survey_sensor

    # Historical loss eras (strictly from year_sunk, never from discovery_year)
    ent["era_sail_pre1850"] = ys.notna() & (ys < 1850)
    ent["era_steam_1850_1913"] = ys.notna() & (ys >= 1850) & (ys <= 1913)
    ent["era_ww_1914_1945"] = ys.notna() & (ys >= 1914) & (ys <= 1945)
    ent["era_modern_1946p"] = ys.notna() & (ys >= 1946)
    return ent


def aggregate_to_h3(ent: pd.DataFrame, raw_df: pd.DataFrame, res: int) -> pd.DataFrame:
    col = f"h3_r{res}"
    if col not in raw_df.columns:
        raw_df = raw_df.copy()
        raw_df[col] = [
            h3.latlng_to_cell(float(la), float(lo), res)
            for la, lo in zip(raw_df["lat"].to_numpy(), raw_df["lon"].to_numpy())
        ]

    raw_counts = (
        raw_df.groupby(col).n_raw_hydro.sum()
        if "n_raw_hydro" in raw_df
        else raw_df.groupby(col).size()
    ).rename("n_obs_raw")

    g = ent.groupby(col)
    agg = pd.DataFrame(
        {
            "n_obs_dedup": g.size().astype(np.int32),
            "n_obs_ukho": g["has_ukho"].sum().astype(np.int32),
            "n_obs_ukho_pre2015": g["ukho_pre2015"].sum().astype(np.int32),
            "n_obs_ukho_post2015_hist": g["ukho_post2015_hist"].sum().astype(np.int32),
            "n_obs_ukho_post2015_sensor": g["ukho_post2015_sensor"]
            .sum()
            .astype(np.int32),
            "n_obs_ukho_pre2020": g["ukho_pre2020"].sum().astype(np.int32),
            "n_obs_ukho_post2020_hist": g["ukho_post2020_hist"].sum().astype(np.int32),
            "n_obs_ukho_post2020_sensor": g["ukho_post2020_sensor"]
            .sum()
            .astype(np.int32),
            "n_era_sail_pre1850": g["era_sail_pre1850"].sum().astype(np.int32),
            "n_era_steam_1850_1913": g["era_steam_1850_1913"].sum().astype(np.int32),
            "n_era_ww_1914_1945": g["era_ww_1914_1945"].sum().astype(np.int32),
            "n_era_modern_1946p": g["era_modern_1946p"].sum().astype(np.int32),
            "obs_depth_median_m": g["depth_m"].median().astype(np.float32),
            "obs_length_median_m": g["length_m"].median().astype(np.float32),
            "n_multi_source": (
                g["n_sources"].apply(lambda s: int((s >= 2).sum()))
            ).astype(np.int32),
        }
    )
    agg = agg.join(raw_counts, how="left")
    agg["n_obs_raw"] = agg["n_obs_raw"].fillna(0).astype(np.int32)
    agg.index.name = "h3_index"
    return agg.reset_index()


def prepare_points(
    points_path: Path = DEFAULT_POINTS_PATH,
    radius_m: float = 250.0,
    already_deduplicated: bool = False,
) -> dict:
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    raw_df = load_and_clean_points(points_path)
    ent = deduplicate_cross_source(
        raw_df, radius_m=radius_m, already_deduplicated=already_deduplicated
    )
    ent = classify_entities(ent)

    ent_path = INTERIM_DIR / "prepared_entities.parquet"
    ent.to_parquet(ent_path, index=False, compression="zstd")

    h3_r4 = aggregate_to_h3(ent, raw_df, H3_PRIMARY_RES)
    h3_r5 = aggregate_to_h3(ent, raw_df, H3_COASTAL_RES)
    h3_r4.to_parquet(
        INTERIM_DIR / f"wreck_counts_h3_r{H3_PRIMARY_RES}.parquet",
        index=False,
        compression="zstd",
    )
    h3_r5.to_parquet(
        INTERIM_DIR / f"wreck_counts_h3_r{H3_COASTAL_RES}.parquet",
        index=False,
        compression="zstd",
    )

    support = {}
    for level, tag in [(4, "ocean"), (5, "coastal")]:
        keys = pd.read_parquet(
            INTERIM_DIR / f"h3_r{level}_{tag}_features.parquet", columns=["h3_index"]
        ).h3_index
        if level == 4:
            parents = set(keys)
        else:
            keys = keys[keys.map(lambda k: h3.cell_to_parent(k, 4) in parents)]
        within = ent[f"h3_r{level}"].isin(keys)
        tab = pd.crosstab(
            ent["source" if "source" in ent else "primary_source"], within
        ).reindex(columns=[False, True], fill_value=0)
        tab.columns = ["outside", "inside"]
        if tab.to_numpy().sum() != len(ent):
            raise ValueError("Spatial support totals differ")
        support[str(level)] = tab.to_dict(orient="index")
    summary = {
        "coverage_by_anchor": support,
        "points_file": points_path.name,
        "points_sha256": __import__("hashlib")
        .sha256(points_path.read_bytes())
        .hexdigest(),
        "already_deduplicated": bool(already_deduplicated),
        "dedup_radius_m": None if already_deduplicated else float(radius_m),
        "n_raw_valid": int(
            raw_df.n_raw_hydro.sum() if "n_raw_hydro" in raw_df else len(raw_df)
        ),
        "n_entities_dedup": int(len(ent)),
        "n_ukho_entities": int(ent["has_ukho"].sum()),
        "n_ukho_pre2015": int(ent["ukho_pre2015"].sum()),
        "n_ukho_post2015_hist": int(ent["ukho_post2015_hist"].sum()),
        "n_ukho_post2015_sensor": int(ent["ukho_post2015_sensor"].sum()),
        "n_ukho_pre2020": int(ent["ukho_pre2020"].sum()),
        "n_ukho_post2020_hist": int(ent["ukho_post2020_hist"].sum()),
        "n_ukho_post2020_sensor": int(ent["ukho_post2020_sensor"].sum()),
        "n_era_sail_pre1850": int(ent["era_sail_pre1850"].sum()),
        "n_era_steam_1850_1913": int(ent["era_steam_1850_1913"].sum()),
        "n_era_ww_1914_1945": int(ent["era_ww_1914_1945"].sum()),
        "n_era_modern_1946p": int(ent["era_modern_1946p"].sum()),
        "n_h3_r4_occupied": int(len(h3_r4)),
        "n_h3_r5_occupied": int(len(h3_r5)),
        "by_source_raw": {
            str(k): int(v) for k, v in raw_df["source"].value_counts().items()
        },
    }
    (INTERIM_DIR / "prepared_points_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print("[POINTS SUMMARY]", json.dumps(summary, indent=2), flush=True)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare public wreck points and H3 counts."
    )
    parser.add_argument("--points", type=Path, default=DEFAULT_POINTS_PATH)
    parser.add_argument("--radius-m", type=float, default=250.0)
    parser.add_argument("--already-deduplicated", action="store_true")
    args = parser.parse_args()
    prepare_points(
        args.points,
        radius_m=args.radius_m,
        already_deduplicated=args.already_deduplicated,
    )


if __name__ == "__main__":
    main()
