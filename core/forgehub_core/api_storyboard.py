"""Routes for the storyboard: joined renders, redone moments, imported clips, cuts, films, scripts."""
from __future__ import annotations

import contextlib
import re
import subprocess
import os
import secrets
import shutil
from pathlib import Path
from typing import Callable

import numpy as np
from fastapi import FastAPI, HTTPException

from . import film as F
from . import routes as R, shared as SH
from .audio import local
from .audio.programs import EngineError
from .captions import Captions, ass, burn_filter, names_ass, listener, srt, translate
from .handover import hand_over
from .checks import Checker
from .engines.alpha import to_webm
from .engines.continuity import FPS, ContinuityError, clip_command, clip_frames
from .engines.shot_render import NotReady
from .jobs import Job, JobQueue
from .media_tools import MediaError, run_ffmpeg
from .projects import ProjectError, ProjectStore
from .render_jobs import CannotRender, Renderer
from .writer.lyrics import publish_text, write_publish
from .writer.split import split_script

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


@contextlib.contextmanager
def plain_errors():
    """422: something required is empty. 409: worth knowing first; send confirmed=true to render anyway."""
    try:
        yield
    except NotReady as e:
        raise HTTPException(422 if e.missing else 409, {"missing": e.missing, "reminders": e.reminders, "shot": getattr(e, "shot", "")}) from None
    except (CannotRender, ContinuityError) as e:
        raise HTTPException(400, str(e)) from None
    except (ProjectError, R.RouteError) as e:
        raise HTTPException(400, str(e)) from None
    except MediaError as e:
        raise HTTPException(400, str(e)) from None
    except ValueError as e:
        raise HTTPException(400, f"bad parameters: {e}") from None


def detect_cuts(ffmpeg: str, path: str, threshold: float = 0.30) -> list[float]:
    """Times of hard cuts. Fast movement changes the picture as much as a cut does, but over several frames and with the same colours:
    a cut is where the colours jump too, or where one single frame differs far more from the last than any around it."""
    k = max(0.05, min(0.95, float(threshold or 0.30))) / 0.30
    side, fps = 64, 24
    size = side * side * 3
    p = subprocess.Popen([ffmpeg, "-v", "error", "-i", path, "-an", "-vf", f"fps={fps},scale={side}:{side}:flags=area,format=rgb24", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    moved, tinted = [], []
    before = None
    try:
        while len(raw := p.stdout.read(size)) == size:
            x = np.frombuffer(raw, np.uint8).reshape(-1, 3)
            c = x >> 5
            share = np.bincount(c[:, 0] * 64 + c[:, 1].astype(int) * 8 + c[:, 2], minlength=512) / len(x)
            now = (x.astype(np.int16), share)
            if before:
                moved.append(float(np.abs(now[0] - before[0]).mean()))
                tinted.append(float(np.abs(share - before[1]).sum() / 2))
            before = now
    finally:
        p.stdout.close()
        p.wait()
    cuts: list[float] = []
    for i, (d, h) in enumerate(zip(moved, tinted)):
        near = moved[max(0, i - 4):i] + moved[i + 1:i + 5]
        colours = tinted[max(0, i - 4):i] + tinted[i + 1:i + 5]
        if not near or d < 10 * k:
            continue
        other = h >= max(.3 * k, 2 * float(np.median(colours))) and d >= 1.3 * float(np.median(near))
        alone = d >= (1 + .9 * k) * max(near) and h >= .1 * k
        at = (i + 1) / fps
        if (other or alone) and (not cuts or at - cuts[-1] > 0.30):
            cuts.append(round(at, 3))
    return cuts


def segments_of(duration: float, cuts: list[float], fps: float = 24.0) -> list[dict]:
    """The parts between the cuts; one shorter than 22 frames goes to its neighbour."""
    bounds = sorted({0.0, *[c for c in cuts if 0.05 < c < duration - 0.05], duration})
    parts = [[a, b] for a, b in zip(bounds, bounds[1:])]
    k = len(parts) - 1
    while len(parts) > 1 and k >= 0:
        if round((parts[k][1] - parts[k][0]) * fps) < 22:
            if k:
                parts[k - 1][1] = parts[k][1]
            else:
                parts[1][0] = parts[0][0]
            parts.pop(k)
            k = len(parts)
        k -= 1
    return [{"start": round(a, 3), "end": round(b, 3)} for a, b in parts]


def add_storyboard_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, *, media: Callable[[str], dict],
                          settings: Callable, data_dir: Path, allowed: Callable[[Path], bool]) -> None:
    films = data_dir / "films"

    def proj(pid: str):
        try:
            return projects.get(pid)
        except ProjectError as e:
            raise HTTPException(404, str(e)) from None

    def route_of(pid: str, rid: str):
        pr = proj(pid)
        try:
            return pr, pr.route(rid)
        except ProjectError as e:
            raise HTTPException(404, str(e)) from None

    def submit(jobs: list[Job]) -> dict:
        done = [queue.submit(j).public() for j in jobs]
        return {**(done[0] if done else {}), "count": len(done), "ids": [d["id"] for d in done]}

    @app.get("/api/projects/{pid}/routes/{rid}/state")
    def route_state(pid: str, rid: str):
        """Whether each card's version still fits: none | ok | changed (settings) | chain (a neighbour's version changed)."""
        pr, r = route_of(pid, rid)
        return {"states": R.states(pr.data, r), "joins": R.joins(pr.data, r)}

    @app.post("/api/projects/{pid}/shots/{sid}/render")
    def render_shot(pid: str, sid: str, body: dict | None = None):
        """Render a shot as it is saved, plus optional one-off overrides (e.g. the final tier)."""
        try:
            proj(pid).shot(sid)
        except ProjectError as e:
            raise HTTPException(404, str(e)) from None
        with plain_errors():
            return submit(renderer.render(pid, sid, body or {}))

    @app.post("/api/projects/{pid}/routes/{rid}/render")
    def render_route(pid: str, rid: str, body: dict | None = None):
        route_of(pid, rid)
        with plain_errors():
            return submit(app.state.route_jobs(pid, rid, body or {}))

    @app.post("/api/projects/{pid}/shots/{sid}/redo")
    def redo(pid: str, sid: str, body: dict):
        proj(pid)
        with plain_errors():
            return submit([renderer.redo_job(pid, sid, body)])

    @app.post("/api/projects/{pid}/shots/{sid}/face")
    def repair_face(pid: str, sid: str, body: dict):
        proj(pid)
        with plain_errors():
            return submit([renderer.face_job(pid, sid, body)])

    @app.post("/api/projects/{pid}/shots/{sid}/seam")
    def repair_seam(pid: str, sid: str, body: dict):
        proj(pid)
        with plain_errors():
            return submit([renderer.seam_job(pid, sid, body)])

    @app.post("/api/projects/{pid}/shots/{sid}/merge")
    def merge(pid: str, sid: str, body: dict):
        """This shot and the next one become one: joined end to end, then the frames around the cut are made anew."""
        pr = proj(pid)
        with plain_errors():
            route = renderer.route_of(pr, sid, str(body.get("route") or ""))
            i = route["ids"].index(sid) if route else -1
            k = R.beside(pr.data, route, i, 1) if i >= 0 else None
            if k is None:
                raise CannotRender("no_next")
            f = F.film_of(pr.data, route, absolute=renderer.absolute(pr), probe=media, first=i, last=k)
            if f.skipped:
                raise CannotRender(f"no_take:{f.skipped[0]}")
            f.sounds, f.clips[1].fade = [], 0
            other = pr.shot(route["ids"][k])
            params, name = R.params_of(pr.data, route, sid), pr.shot(sid)["name"]
            out = projects.take_path(pid, "merged", ".mp4")

            def run(cmd: list[str]) -> int:
                return subprocess.run([str(c) for c in cmd], capture_output=True, creationflags=NO_WINDOW).returncode
            F.make_film(f, str(out), run=run, report=lambda *a, **k: None, ffmpeg=renderer.ffmpeg(), tmp=data_dir / "tmp", crf=10, probe=media)
            info = media(str(out))
            made = projects.apply(pid, "merge_shots", {"route": route["id"], "shot": sid, "take": {
                "file": pr.rel(out), "kind": "video", "stage": "clip", "params": {"width": f.size[0], "height": f.size[1]}, "size": f"{f.size[0]}x{f.size[1]}",
                "seed": -1, "seconds": 0, "duration": info.get("duration", 0), "frames": clip_frames(info)}, "name": f"{name} + {other['name']}"})
            cut, width = f.clips[0].frames, int(body.get("width") or 12)
            return {"shot": made, **submit([renderer.redo_job(pid, made, {"take": pr.shot(made)["active"], "a": cut - width, "b": cut + width, "route": route["id"],
                                                                          "strength": float(body.get("strength") or 1), "params": params, "prompt": body.get("prompt") or params.get("prompt"),
                                                                          "confirmed": True})])}

    # ---- imported clips -----------------------------------------------------------------------
    def readable(pr, path: str) -> str:
        if not path:
            raise HTTPException(422, "no file")
        try:
            p = Path(renderer.absolute(pr)(path)).resolve()
        except (ProjectError, OSError, ValueError):
            raise HTTPException(404, "file not found") from None
        if not p.is_file() or not (allowed(p) or pr.owns(p)):
            raise HTTPException(404, "file not found")
        return str(p)

    @app.post("/api/projects/{pid}/cuts")
    def cuts(pid: str, body: dict):
        path = readable(proj(pid), str(body.get("file", "")))
        info = media(path)
        if not info.get("duration"):
            raise HTTPException(400, "cannot read the video")
        found = detect_cuts(renderer.ffmpeg(), path, float(body.get("threshold") or .3))
        return {"duration": info["duration"], "fps": info.get("fps"), "cuts": found, "segments": segments_of(info["duration"], found, info.get("fps") or 24)}

    def clip_take(pr, sid: str, path: str, start: float, end: float | None, size: tuple[int, int]) -> dict:
        info = media(path)
        w, h = size
        if not w or not h:
            w, h = (max(64, round(int(info.get(k) or 0) / 32) * 32) for k in ("width", "height"))
        out = projects.take_path(pr.id, sid, ".mp4")
        run_ffmpeg(clip_command(renderer.ffmpeg(), path, str(out), start, end, (w, h), info), out)
        made = media(str(out))
        if clip_frames(made) < 5:
            out.unlink(missing_ok=True)
            raise MediaError("the clip is shorter than 5 frames")
        return {"file": pr.rel(out), "kind": "video", "stage": "clip", "params": {"width": w, "height": h}, "size": f"{w}x{h}", "seed": -1,
                "seconds": 0, "duration": made.get("duration", 0), "frames": clip_frames(made)}

    @app.post("/api/projects/{pid}/clips")
    def add_clips(pid: str, body: dict):
        """{file, parts: [{start, end, name}], size: "WxH" | "" (its own), route, after}: finished video as shots of the route."""
        pr = proj(pid)
        path = readable(pr, str(body.get("file", "")))
        rid = str(body.get("route") or pr.data["current_route"])
        m = re.fullmatch(r"(\d+)x(\d+)", str(body.get("size") or "").lower())
        size = (int(m[1]), int(m[2])) if m else (0, 0)
        after, made = str(body.get("after") or ""), []
        with plain_errors():
            for part in body.get("parts") or [{}]:
                start, end = float(part.get("start") or 0), part.get("end")
                take = clip_take(pr, "clip", path, start, None if end is None else float(end), size)
                rel = pr.rel(Path(path)) if pr.owns(Path(path)) else path
                after = projects.apply(pid, "add_clip", {"take": take, "clip": {"file": rel, "start": start, "end": end},
                                                         "name": str(part.get("name") or Path(path).stem), "route": rid, "after": after})
                made.append(after)
        return {"shots": made}

    @app.post("/api/projects/{pid}/shots/{sid}/recut")
    def recut(pid: str, sid: str, body: dict):
        """Another part of an imported video: a new version of the shot."""
        pr = proj(pid)
        with plain_errors():
            clip = pr.shot(sid).get("clip")
            if not clip:
                raise CannotRender("not an imported clip")
            old = pr.shot(sid)["takes"][-1]["params"] if pr.shot(sid)["takes"] else {}
            path = readable(pr, clip["file"])
            end = body.get("end")
            take = clip_take(pr, sid, path, float(body.get("start") or 0), None if end is None else float(end), (int(old.get("width") or 0), int(old.get("height") or 0)))
            projects.apply(pid, "update_shot", {"id": sid, "clip": {"start": float(body.get("start") or 0), "end": end}})
            return {"take": projects.apply(pid, "add_take", {"shot": sid, "take": take, "route": str(body.get("route") or "")})}

    @app.post("/api/projects/{pid}/frame")
    def frame(pid: str, body: dict):
        """{shot, take, route, at: "first" | "last" | frame number}: a picture of a version, added to the media bin."""
        pr = proj(pid)
        with plain_errors():
            sid = str(body.get("shot", ""))
            t = pr.take(sid, str(body.get("take", "")))
            r = renderer.route_of(pr, sid, str(body.get("route") or ""))
            a, b = R.span_of(r, sid, t)
            at = body.get("at", "last")
            n = a if at == "first" else b - 1 if at == "last" else max(0, int(at))
            name = f"{pr.shot(sid)['name']}_v{t['no']}_f{n + 1}"
            out = pr.made_dir("frame", projects.english()) / f"{sid}_{t['id']}_{n + 1}.png"
            if not out.is_file():
                src = str(pr.abs(t["file"]))
                pre = "" if abs(float(media(src).get("fps") or FPS) - FPS) < .02 else f"fps={FPS},"
                run_ffmpeg([renderer.ffmpeg(), "-v", "error", "-y", "-i", src, "-vf", f"{pre}select=gte(n\\,{n})", "-frames:v", "1", str(out)], out)
            have = next((x for x in pr.data["assets"] if x["file"] == pr.rel(out)), None)
            return have or projects.apply(pid, "add_assets", {"items": [{"name": name, "file": pr.rel(out), "kind": "image", "source": "frame"}]})[0]

    # ---- films -----------------------------------------------------------------------------------
    checker = Checker()

    @app.get("/api/projects/{pid}/routes/{rid}/checks")
    def checks(pid: str, rid: str):
        """[{key, what, shot, take, a, b}]: places worth a second look."""
        with plain_errors():
            pr = projects.get(pid)
            return checker.route(pr.data, pr.route(rid), pr.abs, renderer.ffmpeg())

    @app.post("/api/projects/{pid}/routes/{rid}/publish/write")
    def write_for_publishing(pid: str, rid: str, body: dict):
        """{wish, language}: titles, description, tags and a cover prompt; they stay with the route."""
        pr, route = route_of(pid, rid)
        if not route["ids"]:
            raise HTTPException(400, "no_versions")
        look = SH.of(pr.data, SH.scene_of(pr.data, route["scene"]))["style"]
        got = write_publish([{"name": pr.shot(x)["name"], "text": pr.shot(x)["params"].get("prompt") or ""} for x in route["ids"]], look, str(body.get("wish") or ""), str(body.get("language") or ""), F.heard_over(pr.data, route))
        projects.apply(pid, "update_route", {"id": rid, "publish": got})
        return got

    @app.post("/api/projects/{pid}/routes/{rid}/film")
    def make_film(pid: str, rid: str, body: dict):
        """dst ending in .xml: the timeline for an editing program, with the shots in a folder next to it. {first, last, dst, crf, gaps: shots without a version stand in with the film of their 3D stage or their still, names: and say which they are, size, color, rife, captions: {how: "" | srt | burn | both, font, size, color, bottom, names, lang (translated into), both (under the original)}, kit: titles, description and cover next to it}. Without dst: a preview, kept until something in it changes."""
        pr, route = route_of(pid, rid)
        ids = route["ids"]
        wants = route.get("settings") or {}
        color = bool(body.get("color", wants.get("seam_color", True)))
        rife = bool(body.get("rife", wants.get("seam_rife", False)))
        how = {"color": color, "rife": rife, "local": color and bool(body.get("local", wants.get("seam_local", False))), "overlap": str(body.get("overlap", wants.get("seam_overlap", "")) or "")}
        clear = str(body.get("clear") or "")               # "" | flat | black: a WebM with a see-through background
        first = ids.index(body["first"]) if body.get("first") in ids else 0
        last = ids.index(body["last"]) if body.get("last") in ids else None
        with plain_errors():
            f = F.film_of(pr.data, route, absolute=renderer.absolute(pr), probe=media, first=first, last=last, size=str(body.get("size") or ""), gaps=bool(body.get("gaps")), fit=str(body.get("fit") or "") if body.get("size") else "")
        if not any(c.path or c.sound for c in f.clips):
            raise HTTPException(400, "no_versions")
        dst = str(body.get("dst") or "")
        crf = int(body.get("crf") or (16 if dst else 20))
        loud = max(-40.0, min(-5.0, float(body["loudness"]))) if dst and body.get("loudness") else 0.0      # LUFS
        out = Path(dst) if dst else films / f"{F.film_key(f, {**how, 'crf': crf})}.mp4"
        made = {"path": str(out), "skipped": f.skipped, "job": None}
        if not dst and out.is_file():
            os.utime(out)
            return made
        ffmpeg, tmp = renderer.ffmpeg(), data_dir / "tmp"

        project = dst.lower().endswith(".xml")
        style = dict(body.get("captions") or {}) if dst else {}
        how_caps, into = str(style.pop("how", "") or ""), str(style.pop("lang", "") or "")
        caps = Captions(pr.data, f, absolute=renderer.absolute(pr), keep=data_dir / "heard", songs=True) if how_caps else None
        if caps and caps.unheard():
            try:
                local.worker(settings(), "listen", "")                       # says now what is missing
            except EngineError as e:
                raise HTTPException(400, str(e)) from None

        def work(job: Job, report):
            job.env = {**job.env, **local.ENV}
            lines = caps.lines(listener(caps, lambda c: queue.run_command(job, c), report, ffmpeg=ffmpeg, settings=settings(), tmp=tmp)) if caps else []
            if lines and into:
                report(.3, "writing")
                lines = translate(lines, into, data_dir / "heard", both=bool(style.get("both")))
            sub, tags = tmp / f"caps_{secrets.token_hex(4)}.ass", tmp / f"names_{secrets.token_hex(4)}.ass"
            if project:
                hand_over(f, out, f"{pr.data['name']} {route['name']}", run=lambda c: queue.run_command(job, c), report=report, ffmpeg=ffmpeg, probe=media)
                if lines:
                    out.with_suffix(".srt").write_text(srt(lines, bool(style.get("names"))), encoding="utf-8-sig")
                return
            if lines and how_caps in ("burn", "both"):
                tmp.mkdir(parents=True, exist_ok=True)
                sub.write_text(ass(lines, *f.size, **{k: v for k, v in style.items() if k in ("font", "size", "color", "bottom", "names", "fill") and v}), encoding="utf-8")
            if body.get("names") and dst and any(c.still for c in f.clips):
                tmp.mkdir(parents=True, exist_ok=True)
                tags.write_text(names_ass([(c.name, a, c.frames) for c, a in zip(f.clips, F.starts(f.clips)) if c.still], *f.size, F.FPS), encoding="utf-8")
            part = out.with_name(f"{out.stem}.part{'.mp4' if clear else out.suffix}")
            webm = out.with_name(f"{out.stem}.part.webm")
            lease = queue.lease.hold("film") if rife else contextlib.nullcontext()
            try:
                with lease:
                    job.meta["notes"] = F.make_film(f, str(part), run=lambda c: queue.run_command(job, c), report=report, ffmpeg=ffmpeg, tmp=tmp,
                                                    crf=8 if clear else crf, **how, burn=",".join(burn_filter(str(x)) for x in (tags, sub) if x.is_file()), probe=media, keep=films / "clips", quick=not dst)
                if loud:
                    report(.95, "encoding")
                    F.even_out(ffmpeg, str(part), loud, run=lambda c: queue.run_command(job, c))
                if clear:
                    to_webm(ffmpeg, str(part), str(webm), media(str(part)), black=clear == "black", crf=max(10, min(50, crf + 8)), tick=lambda x: report(.9 + .1 * x, "encoding"), stop=lambda: job.status == "canceled")
                    os.replace(webm, out)
                else:
                    os.replace(part, out)
                if lines and how_caps in ("srt", "both"):
                    out.with_suffix(".srt").write_text(srt(lines, bool(style.get("names"))), encoding="utf-8-sig")
                if dst and body.get("kit") and (kit := route.get("publish")):
                    if publish_text(kit).strip():
                        out.with_suffix(".txt").write_text(publish_text(kit), encoding="utf-8-sig")
                    if kit.get("picture") and (pic := pr.abs(kit["picture"])).is_file():
                        shutil.copyfile(pic, out.with_name(f"{out.stem}_cover{pic.suffix}"))
                if caps and not lines:
                    job.meta["notes"].append("no_lines")
            finally:
                sub.unlink(missing_ok=True)
                tags.unlink(missing_ok=True)
                part.unlink(missing_ok=True)
                webm.unlink(missing_ok=True)
            F.trim_kept((films / "clips").glob("*.mov"))
            if not dst:
                F.trim_kept(films.glob("*.mp4"), spare=out)
                for old in sorted(films.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)[20:]:
                    old.unlink(missing_ok=True)

        job = Job(kind="film", title=f"{pr.data['name']} · {route['name']}", params={}, command=[], env={}, output=str(out), light=True, work=work,
                  meta={"project": pid, "route": rid, "film": "export" if dst else "preview", "skipped": f.skipped})
        return {**made, "job": queue.submit(job).public()}

    @app.get("/api/storyboard/tools")
    def tools():
        return {"transitions": F.TRANSITIONS}

    # ---- script ------------------------------------------------------------------------------------
    @app.post("/api/script/split")
    def split(body: dict):
        """{script, count, people: [{name, desc}], before: what the last episode told, look: a style that is fixed already, rules: what the project wants of every shot}"""
        return split_script(str(body.get("script", "")), int(body.get("count") or 0), [p for p in body.get("people") or [] if isinstance(p, dict)],
                            str(body.get("before") or ""), str(body.get("look") or "").strip(), str(body.get("rules") or "").strip())


__all__ = ["add_storyboard_routes", "detect_cuts", "segments_of"]
