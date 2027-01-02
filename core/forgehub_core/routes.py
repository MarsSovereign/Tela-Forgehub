"""Storyboard routes: which shots follow each other, how they are joined, and whether each version still fits.

A shot can be used by several routes. Its versions belong to the shot; what differs from route to route sits on the
route's card for it, route["overrides"][shot id]:

    join     {head, tail, redraw, redraw_tail}: frames taken from the shot before / landed on in the shot after (0 = cut)
    params   settings changed on this route only (while other routes use the shot too)
    active   the version this route shows
    trims    {version id: {in, out} | None}: in and out points of this route
    empty    nothing of this shot goes with the versions shown (True), or it is left out by hand ("off"), see lines.py
    edit     speed, volume, fades, crop, colour, transition: used when the route is played or exported
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any

from . import material as M
from . import places as PL
from . import shared as SH
from .characters import drawn, outdated
from .engines import windows as W
from .engines.compile_video import is_audio, is_video, parse_ref
from .engines.continuity import FPS, clip_frames, snap_carry

JOIN0 = {"head": 0, "tail": 0, "redraw": 0.0, "redraw_tail": 0.0}
# What a shot says and shows: never copied to a shot that follows it, never taken from the scene.
CONTENT = {"prompt", "ref_image", "ref_items", "refmods", "first_frame", "last_frame", "mid_frames", "face_motion", "canvas_path", "mask_path", "dub_video", "dub_voices", "dub_out", "stop_after", "extend_clip",
           "extend_frames", "extend_at", "extend_no_audio", "extend_soft", "extend_join", "audio_file", "audio_mode", "audio_start", "audio_lock_start", "audio_lock_end", "control_media", "seed", "video_submode",
           "guide_video", "material", "explain", "brief_ref", "motion_video", "motion_clip", "motion_from", "motion_colors", "motion_cut", "motion_role", "motion_role_of", "swap_wear", "role_image", "extra_ref_images", "extra_ref_roles", "swap_people", "ref_mask", "custom_prompt", "role_desc", "target_desc",
           "swap_scene_note", "pins", "seconds", "window_mode", "place_views", "ref_trims", "shared_trims", "guide_in", "guide_out", "seg_mode", "seg_cuts", "seg_scenes", "batch_count", "kind", "rf_tool", "rf_src", "rf_start", "rf_aspect", "rf_x", "rf_y", "rf_scale", "rf_regions", "rf_act", "rf_first"}
MADE = ("take_clip",)


class RouteError(ValueError):
    pass


def card(route: dict, sid: str) -> dict:
    """The route's own settings for a shot, made on first use."""
    return route["overrides"].setdefault(sid, {})


def look(route: dict, sid: str) -> dict:
    return route["overrides"].get(sid) or {}


def users(data: dict, sid: str) -> list[dict]:
    return [r for r in data["routes"] if sid in r["ids"]]


def is_clip(shot: dict) -> bool:
    return bool(shot.get("clip"))


def mode_of(p: dict) -> str:
    """H3's way of rendering, from what the shot was given; `_mode` overrides it. (The interface shows the same: model.ts, modeOf.)"""
    has = lambda v: any(str(x).strip() for x in (v if isinstance(v, list) else [v or ""]))                  # noqa: E731
    now = str(p.get("video_submode") or "standard")
    if now != "standard":
        return now
    gen = p.get("_mode") == "gen"                       # generated, whatever was left on the pages for editing and dubbing
    if p.get("_mode") and p["_mode"] != "auto" and not gen:
        return str(p["_mode"])
    if has(p.get("dub_video")) and not gen:
        return "dub"
    if has(p.get("extend_clip")):
        return "extend"
    if has(p.get("canvas_path")) and not gen:
        return "inpaint"
    if has(p.get("first_frame")) or has(p.get("last_frame")):
        return "fl2va"
    return "multiref" if has(p.get("ref_items")) or has(p.get("refmods")) or has((p.get("face_motion") or {}).get("mesh")) else "standard"


def _runs(x: str) -> str:
    """The file of a reference that has a length: a video or a sound."""
    f = parse_ref(x)["path"]
    return f if is_video(f) or is_audio(f) else ""


def shared_parts(data: dict, route: dict | None, sid: str) -> dict[str, list]:
    """Which seconds of the scene's videos and sounds this shot uses: {file: [from, to | None]}. Each shot goes on where the one before it
    on the route stopped, for as long as it is; one that was set by hand (`shared_trims`, "all": the whole file) is what the next goes on from."""
    scene = SH.scene_of(data, data["shots"][sid]["scene"])
    shared = SH.of(data, scene)
    files = list(dict.fromkeys(f for f in [*map(_runs, map(str, shared.get("ref_items") or [])), str(shared.get("audio_file") or "").strip()] if f))
    if not files:
        return {}
    long = {a["file"]: float(a.get("duration") or 0) for a in data["assets"]}
    at, out = dict.fromkeys(files, 0.0), {}
    order = route["ids"] if route and sid in route["ids"] else [sid]
    for x in order:
        s = data["shots"][x]
        p = {**s["params"], **((look(route, x).get("params") or {}) if route else {})}
        if s["scene"] == (scene or {}).get("id") and p.get("_shared") and p.get("video_submode") != "swap" and not is_clip(s):
            for f in files:
                whole, mine = long.get(f, 0), (p.get("shared_trims") or {}).get(f)
                if mine == "all":
                    out[f] = [0, None]
                    continue
                if mine:
                    a, b = float(mine[0] or 0), mine[1]
                else:
                    a = 0.0 if whole and at[f] >= whole - .05 else at[f]
                    b = a + float(p.get("seconds") or 5)
                b = None if b is None or whole and float(b) >= whole - .01 else round(float(b), 3)
                out[f] = [round(a, 3), b]
                at[f] = whole if b is None else b
        if x == sid:
            break
    return out


def _tags(items: list[str]) -> dict[str, str]:
    """{file: <Picture n> | <Video n> | <Audio n>}, numbered as tela does."""
    out: dict[str, str] = {}
    n: dict[str, int] = {}
    for x in items:
        kind = "Video" if is_video(x) else "Audio" if is_audio(x) else "Picture"
        n[kind] = n.get(kind, 0) + 1
        out.setdefault(parse_ref(x)["path"], f"<{kind} {n[kind]}>")
    return out


def renumber(prompt: str, before: list[str], after: list[str]) -> str:
    """The same prompt when references came, went or changed places: a tag stays with its file."""
    old, new = _tags(before), _tags(after)
    moved = {t: new[f] for f, t in old.items() if f in new and new[f] != t}
    return re.sub(r"<(?:Picture|Video|Audio) \d+>", lambda m: moved.get(m[0], m[0]), prompt) if moved else prompt


def params_of(data: dict, route: dict | None, sid: str) -> dict:
    """What a render of this shot on this route uses: the scene's shared settings, the shot's, the route's."""
    s = data["shots"][sid]
    own = {**s["params"], **(look(route, sid).get("params") or {} if route else {})}
    if not own.get("_shared"):
        return own
    shared = SH.of(data, SH.scene_of(data, s["scene"]))
    mine = set(own.get("_own") or [])
    out = {**own, **{k: v for k, v in (shared.get("params") or {}).items() if k not in CONTENT and not k.startswith("_") and k not in mine}}
    parts = shared_parts(data, route, sid)
    refs = [x for x in shared.get("ref_items") or [] if str(x).strip()] if not own.get("_alone") else []
    if refs:                                             # the scene's references are numbered first
        out["ref_items"] = [*refs, *(own.get("ref_items") or [])]
        out["ref_trims"] = {**(own.get("ref_trims") or {}), **{f: x for f, x in parts.items() if x != [0, None]}}
    if shared.get("audio_file") and own.get("audio_mode") == "custom_file" and not str(own.get("audio_file") or "").strip():
        out["audio_file"] = shared["audio_file"]
        out["audio_start"] = (parts.get(shared["audio_file"]) or [0])[0]
    return out


def take_of(data: dict, route: dict | None, sid: str) -> dict | None:
    s = data["shots"].get(sid)
    if not s or not s["takes"] or (route and look(route, sid).get("empty")):
        return None
    want = (look(route, sid).get("active") if route else "") or s.get("active")
    return next((t for t in s["takes"] if t["id"] == want), None) or next((t for t in s["takes"] if t["id"] == s.get("active")), s["takes"][-1])


def trim_of(route: dict | None, sid: str, take: dict) -> dict | None:
    trims = (look(route, sid).get("trims") or {}) if route else {}
    return trims[take["id"]] if take["id"] in trims else take.get("trim")


def frames_of(take: dict) -> int:
    if take.get("frames"):
        return int(take["frames"])
    return clip_frames({"duration": take.get("duration") or 0})


def span_of(route: dict | None, sid: str, take: dict) -> tuple[int, int]:
    """Frames [start, end) of a version that are in the film."""
    n = frames_of(take)
    t = trim_of(route, sid, take)
    if not t:
        return 0, n
    a = max(0, min(n - 1, round(float(t.get("in") or 0) * FPS)))
    return a, max(a + 1, min(n, round(float(t.get("out") or n / FPS) * FPS)))


# ---- how the shots of a route hang together ------------------------------------------------------
def beside(data: dict, route: dict, i: int, way: int, coming: Any = ()) -> int | None:
    """The card before (-1) or after (1) this one. A shot that has versions but none of them on show is passed over: this line goes past it.
    coming: shots that are about to get one."""
    k = i + way
    while 0 <= k < len(route["ids"]):
        sid = route["ids"][k]
        c = look(route, sid).get("empty")
        if sid in coming or not c or (c != "off" and not data["shots"][sid]["takes"]):
            return k
        k += way
    return None


def skipped(data: dict, route: dict) -> set[str]:
    """Shots this line does without: left out by hand, or a later version was made straight from an earlier one."""
    ids = route["ids"]
    out = {s for s in ids if look(route, s).get("empty") == "off"}              # with or without versions
    open_ = [i for i, s in enumerate(ids) if look(route, s).get("empty") and s not in out]
    if open_:
        spans = [sorted((i, ids.index(x["shot"]))) for i, s in enumerate(ids) for x in (take_of(data, route, s) or {}).get("srcs") or [] if x["shot"] in ids]
        out |= {ids[i] for i in open_ if any(a < i < b for a, b in spans)}
    return out


def joins(data: dict, route: dict, coming: Any = ()) -> list[dict]:
    """One entry per card: {head, tail, redraw, redraw_tail, head_of, tail_of}. An imported clip hangs on nothing; the last card
    of a closed route lands on the first one's opening."""
    ids = route["ids"]
    out = []
    for i, sid in enumerate(ids):
        j = {**JOIN0, **(look(route, sid).get("join") or {})}
        made = not is_clip(data["shots"][sid])
        head_of = beside(data, route, i, -1, coming)
        head = snap_carry(j["head"]) if made and head_of is not None else 0
        tail_of = beside(data, route, i, 1, coming)
        last = tail_of is None
        if last and route.get("loop") and i > 0:
            tail_of = beside(data, route, -1, 1, coming)
            tail_of = None if tail_of == i else tail_of
        tail = 0 if not made or tail_of is None else snap_carry(j["tail"]) or (22 if last else 0)
        out.append({"head": head, "tail": tail, "redraw": float(j["redraw"] or 0), "redraw_tail": float(j["redraw_tail"] or 0),
                    "head_of": head_of if head else None, "tail_of": tail_of if tail else None})
    for i, a in enumerate(out):                         # a seam has one direction, also between two that only became neighbours by what is left out between them
        k = a["tail_of"]
        if k is not None and out[k]["head_of"] == i:
            t = take_of(data, route, ids[i])
            if t and any(x["dir"] == "next" and x["shot"] == ids[k] for x in t.get("srcs") or []):
                out[k] |= {"head": 0, "head_of": None}
            else:
                a |= {"tail": 0, "tail_of": None}
    return out


def render_order(js: list[dict]) -> list[int]:
    """Every card after the neighbours it hangs on, else in film order."""
    order: list[int] = []
    left = list(range(len(js)))
    while left:
        done = set(order)
        ready = [i for i in left if (js[i]["head_of"] is None or js[i]["head_of"] in done) and (js[i]["tail_of"] is None or js[i]["tail_of"] in done)]
        if not ready:
            raise RouteError("these shots wait for each other")
        order += ready
        left = [i for i in left if i not in ready]
    return order


def src_name(take: dict) -> str:
    """What shots hanging on a version know it by: one that only had a moment in its middle redone still ends on the same frames."""
    return take.get("like") or take["id"]


def neighbours(data: dict, route: dict, i: int, js: list[dict] | None = None) -> list[dict]:
    """What card i hangs on right now: [{shot, take, dir, at, ctx}]; take is "" while that shot has no version."""
    js = js or joins(data, route)
    ids = route["ids"]
    out = []
    for on, k, side in ((js[i]["head"], js[i]["head_of"], "prev"), (js[i]["tail"], js[i]["tail_of"], "next")):
        if not on or k is None:
            continue
        t = take_of(data, route, ids[k])
        a, b = span_of(route, ids[k], t) if t else (0, 0)
        out.append({"shot": ids[k], "take": src_name(t) if t else "", "dir": side, "at": b if side == "prev" else a, "ctx": on})
    return out


def signature(params: dict) -> str:
    """Two renders with the same signature asked for the same thing. The UI's own keys and one-off choices do not count."""
    skip = ("batch_count", "batch_seed_mode")
    d = {k: v for k, v in params.items() if not k.startswith("_") and k not in skip and v not in (None, "", [], {}, False)}
    return hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=True, default=str).encode()).hexdigest()[:16]


def states(data: dict, route: dict) -> dict[str, str]:
    """none: no version. skip: the line does without it. chain: made from another version of a neighbour. changed: settings edited since. cast: a character, place
    or object it names looks different now. ok."""
    js, past = joins(data, route), skipped(data, route)
    out = {}
    for i, sid in enumerate(route["ids"]):
        t = take_of(data, route, sid)
        if t is None:
            out[sid] = "skip" if sid in past else "none"
            continue
        if is_clip(data["shots"][sid]):
            out[sid] = "ok"
            continue
        had = {(x["take"], x["dir"], x["at"], x["ctx"]) for x in t.get("srcs") or []}
        need = {(x["take"], x["dir"], x["at"], x["ctx"]) for x in neighbours(data, route, i, js)}
        p = params_of(data, route, sid)
        out[sid] = "chain" if need - had else "changed" if t.get("sig") and t["sig"] != signature(p) else \
            "cast" if t.get("who") and outdated(t["who"], M.said_names(p, data.get("characters") or []), PL.people(data, p.get("place_views"))) else "ok"
    return out


def old_stills(data: dict, route: dict) -> list[str]:
    """The shots whose still shows another text, or someone who looks different by now."""
    files = {data["shots"][s].get("board") for s in route["ids"]} - {None, ""}
    if not files:
        return []
    made = {a["file"]: a["drawn"] for a in data["assets"] if a.get("drawn") and a["file"] in files}
    out = []
    for sid in route["ids"]:
        if had := made.get(data["shots"][sid].get("board")):
            p = params_of(data, route, sid)
            text, people = str(p.get("prompt") or ""), PL.people(data, p.get("place_views"))
            if had["text"] != drawn(text, people)["text"] or outdated(had["who"], text, people):
                out.append(sid)
    return out


def children(data: dict, tid: str) -> list[tuple[str, dict]]:
    """Every version made from this one, and from those, and so on."""
    out: list[tuple[str, dict]] = []
    seen, todo = {tid}, {tid}
    while todo:
        nxt = set()
        for sid, s in data["shots"].items():
            for t in s["takes"]:
                if t["id"] not in seen and any(x["take"] in todo for x in t.get("srcs") or []):
                    seen.add(t["id"])
                    nxt.add(t["id"])
                    out.append((sid, t))
        todo = nxt
    return out


def upgrade(data: dict) -> dict:
    """An older project as today's. Version 3: how a shot is generated follows from its material alone, see material.of_mode."""
    data = SH.upgrade(data)
    if int(data.get("version") or 1) >= 3:
        return data
    was = {(r["id"], sid): signature(params_of(data, r, sid)) for r in data["routes"] for sid in r["ids"] if sid in data["shots"]}
    for s in [*data["shots"].values(), *(data.get("trashed_shots") or [])]:
        old = s["params"]
        new = _as_now(data, s, old)
        for r in data["routes"]:
            q = (r["overrides"].get(s["id"]) or {}).get("params")
            if q:
                whole = _as_now(data, s, {**old, **q})
                q |= {k: v for k, v in whole.items() if k in q or v != new.get(k)}
                q |= {k: type(v)() for k, v in new.items() if k not in whole}          # made for the shot itself, not for this route
        s["params"] = new
    for r in data["routes"]:
        for sid in r["ids"]:
            now = signature(params_of(data, r, sid)) if (r["id"], sid) in was else ""
            for t in data["shots"][sid]["takes"] if now else []:
                if t.get("sig") == was[r["id"], sid]:
                    t["sig"] = now
    data["version"] = 3
    return data


def _as_now(data: dict, s: dict, p: dict) -> dict:
    shared = SH.of(data, SH.scene_of(data, s["scene"]))["ref_items"] if p.get("_shared") else []
    mode = mode_of({**p, "ref_items": [*shared, *(p.get("ref_items") or [])]})
    out = {**p, **M.of_mode(p, mode)}
    if shared and mode in ("standard", "extend"):           # the project's references were not sent there
        out["_alone"] = True
    if mode == "fl2va" and p.get("_mode") == "fl2va":       # the first frame was to stay one, also when it is the shot's still
        out["_opens"] = True
    return out


# ---- new routes from old ones -------------------------------------------------------------------------
def follow_params(params: dict) -> dict:
    """What a shot that follows takes over: model, size, sampling; not what was said and shown."""
    return {k: copy.deepcopy(v) for k, v in params.items() if k not in CONTENT and k not in ("_before", "_mode", "_alone", "_opens")}


def pinned(data: dict, route: dict, ids: list[str]) -> dict:
    """Cards for a route that shares these shots: it goes on showing the versions and in/out points this one shows now."""
    out = {}
    for sid in ids:
        c = copy.deepcopy(look(route, sid))
        t = take_of(data, route, sid)
        if t:
            c["active"] = t["id"]
        out[sid] = c
    return out


def pin_all(data: dict, sid: str, than: dict) -> None:
    """Before a shared version changes on one route, the others hold on to what they show."""
    for r in users(data, sid):
        if r is not than:
            t = take_of(data, r, sid)
            if t:
                card(r, sid)["active"] = t["id"]


def neat(edit: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in edit.items() if v not in (None, "", {}, [])}
