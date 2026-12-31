"""How long a job will take, going by the ones like it that ran on this PC."""
from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

from .engines.compile_video import video_size
from .safe_files import write_text

KEEP = 400


def _pixels(p: dict) -> float:
    if p.get("aspect") == "source" and p.get("source_mp"):
        p = {**p, "megapixels": p["source_mp"]}
    if m := re.match(r"^\s*(\d+)\s*[x×*]\s*(\d+)\s*$", str(p.get("size") or "")) if p.get("aspect") == "custom" or p.get("megapixels") in ("custom", "", None) else None:
        return int(m[1]) * int(m[2])
    if m := re.match(r"^\s*([\d.]+)\s*(mp)?\s*$", str(p.get("megapixels") or "")):
        return float(m[1]) * 1e6
    w, h = video_size(str(p.get("aspect") or ""), str(p.get("megapixels") or ""), str(p.get("size") or "")).split("x")
    return int(w) * int(h)


def like(job) -> tuple[str, float]:
    """(what it is, how much of it): jobs of one sort take as long as there is to make."""
    p = job.params or {}
    if job.kind != "tela" or not p.get("checkpoint"):
        return f"{job.kind}|{(job.meta or {}).get('stage') or ''}", max(1.0, float(p.get("duration") or 0)) if job.kind == "ace" else 1.0
    seconds = float(p.get("seconds") or 0)
    sort = "|".join(str(x) for x in ("tela", Path(str(p["checkpoint"]).replace("\\", "/")).name, "video" if seconds else "image", p.get("steps") or 0,
                                     p.get("latent_upscaler") or "off", p.get("upscaler") or "off", bool(p.get("sigmas"))))
    return sort, _pixels(p) / 1e6 * max(seconds, 1) * max(1, int(p.get("batch_count") or 1))


class Pace:
    def __init__(self, file: Path):
        self.file = file
        try:
            self.past = [(str(k), float(much), float(took)) for k, much, took in json.loads(file.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            self.past = []

    def note(self, job) -> None:
        took = job.finished - job.started
        if job.status == "done" and not job.light and took >= 1:
            self.past = [*self.past, (*like(job), round(took, 1))][-KEEP:]
            try:
                write_text(self.file, json.dumps(self.past, ensure_ascii=False))
            except OSError:
                pass

    def expect(self, job) -> float:
        """Seconds; 0 when nothing like it ran yet."""
        sort, much = like(job)
        near = sorted((x for x in reversed(self.past) if x[0] == sort), key=lambda x: abs(x[1] - much) / max(x[1], much))[:5]
        # a part of the time is loading, whatever the size
        return round(statistics.median(took * (0.3 + 0.7 * much / m) for _, m, took in near), 1) if near else 0.0
