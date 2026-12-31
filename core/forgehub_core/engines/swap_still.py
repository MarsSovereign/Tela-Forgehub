"""One frame of the clip with the new characters in it, painted by H3-Image.

Two ways. With the LoRA "Character Swap Multiple by Color", the steadier one: a person alone in the frame needs nothing more; when
there are several, who is replaced by whom is shown by hatching and outlining them in a colour of their own, and the characters
follow in the order red, blue, green. Or by the prompt alone, which says in words who is who; the light fits less, some of the
old clothes may stay, and with two people nobody was replaced (tried with two wordings). LoRA settings as its author gives them: strength 1, euler_ancestral, 6 steps, about 4 MP.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image, ImageChops, ImageDraw

LORA = "minimax_h3_image_character_swap_multiple_by_color_fro_v0.1.safetensors"
COLORS = (("red", (235, 40, 40)), ("blue", (35, 110, 235)), ("green", (60, 205, 60)))
MOST = len(COLORS)


def paint_size(w: int, h: int) -> tuple[int, int]:
    """About 4 MP in the shape of the clip, both sides multiples of 32."""
    best = min(((abs(x * h / (w * y) - 1), -x * y, x, y) for x in range(512, 6145, 32) for y in (max(32, round(x * h / w / 32) * 32),) if 3.2e6 <= x * y <= 4.3e6))
    return best[2], best[3]


def cropped(shape: list, src: tuple[int, int], out: tuple[int, int]) -> list:
    """Outlines (0..1 of the whole frame) as they lie in the part of it that fills `out`."""
    k = max(out[0] / src[0], out[1] / src[1])
    fx, fy = src[0] * k / out[0], src[1] * k / out[1]
    return [[((x - .5) * fx + .5, (y - .5) * fy + .5) for x, y in c] for c in shape]


def _hatching(mask: Image.Image, shape: list) -> Image.Image:
    """Slanted lines through a mask and a line along the inside of its edge; how thick and how far apart goes by the size of the person."""
    w, h = mask.size
    x0, y0, x1, y1 = mask.getbbox() or (0, 0, 64, 64)
    scale = max(64, min(x1 - x0, y1 - y0))
    line = max(2.5, scale * .01)
    gap = max(line * 7, scale * .09)
    y, x = np.mgrid[:h, :w].astype(np.float32)
    far = np.abs((y + .29 * x + gap) % gap - gap / 2) / (1 + .29 ** 2) ** .5
    lines = Image.fromarray((np.clip(line / 2 + .5 - far, 0, 1) * 255).astype(np.uint8))
    edge = Image.new("L", mask.size)
    draw = ImageDraw.Draw(edge)
    for c in shape:
        if len(c) > 2:
            p = [(a * w, b * h) for a, b in c]
            draw.line([*p, p[0], p[1]], fill=255, width=max(3, round(line * 2)), joint="curve")
    return ImageChops.multiply(ImageChops.lighter(lines, edge), mask)


def marked(frame: Image.Image, shapes: list[list]) -> Image.Image:
    """The frame with each person hatched in their colour."""
    out = frame.convert("RGB")
    for (_, color), shape in zip(COLORS, shapes):
        mask = Image.new("L", out.size)
        draw = ImageDraw.Draw(mask)
        for c in shape:
            if len(c) > 2:
                draw.polygon([(a * out.width, b * out.height) for a, b in c], fill=255)
        out.paste(Image.new("RGB", out.size, color), (0, 0), _hatching(mask, shape))
    return out


KEEP = ("Preserve the source pose, hand positions, head orientation, gaze and facial expression. Adapt {each} to the source lighting, shadows and exposure. "
        "Do not copy the pose or lighting of the reference. ")


def prompt(looks: list[str], note: str = "", marks: bool = True, who: list[str] | None = None) -> str:
    """The LoRA's own prompt. looks: which of the characters in the picture it is, "" when it shows only one; note: what to watch, e.g. the expression.
    marks: False = nobody is hatched; then who says in words whom each character replaces, needed when there are several."""
    more = f" {' '.join(note.split())}" if note.strip() else ""
    if not marks and who and (len(who) > 1 or who[0].strip()):
        subjects = " ".join(f"<Subject {i}> is {x.strip().rstrip('.') or 'another person'} in <Picture 1>; its complete appearance comes from <Picture {i + 1}>"
                            + (f" ({y.strip().rstrip('.')})." if y.strip() else ".") for i, (x, y) in enumerate(zip(who, looks), 1))
        return ("character_swap: subject_definitions: <Picture 1> is the source image; the visible pixels provide pose, expression, lighting and scene context. " + subjects +
                " summary: [image editing + reference generation] Replace each subject with its assigned reference character. "
                "retention_analysis: Transfer the face, hair, skin, body proportions and complete outfit from each assigned reference. " + KEEP.format(each="each replacement")
                + "Do not retain the original subject's identity or clothing. Preserve every other person, the background, held objects and foreground occluders." + more)
    if not marks:
        return ("character_swap: subject_definitions: <Picture 1> is the source image. It shows one person, who is the subject to replace; the visible pixels provide pose, expression, "
                "lighting and scene context. <Subject 1> is the person in <Picture 1>; its complete appearance comes from <Picture 2>. "
                "summary: [image editing + reference generation] Replace the subject with its assigned reference character. "
                "retention_analysis: Transfer the face, hair, skin, body proportions and complete outfit from the assigned reference. " + KEEP.format(each="the replacement")
                + "Do not retain the original subject's identity or clothing. Preserve the background, held objects and foreground occluders." + more)
    marked_ones = " ".join(f"<Subject {i}> is identified by the {c} hatching lines and matching {c} contour in <Picture 1>; its complete appearance comes from <Picture {i + 1}>"
                   + (f" ({x.strip().rstrip('.')})." if x.strip() else ".") for i, ((c, _), x) in enumerate(zip(COLORS, looks), 1))
    return ("character_swap: subject_definitions: <Picture 1> is the source image. Colored hatching lines and matching contours identify the subjects to replace; "
            f"the visible pixels between the lines provide pose, expression, lighting and scene context. {marked_ones} "
            "summary: [image editing + reference generation] Replace each marked subject with its assigned reference character. Remove all colored lines and contours from the result. "
            "retention_analysis: Transfer the face, hair, skin, body proportions and complete outfit from each assigned reference. " + KEEP.format(each="each replacement")
            + "Do not retain the original marked subject's identity or clothing. Preserve every unmarked person, the background, held objects and foreground occluders. "
            "The hatching identifies who changes and does not constrain the replacement silhouette." + more)


def placed_prompt(cast: list[tuple[str, str, int]], place: int, note: str = "", new: str = "", old: str = "") -> str:
    """The new characters in a new place. cast: (who is replaced, how the character looks, number of their picture); place: the number of the picture of the place;
    new, old: both places in words. Without them the old one stays (tried).
    In words alone: the LoRA is made to leave everything but the person as it is."""
    several = len(cast) > 1
    subjects = " ".join(f"<Subject {i}> is {who.strip().rstrip('.') or ('another person' if several else 'the person')} in <Picture 1>; the complete appearance comes from <Picture {n}>"
                        + (f": {look.strip().rstrip('.')}." if look.strip() else ".") for i, (who, look, n) in enumerate(cast, 1))
    sheets = " and ".join(f"<Picture {n}>" for n in dict.fromkeys(n for *_, n in cast))
    new = " ".join(new.split()).rstrip(".")
    gone = ", ".join(f"no {x.strip()}" for x in old.replace("，", ",").rstrip(". ").split(",") if x.strip())
    return ("subject_definitions: <Picture 1> is the source image" + (". " if several else ". It shows one person, who is the subject to replace. ")
            + f"Its visible pixels provide pose, viewing side, camera angle, framing and expression. {subjects} <Picture {place}> is the new location{': ' + new if new else ''}. "
            f"summary: [image editing + reference generation] Replace {'each subject with its' if several else 'the subject with the'} assigned reference character and replace the whole location of <Picture 1> with the location of <Picture {place}>. "
            f"retention_analysis: Transfer the face, hair, skin, body proportions and complete outfit from {sheets}. Preserve the source pose, hand positions, head orientation, gaze, facial expression, camera angle, distance and framing. "
            f"The viewing side is that of <Picture 1>: a person seen from behind there is seen from behind here, with only the back of the head, hair and outfit visible and no face; one seen from the side stays in profile. "
            f"Do not copy the pose, the viewing side or the plain background of {sheets}. "
            f"The background, the ground and the light come only from <Picture {place}>: the character stands firmly on its ground, is lit by its light, and casts a clear soft-edged shadow on that ground, starting directly under the feet when they are in the picture. "
            f"Nothing of the original location remains: {gone or 'not its floor, plants, walls, objects or watermarks'}. Do not retain the original subject's identity, hair or clothing."
            + (f" {' '.join(note.split())}" if note.strip() else ""))


# of the picture page's settings, those that say which files are used and how they fit the card
KEPT = ("dit_quant", "attn_quant", "text_encoder", "image_vae", "gpu_limit", "metadata_mode")


def settings(image: dict[str, Any], checkpoint: str, lora: str) -> dict[str, Any]:
    with_lora = {"lora": lora, "lora_strength": 1.0, "lora_enabled": True, "sampler": "euler_ancestral"} if lora else {"sampler": "euler"}
    return {k: image[k] for k in KEPT if image.get(k) not in (None, "")} | {"checkpoint": checkpoint, "image_submode": "standard", "steps": 6, "cfg": 1.0} | with_lora
