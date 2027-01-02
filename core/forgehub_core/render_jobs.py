"""Render jobs for the shots of a project: single shots, shots joined to their neighbours, redone moments, whole routes."""
from __future__ import annotations

import contextlib
import copy
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Callable

from . import characters as C
from . import lines as LN
from . import material as M
from . import places as PL
from . import routes as R
from .engines import tela
from .engines.compile_image import is_ideogram, plan_image
from .engines.compile_video import is_audio, is_video, parse_ref, pins
from .engines import windows as W
from .engines.compile_video import seconds_to_frames
from .engines.continuity import (ContinuityError, Hold, Source, anchor_clip_command, anchor_command, clip_frames, grid_total, hold_join, hold_redo, keeps_ends,
                                 redo_span, sharpest, splice_command, TELA_TAGS)
from .engines.face import hold_face
from .engines.face_motion import acts
from .engines.seams import as_before
from .engines.shot_render import JOINABLE, NotReady, check_shot, plan_shot, sound_of, words_of
from .jobs import Job, JobQueue
from .projects import Project, ProjectStore


def _references_only(p: dict) -> str:
    """For a part of a clip: the reference pictures still count, a first or last frame would land in the wrong place."""
    return "multiref" if R.mode_of({**p, "video_submode": "standard", "first_frame": "", "last_frame": "", "canvas_path": "", "dub_video": "", "extend_clip": ""}) == "multiref" else "standard"


class CannotRender(ValueError):
    """The message goes to the user."""


def kind_of_ref(x: str) -> str:
    return "audio" if is_audio(x) else "video" if is_video(x) else "image"


def batch_seeds(p: dict) -> list[int]:
    count = 1
    with contextlib.suppress(TypeError, ValueError):
        count = max(1, min(100, int(p.get("batch_count") or 1)))
    mode, seed = p.get("batch_seed_mode") or "random", int(p.get("seed") or -1)
    if count == 1:
        return [seed]
    first = seed if seed > 0 else 1 + secrets.randbelow(2**31 - 1 - count)
    return [first + i if mode == "increment" else first if mode == "same" else -1 for i in range(count)]


class Renderer:
    def __init__(self, *, projects: ProjectStore, queue: JobQueue, settings: Callable, ctx: Callable, media: Callable[[str], dict], data_dir: Path,
                 image: Callable[[dict, str, str], tuple[str, dict]]):
        self.projects, self.queue, self.settings, self.ctx, self.media, self.data_dir = projects, queue, settings, ctx, media, data_dir
        self.tmp = data_dir / "tmp"
        self.image = image               # (params, project, shot) -> (output path, job fields) for pictures
        self._lock = threading.Lock()

    # ---- helpers -----------------------------------------------------------------------------
    @staticmethod
    def absolute(pr: Project) -> Callable[[str], str]:
        return lambda f: f if Path(f).is_absolute() else str(pr.abs(f))

    def env(self) -> dict[str, str]:
        s = self.settings()
        return tela.tela_env(s.model_roots, s.ffmpeg, s.video_codec, s.video_preset)

    def ffmpeg(self) -> str:
        return self.settings().resolved_ffmpeg()

    @staticmethod
    def route_of(pr: Project, sid: str, rid: str = "") -> dict | None:
        r = next((x for x in pr.data["routes"] if x["id"] == (rid or pr.data["current_route"])), None)
        return r if r and sid in r["ids"] else None

    def inherit(self, pr: Project, sid: str, take: dict, rid: str = "") -> dict:
        """What a version made from another one (finished, enlarged) keeps: what it hangs on, and what hangs on it stays right."""
        return {k: v for k, v in {"srcs": take.get("srcs"), "sig": take.get("sig"), "who": take.get("who"), "like": R.src_name(take), "snap": take.get("snap"), "after": take.get("after"), "loose": take.get("loose"),
                                  "trim": R.trim_of(self.route_of(pr, sid, rid), sid, take)}.items() if v}

    def pending(self, pid: str, sid: str) -> bool:
        return any(j.status in ("queued", "running") and j.meta.get("project") == pid and j.meta.get("shot") == sid for j in list(self.queue.jobs.values()))

    def in_the_making(self, pr: Project, prompt: str) -> list[str]:
        """Characters named in the prompt whose pictures or voice are still in the queue."""
        going = {(j.meta.get("character") or {}).get("id") for j in list(self.queue.jobs.values()) if j.status in ("queued", "running") and j.meta.get("project") == pr.id}
        return [c["id"] for c in C.mentioned(prompt, pr.data["characters"]) if c["id"] in going]

    def pictured(self, pr: Project, prompt: str, views: dict | None = None) -> bool:
        """Does the prompt name a character that has pictures, or will have them by the time the shot is rendered?"""
        return any(c.get("refs") or c.get("refmods") for c in C.mentioned(prompt, PL.people(pr.data, views))) or bool(self.in_the_making(pr, prompt))

    def sides(self, pr: Project, p: dict, prompt: str) -> dict[str, list[str]]:
        """{set: the sides of it this shot is given and that have no large picture yet}; those are taken before its turn comes."""
        mode = p.get("video_submode")
        if mode == "dub" or mode == "fl2va" and p.get("first_frame") or any(not float(m.get("at") or 0) and m.get("file") for m in p.get("mid_frames") or []):      # see cast
            return {}
        return PL.to_take(pr.data, pr.folder, p.get("place_views"), [c["id"] for c in C.mentioned(prompt, pr.data["characters"])])

    def cast(self, pr: Project, joined: bool = False, who: dict | None = None, tail: bool = False) -> Callable:
        """Puts the characters a shot's prompt names in place: their looks into the text, their pictures and voices to the references.
        tela takes no voices next to a sound that is given, be it a recording or what the shot before ended with.
        `tail`: the shot after it is one of its neighbours. `who` is told what they looked like, so that a version made from an older look is known as such."""
        full = self.absolute(pr)

        def run(p):
            people = [C.brought(c) for c in PL.people(pr.data, p.place_views)]    # as they are when the job starts
            dub = p.video_submode == "dub"                                   # its picture is there already: only voices count
            held = joined or p.video_submode == "extend"
            quiet = held or p.audio_mode in ("custom_file", "none")
            own = p.dub_voices if dub else [x for x in p.ref_items if kind_of_ref(x) != "audio"] if held or p.audio_mode == "custom_file" else p.ref_items
            sent = [p.ref_image] if p.video_submode == "standard" and p.ref_image.strip() else own
            heard = lambda f: not dub and not M.silent(p, f) and bool((self.media(f) or {}).get("has_audio"))      # noqa: E731
            said = M.put_in(p, sent, people, heard, joined=joined, tail=tail)
            if who is not None:
                who.clear()
                who.update(C.marks(M.said_names({"prompt": p.prompt, "material": p.material, "explain": p.explain}, people) + "\n" + said, people, pictures=not dub, voices=not quiet))
            theirs = {str((p.material.get(f) or {}).get("owner") or "") for x in own if kind_of_ref(f := parse_ref(x)["path"]) == "audio"} if M.told_of(p) else set()
            people = [{**c, "voice": ""} if c["id"] in theirs else c for c in people]          # a recording given to someone for this shot stands in for their own
            if quiet:
                people = [{**c, "voice": ""} for c in people]
            if p.control_media or any(kind_of_ref(x) == "video" for x in own):       # the camera is where the guide has it
                people = [{**c, "seen": False} for c in people]
            if dub:
                people = [{**c, "refs": [], "refmods": []} for c in people]
            opens = "" if dub or held else next((str(m["file"]) for m in p.mid_frames if not float(m.get("at") or 0)), "")
            if opens or p.video_submode == "fl2va" and p.first_frame:    # the picture it opens on shows the place already; more views of it pull the shot away
                people = [{**c, "refs": []} if c.get("kind") == "place" else c for c in people]
            text, refs, mods = C.put_in(said, own, people, kind=kind_of_ref, absolute=lambda f: PL.large(full(f)), room=8 if opens else 9, sounds=sum(kind_of_ref(x) == "video" and heard(parse_ref(x)["path"]) for x in sent))
            if opens and text != said:                          # next to references a pin alone holds for a frame or two, then the picture jumps
                refs = [*refs, opens]
                n = sum(kind_of_ref(x) == "image" for x in refs)
                first = f"The shot opens on <Picture {n}>, its first frame: the same framing, place, people, light and colours. It goes on from there in one take without a cut.\n"
                text = text.replace("detailed_description: ", f"detailed_description: {first}", 1) if text.startswith("subject_definitions:") else first + text
            text = M.settle(text, self.frame_tags(p, sent if refs == own else refs, held, M.ends(p, joined, tail)), p)
            if dub:
                return p.model_copy(update={"prompt": text, "dub_voices": refs})
            sub = "multiref" if p.video_submode == "standard" and (len(refs) > len(own) or mods) else p.video_submode
            return p.model_copy(update={"prompt": text, "ref_items": refs, "refmods": [*p.refmods, *mods], "video_submode": sub})
        return run

    @staticmethod
    def frame_tags(p, refs: list[str], held: bool, ends: tuple[str, ...]) -> dict[str, str]:
        """How tela numbers the pictures a shot passes through and ends on: after its references. {k0: <Picture 3>, last: <Picture 4>}"""
        own, out = seconds_to_frames(p.seconds) - 1, {}
        n = sum(kind_of_ref(x) == "image" for x in refs)
        mids = [(str(m["file"]), min(own, max(0, round(float(m.get("at") or 0) * 24)))) for m in p.mid_frames if str(m.get("file") or "").strip()]
        free = not held and not acts(p) and "--window-frames" not in (p.extra_args or "") and not (W.on(p) and seconds_to_frames(p.seconds) > W.size(p))
        if mids and free and (pinned := pins(p, refs, mids)):
            at = pinned[1].split(",")
            out = {f"k{i}": f"<Picture {at.index(str(x)) + 1}>" for i, (_, x) in enumerate(mids) if str(x) in at}
            n = len(at)
        for role in ends:
            n += 1
            out[role] = f"<Picture {n}>"
        return out

    def cast_image(self, pr: Project, views: bool = False) -> Callable:
        """views: a picture of the character itself, which goes by all there are."""
        full = self.absolute(pr)

        def run(p):
            style = "ideogram" if is_ideogram(p.checkpoint) else "h3"           # that one takes no RefMods: it gets the pictures whatever was chosen
            people = pr.data["characters"] if views else [C.brought({**c, "bring": "refs"} if style == "ideogram" else c) for c in PL.people(pr.data, p.place_views)]
            silent = [{**c, "voice": "", "refs": c.get("refs") or [] if views or style != "ideogram" else C.one_view(c)} for c in people]
            text, refs, mods = C.put_in(p.prompt, p.ref_images, silent, kind=kind_of_ref, absolute=lambda f: PL.large(full(f)), style=style, sheets=views)
            return p.model_copy(update={"prompt": text, "ref_images": refs, "refmods": [*p.refmods, *mods]})
        return run

    # ---- pictures -----------------------------------------------------------------------------
    def image_job(self, pid: str, body: dict) -> Job:
        """body: {params, parent, name}. The picture becomes a file of the project."""
        pr = self.projects.get(pid)
        raw = body.get("params") or {}
        out = str(self.projects.take_path(pid, "img", ".png"))
        steps = plan_image(raw, absolute=self.absolute(pr), ctx=self.ctx(), tmp_dir=self.tmp, out=out, not_ready=lambda m: NotReady(missing=m), cast=self.cast_image(pr, bool(body.get("views"))))
        prompt = " ".join(str(raw.get("prompt") or "").split())
        job = Job(kind="tela", title=str(body.get("name") or "") or prompt[:40] or {"outpaint": "扩图", "layout": "排版"}.get(raw.get("image_submode", ""), "图片"), env=self.env(), output=out, **steps,
                  meta={"project": pid, "asset": {"parent": str(body.get("parent") or ""), "bin": "", "label": raw.get("image_submode") or "standard"}},
                  remake=lambda: self.image_job(pid, body))
        job.preview = str(self.data_dir / "preview" / f"{job.id}.png")
        return job

    def images(self, pid: str, body: dict) -> list[Job]:
        """As many as the batch count says."""
        p = body.get("params") or {}
        return [self.image_job(pid, {**body, "params": {**p, "seed": s}}) for s in batch_seeds(p)]

    # ---- one shot -----------------------------------------------------------------------------
    def shot_job(self, pid: str, sid: str, body: dict, *, later: set[str] | None = None) -> Job:
        """body: {route, stage, scale, confirmed, overrides, parent, from, plain, sig}. `plain` leaves the neighbours out
        (a version refined onto itself). `later`: shots that will be rendered before this one in the same go."""
        pr = self.projects.get(pid)
        shot = pr.shot(sid)
        route = self.route_of(pr, sid, str(body.get("route") or ""))
        base = R.params_of(pr.data, route, sid)
        merged = {**base, **(body.get("overrides") or {})}
        if body.get("redo_parts"):
            merged["seed"] = -1                              # the same seed would make the same part
        go: dict | None = None
        if want := body.get("go"):                           # on from a version that was stopped: with its own settings, except how the render ends
            half = pr.take(sid, str(want.get("take", "")))
            if not half.get("half") or not pr.abs(half["half"]["file"]).is_file():
                raise CannotRender("take_gone")
            size, denoise = half["size"], float(want.get("denoise") or 0)
            merged = {**half["params"], "stop_after": 0, "relay": False, "batch_count": 1, "aspect": "custom", "_mode": half["params"].get("video_submode")}
            if half["half"].get("again") and not denoise:    # its second pass comes with the first, see shot_render.again
                size = half["half"]["size"]
            else:
                go = {"latent": str(pr.abs(half["half"]["file"])), "step": half["half"]["step"], "denoise": denoise}
                merged["latent_upscaler"] = "off"
            merged["size"] = size
            body = {**body, "plain": True, "parent": half["id"]}
        kept = body.get("kept") or (body.get("parts_done") or {}).pop(sid, None)        # of a clip made in parts; the second: finished when the program was closed
        upto, strict = body.get("upto"), False
        if was := body.get("redo_parts") or body.get("parts"):                           # some of a version's parts anew, or on from a version that has only the first ones
            segs = pr.take(sid, str(was["take"])).get("segs") or []
            if not kept:
                strict = True
                kept = [None if i in (was.get("parts") or ()) else {**x, **{k: str(pr.abs(x[k])) for k in ("file", "raw") if x.get(k)}} for i, x in enumerate(segs)]
            upto = len(segs) if body.get("redo_parts") else None if was.get("rest") else len(segs) + 1
        elif "upto" not in body and merged.get("seg_review") and later is None:          # shot after shot goes through: nobody is there to look
            upto = 1
        tied: list[dict] = []
        picture = merged.get("kind") == "image"
        if not picture:
            named = M.said_names(merged, pr.data["characters"])
            merged = self.settled(pr, shot, merged, named)
            if merged["video_submode"] != "dub":
                merged["dub_video"] = ""                 # left over from another tab
        own = pr.take(sid, str(body["of"])) if body.get("of") else None       # an older version once more: with its settings, not the form's
        before = None
        if route:
            i = route["ids"].index(sid)
            coming = {x for x in route["ids"] if x in (later or ()) or self.pending(pid, x)}
            js = R.joins(pr.data, route, coming)
            if (b := R.beside(pr.data, route, i, -1, coming)) is not None:
                b_take = None if route["ids"][b] in coming else R.take_of(pr.data, route, route["ids"][b])
                before = {"shot": route["ids"][b], "take": R.src_name(b_take) if b_take else ""}
            if not picture and not body.get("plain"):
                tied = [{**x, "take": "" if x["shot"] in coming else x["take"], "redraw": js[i]["redraw" if x["dir"] == "prev" else "redraw_tail"]} for x in R.neighbours(pr.data, route, i, js)]
        who: dict = {}
        cast = self.cast(pr, bool(tied), who, any(x["dir"] == "next" for x in tied))
        if tied and merged.get("video_submode", "standard") not in JOINABLE:
            raise CannotRender("join_mode")
        for x in tied:
            if not x["take"] and x["shot"] not in (later or ()) and not self.pending(pid, x["shot"]):
                raise CannotRender(f"no_take:{pr.shot(x['shot'])['name']}")
        sound = str(merged.get("dub_out") or "video") if merged.get("video_submode") == "dub" else "video"
        out = str(self.projects.take_path(pid, sid, f".{sound}" if sound in ("wav", "flac", "mp3") else ".mp4"))
        common = {"absolute": self.absolute(pr), "ctx": self.ctx(), "scale": float(body.get("scale") or 1)}
        meta = {"project": pid, "shot": sid, "stage": body.get("stage", "draft"), "parent": body.get("parent", ""), "from": body.get("from", ""),
                "route": route["id"] if route else "", "sig": body.get("sig") or R.signature(base), "like": body.get("like", ""),
                "label": body.get("label", ""), "who": who,
                "snap": LN.made_with({**own, "work": None}, LN.settings_now(pr.data, route, sid)) if own else LN.settings_now(pr.data, route, sid),
                "live": shot.get("picks", 0) if not own or own is R.take_of(pr.data, route, sid) else -1, **({"after": before} if before else {})}
        if own and own.get("sig"):
            meta["sig"] = own["sig"]
        meta |= body.get("again") or {}                          # tried again: what it was first asked for
        asked_at = time.time()
        fit = merged.get("_fit") or {}
        if fit and not body.get("plain") and abs(float(merged.get("seconds") or 0) - float(fit["seconds"])) < .001:
            meta["trim"] = {"in": 0, "out": fit["frames"] / 24}              # a film's shot is cut to the frame its song needs
        elif not picture and not tied and not body.get("plain") and merged.get("audio_mode") != "custom_file" and any(not float(m.get("at") or 0) for m in merged.get("mid_frames") or []):
            meta["opens"] = True                                             # see checks.settled; a recording it goes by stays whole
        elif route and (route.get("settings") or {}).get("exact") and not picture and not body.get("plain") and merged.get("video_submode") in JOINABLE:
            ends = {x["dir"] for x in tied}                                  # H3 makes 17k+5 frames: what is over goes, on the side nothing hangs on
            asked = float(merged.get("_asked") or merged.get("seconds") or 5)
            want, held = round(asked * 24), [x["ctx"] for x in tied]
            if seconds_to_frames(asked) < want:                              # the nearest length is too short: the next one up
                merged |= {"seconds": grid_total(want) / 24, "_asked": asked}
            new = seconds_to_frames(float(merged.get("seconds") or 5))
            made = grid_total(new, *held) - sum(held) if tied else new
            if want < made and ends != {"prev", "next"}:
                meta["trim"] = {"in": (made - want) / 24, "out": made / 24} if "next" in ends else {"in": 0, "out": want / 24}
        if body.get("plain") and body.get("parent"):
            meta.pop("live", None)
            meta.pop("snap", None)
            meta |= self.inherit(pr, sid, pr.take(sid, body["parent"]), meta["route"])
        tail = {"kind": "tela", "title": f"{shot['name']} · {'成片' if body.get('stage') == 'final' else '草稿'}", "env": self.env(), "output": out, "meta": meta,
                "remake": lambda: self.shot_job(pid, sid, {**body, "overrides": merged, "sig": meta["sig"], "again": {k: meta[k] for k in ("snap", "live", "after") if k in meta}, "confirmed": True, "redo_parts": None, "parts": None, "parts_done": None, "upto": upto, "kept": [x and dict(x) for x in tail["done"]]})}
        if not out.endswith(".mp4"):                         # a sound alone is no version of the shot: it goes to the project's files
            meta = {"project": pid, "asset": {"parent": "", "bin": "", "label": "dub"}}
            tail["meta"], tail["title"] = meta, f"{shot['name']} · 配音"

        tail["done"] = []

        def plan(**kw) -> dict:
            steps = plan_shot(merged, kept=kept, upto=upto, first_pass=self.data_dir / "first_pass" / f"{pid}_{sid}", **common, ffmpeg=self.ffmpeg(), tmp_dir=self.tmp, out=out, cast=cast, go=go, **kw)
            if merged.get("_asked") and "params" in steps:
                steps["params"]["seconds"] = merged["_asked"]
            if strict and sum(map(bool, steps.get("done") or [])) < sum(map(bool, kept)):
                raise CannotRender("parts_changed")          # else all of it would be made anew without a word
            if "done" in steps:                              # the same list: it fills while the job runs
                tail["done"] = steps["done"]
            if half := steps.pop("half", None):
                meta["half"] = {**half, "file": pr.rel(Path(half["file"]))}
            return steps
        if not picture and (sides := self.sides(pr, merged, named)):
            meta["sides_of"] = sides                         # where the files are is settled when its turn comes: see api_sets.first
        if picture:
            tail["output"], steps = self.image(merged, pid, sid)
            job = Job(**tail, **steps)
        elif tied:
            meta["needs"] = [x["shot"] for x in tied]
            meta["cast"] = self.in_the_making(pr, named)
            if (route.get("settings") or {}).get("anchor"):
                meta["needs"].append(route["ids"][0])
            p = check_shot(merged, **common, confirmed=bool(body.get("confirmed")), joined=True, cast=cast)
            job = Job(**tail, params=p.model_dump(), command=[], build=lambda: plan(confirmed=True, hold=lambda q, n: self._join(pr, route["id"], sid, q, n, out, meta, tied, asked_at)))
        elif (waits := self.in_the_making(pr, named)) or "sides_of" in meta:
            meta["cast"] = waits
            p = check_shot(merged, **common, confirmed=bool(body.get("confirmed")), cast=cast)
            job = Job(**tail, params=p.model_dump(), command=[], build=lambda: plan(confirmed=True))
        else:
            steps = plan(confirmed=bool(body.get("confirmed")))
            job = Job(**{**tail, **steps})
        if merged.get("_asked"):
            job.params["seconds"] = merged["_asked"]
        job.preview = str(self.data_dir / "preview" / f"{job.id}.png")
        return job

    def settled(self, pr: Project, shot: dict, p: dict, named: str) -> dict:
        """How it is rendered. When characters were drawn after the still became the first frame, that is pinned instead, so that they count."""
        p = dict(p)
        if p.get("_mode") in (None, "", "auto", "gen") and not p.get("_opens") and not str(p.get("extend_clip") or "").strip() and p.get("first_frame") and p["first_frame"] == shot.get("board") and not p.get("last_frame") and self.pictured(pr, named, p.get("place_views")):
            p["mid_frames"] = [{"file": p.pop("first_frame"), "at": 0}, *(p.get("mid_frames") or [])]
            p.pop("video_submode", None)
        return {**p, "video_submode": R.mode_of(p)}

    def words(self, pid: str, sid: str, rid: str, overrides: dict) -> str:
        """The prompt of a shot as tela would get it now."""
        pr = self.projects.get(pid)
        route = self.route_of(pr, sid, rid)
        p = {**R.params_of(pr.data, route, sid), **overrides}
        p = self.settled(pr, pr.shot(sid), p, M.said_names(p, pr.data["characters"]))
        near = {x["dir"] for x in R.neighbours(pr.data, route, route["ids"].index(sid))} if route else set()
        return words_of(p, absolute=self.absolute(pr), cast=self.cast(pr, bool(near), tail="next" in near))

    @staticmethod
    def hung_on(pr: Project, route: dict, x: dict, since: float) -> dict | None:
        """The version a job hangs on: the one on show when it was asked for, whatever is picked meanwhile. One that was still to come is the newest by now."""
        takes, now = pr.shot(x["shot"])["takes"], R.take_of(pr.data, route, x["shot"])
        if x["take"]:
            return now if now and LN.matches(now, x["take"]) else next((t for t in reversed(takes) if LN.matches(t, x["take"])), None)
        return next((t for t in reversed(takes) if t["created"] >= since and not t.get("segs_of")), None) or (None if (now or {}).get("segs_of") else now)

    def _join(self, pr: Project, rid: str, sid: str, p, new: int, out: str, meta: dict, tied: list[dict], since: float) -> Hold:
        """Built when the job starts, as a neighbour may have been made just before it."""
        with pr.lock:
            route = pr.route(rid)
            i = route["ids"].index(sid)
            near, sources = [], {}
            for x in tied:
                t = self.hung_on(pr, route, x, since)
                if t is None:
                    raise CannotRender(f"no_take:{pr.shot(x['shot'])['name']}")
                path = str(pr.abs(t["file"]))
                a, b = R.span_of(route, x["shot"], t)
                if b - a < x["ctx"]:
                    raise CannotRender(f"short_take:{pr.shot(x['shot'])['name']}")
                near.append({"shot": x["shot"], "take": R.src_name(t), "dir": x["dir"], "at": b if x["dir"] == "prev" else a, "ctx": x["ctx"]})
                start = b - x["ctx"] if x["dir"] == "prev" else a
                sources[x["dir"]] = Source(path, start, x["ctx"], self.media(path), x["redraw"])
            first = R.take_of(pr.data, route, route["ids"][0]) if i else None
            wanted = route.get("settings") or {}
            anchor = str(pr.abs(first["file"])) if wanted.get("anchor") and first else ""
            anchor_at, anchor_end = R.span_of(route, route["ids"][0], first) if anchor else (0, 0)
        mode, drive, start = sound_of(p)
        hold = hold_join(self.ffmpeg(), self.tmp, out, head=sources.get("prev"), tail=sources.get("next"), new=new, sound=mode, drive=drive,
                         drive_start=start, drive_end=float(p.audio_lock_end or 0) if p.audio_mode == "custom_file" else 0, crf=min(12, int(p.crf)))
        if anchor:
            # a shot with videos of its own keeps to the picture: a second video would mix with what those are for
            span = 39 if anchor_end - anchor_at >= 39 else 22 if anchor_end - anchor_at >= 22 else 0
            clip = wanted["anchor"] == "video" and span and not any(is_video(x) for x in p.ref_items)
            pic = str(self.tmp / f"anchor_{secrets.token_hex(4)}.{'mp4' if clip else 'png'}")
            if clip:
                at = sharpest(self.ffmpeg(), anchor, anchor_at, anchor_end, span)
                hold.pre.append(anchor_clip_command(self.ffmpeg(), anchor, pic, at, span, self.media(anchor)))
            else:
                hold.pre.append(anchor_command(self.ffmpeg(), anchor, pic, anchor_at))
            hold.temp.append(pic)
            hold.refs.append(pic if clip else f"{pic}:match")     # tela takes a size on pictures only
        meta["srcs"] = near
        if hold.lead:
            meta["lead"] = {"file": pr.rel(Path(hold.lead)), "n": sources["prev"].count}
        return hold

    def extra_lora(self, pr: Project, route: dict | None, sid: str) -> dict:
        """A LoRA the route adds to joined shots only."""
        lora = ((route or {}).get("settings") or {}).get("cont_lora") or {}
        if not route or not lora.get("file") or not R.neighbours(pr.data, route, route["ids"].index(sid)):
            return {}
        now = R.params_of(pr.data, route, sid).get("extra_loras") or []
        return {"extra_loras": [*now, {"file": lora["file"], "strength": float(lora.get("strength", .5)), "mode": "auto", "enabled": True}]}

    def render(self, pid: str, sid: str, body: dict, *, later: set[str] | None = None) -> list[Job]:
        """One shot, as many times as its batch count says. Checks everything before anything is queued."""
        pr = self.projects.get(pid)
        route = self.route_of(pr, sid, str(body.get("route") or ""))
        base = R.params_of(pr.data, route, sid)
        over = {**(body.get("overrides") or {})}
        if not body.get("plain") and "extra_loras" not in over:
            over |= self.extra_lora(pr, route, sid)
        merged = {**base, **over}
        seeds = batch_seeds(merged)
        if len(seeds) == 1 or body.get("go") or body.get("parts"):
            return [self.shot_job(pid, sid, {**body, "overrides": over}, later=later)]
        return [self.shot_job(pid, sid, {**body, "overrides": {**over, "seed": s, "batch_count": 1}}, later=later) for s in seeds]

    # ---- a whole route ----------------------------------------------------------------------------
    def route_jobs(self, pid: str, body: dict) -> list[Job]:
        """body: {route, which: missing | stale | all, shots: [ids], modes: {id: video_submode}, stage, scale, confirmed}."""
        pr = self.projects.get(pid)
        route = pr.route(str(body.get("route") or pr.data["current_route"]))
        state = R.states(pr.data, route)
        which = body.get("which", "missing")
        want = {i for i, sid in enumerate(route["ids"]) if not R.is_clip(pr.shot(sid)) and
                (sid in body["shots"] if body.get("shots") is not None else (which == "all" and state[sid] != "skip") or state[sid] == "none" or (which == "stale" and state[sid] not in ("ok", "skip")))}
        js = R.joins(pr.data, route, {route["ids"][i] for i in want})
        order = R.render_order(js)
        if which == "stale" and body.get("shots") is None:      # what hangs on a shot that is made again is made again
            for i in order:
                if js[i]["head_of"] in want or js[i]["tail_of"] in want:
                    want.add(i)
        todo = [route["ids"][i] for i in order if i in want]
        jobs: list[Job] = []
        for k, sid in enumerate(todo):
            mode = (body.get("modes") or {}).get(sid)
            one = {"route": route["id"], "stage": body.get("stage", "draft"), "scale": (body.get("scales") or {}).get(sid, body.get("scale", 1)), "confirmed": body.get("confirmed"),
                   "overrides": {"batch_count": 1, **({"video_submode": mode} if mode else {})}}
            try:
                jobs += self.render(pid, sid, one, later=set(todo[:k]))
            except NotReady as e:
                e.shot = sid                                     # type: ignore[attr-defined]
                raise
        return jobs

    # ---- redone moments ---------------------------------------------------------------------------
    def redo_job(self, pid: str, sid: str, body: dict) -> Job:
        """body: {take, a, b (frames), strength, whole, prompt, route, overrides}. Strength 1 makes the picked frames anew; a low
        one keeps them and only cleans them up. The sound stays as it is."""
        pr = self.projects.get(pid)
        take, shot = pr.take(sid, str(body.get("take", ""))), pr.shot(sid)
        route = self.route_of(pr, sid, str(body.get("route") or ""))
        src = str(pr.abs(take["file"]))
        info = self.media(src)
        total = clip_frames(info)
        if total < 5:
            raise CannotRender("take_gone")
        whole = bool(body.get("whole"))
        a, b = (0, total) if whole else redo_span(int(body.get("a") or 0), int(body.get("b") or total), total)
        strength = max(.05, min(1.0, float(body.get("strength") or 1)))
        base = R.params_of(pr.data, route, sid) if not R.is_clip(shot) else {**R.params_of(pr.data, route, sid), **(body.get("params") or {})}
        merged = {**base, **({"prompt": body["prompt"]} if body.get("prompt") else {}), **(body.get("overrides") or {})}
        merged["face_motion"] = (take.get("params") or {}).get("face_motion") or {}          # the performance this version follows, not what the shot has by now
        merged["video_submode"] = _references_only(merged)
        size = (int(info["width"]), int(info["height"]))
        if all(str(merged.get(k) or "off").lower() in ("off", "none") for k in ("upscaler", "latent_upscaler")):
            merged |= {"aspect": "custom", "size": f"{size[0]}x{size[1]}"}
        out = str(self.projects.take_path(pid, sid, ".mp4"))

        def hold(p, _n: int) -> Hold:
            h = hold_redo(self.ffmpeg(), self.tmp, out, src=src, info=info, a=a, b=b, strength=strength, size=size, crf=min(12, int(p.crf)))
            if acts(p):                 # the black around the head pulls the light down by some ten levels, which flashes in the middle of a clip
                plain = str(self.tmp / f"plain_{secrets.token_hex(4)}.mp4")

                def even() -> None:
                    if as_before(self.ffmpeg(), h.canvas, out, plain, a, b, {**self.media(out), **TELA_TAGS}):
                        os.replace(plain, out)
                h.post.insert(0, even)
                h.temp.append(plain)
            return h
        steps = plan_shot(merged, absolute=self.absolute(pr), ctx=self.ctx(), ffmpeg=self.ffmpeg(), tmp_dir=self.tmp, out=out, confirmed=bool(body.get("confirmed")), cast=self.cast(pr, True), hold=hold)
        steps["params"] |= {"width": size[0], "height": size[1]}
        kept = (whole and strength <= .5) or (not whole and keeps_ends(a, b, total))
        job = Job(kind="tela", title=f"{shot['name']} · {'精修' if whole else f'重拍 {a + 1}–{b}'}", env=self.env(), output=out, **steps,
                  meta={"project": pid, "shot": sid, "stage": take.get("stage", "draft"), "parent": take["id"], "route": route["id"] if route else "",
                        "sig": take.get("sig", ""), "who": take.get("who") or {}, "srcs": take.get("srcs") or [], "like": R.src_name(take) if kept else "", "trim": R.trim_of(route, sid, take), "snap": take.get("snap"), "after": take.get("after"), "loose": take.get("loose"),
                        "redo": {"from": take["no"], "a": a, "b": b, "strength": strength, "whole": whole}},
                  remake=lambda: self.redo_job(pid, sid, {**body, "confirmed": True}))
        job.preview = str(self.data_dir / "preview" / f"{job.id}.png")
        return job

    def face_job(self, pid: str, sid: str, body: dict) -> Job:
        """Redraws a small face, followed through the clip. body: {take, box: [x, y, w, h] 0..1, at (frame), strength, side, prompt, refs, route}."""
        pr = self.projects.get(pid)
        take, shot = pr.take(sid, str(body.get("take", ""))), pr.shot(sid)
        route = self.route_of(pr, sid, str(body.get("route") or ""))
        src = str(pr.abs(take["file"]))
        info = self.media(src)
        if clip_frames(info) < 5:
            raise CannotRender("take_gone")
        box = [max(0.0, min(1.0, float(x))) for x in body.get("box") or []]
        if len(box) != 4 or box[2] * int(info["width"]) < 8 or box[3] * int(info["height"]) < 8:
            raise CannotRender("no_face")
        side = max(256, min(1024, round(int(body.get("side") or 512) / 32) * 32))
        refs = [str(x) for x in body.get("refs") or [] if str(x).strip()]
        merged = {**R.params_of(pr.data, route, sid), **(body.get("params") or {}), "video_submode": "multiref" if refs else "standard", "ref_items": refs, "refmods": [], "face_motion": {}, "ref_image": "",
                  "prompt": str(body.get("prompt") or ""), "aspect": "custom", "size": f"{side}x{side}", "upscaler": "off", "latent_upscaler": "off", "audio_mode": "none", "mid_frames": []}
        out = str(self.projects.take_path(pid, sid, ".mp4"))
        steps = plan_shot(merged, absolute=self.absolute(pr), ctx=self.ctx(), ffmpeg=self.ffmpeg(), tmp_dir=self.tmp, out=out, confirmed=bool(body.get("confirmed")), cast=self.cast(pr, True),
                          hold=lambda p, _n: hold_face(self.ffmpeg(), self.tmp, out, src=src, info=info, box=box, at=int(body.get("at") or 0),
                                                       strength=max(.05, min(1.0, float(body.get("strength") or .6))), side=side, crf=min(12, int(p.crf))))
        steps["params"] = {**take["params"], "width": int(info["width"]), "height": int(info["height"])}
        job = Job(kind="tela", title=f"{shot['name']} · 修脸", env=self.env(), output=out, **steps,
                  meta={"project": pid, "shot": sid, "stage": take.get("stage", "draft"), "parent": take["id"], "route": route["id"] if route else "", "label": "☺",
                        **self.inherit(pr, sid, take, route["id"] if route else "")},
                  remake=lambda: self.face_job(pid, sid, {**body, "confirmed": True}))
        job.preview = str(self.data_dir / "preview" / f"{job.id}.png")
        return job

    def seam_job(self, pid: str, sid: str, body: dict) -> Job:
        """Repairs the cut in front of a shot on both sides: the last frames of the shot before and the first of this one are
        redrawn together. Makes a new version of each. body: {route, strength, width (frames each side), prompt}."""
        pr = self.projects.get(pid)
        route = self.route_of(pr, sid, str(body.get("route") or ""))
        k = R.beside(pr.data, route, route["ids"].index(sid), -1) if route else None
        if k is None:
            raise CannotRender("no_seam")
        ids = [route["ids"][k], sid]
        takes = [R.take_of(pr.data, route, x) for x in ids]
        for x, t in zip(ids, takes):
            if t is None:
                raise CannotRender(f"no_take:{pr.shot(x)['name']}")
        files = [str(pr.abs(t["file"])) for t in takes]
        infos = [self.media(f) for f in files]
        spans = [R.span_of(route, x, t) for x, t in zip(ids, takes)]
        room = [min(45, b - a) for a, b in spans]
        total = 17 * ((sum(room) - 5) // 17) + 5
        if total < 39:
            raise CannotRender(f"short_take:{pr.shot(ids[0] if room[0] < room[1] else ids[1])['name']}")
        na = min(room[0], max(total - room[1], total // 2))
        width = max(4, min(na - 5, int(body.get("width") or 12)))
        a, b = redo_span(na - width, na + width, total)
        a, b = max(5, a), min(total - 5, b)
        base = {**R.params_of(pr.data, route, sid), **(body.get("params") or {}), **({"prompt": body["prompt"]} if body.get("prompt") else {})}
        size = (int(infos[1]["width"]), int(infos[1]["height"]))
        base["face_motion"] = {}                              # it belongs to one shot, this is the end of one and the start of the next
        base |= {"video_submode": _references_only(base), "aspect": "custom",
                 "size": f"{size[0]}x{size[1]}", "upscaler": "off", "latent_upscaler": "off"}
        out_a, out_b = (str(self.projects.take_path(pid, x, ".mp4")) for x in ids)
        ff = self.ffmpeg()
        mix = str(self.tmp / f"seam_{secrets.token_hex(4)}.mp4")

        def hold(p, _n) -> Hold:
            made = out_b
            h = hold_redo(ff, self.tmp, made, src=mix, info={"width": size[0], "height": size[1], "fps": 24, "nb_frames": total, "has_audio": True, **TELA_TAGS},
                          a=a, b=b, strength=max(.05, min(1.0, float(body.get("strength") or .6))), size=size, crf=10)
            h.pre.insert(0, splice_command(ff, [(files[0], spans[0][1] - na, spans[0][1], infos[0]), (files[1], spans[1][0], spans[1][0] + total - na, infos[1])], size, mix, crf=10))
            h.temp.append(mix)
            # what comes back is the whole stretch: hand each half to its own shot
            fixed, whole_b = str(self.tmp / f"seam_{secrets.token_hex(4)}.mp4"), str(self.tmp / f"seam_{secrets.token_hex(4)}.mp4")
            fi = {"fps": 24, "has_audio": True, **TELA_TAGS}
            h.post += [["<replace>", made, fixed],
                       splice_command(ff, [(files[0], 0, spans[0][1] - na, infos[0]), (fixed, 0, na, fi), (files[0], spans[0][1], clip_frames(infos[0]), infos[0])], None, out_a),
                       splice_command(ff, [(files[1], 0, spans[1][0], infos[1]), (fixed, na, total, fi), (files[1], spans[1][0] + total - na, clip_frames(infos[1]), infos[1])], None, whole_b),
                       ["<replace>", whole_b, made]]
            h.temp += [fixed, whole_b]
            return h

        steps = plan_shot(base, absolute=self.absolute(pr), ctx=self.ctx(), ffmpeg=ff, tmp_dir=self.tmp, out=out_b, confirmed=bool(body.get("confirmed")), hold=hold, cast=self.cast(pr, True))
        steps["params"] = {**takes[1]["params"], "seed": steps["params"].get("seed", -1)}
        job = Job(kind="tela", title=f"{pr.shot(ids[0])['name']} ⋈ {pr.shot(sid)['name']}", env=self.env(), output=out_b, **steps,
                  meta={"project": pid, "shot": sid, "route": route["id"], "stage": takes[1].get("stage", "draft"), "parent": takes[1]["id"], "label": "⋈",
                        **self.inherit(pr, sid, takes[1], route["id"]),
                        "also": [{"shot": ids[0], "file": out_a, "stage": takes[0].get("stage", "draft"), "parent": takes[0]["id"], "params": takes[0]["params"],
                                  "size": takes[0].get("size", ""), "extra": self.inherit(pr, ids[0], takes[0], route["id"])}]},
                  remake=lambda: self.seam_job(pid, sid, {**body, "confirmed": True}))
        job.preview = str(self.data_dir / "preview" / f"{job.id}.png")
        return job


__all__ = ["CannotRender", "ContinuityError", "Renderer"]
