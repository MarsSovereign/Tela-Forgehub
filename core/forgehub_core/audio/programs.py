"""ACE Music and VoiceStudio, driven through the command lines they ship with, and who may stay on the GPU.

Both keep a service with their models loaded. ACE takes over 12 GB, so it leaves the GPU before another engine starts and
after some idle minutes. Only a service started here is stopped; one the user opened is used and left alone.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable

from ..safe_files import read_json, write_json

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
IDLE_SECONDS = 300


class EngineError(RuntimeError):
    pass


def last_json(lines: list[str]) -> Any:
    """The JSON a command printed at the end of its output, one-line or pretty-printed."""
    text = "\n".join(lines)
    for i in range(len(lines)):
        if lines[i].lstrip()[:1] in "{[" and lines[i].strip():
            try:
                return json.loads("\n".join(lines[i:]))
            except ValueError:
                continue
    raise EngineError(text.strip().splitlines()[-1] if text.strip() else "no answer")


def call(cmd: list[str], timeout: float = 60) -> tuple[int, str, str]:
    try:
        r = subprocess.run([str(c) for c in cmd], capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise EngineError(f"{Path(cmd[0]).name}: no answer in {timeout:.0f} s") from None
    except OSError as e:
        raise EngineError(str(e)) from None
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def ask(cmd: list[str], timeout: float = 60) -> Any:
    code, out, err = call(cmd, timeout)
    if code != 0:
        raise EngineError(error_text(err or out))
    return last_json(out.splitlines())


def error_text(raw: str) -> str:
    """What went wrong, without the program's own wrapping."""
    lines = [x.strip() for x in raw.splitlines() if x.strip()]
    for i in range(len(lines)):
        if lines[i].startswith("{"):
            try:
                d = json.loads("\n".join(lines[i:]))
                e = d.get("error") or d.get("detail") or d.get("message") or d
                return str(e.get("message") or e.get("detail") or e) if isinstance(e, dict) else str(e)
            except ValueError:
                break
    hit = next((x for x in lines if x.lower().startswith("error")), "")
    return hit.split(":", 1)[-1].strip() if hit else (lines[-1] if lines else "failed")


class Started(dict):
    """Which services this program started; also in a file, so that they are still known after a crash."""

    def __init__(self, note: Path | None):
        super().__init__({k: tuple(v) for k, v in read_json(note, dict, {}).items() if isinstance(v, list)} if note else {})
        self.note = note

    def _keep(self) -> None:
        if self.note:
            try:
                write_json(self.note, {k: list(v) for k, v in self.items()}, backup=False)
            except OSError:
                pass

    def __setitem__(self, k: str, v: tuple) -> None:
        super().__setitem__(k, v)
        self._keep()

    def pop(self, k: str, *default: Any) -> Any:
        was = k in self
        v = super().pop(k, *default)
        if was:
            self._keep()
        return v


class Programs:
    """Starts, watches and stops the two services."""

    def __init__(self, settings: Callable[[], Any], waiting: Callable[[], bool] = lambda: False, note: Path | None = None):
        self.settings = settings
        self.waiting = waiting                     # is something in the queue about to use the GPU
        self.ours: dict[str, tuple] = Started(note)      # service -> what it was started with
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        if self.ours:                              # left on the GPU when the program ended without closing
            threading.Thread(target=self._leave, daemon=True).start()

    def exe(self, name: str) -> str:
        path = getattr(self.settings(), f"{name}_exe")
        if not path or not Path(path).is_file():
            raise EngineError(f"missing:{name}")
        return path

    def found(self, name: str) -> bool:
        path = getattr(self.settings(), f"{name}_exe")
        return bool(path) and Path(path).is_file()

    # ---- ACE Music -----------------------------------------------------------------------
    def ace_state(self) -> dict:
        try:
            code, out, _ = call([self.exe("ace"), "ps", "--json"], 15)
            return last_json(out.splitlines()) if code == 0 else {"running": False}
        except EngineError:
            return {"running": False}

    def ace_ready(self, start: list[str], run: Callable[[list[str]], int], report: Callable[..., None]) -> None:
        """The service is up with these start options; another set means starting it again."""
        self._hold()
        want, up = tuple(start), self.ace_state().get("running")
        if up and "ace" in self.ours and self.ours["ace"] != want:
            self.stop("ace")
            up = False
        if not up:
            report(0.02, "loading models")
            self.ours["ace"] = want                # also when it fails half way: then there is something to stop
            if run([self.exe("ace"), "service", "start", *start]) != 0:
                self.stop("ace")
                raise EngineError("ACE Music 没有启动成功，详情见这条任务的日志")

    # ---- VoiceStudio ----------------------------------------------------------------------
    def voice_up(self) -> bool:
        try:
            code, out, _ = call([self.exe("voice"), "status"], 30)
        except EngineError:
            return False
        return code == 0 and "not running" not in out.lower()

    def voice_mark(self) -> None:
        """Its commands start it by themselves; remember that it was us."""
        self._hold()
        if "voice" not in self.ours and not self.voice_up():
            self.ours["voice"] = ()

    # ---- leaving the GPU ------------------------------------------------------------------
    def stop(self, name: str) -> None:
        if self.ours.pop(name, None) is None:
            return
        cmd = [self.exe("ace"), "service", "stop"] if name == "ace" else [self.exe("voice"), "stop"]
        try:
            call(cmd, 60)
        except EngineError:
            pass

    def make_room(self, kind: str) -> None:
        """Before a job of this kind starts: the others give their memory back."""
        self._hold()
        for name in list(self.ours):
            if name != kind:
                self.stop(name)

    def _hold(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None

    def rest(self) -> None:
        """After a job: if nothing follows, they leave in a few minutes."""
        self._hold()
        if not self.ours:
            return
        with self._lock:
            self._timer = threading.Timer(IDLE_SECONDS, self._leave)
            self._timer.daemon = True
            self._timer.start()

    def _leave(self) -> None:
        if not self.waiting():
            self.make_room("")

    def beside(self) -> list[str]:
        """Services with models loaded that were opened outside of this program, so it leaves them alone."""
        return [n for n, up in (("ACE Music", "ace" not in self.ours and self.found("ace") and self.ace_state().get("running")),
                                ("VoiceStudio", "voice" not in self.ours and self.found("voice") and self.voice_up())) if up]

    def release(self) -> None:
        self.make_room("")
