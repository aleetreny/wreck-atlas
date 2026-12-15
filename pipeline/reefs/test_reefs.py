"""Unittest suite for marine reef geometry and output parquet contract (zero imputation & antimeridian)."""

from __future__ import annotations

import json
import math
import os
import unittest

for _env in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "ARROW_NUM_THREADS",
):
    os.environ.setdefault(_env, "2")

import h3
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from pyproj import Geod
from shapely.geometry import Polygon, box

from pipeline.reefs.build_grid import (
    build_boundary_ecef_tree,
    chord_to_gc_km,
    geodesic_area_km2,
    h3_cell_polygons_antimeridian_safe,
    latlon_to_ecef_km,
    tile_large_polygon,
)
from pipeline.reefs.config import (
    MAX_DISK_GIB,
    OUT_MANIFEST_PATH,
    OUT_R4_PATH,
    OUT_R5_PATH,
    SPATIAL_R4_PATH,
    SPATIAL_R5_PATH,
    TROPICAL_CORAL_MAX_ABS_LAT,
    reefs_disk_usage_gib,
)

GEOD = Geod(ellps="WGS84")


class ReefGeometryTests(unittest.TestCase):
    def test_antimeridian_h3_cell_split(self) -> None:
        for res in (4, 5):
            cell = h3.latlng_to_cell(-16.80, 179.99, res)
            parts = h3_cell_polygons_antimeridian_safe(cell)
            self.assertIn(len(parts), (1, 2))
            for p in parts:
                minx, _, maxx, _ = p.bounds
                self.assertLess(maxx - minx, 10.0)
                self.assertGreaterEqual(minx, -180.0 - 1e-9)
                self.assertLessEqual(maxx, 180.0 + 1e-9)
            geod_a = sum(geodesic_area_km2(p) for p in parts)
            h3_a = h3.cell_area(cell, unit="km^2")
            self.assertLess(abs(geod_a - h3_a) / h3_a, 0.01)

    def test_antimeridian_ecef_distance(self) -> None:
        reef = box(-179.96, -16.81, -179.94, -16.79)
        tree, _ = build_boundary_ecef_tree([reef], min_step_deg=0.001, max_step_deg=0.004)
        q = latlon_to_ecef_km(np.array([-16.80]), np.array([179.95]))
        d_ecef = float(chord_to_gc_km(tree.query(q, k=1, workers=1)[0])[0])
        _, _, d_geod_m = GEOD.inv(179.95, -16.80, -179.96, -16.80)
        self.assertLess(abs(d_ecef - d_geod_m / 1000.0), 0.25)

    def test_atoll_interior_ring_distance(self) -> None:
        outer = [(0.0, 0.0), (0.4, 0.0), (0.4, 0.4), (0.0, 0.4), (0.0, 0.0)]
        inner = [(0.1, 0.1), (0.3, 0.1), (0.3, 0.3), (0.1, 0.3), (0.1, 0.1)]
        atoll = Polygon(outer, [inner])
        tree, _ = build_boundary_ecef_tree([atoll], min_step_deg=0.001, max_step_deg=0.004)
        q = latlon_to_ecef_km(np.array([0.2]), np.array([0.2]))
        d_ecef = float(chord_to_gc_km(tree.query(q, k=1, workers=1)[0])[0])
        self.assertGreater(d_ecef, 10.9)
        self.assertLess(d_ecef, 11.4)

    def test_polygon_tiling_exact_area(self) -> None:
        theta = np.linspace(0, 2 * math.pi, 1000, endpoint=False)
        r = 1.1 + 0.2 * np.sin(7 * theta)
        poly = Polygon(zip(145.0 + r * np.cos(theta), -18.0 + r * np.sin(theta)))
        a_orig = geodesic_area_km2(poly)
        tiles = tile_large_polygon(poly, max_vertices=100, step_deg=0.5)
        self.assertGreater(len(tiles), 4)
        a_tiled = sum(geodesic_area_km2(t) for t in tiles)
        self.assertLess(abs(a_tiled - a_orig) / a_orig, 1e-6)


class ReefArtifactContractTests(unittest.TestCase):
    def test_outputs_exist_and_disk_cap(self) -> None:
        self.assertTrue(OUT_R4_PATH.exists())
        self.assertTrue(OUT_R5_PATH.exists())
        self.assertTrue(OUT_MANIFEST_PATH.exists())
        self.assertLessEqual(reefs_disk_usage_gib(), MAX_DISK_GIB)

    def test_manifest_forbids_retrospective_usage(self) -> None:
        m = json.loads(OUT_MANIFEST_PATH.read_text(encoding="utf-8"))
        usage = m["allowed_model_usage"]
        self.assertTrue(usage["descriptive_full_catalog_model"])
        self.assertFalse(usage["retrospective_pre2015_hindcast"])
        self.assertFalse(usage["retrospective_pre2020_hindcast"])

    def test_frozen_keys_and_zero_imputation(self) -> None:
        for reef_p, spatial_p in ((OUT_R4_PATH, SPATIAL_R4_PATH), (OUT_R5_PATH, SPATIAL_R5_PATH)):
            rt = pq.read_table(reef_p)
            st = pq.read_table(spatial_p, columns=["h3_index", "lat", "lon"])
            self.assertEqual(rt.num_rows, st.num_rows)
            self.assertTrue(pa.types.is_large_string(rt.schema.field("h3_index").type))
            self.assertTrue(rt["h3_index"].equals(st["h3_index"]))

            rdf = rt.to_pandas()
            sdf = st.to_pandas()
            hi = sdf["lat"].abs() > TROPICAL_CORAL_MAX_ABS_LAT
            self.assertTrue((rdf.loc[hi, "reef_coverage_status"] == "outside_tropical_domain").all())
            for col in (
                "dist_reef_km",
                "log_dist_reef",
                "reef_proximity_25km",
                "reef_proximity_100km",
                "reef_area_km2",
                "reef_mapped_area_frac",
                "reef_area_frac",
                "reef_ocean_area_frac",
                "has_mapped_reef",
            ):
                self.assertTrue(rdf.loc[hi, col].isna().all(), f"{reef_p.name}: non-null {col} at |lat|>33")

            pm = rdf["reef_coverage_status"] == "partial_mapped_region"
            self.assertTrue(rdf.loc[pm, "reef_area_frac"].isna().all())
            self.assertTrue(rdf.loc[pm, "reef_ocean_area_frac"].isna().all())
            self.assertTrue(rdf.loc[pm, "reef_mapped_area_frac"].notna().all())

            tsu = rdf["reef_coverage_status"] == "tropical_shallow_unmapped"
            self.assertTrue(rdf.loc[tsu, "dist_reef_km"].isna().all())
            self.assertTrue(rdf.loc[tsu, "reef_area_km2"].isna().all())


if __name__ == "__main__":
    unittest.main()
