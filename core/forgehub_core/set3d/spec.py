"""The list a set is built from. A language model writes it, or a person changes it: here it is made sure that only names, numbers and colours
get through, that they are within reason, and that everything named exists.

{"name", "room": {w, d, h, wall, floor, ceiling, trim, skirting, openings: [{kind: window | door | opening, wall, at, w, h, y, curtains, mat}]} or null,
 "ground": material (out of doors),
 "file": true, "scale", "turn": a model of the user's own in the place of a room; it lies next to the builds as source.blend,
 "things": [{id, model | shape + size + mat + mat2, x, z, y, turn, scale, on, under, hang: {wall, at, y, z}, fill, label}],
 "light": {time, outside, outside_turn, lamps: [{in | at, power, color}]},
 "views": [{name, pos, aim, lens}]}
A material is {tex, scale, tint} or {color}, with rough, metal, glow."""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Callable

WALLS = ("back", "front", "left", "right")
TIMES = ("morning", "day", "evening", "night")
MOST = 120
ID = re.compile(r"[^a-z0-9_]+")


class SpecError(ValueError):
    """Nothing can be built from it."""


def num(x: Any, lo: float, hi: float, default: float) -> float:
    default = min(hi, max(lo, default))
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return round(min(hi, max(lo, v)), 4) if math.isfinite(v) else default


def color(x: Any) -> list[float] | None:
    """"#aabbcc" or [r, g, b] in 0..1 -> linear numbers, as Blender takes them."""
    if isinstance(x, str) and (m := re.fullmatch(r"#?([0-9a-fA-F]{6})", x.strip())):
        c = [int(m[1][i:i + 2], 16) / 255 for i in (0, 2, 4)]
        return [round(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4, 4) for v in c]
    if isinstance(x, (list, tuple)) and len(x) == 3:
        return [num(v, 0, 1, .5) for v in x]
    return None


def rows(x: Any) -> list:
    """A list as it should be; a model sometimes gives the things under their names instead."""
    if isinstance(x, dict):
        return [{"id": k, **v} for k, v in x.items() if isinstance(v, dict)]
    return x if isinstance(x, list) else []


class Cleaner:
    def __init__(self, known: Callable[[str, str], bool], metres: Callable[[str], float], things: dict):
        self.known, self.metres, self.shapes = known, metres, things
        self.notes: list[dict] = []

    def mat(self, x: Any) -> dict | None:
        if isinstance(x, str):
            x = {"color": x} if color(x) else {"tex": x}
        if not isinstance(x, dict):
            return None
        out: dict[str, Any] = {}
        tex = str(x.get("tex") or "").strip()
        if tex and re.fullmatch(r"[a-zA-Z0-9_]+", tex) and self.known("tex", tex):
            out |= {"tex": tex, "scale": num(x.get("scale"), .05, 12, self.metres(tex))}
            if t := color(x.get("tint")):
                out["tint"] = t
        else:
            if tex:
                self.notes.append({"what": "gone", "a": tex})
            if c := color(x.get("color") or x.get("tint")):
                out["color"] = c
        for k, hi in (("rough", 1), ("metal", 1), ("glow", 30)):
            if x.get(k) is not None and out:
                out[k] = num(x[k], 0, hi, .5)
        return out or None

    def opening(self, o: dict, r: dict) -> dict | None:
        wall, kind = o.get("wall"), o.get("kind")
        if wall not in WALLS or kind not in ("window", "door", "opening"):
            return None
        long = r["w"] if wall in ("back", "front") else r["d"]
        w = num(o.get("w"), .3, long - .3, .85 if kind == "door" else 1.4)
        y = 0.0 if kind == "door" else num(o.get("y"), 0, r["h"] - .5, .9 if kind == "window" else 0)
        h = num(o.get("h"), .3, r["h"] - y - .12, 2.05 if kind != "window" else 1.3)
        side = long / 2 - w / 2 - .1
        out = {"kind": kind, "wall": wall, "at": num(o.get("at"), -side, side, 0), "w": w, "h": h, "y": y}
        for k in ("curtains", "mat"):
            if m := self.mat(o.get(k)):
                out[k] = m
        return out

    def room(self, r: Any) -> dict | None:
        if not isinstance(r, dict):
            return None
        out: dict[str, Any] = {"w": num(r.get("w"), 1.2, 40, 4), "d": num(r.get("d"), 1.2, 40, 3.5), "h": num(r.get("h"), 2, 12, 2.7), "skirting": r.get("skirting") is not False}
        for k in ("wall", "floor", "ceiling", "trim"):
            if m := self.mat(r.get(k)):
                out[k] = m
        holes = [q for o in rows(r.get("openings"))[:20] if isinstance(o, dict) and (q := self.opening(o, out))]
        keep: list[dict] = []
        for o in holes:                                    # two holes in one place would leave a wall with no edge
            if all(o["wall"] != k["wall"] or abs(o["at"] - k["at"]) >= (o["w"] + k["w"]) / 2 + .1 for k in keep):
                keep.append(o)
        return out | {"openings": keep}

    def thing(self, t: dict, ids: set[str]) -> dict | None:
        out: dict[str, Any] = {}
        model, shape = str(t.get("model") or "").strip(), str(t.get("shape") or "").strip()
        if model and re.fullmatch(r"[A-Za-z0-9_]+", model) and self.known("model", model):
            out["model"] = model
        elif shape in self.shapes:
            out["shape"] = shape
        else:
            self.notes.append({"what": "gone", "a": str(t.get("id") or model or shape)[:60]})
            return None
        base = ID.sub("_", str(t.get("id") or model or shape).lower()).strip("_")[:40] or "thing"
        i, n = base, 2
        while i in ids:
            i, n = f"{base}_{n}", n + 1
        ids.add(i)
        out = {"id": i, **out, "x": num(t.get("x"), -50, 50, 0), "z": num(t.get("z"), -50, 50, 0), "turn": num(t.get("turn"), -360, 360, 0)}
        if t.get("y"):
            out["y"] = num(t["y"], 0, 12, 0)
        if t.get("scale") not in (None, 1):
            out["scale"] = num(t["scale"], .1, 6, 1)
        if "shape" in out:
            s, d = t.get("size") if isinstance(t.get("size"), (list, tuple)) and len(t["size"]) == 3 else [None] * 3, self.shapes[shape]["size"]
            out["size"] = [num(v, .02, 30, q) for v, q in zip(s, d)]
            for k in ("mat", "mat2"):
                if m := self.mat(t.get(k)):
                    out[k] = m
            if t.get("fill") == "books":
                out["fill"] = "books"
        if isinstance(h := t.get("hang"), dict) and h.get("wall") in (*WALLS, "ceiling"):
            out["hang"] = {"wall": h["wall"], "at": num(h.get("at"), -50, 50, 0), "y": num(h.get("y"), .1, 12, 1.5), "z": num(h.get("z"), -50, 50, 0)}
        elif t.get("on"):
            out["on"] = ID.sub("_", str(t["on"]).lower()).strip("_")[:40]
            if t.get("under"):
                out["under"] = num(t["under"], .05, 12, 12)
        if label := " ".join(str(t.get("label") or "").split())[:60]:
            out["label"] = label
        return out

    def light(self, x: Any, ids: set[str]) -> dict:
        x = x if isinstance(x, dict) else {}
        out: dict[str, Any] = {"time": x.get("time") if x.get("time") in TIMES else "day"}
        if (o := str(x.get("outside") or "")) and re.fullmatch(r"[a-z0-9_]+", o) and self.known("sky", o):
            out |= {"outside": o, "outside_turn": num(x.get("outside_turn"), -360, 360, 0)}
        lamps = []
        for l in rows(x.get("lamps"))[:16]:
            if not isinstance(l, dict):
                continue
            q: dict[str, Any] = {"power": num(l.get("power"), 1, 400, 15)}
            if c := color(l.get("color")):
                q["color"] = c
            i = ID.sub("_", str(l.get("in") or "").lower()).strip("_")
            if i in ids:
                lamps.append(q | {"in": i})
            elif isinstance(l.get("at"), (list, tuple)) and len(l["at"]) == 3:
                lamps.append(q | {"at": [num(v, -50, 50, 0) for v in l["at"]]})
        return out | {"lamps": lamps}

    def view(self, v: Any, r: dict | None) -> dict | None:
        if not isinstance(v, dict) or not all(isinstance(v.get(k), (list, tuple)) and len(v[k]) == 3 for k in ("pos", "aim")):
            return None
        lim = ((r["w"] / 2 - .15, r["d"] / 2 - .15) if r else (40, 40))
        name = re.sub(r"[^\w \-]+", "", str(v.get("name") or "view")).strip()[:30] or "view"
        pos = [num(v["pos"][0], -lim[0], lim[0], 0), num(v["pos"][1], .1, (r["h"] - .1) if r else 15, 1.5), num(v["pos"][2], -lim[1], lim[1], 0)]
        aim = [num(a, -50, 50, 0) for a in v["aim"]]
        return {"name": name, "pos": pos, "aim": aim, "lens": num(v.get("lens"), 12, 100, 24)} if math.dist(pos, aim) > .2 else None

    def all(self, s: Any) -> dict:
        if not isinstance(s, dict):
            raise SpecError("set_empty")
        ids: set[str] = set()
        own = s.get("file") is True
        r = None if own else self.room(s.get("room"))
        things = [q for t in rows(s.get("things"))[:MOST] if isinstance(t, dict) and (q := self.thing(t, ids))]
        for t in things:                                    # on something that is there, and not on what stands on it
            if t.get("on") and (t["on"] not in ids or t["on"] == t["id"] or next(q for q in things if q["id"] == t["on"]).get("on")):
                t.pop("on")
                t.pop("under", None)
        if not things and not r and not own:
            raise SpecError("set_empty")
        names: set[str] = set()
        views = []
        for v in rows(s.get("views"))[:6]:
            if isinstance(v, dict) and not v.get("name") and v.get("id"):
                v = {**v, "name": v["id"]}
            if not (q := self.view(v, r)):
                continue
            key = q["name"].lower().replace(" ", "_")         # they become file names
            if key not in names and key != "plan" and not key.startswith("corner"):
                names.add(key)
                views.append(q)
        return {"name": " ".join(str(s.get("name") or "").split())[:60], "room": r, **({"file": True, "scale": num(s.get("scale"), .0001, 1000, 1), "turn": num(s.get("turn"), -360, 360, 0)} if own else {}), **({"ground": g} if not r and (g := self.mat(s.get("ground"))) else {}),
                "things": things, "light": self.light(s.get("light"), ids), "views": views}


def needs(s: dict) -> list[tuple[str, str]]:
    """[(model | tex | sky, name)]: what has to be fetched for it."""
    out: list[tuple[str, str]] = []

    def look(x: Any) -> None:
        if isinstance(x, dict):
            if x.get("tex"):
                out.append(("tex", x["tex"]))
            for v in x.values():
                look(v)
        elif isinstance(x, list):
            for v in x:
                look(v)
    look(s)
    out += [("model", t["model"]) for t in s["things"] if t.get("model")]
    if any(t.get("fill") == "books" for t in s["things"]):
        from .library import BOOKS
        out.append(("model", BOOKS))
    if s["light"].get("outside"):
        out.append(("sky", s["light"]["outside"]))
    return list(dict.fromkeys(out))


def says(c: Any) -> bool:
    """Is there a change in it at all? An answer that was cut off has none."""
    return isinstance(c, dict) and any(c.get(k) for k in ("set", "remove", "room", "ground", "light", "views", "name"))


def change(s: dict, c: Any) -> dict:
    """What a change says, worked into the list: {"set": [things, whole or only what differs], "remove": [ids], "room": {...}, "light": {...}, "views": [...], "name"}.
    The result still has to be cleaned."""
    if not isinstance(c, dict):
        raise SpecError("set_empty")
    out = json.loads(json.dumps(s))
    gone = {ID.sub("_", str(i).lower()).strip("_") for i in (c.get("remove") if isinstance(c.get("remove"), list) else [])}
    now = {t["id"]: t for t in out["things"] if t["id"] not in gone}
    for t in rows(c.get("set")):
        if not isinstance(t, dict):
            continue
        i = ID.sub("_", str(t.get("id") or "").lower()).strip("_")
        if i in now:
            old = now[i]
            if t.get("model"):
                old = {k: v for k, v in old.items() if k not in ("shape", "size", "mat", "mat2", "fill")}
            elif t.get("shape"):
                old = {k: v for k, v in old.items() if k != "model"}
            if "hang" in t or "on" in t:                      # a thing is in one place: on the wall, on something, or on the floor
                old = {k: v for k, v in old.items() if k not in ("hang", "on", "under")}
            now[i] = {**old, **{k: v for k, v in t.items() if v is not None}, "id": i}
        else:
            now[i or f"new_{len(now)}"] = t
    out["things"] = list(now.values())
    for k in ("room", "light"):
        if isinstance(c.get(k), dict):
            out[k] = {**(out.get(k) or {}), **c[k]}
    for k in ("views", "name", "ground", *(("scale", "turn") if s.get("file") else ())):
        if c.get(k) is not None and c.get(k) != "":
            out[k] = c[k]
    return out


def mark(s: dict) -> str:
    return hashlib.sha1(json.dumps(s, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
