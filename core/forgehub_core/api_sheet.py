"""The character sheet page: what a sheet will look like, and drawing it."""
from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI

from .api_storyboard import plain_errors
from .character_sheet import FIGURES, MOOD_FIGURES, WIDE, clean, compile_sheet, draw_guide
from .engines.compile_image import is_ideogram
from .jobs import Job, JobQueue
from .projects import ProjectStore
from .render_jobs import NotReady, Renderer, batch_seeds


def add_sheet_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore) -> None:
    def made(body: dict) -> dict:
        ideogram = is_ideogram(str((body.get("params") or {}).get("checkpoint") or ""), renderer.ctx())
        return compile_sheet(body.get("sheet"), ideogram=ideogram, edge=4096 if ideogram else 6144)

    @app.get("/api/sheet/figures")
    def figures():
        return {"figures": FIGURES | MOOD_FIGURES, "wide": WIDE}

    @app.post("/api/sheet/preview")
    def preview(body: dict):
        """{sheet, params}: the layout, the size and the words."""
        with plain_errors():
            return made(body)

    def sheet_job(pid: str, body: dict) -> Job:
        """{sheet, person, params}: one picture. The layout picture is drawn for it and thrown away after."""
        person, params, m = str(body.get("person") or ""), body.get("params") or {}, made(body)
        if miss := [k for k, there in (("sheet_person", person.strip()), ("sheet_views", m["panels"])) if not there]:
            raise NotReady(missing=miss)
        temp = []
        if m["sheet"]["guide"]:
            renderer.tmp.mkdir(parents=True, exist_ok=True)
            temp.append(draw_guide(m, str(renderer.tmp / f"sheet_{secrets.token_hex(5)}.png")))
        try:
            job = renderer.image_job(pid, {"name": body.get("name") or "人物卡", "views": True, "params": {
                **{k: v for k, v in params.items() if k not in ("outpaint", "box_edit", "layout_boxes")}, "image_submode": "standard", "canvas_path": "", "mask_path": "", "ref_image": "",
                "prompt": m["prompt"], "ref_images": [person, *temp, *(r["file"] for r in m["sheet"]["refs"])], "aspect": "custom", "size": f"{m['width']}x{m['height']}", "snapback": "off"}})
        except BaseException:
            for f in temp:
                Path(f).unlink(missing_ok=True)
            raise
        job.temp_files += temp
        job.params["ref_images"] = [f for f in job.params["ref_images"] if f not in temp]
        job.params["sheet"] = {**clean(body.get("sheet")), "person": person}
        job.meta["asset"] |= {"label": "sheet", "bin": "角色"}
        job.remake = lambda: sheet_job(pid, body)
        return job

    @app.post("/api/projects/{pid}/sheet/render")
    def render(pid: str, body: dict):
        with plain_errors():
            p = body.get("params") or {}
            return [queue.submit(j).public() for j in [sheet_job(pid, {**body, "params": {**p, "seed": s}}) for s in batch_seeds(p)]]

    @app.post("/api/projects/{pid}/sheet/command")
    def command(pid: str, body: dict):
        with plain_errors():
            job = sheet_job(pid, body)
        texts = {"@" + f: Path(f).read_text(encoding="utf-8") for f in job.temp_files if f.endswith(".txt")}
        for f in job.temp_files:
            Path(f).unlink(missing_ok=True)
        return {"commands": [[texts.get(a, a) for a in job.command]]}
