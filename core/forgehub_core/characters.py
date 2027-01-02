"""Characters of a project, and the places and objects that come back in it, named in a prompt as @name, and the shelf they are shared from between projects."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
from pathlib import Path
from typing import Any, Callable

from .engines.windows import each

MAX_REFS = 8
KINDS = {"": "the character", "place": "the place", "prop": "the object"}      # what a prompt calls it the second time
MADE_FROM = ("bring", "kind", "head", "style", "voice_say", "line", "voice_id", "idea", "grade", "layout")      # see projects.CHARACTER
_ORDINAL = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")


def mentioned(prompt: str, characters: list[dict]) -> list[dict]:
    """In the order they appear. The longest name wins, so @Ann does not match inside @Anna."""
    hits = [(m.start(), c) for m, c in _hits(prompt, characters)]
    return list({c["id"]: c for _, c in sorted(hits, key=lambda x: x[0])}.values())


def _hits(prompt: str, characters: list[dict]):
    by_name = {c["name"]: c for c in characters if c.get("name")}
    if not by_name or "@" not in prompt:
        return
    names = "|".join(re.escape(n) for n in sorted(by_name, key=len, reverse=True))
    for m in re.finditer(f"@({names})", prompt):
        # a name in Latin letters ends at the word's end; Chinese text runs on without spaces
        if m.end() < len(prompt) and re.match(r"[A-Za-z0-9_]", prompt[m.end()]) and re.search(r"[A-Za-z0-9_]$", m[1]):
            continue
        yield m, by_name[m[1]]


def rename(prompt: str, characters: list[dict], c: dict, old: str) -> str:
    """The prompt with `c` called by its new name. `characters` already has the new one."""
    out, last = "", 0
    for m, x in _hits(prompt, [{**y, "name": old} if y["id"] == c["id"] else y for y in characters]):
        if x["id"] == c["id"]:
            out += prompt[last:m.start()] + "@" + c["name"]
            last = m.end()
    return out + prompt[last:]


FULL = {"": ("four",), "place": ("wide", "reverse"), "prop": ("angles",)}         # the picture that shows the most, for each kind


def main_of(c: dict) -> list[str]:
    """The pictures that go along when it is named: the chosen ones; without a choice the one that shows the most, else the first."""
    refs, looks = c.get("refs") or [], c.get("looks") or {}
    return [f for f in refs if f in (c.get("main") or [])] or [looks[v] for v in FULL.get(c.get("kind") or "", ()) if looks.get(v) in refs] or refs[:1]


def brought(c: dict) -> dict:
    """The character with what it brings into a render: pictures, RefMods or both (`bring`). Without a RefMod it is the pictures."""
    how, mods = c.get("bring") or "refs", [{k: v for k, v in m.items() if k != "of"} for m in c.get("refmods") or []]
    return {**c, "refs": [] if how == "refmod" and mods else main_of(c), "refmods": [] if how == "refs" else mods}


def one_view(c: dict) -> list[str]:
    """The pictures without the portrait where there is a full-length one: Ideogram takes the two for two people and puts a second head into the picture."""
    looks, refs = c.get("looks") or {}, list(c.get("refs") or [])
    return [f for f in refs if f != looks.get("face")] if looks.get("face") and looks.get("body") in refs else refs


def marks(prompt: str, characters: list[dict], *, pictures: bool = True, voices: bool = True) -> dict[str, list[str]]:
    """What a version was made from, for each one its prompt names: [words, pictures, voice]; "" = played no part."""
    sha = lambda *x: hashlib.sha1(json.dumps(x, ensure_ascii=True).encode()).hexdigest()[:10]      # noqa: E731
    return {c["id"]: [sha(c.get("desc") or ""), sha(c.get("refs") or [], c.get("refmods") or []) if pictures else "", sha(c.get("voice") or "") if voices and not c.get("kind") else ""]
            for c in map(brought, mentioned(prompt, characters))}


def drawn(prompt: str, characters: list[dict]) -> dict:
    """What a still was drawn from: the shot's text, whatever those in it are called, and how they looked."""
    text, last = "", 0
    for m, c in _hits(prompt, characters):
        text, last = f"{text}{prompt[last:m.start()]}@{c['id']}", m.end()
    return {"text": hashlib.sha1(" ".join((text + prompt[last:]).split()).encode()).hexdigest()[:10], "who": marks(prompt, characters, voices=False)}


def outdated(had: dict[str, list[str]], prompt: str, characters: list[dict]) -> bool:
    """Has one of them changed since, or been made in the meantime?"""
    now = marks(prompt, characters)
    return any(i not in had or any(x and x != y for x, y in zip(had[i], m)) for i, m in now.items())


def put_in(prompt: str, items: list[str], characters: list[dict], *, kind: Callable[[str], str], absolute: Callable[[str], str],
           style: str = "h3", room: int = 9, sounds: int = 0, sheets: bool = True) -> tuple[str, list[str], list[Any]]:
    """(prompt, references, RefMods) with every @name replaced by who it is and the pictures and voice added at the end,
    so the numbers of the shot's own references stay. style: h3 | ideogram | text (the way of rendering takes no references). sounds: how many of the videos bring a sound, which is numbered before the recordings.
    sheets: what is drawn is a sheet itself, so nothing is said against that."""
    used = mentioned(prompt, characters)
    if not used:
        return prompt, items, []
    out, mods, called, voices = list(items), [], {}, []
    count = lambda k: sum(kind(x) == k for x in out)      # noqa: E731
    places = [c for c in used if c.get("kind") == "place"]
    while style != "text" and count("image") + sum(len(c.get("refs") or []) for c in used) > room and (many := next((c for c in reversed(places) if len(c.get("refs") or []) > 1), None)):
        less = {**many, "refs": many["refs"][:-1]}           # people come before the far side of a room
        used, places = ([less if c is many else c for c in x] for x in (used, places))
    for c in used:
        pics = []
        if style != "text":
            for f in c.get("refs") or []:
                if count("image") >= room:
                    break
                out.append(absolute(f))
                n = count("image")
                pics.append(f"the {_ORDINAL[n - 1]} image" if style == "ideogram" else f"<Picture {n}>")
            mods += c.get("refmods") or []
        who = (c.get("desc") or "").strip().rstrip(".。") or KINDS.get(c.get("kind") or "", "it")
        src = " and ".join(pics)
        if pics and c.get("kind") == "place":                    # told again what stands where, a model draws the picture again instead of moving the camera
            who = KINDS["place"]
            if style == "ideogram":
                voices.append(f"This is a new picture of that place from the camera position and framing described here, not the view of {src}. Only its layout, furniture and materials come from there; time of day, weather, light and colours are the ones described here.")
            elif c.get("seen"):
                voices.append(f"The shot is seen from the camera position of {pics[0]}: the same place with the same things in it.")
        if style == "ideogram" and not sheets and any((c.get("looks") or {}).get(v) in main_of(c) for v in ("four", "sheet", "angles")) and pics:      # else it copies the sheet beside the picture that was asked for
            voices.append(f"{src[:1].upper()}{src[1:]} {'is' if len(pics) == 1 else 'are'} only a reference sheet that shows one and the same {'object' if c.get('kind') else 'person'} several times. Make one single continuous picture, not a collage: "
                          f"{'the object' if c.get('kind') else 'this person'} is in it exactly once, and no panel, portrait or white background of the sheet appears.")
        called[c["id"]] = (f"{who} from {src}" if src else who, f"{KINDS.get(c.get('kind') or '', 'it')} from {pics[0]}" if pics else who)
        if style == "h3" and c.get("voice") and not c.get("kind"):
            out.append(absolute(c["voice"]))
            voices.append(f"<Audio {sounds + count('audio')}> is the voice-timbre reference for {called[c['id']][1]}.")

    def told(part: str) -> str:
        text, last, seen = "", 0, set()
        for m, c in _hits(part, characters):
            text += part[last:m.start()] + called[c["id"]][c["id"] in seen]
            seen.add(c["id"])
            last = m.end()
        return "\n".join([text + part[last:], *voices])
    return each(prompt, told), out, mods                         # of a long shot, each window reads only its own text


class Shelf:
    """Characters kept outside the projects: one folder each, with its files."""

    def __init__(self, root: Path):
        self.root = root

    def list(self) -> list[dict]:
        out = []
        for f in self.root.glob("*/character.json"):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")) | {"folder": str(f.parent)})
            except (OSError, ValueError):
                continue
        return sorted(out, key=lambda c: c.get("name", ""))

    def save(self, c: dict, absolute: Callable[[str], str], built: tuple[dict, Path] | None = None) -> dict:
        """A character that came from the shelf, or was put there before, updates its own entry. built: a place's 3D set and its folder in the project; the large file is
        left out, it is built again where it is needed. A model of the user's own goes along whole."""
        sid = c.get("shelf") or secrets.token_hex(5)
        folder, new = self.root / sid, self.root / f"{sid}.new"
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(parents=True)

        def copy(f: str) -> str:
            if not f or not Path(absolute(f)).is_file():
                return ""
            to = new / Path(f).name
            if to.exists():                                  # two files of one name from different folders
                to = new / f"{secrets.token_hex(2)}_{to.name}"
            shutil.copy2(absolute(f), to)
            return to.name
        names = {f: copy(f) for f in c.get("refs") or []}
        kept = {"id": sid, "name": c["name"], "desc": c.get("desc", ""), "refs": [x for x in names.values() if x], "main": [names[f] for f in main_of(c) if names.get(f)],
                "voice": copy(c.get("voice", "")), "refmods": [{**m, **({"of": [names.get(f) or f for f in m["of"]]} if m.get("of") else {})} for m in c.get("refmods") or []],
                **{k: c[k] for k in MADE_FROM if c.get(k)}}
        if built:
            s, home = built
            kept["set"] = {k: v for k, v in s.items() if k not in ("id", "created", "blend")}
            if (home / s["built"]).is_dir():
                shutil.copytree(home / s["built"], new / "set" / s["built"], ignore=shutil.ignore_patterns("*.blend", "*.blend1", "from"))
            if s.get("source") and (home / "source.blend").is_file():
                shutil.copy2(home / "source.blend", new / "set" / "source.blend")
        (new / "character.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
        if folder.exists():
            shutil.rmtree(folder)
        new.rename(folder)
        return kept

    def get(self, sid: str) -> dict:
        c = next((x for x in self.list() if x["id"] == sid), None)
        if c is None:
            raise KeyError(sid)
        return c

    def delete(self, sid: str) -> None:
        shutil.rmtree(self.get(sid)["folder"])
