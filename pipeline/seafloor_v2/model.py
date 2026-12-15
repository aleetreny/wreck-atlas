"""Shared physical transform, masked cross-scale reconstruction and proposal reranking."""

import torch
from torch import nn
from torch.nn import functional as F

VERSION = "residual-mae-contrast-v2.1"
CHANNELS = (
    "bpi7",
    "bpi17",
    "bpi31",
    "rugosity7",
    "slope",
    "laplacian",
    "light_e",
    "light_w",
    "light_n",
    "light_s",
    "valid",
    "log_res",
)


def physical(z, res):
    """N×64×64 measured elevations -> N×12×64×64 float32, independent of the batch."""
    z = z.float().unsqueeze(1)
    r = res.float().view(-1, 1, 1, 1)
    ok = torch.isfinite(z)
    m = ok.float()
    v = torch.where(ok, z, 0)
    avg = v.sum((2, 3), keepdim=True) / m.sum((2, 3), keepdim=True).clamp_min(1)
    v = (v - avg) * m

    # Smooth on progressively coarser lattices. Pool sums and counts separately.
    def stats(x, kernel, stride):
        a = F.avg_pool2d(x, kernel, stride, kernel // 2, count_include_pad=True)
        if stride != 1:
            a = F.interpolate(a, size=(64, 64), mode="bilinear", align_corners=False)
        return a[:, 1:] / a[:, :1].clamp_min(1e-6)

    local = stats(torch.cat((m, v, v.square()), 1), 7, 1)
    sm = local[:, :1]
    rough = (local[:, 1:] - sm.square()).clamp_min(0).sqrt()
    pair = torch.cat((m, v), 1)
    mid = stats(pair, 17, 2)
    broad = stats(pair, 31, 4)

    # No derivative across a missing neighbour, no wrapped boundaries.
    pad = F.pad(pair, (1, 1, 1, 1))

    def diff(q):
        return q[:, :1] * (q[:, 1:] - v)

    e = diff(pad[:, :, 1:-1, 2:])
    w = diff(pad[:, :, 1:-1, :-2])
    n = diff(pad[:, :, :-2, 1:-1])
    s = diff(pad[:, :, 2:, 1:-1])
    gx, gy = (e - w) / (2 * r), (n - s) / (2 * r)
    grad2 = gx.square() + gy.square()
    lap = (e + w + n + s) / r.square()
    normal = torch.rsqrt(1 + 16 * grad2)
    shade = [(1 - 4 * g) * normal - 1 for g in (gx, -gx, gy, -gy)]
    geom = torch.cat(
        (
            (v - sm) * 5,
            (v - mid) * 3,
            (v - broad) * 2,
            rough * 4,
            grad2.sqrt() * 16,
            lap * 30,
        ),
        dim=1,
    )
    inputs = torch.cat(
        (torch.asinh(geom), *shade, m, torch.log2(r / 4).expand_as(m)), 1
    )
    return (inputs * m).contiguous(memory_format=torch.channels_last)


def augment(z, jitter):
    """Per-item D4 and small vertical gain, before computing directional features."""
    b = len(z)
    device = z.device
    d = torch.arange(64, device=device)
    flags = torch.rand(3, b, 1, 1, device=device) < 0.5
    u = torch.where(flags[0], 63 - d, d)
    v = torch.where(flags[1], 63 - d[:, None], d[:, None])
    x, y = torch.where(flags[2], u, v), torch.where(flags[2], v, u)
    if jitter:
        shift = torch.randint(-jitter, jitter + 1, (2, b, 1, 1), device=device)
        x, y = (x + shift[0]).clamp(0, 63), (y + shift[1]).clamp(0, 63)
    out = torch.gather(z.flatten(1), 1, (64 * y + x).flatten(1)).view_as(z)
    return out * (0.85 + 0.30 * torch.rand(b, 1, 1, device=device))


def conv(a, b, kernel=3, stride=1):
    return nn.Sequential(
        nn.Conv2d(a, b, kernel, stride, kernel // 2, bias=False),
        nn.BatchNorm2d(b),
        nn.SiLU(),
    )


class Residual(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.path = nn.Sequential(
            conv(width, width),
            nn.Conv2d(width, width, 3, padding=1, bias=False),
            nn.BatchNorm2d(width),
        )
        nn.init.zeros_(self.path[-1].weight)

    def forward(self, x):
        return F.silu(x + self.path(x))


class Encoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.fine = nn.Sequential(
            conv(len(CHANNELS), 32, 5, 2),
            Residual(32),
            conv(32, 64, 3, 2),
            Residual(64),
        )
        self.mid = nn.Sequential(conv(64, 96, 3, 2), Residual(96), Residual(96))
        self.deep = nn.Sequential(conv(96, 160, 3, 2), Residual(160), Residual(160))

    def forward(self, x):
        a = self.fine(x)
        b = self.mid(a)
        return a, b, self.deep(b)


class MaskedContrast(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = Encoder()
        self.projector = nn.Sequential(
            nn.Linear(160, 256), nn.BatchNorm1d(256), nn.SiLU(), nn.Linear(256, 128)
        )
        self.decode = nn.Sequential(conv(320, 96, 1), Residual(96), nn.Conv2d(96, 6, 1))

    def forward(self, z, res):
        b = len(z)
        # Recompute all visible derivatives AFTER masking the raw soundings.
        view = augment(z, 0)
        mask = torch.rand(b, 1, 8, 8, device=z.device) < 0.5
        hidden = F.interpolate(mask.float(), scale_factor=8)[:, 0].bool()
        target = physical(view, res)
        visible = physical(view.masked_fill(hidden, torch.nan), res)
        other = physical(augment(z, 2), res)
        a, m, d = self.encoder(torch.cat((visible, other)))
        fused = torch.cat(
            [
                a[:b],
                F.interpolate(m[:b], scale_factor=2),
                F.interpolate(d[:b], scale_factor=4),
            ],
            1,
        )
        prediction = self.decode(fused).float()
        valid = F.avg_pool2d(target[:, 10:11], 4)
        truth = F.avg_pool2d(target[:, :6], 4) / valid.clamp_min(1e-6)
        scale = (truth.square().mean((2, 3), keepdim=True) + 0.01).sqrt()
        weight = F.interpolate(mask.float(), scale_factor=2) * valid
        err = F.smooth_l1_loss(prediction, truth / scale, reduction="none")
        recon = (err * weight).sum() / (6 * weight.sum().clamp_min(1))
        codes = F.normalize(self.projector(d.mean((2, 3))).float(), dim=1)
        u, v = codes.chunk(2)
        logits = (u @ v.T).float() / 0.15
        same = torch.arange(b, device=z.device)
        contrast = (F.cross_entropy(logits, same) + F.cross_entropy(logits.T, same)) / 2
        acc = (logits.argmax(1) == same).float().mean()
        return recon + 0.15 * contrast, torch.stack((recon, contrast, acc)).detach()


class Detector(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = Encoder()
        self.head = nn.Sequential(
            nn.Linear(640, 192),
            nn.LayerNorm(192),
            nn.SiLU(),
            nn.Dropout(0.3),
            nn.Linear(192, 1),
        )

    def forward(self, x):
        parts = []
        for layer in self.encoder(x):
            q = layer.size(-1) // 4
            parts += [
                layer.mean((2, 3)),
                layer[:, :, q : 3 * q, q : 3 * q].mean((2, 3)),
            ]
        return self.head(torch.cat(parts, 1)).flatten().float()
