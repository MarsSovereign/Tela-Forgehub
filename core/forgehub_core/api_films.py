"""Whole films: listening to the song or narration, directing, pictures of the places, shots on a route of their own."""
from __future__ import annotations

import contextlib
import re
import secrets
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException

from . import library as LIB, routes as R, shared as SH
from .api_audio import need, told
from .api_storyboard import NO_WINDOW, plain_errors
from .audio import local, voice
from .audio.programs import EngineError, Programs, error_text
from .engines.shot_render import NotReady
from .films import build as B
from .films import lipsync, shots, timing
from .jobs import Canceled, Job, JobQueue
from .projects import ProjectError, ProjectStore
from .render_jobs import CannotRender, Renderer
from .writer.split import chat, first_object

STEPS = ("listen", "direct", "pictures", "render")
WHY = {"checkpoint": "没有选视频模型", "prompt": "有镜头没有提示词"}


def add_film_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, programs: Programs, *, settings: Callable, media: Callable[[str], dict], data_dir: Path) -> Callable[[Job], None]:
    """Returns what to do when a job is done."""
    tmp = data_dir / "tmp"

    def film(pid: str, fid: str) -> dict:
        try:
            return projects.get(pid).film(fid)
        except ProjectError as e:
            raise HTTPException(404, str(e)) from None

    def put(pid: str, fid: str, **values: Any) -> None:
        projects.apply(pid, "update_film", {"id": fid, **values}, undoable=False)

    # ---- the steps ------------------------------------------------------------------------------------------
    def listen(job: Job, report: Callable, pid: str, fid: str) -> None:
        pr, f = projects.get(pid), film(pid, fid)
        full, s = renderer.absolute(pr), settings()

        def run(on_line: Callable | None = None, env: dict = local.ENV) -> Callable[[list[str]], int]:
            def go(cmd: list[str]) -> int:
                job.env = {**job.env, **env}
                code = queue.run_command(job, cmd, on_line=on_line)
                if job.status == "canceled":
                    raise Canceled
                return code
            return go

        def add(path: Path, name: str, label: str, parent: str = "", **more: Any) -> str:
            path = LIB.keep(projects, pid, path, {"kind": "audio", "label": label})
            return projects.apply(pid, "add_assets", {"items": [{"name": name, "file": pr.rel(path), "kind": "audio", "source": "generated", "label": label, "parent": parent,
                                                                 "duration": media(str(path)).get("duration", 0), **more}]}, undoable=False)[0]["file"]
        story = f["kind"] == "story"
        said_now = [f["narration_text"].strip(), f["voice"]]
        if story and said_now[0] and (not f["narration"] or (f.get("spoken") or [])[:1] == [f["narration"]] and f["spoken"][1:] != said_now):      # none yet, or ours says something else by now
            report(0.05, "speaking")
            programs.voice_mark()
            text, out = tmp / f"text_{secrets.token_hex(4)}.txt", projects.take_path(pid, "voice", ".wav")
            tmp.mkdir(parents=True, exist_ok=True)
            text.write_text(f["narration_text"], encoding="utf-8")
            said: list[str] = []
            try:
                code = run(said.append, {})(voice.speak_command(programs.exe("voice"), voice.SpeakParams(voice=f["voice"]), str(text), str(out)))
            finally:
                text.unlink(missing_ok=True)
            if code != 0 or not out.is_file():
                raise EngineError(error_text("\n".join(said[-30:])))
            file = add(out, f"{f['name']} · 旁白", "speech", params={"text": f["narration_text"], "voice": f["voice"]})
            put(pid, fid, narration=file, spoken=[file, *said_now])
            f = film(pid, fid)
        sound = B.track(f)
        if not sound:                                         # a story without a narrator: its shots set the lengths
            put(pid, fid, timing=None)
            return
        path, work = full(sound), tmp / f"film_{secrets.token_hex(4)}.json"
        duration = float(media(path).get("duration") or 0)
        if duration <= 0:
            raise EngineError("读不出这段声音的长度")
        def read(go: Callable, task: str, src: str, **more: str) -> dict:
            with local.heard(run(), renderer.ffmpeg(), src, tmp) as wav:
                return local.read(go, s, task, wav, work, **more)
        vocals = sound
        if not story:
            pr, mine = projects.get(pid), next((a["id"] for a in projects.get(pid).data["assets"] if a["file"] == sound), "")
            old = next((a["file"] for a in pr.data["assets"] if mine and a.get("parent") == mine and a.get("label") == "vocals" and pr.abs(a["file"]).is_file()), "")
            if old:
                vocals = old
            else:
                report(0.1, "separating")
                name = next((a["name"] for a in pr.data["assets"] if a["id"] == mine), Path(sound).stem)
                out = projects.take_path(pid, "sound", ".wav")
                rest = out.with_name(out.stem + "_rest.wav")
                with local.heard(run(), renderer.ffmpeg(), path, tmp) as wav:
                    local.separate(run(), s, wav, str(out), str(rest))
                vocals = add(out, f"{name} · 人声", "vocals", mine)
                if rest.is_file():
                    add(rest, f"{name} · 伴奏", "rest", mine)
        voice_path = full(vocals)
        text = f["narration_text"] if story else f["lyrics"]
        written = timing.parse_lines(timing.sentences(text) if story else text)
        silent = not story and bool(re.search(r"^\s*\[instrumental\]\s*$", text, re.I | re.M)) and not written
        beat = read(run(), "measure", path) if not story else {"beats": [], "bpm": 0}
        if not story and not written and not silent:      # music only: Whisper makes up a "Thank you." out of nothing
            silent = not timing.sung(read(run(), "measure", voice_path)["rms"], beat["rms"])
        got: dict = {"words": [], "lines": [], "language": ""}
        if not silent:
            report(0.4, "listening")

            def line(x: str) -> None:
                if x.startswith("progress "):
                    report(0.4 + 0.45 * float(x.split()[1]), "listening")
            lang = f["lang"] or timing.language_of("\n".join(x["text"] for x in written))
            if written and lang:                              # the words are known: only where they are has to be found
                words = tmp / f"words_{secrets.token_hex(4)}.txt"
                tmp.mkdir(parents=True, exist_ok=True)
                words.write_text("\n".join(" ".join(x["text"].split()) for x in written), encoding="utf-8")
                try:
                    got = {**got, **read(run(line), "align", voice_path, lang=lang, text=str(words))}
                finally:
                    words.unlink(missing_ok=True)
            if 2 * sum(x >= .3 for x in got.get("sure") or []) < max(1, len(written)):       # other words, or none given
                got = read(run(line), "listen", voice_path, lang=lang, speech="1" if story else "")
        method, lines = "text", written
        if written:
            lines = timing.align(written, got["words"], duration)
        elif got["words"]:
            method = "heard"
            lines = timing.align([{"section": "", "text": x["text"]} for x in got["lines"] if timing.tokens(x["text"])], got["words"], duration)
        report(0.88, "measuring")
        if written and sum(x["heard"] for x in lines) / len(lines) < 0.5:
            level = read(run(), "measure", voice_path)
            by_level = timing.align_by_phrases(written, timing.voiced(level["rms"], level["hop"]))
            method, lines = ("level", by_level) if by_level else (method, lines)
        put(pid, fid, timing={"duration": round(duration, 3), "language": f["lang"] or got["language"], "method": method, "lines": lines, "vocals": vocals if not story else "",
                              "beats": beat["beats"], "bpm": beat["bpm"]})

    def direct(job: Job, report: Callable, pid: str, fid: str) -> None:
        report(0.3, "writing")
        pr, f = projects.get(pid), film(pid, fid)
        people, written_for = pr.data["characters"], B.asked(f)
        cast = [c for c in people if c["id"] in f["cast"]]
        t = f["timing"] or {}
        lo, hi = max(.5, float(f["min"])), max(float(f["min"]), float(f["max"]))
        segments = timing.cut(t["lines"], t["duration"], lo, hi, t.get("beats") if f["beats"] else ()) if t else []
        if f["kind"] == "lipsync":
            names = list(dict.fromkeys([x["section"] for x in t["lines"] if x["section"]] + [s["section"] for s in segments if s["section"]])) or ["Song"]
            words = "\n".join(f"[{x['section']}] {x['text']}" for x in t["lines"])
            for _ in range(2):
                d = lipsync.direction(first_object(chat("You answer with JSON only.", lipsync.question("\n".join(x for x in (f["idea"].strip() or "an original song", SH.brief(pr.data, None), "" if SH.of(pr.data, None)["style"] else shots.style_of(cast)) if x), B.singer(f, people)[0], words, names, f["layout"]), scene="film", max_tokens=6000, temperature=0.7)),
                                      names, f["layout"])
                if d:
                    break
            else:
                raise EngineError("大模型没有给出能用的导演方案，再点一次")
            cards = lipsync.assign(segments, d, f["idle"])
            for i, c in enumerate(cards):
                c["title"] = c["lines"][0]["text"][:20] if c["lines"] else c["section"] or f"{i + 1}"
        else:
            kind = "mood" if f["kind"] == "mood" else "told" if t else "story"
            laid = None
            if kind == "told" and t.get("lines") and (float(f["seconds"]) > t["duration"] + 1 or 2 * len(timing.tokens(f["idea"])) >= sum(len(timing.tokens(x["text"])) for x in t["lines"])):
                # the story has more to show than the narrator says: it sets the shots, and the lines go where they belong
                got = shots.write("story", idea=f["idea"].strip() or "\n".join(x["text"] for x in t["lines"]), segments=[], cast=cast, refs=len(f["refs"]), lo=lo, hi=hi, seconds=float(f["seconds"]), told=t["lines"], rules=SH.brief(pr.data, None), before=pr.data.get("before") or "")
                laid = timing.lay(got["shots"], t["lines"], hi)
            if laid:
                in_film, at = [timing.moved(x) for x in laid[1]], 0
                for c in laid[0]:
                    c["lines"], at = timing.segment(in_film, at, at + c["frames"])["lines"], at + c["frames"]
                got["shots"], f = laid[0], {**f, "laid": laid[1]}
            else:
                got = shots.write(kind, idea="\n\n".join(x for x in (f["idea"], f["lyrics"] if kind == "mood" and not t.get("lines") else "") if x.strip()), segments=segments, cast=cast,
                                  refs=len(f["refs"]), lo=lo, hi=hi, seconds=float(f["seconds"]), rules=SH.brief(pr.data, None), before=(pr.data.get("before") or "") if f["kind"] == "story" else "")
            if t and f["kind"] == "story":
                put(pid, fid, timing={**t, "film": in_film if laid else []})             # the subtitles go by it
            d, cards = {"style": got["style"], "places": got["places"]}, got["shots"]
            at = 0
            for c in cards:
                c["start"] = round(at / timing.FPS, 4)
                at += c["frames"]
                c["kind"] = "shot"
        if job.status == "canceled":
            raise Canceled
        old = {p["text"]: p["picture"] for p in (f["direction"] or {}).get("places", []) if p.get("picture")}
        for p in d["places"]:
            p["picture"] = old.get(p["text"], "")
        report(0.95, "saving")
        now = {**f, "direction": d, "cards_new": cards}
        for i, c in enumerate(cards):
            c["params"] = B.shot_params(now, c, i, people)
        length = {x: float(media(renderer.absolute(pr)(x)).get("duration") or 0) for x in (f["song"], f["narration"]) if x}
        projects.apply(pid, "build_film", {"id": fid, "direction": d, "cards": cards, "sounds": B.sounds(now, length, {a["file"]: a["name"] for a in pr.data["assets"]}), "volume": B.shot_volume(f)})
        put(pid, fid, written_for=written_for)

    def picture_jobs(pid: str, fid: str, image: dict, only: list[str] | None = None) -> list[Job]:
        f = film(pid, fid)
        d = f["direction"] or {"places": [], "style": ""}
        out = []
        for p in d["places"]:
            if p["id"] in only if only is not None else not p["picture"]:
                text = f"{d['style']} The picture shows a place without people: {p['text']} Natural perspective at standing eye level, sharp focus, rich detail, no text, no watermark."
                job = renderer.image_job(pid, {"params": {**image, "image_submode": "standard", "canvas_path": "", "mask_path": "", "prompt": text, "ref_images": [], "batch_count": 1}, "name": f"{f['name']} · {p['name']}"})
                job.meta["place"] = {"film": fid, "id": p["id"]}
                out.append(job)
        return out

    def render(pid: str, fid: str, body: dict) -> list[Job]:
        f = film(pid, fid)
        try:
            jobs = [queue.submit(j) for j in renderer.route_jobs(pid, {"route": f["route"], "which": "missing", "stage": "draft", **body, "confirmed": True})]
        except NotReady as e:
            raise CannotRender("、".join(WHY.get(k, k) for k in e.missing) or "有镜头还不能出片") from None
        if composes(f) and "shots" not in body and not any(x["track"] == "music" for x in projects.get(pid).route(f["route"]).get("sounds") or []) and \
                not any(j.status in ("queued", "running") and j.title and (j.meta.get("scores") == f["route"]) for j in list(queue.jobs.values())):
            music = app.state.score(pid, f["route"], {"params": f["score"], "volume": f["music_volume"]}, [j.meta["shot"] for j in jobs])
            music.meta["scores"] = f["route"]
            jobs.append(queue.submit(music))
        return jobs

    def composes(f: dict) -> bool:
        """A story without music gets some written once its shots are there."""
        return f["kind"] == "story" and not f["song"] and isinstance(f.get("score"), dict)

    def change(pid: str, fid: str, place: str = "", style: str | None = None, undoable: bool = False, **values: str) -> None:
        """Another look, or another text or picture for a place: the shots it touches follow. A prompt the user has changed stays."""
        pr = projects.get(pid)
        f, people = film(pid, fid), pr.data["characters"]
        old = f["direction"]
        d = {**old, "style": old["style"] if style is None else style, "places": [{**p, **values} if p["id"] == place else p for p in old["places"]]}
        had, file = (next((p["picture"] for p in x["places"] if p["id"] == place), "") for x in (old, d))
        new, changed = {**f, "direction": d}, {}
        for n, (sid, c) in enumerate(f["cards"].items()):
            if (place and c["place"] != place) or sid not in pr.data["shots"]:
                continue
            own = pr.shot(sid)["params"]
            (before, _), (text, refs) = B.compose(f, c, n, people), B.compose(new, c, n, people)
            if own.get("prompt") == before:
                changed[sid] = {"prompt": text, "ref_items": refs}
            elif file != had:
                kept = [x for x in own.get("ref_items") or [] if x != had]
                changed[sid] = {"ref_items": [*kept, *([file] if file else [])]}
        projects.apply(pid, "film_shots", {"id": fid, "direction": d, "params": changed}, undoable=undoable)

    # ---- routes ------------------------------------------------------------------------------------------------
    @app.post("/api/projects/{pid}/films/{fid}/run")
    def run_steps(pid: str, fid: str, body: dict):
        """{steps: [listen, direct, pictures, render], image: settings for the pictures of places, scale, stage}"""
        with plain_errors(), told():
            f = film(pid, fid)
            steps = [s for s in STEPS if s in (body.get("steps") or [])]
            if {"direct", "render"} <= set(steps) and f.get("written_for") == B.asked(f):       # it broke off after the shots were written: they stay, with what was changed in them
                pr = projects.get(pid)
                if any(not pr.data["shots"][s]["takes"] for r in pr.data["routes"] if r["id"] == f["route"] for s in r["ids"]):
                    steps = [s for s in steps if s not in ("listen", "direct")]
            miss = []
            if "listen" in steps or "direct" in steps:
                miss = [k for k, bad in (("song", f["kind"] != "story" and not f["song"]), ("story", f["kind"] == "story" and not (f["idea"].strip() or f["narration"] or f["narration_text"].strip())),
                                         ("voice", f["kind"] == "story" and f["narration_text"].strip() and not f["narration"] and not f["voice"])) if bad]
            image = {k: v for k, v in (body.get("image") or {}).items() if not k.startswith("_")}
            if "pictures" in steps and not str(image.get("checkpoint") or ""):
                miss.append("image_model")
            sc = next((x for x in projects.get(pid).data["scenes"] if x["id"] == f["scene"]), None)
            if "render" in steps and not str(((sc["settings"].get("params") if sc and "direct" not in steps else None) or f["settings"]).get("checkpoint") or ""):
                miss.append("checkpoint")
            if miss:
                raise need(*miss)
            if "render" in steps and composes(f):
                programs.exe("ace")                                      # says now that it is not there
            if "direct" in steps and "listen" not in steps and B.track(f) and not f["timing"]:
                steps = ["listen", *steps]
            if "listen" in steps and B.track(f):
                for task in ("listen", *(() if f["kind"] == "story" else ("separate",))):
                    local.worker(settings(), task, "")

            def pictures() -> int:
                jobs = [queue.submit(j) for j in picture_jobs(pid, fid, image, body.get("places"))]
                return len(jobs)
            if steps == ["pictures"]:
                return {"count": pictures()}
            if steps == ["render"]:
                return {"count": len(render(pid, fid, {k: body[k] for k in ("which", "stage", "scale", "shots") if k in body}))}

            def work(job: Job, report: Callable) -> None:
                if "listen" in steps:
                    listen(job, report, pid, fid)
                if "direct" in steps:
                    direct(job, report, pid, fid)
                waiting = pictures() if "pictures" in steps else 0
                if "render" in steps:
                    if waiting:
                        put(pid, fid, auto=True)                 # goes on when the last picture is in
                    else:
                        render(pid, fid, {})

            def make() -> Job:
                return Job(kind="listen", title=f"{f['name']} · {'对时' if steps[-1] == 'listen' else '分镜'}", params={}, command=[], env={}, output="", work=work,
                           meta={"project": pid, "film_id": fid}, remake=make)
            return {"count": 1, "job": queue.submit(make()).public()}

    @app.post("/api/projects/{pid}/films/{fid}/look")
    def look_of(pid: str, fid: str, body: dict):
        """{style} or {place, text | name | empty | picture}"""
        with plain_errors():
            change(pid, fid, str(body.get("place") or ""), body.get("style"), True, **{k: str(body[k]) for k in ("text", "name", "empty", "picture") if k in body})
            return {"ok": True}

    @app.post("/api/projects/{pid}/films/{fid}/subtitles")
    def subtitles(pid: str, fid: str, body: dict):
        """{dst}: .srt, or .ass with words that fill as they are sung."""
        f, dst = film(pid, fid), Path(str(body.get("dst") or ""))
        lines = (f["timing"] or {}).get("film") or (f["timing"] or {}).get("lines") or []
        if not dst.is_absolute() or not lines:
            raise HTTPException(400, "nothing to save")
        pr = projects.get(pid)
        size = next((t["size"] for s in f["cards"] if s in pr.data["shots"] for t in pr.data["shots"][s]["takes"][-1:]), "") or "1080x1920"
        w, h = (int(x) for x in size.split("x"))
        dst.write_text(lipsync.karaoke(lines, w, h) if dst.suffix.lower() == ".ass" else local.subtitles(lines), encoding="utf-8-sig")
        return {"path": str(dst)}

    @app.get("/api/projects/{pid}/films/{fid}/check")
    def check(pid: str, fid: str):
        """Looks through every shot's version for black or frozen pictures: {shot: [{what, start, end}]}."""
        pr, f = projects.get(pid), film(pid, fid)
        route = pr.route(f["route"])
        takes = {sid: t for sid in route["ids"] if (t := R.take_of(pr.data, route, sid)) and t.get("kind") == "video"}

        def look(sid: str) -> list[dict]:
            a, b = R.span_of(route, sid, takes[sid])
            r = subprocess.run([renderer.ffmpeg(), "-hide_banner", "-nostats", "-ss", f"{a / 24:.3f}", "-t", f"{(b - a) / 24:.3f}", "-i", str(pr.abs(takes[sid]["file"])), "-vf",
                                "blackdetect=d=0.2:pix_th=0.06,freezedetect=n=-55dB:d=0.7", "-an", "-f", "null", "-"], capture_output=True, timeout=120, creationflags=NO_WINDOW)
            log = r.stderr.decode("utf-8", "replace")
            found = [{"what": "black", "start": float(m[1]), "end": float(m[2])} for m in re.finditer(r"black_start:([\d.]+) black_end:([\d.]+)", log)]
            ends = re.findall(r"freeze_end: ([\d.]+)", log)
            for i, m in enumerate(re.findall(r"freeze_start: ([\d.]+)", log)):
                found.append({"what": "still", "start": float(m), "end": float(ends[i]) if i < len(ends) else (b - a) / 24})
            return found
        with ThreadPoolExecutor(4) as pool:
            return {sid: x for sid, x in zip(takes, pool.map(look, takes)) if x}

    # ---- when a picture of a place is done -------------------------------------------------------------------------
    lock = threading.Lock()

    def done(job: Job) -> None:
        m = job.meta.get("place")
        if not m:
            return
        pid = job.meta["project"]
        with lock, contextlib.suppress(ProjectError, HTTPException):
            if job.status == "done":
                change(pid, m["film"], m["id"], picture=projects.get(pid).rel(Path(job.output)))
            f = film(pid, m["film"])
            left = [j for j in list(queue.jobs.values()) if j.id != job.id and j.status in ("queued", "running") and (j.meta.get("place") or {}).get("film") == m["film"]]
            if f["auto"] and not left:
                put(pid, m["film"], auto=False)
                if all(p["picture"] for p in f["direction"]["places"]):          # one that failed is for the user to look at
                    try:
                        render(pid, m["film"], {})
                    except (CannotRender, ValueError) as e:
                        job.error = str(e)
    return done
