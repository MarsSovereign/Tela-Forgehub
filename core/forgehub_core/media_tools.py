"""ffmpeg jobs that need no model: before/after export and the like."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path


class MediaError(RuntimeError):
    pass


def run_ffmpeg(cmd: list[str], out: str | Path) -> None:
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    r = subprocess.run([str(c) for c in cmd], capture_output=True, timeout=3600, creationflags=flags)
    if r.returncode or not Path(out).is_file():
        tail = r.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
        raise MediaError(tail[0][:300] if tail else "ffmpeg failed")


def compare_command(ffmpeg: str, a: str, b: str, out: str, *, info_a: dict, info_b: dict, layout: str = "side") -> list[str]:
    """a (before) and b (after) next to or above each other, a scaled to b's size; b's sound first, else a's."""
    w, h = int(info_b.get("width") or 0) // 2 * 2, int(info_b.get("height") or 0) // 2 * 2
    if not w or not h:
        raise MediaError("cannot read the picture size")
    still = info_b.get("kind") == "image"
    fit = f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=bicubic,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    fps = "" if still else f",fps={float(info_b.get('fps') or 24):g}"
    sound = "" if still or not (info_a.get("has_audio") or info_b.get("has_audio")) else "1" if info_b.get("has_audio") else "0"
    graph = f"[0:v]{fit}{fps}[a];[1:v]{fit}{fps}[b];[a][b]{'vstack' if layout == 'stack' else 'hstack'}=inputs=2{'' if still else ':shortest=1'}[v]"
    if sound:                                            # silence after a short sound: the picture sets the length
        graph += f";[{sound}:a:0]apad[s]"
    cmd = [ffmpeg, "-y", "-v", "error", "-i", a, "-i", b, "-filter_complex", graph, "-map", "[v]"]
    if still:
        return [*cmd, "-frames:v", "1", out]
    if sound:
        cmd += ["-map", "[s]", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    return [*cmd, "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]


# Files of cameras, screen recorders and the web that tela and the window cannot take as they are, and what they become.
CONVERT = {**dict.fromkeys((".avi", ".wmv", ".flv", ".m4v", ".ts", ".mts", ".m2ts", ".mpg", ".mpeg", ".3gp", ".vob", ".ogv", ".gif"), ".mp4"),
           **dict.fromkeys((".bmp", ".tif", ".tiff", ".avif", ".heic", ".heif", ".jfif"), ".png"), **dict.fromkeys((".aac", ".wma", ".opus", ".aiff", ".aif", ".amr", ".caf"), ".wav")}


def usable(ffmpeg: str, src: Path, folder: Path) -> Path:
    """`src` as a format the program works with, written to `folder`."""
    from PIL import Image, ImageOps
    kind = CONVERT[src.suffix.lower()]
    if src.suffix.lower() == ".gif":
        with Image.open(src) as im:
            kind = ".mp4" if getattr(im, "n_frames", 1) > 1 else ".png"
    out = folder / f"{src.stem}{kind}"
    head, last = [ffmpeg, "-v", "error", "-y", "-i", str(src)], ""
    ways = {".mp4": [["-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-movflags", "+faststart"],
                     ["-map", "0:v:0", "-map", "0:a:0?", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]],
            ".wav": [["-vn", "-c:a", "pcm_s24le"]], ".png": [["-frames:v", "1", "-update", "1"]]}[kind]
    if kind == ".mp4" and src.suffix.lower() not in (".m4v", ".ts", ".mts", ".m2ts", ".3gp", ".flv"):
        ways = ways[1:]                                        # what is inside those plays in no window
    if kind == ".png":
        try:
            with Image.open(src) as im:
                ImageOps.exif_transpose(im).convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB").save(out)
                return out
        except (OSError, ValueError):
            pass                                               # ffmpeg knows some more
    for way in ways:
        try:
            run_ffmpeg([*head, *way, str(out)], out)
            if out.stat().st_size:
                return out
        except (MediaError, subprocess.SubprocessError, OSError) as e:
            last = str(e)
        out.unlink(missing_ok=True)
    raise MediaError(last or "unreadable")
