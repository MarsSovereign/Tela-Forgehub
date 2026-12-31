"""What a film's shots ask for: prompts, references, sound. No files and no jobs here."""
from __future__ import annotations

import hashlib
import json

from ..characters import main_of
from . import lipsync
from .timing import FPS, render_seconds

KINDS = ("lipsync", "mood", "story")
FILM0 = {"kind": "lipsync", "name": "", "song": "", "narration": "", "narration_text": "", "voice": "", "spoken": [], "idea": "", "lyrics": "", "looks": "", "cast": [], "refs": [], "layout": "auto",
         "idle": "act", "drive": "vocals", "lang": "", "min": 3.0, "max": 10.0, "seconds": 0.0, "beats": True, "pictures": True, "music_volume": 0.35, "score": None, "settings": {},
         "timing": None, "direction": None, "scene": "", "route": "", "cards": {}, "auto": False, "written_for": ""}


def asked(f: dict) -> str:
    """What the shots are written from, as one mark: while it stays the same, so can they."""
    return hashlib.sha1(json.dumps([f.get(k) for k in ("kind", "song", "narration", "narration_text", "voice", "idea", "lyrics", "looks", "cast", "refs", "layout", "idle", "lang", "min", "max", "seconds", "beats")],
                                   ensure_ascii=False).encode()).hexdigest()[:16]


def track(f: dict) -> str:
    """The recording the cuts follow: the song, or a story's narration."""
    return f["narration"] if f["kind"] == "story" else f["song"]


def singer(f: dict, people: list[dict]) -> tuple[str, list[str]]:
    """(looks, pictures) of the one who sings."""
    c = next((x for x in people if x["id"] in f["cast"] and not x.get("kind")), None) or {}
    return f["looks"].strip() or (c.get("desc") or "").strip(), (main_of(c) or list(f["refs"]))[:2]


def compose(f: dict, card: dict, n: int, people: list[dict]) -> tuple[str, list[str]]:
    """(prompt, references) of shot n (from 0) with its place's picture, if there is one."""
    d = f["direction"]
    place = next((p for p in d["places"] if p["id"] == card["place"]), None) or {}
    pic = [place["picture"]] if place.get("picture") else []
    if f["kind"] == "lipsync":
        looks, faces = singer(f, people)
        faces = [] if card["kind"] == "empty" else faces
        return lipsync.prompt(card, n, d, looks, faces=len(faces), picture=bool(pic), spoken=(f["timing"] or {}).get("language", "")), [*faces, *pic]
    refs = [*f["refs"], *pic]
    return "\n".join([*([d["style"]] if d.get("style") else []), card["prompt"], *([f"The place is the one in <Picture {len(refs)}>."] if pic else [])]), refs


def shot_params(f: dict, card: dict, n: int, people: list[dict]) -> dict:
    text, refs = compose(f, card, n, people)
    seconds = render_seconds(card["frames"], card["joined"])
    p = {"prompt": text, "ref_items": refs, "seconds": seconds, "_shared": True, "_fit": {"seconds": seconds, "frames": card["frames"]}, "audio_mode": "generate"}
    if f["kind"] == "lipsync":
        sound = (f["timing"] or {}).get("vocals") if f["drive"] == "vocals" else ""
        p |= {"audio_mode": "custom_file", "audio_file": sound or f["song"], "audio_start": card["start"]} if card["kind"] != "empty" else {"audio_mode": "none"}
    elif f["kind"] == "mood":
        p["audio_mode"] = "none"
    return p


def sounds(f: dict, length: dict[str, float], names: dict[str, str] | None = None) -> list[dict]:
    """The sound tracks under the film."""
    told, out = f["kind"] == "story", []
    for file, name, volume in ((f["song"], "music", float(f["music_volume"]) if told else 1.0), (f["narration"] if told else "", "dialogue", 1.0)):
        if file:
            n = round(length.get(file) or 0, 3)
            total = sum(c["frames"] for c in f["cards_new"]) / FPS
            if name == "dialogue" and f.get("laid"):         # line by line, where its shot asks for it
                out += [{"file": file, "name": x["text"][:20], "track": name, "start": x["at"], "in": x["in"], "out": min(n, x["out"]), "len": n, "volume": volume, "fade_in": 0, "fade_out": 0} for x in f["laid"]]
                continue
            out.append({"file": file, "name": (names or {}).get(file) or file.rsplit("/", 1)[-1].rsplit(".", 1)[0], "track": name, "start": 0, "in": 0, "out": min(n, round(total, 3)) if told and name == "music" else n,
                        "len": n, "volume": volume, "fade_in": 0, "fade_out": 2 if told and name == "music" and n > total else 0})
    return out


def shot_volume(f: dict) -> float:
    """How loud the shots' own sound is: a song or narration covers it."""
    return 0.0 if f["kind"] != "story" else 0.4 if f["narration"] else 1.0
