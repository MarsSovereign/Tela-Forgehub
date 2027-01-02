"""Subtitles of a film: the text is what was written, the times come from the recordings, or from listening where the model spoke."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from pathlib import Path
from typing import Callable

from . import film as F
from .audio.voice import said_in
from .engines.continuity import FPS
from .films import timing

WIDE = re.compile(r"[\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]")
STOPS = "。！？!?；;…"
BREAKS = STOPS + "，,、：:"
ROW = 36                                   # columns of a row on the screen; a Chinese character takes two


def _cols(text: str) -> int:
    return sum(2 if WIDE.match(c) else 1 for c in text)


def pieces(text: str, most: int = ROW) -> list[str]:
    """A long line in parts that fit one row, broken after punctuation where there is some, else between words."""
    text = text.strip()
    if _cols(text) <= most:
        return [text] if text else []
    half, best = _cols(text) / 2, None
    for i in range(1, len(text)):
        a = text[i - 1]
        ok = 0 if a in STOPS else 1 if a in BREAKS else 2 if a == " " else 3 if WIDE.match(a) and WIDE.match(text[i]) and text[i] not in BREAKS else None
        if ok is None or text[i] in BREAKS:
            continue
        score = abs(_cols(text[:i]) - half) + ok * most / 6
        if best is None or score < best[0]:
            best = (score, i)
    return [*pieces(text[:best[1]], most), *pieces(text[best[1]:], most)] if best else [text]


def rows(lines: list[dict]) -> list[dict]:
    """Lines in the order they are said, long ones cut into rows, each for as long as its words take, or its share of the text where they are not known."""
    out = []
    for x in sorted(lines, key=lambda y: y["start"]):
        parts = pieces(x["text"])
        whole, at, seen = sum(map(_cols, parts)) or 1, x["start"], 0
        for p in parts:
            end, text = at + (x["end"] - x["start"]) * _cols(p) / whole, p.strip()
            begin = max(0, x["text"].find(text, seen))
            seen = begin + len(text)
            words = [{**w, "from": w["from"] - begin, "to": w["to"] - begin} for w in x.get("words") or [] if begin <= w["from"] < seen]
            out.append({"who": x.get("who", ""), "text": text, "start": words[0]["start"] if words else at, "end": words[-1]["end"] if words else end, **({"words": words} if words else {})})
            at = end
    for a, b in zip(out, [*out[1:], None]):          # long enough to be read, and gone before the next one
        want = max(a["end"] + .15, a["start"] + 1)
        a["end"] = round(min(want, b["start"]) if b and b["start"] > a["start"] + .2 else want, 3)
        a["start"] = round(a["start"], 3)
    return out


def placed(x: dict, when: Callable[[float], float]) -> dict:
    """A line with its times, and those of its words, moved into the film."""
    words = [{"from": w["from"], "to": w["to"], "start": when(w["start"]), "end": when(w["end"])} for w in x.get("words") or [] if "from" in w]
    return {"who": x.get("who", ""), "text": x["text"], "start": when(x["start"]), "end": when(x["end"]), **({"words": words} if words else {})}


class Captions:
    """What is said in a film. Clips the model spoke in are listened to once; the result is kept in data/heard."""

    def __init__(self, data: dict, film: F.Film, *, absolute: Callable[[str], str], keep: Path, songs: bool = False):
        """songs: what is sung on the sound tracks counts too (subtitles yes, music that steps back for speech no)."""
        self.data, self.film, self.keep = data, film, keep
        self.heard = {Path(absolute(a["file"])).name: a["heard"] for a in data["assets"] if (a.get("heard") or {}).get("lines") and a.get("label") == "speech"}
        self.tracks = dict(self.heard)                          # what the clips on the sound tracks say
        for x in data.get("films") or []:                       # timed when the film was made
            if lines := (x.get("timing") or {}).get("lines"):
                file = x["narration"] if x["kind"] == "story" else x["song"] if songs else ""
                if file:
                    self.tracks.setdefault(Path(absolute(file)).name, {"lines": lines})
        if songs:
            self.tracks = {Path(absolute(a["file"])).name: a["heard"] for a in data["assets"] if (a.get("heard") or {}).get("lines")} | self.tracks
        self.shift = [x / FPS for x in F.starts(film.clips)]

    def take(self, c: F.Clip) -> dict:
        s = self.data["shots"][c.shot]
        return next((t for t in s["takes"] if t["id"] == c.take), s)

    def recorded(self, c: F.Clip) -> list[dict] | None:
        p = self.take(c).get("params") or {}
        got = self.heard.get(Path(str(p.get("audio_file") or "")).name) if p.get("audio_mode") == "custom_file" else None
        at = float(p.get("audio_start") or 0)
        return [{**x, "start": x["start"] - at, "end": x["end"] - at} for x in got["lines"]] if got else None

    def written(self, c: F.Clip) -> list[dict]:
        p = self.take(c).get("params") or {}
        if p.get("audio_mode") in ("custom_file", "none") or float(c.edit.get("volume", 1) or 0) <= 0 or not c.info.get("has_audio"):
            return []
        said = lambda prompt: [x for x in said_in(str(prompt or ""), self.data["characters"]) if timing.tokens(x["text"])]         # noqa: E731
        sent, own = said(p.get("prompt")), said(self.data["shots"][c.shot]["params"].get("prompt"))
        # what was sent has the looks of the characters where the shot's text has their names
        return own if [x["text"] for x in own] == [x["text"] for x in sent] else sent

    def _kept(self, c: F.Clip) -> Path:
        st = Path(c.path).stat()
        return self.keep / f"{hashlib.sha1(f'{c.path}|{st.st_mtime_ns}|{st.st_size}'.encode()).hexdigest()}.json"

    def unheard(self) -> list[F.Clip]:
        return [c for c in self.film.clips if self.recorded(c) is None and self.written(c) and not self._kept(c).is_file()]

    def lines(self, listen: Callable[[F.Clip, str], dict] | None) -> list[dict]:
        """listen(clip, language) -> {words: [{word, start, end}]}; None: what was not listened to yet is left out."""
        out, f = [], self.film
        for c, begin in zip(f.clips, self.shift):
            said = self.recorded(c)
            if said is None:
                said = self.written(c)
                if said:
                    kept = self._kept(c)
                    if not kept.is_file():
                        if listen is None:
                            continue
                        got = listen(c, timing.language_of("\n".join(x["text"] for x in said)))
                        kept.parent.mkdir(parents=True, exist_ok=True)
                        kept.write_text(json.dumps({"words": got.get("words") or []}, ensure_ascii=False), encoding="utf-8")
                    said = timing.align(said, json.loads(kept.read_text(encoding="utf-8"))["words"], float(c.info.get("duration") or 0))
                    said = [x for x in said if x["heard"] > 0]               # written, but the model did not say it
            a, b = c.start / FPS, c.end / FPS
            out += [placed(x, lambda t: begin + (min(b, max(a, t)) - a) / c.speed)      # noqa: B023
                    for x in said if min(b, x["end"]) - max(a, x["start"]) > .1]
        total = self.shift[-1] + f.clips[-1].frames / FPS if f.clips else 0
        for s in f.sounds:
            got = self.tracks.get(Path(s["file"]).name)
            if not got:
                continue
            at, lo = float(s.get("start") or 0) - f.offset, float(s.get("in") or 0)
            hi = float(s.get("out") or 0) or 1e6
            out += [placed(x, lambda t: min(total, max(0.0, at + min(hi, max(lo, t)) - lo)))      # noqa: B023
                    for x in got["lines"] if min(hi, x["end"]) - max(lo, x["start"]) > .1 and at + x["end"] - lo > 0 and at + x["start"] - lo < total]
        return rows(out)


def listener(caps: Captions, run: Callable[[list[str]], int], report: Callable, *, ffmpeg: str, settings, tmp: Path, span: tuple[float, float] = (0, .3)) -> Callable[[F.Clip, str], dict]:
    from .audio import local
    todo, done = max(1, len(caps.unheard())), [0]

    def listen(c: F.Clip, lang: str) -> dict:
        report(span[0] + (span[1] - span[0]) * done[0] / todo, "listening", c.name)
        done[0] += 1
        with local.heard(run, ffmpeg, c.path, tmp) as wav:
            return local.read(run, settings, "listen", wav, tmp / f"heard_{secrets.token_hex(4)}.json", lang=lang, speech="1")
    return listen


def duck(lines: list[dict], begin: float, end: float, low: float = .35, tail: float = 0) -> list[list[float]]:
    """A volume curve for music between two seconds of itself that steps back while somebody speaks."""
    spans: list[list[float]] = []
    for x in sorted(lines, key=lambda y: y["start"]):
        if x["end"] <= begin or x["start"] >= end:
            continue
        if spans and x["start"] - spans[-1][1] < 1.5:                 # no coming up for a breath between two sentences
            spans[-1][1] = max(spans[-1][1], x["end"])
        else:
            spans.append([x["start"], x["end"]])
    pts: list[list[float]] = [[begin, 1]]
    for a, b in spans:
        a, b = max(begin, a), min(end, b)
        if a - .3 > pts[-1][0]:
            pts.append([a - .3, 1])
        elif len(pts) == 1:
            pts[0][1] = low
        pts += [[a, low], [b, low]]
        if b + .6 < end:
            pts.append([b + .6, 1])
    if pts[-1][0] < end:
        pts.append([end, pts[-1][1]])
    return [[round(t, 3), v] for t, v in pts]


def translate(lines: list[dict], target: str, keep: Path, both: bool = False) -> list[dict]:
    """The rows in another language, or with it underneath. The same rows are translated once; the result is kept in data/heard."""
    from .audio import voice
    if not lines:
        return lines
    rows_ = [{"text": x["text"], "slot_seconds": round(x["end"] - x["start"], 2)} for x in lines]
    kept = keep / f"tr_{hashlib.sha1(json.dumps([target, [x['text'] for x in lines]]).encode()).hexdigest()}.json"
    if kept.is_file():
        got = json.loads(kept.read_text(encoding="utf-8"))
    else:
        got = voice.translated(rows_, target, voice.SUBS)
        keep.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    return [{**x, "under": y} if both else {**{k: v for k, v in x.items() if k != "words"}, "text": y} for x, y in zip(lines, got)]


def srt(lines: list[dict], names: bool = False) -> str:
    from .audio.local import subtitles
    return subtitles([{**x, "text": _named(x, names) + (f"\n{x['under']}" if x.get("under") else "")} for x in lines])


def _named(x: dict, names: bool) -> str:
    return f"{x['who']}{'：' if WIDE.search(x['who'] + x['text']) else ': '}{x['text']}" if names and x["who"] else x["text"]


def ass(lines: list[dict], width: int, height: int, *, font: str = "", size: float = 0, color: str = "", bottom: float = 0, names: bool = False, fill: bool = False) -> str:
    """size and bottom in percent of the picture's height; color as #rrggbb. fill: words take their color as they are said."""
    def ts(t: float) -> str:
        cs = int(round(max(t, 0) * 100))
        return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"
    px = max(10, round(height * size / 100 if size else min(height * .06, width * .9 / (ROW / 2 + 1))))
    m = re.fullmatch(r"#?([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", color or "") or re.match("(ff)(ff)(ff)", "ffffff")
    full = f"&H00{m[3]}{m[2]}{m[1]}".upper()
    if fill and full == "&H00FFFFFF":            # white on white shows nothing
        full = "&H0070D2FF"
    head = ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n" f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Said,{(font or 'Microsoft YaHei').replace(',', ' ')},{px},{full},{'&H30FFFFFF' if fill else full},&H20000000,&H80000000,0,0,0,0,100,100,0,0,1,{max(1, px * .07):.1f},{px * .03:.1f},2,{round(width * .05)},{round(width * .05)},"
            f"{round(height * (bottom or 6) / 100)},1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    clean = lambda s: s.replace("\\", "\\\u2060").replace("{", "(").replace("}", ")").replace("\n", " ")      # noqa: E731
    def filled(x: dict) -> str:
        """The row in pieces that fill one after the other; what stands before a word or behind it goes with it."""
        words, out = x["words"], clean(_named({**x, "text": ""}, names))
        out += f"{{\\k{max(0, round((words[0]['start'] - x['start']) * 100))}}}"
        for w, n in zip(words, [*words[1:], None]):
            out += f"{{\\kf{max(1, round(((n['start'] if n else w['end']) - w['start']) * 100))}}}{clean(x['text'][0 if w is words[0] else w['from']:n['from'] if n else len(x['text'])])}"
        return out
    text = lambda x: (filled(x) if fill and x.get("words") else clean(_named(x, names))) + (f"\\N{{\\fs{round(px * .75)}}}{clean(x['under'])}" if x.get("under") else "")      # noqa: E731
    return head + "".join(f"Dialogue: 0,{ts(x['start'])},{ts(x['end'])},Said,{x['who'].replace(',', ' ')},0,0,0,,{text(x)}\n" for x in lines)


def names_ass(rows: list[tuple[str, int, int]], width: int, height: int, fps: int) -> str:
    """(name, first frame, frames): what is not rendered yet says in the corner which shot it is, and how long."""
    px = max(12, round(min(width, height) * .038))
    ts = lambda n: f"{n // fps // 3600}:{n // fps // 60 % 60:02}:{n // fps % 60:02}.{round(n % fps * 100 / fps):02}"      # noqa: E731
    clean = lambda s: s.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")      # noqa: E731
    return ("[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n" f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Shot,Microsoft YaHei,{px},&H00FFFFFF,&H00FFFFFF,&H60000000,&H60000000,0,0,0,0,100,100,0,0,3,{px * .3:.0f},0,7,{px},{px},{px},1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            + "".join(f"Dialogue: 0,{ts(a)},{ts(a + n)},Shot,,0,0,0,,{clean(name)}  {n / fps:.1f}s\n" for name, a, n in rows))


def burn_filter(path: str) -> str:
    """The file's path as ffmpeg wants it inside a filter: escaped for the filter, then for the graph."""
    p = path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    return "ass=filename=" + re.sub(r"([\\',;\[\]])", r"\\\1", p)
