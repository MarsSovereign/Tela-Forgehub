"""Seams between joined shots: colour levelling and RIFE smoothing. Ported from our Tela WebUI multi-segment code.

H3 clips drift brighter and more saturated one after another, so every chain of joined shots is levelled to its first
shot, and what is left at each seam is shared out over 24 frames on either side. Drift is only what both the statistics of
the whole picture and the colours of the same things followed through it say: dark reeds filling the picture are no drift. It works on the raw Y/U/V planes: a round trip through ffmpeg's RGB shifts every channel by about as much
as the seam itself. A fixed dither instead of rounding keeps a fading offset from dropping in visible steps.
A hard cut starts a new chain and is never touched.

What is left at a seam is judged by the things that stayed the same (engines/flow.py): someone walking into the picture is not
a change of colour. On request it is also evened out place by place, moving with the picture.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

import numpy as np

from . import flow
from .continuity import FPS, color_flags, raw_tags

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
BRIDGE_SCRIPT = str(Path(__file__).resolve().parents[1] / "scripts" / "seam_bridge.py")


def _gauss(x: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0 or len(x) < 2:
        return x.copy()
    r = int(3 * sigma)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.pad(x, ((r, r), (0, 0)), mode="edge")
    return np.stack([np.convolve(pad[:, c], k, mode="valid") for c in range(x.shape[1])], axis=1)


def corrections(st: np.ndarray, lengths: list[int], joined: list[bool], *, ramp: int = 24, window: float = 2.0,
                near: dict[int, list[np.ndarray]] | None = None, moved: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """From per-frame (Y, U, V mean, Y spread) to what each frame's Y is multiplied by and Y/U/V get added.
    near: the small pictures of the frames k-2 .. k+1 around each seam k. moved: flow.drift of every frame."""
    n = len(st)
    bounds = [b for b in np.cumsum([0, *lengths]).tolist() if b < n] + [n]
    chains, cur = [], [0]
    for i in range(1, len(bounds) - 1):
        if joined[i]:
            cur.append(bounds[i])
        else:
            chains.append([*cur, bounds[i]])
            cur = [bounds[i]]
    chains.append([*cur, n])
    scale, offset = np.ones(n), np.zeros((n, 3))
    for ch in chains:
        if len(ch) < 3:                       # one shot: no seam
            continue
        a, b = ch[0], ch[-1]
        mu, sd = st[a:b, :3], st[a:b, 3:4]
        ref_mu, ref_sd = st[a:ch[1], :3].mean(0), st[a:ch[1], 3].mean()
        mu_s, sd_s = _gauss(mu, window * FPS), _gauss(sd, window * FPS)[:, 0]
        sc = np.ones_like(mu)
        sc[:, 0] = np.clip(ref_sd / sd_s, 0.85, 1.18)
        off = ref_mu - mu_s * sc
        if moved is not None:
            d = _gauss(moved[a:b], FPS / 2)
            d = d - d[:ch[1] - a].mean(0)
            pull = _gauss(_agree(np.column_stack([ref_mu - mu_s, np.log(ref_sd / sd_s)]), -d), FPS / 4)
            sc[:, 0] = np.clip(np.exp(pull[:, 3]), 0.85, 1.18)
            off = pull[:, :3] - mu_s * (sc - 1)
        now = mu * sc + off
        for k in (x - a for x in ch[1:-1]):   # compare the two frames nearest to the seam: endings often brighten
            half = (now[k:k + 2].mean(0) - now[max(0, k - 2):k].mean(0)) / 2
            same = _seam_change((near or {}).get(k + a))
            if same is not None:                  # the same, by what did not move or change; plus what this correction itself adds
                level = mu[k - 1]
                half = (same * sc[k] + (sc[k] - sc[k - 1]) * level + off[k] - off[k - 1]) / 2
            for j in range(ramp):
                w = 1 - j / ramp
                if k - 1 - j >= 0:
                    off[k - 1 - j] += half * w
                if k + j < b - a:
                    off[k + j] -= half * w
        scale[a:b], offset[a:b] = sc[:, 0], off
    return scale, offset


def _agree(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.where(x * y > 0, np.sign(x) * np.minimum(np.abs(x), np.abs(y)), 0.0)


def _seam_change(near: list[np.ndarray] | None) -> np.ndarray | None:
    if not near or len(near) < 4:
        return None
    steps = [flow.stable_change(x, y) for x, y in zip(near, near[1:])]
    if any(x is None for x in steps):
        return None
    return steps[1] - (steps[0] + steps[2]) / 2           # without the picture's own change around the seam


def _frames(ffmpeg: str, src: str, size: int):
    dec = subprocess.Popen([ffmpeg, "-v", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"],
                           stdout=subprocess.PIPE, creationflags=NO_WINDOW)
    try:
        while True:
            buf = dec.stdout.read(size)
            if len(buf) < size:
                return
            yield np.frombuffer(buf, np.uint8)
    finally:
        dec.stdout.close()
        dec.wait()


def level(ffmpeg: str, src: str, out: str, lengths: list[int], joined: list[bool], info: dict, *,
          tick: Callable[[float], None] = lambda f: None, crf: int = 12, local: bool = False) -> bool:
    """False when there is nothing to do. `joined[i]`: shot i goes on from shot i-1. local: also place by place."""
    w, h = int(info.get("width") or 0), int(info.get("height") or 0)
    if not any(joined[1:]) or not w or w % 2 or h % 2:
        return False
    ys, q = w * h, w * h // 4
    size, total = ys + 2 * q, max(1, sum(lengths))
    begin = np.cumsum([0, *lengths]).tolist()
    span = {begin[i]: min(19, lengths[i - 1] // 2, lengths[i] // 2) if local else 2 for i in range(1, len(lengths)) if joined[i]}
    at = list(span)
    small: dict[int, np.ndarray] = {}

    def planes(f: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return f[:ys].reshape(h, w), f[ys:ys + q].reshape(h // 2, w // 2), f[ys + q:].reshape(h // 2, w // 2)
    stats, steps = [], {}
    chained = {i for i, on in enumerate(joined) if on or (i + 1 < len(joined) and joined[i + 1])}
    shot = np.repeat(np.arange(len(lengths)), lengths)
    for i, f in enumerate(_frames(ffmpeg, src, size)):
        y = f[:ys].reshape(h, w)[::4, ::4].astype(np.float64)
        stats.append((y.mean(), f[ys:ys + q].mean(), f[ys + q:].mean(), y.std() + 1e-3))
        if any(k - max(2, span[k]) <= i < k + max(2, span[k]) for k in at):
            small[i] = flow.shrink(*planes(f))
        if i < len(shot) and int(shot[i]) in chained and (i % 4 == 0 or i + 1 == len(shot)):
            steps[i] = flow.half(small[i] if i in small else flow.shrink(*planes(f)))
        if i % 24 == 0:
            tick(.4 * i / total)
    if len(stats) < 2:
        return False
    near = {k: [small[i] for i in range(k - 2, k + 2) if i in small] for k in at}
    scale, offset = corrections(np.array(stats), lengths, joined, near=near, moved=flow.drift(steps, len(stats)))
    fields: dict[int, np.ndarray] = {}
    for k in at if local else ():
        n = span[k]
        if n < 2 or k + n > len(stats):
            continue
        done = {i: small[i] * np.array([scale[i], 1, 1]) + offset[i] for i in range(k - n, k + n)}
        for j, f in flow.local_field([done[i] for i in range(k - n, k)], [done[i] for i in range(k, k + n)], n).items():
            fields[k + j] = f
    cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", str(FPS), *raw_tags(info), "-i", "-"]
    if info.get("has_audio"):
        cmd += ["-i", src, "-map", "0:v", "-map", "1:a", "-c:a", "copy"]
    cmd += ["-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p", *color_flags(info), out]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    dither = np.random.default_rng(0).random(size, dtype=np.float32)
    try:
        for i, raw in enumerate(_frames(ffmpeg, src, size)):
            if i >= len(stats):
                break
            f = raw.astype(np.float32)
            if scale[i] != 1.0 or offset[i].any() or i in fields:
                f[:ys] = f[:ys] * np.float32(scale[i]) + np.float32(offset[i, 0])
                f[ys:ys + q] += np.float32(offset[i, 1])
                f[ys + q:] += np.float32(offset[i, 2])
                if i in fields:
                    for c, plane in enumerate(planes(f)):
                        plane += flow.grow(fields[i][..., c], plane.shape[1], plane.shape[0])
                f = np.clip(f + dither, 0, 255)
            enc.stdin.write(f.astype(np.uint8).tobytes())
            if i % 24 == 0:
                tick(.4 + .6 * i / total)
    finally:
        enc.stdin.close()
        enc.wait()
    if enc.returncode:
        raise RuntimeError("levelling the seams failed")
    return True


def bridge_command(ffmpeg: str, src: str, out: str, seams: list[int], k: int = 2) -> list[str]:
    """RIFE redraws k frames on either side of each seam. Off by default: joined shots
    already move on without a break, and redrawn frames come out a little softer; it is for seams that really jump."""
    return [sys.executable, BRIDGE_SCRIPT, "--ffmpeg", ffmpeg, "--k", str(k), "--seams", ",".join(map(str, seams)), src, out]


def as_before(ffmpeg: str, before: str, now: str, out: str, a: int, b: int, info: dict, crf: int = 8,
              away: tuple[str, float] | None = None, size: str = "", pix_fmt: str = "yuv420p") -> bool:
    """Frames [a, b) of `now` get the light and colours they had in `before`. For a moment made again with the same acting: frame
    by frame both show nearly the same picture, so whatever moved or was changed on purpose stands out and is left out of the fit.
    away: (a video, its second frame `a` is at) that is white where the two differ on purpose; size: what it is cropped to, as the clip was."""
    w, h = int(info.get("width") or 0), int(info.get("height") or 0)
    if not w or w % 2 or h % 2 or b <= a:
        return False
    sw, sh = 48, max(8, round(48 * h / w))

    def hidden() -> np.ndarray | None:
        if not away:
            return None
        tw, th = (size or f"{w}x{h}").split("x")
        raw = subprocess.run([ffmpeg, "-v", "error", "-ss", f"{away[1]:.6f}", "-i", away[0], "-vf", f"fps={FPS},scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},scale={sw}:{sh}:flags=area,format=gray,tpad=stop_mode=clone:stop={b - a}",
                              "-frames:v", str(b - a), "-f", "rawvideo", "-"], capture_output=True, creationflags=NO_WINDOW).stdout
        m = np.frombuffer(raw, np.uint8)[:len(raw) // (sw * sh) * sw * sh].reshape(-1, sh, sw) > 24
        for _ in range(2):                                    # the new person is not quite where the old one was
            p = np.pad(m, ((0, 0), (1, 1), (1, 1)))
            m = p[:, 1:-1, 1:-1] | p[:, :-2, 1:-1] | p[:, 2:, 1:-1] | p[:, 1:-1, :-2] | p[:, 1:-1, 2:]
        return m.reshape(-1, sw * sh)

    def small(src: str) -> np.ndarray:
        raw = subprocess.run([ffmpeg, "-v", "error", "-i", src, "-vf", f"trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,scale={sw}:{sh}:flags=area,format=yuv444p", "-f", "rawvideo", "-"],
                             capture_output=True, creationflags=NO_WINDOW).stdout
        return np.frombuffer(raw, np.uint8)[:len(raw) // (3 * sw * sh) * 3 * sw * sh].reshape(-1, 3, sw * sh).astype(np.float64)
    x, y = small(now), small(before)
    n = min(len(x), len(y))
    gone = hidden()
    n = min(n, len(gone)) if gone is not None else n
    if n < 5:
        return False
    seen = np.ones((n, sw * sh), bool) if gone is None else ~gone[:n]
    fit = np.zeros((n, 6))                                   # per plane: times, plus
    rest, known = np.zeros((n, 3, sh, sw)), np.zeros((n, 3, sh, sw))
    for i in range(n):
        span = slice(max(0, i - 4), min(n, i + 5))
        there = seen[span].ravel()
        if there.mean() < .04:                               # the person fills the picture: as before and after that
            fit[i] = np.nan
            continue
        for c in range(3):
            p, q = x[span, c].ravel()[there], y[span, c].ravel()[there]
            keep, k = np.ones(len(p), bool), 1.0
            for _ in range(6):
                k = float(np.clip((np.cov(p[keep], q[keep])[0, 1] + 4) / (p[keep].var() + 4), .75, 1.3))          # flat planes stay as they are
                d = q - k * p
                mid = np.median(d[keep])
                off = np.abs(d - mid)
                keep = off <= max(2.0, 2.5 * np.median(off))
            fit[i, 2 * c:2 * c + 2] = k, d[keep].mean()
    ok = ~np.isnan(fit[:, 0])
    if not ok.any():
        return False
    fit = _gauss(np.stack([np.interp(np.arange(n), np.flatnonzero(ok), fit[ok, c]) for c in range(6)], axis=1), 2)
    for c in range(3):                                       # what one number for the whole picture cannot say, such as darker corners: very soft
        d = y[:n, c] - x[:n, c] * fit[:, 2 * c:2 * c + 1] - fit[:, 2 * c + 1:2 * c + 2]
        known[:, c] = ((np.abs(d) <= 12) & seen).reshape(n, sh, sw)
        rest[:, c] = d.reshape(n, sh, sw) * known[:, c]

    def soft(v: np.ndarray) -> np.ndarray:
        for axis, sigma in ((0, 3), (2, sh / 9), (3, sw / 9)):
            m = np.moveaxis(v, axis, 0)
            v = np.moveaxis(_gauss(m.reshape(len(m), -1), sigma).reshape(m.shape), 0, axis)
        return v
    rest = soft(rest) / (soft(known) + .1)
    ys, q = w * h, w * h // 4
    cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", str(FPS), *raw_tags(info), "-i", "-"]
    if info.get("has_audio"):
        cmd += ["-i", now, "-map", "0:v", "-map", "1:a", "-c:a", "copy"]
    enc = subprocess.Popen([*cmd, "-c:v", "libx264", "-crf", str(crf), "-pix_fmt", pix_fmt, *color_flags(info), out], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    dither = np.random.default_rng(0).random(ys + 2 * q, dtype=np.float32)
    try:
        for i, raw in enumerate(_frames(ffmpeg, now, ys + 2 * q)):
            if a <= i < a + n:
                f = raw.astype(np.float32)
                for part, (k, plus) in zip((slice(0, ys), slice(ys, ys + q), slice(ys + q, None)), fit[i - a].reshape(3, 2).astype(np.float32)):
                    f[part] = f[part] * k + plus
                for part, c, pw, ph in ((slice(0, ys), 0, w, h), (slice(ys, ys + q), 1, w // 2, h // 2), (slice(ys + q, None), 2, w // 2, h // 2)):
                    f[part] += flow.grow(rest[i - a, c], pw, ph).astype(np.float32).ravel()
                raw = np.clip(f + dither, 0, 255).astype(np.uint8)
            enc.stdin.write(raw.tobytes())
    finally:
        enc.stdin.close()
        enc.wait()
    if enc.returncode:
        raise RuntimeError("matching the colours failed")
    return True
