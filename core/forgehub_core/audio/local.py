"""Vocal separation, listening and beat finding: scripts/audio_worker.py in VoiceStudio's python, or another the user chose."""
from __future__ import annotations

import contextlib
import json
import secrets
from pathlib import Path
from typing import Any, Callable

from .. import installed
from .programs import EngineError

WORKER = str(Path(__file__).resolve().parents[1] / "scripts" / "audio_worker.py")
# some environments hold an onnx and a protobuf that disagree about their versions; both work together
ENV = {"TEMPORARILY_DISABLE_PROTOBUF_VERSION_CHECK": "true", "PYTHONUTF8": "1"}
LANGS = ("", "zh", "en", "ja", "ko", "yue", "fr", "de", "es", "it", "ru", "pt")


def find_python(settings: Any) -> str:
    return settings.audio_python or installed.voice_python()


def whisper(settings: Any) -> str:
    return settings.whisper_model or installed.voice_whisper()


def ready(settings: Any) -> dict[str, bool]:
    """What the sound tools need, by setting. No vocal model of the user's own: Demucs, which fetches itself."""
    py, model = find_python(settings), whisper(settings)
    return {"audio_python": bool(py) and Path(py).is_file(), "vocal_model": not settings.vocal_model or Path(settings.vocal_model).is_file(),
            "whisper_model": bool(model) and Path(model).exists()}


def worker(settings: Any, task: str, src: str, **args: str) -> list[str]:
    have, need = ready(settings), {"separate": "vocal_model", "listen": "whisper_model", "align": "whisper_model"}.get(task, "audio_python")
    for k in ("audio_python", need):
        if not have[k]:
            raise EngineError(f"missing:{k}")
    if task in ("listen", "align"):
        args = {"model": whisper(settings), **args}
    elif task == "separate":
        args = {"model": settings.vocal_model, **args}
        if not settings.vocal_model and (caches := installed.voice_caches()):
            args["cache"] = str(next((c for c in caches if (c / "models--adefossez--HTDemucs").is_dir()), caches[0]))
    speech = args.pop("speech", "")
    return [find_python(settings), "-I", WORKER, task, "--src", src, *[x for k, v in args.items() if v for x in (f"--{k}", v)], *(["--speech"] if speech else [])]


PLAIN = {".wav", ".flac", ".ogg", ".mp3"}


@contextlib.contextmanager
def heard(run: Callable[[list[str]], int], ffmpeg: str, src: str, tmp: Path):
    """The recording as a file every sound library opens: the sound of a video, or a format they do not know, is taken out first."""
    if Path(src).suffix.lower() in PLAIN:
        yield src
        return
    wav = tmp / f"heard_{secrets.token_hex(4)}.wav"
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        if run([ffmpeg, "-v", "error", "-y", "-i", src, "-vn", "-c:a", "pcm_s16le", str(wav)]) != 0 or not wav.is_file():
            raise EngineError("no_sound")
        yield str(wav)
    finally:
        wav.unlink(missing_ok=True)


def separate(run: Callable[[list[str]], int], settings: Any, src: str, vocals: str, rest: str) -> None:
    if run(worker(settings, "separate", src, vocals=vocals, rest=rest)) != 0 or not Path(vocals).is_file():
        raise EngineError("分离没有得到结果，详情见这条任务的日志")


def read(run: Callable[[list[str]], int], settings: Any, task: str, src: str, out: Path, **args: str) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        if run(worker(settings, task, src, out=str(out), **args)) != 0 or not out.is_file():
            raise EngineError("没有得到结果，详情见这条任务的日志")
        return json.loads(out.read_text(encoding="utf-8"))
    finally:
        out.unlink(missing_ok=True)


def _stamp(t: float, sep: str) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def subtitles(lines: list[dict]) -> str:
    return "\n".join(f"{i}\n{_stamp(x['start'], ',')} --> {_stamp(x['end'], ',')}\n{x['text']}\n" for i, x in enumerate(lines, 1))
