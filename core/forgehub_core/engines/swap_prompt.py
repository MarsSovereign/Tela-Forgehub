"""The character-swap prompt, assembled from the form.

Ported from Tela-H3-Studio (c) 2026 Shawll (panxxpan), reworked for Forgehub; the
text it produces is the same (tests/swap_prompt_ref.json). License: licenses/Tela-H3-Studio.txt.
"""
from __future__ import annotations

import re

from .motion import colors_for
from .params import SwapParams

COMPLETE = re.compile(r"<Video\s+\d+>|<Audio\s+\d+>|^\s*(subject_definitions:|integrated_multimodal_description:|For the target video"
                      r"|How the reference pictures align|#\s*H3|##\s*【)", re.I | re.M)
ROLES = {
    "outfit": "outfit, clothing, and wearable styling details for <Subject 1>",
    "prop": "handheld or interactive prop/object details",
    "bg": "background environment, set, and lighting reference",
    "symbol": "graphic symbol, emblem, logo, or visual motif element",
    "face": "supplementary facial/hair identity angle for <Subject 1>",
    "keyframe": "a finished frame of the target video: the characters in place, their pose and the light",
    "other": "supplementary outfit/prop/scene details for <Subject 1>",
}
# per character type: who, what is kept, and two additions of the six-section format
KINDS = {
    "realistic": ("the character", "the face, hairstyle and outfit from <Picture 1> are retained", "", ""),
    "anime": ("the anime character", "the anime character design, facial style, hair, outfit and stylized proportions from <Picture 1> are retained", "", ""),
    "cartoon_3d": ("the 3D cartoon character",
                   "the 3D cartoon design, head-to-body proportions, limb length, surface texture and expression style from <Picture 1> are retained, "
                   "without stretching into human proportions",
                   " onto its original compact cartoon body", ", keeping its whole compact cartoon body in proportion"),
}


def keyframe_at(role: str) -> int | None:
    """"keyframe" or "keyframe:45": a frame of the clip repainted with the new characters in it, and which one."""
    m = re.fullmatch(r"\s*keyframe\s*(?::\s*(\d+))?\s*", role or "", re.I)
    return int(m[1] or 0) if m else None


def swap_pins(p) -> str:
    """What --pins gets: the user's own, or the place of every keyframe among the pictures ("" without any)."""
    if p.pins.strip():
        return p.pins
    extra = [keyframe_at(p.extra_ref_roles[i] if i < len(p.extra_ref_roles) else "") for i, x in enumerate(p.extra_ref_images) if x.strip()][:6]
    if all(x is None for x in extra):
        return ""
    own = [None] * bool(p.role_image.strip())
    rest = [None] * (len(swap_images(p)) - len(own) - len(extra))
    return ",".join("none" if x is None else str(x) for x in [*own, *extra, *rest])


def settle(p):
    """With a painted frame and no picture of the character, the frame is what Viggle goes by: it becomes <Picture 1>, pinned to its place."""
    if p.swap_engine != "viggle_swap" or p.role_image.strip():
        return p
    rows = [(x, p.extra_ref_roles[i] if i < len(p.extra_ref_roles) else "") for i, x in enumerate(p.extra_ref_images) if x.strip()]
    first = next((i for i, (_, r) in enumerate(rows) if keyframe_at(r) is not None), None)
    if first is None:
        return p
    image, role = rows.pop(first)
    out = p.model_copy(update={"role_image": image, "extra_ref_images": [x for x, _ in rows], "extra_ref_roles": [r for _, r in rows], "is_turnaround": False})
    rest = swap_pins(out).split(",")[1:] or ["none"] * (len(swap_images(out)) - 1)
    return out if p.pins.strip() else out.model_copy(update={"pins": ",".join([str(keyframe_at(role)), *rest])})


def role_text(role: str) -> str:
    role = " ".join(role.split())
    role = "keyframe" if keyframe_at(role) is not None else "" if role == "custom" else role               # "custom" with nothing written yet
    return ROLES.get(role.lower() or "other") or f"supplementary reference ({role[:80]})"


MOST_PEOPLE = 7


def swap_images(p) -> list[str]:
    """The pictures in the order the prompt counts them: the character, the extra ones, then those of the other people."""
    return [x for x in (p.role_image, *[e for e in p.extra_ref_images if e.strip()][:6], *(str(x.get("image") or "") for x in p.swap_people[:MOST_PEOPLE - 1])) if x.strip()]


def people(p) -> list[dict]:
    """Who is replaced by whom: {who, desc, picture}. Someone without a picture is on the same one as the person before."""
    n = 1 + len([x for x in p.extra_ref_images if x.strip()][:6])
    out, at = [{"who": " ".join(p.target_desc.split()), "desc": " ".join(p.role_desc.split()), "picture": 1}], 1
    for x in p.swap_people[:MOST_PEOPLE - 1]:
        if str(x.get("image") or "").strip():
            n += 1
            at = n
        out.append({"who": " ".join(str(x.get("who") or "").split()), "desc": " ".join(str(x.get("desc") or "").split()), "picture": at})
    return out


def _the(who: str) -> str:
    who = who or "person"
    return who if re.match(r"(the|a|an)\s", who, re.I) else f"the {who}"


NUMBERS = ("", "one", "two", "three", "four", "five", "six", "seven")


def _several(p, keep_audio: bool) -> str:
    """The prompt for more than one person: every one of them is tied to a picture and to the place of the person they replace."""
    cast, n = people(p), len(people(p))
    who, retained, body, compact = KINDS.get(p.char_type, KINDS["realistic"])
    kept = re.sub(r" from <Picture 1>", " from their own picture", retained)
    shared = {x["picture"] for x in cast if sum(y["picture"] == x["picture"] for y in cast) > 1}
    others = "other people, scene background, camera movement and lighting" if p.keep_bg else "other people and camera movement"
    note = " ".join(p.swap_scene_note.split()).rstrip(".")
    note = f" Scene direction: {note}." if note else ""
    roles = [p.extra_ref_roles[i].strip() if i < len(p.extra_ref_roles) else "" for i, x in enumerate(p.extra_ref_images) if x.strip()][:6]

    looks_of = lambda x: f" ({x['desc']})" if x["desc"] else ""      # noqa: E731

    def new(x: dict) -> str:
        sheet = " (a multi-view turnaround sheet of one single character)" if p.is_turnaround and x["picture"] not in shared else ""
        return f"{who}{looks_of(x)} from <Picture {x['picture']}>{sheet}"

    if p.prompt_style != "h3_6section":
        pairs = "; ".join(f"{_the(x['who'])} becomes {new(x)}" for x in cast)
        tags = ", ".join(f"<Picture {i}>" + (f" ({role_text(r)})" if r and r.lower() != "other" else "") for i, r in enumerate(roles, 2))
        return (f"Replace {NUMBERS[n]} people in <Video 1>, each with a character of their own: {pairs}. For every one of them, {kept} consistently in every frame"
                f"{f', incorporating details from {tags}' if tags else ''}. Each new character takes exactly the place of the person they replace and repeats that person's actions and timing"
                f"{body}, and stays the same character from the first frame to the last. Keep the {others} from <Video 1>.{note}")

    old = lambda i: f"<Subject {n + i + 1}>"                  # noqa: E731
    rest, last = f"<Subject {2 * n + 1}>", n - 1
    listed = lambda xs: ", ".join(xs[:-1]) + f" and {xs[-1]}"  # noqa: E731
    parts = {
        "subject_definitions": [
            *(f"<Subject {i + 1}> is {new(x)}." for i, x in enumerate(cast)),
            *(f"<Picture {i}> provides {role_text(r)}." for i, r in enumerate(roles, 2)),
            *(f"{old(i)} is {_the(x['who'])} in <Video 1>, replaced by <Subject {i + 1}>." for i, x in enumerate(cast)),
            f"{rest} is everything else in <Video 1>: the {others}.",
            "<Video 1> is the source video for the target video edit.",
            keep_audio and "<Audio 1> is the synchronized audio track of <Video 1> and is reused in the target video."],
        "summary": [
            f"[video editing + reference generation{' + audio reuse' if keep_audio else ''}] The target video is an edited version of <Video 1> in which {NUMBERS[n]} people are replaced: "
            + listed([f"{old(i)} by <Subject {i + 1}>" for i in range(n)]) + ". Each new character is in the position of the person they replace and performs that person's actions. "
            f"Everything else in {rest} stays as it is in <Video 1>."],
        "retention_analysis": [
            *(f"<Subject {i + 1}> (appears in [Shot 1]): fully_preserved - {retained.replace('<Picture 1>', '<Picture %d>' % x['picture'])}." for i, x in enumerate(cast)),
            *(f"{old(i)} (position, actions and blocking): attribute_transfer - the exact position, posture, movements and timing of {old(i)} are transferred onto <Subject {i + 1}>{body}." for i in range(n)),
            f"{rest} (appears in [Shot 1]): fully_preserved - the {others} stay exactly as in <Video 1>.",
            keep_audio and "<Audio 1>: fully_copy - <Audio 1> is reused 1:1 as the target video's complete final audio track."],
        "detailed_description": [
            "[Shot 1] In the same framing as <Video 1>, " + "; ".join(
                f"{'and ' if i == last else ''}<Subject {i + 1}>{looks_of(x)} is in the exact place and posture of {_the(x['who'])} and repeats the same actions with the same timing"
                for i, x in enumerate(cast)) + f"{compact}. Each of them keeps their own face, hair and outfit from the first frame to the last. The {others} stay exactly as in <Video 1>.{note}"],
        "overall_soundscape": ["The audio of <Audio 1> continues unchanged throughout the video." if keep_audio else "Natural ambient sound matching the scene."],
        "non_diegetic_music": ["N/A"],
    }
    return "\n\n".join("\n".join([f"{name}:", *(x for x in lines if x)]) for name, lines in parts.items())


def _remake(p, keep_audio: bool) -> str:
    """Several people with Viggle Remake, the way its makers ask for (PROMPTING.md): six sections that describe the finished video rather than
    give an order, where the new characters are the only subjects and the people they replace are told of within <Video 1>."""
    cast = people(p)
    listed = lambda xs: xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + f" and {xs[-1]}"      # noqa: E731
    look = [x["desc"].rstrip(".") or f"the character shown in <Picture {x['picture']}>" for x in cast]
    old, me = [_the(x["who"]) for x in cast], [f"<Subject {i}>" for i in range(1, len(cast) + 1)]
    pics = list(dict.fromkeys(f"<Picture {x['picture']}>" for x in cast))
    roles = [(f"<Picture {i}>", (p.extra_ref_roles[i - 2].strip() if i - 2 < len(p.extra_ref_roles) else "") or "other") for i, x in enumerate((e for e in p.extra_ref_images if e.strip()), 2)][:6]
    keys = [(tag, keyframe_at(r)) for tag, r in roles if keyframe_at(r) is not None]
    roles = [(tag, r) for tag, r in roles if keyframe_at(r) is None]
    clock = lambda n: f"window frame {n} (00:{n / 24:06.3f})"      # noqa: E731
    seen = "".join(f" and {tag}" for tag, _ in keys)
    bg = [tag for tag, r in roles if r.lower() == "bg"]
    note = " ".join(p.swap_scene_note.split()).rstrip(".")
    kind = {"cartoon_3d": "a 3D cartoon animated video with compact stylized characters", "anime": "a 2D anime-styled video"}.get(p.char_type, "a photorealistic live-action video")
    place = f"the setting shown in {listed(bg)}" if bg else "the location, background and lighting of <Video 1>" if p.keep_bg else "a natural setting"
    kept = "the framing, the camera movement, the cuts, and the position, path, posture, gaze, gestures, facial expressions and timing of every performance"
    parts = {
        "subject_definitions": [
            f"<Video 1> is the source video for the editing task: a video with {listed(old)}. It supplies the shots, the camera, the actions and the timing" + (", and the location." if p.keep_bg and not bg else "."),
            *(f"{tag} is a frame of the target video, from [Shot 1] at {clock(n)}." for tag, n in keys),
            *(f"{me[i]} is the character in <Picture {x['picture']}>{seen}: {look[i]}. {me[i]} replaces {old[i]} in <Video 1>." for i, x in enumerate(cast)),
            *(f"{tag} shows the {'location' if r.lower() == 'bg' else role_text(r)} of the target video." for tag, r in roles)],
        "summary": [
            f"[video editing + character replacement{' + audio reuse' if keep_audio else ''}] The target video is an edited version of <Video 1> in which "
            + listed([f"{old[i]} becomes {me[i]}" for i in range(len(cast))]) + f", looking exactly as in {listed([*pics, *(tag for tag, _ in keys)])}. Everyone else stays as in <Video 1>. "
            f"{'' if len(cast) == 1 else 'Both are replaced. ' if len(cast) == 2 else 'All ' + NUMBERS[len(cast)] + ' are replaced. '}The shots, the camera, the actions and the timing are kept; the scene is {place}."],
        "retention_analysis": [
            f"<Video 1> (source video editing): {'fully' if p.keep_bg and not bg else 'partially'}_preserved - {kept} are copied frame for frame"
            + (", and so are the background and the lighting." if p.keep_bg and not bg else f"; the scene becomes {place}.")
            + "".join(f" The original face, hair, body and clothing of {old[i]} are completely replaced by {me[i]} and not kept." for i in range(len(cast))),
            *(f"{tag} (appears in [Shot 1]): reference - a frame of the target video at {clock(n)}. The people in it, their faces, hair and clothes, and the background, framing and lighting are taken from {tag}." for tag, n in keys),
            *(f"{tag}: reference - only the look of {listed([me[i] for i, x in enumerate(cast) if tag == '<Picture %d>' % x['picture']])} is taken from it: face, hair, body and clothes, not its pose, framing or background." for tag in pics),
            *(f"{me[i]} (appears in [Shot 1]): fully_preserved - {look[i]}; the same in every frame, also from the side, in motion and when partly hidden, and never mixed with the look of anyone else." for i in range(len(cast))),
            *(f"{tag}: reference - the {'location' if r.lower() == 'bg' else role_text(r)} is taken from it." for tag, r in roles)],
        "detailed_description": [
            f"The target video is {kind}, set in {place}.",
            "[Shot 1] In the framing of <Video 1>, " + listed([f"{me[i]}, {look[i]}, is in the place of {old[i]}" for i in range(len(cast))])
            + ". From the first frame to the last each of them moves exactly as the person in that place does in <Video 1>: the same posture, sitting or standing, the same turns of the head and looks, "
            "the same gestures and handling of objects, the same expressions and mouth movements, at the same moments." + "".join(f" The picture matches {tag} at {clock(n)}." for tag, n in keys) + (f" {note}." if note else ""),
            "In every frame, from the first to the last, " + listed([f"{me[i]} has the face, hair and outfit of <Picture {x['picture']}>" for i, x in enumerate(cast)])
            + f"; {listed(old)} are never seen. Only these characters change" + ("; everyone and everything else stays as in <Video 1>." if p.keep_bg and not bg else " and the scene around them.")],
        "overall_soundscape": ["The source soundtrack continues throughout." if keep_audio else "Natural ambient sound matching the scene."],
        "non_diegetic_music": ["N/A"],
    }
    return "\n\n".join("\n".join([f"{name}:", *lines]) for name, lines in parts.items())


def new_place(p) -> int:
    """The number of the picture that shows the new place, when a clip gets a new character and a new place at once; 0: it does not."""
    rows = [(p.extra_ref_roles[i] if i < len(p.extra_ref_roles) else "").strip().lower() for i, x in enumerate(p.extra_ref_images) if x.strip()][:6]
    return rows.index("bg") + 2 if p.role_image.strip() and "bg" in rows else 0


def clock(s: float) -> str:
    return f"{int(s) // 60:02d}:{s % 60:06.3f}"


def _moves(seen: dict) -> list[str]:
    out = []
    for x in seen.get("shots") or []:
        try:
            a, b = max(0.0, float(x.get("from") or 0)), float(x.get("to") or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        if act := " ".join(str(x.get("action") or "").split()).rstrip("."):
            act = act[0].lower() + act[1:]
            out.append(f"From {clock(a)} to {clock(b)}, {act}." if b > a else f"At {clock(a)}, {act}.")
    return out


def elsewhere(p, keep_audio: bool, seen: dict | None = None) -> str:
    """A new character in a new place with an ordinary Ref2VA model: the clip only gives the movement, so nothing of it is said to stay."""
    seen, at = seen or {}, new_place(p)
    said = lambda k: " ".join(str(seen.get(k) or "").split()).rstrip(".")      # noqa: E731
    who = " ".join(p.target_desc.split())
    who = _the(who) if who else "the original performer"
    me = p.role_desc.strip().rstrip(".") or said("look") or "the character"
    new, old, note = said("place_new"), said("place_old"), " ".join(p.swap_scene_note.split()).rstrip(".")
    kind = said("style") or {"cartoon_3d": "a 3D cartoon animation with a compact stylized character", "anime": "an illustrated character animation with clean detailed rendering"}.get(p.char_type, "photorealistic live-action footage")
    sheet = ", a character sheet of one single person seen from several sides" if p.is_turnaround else ""
    more = [(f"<Picture {i}>", r) for i, x in enumerate((e for e in p.extra_ref_images if e.strip()), 2) if i <= 7 and i != at
            and (r := (p.extra_ref_roles[i - 2].strip() if i - 2 < len(p.extra_ref_roles) else "") or "other")]
    moves = " ".join(_moves(seen))
    parts = {
        "subject_definitions": [
            f"<Subject 1> is {me}, shown in <Picture 1>{sheet}.",
            f"<Subject 2> is the place in <Picture {at}>{': ' + new if new else ''}.",
            f"<Video 1> is the source clip. {who[0].upper() + who[1:]} in it supplies the complete visible motion sequence, gesture timing, body direction, framing and camera movement.",
            "<Subject 3> is the choreography taken from <Video 1>, to be transferred onto <Subject 1>.",
            *(f"{tag} provides {role_text(r)}." for tag, r in more)],
        "summary": ["[reference generation] The target video places <Subject 1> in <Subject 2> and transfers <Subject 3> with the exact timing, framing and body geometry of <Video 1>. "
                    "The place around <Subject 1> is <Subject 2> from the first frame to the last."],
        "retention_analysis": [
            "<Subject 1> (appears in [Shot 1]): fully_preserved - rendering style, identity, face, hair, body proportions and every piece of clothing stay those of <Picture 1> in every frame, through turns, back views and camera moves.",
            f"<Subject 2> (appears in [Shot 1]): fully_preserved - the ground, the surroundings and the sky of <Picture {at}> stay in their places in wide views, close-ups and low views.",
            "<Video 1> (motion order and temporal structure): fully_preserved - starting pose, gesture order, arm raise amplitude, turns, holds, speed accents and ending pose.",
            f"<Subject 3> (appears in [Shot 1]): attribute_transfer - the choreography goes to <Subject 1>; the identity, hair and clothes of {who} and the original setting{f' ({old})' if old else ''} never appear.",
            *(f"{tag}: reference - {role_text(r)}." for tag, r in more)],
        "detailed_description": [
            f"The target video is {kind}, in the light of <Subject 2>.",
            "[Shot 1] <Subject 1> performs in <Subject 2>, the feet and a soft shadow rest on its ground. Shoulders, elbows, wrists, hands, head, torso, hips, knees and feet follow the reference frame by frame, "
            f"left and right as seen there, with the same timing, framing and camera movement.{' ' + moves if moves else ''}{f' {note}.' if note else ''} A back view stays a back view. "
            "The movement is already underway where the reference begins, and the last frame matches its last pose."],
        "overall_soundscape": ["The source soundtrack continues throughout." if keep_audio else "Natural ambient sound matching the scene."],
        "non_diegetic_music": ["The music of the source, unchanged." if keep_audio else "N/A"],
    }
    return "\n\n".join("\n".join([f"{name}:", *lines]) for name, lines in parts.items())


def _stands(x: dict, i: int, n: int) -> str:
    """Which grey body it is: they look alike, so only the place tells. Said by the user, or as they are listed, from left to right."""
    if m := re.search(r"\b(left|right|middle|cent(?:er|re))\b", x["who"], re.I):
        return {"left": "on the left", "right": "on the right"}.get(m[1].lower(), "in the middle")
    return ("on the left", "on the right")[i] if n == 2 else "on the left" if not i else "on the right" if i == n - 1 else "in the middle" if n == 3 else f"number {i + 1} from the left"


def _guided_several(p, keep_audio: bool) -> str:
    """Several people, by the way the movement is taken."""
    if p.motion == "swap":
        return body_swap(p)
    if p.motion == "lora":
        return "motion_transfer:\n" + _several(p, keep_audio)
    if p.motion == "depth":
        text, depth = _several(p, keep_audio), "<Video 2> is the synchronized depth rendering of <Video 1>: body silhouettes, limbs and who is in front at every moment. It shows nobody else and is never seen."
        line = "<Video 1> is the source video for the target video edit."
        return text.replace(line, f"{line}\n{depth}") if line in text else f"{text} {depth}"
    cast, at = people(p), new_place(p)
    n, note = len(cast), " ".join(p.swap_scene_note.split()).rstrip(".")
    given = p.motion_colors or (colors_for([x["who"] for x in cast], min(n, 4)) if not p.motion_video.strip() else [])         # not made yet: the colours it will have
    paint = [re.sub(r"[^\w -]", "", str(given[i])) if i < len(given) else "" for i in range(n)]
    here, rest = [_stands(x, i, n) for i, x in enumerate(cast)], f"<Subject {n + 1}>"
    body = [f"the {paint[i]} body" if paint[i] else f"the grey body {here[i]}" for i in range(n)]
    told = all(paint)                                      # by colour: that stays true when they change places
    look = [x["desc"].rstrip(".") or "the character" for x in cast]
    more = [(f"<Picture {i}>", r) for i, x in enumerate((e for e in p.extra_ref_images if e.strip()), 2) if i <= 7 and i != at
            and (r := (p.extra_ref_roles[i - 2].strip() if i - 2 < len(p.extra_ref_roles) else "") or "other")]
    kind = {"cartoon_3d": "a 3D cartoon animation with compact stylized characters", "anime": "an illustrated character animation with clean detailed rendering"}.get(p.char_type, "photorealistic live-action footage")
    acts = " ".join(f"<Subject {i + 1}>, {look[i]}, is always where {body[i]} is and does exactly what it does." for i in range(n)) + (
        " When the bodies change places, turn or pass in front of each other, the characters do the same." if told else "")
    bodies = f"{NUMBERS[n]} plain 3D bodies on empty black: {', '.join('one ' + x for x in paint[:-1])} and one {paint[-1]}. The colours only say who is who" if told else f"{NUMBERS[n]} plain {'' if any(paint) else 'grey '}3D bodies on empty black"
    parts = {
        "subject_definitions": [
            *(f"<Subject {i + 1}> is {look[i]}, shown in <Picture {x['picture']}>." for i, x in enumerate(cast)),
            f"{rest} is " + (f"the place in <Picture {at}>." if at else f"the place of the target video: {note or 'a plain, quiet setting'}."),
            f"<Video 1> shows {bodies}. They show only motion: poses, timing, framing and camera. They are nobody else, and the black is not a place.",
            *(f"{tag} provides {role_text(r)}." for tag, r in more)],
        "summary": ["[reference generation] " + " ".join(f"<Subject {i + 1}> performs the motion of {body[i]} in <Video 1>." for i in range(n)) + f" Timing, framing and camera are those of <Video 1>. The place around them is {rest} from the first frame to the last."],
        "retention_analysis": [
            *(f"<Subject {i + 1}> (appears in [Shot 1]): fully_preserved - face, hair, body and clothing stay those of <Picture {x['picture']}> in every frame and are never mixed with those of anyone else." for i, x in enumerate(cast)),
            f"{rest} (appears in [Shot 1]): fully_preserved - the ground, the surroundings and the light stay in their places.",
            "<Video 1> (motion, timing, framing): fully_preserved - every pose, turn, look and gesture is followed at the same moment and the same place in the picture. The plain bodies and the black background are never seen."],
        "detailed_description": [
            f"The target video is {kind}, in the light of {rest}.",
            f"[Shot 1] {acts} Heads, shoulders, arms, hands, bodies and legs follow the reference frame by frame, left and right as seen there. The faces stay natural: small, soft changes of expression as they are seen there, "
            f"never exaggerated.{f' {note}.' if note and at else ''} The movement is already underway where the reference begins, and the last frame matches its last pose."],
        "overall_soundscape": ["The source soundtrack continues throughout." if keep_audio else "Natural ambient sound matching the scene."],
        "non_diegetic_music": ["N/A"],
    }
    return "\n\n".join("\n".join([f"{name}:", *lines]) for name, lines in parts.items())


SORT = {"realistic": "real person", "cartoon_3d": "3D game character", "anime": "anime character"}


def body_swap(p) -> str:
    """The words the character swap LoRA was trained on, after the AusBoss workflow: one line that begins with body_swap:, where the blurred clip is "the guide video"."""
    sort, scope = SORT.get(p.char_type, SORT["realistic"]), p.swap_scope
    a = "an" if sort[0] in "aeiou" else "a"
    one = lambda x: " ".join(x.split()).rstrip(".")      # noqa: E731
    me, wear, note = one(p.role_desc), one(re.split(r"\s\|\|(?=\s|$)", p.swap_wear)[0]), one(p.swap_scene_note)
    more = [(f"<Picture {i}>", role_text(r)) for i, x in enumerate((e for e in p.extra_ref_images if e.strip()), 2) if i <= 7
            and (r := (p.extra_ref_roles[i - 2].strip() if i - 2 < len(p.extra_ref_roles) else "") or "other")]
    who = one(p.target_desc)
    old = f"the main subject of the guide video{f' ({_the(who)})' if who else ''}"
    body = "body pose" if scope == "outfit" else "body, clothing, body pose"
    gives = f"The guide video provides the scene and the performance: its background, environment, lighting, camera, framing, {body}, hand and arm movement, head rotation, gaze direction, lip movement and facial expression, frame by frame"
    took = {"outfit": f"{old} is replaced from head to toe by <Subject 1>, in the same pose, wearing the outfit of <Picture 1>",
            "body": f"{old} is replaced from head to toe by <Subject 1>, in the same pose, body shape and clothes",
            "head": f"only the head of {old} is replaced: its face and hair become <Subject 1>"}[scope if scope in ("body", "head") else "outfit"]
    dress = (f" <Subject 1> also wears the complete outfit shown in <Picture 1>{': ' + wear if wear else ''}." if scope == "outfit" else " The clothes in <Picture 1> are not used.")
    does = {"outfit": "from head to toe, the whole person in the look of <Picture 1>, in the complete outfit of <Picture 1>, keeping the scene, camera and",
            "body": "from head to toe, the whole person in the look of <Picture 1>, keeping the scene, camera, the same clothes and"}.get(scope, "")
    said = f"Replace the guide subject with <Subject 1> {does} the complete motion and performance of the guide video." if does else \
        "Replace the head of the guide subject with <Subject 1>, keeping the scene, camera, clothing and the complete motion and performance of the guide video."
    worn = (f"<Subject 1> wears {wear or 'the outfit of <Picture 1>'}, exactly the same in every frame: the outfit of <Picture 1>, and never the clothes of the guide video." if scope == "outfit" else
            (f"In the guide video the main subject wears {wear}, and <Subject 1> wears exactly the same in every frame" if wear else "<Subject 1> wears exactly the clothes the main subject wears in the guide video, in every frame")
            + ": the same neckline and fit as in the guide video.")
    look = (f"The face and hair of <Subject 1> have the look of {a} {sort}, the look of <Picture 1>, in every frame, and never the look of any other kind of character." if scope == "head" else
            f"<Subject 1> is {a} {sort} from head to toe in every frame: the face, hair, neck, shoulders, arms, hands, fingers and clothes all have the look of {a} {sort}, the look of <Picture 1>, and never the look of any other kind of character.")
    hers = {"outfit": "the same body shape", "body": "the same body shape, clothing and everything worn on the neck and body"}.get(scope, "the guide subject's own body, clothing and everything worn on the neck and body")
    gap = "the old hair and the old clothes were, the new outfit" if scope == "outfit" else "the old hair was, that same clothing in the same color"
    return (f"body_swap: subject_definitions: <Subject 1> is the person shown in <Picture 1>, {sort}{', ' + me if me else ''}, whose identity, face, head and hair define the character in the target video.{dress}"
            f"{''.join(f' {tag} provides {r}.' for tag, r in more)} {gives}; {took}.  summary: [video generation + reference] {said}  detailed_description: [Shot 1] <Subject 1> takes the exact place of the guide subject, "
            f"with {hers}, and moves with the same timing, body pose, gestures, head motion, gaze, speech and facial expressions, while keeping the identity from <Picture 1>: facial structure, hair, hair length and skin stay stable in every frame. "
            f"{worn} {look} The surroundings and the objects stay as they are in the guide video. Where {gap}, bare skin and background simply continue. The background, {'' if scope == 'outfit' else 'clothing, '}lighting, colors and camera of the guide video are preserved."
            f"{f' {note}.' if note else ''} Prevent identity drift, clothing changes, texture crawling and flicker.")


def guided(p, keep_audio: bool, seen: dict | None = None) -> str:
    """The same when the movement is taken from a grey body, from the clip with its depth beside it, or by the motion transfer LoRA (motion.py). Without a
    picture of a new place the place is that of the clip; a grey video shows none, so there it has to be told."""
    if p.motion == "swap":
        return body_swap(p)
    seen, at, way = seen or {}, new_place(p), p.motion
    said = lambda k: " ".join(str(seen.get(k) or "").split()).rstrip(".")      # noqa: E731
    who = " ".join(p.target_desc.split())
    who = _the(who) if who else "the original performer"
    me = p.role_desc.strip().rstrip(".") or said("look") or "the character"
    new, old, note = said("place_new"), said("place_old"), " ".join(p.swap_scene_note.split()).rstrip(".")
    kind = said("style") or {"cartoon_3d": "a 3D cartoon animation with a compact stylized character", "anime": "an illustrated character animation with clean detailed rendering"}.get(p.char_type, "photorealistic live-action footage")
    sheet = ", a character sheet of one single person seen from several sides" if p.is_turnaround else ""
    more = [(f"<Picture {i}>", r) for i, x in enumerate((e for e in p.extra_ref_images if e.strip()), 2) if i <= 7 and i != at
            and (r := (p.extra_ref_roles[i - 2].strip() if i - 2 < len(p.extra_ref_roles) else "") or "other")]
    moves = " ".join(_moves(seen))
    place = f"the place in <Picture {at}>{': ' + new if new else ''}" if at else f"the place of the target video: {old or note or 'a plain, quiet setting'}" if way == "grey" else f"the place of <Video 1>, which stays as it is{': ' + old if old else ''}"
    gone = f"the identity, hair and clothes of {who}" + (f" and the original setting{f' ({old})' if old else ''}" if at and not p.motion_clip.strip() else "")     # cut out, the old place is not to be seen: named, it would be painted
    mild = " The face stays natural: small, soft changes of expression as they are seen there, never exaggerated, the mouth no wider open than there."
    body = "Shoulders, elbows, wrists, hands, head, torso, hips, knees and feet follow the reference frame by frame, left and right as seen there, with the same timing, framing and camera movement."
    cut = way == "depth" and bool(p.motion_clip.strip())       # nothing of a place is in the clip: said once and in the abstract, the emptiness is taken over
    there = (f" The whole picture is filled by <Subject 2> in every frame, also in close-ups and low views{': ' + (new if at else old) if (new if at else old) else ''}. Its ground lies under the feet, "
             "its surroundings and its sky stand behind and beside <Subject 1>, its light falls on <Subject 1>.") if cut else ""
    acts = (" " + moves if moves else "") + (f" {note}." if note and (at or way != "grey" or old) else "") + " A back view stays a back view."
    if way == "lora":                                     # its word stands first; the form is the one its maker shows
        parts = {
            "motion_transfer": [],
            "subject_definitions": [f"<Subject 1> is {me}, shown in <Picture 1>{sheet}; it takes the place of {who} in the guide video.",
                                    *([f"<Picture {at}> is the target environment{': ' + new if new else ''}."] if at else []), *(f"{tag} provides {role_text(r)}." for tag, r in more)],
            "summary": ["[video generation + reference] <Subject 1> performs the motion of <Video 1>. <Picture 1> gives the identity and outfit; the camera, the timing and "
                        + (f"the framing come from the guide, the place comes from <Picture {at}>." if at else "the setting come from the guide.")],
            "retention_analysis": [
                "<Subject 1> (<Picture 1>): fully_preserved - rendering style, identity, face, hair, body proportions and clothing stay those of the picture in every frame, through turns, back views, occlusion and camera moves.",
                *([f"<Picture {at}>: attribute_transfer - gives the whole environment and its light; the guide environment is not shown."] if at else []),
                "<Video 1>: attribute_transfer - body motion, gestures, head and gaze, expressions, timing, framing and camera are followed; the original performer's appearance is not shown.",
                *(f"{tag}: reference - {role_text(r)}." for tag, r in more)],
            "detailed_description": [f"[Shot 1] The scene is {new or f'the place in <Picture {at}>' if at else old or 'the setting of the guide'}.{' The ground and the surroundings are always those of this place, also in close-ups, low shots and turns.' if at else ''}{acts}"],
            "overall_soundscape": ["N/A"], "non_diegetic_music": ["N/A"]}
        return "\n".join("\n".join([f"{name}:", *lines]) for name, lines in parts.items())
    if way == "grey":
        videos = ["<Video 1> is a plain grey 3D body model on empty black. It shows only motion: poses, timing, framing and camera. It is not a second performer, and the black is not a place."]
        summary = "<Subject 1> performs the complete motion of <Video 1> with its exact timing, framing and camera. The place around <Subject 1> is <Subject 2> from the first frame to the last."
        keep = ["<Video 1> (motion, timing, framing): fully_preserved - every pose, turn, step, arm height and hold is followed at the same moment and the same place in the picture. The grey body and the black background are never seen."]
    else:
        people = " Its performer, the clothes and the empty background are replaced and never appear." if cut else ""
        videos = [f"<Video 1> is the source clip. {who[0].upper() + who[1:]} in it supplies the complete visible motion sequence, gesture timing, body direction, framing and camera movement.{people}",
                  "<Video 2> is the synchronized depth rendering of the exact same clip as <Video 1>. It supplies body silhouette, 3D limb placement, arm extension, foreground depth and torso orientation at every corresponding frame. "
                  "It is not a second performer or a separate choreography.",
                  "<Subject 3> is the choreography taken jointly from <Video 1> and <Video 2>, to be transferred onto <Subject 1>."]
        summary = ("The target video places <Subject 1> in <Subject 2> and transfers <Subject 3> with the exact timing of <Video 1> and the exact 3D body geometry of <Video 2>. "
                   "The place around <Subject 1> is <Subject 2> from the first frame to the last.")
        keep = ["<Video 1> (motion order and temporal structure): fully_preserved - starting pose, gesture order, arm raise amplitude, turns, holds, speed accents and ending pose.",
                "<Video 2> (corresponding 3D body geometry): fully_preserved - depth silhouette, shoulder tilt, elbow extension, raised-arm height, hip rotation and leg stance at every matching frame of <Video 1>.",
                f"<Subject 3> (appears in [Shot 1]): attribute_transfer - the choreography goes to <Subject 1>; {gone} and the {'' if cut else 'grey '}depth shading never appear."]
    parts = {
        "subject_definitions": [f"<Subject 1> is {me}, shown in <Picture 1>{sheet}.", f"<Subject 2> is {place}.", *videos, *(f"{tag} provides {role_text(r)}." for tag, r in more)],
        "summary": [f"[reference generation] {summary}"],
        "retention_analysis": [
            "<Subject 1> (appears in [Shot 1]): fully_preserved - rendering style, identity, face, hair, body proportions and every piece of clothing stay those of <Picture 1> in every frame, through turns, back views and camera moves.",
            "<Subject 2> (appears in [Shot 1]): fully_preserved - the ground, the surroundings and the sky stay in their places in wide views, close-ups and low views.",
            *keep, *(f"{tag}: reference - {role_text(r)}." for tag, r in more)],
        "detailed_description": [
            f"The target video is {kind}, in the light of <Subject 2>.",
            f"[Shot 1] <Subject 1> performs in <Subject 2>, the feet and a soft shadow rest on its ground.{there} {body}{mild if way == 'grey' else ''}{acts} "
            "The movement is already underway where the reference begins, and the last frame matches its last pose."],
        "overall_soundscape": ["The source soundtrack continues throughout." if keep_audio else "Natural ambient sound matching the scene."],
        "non_diegetic_music": ["The music of the source, unchanged." if keep_audio else "N/A"],
    }
    return "\n\n".join("\n".join([f"{name}:", *lines]) for name, lines in parts.items())


def both(p, keep_audio: bool, seen: dict | None = None) -> str:
    """A new character in a new place with Viggle's edit model, in the six sections its makers ask for: the finished video is described, and
    what goes is named piece by piece. seen: what a model saw in the clip and the pictures: {place_old, place_new, look, style, shots: [{from, to, action}]}."""
    seen, at = seen or {}, new_place(p)
    said = lambda k: " ".join(str(seen.get(k) or "").split()).rstrip(".")      # noqa: E731
    who = " ".join(p.target_desc.split())
    who = _the(who) if who else "the main person"
    me, place = p.role_desc.strip().rstrip(".") or said("look") or "the character shown in <Picture 1>", f"the place shown in <Picture {at}>"
    new, old = said("place_new"), said("place_old")
    note = " ".join(p.swap_scene_note.split()).rstrip(".")
    kind = said("style") or {"cartoon_3d": "a 3D cartoon animated video with a compact stylized character", "anime": "a 2D anime-styled video"}.get(p.char_type, "a photorealistic live-action video")
    roles = [(f"<Picture {i}>", (p.extra_ref_roles[i - 2].strip() if i - 2 < len(p.extra_ref_roles) else "") or "other") for i, x in enumerate((e for e in p.extra_ref_images if e.strip()), 2)][:6]
    keys = [(tag, n) for tag, r in roles if (n := keyframe_at(r)) is not None]
    more = [(tag, r) for tag, r in roles if keyframe_at(r) is None and tag != f"<Picture {at}>"]
    moves = _moves(seen)
    acts = " ".join(moves) or f"<Subject 1> moves exactly as {who} does in <Video 1>: the same poses, turns, gestures, looks and expressions at the same moments."
    parts = {
        "subject_definitions": [
            f"<Video 1> is the source video for the target video edit. It supplies the shots, the camera, the actions of {who} and the timing.",
            f"<Subject 1> is the performer of the target video: {me}, as in <Picture 1>" + (", a character sheet that shows this one person several times" if p.is_turnaround else "") + f". <Subject 1> stands in the place of {who} of <Video 1>.",
            f"<Subject 2> is the setting of <Video 1>{': ' + old if old else ''}.",
            f"<Subject 3> is {place}{': ' + new if new else ''}.",
            *(f"{tag} is a frame of the target video, exactly as the target video shows it at {clock(n / 24)}." for tag, n in keys),
            *(f"{tag} provides {role_text(r)}." for tag, r in more)],
        "summary": [
            f"[video editing{' + audio reuse' if keep_audio else ''}] The target video is an edited version of <Video 1>. <Subject 1> performs exactly the same poses, turns, gestures and expressions as {who} in <Video 1>, "
            "with the same framing, camera motion and timing, and the whole scene takes place in <Subject 3> instead of <Subject 2>."],
        "retention_analysis": [
            "<Video 1> (source video editing): partially_preserved - the camera motion, the framing, every body movement, the expressions and their timing are copied frame for frame; "
            f"the look of {who} and the whole setting are not kept.",
            "<Subject 1> (appears in [Shot 1]): new - face, hair, body and outfit are those of <Picture 1> in every frame, from the front, from the side and from behind; "
            f"nothing of the look of {who} remains.",
            "<Subject 2>: replaced - the ground, the background and the light of <Video 1> give way to <Subject 3> in every frame; nothing of the old setting remains anywhere.",
            f"<Subject 3> (appears in [Shot 1]): new - taken from <Picture {at}>: its ground where the old ground was, its background where the old background was, and its light on <Subject 1>, whose shadow falls on that ground.",
            *(f"{tag} (target keyframe): fully_preserved - the target video passes through this exact frame." for tag, _ in keys),
            *(f"{tag}: reference - {role_text(r)}." for tag, r in more)],
        "detailed_description": [
            f"The target video is {kind}, set in {place}.",
            f"[Shot 1] From the very first frame <Subject 3> fills the whole picture around <Subject 1>, and it stays there in every frame, in wide views, in close-ups and in low views. {acts}"
            + "".join(f" At {clock(n / 24)} the scene matches {tag}." for tag, n in keys) + (f" {note}." if note else "")
            + " The place stays consistent behind <Subject 1> throughout."],
        "overall_soundscape": ["The source soundtrack continues throughout." if keep_audio else "Natural ambient sound matching the scene."],
        "non_diegetic_music": ["N/A"],
    }
    return "\n\n".join("\n".join([f"{name}:", *lines]) for name, lines in parts.items())


def _placed(p, keep_audio: bool, words) -> str:
    """Person and place together: the six sections, or, in one sentence or for several people, the words of any other swap."""
    return both(p, keep_audio) if p.prompt_style == "h3_6section" and not p.swap_people else words(p.model_copy(update={"swap_engine": "viggle_swap"}), keep_audio)


def unwrap(text: str) -> str:
    """A finished prompt that was once pasted into the description comes back out of its sentence."""
    text = (text or "").strip()
    m = re.match(r"replace the .*? in <video 1> with a single character \(", text, re.I | re.S)
    if not m:
        return text
    depth = 1
    for i in range(m.end(), len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            inner = text[m.end():i].strip()
            return inner if text[i + 1:].lstrip().lower().startswith("from <picture 1>") and COMPLETE.search(inner) else text
    return text


def swap_prompt(p: SwapParams, keep_audio: bool) -> str:
    """What tela gets: the user's own text, or the one built from the form."""
    custom = unwrap(p.custom_prompt)
    if custom:
        return custom
    if p.motion and (p.swap_engine or "ref2va") == "ref2va":
        return (_guided_several if p.swap_people else guided)(p, keep_audio)
    if (p.swap_engine or "").strip().lower() == "viggle_edit":
        if new_place(p):
            return _placed(p, keep_audio, swap_prompt)
        return (p.role_desc or p.target_desc or "Edit the video according to the reference keyframes.").strip()
    if COMPLETE.search(p.role_desc or ""):
        return p.role_desc.strip()
    away = new_place(p) if (p.swap_engine or "ref2va") == "ref2va" and not p.keep_bg and not p.swap_people else 0
    if away and p.prompt_style == "h3_6section":
        return elsewhere(p, keep_audio)

    if p.swap_people or swap_pins(p.model_copy(update={"pins": ""})) and p.swap_engine == "viggle_swap":
        return (_remake if p.swap_engine == "viggle_swap" else _several)(p, keep_audio)

    desc = p.role_desc.strip()
    blurred = "blurred " if p.blur_mode != "none" else ""
    whom = re.sub(r"^(the|a|an)\s+", "", p.target_desc.strip(), flags=re.I)
    target = f"the {blurred}{whom or ('person' if blurred else 'main person')}"
    who, retained, body, compact = KINDS.get(p.char_type, KINDS["realistic"])
    sheet = " (which is a multi-view character turnaround sheet of a single character; render only ONE character)" if p.is_turnaround else ""
    others = "other people, scene background, camera movement and lighting" if p.keep_bg else "other people and camera movement"
    note = " ".join(p.swap_scene_note.split()).rstrip(".")
    note = f" Scene direction: {note}." if note else ""
    if away:
        note = (f" The whole setting is the place in <Picture {away}>, from the first frame to the last, in wide shots, close-ups and low shots: its ground is under the feet, its surroundings are behind, "
                f"its light falls on the character. Nothing of the original location in <Video 1> is seen.{note}")

    roles = [p.extra_ref_roles[i].strip() if i < len(p.extra_ref_roles) else "" for i, x in enumerate(p.extra_ref_images) if x.strip()][:6]
    tags = ", ".join(f"<Picture {n}>" + (f" ({role_text(r)})" if r and r.lower() != "other" else "") for n, r in enumerate(roles, 2))
    extra = f", incorporating details from {tags}," if tags else ","

    if p.prompt_style != "h3_6section":
        if desc:
            return (f"Replace {target} in <Video 1> with a single character ({desc}) from <Picture 1>{sheet}, with {retained} consistently in every "
                    f"frame{extra} repeating the same actions and timing, keeping the {others} from <Video 1>.{note}")
        return (f"Replace {target} in <Video 1> with the character shown in <Picture 1>{sheet}{extra} strictly keeping the exact face, hairstyle, "
                f"skin tone, and clothing from <Picture 1> consistent in every frame, repeating the same actions and timing, and keeping the "
                f"{others} from <Video 1>.{note}")

    desc = desc or "the character"
    sound = keep_audio
    parts = {
        "subject_definitions": [
            f"<Subject 1> is {who} {desc} from <Picture 1>{sheet}.",
            *(f"<Picture {n}> provides {role_text(r)}." for n, r in enumerate(roles, 2)),
            f"<Subject 2> is {target} in <Video 1>, the one being replaced.",
            f"<Subject 3> is everything else in <Video 1>: the {others}.",
            "<Video 1> is the source video for the target video edit.",
            sound and "<Audio 1> is the synchronized audio track of <Video 1> and is reused in the target video."],
        "summary": [
            f"[video editing + reference generation{' + audio reuse' if sound else ''}] The target video is an edited version of <Video 1>. "
            "<Subject 2> is fully replaced by <Subject 1>, who stands in the same position and performs the same actions. "
            "Everything else in <Subject 3> stays as it is in <Video 1>."],
        "retention_analysis": [
            f"<Subject 1> (appears in [Shot 1]): fully_preserved - {retained}.",
            "<Subject 2> (position, actions and blocking): attribute_transfer - the exact position, posture, movements and timing of "
            f"<Subject 2> are transferred onto <Subject 1>{body}.",
            f"<Subject 3> (appears in [Shot 1]): fully_preserved - the {others} stay exactly as in <Video 1>.",
            sound and "<Audio 1>: fully_copy - <Audio 1> is reused 1:1 as the target video's complete final audio track."],
        "detailed_description": [
            f"[Shot 1] In the same framing as <Video 1>, <Subject 1> ({desc}) stands exactly where {target} stood and repeats the same actions with "
            f"the same timing{compact}{extra} {target} is fully replaced by <Subject 1>. The {others} stay exactly as in <Video 1>.{note}"],
        "overall_soundscape": ["The audio of <Audio 1> continues unchanged throughout the video." if sound else "Natural ambient sound matching the scene."],
        "non_diegetic_music": ["N/A"],
    }
    return "\n\n".join("\n".join([f"{name}:", *(x for x in lines if x)]) for name, lines in parts.items())


# ---- a prompt to fill in -------------------------------------------------------------------------
EDIT_TEMPLATE = ("Remove the background pedestrians in <Video 1> while preserving the camera motion, street lighting, "
                 "and main subject unchanged.")
SHORT_ROLES = {"outfit": "outfit/accessories", "prop": "handheld prop", "bg": "background environment", "symbol": "symbol or badge detail",
               "face": "supplemental character angle", "other": "supplementary visual detail", "custom": "supplementary visual detail", "keyframe": "a finished frame"}


def swap_template(p, keep_audio: bool) -> str:
    """The WebUI's "structure template": the form's own words in the chosen structure, to go on writing from."""
    if p.motion and (p.swap_engine or "ref2va") == "ref2va":
        return (_guided_several if p.swap_people else guided)(p, keep_audio)
    if p.swap_engine == "viggle_edit":
        return _placed(p, keep_audio, swap_template) if new_place(p) else EDIT_TEMPLATE
    if p.swap_people or swap_pins(p.model_copy(update={"pins": ""})) and p.swap_engine == "viggle_swap":
        return (_remake if p.swap_engine == "viggle_swap" else _several)(p, keep_audio)
    who, new, note = p.target_desc.strip(), p.role_desc.strip(), p.swap_scene_note.strip()
    target, role = f"the {who}" if who else "the main person", new or "the character"
    lead = f"the character ({new})" if new else "the character"
    n = len([x for x in p.extra_ref_images if x.strip()][:6])
    extra = [(f"<Picture {i + 2}>", SHORT_ROLES.get(r := (p.extra_ref_roles[i] if i < len(p.extra_ref_roles) else "other").strip() or "other", r)) for i in range(n)]
    others = "other people, scene background, camera movement and lighting" if p.keep_bg else "other people and camera movement"
    if p.prompt_style != "h3_6section":
        with_ = f" (incorporating {', '.join(f'{r} from {pic}' for pic, r in extra)})" if extra else ""
        return (f"Replace {target} in <Video 1> with {role} from <Picture 1>{with_}, keeping the exact face, hairstyle, skin tone, and clothing "
                f"from <Picture 1> consistent in every frame, repeating the same actions and timing, and keeping the {others} from <Video 1>."
                + (f" Scene guidance: {note}." if note else ""))
    pics = ", ".join(pic for pic, _ in extra)
    return "\n".join([
        "subject_definitions:", f"<Subject 1> is {lead} from <Picture 1>.",
        *(f"{pic} provides {r} for <Subject 1>." for pic, r in extra),
        f"<Subject 2> is {target} in <Video 1>, the one being replaced.",
        f"<Subject 3> is everything else in <Video 1>: the {others}.", "<Video 1> is the source reference video.",
        *(["<Audio 1> is the synchronized audio track of <Video 1> and is reused."] if keep_audio else []),
        "", "summary:",
        f"[video editing + reference generation{' + audio reuse' if keep_audio else ''}] Replace <Subject 2> in <Video 1> with <Subject 1> while keeping <Subject 3> consistent.",
        "", "retention_analysis:",
        "<Subject 1> (appears in [Shot 1]): fully_preserved - face, hairstyle, skin tone, and outfit from <Picture 1>.",
        "<Subject 2> (position and motion): attribute_transfer - exact posture, position, actions, and timing transferred to <Subject 1>.",
        f"<Subject 3> (appears in [Shot 1]): fully_preserved - {others} stay consistent with <Video 1>.",
        *(["<Audio 1>: fully_copy - original synchronized audio track reused 1:1."] if keep_audio else []),
        "", "detailed_description:",
        f"[Shot 1] In the same framing as <Video 1>, <Subject 1> occupies the exact position of {target}"
        + (f", incorporating details from {pics}," if pics else ",")
        + f" performing the same actions and timing while {others} match <Video 1>." + (f" Scene & camera guidance: {note}." if note else ""),
        "", "overall_soundscape:",
        "The original synchronized audio of <Audio 1> continues uninterrupted." if keep_audio else "Natural ambient sound matching the scene.",
        "", "non_diegetic_music:", "N/A"])
