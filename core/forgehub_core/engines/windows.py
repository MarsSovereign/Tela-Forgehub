"""A long shot made in windows: tela splits the clip into overlapping parts and renders them all in one job.

Between the texts of the windows stands " || "; the form keeps each on lines of its own. tela drops an empty text and moves the
later ones up, so an empty one is filled with the text before it.
"""
from __future__ import annotations

import re
from typing import Callable

SEP = "\n||\n"
MODES = ("standard", "multiref", "fl2va")        # the ways of rendering whose length the form decides


def beats(prompt: str) -> list[str]:
    return re.split(r"\s\|\|(?=\s|$)\s?", prompt or "")


def each(prompt: str, change: Callable[[str], str]) -> str:
    """The same change to the text of every window."""
    return SEP.join(map(change, beats(prompt)))


def filled(prompt: str) -> str:
    texts = [x.strip() for x in beats(prompt)]
    if len(texts) < 2:
        return prompt
    last = next((x for x in texts if x), "")
    out = [last := x or last for x in texts]
    return out[0] if len(set(out)) == 1 else SEP.join(out)


def on(p) -> bool:
    """`p`: parameters, or a dict of them. "manual" is the WebUI's word for it."""
    get = p.get if isinstance(p, dict) else lambda k: getattr(p, k, None)
    return get("window_mode") == "manual"


def size(p) -> int:
    """Frames of one window as tela takes them: 17k+5, at least 39."""
    return 17 * max(2, (int(p.window_frames or 141) + 3) // 17) + 5


def flags(p) -> list[str]:
    f = ["--window-frames", str(size(p))]
    if int(p.window_overlap or 0) > 0:
        f += ["--window-overlap", str(int(p.window_overlap))]
    if (blend := (p.window_blend or "auto").strip().lower()) != "auto":
        f += ["--window-blend", blend]
    if (p.window_rope or "local").strip().lower() == "global":
        f += ["--window-rope", "global"]
    return f
