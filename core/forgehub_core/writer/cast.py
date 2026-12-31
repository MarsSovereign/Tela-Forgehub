"""Characters, places and objects written by the user's language model: from one line for a minor part, or all the people of a script."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from .split import chat, first_object

SHAPE = """{"people": [{"kind": "person" | "place" | "prop", "name": "...", "desc": "...", "head": "...", "style": "...", "voice": "...", "line": "..."}]}"""
SYSTEM = f"""You design what comes back in a film: its characters, its places and its objects. Pictures of each one are drawn from "desc", a character's voice is made from "voice", and both keep it the same in every shot.

Answer with one JSON object and nothing else:
{SHAPE}

- "kind": "person" is anyone who acts or speaks, animals and creatures too. "place" is where shots happen. "prop" is an object.
- "name": short, in the language of the request, without spaces or @. Keep a name that is given.
- "desc": English, one noun phrase of 35 to 60 words that identifies the character at a glance: for people where they are from, as names, language and setting of the story suggest (a Chinese name in a Chinese story: "a Chinese man ..."; otherwise picture models fall back on European faces), age, build, face, eyes, hair (length, style, color), skin or fur, then the clothes piece by piece with color and material, and one feature nobody else has. Only what can be seen. No pose, place, light, camera, mood or story. Characters of one film must be easy to tell apart. Begins like "a Chinese woman in her sixties with ...".
- "desc" of a place: English, one noun phrase of 35 to 60 words: what it is and in which country and time, how it is laid out (what stands left, right, in the middle, at the back), walls, furniture, fixed things, materials, colors, its own lamps. Nobody in it, no weather, no time of day, no camera. Begins like "a small street-corner noodle stall with ...".
- "desc" of a prop: English, one noun phrase of 12 to 35 words: what it is, size, shape, material, color, marks of wear, one feature by which it is known again.
- "voice" and "line" are for a person only; leave them "" for a place or a prop.
- "head" of a person: English, 12 to 30 words: the part of "desc" that a passport photo shows, in the same words: origin, age, face, eyes, hair, what is worn on the head, the collar. No trousers, shoes, bags or things in the hands.
- "head" of a place: English, 30 to 50 words: what a camera at the far end sees when it turns around 180 degrees: which furniture is seen from behind in the foreground, what lies beyond it (the open front, the door, the street, the opposite wall), what hangs above; with colors and materials. Do not name what is then behind the camera. "" for a prop.
- "style": English, up to 20 words: how the pictures look (photograph, 2D animation, clay ...). The given style if there is one; otherwise a natural one for the request.
- "voice": English, 8 to 20 words: gender, age, pitch, timbre, pace, manner. No names of real people.
- "line": one or two sentences the character could say, 6 to 10 seconds long, in the language of the request, in keeping with the character. Only the spoken words.
- When a draft is given, keep what it already says and fill in the rest."""
ONE = {"": "Design this one character.", "place": "Design this one place.", "prop": "Design this one object."}
ALL = ("Design every character that is seen or speaks in this script, the leading ones first, at most 12; leave out crowds and people who are only mentioned. "
       "Then every place where more than one moment happens, at most 6, one entry for the whole place and none for a part of it. "
       "Then only the objects the story turns on and that are seen in more than one moment, at most 4; often there are none.")


def _people(d: dict[str, Any]) -> list[dict[str, Any]]:
    rows = d.get("people") if isinstance(d.get("people"), list) else [d] if d.get("desc") else []
    out: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        p = {k: " ".join(str(r.get(k) or "").split()) for k in ("name", "desc", "style", "voice", "line")}
        p["name"] = p["name"].lstrip("@").replace(" ", "")[:30]
        if p["name"] and p["desc"] and all(p["name"] != x["name"] for x in out):
            head = " ".join(str(r.get("head") or "").split())
            kind = {"place": "place", "prop": "prop"}.get(str(r.get("kind") or "").strip().lower(), "")
            if kind:
                out.append({"kind": kind, **p, "voice": "", "line": "", **({"head": {"text": head, "of": p["desc"]}} if head and kind == "place" else {})})
                continue
            out.append({**p, **({"head": {"text": head, "of": p["desc"]}} if head else {})})      # holds as long as the description stays as it is
    return out[:22]


def write_cast(text: str, *, many: bool = False, style: str = "", draft: dict | None = None, kind: str = "", known: list[dict] | None = None, voice: bool = True) -> list[dict[str, Any]]:
    kept = {k: v for k, v in (draft or {}).items() if k in ("name", "desc", "style", "voice", "line") and str(v or "").strip()}
    if not text.strip() and not kept:
        raise HTTPException(400, "先写一句这个角色是什么样的人")
    parts = [ALL if many else ONE.get(kind, ONE[""]), f"Style of the film: {style.strip()}" if style.strip() else "",
             "No voice is wanted: leave \"voice\" and \"line\" empty." if not voice and not many else "",
             "Already designed, do not design them again and make the new ones look different: " + "; ".join(f"{c['name']}: {c.get('desc', '')}" for c in known) if known else "",
             "Draft:\n" + "\n".join(f"{k}: {v}" for k, v in kept.items()) if kept else "", f"Request:\n{text.strip()}" if text.strip() else ""]
    last = ""
    for _ in range(2):
        last = chat(SYSTEM, "\n\n".join(p for p in parts if p), scene="cast", fixed=f"Answer with one JSON object and nothing else: {SHAPE}. \"desc\", \"style\" and \"voice\" are in English.", max_tokens=6000, temperature=0.8)
        said = first_object(last)
        got = _people(said)
        if many and said.get("people") == []:                    # everybody in it is there already
            return []
        if got:
            got = got if voice or many else [{**x, "voice": "", "line": ""} for x in got]
            return got if many else [{**got[0], "kind": kind}] if kind else [{k: v for k, v in got[0].items() if k != "kind"}]
    raise HTTPException(502, f"大模型没有返回能用的角色：{last[:300]}")
