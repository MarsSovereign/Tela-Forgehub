"""What a video holds, taken out of it: the parts of the extraction page that ffmpeg or a model that looks at pictures can do.

People, depth, faces and cut-outs are in api_face_motion.py, voices and scores in api_audio.py, scene cuts in api_storyboard.py.
"""
from __future__ import annotations

import hashlib
import math
import re
import secrets
import subprocess
from pathlib import Path
from typing import Callable

import requests
from fastapi import FastAPI, HTTPException

from . import library as LIB
from .api_face_motion import called, span
from .api_storyboard import detect_cuts, plain_errors
from .audio.programs import EngineError
from .engines.compile_video import shown_size
from .jobs import Canceled, Job, JobQueue
from .media_tools import run_ffmpeg
from .projects import ProjectStore, kind_of
from .render_jobs import CannotRender, Renderer
from .writer import llm as L

WORDS = {"edges": "边缘", "gray": "灰度", "clip": "片段", "sound": "原声", "frame": "截帧"}
# how faint an edge may be: (seed, what is joined to it); normal is what Canny at 200 and 100 draws
DETAIL = {"few": (.5, .25), "normal": (.3, .15), "many": (.15, .07)}
MOST = 16                                    # pictures a model is shown at once
NAME = """Turn what the user wrote into the shortest plain English noun phrase that names the same person or thing by how it looks, for a visual detector. Keep colours, clothes, hair and sides. \
Examples: 穿白衬衫的人 -> person in white shirt; 左边那个红头发的女人 -> woman with red hair on the left; 杯子 -> cup. Answer with the phrase only."""
CAMERA = """You are a camera operator who reads a shot from still frames taken in order from one video clip. Each frame is preceded by its time in seconds.

Work out how the CAMERA moves, not how the people move: compare the size and place of fixed things (ground, walls, horizon, furniture) from frame to frame. When only the person changes and the surroundings stay, the camera is still. A clip can hold several shots; the times of the cuts are given.

Write in {language}. One line per stretch of the same camera behaviour, in this form and nothing else:
<from>s-<to>s: <shot size>, <camera height or angle>, <movement with direction and speed, or "static camera">

Use the terms of film making (wide / full / medium / close-up; eye level / low angle / high angle; push in / pull back / pan left / tilt down / truck right / orbit / handheld). Say only what the frames show. If a movement cannot be told from them, say so in a word instead of guessing."""


def even(w: int, h: int) -> str:
    return f"{w // 2 * 2}:{h // 2 * 2}"


def command(ffmpeg: str, what: str, src: str, out: str, start: float, seconds: float, size: tuple[int, int], detail: str = "normal", sound: bool = False, still: bool = False) -> list[str]:
    cut = ["-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", src]
    if what == "sound":
        return [ffmpeg, "-v", "error", "-y", *cut, "-map", "0:a:0", "-vn", "-c:a", "pcm_s16le", out]
    if what == "frame":
        return [ffmpeg, "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", src, "-map", "0:v:0", "-frames:v", "1", out]
    fit = f"scale={even(*size)}:flags=area,setsar=1"
    high, low = DETAIL.get(detail, DETAIL["normal"])
    looks = {"edges": f"fps=24,{fit},format=gray,edgedetect=high={high}:low={low}:mode=wires,lutyuv=y='if(gt(val,0),255,0)',", "gray": f"fps=24,{fit},format=gray,", "clip": f"{fit},"}[what]
    if still:
        return [ffmpeg, "-v", "error", "-y", "-i", src, "-frames:v", "1", "-vf", looks.replace("fps=24,", "") + "format=gray", out]
    colours = [] if what == "clip" else ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
    return [ffmpeg, "-v", "error", "-y", "-progress", "pipe:1", *cut, "-map", "0:v:0", *(["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k"] if sound and what == "clip" else ["-an"]),
            "-vf", f"{looks}{'' if what == 'clip' else 'scale=out_range=tv,'}format=yuv420p", "-c:v", "libx264", "-crf", "12" if what != "clip" else "14", *colours, "-movflags", "+faststart", out]


def add_element_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore) -> None:
    def source(pid: str, name: str) -> tuple[str, dict]:
        src = renderer.absolute(projects.get(pid))(name)
        if not name or not Path(src).is_file():
            raise CannotRender(f"file not found: {name}")
        return src, renderer.media(src)

    @app.post("/api/projects/{pid}/elements")
    def elements(pid: str, body: dict):
        """{file, what: edges | gray | clip | sound | frame, start, seconds, detail: few | normal | many}: a file of the project. {asset} when it is there at once, else {job};
        meta.result of the job is the asset."""
        with plain_errors():
            name, what = str(body.get("file") or ""), str(body.get("what") or "")
            src, info = source(pid, name)
            if what not in WORDS:
                raise CannotRender("no such kind")
            still = kind_of(src) == "image"
            if still and what not in ("edges", "gray"):
                raise CannotRender("no such kind")
            length, start = float(info.get("duration") or 0), 0.0 if still else max(0.0, float(body.get("start") or 0))
            if what == "frame":
                start = min(start, max(0.0, length - 1.5 / float(info.get("fps") or 24)))
            seconds = 0 if still else round(min(float(body.get("seconds") or length), length - start), 3)
            if what == "sound" and not info.get("has_audio"):
                raise CannotRender("no_sound")
            if what != "frame" and not still and seconds <= .05:
                raise CannotRender("face_short")
            size = shown_size(info) if what != "sound" else (0, 0)
            detail = str(body.get("detail") or "normal") if what == "edges" else ""
            st = Path(src).stat()
            mark = hashlib.sha1(f"{src}|{st.st_size}|{st.st_mtime_ns}|{what}|{start:.3f}|{'' if what == 'frame' else seconds}|{detail}".encode()).hexdigest()[:16]
            pr = projects.get(pid)
            if old := next((a for a in pr.data["assets"] if (a.get("params") or {}).get("taken") == mark and pr.abs(a["file"]).is_file()), None):
                return {"asset": old, "job": None}
        ext = ".png" if still else {"sound": ".wav", "frame": ".png"}.get(what, ".mp4")
        part = "" if still else f" · {start:.1f}s" if what == "frame" else span(info, start, round(seconds * 24))
        title = f"{called(pr, name)} · {WORDS[what]}{part}"

        def add(out: Path) -> dict:
            out = LIB.keep(projects, pid, out, {"label": "element"})
            got, pr = renderer.media(str(out)), projects.get(pid)
            return projects.apply(pid, "add_assets", {"items": [{
                "name": title[:80], "file": pr.rel(out), "source": "generated", "kind": kind_of(str(out)), "label": "element",
                "params": {"taken": mark, "element": {"what": what, "src": name, "start": round(start, 3), "seconds": 0 if what == "frame" else seconds}},
                **({} if what == "sound" else {"size": f"{got.get('width')}x{got.get('height')}"}), **({} if ext == ".png" else {"duration": got.get("duration", 0)})}]}, undoable=False)[0]
        out = projects.take_path(pid, what, ext)
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = command(renderer.ffmpeg(), what, src, str(out), start, seconds, size, detail, bool(info.get("has_audio")), still)
        if still or what in ("sound", "frame"):
            with plain_errors():
                run_ffmpeg(cmd, out)
                return {"asset": add(out), "job": None}

        def work(job: Job, report: Callable) -> None:
            def line(x: str) -> None:
                if m := re.match(r"out_time_us=(\d+)", x):
                    report(min(1.0, int(m[1]) / 1e6 / seconds), "saving")
            code = queue.run_command(job, cmd, on_line=line)
            if code or job.status == "canceled":
                out.unlink(missing_ok=True)
            if job.status == "canceled":
                raise Canceled
            if code or not out.is_file():
                raise EngineError("face_save")
            job.meta["result"] = add(out)
            job.output = str(projects.get(pid).abs(job.meta["result"]["file"]))

        def make() -> Job:
            return Job(kind="tools", title=f"提取{WORDS[what]} · {called(pr, name)}"[:60], params={}, command=cmd, env={}, output=str(out), work=work, light=True, meta={"project": pid}, remake=make)
        return {"asset": None, "job": queue.submit(make()).public()}

    @app.post("/api/elements/name")
    def name_it(body: dict):
        """{text}: what somebody or something is called, in the few English words the finder reads."""
        text = " ".join(str(body.get("text") or "").split())[:200]
        if not text or text.isascii():
            return {"text": text}
        how = L.use("video")
        cfg, model = how.cfg, (how.cfg.get("llm_model") or "").strip()
        if not L._llm_configured(cfg) or not model:
            raise HTTPException(400, "找人的模型只认英文。请用英文写（例如 person in white shirt），或者在『设置 · LLM』里接一个大模型，就能直接写中文。")
        try:
            r = L._post_chat_completion(L._llm_chat_url(cfg["llm_api_base"]), headers=L._llm_headers(cfg.get("llm_api_key", "")), timeout=60, payload={
                "model": model, "temperature": 0, "max_tokens": 2000, "messages": [{"role": "system", "content": NAME}, {"role": "user", "content": text}]})
        except requests.RequestException as e:
            raise HTTPException(502, f"调用大模型接口失败：{e}") from e
        if not r.ok:
            raise L._vision_error(r, model)
        said = " ".join(L._clean_model_output(L._extract_llm_content(r.json())).strip(' ".').split())[:120]
        if not said:
            raise HTTPException(502, "模型返回了空内容，请重试。")
        return {"text": said}

    @app.post("/api/projects/{pid}/elements/camera")
    def camera(pid: str, body: dict):
        """{file, start, seconds, language: en | zh}: how the camera moves, in words, by a model that looks at frames of it. {text, model}"""
        with plain_errors():
            src, info = source(pid, str(body.get("file") or ""))
            length, start = float(info.get("duration") or 0), max(0.0, float(body.get("start") or 0))
            seconds = min(float(body.get("seconds") or length), length - start)
            if seconds <= .2:
                raise CannotRender("face_short")
        how = L.use("video")
        cfg, model = how.cfg, (how.cfg.get("llm_model") or "").strip()
        if not L._llm_configured(cfg) or not model:
            raise HTTPException(400, "尚未配置大模型接口，请到『设置 · LLM』填写支持看图的模型。")
        many = max(4, min(MOST, math.ceil(seconds * 2)))
        times = [start + (i + .5) * seconds / many for i in range(many)]
        cuts = [c for c in detect_cuts(renderer.ffmpeg(), src) if start + .1 < c < start + seconds - .1]
        folder, name = L.ENV.tmp, f"_camera_{secrets.token_hex(4)}_"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            said: list[dict] = [{"type": "text", "text": f"The clip runs {seconds:.1f} s. " + (f"Cuts at {', '.join(f'{c - start:.2f}' for c in cuts)} s." if cuts else "There are no cuts in it.")}]
            for i, at in enumerate(times):
                f = folder / f"{name}{i}.jpg"
                subprocess.run([renderer.ffmpeg(), "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", src, "-frames:v", "1", "-vf", "scale=512:512:force_original_aspect_ratio=decrease:flags=area", "-q:v", "3", str(f)])
                if f.is_file():
                    said += [{"type": "text", "text": f"{at - start:.2f} s:"}, {"type": "image_url", "image_url": {"url": L._image_to_data_uri(L._file(str(f)))}}]
            try:
                r = L._post_chat_completion(L._llm_chat_url(cfg["llm_api_base"]), headers=L._llm_headers(cfg.get("llm_api_key", "")), timeout=180, payload={
                    "model": model, "temperature": .1, "max_tokens": 6000, "messages": [{"role": "system", "content": CAMERA.format(language="Chinese" if body.get("language") == "zh" else "English")}, {"role": "user", "content": said}]})
            except requests.exceptions.Timeout as e:
                raise HTTPException(504, "AI 看镜头超时，请重试。") from e
            except requests.RequestException as e:
                raise HTTPException(502, f"调用大模型接口失败：{e}") from e
            if not r.ok:
                raise L._vision_error(r, model)
            if not (text := L._clean_model_output(L._extract_llm_content(r.json()))):
                raise HTTPException(502, "模型返回了空内容，请重试。")
            return {"text": text, "model": model}
        finally:
            for f in folder.glob(f"{name}*.jpg"):
                f.unlink(missing_ok=True)
