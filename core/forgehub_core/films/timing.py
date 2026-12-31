"""When each word of a song or narration is heard, and where to cut. Ported from the author's ComfyUI nodes (mv_timing.py).

The written text is the truth; listening only supplies the times. Cuts may fall on any frame: a shot renders on the
model's 17k+5 grid and is trimmed to what the film needs, so a cut can sit exactly on a beat or between two lines.
"""
from __future__ import annotations

import difflib
import math
import re

FPS = 24
SECTION = re.compile(r"\s*\[([^\]]+)\]\s*")
CJK = r"㐀-鿿぀-ヿ가-힯"
TOKEN = re.compile(rf"[{CJK}]|[^\W_{CJK}][^\W_{CJK}']*")
LINE_PAD = 0.08          # seconds kept clear around a line
SEGMENT_COST = 40.0      # every seam is a visible join: fewer, longer segments
IN_WORD_COST = 100.0     # through a word: only when nothing else fits
WORD_GAP_COST = 6.0      # between two words of a line
SECTION_BONUS = 8.0      # where the song changes section
BEAT_COST = 4.0          # as far off the beat as can be
WASTE_COST = 0.1         # per frame rendered and trimmed off


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text.lower().replace("’", "'"))


SCRIPTS = (("ja", "぀-ヿ"), ("ko", "가-힯"), ("zh", "㐀-鿿"), ("ru", "Ѐ-ӿ"), ("ar", "؀-ۿ"), ("hi", "ऀ-ॿ"), ("th", "฀-๿"), ("el", "Ͱ-Ͽ"), ("he", "֐-׿"))
COMMON = {
    "en": "the and you is to of it in that for we are this with have was not on", "es": "el la que de y los es en un una por con no se para las del está",
    "fr": "le la les et est une des vous je pas que dans pour nous ce il elle c'est", "de": "der die das und ist nicht ich wir sie ein eine zu mit auf es den für",
    "it": "il che di è la e un una non per sono con mi si gli della questo", "pt": "o que de e não uma os do da em um para com você está isso",
}


def language_of(text: str) -> str:
    """By its script, else by its little words; "" when neither tells."""
    for code, letters in SCRIPTS:
        if re.search(f"[{letters}]", text):
            return code
    words = tokens(text)
    score = {code: sum(w in set(few.split()) for w in words) for code, few in COMMON.items()}
    best = sorted(score, key=lambda c: -score[c])
    return best[0] if score[best[0]] > score[best[1]] else ""


def parse_lines(text: str) -> list[dict]:
    """The lines that are sung or said; a [Section] tag holds for the lines below it."""
    section, lines = "", []
    for raw in text.splitlines():
        while tag := SECTION.match(raw):                  # on a line of its own, or before the words
            section, raw = tag[1].strip(), raw[tag.end():]
        if tokens(raw):
            lines.append({"section": section, "text": raw.strip()})
    return lines


def sentences(text: str) -> str:
    """One sentence a line, for what is told rather than sung."""
    text = re.sub(r"([。！？!?…]+[”’」』）\"]*)[ \t]*(?=[^\s。！？!?…”’」』）\"])", r"\1\n", text)
    return re.sub(r"(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bSt)(?<!\bMrs)(\.[”’\"]*) +(?=[“\"]?[A-Z])", r"\1\n", text)


def _spans(text: str) -> list[tuple[str, int, int]]:
    low = text.lower().replace("’", "'")
    return [(m[0], m.start(), m.end()) for m in TOKEN.finditer(low if len(low) == len(text) else text)]


def _with_words(line: dict, times: list[tuple[float, float]], heard: list[bool]) -> dict:
    words = [{"start": round(a, 3), "end": round(b, 3), "from": i, "to": j, "heard": h} for (_, i, j), (a, b), h in zip(_spans(line["text"]), times, heard)]
    return {**line, "words": words, "start": words[0]["start"], "end": words[-1]["end"], "heard": round(sum(heard) / len(heard), 2)}


def align(lines: list[dict], words: list[dict], duration: float) -> list[dict]:
    """Every word of the text gets a time. What was not heard is spread between its neighbours."""
    flat = [t for line in lines for t in tokens(line["text"])]
    said = []
    for w in words:
        parts = tokens(w["word"])
        step = (w["end"] - w["start"]) / max(1, len(parts))
        said += [(p, w["start"] + i * step, w["start"] + (i + 1) * step) for i, p in enumerate(parts)]
    times: list = [None] * len(flat)
    for a, b, size in difflib.SequenceMatcher(None, flat, [s[0] for s in said], autojunk=False).get_matching_blocks():
        for k in range(size):
            times[a + k] = said[b + k][1:]
    heard = [t is not None for t in times]
    i = 0
    while i < len(times):
        if times[i]:
            i += 1
            continue
        j = i
        while j < len(times) and not times[j]:
            j += 1
        lo = times[i - 1][1] if i else max(0.0, times[j][0] - 0.4 * (j - i)) if j < len(times) else 0.0
        hi = times[j][0] if j < len(times) else min(duration, lo + 0.4 * (j - i))
        step = max(hi - lo, 0.0) / (j - i)
        for k in range(i, j):
            times[k] = (lo + (k - i) * step, lo + (k - i + 1) * step)
        i = j
    out, at = [], 0
    for line in lines:
        n = len(tokens(line["text"]))
        out.append(_with_words(line, times[at:at + n], heard[at:at + n]))
        at += n
    return out


def voiced(rms: list[float], hop: float, gap: float = 0.3, shortest: float = 0.25) -> list[list[float]]:
    """Where a vocal track is sung: louder than -20 dB under its loud part, small gaps closed."""
    loud = sorted(rms)[int(0.95 * (len(rms) - 1))] if rms else 0.0
    found, start = [], None
    for i, v in enumerate([*rms, 0.0]):
        if v > 0.1 * loud and start is None:
            start = i
        elif v <= 0.1 * loud and start is not None:
            found.append([start * hop, i * hop])
            start = None
    merged: list[list[float]] = []
    for p in found:
        if merged and p[0] - merged[-1][1] < gap:
            merged[-1][1] = p[1]
        else:
            merged.append(p)
    return [p for p in merged if p[1] - p[0] >= shortest]


def sung(voice: list[float], mix: list[float]) -> bool:
    """Whether the vocal track of a song has a voice at all: what is separated out of music alone is some 40 dB below it, a voice about 1 dB."""
    loud = [sorted(x)[int(0.95 * (len(x) - 1))] if x else 0.0 for x in (voice, mix)]
    return loud[0] > 0.05 * loud[1]


def align_by_phrases(lines: list[dict], phrases: list[list[float]]) -> list[dict]:
    """When the words cannot be made out: the lines, in order, go onto the sung phrases, each about as long as its text."""
    phrases = [list(p) for p in phrases]
    if not phrases:
        return []
    while len(phrases) < len(lines):
        k = max(range(len(phrases)), key=lambda i: phrases[i][1] - phrases[i][0])
        a, b = phrases[k]
        phrases[k:k + 1] = [[a, (a + b) / 2], [(a + b) / 2, b]]
    sizes = [len(tokens(x["text"])) for x in lines]
    rate = sum(b - a for a, b in phrases) / sum(sizes)
    n, m, inf = len(lines), len(phrases), float("inf")
    best = [[inf] * (m + 1) for _ in range(n + 1)]
    back = [[0] * (m + 1) for _ in range(n + 1)]
    best[0][0] = 0.0
    for i in range(1, n + 1):
        for k in range(i, m - (n - i) + 1):
            for j in range(i - 1, k):
                if best[i - 1][j] < inf:
                    cost = best[i - 1][j] + (phrases[k - 1][1] - phrases[j][0] - rate * sizes[i - 1]) ** 2
                    if cost < best[i][k]:
                        best[i][k], back[i][k] = cost, j
    spans, k = [], m
    for i in range(n, 0, -1):
        spans.append((phrases[back[i][k]][0], phrases[k - 1][1]))
        k = back[i][k]
    out = []
    for line, size, (a, b) in zip(lines, sizes, reversed(spans)):
        step = (b - a) / size
        out.append(_with_words(line, [(a + i * step, a + (i + 1) * step) for i in range(size)], [False] * size))
    return out


def cut_cost(t: float, lines: list[dict]) -> float:
    for a, b in zip(lines, [*lines[1:], None]):
        bonus = -SECTION_BONUS if b is not None and a["section"] != b["section"] else 0.0
        if b is not None and a["end"] - LINE_PAD <= t <= b["start"] + LINE_PAD:
            return bonus if a["end"] <= t <= b["start"] else 2.0 + bonus
        if a["start"] - LINE_PAD < t < a["end"] + LINE_PAD:
            return WORD_GAP_COST if a.get("heard", 1) and any(w["end"] - 0.04 <= t <= n["start"] + 0.04 for w, n in zip(a["words"], a["words"][1:])) else IN_WORD_COST
    return 0.0


def cut(lines: list[dict], duration: float, shortest: float, longest: float, beats: list[float] = ()) -> list[dict]:
    """Segments end to end over the whole recording: [{start, end, frames, section, lines}] in seconds and frames."""
    total = max(1, round(duration * FPS))
    lo, hi = max(5, round(shortest * FPS)), max(round(shortest * FPS), round(longest * FPS))
    costs = []
    for f in range(total + 1):
        t = f / FPS
        off = min((abs(t - b) for b in beats), default=0.0)
        costs.append(cut_cost(t, lines) + (BEAT_COST * min(off, 0.15) / 0.15 if beats else 0))
    costs[total] = 0.0
    inf = float("inf")
    best, back = [inf] * (total + 1), [0] * (total + 1)
    best[0] = 0.0
    for q in range(1, total + 1):
        for f in range(1 if q == total else lo, hi + 1):
            p = q - f
            if p < 0:
                break
            if best[p] < inf:
                c = best[p] + SEGMENT_COST + costs[q] + WASTE_COST * ((5 - f) % 17) + (30 if f < lo else 0)
                if c < best[q]:
                    best[q], back[q] = c, p
    bounds = [total]
    while bounds[-1]:
        bounds.append(back[bounds[-1]])
    bounds.reverse()
    return [segment(lines, a, b) for a, b in zip(bounds, bounds[1:])]


def lay(shots: list[dict], lines: list[dict], longest: float) -> tuple[list[dict], list[dict]] | None:
    """A narration spread over shots that have lengths of their own: every line starts with the shot that asks for it ("tell", numbers from 1).
    Gives the shots with the frames they need, and the lines with "in", "out" (in the recording) and "at" (in the film).
    None when the shots cannot be made long enough for it."""
    want, at_shot = {}, 0
    for i, s in enumerate(shots):
        for n in s.get("tell") or []:
            want.setdefault(n, i)
    where = []
    for n in range(1, len(lines) + 1):                    # in order; one that was forgotten goes with the line before it
        at_shot = max(at_shot, want.get(n, at_shot))
        where.append(at_shot)
    frames, most, out, free = [s["frames"] for s in shots], round(longest * FPS), [], 0.0
    for i in range(len(shots)):
        begin = sum(frames[:i]) / FPS
        for k in (k for k, x in enumerate(where) if x == i):
            x, before, after = lines[k], lines[k - 1] if k else None, lines[k + 1] if k + 1 < len(lines) else None
            a = max(0.0, x["start"] - .15, (before["end"] + x["start"]) / 2 if before else 0.0)
            b = min(x["end"] + .25, (x["end"] + after["start"]) / 2 if after else x["end"] + .25)
            at = max(free, begin + (.3 if not k or where[k - 1] != i else 0))
            out.append({**x, "in": round(a, 3), "out": round(b, 3), "at": round(at, 3)})
            free = at + (b - a) + .1
        frames[i] = max(frames[i], min(most, math.ceil((free - begin) * FPS)))
    return ([{**s, "frames": n} for s, n in zip(shots, frames)], out) if free <= sum(frames) / FPS + .1 else None


def moved(line: dict) -> dict:
    """A laid line with its times in the film."""
    by = line["at"] - line["in"]
    return {**{k: v for k, v in line.items() if k not in ("in", "out", "at")}, "start": round(line["start"] + by, 3), "end": round(line["end"] + by, 3),
            "words": [{**w, "start": round(w["start"] + by, 3), "end": round(w["end"] + by, 3)} for w in line["words"]]}


def segment(lines: list[dict], a: int, b: int) -> dict:
    start, stop, parts = a / FPS, b / FPS, []
    for line in lines:
        ws = [w for w in line["words"] if start <= w["start"] < stop]
        if ws:
            whole = len(ws) == len(line["words"])
            parts.append({"text": line["text"] if whole else line["text"][ws[0]["from"]:ws[-1]["to"]], "section": line["section"],
                          "start": round(ws[0]["start"] - start, 2), "end": round(min(ws[-1]["end"], stop) - start, 2)})
    names = [x["section"] for x in parts]
    after = next((x["section"] for x in lines if x["start"] >= start), lines[-1]["section"] if lines else "")
    return {"start": round(start, 4), "end": round(stop, 4), "frames": b - a, "section": max(set(names), key=names.count) if names else after, "lines": parts}


def render_seconds(frames: int, joined: bool) -> float:
    """The length to ask for so that at least `frames` new ones come out; a shot joined over 22 frames gives 17k+17, others 17k+5."""
    k = max(1, -(-(frames - (17 if joined else 5)) // 17))
    return round((17 * k + 5) / FPS, 4)
