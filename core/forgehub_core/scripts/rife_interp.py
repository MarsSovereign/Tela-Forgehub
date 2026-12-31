"""Whole-clip frame interpolation. Our own code; the model is in rife.py.

Every output frame sits at time n/fps; when that falls on a source frame it is copied bit for bit, otherwise RIFE draws it between
its two neighbours. Colour tags and sound stay as they are.

usage: python rife_interp.py --ffmpeg ffmpeg --fps 60 | --times 2 [--crf 16] src dst
"""
import argparse
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rife import Clip, Rife, Writer, stop  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--times", type=int, default=0)
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("src")
    ap.add_argument("dst")
    a = ap.parse_args()
    c = Clip(a.ffmpeg, a.src)
    fps = c.fps * a.times if a.times else Fraction(a.fps)
    if fps <= c.fps:
        stop(f"目标帧率 {float(fps):g} 不高于原视频 {float(c.fps):g} fps")
    model, out = Rife(c.w, c.h, c.matrix), Writer(c, a.dst, fps, a.crf)
    todo = max(1, int((c.total - 1) * fps / c.fps) + 1)
    source = c.frames()
    here, i, n, drawn = next(source, None), 0, 0, 0
    if here is None:
        stop("视频里没有画面")
    planes = model.planes(here)
    for there in source:
        after = model.planes(there)
        while (x := n * c.fps / fps) < i + 1:
            if x == i:
                out.write(here.tobytes())
            else:
                out.write(model.between(planes, after, float(x - i)))
                drawn += 1
            n += 1
            if n % 20 == 0:
                print(f"interpolating {min(n, todo)}/{todo}", flush=True)
        here, planes, i = there, after, i + 1
    if n * c.fps / fps == i:
        out.write(here.tobytes())
        n += 1
    out.close()
    print(f"{i + 1} 帧 {float(c.fps):g} fps → {n} 帧 {float(fps):g} fps（RIFE 画了 {drawn} 帧，色彩 {c.matrix}）")


if __name__ == "__main__":
    main()
