"""Video parameters -> tela command, behaving like Tela WebUI's video compiler.

Field -> flag rules follow the WebUI and are checked by tests/test_parity.py.
What differs on purpose (Forgehub never decides for the user):
  * what the user set is passed, what is left on "auto" is not passed at all;
    no model, LoRA, sampler or step is ever picked or filled in here;
  * no LoRA means none: tela's default preset would attach one of its own;
  * a shot is one pass unless the user chose windows: tela never splits it by itself;
  * model files go in as absolute paths from our own scan;
  * no foolproof checks. missing_inputs() lists only what cannot be left out.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .continuity import Hold
from .extend import in_the_middle, spec as extend_spec
from .face_motion import acts, flags as face_flags
from .params import VideoParams, VideoShared
from . import windows as W

FPS = 24

# ---- tables (same numbers as the WebUI) -----------------------------------------------
VIDEO_SIZE_MAP: dict[str, dict[str, str]] = {
    "0.1": {"16:9": "416x256", "21:9": "480x224", "9:16": "256x416", "4:3": "384x288", "3:4": "288x384", "1:1": "320x320"},
    "0.38": {"16:9": "832x480", "21:9": "960x416", "9:16": "480x832", "4:3": "736x544", "3:4": "544x736", "1:1": "640x640"},
    "0.4": {"16:9": "864x480", "21:9": "992x416", "9:16": "480x864", "4:3": "736x576", "3:4": "576x736", "1:1": "640x640"},
    "0.5": {"16:9": "960x544", "21:9": "1120x480", "9:16": "544x960", "4:3": "832x640", "3:4": "640x832", "1:1": "736x736"},
    "0.57": {"16:9": "1024x576", "21:9": "1184x512", "9:16": "576x1024", "4:3": "896x672", "3:4": "672x896", "1:1": "768x768"},
    "0.7": {"16:9": "1152x640", "21:9": "1312x576", "9:16": "640x1152", "4:3": "992x736", "3:4": "736x992", "1:1": "864x864"},
    "0.98": {"16:9": "1344x768", "21:9": "1536x672", "9:16": "768x1344", "4:3": "1184x864", "3:4": "864x1184", "1:1": "1024x1024"},
    "1.5": {"16:9": "1664x928", "21:9": "1920x832", "9:16": "928x1664", "4:3": "1440x1088", "3:4": "1088x1440", "1:1": "1248x1248"},
    "2.0": {"16:9": "1920x1088", "21:9": "2208x960", "9:16": "1088x1920", "4:3": "1664x1248", "3:4": "1248x1664", "1:1": "1440x1440"},
}
FP16_VIDEO_VAE = "minimax_h3_video_vae_fp16.safetensors"
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".avi")
AUDIO_EXT = (".wav", ".mp3", ".m4a", ".flac", ".ogg")


@dataclass
class Ctx:
    """Everything outside the parameters that shapes the command."""
    tela_exe: str
    resolve: Callable[[str, str], str]          # (kind, name) -> absolute path or "" when unknown
    find: Callable[[str, str], str] = lambda kind, hint: ""   # (kind, substring) -> companion file of a chosen model
    preview: str = "on"                         # on (TAEH3 found) | linear
    preview_fps: int = 12
    preview_scale: str = "4"
    vram_budget_gb: float = 0.0                 # 0 = tela sizes itself from the free VRAM it measures
    gpu_device: int = 0
    gpu_count: int = 1
    text_quant: str = "auto"
    ram_flags: list[str] = field(default_factory=list)
    gpu_limit: int = 0                         # for shots that set none of their own
    plato_dirs: list[str] = field(default_factory=list)
    tela_version: tuple = (9,)
    probe: Callable[[str], dict] = lambda path: {}   # media info (width, height, nb_frames, duration, fps)


@dataclass
class Plan:
    cmd: list[str]
    prompt: str
    negative: str
    size: str                   # size passed to tela (stage 1 when the latent split is on)
    output_size: str
    frames: int
    post_cmd: list[str] = field(default_factory=list)   # stage 2 pixel upscale when chained
    stage2_out: str = ""


# ---- small helpers -------------------------------------------------------------------------
def align32(v: float) -> int:
    return max(256, int(round(v / 32.0)) * 32)


def seconds_to_frames(sec: float) -> int:
    s = max(0.5, float(sec))
    k = max(1, int(round((s * FPS - 5.0) / 17.0)))
    return 17 * k + 5


def parse_custom_size(raw: str, lo: int = 256, hi: int = 2560) -> str:
    m = re.match(r"^\s*(\d{2,5})\s*[x×*]\s*(\d{2,5})\s*$", str(raw or "").strip().lower())
    if not m:
        return ""
    top = max(lo, (hi // 32) * 32)
    w = min(top, max(lo, align32(max(lo, min(hi, int(m.group(1)))))))
    h = min(top, max(lo, align32(max(lo, min(hi, int(m.group(2)))))))
    return f"{w}x{h}"


def video_size(aspect: str, mp: str, size: str = "") -> str:
    key = (mp or "").strip().lower().replace("mp", "")
    asp = (aspect or "").strip()
    if asp.lower() == "custom" or key == "custom":
        return parse_custom_size(size) or VIDEO_SIZE_MAP["0.98"]["16:9"]
    if key in VIDEO_SIZE_MAP and asp in VIDEO_SIZE_MAP[key]:
        return VIDEO_SIZE_MAP[key][asp]
    return parse_custom_size(size) or VIDEO_SIZE_MAP["0.98"]["16:9"]


def nearest_aspect(w: int, h: int) -> str:
    r = w / max(1, h)
    for limit, name in ((2.05, "21:9"), (1.55, "16:9"), (1.15, "4:3")):
        if r >= limit:
            return name
    return "9:16" if r <= 0.65 else "3:4" if r <= 0.88 else "1:1"


def shown_size(info: dict) -> tuple[int, int]:
    """Width and height as the clip plays: a phone's clip lies on its side in the file."""
    w, h = int(info.get("width") or 0), int(info.get("height") or 0)
    return (h, w) if info.get("turned") else (w, h)


def follows_canvas(p) -> bool:
    return (p.aspect or "").strip().lower() == "auto" and (p.video_submode or "") == "inpaint"


def size_of(p, probe: Callable[[str], dict]) -> str:
    """The size a video renders in. "auto": going on from a clip, the clip's own shape at the chosen number of pixels; repainting, the canvas as it is."""
    if follows_canvas(p):
        w, h = shown_size(probe(p.canvas_path.strip()) or {}) if p.canvas_path.strip() else (0, 0)
        return f"{align32(w)}x{align32(h)}" if w and h else video_size("custom", "", p.size)
    if (p.aspect or "").strip().lower() == "auto" and (p.video_submode or "") == "extend":
        w, h = shown_size(probe(p.extend_clip) or {}) if p.extend_clip.strip() else (0, 0)
        if w and h:
            a, b = map(int, video_size(nearest_aspect(w, h), p.mp or "0.98").split("x"))
            x0, y0 = align32(math.sqrt(a * b * w / h)), align32(math.sqrt(a * b * h / w))

            def off(s: tuple[int, int]) -> float:                     # from the clip's shape, from the size asked for, and of the first pass from the second
                small, big = latent_split_sizes(p, f"{s[0]}x{s[1]}")
                first = _bent(same_shape(small, big), big) if big else 0
                return 10 * abs(math.log(s[0] * h / s[1] / w)) + abs(math.log(s[0] * s[1] / a / b)) + 30 * first
            x, y = min(((x, y) for x in range(max(128, x0 - 64), x0 + 65, 32) for y in range(max(128, y0 - 64), y0 + 65, 32)), key=off)
            return f"{x}x{y}"
    return video_size(p.aspect, p.mp, p.size)


def is_video(p: str) -> bool:
    return Path(parse_ref(p)["path"]).suffix.lower() in VIDEO_EXT


def is_audio(p: str) -> bool:
    return Path(parse_ref(p)["path"]).suffix.lower() in AUDIO_EXT


def parse_ref(raw: str) -> dict:
    """`<path>[:size|:match|:max|:512|:768|:1024][:w<spec>][:prompt]` in any order, keeping Windows drive letters."""
    rem, size, win, prompt_only = (raw or "").strip(), "", "", False
    while rem:
        low = rem.lower()
        if low.endswith(":prompt") and len(rem) > 7:
            prompt_only, rem = True, rem[:-7]
            continue
        if low.endswith(":match") and len(rem) > 6:
            size, rem = "match", rem[:-6]
            continue
        if low.endswith(":max") and len(rem) > 4:
            size, rem = "max", rem[:-4]
            continue
        m = re.search(r":(w[A-Za-z0-9,\-_]*)$", rem, re.I)
        if m and m.start() >= 1:
            win, rem = m.group(1).lower(), rem[:m.start()]
            continue
        m = re.search(r":(\d+x\d+|[0-9]+(?:\.[0-9]+)?mp|512|768|1024)$", rem, re.I)
        if m and m.start() >= 1:
            size, rem = m.group(1).lower(), rem[:m.start()]
            continue
        break
    return {"path": rem.strip(), "size": size, "win": win, "prompt_only": prompt_only}


def format_refs(items: list[str], ctx: Ctx, windows: bool = True) -> list[str]:
    out = []
    for it in items:
        r = parse_ref(it)
        if not r["path"]:
            continue
        spec = r["path"]
        if not is_audio(spec):
            size = r["size"]
            if size.isdigit():                      # short side in pixels, never enlarged; tela wants an area
                info = ctx.probe(spec) or {}
                w, h = int(info.get("width") or 0), int(info.get("height") or 0)
                k = min(1.0, int(size) / min(w, h)) if w and h else 0
                size = f"{w * h * k * k / 1048576:.3f}".rstrip("0").rstrip(".") + "mp" if k else ""
            spec += f":{size}" if size else ""
            spec += f":{r['win']}" if r["win"] and (windows or r["win"].startswith("w0")) else ""        # one pass is window 0
            spec += ":prompt" if r["prompt_only"] else ""
        out.append(spec)
    return out


def valid_knots(raw: str) -> str:
    parts = [p for p in re.split(r"[\s,，]+", (raw or "").strip()) if p]
    if len(parts) < 2:
        return ""
    try:
        vals = [float(p) for p in parts]
    except ValueError:
        return ""
    if any(v < 0 or v > 1 for v in vals) or any(b >= a for a, b in zip(vals, vals[1:])):
        return ""
    return ",".join(f"{v:g}" for v in vals)


def lora_spec(name: str, strength: float, mode: str, checkpoint: str = "") -> str:
    """mode auto: tela folds the LoRA in, which a 4-bit checkpoint does not allow."""
    s = float(1.0 if strength is None else strength)
    mode = (mode or "auto").strip().lower()
    if mode == "auto" and re.search(r"(?<![a-z0-9])(int4|w4a8|w4a4|nvfp4)(?![a-z0-9])", re.split(r"[\\/]", checkpoint)[-1].lower()):
        mode = "branch"
    return f"{name}:{s:g}:{mode}" if mode in ("fold", "branch", "ref") else f"{name}:{s:g}"


def lora_when(rows: Any) -> list[tuple[float, float, float | None]]:
    """The stretches of the noise a LoRA works in: (low, high, strength or None for the row's own). None at all: everywhere."""
    out = []
    for x in rows or []:
        try:
            lo, hi = sorted(min(1.0, max(0.0, float(x[k]))) for k in ("lo", "hi"))
            out.append((lo, hi, None if x.get("strength") is None else float(x["strength"])))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return out


def lora_blocks(text: Any) -> str:
    """Blocks as tela writes them: "0..41", "0,5..12"."""
    s = re.sub(r"\s*(?:\.{2,}|-|–|~)\s*", "..", re.sub(r"[，、;；]", ",", str(text or "").strip()))
    s = ",".join(x for x in re.split(r"[,\s]+", s) if x)
    if s and not re.fullmatch(r"\d+(\.\.\d+)?(,\d+(\.\.\d+)?)*", s):
        raise ValueError(f"lora_blocks:{text}")
    return s


def lora_specs(name: str, strength: float, mode: str, checkpoint: str = "", when: Any = None, blocks: Any = "", version: tuple = (9,), last: int = 49) -> list[str]:
    """One --lora for each stretch of the noise it works in. Only a LoRA kept beside the model can come and go, so there the way it is attached is given.
    Its parts outside the blocks (the text refiner) do not know of steps and tela stops at them: the blocks up to the `last` leave them out."""
    spans, on = lora_when(when), lora_blocks(blocks)
    if not spans and not on:
        return [lora_spec(name, strength, mode, checkpoint)]
    if version < (0, 6, 3):
        raise ValueError("tela_old:0.6.3")
    if not spans:
        return [lora_spec(name, strength, "branch" if (mode or "").strip().lower() == "ref" else mode, checkpoint) + f":blocks={on}"]
    return [f"{lora_spec(name, strength if own is None else own, 'branch')}:sigma={lo:g}..{hi:g}:blocks={on or f'0..{last}'}" for lo, hi, own in spans if (strength if own is None else own)]


def extra_loras(p: VideoParams, primary: str) -> list[dict]:
    """Legacy lora2 plus any number of extra rows, deduplicated, switched-off rows dropped."""
    out, seen = [], set()
    prim = (primary or "").strip().lower()
    if prim and prim not in ("none", "auto"):
        seen.add(prim)

    def push(item, fallback: float = 1.0):
        if isinstance(item, dict):
            if item.get("enabled") is False:
                return
            f = str(item.get("file") or item.get("lora") or item.get("name") or "").strip()
            s, m = item.get("strength", fallback), str(item.get("mode") or p.lora_mode or "auto").strip().lower()
        else:
            f, s, m = str(item or "").strip(), fallback, (p.lora_mode or "auto").strip().lower()
        if not f or f.lower() in ("none", "auto") or f.lower() in seen:
            return
        try:
            s = round(float(fallback if s is None else s), 3)
        except (TypeError, ValueError):
            s = fallback
        seen.add(f.lower())
        only = {k: item[k] for k in ("when", "blocks") if item.get(k)} if isinstance(item, dict) else {}
        out.append({"file": f, "strength": s, "mode": m if m in ("auto", "branch", "fold", "ref") else "auto", **only})

    if p.lora2 and p.lora2_enabled:
        push(p.lora2, p.lora2_strength)
    for it in p.extra_loras or []:
        push(it)
    if face := acts(p):
        push({"file": face.get("lora"), "strength": face.get("strength", 1)})
    return out


def latent_split_sizes(p: VideoParams, target: str) -> tuple[str, str]:
    """Stage 1 renders at output x ratio (sides rounded half-up to 32, at least 128). (stage-1, output)."""
    lu = (p.latent_upscaler or "off").strip().lower()
    m = re.fullmatch(r"(\d+)x(\d+)", (target or "").strip().lower())
    if lu in ("", "off", "none", "same_size") or not m or (p.latent_upscaler_size or "").strip():
        return target, ""
    r = min(0.95, max(0.25, float(p.latent_upscaler_ratio or 0.5)))
    w, h = int(m.group(1)), int(m.group(2))
    return f"{max(128, int(w * r / 32 + 0.5) * 32)}x{max(128, int(h * r / 32 + 0.5) * 32)}", f"{w}x{h}"


def _bent(one: str, other: str) -> float:
    """How far two sizes are from having one shape: 0.01 = 1 %."""
    (a, b), (w, h) = (tuple(map(int, x.split("x"))) for x in (one, other))
    return abs(math.log(a * h / b / w))


def same_shape(small: str, big: str) -> str:
    """A first-pass size near `small` with the shape of `big`. tela crops the held frames to each pass's size by itself, so with
    two shapes the picture jumps where the held frames end (832x448 -> 1376x768: 3 %)."""
    a, b = map(int, small.split("x"))
    near = [(x, y) for x in range(max(128, a - 160), a + 161, 32) for y in range(max(128, b - 160), b + 161, 32) if x * y <= a * b * 1.15]
    x, y = min(near, key=lambda s: 20 * _bent(f"{s[0]}x{s[1]}", big) + abs(math.log(s[0] * s[1] / a / b)))
    return f"{x}x{y}"


# ---- the second pass ---------------------------------------------------------------------------
# Steps on the small and on the large picture for a step count, as the WebUI divides them.
SPLITS = {2: (1, 1), 3: (2, 1), 4: (3, 1), 5: (3, 2), 6: (4, 2), 8: (6, 2), 15: (10, 5), 25: (17, 8)}


def splits(p: VideoShared) -> bool:
    return (p.latent_upscaler or "off").strip().lower() not in ("", "off", "none", "same_size") and (p.latent_upscaler_mode or "split").strip().lower() == "split"


def total_steps(p: VideoShared) -> int:
    """The step count, or the one the LoRA was made for when it is left at 0; 0 = cannot be told."""
    knots = valid_knots(p.knots)
    if knots:
        return len(knots.split(",")) - 1
    if int(p.steps or 0) > 0:
        return int(p.steps)
    names = [re.split(r"[\\/]", str(f or ""))[-1].lower() for f, on in ((p.lora, p.lora_enabled), (p.lora2, p.lora2_enabled), (getattr(p, "dwd_adapter", ""), True),
             *((x.get("file"), x.get("enabled", True)) for x in p.extra_loras)) if on]
    names = [n for n in names if n not in ("", "none", "auto")]
    if (p.sampler or "").lower() == "piflow" or any("anyflow2" in n or "dwd" in n for n in names):
        return 4
    for n in names:
        m = re.search(r"(?<![a-z0-9])(\d{1,2})[-_ ]?steps?(?![a-z0-9])", n)
        if m and 1 < int(m[1]) <= 16:
            return int(m[1])
    if any("lightx2v" in n for n in names) or "fasth3" in p.checkpoint.lower():
        return 8
    if any("pika" in n for n in names):
        return 6
    return 0 if names else 6                         # tela's own schedule when nothing is said


def split_steps(p: VideoShared) -> tuple[int, int] | None:
    s1, s2 = int(p.latent_upscaler_s1 or 0), int(p.latent_upscaler_s2 or 0)
    if s1 > 0 and s2 > 0:
        return s1, s2
    n = total_steps(p)
    if n < 2:
        return None
    if s2 > 0 or s1 > 0:
        return (n - s2, s2) if 0 < s2 < n else (s1, n - s1) if 0 < s1 < n else None
    high = max(1, round(n * .3))
    return SPLITS.get(n, (n - high, high))


def with_split(p):
    """tela wants both parts of a split, and a step count that is their sum."""
    if splits(p) and (s := split_steps(p)):
        return p.model_copy(update={"latent_upscaler_s1": s[0], "latent_upscaler_s2": s[1], "steps": int(p.steps or 0) or sum(s)})
    return p


def look(p, size: str) -> dict:
    """What a form shows beside its fields: the sizes on the way and the steps of the second pass."""
    lu = (getattr(p, "latent_upscaler", "") or "off").strip().lower()
    first, out = latent_split_sizes(p, size) if lu not in ("", "off", "none") else (size, "")
    up = (p.upscaler or "off").strip().lower()
    by = 1 if up in ("", "off", "none") else (4 if "x4" in up else 2) if "relay" in up else float(p.upscaler_scale or 2)
    w, h = map(int, size.split("x"))
    seen = {"first": first, "size": out or size, "final": f"{round(w * by)}x{round(h * by)}"}
    if lu in ("", "off", "none"):
        return seen | {"split": None, "refine": {"base": 0, "steps": 0}}
    base = total_steps(p) or 8
    return seen | {"split": split_steps(p) if splits(p) else None,
                   "refine": {"base": base, "steps": max(min(base, 4), math.ceil(base * float(p.latent_upscaler_denoise or .45) - 1e-9))}}


# ---- the compiler ----------------------------------------------------------------------------
def compile_video(p: VideoParams, ctx: Ctx, out: str, prompt_file: str = "", neg_file: str = "",
                  audio_resolved: str = "", hold: Hold | None = None, stop: str = "", go: dict | None = None) -> Plan:
    """stop: the render ends after p.stop_after steps; `out` shows the clip as it is by then, this file keeps what it can be gone on from.
    go: {latent, step} goes on from there; {latent, denoise} works that clip over instead."""
    submode = (p.video_submode or "standard").strip().lower()
    if submode not in ("standard", "multiref", "fl2va", "inpaint", "shots", "dub", "extend"):
        submode = "standard"
    dub = (p.dub_video or "").strip()
    is_dub = submode == "dub" or (bool(dub) and submode == "standard")
    if submode == "extend" and not hold and not in_the_middle(p):
        raise ValueError("going on from a clip needs hold_clip")
    if hold:                                         # neighbours replace these inputs
        p = p.model_copy(update={k: "" for k in hold.drop})
    p = with_split(p)

    size = size_of(p, ctx.probe)
    frames = seconds_to_frames(p.seconds)
    if is_dub and dub:
        info = ctx.probe(dub) or {}
        if info.get("width") and info.get("height"):
            size = f"{int(info['width'])}x{int(info['height'])}"
        n = int(info.get("nb_frames") or 0) or int(round(float(info.get("duration") or 0) * float(info.get("fps") or 24)))
        if n > 0:
            frames = n
    if hold:
        frames = hold.total
    out_size = ""
    if not is_dub:
        size, out_size = latent_split_sizes(p, size)
        if hold and out_size:
            size = same_shape(size, out_size)
    if stop:                                         # the first pass alone, at its own size
        p, out_size = p.model_copy(update={"stop_after": stops_at(p), "latent_upscaler": "off"}), ""

    items = [x.strip() for x in p.ref_items if x.strip()]
    # A shot that goes on from a clip takes its material the way one does that goes on from its neighbour.
    given = submode if submode != "extend" else "fl2va" if hold and p.last_frame.strip() else "multiref"
    img = [x for x in items if not is_video(x) and not is_audio(x)]
    vid = [x for x in items if is_video(x)]
    aud = [x for x in items if is_audio(x)]
    if given in ("multiref", "shots", "fl2va"):
        img, vid, aud = img[:9], vid[:16], aud[:16]
    elif submode == "inpaint":
        img = img[:6] or ([p.ref_image.strip()] if p.ref_image.strip() else [])
        vid, aud = vid[:1], aud[:1]
    elif submode == "standard":
        img, vid, aud = ([p.ref_image.strip()] if p.ref_image.strip() else []), [], []
    else:
        img, vid, aud = [], [], [x.strip() for x in p.dub_voices if x.strip()] if is_dub else []

    ckpt = ctx.resolve("checkpoint", p.checkpoint) or p.checkpoint
    dwd = (p.dwd_adapter or "").strip()
    dwd_path = (ctx.resolve("lora", dwd) or dwd) if dwd and dwd.lower() != "none" else ""

    knots = valid_knots(p.knots)

    # audio
    canvas = (p.canvas_path or "").strip()
    audio = p.audio_mode or "generate"
    if audio_resolved:
        audio = audio_resolved
    elif audio == "custom_file":
        audio = p.audio_file.strip()
    elif audio == "forced" and submode == "inpaint" and canvas:
        audio = canvas               # name the source: with a --ref video, "forced" would take that one's sound
    if p.audio_lock_start is not None and p.audio_lock_end is not None and audio not in ("generate", "none", "auto"):
        a, b = float(p.audio_lock_start), float(p.audio_lock_end)
        if a >= 0 and b > a:
            audio = f"{audio}:{a:g}s-{b:g}s"

    if hold and hold.audio:
        audio = hold.audio

    own_windows = "--window-frames" in (p.extra_args or "")
    windowed = W.on(p) and submode in W.MODES and not is_dub and not own_windows and frames > W.size(p)
    tokens, codec = ref_token_flags(p, ctx) if vid and given in ("multiref", "fl2va") and not windowed else ([], "")
    flags = [*model_flags(p, ctx, knots=knots, dwd="" if is_dub else dwd_path, codec=codec), *tokens]

    # inpaint: tela takes the length from the canvas unless a shorter one was asked for
    emit_frames = submode != "inpaint" and not is_dub
    if submode == "inpaint" and not is_dub and canvas:
        info = ctx.probe(canvas) or {}
        n = int(info.get("nb_frames") or 0) or int(round(float(info.get("duration") or 0) * float(info.get("fps") or 0)))
        if n >= 5 and frames < ((n - 5) // 17) * 17 + 5:
            emit_frames = True
    # A canvas that is followed needs no size: tela takes the canvas's. Only a small first pass has to know it.
    emit_size = (not is_dub and not (follows_canvas(p) and not out_size)) or ((p.aspect or "").lower() == "custom" and bool((p.size or "").strip()))

    cmd = [ctx.tela_exe, "render"]
    if ctx.gpu_device > 0 or ctx.gpu_count > 1:
        cmd += ["--device", str(max(0, ctx.gpu_device))]
    cmd += ["--checkpoint", ckpt, *flags]

    media: list[str] = W.flags(p) if windowed else []
    refs: list[str] = []
    if is_dub:
        media += ["--dub", dub or "<dub_video>"]
        refs = aud
    elif given == "fl2va":
        if p.first_frame.strip() and submode != "extend":
            media += ["--first-frame", p.first_frame.strip()]
        if p.last_frame.strip():
            media += ["--last-frame", p.last_frame.strip()]
        refs = img + vid + aud
    elif submode == "inpaint":
        media += ["--canvas", canvas or "<canvas_video>"]
        mask = _mask_spec(p)
        if mask:
            media += ["--mask", mask]
        media += ["--denoise", f"{float(0.85 if p.denoise is None else p.denoise):g}"]
        dd = (p.diff_diffusion or "auto").strip().lower()
        if dd in ("on", "off"):
            media += ["--diff-diffusion", dd]
        if p.facefix:
            media += ["--facefix", *facefix_size(p)]
        refs = img + vid + aud
    elif given == "multiref":
        refs = img + vid + aud
    elif submode == "standard":
        refs = img[:1]
    if submode == "extend" and not hold:
        media += ["--extend", extend_spec(p.extend_clip.strip(), p.extend_frames, p.extend_at, p.extend_no_audio, p.extend_soft)]
    own = seconds_to_frames(p.seconds) - 1
    mids = [(str(m["file"]).strip(), min(own, max(0, round(float(m.get("at") or 0) * 24)))) for m in p.mid_frames if str(m.get("file") or "").strip()] \
        if submode in ("standard", "multiref", "fl2va") or submode == "extend" and hold and hold.begin else []
    pinned = pins(p, refs, mids) if mids and not hold and not windowed and not own_windows and not acts(p) else None
    if pinned:                                       # one picture is reference and pin at once
        refs, at = pinned
        media += ["--pins", at]
    for r in format_refs([*refs, *(hold.refs if hold else [])], ctx, windowed or own_windows):
        media += ["--ref", r]
    if not pinned:
        for f, n in mids:
            media += ["--extend", f"{f}:at={n + (hold.begin if hold else 0)}:soft"]
    media += face_flags(p, hold.begin if hold else 0)
    if hold and hold.media:
        media += hold.media
    elif hold:
        media += ["--canvas", hold.canvas, "--mask", hold.mask, "--denoise", "1"]
    if go and go.get("denoise"):                     # the sound of the clip stays
        audio = ""
        media += ["--canvas", go["latent"], "--denoise", f"{float(go['denoise']):g}"]
    elif go:
        media += ["--canvas", go["latent"], "--resume-step", str(int(go["step"]))]

    return shared_tail(cmd, p, ctx, out, size=size if emit_size else "", out_size=out_size, frames=frames, emit_frames=emit_frames,
                       audio=audio, window=0 if is_dub or windowed else frames, media=media, is_dub=is_dub, stop=stop,
                       prompt=(p.prompt or "") if submode != "shots" or is_dub else None,
                       prompt_file=prompt_file, neg_file=neg_file, shown_size=size)


def can_stop(p: VideoParams, joined: bool = False) -> bool:
    """tela stops only a clip made in one pass from nothing, and only that can be gone on with."""
    on = lambda v: (v or "off").strip().lower() not in ("", "off", "none")  # noqa: E731
    return (p.video_submode or "standard") in ("standard", "multiref", "fl2va") and not joined and not any(map(on, (p.spectral, p.dwd_adapter))) \
        and not (W.on(p) and seconds_to_frames(p.seconds) > W.size(p)) and "--window-frames" not in (p.extra_args or "")


def stops_at(p: VideoParams, joined: bool = False) -> int:
    """After how many steps the render is to stop; 0 = it runs to the end."""
    k, n = int(p.stop_after or 0), total_steps(p)
    if splits(p) and (s := split_steps(p)):          # the rest of the steps belongs to the large picture
        k = min(k, s[0])
    return k if 0 < k and (not n or k < n) and can_stop(p, joined) else 0


def relay_block(p: VideoParams, joined: bool = False) -> str:
    """Why the two passes cannot follow each other here; "" = they can."""
    on = lambda v: (v or "off").strip().lower() not in ("", "off", "none")  # noqa: E731
    if joined:
        return "joined"
    if on(p.latent_upscaler):
        return "latent"
    if int(p.stop_after or 0) > 0:
        return "stop"
    if not can_stop(p):
        return "mode" if (p.video_submode or "standard") not in ("standard", "multiref", "fl2va") else "spectral" if on(p.spectral) else "dwd" if on(p.dwd_adapter) else "windows"
    return "" if total_steps(p) >= 2 else "steps"


def relay_step(p: VideoParams) -> int:
    n = total_steps(p)
    return min(n - 1, max(1, int(p.relay_at or 0) or round(n / 2)))


def brief(p: VideoParams, joined: bool = False) -> bool:
    """Is there a guide that only the first steps are to see? Where the steps cannot be divided, all of them see it."""
    return bool(p.brief_ref.strip()) and any(parse_ref(x)["path"] == p.brief_ref for x in p.ref_items) and not relay_block(p, joined)


def without_guide(p: VideoParams) -> VideoParams:
    """The same render as the later steps have it: without that video, and with nothing said about it. Other videos move up by one."""
    at = [parse_ref(x)["path"] for x in p.ref_items if is_video(parse_ref(x)["path"])].index(p.brief_ref) + 1
    gone = re.compile(rf"<Video {at}>|\bmannequins?\b|\bstaging guide\b")

    def line(x: str) -> str:
        left = [s for s in re.split(r"(?<=[.!?])\s+", x) if not gone.search(s)]
        return " ".join(left)
    text = "\n".join(y for x in p.prompt.split("\n") if (y := line(x)) or not x.strip())
    text = re.sub(r"<Video (\d+)>", lambda m: f"<Video {int(m[1]) - 1}>" if int(m[1]) > at else m[0], text)
    return p.model_copy(update={"prompt": text.strip(), "ref_items": [x for x in p.ref_items if parse_ref(x)["path"] != p.brief_ref], "brief_ref": ""})


def compile_relay(p: VideoParams, ctx: Ctx, out: str, *, later: dict | None = None, **kw) -> Plan:
    """Both passes walk the same steps with the same seed; what the first one leaves is a file that goes away afterwards.
    later: what the second pass has of its own beside that: {ref_items, prompt_file}, when a guide is only for the first steps."""
    n, k = total_steps(p), relay_step(p)
    if later and not p.relay:
        k = min(n - 1, max(1, int(p.brief_steps or 0) or round(n / 2)))
    p = p.model_copy(update={"steps": 0 if valid_knots(p.knots) else n})      # said, not left to each pass's LoRA
    latent = str(Path(out).with_name(f"{Path(out).stem}_relay_tmp.safetensors"))
    first = compile_video(p.model_copy(update={"stop_after": k}), ctx, out, stop=latent, **kw)
    i = first.cmd.index("--stop-preview")
    del first.cmd[i:i + 2]
    own: dict = {"cfg": p.cfg if p.relay_cfg is None else p.relay_cfg, "sampler": p.relay_sampler or p.sampler, "spark_mode": p.relay_spark or p.spark_mode} if p.relay else {}
    if later:
        own["ref_items"] = later["ref_items"]
        kw = {**kw, "prompt_file": later["prompt_file"]}
    if p.relay and p.relay_loras is not None:
        own |= {"lora": "none", "lora_when": [], "lora_blocks": "", "lora2": "", "extra_loras": p.relay_loras}
    second = compile_video(p.model_copy(update=own), ctx, out, go={"latent": latent, "step": k}, **kw)
    first.post_cmd, first.stage2_out, first.output_size = second.cmd, latent, second.output_size
    return first


# ---- a second pass by another model ----------------------------------------------------------
def other_refiner(p) -> bool:
    """tela refines with the model and LoRAs of the first pass (sfumato-ai/tela#427). With others the two are runs of their own, and the clip goes over as a latent file."""
    lu = (p.latent_upscaler or "off").strip().lower()
    return lu not in ("", "off", "none") and (lu == "same_size" or (p.latent_upscaler_mode or "").strip().lower() == "refine") and (
        bool(p.latent_upscaler_checkpoint.strip()) or p.latent_upscaler_loras is not None)


def refiner_block(p, joined: bool = False) -> str:
    """Why it has to be the first pass's model after all; "" = it can be another. A latent file takes no mask, so nothing can be held."""
    if joined:
        return "joined"
    if getattr(p, "video_submode", "standard") in ("inpaint", "reframe", "dub"):
        return "mask"
    frames = seconds_to_frames(p.seconds) if hasattr(p, "seconds") else 0
    return "windows" if W.on(p) and (not frames or frames > W.size(p)) or "--window-frames" in (p.extra_args or "") else ""


def takes_references(checkpoint: str) -> bool:
    name = re.split(r"[\\/]", checkpoint)[-1].lower()
    return "fl2va" not in name or "ref2va" in name or "hybrid" in name


def compile_refined(p, ctx: Ctx, out: str, first: Callable[..., Plan], *, frames: int = 0, refs: list[str] | None = None, prompt_file: str = "", neg_file: str = "") -> Plan:
    """first(params, out) -> the plan of the first pass. frames, refs: the clip and its references, when p is no VideoParams. The sound is the first pass's."""
    latent = str(Path(out).with_name(f"{Path(out).stem}_refine_tmp.safetensors"))
    same = p.latent_upscaler.strip().lower() == "same_size"
    one = first(p.model_copy(update={"upscaler": "off", **({"latent_upscaler": "off"} if same else {"latent_upscaler_mode": "upscale_only"})}), latent)
    q = p if isinstance(p, VideoParams) else VideoParams(**{k: v for k, v in p.model_dump().items() if k in VideoParams.model_fields}, seconds=frames / 24, ref_items=refs or [])
    own = {"checkpoint": p.latent_upscaler_checkpoint.strip() or p.checkpoint, "latent_upscaler": "off", "spectral": "off", "controlnet": "off", "control_media": "", "step_cache": "off", "knots": "", "shift": "", "dwd_adapter": "",
           "steps": int(p.latent_upscaler_steps or 0), "sampler": p.latent_upscaler_sampler.strip() or p.sampler, "aspect": "custom", "size": one.output_size, "audio_lock_start": None, "audio_lock_end": None}
    if p.latent_upscaler_checkpoint.strip():          # how it is stored is its own affair
        own["dit_quant"] = "auto"
    if p.latent_upscaler_loras is not None:
        own |= {"lora": "none", "lora2": "", "extra_loras": p.latent_upscaler_loras}
    if not takes_references(own["checkpoint"]):       # the clip as it is by then shows it all
        own |= {"ref_items": [], "refmods": [], "ref_tokens": "full", "ref_mask": "", "face_motion": {}}
    own |= {"video_submode": "multiref" if own.get("ref_items", q.ref_items) or own.get("refmods", q.refmods) else "standard", "first_frame": "", "last_frame": "", "mid_frames": []}
    denoise = float(p.latent_upscaler_denoise or .45)
    two = compile_video(q.model_copy(update=own), ctx, out, prompt_file=prompt_file, neg_file=neg_file, go={"latent": latent, "denoise": denoise if 0 < denoise <= 1 else .45})
    one.post_cmd, one.stage2_out = two.cmd, latent
    return one


def pins(p: VideoParams, refs: list[str], mids: list[tuple[str, int]]) -> tuple[list[str], str] | None:
    """(references, frame of each picture among them) with the pictures a shot passes through as references of their own, which holds
    them better than an anchor beside the references. None where tela takes no pins, or nothing is gained: a shot without references."""
    pics = [x for x in refs if not is_video(x) and not is_audio(x)]
    if any(parse_ref(x)["prompt_only"] for x in pics) or not (refs or (p.spectral or "off").strip().lower() not in ("", "off")):
        return None
    at: list[str] = ["none"] * len(pics)
    for f, n in mids:
        i = next((i for i, x in enumerate(pics) if at[i] == "none" and parse_ref(x)["path"] == f), -1)
        if i < 0:
            pics.append(f)
            at.append("none")
        at[i] = str(n)
    return ([*pics, *(x for x in refs if is_video(x) or is_audio(x))], ",".join(at)) if len(pics) <= 9 else None


CODEC_LORA = "codecopsd_minimax_h3_ref2va"


def ref_token_flags(p, ctx: Ctx) -> tuple[list[str], str]:
    """(flags, LoRA the codec tokens need) for a reference video."""
    tokens = (p.ref_tokens or "full").strip().lower()
    codec = tokens.startswith("codec") or getattr(p, "use_codecopsd", False)
    f = ["--ref-tokens", tokens if tokens.startswith("codec") else "codec"] if codec else ["--ref-tokens", tokens] if tokens.startswith("pcrg") else []
    if p.ref_mask.strip():
        f += ["--ref-mask", p.ref_mask.strip()]
    return f, (ctx.find("lora", CODEC_LORA) or f"{CODEC_LORA}.safetensors") if codec else ""


# ---- shared by every video command ---------------------------------------------------------
def model_flags(p, ctx: Ctx, *, knots: str, dwd: str = "", codec: str = "", still: bool = False) -> list[str]:
    # Switched-off LoRAs stay in the saved parameters but are not rendered.
    chosen = "none" if p.lora_enabled is False else (p.lora or "none")
    lora = "" if chosen in ("none", "auto") else (ctx.resolve("lora", chosen) or chosen)
    f = _quant_lora_sampling(p, ctx, lora, chosen, dwd, float(1.0 if p.cfg is None else p.cfg), knots, codec, still)
    if p.plato_key and p.plato_key.lower() != "none":
        f += ["--plato-key", ctx.resolve("plato_key", p.plato_key) or p.plato_key]
    return f


def shared_tail(cmd: list[str], p, ctx: Ctx, out: str, *, size: str, audio: str, window: int, out_size: str = "",
                frames: int = 0, emit_frames: bool = False, media: list[str] | None = None, is_dub: bool = False,
                prompt: str | None = "", prompt_file: str = "", neg_file: str = "", shown_size: str = "", stop: str = "") -> Plan:
    """Size, sound, encoding, inputs, second passes, guidance, preview, prompt and output: the end of the command."""
    if size:
        cmd += ["--size", size]
    if emit_frames:
        cmd += ["--frames", str(frames)]
    if audio and audio != "auto":
        cmd += ["--audio", audio]
    up_spec = "" if is_dub or stop else _upscaler_spec(p, ctx)
    lu_spec = "" if is_dub else _latent_spec(p, ctx, out_size)
    chained = bool(lu_spec and up_spec)
    if chained:                                      # nothing is lost on the way to the second run, which encodes as asked
        cmd += ["--crf", "0", "--pix-fmt", "yuv444p"]
    elif not is_dub or Path(out).suffix.lower() == ".mp4":
        cmd += ["--crf", str(max(0, min(51, int(16 if p.crf is None else p.crf)))), "--pix-fmt", p.pix_fmt if p.pix_fmt in ("yuv420p", "yuv444p") else "yuv420p"]
    cmd += ["--seed", str(p.seed)]
    negative = (p.prompt_neg or "").strip()
    if negative:
        cmd += ["--prompt-neg", f"@{neg_file}" if neg_file else negative]

    if window and _pin_single_pass(p):
        # tela splits a clip into windows by itself when it thinks one pass will not fit its VRAM budget.
        # A window as long as the clip is one pass. Windows are the user's choice (windows.py).
        cmd += ["--window-frames", str(window)]

    for rm in p.refmods or []:
        spec = _refmod_spec(rm, ctx)
        if spec:
            cmd += ["--refmod", spec]
    cmd += media or []

    extra_tokens = split_args(p.extra_args)

    post_cmd: list[str] = []
    if up_spec and not chained:
        cmd += ["--upscaler", up_spec]
    if lu_spec:
        cmd += ["--latent-upscaler", lu_spec]
    if not is_dub:
        cn = _controlnet_spec(p, ctx)
        if cn:
            cmd += ["--controlnet", cn[0], "--control", cn[1]]
    for d in p.dials or []:
        spec = _dial_spec(d, ctx)
        if spec:
            cmd += ["--dial", spec]

    g = (p.guidance or "").strip()
    if g and g.lower() not in ("off", "none", "linear"):
        cmd += ["--guidance", g]
    s = (p.slg or "").strip()
    if s and s.lower() not in ("off", "none"):
        cmd += ["--slg", s]
    if (p.refiner_residency or "auto").strip().lower() == "host":
        cmd += ["--refiner-residency", "host"]
    if (p.metadata_mode or "embed").strip().lower() in ("sidecar", "none"):
        cmd += ["--metadata", p.metadata_mode.strip().lower()]
    cmd += extra_tokens

    spec_mode = (p.spectral or "off").strip().lower()
    if spec_mode in ("on", "speed") and "--spectral" not in cmd:
        cmd += ["--spectral", spec_mode]
    if "--preview" not in cmd:
        cmd += ["--preview", preview_arg(ctx.preview, ctx.preview_fps), "--preview-scale", ctx.preview_scale]
    if prompt is not None:
        cmd += ["--prompt", f"@{prompt_file}" if prompt_file else prompt]

    stage2 = ""
    if chained:
        o = Path(out)
        stage2 = str(o.with_name(f"{o.stem}_stage2_tmp{o.suffix or '.mp4'}"))
        cmd += ["-o", stage2]
        post_cmd = upscale_run(p, ctx, stage2, up_spec)
        crf = max(0, min(51, int(p.crf)))
        if crf != 16:
            post_cmd += ["--crf", str(crf)]
        if p.pix_fmt == "yuv444p":
            post_cmd += ["--pix-fmt", "yuv444p"]
        post_cmd += ["--preview", "off", "-o", out]
    elif stop:
        cmd += ["--stop-after-step", str(p.stop_after), "--stop-preview", out, "-o", stop]
    else:
        cmd += ["-o", out]
    return Plan(cmd=cmd, prompt=prompt or "", negative=negative, size=size or shown_size, output_size=out_size or size or shown_size,
                frames=frames, post_cmd=post_cmd, stage2_out=stage2)


def upscale_run(p, ctx: Ctx, src: str, spec: str) -> list[str]:
    """The upscale as a run of its own, within the same limits as the render: tela takes no pixel upscaler next to a second pass."""
    cmd = [ctx.tela_exe, "render"]
    if ctx.gpu_device > 0 or ctx.gpu_count > 1:
        cmd += ["--device", str(max(0, ctx.gpu_device))]
    cmd += ["-i", src, "--upscaler", spec]
    if (gl := _gpu_limit(p.gpu_limit or ctx.gpu_limit)) >= 10:
        cmd += ["--gpu-limit", f"{gl}%"]
    if ctx.vram_budget_gb > 0:
        cmd += ["--vram-budget", budget_arg(ctx.vram_budget_gb)]
    return cmd + list(ctx.ram_flags)


# ---- parts ---------------------------------------------------------------------------------
def _gpu_limit(v) -> int:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return 0
    return 0 if n <= 0 else max(10, min(100, n))


def _pin_single_pass(p) -> bool:
    """tela refuses --window-frames next to these, and with them it never splits silently: it stops with an error."""
    on = lambda v: (v or "off").strip().lower() not in ("", "off", "none")  # noqa: E731
    split = on(p.latent_upscaler) and p.latent_upscaler != "same_size" and (p.latent_upscaler_mode or "split") == "split"
    return not (split or on(p.spectral) or on(p.controlnet) or (p.control_media or "").strip()
                or "--window-frames" in (p.extra_args or ""))


def _quant_lora_sampling(p: VideoParams, ctx: Ctx, lora: str, lora_in: str, dwd: str, cfg_val: float,
                         knots: str, codec: str = "", still: bool = False) -> list[str]:
    f: list[str] = []

    def quant(part: str, value: str) -> None:
        v = (value or "auto").strip().lower()
        if v not in ("", "auto"):
            f.extend(["--quant", f"{part}={'w4a8' if part == 'dit' and v == 'int4' else v}"])   # int4: the WebUI's name

    def choice(flag: str, value: str) -> None:
        v = (value or "auto").strip().lower()
        if v not in ("", "auto"):
            f.extend([flag, v])

    quant("dit", p.dit_quant)
    te = (p.text_encoder or "").strip()
    if te and te != "auto":
        f += ["--text-encoder", ctx.resolve("text_encoder", te) or te]
    if not still:
        if (p.vae_dec_quant or "").strip().lower() == "fp16":     # fp16 decoding needs its own VAE file
            f += ["--video-vae-decode", ctx.find("vae", "video_vae_fp16") or FP16_VIDEO_VAE]
        quant("vae-video-enc", p.vae_enc_quant)
        quant("vae-video-dec", p.vae_dec_quant)
    quant("attn", p.attn_quant)
    quant("text", ctx.text_quant)
    gl = _gpu_limit(p.gpu_limit or ctx.gpu_limit)
    if gl >= 10:
        f += ["--gpu-limit", f"{gl}%"]
    choice("--cuda-graph", p.cuda_graph)
    choice("--ref-vlm-drop", p.ref_vlm_drop)
    if (p.ref_cache or "off").strip().lower() != "off":
        f += ["--ref-cache", p.ref_cache.strip().lower()]
    if ctx.vram_budget_gb > 0:
        f += ["--vram-budget", budget_arg(ctx.vram_budget_gb)]
    f += list(ctx.ram_flags)

    # Spark: tela's own default is off, the form's is on; "auto" in old WebUI records meant on.
    if (p.spark_mode or "on").strip().lower() == "off":
        f += [] if still else ["--spark", "off"]
    else:
        f += ["--spark", "on"]
        for flag, v in (("--spark-tau", p.spark_tau), ("--spark-warmup", p.spark_warmup),
                        ("--spark-min-rows", p.spark_min_rows), ("--spark-topk", getattr(p, "spark_topk", None))):
            if v is not None:
                f += [flag, f"{v:g}"]
        if (p.spark_reblock_reuse or "on").strip().lower() == "off":
            f += ["--spark-reblock-reuse", "off"]
    if (p.step_cache or "off").strip().lower() != "off":
        f += ["--step-cache", p.step_cache.strip().lower()]
        if p.step_cache_thresh is not None:
            f += ["--step-cache-thresh", f"{float(p.step_cache_thresh):g}"]
        if p.step_cache_alpha is not None and "taylor" in p.step_cache:
            f += ["--step-cache-alpha", f"{float(p.step_cache_alpha):g}"]

    specs = lora_specs(lora.replace("\\", "/"), p.lora_strength, p.lora_mode, p.checkpoint, p.lora_when, p.lora_blocks, ctx.tela_version) if lora else []
    for ex in extra_loras(p, lora_in):
        path = (ctx.resolve("lora", ex["file"]) or ex["file"]).replace("\\", "/")
        specs += lora_specs(path, ex["strength"], ex["mode"], p.checkpoint, ex.get("when"), ex.get("blocks"), ctx.tela_version)
    if codec:
        specs.append(f"{codec}:1:ref".replace("\\", "/"))
    for spec in specs or ["none"]:
        f += ["--lora", spec]
    if dwd:
        f += ["--dwd-adapter", dwd]

    if "unipc" in (p.sampler, (p.latent_upscaler_sampler or "").strip().lower()) and ctx.tela_version < (0, 6, 4):
        raise ValueError("tela_old:0.6.4")
    choice("--sampler", p.sampler)
    f += ["--cfg", f"{cfg_val:g}"]
    shift = (p.shift or "").strip()
    if shift:
        f += ["--shift", shift if "/" in shift else f"{shift}/3"]
    if knots:
        f += ["--knots", knots]
    elif p.steps and int(p.steps) > 0:
        f += ["--steps", str(int(p.steps))]
    return f


def budget_arg(gb: float) -> str:
    return f"{int(round(gb))}gb" if abs(gb - round(gb)) < 0.05 else f"{int(gb * 1024)}mb"


def preview_arg(mode: str, fps: int) -> str:
    """Only TAEH3 ("on") takes a rate; next to "linear" tela refuses it and does not render at all."""
    return f"on:fps={fps}" if mode == "on" else mode


def split_args(text: str) -> list[str]:
    """Extra flags as typed: spaces separate, double quotes keep a path with spaces together."""
    return [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', text or "")]


def missing_inputs(p: VideoParams) -> list[str]:
    """Fields that must be filled before this shot can render. Nothing else is checked."""
    on = lambda v: (v or "off").strip().lower() not in ("", "off", "none")  # noqa: E731
    sub = (p.video_submode or "standard").strip().lower()
    out = []
    if (p.checkpoint or "").strip().lower() in ("", "auto"):
        out.append("checkpoint")
    if not (p.prompt or "").strip() and not (sub == "reframe" and (p.rf_tool != "paint" or p.rf_act != "replace")):      # more of the same place, or something gone: that is said already
        out.append("prompt")
    if float(p.cfg or 1) > 1 and not (p.prompt_neg or "").strip():
        out.append("prompt_neg")
    if sub == "fl2va" and not (p.first_frame.strip() or p.last_frame.strip()):
        out.append("first_frame")
    if sub == "multiref" and not any(x.strip() for x in p.ref_items) and not p.refmods and not acts(p):
        out.append("ref_items")
    if sub == "inpaint" and not p.canvas_path.strip():
        out.append("canvas_path")
    if sub == "dub" and not p.dub_video.strip():
        out.append("dub_video")
    if sub == "extend" and not p.extend_clip.strip():
        out.append("extend_clip")
    if p.facefix and sub == "inpaint" and not p.mask_path.strip():
        out.append("mask_path")
    if p.audio_mode == "custom_file" and not p.audio_file.strip():
        out.append("audio_file")
    if on(p.controlnet) and not p.control_media.strip():
        out.append("control_media")
    if splits(p) and split_steps(p) is None:
        out.append("steps")
    return out


def facefix_size(p) -> list[str]:
    """--size is the whole canvas here; --megapixels is the part around the face."""
    return ["--megapixels", f"{float(p.facefix_mp):g}"] if p.facefix_mp and p.facefix_mp > 0 else []


def _mask_spec(p: VideoParams) -> str:
    m = (p.mask_path or "").strip()
    if not m:
        return ""
    if p.mask_invert:
        m += ":invert"
    if int(p.mask_grow or 0) > 0:
        m += f":grow={int(p.mask_grow)}"
    if int(p.mask_feather or 0) > 0:
        m += f":feather={int(p.mask_feather)}"
    return m


def _refmod_spec(rm, ctx: Ctx) -> str:
    if isinstance(rm, dict):
        name = str(rm.get("file") or rm.get("name") or "").strip()
        st = rm.get("strength")
    else:
        name, st = str(rm or "").strip(), None
    if not name:
        return ""
    path = (ctx.resolve("refmod", name) or name).replace("\\", "/")
    if isinstance(rm, dict) and (n := min(10, int(rm.get("copies") or 1))) > 1:
        return f"{path}:{float(1 if st is None else st):g}:{n}"
    return f"{path}:{float(st):g}" if st is not None and abs(float(st) - 1.0) > 1e-4 else path


def _upscaler_spec(p, ctx: Ctx) -> str:
    return upscaler_spec(ctx, p.upscaler, scale=p.upscaler_scale, quant=p.upscaler_quant, detail=p.upscaler_detail,
                         interval=p.upscaler_interval, color_fix=p.upscaler_color_fix, tile=p.upscaler_tile)


def upscaler_spec(ctx: Ctx, raw: str, *, scale: float = 2.0, quant: str = "int8", detail: float = 1.0,
                  interval: int = 15, color_fix: str = "lab", batch: int = 0, overlap: int = 2, tile: int = 0,
                  tile_overlap: int = 64, noise: float = 1.0, seed: int = -1, standalone: bool = False) -> str:
    """`--upscaler` value: the file, scale, quant, its VAE, then only the options that differ from tela's defaults."""
    raw = (raw or "off").strip()
    low = raw.lower()
    if not raw or low in ("off", "none"):
        return ""
    relay = "relayvsr" in low
    x4 = relay and ("x4" in low or float(scale or 2) >= 4)
    name = "relayvsr-x4" if x4 else ("relayvsr" if relay else ("seedvr2" if low in ("seedvr2", "seedvr2-3b") else low))
    base = ctx.resolve("pixel_upscaler", name) or ctx.resolve("pixel_upscaler", raw) or (name if relay else raw)
    parts = [base.replace("\\", "/")]
    sc = float(scale or 2.0)
    if not relay and 0 < sc <= 8 and abs(sc - 2.0) > 1e-3:
        parts.append(f"x{sc:g}")
    if (quant or "int8").strip().lower() == "bf16" and "int8" not in base.lower():
        parts.append("quant=bf16")
    vae = ctx.find("upscaler_vae", "relayvsr_flash_vae_x4" if x4 else ("relayvsr_flash_vae_x2" if relay else "seedvr2_ema"))
    if vae:
        parts.append(f"vae={vae.replace(chr(92), '/')}")
    if relay:
        det = max(0.0, min(1.0, float(1.0 if detail is None else detail)))
        if abs(det - 1.0) > 1e-3:
            parts.append(f"detail={det:g}")
        iv = int(15 if interval is None else interval)
        if iv >= 1 and iv != 15:
            parts.append(f"interval={iv}")
    else:
        cf = (color_fix or "lab").strip().lower()
        if cf in ("wavelet", "adain", "off"):
            parts.append(f"color-fix={cf}")
        if int(batch or 0) > 0:
            bv = max(1, int(batch))
            if (bv - 1) % 4:
                bv = ((bv - 1) // 4 + 1) * 4 + 1
            parts.append(f"batch={bv}")
        ov = int(2 if overlap is None else overlap)
        if ov != 2:
            parts.append(f"overlap={max(0, ov)}")
        t = int(tile or 0)
        if t:
            if t < 64 or t % 16:
                t = max(64, ((max(1, t) + 15) // 16) * 16)
            parts.append(f"tile={t}")
            to = int(64 if tile_overlap is None else tile_overlap)
            if to < 0 or to % 8:
                to = max(0, (to // 8) * 8)
            parts.append(f"tile-overlap={to}")
        ns = float(1.0 if noise is None else noise)
        if abs(ns - 1.0) > 1e-3:
            parts.append(f"noise={max(0.0, min(2.0, ns)):g}")
    if standalone and not relay and int(-1 if seed is None else seed) >= 0:
        parts.append(f"seed={int(seed)}")
    return ":".join(parts)


def _latent_spec(p, ctx: Ctx, out_size: str) -> str:
    raw = (p.latent_upscaler or "off").strip()
    low = raw.lower()
    if not raw or low in ("off", "none"):
        return ""
    same = low == "same_size"
    mode = "refine" if same else (p.latent_upscaler_mode or "split").strip().lower()
    mode = "refine" if mode == "denoise" else (mode if mode in ("split", "refine", "upscale_only") else "split")
    if same:
        base = "none"
    else:
        hint = "lms" if low in ("lms_v01", "lms-v01", "lms") else ("3d_conv" if low in ("3d_conv_v1", "3dconv_v1", "3d-conv-v1", "auto", "default", "3dconv", "3d-conv") else "")
        base = ((ctx.find("latent_upscaler", hint) if hint else ctx.resolve("latent_upscaler", raw)) or raw).replace("\\", "/")
    parts = [base]
    if mode == "split":
        steps = split_steps(p)
        if steps:
            parts.append(f"{steps[0]}+{steps[1]}")
        if p.latent_upscaler_split_sigma is not None and 0 < float(p.latent_upscaler_split_sigma) < 1:
            parts.append(f"split={float(p.latent_upscaler_split_sigma):g}")
    elif mode == "refine":
        dn = float(0.45 if p.latent_upscaler_denoise is None else p.latent_upscaler_denoise)
        if not (0 < dn <= 1):
            dn = 0.45
        parts.append(f"denoise={dn:g}")
        if int(p.latent_upscaler_steps or 0) > 0:
            parts.append(f"steps={int(p.latent_upscaler_steps)}")
    smp = (p.latent_upscaler_sampler or "").strip().lower()
    if smp and smp != "auto" and mode != "upscale_only":
        parts.append(f"sampler={smp}")
    size = out_size or (p.latent_upscaler_size or "").strip().lower()
    if not same:
        if size and re.fullmatch(r"\d+x\d+", size):
            parts.append(f"size={size}")
        else:
            sc = float(p.latent_upscaler_scale or 2.0)
            if 1.0 < sc <= 4.0 and abs(sc - 2.0) > 1e-3:
                parts.append(f"x{sc:g}")
    return ":".join(parts)


def _controlnet_spec(p, ctx: Ctx) -> tuple[str, str] | None:
    raw = (p.controlnet or "off").strip()
    low = raw.lower()
    media = (p.control_media or "").strip()
    if low in ("", "off", "none") and not media:
        return None
    if low in ("", "off", "none", "auto", "default", "union", "union-v2"):
        tok = ctx.find("controlnet", "union") or "auto"
    else:
        tok = ctx.resolve("controlnet", raw) or raw
    tok = tok.replace("\\", "/")
    st = float(1.0 if p.controlnet_strength is None else p.controlnet_strength)
    s0 = float(0.0 if p.controlnet_start is None else p.controlnet_start)
    s1 = float(1.0 if p.controlnet_end is None else p.controlnet_end)
    if not (0 < st <= 2):
        st = 1.0
    if not (0 <= s0 <= s1 <= 1):
        s0, s1 = 0.0, 1.0
    if abs(s0) > 1e-4 or abs(s1 - 1) > 1e-4:
        spec = f"{tok}:{st:g}:{s0:g}:{s1:g}"
    elif abs(st - 1) > 1e-4:
        spec = f"{tok}:{st:g}"
    else:
        spec = tok
    return spec, media or "<control_media>"


def _dial_spec(item, ctx: Ctx) -> str:
    hold, strength = False, 1.0
    if isinstance(item, dict):
        name = str(item.get("file") or item.get("name") or item.get("path") or "").strip()
        try:
            strength = float(item.get("strength", 1.0) if item.get("strength") is not None else 1.0)
        except (TypeError, ValueError):
            strength = 1.0
        hold = bool(item.get("hold", False))
    else:
        s = str(item or "").strip()
        if not s:
            return ""
        head = s[2:] if (len(s) >= 2 and s[1] == ":" and s[0].isalpha()) else s
        bits = head.split(":")
        name = (s[:2] + bits[0]) if head is not s else bits[0]
        for b in bits[1:]:
            b = b.strip().lower()
            if b == "hold":
                hold = True
            elif b:
                try:
                    strength = float(b)
                except ValueError:
                    pass
    if not name or name.lower() in ("off", "none"):
        return ""
    spec = (ctx.resolve("dial", name) or name).replace("\\", "/")
    if hold or abs(strength - 1.0) > 1e-4:
        spec += f":{strength:g}"
    if hold:
        spec += ":hold"
    return spec
