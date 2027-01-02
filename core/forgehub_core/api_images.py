"""Routes for the picture workspace, the characters and RefMod files."""
from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException

from .api_storyboard import plain_errors
from .characters import MADE_FROM, Shelf
from .engines import image_ops as ops
from .engines.compile_image import asked_size, by_outline, ideogram_size, image_size, is_ideogram, missing_image_inputs, picture_of, tool_of
from .engines.compile_upscale import compile_upscale, out_ext
from .engines.compile_video import budget_arg, is_audio, is_video, parse_ref
from .engines.params import ImageParams, UpscaleParams
from .jobs import Job, JobQueue
from .projects import ProjectStore, new_id, slug
from .render_jobs import NotReady, Renderer, batch_seeds
from .writer.ideogram import magic_prompt, past_edges

CONCEPTS = ("character", "object", "scene", "motion", "audio")


def refmod_command(tela_exe: str, body: dict, refs: list[str], out: Path, *, mask: str = "", text_encoder: str = "", vram_gb: float = 0,
                   text_quant: str = "auto", device: int = 0) -> list[str]:
    cmd = [tela_exe, "refmod", *(["--device", str(device)] if device > 0 else [])]
    if text_encoder:
        cmd += ["--text-encoder", text_encoder]
    if text_quant != "auto":
        cmd += ["--quant", f"text={text_quant}"]
    if vram_gb > 0:
        cmd += ["--vram-budget", budget_arg(vram_gb)]
    size = str(body.get("size") or "1mp")
    for r in refs:
        cmd += ["--ref", r if is_video(r) or is_audio(r) else f"{r}:{size if size in ('match', 'max') else '1mp'}"]
    if mask:
        cmd += ["--mask", mask]
    if body.get("concept") in CONCEPTS:
        cmd += ["--concept", body["concept"]]
    for flag, key in (("--description", "desc"), ("--retention", "retention")):
        if str(body.get(key) or "").strip():
            cmd += [flag, str(body[key]).strip()]
    if body.get("dtype") in ("f32", "f16", "bf16"):
        cmd += ["--dtype", body["dtype"]]
    return [*cmd, "--name", out.stem, "-o", str(out)]


def add_image_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, *, settings: Callable, models: Callable[..., dict],
                     data_dir: Path) -> None:
    shelf = Shelf(data_dir / "characters")

    def full(pid: str) -> Callable[[str], str]:
        return renderer.absolute(projects.get(pid))

    @app.post("/api/projects/{pid}/images/render")
    def render_images(pid: str, body: dict):
        """{params, parent}: as many pictures as the batch count says."""
        with plain_errors():
            return [queue.submit(j).public() for j in renderer.images(pid, body)]

    @app.post("/api/projects/{pid}/images/command")
    def image_command(pid: str, body: dict):
        with plain_errors():
            job = renderer.image_job(pid, body)
        texts = {"@" + f: Path(f).read_text(encoding="utf-8") for f in job.temp_files if f.endswith(".txt")}
        for f in job.temp_files:
            Path(f).unlink(missing_ok=True)
        return {"commands": [[texts.get(a, a) for a in job.command]]}

    @app.post("/api/projects/{pid}/assets/{aid}/upscale")
    def upscale_asset(pid: str, aid: str, body: dict):
        """A file of the project enlarged or interpolated into a new file: {params}."""
        with plain_errors():
            return queue.submit(upscale_job(pid, {**body, "file": projects.get(pid).asset(aid)["file"]})).public()

    @app.post("/api/projects/{pid}/upscale")
    def upscale_file(pid: str, body: dict):
        """The upscale page: {file, params}, once per seed of the batch."""
        with plain_errors():
            p = body.get("params") or {}
            return [queue.submit(j).public() for j in [upscale_job(pid, {**body, "params": {**p, "seed": s, "batch_count": 1}}) for s in batch_seeds(p)]]

    @app.post("/api/projects/{pid}/upscale/command")
    def upscale_command(pid: str, body: dict):
        with plain_errors():
            job = upscale_job(pid, body)
            then = follow_up(pid, {"file": job.output}, job.meta.get("then")) if job.meta.get("then") else None
        return {"commands": [job.command, *([then.command] if then else [])]}

    def upscale_job(pid: str, body: dict) -> Job:
        pr, s = projects.get(pid), settings()
        given, src = body.get("params") or {}, full(pid)(str(body.get("file") or ""))
        if not body.get("file") or (body.get("made") is None and not Path(src).is_file()):
            raise ValueError(f"file not found: {body.get('file') or ''}")
        a = next((x for x in pr.data["assets"] if str(pr.abs(x["file"])) == src), {})
        take = next((f"{x['name']} · #{k['no']}" for x in pr.data["shots"].values() for k in x["takes"] if str(pr.abs(k["file"])) == src), "")
        p = UpscaleParams(**{**given, "input_path": src, "refvsr_ref": full(pid)(given["refvsr_ref"]) if given.get("refvsr_ref") else ""})
        rife = p.upscaler == "rife"
        if rife and not is_video(src):
            raise ValueError(f"only a video can be interpolated: {Path(src).name}")
        out = str(projects.take_path(pid, slug(p.out_name) if p.out_name.strip() else "up", out_ext(src)))
        cmd = compile_upscale(p, renderer.ctx(), out, ffmpeg=s.resolved_ffmpeg()).cmd
        return Job(kind="tela", title=p.out_name.strip() or f"{a.get('name') or take or Path(src).stem} · {p.upscaler}", command=cmd, env=renderer.env(), output=out,
                   params={**(a.get("params") or {}), "upscale": p.model_dump()}, remake=lambda: upscale_job(pid, body),
                   meta={"project": pid, "says": "" if rife else "upscaling", "asset": {"parent": a.get("id", ""), "bin": a.get("bin", ""), "label": "rife" if rife else "upscale"},
                         **({"then": p.model_dump()} if p.then_fps and not rife and is_video(src) else {})})

    def follow_up(pid: str, body: dict, p: dict) -> Job:
        """The interpolation asked for along with an upscale, now that its result is there."""
        name = str(p.get("out_name") or "").strip()
        body = {**body, "params": {"upscaler": "rife", "interp_fps": p["then_fps"], "crf": p["crf"], "out_name": f"{name} · rife" if name else ""}}
        job = upscale_job(pid, {**body, "made": False} if not Path(full(pid)(body["file"])).is_file() else body)
        job.request = {"id": job.id, "path": f"/api/projects/{pid}/upscale", "body": body}
        return job
    app.state.follow_up = follow_up

    @app.post("/api/projects/{pid}/images/magic-prompt")
    def magic(pid: str, body: dict):
        """The picture page's prompt in the form Ideogram reads; the language model sees what the image model will get, and which part changes."""
        p, path = ImageParams(**(body.get("params") or {})), full(pid)
        tool, pic, ideogram = tool_of(p), picture_of(p), is_ideogram(p.checkpoint)
        size = asked_size(p, ops.size_of(path(pic)) if pic and p.aspect == "source" else None, ideogram) or image_size(p.aspect, p.megapixels, p.size)
        size = ideogram_size(size) if ideogram else size
        refs = [path(parse_ref(x)["path"]) for x in p.ref_images if x.strip()]
        file = lambda spec: {**spec, **{k: path(spec[k]) for k in ("src", "mask") if spec.get(k)}}      # noqa: E731
        with plain_errors(), tempfile.TemporaryDirectory(prefix="forgehub_write_") as tmp:
            stem = str(Path(tmp) / "x")
            if need := [k for k in missing_image_inputs(p) if k in ("outpaint", "box_edit", "canvas_path")]:
                raise NotReady(need)
            if tool == "outpaint":
                return {"prompt": past_edges(p.prompt, ops.outpaint_prepare(file(p.outpaint), stem)["canvas"])}
            if tool == "box":
                spec = file(p.box_edit)
                b = (ops.outline_prepare if by_outline(spec) else ops.box_prepare)(spec, stem)
                if by_outline(spec):
                    red = ops.reddened(b["piece"], f"{stem}_red.png", mask=b["mask"])
                else:
                    (x0, y0, x1, y1), (w, h) = b["ctx"], ops.size_of(b["piece"])
                    red = ops.reddened(b["piece"], f"{stem}_red.png", box=[round((v - o) * k) for v, o, k in zip(b["box"], (x0, y0) * 2, (w / (x1 - x0), h / (y1 - y0)) * 2)])
                return {"prompt": magic_prompt(p.prompt, [b["piece"], *(r for r in refs if r != b["src"])][:9], "", marked=red)}
            if tool == "inpaint":
                canvas = path(p.canvas_path)
                red = ops.reddened(canvas, f"{stem}_red.png", mask=path(p.mask_path)) if p.mask_path.strip() else ""
                return {"prompt": magic_prompt(p.prompt, refs, "x".join(map(str, ops.size_of(canvas))), seen=canvas, marked=red)}
            return {"prompt": magic_prompt(p.prompt, refs, size, boxes=ops.layout_prompt(p.layout_boxes).splitlines() if tool == "layout" else None)}

    # ---- characters shared between projects ----------------------------------------------------------
    @app.get("/api/characters")
    def shelf_list():
        return shelf.list()

    @app.post("/api/projects/{pid}/characters/{cid}/shelve")
    def shelve(pid: str, cid: str):
        with plain_errors():
            c = next((x for x in projects.get(pid).data["characters"] if x["id"] == cid), None)
            if c is None:
                raise HTTPException(404, "no such character")
            pr = projects.get(pid)
            s = next((x for x in pr.data.get("sets") or [] if x["id"] == c.get("set") and x["built"]), None)
            kept = shelf.save(c, full(pid), (s, pr.folder / "sets" / s["id"]) if s else None)
            projects.apply(pid, "update_character", {"id": cid, "shelf": kept["id"]}, undoable=False)
        return shelf.list()

    @app.post("/api/projects/{pid}/characters/take")
    def take_character(pid: str, body: dict):
        """{id}: a character from the shelf comes into the project; one that is already here is brought up to date."""
        with plain_errors():
            try:
                c = shelf.get(str(body.get("id", "")))
            except KeyError:
                raise HTTPException(404, "no such character") from None
            pr = projects.get(pid)
            files = [*c["refs"], *([c["voice"]] if c["voice"] else [])]
            made = projects.import_files(pid, [str(Path(c["folder"]) / f) for f in files], "角色") if files else []
            new = [a["file"] for a in made]
            fields = {"desc": c["desc"], "refs": new[:len(c["refs"])], "voice": new[-1] if c["voice"] else "", "refmods": c["refmods"], "shelf": c["id"], **{k: c[k] for k in MADE_FROM if c.get(k)}}
            here_as = dict(zip(c["refs"], fields["refs"]))
            fields["main"] = [here_as[f] for f in c.get("main") or [] if f in here_as]
            fields["refmods"] = [{**m, **({"of": [here_as.get(f, f) for f in m["of"]]} if m.get("of") else {})} for m in c["refmods"]]
            here = next((x for x in pr.data["characters"] if x.get("shelf") == c["id"]), None)
            built = {}
            if c.get("set"):                                      # a folder of its own: what the project has of it stays for undo
                sid = new_id("s3")
                shutil.copytree(Path(c["folder"]) / "set", pr.folder / "sets" / sid)
                old = re.compile(r"^sets/[^/]+/")
                moved = lambda x: old.sub(f"sets/{sid}/", x) if isinstance(x, str) else {k: moved(v) for k, v in x.items()} if isinstance(x, dict) else [moved(v) for v in x] if isinstance(x, list) else x      # noqa: E731
                built = {"set": {"id": sid, **moved(c["set"])}}
            if here:
                projects.apply(pid, "take_place" if built else "update_character", {"id": here["id"], **fields, **built})
                return {"id": here["id"]}
            name, n = c["name"], 2
            while any(x["name"] == name for x in pr.data["characters"]):
                name, n = f"{c['name']}{n}", n + 1
            return {"id": projects.apply(pid, "take_place" if built else "add_character", {"name": name, **fields, **built})}

    @app.delete("/api/characters/{sid}")
    def unshelve(sid: str):
        try:
            shelf.delete(sid)
        except KeyError:
            raise HTTPException(404, "no such character") from None
        return shelf.list()

    # ---- RefMods ----------------------------------------------------------------------------------------
    def refmod_dir() -> Path:
        roots = settings().model_roots
        if not roots:
            raise HTTPException(400, "no model folder")
        return Path(roots[0]) / "refmods"

    @app.post("/api/projects/{pid}/refmod")
    def make_refmod(pid: str, body: dict):
        """{character: it becomes theirs, name, refs, mask, concept, desc, retention, size, dtype, text_encoder}: the references encoded once, as a file."""
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(body.get("name") or "")).removesuffix(".safetensors").strip(". ")
        path = full(pid)
        refs = [path(x) for x in body.get("refs") or [] if str(x).strip()]
        if not name or not refs:
            raise HTTPException(422, {"missing": ["name" if not name else "ref_items"], "reminders": []})
        out = refmod_dir() / f"{name}.safetensors"
        if out.exists() and not body.get("replace"):
            raise HTTPException(409, f"exists:{out.name}")
        s, ctx = settings(), renderer.ctx()
        te = str(body.get("text_encoder") or "")
        cmd = refmod_command(s.tela_exe, body, refs, out, mask=path(body["mask"]) if body.get("mask") else "", vram_gb=s.vram_budget_gb,
                             text_encoder=(ctx.resolve("text_encoder", te) or te) if te else "", text_quant=s.text_quant, device=s.gpu_device)
        def make() -> Job:
            return Job(kind="tela", title=f"RefMod · {name}", params={}, command=cmd, env=renderer.env(), output=str(out), meta={"rescan": True, "project": pid, "refmod": out.name, **({"refmod_for": {"id": str(body["character"]), "refs": [str(x) for x in body.get("refs") or []]}} if body.get("character") else {})}, remake=make)
        return queue.submit(make()).public()

    @app.delete("/api/refmods/{name:path}")
    def delete_refmod(name: str):
        hit = next((m for m in models().get("refmod", []) if m["name"] == name), None)
        if hit is None:
            raise HTTPException(404, "no such RefMod")
        Path(hit["path"]).unlink()
        return {k: v for k, v in models(True).items() if not k.startswith("_")}
