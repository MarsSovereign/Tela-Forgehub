"""Storyboard pictures: a still for every shot, drawn before anything is rendered; it can become the shot's first frame."""
from __future__ import annotations

import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException

from . import places as PL, routes as R
from .api_storyboard import plain_errors
from .characters import drawn, mentioned
from .engines.compile_image import image_size
from .engines.compile_video import video_size
from .jobs import Job, JobQueue
from .projects import ProjectError, ProjectStore
from .render_jobs import NotReady, Renderer
from .writer.boards import write_boards

FROM = ("command", "params", "pre", "stage2", "post", "temp_files", "output")
KEEP_OUT = ("outpaint", "box_edit", "layout_boxes")


def board_size(shot: dict, image: dict) -> str:
    """The shot's own proportions, in as many pixels as the picture page is set to, but no more than a first frame needs."""
    w, h = (int(x) for x in video_size(str(shot.get("aspect") or "16:9"), str(shot.get("mp") or shot.get("megapixels") or ""), str(shot.get("size") or "")).split("x"))
    a, b = (int(x) for x in image_size(str(image.get("aspect") or ""), str(image.get("megapixels") or "1mp"), str(image.get("size") or "")).split("x"))
    k = (min(a * b, max(1_050_000, w * h)) / (w * h)) ** .5
    return "x".join(str(max(256, round(v * k / 32) * 32)) for v in (w, h))


def add_board_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore) -> None:
    def picture(pid: str, rid: str, sid: str, image: dict, text, use: bool) -> Job:
        """`text`: gives the picture's prompt when its turn comes; the first one that is asked writes them all."""
        pr = projects.get(pid)
        shot = R.params_of(pr.data, pr.route(rid), sid)
        name = f"{pr.shot(sid)['name']} · 分镜图"
        given = {**{k: v for k, v in image.items() if k not in KEEP_OUT}, "image_submode": "standard", "canvas_path": "", "mask_path": "", "ref_image": "", "ref_images": [], "facefix": False,
                 "batch_count": 1, "place_views": shot.get("place_views") or {}, "seed": -1, "aspect": "custom", "size": board_size(shot, image)}

        def make(prompt: str) -> Job:
            return renderer.image_job(pid, {"params": {**given, "prompt": prompt}, "name": name})

        def build() -> dict:
            j.meta["asset"]["drawn"] = drawn(str(shot.get("prompt") or ""), PL.people(pr.data, shot.get("place_views")))
            made = make(text(sid))
            return {k: getattr(made, k) for k in FROM}
        j = make(str(shot.get("prompt") or ""))
        for f in j.temp_files:                                     # only a test that everything needed is there
            Path(f).unlink(missing_ok=True)
        j.temp_files, j.build = [], build
        j.meta["asset"] |= {"label": "board", "bin": "分镜图", "board": sid}
        j.meta["sides_of"] = PL.to_take(pr.data, pr.folder, shot.get("place_views"), [c["id"] for c in mentioned(str(shot.get("prompt") or ""), pr.data["characters"])])
        j.meta |= {"board": {"shot": sid, "route": rid, "use": use}, "cast": [c["id"] for c in mentioned(str(shot.get("prompt") or ""), pr.data["characters"])]}
        j.remake = lambda: picture(pid, rid, sid, image, text, use)
        return j

    @app.post("/api/projects/{pid}/routes/{rid}/boards")
    def boards(pid: str, rid: str, body: dict):
        """{shots: ids (none: every shot without a picture), image: the picture page's settings, use: as first frame when drawn, prompts: {shot: text}, count}"""
        with plain_errors():
            pr = projects.get(pid)
            r = pr.route(rid)
            want = [s for s in (body.get("shots") or [s for s in r["ids"] if not pr.shot(s).get("board")]) if s in r["ids"] and not R.is_clip(pr.shot(s))]
            texts = {s: str(R.params_of(pr.data, r, s).get("prompt") or "").strip() for s in want}
            want = [s for s in want if texts[s] or (body.get("prompts") or {}).get(s)]
            if not want:
                raise ProjectError("no_shot_text")
            image = {k: v for k, v in (body.get("image") or {}).items() if not k.startswith("_")}
            if not str(image.get("checkpoint") or ""):
                raise NotReady(missing=["image_model"])
            done, lock = {s: str(t) for s, t in (body.get("prompts") or {}).items() if str(t).strip()}, threading.Lock()

            def text(sid: str) -> str:
                with lock:
                    left = [s for s in want if s not in done]
                    if sid not in done:
                        try:
                            got = write_boards([texts[s] for s in left], people=mentioned(" ".join(texts[s] for s in left), pr.data["characters"]))
                        except HTTPException as e:
                            if e.status_code != 400:
                                raise RuntimeError(str(e.detail)) from None
                            got = []                              # no language model is set up: the shots' own words draw a picture too
                        done.update({s: (got[i] if i < len(got) else "") or f"The first moment of this film shot, as one still picture without any text. {texts[s]}" for i, s in enumerate(left)})
                return done[sid]
            jobs = [picture(pid, rid, s, image, text, bool(body.get("use"))) for s in want for _ in range(max(1, min(8, int(body.get("count") or 1))))]
            got = [queue.submit(j).public() for j in jobs]
            return {**got[0], "count": len(got), "ids": [x["id"] for x in got]}


def pin(projects: ProjectStore, job: Job) -> None:
    """Called when a board is drawn: it is its shot's picture from now on."""
    m, pr = job.meta["board"], projects.get(job.meta["project"])
    projects.apply(pr.id, "set_board", {"shot": m["shot"], "file": pr.rel(Path(job.output)), "route": m["route"], "use": m["use"]}, undoable=False)
