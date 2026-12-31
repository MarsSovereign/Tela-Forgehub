"""Shots that hang on other shots: the canvas, mask and sound lock of a continuation, a Before, a bridge or a redone moment.

Ported from our Tela WebUI multi-segment code. The recipe, measured on tela 0.5.20-0.5.26: the frames taken from a
neighbour sit at the start (or end) of a canvas as long as the clip, black in the mask (kept), the rest white (drawn
anew), `--denoise 1.0`; the kept frames come back at about 45 dB and their sound is locked with `--audio
<canvas>:<from>-<to>`. The locked frames belong to the neighbour, so they are cut off the finished clip.

Everything here only builds ffmpeg commands; the render queue runs them before and after tela.
"""
from __future__ import annotations

import secrets
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FPS = 24
CARRY = (5, 22, 39, 56)


class ContinuityError(ValueError):
    """code: why the shot cannot hang on its neighbour (the UI words it)."""

    def __init__(self, code: str, **info):
        super().__init__(code)
        self.code, self.info = code, info


@dataclass
class Source:
    """The frames a shot starts from or lands on: `count` frames of a clip from frame `start`."""
    path: str
    start: int
    count: int
    info: dict                       # media info of the clip
    redraw: float = 0.0              # 0 = kept as is; above 0 those frames are partly redrawn too


@dataclass
class Hold:
    """What ties one render to other clips."""
    canvas: str
    mask: str
    audio: str                       # value of tela's --audio
    total: int                       # frames tela renders
    pre: list[list[str]] = field(default_factory=list)
    post: list[list[str]] = field(default_factory=list)
    temp: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)       # extra references, after the shot's own
    begin: int = 0                                      # the shot's own first frame in what tela renders
    drop: tuple[str, ...] = ()                          # inputs the neighbours replace: first_frame / last_frame
    media: list[str] = field(default_factory=list)      # instead of a canvas: tela's own options
    lead: str = ""                                      # the frames taken over, as this render shows them: for an overlapping cut


def snap_carry(n) -> int:
    """0 = not joined; else the nearest 17k+5."""
    try:
        v = int(n or 0)
    except (TypeError, ValueError):
        return 0
    return 0 if v <= 0 else 5 if v <= 5 else 17 * max(0, round((v - 5) / 17)) + 5


def grid_total(new: int, *locked: int) -> int:
    """The smallest 17k+5 length that holds the locked frames and every new one."""
    return 17 * -(-(sum(locked) + new - 5) // 17) + 5


def clip_frames(info: dict) -> int:
    """Length in 24 fps frames; a clip interpolated to 48 or 60 fps counts as it plays."""
    fps = float(info.get("fps") or FPS)
    n = int(info.get("nb_frames") or 0)
    if n and abs(fps - FPS) < 0.02:
        return n
    return int(round(float(info.get("duration") or 0) * FPS)) or n


def color_flags(info: dict) -> list[str]:
    """Keeps a clip's colour tags on a re-encode. Untagged, players and tela itself may read it as BT.601 and every seam shifts."""
    v = {k: str(info.get(k) or "") for k in ("color_space", "color_primaries", "color_transfer", "color_range")}
    v = {k: x for k, x in v.items() if x and x != "unknown"}
    out: list[str] = []
    for key, flag in (("color_space", "-colorspace"), ("color_primaries", "-color_primaries"),
                      ("color_transfer", "-color_trc"), ("color_range", "-color_range")):
        if key in v:
            out += [flag, v[key]]
    # raw input loses primaries and transfer unless x264 writes them itself
    x264 = [f"{n}={v[k]}" for k, n in (("color_primaries", "colorprim"), ("color_transfer", "transfer"), ("color_space", "colormatrix")) if k in v]
    return out + (["-x264-params", ":".join(x264)] if x264 else [])


def raw_tags(info: dict) -> list[str]:
    """The same tags for a raw input: without them ffmpeg takes it for something else than the output and converts the colours."""
    flags = color_flags(info)
    return flags[:flags.index("-x264-params")] if "-x264-params" in flags else flags


def _h264(crf: int, info: dict) -> list[str]:
    return ["-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p", *color_flags(info)]


def _at24(info: dict) -> str:
    return "" if abs(float(info.get("fps") or FPS) - FPS) < 0.02 else f"fps={FPS},"


def _ms(frames: int) -> int:
    return int(round(frames / FPS * 1000))


def _gray(r: float) -> str:
    g = max(0, min(242, int(round(float(r or 0) * 255))))
    return f"0x{g:02x}{g:02x}{g:02x}"


def mask_command(ffmpeg: str, out: str, w: int, h: int, spans: list[tuple[str, int]]) -> list[str]:
    """A mask video: (colour, frames) one after another."""
    spans = [s for s in spans if s[1] > 0]
    cmd = [ffmpeg, "-v", "error", "-y"]
    for color, n in spans:
        cmd += ["-f", "lavfi", "-i", f"color={color}:s={w}x{h}:r={FPS}:d={n / FPS + 1:.3f}"]
    graph = ";".join(f"[{i}]trim=end_frame={n}[m{i}]" for i, (_, n) in enumerate(spans))
    graph += ";" + "".join(f"[m{i}]" for i in range(len(spans))) + f"concat=n={len(spans)}:v=1,setpts=N/{FPS}/TB"
    return [*cmd, "-filter_complex", graph, "-frames:v", str(sum(n for _, n in spans)),
            "-c:v", "libx264", "-crf", "0", "-pix_fmt", "yuv420p", out]


def canvas_command(ffmpeg: str, out: str, head: Source | None, tail: Source | None, total: int, *,
                   sound: bool, drive: str = "", drive_start: float = 0.0) -> list[str]:
    """head's frames, a still of the nearest one (drawn over completely), tail's frames; the same for the sound,
    with the drive sound or silence in between."""
    ch, ct = head.count if head else 0, tail.count if tail else 0
    new = total - ch - ct
    inputs: list[str] = []
    filt: list[str] = []
    v: list[str] = []
    a: list[str] = []

    def inp(path: str, *pre: str) -> int:
        inputs.extend([*pre, "-i", path])
        return inputs.count("-i") - 1

    def silence(label: str, n: int) -> None:
        filt.append(f"anullsrc=r=32000:cl=stereo,atrim=end={n / FPS:.6f}[{label}]")

    def locked(s: Source, label: str) -> None:
        k = inp(s.path)
        size = [(int(x.info.get("width") or 0), int(x.info.get("height") or 0)) for x in (s, head or s)]
        fit = "" if size[0] == size[1] else "scale={0}:{1}:force_original_aspect_ratio=increase:flags=lanczos,crop={0}:{1},setsar=1,".format(*size[1])
        filt.append(f"[{k}:v]{_at24(s.info)}{fit}trim=start_frame={s.start}:end_frame={s.start + s.count},setpts=PTS-STARTPTS[v{label}]")
        v.append(f"[v{label}]")
        if not sound:
            return
        n = s.count / FPS
        if s.info.get("has_audio"):
            filt.append(f"[{k}:a]atrim=start={s.start / FPS:.6f},asetpts=PTS-STARTPTS,aresample=32000,"
                        f"aformat=channel_layouts=stereo,apad=whole_dur={n:.6f},atrim=end={n:.6f}[a{label}]")
        else:
            silence(f"a{label}", s.count)
        a.append(f"[a{label}]")

    if head:
        locked(head, "h")
    near = head or tail
    assert near is not None
    still = head.start + head.count - 1 if head else near.start
    k = inp(near.path)
    filt.append(f"[{k}:v]{_at24(near.info)}trim=start_frame={still}:end_frame={still + 1},setpts=PTS-STARTPTS,"
                f"loop=loop={new - 1}:size=1:start=0,setpts=N/{FPS}/TB[vm]")
    v.append("[vm]")
    if sound:
        if drive:
            k = inp(drive, "-ss", f"{max(0.0, drive_start):.3f}")
            filt.append(f"[{k}:a]aresample=32000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,"
                        f"apad=whole_dur={new / FPS:.6f},atrim=end={new / FPS:.6f}[am]")
        else:
            silence("am", new)
        a.append("[am]")
    if tail:
        locked(tail, "t")
    filt.append(f"{''.join(v)}concat=n={len(v)}:v=1,setpts=N/{FPS}/TB[v]")
    cmd = [ffmpeg, "-v", "error", "-y", *inputs]
    maps = ["-map", "[v]"]
    if sound:
        filt.append(f"{''.join(a)}concat=n={len(a)}:v=0:a=1,apad=whole_dur={total / FPS:.6f},atrim=end={total / FPS:.6f}[a]")
        maps += ["-map", "[a]", "-c:a", "aac", "-b:a", "320k"]
    return [*cmd, "-filter_complex", ";".join(filt), *maps, *_h264(10, near.info), "-frames:v", str(total), out]


def cut_command(ffmpeg: str, src: str, out: str, start: int, end: int, *, sound: bool, info: dict, crf: int = 12) -> list[str]:
    """Frames [start, end) of a clip with their sound."""
    vf = f"{_at24(info)}trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS"
    cmd = [ffmpeg, "-v", "error", "-y", "-i", src]
    if not sound:
        return [*cmd, "-vf", vf, "-an", *_h264(crf, info), "-movflags", "+faststart", out]
    af = f"atrim=start={start / FPS:.6f}:end={end / FPS:.6f},asetpts=PTS-STARTPTS"
    return [*cmd, "-filter_complex", f"[0:v]{vf}[v];[0:a]{af}[a]", "-map", "[v]", "-map", "[a]", *_h264(crf, info),
            "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", out]


def hold_join(ffmpeg: str, tmp: Path, out: str, *, head: Source | None, tail: Source | None, new: int,
              sound: str = "generate", drive: str = "", drive_start: float = 0.0, drive_end: float = 0.0, crf: int = 12) -> Hold:
    """A shot of `new` frames that starts from head and / or lands on tail. sound: generate | lock (drive) | mute.
    With `drive_end` the recording is held up to that second of the shot, and the model makes the sound after it."""
    if not head and not tail:
        raise ValueError("nothing to join")
    ch, ct = head.count if head else 0, tail.count if tail else 0
    total = grid_total(new, ch, ct)
    info = (head or tail).info
    w, h = int(info.get("width") or 0), int(info.get("height") or 0)
    if not w or not h:
        raise ContinuityError("source_unreadable", file=(head or tail).path)
    tag = secrets.token_hex(4)
    canvas, mask = str(tmp / f"join_{tag}.mp4"), str(tmp / f"join_{tag}_mask.mp4")
    has = any(s and s.info.get("has_audio") for s in (head, tail))
    audible = sound != "mute" and (has or bool(drive))
    src = canvas.replace("\\", "/")
    if not audible:
        audio = "none" if sound == "mute" else "generate"
    elif sound == "lock":
        held = ch + round(drive_end * FPS) if drive_end > 0 and head and not tail else total
        audio = f"{src}:0s-{_ms(min(total, held))}ms"
    elif head:            # tela locks one span: a bridge keeps its opening, its ending is the next shot's own sound anyway
        audio = f"{src}:0s-{_ms(ch)}ms"
    else:
        audio = f"{src}:{_ms(total - ct)}ms-{_ms(total)}ms"
    trimmed = str(Path(out).with_name(f"{Path(out).stem}_body_{tag}.mp4"))
    lead = str(Path(out).with_name(f"{Path(out).stem}_lead.mp4")) if head and not head.redraw else ""
    return Hold(
        lead=lead, begin=ch,
        canvas=canvas, mask=mask, audio=audio, total=total,
        pre=[canvas_command(ffmpeg, canvas, head, tail, total, sound=audible, drive=drive, drive_start=drive_start),
             mask_command(ffmpeg, mask, w, h, [(_gray(head.redraw) if head else "black", ch), ("white", total - ch - ct),
                                               (_gray(tail.redraw) if tail else "black", ct)])],
        post=[*([cut_command(ffmpeg, out, lead, 0, ch, sound=False, info=TELA_TAGS, crf=crf)] if lead else []),
              cut_command(ffmpeg, out, trimmed, ch, total - ct, sound=audio != "none", info=TELA_TAGS, crf=crf), ["<replace>", trimmed, out]],
        temp=[canvas, mask, trimmed],
        drop=tuple(x for x, on in (("first_frame", True), ("last_frame", bool(tail))) if on),
    )


def splice_command(ffmpeg: str, parts: list[tuple[str, int, int, dict]], size: tuple[int, int] | None, out: str, crf: int = 12,
                   crop: bool = False) -> list[str]:
    """Pieces of clips end to end: (file, first frame, end frame, media info). Always has a sound track.
    crop: clips from anywhere. They fill `size` without being stretched, and all become BT.709."""
    parts = [p for p in parts if p[2] > p[1]]
    w, h = size or (0, 0)
    fit = f",scale={w}:{h}:flags=lanczos,setsar=1" if w else ""
    graph = []
    for k, (_, a, b, info) in enumerate(parts):
        if crop:
            known = str(info.get("color_space") or "unknown") not in ("unknown", "")
            source = "auto" if known or int(info.get("height") or 0) < 720 else "bt709"
            fit = (f",scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos:in_color_matrix={source}:out_color_matrix=bt709:out_range=tv,"
                   f"crop={w}:{h},setsar=1")
        graph.append(f"[{k}:v]{_at24(info)}trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS{fit}[v{k}]")
        n = (b - a) / FPS
        graph.append((f"[{k}:a]atrim=start={a / FPS:.6f},asetpts=PTS-STARTPTS,aresample=32000,aformat=channel_layouts=stereo,apad=whole_dur={n:.6f}"
                      if info.get("has_audio") else "anullsrc=r=32000:cl=stereo") + f",atrim=end={n:.6f}[a{k}]")
    graph.append("".join(f"[v{k}][a{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=1[vc][a]")
    graph.append(f"[vc]setpts=N/{FPS}/TB[v]")
    cmd = [ffmpeg, "-v", "error", "-y"]
    for p in parts:
        cmd += ["-i", p[0]]
    return [*cmd, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", *_h264(crf, TELA_TAGS if crop else parts[0][3]), "-c:a", "aac", "-b:a", "256k",
            "-movflags", "+faststart", out]


# tela tags its own clips like this since 0.5.23
TELA_TAGS = {"color_space": "bt709", "color_primaries": "bt709", "color_transfer": "bt709", "color_range": "tv"}


# ---- a moment made again, or the whole clip cleaned up --------------------------------------
def redo_span(a: int, b: int, total: int) -> tuple[int, int]:
    """[a, b) widened to the 17-frame steps the model works in (5, 22, 39 ...; the clip's own ends count too)."""
    a, b = max(0, min(int(a), total - 1)), max(1, min(int(b), total))
    lo = 0 if a < 5 else 5 + (a - 5) // 17 * 17
    hi = 5 if b <= 5 else 5 + -(-(b - 5) // 17) * 17
    return lo, min(total, max(hi, lo + 1))


def keeps_ends(a: int, b: int, total: int) -> bool:
    """The first and the last 22 frames, what a neighbour is joined to, were not redrawn."""
    return a >= 22 and b <= total - 22


def hold_redo(ffmpeg: str, tmp: Path, out: str, *, src: str, info: dict, a: int, b: int, strength: float, size: tuple[int, int],
              crf: int = 12) -> Hold:
    """Redraws frames [a, b) of a clip onto itself; the other frames and all of the sound stay exactly as they were."""
    total = clip_frames(info)
    grid = grid_total(total)
    w, h = int(info["width"]), int(info["height"])
    tag = secrets.token_hex(4)
    canvas, mask = src, str(tmp / f"redo_{tag}_mask.mp4")
    pre: list[list[str]] = []
    temp = [mask]
    sound = bool(info.get("has_audio"))
    if grid != total or _at24(info):                     # tela cuts a clip that is off the 17k+5 grid short
        canvas = str(tmp / f"redo_{tag}.mp4")
        temp.append(canvas)
        cmd = [ffmpeg, "-v", "error", "-y", "-i", src, "-vf", f"{_at24(info)}tpad=stop_mode=clone:stop={grid - total}", "-frames:v", str(grid)]
        pre.append([*cmd, *(["-af", "apad", "-t", f"{grid / FPS + .005:.6f}", "-c:a", "aac", "-b:a", "320k"] if sound else ["-an"]), *_h264(10, info), canvas])
    level = "white" if strength >= 1 else _gray(strength)
    whole = a <= 0 and b >= total
    pre.append(mask_command(ffmpeg, mask, w, h, [("black", a), (level, b - a), (level if whole else "black", grid - b)]))
    done = str(Path(out).with_name(f"{Path(out).stem}_redo_{tag}.mp4"))
    temp.append(done)
    if whole:
        post = [cut_command(ffmpeg, out, done, 0, total, sound=sound, info=TELA_TAGS, crf=crf)]
    else:
        parts = [p for p in ((0, 0, a), (1, a, b), (0, b, total)) if p[2] > p[1]]
        fit = f"scale={size[0]}:{size[1]}:flags=lanczos,setsar=1"
        graph = ";".join(f"[{s}:v]{_at24(info) if s == 0 else ''}trim=start_frame={x}:end_frame={y},setpts=PTS-STARTPTS,{fit}[p{k}]" for k, (s, x, y) in enumerate(parts))
        graph += ";" + "".join(f"[p{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=1,setpts=N/{FPS}/TB[v]"
        post = [[ffmpeg, "-v", "error", "-y", "-i", src, "-i", out, "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
                 *_h264(crf, info), "-c:a", "copy", "-movflags", "+faststart", done]]
    path = canvas.replace("\\", "/")
    return Hold(canvas=canvas, mask=mask, audio=f"{path}:0s-{_ms(grid)}ms" if sound else "none", total=grid, pre=pre,
                post=[*post, ["<replace>", done, out]], temp=temp, drop=("first_frame", "last_frame"))


def anchor_command(ffmpeg: str, src: str, out: str, start: int = 0) -> list[str]:
    """One clean picture of the first shot, half a second in: shown to every joined shot, it slows the drift of long chains."""
    return [ffmpeg, "-v", "error", "-y", "-i", src, "-vf", f"select=gte(n\\,{start + 12})", "-frames:v", "1", out]


def sharpest(ffmpeg: str, src: str, first: int, last: int, span: int) -> int:
    """Start of the sharpest `span` frames within [first, last), on H3's 17-frame steps: the anchor should be the clean part."""
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", src, "-vf", f"select=between(n\\,{first}\\,{last - 1}),scale=192:192,format=gray", "-fps_mode", "passthrough",
                          "-f", "rawvideo", "-"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    f = np.frombuffer(raw[:len(raw) // 36864 * 36864], np.uint8).reshape(-1, 192, 192).astype(np.float32)
    if len(f) <= span:
        return first
    lap = 4 * f[:, 1:-1, 1:-1] - f[:, :-2, 1:-1] - f[:, 2:, 1:-1] - f[:, 1:-1, :-2] - f[:, 1:-1, 2:]
    score = np.abs(lap).mean((1, 2))
    return first + max(range(0, len(f) - span + 1, 17), key=lambda i: float(score[i:i + span].mean()))


def anchor_clip_command(ffmpeg: str, src: str, out: str, start: int, span: int, info: dict) -> list[str]:
    """The same as a short silent clip: it shows the face and the light from more than one side (idea: PrefixStream's root reference)."""
    return [ffmpeg, "-v", "error", "-y", "-i", src, "-an", "-vf", f"trim=start_frame={start}:end_frame={start + span},setpts=PTS-STARTPTS", *_h264(12, info), out]


def trim_media_command(ffmpeg: str, src: str, out: str, start: float, end: float | None, info: dict, mute: bool = False) -> list[str]:
    """[start, end) seconds of a reference video or sound; mute: the video without its sound."""
    cmd = [ffmpeg, "-v", "error", "-y", "-ss", f"{max(0.0, start):.3f}"]
    if end is not None:
        cmd += ["-t", f"{max(0.05, end - start):.3f}"]
    cmd += ["-i", src]
    if out.endswith(".wav"):
        return [*cmd, "-vn", "-ac", "2", "-ar", "32000", out]
    return [*cmd, *_h264(12, info), *(["-an"] if mute else ["-c:a", "aac", "-b:a", "256k"]), out]


def clip_command(ffmpeg: str, src: str, out: str, start: float, end: float | None, size: tuple[int, int], info: dict) -> list[str]:
    """An imported video as a shot of its own: 24 fps, filled and cropped to the project's picture size (never bars)."""
    w, h = size
    cmd = [ffmpeg, "-v", "error", "-y", "-ss", f"{max(0.0, start):.3f}"]
    if end is not None:
        cmd += ["-t", f"{max(0.05, end - start):.3f}"]
    return [*cmd, "-i", src, "-map", "0:v:0", "-map", "0:a:0?", "-vf",
            f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1",
            *_h264(12, info), "-c:a", "aac", "-b:a", "256k", "-ar", "32000", "-ac", "2", "-movflags", "+faststart", out]
