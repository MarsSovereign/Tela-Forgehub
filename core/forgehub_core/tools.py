"""What the assistant and programs on the MCP interface can do. Each tool goes through the program's own routes, so it does exactly what
the window does. kind: read | edit (undoable) | heavy (renders, writes files: the user is asked
first) | plan (the assistant's own: a plan with buttons)."""
from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import guides as G, routes as R, shared as SH
from .api_storyboard import NO_WINDOW
from .projects import SCRATCH_ID, kind_of


class ToolError(Exception):
    pass


def inside(app: Any, token: str) -> Callable[..., Any]:
    """call(method, path, body): one of the app's own routes, without the network."""
    async def go(method: str, path: str, raw: bytes) -> tuple[int, bytes]:
        path, _, query = path.partition("?")
        sent, status, out = False, 0, b""

        async def receive() -> dict:
            nonlocal sent
            if sent:
                await asyncio.sleep(3600)
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}

        async def send(m: dict) -> None:
            nonlocal status, out
            if m["type"] == "http.response.start":
                status = m["status"]
            elif m["type"] == "http.response.body":
                out += m.get("body", b"")
        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http", "path": urllib.parse.unquote(path), "raw_path": path.encode(), "query_string": query.encode(),
                   "root_path": "", "client": ("127.0.0.1", 0), "server": ("127.0.0.1", 0), "headers": [(b"host", b"127.0.0.1"), (b"content-type", b"application/json"), (b"x-forgehub-token", token.encode())]}, receive, send)
        return status, out

    def call(method: str, path: str, body: Any = None) -> Any:
        status, out = asyncio.run(go(method, urllib.parse.quote(path, safe="/?=&%"), json.dumps(body).encode() if body is not None else b""))
        data = json.loads(out) if out else None
        if status >= 400:
            detail = data.get("detail") if isinstance(data, dict) else data
            if isinstance(detail, dict) and detail.get("missing"):
                detail = "still missing: " + ", ".join(detail["missing"])
            raise ToolError(detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))
        return data
    return call


@dataclass
class Tool:
    name: str
    kind: str
    about: str
    run: Callable[["Desk", dict], Any]
    args: dict[str, tuple[str, str]] = field(default_factory=dict)      # name: (type, meaning); "!" at the end of the type: required

    def schema(self) -> dict:
        def one(t: str) -> dict:
            t = t.rstrip("!")
            return {"type": "array", "items": {} if t == "list" else {"type": t[5:-1]}} if t.startswith("list") else {"type": t}
        return {"type": "object", "properties": {k: {**one(t), "description": d} for k, (t, d) in self.args.items()}, "required": [k for k, (t, _) in self.args.items() if t.endswith("!")]}


class Desk:
    """The program as tools see it."""

    def __init__(self, call: Callable, projects: Any, ffmpeg: Callable[[], str]):
        self.call, self.projects, self.ffmpeg = call, projects, ffmpeg

    def pid(self, a: dict) -> str:
        want = str(a.get("project") or SCRATCH_ID)
        for p in self.projects.list():
            if want in (p["id"], p["name"]):
                return p["id"]
        raise ToolError(f"no such project: {want}")

    def op(self, a: dict, _op: str, **args: Any) -> Any:
        return self.call("POST", f"/api/projects/{self.pid(a)}/ops", {"op": _op, "args": args})["result"]

    def data(self, a: dict) -> tuple[Any, dict]:
        pr = self.projects.get(self.pid(a))
        return pr, pr.route(a.get("route") or pr.data["current_route"])

    def shot(self, a: dict, key: str = "shot") -> str:
        """A shot by id, name or number on the route."""
        pr, route = self.data(a)
        want = str(a.get(key) or "")
        if want in pr.data["shots"]:
            return want
        if want.isdigit() and 1 <= int(want) <= len(route["ids"]):
            return route["ids"][int(want) - 1]
        hit = [s for s in route["ids"] if pr.data["shots"][s]["name"] == want]
        if hit:
            return hit[0]
        raise ToolError(f"no such shot: {want}")

    def run(self, name: str, args: dict) -> Any:
        tool = TOOLS.get(name)
        if tool is None:
            raise ToolError(f"no such tool: {name}")
        miss = [k for k, (t, _) in tool.args.items() if t.endswith("!") and args.get(k) in (None, "", [])]
        if miss:
            raise ToolError("missing: " + ", ".join(miss))
        return tool.run(self, args)


def _short(params: dict) -> dict:
    return {k: v for k, v in params.items() if not k.startswith("_") and v not in ("", None, [], False)}


def _project(d: Desk, a: dict) -> dict:
    pr, r = d.data(a)
    states = R.states(pr.data, r)
    scene = next((s for s in pr.data["scenes"] if s["id"] == r["scene"]), {})
    out = []
    for n, sid in enumerate(r["ids"], 1):
        s, t, p = pr.data["shots"][sid], R.take_of(pr.data, r, sid), R.params_of(pr.data, r, sid)
        cut = R.span_of(r, sid, t) if t else (0, 0)
        out.append({"n": n, "id": sid, "name": s["name"], "prompt": str(p.get("prompt") or "")[:600], "seconds": round((cut[1] - cut[0]) / 24, 2) if t else p.get("seconds"), "state": states.get(sid, "none"),
                    "continues": bool((R.look(r, sid).get("join") or {}).get("head")), "versions": len(s["takes"]), "file": t["file"] if t else ""})
    return {"id": pr.id, "name": pr.data["name"], "folder": str(pr.folder), "scene": scene.get("name"), **{k: SH.of(pr.data, scene)[k] for k in ("style", "wish", "avoid")}, "route": {"id": r["id"], "name": r["name"]},
            "routes": [{"id": x["id"], "name": x["name"], "scene": next((s["name"] for s in pr.data["scenes"] if s["id"] == x["scene"]), ""), "shots": len(x["ids"]), "without_version": sum(not pr.data["shots"][i]["takes"] for i in x["ids"])} for x in pr.data["routes"]], "shots": out,
            "characters": [{"id": c["id"], "name": c["name"], "kind": c.get("kind") or "character", "desc": c.get("desc", ""), "refs": c.get("refs"), "views": sorted(c.get("looks") or {}), "voice": c.get("voice_id") or ("recording" if c.get("voice") else "")} for c in pr.data["characters"]], "sounds": r.get("sounds") or [],
            "films": [{k: f[k] for k in ("id", "name", "kind", "song", "route")} for f in pr.data.get("films") or []],
            "places_3d": [{"id": s["id"], "name": s["name"], "character": next((c["name"] for c in pr.data["characters"] if c.get("set") == s["id"]), ""), "sides": [v["name"] for v in s["views"]], "wanted": s["said"], "things": [t["id"] for t in s["spec"].get("things") or []], "pictures": [v["file"] for v in s["views"]]} for s in pr.data.get("sets") or []]}


def _assets(d: Desk, a: dict) -> list:
    pr, _ = d.data(a)
    q = str(a.get("query") or "").lower()
    return [{k: x.get(k) for k in ("id", "name", "file", "kind", "duration", "size")} for x in reversed(pr.data["assets"]) if (not a.get("kind") or x["kind"] == a["kind"]) and q in x["name"].lower()][:int(a.get("limit") or 60)]


def _jobs(d: Desk, a: dict) -> list:
    return [{k: j[k] for k in ("id", "kind", "title", "status", "progress", "stage", "error", "output")} for j in d.call("GET", "/api/jobs")[-int(a.get("limit") or 20):]]


def _models(d: Desk, a: dict) -> Any:
    got = d.call("GET", "/api/models")
    kind = str(a.get("kind") or "")
    return [m["name"] for m in got.get(kind, [])] if kind else {k: len(v) for k, v in got.items()}


def frames(d: Desk, a: dict) -> list[bytes]:
    """JPEGs of a picture, or of moments of a video spread over its length."""
    pr, r = d.data(a)
    if a.get("file"):
        path = pr.abs(str(a["file"]))
    else:
        t = R.take_of(pr.data, r, d.shot(a))
        if t is None:
            raise ToolError("this shot has no version yet")
        path = pr.abs(t["file"])
    if not path.is_file():
        raise ToolError("no such file")
    n = 1 if kind_of(path) == "image" else max(1, min(9, int(a.get("count") or 4)))
    length = 0.0 if n == 1 and kind_of(path) == "image" else float(d.call("GET", f"/api/files/info?path={urllib.parse.quote(str(path))}").get("duration") or 0)
    out = []
    for i in range(n):
        at = [] if not length else ["-ss", f"{length * (i + .5) / n:.3f}"]
        got = subprocess.run([d.ffmpeg(), "-v", "error", *at, "-i", str(path), "-frames:v", "1", "-vf", "scale='min(768,iw)':-2", "-f", "mjpeg", "-"], capture_output=True, timeout=60, creationflags=NO_WINDOW).stdout
        if got:
            out.append(got)
    return out


def _add_shots(d: Desk, a: dict) -> Any:
    shots = [{"title": str(x.get("name") or x.get("title") or ""), "prompt": str(x.get("prompt") or ""), "seconds": float(x.get("seconds") or 5), "join": "continue" if x.get("continues") else "cut"} for x in a["shots"] if isinstance(x, dict)]
    made = d.op(a, "apply_script", shots=shots, look=str(a.get("look") or ""), after=d.shot(a, "after") if a.get("after") else "", like=d.shot(a, "like") if a.get("like") else "")
    if a.get("settings"):
        for sid in made:
            d.op(a, "update_shot", id=sid, params=dict(a["settings"]))
    return {"shots": made}


def _update_shot(d: Desk, a: dict) -> str:
    d.op(a, "update_shot", id=d.shot(a), route=d.data(a)[1]["id"], **({"name": str(a["name"])} if a.get("name") else {}), params={**(a.get("settings") or {}), **({"prompt": str(a["prompt"])} if a.get("prompt") else {}),
                                                                                                             **({"seconds": float(a["seconds"])} if a.get("seconds") else {})})
    return "done"


def _order(d: Desk, a: dict) -> str:
    ids = _these(d, a)
    route = d.data(a)[1]
    d.op(a, "update_route", id=route["id"], ids=ids + [x for x in route["ids"] if x not in ids])
    return "done"


def _notes(d: Desk, a: dict) -> Any:
    route = d.data(a)[1]
    return [{**{k: x.get(k) for k in ("id", "shot", "take", "frame", "box", "text")}, "done": bool(x.get("done"))} for x in route.get("notes") or [] if a.get("all") or not x.get("done")]


def _note_done(d: Desk, a: dict) -> str:
    route = d.data(a)[1]
    if not any(x["id"] == a["note"] for x in route.get("notes") or []):
        raise ToolError("no such note")
    d.op(a, "update_route", id=route["id"], notes=[{**x, "done": True} if x["id"] == a["note"] else x for x in route["notes"]])
    return "done"


def _join(d: Desk, a: dict) -> str:
    d.op(a, "set_join", route=d.data(a)[1]["id"], shot=d.shot(a), head=int(a.get("frames", 22)) if a.get("continues", True) else 0)
    return "done"


def _these(d: Desk, a: dict) -> list[str]:
    return [d.shot({**a, "shot": x}) for x in a["shots"]]


def _guide(d: Desk, a: dict) -> str:
    try:
        return G.guide(str(a["topic"]))
    except LookupError as e:
        raise ToolError(str(e)) from None


def _render(d: Desk, a: dict) -> Any:
    route = d.data(a)[1]
    body = {"stage": a.get("stage") if a.get("stage") in ("draft", "final") else "draft", "confirmed": True}
    if a.get("scale"):
        body["scale"] = max(.25, min(1.0, float(a["scale"])))
    if a.get("shots"):
        body["shots"] = _these(d, a)
        body["which"] = "shots"
    else:
        body["which"] = "all" if a.get("all") else "missing"
    if a.get("music"):
        body["score"] = {}
    if a.get("voices_first"):
        body["which"] = "stale" if body["which"] == "missing" else body["which"]
        got = d.call("POST", f"/api/projects/{d.pid(a)}/routes/{route['id']}/voices", {"shots": body.get("shots"), "again": bool(a.get("all")), "render": body})
        return {"jobs": [j["id"] for j in got]}
    return {"jobs": d.call("POST", f"/api/projects/{d.pid(a)}/routes/{route['id']}/render", body)["ids"]}


def _score(d: Desk, a: dict) -> Any:
    body = {"style": a.get("style") or "", "wish": a.get("wish") or "", "duck": a.get("quiet_for_lines", True), "volume": float(a.get("volume") or .6), "params": a.get("settings") or {}}
    return {"jobs": [d.call("POST", f"/api/projects/{d.pid(a)}/routes/{d.data(a)[1]['id']}/score", body)["id"]]}


def _scene_settings(d: Desk, a: dict) -> str:
    pr, r = d.data(a)
    if len(pr.data["scenes"]) == 1:                     # one scene: that is the project
        d.op(a, "set_defaults", params=dict(a["settings"]), follow=True)
    else:
        d.op(a, "update_scene", id=r["scene"], settings={"params": dict(a["settings"])}, follow=True)
    return "done"


def _pictures(d: Desk, a: dict) -> Any:
    params = {**(a.get("settings") or {}), "prompt": a["prompt"], "batch_count": int(a.get("count") or 1), "ref_images": [str(x) for x in a.get("refs") or []]}
    return {"jobs": [j["id"] for j in d.call("POST", f"/api/projects/{d.pid(a)}/images/render", {"params": params})]}


def _song(d: Desk, a: dict) -> Any:
    return {"jobs": [j["id"] for j in d.call("POST", f"/api/projects/{d.pid(a)}/audio/music", {"params": {**(a.get("settings") or {}), "prompt": a["style"], "lyrics": a.get("lyrics") or "", "duration": float(a.get("seconds") or 0)}})]}


def _speech(d: Desk, a: dict) -> Any:
    return {"jobs": [j["id"] for j in d.call("POST", f"/api/projects/{d.pid(a)}/audio/speak", {"params": {"text": a["text"], "voice": a["voice"]}})]}


def _person(d: Desk, a: dict) -> dict:
    pr, _ = d.data(a)
    want = str(a["character"]).lstrip("@")
    c = next((x for x in pr.data["characters"] if want in (x["id"], x["name"])), None)
    if c is None:
        raise ToolError(f"no character {want}; there are: {', '.join(x['name'] for x in pr.data['characters']) or 'none'}")
    return c


def _character_fields(a: dict) -> dict:
    out = {k: a[k] for k in ("kind", "desc", "style", "line") if a.get(k)}
    return out | ({"voice_say": a["voice"]} if a.get("voice") else {}) | ({"refs": [str(x) for x in a["refs"]]} if a.get("refs") else {})


def _last_picture(pr: Any) -> dict:
    """The settings of the project's last picture, for the next ones to look the same."""
    return next((x["params"] for x in reversed(pr.data["assets"]) if x["kind"] == "image" and (x.get("params") or {}).get("checkpoint")), {})


def _stills(d: Desk, a: dict) -> Any:
    pr, r = d.data(a)
    body = {"image": {**_last_picture(pr), **(a.get("settings") or {})}, "use": bool(a.get("use")), "count": int(a.get("count") or 1)}
    if a.get("shots"):
        body["shots"] = _these(d, a)
    return {"jobs": d.call("POST", f"/api/projects/{pr.id}/routes/{r['id']}/boards", body)["ids"]}


def _use_stills(d: Desk, a: dict) -> str:
    return f"{d.op(a, 'use_boards', route=d.data(a)[1]['id'], shots=_these(d, a) if a.get('shots') else None, on=a.get('on') is not False)} shots"


def _lines(d: Desk, a: dict) -> Any:
    pr, r = d.data(a)
    body = {"shots": _these(d, a)} if a.get("shots") else {}
    return {"jobs": [j["id"] for j in d.call("POST", f"/api/projects/{pr.id}/routes/{r['id']}/voices", {**body, "again": bool(a.get("again"))})]}


def _publishing(d: Desk, a: dict) -> Any:
    pr, r = d.data(a)
    return d.call("POST", f"/api/projects/{pr.id}/routes/{r['id']}/publish/write", {"wish": a.get("wish") or "", "language": a.get("language") or ""})


def _make_character(d: Desk, a: dict) -> Any:
    c, (pr, _) = _person(d, a), d.data(a)
    body = {"views": a.get("views") or [], "voice": bool(a.get("voice")), "image": {**_last_picture(pr), **(a.get("settings") or {})}}
    return {"jobs": [j["id"] for j in d.call("POST", f"/api/projects/{pr.id}/characters/{c['id']}/make", body)]}


def _place(d: Desk, a: dict) -> Any:
    pr, _ = d.data(a)
    want = str(a.get("place") or "").strip()
    known = [c for c in pr.data["characters"] if c.get("kind") == "place"]
    place = next((c for c in known if want.lstrip("@") in (c["id"], c["name"])), None) if want else None
    old = next((s for s in pr.data.get("sets") or [] if want and (place.get("set") == s["id"] if place else want in (s["id"], s["name"]))), None)
    if want and not old and not place:
        raise ToolError(f"no such place: {want}. There is: {', '.join(c['name'] for c in known) or 'none'}")
    at = f"/api/projects/{pr.id}/sets" + (f"/{old['id']}" if old else "")
    if a.get("photos"):
        if not old:
            raise ToolError("photos needs the place they are of")
        return {"jobs": [d.call("POST", f"{at}/photos", {})["id"]], "place": old["id"]}
    body = {"say": str(a.get("say") or "")}
    if not old:
        body["picture"] = str(a.get("picture") or next(iter((place or {}).get("refs") or []), ""))
        if place:
            body |= {"place": place["id"], "name": place["name"], "say": body["say"] or place["desc"]}
    got = d.call("POST", f"{at}/change" if old else at, body)
    return {"jobs": [got["job"]["id"]], "place": got["set"]}


def _stage(film: bool) -> Callable:
    def go(d: Desk, a: dict) -> Any:
        return d.call("POST", f"/api/projects/{d.pid(a)}/stage/ask", {"shot": d.shot(a), "wish": str(a.get("say") or ""), "layout": str(a.get("layout") or ""), "film": film})
    return go


def _dialogue(d: Desk, a: dict) -> Any:
    return {"jobs": [j["id"] for j in d.call("POST", f"/api/projects/{d.pid(a)}/audio/speak", {"params": {"text": a["lines"], "voice": a.get("voice") or "", "dialogue": True, "cast": a.get("cast") or {}}})]}


def _film(d: Desk, a: dict) -> Any:
    fields = {k: a[k] for k in ("kind", "name", "song", "narration", "narration_text", "voice", "idea", "lyrics", "looks", "cast", "refs", "min", "max", "seconds", "settings") if a.get(k) not in (None, "")}
    if "music" in a:
        fields["score"] = {} if a["music"] else None
    fid = str(a.get("film") or "") or d.op(a, "add_film", **fields)
    if a.get("film") and fields:
        d.op(a, "update_film", id=fid, **fields)
    got = d.call("POST", f"/api/projects/{d.pid(a)}/films/{fid}/run", {"steps": a.get("steps") or ["listen", "direct"], "image": a.get("image_settings") or {}})
    return {"film": fid, "jobs": [got["job"]["id"]] if got.get("job") else []}


def _export(d: Desk, a: dict) -> Any:
    if not Path(str(a["path"])).is_absolute():
        raise ToolError("path must be a full path")
    got = d.call("POST", f"/api/projects/{d.pid(a)}/routes/{d.data(a)[1]['id']}/film", {"dst": str(a["path"]), "gaps": bool(a.get("stills")), "loudness": a.get("loudness") or 0, "size": a.get("size") or "", "fit": a.get("fit") or "", "kit": bool(a.get("kit")), **({"captions": {"how": a["subtitles"], "names": bool(a.get("names")), "lang": a.get("language") or "", "both": bool(a.get("bilingual"))}} if a.get("subtitles") else {})})
    return {"jobs": [got["job"]["id"]] if got.get("job") else [], "path": got["path"]}


def _upload(d: Desk, a: dict) -> Any:
    raw = base64.b64decode(str(a["data"]), validate=True)
    if len(raw) > 256 << 20:
        raise ToolError("too large")
    pid = d.pid(a)
    pr = d.projects.get(pid)
    name = Path(str(a["name"])).name
    if kind_of(name) not in ("image", "video", "audio"):
        raise ToolError("not a picture, video or sound")
    tmp = pr.folder / f"in_{time.time_ns()}{Path(name).suffix}"
    tmp.write_bytes(raw)
    try:
        got = d.call("POST", f"/api/projects/{pid}/import", {"paths": [str(tmp)]})
        d.op(a, "update_asset", id=got[0]["id"], name=Path(name).stem)
        return {"file": got[0]["file"]}
    finally:
        tmp.unlink(missing_ok=True)


P = {"project": ("string", "project id or name; default: the scratch project")}
PERSON = {"kind": ("string", "empty: a character | place | prop: an object"), "desc": ("string", "looks and clothes, or what the place or object looks like; English, one noun phrase"), "style": ("string", "how its pictures look"), "voice": ("string", "how the voice sounds, English"),
          "line": ("string", "a sentence it says, for the voice sample"), "refs": ("list[string]", "files of pictures")}
S = {**P, "route": ("string", "route id; default: the current one")}
TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("read_guide", "read", "How to do things well here. Read the topic of your task before you start: start (first of all) | planning | shots | characters | joining | script | recipes | checking | music-film | pictures | sound. For questions about the program and its buttons the user manual: manual/README lists its pages, in English manual/en/README.",
         _guide, {"topic": ("string!", "")}),
    Tool("propose_plan", "plan", "Shows the user a plan with the buttons \"do it\" and \"change it\", and waits. Nothing is done by it.", lambda d, a: "shown", {"plan": ("string!", "what would be made or changed, in the user's language, plain text with line breaks; what you made up is marked")}),
    Tool("list_projects", "read", "All projects.", lambda d, a: [{k: p.get(k) for k in ("id", "name", "shots", "updated")} for p in d.projects.list()]),
    Tool("get_project", "read", "A project's shots in order (prompt, length, state: none | ok | changed | chain | cast: someone or something it names was changed), style, wish and avoid (hold for every prompt you write), characters, sounds, films.", _project, S),
    Tool("get_shot", "read", "All settings of one shot.", lambda d, a: _short(R.params_of(d.data(a)[0].data, d.data(a)[1], d.shot(a))), {**S, "shot": ("string!", "id, name or number")}),
    Tool("list_assets", "read", "Imported and generated files of a project; `file` is what other tools take.", _assets, {**P, "kind": ("string", "image | video | audio"), "query": ("string", "part of the name"), "limit": ("integer", "")}),
    Tool("list_models", "read", "Model files of a kind: checkpoint, lora, text_encoder, vae, latent_upscaler, controlnet, refmod, dial.", _models, {"kind": ("string", "")}),
    Tool("list_recipes", "read", "Saved settings, to pass on as `settings`.", lambda d, a: [{"name": r["name"], "kind": r.get("kind"), "settings": _short(r["fields"])} for r in d.call("GET", "/api/recipes")]),
    Tool("list_voices", "read", "Voices for speech.", lambda d, a: d.call("GET", "/api/voices")),
    Tool("list_jobs", "read", "The newest jobs and how far they are.", _jobs, {"limit": ("integer", "")}),
    Tool("look", "read", "Shows a picture, or moments of a video, of a shot or a file.", frames, {**S, "shot": ("string", "id, name or number"), "file": ("string", "instead of a shot"), "count": ("integer", "moments of a video, up to 9")}),
    Tool("list_notes", "read", "What the user marked on single frames: shot, version, frame (24 per second), box [x, y, w, h] 0..1, text.", _notes, {**S, "all": ("boolean", "done ones too")}),
    Tool("check_film", "read", "Places worth a second look: still, black, soft, cut inside a shot, drift, seams that jump. a, b: frames of the version.",
         lambda d, a: d.call("GET", f"/api/projects/{d.pid(a)}/routes/{d.data(a)[1]['id']}/checks"), S),
    Tool("finish_note", "edit", "Marks a note as done.", _note_done, {**S, "note": ("string!", "id")}),
    Tool("create_project", "edit", "A new project.", lambda d, a: {"id": d.call("POST", "/api/projects", {"name": a["name"]})["id"]}, {"name": ("string!", "")}),
    Tool("import_files", "edit", "Files of this computer into the project.", lambda d, a: [{"file": x["file"], "name": x["name"]} for x in d.call("POST", f"/api/projects/{d.pid(a)}/import", {"paths": a["paths"]})],
         {**P, "paths": ("list[string]!", "full paths")}),
    Tool("upload", "edit", "A file sent along (base64) into the project.", _upload, {**P, "name": ("string!", "file name with extension"), "data": ("string!", "base64")}),
    Tool("add_shots", "edit", "New shots, one after another. The prompt is what the video model reads: English, what is seen and heard, one continuous take.", _add_shots,
         {**S, "shots": ("list!", "[{name, prompt, seconds, continues: true to go on from the shot before without a cut}]"), "look": ("string", "look shared by all, written once"), "after": ("string", "shot they follow"),
          "like": ("string", "shot whose model, size and sampling they take"), "settings": ("object", "other settings for all, names as in get_shot")}),
    Tool("update_shot", "edit", "Changes a shot. ref_items in settings are its references, <Picture 1> in the prompt is the first picture.", _update_shot,
         {**S, "shot": ("string!", "id, name or number"), "name": ("string", ""), "prompt": ("string", "the whole new prompt"), "seconds": ("number", ""), "settings": ("object", "names as in get_shot")}),
    Tool("delete_shot", "edit", "Moves a shot to the project's trash.", lambda d, a: d.op(a, "delete_shot", id=d.shot(a)) or "done", {**S, "shot": ("string!", "")}),
    Tool("order_shots", "edit", "New order.", _order, {**S, "shots": ("list[string]!", "in the wanted order")}),
    Tool("join_shot", "edit", "Whether a shot goes on from the one before.", _join, {**S, "shot": ("string!", ""), "continues": ("boolean", ""), "frames": ("integer", "5, 22, 39 or 56")}),
    Tool("set_look", "edit", "What the whole project wants of its shots: work it into every prompt you write, it is not added by itself.", lambda d, a: d.op(a, "set_defaults", **{k: str(a[n]) for n, k in (("look", "style"), ("wish", "wish"), ("avoid", "avoid")) if n in a}) or "done",
         {**P, "look": ("string", "visual style"), "wish": ("string", "what else every shot should have"), "avoid": ("string", "what must not be seen or heard")}),
    Tool("set_scene_settings", "edit", "Model, size and sampling for all shots of the scene, now and later; e.g. the settings of a recipe.", _scene_settings, {**S, "settings": ("object!", "names as in get_shot; replaces the ones there")}),
    Tool("add_character", "edit", "Someone, a place or an object that can be named in prompts as @name; it then looks the same in every shot.", lambda d, a: {"id": d.op(a, "add_character", name=a["name"], **_character_fields(a))},
         {**P, "name": ("string!", ""), **PERSON}),
    Tool("update_character", "edit", "Changes a character; every shot that names it follows.", lambda d, a: d.op(a, "update_character", id=_person(d, a)["id"], **({"name": a["name"]} if a.get("name") else {}), **_character_fields(a)) or "done",
         {**P, "character": ("string!", "name or id"), "name": ("string", "new name"), **PERSON}),
    Tool("make_character", "heavy", "Draws a character from its description and designs its voice; the results become its references by themselves.", _make_character,
         {**P, "character": ("string!", "name or id"), "views": ("list[string]", "four: head and three full figures in one picture, what a render needs | face | body | sheet | moods; a place: wide | reverse; a prop: item | angles"), "voice": ("boolean", "needs its voice and line"), "settings": ("object", "picture settings; without: those of the project's last picture")}),
    Tool("build_place", "heavy", "Builds a place in 3D with real furniture and light, out of a description or a picture, and takes pictures of it from several sides; or changes one that is there. It looks the same from every camera. Needs Blender.", _place,
         {**S, "say": ("string", "what the place is like, or what is to change"), "place": ("string", "a place that is there, by name or id: one that is only a picture so far gets its 3D form, one that has it is changed"), "picture": ("string", "a picture of the project that shows the place"), "photos": ("boolean", "only take large pictures of one that is there, for use as references")}),
    Tool("stage_shot", "edit", "Stages a shot in 3D, in the place its prompt names: who walks where and does what, and what the camera does. Say it in one or two plain sentences; say it again to change it. For moves of people or camera that words alone do not get right. Returns what was staged and what may be wrong. The program's window has to be open with the project.", _stage(False),
         {**S, "shot": ("string!", "id, name or number"), "say": ("string", "what happens and how it is filmed, or what is to change; empty: what the shot's prompt says"), "layout": ("string", "only for a place that is a picture so far: room | bedroom | office | classroom | cafe | corridor | alley | street | stall | empty, whichever is nearest")}),
    Tool("film_stage", "heavy", "Films the staged performance of a shot and gives it to the shot as its guide, with the explanation in its prompt; of several cameras each gets a shot of its own after it. If something else is staged than the shot's own words tell, change those with update_shot first, or the two contradict each other. Look at what stage_shot returned first. Renders no shot.", _stage(True),
         {**S, "shot": ("string!", "id, name or number")}),
    Tool("render_shots", "heavy", "Renders shots: the ones named, or those without a fitting version.", _render, {**S, "shots": ("list[string]", ""), "all": ("boolean", "every shot again"), "stage": ("string", "draft | final"), "scale": ("number", "smaller than the shot is set, for drafts: 0.5 is half as wide and high"),
         "voices_first": ("boolean", "the characters' lines are spoken in their own voices first and drive the shots"), "music": ("boolean", "afterwards an instrumental for the whole film, on its music track")}),
    Tool("draw_stills", "heavy", "One picture of each shot's opening, far quicker than video: to judge framing and looks before rendering. Without shots: those that have none yet.", _stills,
         {**S, "shots": ("list[string]", ""), "use": ("boolean", "each becomes its shot's first frame when drawn"), "count": ("integer", "pictures for each shot"), "settings": ("object", "picture settings; without: those of the project's last picture")}),
    Tool("use_stills", "edit", "The stills become the first frames of their shots.", _use_stills, {**S, "shots": ("list[string]", "without: all that have one"), "on": ("boolean", "false takes them out again")}),
    Tool("record_lines", "heavy", "The characters speak their lines; each recording drives its shot. Renders nothing.", _lines, {**S, "shots": ("list[string]", ""), "again": ("boolean", "also shots that have a recording")}),
    Tool("write_publishing", "edit", "Titles, description, tags and a cover prompt for the film; they stay with the route.", _publishing, {**S, "wish": ("string", "platform, tone"), "language": ("string", "")}),
    Tool("score_film", "heavy", "An instrumental as long as the film, on its music track. Without style it is written from the shots.", _score,
         {**S, "style": ("string", "genre, instruments, tempo, how it develops"), "wish": ("string", "what the music should be like, when style is left out"), "quiet_for_lines": ("boolean", "steps back while someone speaks; default true"), "volume": ("number", "0..1, default 0.6"), "settings": ("object", "")}),
    Tool("make_pictures", "heavy", "Pictures from a prompt.", _pictures, {**P, "prompt": ("string!", ""), "count": ("integer", ""), "refs": ("list[string]", "files"), "settings": ("object", "checkpoint (needed), size, steps ... as in a picture recipe")}),
    Tool("make_song", "heavy", "A song.", _song, {**P, "style": ("string!", "genre, instruments, voice, tempo"), "lyrics": ("string", "with [Verse], [Chorus] ..."), "seconds": ("number", ""), "settings": ("object", "")}),
    Tool("make_dialogue", "heavy", "A dialogue in one recording, every character in its own voice.", _dialogue,
         {**P, "lines": ("string!", "one per line, `name: words` or `name (manner): words`"), "voice": ("string", "id from list_voices, for those without a voice of their own"), "cast": ("object", "name -> voice id, instead of the character's own")}),
    Tool("make_speech", "heavy", "A text read by a voice.", _speech, {**P, "text": ("string!", ""), "voice": ("string!", "id from list_voices")}),
    Tool("make_film", "heavy", "A music video or short film: times the song, writes the shots, renders.", _film,
         {**P, "film": ("string", "id of one that is there, to go on"), "kind": ("string", "lipsync | mood | story"), "name": ("string", ""), "song": ("string", "file"), "narration": ("string", "file, story only"), "narration_text": ("string", "story only: what a narrator says, spoken by `voice`"), "voice": ("string", "id from list_voices, or a character's voice_id"), "seconds": ("number", "story only: length of the whole film, none = automatic"), "music": ("boolean", "story without a song: music is written once the shots are there"), "idea": ("string", "idea or story"),
          "lyrics": ("string", ""), "looks": ("string", "the singer, English"), "cast": ("list[string]", "character ids, places and objects too"), "refs": ("list[string]", "files"), "min": ("number", "shortest shot"), "max": ("number", "longest shot"),
          "settings": ("object", "video settings; a new film has the project's own"), "image_settings": ("object", "for pictures of the places (checkpoint needed)"), "steps": ("list[string]", "listen, direct, pictures, render")}),
    Tool("export_film", "heavy", "The route as one video file, or with a path ending in .xml as a timeline for Premiere Pro and DaVinci Resolve with the shots in a folder next to it.", _export, {**S, "path": ("string!", "full path, .mp4 or .xml"), "subtitles": ("string", "srt | burn | both"), "names": ("boolean", "subtitles with who speaks"),
         "language": ("string", "subtitles translated into, e.g. en"), "bilingual": ("boolean", "the translation under the original"), "size": ("string", "WxH, e.g. 1080x1920 for a phone; none = as rendered"), "fit": ("string", "with a size of another shape: none = cut to fill | blur | pad"), "loudness": ("number", "LUFS the whole film is brought to, -14 for online video; none = as it is"), "stills": ("boolean", "shots without a version are shown as their still: an animatic"), "kit": ("boolean", "titles, description, tags and cover next to it")}),
    Tool("cancel_job", "edit", "Stops a job.", lambda d, a: d.call("DELETE", f"/api/jobs/{a['job']}") and "done", {"job": ("string!", "")}),
)}
