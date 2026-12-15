"""All synthetic assets stay in RAM. The optional historical smoke has no inference."""

from collections import Counter
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from pyproj import CRS, Transformer
import rasterio as rio
import torch

from pipeline.cloud.sea import transfer_windows
from pipeline.seafloor_v2.model import Detector

from . import inputs, separation, surface
from .evaluate import encode, evaluate, final_config, infer, prepare, scoring
from .inputs import EPSG, PRODUCT, SIZE, Window
from .separation import SPAN

DIGEST = "b" * 64


def setUpModule():
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)


def synthetic_cell(region):
    code = EPSG[region]
    w, s, e, n = CRS.from_epsg(code).area_of_use.bounds
    lon = (w + e) / 2 if w < e else (w + e) / 2 + 180
    x, y = Transformer.from_crs(4326, code, always_xy=True).transform(lon, (s + n) / 2)
    return int(x // SPAN), int(y // SPAN)


def window(
    product="UK_EA_COASTAL", kind="multibeam", shift=0, stratum="area", key="synthetic"
):
    region = PRODUCT[product]
    col, row = synthetic_cell(region)
    job = dict(
        id=key,
        product=product,
        source_kind=kind,
        year=2025,
        year_end=2025,
        provider_meta=dict(
            project_ids=["test-project"], collection_id="test-collection"
        ),
        res_m=2,
        vertical_datum="Ordnance Datum Newlyn" if region == "uk" else "NZVD2016",
        evaluation=True,
    )
    meta = dict(
        id=key,
        product=product,
        kind=kind,
        epsg=EPSG[region],
        col=col + shift,
        row=row,
        sha=DIGEST,
        year=job["year"],
        stratum=stratum,
    )
    return Window(job, meta, np.full((SIZE, SIZE), -20.0, "f4"))


def ref(win, source="UKHO", name="private-test-id", entity="private-entity", offset=0):
    x, y = win.cell
    lon, lat = Transformer.from_crs(win.meta["epsg"], 4326, always_xy=True).transform(
        x * SPAN + (SIZE // 2 + 0.5) * 4 + offset,
        (y + 1) * SPAN - (SIZE // 2 + 0.5) * 4,
    )
    return dict(
        lon=lon,
        lat=lat,
        source=source,
        has_exact_coords=True,
        is_primary_official=True,
        record_kind="wreck_site",
        rid=source + ":" + name,
        wreck_id=entity,
    )


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def pack(windows):
    blob = BytesIO()
    np.savez_compressed(
        blob,
        meta=np.asarray(json.dumps([w.meta for w in windows])),
        **{f"z{i}": w.z for i, w in enumerate(windows)},
    )
    return blob.getvalue()


def gzip_lines(rows):
    return gzip.compress(b"".join(encode_line(row) for row in rows), mtime=0)


def encode_line(row):
    return (json.dumps(row) + "\n").encode()


class Receipt(unittest.TestCase):
    def test_real_contract_and_tampering_in_memory(self):
        first, second = window(), window(shift=1, stratum="site")
        first.z[SIZE // 2, SIZE // 2] = -15
        folder = inputs.ROOT / "wreck-atlas-survey-synthetic"
        queue = inputs.ROOT / "survey-test.gz"
        archive, tiles = folder / "windows-000000.npz", folder / "tiles.gz"
        jobs = {first.job["id"]: first.job}
        data = {
            queue: gzip_lines([{"blocked": []}, first.job]),
            archive: pack([first, second]),
            tiles: gzip_lines([dict(id=first.job["id"], files=[DIGEST], held=2)]),
        }
        data[folder.with_suffix(".config.json")] = encode(
            dict(
                stage="survey",
                name=folder.name,
                options=dict(sha=digest(data[queue]), file=queue.name),
            )
        )
        result = dict(
            requested=1,
            processed=1,
            failed=0,
            input_sha256=digest(data[queue]),
            tiles_sha256=digest(data[tiles]),
            packs={
                archive.name: digest(data[archive]),
                "crops-000000.npz": "not-accessed",
            },
        )
        receipt = folder.with_suffix(".json")
        data[receipt] = encode(dict(stage="survey", result=result))
        with (
            patch.object(inputs, "local", lambda p: p),
            patch.object(Path, "glob", return_value=[archive]),
            patch.object(Path, "open", lambda p, *a, **kw: BytesIO(data[p])),
        ):
            _, unpacked, _ = inputs.delivery(folder, jobs)
            self.assertEqual(len(unpacked), 2)
            self.assertTrue(np.array_equal(unpacked[0].z, first.z))
            for path in (archive, tiles, queue):
                data[path] += b"x"
                with self.assertRaises(ValueError):
                    inputs.delivery(folder, jobs)
                data[path] = data[path][:-1]
            result["packs"].clear()
            data[receipt] = encode(dict(stage="survey", result=result))
            with self.assertRaises(ValueError):
                inputs.delivery(folder, jobs)

    def test_rejects_invalid_kind_hash_resolution_and_elevations(self):
        for field in (
            "kind",
            "sha",
            "epsg",
            "stratum",
            "year",
            "z",
            "size",
            "dtype",
            "evaluation",
        ):
            w = window()
            if field == "z":
                w.z[0, 0] = 10
            elif field == "size":
                w.z = w.z[:256]
            elif field == "dtype":
                w.z = w.z.astype("f8")
            elif field == "evaluation":
                w.job["evaluation"] = False
            else:
                w.meta[field] = "wrong"
            key = w.job["id"]
            raw = pack([w])
            with self.assertRaises(ValueError):
                list(
                    inputs.unpack(
                        BytesIO(raw),
                        digest(raw),
                        {key: dict(files=[DIGEST])},
                        {key: w.job},
                    )
                )

    def test_final_weights_only(self):
        base = dict(device="cuda", step=9, steps=9, completed=True, experiment=None)
        ssl = dict(**base, kind="ssl", weights_sha256=DIGEST)
        fit = dict(**base, kind="fit", encoder_sha256=DIGEST, ssl_steps=9, folds=6)
        final_config(fit, ssl)
        for field, bad in (
            ("experiment", "pilot"),
            ("completed", False),
            ("step", 8),
            ("device", "cpu"),
        ):
            for cfg in (fit, ssl):
                with patch.dict(cfg, {field: bad}), self.assertRaises(ValueError):
                    final_config(fit, ssl)
        shards = ["abc", "def", "ghi"]
        order = np.random.default_rng([1, 0]).permutation(len(shards))
        h = {int(k): shards[k] for k in order[:2]}
        meta = dict(
            seed=1,
            shards=3,
            shards_read=2,
            hashes_sha256=digest(json.dumps(h, sort_keys=True).encode()),
        )
        self.assertTrue(separation.ssl_verified(meta, shards))
        self.assertFalse(separation.ssl_verified(meta, ["bad"] * 3))


class Mosaic(unittest.TestCase):
    def test_owner_order_missing_cells_and_campaign(self):
        a = window()
        b = window(stratum="site", key="b")
        a.z[:100] = np.nan
        b.z.fill(-40)
        counts = Counter()
        layers, owners = surface.merge([b, a, a], counts)
        self.assertEqual(len(layers), 1)
        z = next(iter(layers.values()))
        self.assertTrue((z[:100] == -40).all() and (z[100:] == -20).all())
        self.assertEqual(counts["overlapping_pixels"], 2 * (SIZE - 100) * SIZE)
        _, info, _ = surface.support("uk", layers, owners)
        self.assertEqual(info["mbes"]["strata"]["site"]["measured"], 100 * SIZE)
        for field, value in (
            ("year", 2024),
            ("vertical_datum", "other"),
            ("provider_meta", dict(project_ids=["other"])),
        ):
            with patch.dict(b.job, {field: value}):
                self.assertEqual(len(surface.merge([a, b], Counter())[0]), 2)
        au = window("AUSSEABED")
        au2 = window("AUSSEABED")
        au2.meta["sha"] = "c" * 64
        self.assertNotEqual(au.group, au2.group)

    def test_borders_and_no_seam_between_incompatible_layers(self):
        a, b = window(), window(shift=1)
        layers, owners = surface.merge([a, b], Counter())
        valid, info, _ = surface.support("uk", layers, owners)
        self.assertTrue(valid[a.cell][200, -1] and valid[b.cell][200, 0])
        self.assertEqual(info["mbes"]["components"], 1)
        b.job["year"] -= 1
        layers, owners = surface.merge([a, b], Counter())
        valid, info, _ = surface.support("uk", layers, owners)
        self.assertFalse(valid[a.cell][200, -1] or valid[b.cell][200, 0])
        self.assertEqual(info["mbes"]["components"], 2)
        a.z[:, :] = np.nan
        a.z[::2, ::2] = -20
        _, info, _ = surface.support("uk", *surface.merge([a], Counter()))
        self.assertEqual(info["mbes"]["pixels"], 0)

    def test_separate_modalities(self):
        items = [
            window("AUSSEABED", k)
            for k in ("topobathy_lidar", "multibeam_lidar", "multibeam")
        ]
        items[1].z[:128] = np.nan
        items[2].z[:256] = np.nan
        layers, owners = surface.merge(items, Counter())
        _, info, _ = surface.support("australia", layers, owners)
        self.assertEqual(
            [info[k]["strata"]["area"]["measured"] for k in inputs.SENSORS],
            [256 * SIZE, 128 * SIZE, 128 * SIZE],
        )
        self.assertLess(sum(r["pixels"] for r in info.values()), SIZE**2)

    def test_reference_rules(self):
        w = window("INFOMAR")
        rows = [
            ref(w),
            ref(w, "INFOMAR", "b", "b", 20),
            ref(w, "INFOMAR", "c", "b", 800),
            ref(w, "WIID", "d", "d", 250),
            ref(w, "WIID", "e", "veto", 500),
            ref(w, "UKHO", "old", "veto", 550),
        ]
        for i, field in enumerate(
            ("has_exact_coords", "is_primary_official", "record_kind")
        ):
            rows.append(
                dict(
                    ref(w, "INFOMAR", str(i), str(i), 100 + i * 80),
                    **{field: "hulk" if field == "record_kind" else False},
                )
            )
        sites = surface.catalogue(pd.DataFrame(rows), {"UKHO:old"})
        valid, info, _ = surface.support("ireland", *surface.merge([w], Counter()))
        stats = Counter()
        charts, _ = surface.references(
            "ireland", sites, valid, info, stats, lambda *a: None
        )
        self.assertEqual(stats["reference_rows_vetoed"], 2)
        self.assertEqual(stats["repeated_entities"], 1)
        self.assertEqual(stats["nearby_centres"], 1)
        self.assertEqual([len(c) for c in charts["mbes"]], [2, 1])

    def test_half_open(self):
        mask = np.zeros((SIZE, SIZE), "u1")
        mask[0, 0] = 1
        points = pd.DataFrame({"x": [0, SPAN, 0, -1], "y": [0, 0, -SPAN, 0]})
        self.assertEqual(len(surface.on_support(points, {(0, -1): mask})), 1)


class Integration(unittest.TestCase):
    def test_empty_region_and_support_without_references(self):
        w = window()
        sites = surface.catalogue(pd.DataFrame([ref(w, offset=SPAN)]), set())
        regions, ready = prepare(
            {"uk": [w]}, {r: Counter() for r in EPSG}, sites, {}, lambda *a: None
        )
        self.assertEqual(regions["uk"]["sensors"]["mbes"]["status"], "no_references")
        self.assertEqual(regions["ireland"]["sensors"]["mbes"]["status"], "no_support")
        with patch.object(scoring, "Scorer", side_effect=AssertionError):
            evaluate(dict(regions=regions), ready, None)
        self.assertIsNone(regions["uk"]["sensors"]["mbes"]["evaluation"])

    def test_distance_veto_and_omitted_basin(self):
        w = window("INFOMAR")
        r = ref(w)
        ll = np.array([[r["lon"], r["lat"]]])
        tr = Transformer.from_crs(4326, separation.PRIOR["ireland"], always_xy=True)
        pos = np.column_stack(tr.transform(*ll.T))
        with (
            patch.object(separation, "TRAIN", ["ireland"]),
            patch.object(separation, "local", lambda p: p),
            patch.object(separation, "sha", return_value=DIGEST),
            patch.object(
                separation,
                "read",
                return_value={"inputs": {"features": {"ireland": DIGEST}}},
            ),
            patch.object(np, "load") as loader,
        ):
            cache = loader.return_value.__enter__
            cache.return_value = {"xy": pos + [500.0, 0.0]}
            separation.negative_veto("ireland", ll)
            loader.assert_not_called()
            with self.assertRaises(ValueError):
                separation.negative_veto("uk", ll)
            cache.return_value = {"xy": pos + [501.0, 0.0]}
            separation.negative_veto("uk", ll)

    def test_cached_survey_cannot_be_reintroduced(self):
        w = window()
        known = {}
        self.assertTrue(separation.separated("uk", [w], known, Counter()))
        self.assertFalse(separation.separated("uk", [w], known, Counter()))

    def test_regions_unsnapped_references_synthetic_detector(self):
        specs = [
            ("UK_EA_COASTAL", "multibeam", "UKHO"),
            ("INFOMAR", "multibeam", "INFOMAR"),
            ("AUSSEABED", "multibeam_lidar", "AUCHD"),
            ("NZ_COASTAL_1M", "topobathy_lidar", "NZ_LINZ"),
        ]
        windows, refs = {}, []
        for product, kind, source in specs:
            a = window(product, kind)
            b = window(product, kind, shift=1, stratum="site")
            a.z[SIZE // 2, SIZE // 2] = -16
            refs.extend(
                [
                    ref(a, source, product, product),
                    ref(b, source, product + "2", product + "2"),
                ]
            )
            raw = pack([a, b])
            jobs = {a.job["id"]: a.job}
            records = {a.job["id"]: dict(files=[DIGEST])}
            windows[PRODUCT[product]] = list(
                inputs.unpack(BytesIO(raw), digest(raw), records, jobs)
            )
        sites = surface.catalogue(pd.DataFrame(refs), set())
        regions, ready = prepare(
            windows, {r: Counter() for r in EPSG}, sites, {}, lambda *a: None
        )
        torch.manual_seed(42)
        weights = Detector().state_dict()
        bundle = dict(
            config=dict(scratch=False), models=dict(ssl_2=weights, ssl_5=weights)
        )
        with patch.object(
            scoring, "profile_scores", side_effect=lambda x, k: np.ones(len(x))
        ) as score:
            report = evaluate(dict(regions=regions), ready, bundle)
        self.assertEqual(
            [c.args[1] for c in score.call_args_list],
            ["external", "ireland", "external", "external"],
        )
        for product, kind, _ in specs:
            r = regions[PRODUCT[product]]["sensors"][inputs.KINDS[kind]]
            self.assertEqual(r["status"], "supported")
            out = r["evaluation"]
            self.assertEqual(out["n"], 2)
            self.assertEqual(out["proposals"], 1)
            self.assertEqual(out["models"]["ensemble"]["curve"][6]["recall"], 0.5)
            self.assertEqual(out["models"]["ssl"]["review100"]["reviews"], 0)
            self.assertEqual(out["models"], out["comparable"]["models"])
        self.assertEqual(regions["nz"]["sensors"]["mbes"]["status"], "no_support")
        output = encode(report)
        for token in (
            b'"xy"',
            b'"rid"',
            b'"lat"',
            b'"lon"',
            b'"score"',
            b'"wreck_id"',
            b'"col"',
            b'"row"',
            b"synthetic",
        ):
            self.assertNotIn(token, output)

    def test_regional_ties_and_zero_proposals(self):
        a, b = window(), window(shift=1, stratum="site")
        counts = {r: Counter() for r in EPSG}
        for w in (a, b):
            w.z[SIZE // 2, SIZE // 2] = -15
        sites = surface.catalogue(pd.DataFrame([ref(a)]), set())
        regions, ready = prepare({"uk": [a, b]}, counts, sites, {}, lambda *a: None)
        row = regions["uk"]["sensors"]["mbes"]

        class Tied:
            models = {"ssl": None}
            held = "external"
            batch = 1

            def __call__(self, crops):
                return {"ssl": np.ones(len(crops))}

        layers, charts = ready["uk"]
        with patch.object(
            scoring, "profile_scores", side_effect=lambda x, k: np.ones(len(x))
        ):
            out = infer(layers, "mbes", charts["mbes"], row, Tied())
            self.assertEqual(out["models"]["profiles"]["curve"][6]["tp"], 0)
            self.assertEqual(out["models"]["profiles"]["full_tp"], 1)
            for z in layers.values():
                z.fill(-20)
            out = infer(layers, "mbes", charts["mbes"], row, Tied())
            self.assertEqual(out["models"]["ssl"]["curve"][6]["recall"], 0)

    def test_real_pm1531_geometry_only(self):
        files = sorted(separation.EA.glob("ea_PM_1531_*.tif"))
        if not files:
            self.skipTest("Historical PM_1531 not installed")
        inputs.check_lock()
        known, shards = separation.history()
        self.assertTrue(shards and separation.old_keys())
        w = window()
        w.job["provider_meta"]["project_ids"] = ["PM_1531"]
        parts = []
        for path in files:
            h = inputs.sha(path)
            with rio.open(path) as src:
                for m, z in transfer_windows(src, w.job, [], 3):
                    z[(z >= 0) | (z < -11000)] = np.nan
                    m.update(sha=h, kind="multibeam")
                    parts.append(Window(w.job, m, z))
            self.assertTrue(h == inputs.sha(path))
        valid, info, _ = surface.support("uk", *surface.merge(parts, Counter()))
        self.assertTrue(valid and info["mbes"]["pixels"] > 0)
        self.assertFalse(separation.separated("uk", parts, known, Counter()))
        self.assertEqual(
            inputs.exclusions()(dict(w.job, url=""), dict(raw=[], files=[])),
            "prior_campaign",
        )


if __name__ == "__main__":
    unittest.main()
