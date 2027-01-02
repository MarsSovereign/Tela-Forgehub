"""The 3D stage page: the frames the window draws of it become one video among the project's media.

The window sends the frames one by one as JPEG, then asks for the video. They wait in <data>/tmp/floor_<run>, which goes away with the video."""
from __future__ import annotations

import re
import secrets
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from .media_tools import run_ffmpeg
from .projects import ProjectError, ProjectStore, slug
from .writer import stage

FPS = 24
HEARD, WORKED = 5, 240                                # seconds the window has to say that it is there, and to be done
OLD = 6 * 3600                                           # seconds: frames of a window that was closed halfway


def add_floor_routes(app: FastAPI, projects: ProjectStore, *, ffmpeg: Callable[[], str], data_dir: Path, tell: Callable[[dict], None] = lambda ev: None) -> None:
    asked: dict[str, dict] = {}

    def place(run: str) -> Path:
        if not re.fullmatch(r"[a-z0-9]{6,24}", run):
            raise HTTPException(400, "bad run")
        return data_dir / "tmp" / f"floor_{run}"

    @app.post("/api/stage/plan")
    def plan(body: dict):
        """{wish, scene, people: [names], kinds: [things that can be put there], moves: [performances out of videos], seconds, prompt, now}: what the model makes of a wish, in words; the window works it out."""
        now = body.get("now")
        return stage.write_plan(str(body.get("wish") or ""), str(body.get("scene") or ""), people=[str(x) for x in body.get("people") or []], kinds=[str(x) for x in body.get("kinds") or []],
                                seconds=float(body.get("seconds") or 5), prompt=str(body.get("prompt") or ""), now=now if isinstance(now, dict) and now else None, moves=[str(x)[:80] for x in body.get("moves") or []])

    @app.post("/api/projects/{pid}/stage/ask")
    def ask(pid: str, body: dict):
        """{shot, wish, film, layout}: the open window stages a shot, and films it. Where things are is worked out there, see create/direct.ts; so somebody has to be at home."""
        try:
            projects.get(pid).shot(str(body.get("shot") or ""))
        except ProjectError as e:
            raise HTTPException(404, str(e)) from None
        rid, a = secrets.token_hex(6), {"heard": threading.Event(), "done": threading.Event(), "text": "", "error": "", "jobs": []}
        asked[rid] = a
        try:
            tell({"type": "stage", "id": rid, "project": pid, **{k: str(body.get(k) or "") for k in ("shot", "wish", "layout")}, "film": bool(body.get("film"))})
            if not a["heard"].wait(HEARD):
                raise HTTPException(409, "the program's window has to be open with this project in it")
            if not a["done"].wait(WORKED):
                raise HTTPException(504, "the window did not get done with it")
            if a["error"]:
                raise HTTPException(400, a["error"])
            return {"text": a["text"], **({"jobs": a["jobs"]} if a["jobs"] else {})}
        finally:
            asked.pop(rid, None)

    @app.post("/api/stage/answer")
    def answer(body: dict):
        """{id} the window is at it; with text or error it is through."""
        a = asked.get(str(body.get("id") or ""))
        if a is None:
            return {"ok": False}
        if "text" in body or "error" in body:
            a["text"], a["error"] = str(body.get("text") or "")[:12000], str(body.get("error") or "")[:2000]
            a["jobs"] = [str(j) for j in body.get("jobs") or []][:20] if isinstance(body.get("jobs"), list) else []
            a["done"].set()
        a["heard"].set()
        return {"ok": True}

    @app.post("/api/floor/{run}/{n}")
    async def frame(run: str, n: int, request: Request):
        d = place(run)
        if not d.is_dir():
            d.mkdir(parents=True)
            for old in d.parent.glob("floor_*"):
                if time.time() - old.stat().st_mtime > OLD:
                    shutil.rmtree(old, ignore_errors=True)
        data = await request.body()
        if data[:2] != b"\xff\xd8" or not 0 <= n < 10000:
            raise HTTPException(400, "not a frame")
        (d / f"{n:05d}.jpg").write_bytes(data)
        return {"ok": True}

    @app.post("/api/projects/{pid}/floor-video")
    async def video(pid: str, body: dict):
        """{run, frames, name, floor, cam}: the frames become a video; one left out is refused, for the timing would be off."""
        d, n = place(str(body.get("run") or "")), int(body.get("frames") or 0)
        try:
            pr = projects.get(pid)
            if n < 1 or not all((d / f"{i:05d}.jpg").is_file() for i in range(n)):
                raise HTTPException(400, "frames are missing")
            home = pr.made_dir("floor", projects.english())
            out = home / f"{slug(str(body.get('name') or 'stage'))}_{time.strftime('%Y%m%d_%H%M%S')}.mp4"
            await run_in_threadpool(run_ffmpeg, [ffmpeg(), "-y", "-v", "error", "-framerate", str(FPS), "-i", str(d / "%05d.jpg"), "-frames:v", str(n), "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                                                 "-c:v", "libx264", "-crf", "12", "-preset", "fast", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(out)], out)
            return projects.apply(pid, "add_assets", {"items": [{"name": str(body.get("name") or out.stem), "file": pr.rel(out), "kind": "video", "source": "floor", "label": "floor", "duration": n / FPS,
                                                                 "params": {"floor": {k: str(body.get(k) or "") for k in ("floor", "cam")}}}]}, undoable=False)[0]
        except ProjectError as e:
            raise HTTPException(400, str(e)) from None
        finally:
            shutil.rmtree(d, ignore_errors=True)
