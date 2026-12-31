"""Routes for the sound workspace: songs, voices, and what can be done with a recording."""
from __future__ import annotations

import math
import secrets
import shutil
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException

from . import film as F, library as LIB
from . import routes as R
from .api_storyboard import plain_errors
from .audio import ace, local, voice
from .audio.programs import EngineError, Programs, ask, error_text, last_json
from .captions import Captions, duck, listener
from .films import timing
from .jobs import Canceled, Job, JobQueue
from .projects import ProjectStore, kind_of
from .render_jobs import CannotRender, Renderer
from .writer.lyrics import write_score, write_song

LISTENED = ("text", "start", "end")


def need(*names: str) -> HTTPException:
    return HTTPException(422, {"missing": list(names), "reminders": []})


def add_audio_routes(app: FastAPI, renderer: Renderer, queue: JobQueue, projects: ProjectStore, programs: Programs, *, settings: Callable, data_dir: Path) -> Callable[..., Job]:
    tmp = data_dir / "tmp"

    def full(pid: str) -> Callable[[str], str]:
        return renderer.absolute(projects.get(pid))

    def runner(job: Job, on_line: Callable[[str], None] | None = None, env: dict | None = None) -> Callable[[list[str]], tuple[int, list[str]]]:
        """Runs a command of the job; its whole output comes back."""
        def run(cmd: list[str]) -> tuple[int, list[str]]:
            lines: list[str] = []

            def take(line: str) -> None:
                lines.append(line)
                if on_line:
                    on_line(line)
            job.env = {**job.env, **(env or {})}
            code = queue.run_command(job, cmd, on_line=take)
            if job.status == "canceled":
                raise Canceled
            return code, lines
        return run

    def text_file(text: str) -> Path:
        tmp.mkdir(parents=True, exist_ok=True)
        f = tmp / f"text_{secrets.token_hex(4)}.txt"
        f.write_text(text, encoding="utf-8")
        return f

    def job(pid: str, kind: str, title: str, ext: str, work: Callable, params: dict, asset: dict | None = None, **more: Any) -> Job:
        projects.get(pid)
        again, was = dict(more), {**params}
        more.setdefault("remake", lambda: job(pid, kind, title, ext, work, was, asset, **again))
        out = str(projects.take_path(pid, kind, ext))
        meta = {"project": pid, **({"asset": asset} if asset is not None else {}), **more.pop("meta", {})}
        return Job(kind=kind, title=title[:60], params=params, command=[], env={}, output=out, work=work, meta=meta, **more)

    # ---- songs ------------------------------------------------------------------------------------------
    def music_job(pid: str, raw: dict, plan_only: bool = False) -> Job:
        p = ace.MusicParams(**raw)
        path = full(pid)
        miss = ace.missing_inputs(p)
        if miss:
            raise need(*miss)
        exe = programs.exe("ace")
        real = p.model_copy(update={"cover": path(p.cover) if p.cover else ""})

        def work(j: Job, report: Callable) -> None:
            def line(x: str) -> None:
                done = ace.seconds_done(x)
                if done is not None:
                    report(0.15 + 0.8 * min(1.0, done / (length[0] or 60)), "composing")
                elif x.startswith("Plan:"):
                    try:
                        length[0] = float(last_json([x[5:].strip()]).get("duration") or 0) or length[0]
                    except (EngineError, ValueError, AttributeError):
                        pass
            length = [p.duration]
            run = runner(j, line)
            texts: list[Path] = []
            try:
                programs.ace_ready(ace.start_options(p), lambda c: run(c)[0], report)
                report(0.1, "planning")
                lyrics = text_file(p.lyrics) if p.lyrics.strip() else None
                plan = text_file(ace.plan_text(p.plan)) if ace.plan_text(p.plan).strip() else None
                score = text_file(p.score) if p.score.strip() else None
                texts += [x for x in (lyrics, plan, score) if x]
                scores = ace.score_files(j.output) if (p.abc or score) and not plan_only else {}
                cmd = ace.song_command(exe, real, j.output, lyrics_file=str(lyrics or ""), plan_file=str(plan or ""), score_file=str(score or ""), score_out=scores.get("abc", ""), plan_only=plan_only)
                j.command = cmd
                code, lines = run(cmd)
                if code != 0 or not Path(j.output).is_file():
                    raise EngineError(error_text("\n".join(lines[-30:])))
                if plan_only:
                    j.meta["result"] = ace.read_plan(Path(j.output).read_text(encoding="utf-8"))
                    Path(j.output).unlink(missing_ok=True)
                    return
                made = last_json(lines)
                pr = projects.get(pid)
                for kind in ("midi", "musicxml") if scores else ():                  # while the engine is still warm
                    run([exe, "score", made["id"], "--format", kind, "-o", scores[kind]])
                j.params = {**p.model_dump(), "seed": made.get("seed", p.seed), "song": made["id"], "made_plan": made.get("plan") or {},
                            "scores": {k: pr.rel(Path(f)) for k, f in scores.items() if Path(f).is_file()}}
            except Canceled:
                for song in programs.ace_state().get("generating") or []:
                    sid = song.get("id") if isinstance(song, dict) else song
                    if sid and "ace" in programs.ours:
                        queue.run_command(j, [exe, "stop", str(sid)])
                raise
            finally:
                for f in texts:
                    f.unlink(missing_ok=True)

        first = next((x.strip() for x in p.lyrics.splitlines() if x.strip() and not x.strip().startswith("[")), "")
        name = str(raw.get("title") or "").strip() or first[:40] or p.prompt.strip()[:40] or "音乐"
        return job(pid, "ace", name, ".txt" if plan_only else ".flac", work, p.model_dump(), None if plan_only else {"label": "music"},
                   remake=None if plan_only else (lambda: music_job(pid, raw)))

    @app.post("/api/projects/{pid}/audio/music")
    def music(pid: str, body: dict):
        """{params}: a song, or as many as the batch count says."""
        with plain_errors(), told():
            raw = {k: v for k, v in (body.get("params") or {}).items() if v is not None}
            n = max(1, min(20, int(raw.get("batch_count") or 1)))
            seed = int(raw.get("seed", -1))
            jobs = [music_job(pid, {**raw, "seed": seed + i if seed >= 0 else -1}) for i in range(n)]
            return [queue.submit(j).public() for j in jobs]

    # ---- music for a film -------------------------------------------------------------------------------
    def spoken(pid: str, rid: str) -> tuple[F.Film, Captions]:
        pr = projects.get(pid)
        f = F.film_of(pr.data, pr.route(rid), absolute=renderer.absolute(pr), probe=renderer.media, gaps=True)      # as long as the timeline, where the music lies
        if not f.clips:
            raise CannotRender("no_versions")
        return f, Captions(pr.data, f, absolute=renderer.absolute(pr), keep=data_dir / "heard")

    def heard_lines(j: Job, report: Callable, caps: Captions, span: tuple[float, float]) -> list[dict]:
        """Who speaks when. Without a listening model: what is known from the recordings."""
        can = local.ready(settings())
        run = runner(j, env=local.ENV)
        return caps.lines(listener(caps, lambda c: run(c)[0], report, ffmpeg=renderer.ffmpeg(), settings=settings(), tmp=tmp, span=span) if can["audio_python"] and can["whisper_model"] else None)

    @app.post("/api/projects/{pid}/routes/{rid}/score/write")
    def write_brief(pid: str, rid: str, body: dict):
        """{wish}: how the music for this film could sound."""
        with plain_errors():
            pr, (f, caps) = projects.get(pid), spoken(pid, rid)
            return write_score([{"name": c.name, "start": a, "end": a + c.frames / F.FPS, "text": pr.shot(c.shot)["params"].get("prompt") or ""} for c, a in zip(f.clips, caps.shift)], str(body.get("wish") or ""))

    def score(pid: str, rid: str, body: dict, needs: list[str] | None = None) -> Job:
        """Read and written when its turn comes, so it can be queued behind the shots it is for."""
        projects.get(pid).route(rid)
        programs.exe("ace")

        def work(j: Job, report: Callable) -> None:
            f, caps = spoken(pid, rid)
            style, title = str(body.get("style") or "").strip(), str(body.get("title") or "").strip()
            if not style:
                report(.02, "writing")
                got = write_brief(pid, rid, body)
                style, title = got["style"], title or got["title"]
            j.title = title or j.title
            length = caps.shift[-1] + f.clips[-1].frames / F.FPS
            music_job(pid, {**(body.get("params") or {}), "prompt": style, "lyrics": "[Instrumental]", "duration": math.ceil(length + 1), "seed": -1, "title": title}).work(j, report)
            j.meta["underscore"] = {"route": rid, "length": round(length, 3), "volume": float(body.get("volume") or .6),
                                    "lines": heard_lines(j, report, caps, (.95, 1)) if body.get("duck", True) else []}
        return job(pid, "ace", str(body.get("title") or "") or "给整片配乐", ".flac", work, {}, {"label": "music"}, meta={"needs": needs or []}, remake=lambda: score(pid, rid, body, needs))
    app.state.score = score

    @app.post("/api/projects/{pid}/routes/{rid}/score")
    def score_film(pid: str, rid: str, body: dict):
        """{style, title, wish, duck, volume, params}: an instrumental as long as the film, put on its music track."""
        with plain_errors(), told():
            spoken(pid, rid)                                             # says now that nothing is there to be scored
            return queue.submit(score(pid, rid, body)).public()

    def place(j: Job) -> None:
        """The music goes under the film from its first frame; it ends when the film ends."""
        m, pr = j.meta["underscore"], projects.get(j.meta["project"])
        file = pr.rel(Path(j.output))
        size = float(renderer.media(j.output).get("duration") or m["length"])
        out = round(min(size, m["length"]), 3)
        clip = {"file": file, "name": j.title, "track": "music", "start": 0, "in": 0, "out": out, "len": size, "volume": m["volume"], "fade_in": 0, "fade_out": min(2, out / 4)}
        if m["lines"]:
            clip["curve"] = duck(m["lines"], 0, out)
        projects.apply(pr.id, "update_route", {"id": m["route"], "sounds": [*(pr.route(m["route"]).get("sounds") or []), clip]})
    app.state.place = place

    @app.post("/api/projects/{pid}/routes/{rid}/duck")
    def duck_sound(pid: str, rid: str, body: dict):
        """{sound, low}: this clip steps back while somebody speaks."""
        with plain_errors(), told():
            _, caps = spoken(pid, rid)
            sid, low = str(body.get("sound") or ""), float(body.get("low") or .35)

            def work(j: Job, report: Callable) -> None:
                lines = [x for x in heard_lines(j, report, caps, (0, .95))]
                sounds = projects.get(pid).route(rid).get("sounds") or []
                s = next((x for x in sounds if x["id"] == sid), None)
                if s is None:
                    raise EngineError("this sound is not on the track any more")
                lo, hi = float(s.get("in") or 0), float(s.get("out") or 0)
                at = float(s.get("start") or 0) - lo
                own = [{**x, "start": x["start"] - at, "end": x["end"] - at} for x in lines]
                if not any(x["end"] > lo and x["start"] < hi for x in own):
                    raise EngineError("nobody_speaks")
                projects.apply(pid, "update_route", {"id": rid, "sounds": [{**x, "curve": duck(own, lo, hi, low)} if x["id"] == sid else x for x in sounds]})
            j = job(pid, "sound", "音乐避让对白", ".txt", work, {}, light=True)
            j.output = ""
            return queue.submit(j).public()

    @app.post("/api/projects/{pid}/audio/plan")
    def plan(pid: str, body: dict):
        """The model's plan for the song, to be edited; the job's meta.result holds it."""
        with plain_errors(), told():
            return queue.submit(music_job(pid, {**(body.get("params") or {}), "song": ""}, plan_only=True)).public()

    @app.post("/api/audio/lyrics")
    def lyrics(body: dict):
        return write_song(str(body.get("idea") or ""), str(body.get("lyrics") or ""), float(body.get("seconds") or 0))

    # ---- a recording ------------------------------------------------------------------------------------
    def asset_of(pid: str, file: str) -> dict | None:
        return next((a for a in projects.get(pid).data["assets"] if a["file"] == file), None)

    def name_of(pid: str, file: str) -> str:
        a = asset_of(pid, file)
        return a["name"] if a else Path(file).stem

    @app.post("/api/projects/{pid}/audio/separate")
    def separate(pid: str, body: dict):
        """{file}: its voice and the rest, as two files."""
        file = str(body.get("file") or "")
        if not file:
            raise need("audio")
        with plain_errors(), told():
            src, name = full(pid)(file), name_of(pid, file)
            local.worker(settings(), "separate", src)                    # says now what is missing

            def work(j: Job, report: Callable) -> None:
                report(0.1, "separating")
                rest = str(Path(j.output).with_name(Path(j.output).stem + "_rest.wav"))
                run = runner(j, env=local.ENV)
                with local.heard(lambda c: run(c)[0], renderer.ffmpeg(), src, tmp) as wav:
                    local.separate(lambda c: run(c)[0], settings(), wav, j.output, rest)
                if Path(rest).is_file():
                    j.meta["also_assets"] = [{"name": f"{name} · 伴奏", "file": rest, "label": "rest", "parent": (asset_of(pid, file) or {}).get("id", "")}]
            j = job(pid, "sound", f"{name} · 人声", ".wav", work, {"src": file}, {"label": "vocals", "parent": (asset_of(pid, file) or {}).get("id", "")})
            return queue.submit(j).public()

    @app.post("/api/projects/{pid}/audio/listen")
    def listen(pid: str, body: dict):
        """{file, lang, speech}: what is said or sung in it, line by line with times; kept with the file."""
        file = str(body.get("file") or "")
        if not file:
            raise need("audio")
        with plain_errors(), told():
            src, name = full(pid)(file), name_of(pid, file)
            local.worker(settings(), "listen", src)

            def work(j: Job, report: Callable) -> None:
                report(0.05, "listening")

                def line(x: str) -> None:
                    if x.startswith("progress "):
                        report(0.1 + 0.9 * float(x.split()[1]), "listening")
                run = runner(j, line, local.ENV)
                with local.heard(lambda c: run(c)[0], renderer.ffmpeg(), src, tmp) as wav:
                    got = local.read(lambda c: run(c)[0], settings(), "listen", wav, Path(j.output), lang=str(body.get("lang") or ""), speech="1" if body.get("speech") else "")
                heard = {"language": got["language"], "lines": [{k: x[k] for k in LISTENED} for x in got["lines"]]}
                j.meta["result"] = heard
                a = asset_of(pid, file)
                if a:
                    projects.apply(pid, "update_asset", {"id": a["id"], "heard": heard}, undoable=False)
            return queue.submit(job(pid, "listen", f"{name} · 听写", ".json", work, {"src": file}, light=True)).public()

    @app.post("/api/projects/{pid}/audio/transcribe")
    def transcribe(pid: str, body: dict):
        """{file}: the score of any recording (ABC, MIDI, MusicXML where the engine can), kept with the file."""
        file = str(body.get("file") or "")
        if not file:
            raise need("audio")
        with plain_errors(), told():
            src, name, exe = full(pid)(file), name_of(pid, file), programs.exe("ace")

            def work(j: Job, report: Callable) -> None:
                run = runner(j)
                programs.ace_ready([], lambda c: run(c)[0], report)
                report(0.2, "listening")
                song = str(((asset_of(pid, file) or {}).get("params") or {}).get("song") or "")
                if not song:
                    with local.heard(lambda c: run(c)[0], renderer.ffmpeg(), src, tmp) as wav:
                        code, lines = run([exe, "upload", wav, "--json"])
                    if code != 0:
                        raise EngineError(error_text("\n".join(lines[-30:])))
                    song = str(last_json(lines)["id"])
                pr, got = projects.get(pid), {}
                for i, (kind, f) in enumerate(ace.score_files(j.output).items()):
                    code, lines = run([exe, "score", song, "--format", kind, "-o", f])
                    if Path(f).is_file():
                        got[kind] = pr.rel(Path(f))
                    elif not i:
                        raise EngineError(error_text("\n".join(lines[-30:])))
                    report(0.4 + 0.2 * (i + 1), "listening")
                j.meta["result"] = {"scores": got}
                a = asset_of(pid, file)
                if a:
                    projects.apply(pid, "update_asset", {"id": a["id"], "scores": got}, undoable=False)
            return queue.submit(job(pid, "ace", f"{name} · 扒谱", ".score", work, {"src": file})).public()

    @app.post("/api/projects/{pid}/audio/subtitles")
    def save_subtitles(pid: str, body: dict):
        """{lines, dst}: an SRT file."""
        dst = Path(str(body.get("dst") or ""))
        if not dst.is_absolute():
            raise HTTPException(400, "no place to save")
        dst.write_text(local.subtitles(body.get("lines") or []), encoding="utf-8")
        return {"path": str(dst)}

    @app.post("/api/projects/{pid}/audio/score")
    def save_score(pid: str, body: dict):
        """{file, dst}: a score kept with a song is copied out."""
        src = Path(full(pid)(str(body.get("file") or "")))
        if not projects.get(pid).owns(src) or not src.is_file():
            raise HTTPException(404, "not found")
        shutil.copy2(src, str(body.get("dst")))
        return {"path": str(body.get("dst"))}

    @app.post("/api/projects/{pid}/audio/score/read")
    def read_score(pid: str, body: dict):
        src = Path(full(pid)(str(body.get("file") or "")))
        if not projects.get(pid).owns(src) or not src.is_file():
            raise HTTPException(404, "not found")
        return {"text": src.read_text(encoding="utf-8", errors="replace")}

    # ---- voices ------------------------------------------------------------------------------------------
    def studio(*args: str, timeout: float = 240) -> Any:
        exe = programs.exe("voice")
        programs.voice_mark()
        try:
            return ask([exe, *args, "--json"], timeout)
        finally:
            programs.rest()

    @app.get("/api/voices")
    def voices():
        with told():
            return voice.voices_of(studio("voices", "list"))

    @app.get("/api/voices/engines")
    def engines():
        with told():
            raw = studio("engines", "list", "--type", "tts")
            rows = raw if isinstance(raw, list) else next((v for v in raw.values() if isinstance(v, list)), [])
            return [{"id": str(e.get("id") or e.get("name")), "name": str(e.get("name") or e.get("display_name") or e.get("id")), "ready": bool(e.get("available", e.get("ready", True)))} for e in rows if isinstance(e, dict)]

    @app.post("/api/voices/clone")
    def clone(body: dict):
        """{name, project, audio, ref_text, language}: all voices, the one just made marked `new`"""
        if not str(body.get("name") or "").strip() or not body.get("audio"):
            raise need(*[k for k in ("name", "audio") if not str(body.get(k) or "").strip()])
        with told():
            args = ["--name", str(body["name"]), "--audio", full(str(body["project"]))(str(body["audio"]))]
            for k, flag in (("ref_text", "--ref-text"), ("language", "--language"), ("engine", "--engine")):
                args += [flag, str(body[k])] if body.get(k) else []
            before = {v["id"] for v in voices()}
            studio("voices", "clone", *args, timeout=600)
            return [{**v, "new": v["id"] not in before} for v in voices()]

    @app.post("/api/voices/design")
    def design(body: dict):
        if not str(body.get("name") or "").strip() or not str(body.get("desc") or "").strip():
            raise need(*[k for k in ("name", "desc") if not str(body.get(k) or "").strip()])
        with told():
            studio("voices", "design", "--name", str(body["name"]), "--description", str(body["desc"]), *(["--language", str(body["language"])] if body.get("language") else []), timeout=600)
            return voices()

    @app.delete("/api/voices/{vid}")
    def delete_voice(vid: str):
        with told():
            studio("voices", "delete", vid, "--yes")
            return voices()

    def say(j: Job, report: Callable, exe: str, p: voice.SpeakParams, lines: list[dict], who: dict[str, str], out: str, lead: float = 0, share: tuple[float, float] = (0, 1)) -> list[dict]:
        """Everybody's lines in their own voices, one after another in one recording; who speaks when."""
        parts: list[str] = []
        stem = tmp / f"say_{secrets.token_hex(4)}"
        try:
            for i, x in enumerate(lines):
                report(share[0] + (share[1] - share[0]) * i / len(lines), "speaking", f"{x['who']}: {x['text']}")
                f, raw, even = text_file(x["text"]), f"{stem}_{i}_raw.wav", f"{stem}_{i}.wav"
                q = p.model_copy(update={"text": x["text"], "voice": who[x["who"]], "instruct": x["how"] or p.instruct, "language": p.language or timing.language_of(x["text"])})
                parts += [raw, even]
                try:
                    j.command = voice.speak_command(exe, q, str(f), raw)
                    code, said = runner(j)(j.command)
                finally:
                    f.unlink(missing_ok=True)
                if code != 0 or not Path(raw).is_file():
                    raise EngineError(f"{x['who']}: {error_text(chr(10).join(said[-30:]))}")
                if runner(j)([renderer.ffmpeg(), "-v", "error", "-y", "-i", raw, "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", even])[0] != 0:
                    raise EngineError("ffmpeg could not read the recording")
            spans = voice.join_wavs(parts[1::2], out, p.gap, lead)
            return [{"text": x["text"], "who": x["who"], "start": round(a, 3), "end": round(b, 3)} for x, (a, b) in zip(lines, spans)]
        finally:
            for f in parts:
                Path(f).unlink(missing_ok=True)

    def dialogue(pid: str, exe: str, p: voice.SpeakParams, lines: list[dict], who: dict[str, str]) -> Job:
        def work(j: Job, report: Callable) -> None:
            programs.voice_mark()
            rows = say(j, report, exe, p, lines, who, j.output, share=(.02, .95))
            j.meta["asset"]["heard"] = {"language": p.language or timing.language_of(p.text), "words": [], "lines": rows}
        names = "、".join(dict.fromkeys(x["who"] for x in lines if x["who"]))
        return job(pid, "voice", f"对白 · {names or lines[0]['text']}"[:60], ".wav", work, p.model_dump(), {"label": "speech"}, remake=lambda: dialogue(pid, exe, p, lines, who))

    LEAD = 0.4                       # seconds before the first word, and after the last

    @app.post("/api/projects/{pid}/routes/{rid}/voices")
    def voices_first(pid: str, rid: str, body: dict):
        """{shots, voice (for those without one of their own), again, render: body of the route's render, quiet: nothing said is fine}: the lines of the shots
        are spoken by their characters, each recording drives its shot, and the shots get as long as it takes."""
        with plain_errors(), told():
            pr = projects.get(pid)
            route, people, plan = pr.route(rid), pr.data["characters"], []
            own = {c["name"]: c.get("voice_id") or "" for c in people}
            for sid in [x for x in route["ids"] if x in (body.get("shots") or route["ids"])]:
                p = R.params_of(pr.data, route, sid)
                if R.is_clip(pr.shot(sid)) or p.get("kind") == "image" or (p.get("audio_mode") == "custom_file" and p.get("audio_file") and not body.get("again")):
                    continue
                if lines := voice.said_in(str(p.get("prompt") or ""), people):
                    plan.append((sid, lines, float(p.get("seconds") or 5)))
            if not plan:
                if body.get("render"):
                    return [queue.submit(k).public() for k in app.state.route_jobs(pid, rid, body["render"])]
                if body.get("quiet"):
                    return []
                raise CannotRender("no_lines")
            who = {x["who"]: own.get(x["who"]) or str(body.get("voice") or "") for _, lines, _ in plan for x in lines}
            soon = set(renderer.in_the_making(pr, " ".join(f"@{w} " for w in who)))              # designed by a job that runs before
            coming = {c["name"]: c["id"] for c in people if c["id"] in soon}
            if silent := [w or "?" for w, v in who.items() if not v and w not in coming]:
                raise CannotRender(f"no_voice:{'、'.join(silent)}")
            exe = programs.exe("voice")
            p = voice.SpeakParams(text="", voice="")

            def work(j: Job, report: Callable) -> None:
                programs.voice_mark()
                now = {c["name"]: c.get("voice_id") for c in projects.get(pid).data["characters"]}
                voices = {w: now.get(w) or v for w, v in who.items()}
                if silent := [w for w, v in voices.items() if not v]:
                    raise EngineError(f"no_voice:{'、'.join(silent)}")
                made: list[dict] = []
                try:
                    for i, (sid, lines, seconds) in enumerate(plan):
                        out = str(projects.take_path(pid, "voice", ".wav"))
                        made.append({"shot": sid, "file": out})
                        rows = say(j, report, exe, p, lines, voices, out, LEAD, (.02 + .96 * i / len(plan), .02 + .96 * (i + 1) / len(plan)))
                        end = rows[-1]["end"]
                        made[-1] |= {"rows": rows, "seconds": max(seconds, math.ceil((end + LEAD) * 2) / 2)}
                        # held for the whole shot: where the model makes the sound itself it says the line of the prompt once more
                        voice.fill_wav(out, made[-1]["seconds"] + 1)
                    j.meta["drives"] = made
                except BaseException:
                    for x in made:
                        Path(x["file"]).unlink(missing_ok=True)
                    raise
            def make() -> Job:
                names = "、".join(dict.fromkeys(w for w in who if w))
                j = job(pid, "voice", f"配音 · {len(plan)} 镜 · {names}", ".wav", work, {}, meta={"route": rid, "then": body.get("render"), "cast": list(coming.values())}, remake=make)
                j.output = ""                                    # one recording for each shot, see drives
                return j
            return [queue.submit(make()).public()]

    def drive(j: Job) -> None:
        """The recordings go to their shots; what was asked for afterwards is queued."""
        m, pr = j.meta, projects.get(j.meta["project"])
        for x in m.pop("drives"):
            if x["shot"] not in pr.data["shots"]:
                continue
            f = pr.rel(LIB.keep(projects, pr.id, x["file"], {"kind": "audio"}))
            text = "\n".join(f"{r['who']}：{r['text']}" for r in x["rows"])
            projects.apply(pr.id, "add_assets", {"items": [{"name": f"{pr.shot(x['shot'])['name']} · 配音", "file": f, "kind": "audio", "bin": "", "source": "generated", "label": "speech", "params": {"text": text, "dialogue": True},
                                                           "heard": {"language": timing.language_of(text), "words": [], "lines": x["rows"]}}]}, undoable=False)
            projects.apply(pr.id, "update_shot", {"id": x["shot"], "route": m["route"], "params": {"audio_mode": "custom_file", "audio_file": f, "audio_start": 0, "audio_lock_start": None, "audio_lock_end": None, "seconds": x["seconds"]}})
        if m.get("then"):
            for k in app.state.route_jobs(pr.id, m["route"], m["then"]):
                queue.submit(k)
    app.state.drive = drive

    def route_jobs(pid: str, rid: str, body: dict) -> list[Job]:
        """The shots of a route, and with {score: {...}} the music for all of it behind them."""
        jobs = renderer.route_jobs(pid, {**body, "route": rid})
        return [*jobs, score(pid, rid, body["score"], [j.meta["shot"] for j in jobs])] if isinstance(body.get("score"), dict) else jobs
    app.state.route_jobs = route_jobs

    def character_voice(pid: str, cid: str, fresh: bool = False) -> Job:
        """A voice designed from the character's own words for it, and its sample line spoken with it."""
        def who() -> dict:
            c = next((x for x in projects.get(pid).data["characters"] if x["id"] == cid), None)
            if c is None:
                raise CannotRender("no such character")
            return c
        c, exe = who(), programs.exe("voice")

        def work(j: Job, report: Callable) -> None:
            c = who()
            report(0.05, "loading models")
            programs.voice_mark()
            lang, vid = timing.language_of(c["line"]), "" if fresh else c.get("voice_id") or ""
            if not vid:
                j.command = [exe, "voices", "design", "--name", c["name"], "--description", c["voice_say"], *(["--language", lang] if lang else []), "--json"]
                code, lines = runner(j)(j.command)
                if code != 0:
                    raise EngineError(error_text("\n".join(lines[-30:])))
                made = last_json(lines)
                made = made.get("voice") or made.get("profile") or made if isinstance(made, dict) else {}
                vid = str(made.get("id") or made.get("profile_id") or "")
                if not vid:
                    raise EngineError("VoiceStudio did not say which voice it made")
            j.meta["character"]["voice_id"] = vid
            report(0.5, "speaking")
            f = text_file(c["line"])
            try:
                code, lines = runner(j)(voice.speak_command(exe, voice.SpeakParams(text=c["line"], voice=vid, language=lang), str(f), j.output))
            finally:
                f.unlink(missing_ok=True)
            if code != 0 or not Path(j.output).is_file():
                raise EngineError(error_text("\n".join(lines[-30:])))
        return job(pid, "voice", f"{c['name']} · 音色", ".wav", work, {"text": c["line"], "voice_say": c.get("voice_say", "")}, {"label": "speech", "bin": "角色"},
                   meta={"character": {"id": cid, "view": "voice"}}, remake=lambda: character_voice(pid, cid, fresh))

    @app.post("/api/projects/{pid}/audio/speak")
    def speak(pid: str, body: dict):
        """{params}: a text read aloud."""
        with plain_errors(), told():
            p = voice.SpeakParams(**{k: v for k, v in (body.get("params") or {}).items() if v is not None})
            lines = voice.said(p.text) if p.dialogue else []
            own = {c["name"]: c.get("voice_id") or "" for c in projects.get(pid).data["characters"]}
            who = {x["who"]: p.cast.get(x["who"]) or own.get(x["who"]) or p.voice for x in lines}
            miss = ["text"] if not p.text.strip() else []
            miss += ["voice"] if (not all(who.values()) if lines else not p.voice.strip()) else []
            if miss:
                raise need(*miss)
            exe = programs.exe("voice")
            if lines:
                return [queue.submit(dialogue(pid, exe, p, lines, who)).public()]

            def one(seed: int) -> Job:
                q = p.model_copy(update={"seed": seed})

                def work(j: Job, report: Callable) -> None:
                    report(0.05, "loading models")
                    programs.voice_mark()
                    f = text_file(q.text)
                    try:
                        j.command = voice.speak_command(exe, q, str(f), j.output)
                        code, lines = runner(j)(j.command)
                    finally:
                        f.unlink(missing_ok=True)
                    if code != 0 or not Path(j.output).is_file():
                        raise EngineError(error_text("\n".join(lines[-30:])))
                return job(pid, "voice", q.text.strip().splitlines()[0][:40], ".wav", work, q.model_dump(), {"label": "speech"}, remake=lambda: one(-1))
            n = max(1, min(20, p.batch_count))
            return [queue.submit(one(p.seed + i if p.seed >= 0 else -1)).public() for i in range(n)]

    @app.post("/api/projects/{pid}/audio/convert")
    def convert(pid: str, body: dict):
        """{file, voice, keep, lang}: the recording in another voice."""
        file, who = str(body.get("file") or ""), str(body.get("voice") or "")
        if not file or not who:
            raise need(*[k for k, v in (("audio", file), ("voice", who)) if not v])
        with plain_errors(), told():
            exe, src = programs.exe("voice"), full(pid)(file)
            lang = str(body.get("lang") or ((asset_of(pid, file) or {}).get("heard") or {}).get("language") or "")

            def work(j: Job, report: Callable) -> None:
                report(0.05, "converting")
                programs.voice_mark()
                j.command = voice.convert_command(exe, src, who, j.output, bool(body.get("keep")), lang)
                code, lines = runner(j)(j.command)
                if code != 0 or not Path(j.output).is_file():
                    raise EngineError(error_text("\n".join(lines[-30:])))
            return queue.submit(job(pid, "voice", f"{name_of(pid, file)} · 换声", ".wav", work, {"src": file, "voice": who}, {"label": "convert"})).public()

    @app.post("/api/projects/{pid}/audio/dub")
    def dub(pid: str, body: dict):
        """{params, words: true}: only the translation, to be edited (meta.result) - or the whole dub."""
        with plain_errors(), told():
            p = voice.DubParams(**{k: v for k, v in (body.get("params") or {}).items() if v is not None})
            miss = [k for k in ("src", "target") if not getattr(p, k)]
            if miss:
                raise need(*miss)
            exe, src = programs.exe("voice"), full(pid)(p.src)
            real, video, words = p.model_copy(update={"src": src}), kind_of(src) == "video", bool(body.get("words"))
            held = str(body.get("job") or "")

            def work(j: Job, report: Callable) -> None:
                report(0.05, "listening")
                programs.voice_mark()
                d = voice.Dubbing(exe, runner(j), tmp)
                made, lines = (held, p.segments) if held and p.segments else d.words(real, video)
                if words:
                    j.meta["result"] = {"job": made, "segments": lines}
                    return
                report(0.5, "speaking")
                d.speak(made, real, lines)
                report(0.95, "saving")
                d.save(made, real, j.output, video)
                j.params = {**p.model_dump(), "segments": lines}
            return queue.submit(job(pid, "voice", f"{name_of(pid, p.src)} · {p.target}", ".mp4" if video else ".wav", work, p.model_dump(), None if words else {"label": "dub"})).public()

    # ---- the engines ------------------------------------------------------------------------------------------
    @app.get("/api/engines")
    def state():
        have = local.ready(settings())
        return {"ace": {"found": programs.found("ace"), "loaded": "ace" in programs.ours}, "voice": {"found": programs.found("voice"), "loaded": "voice" in programs.ours},
                "separate": have["audio_python"] and have["vocal_model"], "listen": have["audio_python"] and have["whisper_model"]}

    @app.post("/api/engines/release")
    def release():
        programs.release()
        return state()

    return character_voice


class told:
    """What an engine says goes to the user as it is."""

    def __enter__(self):
        return self

    def __exit__(self, kind, e, tb):
        if isinstance(e, (EngineError, CannotRender)):
            raise HTTPException(400, str(e)) from None
        return False
