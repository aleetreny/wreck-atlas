"""Deterministic CPU tests, synthetic tensors only. No network or production training."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import torch

from .data import Labeled, Ocean, check_raster, digest
from .evaluate import Scorer, ensemble, load_weights, score_batches, summarize
from .local import PRIVATE, extract
from .model import CHANNELS, physical
from .prepare import select
from .train import _load, finetune, pretrain


def setUpModule():
    torch.set_num_threads(2)


class Geometry(unittest.TestCase):
    def test_nodata_datum_and_resolution(self):
        z = torch.full((2, 64, 64), -40.0)
        z[:, 32, 32] += 1
        z[:, 2, 2] = torch.nan
        r = torch.tensor([2.0, 4.0])
        x = physical(z, r)
        self.assertTrue(torch.isfinite(x).all())
        self.assertTrue(torch.all(x[:, :, 2, 2] == 0))
        self.assertGreater(
            float(x[0, CHANNELS.index("slope"), 32, 31]),
            float(x[1, CHANNELS.index("slope"), 32, 31]),
        )
        torch.testing.assert_close(x, physical(z + 10, r), rtol=0, atol=1e-4)
        torch.testing.assert_close(x[:1], physical(z[:1], r[:1]))

    def test_halo_alignment_and_bounds(self):
        z = np.arange(80**2, dtype="f4").reshape(80, 80)
        xy = np.array([[2.0, 62.0], [62.0, 2.0]])
        block = extract(z, xy, 0, 64, 32)
        self.assertTrue(np.array_equal(block[0], z[:64, :64]))
        self.assertTrue(np.array_equal(block[1], z[15:79, 15:79]))
        with self.assertRaises(AssertionError):
            extract(z, xy + 1, 0, 64, 32)

    def test_negative_mining(self):
        strength = np.r_[0.15, 0.7, np.zeros(20), -np.ones(400)]
        features = np.repeat(np.arange(len(strength))[:, None], 3, axis=1)
        idx, y = select({"X": features}, strength, np.random.default_rng(5))
        self.assertEqual(set(y), {-1, 0, 1, 2})
        self.assertTrue((strength[idx[y <= 0]] < 0).all())
        self.assertTrue({0, 1} == set(idx[y > 0]))
        self.assertTrue(idx[y < 0].min() > 380)

    def test_evaluation_and_indivisible_ties(self):
        xy = np.array([[0.0, 0.0], [1.0, 0.0], [150.0, 0.0]])
        scores = {
            "profiles": np.ones(3),
            "ssl": np.ones(3),
            "scratch": np.array([1.0, 1.0, 2.0]),
        }
        report = summarize(xy, xy[:1], 10.0, scores)
        self.assertEqual(report["models"]["ensemble"]["curve"][0]["tp"], 0)
        self.assertEqual(report["models"]["ensemble"]["review100"]["tp"], 1)
        self.assertEqual(report["models"]["ensemble"]["review100"]["reviews"], 1)
        self.assertEqual(report["models"]["ensemble"]["review100"]["recall"], 1)
        self.assertEqual(report["models"]["scratch"]["review100"]["tp"], 0)
        self.assertTrue(
            np.all(ensemble(scores["profiles"], scores["ssl"]) == -np.log(2))
        )
        self.assertIsNone(summarize(xy, xy[:0], 10.0, scores)["models"]["ssl"]["curve"])
        with self.assertRaises(ValueError):
            summarize(xy, xy, 10.0, {"ssl": np.ones(2)})


class Training(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(dir=PRIVATE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ssl = self.root / "ssl"
        self.ssl.mkdir()
        rng = np.random.default_rng(22)
        self.z = rng.normal(-20, 0.25, size=(20, 64, 64)).astype("f4")
        self.z[:, :2, :] = np.nan
        self.res = np.full(20, 4, "f4")
        self.folds = np.repeat(np.arange(5, dtype="u1"), 4)
        for i, rows in enumerate((slice(0, 7), slice(7, 20))):
            np.savez(
                self.ssl / f"{i}.npz",
                z=self.z[rows],
                res=self.res[rows],
                basin="synthetic",
            )
        self.supervised = self.root / "supervised.npz"
        np.savez_compressed(
            self.supervised,
            z=self.z,
            res=self.res,
            fold=self.folds,
            y=np.tile(np.array([-1, 0, 1, 2], "i1"), 5),
        )

    def test_contract_and_fold_isolation(self):
        ds = Labeled(self.supervised, torch.device("cpu"))
        for i in range(6):
            ix = torch.cat(ds.groups[i]).numpy()
            self.assertEqual(set(ix), set(np.flatnonzero(self.folds != i)))
        np.savez(
            self.supervised,
            z=self.z,
            res=self.res,
            fold=self.folds,
            y=np.zeros(20),
            extra=np.zeros(20),
        )
        with self.assertRaises(ValueError):
            Labeled(self.supervised, torch.device("cpu"))
        self.z[1] = np.nan
        with self.assertRaises(ValueError):
            check_raster(self.z, self.res, True)
        with self.assertRaises(ValueError):
            pretrain(self.root, batch=8, steps=50, device="cpu")

    def test_cursor_resume_across_shards_and_epochs(self):
        stream = Ocean(self.ssl, 1, torch.device("cpu"))
        stream.next(9)
        cursor = stream.state()
        a, _ = stream.next(35)
        replay = Ocean(self.ssl, 1, torch.device("cpu"))
        replay.restore(cursor)
        b, _ = replay.next(35)
        torch.testing.assert_close(a, b, equal_nan=True)
        self.assertEqual(replay.epoch, 2)

    def test_isolated_pilot(self):
        params = {
            "device": "cpu",
            "steps": 1,
            "batch": 8,
            "root": self.root,
            "experiment": "pilot",
            "seconds": 60,
        }
        pretrain(**params)
        info = finetune(**params, scratch=False)
        self.assertEqual(info["updates"], 6)
        self.assertFalse((self.root / "seafloor_v2/encoder.pt").exists())
        with self.assertRaises(ValueError):
            pretrain(**(params | {"experiment": "../bad"}))

    def test_interrupted_checkpoint_and_detector(self):
        def interrupt():
            raise InterruptedError("simulated preemption")

        params = {
            "root": self.root,
            "batch": 8,
            "steps": 2,
            "device": "cpu",
            "seconds": 60,
        }
        dest = self.root / "seafloor_v2"
        for method, kind, name in (
            (pretrain, "ssl", "encoder"),
            (finetune, "fit", "detectors"),
        ):
            with self.assertRaises(InterruptedError):
                method(commit=interrupt, checkpoint_seconds=1e-6, **params)
            with self.assertRaises(ValueError):
                method(**params, seed=3)
            res = method(**params)
            self.assertTrue(res["completed"])
            self.assertEqual(res["steps_this_call"], 1)
            resumed = _load(dest / f"{name}.pt")
            for p in (
                dest / f"{name}.pt",
                dest / f"{kind}_resume.pt",
                dest / f"{kind}.json",
            ):
                p.unlink()
            res = method(**params)
            self.assertEqual(res["steps_this_call"], 2)
            direct = _load(dest / f"{name}.pt")
            field = "encoder" if kind == "ssl" else "models"
            torch.testing.assert_close(direct[field], resumed[field], rtol=0, atol=0)
        self.assertEqual(len(direct["models"]), 12)
        (dest / "supervised.json").write_text(
            json.dumps({"sha256": digest(self.supervised)})
        )
        with (
            patch(__package__ + ".evaluate.WORK", dest),
            patch(__package__ + ".evaluate.SUPERVISED", self.supervised),
        ):
            direct = load_weights()
            (dest / "detectors.pt").write_bytes(b"corrupted")
            with self.assertRaises(AssertionError):
                load_weights()
        for held in ("external", "ireland"):
            scorer = Scorer(direct, held, 4)
            scores = score_batches(scorer, [(np.array([1, 0]), self.z[[1, 0]])], 2)
            self.assertEqual(set(scores), {"ssl", "scratch"})
            self.assertTrue(np.array_equal(scores["ssl"], scorer(self.z[:2])["ssl"]))


if __name__ == "__main__":
    unittest.main()
