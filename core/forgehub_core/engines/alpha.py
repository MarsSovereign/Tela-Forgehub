"""A finished film as WebM with a see-through background: keyed from a flat backdrop, or from black for things that glow."""
from __future__ import annotations

import os
import subprocess
from typing import Callable

import numpy as np

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def backdrop(frame: np.ndarray) -> tuple[np.ndarray, float]:
    """The colour around the edge of a picture, and how much it varies."""
    k = max(2, min(frame.shape[:2]) // 40)
    edge = np.concatenate([x.reshape(-1, 3) for x in (frame[:k], frame[:, :k], frame[:, -k:])]).astype(np.float32)     # not the bottom: people stand there
    key = np.median(edge, axis=0)
    d = np.sqrt(((edge - key) ** 2).sum(1))
    return key, float(np.median(d))


def cut_out(frame: np.ndarray, key: np.ndarray | None, noise: float = 0.0, reach: float = 60.0) -> np.ndarray:
    """RGB -> RGBA with the colours of half-transparent pixels freed from the background."""
    f = frame.astype(np.float32)
    if key is None:                                        # light on black: as solid as it is bright
        a = f.max(-1, keepdims=True) / 255
        rgb = f / np.maximum(a, 1 / 255)
    else:
        lo = 10 + 3 * noise
        a = np.clip((np.sqrt(((f - key) ** 2).sum(-1, keepdims=True)) - lo) / reach, 0, 1)
        rgb = (f - (1 - a) * key) / np.maximum(a, 1 / 255)
    return np.dstack([np.clip(np.where(a > 0, rgb, 0), 0, 255), a * 255]).round().astype(np.uint8)


def to_webm(ffmpeg: str, src: str, out: str, info: dict, *, black: bool, crf: int = 24, tick: Callable[[float], None] = lambda f: None,
            stop: Callable[[], bool] = lambda: False) -> None:
    w, h, fps = int(info["width"]), int(info["height"]), info.get("fps") or 24
    size, total = w * h * 3, max(1, round(float(info.get("duration") or 0) * float(fps)))
    dec = subprocess.Popen([ffmpeg, "-v", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, creationflags=NO_WINDOW)
    enc = subprocess.Popen([ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-i", src, "-map", "0:v", "-map", "1:a?",
                            "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuva420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                            "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-crf", str(crf), "-b:v", "0", "-row-mt", "1", "-cpu-used", "4", "-auto-alt-ref", "0",
                            "-c:a", "libopus", "-b:a", "160k", out], stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    key, noise, n = None, 0.0, 0
    try:
        while len(raw := dec.stdout.read(size)) == size:
            if stop():
                raise RuntimeError("canceled")
            f = np.frombuffer(raw, np.uint8).reshape(h, w, 3)
            if not black and n == 0:
                key, noise = backdrop(f)
            enc.stdin.write(cut_out(f, key, noise).tobytes())
            n += 1
            if n % 12 == 0:
                tick(min(1.0, n / total))
    except OSError:
        pass                                               # ffmpeg gave up; its message says why
    finally:
        dec.stdout.close()
        dec.kill()
        dec.wait()
        _, err = enc.communicate()
    if enc.returncode or not n:
        raise RuntimeError("WebM: " + (err or b"").decode("utf-8", "replace").strip()[-300:])
