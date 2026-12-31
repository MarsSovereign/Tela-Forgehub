"""A performance for a shot with references: the 3D head taken from a video, held against the clip from its first frame on.

params.face_motion: {mesh, seconds, lora, strength} render; the rest says how the head was made. guide: black (the head alone), or
video / erase: over the real picture, whose place and body the shot then keeps.
"""
from __future__ import annotations

import secrets
from pathlib import Path

from .continuity import _h264, TELA_TAGS, clip_frames


def acts(p) -> dict:
    """The performance this render follows; {} for none."""
    f = getattr(p, "face_motion", None) or {}
    return f if str(f.get("mesh") or "").strip() and (p.video_submode or "") == "multiref" else {}


def held(frames: int) -> int:
    """The longest stretch H3 takes as a guide."""
    return 17 * ((frames - 5) // 17) + 5 if frames >= 5 else 0


def fit(p, ffmpeg: str, tmp: Path, size: str, frames: int, info: dict) -> tuple[object, list[list[str]], list[str]]:
    """The head in the clip's own shape and no longer than the shot: with black at the sides, or over the real picture filling it."""
    f, n = acts(p), held(min(frames, clip_frames(info) or frames))
    if not f or not n:
        return p, [], []
    w, h = size.split("x")
    out = str(tmp / f"face_{secrets.token_hex(4)}.mp4")
    shape = (f"scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,crop={w}:{h}" if f.get("guide") in ("video", "erase") else
             f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black")
    cmd = [ffmpeg, "-v", "error", "-y", "-i", f["mesh"], "-an", "-vf", f"fps=24,{shape},setsar=1", "-frames:v", str(n), *_h264(12, TELA_TAGS), out]
    before, mark, text = p.prompt.partition("face_motion:")                # the LoRA's word comes first, also with a scene's text or characters put in
    prompt = f"{mark}\n{before.strip()}\n{text.strip()}" if mark and before.strip() else p.prompt
    return p.model_copy(update={"prompt": prompt, "face_motion": {**f, "mesh": out, "frames": n}}), [cmd], [out]


def flags(p, begin: int = 0) -> list[str]:
    f = acts(p)
    return ["--extend", f"{f['mesh']}{':' + str(f['frames']) if f.get('frames') else ''}:at={begin}:soft:no-audio"] if f else []
