"""Training data contract. No GIS dependencies or georeferenced inputs."""

import hashlib
import json
from collections import OrderedDict
from io import BytesIO

import numpy as np
import torch


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for buf in iter(lambda: f.read(1 << 20), b""):
            h.update(buf)
    return h.hexdigest()


def check_raster(z, res, ssl):
    if (
        z.ndim != 3
        or z.shape[1:] != (64, 64)
        or len(z) == 0
        or res.shape != (len(z),)
        or z.dtype != np.float32
        or res.dtype != np.float32
    ):
        raise ValueError("Expected nonempty float32 z[N,64,64] and res[N]")
    if not (np.isfinite(res) & (res > 0)).all():
        raise ValueError("Invalid ground resolution")
    for start in range(0, len(z), 1024):
        a = z[start : start + 1024]
        if np.isinf(a).any() or np.any(np.abs(a) > 12000):
            raise ValueError("Use measured elevations in metres and NaN for nodata")
        if ssl and np.any(np.isfinite(a).mean((1, 2)) < 0.95):
            raise ValueError("SSL patch has less than 95% measured cells")
        if not ssl and not np.isfinite(a[:, 32, 32]).all():
            raise ValueError("Invalid supervised center")


class Ocean:
    """Seeded shuffling without replacement, exact cursor resume, bounded GPU cache."""

    def __init__(self, folder, seed, device):
        self.paths = sorted(folder.glob("*.npz"))
        if not self.paths:
            raise ValueError("Missing ssl/*.npz")
        self.seed = seed
        self.device = device
        items = [(p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in self.paths]
        self.identity = hashlib.sha256(json.dumps(items).encode()).hexdigest()
        self.hashes = {}
        self.rows = {}
        self.cache = OrderedDict()
        self.limit = 256 << 20
        if device.type == "cuda":
            self.limit = int(
                torch.cuda.get_device_properties(device).total_memory * 0.4
            )
        self.size = 0
        self.epoch = self.cursor = self.offset = 0
        self.order = self.perm = None

    def state(self):
        return {
            "hashes": self.hashes,
            "rows": self.rows,
            "epoch": self.epoch,
            "cursor": self.cursor,
            "offset": self.offset,
        }

    def restore(self, state):
        self.hashes, self.rows = state["hashes"], state["rows"]
        self.epoch, self.cursor, self.offset = (
            state["epoch"],
            state["cursor"],
            state["offset"],
        )
        self.order = self.perm = None

    def load(self, key):
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        payload = self.paths[key].read_bytes()
        sha = hashlib.sha256(payload).hexdigest()
        if key in self.hashes and self.hashes[key] != sha:
            raise ValueError("SSL data changed since checkpoint")
        with np.load(BytesIO(payload), allow_pickle=False) as f:
            if set(f.files) != {"z", "res", "basin"} or len(f.files) != 3:
                raise ValueError("SSL shard schema mismatch")
            basin = f["basin"]
            if (
                basin.shape
                or basin.dtype.kind not in "US"
                or not str(basin.item()).strip()
            ):
                raise ValueError("SSL basin must be a nonempty scalar string")
            z, r = f["z"], f["res"]
            check_raster(z, r, True)
        self.hashes[key], self.rows[key] = sha, len(z)
        size = z.nbytes + r.nbytes
        while self.cache and self.size + size > self.limit:
            _, (old, res) = self.cache.popitem(last=False)
            self.size -= old.numel() * 4 + res.numel() * 4
            del old, res
        self.cache[key] = (
            torch.from_numpy(z).to(self.device),
            torch.from_numpy(r).to(self.device),
        )
        self.size += size
        return self.cache[key]

    def next(self, batch):
        chunks, scales = [], []
        while batch:
            if self.order is None:
                self.order = np.random.default_rng([self.seed, self.epoch]).permutation(
                    len(self.paths)
                )
            k = int(self.order[self.cursor])
            z, r = self.load(k)
            if self.perm is None:
                rng = np.random.default_rng([self.seed, self.epoch, k, 1])
                self.perm = torch.from_numpy(rng.permutation(len(z))).to(self.device)
            n = min(batch, len(z) - self.offset)
            idx = self.perm[self.offset : self.offset + n]
            chunks.append(z.index_select(0, idx))
            scales.append(r.index_select(0, idx))
            self.offset += n
            batch -= n
            if self.offset == len(z):
                self.offset = 0
                self.cursor += 1
                self.perm = None
                if self.cursor == len(self.paths):
                    self.epoch += 1
                    self.cursor = 0
                    self.order = None
        return torch.cat(chunks), torch.cat(scales)

    def stats(self):
        return {
            "shards": len(self.paths),
            "shards_read": len(self.hashes),
            "duplicate_shards": len(self.hashes) - len(set(self.hashes.values())),
            "rows_in_opened_shards": sum(self.rows.values()),
            "full_epochs": self.epoch,
            "hashes_sha256": hashlib.sha256(
                json.dumps(self.hashes, sort_keys=True).encode()
            ).hexdigest(),
        }


class Labeled:
    """Numeric fold IDs 0..4 are withheld individually. ID 5 trains on all five."""

    def __init__(self, path, device):
        self.identity = digest(path)
        self.device = device
        self.groups = []
        self.counts = []
        with np.load(path, allow_pickle=False) as f:
            if set(f.files) != {"z", "res", "fold", "y"} or len(f.files) != 4:
                raise ValueError("Unexpected supervised fields")
            z, r, y, fold = f["z"], f["res"], f["y"], f["fold"]
        check_raster(z, r, False)
        if (
            y.shape != r.shape
            or fold.shape != r.shape
            or y.dtype != np.int8
            or fold.dtype != np.uint8
            or not np.isin(y, [-1, 0, 1, 2]).all()
            or set(np.unique(fold)) != set(range(5))
        ):
            raise ValueError("Invalid training labels or fold IDs")
        for held in range(6):
            keep = fold != held
            groups = []
            for mask in (y > 0, y == 0, y < 0):
                idx = np.flatnonzero(keep & mask)
                if not len(idx):
                    raise ValueError("Empty training stratum")
                groups.append(torch.from_numpy(idx).to(device))
            self.groups.append(groups)
            self.counts.append([len(g) for g in groups])
        self.z = torch.from_numpy(z).to(device)
        self.r = torch.from_numpy(r).to(device)
        self.y = torch.from_numpy(y).to(device)

    def sample(self, held, batch):
        # One fourth positives, one eighth high-relief negatives, rest ordinary background.
        parts = [batch // 4, batch - batch // 4 - batch // 8, batch // 8]
        idx = torch.cat(
            [
                g[torch.randint(len(g), (n,), device=self.device)]
                for g, n in zip(self.groups[held], parts)
            ]
        )
        return self.z.index_select(0, idx), self.r[idx], self.y[idx]
