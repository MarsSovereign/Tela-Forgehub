"""A long clip through RelayVSR in parts, put together again as one clip with the sound of the source. Our own code.

Parts are cut by frame number and kept lossless. Two parts never come out quite alike in detail and brightness: with an overlap every part
starts a little early, and over those frames the one before fades into it.

usage: python upscale_parts.py --ffmpeg ffmpeg --seconds 30 [--overlap 0] [--crf 16] [--pix-fmt yuv420p] src dst -- tela render -i {in} ... -o {out}
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rife import Clip, stop  # noqa: E402


def plan(total: int, size: int, overlap: int) -> list[tuple[int, int, int]]:
    """(first frame to cut, end, frames shared with the part before). A last bit under a twentieth of a part goes with the one before."""
    starts = list(range(0, total, size))
    if len(starts) > 1 and total - starts[-1] < size * .05:
        starts.pop()
    return [(max(0, a - overlap), b, min(a, overlap)) for a, b in zip(starts, [*starts[1:], total])]


def run(cmd: list[str], what: str) -> None:
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        stop(f"{what}: {r.stderr.strip()[-300:]}")


def frames(ffmpeg: str, f: str) -> int:
    return Clip(ffmpeg, f).total


def length(clip: Clip) -> int:
    """Frames of the clip at an even rate. A gap in its times (a recording that stumbled, clips joined without care) is filled by tela and
    has to be counted, or the picture would run ahead of the sound."""
    here, ext = os.path.dirname(clip.ffmpeg), os.path.splitext(clip.ffmpeg)[1]
    beside = os.path.join(here, "ffprobe" + ext)
    out = subprocess.run([beside if here and os.path.isfile(beside) else "ffprobe", "-v", "error", "-select_streams", "V:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0", clip.src],
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    at = [float(x) for line in out.splitlines() if (x := line.strip(", ")) and x != "N/A"]
    return round((max(at) - min(at)) * float(clip.fps)) + 1 if at else clip.total


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    at = sys.argv.index("--")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--overlap", type=int, default=0)
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--pix-fmt", default="yuv420p")
    ap.add_argument("src")
    ap.add_argument("dst")
    a, tela = ap.parse_args(sys.argv[1:at]), sys.argv[at + 1:]
    ff = [a.ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    clip = Clip(a.ffmpeg, a.src)
    size, overlap = max(1, round(max(5.0, min(300.0, a.seconds)) * clip.fps)), max(0, min(24, a.overlap))
    total = length(clip)
    parts = plan(total, size, overlap)
    go = lambda src, dst: subprocess.run([{"{in}": src, "{out}": dst}.get(x, x) for x in tela], stdin=subprocess.DEVNULL).returncode      # noqa: E731
    if len(parts) < 2:
        print(f"一共 {total} 帧，不到两段，整段超分", flush=True)
        sys.exit(go(a.src, a.dst))
    tmp = tempfile.mkdtemp(prefix="_parts_", dir=os.path.dirname(os.path.abspath(a.dst)))
    try:
        made, count, tail = [], 0, os.path.join(tmp, "tail.mp4")
        enc = lambda crf: [*clip.tags, "-c:v", "libx264", "-crf", str(crf), "-preset", "veryfast", "-pix_fmt", a.pix_fmt]      # noqa: E731
        at_rate = f"setpts=N/({clip.fps})/TB"
        for i, (start, end, drop) in enumerate(parts, 1):
            print(f"part {i}/{len(parts)}", flush=True)
            cut, big = os.path.join(tmp, f"in_{i:03d}.mp4"), os.path.join(tmp, f"out_{i:03d}.mp4")
            run([*ff, "-i", a.src, "-map", "0:V:0", "-an", "-vf", f"fps={clip.fps},trim=start_frame={start}{f':end_frame={end}' if i < len(parts) else ''},setpts=PTS-STARTPTS", *clip.tags,
                 "-c:v", "libx264", "-qp", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p", cut], f"第 {i} 段切不出来")
            want = frames(a.ffmpeg, cut)
            if (code := go(cut, big)) or not os.path.isfile(big):
                sys.exit(code or 1)
            os.unlink(cut)
            if (got := frames(a.ffmpeg, big)) != want:
                stop(f"第 {i} 段超分后帧数不对：{got}，应为 {want}")
            count += got - drop
            if overlap:                                  # every part goes through the same encoder, or they could not be joined as they are
                kept, held = os.path.join(tmp, f"kept_{i:03d}.mp4"), parts[i][2] if i < len(parts) else 0
                body = f"[0:v]trim=start_frame={drop}:end_frame={got - held},{at_rate}[body]"
                if drop:
                    mix = (f"[0:v]trim=end_frame={drop},{at_rate}[new];[1:v]{at_rate}[old];[old][new]blend=all_expr='A+(B-A)*(N+1)/{drop + 1}'[mix];"
                           f"{body};[mix][body]concat=n=2:v=1,{at_rate}[v]")
                else:
                    mix = body.replace("[body]", "[v]")
                run([*ff, "-i", big, *(["-i", tail] if drop else []), "-filter_complex", mix, "-map", "[v]", "-r", str(clip.fps), *enc(max(0, a.crf - 2)), kept], f"第 {i} 段接不上")
                if held:
                    run([*ff, "-i", big, "-an", "-vf", f"trim=start_frame={got - held},{at_rate}", "-r", str(clip.fps), *enc(0), tail], f"第 {i} 段的结尾取不出来")
                os.unlink(big)
                big = kept
            made.append(big)
        names = os.path.join(tmp, "parts.txt")
        with open(names, "w", encoding="utf-8") as f:
            f.writelines(f"file '{os.path.basename(x)}'\n" for x in made)
        print("joining", flush=True)
        sound = ["-i", a.src, "-map", "0:v:0", "-map", "1:a?"]
        for codec in (["copy"], ["aac", "-b:a", "192k"]):         # a sound mp4 cannot hold is encoded
            r = subprocess.run([*ff, "-f", "concat", "-safe", "0", "-i", names, *sound, "-c:v", "copy", "-c:a", *codec, a.dst], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if not r.returncode:
                break
        else:
            stop(f"拼接失败：{r.stderr.strip()[-300:]}")
        if (got := frames(a.ffmpeg, a.dst)) != count:
            stop(f"拼好后帧数不对：{got}，应为 {count}")
        print(f"{len(parts)} 段拼成 {got} 帧")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
