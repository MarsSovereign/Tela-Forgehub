"""tela engine adapter: turn generation parameters into a tela command line,
and turn tela's log lines into progress.

tela is a separate program; we only call its CLI.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, Field

from .schedules import knots_for

FPS = 24
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".ogg"}
PREVIEW_FPS = 12        # Tela WebUI ran at tela's default rate; 12 reads as motion
PREVIEW_SCALE = "4"     # tela's maximum: 160 cells wide (160x90 for 16:9, ~67x120 portrait)
PIXEL_UPSCALERS = ["relayvsr", "relayvsr-x2", "relayvsr-x4", "seedvr2", "seedvr2-7b"]

Resolve = Callable[[str, str], str]


class LoraSpec(BaseModel):
    name: str
    strength: float = 1.0
    mode: Literal["fold", "branch", "auto"] = "auto"
    enabled: bool = True


class RefSpec(BaseModel):
    path: str
    size: str = ""          # "", "match", "max", "0.5mp", "640x768"
    windows: str = ""       # "", "0", "0-2", "0,2"
    prompt_only: bool = False


class AudioSpec(BaseModel):
    mode: Literal["auto", "generate", "none", "forced", "file"] = "auto"
    path: str = ""
    start: float | None = None   # seconds; with end locks [start, end)
    end: float | None = None


class MaskSpec(BaseModel):
    path: str = ""
    invert: bool = False
    grow: int = 0
    feather: int = 0


class LatentSpec(BaseModel):
    """Second pass in latent space. The form's size is always the OUTPUT size;
    stage 1 samples at size x ratio and the upscaler brings it to full size."""
    mode: Literal["off", "split", "refine", "same"] = "off"
    model: str = ""
    ratio: float = 0.5
    s2: int = 2               # split: steps of stage 2; stage 1 gets the rest
    denoise: float = 0.45     # refine / same
    steps: int = 0            # refine / same: resampled stage-2 steps (0 = tela default)
    sampler: str = ""


class UpscaleSpec(BaseModel):
    name: str = "off"         # off | one of PIXEL_UPSCALERS | path
    scale: int = 2
    quant: str = "auto"


class GenParams(BaseModel):
    kind: Literal["video", "image"] = "video"
    mode: Literal["t2v", "i2v", "fl2v", "ref", "canvas"] = "t2v"
    prompt: str
    negative: str = ""
    checkpoint: str
    loras: list[LoraSpec] = Field(default_factory=list)
    text_encoder: str = ""
    # inputs
    first_frame: str = ""
    last_frame: str = ""
    refs: list[RefSpec] = Field(default_factory=list)
    audio: AudioSpec = Field(default_factory=AudioSpec)
    canvas: str = ""
    mask: MaskSpec = Field(default_factory=MaskSpec)
    denoise: float = 1.0
    facefix: bool = False
    # sampling
    sampler: str = "lcm"
    scheduler: Literal["custom", "simple", "beta57", "beta"] = "custom"
    steps: int = 0
    knots: str = ""
    cfg: float = 1.0
    shift: str = ""
    width: int = 320
    height: int = 576
    seconds: float = 2.0
    seed: int = -1
    # second pass
    latent: LatentSpec = Field(default_factory=LatentSpec)
    upscale: UpscaleSpec = Field(default_factory=UpscaleSpec)
    # advanced
    dit_quant: str = "int8"
    attn_quant: str = "int8"
    spark: Literal["auto", "on", "off"] = "auto"
    step_cache: str = "off"
    vram_budget: str = "auto"
    extra: str = ""           # raw extra flags, space separated, for anything not in the form

    @property
    def frames(self) -> int:
        return frames_for(self.seconds) if self.kind == "video" else 1

    @property
    def ext(self) -> str:
        return ".png" if self.kind == "image" else ".mp4"


# Older records (M1) used these names.
VideoParams = GenParams


def frames_for(seconds: float) -> int:
    """tela renders 17k+5 frames; round the request up to the next valid count."""
    n = max(5, round(seconds * FPS) + 1)
    return 17 * math.ceil((n - 5) / 17) + 5


def media_kind(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    return "other"


def _num(v: float) -> str:
    return f"{v:g}"


def _video_shift(shift: str) -> float:
    try:
        return float((shift or "12/3").split("/")[0])
    except ValueError:
        return 12.0


def resolved_knots(p: GenParams) -> str:
    if p.scheduler in ("beta57", "beta") and p.steps > 0:
        return ",".join(_num(round(k, 4)) for k in knots_for(p.scheduler, p.steps, _video_shift(p.shift)))
    if p.scheduler == "custom":
        return p.knots
    return ""


class CommandError(ValueError):
    """Parameters that tela would reject; the message is shown to the user."""


def validate(p: GenParams) -> None:
    if not p.prompt.strip() and p.mode != "canvas":
        raise CommandError("prompt is empty")
    if p.cfg > 1.0 and not p.negative.strip():
        raise CommandError("CFG above 1 needs a negative prompt")
    if p.mode == "i2v" and not p.first_frame:
        raise CommandError("image-to-video needs a first frame")
    if p.mode == "fl2v" and not (p.first_frame and p.last_frame):
        raise CommandError("first/last-frame needs both frames")
    if p.mode == "ref" and not p.refs:
        raise CommandError("multi-reference needs at least one reference")
    if p.mode == "canvas" and not p.canvas:
        raise CommandError("repaint needs a base image or video")
    if p.facefix and not p.mask.path:
        raise CommandError("face fix needs a mask")
    if p.latent.mode == "split":
        total = total_steps(p)
        if total and not 0 < p.latent.s2 < total:
            raise CommandError(f"split stage-2 steps must be between 1 and {total - 1}")
    if p.latent.mode in ("split", "refine") and not p.latent.model:
        raise CommandError("choose a latent upscaler model")


def total_steps(p: GenParams) -> int:
    knots = resolved_knots(p)
    return len(knots.split(",")) - 1 if knots else p.steps


def round32(v: float) -> int:
    return max(32, int(round(v / 32)) * 32)


def stage1_size(p: GenParams) -> tuple[int, int]:
    if p.latent.mode in ("split", "refine") and 0 < p.latent.ratio < 1:
        return round32(p.width * p.latent.ratio), round32(p.height * p.latent.ratio)
    return p.width, p.height


def build_command(tela_exe: str, p: GenParams, out_path: str, resolve: Resolve,
                  preview: str = "linear") -> list[str]:
    """resolve(kind, name) -> absolute model path."""
    validate(p)
    cmd = [tela_exe, "render", "--checkpoint", resolve("checkpoint", p.checkpoint)]
    if p.prompt.strip():
        cmd += ["--prompt", p.prompt]
    if p.negative.strip():
        cmd += ["--prompt-neg", p.negative]

    # inputs by mode
    if p.mode in ("i2v", "fl2v") and p.first_frame:
        cmd += ["--first-frame", p.first_frame]
    if p.mode == "fl2v" and p.last_frame:
        cmd += ["--last-frame", p.last_frame]
    if p.mode in ("ref", "i2v", "fl2v", "t2v") and p.refs:
        for r in p.refs:
            spec = r.path
            if r.size:
                spec += f":{r.size}"
            if r.windows:
                spec += f":w{r.windows}"
            if r.prompt_only:
                spec += ":prompt"
            cmd += ["--ref", spec]
    if p.mode == "canvas":
        cmd += ["--canvas", p.canvas]
        if p.mask.path:
            m = p.mask.path + (":invert" if p.mask.invert else "")
            if p.mask.grow:
                m += f":grow={p.mask.grow}"
            if p.mask.feather:
                m += f":feather={p.mask.feather}"
            cmd += ["--mask", m]
        if p.facefix:
            cmd += ["--facefix"]
    if p.denoise < 1.0 and (p.mode == "canvas" or p.canvas):
        cmd += ["--denoise", _num(p.denoise)]

    # geometry: a canvas sets its own frame count unless resized
    w1, h1 = stage1_size(p)
    cmd += ["--size", f"{w1}x{h1}"]
    if not (p.mode == "canvas" and p.kind == "video"):
        cmd += ["--frames", str(p.frames)]

    # audio (video only)
    if p.kind == "video":
        a = p.audio
        if a.mode == "file" and a.path:
            spec = a.path
            if a.start is not None and a.end is not None and a.end > a.start:
                spec += f":{_num(a.start)}s-{_num(a.end)}s"
            cmd += ["--audio", spec]
        elif a.mode in ("generate", "none", "forced"):
            cmd += ["--audio", a.mode]
        elif p.mode == "canvas" and media_kind(p.canvas) == "video":
            cmd += ["--audio", p.canvas]   # keep the original sound on video repaint

    # sampling
    cmd += ["--seed", str(p.seed), "--sampler", p.sampler, "--cfg", _num(p.cfg)]
    knots = resolved_knots(p)
    if knots:
        cmd += ["--knots", knots]
    elif p.steps > 0:
        cmd += ["--steps", str(p.steps)]
    if p.shift:
        cmd += ["--shift", p.shift]

    for lora in p.loras:
        if not lora.enabled or not lora.name:
            continue
        spec = f"{resolve('lora', lora.name)}:{_num(lora.strength)}"
        if lora.mode != "auto":
            spec += f":{lora.mode}"
        cmd += ["--lora", spec]
    if p.text_encoder:
        cmd += ["--text-encoder", resolve("text_encoder", p.text_encoder)]

    # second pass
    lt = p.latent
    if lt.mode != "off":
        spec = "none" if lt.mode == "same" else resolve("latent_upscaler", lt.model)
        if lt.mode == "split":
            total = total_steps(p)
            spec += f":{total - lt.s2}+{lt.s2}" if total else f":denoise={_num(lt.denoise)}"
        else:
            spec += f":denoise={_num(lt.denoise)}"
            if lt.steps:
                spec += f":steps={lt.steps}"
        if lt.sampler:
            spec += f":sampler={lt.sampler}"
        if lt.mode != "same":
            spec += f":size={p.width}x{p.height}"
        cmd += ["--latent-upscaler", spec]
    up = p.upscale
    if up.name and up.name != "off":
        spec = f"{up.name}:x{up.scale}"
        if up.quant and up.quant != "auto":
            spec += f":quant={up.quant}"
        cmd += ["--upscaler", spec]

    # performance
    if p.dit_quant:
        cmd += ["--quant", f"dit={p.dit_quant}"]
    if p.attn_quant:
        cmd += ["--quant", f"attn={p.attn_quant}"]
    if p.spark != "auto":
        cmd += ["--spark", p.spark]
    if p.step_cache and p.step_cache != "off":
        cmd += ["--step-cache", p.step_cache]
    if p.vram_budget and p.vram_budget != "auto":
        cmd += ["--vram-budget", p.vram_budget]
    if p.extra.strip():
        cmd += p.extra.split()

    # The HUD prints "step k/n" (progress) and a half-block picture (live preview).
    cmd += ["--preview", f"on:fps={PREVIEW_FPS}" if preview == "on" else preview, "--preview-scale", PREVIEW_SCALE,
            "--metadata", "embed", "-o", out_path]
    return cmd


def upscale_command(tela_exe: str, src: str, up: UpscaleSpec, out_path: str) -> list[str]:
    spec = f"{up.name}:x{up.scale}"
    if up.quant and up.quant != "auto":
        spec += f":quant={up.quant}"
    # Upscale-only runs draw no sampling picture worth showing (same as Tela WebUI).
    return [tela_exe, "render", "-i", src, "--upscaler", spec, "--preview", "off", "-o", out_path]


H3_VAE = "minimax_h3_video_vae_int8_convrot.safetensors"


def tela_env(model_roots: list[str], ffmpeg: str = "", video_codec: str = "", video_preset: str = "") -> dict[str, str]:
    env: dict[str, str] = {"TELA_PREVIEW_PROTO": "kitty"}   # real preview pictures next to the coloured blocks
    if model_roots:
        env["TELA_MODELS"] = model_roots[0]
    # tela looks into one more folder by itself, for the VAEs it loads by name: the one that has them.
    # Everything chosen in the form comes with its full path, whichever folder it is in.
    more = model_roots[1:]
    env["COMFYUI_MODELS"] = next((r for r in more if (Path(r) / "vae" / H3_VAE).is_file()), more[0]) if more else "off"
    if ffmpeg:
        env["TELA_FFMPEG"] = ffmpeg
        if (probe := Path(ffmpeg).with_name("ffprobe" + Path(ffmpeg).suffix)).is_file():
            env["TELA_FFPROBE"] = str(probe)
    if video_codec in ("auto", "h264_nvenc"):
        env["TELA_VIDEO_CODEC"] = video_codec
        if video_codec == "h264_nvenc" and video_preset:      # p1..p7 are names only NVENC knows
            env["TELA_VIDEO_PRESET"] = video_preset
    return env


# ---- log -> progress -----------------------------------------------------
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_STAGES = [
    (re.compile(r"^model checkpoint="), 0.02, "loading"),
    (re.compile(r"^text_encoder "), 0.10, "encoding"),
    (re.compile(r"^dit_load "), 0.25, "sampling"),
    (re.compile(r"^latent_upscaler "), 0.70, "upscaling"),
    (re.compile(r"^decode video_vae"), 0.85, "decoding"),
    (re.compile(r"^clip i=\d+/\d+ "), 1.00, "done"),
]
_STEP = re.compile(r"\bstep\s+(\d+)\s*/\s*(\d+)")
_DRAWN = re.compile(r"^interpolating (\d+)/(\d+)")          # scripts/rife_interp.py
_PART = re.compile(r"^part (\d+)/(\d+)$")                    # scripts/upscale_parts.py
_BLOCKS = re.compile(r"\bloading\b.*?\b(\d+)/(\d+) blocks")


def clean_line(line: str) -> tuple[str, bool]:
    """Strip colours and the HUD's half-block image. Returns (text, is_hud)."""
    text = _ANSI.sub("", line)
    hud = "▀" in text or "░▒▓█" in text
    text = text.lstrip("▀▄█ ").strip() if hud else text.strip()
    return text, hud


def parse_progress(line: str) -> tuple[float, str] | None:
    text, _ = clean_line(line)
    for rx, frac, stage in _STAGES:
        if rx.search(text):
            return frac, stage
    m = _DRAWN.search(text)
    if m:
        return int(m.group(1)) / max(1, int(m.group(2))), "interpolating"
    m = _STEP.search(text)
    if m and int(m.group(2)) > 0:
        return 0.25 + 0.55 * int(m.group(1)) / int(m.group(2)), "sampling"
    m = _BLOCKS.search(text)
    if m and int(m.group(2)) > 0:
        return 0.02 + 0.2 * int(m.group(1)) / int(m.group(2)), "loading"
    return None


def part_of(line: str) -> tuple[int, int] | None:
    """Which of several runs of tela within one job is starting."""
    m = _PART.match(line.strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def step_of(line: str) -> tuple[int, int] | None:
    m = _STEP.search(clean_line(line)[0])
    return (int(m.group(1)), int(m.group(2))) if m else None
