"""A song saved with its picture inside, the way music players show it."""
from __future__ import annotations

from pathlib import Path

from .programs import EngineError, call

COVER_FORMATS = (".flac", ".mp3", ".m4a")


def cover_command(ffmpeg: str, src: Path, dst: Path, cover: Path, title: str) -> list[str]:
    same = src.suffix.lower() == dst.suffix.lower()
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-n", "-i", str(src), "-i", str(cover), "-map", "0:a:0", "-map", "1:v:0",
            *(["-c:a", "copy"] if same else ["-b:a", "320k"] if dst.suffix.lower() != ".flac" else []), "-c:v", "mjpeg", "-q:v", "2", "-frames:v", "1",
            "-vf", "scale='min(1400,iw)':'min(1400,ih)':force_original_aspect_ratio=decrease,format=yuvj420p",
            "-disposition:v:0", "attached_pic", "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)",
            *(["-metadata", f"title={title}"] if title else []), str(dst)]


def with_cover(ffmpeg: str, src: Path, dst: Path, cover: Path, title: str = "") -> None:
    code, _, err = call(cover_command(ffmpeg, src, dst, cover, title), 120)
    if code != 0:
        dst.unlink(missing_ok=True)
        raise EngineError(err.strip().splitlines()[-1] if err.strip() else "ffmpeg failed")
