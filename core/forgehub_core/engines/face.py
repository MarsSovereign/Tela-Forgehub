"""Repairs a small face in a wide shot: follows it through the clip, hands an enlarged square around it to the model, and puts
the redrawn face back where it was. The planes are never turned into RGB on the way, so the colours around it stay as they are."""
from __future__ import annotations

import os
import secrets
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from .continuity import FPS, TELA_TAGS, Hold, _at24, _h264, clip_frames, grid_total, raw_tags

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
T = 24                     # the followed square, in its own small pixels
REACH = 12                 # how far it may move from one frame to the next, in the same
AROUND = 2.4               # the square the model sees, in faces
SOFT = Image.Resampling.BILINEAR


@dataclass
class Path_:
    """Per frame: middle and size of the face in pixels, and how sure it is (0..1)."""
    x: np.ndarray
    y: np.ndarray
    size: np.ndarray
    sure: np.ndarray


def _norm(x: np.ndarray) -> np.ndarray:
    x = x - x.mean((-2, -1), keepdims=True)
    return x / (np.sqrt((x ** 2).sum((-2, -1), keepdims=True)) + 1e-3)


def _patch(im: Image.Image, cx: float, cy: float, half: float, n: int) -> np.ndarray:
    return np.asarray(im.transform((n, n), Image.Transform.AFFINE, (2 * half / n, 0, cx - half, 0, 2 * half / n, cy - half), SOFT), np.float32)


def follow(frames: np.ndarray, start: int, box: tuple[float, float, float, float]) -> Path_:
    """frames: (n, h, w) grey. box: x, y, w, h in pixels on frame `start`."""
    n = len(frames)
    cx, cy, size = box[0] + box[2] / 2, box[1] + box[3] / 2, max(box[2], box[3])
    out = Path_(np.full(n, cx), np.full(n, cy), np.full(n, float(size)), np.ones(n))
    pics = [Image.fromarray(f) for f in frames]
    first = _norm(_patch(pics[start], cx, cy, size / 2, T))
    for order in (range(start + 1, n), range(start - 1, -1, -1)):
        x, y, s, last, vx, vy = cx, cy, float(size), first, 0.0, 0.0
        for i in order:
            best = (-2.0, 0.0, 0.0, 1.0)
            for k in (0.95, 1.0, 1.05):
                m = T + 2 * REACH
                area = _patch(pics[i], x + vx, y + vy, s * k / 2 * m / T, m)
                win = _norm(np.lib.stride_tricks.sliding_window_view(area, (T, T)))
                score = 0.5 * np.einsum("abij,ij->ab", win, first) + 0.5 * np.einsum("abij,ij->ab", win, last) - (0.01 if k != 1 else 0)
                dy, dx = np.unravel_index(int(score.argmax()), score.shape)
                if score[dy, dx] > best[0]:
                    best = (float(score[dy, dx]), (dx - REACH) * s * k / T, (dy - REACH) * s * k / T, k)
            sure, dx, dy, k = best
            if sure > 0.45:
                nx, ny = x + vx + dx, y + vy + dy
                vx, vy, x, y, s = 0.6 * (nx - x), 0.6 * (ny - y), nx, ny, min(4 * size, max(size / 4, s * k))
                last = _norm(_patch(pics[i], x, y, s / 2, T))
            else:
                vx = vy = 0.0
            out.x[i], out.y[i], out.size[i], out.sure[i] = x, y, s, max(0.0, sure)
    return out


def _smooth(v: np.ndarray, sigma: float) -> np.ndarray:
    r = int(3 * sigma)
    k = np.exp(-np.arange(-r, r + 1) ** 2 / (2 * sigma ** 2))
    return np.convolve(np.pad(v, r, mode="edge"), k / k.sum(), mode="valid")


def windows(p: Path_, w: int, h: int) -> np.ndarray:
    """(n, 3) left, top, side of the square around the face: steady, inside the picture, one size for the whole clip where that fits."""
    side = np.clip(_smooth(p.size, 8) * AROUND, 32, min(w, h))
    x, y = _smooth(p.x, 2.5), _smooth(p.y, 2.5)
    return np.stack([np.clip(x - side / 2, 0, w - side), np.clip(y - side / 2, 0, h - side), side], 1)


def _ellipse(n: int, cx, cy, rx: float, ry: float, soft: float) -> np.ndarray:
    yy, xx = np.indices((n, n)) + 0.5
    d = np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)
    return np.clip((1 - d) / soft, 0, 1).astype(np.float32)


def _planes(raw: bytes, w: int, h: int) -> list[np.ndarray]:
    f = np.frombuffer(raw, np.uint8)
    a, b = w * h, (w // 2) * (h // 2)
    return [f[:a].reshape(h, w), f[a:a + b].reshape(h // 2, w // 2), f[a + b:a + 2 * b].reshape(h // 2, w // 2)]


def _reader(ffmpeg: str, src: str, info: dict) -> subprocess.Popen:
    return subprocess.Popen([ffmpeg, "-v", "error", "-i", src, "-an", "-vf", f"{_at24(info)}format=yuv420p", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, creationflags=NO_WINDOW)


def _writer(ffmpeg: str, w: int, h: int, extra: list[str], out: str, info: dict) -> subprocess.Popen:
    return subprocess.Popen([ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", str(FPS), *raw_tags(info), "-i", "-", *extra, out],
                            stdin=subprocess.PIPE, creationflags=NO_WINDOW)


def _close(enc: subprocess.Popen, dec: list[subprocess.Popen], what: str) -> None:
    enc.stdin.close()
    for d in dec:
        d.stdout.close()
        d.kill()
        d.wait()
    if enc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed: {what}")


def hold_face(ffmpeg: str, tmp: Path, out: str, *, src: str, info: dict, box: list[float], at: int, strength: float, side: int, crf: int = 12) -> Hold:
    """box: x, y, w, h (0..1) of the face on frame `at`. side: size of the square the model works on."""
    w, h, n = int(info["width"]), int(info["height"]), clip_frames(info)
    total, tag = grid_total(n), secrets.token_hex(4)
    canvas, mask, done = str(tmp / f"face_{tag}.mp4"), str(tmp / f"face_{tag}_mask.mp4"), str(Path(out).with_name(f"{Path(out).stem}_face_{tag}.mp4"))
    known: dict[str, np.ndarray] = {}

    def prepare() -> None:
        gw = min(640, w)
        gh = round(h * gw / w / 2) * 2
        raw = subprocess.run([ffmpeg, "-v", "error", "-i", src, "-an", "-vf", f"{_at24(info)}scale={gw}:{gh}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True, creationflags=NO_WINDOW).stdout
        grey = np.frombuffer(raw[:len(raw) // (gw * gh) * gw * gh], np.uint8).reshape(-1, gh, gw)
        if not len(grey):
            raise RuntimeError("cannot read the clip")
        p = follow(grey, min(at, len(grey) - 1), (box[0] * gw, box[1] * gh, box[2] * gw, box[3] * gh))
        z = w / gw
        p = Path_(p.x * z, p.y * z, p.size * z, p.sure)
        win = known["win"] = windows(p, w, h)
        # where the face sits in each square, and frames on which it was lost
        known["mid"] = np.stack([(_smooth(p.x, 2.5) - win[:, 0]) / win[:, 2], (_smooth(p.y, 2.5) - win[:, 1]) / win[:, 2]], 1)
        known["rel"] = _smooth(p.size, 8) / win[:, 2]
        known["on"] = _smooth((p.sure > 0.45).astype(np.float64), 2)
        dec, enc = _reader(ffmpeg, src, info), _writer(ffmpeg, side, side, _h264(8, info), canvas, info)
        menc = _writer(ffmpeg, side, side, ["-c:v", "libx264", "-crf", "4", "-pix_fmt", "yuv420p"], mask, {})
        grey_level = round(255 * strength)
        half = np.full(side * side // 2, 128, np.uint8).tobytes()
        frame = m = b""
        try:
            for i in range(total):
                raw = dec.stdout.read(w * h * 3 // 2) if i < len(win) else b""
                if len(raw) == w * h * 3 // 2:
                    x, y, s = win[i]
                    frame = b"".join(np.asarray(Image.fromarray(pl).resize((side // c, side // c), Image.Resampling.LANCZOS, box=(x / c, y / c, min(w, x + s) / c, min(h, y + s) / c))).tobytes()
                                     for pl, c in zip(_planes(raw, w, h), (1, 2, 2)))
                    r = side * known["rel"][i]
                    e = _ellipse(side, known["mid"][i, 0] * side, known["mid"][i, 1] * side, 0.95 * r, 1.05 * r, 0.05)
                    m = (16 + e * grey_level * 219 / 255).round().astype(np.uint8).tobytes() + half
                enc.stdin.write(frame)
                menc.stdin.write(m)
        finally:
            _close(menc, [], "mask")
            _close(enc, [dec], "face")

    def put_back() -> None:
        win, mid, rel, on = known["win"], known["mid"], known["rel"], known["on"]
        fi = {"fps": 24, **TELA_TAGS}
        a, b = _reader(ffmpeg, src, info), _reader(ffmpeg, out, fi)
        enc = _writer(ffmpeg, w, h, ["-i", src, "-map", "0:v", "-map", "1:a?", "-c:a", "copy", *_h264(crf, info), "-movflags", "+faststart"], done, info)
        off = None
        try:
            for i in range(len(win)):
                ra, rb = a.stdout.read(w * h * 3 // 2), b.stdout.read(side * side * 3 // 2)
                if len(ra) < w * h * 3 // 2:
                    break
                if len(rb) < side * side * 3 // 2 or on[i] < 0.02:
                    enc.stdin.write(ra)
                    continue
                x, y, s = win[i]
                res, jobs, diff = [p.copy() for p in _planes(ra, w, h)], [], []
                e = _ellipse(side, mid[i, 0] * side, mid[i, 1] * side, 0.9 * side * rel[i], side * rel[i], 0.35)
                for pl, new, c in zip(res, _planes(rb, side, side), (1, 2, 2)):
                    x0, y0 = int(np.ceil(x / c)), int(np.ceil(y / c))
                    x1, y1 = min(pl.shape[1], int((x + s) / c)), min(pl.shape[0], int((y + s) / c))
                    src_box = tuple(np.clip([(v - o / c) * side / s for v, o in ((x0, x), (y0, y), (x1, x), (y1, y))], 0, side // c))
                    size = (x1 - x0, y1 - y0)
                    fresh = np.asarray(Image.fromarray(new.astype(np.float32)).resize(size, Image.Resampling.BICUBIC, box=src_box, reducing_gap=None))
                    k = np.asarray(Image.fromarray(e).resize(size, SOFT, box=tuple(v * c for v in src_box)))
                    old = pl[y0:y1, x0:x1].astype(np.float32)
                    ring = (k > 0.02) & (k < 0.7)
                    diff.append(float(np.median(old[ring] - fresh[ring])) if ring.any() else 0.0)
                    jobs.append((pl, (y0, y1, x0, x1), fresh, k, old))
                off = np.array(diff) if off is None else 0.8 * off + 0.2 * np.array(diff)
                for (pl, (y0, y1, x0, x1), fresh, k, old), d in zip(jobs, off):
                    k = k * min(1.0, on[i])
                    pl[y0:y1, x0:x1] = np.clip(old + (fresh + np.clip(d, -12, 12) - old) * k + 0.5, 0, 255).astype(np.uint8)
                enc.stdin.write(b"".join(p.tobytes() for p in res))
        finally:
            _close(enc, [a, b], "putting the face back")
        os.replace(done, out)

    return Hold(canvas=canvas, mask=mask, audio="none", total=total, pre=[prepare], post=[put_back], temp=[canvas, mask, done], drop=("first_frame", "last_frame"))
