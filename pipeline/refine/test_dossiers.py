"""Synthetic tests. Only a private temporary directory is used."""

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from . import dossiers as d


class Selection(unittest.TestCase):
    def test_abstain_and_preserve_boundary_ties(self):
        scores = np.array([2.0, 1.0, 2.0, 3.0])
        self.assertEqual(d.prefix(scores, 99)[0], 0)
        self.assertEqual(d.prefix(scores, 99)[1].size, 0)
        self.assertEqual(d.prefix(scores, 200)[1].tolist(), [3])
        self.assertEqual(d.prefix(scores, 300)[1].tolist(), [3, 0, 2])
        with self.assertRaises(ValueError):
            d.prefix(np.array([np.nan]), 1)

    def test_semantic_fingerprint(self):
        a = d.finite_pairs([[0, 1], [1, 2], [np.inf, 2], [2, np.nan]])
        self.assertEqual(len(a), 2)
        self.assertEqual(d.fingerprint(a), d.fingerprint(a[::-1]))
        self.assertNotEqual(d.fingerprint(a), d.fingerprint(np.vstack([a, a])))
        with self.assertRaises(ValueError):
            d.finite_pairs([[0, 91]])

    def test_vetoes_are_independent_and_closed(self):
        key = next(iter(d.EPSG))
        xy = np.array([[500000.0, 1000000.0]])
        loc = d.transform(xy, d.EPSG[key], 4326)
        xyz = d.transform(loc, 4326, 4978)
        data = {key: {"xy": xy, "legacy_distance": [999.0]}}
        charts = {key: [xy + 1000]}
        boxes = np.empty((0, 2, 2))
        far = cKDTree(xyz + 1000)
        self.assertIsNotNone(d.screen(key, 0, data, charts, far, boxes))
        near = cKDTree(xyz + [500, 0, 0])
        self.assertIsNone(d.screen(key, 0, data, charts, near, boxes))
        self.assertIsNone(
            d.screen(
                key, 0, data, charts, far, np.array([[loc[0] - 0.1, loc[0] + 0.1]])
            )
        )
        charts[key].append(xy + [d.BUFFER, 0])
        self.assertIsNone(d.screen(key, 0, data, charts, far, boxes))
        charts[key].pop()
        data[key]["legacy_distance"] = [500.0]
        self.assertIsNone(d.screen(key, 0, data, charts, far, boxes))

    def test_support_and_profiles(self):
        n = 2 * d.HALF + 1
        cube = np.full((4, n, n), np.nan, dtype="f4")
        cube[0] = np.arange(n)[:, None]
        cube[3] = 1
        q = d.support(cube)
        self.assertIsNone(q["centre_vertical_uncertainty_m"])
        self.assertTrue(d.admissible(q))
        cube[1] = 1
        self.assertFalse(d.admissible(d.support(cube)))
        cube[1] = 0
        cube[0, :, 0 : n // 3] = np.nan
        self.assertFalse(d.admissible(d.support(cube)))
        t = d.transects(cube)
        self.assertEqual(t["offset_m"][d.HALF], 0)
        self.assertEqual(t["south_to_north"][0], list(range(n - 1, -1, -1)))
        self.assertIsNone(t["west_to_east"][0][0])
        self.assertEqual(d.panel(cube), d.panel(cube))
        with Image.open(io.BytesIO(d.panel(cube))) as im:
            self.assertFalse(im.getexif())
            im.load()


class Privacy(unittest.TestCase):
    def test_reject_unsafe_paths_and_tracked_files(self):
        with self.assertRaises(ValueError):
            d.local(Path("../test"))
        with self.assertRaises(ValueError):
            d.local(Path.cwd())
        with (
            patch.object(d, "git", side_effect=[b"probe\0", b"tracked"]),
            self.assertRaises(ValueError),
        ):
            d.ignored([Path("probe")])
        with patch.object(d, "git", return_value=b""), self.assertRaises(ValueError):
            d.ignored([Path("probe")])

    def test_exclusive_write_tamper_and_link_rejection(self):
        d.secure(d.PRIVATE, True)
        d.ignored([d.HOME / "probe"])
        d.local(d.HOME).mkdir(mode=0o700, exist_ok=True)
        d.secure(d.HOME, True)
        with tempfile.TemporaryDirectory(dir=d.HOME) as tmp:
            path = Path(tmp).absolute().relative_to(Path.cwd())
            payload = {"queue.json": b"synthetic"}
            with patch.object(d, "HOME", path):
                with self.assertRaises(FileNotFoundError):
                    d.publish_private(payload, True)
                d.publish_private(payload, False)
                d.publish_private(payload, True)
                p = path / "queue" / "queue.json"
                with self.assertRaises(ValueError):
                    d.publish_private({"queue.json": b"changed"}, False)
                self.assertEqual(p.read_bytes(), b"synthetic")
                p.chmod(0o400)
                with self.assertRaises(ValueError):
                    d.publish_private(payload, True)
                p.chmod(0o600)
                link = path / "alias"
                os.link(p, link)
                with self.assertRaises(ValueError):
                    d.publish_private(payload, True)
                link.unlink()
                link.symlink_to("queue")
                with self.assertRaises(ValueError):
                    d.local(link / "queue.json")
                p.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    d.publish_private(payload, True)
