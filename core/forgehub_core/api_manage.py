"""Models to download and squeeze, the computer's state and repairs, disk space, results of all projects, new versions."""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from typing import Callable

import requests
from fastapi import FastAPI, HTTPException

from . import __version__, downloads as D, repair, storage
from .jobs import Canceled, Job, JobQueue
from .projects import ProjectError, ProjectStore
from .render_jobs import Renderer

TELA_REPO = "sfumato-ai/tela"
OWN_REPO = "MarsSovereign/Tela-Forgehub"


def numbers(v: str) -> tuple[int, ...]:
    """To compare by. A test version (-alpha, -beta, -beta.2, -rc) comes before the finished one of the same number."""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)[.-]?(\d*))?", v or "")
    return (*(int(n) for n in m.groups()[:3]), ("alpha", "beta", "rc", None).index(m[4]), int(m[5] or 0)) if m else ()


def newer(a: str, b: str) -> bool:
    x, y = numbers(a), numbers(b)
    return bool(x and y) and x > y


def add_manage_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, *, settings: Callable, update_settings: Callable[[dict], None], models: Callable[..., dict],
                      tela_version: Callable[[], str], data_dir: Path) -> None:
    tools = data_dir / "tools"
    repair.on_path(tools)
    seen: dict = {}

    def root() -> Path:
        roots = settings().model_roots
        if not roots:
            raise HTTPException(400, "no model folder")
        return Path(roots[0])

    def loading(job: Job, report: Callable) -> tuple[Callable, Callable]:
        last = [0.0]

        def told(done: int, total: int, speed: float) -> None:
            if time.time() - last[0] > .5 or done == total:
                last[0] = time.time()
                job.step = f"{done / 2**30:.2f} / {total / 2**30:.2f} GB · {speed / 2**20:.1f} MB/s"
                report(done / total if total else None, "downloading")
        return told, lambda: job.status == "canceled"

    @app.get("/api/library")
    def library():
        """The catalogue, with what is already here."""
        have = D.installed(settings().model_roots)
        busy = {j.meta["model"]: j.id for j in list(queue.jobs.values()) if j.meta.get("model") and j.status in ("queued", "running")}
        place = {i: (n, name, must) for n, (name, must, ids) in enumerate(D.SECTIONS) for i in ids}
        order = [i for _, _, ids in D.SECTIONS for i in ids]
        return [{k: x[k] for k in ("id", "name", "category", "filename", "size_gb", "desc")} | {"section": place[x["id"]][1], "must": place[x["id"]][2], "also": x["alt_filenames"], "file": have.get(x["id"], ""), "job": busy.get(x["id"], ""), "sources": [s for s, _ in D.urls(x, "auto")]}
                for x in sorted(D.CATALOG, key=lambda x: order.index(x["id"]))]

    @app.post("/api/library/bundle")
    def bundle(body: dict):
        """{precision, uses}: the ids that go together."""
        return D.bundle(str(body.get("precision") or ""), [str(x) for x in body.get("uses") or []])

    @app.post("/api/library/download")
    def download(body: dict):
        """{ids}: a job for each."""
        source, base, out = settings().download_source, root(), []
        busy = {j.meta.get("model") for j in list(queue.jobs.values()) if j.status in ("queued", "running")}
        for item in (x for x in D.CATALOG if x["id"] in (body.get("ids") or []) and x["id"] not in busy):
            def make(item: dict = item) -> Job:
                dst = base / item["category"] / item["filename"]

                def work(job: Job, report: Callable) -> None:
                    told, stop = loading(job, report)
                    last: Exception = OSError("this source does not have the file")
                    for name, url in D.urls(item, source):
                        report(None, "downloading", f"{name}: {url}")
                        try:
                            D.fetch(url, dst, told, stop)
                            if dst.suffix == ".safetensors" and not D.whole(dst):
                                dst.unlink()
                                raise OSError("the file came damaged")
                            return
                        except D.Stopped:
                            raise Canceled from None
                        except (requests.RequestException, OSError) as e:
                            last = e
                            report(None, "downloading", str(e))
                    raise OSError(str(last))
                return Job(kind="download", title=item["name"], params={}, command=[], env={}, output=str(dst), work=work, light=True, meta={"model": item["id"], "rescan": True}, remake=make)
            out.append(queue.submit(make()).public())
        return out

    @app.post("/api/library/quantize")
    def quantize(body: dict):
        """{kind: checkpoint | text_encoder, model, format: int4 | nvfp4, name}: a smaller copy, made here."""
        kind, model, fmt = str(body.get("kind") or "checkpoint"), str(body.get("model") or ""), str(body.get("format") or "")
        if kind not in ("checkpoint", "text_encoder") or fmt not in ("int4", "nvfp4") or not model:
            raise HTTPException(422, {"missing": ["model" if not model else "format"], "reminders": []})
        src = renderer.ctx().resolve(kind, model) or model
        stem = re.sub(r"[_-]?(int8|bf16|convrot|pruned)(?=[_-]|$)", "", Path(src).stem, flags=re.I)
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(body.get("name") or "").removesuffix(".safetensors").strip()) or f"{stem}-local-{fmt}"
        dst = root() / ("text_encoders" if kind == "text_encoder" else "diffusion_models") / f"{name}.safetensors"
        if dst.exists():
            raise HTTPException(409, f"exists:{dst.name}")
        s = settings()
        cmd = [s.tela_exe, "quantize", *(["--device", str(s.gpu_device)] if s.gpu_device else []), "--models", str(root()), "--in", src, "--format", fmt, "-o", str(dst)]

        def make() -> Job:
            return Job(kind="tela", title=f"{fmt.upper()} · {Path(src).stem}", params={}, command=cmd, env=renderer.env(), output=str(dst), meta={"rescan": True}, remake=make)
        return queue.submit(make()).public()

    # ---- the computer ----------------------------------------------------------------------------------------------
    @app.get("/api/doctor")
    def doctor():
        s = settings()
        return repair.doctor(s.tela_exe, renderer.env(), s.resolved_ffmpeg(), s.gpu_device)

    @app.post("/api/repair")
    def fix(body: dict):
        """{what: tela | ffmpeg | cuda}. tela goes into the program's own folder; one that is elsewhere stays as it is."""
        what, home = body.get("what"), data_dir.resolve().parent
        if what not in ("tela", "ffmpeg", "cuda"):
            raise HTTPException(400, "nothing to repair")

        def work(job: Job, report: Callable) -> None:
            told, stop = loading(job, report)
            try:
                if what == "tela":
                    beside = Path(settings().tela_exe).parent.parent / "studio_recipes.json"
                    exe = repair.get_tela(home / "tela", tools, told, stop)
                    update_settings({"tela_exe": exe} | ({"webui_recipes": str(beside)} if beside.is_file() else {}))
                elif what == "ffmpeg":
                    update_settings({"ffmpeg": repair.get_ffmpeg(tools, told, stop)})
                else:
                    repair.get_cuda(settings().tela_exe, tools, told, stop)
            except D.Stopped:
                raise Canceled from None

        def make() -> Job:
            return Job(kind="download", title={"tela": "tela", "ffmpeg": "FFmpeg", "cuda": "CUDA"}[what], params={}, command=[], env={}, output=str(home / "tela" if what == "tela" else tools / what), work=work, light=True, meta={"rescan": True, "part": what}, remake=make)
        return queue.submit(make()).public()

    @app.get("/api/updates")
    def updates(force: bool = False):
        """Only says so; installing is /api/repair."""
        mine = tela_version()
        if force or time.time() - seen.get("at", 0) > 6 * 3600:
            try:
                r = requests.get(f"https://api.github.com/repos/{TELA_REPO}/releases/latest", headers={**D.AGENT, "Accept": "application/vnd.github+json"}, timeout=8)
                r.raise_for_status()
                seen.update(at=time.time(), latest=str(r.json().get("tag_name") or ""), url=str(r.json().get("html_url") or ""), error="")
            except (requests.RequestException, ValueError) as e:
                seen["error"] = str(e)
            try:                                             # its own releases, test versions as well: "latest" would leave those out
                r = requests.get(f"https://api.github.com/repos/{OWN_REPO}/releases?per_page=10", headers={**D.AGENT, "Accept": "application/vnd.github+json"}, timeout=8)
                r.raise_for_status()
                out = [x for x in r.json() if not x.get("draft") and newer(str(x.get("tag_name") or ""), "0.0.0")]
                best = max(out, key=lambda x: numbers(x["tag_name"]), default={})
                seen.update(own=str(best.get("tag_name") or ""), own_url=str(best.get("html_url") or ""))
            except (requests.RequestException, ValueError, AttributeError):
                pass
        own = {"latest": seen.get("own", ""), "url": seen.get("own_url", ""), "newer": newer(seen.get("own", ""), __version__)}
        return {"version": __version__, "own": own, "tela": mine, "latest": seen.get("latest", ""), "url": seen.get("url", ""), "newer": newer(seen.get("latest", ""), mine), "error": seen.get("error", "")}

    # ---- disk space ----------------------------------------------------------------------------------------------
    lock = threading.Lock()

    @app.post("/api/storage/duplicates")
    def duplicates(body: dict | None = None):
        """{share: true} makes equal files share one place; without it they are only counted."""
        with lock:
            groups = storage.duplicates(list(projects.folders().values()))
            if (body or {}).get("share"):
                n, freed = storage.share(groups)
                return {"files": n, "bytes": freed}
            return {"files": sum(len(g) - 1 for g in groups), "bytes": sum(g[0].stat().st_size * (len(g) - 1) for g in groups)}

    # ---- everything that was made ----------------------------------------------------------------------------------
    def all_results() -> list[dict]:
        out = []
        for entry in projects.list():
            try:
                pr = projects.get(entry["id"])
            except ProjectError:
                continue
            base, stars = {"project": pr.id, "project_name": pr.data["name"]}, set(pr.data.get("stars") or [])
            for sid, s in list(pr.data["shots"].items()):
                out += [{**base, "shot": sid, "take": k["id"], "name": s["name"], "path": str(pr.abs(k["file"])), "kind": k["kind"], "created": k.get("created", 0), "duration": k.get("duration", 0), "size": k.get("size", ""),
                         "seconds": k.get("seconds", 0), "stage": k.get("stage", ""), "star": k["id"] in stars, "prompt": str((k.get("params") or {}).get("prompt") or "")[:400]} for k in s["takes"]]
            out += [{**base, "asset": a["id"], "name": a["name"], "path": str(pr.abs(a["file"])), "kind": a["kind"], "created": a.get("created", 0), "duration": a.get("duration", 0), "size": a.get("size", ""), "seconds": a.get("seconds", 0),
                     "stage": "", "star": a["id"] in stars, "prompt": str((a.get("params") or {}).get("prompt") or "")[:400],
                     "cover": str(pr.abs(a["cover"])) if a.get("cover") else ""} for a in pr.data["assets"] if a.get("source") == "generated"]
        return sorted(out, key=lambda x: -x["created"])

    @app.get("/api/results")
    def results(q: str = "", kind: str = "", project: str = "", star: bool = False, offset: int = 0, limit: int = 120):
        """Results of all projects, newest first."""
        words = q.lower().split()
        got = [x for x in all_results() if (not kind or x["kind"] == kind) and (not project or x["project"] == project) and (not star or x["star"])
               and all(w in f"{x['name']} {x['prompt']} {x['project_name']}".lower() for w in words)]
        return {"total": len(got), "items": got[offset:offset + max(1, min(500, limit))]}

    @app.post("/api/results/delete")
    def delete_results(body: dict):
        """{items: [{project, shot, take} | {project, asset}]}: into their projects' trash."""
        n, busy = 0, []
        for x in body.get("items") or []:
            try:
                args = ("delete_take", {"shot": x["shot"], "id": x["take"]}) if x.get("take") else ("delete_asset", {"id": x["asset"]})
                projects.apply(str(x["project"]), *args)
                n += 1
            except (ProjectError, KeyError) as e:
                busy.append(str(e))
        return {"deleted": n, "left": busy}

    @app.get("/api/jobs/{job_id}/log")
    def log(job_id: str):
        job = queue.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "no such job")
        return {"title": job.title, "status": job.status, "command": job.command, "lines": list(job.log)}
