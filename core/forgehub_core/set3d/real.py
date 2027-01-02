"""Pictures of a 3D set made into photographs of a real place.

One by one they would not agree: another window, another stove, or simply the view of the picture that was given along. So they go onto one sheet and are painted
in one go (the way of gokayfem/multiview-to-real, docs/wiki/sources.md). The sheet is cut apart again afterwards."""
from __future__ import annotations

import math
import re

MOST = 9
SEED = 7                                                   # the same words give the same place again
CELL = (1344, 768)
LEAVE = ("outpaint", "box_edit", "layout_boxes", "ref_images", "prompt", "prompt_neg", "size", "aspect", "megapixels", "seed", "batch_count", "refmods", "place_views")
NUMBERS = ("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def plan(tall: list[bool]) -> dict:
    """Where every picture goes: fields of one size. Upright and wide ones together lie in the middle of square ones, with grey beside them."""
    n, mixed = len(tall), len(set(tall)) > 1
    w, h = (1024, 1024) if mixed else CELL[::-1] if all(tall) else CELL
    if n == 1:                                                # alone it can be larger
        w, h = (960, 1728) if tall[0] else (1728, 960)
    cols = min(n, max(1, round(math.sqrt(n * h / w)))) if n > 1 else 1
    rows = math.ceil(n / cols)
    fit = [(w, h) if not mixed else (w * 4 // 7 // 2 * 2, h) if t else (w, h * 4 // 7 // 2 * 2) for t in tall]
    boxes = [((i % cols) * w + (w - a) // 2, (i // cols) * h + (h - b) // 2, a, b) for i, (a, b) in enumerate(fit)]
    return {"n": n, "cols": cols, "rows": rows, "width": w * cols, "height": h * rows, "boxes": boxes}


def sheet(ffmpeg: str, files: list[str], p: dict, out: str) -> list[str]:
    parts = [f"color=0x808080:s={p['width']}x{p['height']}[s0]"]
    for i, (x, y, w, h) in enumerate(p["boxes"]):
        parts += [f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}[v{i}]", f"[s{i}][v{i}]overlay={x}:{y}:format=rgb[s{i + 1}]"]
    return [ffmpeg, "-v", "error", "-y", *(a for f in files for a in ("-i", f)), "-filter_complex", ";".join(parts), "-map", f"[s{len(files)}]", "-frames:v", "1", "-update", "1", out]


def cut(ffmpeg: str, made: str, box: tuple, p: dict, out: str) -> list[str]:
    """One field of the finished sheet. The edge goes: the fields can run into each other there. It may have come out in another size than it was asked for."""
    x, y, w, h = box
    edge = 0 if p["n"] == 1 else 6
    part = f"crop=iw*{(w - 2 * edge) / p['width']:.6f}:ih*{(h - 2 * edge) / p['height']:.6f}:iw*{(x + edge) / p['width']:.6f}:ih*{(y + edge) / p['height']:.6f}"
    return [ffmpeg, "-v", "error", "-y", "-i", made, "-vf", f"{part},scale={w}:{h}:flags=lanczos", "-frames:v", "1", "-update", "1", out]


def named(things: list[dict]) -> str:
    """What stands there, as the list of the set calls it: a picture model cannot know that a rusty box is a stove."""
    seen: dict[str, None] = {}
    for t in things:
        name = " ".join(str(t.get("label") or re.sub(r"[_\d]+", " ", str(t.get("id") or ""))).split())[:60]
        if name:
            seen.setdefault(name)
    return ", ".join(list(seen)[:40])


def words(p: dict, look: str, desc: str, things: str = "") -> str:
    one = lambda t: " ".join(t.split()).rstrip(".")      # noqa: E731
    what = one(look) or one(desc)
    place = f" The place: {what}." if what else ""
    stands = f" What stands there: {things}." if things else ""
    real = (f"{place}{stands} The model tells where things are, how large they are and which colour they have; where its name says otherwise, the name is right. Its shapes and surfaces are crude stand-ins: show in the same spot the real thing each of them stands for, "
            "in the shape such a thing really has. Nothing stands there that is not in the model. Everything has been in use for years: wood with grain, scratches, rings and worn edges, walls with crumbling joints, stains and soot, metal with dents and dull spots, glazed and chipped crockery, uneven ground with dirt in the cracks. "
            "Real light from the same lamps and windows with a soft glow, deep natural shadows, a real lens, fine film grain. No people, no writing.")
    if p["n"] == 1:
        return f"<Picture 1> is a rough computer model of a place. Show the same place as a real photograph, taken there with a camera: the same viewpoint, and everything stands where it stands in <Picture 1>.{real}"
    n = NUMBERS[p["n"]]
    return (f"<Picture 1> is a sheet of {n} pictures in {NUMBERS[p['rows']]} row{'s' if p['rows'] > 1 else ''} of one rough computer model of a place, seen from {n} sides. Make the same sheet as {n} real photographs of one real place, all taken there at the same hour: "
            f"the same viewpoints in the same fields, separated by the same straight edges, and everything stands where it stands in <Picture 1>. In all of them it is the same place: the same walls and ground, the same things, the same colours and the same light.{real}")
