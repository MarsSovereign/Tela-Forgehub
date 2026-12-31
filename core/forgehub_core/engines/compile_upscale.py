"""Standalone upscaling and frame interpolation, behaving like Tela WebUI.

  * RelayVSR / SeedVR2: `tela render -i <media> --upscaler <spec>`;
  * RefVSR 2K: an H3 render over the clip as canvas, with the RefVSR adapter LoRA and upsampler (ours, from the WebUI);
  * RIFE: our own interpolation script (RIFE 4.26, DirectML), to 48 or 60 fps or twice the rate.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from .compile_video import Ctx, Plan, budget_arg, is_video, preview_arg, split_args, upscaler_spec
from .params import UpscaleParams

PARTS_SCRIPT = str(Path(__file__).resolve().parents[1] / "scripts" / "upscale_parts.py")
RIFE_SCRIPT = str(Path(__file__).resolve().parents[1] / "scripts" / "rife_interp.py")


def out_ext(src: str) -> str:
    """A video comes out as mp4, whatever it was brought in as; a picture as png unless it is a jpg."""
    ext = Path(src).suffix.lower()
    return ".mp4" if is_video(src) else ext if ext in (".jpg", ".jpeg") else ".png"


def compile_upscale(p: UpscaleParams, ctx: Ctx, out: str, *, ffmpeg: str = "ffmpeg") -> Plan:
    choice = (p.upscaler or "relayvsr").strip()
    low = choice.lower()
    src = (p.input_path or "").strip()

    if low == "rife":
        fps = int(p.interp_fps or 60)
        crf = max(0, min(51, int(16 if p.crf is None else p.crf)))
        cmd = [sys.executable, RIFE_SCRIPT, "--ffmpeg", ffmpeg, *(["--times", "2"] if fps == 2 else ["--fps", str(fps if fps in (48, 60) else 60)]),
               "--crf", str(crf), src or "<input>", out]
        return Plan(cmd=cmd, prompt="", negative="", size="", output_size="", frames=0)

    if low == "refvsr":
        return _refvsr(p, ctx, out, src)

    if low in ("", "off", "none"):
        choice = "relayvsr"
    spec = upscaler_spec(ctx, choice, scale=p.scale, quant=p.quant, detail=p.detail, interval=p.interval,
                         color_fix=p.color_fix, batch=p.batch_size, overlap=p.overlap or 0, tile=p.tile,
                         tile_overlap=p.tile_overlap or 0, noise=p.noise or 0.0, seed=p.seed, standalone=True)
    cmd = [ctx.tela_exe, "render"]
    if ctx.gpu_device > 0 or ctx.gpu_count > 1:
        cmd += ["--device", str(max(0, ctx.gpu_device))]
    cmd += ["-i", src or "<input_media>", "--upscaler", spec or choice]
    budget = _budget(ctx)
    if budget:
        cmd += ["--vram-budget", budget]
    cmd += list(ctx.ram_flags)
    gl = _gpu_limit(p.gpu_limit or ctx.gpu_limit)
    if gl >= 10:
        cmd += ["--gpu-limit", f"{gl}%"]
    if is_video(src) or not src:
        crf = max(0, min(51, int(16 if p.crf is None else p.crf)))
        if crf != 16:
            cmd += ["--crf", str(crf)]
        if (p.pix_fmt or "yuv420p").strip().lower() == "yuv444p":
            cmd += ["--pix-fmt", "yuv444p"]
    cmd += split_args(p.extra_args)
    if "--preview" not in cmd:
        cmd += ["--preview", "off"]          # nothing worth previewing on an upscale (WebUI shows no window either)
    cmd += ["-o", out]
    if low.startswith("relayvsr") and is_video(src) and (sec := _part_seconds(p, ctx, src)):
        at = cmd.index("-i") + 1
        cmd = [*cmd[:at], "{in}", *cmd[at + 1:-1], "{out}"]
        cmd = [sys.executable, PARTS_SCRIPT, "--ffmpeg", ffmpeg, "--seconds", f"{sec:g}", "--overlap", str(max(0, min(24, int(p.part_overlap or 0)))),
               "--crf", str(max(0, min(51, int(16 if p.crf is None else p.crf)))), "--pix-fmt", (p.pix_fmt or "yuv420p").strip().lower(), src, out, "--", *cmd]
    return Plan(cmd=cmd, prompt="", negative="", size="", output_size="", frames=0)


def _part_seconds(p: UpscaleParams, ctx: Ctx, src: str) -> float:
    """How long the parts are, 0: in one go. Since tela 0.5.26 RelayVSR streams, so by itself only an older one gets parts."""
    mode = (p.parts or "auto").strip().lower()
    if mode == "custom":
        return max(5.0, min(300.0, float(p.part_sec or 30)))
    return 30.0 if mode == "auto" and ctx.tela_version < (0, 5, 26) and float((ctx.probe(src) or {}).get("duration") or 0) > 45 else 0.0


def _refvsr(p: UpscaleParams, ctx: Ctx, out: str, src: str) -> Plan:
    ckpt = ctx.resolve("checkpoint", p.refvsr_checkpoint) or p.refvsr_checkpoint or "<checkpoint>"
    name = re.split(r"[\\/]", ckpt)[-1].lower()
    dq = "nvfp4" if "nvfp4" in name else ("w4a8" if "int4" in name else ("bf16" if "bf16" in name else "int8"))
    cmd = [ctx.tela_exe, "render"]
    if ctx.gpu_device > 0 or ctx.gpu_count > 1:
        cmd += ["--device", str(max(0, ctx.gpu_device))]
    cmd += ["--checkpoint", ckpt, "--quant", f"dit={dq}"]
    vvae, avae = ctx.find("vae", "video_vae"), ctx.find("vae", "audio_vae")
    if vvae:
        cmd += ["--video-vae", vvae, "--video-vae-decode", vvae]
    if avae:
        cmd += ["--audio-vae", avae]
    adapter = ctx.find("lora", "refvsr_adapter") or "<adapter>"
    ups = ctx.find("latent_upscaler", "refvsr_upsampler") or "<upsampler>"
    spec = f"{ups}:x2"
    if int(p.refvsr_steps or 2) == 1:
        spec += ":steps=1"
    d = max(0.05, min(1.0, float(p.refvsr_denoise or 0.5)))
    if abs(d - 0.5) > 1e-6:
        spec += f":denoise={d:g}"
    cmd += ["--lora", f"{adapter}:1.0" + (":branch" if dq in ("w4a8", "nvfp4") else ""),
            "--latent-upscaler", spec, "--spark", "on", "--canvas", src or "<input_video>"]
    if (p.refvsr_ref or "").strip():
        cmd += ["--ref", p.refvsr_ref.strip()]
    budget = _budget(ctx)
    if budget:
        cmd += ["--vram-budget", budget]
    cmd += list(ctx.ram_flags)
    gl = _gpu_limit(p.gpu_limit or ctx.gpu_limit)
    if gl >= 10:
        cmd += ["--gpu-limit", f"{gl}%"]
    cmd += ["--seed", str(int(-1 if p.seed is None else p.seed))]
    crf = max(0, min(51, int(16 if p.crf is None else p.crf)))
    if crf != 16:
        cmd += ["--crf", str(crf)]
    cmd += split_args(p.extra_args)
    if "--preview" not in cmd:
        cmd += ["--preview", preview_arg(ctx.preview, ctx.preview_fps), "--preview-scale", ctx.preview_scale]
    cmd += ["--prompt", (p.refvsr_prompt or "").strip() or "<prompt>", "-o", out]
    return Plan(cmd=cmd, prompt=p.refvsr_prompt, negative="", size="", output_size="", frames=0)


def _budget(ctx: Ctx) -> str:
    return budget_arg(ctx.vram_budget_gb) if ctx.vram_budget_gb > 0 else ""


def _gpu_limit(v) -> int:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return 0
    return 0 if n <= 0 else max(10, min(100, n))
