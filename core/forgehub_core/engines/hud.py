"""Live preview from tela's terminal HUD.

With --preview linear tela redraws a small picture every update: each row is a
run of "▀" cells, the foreground colour is the upper pixel and the background
colour the lower one, then the cursor jumps back up (ESC[nA) for the next
redraw. With TELA_PREVIEW_PROTO=kitty it also sends the picture itself, in the
size of the video; that one is used when it comes.
"""
from __future__ import annotations

import base64
import collections
import hashlib
import io
import re
from pathlib import Path

from PIL import Image, ImageStat

# One token at a time: a colour code, a half block, any other escape, or a plain
# character. tela only repeats a colour when it changes, so colours carry over
# from cell to cell (ported from Tela WebUI local_ext._hud_row_cells).
_TOKEN = re.compile(r"\x1b\[([0-9;]*)m|(\u2580)|(\x1b\[[0-9;?]*[A-Za-z])|(.)", re.S)
_UP = re.compile(r"\x1b\[\d+A")
MIN_CELLS = 8   # shorter runs are HUD decoration (progress bars), not picture rows

Pixel = tuple[int, int, int]


def parse_row(line: str) -> tuple[list[Pixel], list[Pixel]] | None:
    fg = bg = (0, 0, 0)
    top: list[Pixel] = []
    bottom: list[Pixel] = []
    for m in _TOKEN.finditer(line):
        sgr, block, other, _ch = m.groups()
        if sgr is not None:
            p = [int(x) for x in sgr.split(";") if x.isdigit()]
            if len(p) >= 5 and p[0] == 38 and p[1] == 2:
                fg = (p[2], p[3], p[4])
            elif len(p) >= 5 and p[0] == 48 and p[1] == 2:
                bg = (p[2], p[3], p[4])
            continue
        if block:
            top.append(fg)
            bottom.append(bg)
            continue
        if other:
            continue
        break   # first real character: the picture part of the row is over
    return (top, bottom) if len(top) >= MIN_CELLS else None


class PictureFilter:
    """Takes the pictures out of tela's output (TELA_PREVIEW_PROTO=kitty: ESC _G keys ; base64 ESC \\, in pieces) before it
    is split into lines. Each picture leaves a MARK line behind, so it stays in order with the text around it."""
    MARK = "\x01picture"

    def __init__(self):
        self.pictures: collections.deque[tuple[int, int, bytes]] = collections.deque()
        self._inside = False
        self._rest = b""
        self._parts: list[bytes] = []
        self._size = (0, 0)
        self._data: list[bytes] = []

    def feed(self, chunk: bytes) -> bytes:
        data, out, at = self._rest + chunk, [], 0
        self._rest = b""
        while at < len(data):
            mark = b"\x1b\\" if self._inside else b"\x1b_G"
            hit = data.find(mark, at)
            if hit < 0:
                keep = next((n for n in (2, 1) if n < len(mark) and data.endswith(mark[:n]) and len(data) - n >= at), 0)
                piece, self._rest = data[at:len(data) - keep], data[len(data) - keep:] if keep else b""
                (self._parts if self._inside else out).append(piece)
                break
            (self._parts if self._inside else out).append(data[at:hit])
            at = hit + len(mark)
            if self._inside and self._piece():
                out.append(f"\n{self.MARK}\n".encode())
            self._inside = not self._inside
        return b"".join(out)

    def _piece(self) -> bool:
        head, _, body = b"".join(self._parts).partition(b";")
        self._parts = []
        keys = dict(k.split(b"=", 1) for k in head.split(b",") if b"=" in k)
        if keys.get(b"a") == b"d":
            return False
        if b"a" in keys:
            self._size, self._data = (int(keys.get(b"s", 0)), int(keys.get(b"v", 0))), []
        self._data.append(body)
        if keys.get(b"m") == b"1":
            return False
        (w, h), body, self._data = self._size, b"".join(self._data), []
        try:
            rgb = base64.b64decode(body)
        except ValueError:
            return False
        if not w or not h or len(rgb) != w * h * 3:
            return False
        self.pictures.append((w, h, rgb))
        return True


class HudPreview:
    """The live preview of one job: the newest picture in a file, and for every step the whole moving clip tela plays while it
    works on the next one. Pictures come from the filter above; without them, from the half blocks."""
    MAX_FRAMES = 240            # of one step: 20 seconds at 12 a second
    MAX_SIDE = 768

    def __init__(self, out: Path):
        self.out = out
        self.rows: list[list[Pixel]] = []
        self.steps: list[dict] = []          # {"step": "2/4", "frames": [jpeg, ...], "seen": {...}}
        self.info = ""
        self._real = False
        self._blocks: tuple[str, bytes, int, int] | None = None
        self._step = ""

    def feed(self, line: str) -> bool:
        """One line of output; True when there is a new picture."""
        if self._real:
            return False
        if _UP.search(line):
            return self._flush()
        row = parse_row(line)
        if row is None:
            return self._flush()
        self.rows += [row[0], row[1]]
        return False

    def note(self, text: str, step: str) -> None:
        """What tela writes next to the picture: the step, and memory and speed."""
        self._step = step or self._step
        name = text.split(" ", 1)[0]
        if name in ("vram", "compute"):
            lines = dict(x.split(" ", 1) for x in self.info.split("\n") if x)
            lines[name] = text.split(" ", 1)[1].strip()
            self.info = "\n".join(f"{k} {v}" for k, v in lines.items())

    def picture(self, w: int, h: int, rgb: bytes) -> bool:
        self._real, self.rows, self._blocks = True, [], None
        return self._add(Image.frombytes("RGB", (w, h), rgb), hashlib.md5(rgb).digest())

    def public(self) -> list[dict]:
        return [{"step": s["step"], "n": len(s["frames"])} for s in self.steps]

    def frame(self, step: int, i: int) -> bytes | None:
        try:
            return self.steps[step]["frames"][i] if step >= 0 and i >= 0 else None
        except IndexError:
            return None

    def _flush(self) -> bool:
        """Blocks are shown one redraw later: when tela sends real pictures, the real one comes right after them."""
        rows, self.rows = self.rows, []
        if len(rows) < 4:
            return False
        last = self._blocks
        w = max(len(x) for x in rows)
        rgb = bytes(c for x in rows for px in x + [x[-1]] * (w - len(x)) for c in px)
        self._blocks = (self._step, rgb, w, len(rows))
        return bool(last) and self._add(Image.frombytes("RGB", last[2:], last[1]), hashlib.md5(last[1]).digest(), last[0])

    def _add(self, im: Image.Image, key: bytes, step: str | None = None) -> bool:
        step = self._step if step is None else step
        if not self.steps and ImageStat.Stat(im.convert("L")).stddev[0] < 6:
            return False                     # the empty picture before the first step is done
        if not self.steps or self.steps[-1]["step"] != step:
            self.steps.append({"step": step, "frames": [], "seen": set()})
        at = self.steps[-1]
        if key in at["seen"] or len(at["frames"]) >= self.MAX_FRAMES:
            return False                     # tela plays the same clip round and round
        im.thumbnail((self.MAX_SIDE, self.MAX_SIDE))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=86)
        at["seen"].add(key)
        at["frames"].append(buf.getvalue())
        try:
            self.out.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.out.with_suffix(".tmp")
            tmp.write_bytes(buf.getvalue())
            tmp.replace(self.out)
        except OSError:
            pass                             # Windows can refuse the swap while the file is being read; the next one comes soon
        return True
