"""Which versions go together. The shots stand in a row; it is their versions that branch: each one was made after certain versions of its
neighbours (`srcs`), and a line through the film is one version per shot, or none where the line has no use for a shot.

Kept on a version (take):
    srcs    what it hangs on: [{shot, take, dir, at, ctx}]
    after   {shot, take}: the version before it while it was made, also where the two only cut
    loose   versions it was put next to by hand, although it was made for another
    snap    {params, join}: the settings it was made with
    work    {params, join}: those settings as they were changed since, without a new version
    line    {shot id: {id, off, work}}: what the other shots showed when this one was last left

Kept on a route's card: empty: True (nothing here that goes with the rest) | "off" (left out by hand)
"""
from __future__ import annotations

import copy
from typing import Any

from . import routes as R

Shown = dict[str, "dict | None"]


def matches(take: dict, name: str) -> bool:
    return bool(name) and name in (take["id"], R.src_name(take))


def shown(data: dict, route: dict) -> Shown:
    return {sid: R.take_of(data, route, sid) for sid in route["ids"]}


def _hangs(take: dict, on: str, other: dict, way: str) -> bool:
    return any(x["dir"] == way and x["shot"] == on and matches(other, x["take"]) for x in take.get("srcs") or [])


def fits(sid: str, take: dict, now: Shown) -> bool:
    """Do the versions shown go with this one? One that was made to land on it counts as well as the one it was made from."""
    held = {way for way, back in (("prev", "next"), ("next", "prev")) if any(o and s != sid and _hangs(o, sid, take, back) for s, o in now.items())}
    for x in take.get("srcs") or []:
        if x["shot"] not in now:                       # that shot is gone, or not in this film
            continue
        other = now[x["shot"]]
        if x["dir"] not in held and not (other and (matches(other, x["take"]) or R.src_name(other) in (take.get("loose") or []))):
            return False
    return True


def ancestry(data: dict, now: Shown, fixed: Shown, line: dict | None = None) -> Shown:
    """The picked versions and all they were made from."""
    out, todo = dict(fixed), list(fixed.items())
    while todo:
        sid, take = todo.pop()
        for x in (take or {}).get("srcs") or []:
            s = x["shot"]
            if s not in now or s in out:
                continue
            last = next((t for t in data["shots"][s]["takes"] if t["id"] == ((line or {}).get(s) or {}).get("id")), None)
            src = next((t for t in (last, now[s]) if t and fits(sid, take, {s: t})), None)
            if src is None:
                src = next((t for t in reversed(data["shots"][s]["takes"]) if matches(t, x["take"])), None)
            if src:
                out[s] = src
                todo.append((s, src))
    return out


def choose(data: dict, route: dict, fixed: Shown, line: dict | None = None, off: set[str] = frozenset()) -> Shown:  # type: ignore[assignment]
    """What every shot shows once `fixed` is picked. line: what the later shots showed with it the last time."""
    ids, now = route["ids"], shown(data, route)
    fixed = ancestry(data, now, fixed, line)
    takes = {s: data["shots"][s]["takes"] for s in ids}
    out: Shown = {**now, **fixed}
    free = [s for s in ids if s not in fixed and s not in off]
    for s in free:
        was = (line or {}).get(s)
        if was is not None:
            out[s] = next((t for t in takes[s] if t["id"] == was.get("id")), None) if was.get("id") else None
            continue
        t = out[s]
        if t and not t.get("srcs"):                    # one that only cuts stays, unless there is one that was made right after what is picked
            made = [k for k in takes[s] if (a := k.get("after")) and a["shot"] in fixed and fixed[a["shot"]] and fixed[a["shot"]] is not now.get(a["shot"]) and matches(fixed[a["shot"]], a["take"])]
            if made and t not in made:
                out[s] = made[-1]
    for s in set(off) - set(fixed):                    # what is picked needs what it was made from, left out before or not
        out[s] = None
    # a place that stood empty with it only takes what was made since
    tried: dict[str, set[str]] = {s: {k["id"] for k in takes[s] if not was.get("id") and k["created"] <= was.get("upto", 0)} if (was := (line or {}).get(s)) else set() for s in free}
    for _ in range(len(ids) * 4 + 4):
        bad = next((s for s in free if out[s] and not fits(s, out[s], out)), None)
        if bad is None:
            bad = next((s for s in free if out[s] is None and any(k["id"] not in tried[s] and k.get("srcs") and fits(s, k, out) for k in takes[s])), None)
            if bad is None:
                break
        elif out[bad]:
            tried[bad].add(out[bad]["id"])
        out[bad] = next((k for k in reversed(takes[bad]) if k["id"] not in tried[bad] and k.get("srcs") and fits(bad, k, out)), None)
        if out[bad]:
            tried[bad].add(out[bad]["id"])
    for s in free:                                     # whatever is left in between would not go together
        if out[s] and not fits(s, out[s], out):
            out[s] = None
    return out


# ---- the settings go along ----------------------------------------------------------------------------
def settings_now(data: dict, route: dict | None, sid: str) -> dict:
    c = R.look(route, sid) if route else {}
    return copy.deepcopy({"params": {**data["shots"][sid]["params"], **(c.get("params") or {})}, "join": {**R.JOIN0, **(c.get("join") or {})}})


def made_with(take: dict, now: dict) -> dict:
    """The settings of a version. One from before they were kept knows its text and length, and from what it hangs on how it was joined."""
    if take.get("work") or take.get("snap"):
        return copy.deepcopy({k: v for k, v in (take.get("work") or take["snap"]).items() if k in ("params", "join")})
    old = {k: take["params"][k] for k in ("prompt", "seconds") if (take.get("params") or {}).get(k)}
    held = {x["dir"]: x["ctx"] for x in take.get("srcs") or []}
    return {"params": {**now["params"], **old}, "join": {**R.JOIN0, "head": held.get("prev", 0), "tail": held.get("next", 0)}}


def _stash(take: dict, now: dict) -> None:
    if take.get("stage") == "clip":
        return
    if take.get("snap") and {k: take["snap"].get(k) for k in now} == now:
        take.pop("work", None)
    else:
        take["work"] = now


def _put_on(data: dict, route: dict, sid: str, x: dict) -> None:
    if len(R.users(data, sid)) > 1:
        R.card(route, sid)["params"] = {k: v for k, v in x["params"].items() if data["shots"][sid]["params"].get(k) != v}
    else:
        data["shots"][sid]["params"] = x["params"]
        R.look(route, sid).pop("params", None)
    R.card(route, sid)["join"] = {**R.JOIN0, **x["join"]}


def remember(data: dict, route: dict, now: Shown, but: str) -> dict:
    out: dict[str, Any] = {}
    for s in route["ids"]:
        if s != but:
            t = now[s]
            out[s] = {"id": t["id"]} if t else {"id": "", "upto": max([k["created"] for k in data["shots"][s]["takes"]] or [0]), **({"off": True} if R.look(route, s).get("empty") == "off" else {}),
                                                **({"work": settings_now(data, route, s)} if data["shots"][s]["takes"] else {})}
    return out


def _point(data: dict, route: dict, sid: str, take: dict | None, off: bool) -> None:
    """Which version the route shows. Other routes with this shot keep theirs."""
    s = data["shots"][sid]
    c = R.card(route, sid)
    if take is None:
        c.pop("empty", None)
        if s["takes"] or off:
            c["empty"] = "off" if off else True
        return
    c.pop("empty", None)
    if len(R.users(data, sid)) > 1:
        R.pin_all(data, sid, route)
        c["active"] = take["id"]
    else:
        c.pop("active", None)
        s["active"] = take["id"]


def _seams(data: dict, route: dict, near: set[str]) -> None:
    """Two versions that do hang together are joined that way round, also after one of them brought its own idea of the seam."""
    ids, now = route["ids"], shown(data, route)
    for i, j in enumerate(R.joins(data, route)):
        k = R.beside(data, route, i, -1)
        if k is None or not {ids[i], ids[k]} & near or not now[ids[i]] or not now[ids[k]]:
            continue
        a, b = now[ids[k]], now[ids[i]]
        ca, cb = R.card(route, ids[k]), R.card(route, ids[i])
        ja, jb = {**R.JOIN0, **(ca.get("join") or {})}, {**R.JOIN0, **(cb.get("join") or {})}
        lands = next((x["ctx"] for x in a.get("srcs") or [] if x["dir"] == "next" and x["shot"] == ids[i] and matches(b, x["take"])), 0)
        goes_on = next((x["ctx"] for x in b.get("srcs") or [] if x["dir"] == "prev" and x["shot"] == ids[k] and matches(a, x["take"])), 0)
        if lands:
            ja["tail"], jb["head"] = lands, 0
        elif goes_on:
            ja["tail"], jb["head"] = 0, goes_on
        elif R.src_name(a) in (b.get("loose") or []):
            ja["tail"], jb["head"] = 0, 0
        elif ja["tail"] and jb["head"]:                 # a seam has one direction
            ja["tail"] = 0
        ca["join"], cb["join"] = ja, jb


def show(data: dict, route: dict, new: Shown, *, line: dict | None = None, off: set[str] = frozenset(), keep: set[str] = frozenset()) -> list[str]:  # type: ignore[assignment]
    """Puts versions on show, each with its settings. keep: shots whose settings stay as they are typed now."""
    was = shown(data, route)
    moved = [s for s in route["ids"] if (new[s] or {}).get("id") != (was[s] or {}).get("id") or (s in off) != (R.look(route, s).get("empty") == "off")]
    if not moved:
        return []
    for s in moved:
        if was[s]:
            was[s]["line"] = remember(data, route, was, s)
    for s in moved:
        now, t, old = settings_now(data, route, s), new[s], was[s]
        if s in keep:                                  # what was typed went into the new version
            if old:
                old.pop("work", None)
        else:
            if old and old is not t:
                _stash(old, now)
            draft = ((line or {}).get(s) or {}).get("work")
            if t and t.get("stage") != "clip":
                _put_on(data, route, s, made_with(t, now))
            elif not t and draft:
                _put_on(data, route, s, copy.deepcopy(draft))
        _point(data, route, s, t, s in off)
        data["shots"][s]["picks"] = data["shots"][s].get("picks", 0) + (s not in keep)
    _seams(data, route, set(moved))
    return moved


def left_out(data: dict, route: dict) -> set[str]:
    return {s for s in route["ids"] if R.look(route, s).get("empty") == "off"}


def pick(data: dict, route: dict, fixed: Shown) -> list[str]:
    """Versions chosen by hand. What they were made from comes along, and after them what goes on from them."""
    first = next(s for s in route["ids"] if s in fixed)
    at = route["ids"].index(first)
    take = fixed[first]
    line = {s: x for s, x in ((take or {}).get("line") or {}).items() if s in route["ids"] and route["ids"].index(s) > at and s not in fixed
            and (not x.get("id") or any(t["id"] == x["id"] for t in data["shots"][s]["takes"]))} if len(fixed) == 1 else {}
    if all(t is R.take_of(data, route, s) for s, t in fixed.items()):
        return []
    off = (left_out(data, route) - set(fixed) - {s for s in line if not line[s].get("off")}) | {s for s, x in line.items() if x.get("off")}
    if len(fixed) == 1 and (known := (take or {}).get("line")):         # a shot put in since, for another line: this one never had it
        off |= {s for s in route["ids"][at + 1:] if s not in known and not data["shots"][s]["takes"]}
    new = choose(data, route, fixed, line, off)
    return show(data, route, new, line=line, off={s for s in off if new[s] is None})
