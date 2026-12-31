"""Pictures a shot needs before it is rendered: the rough cut of a reframed clip and its finished first moment, and keyframes for a swap."""
from __future__ import annotations

import secrets
from pathlib import Path
from typing import Callable

from fastapi import FastAPI
from PIL import Image

from . import routes as R
from .api_boards import KEEP_OUT
from .api_storyboard import plain_errors
from .engines import reframe as RF
from .engines.compile_video import is_audio, is_video, parse_ref, shown_size
from .engines.params import SwapParams, VideoParams
from .engines import swap_still as ST
from .engines.segments import clip_range
from .engines.swap import swap_size
from .engines.swap_prompt import keyframe_at, new_place, people, swap_images
from .engines.shot_render import NotReady
from .jobs import Job, JobQueue
from .media_tools import run_ffmpeg
from .projects import ProjectStore
from .render_jobs import Renderer


def add_reframe_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, *, media: Callable[[str], dict], data_dir: Path) -> None:
    def ready(pid: str, body: dict) -> tuple[VideoParams, dict]:
        full, p = renderer.absolute(projects.get(pid)), VideoParams(**{**body, "video_submode": "reframe"})
        if gone := RF.missing(p):
            raise NotReady(missing=gone)
        p = p.model_copy(update={"rf_src": full(parse_ref(p.rf_src)["path"]), "rf_regions": [{**r, "mask": full(str(r["mask"]))} for r in RF.regions(p)]})
        return p, RF.prepare(p, probe=media, ffmpeg=renderer.ffmpeg(), folder=data_dir / "reframe")

    @app.post("/api/projects/{pid}/reframe/prepare")
    def prepare(pid: str, body: dict):
        """{params}: the rough cut, its mask and first moment as files, and the prompt built from the form."""
        with plain_errors():
            p, made = ready(pid, body.get("params") or {})
            return made | {"prompt": RF.prompt(p, at=made["at"], sound=made["sound"])}

    def first_job(pid: str, body: dict) -> Job:
        pr = projects.get(pid)
        p, made = ready(pid, body.get("params") or {})
        image = {k: v for k, v in (body.get("image") or {}).items() if not k.startswith("_") and k not in KEEP_OUT}
        if not str(image.get("checkpoint") or ""):
            raise NotReady(missing=["image_model"])
        pics = [x for x in p.ref_items if x.strip() and not is_video(x) and not is_audio(x)]
        job = renderer.image_job(pid, {"name": f"{pr.shot(str(body['shot']))['name']} · 首帧", "params": {
            **image, "image_submode": "inpaint", "canvas_path": made["still"], "mask_path": made["still_mask"], "mask_invert": False, "mask_grow": 0, "mask_feather": 0,
            "denoise": 1.0, "facefix": False, "ref_image": "", "ref_images": pics, "aspect": "custom", "size": made["size"], "batch_count": 1, "seed": -1, "prompt": RF.still_prompt(p)}})
        job.meta["asset"] |= {"label": "reframe", "bin": "首帧"}
        job.meta["first_of"] = {"shot": str(body["shot"]), "route": str(body.get("route") or "")}
        job.remake = lambda: first_job(pid, body)
        return job

    @app.post("/api/projects/{pid}/reframe/first")
    def first(pid: str, body: dict):
        """{shot, route, params, image: the picture page's settings}: the first moment with the grey part filled in; the shot gets it when it is done."""
        with plain_errors():
            return queue.submit(first_job(pid, body)).public()

    # ---- a frame of the clip with the new characters in it ----------------------------------------
    def keyframe_job(pid: str, body: dict) -> Job:
        pr = projects.get(pid)
        full, p, at = renderer.absolute(pr), SwapParams(**(body.get("params") or {})), max(0, int(body.get("at") or 0))
        image, checkpoint = body.get("image") or {}, str(body.get("checkpoint") or "")
        cast, pictures = people(p), swap_images(p)
        place = new_place(p) if p.swap_engine == "viggle_edit" else 0                        # a new background as well: its picture goes along, and words do it all
        words = body.get("by") == "prompt" or place > 0
        marks = not words and (body.get("picks") is not None or len(cast) > 1)               # one person alone in the frame needs none
        picks = [(who, shape) for who, shape in zip(cast, body.get("picks") or []) if shape] if marks else [(who, None) for who in cast]
        lora = "" if words else renderer.ctx().resolve("lora", ST.LORA)
        gone = [k for k, bad in (("guide_video", not p.guide_video.strip()), ("role_image", not p.role_image.strip()), ("image_model", not checkpoint),
                                 ("swap_lora", not words and not lora), ("swap_picks", not picks or len(picks) > ST.MOST)) if bad]
        if gone:
            raise NotReady(missing=gone)
        src = full(parse_ref(p.guide_video)["path"])
        info = media(src) or {}
        w, h = ST.paint_size(*map(int, swap_size(p, info).split("x")))
        start = clip_range(p, info)[0] / 24
        still = data_dir / "reframe" / f"key_{secrets.token_hex(6)}.png"
        run_ffmpeg([renderer.ffmpeg(), "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", src, "-vf",
                    f"fps=24,select=gte(n\\,{at}),scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1", "-frames:v", "1", str(still)], still)
        if marks:
            with Image.open(still) as f:
                ST.marked(f, [ST.cropped(shape, shown_size(info), (w, h)) for _, shape in picks]).save(still, compress_level=1)
        faces = [full(parse_ref(pictures[who["picture"] - 1])["path"]) for who, _ in picks]
        text = ST.prompt([who["desc"] if faces.count(face) > 1 else "" for (who, _), face in zip(picks, faces)], str(body.get("note") or ""), marks, [who["who"] for who, _ in picks] if words else None)
        if place:
            faces, own = list(dict.fromkeys(faces)), faces
            text = ST.placed_prompt([(who["who"], who["desc"], faces.index(face) + 2) for (who, _), face in zip(picks, own)], len(faces) + 2, str(body.get("note") or ""),
                                    str(body.get("place_new") or ""), str(body.get("place_old") or ""))
            faces.append(full(parse_ref(pictures[place - 1])["path"]))
        job = renderer.image_job(pid, {"name": f"{pr.shot(str(body['shot']))['name']} · 融图 {at}", "params": {
            **ST.settings(image, checkpoint, lora), "ref_images": [str(still), *faces], "aspect": "custom", "size": f"{w}x{h}", "batch_count": 1, "seed": -1,
            "prompt": text}})
        job.meta["asset"] |= {"label": "keyframe", "bin": "首帧融图", "frame_of": f"{parse_ref(p.guide_video)['path']}#{start:g}+{at}"}
        job.meta["keyframe_of"] = {"shot": str(body["shot"]), "route": str(body.get("route") or ""), "at": at}
        job.remake = lambda: keyframe_job(pid, body)
        return job

    @app.post("/api/projects/{pid}/swap/keyframe")
    def keyframe(pid: str, body: dict):
        """{shot, route, params, at: frame of the clip, picks: the outline of each person who is replaced (see face/people; null: not in this frame),
        none at all when the frame shows only that one person, by: "prompt" = without the LoRA, in words alone, checkpoint: an H3-Image one,
        image: the picture page's settings, note}: the frame repainted with the new characters; the swap gets it as a keyframe."""
        with plain_errors():
            return queue.submit(keyframe_job(pid, body)).public()

    def hang(job: Job) -> None:
        """The painted frame joins the swap's pictures, in place of an older one of the same moment."""
        m, pr = job.meta["keyframe_of"], projects.get(job.meta["project"])
        p = R.params_of(pr.data, renderer.route_of(pr, m["shot"], m["route"]), m["shot"])
        role = f"keyframe:{m['at']}"
        files, roles = list(p.get("extra_ref_images") or []), list(p.get("extra_ref_roles") or [])
        rows = [(f, roles[i] if i < len(roles) else "outfit") for i, f in enumerate(files) if f]
        rows = [(f, r) for f, r in rows if keyframe_at(r) != m["at"]][:5] + [(pr.rel(Path(job.output)), role)]
        projects.apply(pr.id, "update_shot", {"id": m["shot"], "route": m["route"], "params": {"extra_ref_images": [f for f, _ in rows], "extra_ref_roles": [r for _, r in rows]}}, undoable=False)
    app.state.hang_keyframe = hang
