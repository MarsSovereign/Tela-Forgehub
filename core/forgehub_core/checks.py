"""Looks through the shots of a route for what usually needs a second look: pictures that stand still, go black or soft, a cut
inside a shot, a joined shot that drifts away from its chain, a joined seam that jumps. Works on small copies of the frames."""
from __future__ import annotations

import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import routes as R
from .engines import flow

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
W = flow.WIDTH


def read(ffmpeg: str, path: str, h: int, most: int = 0) -> np.ndarray:
    """(n, h, W, 3) Y, U, V."""
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-vf", f"scale={W}:{h}:flags=area,format=yuv444p", "-an", *(["-frames:v", str(most)] if most else []), "-f", "rawvideo", "-"],
                         capture_output=True, timeout=300, creationflags=NO_WINDOW).stdout
    n = len(raw) // (W * h * 3)
    return np.frombuffer(raw[:n * W * h * 3], np.uint8).reshape(n, 3, h, W).transpose(0, 2, 3, 1)


def measure(f: np.ndarray) -> dict:
    """What the rules need of a clip, frame by frame, and its small frames at both ends."""
    y = f[..., 0].astype(np.float32)
    lap = 4 * y[:, 1:-1, 1:-1] - y[:, :-2, 1:-1] - y[:, 2:, 1:-1] - y[:, 1:-1, :-2] - y[:, 1:-1, 2:]
    step = np.abs(np.diff(y, axis=0)).mean((1, 2)) if len(y) > 1 else np.zeros(0, np.float32)
    hist = np.stack([np.histogram(x, 32, (0, 256))[0] / x.size for x in y])
    return {"mean": f.reshape(len(f), -1, 3).mean(1), "bright": np.percentile(y, 98, axis=(1, 2)), "sharp": lap.var((1, 2)), "crisp": lap.var((1, 2)) / ((np.diff(y, axis=2) ** 2).mean((1, 2)) + 1), "step": step,
            "hist": np.abs(np.diff(hist, axis=0)).sum(1) / 2 if len(y) > 1 else step, "frames": f}


def runs(on: np.ndarray, least: int) -> list[tuple[int, int]]:
    edge = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(np.int8), [0]])))
    return [(int(a), int(b)) for a, b in zip(edge[::2], edge[1::2]) if b - a >= least]


def in_shot(m: dict, a: int, b: int) -> list[dict]:
    """Finds inside frames [a, b) of one clip; `a`, `b` in the results are frames of the clip."""
    out = []
    black = m["bright"][a:b] < 40
    out += [{"what": "black", "a": a + x, "b": a + y} for x, y in runs(black, 3)]
    step = m["step"][a:b - 1]
    out += [{"what": "still", "a": a + x, "b": a + y + 1} for x, y in runs(step < 0.12, 12) if not black[x:y].all()]
    for i in np.flatnonzero(step > 12):
        near = np.delete(step[max(0, i - 6):i + 7], min(i, 6))
        if len(near) and step[i] > 2.5 * np.median(near) + 6 and m["hist"][a + i] > 0.08:
            out.append({"what": "cut", "a": a + int(i) + 1, "b": a + int(i) + 2})
    cuts = [a, *(x["a"] for x in out if x["what"] == "cut"), b]
    for a, b in zip(cuts, cuts[1:]):                       # sharpness is compared within one picture's run
        sharp = m["sharp"][a:b]
        usual = float(np.percentile(sharp, 75)) if len(sharp) else 0
        if usual > 20:                                     # a moment only: a long change is the scene's own
            out += [{"what": "soft", "a": a + x, "b": a + y} for x, y in runs((sharp < 0.35 * usual) & (m["crisp"][a:b] < 0.7 * np.median(m["crisp"][a:b])) & (m["bright"][a:b] >= 40), 6) if y - x <= 36]
    return out


def settled(step: np.ndarray, within: int = 8) -> int:
    """The first frame after the last jump near the start. A picture pinned next to references is often held for a frame or two only,
    then the shot takes on its own light and place at once."""
    first = 0
    for i in range(min(within, len(step) - 4)):
        if step[i] > 2.5 * np.median(step[i + 1:i + 9]) + 3:
            first = i + 1
    return first


def at_seam(before: dict, end: int, after: dict, start: int, levelled: bool) -> str:
    """"" | color | jump: what is wrong where a joined shot takes over."""
    a, b = before["frames"][end - 1].astype(np.float32), after["frames"][start].astype(np.float32)
    if a.shape != b.shape:
        return ""
    usual = np.concatenate([before["step"][max(0, end - 7):end - 1], after["step"][start:start + 6]])
    if len(usual) and np.abs(a[..., 0] - b[..., 0]).mean() > 3 * np.median(usual) + 4:
        return "jump"
    d = None if levelled else flow.stable_change(a, b)
    return "color" if d is not None and (abs(d[0]) > 3 or np.abs(d[1:]).max() > 2.5) else ""


class Checker:
    """What was measured stays (a few kB for each clip, frames only of the latest), so a long film is not read again after every edit."""

    def __init__(self) -> None:
        self._known: dict[tuple, dict] = {}
        self._frames: dict[tuple, np.ndarray] = {}
        self._seams: dict[tuple, str] = {}
        self._lock = threading.Lock()

    def _read(self, ffmpeg: str, key: tuple) -> np.ndarray:
        with self._lock:
            if key in self._frames:
                return self._frames[key]
        f = read(ffmpeg, key[0], key[3])
        with self._lock:
            while len(self._frames) >= 40:
                self._frames.pop(next(iter(self._frames)))
            self._frames[key] = f
        return f

    def of(self, ffmpeg: str, path: Path, h: int) -> dict | None:
        try:
            st = path.stat()
        except OSError:
            return None
        key = (str(path), st.st_mtime_ns, st.st_size, h)
        with self._lock:
            if key in self._known:
                return self._known[key]
        f = self._read(ffmpeg, key)
        if not len(f):
            return None
        got = {k: v for k, v in measure(f).items() if k != "frames"} | {"key": key, "n": len(f)}
        with self._lock:
            while len(self._known) >= 4000:
                self._known.pop(next(iter(self._known)))
            self._known[key] = got
        return got

    def seam(self, ffmpeg: str, before: dict, end: int, after: dict, start: int, levelled: bool) -> str:
        at = (before["key"], end, after["key"], start, levelled)
        if at not in self._seams:
            if len(self._seams) >= 4000:
                self._seams.clear()
            self._seams[at] = at_seam({**before, "frames": self._read(ffmpeg, before["key"])}, end, {**after, "frames": self._read(ffmpeg, after["key"])}, start, levelled)
        return self._seams[at]

    def route(self, data: dict, route: dict, absolute, ffmpeg: str) -> list[dict]:
        """[{key, what, shot, take, a, b}] in film order. a, b: frames of the version. seam_*: at the start of the shot."""
        ids = [x for x in route["ids"] if (t := R.take_of(data, route, x)) and t.get("kind", "video") == "video"]
        takes = {x: R.take_of(data, route, x) for x in ids}

        def one(sid: str) -> dict | None:
            w, _, h = str(takes[sid].get("size") or "").partition("x")
            tall = round(W * int(h) / int(w) / 2) * 2 if w.isdigit() and h.isdigit() and int(w) else 90
            return self.of(ffmpeg, absolute(takes[sid]["file"]), max(16, min(400, tall)))
        with ThreadPoolExecutor(4) as pool:
            got = dict(zip(ids, pool.map(one, ids)))
        js, wants, out = R.joins(data, route), route.get("settings") or {}, []
        levelled = wants.get("seam_color") is not False
        first: tuple | None = None                                   # look of the shot a chain starts with
        for i, sid in enumerate(route["ids"]):
            m = got.get(sid)
            if not m:
                first = None
                continue
            t = takes[sid]
            a, b = R.span_of(route, sid, t)
            b = min(b, m["n"])
            a = min(a, b - 1)
            add = lambda what, x, y: out.append({"key": f"{t['id']}:{what}:{x}", "what": what, "shot": sid, "take": t["id"], "a": x, "b": y})  # noqa: E731,B023
            k = R.beside(data, route, i, -1)
            prev = route["ids"][k] if k is not None else ""
            joined = k is not None and (js[i]["head_of"] == k or js[k]["tail_of"] == i) and got.get(prev)
            if joined:
                end = min(R.span_of(route, prev, takes[prev])[1], got[prev]["n"])
                if what := self.seam(ffmpeg, got[prev], end, m, a, levelled):
                    add(f"seam_{what}", a, a + 1)
            for x in in_shot(m, a, b):
                add(x["what"], x["a"], x["b"])
            look = (m["mean"][a:b].mean(0), float(np.median(m["sharp"][a:b])), float(np.median(m["crisp"][a:b])))
            if not joined or first is None:
                first = look
            elif first[1] > 20 and look[1] < 0.5 * first[1] and look[2] < 0.7 * first[2]:      # fewer things in the picture alone is not softer
                add("drift_soft", a, b)
            elif not levelled and np.abs(look[0] - first[0]).max() > 9:
                add("drift_color", a, b)
        return out
