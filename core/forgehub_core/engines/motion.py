"""What a character swap with an ordinary Ref2VA model takes the movement from.

  grey    a video of plain grey bodies on black: made from the clip, or by hand (a 3D program, a script). The clip itself is not shown to the model.
  depth   the clip, and beside it how near everything is, moment by moment; the clip can be shown with the people alone.
  lora    a LoRA for motion transfer: the clip lies under the whole take as a soft guide, not among the references.
  swap    the same with a LoRA for character swaps, and whoever is replaced is blurred along their outline: nothing of them comes through, and the
          place stays. The way of the AusBoss workflow (docs/wiki/sources.md).
"""
from __future__ import annotations

import re
import subprocess
from typing import Callable

from .compile_video import parse_ref
from .continuity import FPS

KINDS = ("grey", "depth", "lora", "swap")
UNDER = ("lora", "swap")                             # the clip lies under the take
FILES = ("grey", "depth", "swap")                    # these go by a video that is made from the clip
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
    return next((f for n in LORAS[kind(p)] if (f := resolve("lora", n))), "") if kind(p) in LORAS else ""


LORAS = {"swap": ("minimax_h3_character_swap_v1.1_ref2va_fro.safetensors", "minimax_h3_character_swap_v1.1_ref2va.safetensors"),
         "lora": ("minimax_h3_motion_transfer_v1.0_ref2va.safetensors", "minimax_h3_motion_transfer_v2.0_ref2va_fro99.safetensors", "minimax_h3_motion_transfer_v2.0_ref2va.safetensors",
                  "minimax_h3_motion_transfer_tara_v1.0_ref2va.safetensors")}


def missing(p) -> list[str]:
    return ["motion_video"] if kind(p) in FILES and not p.motion_video.strip() else []


def reaches(p, probe: Callable[[str], dict], start: int, n: int) -> bool:
    """Is there movement for all of the clip that is used? A moment short is made up for."""
    if kind(p) not in FILES:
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
    if k == "swap":
        out.append([ffmpeg, "-y", "-i", sound_of, "-ss", f"{at:.6f}", "-i", p.motion_video, "-filter_complex", blurred(fit, max(int(w), int(h)) / 1280), "-map", "[v]",
                    *(["-map", "0:a:0?", "-af", "apad", "-c:a", "aac", "-b:a", "192k", "-t", f"{frames / FPS + .005:.6f}"] if sound else ["-an"]), *enc, guide])
    src = p.motion_video if k == "grey" else p.motion_clip if k == "depth" and p.motion_clip.strip() else ""
    if src:
        out.append([ffmpeg, "-y", "-ss", f"{at:.6f}", "-i", src, *(["-i", sound_of, "-map", "0:v:0", "-map", "1:a:0?", "-af", "apad", "-c:a", "aac", "-b:a", "192k", "-t", f"{frames / FPS + .005:.6f}"] if sound else ["-an"]),
                    "-vf", fit, *enc, guide])
    if k == "depth":
        out.append([ffmpeg, "-y", "-ss", f"{at:.6f}", "-i", p.motion_video, "-an", "-vf", fit, *enc, beside])
    return out


def blurred(fit: str, k: float) -> str:
    """Input 0 with what is white in input 1, and a little around it, out of focus. In YUV all the way: over RGB it would come out darker."""
    return (f"[0:v]{fit},format=yuv444p,split[a][b];[b]gblur=sigma={7 * k:.2f}[c];"
            f"[1:v]{fit},format=yuv420p,extractplanes=y,gblur=sigma={6 * k:.2f},lutyuv=y='clip((val-16)*4.66,0,255)',mergeplanes=0x000000:yuv444p[m];[a][c][m]maskedmerge[v]")


def cut_for(p) -> str:
    """What has to be white in that video."""
    return "head" if p.swap_scope == "head" else "person"


def role_picture(p, picture: str) -> str:
    """The new character on grey, if it was made from the picture that is used now."""
    path = parse_ref(p.role_image)["path"] if p.role_image.strip() else ""
    same = kind(p) == "swap" and path and p.motion_role.strip() and parse_ref(p.motion_role_of)["path"] == path and parse_ref(picture)["path"] == path
    return p.motion_role.strip() + picture.strip()[len(path):] if same else picture


def nobody(ffmpeg: str, mask: str, at: float, frames: int) -> bool:
    """Is no one to be seen in this stretch of the mask? A speck is nobody."""
    w, h = 64, 64
    raw = subprocess.run([ffmpeg, "-v", "error", "-ss", f"{max(0.0, at):.6f}", "-i", mask, "-vf", f"fps={FPS},scale={w}:{h}:flags=area,format=gray", "-frames:v", str(frames), "-f", "rawvideo", "-"],
                         capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return len(raw) >= w * h * max(1, frames - 6) and not any(sum(x > 100 for x in raw[i:i + w * h]) > 2 for i in range(0, len(raw) - w * h + 1, w * h))
