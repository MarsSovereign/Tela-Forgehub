"""The character room: a character's pictures and voice made inside the program, from its description."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException

from .api_storyboard import plain_errors
from .engines.compile_image import is_ideogram
from .jobs import Job, JobQueue
from .projects import ProjectError, ProjectStore
from .render_jobs import NotReady, Renderer
from .writer.cast import write_cast

PLAIN = "Plain light grey seamless background, soft even light, sharp focus, no text, no watermark, no props."
# (shape, what the picture shows). The pictures after the first are drawn from the ones that are there, so it stays the same person.
VIEWS: dict[str, tuple[str, str]] = {
    "face": ("3:4", "Close-up portrait, only the head and shoulders inside the frame, cropped at the chest, nothing below the chest is seen; facing the camera, neutral relaxed expression, the whole face and hair visible."),
    "body": ("9:16", "Full-length picture, standing upright, front view, arms relaxed at the sides, the whole figure from the top of the head to the shoes inside the frame."),
    "four": ("2560x1280", "A character reference sheet on one plain white background: the same character four times next to each other, each view once. From left to right: first a large close-up portrait of only the head and shoulders, facing the camera, "
             "cropped at the upper chest, filling the whole height of the left quarter, the head several times larger than the heads of the other three; second the full body from the front, standing upright, arms relaxed; third the full body in strict side profile; "
             "fourth the full body seen from behind. The three full-length figures are equally tall, stand on the same level from head to shoes and do not touch each other. The same face, hair, clothes and proportions in all four views. No text, no labels, no lines, no frames."),
    "sheet": ("16:9", "Turnaround sheet: the same character three times next to each other at the same size, full length: front view, side view, back view."),
    "moods": ("16:9", "Expression sheet: the same face five times next to each other at the same size: smiling, laughing, sad, angry, surprised."),
    "wide": ("16:9", "Wide establishing view from eye level that shows the whole place."),
    "reverse": ("16:9", "Reverse angle: the camera has moved to the far end of the place and turned around 180 degrees. The furniture is seen from behind in the foreground, and beyond it what was behind the camera before. The wall that closes the first view is now behind the camera and not visible. The same materials, colours and lamps."),
    "item": ("1:1", "This one object alone, whole inside the frame, seen at three quarters from slightly above."),
    "angles": ("16:9", "The same object three times next to each other at the same size: front view, side view, back view."),
}
FRESH = ("face", "wide", "item")          # drawn from the words, with the pictures that are there beside them
OF: dict[str, tuple[str, ...]] = {"": ("four", "face", "body", "sheet", "moods"), "place": ("wide", "reverse"), "prop": ("item", "angles")}
EMPTY = "Nobody in it, no people, no animals, no text, no watermark. Sharp focus throughout."
ALONE = "Plain light grey seamless background, soft even light, sharp focus, no hands, no text, no watermark, nothing else in the picture."
FROM = ("command", "params", "pre", "stage2", "post", "temp_files", "output")


def view_prompt(c: dict, view: str, named: bool, seen: str = "") -> str:
    """named: the @name brings the description and the pictures along when the job starts. seen: what the prompt calls the first picture there is, for the views in FRESH."""
    head = c.get("head") if view == "face" and isinstance(c.get("head"), dict) else None
    desc = head["text"] if head and head.get("text") and head.get("of") == c.get("desc") else c.get("desc") or ""      # shoes in the text make a portrait show them
    if view == "reverse" and named and isinstance(c.get("head"), dict) and c["head"].get("text") and c["head"].get("of") == c.get("desc"):
        desc = c["head"]["text"].strip().rstrip(".。")
        return " ".join(x for x in (f"{c['style'].strip().rstrip('.。')}." if (c.get("style") or "").strip() else "", f"Reverse angle of @{c['name']}: the camera has moved to its far end and turned around 180 degrees. It now sees {desc}. The wall that closes the first view is behind the camera and not visible.", EMPTY) if x)
    who = f"@{c['name']}" if named else desc.strip().rstrip(".。")
    style = (c.get("style") or "").strip().rstrip(".。")
    say = [f"{who[:1].upper()}{who[1:]}.", VIEWS[view][1], *([{"place": f"It is the place shown in {seen}.", "prop": f"It is the object shown in {seen}."}.get(c.get("kind") or "", f"It is the same person as in {seen}: the same face and hair.")] if seen else [])]
    if (named or seen) and view in ("face", "body", "item"):              # a sheet among the pictures is not to be copied
        say.append("One single picture that shows this once, not a sheet of several views.")
    return " ".join(x for x in (f"{style}." if style else "", *(say[::-1] if view == "face" else say), "" if view == "four" else {"place": EMPTY, "prop": ALONE}.get(c.get("kind") or "", PLAIN)) if x)


def add_cast_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, *, voice_job: Callable[..., Job]) -> None:
    def person(pid: str, cid: str) -> dict:
        c = next((x for x in projects.get(pid).data["characters"] if x["id"] == cid), None)
        if c is None:
            raise ProjectError(f"no such character: {cid}")
        return c

    def picture(pid: str, cid: str, view: str, image: dict, prompt: str = "", seed: int = -1) -> Job:
        """Its command is made when its turn comes: by then the portrait before it is there to go by."""
        def body() -> dict:
            c = person(pid, cid)
            others = [f for f in c.get("refs") or [] if f != (c.get("looks") or {}).get(view)]
            named, beside = bool(others) and view not in FRESH, others[:4] if view in FRESH else []
            seen = "" if not beside else "the first image" if is_ideogram(str(image.get("checkpoint") or ""), renderer.ctx()) else "<Picture 1>"
            text = prompt or view_prompt(c, view, named, seen)
            shape = VIEWS[view][0]
            return {"params": {**{k: v for k, v in image.items() if k not in ("outpaint", "box_edit", "layout_boxes")}, "image_submode": "standard", "snapback": "off", "canvas_path": "", "mask_path": "", "ref_image": "", "ref_images": beside, "facefix": False,
                               "batch_count": 1, "seed": seed, **({"aspect": "custom", "size": shape} if "x" in shape else {"aspect": shape}), "prompt": text}, "name": f"{c['name']} · {NAMES[view]}", "views": True}

        def build() -> dict:
            made = renderer.image_job(pid, body())
            return {k: getattr(made, k) for k in FROM}
        j = renderer.image_job(pid, body())
        for f in j.temp_files:                                     # only a test that everything needed is there
            Path(f).unlink(missing_ok=True)
        j.temp_files, j.build = [], build
        j.meta["asset"] |= {"label": "character", "bin": {"place": "场景", "prop": "道具"}.get(person(pid, cid).get("kind") or "", "角色")}
        j.meta["character"] = {"id": cid, "view": view}
        j.remake = lambda: picture(pid, cid, view, image, prompt)
        return j

    @app.post("/api/projects/{pid}/cast/write")
    def write(pid: str, body: dict):
        """{text, many, style, draft, kind, voice: false leaves out how it sounds}: characters thought out from a line, or all of a script. Nothing is stored."""
        with plain_errors():
            pr = projects.get(pid)
            many = bool(body.get("many"))
            return {"people": write_cast(str(body.get("text") or ""), many=many, style=str(body.get("style") or ""), draft=body.get("draft") or None, kind=str(body.get("kind") or ""),
                                         known=[c for c in pr.data["characters"] if c.get("desc")] if many else None, voice=body.get("voice") is not False)}

    @app.post("/api/projects/{pid}/characters/{cid}/make")
    def make(pid: str, cid: str, body: dict):
        """{views: [four | face | body | sheet | moods, wide | reverse, item | angles], voice: bool, image: the picture form's settings, prompts: {view: text}, count}"""
        with plain_errors():
            c = person(pid, cid)
            views = [v for v in OF[c.get("kind") or ""] if v in (body.get("views") or [])]
            image = {k: v for k, v in (body.get("image") or {}).items() if not k.startswith("_")}
            miss = ["desc"] if not (c.get("desc") or "").strip() and any(not (body.get("prompts") or {}).get(v) for v in views) else []
            miss += ["image_model"] if views and not str(image.get("checkpoint") or "") else []
            miss += ["voice_say"] if body.get("voice") and not (c.get("voice_say") or "").strip() and not c.get("voice_id") else []
            miss += ["line"] if body.get("voice") and not (c.get("line") or "").strip() else []
            if miss:
                raise NotReady(missing=miss)
            jobs = [picture(pid, cid, v, image, str((body.get("prompts") or {}).get(v) or "")) for v in views for _ in range(max(1, min(8, int(body.get("count") or 1))))]
            if body.get("voice"):
                jobs.append(voice_job(pid, cid, fresh=bool(body.get("fresh"))))
            return [queue.submit(j).public() for j in jobs]


NAMES = {"four": "四视图", "face": "正脸", "body": "全身", "sheet": "三视图", "moods": "表情", "wide": "全景", "reverse": "反打", "item": "正面", "angles": "多角度", "voice": "音色"}


def attach_refmod(projects: ProjectStore, job: Job) -> None:
    m = job.meta["refmod_for"]
    if any(c["id"] == m["id"] for c in projects.get(job.meta["project"]).data["characters"]):       # else deleted meanwhile; the file is there all the same
        projects.apply(job.meta["project"], "attach_refmod", {"id": m["id"], "file": job.meta["refmod"], "refs": m["refs"]}, undoable=False)


def attach(projects: ProjectStore, job: Job) -> None:
    """Called when the job is done: the picture or the recording becomes the character's."""
    m = job.meta["character"]
    pr = projects.get(job.meta["project"])
    projects.apply(pr.id, "attach_look", {"id": m["id"], "view": m["view"], "file": pr.rel(Path(job.output)), **({"voice_id": m["voice_id"]} if m.get("voice_id") else {})}, undoable=False)
