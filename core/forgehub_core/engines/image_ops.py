"""Picture work before and after a render: rotate + outpaint, edit in a box, layout boxes, colour match.

Ported from our Tela WebUI (local_ext.py, media_gallery.py); recipe of the outpaint after AusBoss's Ideogram workflow.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OUTPAINT_PROMPT = ("Outpaint the image: replace the solid gray areas with a seamless continuation of the scene, "
                   "keeping the existing picture unchanged.")
OUTPAINT_LORA = "ideogram-4.6-dev-outpaint.safetensors"
FILL = (128, 128, 128)


class ImageOpError(ValueError):
    pass


def _open(path: str) -> Image.Image:
    if not path or not Path(path).is_file():
        raise ImageOpError(f"file not found: {path}")
    return Image.open(path).convert("RGB")


def size_of(path: str) -> tuple[int, int]:
    with Image.open(path) as im:
        return im.size


# ---- rotate + outpaint --------------------------------------------------------------------------------
def outpaint_prepare(spec: dict, stem: str) -> dict:
    """spec {src, rotate (clockwise degrees), crop {x,y,w,h} in the turned picture, pad {l,t,r,b}, megapixels} -> the grey-padded
    canvas and the mask of what is kept, as `<stem>_canvas.png` and `<stem>_keep.png`."""
    im = _open(str(spec.get("src") or ""))
    keep = Image.new("L", im.size, 255)
    rot = float(spec.get("rotate") or 0)
    if abs(rot) > 1e-3:
        im = im.rotate(-rot, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=FILL)
        keep = keep.rotate(-rot, resample=Image.Resampling.BILINEAR, expand=True, fillcolor=0)
    c = spec.get("crop") or {}
    if float(c.get("w") or 0) > 0 and float(c.get("h") or 0) > 0:
        x0, y0 = max(0, round(float(c.get("x") or 0))), max(0, round(float(c.get("y") or 0)))
        x1, y1 = min(im.width, x0 + round(float(c["w"]))), min(im.height, y0 + round(float(c["h"])))
        if x1 - x0 >= 16 and y1 - y0 >= 16:
            im, keep = im.crop((x0, y0, x1, y1)), keep.crop((x0, y0, x1, y1))
    left, top, right, low = (max(0, round(float((spec.get("pad") or {}).get(k) or 0))) for k in ("l", "t", "r", "b"))
    w, h = im.width + left + right, im.height + top + low
    canvas, mask = Image.new("RGB", (w, h), FILL), Image.new("L", (w, h), 0)
    canvas.paste(im, (left, top))
    mask.paste(keep, (left, top))
    mp = min(2.0, max(0.5, float(spec.get("megapixels") or 1.4)))
    s = (mp * 1_000_000 / (w * h)) ** 0.5
    w2, h2 = (max(256, min(4096, round(v * s / 32) * 32)) for v in (w, h))
    out = {"canvas": f"{stem}_canvas.png", "keep": f"{stem}_keep.png", "size": f"{w2}x{h2}"}
    canvas.resize((w2, h2), Image.Resampling.LANCZOS).save(out["canvas"])
    mask.resize((w2, h2), Image.Resampling.BILINEAR).save(out["keep"])
    return out


def outpaint_stitch(result: str, canvas_path: str, keep_path: str, feather: int = 24) -> None:
    """The original pixels go back over the kept part, ramping over `feather` px at its edge; the new part gets its tone."""
    canvas = Image.open(canvas_path).convert("RGB")
    res = Image.open(result).convert("RGB")
    if res.size != canvas.size:
        res = res.resize(canvas.size, Image.Resampling.LANCZOS)
    keep = Image.open(keep_path).convert("L")
    c, r = np.array(canvas, np.float32), np.array(res, np.float32)
    _tone_match(c, r, np.asarray(keep, np.float32) / 255 > 0.98)
    solid = keep.point(lambda v: 255 if v >= 250 else 0).filter(ImageFilter.GaussianBlur(max(1, feather / 2)))
    a = np.clip((np.asarray(solid, np.float32) / 255 - 0.5) * 2, 0, 1)[..., None]
    _save(c * a + r * (1 - a), result)


def _spread(diff: np.ndarray, known: np.ndarray) -> np.ndarray:
    """The colour difference around a box, carried smoothly into it: light and haze run on across its edge."""
    h, w = known.shape
    k = 256 / max(h, w)
    small = (max(8, round(w * k)), max(8, round(h * k)))

    def shrink(x: np.ndarray) -> np.ndarray:
        return np.asarray(Image.fromarray(x.astype(np.float32)).resize(small, Image.Resampling.BOX), np.float64)

    def soft(x: np.ndarray, sigma: float) -> np.ndarray:
        n = int(sigma * 3)
        g = np.exp(-0.5 * (np.arange(-n, n + 1) / sigma) ** 2)
        for axis in (0, 1):
            x = np.apply_along_axis(lambda v: np.convolve(np.pad(v, n), g / g.sum(), "valid"), axis, x)
        return x
    weight = shrink(known)
    near = [soft(weight, s) for s in (64, 24, 8)]
    out = np.empty_like(diff)
    for ch in range(diff.shape[2]):
        d = shrink(np.clip(diff[..., ch], -60, 60) * known)
        field = np.zeros_like(d)
        for s, n in zip((64, 24, 8), near):                 # far from the edge the broad average, next to it the local one
            trust = np.clip(n * 4, 0, 1)
            field = field * (1 - trust) + soft(d, s) / np.maximum(n, 1e-6) * trust
        out[..., ch] = np.asarray(Image.fromarray(field.astype(np.float32)).resize((w, h), Image.Resampling.BICUBIC))
    return out


# ---- edit along an outline -----------------------------------------------------------------------------
def outline_prepare(spec: dict, stem: str) -> dict:
    """spec {src, mask: white = changes, context, megapixels, feather} -> the masked part with room around it, scaled for the edit.
    After Crop For Inpaint of AusBoss's nodes (MIT): 1.5 times the part, never past the picture, about 2 MP in steps of 32, no stretching."""
    img = _open(str(spec.get("src") or ""))
    w, h = img.size
    mask = _open(str(spec.get("mask") or "")).convert("L")
    mask = mask if mask.size == img.size else mask.resize(img.size, Image.Resampling.BILINEAR)
    found = mask.point(lambda v: 255 if v > 127 else 0).getbbox()
    if not found:
        raise ImageOpError("mask_empty")
    x0, y0, x1, y1 = found
    room = max(1.0, min(4.0, float(spec.get("context") or 1.5)))
    cw, ch = min(w, max(32, round((x1 - x0) * room))), min(h, max(32, round((y1 - y0) * room)))
    k = (max(0.5, min(4.0, float(spec.get("megapixels") or 2))) * 1_000_000 / (cw * ch)) ** 0.5
    tw, th = (max(256, round(v * k / 32) * 32) for v in (cw, ch))
    shape = tw / th                                          # the window takes the proportions of what is painted
    if cw / ch < shape:
        cw, ch = (wide, ch) if (wide := round(ch * shape)) <= w else (cw, low) if (low := round(cw / shape)) >= y1 - y0 else (w, ch)
    else:
        cw, ch = (cw, high) if (high := round(cw / shape)) <= h else (thin, ch) if (thin := round(ch * shape)) >= x1 - x0 else (cw, h)
    cx, cy = max(0, min(w - cw, (x0 + x1 - cw) // 2)), max(0, min(h - ch, (y0 + y1 - ch) // 2))
    piece, cut = f"{stem}_part.png", f"{stem}_mask.png"
    area = (cx, cy, cx + cw, cy + ch)
    img.crop(area).resize((tw, th), Image.Resampling.BICUBIC).save(piece)
    mask.crop(area).save(cut)
    return {"piece": piece, "mask": cut, "size": f"{tw}x{th}", "src": str(spec["src"]), "ctx": list(area),
            "feather": max(0, min(200, int(16 if spec.get("feather") is None else spec["feather"])))}


def outline_stitch(result: str, info: dict) -> None:
    """The edited piece goes back along the outline, fading out over `feather` px outside of it; every other pixel stays as it was."""
    full = Image.open(info["src"]).convert("RGB")
    orig = full.crop(tuple(info["ctx"]))
    c = np.array(orig, np.float32)
    r = np.array(Image.open(result).convert("RGB").resize(orig.size, Image.Resampling.BICUBIC), np.float32)
    m, soft = np.asarray(Image.open(info["mask"])), int(info["feather"])
    if soft:
        m = np.asarray(Image.fromarray(_grown(m, soft)).filter(ImageFilter.GaussianBlur(soft / 3)))
    a = m.astype(np.float32)[..., None] / 255
    full.paste(Image.fromarray(_bytes(c + a * (r - c))), tuple(info["ctx"][:2]))
    full.save(result)


def _grown(m: np.ndarray, r: int) -> np.ndarray:
    """The mask wider by r px on every side."""
    for axis in (0, 1):
        x = np.pad(m, [(r, r) if i == axis else (0, 0) for i in (0, 1)])
        have, want = 1, 2 * r + 1                            # how many neighbours are in the maximum
        while have < want:
            step = min(have, want - have)
            n = x.shape[axis] - step
            x = np.maximum(x.take(range(n), axis), x.take(range(step, n + step), axis))
            have += step
        m = x
    return m


# ---- edit in a box -------------------------------------------------------------------------------------
def box_prepare(spec: dict, stem: str) -> dict:
    """spec {src, box {x,y,w,h} in source pixels, context, megapixels} -> the box with room around it, scaled for the edit."""
    img = _open(str(spec.get("src") or ""))
    w, h = img.size
    b = spec.get("box") or {}
    bx0, by0 = max(0, min(w - 8, int(float(b.get("x", 0))))), max(0, min(h - 8, int(float(b.get("y", 0)))))
    bx1 = max(bx0 + 8, min(w, int(float(b.get("x", 0)) + float(b.get("w", w)))))
    by1 = max(by0 + 8, min(h, int(float(b.get("y", 0)) + float(b.get("h", h)))))
    room = max(1.0, min(3.0, float(spec.get("context") or 1.3)))
    cw, ch = min(w, int((bx1 - bx0) * room + 64)), min(h, int((by1 - by0) * room + 64))
    cx, cy = max(0, min(w - cw, (bx0 + bx1) // 2 - cw // 2)), max(0, min(h - ch, (by0 + by1) // 2 - ch // 2))
    k = (max(0.5, min(4.0, float(spec.get("megapixels") or 2))) * 1_000_000 / (cw * ch)) ** 0.5
    tw, th = (max(256, int(v * k / 32 + 0.5) * 32) for v in (cw, ch))
    piece = f"{stem}_box.png"
    img.crop((cx, cy, cx + cw, cy + ch)).resize((tw, th), Image.Resampling.LANCZOS).save(piece)
    return {"piece": piece, "size": f"{tw}x{th}", "src": str(spec["src"]), "full": f"{w}x{h}",
            "ctx": [cx, cy, cx + cw, cy + ch], "box": [bx0, by0, bx1, by1]}


def box_stitch(result: str, info: dict, feather: int = 32) -> None:
    """The edited piece goes back into the full picture; only the box changes."""
    full = Image.open(info["src"]).convert("RGB")
    cx0, cy0, _cx1, _cy1 = info["ctx"]
    bx0, by0, bx1, by1 = info["box"]
    orig = full.crop(tuple(info["ctx"]))
    res = Image.open(result).convert("RGB").resize(orig.size, Image.Resampling.LANCZOS)
    m = Image.new("L", orig.size, 0)
    ImageDraw.Draw(m).rectangle((bx0 - cx0, by0 - cy0, bx1 - cx0 - 1, by1 - cy0 - 1), fill=255)
    c, r = np.array(orig, np.float32), np.array(res, np.float32)
    around = np.asarray(m) == 0
    _tone_match(c, r, around)
    r += _spread(c - r, around)
    a = (np.asarray(m.filter(ImageFilter.GaussianBlur(max(1, feather / 2))), np.float32) / 255)[..., None]
    full.paste(Image.fromarray(_bytes(c * (1 - a) + r * a)), (cx0, cy0))
    full.save(result)


# ---- layout boxes --------------------------------------------------------------------------------------
_SHARES = ((0.15, "a tenth"), (0.29, "a quarter"), (0.42, "a third"), (0.58, "half"), (0.71, "two thirds"), (0.88, "three quarters"))


def layout_prompt(boxes: list[dict] | None) -> str:
    """[{x, y, w, h (0..1), text, desc}] -> sentences for the end of the prompt. Words only: numbers get drawn as text."""
    share = lambda part: next((w for upto, w in _SHARES if part < upto), "all")      # noqa: E731
    lines = []
    for b in boxes or []:
        try:
            x0, y0 = max(0.0, float(b.get("x", 0))), max(0.0, float(b.get("y", 0)))
            x1, y1 = min(1.0, x0 + float(b.get("w", 0))), min(1.0, y0 + float(b.get("h", 0)))
        except (TypeError, ValueError, AttributeError):
            continue
        text, desc = str(b.get("text") or "").strip(), str(b.get("desc") or "").strip().rstrip(".")
        if not text and not desc:
            continue
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        across = ("at the far left" if mx < 0.2 else "on the left" if mx < 0.4 else "in the middle" if mx <= 0.6
                  else "on the right" if mx <= 0.8 else "at the far right") + " of the frame"
        level = "" if y1 - y0 >= 0.6 else "at the top, " if my < 0.25 else "high, " if my < 0.4 else \
            "at the bottom, " if my > 0.75 else "low, " if my > 0.6 else ""
        tall, wide = share(y1 - y0), share(x1 - x0)
        size = ("taking up about " + ("the frame's full height" if tall == "all" else f"{tall} of the frame's height")
                + " and " + ("all of its width" if wide == "all" else f"{wide} of its width"))
        place = f"{level}{across}, {size}"
        if text:
            lines.append(f'The words "{text}" are written {place}.' + (f" The lettering: {desc}." if desc else ""))
        else:
            lines.append(f"{desc[:1].upper()}{desc[1:]}. Placed {place}.")
    return "\n".join(lines)


def with_layout(prompt: str, boxes: list[dict] | None) -> str:
    """The prompt with the boxes in it. Ideogram's captions are one JSON object: there each box becomes an entry, in the caption
    of a whole picture with its place in numbers (0..1000, top left bottom right). Any other prompt gets sentences at its end."""
    words = layout_prompt(boxes)
    try:
        caption = json.loads(prompt)
    except ValueError:
        caption = None
    whole, edit = (caption.get(k) for k in ("compositional_deconstruction", "instruction_caption")) if isinstance(caption, dict) else (None, None)
    if words and isinstance(whole, dict):
        rows = []
        for b in boxes or []:
            if not (line := layout_prompt([b])):
                continue
            x, y, w, h = (float(b.get(k, 0)) for k in "xywh")
            place = [round(1000 * min(1.0, max(0.0, v))) for v in (y, x, y + h, x + w)]
            text, desc = str(b.get("text") or "").strip(), str(b.get("desc") or "").strip()
            rows.append({"type": "text", "bbox": place, "text": text, "desc": desc or line} if text else {"type": "obj", "bbox": place, "desc": desc})
        whole["elements"] = [*(whole.get("elements") or []), *rows]
    elif words and isinstance(edit, dict):
        edit["content_change_instructions"] = [*(edit.get("content_change_instructions") or []),
                                               *({"type": "text_add" if str(b.get("text") or "").strip() else "object_add", "desc": line} for b in boxes or [] if (line := layout_prompt([b])))]
    else:
        return f"{prompt}\n\n{words}".strip()
    return json.dumps(caption, ensure_ascii=False, separators=(",", ":"))


def reddened(src: str, out: str, *, mask: str = "", box: list[int] | None = None) -> str:
    """A copy of a picture with red over a part of it, to show someone which part is meant."""
    im = _open(src).convert("RGB")
    part = Image.new("L", im.size, 0)
    if mask:
        part = _open(mask).convert("L").resize(im.size, Image.Resampling.BILINEAR)
    elif box:
        ImageDraw.Draw(part).rectangle(box, fill=255)
    im.paste(Image.blend(im, Image.new("RGB", im.size, (255, 0, 0)), .55), (0, 0), part)
    im.save(out)
    return out


# ---- colour --------------------------------------------------------------------------------------------
def color_match(result: str, source: str) -> None:
    """Mean and spread of every channel as in the source picture (Reinhard)."""
    with Image.open(result) as im:
        alpha = im.getchannel("A") if im.mode == "RGBA" else None
        out = np.array(im.convert("RGB"), np.float32)
    ref = np.asarray(_open(source).resize(out.shape[1::-1], Image.Resampling.LANCZOS), np.float32)
    for ch in range(3):
        o, r = out[..., ch], ref[..., ch]
        out[..., ch] = (o - o.mean()) / (o.std() + 1e-6) * (r.std() + 1e-6) + r.mean()
    _save(out, result, alpha)


def _tone_match(c: np.ndarray, r: np.ndarray, inner: np.ndarray) -> None:
    """In place: a small gain and offset per channel that brings r to c on the `inner` pixels."""
    if inner.sum() <= 1000:
        return
    for ch in range(3):
        a, b = c[..., ch][inner], r[..., ch][inner]
        g = float(np.clip((a.std() + 1e-3) / (b.std() + 1e-3), 0.8, 1.25))
        r[..., ch] = (r[..., ch] - b.mean()) * g + b.mean() + float(np.clip(a.mean() - b.mean(), -25, 25))


def _bytes(a: np.ndarray) -> np.ndarray:
    return np.clip(a + 0.5, 0, 255).astype(np.uint8)


def _save(a: np.ndarray, path: str, alpha: Image.Image | None = None) -> None:
    im = Image.fromarray(_bytes(a))
    if alpha is not None:
        im.putalpha(alpha)
    im.save(path)
