"""What a character swap with an ordinary Ref2VA model takes the movement from.

  grey    a video of plain grey bodies on black: made from the clip, or by hand (a 3D program, a script). The clip itself is not shown to the model.
  depth   the clip, and beside it how near everything is, moment by moment; the clip can be shown with the people alone.
  lora    a LoRA for motion transfer: the clip lies under the whole take as a soft guide, not among the references.
"""
from __future__ import annotations

import re
from typing import Callable

from .continuity import FPS

KINDS = ("grey", "depth", "lora")
COLORS = ("red", "blue", "green", "yellow")          # of the bodies when there are several, from left to right as they stand when all are first seen
LORA = re.compile(r"motion[ _-]?transfer", re.I)


def kind(p) -> str:
    k = str(getattr(p, "motion", "") or "")
    return k if k in KINDS and (p.swap_engine or "ref2va") == "ref2va" else ""


def colors_for(whos: list[str], found: int) -> list[str]:
    """Which colour each new character takes, as they are listed. Whoever is said to be on the left or right gets that one's, the others what is left, in order."""
    if found < 2:
        return []
    free, out = list(COLORS[:found]), [""] * found
    for word, end in (("left", 0), ("right", -1)):
        at = [i for i, w in enumerate(whos[:found]) if re.search(rf"\b{word}\b", w, re.I)]
        if len(at) == 1 and not out[at[0]] and (c := COLORS[:found][end]) in free:
            out[at[0]] = c
            free.remove(c)
    return [c or free.pop(0) for c in out]


def alone(p):
    """A grey video without a clip is the clip: its length counts, and its sound if it has some."""
    if kind(p) == "grey" and p.motion_video.strip() and not p.guide_video.strip():
        return p.model_copy(update={"guide_video": p.motion_video, "motion_from": 0.0})
    return p


def lora_of(p, resolve: Callable[[str, str], str]) -> str:
    """The file of the LoRA. Without a choice: any that is called so, the plain ones first."""
    if p.motion_lora.strip():
        return resolve("lora", p.motion_lora) or p.motion_lora
    return next((f for n in ("minimax_h3_motion_transfer_v1.0_ref2va.safetensors", "minimax_h3_motion_transfer_v2.0_ref2va_fro99.safetensors", "minimax_h3_motion_transfer_v2.0_ref2va.safetensors",
                             "minimax_h3_motion_transfer_tara_v1.0_ref2va.safetensors") if (f := resolve("lora", n))), "")


def missing(p) -> list[str]:
    return ["motion_video"] if kind(p) in ("grey", "depth") and not p.motion_video.strip() else []


def reaches(p, probe: Callable[[str], dict], start: int, n: int) -> bool:
    """Is there movement for all of the clip that is used? A moment short is made up for."""
    if kind(p) not in ("grey", "depth"):
        return True
    a = round(p.motion_from * FPS)
    length = round(float((probe(p.motion_video) or {}).get("duration") or 0) * FPS)
    return a <= start + 1 and a + length >= start + n - 6


def guides(p, ffmpeg: str, *, sound_of: str, sound: bool, first: int, frames: int, size: str, guide: str, beside: str) -> list[list[str]]:
    """`guide`: the video tela gets, with the clip's sound (sound_of: a file that begins with this part). `beside`: the depth. first: a frame of the clip."""
    w, h = size.split("x")
    at = max(0.0, first / FPS - p.motion_from)
    fit = f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1,tpad=stop_mode=clone:stop={frames}"
    enc = ["-frames:v", str(frames), "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p"]
    k, out = kind(p), []
    src = p.motion_video if k == "grey" else p.motion_clip if k == "depth" and p.motion_clip.strip() else ""
    if src:
        out.append([ffmpeg, "-y", "-ss", f"{at:.6f}", "-i", src, *(["-i", sound_of, "-map", "0:v:0", "-map", "1:a:0?", "-af", "apad", "-c:a", "aac", "-b:a", "192k", "-t", f"{frames / FPS + .005:.6f}"] if sound else ["-an"]),
                    "-vf", fit, *enc, guide])
    if k == "depth":
        out.append([ffmpeg, "-y", "-ss", f"{at:.6f}", "-i", p.motion_video, "-an", "-vf", fit, *enc, beside])
    return out
