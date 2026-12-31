"""The timeline for an editing program: the shots as files in a folder and an XML that Premiere Pro and DaVinci Resolve open.

A version goes along whole, so there are frames beyond every cut to trim with. What such a program would read differently
(speed, crop, mirror, colours, fades of a clip) is worked into the file of that shot instead."""
from __future__ import annotations

import os
import re
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Callable
from urllib.parse import quote
from xml.etree import ElementTree as E

from . import film as F
from .engines.continuity import FPS

TRACKS = ("dialogue", "music", "sfx")
BAKED = ("crop", "flip", "brightness", "contrast", "saturation", "fade_in", "fade_out")


def media_folder(xml: Path) -> Path:
    return xml.with_name(f"{xml.stem}_media")


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|#%\x00-\x1f]', "_", name).strip(" .")[:60] or "_"


def _url(path: Path) -> str:
    return "file://localhost/" + quote(path.resolve().as_posix().lstrip("/"), safe="/")


def _own_file(c: F.Clip) -> bool:
    """Can its version go along as it is?"""
    neutral = {"contrast": 1, "saturation": 1}
    changed = any(c.edit.get(k) not in (None, "", {}, False, 0, neutral.get(k, 0)) for k in BAKED)
    return not c.still and c.speed == 1 and not changed and abs(F._num(c.info.get("fps"), FPS) - FPS) <= .02


def _add(parent: E.Element, tag: str, text=None, **attr) -> E.Element:
    e = E.SubElement(parent, tag, {k: str(v) for k, v in attr.items()})
    if text is not None:
        e.text = str(text)
    return e


def _rate(parent: E.Element) -> None:
    r = _add(parent, "rate")
    _add(r, "timebase", FPS)
    _add(r, "ntsc", "FALSE")


def _picture(parent: E.Element, size: tuple[int, int]) -> None:
    s = _add(parent, "samplecharacteristics")
    _rate(s)
    _add(s, "width", size[0])
    _add(s, "height", size[1])
    _add(s, "pixelaspectratio", "square")
    _add(s, "fielddominance", "none")


class _Files:
    """Every file is described once and named by its id after that."""

    def __init__(self) -> None:
        self.ids: dict[Path, str] = {}

    def add(self, item: E.Element, path: Path, frames: int, size: tuple[int, int] | None, sound: bool) -> None:
        if path in self.ids:
            _add(item, "file", id=self.ids[path])
            return
        self.ids[path] = f"file-{len(self.ids) + 1}"
        f = _add(item, "file", id=self.ids[path])
        _add(f, "name", path.name)
        _add(f, "pathurl", _url(path))
        _rate(f)
        _add(f, "duration", frames)
        m = _add(f, "media")
        if size:
            _picture(_add(m, "video"), size)
        if sound:
            a = _add(m, "audio")
            s = _add(a, "samplecharacteristics")
            _add(s, "depth", 16)
            _add(s, "samplerate", 48000)
            _add(a, "channelcount", 2)


def _level(item: E.Element, volume: float, points: list[tuple[int, float]]) -> None:
    """points: (frame of the file, loudness), for a volume that moves."""
    if not points and volume == 1:
        return
    e = _add(_add(item, "filter"), "effect")
    for k, v in (("name", "Audio Levels"), ("effectid", "audiolevels"), ("effectcategory", "audiolevels"), ("effecttype", "audiolevels"), ("mediatype", "audio")):
        _add(e, k, v)
    p = _add(e, "parameter")
    for k, v in (("parameterid", "level"), ("name", "Level"), ("valuemin", 0), ("valuemax", 3.98109)):
        _add(p, k, v)
    _add(p, "value", f"{min(3.98109, max(0.0, points[0][1] if points else volume)):.5f}")
    for when, v in points:
        k = _add(p, "keyframe")
        _add(k, "when", when)
        _add(k, "value", f"{min(3.98109, max(0.0, v)):.5f}")


def _transition(track: E.Element, at: int, n: int, sound: bool) -> None:
    x = _add(track, "transitionitem")
    _rate(x)
    _add(x, "start", at)
    _add(x, "end", at + n)
    _add(x, "alignment", "center")
    e = _add(x, "effect")
    name = "Cross Fade (+3dB)" if sound else "Cross Dissolve"
    for k, v in (("name", name), ("effectid", "KGAudioTransCrossFade3dB" if sound else name), *(() if sound else (("effectcategory", "Dissolve"),)),
                 ("effecttype", "transition"), ("mediatype", "audio" if sound else "video")):
        _add(e, k, v)


def loudness(x: dict, first: float, last: float) -> list[tuple[int, float]]:
    """A sound's curve and fades as keyframes between two seconds of its file."""
    vol = max(0.0, F._num(x.get("volume"), 1))
    curve = sorted((F._num(p[0], 0), max(0.0, F._num(p[1], 1))) for p in x.get("curve") or [])
    fi, fo = F._num(x.get("fade_in"), 0), F._num(x.get("fade_out"), 0)
    if not curve and fi <= 0 and fo <= 0:
        return []

    def at(t: float) -> float:
        v = curve[0][1] if curve else 1.0
        for (a, va), (b, vb) in zip(curve, curve[1:]):
            if a <= t:
                v = vb if t >= b else va + (vb - va) * (t - a) / max(1e-4, b - a)
        return vol * v * (min(1.0, max(0.0, (t - first) / fi)) if fi > 0 else 1) * (min(1.0, max(0.0, (last - t) / fo)) if fo > 0 else 1)
    times = {first, last, *(t for t, _ in curve if first < t < last), *([first + fi] if 0 < fi < last - first else []), *([last - fo] if 0 < fo < last - first else [])}
    return list({round(t * FPS): at(t) for t in sorted(times)}.items())


def lanes(sounds: list[dict]) -> list[list[dict]]:
    """Tracks by kind; sounds of one kind that overlap get a track each."""
    out: list[list[dict]] = []
    for kind in (*TRACKS, None):
        mine: list[list[dict]] = []
        for x in sorted((x for x in sounds if (x.get("track") if x.get("track") in TRACKS else None) == kind), key=lambda x: x["at"]):
            row = next((r for r in mine if r[-1]["at"] + r[-1]["n"] <= x["at"]), None)
            if row is None:
                mine.append(row := [])
            row.append(x)
        out += mine
    return out


def timeline(name: str, clips: list[dict], sounds: list[dict], size: tuple[int, int]) -> bytes:
    """clips: {name, file, start, end (of the file), whole (its frames), size, sound, volume, at, n, fade}; sounds: {name, file, at, n, first, whole, volume, points, track}."""
    root = E.Element("xmeml", version="4")
    seq = _add(root, "sequence", id="sequence-1")
    _add(seq, "name", name)
    total = max([c["at"] + c["n"] for c in clips] + [x["at"] + x["n"] for x in sounds] + [1])
    _add(seq, "duration", total)
    _rate(seq)
    tc = _add(seq, "timecode")
    _rate(tc)
    for k, v in (("string", "00:00:00:00"), ("frame", 0), ("displayformat", "NDF")):
        _add(tc, k, v)
    media, files = _add(seq, "media"), _Files()
    video, audio = _add(media, "video"), _add(media, "audio")
    _picture(_add(video, "format"), size)
    _add(audio, "numOutputChannels", 2)
    form = _add(_add(audio, "format"), "samplecharacteristics")
    _add(form, "depth", 16)
    _add(form, "samplerate", 48000)
    # a transition lies over both of its clips: they meet in the middle of it, with frames left on either side
    cut = [(c["at"] + c["fade"] // 2, c["at"] + c["n"] - (n["fade"] - n["fade"] // 2 if (n := clips[i + 1] if i + 1 < len(clips) else None) else 0)) for i, c in enumerate(clips)]

    def item(track: E.Element, ident: str, x: dict, a: int, b: int, first: int, size: tuple[int, int] | None, sound: bool) -> E.Element:
        i = _add(track, "clipitem", id=ident)
        for k, v in (("name", x["name"]), ("enabled", "TRUE"), ("duration", x["whole"])):
            _add(i, k, v)
        _rate(i)
        for k, v in (("start", a), ("end", b), ("in", first), ("out", first + b - a)):
            _add(i, k, v)
        files.add(i, x["file"], x["whole"], size, sound)
        return i

    heard = [i for i, c in enumerate(clips) if c["sound"]]

    def links(i: E.Element, n: int) -> None:
        own = heard.index(n - 1) + 1
        for ref, kind, track, place in ((f"v{n}", "video", 1, n), (f"a{n}-1", "audio", 1, own), (f"a{n}-2", "audio", 2, own)):
            k = _add(i, "link")
            for tag, v in (("linkclipref", ref), ("mediatype", kind), ("trackindex", track), ("clipindex", place)):
                _add(k, tag, v)
    track = _add(video, "track")
    for i, c in enumerate(clips):
        if c["fade"]:
            _transition(track, c["at"], c["fade"], False)
        a, b = cut[i]
        links_to = item(track, f"v{i + 1}", c, a, b, c["start"] + a - c["at"], c["size"], c["sound"])
        if c["sound"]:
            links(links_to, i + 1)
    for side in (1, 2):
        track = _add(audio, "track")
        for i, c in enumerate(clips):
            if not c["sound"]:
                continue
            if c["fade"] and clips[i - 1]["sound"]:
                _transition(track, c["at"], c["fade"], True)
            a, b = cut[i]
            e = item(track, f"a{i + 1}-{side}", c, a, b, c["start"] + a - c["at"], c["size"], True)
            _level(e, c["volume"], [])
            s = _add(e, "sourcetrack")
            _add(s, "mediatype", "audio")
            _add(s, "trackindex", side)
            links(e, i + 1)
    k = 0
    for row in lanes(sounds):
        for side in (1, 2):
            track = _add(audio, "track")
            for j, x in enumerate(row):
                e = item(track, f"s{k + j + 1}-{side}", x, x["at"], x["at"] + x["n"], x["first"], None, True)
                _level(e, x["volume"], x["points"])
                s = _add(e, "sourcetrack")
                _add(s, "mediatype", "audio")
                _add(s, "trackindex", side)
        k += len(row)
    E.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + E.tostring(root, encoding="utf-8")


def hand_over(f: F.Film, xml: Path, name: str, *, run: Callable[[list[str]], int], report: Callable[..., None], ffmpeg: str, probe: Callable[[str], dict]) -> None:
    folder, made = media_folder(xml), []
    folder.mkdir(parents=True, exist_ok=True)
    at, wide = F.starts(f.clips), max(2, len(str(len(f.clips))))
    clips = []
    for i, c in enumerate(f.clips):
        report(.9 * i / max(1, len(f.clips)), "cutting")
        to = folder / f"{i + 1:0{wide}d}_{_safe(c.name)}{Path(c.path).suffix.lower() if _own_file(c) else '.mov'}"
        row = {"name": c.name, "file": to, "at": at[i], "n": c.frames, "fade": c.fade}
        if _own_file(c):
            shutil.copyfile(c.path, to)
            whole = int(c.info.get("frames") or 0) or round(F._num(c.info.get("duration"), 0) * FPS)
            row |= {"start": c.start, "whole": max(c.end, whole), "size": (int(c.info.get("width") or f.size[0]), int(c.info.get("height") or f.size[1])),
                    "sound": bool(c.info.get("has_audio")), "volume": max(0.0, F._num(c.edit.get("volume"), 1))}
        else:
            if c.still and not c.path:
                c = replace(c, path=F.slate(c.name, f.size, str(folder / f"{to.stem}.png")))
                made.append(c.path)
            if run(F.clip_part(ffmpeg, c, f.size, str(to))):
                raise RuntimeError(f"{c.name}: ffmpeg")
            row |= {"start": 0, "whole": c.frames, "size": f.size, "sound": True, "volume": 1.0}
        clips.append(row)
    sounds, total = [], (at[-1] + f.clips[-1].frames if f.clips else 0)
    for k, x in enumerate(f.sounds):
        length = F._num((probe(x["file"]) or {}).get("duration"), 0)
        begin = F._num(x.get("start"), 0) - f.offset
        first = F._num(x.get("in"), 0) + max(0.0, -begin)
        last = min(v for v in (F._num(x.get("out"), 0), length) if v > 0) if length > 0 or F._num(x.get("out"), 0) > 0 else 0.0
        a = round(max(0.0, begin) * FPS)
        n = min(total - a, int((last - first) * FPS + .5))
        if n <= 0:
            continue
        src = Path(x["file"])
        title = _safe(str(x.get("name") or src.stem))
        to = folder / f"{x.get('track') or 'sound'}_{k + 1:02d}_{title}{src.suffix.lower()}"
        shutil.copyfile(src, to)
        sounds.append({"name": title, "file": to, "at": a, "n": n, "first": round(first * FPS), "whole": max(round(length * FPS), round(first * FPS) + n), "volume": max(0.0, F._num(x.get("volume"), 1)),
                       "points": loudness(x, first, first + n / FPS), "track": x.get("track")})
    for p in made:
        os.unlink(p)
    part = xml.with_name(f"{xml.name}.part")
    part.write_bytes(timeline(name, clips, sounds, f.size))
    os.replace(part, xml)
