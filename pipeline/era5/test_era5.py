"""Run with python -m unittest pipeline.era5.test_era5 after the build."""
import json
import unittest
from unittest.mock import patch

from . import build
from .build import (END, FIELDS, INDICES, MID, OUT, RAW, START, THRESHOLD, check_native,
                    fields, h3, np, pq, reduce_blocks, sample, sha, upper_k)


class Method(unittest.TestCase):
    def test_calendar(self):
        self.assertEqual(END - START, 43828)
        self.assertEqual((MID - START, END - MID), (21912, 21916))
        self.assertEqual((INDICES.start, INDICES.stop), (4017, 9496))
        self.assertEqual(upper_k(43828), 440)

    def test_partial_chunks_and_split(self):
        chunks = np.arange(64).reshape(8, 8, 1, 1)
        with patch.object(build, "read_chunk", side_effect=lambda x: x), \
             patch.object(build, "SHAPE", (8, 1, 1)):
            start = INDICES.start * 8
            for lo, hi in [(4, 64), (4, 36), (36, 64), (4, 5)]:
                got = np.concatenate(list(build.batches(chunks, start+lo, start+hi, 2)))
                np.testing.assert_array_equal(got.ravel(), np.arange(lo, hi))

    def test_exact_rank_and_threshold(self):
        rng = np.random.default_rng(20261215)
        for n in (1, 101, 43828):
            a = rng.uniform(0, 32, size=(n, 2, 3)).astype(np.float32)
            a[0, 0] = [17.19, 17.2, 17.21]
            a[:, 1, 0] = 3
            a[:, 1, 1] = 20
            count, hits, tail = reduce_blocks(np.array_split(a, min(n, 49)), upper_k(n))
            p99, frac = fields(count, hits, tail)
            np.testing.assert_allclose(p99, np.quantile(a.astype(float), .99, axis=0), atol=1e-10)
            np.testing.assert_array_equal(frac, np.mean(a.astype(float) >= 17.2, axis=0))

    def test_spatial_wrap_and_poles(self):
        grid = np.zeros((2, 240, 121))
        grid[0, :, :] = np.arange(240)[:, None]
        grid[1, :, :] = np.arange(121)
        lat = np.array([-90, 90, .75, -.75, 0, 0])
        lon = np.array([0, 360, -.75, .75, 180, -180])
        np.testing.assert_allclose(sample(grid, lat, lon),
                                   [[0, 0, 119.5, .5, 120, 120], [0, 120, 60.5, 59.5, 60, 60]])
        np.testing.assert_allclose(check_native.regrid(np.ones((721, 1440))), 1)


class Artifacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((OUT / "manifest.json").read_bytes())

    def test_source(self):
        source = self.manifest["source"]
        self.assertEqual(self.manifest["license"], "CC-BY-4.0")
        self.assertEqual(source["inventory_sha256"], sha((RAW / "chunks.jsonl").read_bytes()))
        self.assertEqual(source["native_wind_check"]["checks"], check_native.check()["checks"])
        self.assertEqual(self.manifest["observations_per_node"], 43828)
        self.assertEqual(self.manifest["fields"].keys(), set(FIELDS))

    def test_h3_and_direct_series(self):
        # Direct full-series NumPy quantiles at the four surrounding grid points of
        # selected cells. This bypasses the production tail selection and sampler.
        points, expected = [], []
        for res in ("r4", "r5"):
            keys, digest = build.input_keys(res)
            path = OUT / f"{res}.parquet"
            metadata = self.manifest["outputs"][path.name]
            self.assertEqual(metadata["h3_index_sha256"], digest)
            self.assertEqual(metadata["sha256"], sha(path.read_bytes()))
            got = pq.ParquetFile(path).read(use_threads=False)
            self.assertEqual(got.column_names, ["h3_index", *FIELDS])
            self.assertTrue(keys.equals(got["h3_index"]))
            self.assertEqual(len(keys), metadata["unique"])
            self.assertEqual(len(keys), metadata["rows"])
            for field, limit in zip(FIELDS, (150, 1), strict=True):
                x = got[field].to_numpy()
                self.assertTrue(np.all((x >= 0) & (x <= limit)))
                self.assertGreater(x.max(), x.min())
            for k in np.linspace(0, len(keys)-1, 21, dtype=int):
                lat, lon = h3.cell_to_latlng(keys[int(k)].as_py())
                x, y = (lon % 360) / 1.5, (lat+90) / 1.5
                i, j = int(x), int(y)
                for ix in (i, i+1):
                    for iy in (j, j+1):
                        points.append((ix % 240, min(120, iy), (1-abs(x-ix))*(1-abs(y-iy))))
                expected.append([got[f][int(k)].as_py() for f in FIELDS])
        xi, yi, weights = zip(*points)
        rows = build.inventory()
        wind = np.concatenate([build.read_chunk(row)[:, xi, yi] for row in rows])
        wind = wind[START % 8:START % 8 + 43828].astype(float)
        self.assertEqual(wind.shape[0], 43828)
        local = np.stack([np.quantile(wind, .99, axis=0), np.mean(wind >= THRESHOLD, axis=0)])
        actual = (local * weights).reshape(2, -1, 4).sum(axis=2).T
        np.testing.assert_allclose(actual, expected, rtol=1e-6, atol=1e-10)


if __name__ == "__main__":
    unittest.main()
