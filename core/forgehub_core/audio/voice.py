"""Speech from VoiceStudio: saved voices, reading aloud, voice conversion and dubbing into another language."""
from __future__ import annotations

import json
import re
import wave
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel

from ..characters import _hits
from ..films.timing import language_of
from .programs import EngineError, last_json


class SpeakParams(BaseModel):
    text: str = ""
    voice: str = ""
    engine: str = ""
    language: str = ""
    speed: float = 1
    seed: int = -1
    instruct: str = ""             # how it is said
    batch_count: int = 1
    dialogue: bool = False         # every line begins with who says it: "Ann: ..." or "Ann (angry): ..."
    cast: dict[str, str] = {}      # who -> voice, where it is not the character's own
    gap: float = 0.35              # seconds of silence between two lines


SAID = re.compile(r"^\s*@?([^:：()（）]{1,30}?)\s*(?:[(（]([^)）]*)[)）])?\s*[:：]\s*(.+)$")


def said(text: str) -> list[dict]:
    """The lines of a dialogue. One without a name goes on with the speaker before it."""
    out: list[dict] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        m = SAID.match(raw)
        if m:
            out.append({"who": m[1].strip(), "how": (m[2] or "").strip(), "text": m[3].strip()})
        else:
            out.append({"who": out[-1]["who"] if out else "", "how": out[-1]["how"] if out else "", "text": raw.strip()})
    return out


TAG = re.compile(r"\(S(\d+)\)")
LINE = re.compile(r"<d>\s*(?:\[[^\]]*\])?\s*(.*?)\s*</d>", re.S)


def said_in(prompt: str, people: list[dict]) -> list[dict]:
    """The spoken lines of a shot's prompt: `@Ann (S1) says: <d>[English] ...</d>`. (S1) alone is whoever had that number before."""
    out, numbers, at = [], {}, 0
    for m in LINE.finditer(prompt):
        before = prompt[at:m.start()]
        tags, named = list(TAG.finditer(before)), list(_hits(before, people))
        who = named[-1][1]["name"] if named else ""
        if tags:
            near = [h for h in named if h[0].end() <= tags[-1].start()]
            if near and not before[near[-1][0].end():tags[-1].start()].strip():      # "@Ann (S1)"
                numbers[tags[-1][1]] = near[-1][1]["name"]
            who = numbers.get(tags[-1][1]) or who
        if m[1].strip():
            out.append({"who": who, "how": "", "text": " ".join(m[1].split())})
        at = m.end()
    return out


def join_wavs(parts: list[str], out: str, gap: float, lead: float = 0) -> list[tuple[float, float]]:
    """Recordings of one format behind each other, after `lead` seconds of silence; where each one begins and ends."""
    spans, at = [], 0
    with wave.open(out, "wb") as w:
        for i, f in enumerate(parts):
            with wave.open(f, "rb") as r:
                if not i:
                    w.setparams(r.getparams())
                rate, size = r.getframerate(), r.getsampwidth() * r.getnchannels()
                if n := round(max(0.0, gap if i else lead) * rate):
                    w.writeframes(bytes(n * size))
                    at += n
                w.writeframes(r.readframes(r.getnframes()))
                spans.append((at / rate, (at + r.getnframes()) / rate))
                at += r.getnframes()
    return spans


def fill_wav(path: str, seconds: float) -> None:
    """Silence behind the recording until it is that long."""
    with wave.open(path, "rb") as r:
        how, sound, short = r.getparams(), r.readframes(r.getnframes()), round(seconds * r.getframerate()) - r.getnframes()
    if short > 0:
        with wave.open(path, "wb") as w:
            w.setparams(how)
            w.writeframes(sound + bytes(short * how.sampwidth * how.nchannels))


class DubParams(BaseModel):
    src: str = ""
    target: str = ""               # ISO code of the language it is spoken in afterwards
    source: str = ""
    provider: str = ""
    quality: str = "fast"
    voice: str = ""                # empty: each speaker's own voice
    background: bool = True        # music and noise stay
    segments: list[dict] = []      # an edited translation; empty: made from the recording


def speak_command(exe: str, p: SpeakParams, text_file: str, out: str) -> list[str]:
    cmd = [exe, "speak", "--text-file", text_file, "--voice", p.voice, "--json", "--timeout", "3600", "-o", out, "--overwrite"]
    for flag, v in (("--engine", p.engine), ("--language", p.language), ("--instruct", p.instruct)):
        cmd += [flag, v] if v else []
    if p.speed != 1:
        cmd += ["--speed", f"{p.speed:g}"]
    return [*cmd, *(["--seed", str(p.seed)] if p.seed >= 0 else [])]


def convert_command(exe: str, src: str, voice: str, out: str, keep: bool = False, lang: str = "") -> list[str]:
    """keep: the recording itself is re-voiced, with its pauses and melody; otherwise its words are spoken again.
    lang: what is spoken in it. Left out, VoiceStudio hears it in the new voice's language (Chinese became English);
    a code it does not know makes it listen for itself."""
    return [exe, "audio", "convert-voice", src, "--field", f"profile_id={voice}", "--field", f"language={lang or 'und'}", *(["--field", "keep_delivery=true"] if keep else []), "--timeout", "3600", "-o", out, "--overwrite"]


def voices_of(raw: Any) -> list[dict]:
    rows = raw if isinstance(raw, list) else next((raw[k] for k in ("voices", "profiles", "items", "data") if isinstance(raw.get(k), list)), [])
    return [{"id": str(v.get("id") or v.get("profile_id") or v.get("name")), "name": str(v.get("name") or v.get("id")), "language": v.get("language") or "",
             "engine": v.get("engine") or "", "desc": v.get("description") or v.get("instruct") or ""} for v in rows if isinstance(v, dict)]


def segments_of(raw: Any) -> list[dict]:
    rows = raw if isinstance(raw, list) else (raw.get("segments") or raw.get("translated") or [])
    return [x for x in rows if isinstance(x, dict)]


DUB = "You translate dialogue for dubbing. Keep meaning, tone and names; each line must be speakable within its seconds. "
SUBS = ("You translate the subtitles of a film. The rows are shown one after another, and a sentence may run over several of them: read all of them first, then give each row its part, so that they read "
        "naturally in order and short enough for their seconds. Keep names and tone. ")


def translated(rows: list[dict], target: str, how: str = DUB) -> list[str]:
    """The lines in another language, from the user's own writing model, short enough for their time."""
    from fastapi import HTTPException

    from ..writer.split import chat, first_object
    ask = [{"id": i, "seconds": s["slot_seconds"], "text": s["text"]} for i, s in enumerate(rows)]
    try:
        d = first_object(chat(how +
                              'Answer with JSON only: {"lines": [{"id": 0, "text": "..."}]}, one entry for every id.',
                              f"Target language: {target}\n{json.dumps(ask, ensure_ascii=False)}", scene="translate",
                              fixed=how + 'Answer with JSON only: {"lines": [{"id": 0, "text": "..."}]}, one entry for every id.'))
    except HTTPException as e:
        raise EngineError(str(e.detail)) from None
    got = {str(x.get("id")): str(x.get("text") or "").strip() for x in d.get("lines") or [] if isinstance(x, dict)}
    out = [got.get(str(i), "") for i in range(len(rows))]
    if not all(out):
        raise EngineError("大模型漏翻了几句，再点一次")
    return out


class Dubbing:
    """upload -> transcribe -> translate -> speak -> export, each step one command."""

    def __init__(self, exe: str, run: Callable[[list[str]], tuple[int, list[str]]], tmp: Path):
        self.exe, self.run, self.tmp = exe, run, tmp

    def _ask(self, *args: str, body: dict | None = None) -> Any:
        cmd = [self.exe, "dub", *args, "--json", "--timeout", "3600"]
        f = self.tmp / f"dub_{id(self)}.json"
        if body is not None:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            cmd += ["--file", str(f)]
        try:
            code, lines = self.run(cmd)
        finally:
            f.unlink(missing_ok=True)
        if code != 0:
            from .programs import error_text
            raise EngineError(error_text("\n".join(lines[-30:])))
        return last_json(lines)

    def words(self, p: DubParams, video: bool) -> tuple[str, list[dict]]:
        """(job id, the translated lines)"""
        up = self._ask("upload", p.src, "--field", f"input_type={'video' if video else 'audio'}", "--field", f"separate_background={str(p.background).lower()}",
                       *(["--field", f"source_lang={p.source}"] if p.source else []))
        job = str(up.get("job_id") or up.get("id"))
        got = self._ask("transcribe", job)
        heard = segments_of(got)
        if not heard:
            raise EngineError("没有听到说话声")
        spoken = p.source or str((got.get("source_lang") if isinstance(got, dict) else "") or "") or language_of(" ".join(str(s.get("text", "")) for s in heard))
        if not spoken and p.provider != "llm":                         # it does not always say what it heard, and does not translate without
            raise EngineError("听不出原来说的是什么语言，请在「原语言」里选一个")
        rows = [{"id": str(s.get("id") or i), "text": s.get("text", ""), "start": s.get("start", 0), "end": s.get("end", 0),
                 "slot_seconds": round(float(s.get("end", 0)) - float(s.get("start", 0)), 3)} for i, s in enumerate(heard)]
        if p.provider == "llm":
            return job, [{**s, "original": s["text"], "text": t} for s, t in zip(rows, translated(rows, p.target))]
        done = segments_of(self._ask("translate", body={"segments": rows, "target_lang": p.target, "job_id": job, "quality": p.quality or "fast",
                                                         **({"provider": p.provider} if p.provider else {}), "source_lang": spoken}))
        wrong = next((str(s["error"]) for s in done if s.get("error")), "")
        if wrong:                                                      # it hands back the original text then
            raise EngineError(f"翻译没成功，可以在「谁来翻译」里换一个：{wrong}")
        text = {str(s.get("id")): s.get("translated") or s.get("text") or "" for s in done}
        return job, [{**s, "original": s["text"], "text": text.get(s["id"], s["text"])} for s in rows]

    def speak(self, job: str, p: DubParams, lines: list[dict]) -> None:
        self._ask("generate", job, body={"segments": [{"start": s["start"], "end": s["end"], "text": s["text"], "profile_id": p.voice} for s in lines],
                                         "segment_ids": [str(s.get("id") or i) for i, s in enumerate(lines)], "language": p.target, "language_code": p.target,
                                         "auto_fit_overflow": True})   # a line a little too long is sped up, pitch kept; the default fails the whole dub

    def save(self, job: str, p: DubParams, out: str, video: bool) -> None:
        code, lines = self.run([self.exe, "dub", "export", job, "--format", "video" if video else "audio", "--language", p.target, "--timeout", "3600", "-o", out, "--overwrite"])
        if code != 0:
            raise EngineError(lines[-1] if lines else "export")
