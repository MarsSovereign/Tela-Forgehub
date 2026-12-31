"""What the user says about a shot's material: a name to call it by in the prompt, what it shows, what it is for, how much of it is kept, whose it is.

`material` = {file: {name, what: [...], use, keep: {identity, clothing, pose, background}, owner, desc, words, sound}}. Where a file goes in the render
is not decided here but by the shot's own fields (ref_items, first_frame, control_media ...). What is said here only becomes words:

@name     the tag tela gives the file, <Picture 2>
the rest  sentences in the sections H3 was trained on, put in front of a prompt that has no such sections of its own; the user's text stays word for word.
          `explain` off: the names only. A file nothing was said about adds nothing."""
from __future__ import annotations

import re
from typing import Any, Callable

from .engines.compile_video import is_audio, is_video, parse_ref
from .engines.windows import each

GEN = ("standard", "multiref", "fl2va", "extend")
SECTIONS = re.compile(r"^\s*(?:subject_definitions|retention_analysis|detailed_description|face_motion)\s*:", re.M | re.I)
MARK = "\x02{}\x03"                                       # stands for the tag of a frame, which is numbered after the characters' pictures

# what a picture shows: (what the prompt calls it, how it goes with whoever it belongs to, what is kept of it)
PICTURE = {
    "person": ("the person", "is also shown", "identity, face and build"),
    "face": ("the face", "has the face", "facial features, hairstyle and age"),
    "clothing": ("the outfit", "wears the outfit", "cut, colour and material"),
    "pose": ("the pose", "takes the pose", "posture and limb placement"),
    "scene": ("the environment", "is in the environment", "layout, furnishing and lighting"),
    "style": ("the visual style", "is rendered in the visual style", "palette, texture and grade"),
    "animal": ("the animal", "goes with the animal", "markings, coat and build"),
    "object": ("the object", "goes with the object", "shape, colour and markings"),
    "prop": ("the prop", "carries the prop", "shape, colour and wear"),
}
BEINGS = ("person", "face", "animal")
VIDEO = {"motion": "the movement of the people", "camera": "the camera movement", "scene": "the environment", "rhythm": "the cuts and the rhythm", "person": "the person"}
KEEP = {"identity": "high", "clothing": "high", "pose": "low", "background": "ignore"}          # what counts when nothing was chosen
FRAMES = {"first": "the first frame", "last": "the last frame", "key": "a keyframe"}


def _text(x: Any) -> str:
    return " ".join(str(x or "").split()).rstrip(".。")


def spoken_of(m: dict | None) -> bool:
    """Was more said about it than its name?"""
    return bool(m) and any(m.get(k) for k in ("what", "use", "keep", "owner", "desc"))


def silent(p: Any, file: str) -> bool:
    """A reference video whose own sound the model is not to hear."""
    return (p.material.get(file) or {}).get("sound") == "off"


def ends(p: Any, joined: bool = False, tail: bool = False) -> tuple[str, ...]:
    """Which of its first and last frame a render really gets: a neighbour or a clip takes the place of the picture on its side."""
    mode = p.video_submode
    at = ("first", "last") if mode == "fl2va" else ("last",) if mode == "extend" and not p.extend_soft and not p.extend_at else ()
    return tuple(x for x in at if getattr(p, f"{x}_frame").strip() and not (x == "first" and joined) and not (x == "last" and tail))


def passes(p: Any) -> bool:
    """Do its keyframes reach the render?"""
    return p.video_submode != "extend" or not p.extend_soft and not p.extend_at


def cards(p: Any, refs: list[str], sounds: Callable[[str], bool], *, joined: bool = False, tail: bool = False) -> list[dict]:
    """The files of a shot as the prompt can name them: {file, kind, tag, role, at, m}. refs: the references that are sent. A video with a sound that
    is sent along takes an <Audio n> of its own, before those of the sound files."""
    said, out, n = p.material, [], {"Picture": 0, "Video": 0, "Audio": 0}

    def tag(kind: str) -> str:
        n[kind] += 1
        return f"<{kind} {n[kind]}>"

    def add(file: str, kind: str, role: str, tag: str, at: float = 0) -> None:
        out.append({"file": file, "kind": kind, "role": role, "tag": tag, "at": at, "m": said.get(file) or {}})
    paths = [parse_ref(x)["path"] for x in refs]
    n["Audio"] = sum(is_video(f) and sounds(f) for f in paths)
    for f in paths:
        kind = "video" if is_video(f) else "audio" if is_audio(f) else "image"
        add(f, kind, "ref", tag({"video": "Video", "audio": "Audio"}.get(kind, "Picture")))
    for i, x in enumerate(p.mid_frames if passes(p) else []):
        if f := str(x.get("file") or "").strip():
            add(f, "image", "key", MARK.format(f"k{i}"), float(x.get("at") or 0))
    for role in ends(p, joined, tail):
        add(getattr(p, f"{role}_frame").strip(), "image", role, MARK.format(role))
    has = {x["file"] for x in out}
    for role, f in (("extend", p.extend_clip if p.video_submode == "extend" else ""), ("control", p.control_media), ("lock", p.audio_file if p.audio_mode == "custom_file" else "")):
        if (f := parse_ref(f)["path"] if f.strip() else "") and f not in has:
            add(f, "video" if is_video(f) else "audio" if is_audio(f) else "image", role, "")
    return out


def _hits(text: str, names: dict[str, Any]):
    if not names or "@" not in text and "＠" not in text:
        return
    for m in re.finditer(f"[@＠]({'|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True))})", text):
        if m.end() < len(text) and re.match(r"[A-Za-z0-9_]", text[m.end()]) and re.search(r"[A-Za-z0-9_]$", m[1]):
            continue                                       # a name in Latin letters or with a number ends where the word ends
        yield m, names[m[1]]


def _owner(x: dict, all_: list[dict], people: list[dict]) -> dict | None:
    """The character or the other file this one belongs to; one that is gone counts for nothing."""
    o = str(x["m"].get("owner") or "")
    if not o or o == x["file"]:
        return None
    return next((c for c in people if c["id"] == o), None) or next((y for y in all_ if y["file"] == o and y["tag"] and not y["m"].get("owner")), None)


def _owners(all_: list[dict], people: list[dict]) -> dict[str, str]:
    """{card's file: whom it belongs to, as the prompt says it}"""
    return {x["file"]: f"@{o['name']} " if "id" in o else o.get("subject") or o["tag"] for x in all_ if (o := _owner(x, all_, people))}


def told_of(p: Any) -> bool:
    """Does what is said about the material go into this prompt?"""
    return bool(p.material) and p.explain and not SECTIONS.search(p.prompt) and p.video_submode in GEN and not p.face_motion.get("mesh")


def said_names(raw: dict, people: list[dict]) -> str:
    """The prompt and, behind it, the characters that something belongs to: they play a part though the text does not name them."""
    text = str(raw.get("prompt") or "")
    if raw.get("explain") is False or SECTIONS.search(text):
        return text
    ids = {str(m.get("owner") or "") for m in (raw.get("material") or {}).values()}
    return "\n".join([text, *(f"@{c['name']} " for c in people if c["id"] in ids)]) if ids - {""} else text


def _kept(x: dict) -> tuple[str, str]:
    """(relationship marker, what stays and what may change) of a picture."""
    what = [w for w in x["m"].get("what") or [] if w in PICTURE]
    keep = {**KEEP, **(x["m"].get("keep") or {})}
    level = {"high": "stays exactly the same", "medium": "stays recognizable, small changes are fine", "low": "is only a loose guide"}
    being = not what or any(w in BEINGS for w in what)
    rows = [("its " + (PICTURE[what[0]][2] if what else "look"), keep["identity"])]
    if being and "person" in what or not what and (x["m"].get("keep") or {}).get("clothing"):
        rows.append(("the clothing", keep["clothing"]))
    if being and "pose" in (x["m"].get("keep") or {}):
        rows.append(("the pose", keep["pose"]))
    marker = "weak_reference" if keep["identity"] == "low" else "fully_preserved" if all(v == "high" for _, v in rows) else "partially_preserved"
    back = {"ignore": "the background of the picture is not used", "keep": "the background of the picture is kept as the setting", "high": "the background of the picture stays exactly the same"}
    told = [f"{a} {level.get(v, level['high'])}" for a, v in rows]
    return marker, "; ".join([*told, *([back.get(keep["background"], back["ignore"])] if "scene" not in what and "style" not in what else [])])


def explain(all_: list[dict], people: list[dict]) -> tuple[list[str], list[str], str]:
    """(subject_definitions, retention_analysis, the kind of task) for the files something was said about."""
    told = [x for x in all_ if x["tag"] and spoken_of(x["m"])]
    if not told:
        return [], [], ""
    n = 0
    for x in told:                                          # who or what stands on its own gets a number to be called by
        w = [k for k in x["m"].get("what") or [] if k in PICTURE]
        if x["kind"] == "image" and x["role"] == "ref" and x["m"].get("use") != "storyboard" and not _owner(x, all_, people) and (set(w) - {"style", "pose"} or not w):
            n += 1
            x["subject"] = f"<Subject {n}>"
    whose = _owners(all_, people)
    defs, kept, tasks = [], [], []
    for x in told:
        m, tag, who, desc = x["m"], x["tag"], whose.get(x["file"], ""), _text(x["m"].get("desc"))
        use = str(m.get("use") or "")
        if x["kind"] == "image":
            what = [w for w in m.get("what") or [] if w in PICTURE]
            if x["role"] != "ref":
                name = f"{FRAMES[x['role']]} of the target video" + (f", reached at {x['at']:g} s" if x["role"] == "key" and x["at"] else "")
                defs.append(f"{tag} is {name}{': ' + desc if desc else ''}.")
                kept.append(f"{tag} ({FRAMES[x['role']].split(' ', 1)[1]}): fully_preserved - framing, people, place, light and colours are those of the picture at that moment.")
                tasks.append("keyframe completion")
                continue
            tasks.append("reference generation")
            if use == "storyboard":
                defs.append(f"{tag} is a storyboard: its panels, read in order, define the viewpoint, the placement of the subjects and the order of the shots{'. ' + desc if desc else ''}.")
                kept.append(f"{tag} (shot order and composition): weak_reference - only what is staged where is taken over; its drawing style, borders, numbers and lettering never appear in the video.")
                continue
            if who:
                deeds = [PICTURE[w][1] for w in what] or ["goes with what is shown"]
                defs.append(f"{who.rstrip()} {' and '.join(f'{d} in {tag}' for d in deeds)}{': ' + desc if desc else ''}.")
                kept.append(f"{tag} ({', '.join(PICTURE[w][0].split(' ', 1)[1] for w in what) or 'reference'}): {_kept(x)[0].replace('fully_preserved', 'attribute_transfer')} - {'; '.join(f'{PICTURE[w][2]} are taken over' for w in what) or 'it is taken over'} by {who.rstrip()}; whatever else {tag} shows is not used.")
                continue
            noun = desc or " and ".join(PICTURE[w][0] for w in what) or "what is shown"
            if x.get("subject"):
                defs.append(f"{x['subject']} is {noun} from {tag}.")
                marker, words = _kept(x)
                kept.append(f"{x['subject']}: {marker} - {words}.")
            else:                                           # a style or a pose belongs to the whole video
                defs.append(f"{tag} is the reference for {' and '.join(PICTURE[w][0] for w in what) or 'the look'}{': ' + desc if desc else ''}.")
                kept.append(f"{tag} ({', '.join(PICTURE[w][0].split(' ', 1)[1] for w in what) or 'look'}): {_kept(x)[0].replace('fully_preserved', 'attribute_transfer')} - {'; '.join(PICTURE[w][2] for w in what) or 'the look'} are taken over; the people and objects in {tag} are not.")
        elif x["kind"] == "video":
            tasks.append("reference generation")
            seen = [VIDEO[w] for w in m.get("what") or [] if w in VIDEO]
            role = {"motion": "the reference for the movement", "camera": "the reference for the camera movement", "structure": "the reference for the overall structure"}.get(use) or f"the reference for {' and '.join(seen) or 'what happens'}"
            defs.append(f"{tag} is {role}{' of ' + who.rstrip() if who and use in ('', 'motion') else ''}{': ' + desc if desc else ''}.")
            part = f" ({', '.join(w for w in m.get('what') or [] if w in VIDEO)})" if seen else ""
            kept.append({
                "motion": f"{tag} (movement): attribute_transfer - {who.rstrip() + ' follows' if who else 'the people follow'} its movement and timing; the people, clothes and place seen in it are not used.",
                "camera": f"{tag} (camera): attribute_transfer - only its camera movement, framing changes and speed are followed; the people, action and place seen in it are not used.",
                "structure": f"{tag} (structure): partially_preserved - the video follows its scene structure, cuts and rhythm; who and what is seen comes from the description.",
            }.get(use) or f"{tag}{part}: partially_preserved - {' and '.join(seen) or 'what it shows'} {'are' if len(seen) != 1 else 'is'} taken over; everything else comes from the description.")
        else:
            role = {"voice": f"the voice-timbre reference{' for ' + who.rstrip() if who else ''}", "copy": "the sound that is heard in the target video", "music": "the reference for the style of the music",
                    "rhythm": "the reference for the rhythm", "sound": "the reference for the sound effects"}.get(use) or (f"the voice-timbre reference for {who.rstrip()}" if who else "a sound reference")
            defs.append(f"{tag} is {role}{': ' + desc if desc else ''}.")
            tasks.append("audio reuse" if use == "copy" else "audio reference")
            kept.append(f"{tag}: " + {
                "copy": "fully_copy - its signal is reused as it is.",
                "music": "reference - genre, instruments, tempo and mood are followed; the signal is not copied.",
                "rhythm": f"reference - movement, cuts and beats follow the rhythm of {tag}; the signal is not copied.",
                "sound": "reference - the sound effects have its texture; the signal is not copied.",
            }.get(use, "reference - the timbre and the way of speaking are followed; the words are those of the description, the signal is not copied."))
    return defs, kept, " + ".join(dict.fromkeys(tasks))


def put_in(p: Any, refs: list[str], people: list[dict], sounds: Callable[[str], bool], *, joined: bool = False, tail: bool = False) -> str:
    """The prompt with the names of the material replaced and, where wanted, what was said about it in front. The tags of frames are still marks, see `settle`."""
    if not p.material:
        return p.prompt
    all_ = cards(p, refs, sounds, joined=joined, tail=tail)
    defs, kept, task = explain(all_, people) if told_of(p) else ([], [], "")
    taken = {c["name"] for c in people}
    names = {str(x["m"]["name"]).strip(): x for x in reversed(all_) if str(x["m"].get("name") or "").strip()}
    gone = {"extend": "the clip this goes on from", "control": "the control video", "lock": "the recording"}
    for f, m in p.material.items():                          # named, but nothing the prompt could point at in this render
        if (name := str(m.get("name") or "").strip()) and name not in names:
            names[name] = {"tag": "", "role": "", "kind": "", "m": m}

    def call(x: dict) -> str:
        return (x.get("subject") if defs else "") or x["tag"] or _text(x["m"].get("desc")) or gone.get(x["role"], "it")

    def told(part: str) -> str:
        text, last = "", 0
        for m, x in _hits(part, {**{n: None for n in taken}, **{k: v for k, v in names.items() if k not in taken}}):      # a character of that name goes first
            if x is not None:
                text, last = text + part[last:m.start()] + call(x), m.end()
        text += part[last:]
        if not defs:
            return text
        return "\n".join(["subject_definitions:", *defs, "", f"summary: [{task}] The target video follows the detailed description below and uses the references as defined above.", "",
                          "retention_analysis:", *kept, "", f"detailed_description: {text}"])
    return each(p.prompt, told)


def settle(text: str, tags: dict[str, str], p: Any) -> str:
    """The marks of the frames become tags; a frame that is no picture of its own in this render is described instead."""
    def one(m: re.Match) -> str:
        if t := tags.get(m[1]):
            return t
        if m[1] in ("first", "last"):
            return f"{FRAMES[m[1]]} of the video"
        at = float((p.mid_frames[int(m[1][1:])]).get("at") or 0)
        return f"the picture at {at:g} s" if at else FRAMES["first"] + " of the video"
    return re.sub("\x02(\\w+)\x03", one, text)


def of_mode(p: dict, mode: str) -> dict:
    """Until version 2 a tab over the form said how a shot is generated, and what the others had been given lay unused. Now the material alone
    decides, so what was unused goes, and the same shot still gives the same video. {} when nothing has to change."""
    has = lambda v: bool(v) and (any(str(x).strip() for x in v) if isinstance(v, list) else bool(str(v).strip()))      # noqa: E731
    out: dict = {}
    if mode in GEN:
        if p.get("_mode") not in (None, "", "gen"):
            out["_mode"] = "gen"
        if mode != "extend" and has(p.get("extend_clip")):
            out["extend_clip"] = ""
        if mode in ("standard", "extend"):
            if mode == "standard" and has(p.get("ref_image")):       # the one picture was sent as a reference all along
                out |= {"ref_items": [p["ref_image"]], "ref_image": ""}
            elif has(p.get("ref_items")):
                out["ref_items"] = []
        elif has(p.get("ref_image")):
            out["ref_image"] = ""
        if mode == "extend" and has(p.get("ref_image")):
            out["ref_image"] = ""
        if mode != "fl2va":
            out |= {k: "" for k in ("first_frame", "last_frame") if has(p.get(k))}
        if mode == "extend" and p.get("mid_frames"):
            out["mid_frames"] = []
    return out
