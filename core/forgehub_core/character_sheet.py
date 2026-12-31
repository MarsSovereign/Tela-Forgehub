"""A character sheet as one picture: which views, where they stand on the canvas, and the words that ask for it.

Layout and wording are ported from H3-Character-Sheet-Designer (https://github.com/ukr8b3g-cmyk/H3-Character-Sheet-Designer),
MIT License, Copyright (c) 2026 ukr8b3g-cmyk; the notice is in assets/licenses/H3-Character-Sheet-Designer.txt.
The figures of the layout picture and the wording for Ideogram are our own.
"""
from __future__ import annotations

import json
from fractions import Fraction
from math import ceil, floor, sqrt
from typing import Any

from PIL import Image, ImageDraw

PORTRAITS = ("face_front", "face_left", "face_right", "face_3q_left", "face_3q_right", "face_back")
BODIES = ("body_front", "body_left", "body_back")
CLOTHES = ("clothing_front", "clothing_back")
DETAILS = ("hands", "feet")
VIEWS = (*PORTRAITS, *BODIES, *CLOTHES, *DETAILS)
OLD = {"face_front", "face_left", *BODIES, *DETAILS}          # these alone have an arrangement of their own
FIVE = {"face_front", "face_left", *BODIES}
MOODS = {
    "expression_neutral": "a calm, neutral expression", "expression_joy": "a joyful smile expression", "expression_surprise": "a surprised expression",
    "expression_anger": "a fierce, angry glare expression", "expression_sadness": "a sad, sobbing expression", "expression_confusion": "a frightened, trembling expression",
}
STYLES = {
    "none": "", "anime": "Apply anime-style linework and cel shading.", "photo": "Apply photographic rendering with realistic surface shading.",
    "realistic_painting": "Apply realistic painted rendering.", "semi_realistic_anime": "Apply anime-style linework with softly modeled shading.",
    "oil_painting": "Apply oil-painted brushwork to the character rendering.", "watercolor": "Apply watercolor pigment shading while retaining clear character contours.",
    "gouache": "Apply opaque gouache-style color fills and brushwork.", "colored_pencil": "Apply colored-pencil strokes and shading.", "3d": "Apply three-dimensional rendered surface shading.",
}
SAYS = {
    "face_front": "Front portrait, complete head and shoulders.",
    "face_left": "Profile portrait facing image-right, complete head and shoulders.",
    "face_right": "Profile portrait facing image-left, complete head and shoulders.",
    "face_3q_left": "Three-quarter portrait facing image-right, complete head and shoulders.",
    "face_3q_right": "Three-quarter portrait facing image-left, complete head and shoulders.",
    "face_back": "Portrait from behind, complete head and shoulders.",
    "body_front": "Full body facing forward, standing, complete figure visible.",
    "body_left": "Full body in profile facing image-right, standing, complete figure visible.",
    "body_back": "Full body from behind, standing, complete figure visible.",
    "clothing_front": "Extract the front of the outfit onto a white background. No human. The outfit is flat.",
    "clothing_back": "Extract the back of the outfit onto a white background. No human. The outfit is flat.",
    "hands": "Close-up of both hands, including their coverings when present in the reference.",
    "feet": "Close-up of both feet and their footwear when present in the reference.",
}
GUIDED_OUTFIT = {
    "clothing_front": ("The outfit front occupies the left of two side-by-side outfit areas directly to the right of the full-body figures. "
                       "Show the complete front of the outfit from <Picture 1> laid flat on white, from neckline to lowest garment hem. "
                       "Include all referenced garments and layers. Each garment stays intact with its original cut, sleeve length, and hem. Only clothing is visible."),
    "clothing_back": ("The outfit back occupies the right of those same two side-by-side outfit areas. "
                      "Show the complete back of the same garment set laid flat on white. "
                      "Include the same garments and layers, each intact with its original cut, sleeve length, and hem. Only clothing is visible."),
}
HEAD_SIX = (
    ("face_front", "upper-left", "a front-facing portrait"),
    ("face_right", "upper-center", "a strict side profile with the face pointing toward the left edge of that panel"),
    ("face_3q_right", "upper-right", "a three-quarter portrait angled toward the left edge of that panel"),
    ("face_left", "lower-left", "a strict side profile with the face pointing toward the right edge of that panel"),
    ("face_3q_left", "lower-center", "a three-quarter portrait angled toward the right edge of that panel"),
    ("face_back", "lower-right", "the head viewed directly from behind"),
)
HEAD_FRAMING = ("Show the complete head and upper shoulders in every portrait at matching scale, "
                "with a small white margin above the highest points of the silhouette and plain white space between the portraits.")
ORDER = ("Follow selected settings first, then compatible part instructions, then dedicated references. "
         "If dedicated references for the same role conflict, prefer the later input.")

# What a word about one part, or a picture of it, has a say in.
PARTS: dict[str, tuple[str, ...]] = {
    "head_hair": (*PORTRAITS, *BODIES),
    "face": (*PORTRAITS[:-1], *BODIES),
    "upper_clothing": (*PORTRAITS, *BODIES, *CLOTHES),
    "back_clothing": ("body_left", "body_back", "face_back", "clothing_back"),
    "lower_body": (*BODIES, *CLOTHES),
    "hands": (*BODIES, "hands"),
    "footwear": (*BODIES, "feet"),
    "other": VIEWS,
}
ROLES = {
    "same_character": ("", ()), "face": ("facial appearance", ("face",)), "head": ("head appearance", ("head_hair", "face")),
    "clothing": ("outfit", ("upper_clothing", "back_clothing", "lower_body")), "clothing_front": ("front of the outfit", ("upper_clothing", "lower_body")),
    "clothing_back": ("back of the outfit", ("upper_clothing", "back_clothing", "lower_body")), "hands": ("hands and gloves", ("hands",)), "footwear": ("footwear", ("footwear",)),
}
REAR = ("face_back", "body_back", "clothing_back")
CHOICES = {"hand_state": ("reference", "bare", "gloved"), "clothing_type": ("reference", "pants", "skirt_robe", "short_skirt"), "footwear_state": ("reference", "shod", "unshod")}
WORDS = {
    ("hand_state", "bare"): ((*BODIES, "hands"), "Bare hands."), ("hand_state", "gloved"): ((*BODIES, "hands"), "Gloved hands."),
    ("clothing_type", "pants"): ((*BODIES, *CLOTHES), "Trousers for the lower garment."),
    ("clothing_type", "skirt_robe"): ((*BODIES, *CLOTHES), "Skirt or robe for the lower garment."),
    ("clothing_type", "short_skirt"): ((*BODIES, *CLOTHES), "Match the separate short skirt from <Picture 1> and keep its reference hem."),
    ("footwear_state", "shod"): ((*BODIES, "feet"), "Feet wearing footwear."),
    ("footwear_state", "unshod"): ((*BODIES, "feet"), "Shoes removed; retain reference socks or tights."),
}
PROFILES = ("current", "high", "max_8mp", "max_16mp")
START: dict[str, Any] = {"moods": False, "views": ["face_front", *BODIES], "hand_state": "reference", "clothing_type": "reference", "footwear_state": "reference", "style": "none",
                         "part_prompts": {}, "view_prompts": {}, "widths": {}, "guide": False, "refs": [], "sizing": "auto", "body_height": 1120, "profile": "current", "width": 2560, "height": 1280}


def clean(raw: dict[str, Any] | None) -> dict[str, Any]:
    """The settings of a sheet with every value one that is known; views in their fixed order."""
    raw = raw or {}
    s = {**START, **{k: v for k, v in raw.items() if k in START and v is not None}}
    s["views"] = [v for v in VIEWS if v in (s["views"] or [])]
    for k, allowed in {**CHOICES, "style": tuple(STYLES), "profile": PROFILES, "sizing": ("auto", "manual")}.items():
        s[k] = s[k] if s[k] in allowed else START[k]
    for k, low in (("body_height", 256), ("width", 256), ("height", 256)):
        try:
            s[k] = max(low, min(6144, int(float(s[k])) // 32 * 32))
        except (TypeError, ValueError):
            s[k] = START[k]
    s["part_prompts"] = {k: str(s["part_prompts"][k]) for k in PARTS if str((s["part_prompts"] or {}).get(k) or "").strip()}
    s["view_prompts"] = {k: str(v) for k, v in (s["view_prompts"] or {}).items() if k in VIEWS or k in MOODS}
    s["widths"] = {k: max(.2, min(5.0, float(v))) for k, v in (s["widths"] if isinstance(s["widths"], dict) else {}).items() if k in VIEWS and isinstance(v, (int, float)) and v == v}
    s["refs"] = [{"file": str(r["file"]), "role": r.get("role") if r.get("role") in ROLES else "same_character"} for r in s["refs"] or [] if str((r or {}).get("file") or "").strip()][:7]
    s["moods"], s["guide"] = bool(s["moods"]), bool(s["guide"])
    return s


# ---- where the views stand -------------------------------------------------------------------------------
def _groups(views: list[str], h: Fraction) -> list[tuple[Fraction, dict[str, tuple[Fraction, ...]]]]:
    """Columns from left to right: (width, view -> x, y, w, h inside it)."""
    gap, body, aux, none = h / 25, 2 * h / 5, h / 2, Fraction(0)
    faces, details = [v for v in PORTRAITS if v in views], [v for v in DETAILS if v in views]
    out: list[tuple[Fraction, dict[str, tuple[Fraction, ...]]]] = []
    seven = set(views) == OLD
    stacked = (aux, {v: (none, i * ((h - (len(details) - 1) * gap) / max(1, len(details)) + gap), aux, (h - (len(details) - 1) * gap) / max(1, len(details))) for i, v in enumerate(details)})
    if set(views) <= OLD and not seven:
        if faces:                                            # details go below the portraits
            face_h, wide = 31 * h / 50 if details else h, len(faces) * aux + (len(faces) - 1) * gap
            at = {v: (i * (aux + gap), none, aux, face_h) for i, v in enumerate(faces)}
            w = (wide - gap) / 2 if len(details) == 2 else wide
            at |= {v: (i * (w + gap), face_h + gap, w, h - face_h - gap) for i, v in enumerate(details)}
            out.append((wide, at))
        elif details:
            out.append(stacked)
        return [*out, *((body, {v: (none, none, body, h)}) for v in BODIES if v in views)]
    if faces:
        cols = 1 if seven else min(2, len(faces))
        rows = -(-len(faces) // cols)
        cell = (h - (rows - 1) * gap) / rows
        out.append((cols * aux + (cols - 1) * gap, {v: (i % cols * (aux + gap), i // cols * (cell + gap), aux, cell) for i, v in enumerate(faces)}))
    out += [(body, {v: (none, none, body, h)}) for v in (*BODIES, *CLOTHES) if v in views]
    return [*out, stacked] if details else out


def _boxes(s: dict[str, Any], views: list[str]) -> tuple[int, int, dict[str, list[float]]]:
    """Canvas, and each view's place on it as parts of one."""
    h = Fraction(s["body_height"])
    margin, gap, groups = h / 14, h / 25, _groups(views, h)
    ideal_w, ideal_h = sum(w for w, _ in groups) + (len(groups) - 1) * gap + 2 * margin, h + 2 * margin
    auto = s["sizing"] == "auto"
    width, height = (ceil(ideal_w / 32) * 32, ceil(ideal_h / 32) * 32) if auto else (s["width"], s["height"])
    scale = Fraction(1) if auto else min(width / ideal_w, height / ideal_h)
    ox, oy, x, at = (width - ideal_w * scale) / 2, (height - ideal_h * scale) / 2, margin, {}
    r6 = lambda v: floor(v * 1_000_000 + Fraction(1, 2)) / 1_000_000      # noqa: E731
    for w, group in groups:
        for v, (left, top, pw, ph) in group.items():
            at[v] = [r6(((x + left) * scale + ox) / width), r6(((margin + top) * scale + oy) / height), r6(pw * scale / width), r6(ph * scale / height)]
        x += w + gap
    at = _tighten(at, width, height)
    if auto and (bodies := [v for v in BODIES if v in at]):          # a figure as tall as asked for needs its width
        need = ceil(s["body_height"] * 317 / 580) + 2 * max(1, (min(width, height) + 128) // 256) + 2
        add = {v: max(0.0, need - at[v][2] * width) for v in bodies}
        if sum(add.values()) > 0:
            new = ceil((width + sum(add.values())) / 32) * 32
            more = (new - width - sum(add.values())) / len(bodies)
            grown = [(at[v][0] * width, (at[v][0] + at[v][2]) * width, add[v] + more) for v in bodies]
            for v, (x0, y0, w0, h0) in at.items():
                left = x0 * width
                shift = sum(d for _, right, d in grown if right <= left + .01)
                wider = next((d for start, _, d in grown if v in BODIES and abs(start - left) < .01), 0)
                at[v] = [round((left + shift) / new, 6), y0, round((w0 * width + wider) / new, 6), h0]
            width = new
    return width, height, at


def _tighten(at: dict[str, list[float]], width: int, height: int) -> dict[str, list[float]]:
    """The empty space around the views goes to them."""
    boxes = {v: (x * width, y * height, (x + w) * width, (y + h) * height) for v, (x, y, w, h) in at.items()}
    edge = min(2, min(width, height) / 128)
    gap = min(4, min(min(r - x, b - y) for x, y, r, b in boxes.values()) / 4)
    out = {}
    for v, (x, y, r, b) in boxes.items():
        left, top, right, bottom = edge, edge, width - edge, height - edge
        for ox, oy, o_r, ob in boxes.values():
            left = max(left, (o_r + x) / 2 + gap / 2) if o_r <= x else left
            right = min(right, (r + ox) / 2 - gap / 2) if ox >= r else right
            top = max(top, (ob + y) / 2 + gap / 2) if ob <= y else top
            bottom = min(bottom, (b + oy) / 2 - gap / 2) if oy >= b else bottom
        out[v] = [round(left / width, 6), round(top / height, 6), round((right - left) / width, 6), round((bottom - top) / height, 6)]
    return out


def _spread(at: dict[str, list[float]], widths: dict[str, float]) -> tuple[dict[str, list[float]], list[dict[str, Any]], bool]:
    """Columns made wider or narrower by hand; the canvas stays. A column goes by its first view, and widths says how many times its usual share it gets.
    -> places, columns from left to right {id, x, w, base}, whether anything moved."""
    cols: list[list[Any]] = []                                   # [first view, left, right]
    for v, (x, _, w, _) in sorted(at.items(), key=lambda a: (a[1][0], a[1][1])):
        if cols and x < cols[-1][2]:
            cols[-1][2] = max(cols[-1][2], x + w)
        else:
            cols.append([v, x, x + w])
    cuts = [0.0, *((a[2] + b[1]) / 2 for a, b in zip(cols, cols[1:])), 1.0]
    base = [b - a for a, b in zip(cuts, cuts[1:])]
    want = [w * widths.get(c[0], 1.0) for w, c in zip(base, cols)]
    share = [w / sum(want) for w in want]
    moved = any(abs(a - b) > .002 for a, b in zip(share, base))
    if not moved:
        share = base
    new = [sum(share[:i]) for i in range(len(share))]
    if moved:
        out = {}
        for v, (x, y, w, h) in at.items():
            i = max(i for i in range(len(cols)) if cuts[i] <= x)
            k = share[i] / base[i]
            out[v] = [round(new[i] + (x - cuts[i]) * k, 6), y, round(w * k, 6), h]
        at = out
    return at, [{"id": c[0], "x": x, "w": w, "base": b} for c, x, w, b in zip(cols, new, share, base)], moved


def _enlarge(width: int, height: int, profile: str, edge: int) -> tuple[int, int]:
    """More pixels in the same shape, on the grid of 32."""
    pixels, limit = width * height, 16_000_000 if profile == "max_16mp" else 8_000_000
    target = pixels if profile == "current" else limit
    if profile == "high" and pixels < limit:
        target = 2 * pixels if 2 * pixels < limit else (pixels + limit) // 2
    if profile == "current" and max(width, height) <= edge:
        return width, height
    scale = min(sqrt(target / pixels), edge // 32 * 32 / max(width, height))
    return max(32, int(width * scale / 32) * 32), max(32, int(height * scale / 32) * 32)


# ---- the words -------------------------------------------------------------------------------------------
def _seen_in(part: str, views: list[str]) -> list[str]:
    return [v for v in views if v in PARTS[part]]


def _policy(refs: list[dict], views: list[str]) -> dict[str, list[str]]:
    """Which views each picture of one part has a say in: tag -> views."""
    out = {}
    for r in refs:
        role = r["role"]
        seen = {v for part in ROLES[role][1] for v in _seen_in(part, views)}
        if role in ("face", "clothing_front"):
            seen -= set(REAR)
        elif role == "clothing_back":
            seen &= {*REAR, "body_left"}
        out[r["tag"]] = [v for v in views if v in seen]
    return out


def _unused(refs: list[dict], policy: dict[str, list[str]]) -> list[str]:
    return [f"{r['tag']} has role {r['role']}, but no eligible part is visible in the selected views. Ignore it for appearance changes."
            for r in refs if r["role"] != "same_character" and not policy[r["tag"]]]


def _extras(s: dict, views: list[str], view: str, refs: list[dict], policy: dict[str, list[str]], *, settings: bool, plain_skirt: bool = False) -> list[str]:
    said = [w[1] for k in CHOICES if settings and (w := WORDS.get((k, s[k]))) and view in w[0]]
    if plain_skirt and s["clothing_type"] == "short_skirt":
        said = [WORDS[("clothing_type", "skirt_robe")][1] if x == WORDS[("clothing_type", "short_skirt")][1] else x for x in said]
    return [*said, *(f"Use {r['tag']} for {ROLES[r['role']][0]}." for r in refs if view in policy[r["tag"]]),
            *(text for part, text in s["part_prompts"].items() if view in _seen_in(part, views))]


def _heads(s: dict, refs: list[dict], guide: str) -> tuple[str, dict[str, str], dict[str, str]]:
    style = STYLES[s["style"]]
    lines = ["Create one character reference sheet from <Picture 1>.", f"Preserve the same character design{'' if style else ' and rendering style'} across all views.",
             "White background. Each requested view appears once."]
    if guide:
        lines.append(f"Use <Picture 1> as the appearance reference for the character's skin, hair, clothing{', and colors' if style else ', colors, and illustration style'} in all six portraits. "
                     f"{guide} supplies the positions and viewing angles in two rows and three columns. {HEAD_FRAMING} A narrow band of plain white space runs across the top of the sheet. "
                     "The entire outline of each upper-row head, including any horn tips, ears, or headwear, fits below this space.")
    policy, views = _policy(refs, list(PORTRAITS)), list(PORTRAITS)
    lines += [f"{r['tag']} supplements the same character's appearance." for r in refs if r["role"] == "same_character"]
    lines += _unused(refs, policy) + ([ORDER] if refs else [])
    if not guide:
        lines.append(f"Arrange six portraits in two rows and three columns. {HEAD_FRAMING}")
    defaults, says = {**SAYS, **{v: f"Show {d}." for v, _, d in HEAD_SIX}}, {}
    for v, place, _ in HEAD_SIX:
        text = " ".join([s["view_prompts"].get(v, defaults[v]), *_extras(s, views, v, refs, policy, settings=False)]).strip()
        says[v] = text
        lines.append(f"The {place} panel. {text or 'One reserved view area.'}" if v in s["view_prompts"] else f"In the {place} panel, show {text.removeprefix('Show ')}")
    return "\n".join([*lines, *([style] if style else [])]), defaults, says


def _moods(s: dict, refs: list[dict], guide: str) -> tuple[str, dict[str, str], dict[str, str]]:
    lines = ["Create one expression sheet of the same character from <Picture 1>. Show exactly six front-facing portraits in three columns and two rows.", HEAD_FRAMING,
             "Keep the character’s identity, colors, eye colors where visible, markings, and design details consistent. "
             "Keep the same head orientation, crop, and scale. Express each emotion using the features the character has."]
    policy = _policy(refs, ["face_front"])
    if guide:
        lines.append(f"Use the six pale areas in {guide} for portrait placement.")
    lines += [f"{r['tag']} supplements compatible details of the character in <Picture 1>." for r in refs if r["role"] == "same_character"]
    used = [r for r in refs if policy[r["tag"]]]
    lines += [f"Use {r['tag']} for {ROLES[r['role']][0]}." for r in used]
    for role in dict.fromkeys(r["role"] for r in used):
        tags = [r["tag"] for r in used if r["role"] == role]
        if len(tags) > 1:
            lines.append(f"If these references disagree, prefer {tags[-1]} for {ROLES[role][0]}.")
    lines += _unused(refs, policy)
    defaults = {k: f"Show {d}." for k, d in MOODS.items()}
    says = {k: s["view_prompts"].get(k, defaults[k]) for k in MOODS}
    lines += [f"The {place} portrait. {says[k]}".rstrip() for (_, place, _), k in zip(HEAD_SIX, MOODS)]
    return "\n".join([*lines, "Plain white background and white gaps between portraits. Omit text, symbols, and borders.",
                      STYLES[s["style"]] or "Match the rendering style of <Picture 1>."]), defaults, says


def _sheet(s: dict, refs: list[dict], guide: str, columns: list[list[str]], shares: list[int], slim: int) -> tuple[str, dict[str, str], dict[str, str]]:
    views, own, style = s["views"], s["view_prompts"], STYLES[s["style"]]
    defaults, whole = dict(SAYS), len(views) == len(VIEWS)
    framed = whole and bool(guide) and s["clothing_type"] == "short_skirt" and not any(v in own for v in BODIES)
    if whole and guide:
        defaults |= GUIDED_OUTFIT
        for v in BODIES if framed else ():
            defaults[v] += (" If the reference outfit includes a separate short skirt, match where its hem sits along the thigh. "
                            "Retain the original length and visible layers of a continuous robe.")
        for v in CLOTHES if s["clothing_type"] != "reference" else ():
            defaults[v] += " The selected lower-garment shape takes precedence where it changes the reference cut."
    if s["hand_state"] == "bare":
        defaults["hands"] = "Close-up of both hands."
    if s["footwear_state"] == "unshod":
        defaults["feet"] = "Close-up of both feet."
    single, all_views, pair = len(views) == 1, whole and not guide, set(views) == set(DETAILS) and not guide
    subject = "outfit" if set(views) <= set(CLOTHES) else "character"
    design = f"{subject} design{'' if style else ' and rendering style'}"
    if single:
        lines = [f"Create a single centered {'detail illustration from <Picture 1>' if views[0] in DETAILS else f'illustration of the {subject} from <Picture 1>'}."]
    elif pair:
        lines = ["Create exactly two borderless close-up views from <Picture 1>, one above the other on a white canvas. Leave a clear band of blank white space between the views."]
        lines += [] if style else ["Match the rendering style of <Picture 1>."]
    else:
        lines = [f"Create one {subject} reference sheet from <Picture 1>.", f"Preserve the same {design} across all views.", "White background. Each requested view appears once."]
    if slim:
        lines.append(f"The full-body figures are slimmer than in <Picture 1>: at the same height, shoulders, torso, waist, arms and legs are about {slim}% narrower{f', as the figures in {guide} are' if guide else ''}. The face keeps its likeness.")
    elif any(v in BODIES for v in views):
        lines.append(f"Match the relative proportions of the head, torso, and legs in <Picture 1> {'in the full-body view' if single else 'across the full-body views'}.")
    if guide and single:
        lines.append(f"Use {guide} for framing.")
    elif guide and framed:
        lines.append(f"{guide} supplies the arrangement, viewing directions, and the exact vertical framing. A tall band of plain white space remains above the three full-body figures, as shown in the guide. "
                     "Each standing figure begins at the top of its guide silhouette and ends at the same foot level.")
    elif guide:
        lines.append(f"{guide} supplies the arrangement and viewing directions. Render the finished {subject} from <Picture 1> at a clear, generous scale in each area.")
    policy = _policy(refs, views)
    lines += [f"{r['tag']} supplements the same {subject}'s appearance." for r in refs if r["role"] == "same_character"]
    lines += _unused(refs, policy) + ([ORDER] if refs else [])
    if not (single or all_views or pair):
        lines.append("Arrange columns from left to right; within a stacked column, read top to bottom:")
    says = {}
    for column in columns:
        for v in column:
            text = " ".join([own.get(v, defaults[v]), *_extras(s, views, v, refs, policy, settings=True, plain_skirt=framed)]).strip()
            says[v] = text or ("" if single else "One reserved view area.")
        if single:
            lines += [says[v] for v in column if says[v]]
        elif not (all_views or pair):
            lines.append(" / ".join(says[v] for v in column))
    if all_views:
        lines += ["Arrange four blocks side by side across the canvas, from left to right.",
                  "Far left: six portraits in a two-column, three-row grid. Read each row from left to right.",
                  f"Top row: {says['face_front']} {says['face_left']}", f"Middle row: {says['face_right']} {says['face_3q_left']}", f"Bottom row: {says['face_3q_right']} {says['face_back']}",
                  "Center: three full-body figures side by side, equally tall, with a small margin above and below.",
                  f"From left to right: {says['body_front']} {says['body_left']} {says['body_back']}",
                  "To their right: two flat outfit views side by side, front on the left and back on the right.", f"{says['clothing_front']} {says['clothing_back']}",
                  f"Far right: hands above footwear. Top: {says['hands']} Bottom: {says['feet']}"]
    elif pair:
        lines += [f"Upper half: {says['hands']}", f"Lower half: {says['feet']}"]
    if shares:
        lines.append(f"The columns differ in width. From left to right they take about {', '.join(f'{x}%' for x in shares)} of the canvas width, and each view fills its column.")
    if single:
        lines += [f"Preserve the {design}.", "Plain white background."]
        if views[0] in BODIES and views[0] not in own:
            lines.append("Keep a small margin around the complete figure.")
    return (" " if single else "\n").join([*lines, *([style] if style else [])]), defaults, says


def _ideogram(s: dict, refs: list[dict], guide: str, order: list[list[str]], at: dict[str, list[float]], slim: int) -> tuple[str, dict[str, str], dict[str, str]]:
    """The edit instruction Ideogram reads: JSON, and pictures are called image 1, image 2."""
    say = lambda text: text.replace("<Picture ", "image ").replace(">", "")      # noqa: E731
    add = lambda text: {"type": "general_edits", "desc": say(text)}      # noqa: E731
    six = s["moods"] or set(s["views"]) == set(PORTRAITS)
    names = list(MOODS) if s["moods"] else s["views"]
    defaults = {k: f"A front portrait with {d}." for k, d in MOODS.items()} if s["moods"] else {**SAYS, **({v: f"Show {d}." for v, _, d in HEAD_SIX} if six else {})}
    policy = _policy(refs, ["face_front"] if s["moods"] else s["views"])
    rows, says = [], {}
    if six:
        flat = names if s["moods"] else [v for v, _, _ in HEAD_SIX]
        places = [f"In the {p} of a grid of two rows and three columns:" for _, p, _ in HEAD_SIX]
    else:
        flat, places = [v for c in order for v in c], []
        for i, c in enumerate(order):
            wide = round(100 * max(at[v][2] for v in c))
            for j, v in enumerate(c):
                where = f"Column {i + 1} of {len(order)} from the left" + (f", {'top' if j == 0 else 'bottom' if j == len(c) - 1 else 'middle'}" if len(c) > 1 else "")
                places.append(f"{where}, about {wide}% of the width and {round(100 * at[v][3])}% of the height, filling that area:")
    mixed = not six and any(v in BODIES for v in flat)              # else a face is drawn no larger than on the figure beside it
    for place, v in zip(places, flat):
        of = "face_front" if s["moods"] else v
        large = ["A large close-up of only the head and shoulders, cropped at the upper chest, the head several times larger than the heads of the full-body figures."] if mixed and v in PORTRAITS else []
        says[v] = say(" ".join([s["view_prompts"].get(v, defaults[v]), *_extras(s, ["face_front"] if s["moods"] else s["views"], of, refs, policy, settings=not six)]).strip())
        rows.append(add(" ".join([place, *large, says[v]]).strip()))
    if any(v in BODIES for v in names) and len(names) > 1:
        rows.append(add("The full-body figures are equally tall, stand on the same level and do not touch each other."))
    if slim:
        rows.append(add(f"In the full-body views the character is slimmer than in <Picture 1>: at the same height, shoulders, torso, waist, arms and legs are about {slim}% narrower."))
    if guide:
        rows.append(add(f"{guide} only shows where each view goes and which way it faces; none of its gray figures, lines or boxes appear in the result."))
    rows += [add(f"{r['tag']} is another picture of the same character and shows more of its appearance.") for r in refs if r["role"] == "same_character"]
    n, what = len(names), "expression sheet" if s["moods"] else "character reference sheet"
    top = (f"Turn the character of image 1 into one {what} on a plain white background: the same character in {n} separate views, each view once." if n > 1
           else "Show the character of image 1 in one single view on a plain white background.")
    keep = "identity, face, hair" + ("" if slim else ", body proportions") + ("" if any(r["role"].startswith("clothing") for r in refs) else ", outfit, accessories") + " and colors"
    style = STYLES[s["style"]]
    cap = {"high_level_instruction": top, "content_change_instructions": rows,
           "content_that_stay_the_same": [add(f"The character's {keep} are the same in every view as in image 1, except where an instruction says otherwise.")],
           "style_change_instructions": [add(style)] if style else [], "style_that_stay_the_same": [] if style else [add("The rendering style of image 1.")]}
    return json.dumps({"instruction_caption": cap}, ensure_ascii=False, separators=(",", ":")), defaults, says


def compile_sheet(raw: dict[str, Any] | None, *, ideogram: bool = False, edge: int = 6144) -> dict[str, Any]:
    """Settings -> {prompt, width, height, panels, defaults, says, sheet}: defaults are the preset words of every view, says what each view on the sheet ends up with. Pictures go to the model in this order: the character, the layout picture, the others."""
    s = clean(raw)
    if not s["moods"] and not s["views"]:
        return {"sheet": s, "prompt": "", "width": 0, "height": 0, "columns": [], "panels": [], "defaults": dict(SAYS), "says": []}
    views = list(PORTRAITS) if s["moods"] else s["views"]
    six = set(views) == set(PORTRAITS)
    width, height, at = _boxes(s, views)
    usual, (at, cols, moved) = at, _spread(at, {} if six else s["widths"])
    s["guide"] = s["guide"] or moved and not ideogram         # H3-Image goes by the picture, not by widths in words; Ideogram reads the widths and would copy the figures
    guide = "<Picture 2>" if s["guide"] else ""
    refs = [{**r, "tag": f"<Picture {i}>"} for i, r in enumerate(s["refs"], 3 if guide else 2)]
    columns: dict[float, list[str]] = {}
    for v in views:
        columns.setdefault(at[v][0], []).append(v)
    order = [sorted(columns[x], key=lambda v: at[v][1]) for x in sorted(columns)]
    if six:
        cols = []
        at = {name: [(i % 3 + .045) / 3, (i // 3 + .065) / 2, .91 / 3, .89 / 2] for i, name in enumerate(MOODS if s["moods"] else [v for v, _, _ in HEAD_SIX])}
    bodies = [v for v in BODIES if v in at]
    slim = round(100 * (1 - sum(at[v][2] / usual[v][2] for v in bodies) / len(bodies))) if moved and bodies else 0
    slim = slim if slim >= 3 else 0
    if ideogram:
        prompt, defaults, says = _ideogram(s, refs, guide, order, at, slim)
    else:
        prompt, defaults, says = _moods(s, refs, guide) if s["moods"] else _heads(s, refs, guide) if six else _sheet(s, refs, guide, order, [round(100 * c["w"]) for c in cols] if moved else [], slim)
    if s["sizing"] == "auto":
        width, height = _enlarge(width, height, s["profile"], edge)
    elif max(width, height) > edge:
        width, height = _enlarge(width, height, "current", edge)
    return {"sheet": s, "prompt": prompt, "width": width, "height": height, "columns": cols,
            "panels": [{"id": v, "rect": r, "usual": usual[v][2] if moved else r[2]} for v, r in at.items()], "defaults": defaults,
            "says": [{"id": v, "text": says[v]} for v in (MOODS if s["moods"] else VIEWS) if v in says]}


# ---- the layout picture ----------------------------------------------------------------------------------
# Plain figures in a box 100 high: (tone, "o" cx cy rx ry | "p" x y x y …). Tones: 0 skin, 1 hair, 2 clothes, 3 lines and shoes.
Shape = tuple
TONES = ("#d9d9d9", "#8a8a8a", "#b4b4b4", "#5a5a5a")
_BUST: list[Shape] = [(2, "p", 6, 100, 9, 82, 20, 74, 38, 69, 62, 69, 80, 74, 91, 82, 94, 100), (0, "p", 41, 56, 59, 56, 61, 72, 50, 78, 39, 72)]
_SIDE: list[Shape] = [(2, "p", 22, 100, 24, 82, 34, 72, 48, 69, 62, 73, 72, 84, 74, 100), (0, "p", 38, 54, 56, 56, 58, 72, 46, 75, 36, 70)]
_FACES: dict[str, list[Shape]] = {
    "face_front": [(1, "o", 50, 34, 25, 30), *_BUST, (0, "o", 50, 38, 20, 25), (1, "p", 29, 34, 33, 14, 50, 6, 67, 14, 71, 34, 62, 23, 50, 20, 38, 23), (3, "o", 42, 38, 2.6, 2), (3, "o", 58, 38, 2.6, 2),
                   (3, "p", 49, 42, 51, 42, 52, 48, 48, 48), (3, "p", 44, 54, 56, 54, 50, 56)],
    "face_left": [*_SIDE, (0, "o", 51, 37, 20, 24), (0, "p", 68, 33, 77, 44, 69, 46), (0, "p", 55, 55, 68, 50, 67, 60, 58, 62), (1, "p", 66, 20, 58, 9, 42, 7, 28, 18, 25, 36, 28, 56, 38, 60, 44, 44, 48, 28), (3, "o", 63, 36, 2, 2.2), (3, "p", 63, 53, 70, 52, 69, 54)],
    "face_3q_left": [(1, "o", 47, 34, 25, 30), *_BUST, (0, "o", 52, 38, 20, 25), (1, "p", 30, 46, 28, 28, 36, 12, 52, 6, 67, 14, 72, 30, 62, 21, 50, 21, 40, 30), (3, "o", 51, 38, 2.6, 2), (3, "o", 66, 38, 2, 2),
                     (0, "p", 60, 40, 67, 48, 60, 49), (3, "p", 60, 48, 66, 48, 63, 50), (3, "p", 54, 55, 66, 54, 61, 57)],
    "face_back": [*_BUST, (1, "o", 50, 35, 24, 30), (1, "p", 27, 38, 73, 38, 69, 66, 31, 66)],
}
_LEGS: list[Shape] = [(3, "p", 13, 94, 20, 94, 20, 100, 11, 100), (3, "p", 24, 94, 31, 94, 33, 100, 24, 100), (2, "p", 12, 47, 32, 47, 31, 95, 24, 95, 22, 58, 20, 95, 13, 95)]
_TRUNK: list[Shape] = [(0, "o", 5, 54, 2.4, 3), (0, "o", 39, 54, 2.4, 3), (0, "p", 19, 12, 25, 12, 25, 18, 19, 18), (2, "p", 11, 19, 19, 16, 25, 16, 33, 19, 37, 34, 41, 52, 37, 53, 31, 34, 32, 48, 12, 48, 13, 34, 7, 53, 3, 52, 7, 34)]
_FIGURES: dict[str, list[Shape]] = {
    "body_front": [*_LEGS, *_TRUNK, (1, "o", 22, 7.4, 5.6, 7.2), (0, "o", 22, 8.6, 4.4, 5.6), (3, "o", 20.2, 8.6, .7, .6), (3, "o", 23.8, 8.6, .7, .6), (3, "p", 22, 20, 22.6, 20, 22.6, 47, 22, 47)],
    "body_left": [(3, "p", 18, 94, 25, 94, 32, 98, 32, 100, 18, 100), (2, "p", 16, 46, 28, 46, 26, 95, 18, 95), (0, "p", 19, 12, 24, 12, 25, 18, 19, 18), (2, "p", 16, 20, 21, 16, 26, 18, 29, 28, 28, 48, 16, 48, 14, 32),
                  (3, "p", 19, 22, 19.7, 22, 20.7, 50, 20, 50), (3, "p", 24.4, 22, 25, 22, 25, 50, 24.4, 50), (0, "o", 22.5, 53, 2.4, 3), (0, "o", 23, 8, 4.6, 6), (0, "p", 27, 7, 29.4, 9.6, 27, 10.4),
                  (1, "p", 26, 3, 22, 1, 17.6, 3, 16.6, 8, 17.6, 14, 21, 13, 22, 7), (3, "o", 25.8, 7.6, .6, .7)],
    "body_back": [*_LEGS, *_TRUNK, (1, "o", 22, 7.6, 5.6, 7.4), (1, "p", 16.6, 8, 27.4, 8, 26.6, 18, 17.4, 18)],
    "clothing_front": [(2, "p", 22, 10, 33, 8, 40, 16, 47, 8, 58, 10, 74, 48, 65, 52, 57, 32, 60, 92, 20, 92, 23, 32, 15, 52, 6, 48), (3, "p", 39.4, 18, 40.6, 18, 40.6, 92, 39.4, 92)],
    "clothing_back": [(2, "p", 22, 10, 33, 8, 40, 10, 47, 8, 58, 10, 74, 48, 65, 52, 57, 32, 60, 92, 20, 92, 23, 32, 15, 52, 6, 48)],
    "hands": [(0, "p", 24, 6, 38, 6, 40, 34, 46, 44, 54, 56, 50, 61, 43, 55, 41, 62, 40, 92, 36, 92, 34, 68, 32, 96, 28, 96, 27, 68, 23, 94, 19, 93, 20, 66, 14, 84, 10, 82, 16, 44, 22, 34),
              (0, "p", 86, 6, 72, 6, 70, 34, 64, 44, 56, 56, 60, 61, 67, 55, 69, 62, 70, 92, 74, 92, 76, 68, 78, 96, 82, 96, 83, 68, 87, 94, 91, 93, 90, 66, 96, 84, 100, 82, 94, 44, 88, 34)],
    "feet": [(2, "p", 26, 8, 44, 8, 44, 48, 24, 48), (3, "p", 24, 46, 44, 46, 50, 66, 52, 88, 14, 88, 14, 70), (2, "p", 66, 8, 84, 8, 86, 48, 66, 48), (3, "p", 66, 46, 86, 46, 96, 70, 96, 88, 58, 88, 60, 66)],
}
WIDE = {**{v: 100 for v in PORTRAITS}, **{v: 44 for v in BODIES}, **{v: 80 for v in CLOTHES}, "hands": 110, "feet": 110}


def _turned(shapes: list[Shape], wide: float) -> list[Shape]:
    return [(t, "o", wide - n[0], *n[1:]) if kind == "o" else (t, "p", *(wide - v if i % 2 == 0 else v for i, v in enumerate(n))) for t, kind, *n in shapes]


FIGURES = {**_FACES, "face_right": _turned(_FACES["face_left"], 100), "face_3q_right": _turned(_FACES["face_3q_left"], 100), **_FIGURES}

_BARE = _FACES["face_front"][:-4]
_EYES = lambda ry, y=38: [(3, "o", 42, y, 2.8, ry), (3, "o", 58, y, 2.8, ry)]      # noqa: E731
MOOD_FIGURES: dict[str, list[Shape]] = {                       # for choosing one on the page; the layout picture has pale areas for them
    "expression_neutral": [*_BARE, *_EYES(2), (3, "p", 44, 53, 56, 53, 56, 54.4, 44, 54.4)],
    "expression_joy": [*_BARE, *_EYES(1.2), (3, "p", 41, 49, 59, 49, 56, 55, 50, 57.5, 44, 55)],
    "expression_surprise": [*_BARE, *_EYES(3.6), (3, "o", 50, 54, 3.4, 4.6)],
    "expression_anger": [*_BARE, *_EYES(1.8, 39), (3, "p", 36, 31, 47, 35.5, 47, 37, 36, 33), (3, "p", 64, 31, 53, 35.5, 53, 37, 64, 33), (3, "p", 43, 56, 50, 52, 57, 56, 55, 57, 50, 54, 45, 57)],
    "expression_sadness": [*_BARE, *_EYES(1), (3, "p", 36, 34, 46, 30.5, 46, 32, 36, 35.5), (3, "p", 64, 34, 54, 30.5, 54, 32, 64, 35.5), (2, "o", 40, 47, 1.9, 5), (2, "o", 60, 47, 1.9, 5), (3, "o", 50, 55, 5, 3.6)],
    "expression_confusion": [*_BARE, *_EYES(3), (3, "p", 37, 32, 46, 29, 46, 30.4, 37, 33.4), (3, "p", 63, 32, 54, 29, 54, 30.4, 63, 33.4), (3, "p", 42, 54, 45, 52, 48, 54, 51, 52, 54, 54, 58, 52, 58, 54, 54, 56, 51, 54, 48, 56, 45, 54, 42, 56)],
}


def draw_guide(made: dict[str, Any], path: str) -> str:
    """The layout as a picture the model gets along: figures where the views go. Moods and, on the full sheet, clothes are only pale areas."""
    w, h, k = made["width"], made["height"], 2
    pale = {v for v in CLOTHES} if len(made["panels"]) == len(VIEWS) else set()
    im = Image.new("RGB", (w * k, h * k), "white")
    d = ImageDraw.Draw(im)
    for p in made["panels"]:
        v = p["id"]
        x, y, pw, ph = (a * b * k for a, b in zip(p["rect"], (w, h, w, h)))
        if v in MOODS or v in pale:
            d.rectangle((x, y, x + pw, y + ph), fill="#efefef")
            continue
        top = ph * (.105 if v in BODIES else .04)
        fit = lambda wide: min((ph - top - ph * .035) / 100, wide * .94 / WIDE[v])      # noqa: E731, B023
        s = max(fit(pw), fit(p["usual"] * w * k)) if v in BODIES else fit(pw)
        sx = s * min(1, p["rect"][2] / p["usual"]) if v in BODIES else s                      # a figure in a column made narrower stays as tall and gets slimmer
        ox, oy = x + (pw - WIDE[v] * sx) / 2, y + ph * .965 - 100 * s if v in BODIES else y + top + (ph - top - ph * .035 - 100 * s) / 2
        if v in PORTRAITS and p["rect"][2] > p["usual"] * 1.02:      # a portrait given more room fills it down to the lower edge
            s = sx = min(ph * .96 / 100, pw * 1.2 / 100)
            ox, oy = x + (pw - 100 * s) / 2, y + ph - 100 * s
        whole, im = im, Image.new("RGB", (round(pw), round(ph)), "white")
        d, ox, oy = ImageDraw.Draw(im), ox - x, oy - y
        for tone, kind, *n in FIGURES[v]:
            if kind == "o":
                d.ellipse((ox + (n[0] - n[2]) * sx, oy + (n[1] - n[3]) * s, ox + (n[0] + n[2]) * sx, oy + (n[1] + n[3]) * s), fill=TONES[tone])
            else:
                d.polygon([(ox + n[i] * sx, oy + n[i + 1] * s) for i in range(0, len(n), 2)], fill=TONES[tone])
        whole.paste(im, (round(x), round(y)))
        im = whole
        d = ImageDraw.Draw(im)
    im.resize((w, h), Image.Resampling.LANCZOS).save(path, compress_level=1)
    return path
