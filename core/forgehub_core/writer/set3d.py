"""Writes the list a set is built from, out of a few words and, when there is one, a picture; and works wishes into one that stands."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from ..set3d.spec import says
from . import llm as L
from .split import first_object

FORM = """Answer with one JSON object and nothing else."""
HOW = """You furnish places for a film. You write a list; a program builds it in 3D and films it. You never write code.

COORDINATES. Metres. x to the right, y up, z towards the viewer. The middle of the room's floor is 0,0,0. Walls: "back" is at z = -d/2, "front" at z = +d/2, "left" at x = -w/2, "right" at x = +w/2.
"turn" in degrees: a thing with turn 0 looks to +z (to the front wall), 90 looks to +x (right), 180 to the back wall, -90 to the left. x and z are the middle of the thing. Its size in the list of models is width x height x depth as seen from its front.
So a cupboard with depth 0.5 against the back wall has z = -d/2 + 0.25 and turn 0; against the left wall x = -w/2 + 0.25 and turn 90; against the right wall turn -90; against the front wall turn 180.

THE LIST
{"name": "short name, in the language of the request",
 "room": {"w": 4.2, "d": 3.4, "h": 2.7, "wall": MATERIAL, "floor": MATERIAL, "ceiling": MATERIAL, "trim": MATERIAL,
   "openings": [{"kind": "window", "wall": "left", "at": 0.1, "w": 1.7, "h": 1.4, "y": 0.9, "curtains": MATERIAL}, {"kind": "door", "wall": "front", "at": 1.5, "w": 0.85, "h": 2.05}]},
 "things": [THING, ...],
 "light": {"time": "morning | day | evening | night", "outside": "id", "lamps": [{"in": "id of a lamp thing", "power": 12, "color": "#ffc98a"}]},
 "views": [{"name": "desk", "pos": [0.9, 1.4, 1.2], "aim": [-1.5, 0.9, -0.1], "lens": 28}]}
Out of doors: "room": null and "ground": MATERIAL; use houses, walls, fences, trees from the plain things and the models.
"at" of an opening is its middle along the wall: x for back and front, z for left and right.
MATERIAL is {"tex": "id from the materials", "tint": "#rrggbb"} or {"color": "#rrggbb", "rough": 0.6}. The tint is multiplied: use it only to darken or colour a light material. Walls that are lived in are a plain light colour, also in an old house: most plaster materials are stained and make a room dark and dirty. Use them, or brick, only where that is wanted. Trim is a plain colour too.
THING is one of
 {"id": "desk", "model": "id from the models", "x": .., "z": .., "turn": .., "scale": 1}
 {"id": "bookcase", "shape": "shelf", "size": [width, height, depth], "mat": MATERIAL, "fill": "books", "x": .., "z": .., "turn": ..}   plain things built to size; "shape" is one of: SHAPES
 standing on another: "on": "desk" with its own x and z over that thing; its height is found. In a shelf or on a lower board: also "under": 1.2, the highest board below that height.
 on a wall: "hang": {"wall": "right", "at": 0.3, "y": 1.5} with y the height of its middle; x, z and turn are then not needed. Under the ceiling: "hang": {"wall": "ceiling", "at": x, "z": z}.
   Out of doors it hangs on a house or a wall that stands there: "back" is a wall that looks to the viewer (+z), "front" one that looks away, "left" one that looks to +x, "right" one that looks to -x; "at" is x for the first two and z for the others. Look where nothing stands before it.
 "label": what it is called in plain English, when the id does not say it.

WHAT MAKES IT GOOD
- Use the real size of every model. Scale one only when it is plainly too large or small (an old laptop 0.65 m wide needs 0.55).
- Keep 0.7 m free to walk, in front of doors, and between seat and table about 0.1 m. Nothing in front of a door. Things do not stand in each other; a chair may reach under its table.
- Every wall has something of its own, so that one always knows where one is: a window, a door, a bookcase, pictures, a cupboard.
- Traces of life: books in piles, a plant, a lamp, a clock, a basket, things on tables. 12 to 30 things for a room, no more than it takes.
- Small things (cups, bowls, pots, lamps, clocks) are always models; the plain shapes are for large pieces and what no model fits.
- What its description calls wall-mounted or hanging needs "hang".
- Large, closed rows of shelves are plain things with "fill": "books"; they look best over a whole wall.
- A lamp thing gives light only when "lamps" names it: 8 to 20 W for a lamp on a table, 20 to 40 under the ceiling.
- Two or three "views": the places the story will use, at eye level, standing inside the room where nothing is in the way.
- Only ids that are in the lists below."""
CHANGE = """You changed places for a film before, and do so again. You get the list a place is built from, pictures of it where there are any, and what is wanted. Answer with the CHANGE only:
{"set": [things that are new or differ, by "id"; for one that is there give only what changes], "remove": ["ids that go"], "room": {only what changes; "openings" always whole}, "ground": material, "light": {only what changes; "lamps" always whole}, "views": [all of them, only when they change]}
To put something that hangs or stands on another thing on the floor, say "on": null and give x and z; to hang it up or stand it on something, give "hang" or "on" anew.
Change nothing that was not asked for. Same rules as for a new one:

"""
CHECK = """The set is built. Look at the pictures (the plan from above first: x to the right, the back wall at the top) and at what the program noticed. Correct only what is wrong: things in each other or in the air, turned the wrong way, out of scale, a blocked door, large empty or dark stretches, something asked for that is missing. Answer with a CHANGE as described, or with {} when it is good.
In any case add "names": {"corner 1": "what one sees there"} for every picture called corner: two to six words, or two to eight Chinese characters, in the language the place was wanted in."""


def hexed(x: Any) -> Any:
    """Colours as people and models write them."""
    def one(v: float) -> int:
        return round(255 * (v * 12.92 if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055))
    if isinstance(x, dict):
        return {k: "#%02x%02x%02x" % tuple(one(c) for c in v) if k in ("color", "tint") and isinstance(v, list) else hexed(v) for k, v in x.items()}
    return [hexed(v) for v in x] if isinstance(x, list) else x


def ask(system: str, user: str, pictures: list[Path], tokens: int = 14000) -> dict:
    how = L.use("set3d")
    cfg = how.cfg
    if not L._llm_configured(cfg):
        raise HTTPException(400, "尚未配置大模型接口，请到『设置 · LLM』填写。")
    content: Any = [{"type": "text", "text": user}, *({"type": "image_url", "image_url": {"url": L._image_to_data_uri(p, 1024)}} for p in pictures)] if pictures else user
    try:
        r = L._post_chat_completion(L._llm_chat_url(cfg["llm_api_base"]), headers=L._llm_headers(cfg.get("llm_api_key", "")), timeout=600, payload={
            "model": (cfg.get("llm_model") or "").strip(), "temperature": .4, "max_tokens": tokens, "messages": [{"role": "system", "content": how.system(system, system)}, {"role": "user", "content": content}]})
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - network errors reach the user as they are
        raise HTTPException(502, f"调用大模型接口失败：{e}") from e
    if not r.ok:
        raise HTTPException(502, f"大模型接口返回错误：{r.status_code} {r.text[:300]}")
    return first_object(re.sub(r"<think>.*?</think>", "", L._extract_llm_content(r.json()) or "", flags=re.S | re.I))


def rules(shapes: dict, told: str) -> str:
    plain = ", ".join(f"{k} ({v['name']}, {' x '.join(f'{x:g}' for x in v['size'])})" for k, v in shapes.items() if k not in ("wall", "doorwall", "windowwall"))
    return HOW.replace("SHAPES", plain) + "\n\n" + told + "\n\n" + FORM


def write(say: str, picture: Path | None, shapes: dict, told: str) -> dict:
    user = f"The place: {say.strip()}" if say.strip() else "Build the place in the picture."
    if picture:
        user += "\nThe picture shows it. Keep its shape, where things stand, its colours and materials; for what is not in the lists take the nearest thing. What the picture does not show you add to match."
    for _ in range(2):
        if d := ask(rules(shapes, told), user, [picture] if picture else []):
            return d
    raise HTTPException(502, "set_no_list")


def standing(wish: str, at: Any) -> str:
    """A wish said while walking about in the set: what "here" and "there" mean. at: {pos, aim, hit: the point in the middle of the view, thing: what is there}."""
    def spot(v: Any) -> str:
        return ", ".join(f"{k} {float(x):.2f}" for k, x in zip("xyz", v)) if isinstance(v, list) and len(v) == 3 else ""
    if not isinstance(at, dict) or not (here := spot(at.get("pos"))):
        return wish
    thing = re.sub(r"[^\w \-]+", "", str(at.get("thing") or ""))[:60]
    m, on = spot(at.get("hit")), f", on {thing}" if thing else ""
    seen = f" The middle of the view is at {m}{on}: that is what 'here', 'there' and 'this' mean." if m else ""
    return f"{wish.strip()}\n(Said while standing in the set at {here}, looking towards {spot(at.get('aim')) or 'the middle'}.{seen} New things go where they can be seen from there, in their real size, unless another place is named.)"


def rewrite(spec: dict, wish: str, shapes: dict, told: str, pictures: list[Path]) -> dict:
    text = f"The list now:\n{json.dumps(hexed(spec), ensure_ascii=False)}\n\nWanted: {wish.strip()}"
    for seen in [pictures, []] if pictures else [[], []]:
        try:
            if says(d := ask(CHANGE + rules(shapes, told), text, seen)):
                return d
        except HTTPException:                                  # a model that cannot see: the list alone is enough
            if not seen:
                raise
    raise HTTPException(502, "set_no_list")


def check(spec: dict, wish: str, notes: list[dict], shapes: dict, told: str, pictures: list[Path]) -> dict:
    seen = ", ".join(p.stem.replace("_", " ") for p in pictures) or "none"
    return ask(CHANGE + rules(shapes, told), f"{CHECK}\n\nThe place was wanted as: {wish}\nThe pictures: {seen}\n\nThe list:\n{json.dumps(hexed(spec), ensure_ascii=False)}\n\nNoticed: {json.dumps(notes, ensure_ascii=False) if notes else 'nothing'}", pictures)
