"""Songs from ACE Music: what the form says -> its command line, and what comes back."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

MODELS = ("flash", "ace-step-1.5", "yue2", "ace-step-1.0")
PLAN_FIELDS = ("caption", "bpm", "keyscale", "timesignature", "duration", "language")
SCORES = {"abc": ".abc", "midi": ".mid", "musicxml": ".musicxml"}


class MusicParams(BaseModel):
    prompt: str = ""
    lyrics: str = ""
    duration: float = 0            # seconds; 0: the model decides
    seed: int = -1
    batch_count: int = 1
    plan: dict[str, Any] = Field(default_factory=dict)      # the fields that are fixed; empty ones are the model's
    abc: bool = False              # writes a score first, and keeps it
    score: str = ""                # ABC notation to follow
    cover: str = ""                # a song to cover
    song: str = ""                 # ACE's id of the song a retake starts from
    at: float = 0                  # seconds kept in a retake
    # how the engine is started
    model: str = ""
    lora: str = ""
    lora_scale: float = 1
    dit_lora: str = ""             # for the part of Flash that makes the sound, next to the language model's
    dit_lora_scale: float = 1
    precision: str = ""
    staged: bool = False


def missing_inputs(p: MusicParams) -> list[str]:
    if p.song:
        return [] if p.at > 0 else ["at"]
    return [] if p.prompt.strip() or p.lyrics.strip() or p.cover or p.score.strip() else ["prompt"]


def start_options(p: MusicParams) -> list[str]:
    o = ["--model", p.model] if p.model in MODELS else []
    for flag, lora, scale in (("--lora", p.lora, p.lora_scale), ("--dit-lora", p.dit_lora, p.dit_lora_scale)):
        if lora:
            o += [flag, lora, *([f"{flag}-scale", f"{scale:g}"] if scale != 1 else [])]
    if p.precision:
        o += ["--precision", p.precision]
    return [*o, *(["--staged"] if p.staged else [])]


def plan_text(plan: dict[str, Any]) -> str:
    """ACE's plan file: `field: value` per line."""
    return "\n".join(f"{k}: {str(plan[k]).strip()}" for k in PLAN_FIELDS if str(plan.get(k) or "").strip()) + "\n"


def read_plan(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        k, sep, v = line.partition(":")
        if sep and not line.startswith("#") and k.strip() in PLAN_FIELDS:
            out[k.strip()] = v.strip()
    return out


def song_command(exe: str, p: MusicParams, out: str, *, lyrics_file: str = "", plan_file: str = "", score_file: str = "", score_out: str = "", plan_only: bool = False) -> list[str]:
    if p.song:
        cmd = [exe, "retake", p.song, "--at", f"{p.at:g}"]
    else:
        cmd = [exe, "plan" if plan_only else "run", *([p.prompt.strip()] if p.prompt.strip() else [])]
        cmd += ["--lyrics-file", lyrics_file] if lyrics_file else []
        cmd += ["--duration", f"{p.duration:g}"] if p.duration > 0 else []
        cmd += ["--plan", plan_file] if plan_file else []
        cmd += ["--score", score_file] if score_file else []
        cmd += ["--cover", p.cover] if p.cover else []
        cmd += ["--abc"] if p.abc and not plan_only else []
    if p.seed >= 0:
        cmd += ["--seed", str(p.seed)]
    if score_out:
        cmd += ["--score-output", score_out]
    return [*cmd, *([] if plan_only else ["--json"]), "-o", out]


def seconds_done(line: str) -> float | None:
    m = re.match(r"\s*Audio:\s*([\d.]+)\s*s", line)
    return float(m[1]) if m else None


def score_files(out: str) -> dict[str, str]:
    return {k: str(Path(out).with_suffix(ext)) for k, ext in SCORES.items()}
