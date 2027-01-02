"""Character swap, behaving like Tela WebUI's swap page.

  * classic (ref2va): the user's own model, LoRAs and sampling; references first, then the guide video;
  * Viggle swap / edit: a fixed recipe of the Viggle checkpoints (euler, CFG 1, their own sigma ladder, no LoRA),
    guide first, optional pinned keyframes.

The guide is cropped to the output shape at 24 fps (kept beside the take, to compare), optionally blurred where the
person stands, brought onto the 17k+5 frame grid, and the result is trimmed back to the clip's own length.
"""
from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import motion as MO
from . import seams
from . import segments as SEG
from . import windows as W
from .compile_video import (Ctx, Plan, VIDEO_SIZE_MAP, align32, compile_refined, format_refs, latent_split_sizes, look, model_flags, nearest_aspect, other_refiner, parse_ref, ref_token_flags, refiner_block,
                            shared_tail, split_steps, splits, valid_knots, video_size, with_split)
from .params import SwapParams
from .swap_prompt import new_place, people, settle, swap_images, swap_pins, swap_prompt, swap_template  # noqa: F401  (part of this module's interface)
from .prepare_video import MAX_PASS_FRAMES, grid_pad, trim_cmd

# The Viggle checkpoints' own ladders (tela preset viggle-remake, and the edit variant's).
VIGGLE_KNOTS = {"viggle_swap": "1.0,0.990476,0.965243,0.923077,0.8,0.631579,0.0",
                "viggle_edit": "1.0,0.983607,0.96,0.923077,0.857143,0.705882,0.0"}
# box as fractions of the frame (w, h, x, y) and blur radius
BLUR = {"full_body": (0.68, 0.76, 0.16, 0.10, 22), "head_only": (0.56, 0.42, 0.22, 0.08, 26)}


def engine_of(p: SwapParams) -> str:
    e = (p.swap_engine or "ref2va").strip().lower()
    return e if e in VIGGLE_KNOTS else "ref2va"


def missing_swap_inputs(p: SwapParams) -> list[str]:
    out = []
    if (p.checkpoint or "").strip().lower() in ("", "auto"):
        out.append("checkpoint")
    if not p.guide_video.strip():
        out.append("guide_video")
    if not p.role_image.strip() and not p.refmods:
        out.append("role_image")
    out += MO.missing(p)
    if engine_of(p) == "viggle_edit" and not p.custom_prompt.strip() and not new_place(p):
        out.append("custom_prompt")               # what to change: nothing else says it
    cast = people(p)
    if len(cast) > 1 and not p.custom_prompt.strip():               # with several people, each needs to be told apart from the others
        out += [k for k, bad in (("target_desc", not cast[0]["who"]), ("swap_people", any(not x["who"] for x in cast[1:]))) if bad]
    if engine_of(p) == "ref2va" and float(p.cfg or 1) > 1 and not p.prompt_neg.strip():
        out.append("prompt_neg")
    if engine_of(p) == "ref2va" and splits(p) and split_steps(p) is None:
        out.append("steps")                       # nothing to divide into small and large picture
    return out


def swap_reminders(p: SwapParams, probe: Callable[[str], dict]) -> list[dict]:
    out = [{"code": "file_missing", "file": f} for f in (p.guide_video, *((p.motion_video, p.motion_clip) if MO.kind(p) in MO.FILES else ()), *(parse_ref(x)["path"] for x in swap_images(p)), p.ref_mask)
           if f.strip() and not Path(f.strip()).is_file()]
    if out:
        return out
    info = probe(p.guide_video) or {}
    if not MO.reaches(p, probe, *SEG.clip_range(p, info)):
        out.append({"code": "motion_short", "kind": MO.kind(p)})
    if MO.kind(p) == "swap":
        if p.motion_cut and p.motion_cut != MO.cut_for(p):
            out.append({"code": "swap_scope"})
        if p.swap_people:
            out.append({"code": "swap_one"})
        if new_place(p):
            out.append({"code": "swap_place"})
    if p.audio_mode == "forced" and not info.get("has_audio"):
        out.append({"code": "sound_silent", "file": p.guide_video})
    n = clip_frames(p, info)
    if n < 5:
        out.append({"code": "start_past_end", "start": p.start_sec, "clip": round(float(info.get("duration") or 0), 1)})
    parts = SEG.spans(p, info) if SEG.on(p) else []
    if (max(x["frames"] for x in parts) if parts else min(n, W.size(p)) if W.on(p) else n) > MAX_PASS_FRAMES:
        out.append({"code": "too_long", "clip": round(n / 24, 1), "max": round(MAX_PASS_FRAMES / 24, 1)})
    if any(x["ctx"] for x in parts) and engine_of(p) == "ref2va" and (p.latent_upscaler or "off") not in ("off", "none", "same_size") and p.latent_upscaler_mode == "upscale_only":
        out.append({"code": "join_upscale_only"})
    return out


def swap_look(p: SwapParams, info: dict) -> dict:
    """What the form shows beside its fields: the sizes on the way, the clip's frames, the steps of the second pass."""
    size = swap_size(p, info)
    if engine_of(p) != "ref2va":
        p = p.model_copy(update={"latent_upscaler": "off"})
    return look(p, size) | {"frames": clip_frames(p, info)} | SEG.shown(p, info)


# ---- the clip ---------------------------------------------------------------------------------
def clip_frames(p: SwapParams, info: dict) -> int:
    return SEG.clip_range(p, info)[1]


def swap_size(p: SwapParams, info: dict) -> str:
    asp = (p.aspect or "auto").strip().lower()
    if asp not in ("", "auto"):
        return video_size(p.aspect, p.mp, p.size)
    m = re.fullmatch(r"(\d+)x(\d+)", (p.size or "").strip().lower())
    if m:
        return f"{align32(int(m[1]))}x{align32(int(m[2]))}"
    a = nearest_aspect(int(info.get("width") or 9), int(info.get("height") or 16))
    return video_size(a, p.mp or "0.98", VIDEO_SIZE_MAP["0.98"][a])


def guide_mp(p: SwapParams, size: str) -> str:
    """The guide's own resolution ("" = the engine's default), as on the WebUI's swap page."""
    viggle = engine_of(p) != "ref2va"
    w, h = map(int, size.split("x"))
    out_mp = round(w * h / 1e6, 2)
    v = (p.guide_mp or "auto").strip().lower().removesuffix("mp")
    if v in ("1:1", "full", "native"):
        return "" if viggle else f"{max(0.23, min(2.0, out_mp)):g}"
    if v in ("", "auto"):
        if viggle:
            return "" if p.pins.strip() or out_mp <= 0.45 else "0.28"
        v = "0.46" if p.char_type == "cartoon_3d" else "0.23"
    n = float(v)
    return "" if not viggle and abs(n - 0.23) < 1e-6 else f"{n:g}"


def matches(p: SwapParams) -> bool:
    return MO.kind(p) == "swap" and p.swap_match and not new_place(p)


def match_clip(p: SwapParams, ffmpeg: str, source: str, made: str, frames: int, first: int, size: str) -> None:
    """The render gets the light and colours of the clip, judged by everything but the person: H3 makes it about 10 levels darker. first: the clip's frame it begins with."""
    from .continuity import TELA_TAGS
    half = f"{made[:-4]}_match.mp4"
    try:
        if seams.as_before(ffmpeg, source, made, half, 0, frames, SEG.probe_like(ffmpeg, made, TELA_TAGS, True), crf=int(p.crf), away=(p.motion_video, max(0.0, first / 24 - p.motion_from)), size=size, pix_fmt=p.pix_fmt):
            os.replace(half, made)
    finally:
        Path(half).unlink(missing_ok=True)


# ---- before and after tela ------------------------------------------------------------------------
@dataclass
class PreparedSwap:
    size: str
    guide: str
    source_clip: str                 # the cropped original, for before/after comparison
    audio: str
    pre: list[list[str]] = field(default_factory=list)
    post: list[list[str]] = field(default_factory=list)
    temp_files: list[str] = field(default_factory=list)
    beside: str = ""                 # the depth video that goes with the guide
    frames: int = 0                  # of the guide


def prepare_swap(p: SwapParams, *, probe: Callable[[str], dict], ffmpeg: str, tmp_dir: str, out: str) -> PreparedSwap:
    info = probe(p.guide_video) or {}
    size = swap_size(p, info)
    w, h = size.split("x")
    n = clip_frames(p, info)
    grid, _ = grid_pad(n)
    tag = secrets.token_hex(3)
    source, kept = str(Path(tmp_dir) / f"source_{tag}.mp4"), str(Path(out).with_name(Path(out).stem + "_source.mp4"))
    guide = str(Path(tmp_dir) / f"guide_{tag}.mp4")
    enc = ["-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p"]
    sound = bool(info.get("has_audio"))
    aac = ["-c:a", "aac", "-b:a", "192k"] if sound else ["-an"]

    first = SEG.clip_range(p, info)[0]
    start = ["-ss", f"{first / 24:.6f}"] if first else []
    crop = f"fps=24,scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    pre = [[ffmpeg, "-y", *start, "-i", p.guide_video, "-vf", crop, "-frames:v", str(n), "-t", f"{n / 24 + 0.005:.6f}", *enc, *aac, source]]

    vf = f"tpad=stop_mode=clone:stop={grid - n + 2}"       # two spare: a source can come out a frame short
    if p.blur_mode in BLUR:
        bw, bh, bx, by, r = BLUR[p.blur_mode]
        vf = (f"split[main][tmp];[tmp]crop=iw*{bw}:ih*{bh}:iw*{bx}:ih*{by},avgblur={r}[blur];"
              f"[main][blur]overlay=W*{bx}:H*{by}," + vf)
    pad_sound = ["-af", "apad", "-t", f"{grid / 24 + 0.005:.6f}"] if sound else []
    pre.append([ffmpeg, "-y", "-i", source, "-vf", vf, "-frames:v", str(grid), *enc, *pad_sound, *aac, guide])

    beside = str(Path(tmp_dir) / f"beside_{tag}.mp4") if MO.kind(p) == "depth" else ""
    pre += MO.guides(p, ffmpeg, sound_of=source, sound=sound, first=first, frames=grid, size=size, guide=guide, beside=beside)
    post = []
    if grid != n:
        cut = str(Path(out).with_name(Path(out).stem + f"_trim_{tag}.mp4"))
        post = [trim_cmd(ffmpeg, out, cut, n, int(p.crf), p.pix_fmt), ["<replace>", cut, out]]
    if matches(p):
        post.append(lambda: match_clip(p, ffmpeg, source, out, n, first, size))
    post.append(["<replace>", source, kept])          # only a finished take keeps it
    audio = p.audio_mode or "auto"
    if audio == "auto":                       # "the original sound if there is one"
        audio = "forced" if sound else "generate"
    return PreparedSwap(size=size, guide=guide, source_clip=kept, audio=audio, pre=pre, post=post, temp_files=[guide, source, *([beside] if beside else [])], beside=beside, frames=grid)


def with_way(p: SwapParams, ctx: Ctx) -> SwapParams:
    """With the LoRA of a way that has the clip under the take, once."""
    row = {"file": MO.lora_of(p, ctx.resolve), "strength": float(p.motion_strength), "mode": "auto", "enabled": True}
    return p if row in p.extra_loras else p.model_copy(update={"extra_loras": [*p.extra_loras, row]})


def two_runs(p: SwapParams, held: bool = False) -> bool:
    """A second pass that is a run of its own: with another model or LoRAs, and where the clip lies under the take. Enlarged, the clip under it
    doubles what every step has to look at (50 s a step in place of 12) and adds nothing: by then the small picture shows it all. Not where frames are held, see refiner_block."""
    if engine_of(p) != "ref2va" or refiner_block(p, held):
        return False
    return other_refiner(p) or MO.kind(p) == "swap" and (p.latent_upscaler or "off").strip().lower() not in ("", "off", "none", "same_size") and p.latent_upscaler_mode == "refine"


def compile_two(p: SwapParams, ctx: Ctx, out: str, make: Callable[[SwapParams, str], Plan], *, size: str, guide: str, beside: str, frames: int, prompt_file: str, neg_file: str = "") -> Plan:
    mp, under = guide_mp(p, size), MO.kind(p) in MO.UNDER
    shown = [] if under else [x + (f":{mp}mp" if mp else "") for x in (guide, beside) if x]
    return compile_refined(with_way(p, ctx) if under else p, ctx, out, make, frames=frames, refs=[*(MO.role_picture(p, x) for x in swap_images(p)), *shown], prompt_file=prompt_file, neg_file=neg_file)


def compile_swap(p: SwapParams, ctx: Ctx, out: str, *, size: str, guide: str, audio: str, prompt_file: str,
                 neg_file: str = "", held: list[str] | None = None, beside: str = "", frames: int = 0) -> Plan:
    """held: what ties a part of the clip to the one before it (segments.py); its sound comes in `audio`. beside: the depth; frames: how long the guide is."""
    engine = engine_of(p)
    viggle = engine != "ref2va"
    way = MO.kind(p)
    if way in MO.UNDER:
        p = with_way(p, ctx).model_copy(update={"ref_mask": ""})
    elif way == "grey":
        p = p.model_copy(update={"ref_mask": ""})
    if viggle:
        p = p.model_copy(update={"pins": swap_pins(p)})
    knots = valid_knots(p.knots)
    if viggle:
        p = p.model_copy(update={"sampler": "euler", "cfg": 1.0, "knots": knots or VIGGLE_KNOTS[engine], "shift": "", "steps": 0,
                                 "lora": "none", "lora2": "", "extra_loras": [], "step_cache": "off", "prompt_neg": "",
                                 "ref_tokens": "full", "use_codecopsd": False,
                                 # tela refuses these next to --remake
                                 "latent_upscaler": "off", "spectral": "off", "controlnet": "off", "control_media": ""})
        knots = valid_knots(p.knots)
    p = with_split(p)
    cmd = [ctx.tela_exe, "render"]
    if ctx.gpu_device > 0 or ctx.gpu_count > 1:
        cmd += ["--device", str(max(0, ctx.gpu_device))]
    cmd += ["--checkpoint", ctx.resolve("checkpoint", p.checkpoint) or p.checkpoint]
    tokens, codec = ref_token_flags(p, ctx)
    cmd += model_flags(p, ctx, knots=knots, codec=codec)
    if viggle:
        cmd += ["--remake", "on"]
        pins = ",".join(x for x in re.split(r"[\s,，]+", p.pins.strip()) if x)
        if re.search(r"\d", pins):                    # nothing but "none": no picture is held, and tela wants the flag left out
            cmd += ["--pins", pins, "--keyframe-until", f"{max(0.0, min(1.0, float(p.keyframe_until))):g}"]
    cmd += tokens

    size, out_size = latent_split_sizes(p, size)
    mp = guide_mp(p, size)
    video = [guide + (f":{mp}mp" if mp else ""), *([beside + (f":{mp}mp" if mp else "")] if beside else [])]
    pictures = swap_images(p)
    if way == "lora":                                 # as its maker shows it: the pictures at full size, the clip under the take
        pictures, video = [x if parse_ref(x)["size"] else f"{x}:max" for x in pictures], []
    elif way == "swap":
        pictures, video = [MO.role_picture(p, x) for x in pictures], []
    images = format_refs(pictures, ctx)
    media = [x for r in ((video + images) if viggle else (images + video)) for x in ("--ref", r)]
    if way in MO.UNDER:
        media += ["--extend", f"{guide}:{frames}:at=0:soft:no-audio"]
    if way and audio.startswith("forced"):            # by name: with a second video, or none among the references, "forced" would find another sound or none
        audio = guide.replace(chr(92), "/") + audio[len("forced"):]

    if p.audio_lock_start is not None and p.audio_lock_end is not None and audio not in ("generate", "none") \
            and 0 <= float(p.audio_lock_start) < float(p.audio_lock_end):
        audio += f":{float(p.audio_lock_start):g}s-{float(p.audio_lock_end):g}s"
    # The guide sets the length. Without windows of the user's own, one this long keeps the clip in one pass.
    windowed = W.on(p) and not SEG.on(p) and "--window-frames" not in (p.extra_args or "")
    return shared_tail(cmd, p, ctx, out, size=size, out_size=out_size, audio=audio, window=0 if windowed else MAX_PASS_FRAMES, frames=frames, emit_frames=way in MO.UNDER,      # no video among the references: its length has to be said
                       media=(W.flags(p) if windowed else []) + (held or []) + media,
                       prompt_file=prompt_file, neg_file=neg_file)
