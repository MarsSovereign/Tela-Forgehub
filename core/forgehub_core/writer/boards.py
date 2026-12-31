"""Storyboard pictures: what one still of each shot shows, written from the shots' video prompts."""
from __future__ import annotations

import json

from fastapi import HTTPException

from .split import chat, first_object

SYSTEM = """You are the storyboard artist of a film. You get its shots, written as prompts for a video model, and you write for each of them the prompt of ONE still picture: the very first moment of that shot, as the camera sees it before anything has moved.

For every picture:
- Say the shot size, the camera's height and angle, who is where in the frame and in which pose, looking where; the place, the light, the colours, the style of picture. 40 to 90 words of plain prose.
- Only what can be seen in a single instant. No camera move, no "then", no "begins to", no sound, no spoken words, no music, no text in the picture.
- If the shot starts before its main action, show that moment before: the door still closed, the hand not there yet.
- A word like @Name stands for a character, a place or an object whose pictures are known: keep it exactly as it is, once for each one seen in that first moment, and do not describe its looks. Leave out characters who only come in later. A place with an @name is named in every picture that happens there.
- @Name of a person puts the whole person with the face into the picture. Where the frame shows a part only, such as a hand, feet or a back, do not write @Name: write that part and what it wears in plain words taken from "People", for example "one hand in a grey wool coat sleeve reaches in from the right edge", and say that no face is in the frame.
- The same place looks the same in every picture: repeat its few fixed marks in the same words. All pictures share one style, said in the same words.
"""
FORM = 'Answer with one JSON object and nothing else: {"boards": [{"n": 1, "prompt": "..."}]}, one entry for each shot, with its number.'
AT_ONCE = 16


def write_boards(shots: list[str], look: str = "", people: list[dict] | None = None) -> list[str]:
    """One picture prompt for each shot; empty where the model gave none."""
    who = "\n".join(f"@{c['name']}: {' '.join(str(c.get('desc') or '').split())}" for c in people or [] if not c.get("kind") and c.get("desc"))
    out: dict[int, str] = {}
    for a in range(0, len(shots), AT_ONCE):
        part = [{"n": i + 1, "shot": shots[i]} for i in range(a, min(len(shots), a + AT_ONCE))]
        before = f"The pictures so far, for the same places and style: {json.dumps([out[i] for i in sorted(out)][-3:], ensure_ascii=False)}\n\n" if out else ""
        ask = f"{f'The whole film: {look.strip()}' + chr(10) * 2 if look.strip() else ''}{f'People:{chr(10)}{who}' + chr(10) * 2 if who else ''}{before}{json.dumps(part, ensure_ascii=False)}"
        for _ in range(2):
            said = chat(SYSTEM + FORM, ask, scene="boards", fixed=FORM, max_tokens=8000, temperature=0.5)
            for x in first_object(said).get("boards") or []:
                if isinstance(x, dict) and str(x.get("n")).isdigit() and str(x.get("prompt") or "").strip():
                    out[int(x["n"]) - 1] = " ".join(str(x["prompt"]).split())
            if any(i in out for i in range(a, a + AT_ONCE)):
                break
        else:
            raise HTTPException(502, f"大模型没有返回能用的画面：{said[:300]}")
    return [out.get(i, "") for i in range(len(shots))]
