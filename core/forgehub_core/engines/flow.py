"""Small-scale motion matching between two frames, and what it is used for: comparing the colours of the same things in
two pictures although they moved, and carrying a colour correction along with them. Plain numpy on pictures about 160 px wide."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

WIDTH = 160


def shrink(y: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """The three planes of a frame as one small (h, w, 3) float picture."""
    h, w = y.shape
    size = (WIDTH, max(8, round(h * WIDTH / w)))
    return np.dstack([np.asarray(Image.fromarray(p.astype(np.float32)).resize(size, Image.Resampling.BOX)) for p in (y, u, v)])


def grow(field: np.ndarray, w: int, h: int) -> np.ndarray:
    return np.asarray(Image.fromarray(field.astype(np.float32)).resize((w, h), Image.Resampling.BICUBIC))


def box(x: np.ndarray, r: int) -> np.ndarray:
    """Mean over (2r+1) x (2r+1), the edge repeated."""
    n = 2 * r + 1
    for axis in (0, 1):
        pad = [(0, 0)] * x.ndim
        pad[axis] = (r + 1, r)
        c = np.cumsum(np.pad(x, pad, mode="edge"), axis=axis, dtype=np.float64)
        x = (np.take(c, range(n, c.shape[axis]), axis) - np.take(c, range(0, c.shape[axis] - n), axis)) / n
    return x.astype(np.float32)


def motion(a: np.ndarray, b: np.ndarray, reach: int = 5, r: int = 4) -> np.ndarray:
    """(h, w, 2) whole steps (dy, dx): a[y, x] looks like b[y + dy, x + dx]. Brightness differences as a whole do not count."""
    a, b = a - box(a, 12), b - box(b, 12)
    h, w = a.shape
    wide = np.pad(b, reach, mode="edge")
    best = np.full((h, w), np.inf, np.float32)
    out = np.zeros((h, w, 2), np.int16)
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            cost = box(np.abs(a - wide[reach + dy:reach + dy + h, reach + dx:reach + dx + w]), r) + 0.04 * (abs(dy) + abs(dx))
            better = cost < best
            best[better] = cost[better]
            out[better] = dy, dx
    return out


def warp(x: np.ndarray, m: np.ndarray) -> np.ndarray:
    """x seen from the frame `m` starts at."""
    h, w = m.shape[:2]
    yy, xx = np.indices((h, w))
    return x[np.clip(yy + m[..., 0], 0, h - 1), np.clip(xx + m[..., 1], 0, w - 1)]


def change(a: np.ndarray, b: np.ndarray, m: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """What the same things changed by from a to b: (difference, how far to trust it 0..1), both as seen in a."""
    d = warp(b, motion(a[..., 0], b[..., 0]) if m is None else m) - a
    w = ((a[..., 0] > 18) & (a[..., 0] < 234)).astype(np.float32)
    for _ in range(4):
        if w.sum() < 1:
            break
        mid = (d * w[..., None]).sum((0, 1)) / w.sum()
        off = ((d - mid) ** 2).sum(-1)
        spread = max(1.5, float(np.sqrt((off * w).sum() / w.sum())))
        w = np.exp(-off / (2 * spread ** 2)) * ((a[..., 0] > 18) & (a[..., 0] < 234))
    return d, w


def stable_change(a: np.ndarray, b: np.ndarray) -> np.ndarray | None:
    """The colour change from a to b, judged by what stayed the same. None when too little did."""
    d, w = change(a, b)
    if w.sum() < 0.12 * w.size:
        return None
    return (d * w[..., None]).sum((0, 1)) / w.sum()


def local_field(before: list[np.ndarray], after: list[np.ndarray], span: int) -> dict[int, np.ndarray]:
    """What is still off at a seam, place by place, shared out over `span` frames on either side and moving with the picture.
    before / after: the small frames up to the seam and from it on. Keys: -1, -2 ... before the seam, 0, 1 ... after it."""
    a, b = before[-1], after[0]
    m = motion(a[..., 0], b[..., 0])
    d, w = change(a, b, m)
    if len(before) > 1 and len(after) > 1:              # the picture's own change goes on through the seam
        d = d - 0.5 * ((a - warp(before[-2], motion(a[..., 0], before[-2][..., 0]))) + warp(after[1] - b, m))
    w = w * np.exp(-(d ** 2).sum(-1) / 200)
    soft = lambda x: box(box(x, 8), 8)                  # noqa: E731
    field = np.clip(soft(d * w[..., None]) / (soft(w)[..., None] + 0.05), (-6, -4, -4), (6, 4, 4)).astype(np.float32)
    out: dict[int, np.ndarray] = {}
    back = motion(b[..., 0], a[..., 0])
    for frames, sign, f in ((before[::-1], 1, field), (after, -1, warp(field, back))):
        for j in range(min(span, len(frames))):
            if j:
                f = box(warp(f, motion(frames[j][..., 0], frames[j - 1][..., 0])), 1)
            out[-1 - j if sign > 0 else j] = sign * f * (0.25 + 0.25 * np.cos(np.pi * j / span))
    return out


def half(p: np.ndarray) -> np.ndarray:
    h, w = p.shape[0] // 2, p.shape[1] // 2
    return p[:h * 2, :w * 2].reshape(h, 2, w, 2, 3).mean((1, 3)).astype(np.float32)


def drift(pics: dict[int, np.ndarray], n: int) -> np.ndarray:
    """(n, 4): how far the colours (Y, U, V) and the log contrast of the same things have moved since the first frame, added
    up over the short steps between `pics` (frame: half-size small picture). New things in the picture do not count."""
    at = sorted(pics)

    def one(a: np.ndarray, b: np.ndarray) -> np.ndarray | None:
        d, w = change(a, b, motion(a[..., 0], b[..., 0], 4, 3))
        if w.sum() < 0.12 * w.size:
            return None
        w = w / w.sum()
        spread = [float(np.sqrt((w * (y - (w * y).sum()) ** 2).sum())) for y in (a[..., 0], a[..., 0] + d[..., 0])]
        return np.array([*(d * w[..., None]).sum((0, 1)), np.log((spread[1] + 1) / (spread[0] + 1))])

    def both(i: int) -> np.ndarray:
        a, b = pics[at[i]], pics[at[i + 1]]
        x, y = one(a, b), one(b, a)
        return np.zeros(4) if x is None or y is None else (x - y) / 2
    with ThreadPoolExecutor(4) as pool:
        total = np.cumsum([np.zeros(4), *pool.map(both, range(len(at) - 1))], axis=0)
    return np.stack([np.interp(np.arange(n), at, total[:, c]) for c in range(4)], axis=1)
