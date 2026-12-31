"""A clip in another shape, or with things in it taken out or replaced.

The part to be made is painted over in plain grey; the ReFrame LoRA has learned to fill exactly that. What H3 gets is this rough cut, twice (as the
video that is painted over and as <Video 1>), a mask of the grey part, and, when there is one, a finished picture of the first moment as <Picture 1>.
A shot keeps its own settings (rf_*); `as_inpaint` turns them into an ordinary repaint when it is rendered.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import subprocess
import time
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image, ImageFilter

from .compile_video import is_audio, is_video, parse_ref, seconds_to_frames, shown_size
from .continuity import TELA_TAGS, _h264, color_flags

LORA = "ReFrameVideo-H3-LoRA-v1.safetensors"
FILL, GRID, BAND, GROW = 128, 32, 24, 6              # grey; a cell of H3's picture grid; how far the repaint reaches into the kept picture; how far a brush stroke is widened
KEEP_DAYS = 14
VERSION = 4


class ReframeError(ValueError):
    pass


def is_reframe(p) -> bool:
    return (getattr(p, "video_submode", "") or "") == "reframe"


def regions(p) -> list[dict]:
    return [r for r in p.rf_regions if str(r.get("mask") or "").strip()] if p.rf_tool == "paint" else []


def missing(p) -> list[str]:
    return [] if not is_reframe(p) else [*([] if p.rf_src.strip() else ["rf_src"]), *(["rf_regions"] if p.rf_tool == "paint" and not regions(p) else [])]


# ---- where everything goes ---------------------------------------------------------------------------
def frame_size(aspect: str, short: int, w: int, h: int) -> tuple[int, int]:
    """The new picture on H3's grid; "source" keeps the clip's own shape."""
    a, b = (w, h) if ":" not in aspect else map(float, aspect.split(":"))
    snap = lambda v: max(256, round(v / GRID) * GRID)                                                  # noqa: E731
    s = snap(short or 768)
    return (snap(s * a / b), s) if a >= b else (s, snap(s * b / a))


def place(p, w: int, h: int) -> dict:
    """The clip inside the new picture. rf_scale 1: as large as it fits whole; rf_x, rf_y: 0 at the left / top edge, 1 at the right / bottom."""
    w, h = (w, h) if w and h else (16, 9)                                                              # nothing chosen yet
    W, H = frame_size(p.rf_aspect if p.rf_tool != "paint" else "source", p.rf_short, w, h)
    if p.rf_tool == "paint":
        return {"W": W, "H": H, "w": W, "h": H, "x": 0, "y": 0}
    k = min(W / w, H / h) * min(4.0, max(0.1, p.rf_scale or 1))
    cw, ch = (max(16, round(v * k / 2) * 2) for v in (w, h))
    cw, ch = (n if abs(v - n) <= 4 else v for v, n in ((cw, W), (ch, H)))                              # no sliver of one or two pixels
    even = lambda v: int(v / 2) * 2                                                                    # noqa: E731
    return {"W": W, "H": H, "w": cw, "h": ch, "x": even((W - cw) * min(1.0, max(0.0, p.rf_x))), "y": even((H - ch) * min(1.0, max(0.0, p.rf_y)))}


def _edges(upto: int) -> list[int]:
    """Where H3's groups of frames begin: 0, 1, 5, 9, 13 of every 17."""
    return [17 * j + x for j in range(upto // 17 + 2) for x in (0, 1, 5, 9, 13)]


def span(r: dict, frames: int) -> tuple[int, int]:
    """The frames [from, to) a painted part is open in: whole groups, so that no group is half painted over. Without times, all of them."""
    a = max(0.0, float(r.get("from") or 0)) * 24
    b = float(r["to"]) * 24 if r.get("to") not in (None, "") else frames
    es = _edges(frames)
    return max(e for e in es if e <= max(0, min(frames - 1, int(a + 1e-6)))), min(frames, min(e for e in es if e >= max(int(a) + 1, min(frames, int(-(-b // 1))))))


# ---- masks -------------------------------------------------------------------------------------------
def cells(hole: np.ndarray) -> np.ndarray:
    """White over every grid cell the hole and BAND pixels around it touch, black elsewhere, nothing between.
    Any grey in the mask, a soft or slanting edge too, makes tela denoise by degrees; in few steps that leaves dots and a band along the edge."""
    h, w = hole.shape
    wide = np.asarray(Image.fromarray((np.pad(hole, BAND, mode="edge") * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * BAND + 1))) > 0
    touched = wide[BAND:BAND + h, BAND:BAND + w].reshape(h // GRID, GRID, w // GRID, GRID).any(axis=(1, 3))
    return (np.kron(touched, np.ones((GRID, GRID))) * 255).astype(np.uint8)


def painted(path: str, W: int, H: int) -> np.ndarray:
    if not Path(path).is_file():
        raise ReframeError(f"file not found: {path}")
    im = Image.open(path).convert("L").resize((W, H), Image.Resampling.BILINEAR).point(lambda v: 255 if v > 96 else 0)
    return np.asarray(im.filter(ImageFilter.MaxFilter(2 * GROW + 1))) > 0


def _png(rgb: int, alpha: np.ndarray, path: Path) -> str:
    a = np.full((*alpha.shape, 4), rgb, np.uint8)
    a[..., 3] = alpha
    Image.fromarray(a, "RGBA").save(path)
    return str(path)


# ---- the rough cut -----------------------------------------------------------------------------------
def prepare(p, *, probe: Callable[[str], dict], ffmpeg: str, folder: Path) -> dict:
    """{base, mask, still, still_mask, at, size, frames, sound}. Made once for the same settings; `at`: the first frame with something to make."""
    if gone := missing(p):
        raise ReframeError(gone[0])
    src = parse_ref(p.rf_src)["path"]
    info = probe(src) or {}
    w, h = shown_size(info)
    if not w or not h or not is_video(src):
        raise ReframeError(f"file not found: {src}")
    start = max(0.0, p.rf_start or 0)
    left = int(max(0.0, float(info.get("duration") or 0) - start) * 24 + 1e-6)
    frames = min(seconds_to_frames(p.seconds), left) if left else seconds_to_frames(p.seconds)
    if frames < 5:
        raise ReframeError("rf_start")
    g = place(p, w, h)
    parts = [{"mask": parse_ref(str(r["mask"]))["path"], "span": span(r, frames)} for r in regions(p)]
    stamp = lambda f: [f, os.path.getmtime(f), os.path.getsize(f)] if os.path.isfile(f) else [f]      # noqa: E731
    key = hashlib.sha1(json.dumps([VERSION, stamp(src), start, frames, g, [[stamp(x["mask"]), x["span"]] for x in parts]]).encode()).hexdigest()[:20]
    folder.mkdir(parents=True, exist_ok=True)
    note = folder / f"{key}.json"
    try:
        old = json.loads(note.read_text(encoding="utf-8"))
        if all(os.path.isfile(old[k]) for k in ("base", "mask", "still", "still_mask")):
            for k in ("base", "mask", "still", "still_mask"):
                os.utime(old[k])
            os.utime(note)
            return old
    except (OSError, ValueError, KeyError):
        pass
    _sweep(folder)

    W, H, tag = g["W"], g["H"], f"{key}_{secrets.token_hex(2)}"
    if p.rf_tool != "paint":
        hole = np.ones((H, W), bool)
        hole[max(0, g["y"]):max(0, g["y"] + g["h"]), max(0, g["x"]):max(0, g["x"] + g["w"])] = False
        if not hole.any():
            raise ReframeError("rf_nothing")
        parts = [{"hole": hole, "span": (0, frames)}]
    else:
        for x in parts:
            x["hole"] = painted(x["mask"], W, H)
        parts = [x for x in parts if x["hole"].any()]
        if not parts:
            raise ReframeError("rf_regions")
    for i, x in enumerate(parts):
        x["open"] = cells(x["hole"])
        x["grey"] = _png(FILL, (x["hole"] * 255).astype(np.uint8), folder / f"{tag}_{i}g.png")
    always = all(x["span"] == (0, frames) for x in parts)

    base = folder / f"{tag}_base.mp4"
    k = {c: max(0, -g[c]) for c in "xy"}
    cw, ch = min(g["w"] - k["x"], W - max(0, g["x"])), min(g["h"] - k["y"], H - max(0, g["y"]))
    chain = (f"[0:v]fps=24,scale={g['w']}:{g['h']}:flags=lanczos,crop={cw}:{ch}:{k['x']}:{k['y']},pad={W}:{H}:{max(0, g['x'])}:{max(0, g['y'])}:color=0x808080,"
             f"setsar=1,format=yuv420p[v0]")
    chain += "".join(f";[v{i}][{i + 1}:v]overlay=0:0:enable='between(n,{x['span'][0]},{x['span'][1] - 1})'[v{i + 1}]" for i, x in enumerate(parts))
    sound = bool(info.get("has_audio"))
    seek = ["-ss", f"{start:.3f}"] if start else []
    _run([ffmpeg, "-v", "error", "-y", *seek, "-i", src, *(a for x in parts for a in ("-i", x["grey"])), "-filter_complex", chain, "-map", f"[v{len(parts)}]",
          *(["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k", "-af", "apad", "-t", f"{frames / 24:.6f}"] if sound else ["-an"]), "-frames:v", str(frames), *_h264(8, TELA_TAGS), str(base)])

    if always:
        mask = folder / f"{tag}_mask.png"
        Image.fromarray(np.maximum.reduce([x["open"] for x in parts])).save(mask)
    else:
        mask = folder / f"{tag}_mask.mp4"
        whites = [_png(255, x["open"], folder / f"{tag}_{i}w.png") for i, x in enumerate(parts)]
        chain = "[0:v]format=gbrp[v0]" + "".join(f";[v{i}][{i + 1}:v]overlay=0:0:format=gbrp:enable='between(n,{x['span'][0]},{x['span'][1] - 1})'[v{i + 1}]" for i, x in enumerate(parts))
        _run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=black:s={W}x{H}:r=24", *(a for f in whites for a in ("-i", f)), "-filter_complex", chain, "-map", f"[v{len(parts)}]",
              "-an", "-frames:v", str(frames), "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv444p", *color_flags(TELA_TAGS), str(mask)])
        for f in whites:
            Path(f).unlink(missing_ok=True)
    for x in parts:
        Path(x["grey"]).unlink(missing_ok=True)

    at = min(x["span"][0] for x in parts)
    still, still_mask = folder / f"{tag}_still.png", folder / f"{tag}_still_mask.png"
    _run([ffmpeg, "-v", "error", "-y", "-i", str(base), "-vf", f"select=eq(n\\,{at})", "-frames:v", "1", str(still)])
    Image.fromarray(np.maximum.reduce([x["open"] for x in parts if x["span"][0] <= at < x["span"][1]])).save(still_mask)
    out = {"base": str(base), "mask": str(mask), "still": str(still), "still_mask": str(still_mask), "at": at, "size": f"{W}x{H}", "frames": frames, "sound": sound}
    note.write_text(json.dumps(out), encoding="utf-8")
    return out


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=900)
    if r.returncode or not Path(cmd[-1]).is_file():
        raise ReframeError((r.stderr or b"").decode("utf-8", "replace").strip()[-400:] or "ffmpeg failed")


def _sweep(folder: Path) -> None:
    for f in folder.iterdir():
        try:
            if time.time() - f.stat().st_mtime > KEEP_DAYS * 86400:
                f.unlink()
        except OSError:
            pass


# ---- the words ---------------------------------------------------------------------------------------
COMPLETE = re.compile(r"^\s*(subject_definitions|summary|retention_analysis|detailed_description)\s*:", re.I | re.M)


def prompt(p, *, at: int = 0, sound: bool = True) -> str:
    """The user's text when it has H3's sections already; else those sections, with the text as what is to be seen."""
    said = " ".join(p.prompt.split())
    if COMPLETE.search(p.prompt):
        return p.prompt.strip()
    said = f" {said.rstrip('.')}." if said else ""
    pics = [x for x in p.ref_items if x.strip() and not is_video(x) and not is_audio(x)]
    first = bool(p.rf_first.strip())
    n = 1 + first
    moment = "first frame" if not at else f"frame at {at / 24:.1f}s"
    sound = sound and p.audio_mode in ("auto", "forced")
    if p.rf_tool != "paint":
        job, hole = "video outpainting", "the grey area around the picture in <Video 1>"
        does = "The picture of <Video 1> is continued into the grey area on every side where there is any, as if the camera had seen more of the same place"
        fills = "The surroundings run on across the old picture edge without a seam: the same place, perspective, light, focus, grain and camera movement. Things cut off by the edge are completed."
        new = "the continued surroundings"
    elif p.rf_act == "replace":
        job, hole = "video object replacement", "the grey area in <Video 1>"
        does = "Something new stands in the place of the grey area"
        fills = "It moves with the scene, has the scene's light, shadows, reflections, focus and grain, and is hidden by what passes in front of it."
        new = "what now stands there"
    else:
        job, hole = "video object removal", "the grey area in <Video 1>"
        does = "What was in the grey area is gone; the background that lies behind it is seen there"
        fills = "The background is whole and steady, with the scene's own light, texture, grain and camera movement. No trace, shadow or outline of the removed thing is left, and nothing new appears in its place."
        new = "the background behind the grey area"
    parts = {
        "subject_definitions": [
            "<Subject 1> is everything in <Video 1> outside the grey area: people, objects, background and camera movement.",
            f"<Subject 2> is {new}." if p.rf_act != "replace" or p.rf_tool != "paint" or not said else f"<Subject 2> is what now stands there:{said}",
            "<Video 1> is the source video for the target video edit; its flat grey area is empty and is to be filled.",
            first and f"<Picture 1> is the finished {moment} of the target video.",
            *(f"<Picture {i}> shows how {'<Subject 2>' if p.rf_act == 'replace' and p.rf_tool == 'paint' else 'the filled part'} looks." for i in range(n, n + len(pics))),
            sound and "<Audio 1> is the synchronized audio track of <Video 1> and is reused in the target video."],
        "summary": [f"[{job}{' + audio reuse' if sound else ''}] The target video is <Video 1> with {hole} filled. {does}. <Subject 1> stays as it is."],
        "retention_analysis": [
            "<Subject 1> (appears in [Shot 1]): fully_preserved - identity, position, movement, timing, colours and framing stay exactly as in <Video 1>.",
            first and f"<Picture 1> (appears in [Shot 1]): fully_preserved - the filled part looks as in <Picture 1> from the first to the last frame.",
            sound and "<Audio 1>: fully_copy - <Audio 1> is reused 1:1 as the target video's complete final audio track."],
        "detailed_description": [f"[Shot 1] The same shot as <Video 1>, with the same camera movement and timing.{said} {does}. {fills} No grey is left anywhere."],
        "overall_soundscape": ["The audio of <Audio 1> continues unchanged throughout the video." if sound else "Natural ambient sound matching the scene."],
        "non_diegetic_music": ["N/A"],
    }
    return "\n\n".join("\n".join([f"{name}:", *(x for x in lines if x)]) for name, lines in parts.items())


def still_prompt(p) -> str:
    """For the finished picture of the first moment, made by the picture model. It never sees the grey, and paints grey when told of it;
    given the clip's own picture as a reference it paints everything in it a second time."""
    said = " ".join(p.prompt.split()) if not COMPLETE.search(p.prompt) else ""
    said = f" {said.rstrip('.')}." if said else ""
    if p.rf_tool != "paint":
        return ("One scene, seen wide by a camera that takes in more of the same place on every side. One continuous photograph fills the whole frame from edge to edge, "
                f"without borders, bars or repeated things: place, perspective, light, focus and grain run on evenly, and things that were cut off are complete.{said}")
    if p.rf_act == "replace":
        return f"{said.strip() or 'Something that belongs in this scene stands there.'} It is part of the scene, with the same perspective, light, shadows, focus and grain as everything around it."
    return f"The empty background of this scene, whole and undisturbed, with the same light, texture, focus and grain as everything around it. Nothing and nobody stands there, there is no shadow or outline.{said}"


def plain_prompt(p) -> str:
    """Without a LoRA that knows what the grey is for, the model is not shown it: it copies the flat grey as a picture, as a pattern of dots.
    The kept part of the canvas and the finished first frame say what the place looks like."""
    if COMPLETE.search(p.prompt):
        return p.prompt.strip()
    pics = [x for x in p.ref_items if x.strip() and not is_video(x) and not is_audio(x)]
    first = bool(p.rf_first.strip())
    n = 1 + first
    what = "what stands there" if p.rf_tool == "paint" and p.rf_act == "replace" else "the place"
    return " ".join(x for x in (
        still_prompt(p), first and "The whole shot looks as in <Picture 1>, and everything in it goes on moving naturally with the scene and the camera.",
        *(f"<Picture {i}> shows how {what} looks." for i in range(n, n + len(pics)))) if x)


# ---- as a render -------------------------------------------------------------------------------------
def as_inpaint(p, *, probe: Callable[[str], dict], ffmpeg: str, folder: Path, resolve: Callable[[str, str], str]):
    """The shot as the repaint tela is asked for. Its own fields stay as they are in what is saved of it."""
    made = prepare(p, probe=probe, ffmpeg=ffmpeg, folder=folder)
    name = p.rf_lora or LORA
    rows = [x for x in p.extra_loras if str(x.get("file") or "").split("/")[-1] != name.split("/")[-1]]
    knows = name != "off" and bool(resolve("lora", name))
    shown = knows or "<Video 1>" in p.prompt                                         # the user's own text may speak of it
    if knows:
        rows = [*rows, {"file": name, "strength": float(p.rf_lora_strength), "mode": "branch", "enabled": True}]
    first = [f"{parse_ref(p.rf_first)['path']}:match"] if p.rf_first.strip() else []
    more = [x for x in p.ref_items if x.strip() and not is_video(x)]                 # tela takes one video here, and that is the rough cut
    return p.model_copy(update={
        "video_submode": "inpaint", "canvas_path": made["base"], "mask_path": made["mask"], "mask_invert": False, "mask_grow": 0, "mask_feather": 0, "diff_diffusion": "off", "facefix": False,
        "denoise": 1.0, "aspect": "auto", "size": "", "seconds": max(p.seconds, made["frames"] / 24), "extra_loras": rows, "ref_items": [*([made["base"]] if shown else []), *first, *more],
        "prompt": prompt(p, at=made["at"], sound=made["sound"]) if shown else plain_prompt(p)})
