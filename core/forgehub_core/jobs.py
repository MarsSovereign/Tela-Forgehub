"""Render queue.

One worker thread takes jobs in order; jobs that only need the processor (`light`: exporting, joining) have a worker
of their own, so they never wait behind a long render. A job that needs the GPU holds the GPU
lease while it runs, so two engines never load models at the same time (later
engines - ACE Music, VoiceStudio - take the same lease). Every change is sent
to listeners as an event dict.
"""
from __future__ import annotations

import codecs
import collections
import contextlib
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from dataclasses import dataclass, field, fields
from itertools import takewhile
from typing import Callable

from .engines.hud import PictureFilter
from .engines.tela import part_of
from .left_over import REQUEST
from .tether import tether

Listener = Callable[[dict], None]


class Canceled(Exception):
    """Raised inside work() once the user cancelled the job."""


class GpuLease:
    """Only one holder at a time; `holder` names who has it, for the status bar."""

    def __init__(self):
        self._lock = threading.Lock()
        self.holder: str | None = None

    @contextlib.contextmanager
    def hold(self, name: str):
        with self._lock:
            self.holder = name
            try:
                yield
            finally:
                self.holder = None


@dataclass
class Job:
    kind: str
    title: str
    params: dict
    command: list[str]
    env: dict[str, str]
    output: str
    parent: str = ""                # job this one refines or upscales
    preview: str = ""               # live preview PNG path, if the engine draws one
    preview_n: int = 0              # bumps on every new preview picture
    preview_steps: list = field(default_factory=list)      # [{step, n}]: the pictures of each step so far
    preview_info: str = ""          # memory and speed, as tela shows them
    meta: dict = field(default_factory=dict)   # where the result goes (project, shot, stage ...)
    pre: list = field(default_factory=list)    # commands before tela (ffmpeg padding ...)
    stage2: list = field(default_factory=list) # second tela command (chained pixel upscale)
    post: list = field(default_factory=list)   # commands after tela (trim ...); ["<replace>", src, dst] moves a file
    temp_files: list = field(default_factory=list)
    remake: Callable[[], "Job"] | None = None   # builds the same job afresh, for "try again"
    keep: Callable[[], bool] | None = None      # the second render failed: saves what the first one made for the next go, see kept_pass.py
    chain: list = field(default_factory=list)   # several renders in a row: (weight, () -> {pre, command, stage2, post, temp_files}, place); `post` puts them together
    of: int = 0                                 # how many parts the whole has, also those kept from before
    part: str = ""                              # "2/3" while the second part is made
    done: list = field(default_factory=list)    # the finished parts, by their place
    so_far: Callable[[], None] | None = None    # puts the finished parts from the first one on into `output`, when a later one fails
    build: Callable[[], dict] | None = None     # makes the commands when its turn comes (they need an earlier job's result)
    work: Callable[["Job", Callable[..., None]], None] | None = None   # Python instead of a command: work(job, report)
    light: bool = False                        # needs no GPU: runs beside the renders
    saving: bool = False                       # finished, but its result is not stored yet: still "running" outside
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    request: dict | None = field(default_factory=lambda: REQUEST.get())      # what asked for it, see left_over.py
    status: str = "queued"          # queued | running | done | failed | canceled
    progress: float = 0.0
    stage: str = ""
    step: str = ""                  # "k/n" while sampling
    error: str = ""
    created: float = field(default_factory=time.time)
    started: float = 0.0
    finished: float = 0.0
    log: collections.deque = field(default_factory=lambda: collections.deque(maxlen=4000))

    def public(self) -> dict:
        d = {f.name: getattr(self, f.name) for f in fields(self)}
        if d.pop("saving"):
            d["status"] = "running"
        for k in ("env", "pre", "post", "chain", "of", "done", "so_far", "temp_files", "remake", "keep", "build", "work", "request"):
            d.pop(k)
        d["can_retry"] = self.remake is not None
        d["log"] = list(self.log)[-40:]
        return d


def _stop(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is None:
            _kill_tree(p)


def _drop(files: list) -> None:
    for f in files:
        try:
            os.unlink(f)
        except OSError:
            pass


def _first_pass(job: Job) -> str:
    """Where a job of two passes puts what the first one makes."""
    at = len(job.command) - 1 - job.command[::-1].index("-o") if "-o" in job.command else -1
    return str(job.command[at + 1]) if job.stage2 and 0 <= at < len(job.command) - 1 else ""


class JobQueue:
    def __init__(self, parse_progress: Callable[[str], tuple[float, str] | None],
                 on_done: Callable[[Job], None], lease: GpuLease | None = None,
                 clean_line: Callable[[str], tuple[str, bool]] | None = None,
                 step_of: Callable[[str], tuple[int, int] | None] | None = None):
        self.parse_progress = parse_progress
        self.clean_line = clean_line or (lambda l: (l.strip(), False))
        self.step_of = step_of or (lambda l: None)
        self.preview_factory: Callable[[Job], object] | None = None   # -> engines.hud.HudPreview
        self.shown: tuple[Job, object] | None = None                  # the last job with a preview, and its pictures
        self.on_done = on_done
        self.lease = lease or GpuLease()
        self.jobs: dict[str, Job] = {}
        self._order: collections.deque[str] = collections.deque()
        self._cv = threading.Condition()
        self._listeners: list[Listener] = []
        self._light: collections.deque[str] = collections.deque()
        self._procs: dict[str, list[subprocess.Popen]] = {}          # a film cuts several clips at once
        self.keep: Callable[[list[Job]], None] = lambda jobs: None  # gets what is not finished, after every change
        self._stop = False
        self.paused = False
        self.on_submit: Callable[[], None] = lambda: None
        self.prepare: Callable[[Job], list[Job]] = lambda job: []     # what has to be made first, for instance large pictures of a place
        self.on_finished: Callable[[str, int], None] = lambda status, waiting: None
        self.expect: Callable[[Job], float] = lambda job: 0.0      # seconds it will take, see pace.py
        self.note: Callable[[Job], None] = lambda job: None
        self.readable: Callable[[str], bool] = lambda path: True   # can this result be opened? asked before it counts as made
        self.before: Callable[[Job], None] = lambda job: None      # the GPU is ours now; e.g. another engine leaves it
        self.after: Callable[[Job], None] = lambda job: None
        self._worker = threading.Thread(target=self._loop, name="render-queue", daemon=True)
        self._worker.start()
        for _ in range(3):
            threading.Thread(target=self._light_loop, name="light-queue", daemon=True).start()

    # --- listeners -------------------------------------------------------
    def subscribe(self, fn: Listener) -> Callable[[], None]:
        self._listeners.append(fn)
        return lambda: self._listeners.remove(fn) if fn in self._listeners else None

    def _emit(self, job: Job, **extra):
        ev = {"type": "job", "job": job.public(), **extra}
        for fn in list(self._listeners):
            try:
                fn(ev)
            except Exception:
                pass

    def broadcast(self, ev: dict):
        for fn in list(self._listeners):
            try:
                fn(ev)
            except Exception:
                pass

    def _keep(self) -> None:
        if self._stop:                                          # what is cut off by closing the program stays noted
            return
        with self._cv:
            going = [j for j in self.jobs.values() if j.status == "running" and not j.saving]
            going += [self.jobs[i] for i in [*self._order, *self._light] if i in self.jobs]
        try:
            self.keep(going)
        except OSError:
            pass

    def _emit_queue(self):
        self._keep()
        self.broadcast({"type": "queue", **self.state()})

    # --- public API ------------------------------------------------------
    def state(self) -> dict:
        going = [j for j in list(self.jobs.values()) if j.status == "running" and not j.light]
        return {"paused": self.paused, "order": list(self._order), "ids": list(self.jobs),
                "expect": {j.id: self.expect(j) for j in [*going, *(self.jobs[i] for i in list(self._order) if i in self.jobs)]}}

    def pause(self, on: bool) -> None:
        """The job that is running finishes; the next one waits."""
        with self._cv:
            self.paused = on
            self._cv.notify_all()
        self._emit_queue()

    def reorder(self, ids: list[str]) -> None:
        """New order for the waiting jobs; ones not named keep their place behind."""
        with self._cv:
            now = list(self._order)
            first = [i for i in dict.fromkeys(ids) if i in now]
            self._order = collections.deque(first + [i for i in now if i not in first])
        self._emit_queue()

    @staticmethod
    def _model(j: Job) -> str:
        return f"{j.kind}|{j.params.get('checkpoint', '')}|{j.params.get('text_encoder', '')}"

    @staticmethod
    def _after(j: Job, other: Job) -> bool:
        """Whether j has to stay behind `other`, which was queued earlier."""
        a, b = j.meta, other.meta
        if who := (b.get("character") or {}).get("id"):          # its pictures come before what is made from them
            return a.get("project") == b.get("project") and (who in (a.get("cast") or []) or (a.get("character") or {}).get("id") == who)
        if waiting := b.get("for_shots"):                       # large pictures of a place, for the shots that are given them
            return a.get("project") == b.get("project") and ((a.get("board") or {}).get("shot") or a.get("shot")) in waiting
        if drawn := (b.get("board") or {}).get("shot"):          # a shot's still comes before the shot
            return a.get("project") == b.get("project") and drawn in (a.get("shot"), *(a.get("needs") or []))
        return bool(a.get("project")) and a.get("project") == b.get("project") and (b.get("shot") in (a.get("shot"), *(a.get("needs") or [])) if b.get("shot") else j.work is not None)

    def group(self) -> None:
        """Jobs with the same model one after another, so it is loaded once. What needs another job's result stays behind it."""
        with self._cv:
            left = [self.jobs[i] for i in self._order if i in self.jobs]
            now = next((self._model(j) for j in self.jobs.values() if j.status == "running" and not j.light), "")
            order: list[str] = []
            while left:
                ready = [j for k, j in enumerate(left) if not any(self._after(j, x) for x in left[:k])]
                pick = next((j for j in ready if self._model(j) == now), ready[0])
                order.append(pick.id)
                left.remove(pick)
                now = self._model(pick)
            self._order = collections.deque(order)
        self._emit_queue()

    def cancel_waiting(self) -> int:
        ids = list(self._order)
        return sum(self.cancel(i) for i in reversed(ids))

    def forget_finished(self) -> None:
        """Clears the list; the results stay where they are."""
        with self._cv:
            self.jobs = {k: j for k, j in self.jobs.items() if j.saving or j.status in ("queued", "running")}
        self._emit_queue()

    def retry(self, job_id: str) -> Job | None:
        job = self.jobs.get(job_id)
        if not job or not job.remake:
            return None
        new = job.remake()
        new.request = {**job.request, "id": new.id} if job.request else None
        if job.status in ("failed", "canceled"):                 # the new one stands for it
            self.jobs.pop(job_id, None)
        return self.submit(new)

    def retry_failed(self) -> int:
        """Everything that failed, in the order it was asked for. One that cannot be made any more (its shot is gone) stays in the list."""
        done = 0
        for job in [j for j in list(self.jobs.values()) if j.status == "failed" and j.remake]:
            try:
                done += self.retry(job.id) is not None
            except Exception as e:  # noqa: BLE001
                job.error = str(e) or repr(e)
                self._emit(job)
        return done

    def submit(self, job: Job, first: bool = False) -> Job:
        """first: before all that waits, for what carries on with a job just done."""
        for x in self.prepare(job):
            self.submit(x, first)
        with self._cv:
            self.jobs[job.id] = job
            line = self._light if job.light else self._order
            line.appendleft(job.id) if first else line.append(job.id)
            self._cv.notify_all()
        self._emit(job)
        self._emit_queue()
        self.on_submit()
        return job

    def cancel(self, job_id: str) -> bool:
        with self._cv:
            job = self.jobs.get(job_id)
            if not job or job.status not in ("queued", "running"):
                return False
            if job.status == "queued" and job_id in (line := self._light if job.light else self._order):
                line.remove(job_id)
                job.status, job.finished = "canceled", time.time()
                _drop(job.temp_files)                        # trying again writes its own
                self._emit(job)
                self._emit_queue()
                return True
            procs = list(self._procs.get(job_id) or [])
        job.status = "canceled"
        _stop(procs)
        return True

    def list(self) -> list[dict]:
        return [j.public() for j in sorted(self.jobs.values(), key=lambda j: j.created)]

    def shutdown(self):
        with self._cv:
            self._stop = True
            self._cv.notify_all()
            procs = [p for x in self._procs.values() for p in x]
        _stop(procs)

    # --- worker ----------------------------------------------------------
    def _loop(self):
        while True:
            with self._cv:
                while (not self._order or self.paused) and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                job = self.jobs[self._order.popleft()]
                job.status, job.started, job.stage = "running", time.time(), job.meta.get("says") or "starting"     # from here on, cancelling means stopping
            self._emit_queue()
            self._emit(job)
            try:
                with self.lease.hold(job.kind):
                    self.before(job)
                    self._run(job)
                self.after(job)
            except Exception as e:  # noqa: BLE001 - one bad job must not stop the queue
                with self._cv:
                    procs = list(self._procs.get(job.id) or [])
                _stop(procs)
                job.saving = False
                self._fail(job, f"internal error: {e!r}")

    def _light_loop(self):
        while True:
            with self._cv:
                while not self._light and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                job = self.jobs[self._light.popleft()]
                job.status, job.started, job.stage = "running", time.time(), "starting"
            self._emit(job)
            try:
                os.makedirs(os.path.dirname(job.output) or ".", exist_ok=True)
                self._work(job)
            except Exception as e:  # noqa: BLE001
                job.saving = False
                self._fail(job, f"internal error: {e!r}")

    def _run(self, job: Job):
        if job.status == "canceled":                         # while another engine was leaving the GPU
            return self._finish(job)
        job.started = time.time()
        self._hud = None
        if self.preview_factory and job.preview:             # the last job's pictures stay until the next one starts
            if self.shown:
                self.shown[0].preview_steps = []
            self._hud = self.preview_factory(job)
            self.shown = (job, self._hud)
        self._base = self._span = (0.0, 1.0)
        self._emit(job)
        os.makedirs(os.path.dirname(job.output) or ".", exist_ok=True)
        try:
            if job.build:
                try:
                    for k, v in job.build().items():
                        setattr(job, k, v)
                except Exception as e:  # noqa: BLE001 - e.g. the shot before it has no version
                    return self._fail(job, str(e) or repr(e))
                if job.status == "canceled":
                    return self._finish(job)
            if job.work:
                return self._work(job)
            for cmd in job.pre:                          # e.g. pad an inpaint canvas onto the frame grid
                if callable(cmd):
                    try:
                        cmd()
                    except Exception as e:  # noqa: BLE001
                        return self._fail(job, str(e) or repr(e))
                elif self._exec(job, cmd, parse=False) != 0:
                    return self._fail(job, f"preparation failed: {next((x for x in job.log if x), os.path.basename(str(cmd[0])))}")
                if job.status == "canceled":
                    return self._finish(job)
            if job.chain:
                return self._chain(job)
            relay = "--canvas" in job.stage2                  # a second render that goes on from the first, not an enlarging
            split = (0.5 if relay else 0.8) if job.stage2 else 1.0
            self._span = self._within(0.0, split)
            code = self._exec(job, job.command)
            if job.status == "canceled":
                return self._finish(job)
            if job.stage2:
                if code != 0:
                    return self._fail(job, self._tela_error(job, code))
                self._span = self._within(split, 1.0)
                job.stage = "starting" if relay else "upscaling"
                self._emit(job)
                code = self._exec(job, job.stage2)
                if job.status == "canceled":
                    if job.keep:
                        job.keep()
                    return self._finish(job)
            if code != 0 or not self._made(job.output):
                why = self._tela_error(job, code)
                if job.keep and job.keep():
                    return self._fail(job, f"kept_latent:{self.explain(why)}")
                if not self._keep_first(job):
                    return self._fail(job, why)
                job.meta["kept"], job.error = "first", f"kept_first:{self.explain(why)}"
            if why := self._post(job):                   # the render itself is good: it stays, and says what is missing
                if job.status == "canceled":
                    return self._finish(job)
                job.meta["kept"], job.error = "raw", f"kept_raw:{why}"
            job.saving = True
            job.status, job.progress, job.stage = "done", 1.0, "done"
            self._finish(job)
        finally:
            _drop(job.temp_files)

    def _within(self, a: float, b: float) -> tuple[float, float]:
        lo, hi = getattr(self, "_base", (0.0, 1.0))
        return lo + (hi - lo) * a, lo + (hi - lo) * b

    def _chain(self, job: Job):
        """One render after another, then `post` makes one file of them. What is finished stays for trying again."""
        whole, before = sum(x[0] for x in job.chain) or 1, 0.0
        had = len(list(takewhile(bool, job.done)))

        def failed(msg: str) -> None:
            n = len(list(takewhile(bool, job.done)))         # a part behind the gap: some were made anew, and the version they belong to is still there
            if job.so_far and job.status != "canceled" and n > had and not any(job.done[n:]):
                try:                                         # what is finished is a version by itself, to go on from
                    job.so_far()
                    job.meta["so_far"] = job.saving = self._made(job.output)
                except Exception as e:  # noqa: BLE001
                    job.log.append(str(e) or repr(e))
            self._fail(job, f"kept_parts:{self.explain(msg)}" if job.meta.get("so_far") else msg)
        for n, (weight, make, place) in enumerate(job.chain):
            job.part, job.stage, job.step = f"{place + 1}/{job.of or len(job.chain)}", "starting", ""
            self._base = self._span = (before / whole, (before + weight) / whole)
            before += weight
            if n and self.preview_factory and job.preview:
                job.preview_steps = []                       # the part before's pictures go with its preview
                self._hud = self.preview_factory(job)
                self.shown = (job, self._hud)
            self._emit(job)
            steps = make()
            job.temp_files += steps.get("temp_files") or []
            job.command, job.stage2 = steps["command"], steps.get("stage2") or []
            for cmd in steps.get("pre") or []:
                if self._exec(job, cmd, parse=False) != 0 and job.status != "canceled":
                    return failed(f"preparation failed: {next((x for x in reversed(job.log) if x), os.path.basename(str(cmd[0])))}")
                if job.status == "canceled":
                    return self._finish(job)
            for i, cmd in enumerate(c for c in (job.command, job.stage2) if c):
                self._span = self._within(0.8, 1.0) if i else self._within(0.0, 0.8 if job.stage2 else 1.0)
                if i:
                    job.stage = "upscaling"
                    self._emit(job)
                code = self._exec(job, cmd)
                if job.status == "canceled":
                    return self._finish(job)
                made = cmd[len(cmd) - cmd[::-1].index("-o")]
                if code != 0 or not self._made(str(made)):
                    return failed(self._tela_error(job, code))
            if why := self._post(job, steps.get("post") or []):
                return self._finish(job) if job.status == "canceled" else failed(why)
            self._keep()                                     # the finished part is noted, should the program be closed now
        job.part, job.stage = "", "saving"
        self._emit(job)
        if why := self._post(job):
            return self._finish(job) if job.status == "canceled" else self._fail(job, why)
        if job.status == "canceled":
            return self._finish(job)
        if not self._made(job.output):
            return self._fail(job, "the parts could not be put together")
        job.saving = True
        job.status, job.progress, job.stage = "done", 1.0, "done"
        self._finish(job)

    def _made(self, path: str) -> bool:
        """Code 0 alone does not make a result: the file is there, has something in it, and opens."""
        try:
            return os.path.getsize(path) > 0 and self.readable(path)
        except OSError:
            return False

    def _keep_first(self, job: Job) -> bool:
        """The second pass failed: what the first one made becomes the result, not a working file to throw away."""
        first = _first_pass(job)
        if not first or first.lower().endswith(".safetensors") or not self._made(first):          # a latent file is nothing to look at
            return False
        try:
            shutil.move(first, job.output)
        except OSError:                                  # something still holds the broken result: beside it, then
            job.output, job.temp_files = first, [f for f in job.temp_files if os.path.splitext(f)[0] != os.path.splitext(first)[0]]
            return True
        beside = [os.path.splitext(x)[0] + ".json" for x in (first, job.output)]
        if os.path.isfile(beside[0]):
            with contextlib.suppress(OSError):
                shutil.move(*beside)
        return True

    def _post(self, job: Job, steps: list | None = None) -> str:
        """The steps after the render, e.g. trimming back to the canvas length. Answers with what went wrong."""
        for cmd in job.post if steps is None else steps:
            try:
                if callable(cmd):                        # work on the finished picture
                    cmd()
                elif cmd and cmd[0] == "<replace>":
                    os.replace(cmd[1], cmd[2])
                elif self._exec(job, cmd, parse=False) != 0:
                    return next((x for x in reversed(job.log) if x), "") or f"{' '.join(map(str, cmd[:3]))} ..."
            except Exception as e:  # noqa: BLE001
                return str(e) or repr(e)
        return ""

    def _work(self, job: Job):
        def report(progress: float | None = None, stage: str = "", line: str = ""):
            if job.status == "canceled":
                raise Canceled
            if progress is not None:
                job.progress = max(0.0, min(1.0, progress))
            job.stage = stage or job.stage
            if line:
                job.log.append(line)
            self._emit(job, **({"line": line} if line else {}))
        try:
            job.work(job, report)
        except Canceled:
            return self._finish(job)
        except Exception as e:  # noqa: BLE001
            return self._finish(job) if job.status == "canceled" else self._fail(job, str(e) or repr(e))
        if job.status == "canceled":
            return self._finish(job)
        job.saving = True
        job.status, job.progress, job.stage = "done", 1.0, "done"
        self._finish(job)

    def run_command(self, job: Job, cmd: list[str], parse: bool = False, on_line: Callable[[str], None] | None = None) -> int:
        """For work(): runs a program that cancelling the job stops. on_line gets each line as it comes."""
        return self._exec(job, cmd, parse=parse, on_line=on_line)

    def _finish(self, job: Job):
        """Store the result first, then say so: whoever hears "done" finds the version in the project."""
        job.finished = time.time()
        self.note(job)
        self._store(job)
        self._emit(job)
        self._keep()
        # brief: a moment's work for a window that is open; it is no reason for a notice, nor to shut the PC down
        self.on_finished("" if job.meta.get("brief") else job.status, sum(j is not job and j.status in ("queued", "running") for j in list(self.jobs.values())))

    def _store(self, job: Job):
        try:
            self.on_done(job)
        except Exception as e:  # noqa: BLE001
            job.error = f"saved, but not recorded: {e!r}"
        finally:
            job.saving = False

    def explain(self, msg: str) -> str:
        """What failed, as the user is told. The program puts more in when it can."""
        return msg

    def _fail(self, job: Job, msg: str):
        if job.status != "canceled":
            job.status, job.error = "failed", self.explain(msg)
        self._finish(job)

    @staticmethod
    def _tela_error(job: Job, code: int) -> str:
        return next((l for l in reversed(job.log) if l.startswith("tela:") or "error" in l.lower()),
                    f"exited with code {code}")

    def _exec(self, job: Job, cmd: list[str], parse: bool = True, on_line: Callable[[str], None] | None = None) -> int:
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        try:
            proc = tether(subprocess.Popen([str(c) for c in cmd], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    env=os.environ | job.env, creationflags=flags))
        except OSError as e:
            gone = not Path(str(cmd[0]) or "-").is_file() and Path(str(cmd[0])).stem.lower() in ("", "tela")
            job.log.append("tela: no_tela" if gone else str(e))
            return -1
        with self._cv:
            self._procs.setdefault(job.id, []).append(proc)
        if job.status == "canceled":                     # cancelled just before it started
            _kill_tree(proc)
        assert proc.stdout is not None
        # Read in chunks: the HUD writes a lot, and lines end in \r as well as \n.
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        fd = proc.stdout.fileno()
        pictures = PictureFilter()

        def plain(line: str) -> None:
            job.log.append(line.strip())
            if on_line:
                on_line(line)
        buf = ""
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            buf += decoder.decode(pictures.feed(chunk))
            *lines, buf = re.split(r"[\r\n]", buf)
            for line in lines:
                if line == pictures.MARK:
                    self._picture(job, pictures.pictures.popleft())
                elif line.strip():
                    self._line(job, line) if parse else plain(line)
        buf += decoder.decode(b"", final=True)
        if buf.strip():
            self._line(job, buf) if parse else plain(buf)
        code = proc.wait()
        with self._cv:
            self._procs[job.id].remove(proc)
            if not self._procs[job.id]:
                del self._procs[job.id]
        return code

    def _picture(self, job: Job, picture: tuple[int, int, bytes]):
        if getattr(self, "_hud", None) is not None and self._hud.picture(*picture):
            self._shown(job)
            self._emit(job)

    def _shown(self, job: Job):
        job.preview_n += 1
        job.preview_steps, job.preview_info = self._hud.public(), self._hud.info

    def _line(self, job: Job, line: str):
        text, hud = self.clean_line(line)
        changed = False
        if getattr(self, "_hud", None) is not None:
            if self._hud.feed(line):
                self._shown(job)
                changed = True
            if hud:
                st = self.step_of(line)
                self._hud.note(text, f"{st[0]}/{st[1]}" if st else "")
        if at := part_of(line):
            self._span = self._within((at[0] - 1) / at[1], at[0] / at[1])
        hit = self.parse_progress(line)
        if hit:
            lo, hi = getattr(self, "_span", (0.0, 1.0))
            frac = lo + (hi - lo) * hit[0]
            if frac >= job.progress and (frac > job.progress or hit[1] != job.stage):
                job.progress, job.stage = frac, hit[1]
                changed = True
        st = self.step_of(line)
        if st and f"{st[0]}/{st[1]}" != job.step:
            job.step = f"{st[0]}/{st[1]}"
            changed = True
        if hud:
            # The live HUD redraws constantly; only progress changes go out.
            if changed:
                self._emit(job)
            return
        if text:
            job.log.append(text)
            self._emit(job, line=text)
        elif changed:
            self._emit(job)


def _kill_tree(proc: subprocess.Popen):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        proc.kill()
