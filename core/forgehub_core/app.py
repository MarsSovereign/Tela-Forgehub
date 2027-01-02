"""HTTP API of the core service.

Listens on 127.0.0.1 only. Every request must carry the session token (header
X-Forgehub-Token, or ?token= for media and the event socket, which browsers
cannot add headers to).
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import filecmp
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path

from PIL import Image, ImageOps
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from . import __version__, checks, hardware, installed
from . import library as LIB, routes as R, shared as SH
from .engines import motion as MO
from .engines import reframe, segments, tela
from .engines.hud import HudPreview
from .engines.compile_upscale import compile_upscale, out_ext
from .engines.compile_image import asked_size, is_ideogram, image_size, picture_of
from .engines.compile_video import is_video, look, parse_ref, seconds_to_frames, shown_size, size_of
from .engines.compile_image import IMAGE_SIZE_MAP
from .engines.image_ops import layout_prompt
from .engines.params import ImageParams, SwapParams, UpscaleParams, VideoParams
from .engines.continuity import clip_frames
from .engines.shot_render import NotReady, make_ctx
from .engines.swap import settle, swap_look, swap_template
from .writer.text_files import words_in
from .writer import llm, local_cli, local_models, material_look, new_place, people, scenes
from .writer.library import PromptLibrary
from .engines.schedules import BETA_PARAMS, knots_for
from .history import History
from .media_tools import CONVERT, MediaError, run_ffmpeg, usable
from .pace import Pace
from .moved import settle
from .projects import SCRATCH_ID, ProjectError, ProjectStore, kind_of
from .after_queue import AfterQueue
from .api_boards import add_board_routes, pin
from .api_reframe import add_reframe_routes
from .api_setup import add_setup_routes
from .api_cast import add_cast_routes, attach, attach_refmod
from .api_queue import add_queue_routes
from .audio.cover import COVER_FORMATS, with_cover
from .api_audio import add_audio_routes
from .api_films import add_film_routes
from .assistant import Assistant, add_assistant_routes
from .mcp import McpServer, firewall
from .tools import Desk, ToolError, inside
from .api_manual import add_manual_routes
from .api_manage import add_manage_routes
from .api_elements import add_element_routes
from .api_floor import add_floor_routes
from .api_sets import add_set_routes
from .api_sheet import add_sheet_routes
from .api_face_motion import add_face_motion_routes
from .api_images import add_image_routes
from .audio import local as sound_tools
from .audio.programs import EngineError, Programs
from .api_storyboard import add_storyboard_routes
from .render_jobs import CannotRender, Renderer
from .jobs import Job, JobQueue
from .left_over import MAX_BODY, REQUEST, LeftOver, remember
from .models import FamilyCache, pixel_upscalers, preview_mode, resolve, scan_models
from .recipes import RecipeStore, absent, starters
from .settings import SettingsStore

Image.MAX_IMAGE_PIXELS = None                          # the user's own pictures, however large
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
ALLOWED_ORIGINS = ["http://tauri.localhost", "tauri://localhost", "http://localhost:1420"]


class GenJobIn(BaseModel):
    params: tela.GenParams
    title: str = ""
    parent: str = ""


class UpscaleJobIn(BaseModel):
    src: str
    upscale: tela.UpscaleSpec = tela.UpscaleSpec(name="relayvsr")
    parent: str = ""


class RecipeIn(BaseModel):
    name: str
    params: dict


class PathIn(BaseModel):
    path: str


class MaskIn(BaseModel):
    png_base64: str


class ExportIn(BaseModel):
    src: str
    dst: str
    cover: str = ""       # a song's picture, written into the file where its format has a place for one
    title: str = ""


def _run_quiet(cmd: list[str], timeout: float = 5) -> str:
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=flags)
        return (r.stdout or r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def media_info(ffprobe: str, path: str) -> dict:
    out = _run_quiet([ffprobe, "-v", "error", "-show_entries",
                      "stream=codec_type,width,height,nb_frames,r_frame_rate,color_space,color_transfer,color_primaries,color_range:stream_side_data=rotation:format=duration",
                      "-of", "json", path], timeout=10)
    info = {"path": path, "kind": tela.media_kind(path), "exists": Path(path).is_file()}
    try:
        j = json.loads(out)
    except ValueError:
        return info
    for st in j.get("streams", []):
        if st.get("codec_type") == "video" and "width" not in info:
            info.update(width=st.get("width"), height=st.get("height"))
            info.update({k: st[k] for k in ("color_space", "color_transfer", "color_primaries", "color_range") if st.get(k)})
            if any(int(x.get("rotation") or 0) % 180 for x in st.get("side_data_list") or []):
                info["turned"] = True
            if str(st.get("nb_frames", "")).isdigit():
                info["frames"] = info["nb_frames"] = int(st["nb_frames"])
            with contextlib.suppress(ValueError, ZeroDivisionError):
                a, _, b = str(st.get("r_frame_rate", "")).partition("/")
                info["fps"] = float(a) / float(b or 1)
        if st.get("codec_type") == "audio":
            info["has_audio"] = True
    with contextlib.suppress(KeyError, TypeError, ValueError):
        info["duration"] = float(j["format"]["duration"])
    return info


def opens(ffprobe: str, path: str) -> bool:
    """False only when ffprobe looked at a picture or video and found nothing in it."""
    if tela.media_kind(path) not in ("image", "video"):
        return True
    try:
        return bool(json.loads(_run_quiet([ffprobe, "-v", "quiet", "-show_entries", "stream=codec_type", "-of", "json", path], timeout=30)).get("streams"))
    except ValueError:                                   # no ffprobe, or no time
        return True


def _migrate_history(history: History, projects: ProjectStore) -> None:
    """Once: every M1/M2 render becomes a shot with one version in the scratch project (files copied)."""
    p = projects.get(SCRATCH_ID)
    if p.data.get("migrated_history"):
        return
    for item in reversed(history.list(10000)):
        src = Path(item.get("output", ""))
        if not src.is_file():
            continue
        try:
            dest = projects.take_path(SCRATCH_ID, "old", src.suffix)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            params = item.get("params") or {}
            sid = projects.apply(SCRATCH_ID, "add_shot", {"name": (item.get("title") or "旧记录")[:40],
                                                         "params": params}, undoable=False)
            projects.apply(SCRATCH_ID, "add_take", {"shot": sid, "take": {
                "file": p.rel(dest), "kind": kind_of(dest), "stage": "draft", "params": params,
                "seed": params.get("seed", -1), "size": f"{params.get('width', '')}x{params.get('height', '')}",
                "seconds": item.get("seconds", 0)}}, undoable=False)
        except (ProjectError, OSError):
            continue
    p.data["migrated_history"] = True
    projects.apply(SCRATCH_ID, "set_layout", {}, undoable=False)


def create_app(data_dir: Path, token: str, webui_recipes: Path | None = None) -> FastAPI:
    settle(data_dir)
    store = SettingsStore(data_dir)
    history = History(data_dir / "history.jsonl")
    recipes = RecipeStore(data_dir / "recipes.json", webui_recipes or Path(store.settings.webui_recipes or Path(store.settings.tela_exe).parent.parent / "studio_recipes.json"))     # Tela WebUI keeps them beside tela
    model_cache: dict = {}
    families = FamilyCache(data_dir / "model_families.json")
    versions: dict[str, str] = {}
    allowed_files: set[Path] = set()   # inputs the user picked; media may serve them
    projects = ProjectStore(data_dir / "projects", lambda: store.settings.projects_dir, data_dir / "project_places.json", lambda: store.settings.language == "en")
    _migrate_history(history, projects)

    def models(refresh: bool = False) -> dict:
        if refresh or not model_cache:
            model_cache.clear()
            model_cache.update(scan_models(store.settings.model_roots, families))
            model_cache["pixel_upscaler"] = pixel_upscalers(store.settings.model_roots)
            model_cache["_preview"] = preview_mode(store.settings.model_roots)
        return model_cache

    def ffprobe() -> str:
        ff = store.settings.resolved_ffmpeg()
        cand = Path(ff).with_name("ffprobe" + Path(ff).suffix)
        return str(cand) if cand.is_file() else (shutil.which("ffprobe") or "ffprobe")

    probed: dict[tuple, dict] = {}

    def probe(path: str) -> dict:
        """media_info, remembered while the file stays the same."""
        try:
            st = os.stat(path)
        except OSError:
            return media_info(ffprobe(), path)
        key = (str(path), st.st_size, st.st_mtime_ns)
        if key not in probed:
            if len(probed) > 4000:
                probed.clear()
            probed[key] = media_info(ffprobe(), path)
        return dict(probed[key])

    film_done: list[Callable] = [lambda job: None]

    def on_done(job: Job):
        finished(job)
        film_done[0](job)
        helper.job_done(job, lambda i: queue.jobs[i].status if i in queue.jobs else "done")

    def finished(job: Job):
        m = job.meta
        if job.status == "done" and m.get("kept") == "first" and (got := probe(job.output)).get("width"):
            job.params = {**job.params, "width": got["width"], "height": got["height"]}      # not the size it was to be enlarged to
        if job.status == "done" and m.get("rescan"):                 # a model file was made
            models(refresh=True)
            queue.broadcast({"type": "models"})
            if m.get("refmod_for"):
                try:
                    attach_refmod(projects, job)
                except (ProjectError, ValueError) as e:
                    job.error = f"saved, but not added to the character: {e}"
            return
        if job.status == "done" and m.get("drives"):
            try:
                app.state.drive(job)
            except (ProjectError, ValueError, HTTPException) as e:
                job.error = f"recorded, but not everything after it worked: {e}"
            return
        if job.status == "done" and "asset" in m:
            try:
                pr = projects.get(m["project"])
                job.output = str(LIB.keep(projects, pr.id, job.output, {"kind": kind_of(job.output), **m["asset"]}))
                for x in m.get("also_assets") or []:
                    x["file"] = str(LIB.keep(projects, pr.id, x["file"], {"kind": kind_of(x["file"]), **x}))
                info = probe(job.output)
                made = projects.apply(pr.id, "add_assets", {"items": [{
                    "name": job.title[:60], "file": pr.rel(Path(job.output)), "kind": kind_of(job.output), "source": "generated", "params": job.params,
                    "seed": job.params.get("seed", -1), "size": f"{info['width']}x{info['height']}" if info.get("width") else "",
                    "seconds": round(job.finished - job.started, 1), "command": job.command, "duration": info.get("duration", 0), **m["asset"]},
                    *({**x, "file": pr.rel(Path(x["file"])), "kind": kind_of(x["file"]), "source": "generated", "params": job.params, "duration": probe(x["file"]).get("duration", 0)}
                      for x in m.get("also_assets") or [])]}, undoable=False)
                if m.get("then"):
                    queue.submit(app.state.follow_up(pr.id, {"file": made[0]["file"]}, m["then"]), first=True)
            except (ProjectError, ValueError) as e:
                job.error = f"saved, but not added to the project: {e}"
        if job.status == "done" and m.get("underscore"):
            try:
                app.state.place(job)
            except (ProjectError, ValueError, R.RouteError) as e:
                job.error = f"saved, but not put on the track: {e}"
        if job.status == "done" and m.get("board"):
            try:
                pin(projects, job)
            except (ProjectError, ValueError) as e:
                job.error = f"saved, but not put on its shot: {e}"
        if job.status == "done" and m.get("first_of"):
            try:
                pr = projects.get(m["project"])
                projects.apply(pr.id, "update_shot", {"id": m["first_of"]["shot"], "route": m["first_of"]["route"], "params": {"rf_first": pr.rel(Path(job.output))}}, undoable=False)
            except (ProjectError, ValueError, R.RouteError) as e:
                job.error = f"saved, but not put on its shot: {e}"
        if job.status == "done" and m.get("keyframe_of"):
            try:
                app.state.hang_keyframe(job)
            except (ProjectError, ValueError, R.RouteError) as e:
                job.error = f"saved, but not put on its shot: {e}"
        if job.status == "done" and m.get("character"):
            try:
                attach(projects, job)
            except (ProjectError, ValueError) as e:
                job.error = f"saved, but not added to the character: {e}"
        if (job.status == "done" or m.get("so_far")) and m.get("shot"):
            try:
                pr = projects.get(m["project"])
                params, info = job.params, probe(job.output)
                if job.done and info.get("width"):                # put together from parts: as large as they came out
                    params = {**params, "width": info["width"], "height": info["height"]}
                extra = {k: m[k] for k in ("srcs", "sig", "who", "like", "redo", "trim", "lead", "half", "kept", "snap", "after", "loose") if m.get(k)}
                if len(job.done) > 1:                         # the parts it was made of, for making one of them again or going on
                    here = segments.so_far(job.done)
                    if len(here) < len(job.done):
                        extra["segs_of"] = len(job.done)
                    extra["segs"] = [{**x, **{k: pr.rel(Path(x[k])) for k in ("file", "raw") if x.get(k)}} for x in here]
                if m.get("opens") and "trim" not in extra:
                    first = checks.settled(checks.measure(checks.read(store.settings.resolved_ffmpeg(), job.output, 54, 24))["step"])
                    if first:                             # cut off, not cut out: the trim can be pulled back
                        extra["trim"] = {"in": first / R.FPS, "out": clip_frames(info) / R.FPS}
                new = projects.apply(pr.id, "add_take", {"shot": m["shot"], "route": m.get("route", ""), "live": m.get("live"), "take": {
                    "file": pr.rel(Path(job.output)), "kind": kind_of(job.output), "stage": m.get("stage", "draft"),
                    "parent": m.get("parent", ""), "from": m.get("from", ""), "params": params,
                    "seed": params.get("seed", -1), "size": f"{params.get('width', '')}x{params.get('height', '')}",
                    "seconds": round(job.finished - job.started, 1), "command": job.command,
                    "label": m.get("label", ""), "duration": info.get("duration", 0), **extra,
                    "frames": clip_frames(info),
                    "source": pr.rel(Path(params["source_clip"])) if params.get("source_clip") else ""}}, undoable=False)
                if m.get("then"):
                    more = {"take": new, "route": m.get("route", ""), "params": {"upscaler": "rife", "interp_fps": m["then"]["then_fps"], "crf": m["then"]["crf"]}}
                    follow = _upscale_job(pr.id, m["shot"], more)
                    follow.request = {"id": follow.id, "path": f"/api/projects/{pr.id}/shots/{m['shot']}/upscale", "body": more}
                    queue.submit(follow, first=True)
                for x in m.get("also") or []:             # a seam repaired on both sides makes two versions
                    i2 = probe(x["file"])
                    projects.apply(pr.id, "add_take", {"shot": x["shot"], "route": m.get("route", ""), "take": {
                        "file": pr.rel(Path(x["file"])), "kind": "video", "stage": x["stage"], "parent": x["parent"], "params": x["params"],
                        "seed": params.get("seed", -1), "size": x["size"], "seconds": 0, "command": job.command, "duration": i2.get("duration", 0),
                        "frames": clip_frames(i2), "label": m.get("label", ""), **x["extra"]}}, undoable=False)
            except (ProjectError, ValueError) as e:
                job.error = f"saved, but not added to the project: {e}"
        if job.status == "done" and m.get("film") != "preview" and not m.get("face") and os.path.isfile(job.output):
            history.add({"id": job.id, "kind": job.kind, "title": job.title, "params": job.params,
                         "output": job.output, "parent": job.parent, "created": job.created,
                         "seconds": round(job.finished - job.started, 1)})

    queue = JobQueue(tela.parse_progress, on_done, clean_line=tela.clean_line, step_of=tela.step_of)
    programs = Programs(lambda: store.settings, lambda: any(j.status in ("queued", "running") and not j.light for j in list(queue.jobs.values())), data_dir / "engines.json")
    left_over = LeftOver(data_dir / "queue.json")
    queue.keep = left_over.save
    def explain(msg: str) -> str:
        """No room on the GPU: who else is on it, as far as it is one of ours to know."""
        if "out of memory" not in msg.lower():
            return msg
        free = re.search(r"([\d.]+) / [\d.]+ GiB free", msg)
        return f"gpu_full:{'、'.join(programs.beside())}:{free[1] if free else ''}:{msg}"
    queue.explain = explain
    queue.readable = lambda path: opens(ffprobe(), path)
    def make_room(job: Job) -> None:
        programs.make_room(job.kind)
        if store.settings.llm_free_gpu:
            local_models.release(store.settings.model_dump())
    queue.before, queue.after = make_room, (lambda job: programs.rest())

    def sweep() -> None:
        """Working files a crash or a power cut left behind, a day old or more."""
        for f in (data_dir / "tmp").glob("*"):
            try:
                if time.time() - f.stat().st_mtime > 86400:
                    shutil.rmtree(f) if f.is_dir() else f.unlink()
            except OSError:
                pass
    threading.Thread(target=sweep, daemon=True).start()

    def close():
        """Nothing started here stays behind: renders end, the music and voice programs give the GPU back."""
        mcp.stop()
        queue.shutdown()
        programs.release()

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        mcp.sync()
        yield
        close()

    queue.preview_factory = lambda job: HudPreview(Path(job.preview))
    app = FastAPI(title="Tela Forgehub core", version=__version__, lifespan=lifespan)
    app.state.queue, app.state.projects = queue, projects
    app.state.close = close
    after = app.state.after = AfterQueue(lambda: store.settings, queue.broadcast)
    queue.on_submit, queue.on_finished = after.on_submit, after.on_finished
    pace = Pace(data_dir / "pace.json")
    queue.expect, queue.note = pace.expect, pace.note
    app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["*"],
                       allow_headers=["*"])

    @app.middleware("http")
    async def check_token(request: Request, call_next):
        if request.method != "OPTIONS":
            got = request.headers.get("x-forgehub-token") or request.query_params.get("token") or ""
            if not secrets.compare_digest(got, token):
                return JSONResponse({"detail": "bad token"}, status_code=401)
        if request.method == "POST" and request.headers.get("content-type", "").startswith("application/json") and int(request.headers.get("content-length") or 0) <= MAX_BODY:
            REQUEST.set(remember(request.scope.get("raw_path", b"").decode("ascii", "replace") or request.url.path, await request.body()))
        return await call_next(request)

    @app.exception_handler(ProjectError)
    async def refused(request: Request, e: ProjectError):
        return JSONResponse({"detail": str(e)}, status_code=400, headers={"access-control-allow-origin": request.headers.get("origin", "*")})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, e: Exception):
        """The window shows the reason (a full disk, a file in use), not just "500"."""
        return JSONResponse({"detail": f"{type(e).__name__}: {e}"}, status_code=500, headers={"access-control-allow-origin": request.headers.get("origin", "*")})

    # ---- system -----------------------------------------------------------
    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__}

    @app.get("/api/system")
    def system():
        s = store.settings
        found = Path(s.tela_exe or "-").is_file()
        if found and s.tela_exe not in versions:          # asked every other second: start tela once, not each time
            versions[s.tela_exe] = _run_quiet([s.tela_exe, "--version"])
        return {"tela_version": versions.get(s.tela_exe, "") if found else "", "tela_found": found,
                "gpus": hardware.gpus(), "host": hardware.host(), "gpu_holder": queue.lease.holder}

    @app.get("/api/defaults")
    def defaults():
        """Every parameter with its default, so the UI never keeps a second list."""
        return {"video": VideoParams().model_dump(), "swap": SwapParams().model_dump(), "image": ImageParams().model_dump(), "image_sizes": IMAGE_SIZE_MAP, "upscale": UpscaleParams().model_dump()}

    @app.get("/api/settings")
    def get_settings():
        return store.settings.model_dump()

    @app.put("/api/settings")
    def put_settings(patch: dict):
        before = store.settings.model_roots
        s = store.update(patch)
        if "tela_exe" in patch:                           # another version may be at the same place
            versions.pop(s.tela_exe, None)
        if s.model_roots != before:
            model_cache.clear()
        llm.ENV.ffmpeg = s.resolved_ffmpeg()
        mcp.sync()
        return s.model_dump()

    @app.get("/api/settings/status")
    def settings_status():
        """What the settings page shows next to the values: found or not, versions, counts, free space."""
        s = store.settings
        ff = shutil.which(s.resolved_ffmpeg()) or ""
        if ff and ff not in versions:
            versions[ff] = _run_quiet([ff, "-version"]).split(" Copyright")[0].replace("ffmpeg version ", "")
        files = [m for k, items in models().items() if not k.startswith("_") for m in items]

        def place(p: str) -> dict:
            at = next((x for x in (Path(p), *Path(p).parents) if x.is_dir()), None) if p else None
            return {"path": p, "found": bool(p) and Path(p).is_dir(), "free_gb": round(shutil.disk_usage(at).free / 2**30, 1) if at else 0}
        roots = []
        for r in s.model_roots:
            mine = [m for m in files if m.get("root") == str(Path(r))]
            roots.append({**place(r), "files": len(mine), "size_gb": round(sum(m.get("size", 0) for m in mine) / 2**30, 1)})
        home = data_dir.resolve().parent
        cards = hardware.gpus()
        card = cards[s.gpu_device] if s.gpu_device < len(cards) else None
        return {"version": __version__, "data_dir": str(data_dir), "ffmpeg": {"path": ff, "version": versions.get(ff, "")}, "roots": roots, "own": {"tela": str(home / "tela"), "models": str(home / "models")},
                "sound": {k: bool(v) and Path(v).exists() for k, v in (("ace_exe", s.ace_exe), ("voice_exe", s.voice_exe))} | sound_tools.ready(s),
                "sound_auto": {"audio_python": installed.voice_python(), "vocal_model": "Demucs", "whisper_model": installed.voice_whisper()}, "output": place(s.output_dir), "projects": place(str(projects.default_place())) | {"own": str(projects.root)}, "spill": place(s.spill_dir), "vram_tiers": hardware.vram_tiers(card["mem_total"] / 1024) if card else {}}

    @app.get("/api/models")
    def list_models(refresh: bool = False):
        return {k: v for k, v in models(refresh).items() if not k.startswith("_")}

    @app.get("/api/schedule")
    def schedule(name: str, steps: int, shift: float = 12.0):
        if name not in BETA_PARAMS or not 1 <= steps <= 200:
            raise HTTPException(400, "unknown schedule or bad step count")
        return {"knots": ",".join(f"{k:.4f}".rstrip("0").rstrip(".") if k else "0" for k in knots_for(name, steps, shift))}

    # ---- recipes ----------------------------------------------------------
    def model_names() -> set[str]:
        return {m["name"] for k, rows in models().items() if not k.startswith("_") for m in rows}

    def recipe_rows() -> list[dict]:
        here, rows = model_names(), recipes.list()
        return [{**r, "absent": absent(r["fields"], here)} for r in [*rows, *(x for x in starters(here) if all(x["name"] != y["name"] for y in rows))]]

    @app.get("/api/recipes")
    def list_recipes():
        return recipe_rows()

    @app.post("/api/recipes/export")
    def export_recipe(body: dict):
        try:
            recipes.to_file(str(body.get("name", "")), Path(str(body.get("path", ""))))
        except ValueError as e:
            raise HTTPException(404, str(e)) from e
        return {"ok": True}

    @app.post("/api/recipes/import")
    def import_recipes(body: dict):
        """{text: what the file says} -> {names, recipes}"""
        try:
            names = recipes.take_in(json.loads(str(body.get("text", "")).lstrip("\ufeff")), model_names())
        except ValueError as e:                                   # pydantic's and json's are ValueErrors as well
            raise HTTPException(400, "not a recipe file") from e
        return {"names": names, "recipes": recipe_rows()}

    @app.post("/api/recipes")
    def save_recipe(body: RecipeIn):
        recipes.save(body.name, body.params)
        return {"ok": True}

    @app.post("/api/recipes/fields")
    def save_recipe_fields(body: RecipeIn):
        recipes.save_fields(body.name, body.params)
        return recipe_rows()

    @app.put("/api/recipes/{name}")
    def rename_recipe(name: str, body: dict):
        recipes.rename(name, str(body.get("name", "")).strip())
        return recipe_rows()

    @app.delete("/api/recipes/{name}")
    def delete_recipe(name: str):
        recipes.delete(name)
        return recipe_rows()

    # ---- files ------------------------------------------------------------
    def _allowed(target: Path) -> bool:
        roots = [Path(store.settings.output_dir).resolve(), (data_dir / "masks").resolve(),
                 (data_dir / "preview").resolve(), (data_dir / "films").resolve(), (data_dir / "characters").resolve(), (data_dir / "face").resolve(), (data_dir / "reframe").resolve()]
        return target in allowed_files or projects.holds(target) or any(r in target.parents for r in roots)

    @app.post("/api/files/allow")
    def allow_file(body: PathIn):
        target = Path(body.path).resolve()
        if not target.is_file():
            raise HTTPException(404, f"file not found: {body.path}")
        allowed_files.add(target)
        return media_info(ffprobe(), str(target))

    @app.get("/api/files/info")
    def file_info(path: str):
        target = Path(path).resolve()
        if not _allowed(target) or not target.is_file():
            raise HTTPException(404, "not found")
        return media_info(ffprobe(), str(target))

    @app.post("/api/masks")
    def save_mask(body: MaskIn):
        raw = base64.b64decode(body.png_base64.split(",")[-1])
        if not raw.startswith(b"\x89PNG"):
            raise HTTPException(400, "mask must be a PNG")
        out = data_dir / "masks" / f"mask_{time.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(2)}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(raw)
        return {"path": str(out)}

    @app.post("/api/export")
    def export(body: ExportIn):
        src = Path(body.src).resolve()
        if not _allowed(src) or not src.is_file():
            raise HTTPException(404, "not found")
        dst = Path(body.dst)
        if dst.exists():
            raise HTTPException(409, f"already exists: {dst}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        cover = Path(body.cover).resolve() if body.cover else None
        if cover and (not _allowed(cover) or not cover.is_file()):
            cover = None
        if cover and dst.suffix.lower() in COVER_FORMATS:
            try:
                with_cover(store.settings.resolved_ffmpeg(), src, dst, cover, body.title)
            except EngineError as e:
                raise HTTPException(500, str(e)) from None
            return {"path": str(dst), "cover": True}
        shutil.copy2(src, dst)
        return {"path": str(dst), "cover": False}

    preview_dir = (data_dir / "preview").resolve()

    @app.get("/api/jobs/{jid}/preview/{step}/{i}")
    def preview_frame(jid: str, step: int, i: int):
        """One picture of a sampling step; the last job that had a preview keeps them."""
        got = queue.shown[1].frame(step, i) if queue.shown and queue.shown[0].id == jid else None
        if got is None:
            raise HTTPException(404, "not found")
        return Response(got, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    @app.get("/media")
    def media(path: str, thumb: bool = False, at: float = 0.4, play: bool = False):
        target = Path(path).resolve()
        if not _allowed(target) or not target.is_file():
            raise HTTPException(404, "not found")
        if preview_dir in target.parents:
            # Rewritten many times a second; read it whole and retry past the swap.
            for _ in range(5):
                try:
                    return Response(target.read_bytes(), media_type="image/jpeg",
                                    headers={"Cache-Control": "no-store"})
                except OSError:
                    time.sleep(0.02)
            raise HTTPException(503, "preview busy")
        if play and kind_of(target.name) in ("video", "audio"):
            if seen := _playable(target):
                return FileResponse(seen)
            raise HTTPException(415, "cannot play this file")
        if thumb and kind_of(target.name) == "video":
            if still := _still(target, max(0.0, at)):
                return FileResponse(still)
            raise HTTPException(404, "no picture in this file")
        if thumb and (small := _small(target)):
            return FileResponse(small)
        return FileResponse(target)

    stills = threading.Semaphore(4)
    proxies = threading.Lock()

    def _playable(src: Path) -> Path | None:
        """A copy the window can show of a file whose coding it does not know (ProRes, 10 bit HEVC); renders still take the file itself."""
        st, video = src.stat(), kind_of(src.name) == "video"
        out = data_dir / "thumbs" / f"{hashlib.sha1(f'{src}|{st.st_mtime_ns}|{st.st_size}|play'.encode()).hexdigest()}{'.mp4' if video else '.wav'}"
        with proxies:
            if out.is_file():
                return out
            out.parent.mkdir(exist_ok=True)
            tmp = out.with_name(f"{secrets.token_hex(3)}{out.suffix}")
            way = ["-map", "0:v:0", "-map", "0:a:0?", "-vf", "scale='min(1920,iw)':-2", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart"] if video else ["-vn", "-c:a", "pcm_s16le"]
            try:
                run_ffmpeg([store.settings.resolved_ffmpeg(), "-v", "error", "-y", "-i", str(src), *way, str(tmp)], tmp)
                os.replace(tmp, out)
                return out
            except (MediaError, OSError, subprocess.SubprocessError):
                tmp.unlink(missing_ok=True)
                return None

    def _still(src: Path, at: float) -> Path | None:
        """One frame of a video, kept in data/thumbs: a list of three hundred shots is three hundred pictures, not decoders."""
        st = src.stat()
        out = data_dir / "thumbs" / f"{hashlib.sha1(f'{src}|{st.st_mtime_ns}|{st.st_size}|{at:.2f}'.encode()).hexdigest()}.webp"
        if out.is_file():
            return out
        with stills:
            for t in dict.fromkeys((at, 0.0)):                  # a clip can be shorter than that
                try:
                    r = subprocess.run([store.settings.resolved_ffmpeg(), "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=480:480:force_original_aspect_ratio=decrease",
                                        "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, timeout=30, creationflags=NO_WINDOW)
                    with Image.open(io.BytesIO(r.stdout)) as im:
                        out.parent.mkdir(exist_ok=True)
                        tmp = out.with_suffix(f".{secrets.token_hex(3)}")
                        im.convert("RGB").save(tmp, "WEBP", quality=80)
                        os.replace(tmp, out)
                        return out
                except (OSError, ValueError, subprocess.SubprocessError):
                    continue
        return None

    def _small(src: Path) -> Path | None:
        """A still of at most 480 pixels, kept in data/thumbs. None: the file itself is small enough, or not a picture."""
        st = src.stat()
        if src.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or st.st_size < 200_000:
            return None
        out = data_dir / "thumbs" / f"{hashlib.sha1(f'{src}|{st.st_mtime_ns}|{st.st_size}'.encode()).hexdigest()}.webp"
        if not out.is_file():
            try:
                with Image.open(src) as im:
                    im.draft("RGB", (960, 960))
                    im = ImageOps.exif_transpose(im)
                    im.thumbnail((480, 480))
                    out.parent.mkdir(exist_ok=True)
                    tmp = out.with_suffix(f".{secrets.token_hex(3)}")
                    im.convert("RGBA" if "A" in im.getbands() else "RGB").save(tmp, "WEBP", quality=82)
                    os.replace(tmp, out)
            except (OSError, ValueError):
                return None
        return out

    # ---- jobs -------------------------------------------------------------
    def _out_path(prefix: str, ext: str) -> str:
        day = time.strftime("%Y%m%d")
        name = f"{prefix}_{time.strftime('%H%M%S')}_{secrets.token_hex(2)}{ext}"
        return str(Path(store.settings.output_dir) / day / name)

    def _command(p: tela.GenParams, out: str) -> list[str]:
        m = models()
        if p.upscale.name and p.upscale.name != "off":
            p = p.model_copy(update={"upscale": p.upscale.model_copy(update={"name": _pixel_path(p.upscale.name)})})
        try:
            cmd = tela.build_command(store.settings.tela_exe, p, out, lambda k, n: resolve(m, k, n),
                                     preview=m.get("_preview", "linear"))
            text = [] if store.settings.text_quant == "auto" else ["--quant", f"text={store.settings.text_quant}"]
            return _machine(cmd, text)
        except KeyError as e:
            raise HTTPException(400, str(e).strip("'\""))
        except tela.CommandError as e:
            raise HTTPException(400, str(e))

    def _machine(cmd: list[str], more: list[str] | None = None) -> list[str]:
        """Adds this computer's limits; one the command already has stays as it is."""
        f = store.settings.machine_flags()
        extra = [x for i in range(0, len(f), 2) if f[i] not in cmd for x in f[i:i + 2]]
        return [*cmd[:2], *extra, *(more or []), *cmd[2:]]

    def _pixel_path(name: str) -> str:
        hit = next((m["path"] for m in models().get("pixel_upscaler", []) if m["name"] == name), None)
        if hit is None and not Path(name).is_file():
            raise HTTPException(400, f"pixel upscaler not installed: {name}")
        return hit or name

    def _fix_seed(p: tela.GenParams) -> tela.GenParams:
        # tela treats 0 and -1 as random; pick a real one here so history can reproduce the take.
        return p if p.seed >= 1 else p.model_copy(update={"seed": 1 + secrets.randbelow(2**31 - 1)})

    @app.post("/api/preview-command")
    def preview_command(body: GenJobIn):
        return {"command": _command(body.params, _out_path(body.params.kind, body.params.ext))}

    @app.post("/api/jobs/generate")
    def submit_generate(body: GenJobIn):
        return queue.submit(_generate_job(body)).public()

    def _generate_job(body: GenJobIn) -> Job:
        params = _fix_seed(body.params)
        out = _out_path(params.kind, params.ext)
        cmd = _command(params, out)
        s = store.settings
        job = Job(kind="tela", title=body.title or params.prompt[:60], params=params.model_dump(),
                  command=cmd, env=tela.tela_env(s.model_roots, s.ffmpeg, s.video_codec, s.video_preset), output=out, parent=body.parent)
        job.preview = str(data_dir / "preview" / f"{job.id}.png")
        job.remake = lambda: _generate_job(body)
        return job

    @app.post("/api/jobs/upscale")
    def submit_upscale(body: UpscaleJobIn):
        src = Path(body.src).resolve()
        if not _allowed(src) or not src.is_file():
            raise HTTPException(404, "source not found")
        out = _out_path("upscale", src.suffix.lower() or ".mp4")
        s = store.settings
        up = body.upscale.model_copy(update={"name": _pixel_path(body.upscale.name)})
        cmd = _machine(tela.upscale_command(s.tela_exe, str(src), up, out))
        job = Job(kind="tela", title=f"{body.upscale.name} x{body.upscale.scale} · {src.name}",
                  params={"upscale_of": str(src), "upscale": body.upscale.model_dump()},
                  command=cmd, env=tela.tela_env(s.model_roots, s.ffmpeg, s.video_codec, s.video_preset), output=out, parent=body.parent)
        return queue.submit(job).public()

    @app.get("/api/jobs")
    def list_jobs():
        return queue.list()

    @app.delete("/api/jobs/{job_id}")
    def cancel_job(job_id: str):
        if not queue.cancel(job_id):
            raise HTTPException(404, "no such queued or running job")
        return {"ok": True}

    @app.get("/api/history")
    def list_history(limit: int = 200):
        return history.list(limit)

    # ---- projects -----------------------------------------------------------
    def _proj(pid: str):
        try:
            return projects.get(pid)
        except ProjectError as e:
            raise HTTPException(404, str(e)) from None

    def _run_op(pid: str, op: str, args: dict | None = None):
        _proj(pid)
        try:
            return projects.apply(pid, op, args or {})
        except ProjectError as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/api/projects")
    def list_projects():
        return projects.list()

    @app.post("/api/projects")
    def create_project(body: dict):
        """{name, place, library}: place is a folder for this one; without it, the one in the settings. library: a folder of material it uses instead of its own."""
        try:
            p = projects.create(str(body.get("name", "")), str(body.get("place") or ""), str(body.get("library") or ""))
            projects.scan_library(p.id)
            return p.data
        except ProjectError as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/api/project-place")
    def project_place():
        """Where a new project goes, and where it does without a setting."""
        return {"path": str(projects.default_place()), "own": str(projects.root)}

    def _answer(data: Any) -> Response:
        """Straight to JSON: a large project is megabytes, and FastAPI would look at every value of it first."""
        return Response(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), media_type="application/json")

    def whole(pid: str) -> dict:
        p = _proj(pid)
        return p.data | {"folder": str(p.folder), "can_undo": bool(p.undo), "can_redo": bool(p.redo),
                         "states": {r["id"]: R.states(p.data, r) for r in p.data["routes"]}, "joins": {r["id"]: R.joins(p.data, r) for r in p.data["routes"]},
                         "old_stills": {r["id"]: R.old_stills(p.data, r) for r in p.data["routes"]}}

    @app.get("/api/projects/{pid}")
    def get_project(pid: str):
        return _answer(whole(pid))

    @app.post("/api/projects/{pid}/ops")
    def project_op(pid: str, body: dict):
        """{op, args}: one edit (see projects.OPS). Returns {result, project}."""
        result = _run_op(pid, str(body.get("op", "")), body.get("args") or {})
        return _answer({"result": result, "project": whole(pid)})

    @app.post("/api/projects/{pid}/undo")
    def project_undo(pid: str):
        _proj(pid)
        return _answer({"done": projects.undo(pid), "project": whole(pid)})

    @app.get("/api/projects/{pid}/revisions")
    def project_revisions(pid: str):
        _proj(pid)
        return projects.revisions(pid)

    @app.post("/api/projects/{pid}/revisions/{rev}/restore")
    def project_restore(pid: str, rev: str):
        _proj(pid)
        try:
            projects.restore(pid, rev)
        except ProjectError as e:
            raise HTTPException(404, str(e)) from None
        return get_project(pid)

    @app.post("/api/projects/{pid}/redo")
    def project_redo(pid: str):
        _proj(pid)
        return _answer({"done": projects.redo(pid), "project": whole(pid)})

    @app.post("/api/projects/{pid}/next")
    def next_episode(pid: str, body: dict):
        """{name}: a new project with the same characters, places, props and shared settings."""
        _proj(pid)
        return projects.next_episode(pid, str(body.get("name") or "").strip() or projects.get(pid).data["name"]).data

    @app.post("/api/projects/{pid}/duplicate")
    def duplicate_project(pid: str, body: dict | None = None):
        _proj(pid)
        return projects.duplicate(pid, str((body or {}).get("name", ""))).data

    @app.delete("/api/projects/{pid}")
    def delete_project(pid: str):
        _proj(pid)
        for j in list(queue.jobs.values()):
            if j.meta.get("project") == pid and j.status in ("queued", "running"):
                queue.cancel(j.id)
        try:
            return {"moved_to": projects.delete(pid)}
        except ProjectError as e:
            raise HTTPException(400, str(e)) from None

    @app.post("/api/projects/{pid}/import")
    def import_media(pid: str, body: dict):
        _proj(pid)
        tmp = data_dir / "tmp" / f"in_{secrets.token_hex(4)}"
        try:
            return projects.import_files(pid, [_usable(Path(str(x)), tmp / str(i)) for i, x in enumerate(body.get("paths", []))], str(body.get("bin", "")), str(body.get("folder", "")))
        except ProjectError as e:
            raise HTTPException(400, str(e)) from None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _usable(src: Path, folder: Path) -> str:
        """Formats tela does not read become one it does: avi -> mp4, tiff -> png, opus -> wav."""
        if src.suffix.lower() not in CONVERT or not src.is_file() or not src.stat().st_size:
            return str(src)
        folder.mkdir(parents=True)
        try:
            return str(usable(store.settings.resolved_ffmpeg(), src, folder))
        except (MediaError, OSError, ValueError):
            raise ProjectError(f"unsupported file: {src.name}") from None

    @app.post("/api/text-file")
    async def text_file(name: str, request: Request):
        """The words in a script file: raw bytes in, {text} out."""
        try:
            return {"text": words_in(name, await request.body())}
        except ValueError:
            raise HTTPException(400, f"unsupported file: {name}") from None

    @app.post("/api/projects/{pid}/upload")
    async def upload(pid: str, name: str, request: Request, bin: str = "", source: str = "import", folder: str = ""):
        """A file dropped from Explorer or a captured frame: the raw bytes, streamed into media/."""
        pr = _proj(pid)
        clean = Path(name).name
        if Path(clean).suffix.lower() in CONVERT:
            tmp = data_dir / "tmp" / f"in_{secrets.token_hex(4)}"
            tmp.mkdir(parents=True)
            try:
                with (tmp / clean).open("wb") as f:
                    async for chunk in request.stream():
                        f.write(chunk)
                got = await run_in_threadpool(_usable, tmp / clean, tmp / "out")
                return (await run_in_threadpool(projects.import_files, pid, [got], bin, folder))[0]
            except ProjectError as e:
                raise HTTPException(400, str(e)) from None
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        if kind_of(clean) == "other":
            raise HTTPException(400, f"unsupported file: {clean}")
        home = pr.media_dir() / LIB.clean(folder) if source == "import" else pr.made_dir(source, projects.english())
        home.mkdir(parents=True, exist_ok=True)
        dest = home / clean
        first = dest
        n = 2
        while dest.exists():
            dest = home / f"{Path(clean).stem}_{n}{Path(clean).suffix}"
            n += 1
        part = dest.with_name(dest.name + ".part")
        try:
            with part.open("wb") as f:
                async for chunk in request.stream():
                    f.write(chunk)
            if not part.stat().st_size:
                raise HTTPException(400, f"empty file: {clean}")
            if source == "import" and first.is_file() and filecmp.cmp(first, part, shallow=False):      # dropped from the library itself
                part.unlink()
                rel = pr.rel(first)
                if old := next((a for a in pr.data["assets"] if a["file"] == rel), None):
                    return old
                dest = first
            else:
                os.replace(part, dest)
        except BaseException:                                  # the other end is gone: no half file stays
            part.unlink(missing_ok=True)
            raise
        return projects.apply(pid, "add_assets", {"items": [{"name": dest.stem, "file": pr.rel(dest), "kind": kind_of(dest),
                                                              "bin": bin, "source": source}]})[0]

    @app.post("/api/projects/{pid}/library/scan")
    def scan_library(pid: str):
        """{added, gone, total}: the list of material follows what lies in the user's folder."""
        _proj(pid)
        return projects.scan_library(pid)

    @app.post("/api/projects/{pid}/library/folder")
    def library_folder(pid: str, body: dict):
        """{path}: makes a folder. {path, to}: another name or place for it. {path, remove}: takes an empty one away."""
        _proj(pid)
        path = str(body.get("path") or "")
        if body.get("remove"):
            return {"path": LIB.remove_folder(projects, pid, path)}
        return {"path": LIB.move_folder(projects, pid, path, str(body["to"]), in_use()) if "to" in body else LIB.make_folder(projects, pid, path)}

    @app.post("/api/projects/{pid}/library/move")
    def library_move(pid: str, body: dict):
        """{ids, folder}"""
        _proj(pid)
        return {"moved": LIB.move_assets(projects, pid, [str(x) for x in body.get("ids") or []], str(body.get("folder") or ""), in_use())}

    @app.get("/api/projects/{pid}/storage")
    def project_storage(pid: str):
        _proj(pid)
        return projects.storage(pid)

    def in_use() -> list:
        return [[j.params, j.meta, j.output, j.command] for j in list(queue.jobs.values()) if j.status in ("queued", "running")]

    @app.get("/api/projects/{pid}/trash")
    def trash_size(pid: str):
        """How much room emptying the project's trash gives back."""
        _proj(pid)
        return {"bytes": sum(f.stat().st_size for f in projects.trashed_files(pid, in_use()))}

    @app.delete("/api/projects/{pid}/trash")
    def empty_trash(pid: str):
        _proj(pid)
        return {"bytes": projects.empty_trash(pid, in_use())}

    @app.post("/api/projects/{pid}/export-zip")
    def export_project_zip(pid: str, body: dict):
        _proj(pid)
        dst = Path(str(body.get("dst", "")))
        if not dst.name.lower().endswith(".zip"):
            raise HTTPException(400, "choose a .zip file")
        if dst.exists():
            raise HTTPException(409, f"already exists: {dst}")
        return {"path": str(projects.export_zip(pid, dst, str(body.get("mode", "all"))))}

    @app.post("/api/projects/import-zip")
    def import_project_zip(body: dict):
        src = Path(str(body.get("path", "")))
        if not src.is_file():
            raise HTTPException(404, "zip not found")
        try:
            return projects.import_zip(src).data
        except (ProjectError, KeyError, ValueError, zipfile.BadZipFile) as e:
            raise HTTPException(400, f"cannot open this zip: {e}") from None

    def _absolute(pr):
        return lambda f: f if Path(f).is_absolute() else str(pr.abs(f))

    def _ctx():
        m = models()
        ctx = make_ctx(m, store.settings, probe, m.get("_preview", "linear"))
        if n := re.search(r"(\d+)\.(\d+)\.(\d+)", versions.get(store.settings.tela_exe) or ""):
            ctx.tela_version = tuple(map(int, n.groups()))
        return ctx

    def _image_steps(merged: dict, pid: str, sid: str) -> tuple[str, dict]:
        params = _fix_seed(tela.GenParams(**merged))
        out = str(projects.take_path(pid, sid, params.ext))
        return out, {"command": _command(params, out), "params": params.model_dump()}

    renderer = Renderer(projects=projects, queue=queue, settings=lambda: store.settings, ctx=_ctx, media=probe, data_dir=data_dir, image=_image_steps)
    app.state.renderer = renderer

    @app.post("/api/projects/{pid}/shots/{sid}/command")
    def shot_command(pid: str, sid: str, body: dict | None = None):
        """The commands a render would run, with the prompt in place of its file. Nothing is started."""
        _proj(pid)
        try:
            job = renderer.shot_job(pid, sid, {**(body or {}), "confirmed": True})
            steps = job.build() if job.build else {k: getattr(job, k) for k in ("pre", "command", "stage2", "post", "temp_files")}
        except NotReady as e:
            raise HTTPException(422, {"missing": e.missing, "reminders": []}) from None
        except (CannotRender, ProjectError) as e:
            raise HTTPException(400, str(e)) from None
        texts = {"@" + f: Path(f).read_text(encoding="utf-8") for f in steps["temp_files"] if f.endswith(".txt") and Path(f).exists()}
        for f in texts:
            Path(f[1:]).unlink(missing_ok=True)
        return {"commands": [[texts.get(a, a) for a in c] for c in [*steps["pre"], steps["command"], steps["stage2"], *steps["post"]]
                             if c and c[0] != "<replace>"]}

    @app.post("/api/projects/{pid}/shots/{sid}/upscale")
    def upscale_take(pid: str, sid: str, body: dict):
        """A version upscaled or interpolated into a new version: {take, params}."""
        return queue.submit(_upscale_job(pid, sid, body)).public()

    def _upscale_job(pid: str, sid: str, body: dict) -> Job:
        pr = _proj(pid)
        try:
            take = pr.take(sid, str(body.get("take", "")))
        except ProjectError as e:
            raise HTTPException(404, str(e)) from None
        src = str(pr.abs(take["file"]))
        p = UpscaleParams(**{**(given := body.get("params") or {}), "input_path": src, "refvsr_ref": str(pr.abs(given["refvsr_ref"])) if given.get("refvsr_ref") else ""})
        out = str(projects.take_path(pid, sid, out_ext(src)))
        s = store.settings
        cmd = compile_upscale(p, _ctx(), out, ffmpeg=s.resolved_ffmpeg()).cmd
        info = media_info(ffprobe(), src)
        k = 1 if p.upscaler == "rife" else float(p.scale or 2)
        return Job(kind="tela", title=f"{pr.shot(sid)['name']} · {p.upscaler}", command=cmd, env=tela.tela_env(s.model_roots, s.ffmpeg, s.video_codec, s.video_preset), output=out,
                  params={**take.get("params", {}), "width": round(info.get("width", 0) * k), "height": round(info.get("height", 0) * k),
                          "upscale": p.model_dump()},
                  meta={"project": pid, "shot": sid, "stage": "upscaled", "says": "" if p.upscaler == "rife" else "upscaling", "parent": take["id"], "label": p.upscaler, "route": str(body.get("route") or ""), **({"then": p.model_dump()} if p.then_fps and p.upscaler != "rife" and is_video(src) else {}),
                        **renderer.inherit(pr, sid, take, str(body.get("route") or ""))},
                  remake=lambda: _upscale_job(pid, sid, body))

    # ---- writing ------------------------------------------------------------
    llm.ENV = llm.Env(config=lambda: store.settings.model_dump(), probe=lambda f: media_info(ffprobe(), str(f)),
                      ffmpeg=store.settings.resolved_ffmpeg(), tmp=data_dir / "tmp")
    library = PromptLibrary(data_dir / "prompts.json")

    @app.post("/api/llm/test")
    def llm_test(body: llm.LlmTestReq):
        return llm.run_llm_test(body)

    @app.post("/api/llm/models")
    def llm_models(body: llm.LlmModelsReq):
        return llm.run_llm_models(body)

    @app.get("/api/llm/programs")
    def llm_programs():
        """AI programs of the command line that are on this computer."""
        return local_cli.installed()

    @app.post("/api/llm/release")
    def llm_release():
        return local_models.release(store.settings.model_dump())

    @app.post("/api/llm/skills")
    def llm_skills(body: dict):
        """{paths} -> what stands there, for choosing."""
        return {p: scenes.look(p) for p in map(str, body.get("paths") or []) if p.strip()}

    @app.post("/api/projects/{pid}/write/{what}")
    def write(pid: str, what: str, body: dict):
        """what: write (from pictures) | polish (from a draft) | watch (the swap clip) | describe (a character or who to replace)."""
        kinds = {"write": (llm.AiWritePromptReq, llm.run_ai_write_prompt), "polish": (llm.PolishPromptReq, llm.run_polish_prompt),
                 "watch": (llm.SwapWatchReq, llm.run_swap_watch_prompt), "describe": (llm.AnalyzeMediaReq, llm.run_analyze_media), "material": (material_look.MaterialReq, material_look.look), "people": (people.PeopleReq, people.look), "places": (new_place.PlacesReq, new_place.places)}
        if what not in kinds:
            raise HTTPException(404, "not found")
        full = _absolute(_proj(pid))
        path = lambda x: full(parse_ref(x)["path"]) if x.strip() else ""      # noqa: E731
        body = {**body, **{k: path(body[k]) for k in ("role_image", "guide_video", "canvas", "mask", "file") if body.get(k)},
                **{k: [path(x) for x in body[k]] for k in ("images", "extra_images") if body.get(k)}}
        if body.get("layout_boxes"):
            body["layout"] = layout_prompt(body["layout_boxes"])
        model, run = kinds[what]
        return run(model(**body))

    @app.post("/api/projects/{pid}/shots/{sid}/words")
    def shot_words(pid: str, sid: str, body: dict):
        """{params, route}: the prompt as it is sent, with characters and material in place. {prompt}"""
        _proj(pid)
        try:
            return {"prompt": renderer.words(pid, sid, str(body.get("route") or ""), body.get("params") or {})}
        except (CannotRender, ProjectError) as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/api/prompts")
    def prompts():
        return [*library.list(), *SH.looks()]

    @app.post("/api/prompts")
    def save_prompt(body: dict):
        if not str(body.get("text", "")).strip():
            raise HTTPException(400, "empty prompt")
        library.save(str(body["text"]), str(body.get("title", "")), str(body.get("kind", "video")))
        return prompts()

    @app.delete("/api/prompts/{prompt_id}")
    def delete_prompt(prompt_id: str):
        library.delete(prompt_id)
        return prompts()

    @app.post("/api/swap/template")
    def swap_frame(body: dict):
        """The structure template, filled with what the form says."""
        p = settle(SwapParams(**body))
        return {"prompt": swap_template(p, keep_audio=p.audio_mode in ("auto", "forced"))}

    @app.post("/api/projects/{pid}/swap/look")
    def look_at_swap(pid: str, body: dict):
        """Sizes, frames and steps for the fields as they are now, and what is known of the clip and the character."""
        full, p = _absolute(_proj(pid)), MO.alone(SwapParams(**body))
        files = {k: probe(full(parse_ref(f)["path"])) if f.strip() else {} for k, f in (("guide_video", p.guide_video), ("role_image", p.role_image))}
        return swap_look(p, files["guide_video"]) | {"files": {k: {x: i.get(x) for x in ("width", "height", "duration")} for k, i in files.items()}}

    @app.post("/api/look")
    def look_at_shot(body: dict):
        """The sizes on the way and the steps of the second pass, for a video or (image: true) a picture."""
        if body.get("image"):
            q = ImageParams(**body)
            dims = None
            if q.aspect == "source" and (pic := picture_of(q)):
                got = probe((_absolute(_proj(str(body["project"]))) if body.get("project") else str)(pic))
                dims = (got["width"], got["height"]) if got.get("width") else None
            size = asked_size(q, dims, is_ideogram(q.checkpoint)) or (f"{dims[0]}x{dims[1]}" if dims else "")
            return look(q, size) if size else look(q, "1024x1024") | {"first": "", "size": "", "final": ""}       # no picture yet to go by
        p = VideoParams(**body)
        full = _absolute(_proj(str(body["project"]))) if body.get("project") else str
        if reframe.is_reframe(p):
            g = reframe.place(p, *(shown_size(probe(full(parse_ref(p.rf_src)["path"])) or {}) if p.rf_src.strip() else (0, 0)))
            more = segments.shown(p, probe(full(parse_ref(p.rf_src)["path"])) or {}) if p.rf_src.strip() else {}
            return look(p, f"{g['W']}x{g['H']}") | {"frames": seconds_to_frames(p.seconds), "files": {}} | more
        more = segments.shown(p, probe(full(parse_ref(p.canvas_path)["path"])) or {}) if p.video_submode == "inpaint" and is_video(p.canvas_path) else {}
        return look(p, size_of(p, lambda f: probe(full(f)))) | {"frames": seconds_to_frames(p.seconds), "files": {}} | more

    add_image_routes(app, renderer, queue, projects, settings=lambda: store.settings, models=models, data_dir=data_dir)
    add_face_motion_routes(app, renderer, queue, projects, settings=lambda: store.settings, data_dir=data_dir)
    voice_job = add_audio_routes(app, renderer, queue, projects, programs, settings=lambda: store.settings, data_dir=data_dir)
    add_cast_routes(app, renderer, queue, projects, voice_job=voice_job)
    add_board_routes(app, renderer, queue, projects)
    add_reframe_routes(app, renderer, queue, projects, media=probe, data_dir=data_dir)
    add_element_routes(app, renderer, queue, projects)
    add_sheet_routes(app, renderer, queue, projects)
    add_set_routes(app, renderer, queue, projects, settings=lambda: store.settings, data_dir=data_dir)
    add_floor_routes(app, projects, ffmpeg=lambda: store.settings.resolved_ffmpeg(), data_dir=data_dir, tell=queue.broadcast)
    film_done[0] = add_film_routes(app, renderer, queue, projects, programs, settings=lambda: store.settings, media=probe, data_dir=data_dir)
    add_storyboard_routes(app, renderer, queue, projects, media=probe, settings=lambda: store.settings, data_dir=data_dir, allowed=_allowed)
    add_manual_routes(app)
    add_setup_routes(app, settings=lambda: store.settings, models=models)
    add_manage_routes(app, renderer, queue, projects, settings=lambda: store.settings, update_settings=put_settings, models=models, tela_version=lambda: system()["tela_version"], data_dir=data_dir)
    add_queue_routes(app, queue, after, left_over, models=models, media=lambda f: media_info(ffprobe(), f), ffmpeg=lambda: store.settings.resolved_ffmpeg())

    desk = Desk(inside(app, token), projects, lambda: store.settings.resolved_ffmpeg())
    helper = Assistant(data_dir / "assistant", desk, queue.broadcast, manner=lambda: store.settings.assistant_manner)
    app.state.assistant = helper
    add_assistant_routes(app, helper)
    mcp = McpServer(desk, lambda: store.settings, queue.broadcast)

    @app.get("/api/mcp")
    def mcp_state():
        if not store.settings.mcp_token:
            store.update({"mcp_token": secrets.token_urlsafe(24)})
        return {**mcp.state(), "token": store.settings.mcp_token}

    @app.post("/api/mcp")
    def mcp_do(body: dict):
        """{new_token: true} | {firewall: bool} | {ask: id, yes: bool, always: bool}"""
        if body.get("ask"):
            mcp.asks.decide(str(body["ask"]), bool(body.get("yes")), bool(body.get("always")))
        if body.get("new_token"):
            store.update({"mcp_token": secrets.token_urlsafe(24)})
        if "firewall" in body:
            try:
                firewall(store.settings.mcp_port, bool(body["firewall"]))
            except ToolError as e:
                raise HTTPException(400, str(e)) from None
        return mcp_state()

    @app.websocket("/api/events")
    async def events(ws: WebSocket):
        if not secrets.compare_digest(ws.query_params.get("token", ""), token):
            await ws.close(code=4401)
            return
        await ws.accept()
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)

        def push(ev: dict):
            loop.call_soon_threadsafe(lambda: q.full() or q.put_nowait(ev))

        unsubscribe = queue.subscribe(push)
        unsubscribe_projects = projects.subscribe(push)
        try:
            while True:
                await ws.send_json(await q.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            unsubscribe()
            unsubscribe_projects()

    return app
