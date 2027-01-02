"""Finely made places ("sets"): built in the background by Blender from a list, changed in words, photographed, and filmed.

Nothing here knows a page. A set belongs to the project; the 3D stage, the characters page, the assistant and other programs can all ask for the same four things:
make, change, photos, walk. Each is a job in the queue. The list itself is set3d/spec.py; a build lies in <project>/sets/<id>/<mark of its list>/,
so going back a step finds the earlier one still there."""
from __future__ import annotations

import copy
import json
import re
import secrets
import shutil
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException

from . import library as LIB
from .api_storyboard import plain_errors
from .audio.programs import EngineError
from .downloads import Stopped
from .jobs import Canceled, Job, JobQueue
from .media_tools import run_ffmpeg
from .projects import ProjectError, ProjectStore, slug
from .render_jobs import CannotRender, NotReady, Renderer
from .set3d import blender as BL, real as RL, spec as SP
from .set3d.library import Library, load_things
from .writer import set3d as W

LOOK, DRAFT = (768, 432), 40                            # the pictures one decides by: a few seconds each
PHOTO, FINE = (1344, 768), 160                          # the pictures a shot is given
MODELS = {".blend", ".glb", ".gltf", ".fbx", ".obj"}      # what can be brought along instead of a list
FILM = 32                                               # samples for a frame of a walk
BUILT = 5                                               # goes up when the script makes its files differently: older ones are built again
WHOLE = 2                                               # older builds of a set that keep their Blender file; the others keep what the page shows


def add_set_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, *, settings: Callable[[], Any], data_dir: Path) -> None:
    lib = Library(data_dir.resolve().parent / "assets3d")
    shapes = load_things()

    def exe() -> str:
        x = settings().blender
        if not x or not Path(x).is_file():
            raise CannotRender("no_blender")
        return x

    def cleaned(raw: dict) -> tuple[dict, list[dict]]:
        c = SP.Cleaner(lib.known, lib.metres, shapes)
        try:
            return c.all(raw), c.notes
        except SP.SpecError as e:
            raise CannotRender(str(e)) from None

    def blender(job: Job, report: Callable, out: Path, a: float, b: float, **what) -> dict:
        """One run of Blender; its progress fills a..b of the job's."""
        heard = BL.Heard(lambda p, stage: report(a + (b - a) * p, stage))
        out.mkdir(parents=True, exist_ok=True)
        f = BL.write_job(out / "job.json", library=str(lib.folder), out=str(out), gpu=BL.card(settings().gpu_device), **what)
        code = queue.run_command(job, BL.command(exe(), f), on_line=heard.line)
        if job.status == "canceled":
            raise Canceled
        f.unlink(missing_ok=True)
        if code or not heard.done:
            raise EngineError(f"blender_failed:{heard.error or code}")
        return heard.said

    def fetch(job: Job, report: Callable, spec: dict, a: float, b: float) -> list[dict]:
        miss = lib.missing(SP.needs(spec))
        if not miss:
            return []
        def told(p: float, text: str) -> None:
            job.step = text                                # how much of how much: the first place of a kind fetches a few hundred MB
            report(a + (b - a) * p, "fetch")
        try:
            bad = lib.fetch(miss, told, lambda: job.status == "canceled")
        except Stopped:
            raise Canceled from None
        finally:
            job.step = ""
        return [{"what": "gone", "a": k} for k in bad]

    def home(pid: str, sid: str, mark: str) -> Path:
        if not re.fullmatch(r"s3[0-9a-f]{4,16}", sid):           # it may have been undone meanwhile, but it has to be one of ours
            raise CannotRender(f"no such set: {sid}")
        return projects.get(pid).folder / "sets" / sid / mark

    def mine(pid: str, sid: str) -> list[dict]:
        """The cameras the user put there, as they are by now."""
        return copy.deepcopy(next((x.get("cams") or [] for x in projects.get(pid).data.get("sets") or [] if x["id"] == sid), []))

    def build(job: Job, report: Callable, pid: str, sid: str, spec: dict, a: float, b: float, *, whole: bool) -> tuple[Path, dict]:
        """The set of this list: its file, draft pictures, the plan, and (whole) the copy for the window."""
        mid = a + (b - a) * .3
        gone = fetch(job, report, spec, a, mid)
        out = home(pid, sid, SP.mark(spec))
        cams = mine(pid, sid)
        said = blender(job, report, out, mid, b, cams=cams, do=["build", "views", *(["glb"] if whole else [])], spec=spec, base=str(out.parent / "source.blend") if spec.get("file") else "", size=LOOK, samples=DRAFT, plan=bool(spec.get("room")))
        old = out / "photo" / "made"
        if (out / "photo").is_dir() and not (old.is_file() and old.read_text(encoding="utf-8") == str(BUILT)):       # of a script that made it look different
            shutil.rmtree(out / "photo", ignore_errors=True)
        said["views"] = [*(v for v in said.get("views") or [] if v["name"] not in {c["name"] for c in cams}), *cams]
        said["notes"] = [*gone, *(said.get("notes") or [])]
        return out, said

    def pictures(out: Path, said: dict) -> list[Path]:
        return [p for p in [out / "plan.png", *(out / f"{v['name'].replace(' ', '_')}.png" for v in said.get("views") or [])] if p.is_file()]

    def tidy(pid: str, out: Path) -> None:
        """Builds no step back leads to any more go; older ones that it does lead to give up their largest file, which can be built again."""
        pr = projects.get(pid)
        with pr.lock:
            known = [json.dumps(pr.data, ensure_ascii=False), *pr.undo, *pr.redo]
        old = sorted((d for d in out.parent.iterdir() if d.is_dir() and d != out and re.fullmatch(r"[0-9a-f]{12}", d.name)), key=lambda d: d.stat().st_mtime, reverse=True)
        for n, d in enumerate(old):
            if not any(d.name in x for x in known):
                shutil.rmtree(d, ignore_errors=True)
            elif n >= WHOLE:
                (d / "set.blend").unlink(missing_ok=True)

    def made_with() -> str:
        return f"{BUILT} {lib.folder}"

    def store(pid: str, s: dict, spec: dict, out: Path, said: dict, notes: list[dict], more: dict, place: str = "") -> None:
        """place: the one it was asked for. When that was deleted meanwhile, nobody wants it any more."""
        pr = projects.get(pid)
        rel = pr.rel
        if place and not any(c["id"] == place for c in pr.data["characters"]):
            return
        if "names" in more:                                          # what the user called a side stays, also when that was during the build
            now = next((x for x in pr.data.get("sets") or [] if x["id"] == s["id"]), s)
            more = {**more, "names": {**more["names"], **sides(now.get("names"), said["views"])}}
        real = lambda f: {"real": rel(x)} if (x := f.parent / "real" / f.name).is_file() else {}      # noqa: E731
        now = {c["name"] for c in mine(pid, s["id"])} | {v["name"] for v in said["views"] if not v["name"].startswith("photo ")}       # one may have been thrown away meanwhile
        views = [{**v, "file": rel(f), **real(f)} for v in said["views"] if v["name"] in now and (f := out / f"{v['name'].replace(' ', '_')}.png").is_file()]
        projects.apply(pid, "store_set", {"set": s, "place": place, "spec": spec, "built": out.name, "views": views, "plan": rel(out / "plan.png") if (out / "plan.png").is_file() else "", "glb": rel(out / "set.glb"),
                                           "blend": rel(out / "set.blend"), "things": said.get("things") or {}, "box": said.get("box") or [], "source": rel(out.parent / "source.blend") if spec.get("file") else "", "notes": [*notes, *said["notes"]], **more})
        tidy(pid, out)

    def ready(job: Job, report: Callable, pid: str, sid: str, a: float, b: float) -> Path:
        """Its file as it stands now; built again when it is gone or the things it uses have moved."""
        s = projects.get(pid).set3d(sid)
        if not s["spec"]:
            raise CannotRender("set_empty")
        if s["spec"].get("file") and not (home(pid, sid, "0" * 12).parent / "source.blend").is_file():
            raise CannotRender("set_source")
        f = projects.get(pid).abs(s["blend"]) if s["blend"] else None
        if f and f.is_file() and not lib.missing(SP.needs(s["spec"])) and (f.parent / "from").is_file() and (f.parent / "from").read_text(encoding="utf-8") == made_with():
            return f
        out, said = build(job, report, pid, sid, s["spec"], a, b, whole=True)
        (out / "from").write_text(made_with(), encoding="utf-8")
        store(pid, s, s["spec"], out, said, [], {})
        return out / "set.blend"

    def sides(raw: Any, views: list[dict]) -> dict:
        """What the sides of it are called, for the ones a model gave a name."""
        have = {v["name"] for v in views}
        return {k: str(v).strip()[:40] for k, v in raw.items() if k in have and str(v or "").strip()} if isinstance(raw, dict) else {}

    def submit(pid: str, sid: str, title: str, work: Callable, meta: dict, remake: Callable[[], Job]) -> Job:
        return Job(kind="tools", title=title[:60], params={}, command=["blender"], env={}, output="", work=work, meta={"project": pid, "set": sid, **meta}, remake=remake)

    def make_job(pid: str, sid: str, body: dict) -> Job:
        """body: {say} what is wanted, or {spec} a whole list, or {change} one; check: look at the result once and correct it."""
        pr = projects.get(pid)
        s = copy.deepcopy(pr.set3d(sid))
        exe()
        say, look = str(body.get("say") or "").strip(), body.get("check", True)
        pic = Path(renderer.absolute(pr)(s["picture"])) if s["picture"] else None

        def work(job: Job, report: Callable) -> None:
            report(.01, "writing" if say or pic and not s["spec"] else "room")
            told = lib.told(here_only=bool(body.get("here_only"))) if say or pic and not s["spec"] else ""
            now = next((x for x in projects.get(pid).data.get("sets") or [] if x["id"] == sid), s)
            if isinstance(body.get("spec"), dict):
                raw = body["spec"]
            elif isinstance(body.get("change"), dict):
                raw = SP.change(now["spec"], body["change"])
            elif now["spec"] and say:
                seen = [p for v in [{"file": now["plan"]}, *now["views"]] if v["file"] and (p := pr.abs(v["file"])).is_file()][:5]
                raw = SP.change(now["spec"], W.rewrite(now["spec"], W.standing(say, body.get("at")), shapes, told, seen))
            elif say or pic:
                raw = W.write(say, pic if pic and pic.is_file() else None, shapes, told)
            else:
                raw = now["spec"]
            if job.status == "canceled":
                raise Canceled
            spec, notes = cleaned(raw)
            twice = bool(say) and look
            out, said = build(job, report, pid, sid, spec, .12, .5 if twice else .98, whole=not twice)
            names: Any = {}
            if twice:
                report(.52, "looking")
                try:                                      # a model without eyes, or one that answers oddly: the first one stands
                    c = W.check(spec, say, said["notes"], shapes, told, pictures(out, said)[:6])
                    names = c.pop("names", {}) if isinstance(c, dict) else {}
                    if SP.says(c):
                        spec, notes = cleaned(SP.change(spec, c))
                except (HTTPException, CannotRender, SP.SpecError):
                    pass
                if job.status == "canceled":
                    raise Canceled
                out, said = build(job, report, pid, sid, spec, .62, .98, whole=True)
            (out / "from").write_text(made_with(), encoding="utf-8")
            name = now["name"] or spec["name"]
            store(pid, s, spec, out, said, notes, {"name": name, "names": sides(names, said["views"]), **({"said": [*now["said"], say][-30:]} if say else {})}, str(body.get("place") or ""))
            job.meta["result"] = {"set": sid}
        return submit(pid, sid, f"搭场景 · {s['name'] or say[:30] or '场景'}", work, {}, lambda: make_job(pid, sid, body))

    def open_job(pid: str, sid: str, path: str, place: str = "") -> Job:
        """A model of the user's own: read once, kept with everything it needs inside the project, then treated like any other set."""
        s, src = copy.deepcopy(projects.get(pid).set3d(sid)), Path(path)
        exe()
        if src.suffix.lower() not in MODELS or not src.is_file():
            raise CannotRender(f"file not found: {path}")

        def work(job: Job, report: Callable) -> None:
            spec, notes = cleaned({"file": True, "name": s["name"]})
            keep = home(pid, sid, "0" * 12).parent
            if not (keep / "source.blend").is_file():
                blender(job, report, keep, .01, .3, do=["take"], source=str(src))
            out, said = build(job, report, pid, sid, spec, .3, .98, whole=True)
            (out / "from").write_text(made_with(), encoding="utf-8")
            store(pid, s, spec, out, said, notes, {}, place)
            job.meta["result"] = {"set": sid}
        return submit(pid, sid, f"导入场景 · {s['name']}", work, {}, lambda: open_job(pid, sid, path, place))

    @app.post("/api/projects/{pid}/sets/open")
    def open_set(pid: str, body: dict):
        """{path: a .blend, .glb, .gltf, .fbx or .obj on this computer, name, place}: the user's own model as a set."""
        with plain_errors():
            src = Path(str(body.get("path") or ""))
            if src.suffix.lower() not in MODELS or not src.is_file():
                raise CannotRender(f"file not found: {src}")
            exe()
            sid = projects.apply(pid, "add_set", {"name": str(body.get("name") or src.stem)[:60], "place": str(body.get("place") or "")})
            return {"set": sid, "job": queue.submit(open_job(pid, sid, str(src), str(body.get("place") or ""))).public()}

    @app.get("/api/sets/ready")
    def sets_ready():
        """Can sets be built here? {blender, version, old}"""
        x = settings().blender
        v = BL.version(x) if x and Path(x).is_file() else None
        return {"blender": x if v else "", "version": ".".join(map(str, v)) if v else "", "old": bool(v and v < BL.OLDEST)}

    @app.post("/api/projects/{pid}/sets")
    def make_set(pid: str, body: dict):
        """{say, picture, name, spec, here_only, check, place: the character it is the 3D form of}: a new set. {set: its id, job}"""
        with plain_errors():
            pic = str(body.get("picture") or "")
            if not (str(body.get("say") or "").strip() or pic or isinstance(body.get("spec"), dict)):
                raise CannotRender("set_say")
            exe()
            if pic and not Path(renderer.absolute(projects.get(pid))(pic)).is_file():
                raise CannotRender(f"file not found: {pic}")
            sid = projects.apply(pid, "add_set", {"name": str(body.get("name") or "").strip(), "picture": pic, "place": str(body.get("place") or "")})
            return {"set": sid, "job": queue.submit(make_job(pid, sid, body)).public()}

    @app.post("/api/projects/{pid}/sets/{sid}/change")
    def change_set(pid: str, sid: str, body: dict):
        """{say} a wish in words, {at: {pos, aim, hit, thing}} where the user stands while saying it, {change} as set3d/spec.py reads it, {spec} a whole new list, or nothing: build it once more."""
        with plain_errors():
            home = next((c["id"] for c in projects.get(pid).data["characters"] if c.get("set") == sid), "")
            return {"set": sid, "job": queue.submit(make_job(pid, sid, {**body, "place": home})).public()}

    def photo_job(pid: str, sid: str, body: dict) -> Job:
        title = projects.get(pid).set3d(sid)["name"]
        exe()

        def work(job: Job, report: Callable) -> None:
            f = ready(job, report, pid, sid, .01, .4)
            s = copy.deepcopy(projects.get(pid).set3d(sid))                 # as it is now: a change may have been before it in the queue
            names = [v["name"] for v in s["views"] if not body.get("views") or v["name"] in body["views"]]
            if not names:
                raise CannotRender("set_no_view")
            tmp, at = data_dir / "tmp" / f"set_{job.id}", f.parent / "photo"
            file = lambda n: at / f"{n.replace(' ', '_')}.png"      # noqa: E731
            try:
                if miss := [n for n in names if not file(n).is_file()]:
                    blender(job, report, tmp, .4, .98, do=["views"], blend=str(f), spec=s["spec"], views=miss, cams=s.get("cams") or [], size=PHOTO, samples=FINE, **{"from": 0})
                    at.mkdir(exist_ok=True)
                    (at / "made").write_text(str(BUILT), encoding="utf-8")
                    for n in miss:
                        if (tmp / file(n).name).is_file():
                            shutil.move(str(tmp / file(n).name), str(file(n)))
                if body.get("quiet"):                                       # only for the shot that waits for them
                    return
                made = []
                for n in names:
                    if file(n).is_file():
                        src = tmp / file(n).name
                        src.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(file(n), src)
                        made.append(keep(pid, src, f"{s['name'] or '场景'} {n}", "image", {"set": {"id": sid, "built": s["built"], "view": n}}, "set"))
                if not made:
                    raise CannotRender("set_no_view")
                job.meta["result"] = {"set": sid, "assets": [a["id"] for a in made]}
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        return submit(pid, sid, f"场景照 · {title or '场景'}", work, {"sides": body.get("views") or [], **({"for_shots": list(body["shots"])} if body.get("shots") else {})}, lambda: photo_job(pid, sid, body))

    def shoot_job(pid: str, sid: str) -> Job:
        """The pictures of the cameras that have none yet, all at once: the one that runs first takes those of the others along."""
        exe()

        def work(job: Job, report: Callable) -> None:
            f = ready(job, report, pid, sid, .01, .3)
            s = copy.deepcopy(projects.get(pid).set3d(sid))
            have = {v["name"] for v in s["views"]}
            if not (miss := [c["name"] for c in s["cams"] if c["name"] not in have]):
                return
            tmp, pr = data_dir / "tmp" / f"set_{job.id}", projects.get(pid)
            try:
                blender(job, report, tmp, .3, .98, do=["views"], blend=str(f), spec=s["spec"], views=miss, cams=s["cams"], size=LOOK, samples=DRAFT, **{"from": 0})
                files = {}
                for n in miss:
                    name = f"{n.replace(' ', '_')}.png"
                    if (tmp / name).is_file():
                        shutil.move(str(tmp / name), str(f.parent / name))
                        files[n] = pr.rel(f.parent / name)
                projects.apply(pid, "set_photos", {"id": sid, "built": f.parent.name, "files": files}, undoable=False)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        return submit(pid, sid, f"拍照 · {projects.get(pid).set3d(sid)['name'] or '场景'}", work, {"shoot": True}, lambda: shoot_job(pid, sid))

    def real_job(pid: str, sid: str, body: dict) -> list[Job]:
        """Chosen sides as photographs of one real place: laid out on one sheet and painted in one go, so that all of them agree."""
        pr = projects.get(pid)
        s, place = copy.deepcopy(pr.set3d(sid)), next((c for c in pr.data["characters"] if c.get("set") == sid), {})
        have = {v["name"]: v for v in s["views"]}
        names = [n for n in body.get("views") or [] if n in have][:RL.MOST]
        image = {k: v for k, v in (body.get("image") or {}).items() if k not in RL.LEAVE}
        if miss := [k for k, ok in (("real_views", names), ("image_model", str(image.get("checkpoint") or "").strip())) if not ok]:
            raise NotReady(missing=miss)
        look = str(body.get("look") if body.get("look") is not None else s.get("look") or "").strip()
        plan, folder = RL.plan([bool(have[n].get("tall")) for n in names]), pr.abs(s["views"][0]["file"]).parent
        large = [folder / "photo" / f"{n.replace(' ', '_')}.png" for n in names]
        before = [photo_job(pid, sid, {"views": gone, "quiet": True})] if (gone := [n for n, f in zip(names, large) if not f.is_file()]) else []
        renderer.tmp.mkdir(parents=True, exist_ok=True)
        sheet = renderer.tmp / f"sheet_{secrets.token_hex(5)}.png"
        run_ffmpeg(RL.sheet(renderer.ffmpeg(), [str(pr.abs(have[n]["file"])) for n in names], plan, str(sheet)), sheet)           # for now from the small ones; drawn again before it is used
        job = renderer.image_job(pid, {"name": f"改成实景 · {s['name'] or '场景'}", "views": True, "params": {**image, "image_submode": "standard", "canvas_path": "", "mask_path": "", "ref_image": "", "prompt": RL.words(plan, look, str(place.get("desc") or ""), RL.named(s["spec"].get("things") or [])),
                                             "ref_images": [str(sheet)], "aspect": "custom", "size": f"{plan['width']}x{plan['height']}", "snapback": "off", "batch_count": 1, "seed": int(body.get("seed") or 0) or RL.SEED}})
        job.pre = [RL.sheet(renderer.ffmpeg(), [str(f) for f in large], plan, str(sheet)), *(job.pre or [])]
        job.temp_files.append(str(sheet))
        job.params["ref_images"] = []
        built = folder.name

        def cut() -> None:
            into = folder / "real"
            into.mkdir(exist_ok=True)
            files = {}
            for n, box in zip(names, plan["boxes"]):
                out = into / f"{n.replace(' ', '_')}.png"
                run_ffmpeg(RL.cut(renderer.ffmpeg(), job.output, box, plan, str(out)), out)
                files[n] = pr.rel(out)
            projects.apply(pid, "set_photos", {"id": sid, "built": built, "files": files, "real": True}, undoable=False)
        job.post = [*(job.post or []), cut]
        job.meta["asset"] |= {"label": "set", "bin": "场景"}
        job.meta |= {"set": sid, "real": names}
        job.remake = lambda: real_job(pid, sid, body)[-1]
        if look != (s.get("look") or ""):
            projects.apply(pid, "update_set", {"id": sid, "look": look}, undoable=False)
        return [*before, job]

    @app.post("/api/projects/{pid}/sets/{sid}/shoot")
    def shoot(pid: str, sid: str, body: dict):
        """{pos, aim, lens, tall, name}: the user's own camera in the set. It is a view like the others from then on, also after changes. {view, job}"""
        with plain_errors():
            exe()
            if not projects.get(pid).set3d(sid)["built"]:
                raise CannotRender("set_empty")
            name = projects.apply(pid, "add_set_cam", {"id": sid, **{k: body[k] for k in ("pos", "aim", "lens", "tall", "name") if k in body}})
            waiting = next((j for j in list(queue.jobs.values()) if j.status == "queued" and j.meta.get("set") == sid and j.meta.get("shoot")), None)
            return {"view": name, "job": (waiting or queue.submit(shoot_job(pid, sid))).public()}

    @app.post("/api/projects/{pid}/sets/{sid}/real")
    def real(pid: str, sid: str, body: dict):
        """{views: names, at most nine, look: how the place looks in words, image: the picture page's settings, seed}: these sides as photographs of one real place."""
        with plain_errors():
            return [queue.submit(j).public() for j in real_job(pid, sid, body)]

    def first(job: Job) -> list[Job]:
        """Before a shot is rendered, or its still drawn: large pictures of the sides it gets, where there are none yet. Without Blender the small ones do."""
        pid, sid, out = str(job.meta.get("project") or ""), str((job.meta.get("board") or {}).get("shot") or job.meta.get("shot") or ""), []
        for s, want in (job.meta.get("sides_of") or {}).items():
            coming = [j for j in list(queue.jobs.values()) if j.status in ("queued", "running") and j.meta.get("set") == s and "for_shots" in j.meta]
            for j in coming:
                j.meta["for_shots"].append(sid)
            if left := [n for n in want if not any(n in j.meta["sides"] for j in coming)]:
                try:
                    x = photo_job(pid, s, {"views": left, "quiet": True, "shots": [sid]})
                except (ProjectError, CannotRender):
                    continue
                x.request = None                                     # asked for by the shot, which asks again after a restart
                out.append(x)
        return out
    queue.prepare = first

    def keep(pid: str, src: Path, name: str, kind: str, params: dict, label: str, more: dict | None = None) -> dict:
        pr = projects.get(pid)
        into = pr.media_dir() / LIB.made_folder(LIB.group_of({"label": label, "source": label, "kind": kind}), projects.english())
        into.mkdir(parents=True, exist_ok=True)
        dest = LIB.free_name(into, f"{slug(name)}{src.suffix}")
        shutil.move(str(src), str(dest))
        got = renderer.media(str(dest))
        return projects.apply(pid, "add_assets", {"items": [{"name": name[:80], "file": pr.rel(dest), "kind": kind, "source": "generated", "label": label, "params": params, "size": f"{got.get('width')}x{got.get('height')}", **(more or {})}]}, undoable=False)[0]

    @app.post("/api/projects/{pid}/sets/{sid}/photos")
    def photos(pid: str, sid: str, body: dict):
        """{views: names, or none for all}: large pictures of it, among the project's media."""
        with plain_errors():
            return queue.submit(photo_job(pid, sid, body)).public()

    def walk_job(pid: str, sid: str, body: dict) -> Job:
        s, w = projects.get(pid).set3d(sid), body.get("walk") or {}
        exe()
        m = re.fullmatch(r"(\d{2,4})x(\d{2,4})", str(body.get("size") or ""))
        if not m or not isinstance(w.get("frames"), list) or not 1 <= len(w["frames"]) <= 2000:
            raise CannotRender("set_walk")
        if any(i.get("kind") not in shapes for i in w.get("props") or []):
            raise CannotRender("set_walk")
        give = str(body.get("give") or "")[:40]                       # by this the window finds the film again, also after a restart
        size, name = (int(m[1]) // 2 * 2, int(m[2]) // 2 * 2), str(body.get("name") or s["name"] or "场景")

        def work(job: Job, report: Callable) -> None:
            f = ready(job, report, pid, sid, .01, .3)
            tmp = data_dir / "tmp" / f"walk_{secrets.token_hex(5)}"
            try:
                blender(job, report, tmp, .3, .97, do=["walk"], blend=str(f), walk=w, size=size, samples=FILM)
                out = tmp / "walk.mp4"
                run_ffmpeg([renderer.ffmpeg(), "-y", "-v", "error", "-framerate", "24", "-i", str(tmp / "%05d.png"), "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-crf", "12",
                            "-preset", "fast", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(out)], out)
                at = {"floor": str(body.get("floor") or ""), "cam": str(body.get("cam") or ""), "set": sid, **({"give": give} if give else {})}
                video = keep(pid, out, name, "video", {"floor": at}, "floor", {"duration": len(w["frames"]) / 24})
                empty = keep(pid, tmp / "empty.png", f"{name} 开场", "image", {"floor": at}, "floor")
                job.meta["result"] = {"set": sid, "video": video["file"], "empty": empty["file"]}
                job.output = str(projects.get(pid).abs(video["file"]))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        return submit(pid, sid, f"走位视频 · {name}", work, {"walk": {"give": give} if give else {}}, lambda: walk_job(pid, sid, body))

    @app.post("/api/projects/{pid}/sets/{sid}/walk")
    def walk(pid: str, sid: str, body: dict):
        """{walk: {people, props, frames}, size, name, floor, cam, give}: one camera's frames, and its first view without anybody."""
        with plain_errors():
            return queue.submit(walk_job(pid, sid, body)).public()
