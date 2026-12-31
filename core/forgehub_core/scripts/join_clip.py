"""Puts a clip and what was made to go on from it into one video, in the size of the new part. The colour of the new part is brought to the
clip's, as on the timeline.

usage: python join_clip.py --ffmpeg ffmpeg --info '{…}' [--before] [--crf 12] clip new dst
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from forgehub_core.engines import seams  # noqa: E402
from forgehub_core.engines.continuity import _h264, TELA_TAGS, splice_command  # noqa: E402
from forgehub_core.scripts.rife import Clip, stop  # noqa: E402


def main():
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--info", type=json.loads, required=True, help="what the core knows of the clip")
    ap.add_argument("--before", action="store_true", help="the new part comes before the clip")
    ap.add_argument("--crf", type=int, default=12)
    ap.add_argument("clip"), ap.add_argument("new"), ap.add_argument("dst")
    a = ap.parse_args()
    new = Clip(a.ffmpeg, a.new)
    size, part = (new.w, new.h), {"width": new.w, "height": new.h, "has_audio": bool(new.audio), **TELA_TAGS}
    whole = {**part, "has_audio": True}
    n = a.info["nb_frames"]
    names = [f"{a.dst}.{k}.mp4" for k in ("join", "back", "level", "front")]
    joined, back, levelled, front = names

    def run(cmd):
        if subprocess.run(cmd).returncode:
            stop("拼接失败")

    def turn(src, dst, last):
        """The first `last` frames, played backwards."""
        run([a.ffmpeg, "-v", "error", "-y", "-i", src, "-vf", f"trim=end_frame={last},reverse,setpts=N/24/TB", "-an", *_h264(4, TELA_TAGS), dst])
    try:
        if not a.before:
            run(splice_command(a.ffmpeg, [(a.clip, 0, n, a.info), (a.new, 0, new.total, part)], size, joined, crf=8, crop=True))
            if not seams.level(a.ffmpeg, joined, a.dst, [n, new.total], [False, True], whole, crf=a.crf):
                os.replace(joined, a.dst)
            return
        run(splice_command(a.ffmpeg, [(a.new, 0, new.total, part), (a.clip, 0, n, a.info)], size, joined, crf=8, crop=True))
        # colours are brought to those of the first piece, and here the clip comes last: levelled backwards, with as much of the clip as the seam touches
        near = min(n, 72)
        turn(joined, back, new.total + near)
        if not seams.level(a.ffmpeg, back, levelled, [near, new.total], [False, True], {**part, "has_audio": False}, crf=4):
            os.replace(joined, a.dst)
            return
        turn(levelled, front, new.total + near)
        rest = f";[1:v]trim=start_frame={new.total + near},setpts=PTS-STARTPTS[r];[0:v][r]concat=n=2:v=1,setpts=N/24/TB[v]" if n > near else ";[0:v]null[v]"
        run([a.ffmpeg, "-v", "error", "-y", "-i", front, "-i", joined, "-filter_complex", rest[1:], "-map", "[v]", "-map", "1:a", *_h264(a.crf, TELA_TAGS), "-c:a", "copy",
             "-movflags", "+faststart", a.dst])
    finally:
        for f in names:
            if os.path.exists(f):
                os.remove(f)


if __name__ == "__main__":
    main()
