"""A route as one film: cuts, speed, picture and sound of every shot, seams, transitions and the sound tracks.

Steps, each a plain ffmpeg command or our own seam code: every shot is cut to its part (24 fps, one picture size,
exact length), shots without a transition between them are joined without re-encoding, seams of joined shots are
levelled, then transitions, sound tracks and the final encode.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Iterable

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import routes as R
from .engines import flow, seams
from .engines.compile_video import video_size
from .engines.continuity import FPS, color_flags

TRANSITIONS = ("fade", "dissolve", "fadeblack", "fadewhite", "wipeleft", "wiperight", "wipeup", "wipedown", "slideleft", "slideright",
               "slideup", "slidedown", "smoothleft", "smoothright", "circleopen", "circleclose", "radial", "pixelize", "hblur", "zoomin")


@dataclass
class Clip:
    shot: str
    take: str
    name: str
    path: str
    start: int
    end: int
    info: dict
    edit: dict = field(default_factory=dict)
    joined: bool = False                 # goes on from the clip before it
    fade: int = 0                        # frames of the transition into it (0 = cut)
    lead: str = ""                       # its own rendering of the frames it took over from the clip before
    over: int = 0                        # how many
    still: bool = False                  # no version yet: a picture (path; empty = a slate with the name) for as long as the shot will be
    moving: bool = False                 # or the film of its 3D stage, which is a video
    sound: str = ""                      # the still's own recording
    sound_at: float = 0

    @property
    def speed(self) -> float:
        return max(0.1, min(10.0, float(self.edit.get("speed") or 1)))

    @property
    def frames(self) -> int:
        return max(1, round((self.end - self.start) / self.speed))


@dataclass
class Film:
    clips: list[Clip]
    skipped: list[str]                   # shots of the range without a version
    size: tuple[int, int]
    sounds: list[dict]
    offset: float                        # where the range starts on the route, seconds


def starts(clips: list[Clip]) -> list[int]:
    """First frame of every clip on the timeline; a transition overlaps its two clips."""
    out, at = [], 0
    for c in clips:
        at -= c.fade
        out.append(at)
        at += c.frames
    return out


def heard_over(data: dict, route: dict) -> str:
    """The song or the narrator over a film, in words: what it is about when the pictures alone do not tell."""
    film = next((f for f in data.get("films", []) if f.get("route") == route["id"]), {})
    said = [f"A narrator tells over it:\n{film['narration_text'].strip()[:3000]}"] if film.get("kind") == "story" and (film.get("narration_text") or "").strip() else []
    files = [film.get("song") or "", *(x["file"] for x in route.get("sounds", []))]
    for a in data["assets"]:
        words = str((a.get("params") or {}).get("lyrics") or "") or (film.get("lyrics") or "" if a["file"] == film.get("song") else "")
        words = "\n".join(x for x in words.splitlines() if x.strip() and not (x.strip().startswith("[") and x.strip().endswith("]")))
        if a["file"] in files and a.get("label") in ("", "music", None) and (words or film.get("kind") in ("lipsync", "mood")):
            said.append(f"It is a music video of the song “{a['name']}”" + (f", with these lyrics:\n{words[:3000]}" if words else ", which has no words."))
            break
    return "\n\n".join(said)


def film_of(data: dict, route: dict, *, absolute: Callable[[str], str], probe: Callable[[str], dict], first: int = 0,
            last: int | None = None, size: str = "", gaps: bool = False, fit: str = "") -> Film:
    """gaps: shots without a version stand in with the film of their 3D stage, their still or a slate, so the film is as long as the timeline.
    fit: what happens to a picture of another shape than `size`: "" cut to fill it | blur | pad."""
    js = R.joins(data, route)
    with ThreadPoolExecutor(8) as pool:                                # a long film asks about hundreds of files; the probe remembers
        list(pool.map(probe, {absolute(t["file"]) for x in route["ids"] if (t := R.take_of(data, route, x)) and t.get("kind") == "video"}))
    clips: list[Clip] = []
    skipped: list[str] = []
    past = R.skipped(data, route)
    before = -1                          # index of the last card that made it in
    for i, sid in enumerate(route["ids"]):
        s = data["shots"][sid]
        t = R.take_of(data, route, sid)
        if sid in past:
            continue
        if t is None or t.get("kind") != "video":
            if gaps:
                clips.append(_stand_in(data, route, sid, absolute, probe, js[i]["head"]))
            elif first <= i and (last is None or i <= last):
                skipped.append(s["name"])
            continue
        path = absolute(t["file"])
        a, b = R.span_of(route, sid, t)
        edit = R.look(route, sid).get("edit") or {}
        joined = before >= 0 and bool(js[i]["head_of"] == before or js[before]["tail_of"] == i)
        c = Clip(sid, t["id"], s["name"], path, a, b, probe(path) or {}, edit, joined)
        lead = t.get("lead") or {}
        if joined and lead.get("file") and a == 0 and c.speed == clips[-1].speed == 1 and os.path.isfile(absolute(lead["file"])):
            k = clips[-1]                # only while the clip before still ends where this one took over
            if any(x["take"] == R.src_name(R.take_of(data, route, k.shot)) and x["dir"] == "prev" and x["at"] == k.end for x in t.get("srcs") or []):
                c.lead, c.over = absolute(lead["file"]), min(int(lead.get("n") or 0), k.frames - 1)
        tr = edit.get("transition") or {}
        if clips and tr.get("type") in TRANSITIONS and not joined and not clips[-1].still:
            c.fade = min(round(float(tr.get("dur") or .5) * FPS), clips[-1].frames - clips[-1].fade - 1, c.frames - 1)
            c.fade = max(0, c.fade)
        clips.append(c)
        before = i
    at = starts(clips)
    ids = route["ids"]
    lo, hi = first, len(ids) - 1 if last is None else last
    keep = [k for k, c in enumerate(clips) if lo <= ids.index(c.shot) <= hi]
    offset = at[keep[0]] / FPS if keep else 0.0
    used = [clips[k] for k in keep]
    if used:
        used[0].joined, used[0].fade, used[0].lead = False, 0, ""
    if size and "x" in size:
        w, h = (int(x) for x in size.lower().split("x"))
    else:
        lead_clip = next((c for c in used if not c.still), used[0] if used else None)
        w, h = (int(lead_clip.info.get(k) or 0) for k in ("width", "height")) if lead_clip else (0, 0)
    real = next((c.info for c in used if not c.still), {})
    for c in used:
        if c.still:                      # tagged like the clips around it
            c.info = {**{k: v for k, v in real.items() if k.startswith("color_")}, "fps": FPS, "has_audio": bool(c.sound), "width": w, "height": h}
    if fit:
        for c in used:
            c.edit = {**c.edit, "fit": fit}
    sounds = [{**x, "file": absolute(x["file"])} for x in route.get("sounds") or [] if x.get("file") and not x.get("mute")]
    return Film(used, skipped, (w // 2 * 2, h // 2 * 2), sounds, offset)


def sketch_of(p: dict) -> str:
    """The film of the 3D stage a shot goes by, while it still does."""
    f = str((p.get("_floor") or {}).get("file") or "")
    return f if f and (p.get("control_media") == f or any(str(x) == f or str(x).startswith(f + ":") for x in p.get("ref_items") or [])) else ""


def _stand_in(data: dict, route: dict, sid: str, absolute: Callable[[str], str], probe: Callable[[str], dict], lead: int = 0) -> Clip:
    """lead: frames at its beginning that the shot before shows as well."""
    s, p = data["shots"][sid], R.params_of(data, route, sid)
    picture = absolute(s["board"]) if s.get("board") else ""
    if not os.path.isfile(picture):
        picture = ""
    w, h = (int(x) for x in video_size(str(p.get("aspect") or "16:9"), str(p.get("mp") or ""), str(p.get("size") or "")).split("x"))      # as the shot will be
    n = max(1, int((_num(s["params"].get("seconds"), 0) or 5) * FPS + .5))
    sound = absolute(p["audio_file"]) if p.get("audio_mode") == "custom_file" and p.get("audio_file") else ""
    c = Clip(sid, "", s["name"], picture, 0, n, {"width": w, "height": h}, R.look(route, sid).get("edit") or {}, still=True)
    walk = absolute(f) if (f := sketch_of(p)) else ""
    if walk and os.path.isfile(walk) and (long := int((probe(walk) or {}).get("frames") or 0)) > 0:
        a = max(0, min(lead, long - n))
        c.path, c.moving, c.start, c.end = walk, True, a, a + n
    if sound and os.path.isfile(sound):
        c.sound, c.sound_at = sound, _num(p.get("audio_start"), 0)
    return c


FONTS = ("msyh.ttc", "simhei.ttf", "PingFang.ttc", "NotoSansCJK-Regular.ttc", "wqy-zenhei.ttc", "arial.ttf", "DejaVuSans.ttf")


def slate(name: str, size: tuple[int, int], out: str) -> str:
    """A dark card with the shot's name."""
    im = Image.new("RGB", size, (22, 24, 29))
    d, px = ImageDraw.Draw(im), max(12, min(size) // 14)
    font = ImageFont.load_default(px)
    for f in FONTS:
        try:
            font = ImageFont.truetype(f, px)
            break
        except OSError:
            continue
    while len(name) > 1 and d.textlength(name, font=font) > size[0] * .86:
        name = name[:-2] + "…"
    d.text((size[0] / 2, size[1] / 2), name, font=font, fill=(150, 156, 168), anchor="mm")
    im.save(out)
    return out


def film_key(f: Film, options: dict) -> str:
    def stamp(p: str):
        try:
            st = os.stat(p)
            return [st.st_size, int(st.st_mtime)]
        except OSError:
            return None
    d = [[[c.path, stamp(c.path), c.start, c.end, c.edit, c.joined, c.fade, c.lead, c.over, *([c.name, c.moving, c.sound, stamp(c.sound), c.sound_at] if c.still else [])] for c in f.clips], f.size,
         [[x, stamp(x["file"])] for x in f.sounds], round(f.offset, 3), options]
    return hashlib.sha1(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---- commands ------------------------------------------------------------------------------------
def _num(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def picture_filters(edit: dict, size: tuple[int, int], n: int) -> list[str]:
    out = []
    c = edit.get("crop") or {}
    if c and _num(c.get("w"), 1) > 0 and _num(c.get("h"), 1) > 0:
        out.append(f"crop=iw*{_num(c.get('w'), 1):.5f}:ih*{_num(c.get('h'), 1):.5f}:iw*{_num(c.get('x'), 0):.5f}:ih*{_num(c.get('y'), 0):.5f}")
    if edit.get("flip"):
        out.append("hflip")
    w, h = size
    fill = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1"
    whole = f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,setsar=1"
    if edit.get("fit") == "blur":        # all of the picture, over a large soft copy of itself
        out.append(f"split[under][over];[under]{fill},gblur=sigma={max(w, h) / 48:.1f},eq=brightness=-0.08[soft];[over]{whole}[all];[soft][all]overlay=(W-w)/2:(H-h)/2")
    elif edit.get("fit") == "pad":
        out.append(f"{whole},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")
    else:
        out.append(fill)
    b, k, s = _num(edit.get("brightness"), 0), _num(edit.get("contrast"), 1), _num(edit.get("saturation"), 1)
    if (b, k, s) != (0, 1, 1):
        out.append(f"eq=brightness={b:g}:contrast={k:g}:saturation={s:g}")
    fi, fo = _num(edit.get("fade_in"), 0), _num(edit.get("fade_out"), 0)
    if fi > 0:
        out.append(f"fade=t=in:st=0:d={fi:g}")
    if fo > 0:
        out.append(f"fade=t=out:st={max(0.0, n / FPS - fo):.4f}:d={fo:g}")
    return out


def _tempo(speed: float) -> list[str]:
    out = []
    while speed < 0.5:
        out.append("atempo=0.5")
        speed /= 0.5
    while speed > 2:
        out.append("atempo=2")
        speed /= 2
    return [*out, f"atempo={speed:g}"] if speed != 1 else out


def clip_part(ffmpeg: str, c: Clip, size: tuple[int, int], out: str) -> list[str]:
    n, dur = c.frames, c.frames / FPS
    if c.still and not c.moving:         # read, cut and scaled once, then held
        fades = {k: x for k, x in c.edit.items() if k in ("fade_in", "fade_out")}
        matrix = ":out_color_matrix=bt709:out_range=tv" if c.info.get("color_space") == "bt709" else ""
        v = [*picture_filters({k: x for k, x in c.edit.items() if k not in fades}, size, n), f"scale={size[0]}:{size[1]}{matrix}", "format=yuv420p",
             f"loop=loop=-1:size=1,trim=end_frame={n},setpts=N/{FPS}/TB,fps={FPS}", *(picture_filters(fades, size, n)[1:])]
        a = [f"[1:a]atrim=start={c.sound_at:.6f}:end={c.sound_at + dur:.6f}", "asetpts=PTS-STARTPTS"] if c.sound else ["anullsrc=r=48000:cl=stereo"]
        source = ["-i", c.path, *(["-i", c.sound] if c.sound else [])]
        return _part(ffmpeg, c, source, v, a, out)
    v = [f"fps={FPS}"] if abs(_num(c.info.get("fps"), FPS) - FPS) > .02 else []
    v += [f"trim=start_frame={c.start}:end_frame={c.end}", "setpts=PTS-STARTPTS"]
    if c.speed != 1:
        v += [f"setpts=PTS/{c.speed:g}", f"fps={FPS}"]
    v += [*picture_filters(c.edit, size, n), f"tpad=stop_mode=clone:stop={max(48, n) if c.moving else 48},trim=end_frame={n},setpts=N/{FPS}/TB"]
    if c.moving:                         # its own recording, as with a still
        a = [f"[1:a]atrim=start={c.sound_at:.6f}:end={c.sound_at + (c.end - c.start) / FPS:.6f}", "asetpts=PTS-STARTPTS", *_tempo(c.speed)] if c.sound else ["anullsrc=r=48000:cl=stereo"]
    elif c.info.get("has_audio"):
        a = [f"[0:a]atrim=start={c.start / FPS:.6f}:end={c.end / FPS:.6f}", "asetpts=PTS-STARTPTS", *_tempo(c.speed)]
    else:
        a = ["anullsrc=r=48000:cl=stereo"]
    return _part(ffmpeg, c, ["-i", c.path, *(["-i", c.sound] if c.moving and c.sound else [])], v, a, out)


def _part(ffmpeg: str, c: Clip, source: list[str], v: list[str], a: list[str], out: str) -> list[str]:
    """One clip as a file: its picture filters, and its sound at its own loudness, exactly as long as the picture."""
    n, dur, vol = c.frames, c.frames / FPS, _num(c.edit.get("volume"), 1)
    a += ["aresample=48000", "aformat=channel_layouts=stereo"]
    if vol != 1:
        a.append(f"volume={max(0.0, vol):g}")
    for k, side in (("fade_in", "in"), ("fade_out", "out")):
        d = _num(c.edit.get(k), 0)
        if d > 0:
            a.append(f"afade=t={side}:st={0 if side == 'in' else max(0.0, dur - d):.4f}:d={d:g}")
    a += [f"apad=whole_dur={dur:.6f}", f"atrim=end={dur:.6f}"]
    return [ffmpeg, "-v", "error", "-y", *source, "-filter_complex", f"[0:v]{','.join(v)}[v];{','.join(a)}[a]", "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-crf", "10", "-preset", "fast", "-pix_fmt", "yuv420p", *color_flags(c.info), "-c:a", "pcm_s16le", "-frames:v", str(n), out]


def _small(ffmpeg: str, path: str, first: int, n: int) -> np.ndarray:
    w, h = 96, 54
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-vf", f"trim=start_frame={first}:end_frame={first + n},setpts=PTS-STARTPTS,scale={w}:{h}:flags=area,format=gray", "-an", "-f", "rawvideo", "-"],
                         capture_output=True, creationflags=seams.NO_WINDOW).stdout
    return np.frombuffer(raw[:len(raw) // (w * h) * w * h], np.uint8).reshape(-1, h, w).astype(np.float32)


def best_cut(end: np.ndarray, lead: np.ndarray) -> int:
    """The same moments from two clips: the index from which the second one is best shown. 0 = from the start."""
    n = min(len(end), len(lead))
    if n < 3:
        return n
    d = np.abs(end[:n] - lead[:n]).mean((1, 2))
    move = np.abs(np.diff(end[:n], axis=0)).mean((1, 2))                  # a cut hides best where things move
    return min(range(1, n), key=lambda i: d[i] + d[i - 1] - 0.15 * move[i - 1])


def overlap_command(ffmpeg: str, a: str, n: int, lead: str, over: int, cut: int | None, out: str, info: dict) -> list[str]:
    """Clip a (n frames) ending in the next clip's own version of the same moments: cut over at `cut`, or blended all along."""
    if cut is None:
        g = f"[0:v]settb=1/{FPS}[a];[1:v]settb=1/{FPS}[b];[a][b]xfade=transition=fade:duration={over / FPS:.6f}:offset={(n - over) / FPS:.6f},setpts=N/{FPS}/TB[v]"
    else:
        g = (f"[0:v]trim=end_frame={n - over + cut},setpts=PTS-STARTPTS[a];[1:v]trim=start_frame={cut},setpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=1,setpts=N/{FPS}/TB[v]")
    return [ffmpeg, "-v", "error", "-y", "-i", a, "-i", lead, "-filter_complex", g, "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-crf", "10", "-preset", "fast",
            "-pix_fmt", "yuv420p", *color_flags(info), "-c:a", "copy", "-frames:v", str(n), out]


def curve_filter(curve: list, start: float, volume: float) -> str:
    """Volume over time: straight lines between the points [second of the file, loudness]."""
    pts = sorted((round(_num(p[0], 0) - start, 4), max(0.0, _num(p[1], 1)) * volume) for p in curve)
    lines = [f"{v0:g}+({v1 - v0:g})*(t-({t0:g}))/{max(1e-4, t1 - t0):g}" for (t0, v0), (t1, v1) in zip(pts, pts[1:])]

    def pick(i: int, j: int) -> str:                     # halves, not a chain: ffmpeg reads no more than about 100 ifs inside each other
        return lines[i] if j - i == 1 else f"if(lt(t,{pts[(i + j) // 2][0]:g}),{pick(i, (i + j) // 2)},{pick((i + j) // 2, j)})"
    expr = f"if(lt(t,{pts[-1][0]:g}),{pick(0, len(lines))},{pts[-1][1]:g})" if lines else f"{pts[-1][1]:g}"
    expr = f"if(lt(t,{pts[0][0]:g}),{pts[0][1]:g},{expr})"
    return f"asetnsamples=n=480:p=0,volume=volume='{expr}':eval=frame"


def join_command(ffmpeg: str, parts: list[str], listing: str, out: str) -> list[str]:
    """Parts of the same make end to end, without encoding them again."""
    Path(listing).write_text("".join("file '{}'\n".format(p.replace("\\", "/").replace("'", "'\\''")) for p in parts), encoding="utf-8")
    return [ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", out]


LONG = 24000             # a Windows command line ends at 32,767 characters


def graph_in_file(cmd: list[str], path: Path) -> list[list[str]]:
    """The command, or when its filters make it too long, the two ways ffmpeg reads them from a file: 7.1 and later, and before."""
    if len(subprocess.list2cmdline(cmd)) < LONG or "-filter_complex" not in cmd:
        return [cmd]
    at = cmd.index("-filter_complex")
    path.write_text(cmd[at + 1], encoding="utf-8")
    return [[*cmd[:at], flag, str(path), *cmd[at + 2:]] for flag in ("-/filter_complex", "-filter_complex_script")]


def mix_command(ffmpeg: str, sounds: list[dict], offset: float, seconds: float, out: str) -> list[str]:
    """Some of a film's sounds as one, unlimited and unrounded, so that adding it to the rest comes to the same as adding them one by one."""
    ins, graph, mix = sound_graph(sounds, offset, seconds, 1)
    graph.append(f"[0:a]{''.join(mix)}amix=inputs={len(mix) + 1}:normalize=0:duration=first[mix]")
    return [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-t", f"{seconds:.6f}", "-i", "anullsrc=r=48000:cl=stereo", *ins,
            "-filter_complex", ";".join(graph), "-map", "[mix]", "-c:a", "pcm_f32le", "-rf64", "auto", out]


def sound_graph(sounds: list[dict], offset: float, total: float, k: int) -> tuple[list[str], list[str], list[str]]:
    """Inputs, filters and labels that put every sound on its place; k: the number of the first input."""
    ins, graph, mix = [], [], []
    for x in sounds:
        begin = _num(x.get("start"), 0) - offset
        s_in = _num(x.get("in"), 0) + max(0.0, -begin)
        s_out = _num(x.get("out"), 0)
        dur = min(total - max(0.0, begin), s_out - s_in if s_out > 0 else 1e6)
        if dur <= 0 or begin >= total:
            continue
        ins += ["-i", x["file"]]
        f = [f"[{k}:a]atrim=start={s_in:.4f}:end={s_in + dur:.4f}", "asetpts=PTS-STARTPTS", "aresample=48000", "aformat=channel_layouts=stereo",
             curve_filter(x["curve"], s_in, max(0.0, _num(x.get("volume"), 1))) if x.get("curve") else f"volume={max(0.0, _num(x.get('volume'), 1)):g}"]
        if _num(x.get("fade_in"), 0) > 0 and begin >= 0:
            f.append(f"afade=t=in:st=0:d={_num(x.get('fade_in'), 0):g}")
        if _num(x.get("fade_out"), 0) > 0:
            f.append(f"afade=t=out:st={max(0.0, dur - _num(x.get('fade_out'), 0)):.4f}:d={_num(x.get('fade_out'), 0):g}")
        if begin > 0:
            f.append(f"adelay={round(begin * 1000)}:all=1")
        graph.append(",".join(f) + f"[s{k}]")
        mix.append(f"[s{k}]")
        k += 1
    return ins, graph, mix


def final_command(ffmpeg: str, groups: list[tuple[str, int, int, str]], sounds: list[dict], offset: float, out: str, *, crf: int,
                  info: dict, encoder: list[str] | None = None, burn: str = "") -> list[str]:
    """groups: (file, frames, frames of the transition into it, its type). burn: a filter that writes the subtitles."""
    cmd = [ffmpeg, "-v", "error", "-y"]
    for g in groups:
        cmd += ["-i", g[0]]
    graph: list[str] = []
    v, a, length = "[0:v]", "[0:a]", groups[0][1]
    for i, (_, n, fade, kind) in enumerate(groups[1:], 1):
        d = fade / FPS
        graph += [f"{v}[{i}:v]xfade=transition={kind}:duration={d:.6f}:offset={(length - fade) / FPS:.6f}[v{i}]",
                  f"{a}[{i}:a]acrossfade=d={d:.6f}[a{i}]"]
        v, a, length = f"[v{i}]", f"[a{i}]", length + n - fade
    total = length / FPS
    ins, more, mix = sound_graph(sounds, offset, total, len(groups))
    cmd += ins
    graph += more
    if mix:
        graph.append(f"{a}{''.join(mix)}amix=inputs={len(mix) + 1}:normalize=0:duration=first,alimiter=limit=0.97:level=0[mix]")
        a = "[mix]"
    if burn:
        graph.append(f"{v}{burn}[vs]")
        v = "[vs]"
    maps = [v if v.startswith("[v") else "0:v", a if not a[1].isdigit() else "0:a"]
    cmd += [*(["-filter_complex", ";".join(graph)] if graph else []), "-map", maps[0], "-map", maps[1]]
    return [*cmd, *(encoder or ["-c:v", "libx264", "-crf", str(crf), "-preset", "medium"]), "-pix_fmt", "yuv420p", *color_flags(info),
            "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", out]


NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def loudness(ffmpeg: str, path: str, through: str = "") -> float | None:
    """Integrated loudness in LUFS (EBU R 128) of a file's sound, as it is or `through` a filter. None: silent, or no sound."""
    log = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", path, "-vn", "-af", f"{through + ',' if through else ''}ebur128=framelog=quiet", "-f", "null", "-"],
                         capture_output=True, creationflags=NO_WINDOW).stderr.decode("utf-8", "replace")
    got = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
    return float(got[-1]) if got and float(got[-1]) > -69 else None


def even_out(ffmpeg: str, path: str, target: float, *, run: Callable[[list[str]], int]) -> float | None:
    """Brings the whole film to `target` LUFS with one gain, so quiet and loud places keep their distance; only peaks are held back.
    Returns what it came to; None when there is nothing to hear."""
    now = loudness(ffmpeg, path)
    if now is None:
        return None
    gain = target - now
    chain = lambda: f"volume={gain:.2f}dB,alimiter=limit=0.84:level=0"      # noqa: E731
    now = loudness(ffmpeg, path, chain())
    if now is not None and abs(target - now) > .3:                          # what the limiter took away
        gain += min(6.0, target - now)
    out = str(Path(path).with_suffix(".loud.mp4"))
    try:
        if run([ffmpeg, "-v", "error", "-y", "-i", path, "-map", "0", "-c:v", "copy", "-af", chain(), "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart", out]) != 0:
            raise RuntimeError("ffmpeg failed: loudness")
        os.replace(out, path)
    finally:
        Path(out).unlink(missing_ok=True)
    return loudness(ffmpeg, path)


# ---- the job --------------------------------------------------------------------------------------
def trim_kept(files: Iterable[Path], most: int = 4 << 30, spare: Path | None = None) -> None:
    """The latest used stay, up to `most` bytes; `spare` in any case."""
    room = most
    for p, s in sorted(((p, p.stat()) for p in files), key=lambda x: -x[1].st_mtime):
        room -= s.st_size
        if room < 0 and p != spare:
            try:
                p.unlink(missing_ok=True)
            except OSError:                              # being watched
                pass


def make_film(f: Film, out: str, *, run: Callable[[list[str]], int], report: Callable[..., None], ffmpeg: str, tmp: Path, crf: int = 16,
              color: bool = True, rife: bool = False, local: bool = False, overlap: str = "", burn: str = "", probe: Callable[[str], dict], keep: Path | None = None, quick: bool = False) -> list[str]:
    """overlap: "smart" cuts over to the next clip where the two look most alike, "mix" blends the frames they share.
    keep: a folder where cut clips stay, so that after a change only what changed is cut again.
    quick: for looking at, not for keeping: the picture is not encoded once more unless something is laid over it.
    Returns notes: steps that were asked for and could not be done."""
    work = tmp / f"film_{secrets.token_hex(4)}"
    work.mkdir(parents=True)
    notes: list[str] = []

    def do(cmd: list[str]) -> None:
        if all(run(c) != 0 for c in graph_in_file(cmd, work / f"{secrets.token_hex(4)}.graph")):
            raise RuntimeError(f"ffmpeg failed: {Path(cmd[-1]).name}")

    def piece(i: int) -> str:
        c, p = f.clips[i], str(work / f"p{i:03d}.mov")
        if c.still and not c.path:
            c = replace(c, path=slate(c.name, f.size, str(work / f"s{i:03d}.png")))
        elif keep:
            made = [os.stat(x) for x in (c.path, c.sound) if x and os.path.isfile(x)]
            kept = keep / (hashlib.sha1(json.dumps([clip_part(ffmpeg, c, f.size, ""), [[s.st_size, s.st_mtime_ns] for s in made]]).encode()).hexdigest()[:24] + ".mov")
            if not kept.is_file():
                do(clip_part(ffmpeg, c, f.size, p))
                try:
                    os.replace(p, kept)
                except OSError:                          # just made for another place of the film, and in use
                    return p
            else:
                os.utime(kept)
            return str(kept)
        do(clip_part(ffmpeg, c, f.size, p))
        return p
    try:
        parts, early = [], [0] * len(f.clips)            # early: frames by which a clip takes over before its own start
        if keep:
            keep.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(4) as pool:
            going = [pool.submit(piece, i) for i in range(len(f.clips))]
            try:
                for i, x in enumerate(going):
                    report(.6 * i / len(f.clips), "cutting")
                    parts.append(x.result())
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise
        for i, c in enumerate(f.clips):
            if not overlap or not c.lead or c.over < 3 or i == 0:
                continue
            a, n, lead, both = parts[i - 1], f.clips[i - 1].frames, str(work / f"l{i:03d}.mov"), str(work / f"o{i:03d}.mov")
            do(clip_part(ffmpeg, Clip(c.shot, c.take, c.name, c.lead, 0, c.over, {**c.info, "has_audio": False}, {k: v for k, v in c.edit.items() if k not in ("fade_in", "fade_out")}), f.size, lead))
            cut = best_cut(_small(ffmpeg, a, n - c.over, c.over), _small(ffmpeg, lead, 0, c.over)) if overlap == "smart" else None
            do(overlap_command(ffmpeg, a, n, lead, c.over, cut, both, c.info))
            parts[i - 1], early[i] = both, c.over - (c.over // 2 if cut is None else cut)
        groups: list[list[int]] = []
        for i, c in enumerate(f.clips):
            if i == 0 or c.fade:
                groups.append([i])
            else:
                groups[-1].append(i)
        done = []
        for g, idx in enumerate(groups):
            cur = parts[idx[0]]
            if len(idx) > 1:
                cur = str(work / f"g{g}.mov")
                do(join_command(ffmpeg, [parts[i] for i in idx], str(work / f"g{g}.txt"), cur))
            lengths = [f.clips[i].frames + (early[i] if k else 0) - (early[i + 1] if k + 1 < len(idx) else 0) for k, i in enumerate(idx)]
            joined = [k > 0 and f.clips[i].joined for k, i in enumerate(idx)]
            if color and any(joined):
                report(.65, "levelling")
                lev = str(work / f"g{g}_level.mov")
                if seams.level(ffmpeg, cur, lev, lengths, joined, probe(cur), tick=lambda x: report(.65 + .15 * x), local=local):
                    cur = lev
            if rife and any(joined):
                report(.8, "smoothing")
                br = str(work / f"g{g}_rife.mov")
                cmd = seams.bridge_command(ffmpeg, cur, br, [sum(lengths[:k]) for k, j in enumerate(joined) if j])
                if run(cmd) == 0:
                    cur = br
                else:
                    notes.append("no_rife")
            head = f.clips[idx[0]]
            done.append((cur, sum(lengths), head.fade, (head.edit.get("transition") or {}).get("type", "fade")))
        report(.88, "saving")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        fast = None if not quick else ["-c:v", "copy"] if len(done) == 1 and not burn else ["-c:v", "libx264", "-crf", str(crf), "-preset", "veryfast"]
        sounds, total = f.sounds, (sum(n - fade for _, n, fade, _ in done) + done[0][2]) / FPS
        if len(sounds) > 60:                             # their paths alone would make the command too long
            sounds = []
            for i in range(0, len(f.sounds), 60):
                some = [x for x in f.sounds[i:i + 60] if _num(x.get("start"), 0) - f.offset < total]
                if some:
                    do(mix_command(ffmpeg, some, f.offset, total, str(work / f"mix{i}.wav")))
                    sounds.append({"file": str(work / f"mix{i}.wav"), "start": f.offset, "volume": 1})
        do(final_command(ffmpeg, done, sounds, f.offset, out, crf=crf, info=f.clips[0].info, encoder=fast, burn=burn))
        return notes
    finally:
        for p in work.glob("*"):
            p.unlink(missing_ok=True)
        work.rmdir()
