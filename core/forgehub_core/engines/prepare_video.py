"""The steps around a video render, and what to tell the user before it.

  * reminders(): a chosen sound source that has no sound or is shorter than the
    clip, files that are gone, a take longer than tela can hold in one pass.
    Nothing is changed on the user's behalf: they fix it or
    render anyway;
  * inpaint canvases (and video masks) whose length is off the 17k+5 grid are
    padded by cloning the last frame, and the render is trimmed back after;
    without it tela cuts the clip short. The prompt goes to tela as written.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .compile_video import follows_canvas, is_audio, is_video, parse_ref, seconds_to_frames, size_of
from .face_motion import acts
from .params import VideoParams
from . import windows as W

MAX_PASS_FRAMES = 532      # about 22 s: the longest clip H3 can place in time in one pass


@dataclass
class Prepared:
    params: VideoParams
    audio_resolved: str = ""                     # canvas path whose sound tela should keep, or "generate"
    pre: list[list[str]] = field(default_factory=list)
    post: list[list[str]] = field(default_factory=list)
    temp_files: list[str] = field(default_factory=list)


def reminders(p: VideoParams, probe: Callable[[str], dict]) -> list[dict]:
    """[{code, file?, ...}] for things the user should know first; the UI words them and offers "render anyway"."""
    submode = (p.video_submode or "standard").strip().lower()
    out: list[dict] = []
    used = [p.canvas_path, p.mask_path] if submode == "inpaint" else []
    used += [p.first_frame, p.last_frame] if submode == "fl2va" else []
    used += p.ref_items if submode in ("multiref", "inpaint", "fl2va") else []
    used += p.dub_voices if submode == "dub" else []
    used += [p.ref_image] if submode == "standard" else []
    used += [acts(p).get("mesh", "")]
    used += [p.dub_video] if submode == "dub" else []
    used += [p.extend_clip] if submode == "extend" else []
    used += [p.audio_file] if p.audio_mode == "custom_file" else []
    for raw in used:
        f = parse_ref(raw)["path"]
        if f and not Path(f).is_file():
            out.append({"code": "file_missing", "file": f})

    source = ""
    if p.audio_mode == "custom_file":
        source = p.audio_file.strip()
    elif p.audio_mode == "forced":
        if submode == "inpaint":
            source = p.canvas_path.strip()
        else:
            items = [parse_ref(x)["path"] for x in p.ref_items if x.strip()] if submode in ("multiref", "fl2va") else []
            sounds = [x for x in items if is_audio(x)] or [x for x in items if is_video(x)]
            if not sounds:
                out.append({"code": "sound_no_source"})
            elif len(sounds) > 1:
                out.append({"code": "sound_many_sources", "count": len(sounds)})
            else:
                source = sounds[0]
    if source and Path(source).is_file():
        info = probe(source) or {}
        if not info.get("has_audio"):
            out.append({"code": "sound_silent", "file": source})
        elif submode != "inpaint" and p.audio_lock_end is None and 0 < float(info.get("duration") or 0) < float(p.seconds) - 0.1:
            out.append({"code": "sound_short", "file": source, "sound": round(float(info["duration"]), 1),
                        "clip": float(p.seconds)})
    longest = W.size(p) if W.on(p) and submode in W.MODES else MAX_PASS_FRAMES + 1
    if submode not in ("inpaint", "dub") and min(longest, seconds_to_frames(p.seconds)) > MAX_PASS_FRAMES:
        out.append({"code": "too_long", "clip": float(p.seconds), "max": round(MAX_PASS_FRAMES / 24, 1)})
    return out


def grid_pad(n: int) -> tuple[int, int]:
    """Frames rounded up to the 17k+5 grid: (grid, pad)."""
    if n < 5:
        return n, 0
    floor = ((n - 5) // 17) * 17 + 5
    return (n, 0) if n == floor else (floor + 17, floor + 17 - n)


def pad_cmd(ffmpeg: str, src: str, dst: str, frames: int, pad: int, has_audio: bool, fps: float) -> list[str]:
    total = frames + pad
    cmd = [ffmpeg, "-y", "-i", src, "-vf", f"tpad=stop_mode=clone:stop={pad}", "-frames:v", str(total),
           "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p"]
    if has_audio:
        cmd += ["-af", "apad", "-t", f"{total / max(1.0, fps) + 0.005:.6f}", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-an"]
    return cmd + [dst]


def trim_cmd(ffmpeg: str, src: str, dst: str, frames: int, crf: int, pix_fmt: str) -> list[str]:
    return [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", src, "-map", "0:v:0", "-map", "0:a?",
            "-frames:v", str(frames), "-t", f"{frames / 24.0 + 0.005:.6f}", "-c:v", "libx264",
            "-crf", str(max(0, min(51, crf))), "-pix_fmt", pix_fmt if pix_fmt in ("yuv420p", "yuv444p") else "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", dst]


def prepare_video(p: VideoParams, *, probe: Callable[[str], dict], ffmpeg: str, tmp_dir: str, out: str) -> Prepared:
    submode = (p.video_submode or "standard").strip().lower()
    canvas = (p.canvas_path or "").strip()
    upd: dict = {}
    r = Prepared(params=p)
    if submode == "inpaint" and p.audio_mode == "forced":
        r.audio_resolved = canvas
    elif submode == "inpaint" and p.audio_mode == "auto" and canvas:                 # the canvas's own sound if there is one
        r.audio_resolved = canvas if (probe(canvas) or {}).get("has_audio") else "generate"

    # ---- inpaint: canvas length onto the 17k+5 grid, trimmed back afterwards
    if submode == "inpaint" and canvas and Path(canvas).is_file() and is_video(canvas) and ffmpeg:
        info = probe(canvas) or {}
        n = int(info.get("nb_frames") or 0) or int(round(float(info.get("duration") or 0) * float(info.get("fps") or 24)))
        grid, pad = grid_pad(n)
        frames = seconds_to_frames(p.seconds)
        if pad > 0 and frames >= grid - 17:
            fps = float(info.get("fps") or 24.0)
            tag = secrets.token_hex(3)
            c2 = str(Path(tmp_dir) / f"inpaint_canvas_{tag}.mp4")
            r.pre.append(pad_cmd(ffmpeg, canvas, c2, n, pad, bool(info.get("has_audio")), fps))
            r.temp_files.append(c2)
            upd |= {"canvas_path": c2, **({"size": size_of(p, probe)} if follows_canvas(p) else {})}      # the copy is not there yet to be measured
            if r.audio_resolved == canvas:
                r.audio_resolved = c2
            mask = (p.mask_path or "").strip()
            if mask and Path(mask).is_file() and is_video(mask):
                m2 = str(Path(tmp_dir) / f"inpaint_mask_{tag}.mp4")
                r.pre.append(pad_cmd(ffmpeg, mask, m2, n, pad, False, fps))
                r.temp_files.append(m2)
                upd["mask_path"] = m2
            trimmed = str(Path(out).with_name(Path(out).stem + f"_trim_{tag}.mp4"))
            r.post.append(trim_cmd(ffmpeg, out, trimmed, n, int(p.crf), p.pix_fmt))
            r.post.append(["<replace>", trimmed, out])

    r.params = p.model_copy(update=upd)
    return r
