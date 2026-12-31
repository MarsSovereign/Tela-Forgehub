"""Seam bridge (from our Tela WebUI; the model is in rife.py).

For a seam at frame s, frames s-k .. s+k-1 are redrawn as RIFE in-betweens of the anchors s-k-1 and s+k, so the one-frame snap
at a seam becomes a short smooth move. Every other frame passes through bit for bit.

usage: python seam_bridge.py --ffmpeg ffmpeg --k 2 --seams 73,158 src dst
"""
import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rife import Clip, Rife, Writer, stop  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--k", type=int, default=2)
    ap.add_argument("--seams", required=True)
    ap.add_argument("src")
    ap.add_argument("dst")
    a = ap.parse_args()
    c, k = Clip(a.ffmpeg, a.src), a.k
    todo = [s for s in map(int, filter(str.strip, a.seams.split(","))) if s - k - 1 >= 0 and s + k < c.total]
    ends = {s + k: s - k - 1 for s in todo}
    model, out = Rife(c.w, c.h, c.matrix), Writer(c, a.dst, c.fps, 14)
    window, n = {}, 0
    for n, f in enumerate(c.frames(), 1):
        i = n - 1
        window[i] = f.tobytes()
        if (i0 := ends.get(i)) is not None:
            p0, p1 = (model.planes(np.frombuffer(window[j], np.uint8)) for j in (i0, i))
            for j in range(i0 + 1, i):
                window[j] = model.between(p0, p1, (j - i0) / (i - i0))
        if (old := i - 2 * k - 1) in window:
            out.write(window.pop(old))
    for j in sorted(window):
        out.write(window[j])
    out.close()
    if n != c.total:
        stop(f"接缝补帧只读到 {n}/{c.total} 帧")
    print(f"{len(todo)} seams, {2 * k} frames each")


if __name__ == "__main__":
    main()
