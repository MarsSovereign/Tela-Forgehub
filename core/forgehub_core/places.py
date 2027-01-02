"""What a place brings into a render.

A place is a character of the kind "place". How closely it is made is one of its settings (`grade`): "" a picture or words, "grey" the same and a layout of plain shapes for the
stage, "fine" a set built in 3D (`set`, see api_sets.py) that has a picture from every side. A shot says which sides it wants (`place_views`: {place: [names]}); [] is none.
Measured: with one picture the shot looks exactly that way and the room stays as it is, only what comes into view beside it is made up. With three the model takes the side that
fits the words; but when the camera turns from one side to another they melt into each other, and the people are there twice. Such a shot needs the stage."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

GRADES = ("", "grey", "fine")
MOST = 3                                                     # sides without a choice


def _far(a: dict, b: dict) -> float:
    """Between two views, how far one turns from one to the other, in degrees."""
    way = lambda v: math.atan2(v["aim"][2] - v["pos"][2], v["aim"][0] - v["pos"][0])      # noqa: E731
    return abs((math.degrees(way(a) - way(b)) + 180) % 360 - 180)


def usual(views: list[dict]) -> list[str]:
    """The sides that show the most of it together, when the shot did not say: from the corners, each as far from the others as can be."""
    wide = [v for v in views if v["name"].startswith("corner")] or list(views)
    out = wide[:1]
    while len(out) < min(MOST, len(wide)):
        out.append(max((v for v in wide if v not in out), key=lambda v: round(min(_far(v, x) for x in out))))
    return [v["name"] for v in out]


def set_of(data: dict, c: dict) -> dict | None:
    """The 3D set of a place that is used as one and has pictures."""
    if c.get("kind") != "place" or c.get("grade") != "fine" or not c.get("set"):
        return None
    return next((s for s in data.get("sets") or [] if s["id"] == c["set"] and s["views"]), None)


def people(data: dict, picks: dict[str, list[str]] | None = None) -> list[dict]:
    """The project's characters, every place with the pictures this shot wants of it as its own."""
    return [_placed(c, set_of(data, c), (picks or {}).get(c["id"])) for c in data.get("characters") or []]


def picture(s: dict, v: dict) -> str:
    """What a side is shown with: as a photograph when it was made into one, unless the user wants the rendered picture."""
    return v["real"] if v.get("real") and v["name"] not in (s.get("plain") or []) else v["file"]


def _placed(c: dict, s: dict | None, want: list[str] | None) -> dict:
    if c.get("kind") != "place" or (s is None and want is None):
        return c
    have = {v["name"]: picture(s, v) for v in s["views"]} if s else {f: f for f in c.get("refs") or []}
    keys = [k for k in want or [] if k in have]
    if want and not keys and s is None:                      # what was chosen is gone
        return c
    files = [have[k] for k in (usual(s["views"])[:len(want) if want else MOST] if s and (want is None or want and not keys) else keys)]
    return {**c, "refs": files, "main": files, "looks": {}, "seen": len(keys) == 1, **({"refmods": []} if want == [] else {})}


def large(path: str) -> str:
    """The large picture of a side when it was taken; the one of the same name that one chooses by otherwise."""
    f = Path(path)
    big = f.parent / "photo" / f.name
    return str(big) if len(f.parents) > 2 and f.parents[2].name == "sets" and big.is_file() else path


def to_take(data: dict, folder: Path, picks: dict | None, named: list[str]) -> dict[str, list[str]]:
    """{set: the sides a shot is given that there is no large picture of yet}. named: the characters its prompt names."""
    out: dict[str, list[str]] = {}
    for c in people(data, picks):
        if c["id"] in named and (s := set_of(data, c)) and (c.get("bring") or "refs") != "refmod":
            miss = [v["name"] for v in s["views"] if v["file"] in c["refs"] and large(str(folder / v["file"])) == str(folder / v["file"])]
            if miss:
                out[s["id"]] = miss
    return out
