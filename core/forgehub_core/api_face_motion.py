"""Face motion: the head of a performance taken from a video, for shots with references to act like.

Everything it needs is fetched on the user's word: the libraries (their own folder, tools/face/site, apart from the program's),
Google's GNM models (gnm_v4 in the model folder) and, for what asks for them, the models in PARTS. What was tracked is kept in
<data>/face, so a change of look is quick.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import requests
from fastapi import FastAPI, HTTPException

from . import downloads as D, library as LIB
from .api_storyboard import plain_errors
from .audio.programs import EngineError
from .engines import motion as MO
from .engines.compile_video import parse_ref, shown_size
from .engines.prepare_video import MAX_PASS_FRAMES
from .jobs import Canceled, Job, JobQueue
from .projects import ProjectStore, kind_of
from .render_jobs import CannotRender, Renderer
from .scripts import figure
from .writer import face as face_prompt

WORKER = Path(__file__).resolve().parent / "scripts" / "face_worker.py"
LIBS = ("scipy", "numpy", "opencv-python-headless==4.13.*", "ai-edge-litert==2.5.0")
TORCH, CUDA = "2.14.1", "cu130"
# (packages, PyTorch for NVIDIA cards)
PACKAGES = (("https://pypi.org/simple", "https://download.pytorch.org/whl"), ("https://pypi.tuna.tsinghua.edu.cn/simple", "https://mirrors.nju.edu.cn/pytorch/whl"))
# file in gnm_v4: (Hugging Face repository, file there, bytes)
WEIGHTS = {
    "v4_0/gnm_head.npz": ("google/gnm-v4", "v4_0/gnm_head.npz", 53838789),
    "prediction/v4_0/landmarks/head/edge_xxs/metadata.json": ("google/glr-v4", "v4_0/tflite/glr_head_small/metadata.json", 74506),
    "prediction/v4_0/landmarks/head/edge_xxs/model.tflite": ("google/glr-v4", "v4_0/tflite/glr_head_small/model.tflite", 33359088),
    "prediction/v4_0/gmr/head/vit_large/metadata.json": ("google/gmr-v4", "v4_0/tflite/gmr_head/metadata.json", 1615),
    "prediction/v4_0/gmr/head/vit_large/model.tflite": ("google/gmr-v4", "v4_0/tflite/gmr_head/model.tflite", 1872660656),
}
# part: (names it goes by, folder in the model folder, Hugging Face repository, file there, bytes)
PARTS = {
    "people": (("sam3.1_multiplex_fp16.safetensors",), "checkpoints", "Comfy-Org/sam3.1", "checkpoints/sam3.1_multiplex_fp16.safetensors", 1745546848),
    "body": (("sam_3d_body_dinov3_bf16.safetensors",), "sam3dbody", "Comfy-Org/sam-3d-body", "detection/sam_3d_body_dinov3_bf16.safetensors", 2830737652),
    "gnm_body": (("gnm_body_v4_0.npz",), "gnm_v4", "google/gnm-v4", "v4_0/gnm_body.npz", 78725750),
    "depth": (("video_depth_anything_vitl.pth", "video_depth_anything_vits.pth", "video_depth_anything_vitb.pth"), "videodepthanything", "depth-anything/Video-Depth-Anything-Large", "video_depth_anything_vitl.pth", 1538392012),
    "pose": (("dw-ll_ucoco_384_bs5.torchscript.pt",), "dwpose", "hr16/DWPose-TorchScript-BatchSize5", "dw-ll_ucoco_384_bs5.torchscript.pt", 135059124),
    "matte": (("birefnet.safetensors", "BiRefNet_lite.safetensors", "BiRefNet_lite/model.safetensors"), "background_removal", "Comfy-Org/BiRefNet", "background_removal/birefnet.safetensors", 444473596),
}
# how a performance is drawn: the choices of the form, the first one is what is meant without a word
CHOICES = {"look": ("per_person", "gnm_studio", "photo", "wire"), "who": ("1", "L", "R", "LR", "RL", "P"), "shape": ("original", "clean", "photo"), "pose": ("video", "photo"),
           "guide": ("black", "video", "erase"), "fill": ("gray", "black", "blur", "background"), "body": ("", "mhr", "gnm")}
NUMBERS = {"scale": (1.0, .1, 3.0), "move": (1.0, 0.0, 3.0), "hair": (.45, 0.0, 1.5), "long": (0.0, 0.0, 1.5)}
MADE = ("src", "start", "seed", "fine", "picks", *CHOICES, *NUMBERS)
KEEP_DAYS = 30
# what a video can hold that goes by a person or a thing in it: (what its file is called, the models it asks for)
KINDS = {"grey": ("灰模", ("people", "body")), "depth": ("深度", ("depth",)), "pose": ("骨骼", ("people", "pose")), "cut": ("抠像", ("people",)), "swap": ("换人蒙版", ("people",))}
CUTS = {"thing": "抠像", "mask": "蒙版", "rest": "去掉后"}
BACKS = ("green", "black", "white", "grey")
MOTION_FRAMES = 1440                         # a minute: all of it lies in memory


def packages(gpu: bool, source: str) -> list[list[str]]:
    """What pip is asked for, one list per place to get it from."""
    order = PACKAGES[::-1] if source in ("modelscope", "hf_mirror") else PACKAGES
    return [["--index-url", pypi, *(["--extra-index-url", f"{torch}/{CUDA}", f"torch=={TORCH}+{CUDA}"] if gpu else [f"torch=={TORCH}"]), *LIBS] for pypi, torch in order]


def weights_of(roots: list[str]) -> Path | None:
    return next((d for r in roots if all((d := Path(r) / "gnm_v4") and (d / f).is_file() for f in WEIGHTS)), None)


def part_of(part: str, roots: list[str]) -> Path | None:
    """Where a model lies, under whatever folder of the model folders; the skeleton one also where ComfyUI's own preprocessors keep it."""
    names = PARTS[part][0]
    if part == "pose":
        roots = [*roots, *(str(d) for r in roots for up in (Path(r), Path(r).parent) if (d := up / "custom_nodes" / "comfyui_controlnet_aux" / "ckpts").is_dir())]
    for r in roots:
        for n in names:
            if (f := Path(r) / PARTS[part][1] / n).is_file():
                return f
    for r in roots:
        for d, _, files in os.walk(r):
            for n in names:
                if n.rpartition("/")[2] in files and (f := Path(d) / n.rpartition("/")[2]).as_posix().endswith("/" + n):
                    return f
    return None


def choices(body: dict) -> dict:
    """The form as the worker takes it. What does nothing for a choice is left out, so that it makes no second version."""
    o: dict = {k: str(body.get(k) or v[0]) for k, v in CHOICES.items()}
    if any(o[k] not in v for k, v in CHOICES.items()):
        raise ValueError("no such look")
    o |= {k: round(max(a, min(b, float(v if (v := body.get(k)) is not None else d))), 2) for k, (d, a, b) in NUMBERS.items()}
    o |= {"seed": int(body.get("seed") if body.get("seed") is not None else 42), "fine": bool(body.get("fine")),
          "picks": [{"who": int(bool(p["who"])), "at": round(float(p["at"]), 3), "shape": p["shape"]} for p in body.get("picks") or []] if o["who"] == "P" else []}
    if o["who"] == "P" and not o["picks"]:
        raise CannotRender("face_pick")
    numbers = sorted({p["who"] for p in o["picks"]})                   # one of them alone is the first
    for p in o["picks"]:
        p["who"] = numbers.index(p["who"])
    if o["pose"] == "photo":
        o["body"] = ""                                      # the picture has no body to go with the head
    if o["look"] == "wire":
        o |= {"body": "", "shape": "original", "pose": "video", "scale": 1.0}
    if o["body"] == "gnm":
        o |= {"look": "per_person" if o["look"] == "photo" else o["look"], "shape": "original" if o["shape"] == "photo" else o["shape"]}
    return o | ({} if o["shape"] == "clean" else {"seed": 42}) | ({} if o["pose"] == "photo" else {"move": 1.0}) | ({} if o["guide"] == "erase" else {"fill": "gray", "hair": .45, "long": 0.0})


def needs(o: dict) -> list[str]:
    return [*(["people"] if o["picks"] or o["body"] else []), *(["body"] if o["body"] else []), *(["gnm_body"] if o["body"] == "gnm" else [])]


def span(info: dict, start: float, frames: int) -> str:
    """ · 7.0–12.0s, for a part of a video."""
    return "" if start < .05 and frames / 24 > float(info.get("duration") or 0) - .1 else f" · {start:.1f}–{start + frames / 24:.1f}s"


def called(pr, name: str) -> str:
    """What a file of the project goes by there."""
    return next((a["name"] for a in pr.data["assets"] if a["file"] == name and a.get("name")), "") or Path(name).stem


def libraries(site: Path) -> str:
    """gpu | cpu | "" (not there)"""
    try:
        return str(json.loads((site / "forgehub.json").read_text(encoding="utf-8"))["kind"])
    except (OSError, ValueError, KeyError):
        return ""


def add_face_motion_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, *, settings: Callable, data_dir: Path) -> None:
    home, site = data_dir / "face", data_dir / "tools" / "face" / "site"
    in_use = threading.Lock()                       # the libraries: a performance being taken, or other ones coming in

    def sweep() -> None:
        for d in home.glob("*"):
            if d.is_dir() and time.time() - d.stat().st_mtime > KEEP_DAYS * 86400:
                shutil.rmtree(d, ignore_errors=True)
    threading.Thread(target=sweep, daemon=True).start()

    def busy(what: str) -> Job | None:
        return next((j for j in list(queue.jobs.values()) if j.meta.get("face") == what and j.status in ("queued", "running")), None)

    # ---- the two parts it needs -----------------------------------------------------------------------------
    @app.get("/api/face")
    def state():
        j = busy("install")
        roots = settings().model_roots
        return {"libraries": libraries(site), "models": bool(weights_of(roots)), "job": j.id if j else "",
                "parts": {k: {"here": bool(part_of(k, roots)), "bytes": v[4]} for k, v in PARTS.items()}}

    @app.post("/api/face/install")
    def install(body: dict):
        """{gpu, parts, libraries}: gets what is missing; with gpu also in place of the slow libraries. parts: names of PARTS, only these then;
        libraries: with parts, the libraries as well when there are none."""
        if j := busy("install"):
            return j.public()
        roots = settings().model_roots
        if not roots:
            raise HTTPException(400, "no model folder")
        kind, parts = "gpu" if body.get("gpu", True) else "cpu", [x for x in body.get("parts") or [] if x in PARTS]

        def work(job: Job, report: Callable) -> None:
            if parts:
                if body.get("libraries") and not libraries(site):
                    get_libraries(job, report, kind)
                files = {f"{PARTS[x][1]}/{PARTS[x][0][0]}": PARTS[x][2:] for x in parts if not part_of(x, settings().model_roots)}
                return get_models(job, report, Path(roots[0]), files)
            if not libraries(site) or (kind == "gpu" and libraries(site) == "cpu"):
                get_libraries(job, report, kind)
            if not weights_of(settings().model_roots):
                get_models(job, report, Path(roots[0]) / "gnm_v4", WEIGHTS)

        def make() -> Job:
            return Job(kind="download", title="表情迁移组件", params={}, command=[], env={}, output=str(site), work=work, light=True, meta={"face": "install"}, remake=make)
        return queue.submit(make()).public()

    def get_libraries(job: Job, report: Callable, kind: str) -> None:
        new, cache = site.with_name("site.new"), site.with_name("pip")

        def line(x: str) -> None:
            if m := re.match(r"Progress (\d+) of (\d+)", x.strip()):
                done, total = int(m[1]), int(m[2])
                job.step = f"{done / 2**20:.0f} / {total / 2**20:.0f} MB"
                report(done / total if total else None, "downloading")
            elif x.startswith("Installing collected"):
                job.step = ""
                report(1, "installing")
        for want in packages(kind == "gpu", settings().download_source):
            shutil.rmtree(new, ignore_errors=True)
            code = queue.run_command(job, [sys.executable, "-I", "-X", "utf8", "-m", "pip", "install", "--target", str(new), "--cache-dir", str(cache), "--only-binary", ":all:", "--no-compile", "--no-input",
                                           "--disable-pip-version-check", "--progress-bar", "raw", *want], on_line=line)
            if job.status == "canceled":
                raise Canceled
            if code == 0:
                break
        else:
            raise EngineError(next((x for x in reversed(job.log) if "ERROR" in x), "pip"))
        (new / "forgehub.json").write_text(json.dumps({"kind": kind, "torch": TORCH}), encoding="utf-8")
        while not in_use.acquire(timeout=.5):
            if job.status == "canceled":
                raise Canceled
        try:
            shutil.rmtree(site, ignore_errors=True)
            os.replace(new, site)
        finally:
            in_use.release()
        shutil.rmtree(cache, ignore_errors=True)

    def get_models(job: Job, report: Callable, into: Path, files: dict) -> None:
        total = sum(x[2] for x in files.values())
        before, source = 0, settings().download_source
        for name, (repo, path, size) in files.items():
            last: Exception | None = None
            for _, url in [] if (into / name).is_file() else D.urls({"hf_repo": repo, "hf_path": path, "ms_repo": "", "ms_path": ""}, "auto" if source == "modelscope" else source):
                def told(done: int, _all: int, speed: float, base: int = before) -> None:
                    job.step = f"{(base + done) / 2**30:.2f} / {total / 2**30:.2f} GB · {speed / 2**20:.1f} MB/s"
                    report((base + done) / total, "downloading")
                try:
                    D.fetch(url, into / name, told, lambda: job.status == "canceled")
                    last = None
                    break
                except D.Stopped:
                    raise Canceled from None
                except (requests.RequestException, OSError) as e:
                    last = e
            if last:
                raise OSError(str(last))
            before += size

    # ---- the worker -------------------------------------------------------------------------------------------
    def there(want: list[str] | tuple[str, ...], gnm: bool = True) -> dict[str, str]:
        """Where the models lie, as the worker calls them."""
        roots = settings().model_roots
        found = {k: part_of(k, roots) for k in want}
        weights = weights_of(roots)
        if not libraries(site) or (gnm and not weights) or not all(found.values()):
            raise HTTPException(409, "face_parts")
        return {"weights": str(weights or ""), **{{"people": "sam", "body": "sam3d"}.get(k, k): str(v) for k, v in found.items()}}

    def run(ask: dict, out: Path, title: str, pid: str, what: str, result: Callable[[], object], more: dict | None = None) -> dict:
        """The worker as a job; meta.result is what `result` says at the end."""
        note = home / "jobs" / f"{hashlib.sha1(json.dumps(ask, sort_keys=True).encode()).hexdigest()[:16]}.json"

        def work(job: Job, report: Callable) -> None:
            why = ["face_failed"]

            def line(x: str) -> None:
                if m := re.match(r"P ([\d.]+) (\w+)", x):
                    report(float(m[1]), m[2])
                elif m := re.match(r"E (\w+)", x):
                    why[0] = m[1]
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text(json.dumps({**ask, "site": str(site), "ffmpeg": renderer.ffmpeg()}), encoding="utf-8")
            try:
                with in_use:
                    code = queue.run_command(job, [sys.executable, "-I", "-X", "utf8", str(WORKER), str(note)], on_line=line)
            finally:
                note.unlink(missing_ok=True)
            if job.status == "canceled":
                raise Canceled
            if code or not out.is_file():
                if why[0] == "face_failed" and (said := next((x for x in reversed(job.log) if re.match(r"[\w.]*(Error|Exception)\b", x)), "")):
                    raise EngineError(said)
                raise EngineError(why[0])
            job.meta["result"] = result()

        def make() -> Job:
            return Job(kind="face", title=title[:60], params={}, command=[], env={}, output=str(out), work=work, light=libraries(site) == "cpu", meta={"project": pid, "face": what, **({} if what == "extract" else {"brief": True}), **(more or {})}, remake=make)
        return {"result": None, "job": queue.submit(make()).public()}

    def clip(pid: str, name: str) -> tuple[str, dict, int, int]:
        src = renderer.absolute(projects.get(pid))(name)
        if not name or not Path(src).is_file():
            raise CannotRender(f"file not found: {name}")
        info = renderer.media(src)
        w, h = shown_size(info)
        if not w or not h:
            raise CannotRender(f"file not found: {name}")
        return src, info, w, h

    def mark(path: str) -> str:
        st = Path(path).stat()
        return f"{path}|{st.st_size}|{st.st_mtime_ns}"

    # ---- a performance ----------------------------------------------------------------------------------------
    @app.post("/api/projects/{pid}/face/people")
    def people(pid: str, body: dict):
        """{file, at, point?: [x, y], thing?, text?}: who is in that frame, or who lies under a click (0..1); thing: just what is under it, a sleeve
        or a cup; text: whatever it names, in English, commas between several. result: {picture, people: [{score, shape}]}, shape: outlines of 0..1 points."""
        with plain_errors():
            src, _, w, h = clip(pid, str(body.get("file") or ""))
            at, point = max(0.0, float(body.get("at") or 0)), [float(x) for x in body["point"]] if body.get("point") else None
        text = " ".join(str(body.get("text") or "").split())[:200]
        more = {"text": text} if text else {"thing": True} if point and body.get("thing") else {}
        tag = hashlib.sha1(f"{mark(src)}|{at:.3f}|{point}{more or ''}".encode()).hexdigest()[:16]
        out = home / "found" / f"{tag}.json"

        def result() -> dict:
            os.utime(out.parent)
            return {"people": json.loads(out.read_text(encoding="utf-8")), "at": at, "picture": "" if point or text else str(out.with_suffix(".jpg"))}
        if out.is_file():
            return {"result": result(), "job": None}
        ask = {"do": "people", "src": src, "at": at, "point": point, **more, "width": w, "height": h, "picture": str(out.with_suffix(".jpg")), "out": str(out), **there(["people"], False)}
        out.parent.mkdir(parents=True, exist_ok=True)
        return run(ask, out, f"找人 · {Path(src).stem}", pid, "people", result)

    @app.post("/api/projects/{pid}/face/cutout")
    def cutout(pid: str, body: dict):
        """{file, back: white | black}: the picture without its background. result: {file}, not of the project yet."""
        with plain_errors():
            src, _, _, _ = clip(pid, str(body.get("file") or ""))
        back = "black" if body.get("back") == "black" else "white"
        out = home / "cut" / f"{hashlib.sha1(f'{mark(src)}|{back}'.encode()).hexdigest()[:16]}.png"

        def result() -> dict:
            os.utime(out.parent)
            return {"file": str(out)}
        if out.is_file():
            return {"result": result(), "job": None}
        ask = {"do": "cut", "src": src, "back": back, "out": str(out), **there(["matte"], False)}
        out.parent.mkdir(parents=True, exist_ok=True)
        return run(ask, out, f"去背景 · {Path(src).stem}", pid, "cutout", result)

    @app.post("/api/projects/{pid}/face/write")
    def write(pid: str, body: dict):
        """{file, start, seconds, pictures, text, known}: the prompt, written by a model that looks at the pictures and at moments of the video."""
        with plain_errors():
            src, info, _, _ = clip(pid, str(body.get("file") or ""))
            full = renderer.absolute(projects.get(pid))
            return face_prompt.write([full(str(x)) for x in body.get("pictures") or []], src, max(0.0, float(body.get("start") or 0)), float(body.get("seconds") or info.get("duration") or 5),
                                     str(body.get("text") or ""), str(body.get("known") or ""))

    @app.post("/api/projects/{pid}/face/extract")
    def extract(pid: str, body: dict):
        """{file, start, seconds, photos: the reference pictures, and the choices: see CHOICES, NUMBERS, seed, fine, picks: [{who: 0 | 1, at:
        second of the video, shape}]}: {result} when it was made before, else {job}. The job's meta.result is the same: {mesh, over: files,
        frames, seconds, sound: the video has some}. keep: it becomes a file of the project as well, result.file."""
        with plain_errors():
            src, info, w, h = clip(pid, str(body.get("file") or ""))
            start, length = max(0.0, float(body.get("start") or 0)), float(info.get("duration") or 0)
            frames = min(MAX_PASS_FRAMES, round(min(float(body.get("seconds") or length), length - start) * 24))
            o = choices(body)
            full = renderer.absolute(projects.get(pid))
            photos = [full(str(x)) for x in (body.get("photos") or [])[:2]] if "photo" in (o["look"], o["shape"], o["pose"]) else []
            two = len({p["who"] for p in o["picks"]}) == 2 or o["who"] in ("LR", "RL")
            if "photo" in (o["look"], o["shape"], o["pose"]) and (not photos or (two and o["pose"] != "photo" and len(photos) < 2) or not all(Path(x).is_file() for x in photos)):
                raise CannotRender("face_photos")
            if frames < 5:
                raise CannotRender("face_short")
            if any(not start - .05 <= p["at"] <= start + frames / 24 + .05 for p in o["picks"]):
                raise CannotRender("face_pick")                      # picked where the performance does not reach
        tracked = f"{mark(src)}|{start:.3f}|{frames}{'|2' if o['who'] not in ('1', 'P') else ''}{'|' + json.dumps(o['picks']) if o['picks'] else ''}{'|fine' if o['fine'] else ''}"
        box = home / hashlib.sha1(tracked.encode()).hexdigest()[:16]
        tag = hashlib.sha1(json.dumps([o, [mark(x) for x in photos]], sort_keys=True).encode()).hexdigest()[:12]
        mesh, over = (box / f"{x}_{tag}.mp4" for x in ("head", "over"))

        def result() -> dict:
            n = int(renderer.media(str(mesh)).get("nb_frames") or frames)
            got = {"mesh": str(mesh), "over": str(over), "frames": n, "seconds": round(n / 24, 3), "sound": bool(info.get("has_audio"))}
            if body.get("keep"):
                got["file"] = keep(pid, mesh, f"{called(projects.get(pid), str(body.get('file')))} · 表情{span(info, start, frames)}", {"face": {k: v for k, v in body.items() if k in MADE}}, "face",
                                   {"what": "face", "src": str(body.get("file")), "start": round(start, 3), "seconds": round(n / 24, 3)})["file"]
            return got
        if mesh.is_file() and over.is_file():
            os.utime(box)
            return {"result": result(), "job": None}
        return run({"do": "act", "src": src, "work": str(box), "mesh": str(mesh), "over": str(over), "start": start, "width": w, "height": h, "frames": frames, "photos": photos, **o, **there(needs(o))},
                   mesh, f"提取表情 · {Path(src).stem}", pid, "extract", result)

    def keep(pid: str, made: Path, name: str, params: dict, label: str, element: dict) -> dict:
        """What was made, into the project, once: the same video made twice is one file."""
        pr, mine = projects.get(pid), f"{made.parent.name}/{made.name}"
        old = next((a for a in pr.data["assets"] if (a.get("params") or {}).get("motion") == mine and pr.abs(a["file"]).is_file()), None)
        if old:
            return old
        out = projects.take_path(pid, element["what"], made.suffix)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(made, out)
        out = LIB.keep(projects, pid, out, {"label": "element"})
        got = renderer.media(str(out))
        return projects.apply(pid, "add_assets", {"items": [{"name": name[:80], "file": pr.rel(out), "source": "generated", "kind": kind_of(str(out)), "label": label, "params": {**params, "motion": mine, "element": element},
                                                              "size": f"{got.get('width')}x{got.get('height')}", "duration": got.get("duration", 0)}]}, undoable=False)[0]

    @app.post("/api/projects/{pid}/face/motion")
    def motion(pid: str, body: dict):
        """{file, kind: grey | depth | pose | cut | swap (where the person is who is replaced; head: only face and hair; role: the new character, cut out on grey as well), start, seconds, who: main | all, pick: {at: second of the video, shapes}: whoever or whatever is meant instead,
        within: {start, seconds}: the stretch this is a part of, head: read the expression as well, scale: of the expression, alone: only the people count for the depth, as: thing | mask | rest and back: a colour, for
        what is cut out, shot, route}: what a swap goes by (engines/motion.py), or any other video. It becomes a file of the project and, with `shot`, is put on that shot."""
        with plain_errors():
            src, info, w, h = clip(pid, str(body.get("file") or ""))
            kind = str(body.get("kind") or "grey")
            if kind not in KINDS:
                raise CannotRender("no such kind")
            length, start = float(info.get("duration") or 0), max(0.0, float(body.get("start") or 0))
            frames = round(min(float(body.get("seconds") or length), length - start) * 24)
            still = kind_of(src) == "image"                       # a picture is one frame, and what comes of it is a picture
            if still:
                start, frames = 0.0, 1
            grey, sole = kind == "grey", bool(body.get("alone"))
            follows = kind != "depth" or sole
            whole = body.get("within") if follows and not still else None                 # whoever is followed is followed through all of this, so the parts agree on who it is
            first = max(0.0, float(whole["start"])) if whole else start
            many = round(min(float(whole["seconds"]), length - first) * 24) if whole else frames
            if frames < 5 and not still:
                raise CannotRender("face_short")
            if max(frames, many) > MOTION_FRAMES:
                raise CannotRender("motion_long")
            a = max(0, min(many - 5, round((start - first) * 24)))
            part_ = [a, min(many, a + frames)] if whole and (a or frames < many) else None
            pick = body.get("pick") if follows else None
            role = renderer.absolute(projects.get(pid))(parse_ref(str(body["role"]))["path"]) if kind == "swap" and body.get("role") else ""
            if role and not Path(role).is_file():
                raise CannotRender(f"file not found: {body['role']}")
            if pick and not still and not first - .05 <= float(pick["at"]) <= first + many / 24 + .05:
                raise CannotRender("face_pick")                      # picked where this does not reach
        o: dict = {"who": "all" if body.get("who") == "all" else "main"}
        if grey:
            o |= {"figure": 3, "head": bool(body.get("head", True)) and not still, "scale": round(max(.1, min(2.0, float(body.get("scale") or 1))), 2)}
        elif kind == "depth":
            o["alone"] = sole
        elif kind == "cut":
            o["as"] = body.get("as") if body.get("as") in CUTS else "thing"
            o |= {} if o["as"] == "mask" else {"back": body.get("back") if body.get("back") in BACKS else BACKS[0]}
        elif kind == "swap":
            o |= {"kind": "cut", "as": "mask", "head_only": bool(body.get("head"))}
        if pick:
            o |= {"who": "all", "pick": {"at": 0 if still else round((float(pick["at"]) - first) * 24), "shapes": pick["shapes"][:4]}}
        if grey and (len(o["pick"]["shapes"]) > 1 if pick else o["who"] == "all"):
            o["colors"] = list(MO.COLORS)
        box = home / ("motion_" + hashlib.sha1("|".join([mark(src), f"{first:.3f}", str(many), o["who"], *([json.dumps(o["pick"])] if pick else [])]).encode()).hexdigest()[:16])
        tag = hashlib.sha1(json.dumps([kind, o, *([part_] if part_ else [])], sort_keys=True).encode()).hexdigest()[:12]
        mesh, cut = (box / f"{x}_{tag}{'.png' if still else '.mp4'}" for x in (kind, "clip"))
        sid, rid = str(body.get("shot") or ""), str(body.get("route") or "")
        grey_role = box / f"role_{hashlib.sha1((mark(role) + str(o['head_only'])).encode()).hexdigest()[:12]}.png" if role else None

        def result() -> dict:
            os.utime(box)
            pr, files, part = projects.get(pid), {"motion_clip": ""}, "" if still else span(info, start, frames)
            word = CUTS[o["as"]] if kind == "cut" else "深度（只留人）" if sole and kind == "depth" else KINDS[kind][0]
            element = {"src": str(body.get("file")), "start": round(start, 3), "seconds": 0 if still else round(frames / 24, 3)}
            try:
                seen = json.loads(mesh.with_suffix(".json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                seen = {}
            inside = [int(k) for k in seen.get("figures") or []] if grey else []                  # who of them the 3D stage can take the movement from
            files["motion_video"] = keep(pid, mesh, f"{called(pr, element['src'])} · {word}{part}", {"figures": inside} if inside else {}, "motion", {"what": "cut" if kind == "swap" else kind, **({"as": o["as"]} if kind in ("cut", "swap") else {"alone": True} if sole and kind == "depth" else {}), **element})["file"]
            if kind == "depth" and sole:
                files["motion_clip"] = keep(pid, cut, f"{called(pr, element['src'])} · 只留人{part}", {}, "motion", {"what": "cut", "as": "thing", "beside": True, **element})["file"]
            if kind == "swap":
                of = str(body.get("role") or "")
                files |= {"motion_cut": "head" if o["head_only"] else "person", "motion_role_of": parse_ref(of)["path"] if grey_role else "",
                          "motion_role": keep(pid, grey_role, f"{called(pr, parse_ref(of)['path'])} · 灰底", {}, "motion", {"what": "cut", "as": "thing", "src": of, "start": 0, "seconds": 0})["file"] if grey_role else ""}
            files["motion_from"] = round(start, 4)
            found = int(seen.get("people") or 1)
            files["motion_colors"] = list(MO.COLORS[:found]) if grey and found > 1 else []
            if sid and sid in pr.data["shots"] and kind in MO.KINDS:
                has = {**pr.data["shots"][sid]["params"], **next(((x.get("overrides") or {}).get(sid, {}).get("params") or {} for x in pr.data["routes"] if x["id"] == rid), {})}
                files["motion_colors"] = MO.colors_for([str(has.get("target_desc") or ""), *(str(x.get("who") or "") for x in has.get("swap_people") or [])], len(files["motion_colors"]))
                if has.get("motion") != kind:                    # changed to another way meanwhile: it waits there for the way back
                    files = {"_motion_files": {**(has.get("_motion_files") or {}), kind: {**((has.get("_motion_files") or {}).get(kind) or {}), **files}}}
                projects.apply(pid, "update_shot", {"id": sid, "params": files, "route": rid})
            return files
        if mesh.is_file() and (kind != "depth" or not sole or cut.is_file()) and (not grey_role or grey_role.is_file()):
            return {"result": result(), "job": None}
        want = [*KINDS[kind][1], *(["people"] if sole and kind == "depth" else [])]
        ask = {"do": "motion", "kind": kind, "src": src, "start": first, "frames": many, "part": part_, "width": w, "height": h, "work": str(box), "mesh": str(mesh), "clip": str(cut), **({"role": role, "role_out": str(grey_role)} if grey_role else {}), **o, **there(want, grey and o["head"])}
        box.mkdir(parents=True, exist_ok=True)
        return run(ask, mesh, f"提取{KINDS[kind][0]} · {called(projects.get(pid), str(body.get('file')))}", pid, "extract", result, {"motion_of": {"shot": sid, "kind": kind}})

    @app.get("/api/projects/{pid}/figure")
    def figure_(pid: str, file: str):
        """How the people in a grey body video move, for the mannequins of the 3D stage: see scripts/figure.py."""
        src, ff = renderer.absolute(projects.get(pid))(file), Path(renderer.ffmpeg())
        probe = ff.with_name("ffprobe" + ff.suffix)
        if not file or not Path(src).is_file():
            raise HTTPException(404, f"file not found: {file}")
        r = subprocess.run([str(probe) if probe.is_file() else "ffprobe", "-v", "error", "-show_entries", "format_tags=comment", "-of", "json", src], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            got = figure.unpack(str(json.loads(r.stdout)["format"]["tags"]["comment"]))
        except (ValueError, KeyError, TypeError):
            got = None
        if not got:
            raise HTTPException(404, "no_figure")
        return got

    @app.post("/api/projects/{pid}/face/import")
    def take(pid: str, body: dict):
        """{mesh, name, made: what it was made from (MADE)}: the head becomes a file of the project. {picture, name}: so does a picture from here."""
        with plain_errors():
            picture = str(body.get("picture") or "")
            src = Path(picture or str(body.get("mesh") or "")).resolve()
            if home.resolve() not in src.parents or not src.is_file():
                raise CannotRender("no such file")
            pr = projects.get(pid)
            out = projects.take_path(pid, "face", src.suffix)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, out)
            out = LIB.keep(projects, pid, out, {"label": "element"})
            info = renderer.media(str(out))
            made = {k: v for k, v in (body.get("made") or {}).items() if k in MADE}
            return projects.apply(pid, "add_assets", {"items": [{"name": str(body.get("name") or out.stem)[:60], "file": pr.rel(out), "source": "generated", **({"kind": "image"} if picture else {"kind": "video", "label": "face", "params": {"face": made}}),
                                                                 "size": f"{info.get('width')}x{info.get('height')}", **({} if picture else {"duration": info.get("duration", 0)})}]}, undoable=False)[0]
