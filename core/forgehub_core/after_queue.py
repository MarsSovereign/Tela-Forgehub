"""What happens when the render queue runs empty: a sound, a desktop notice, and (when switched on) turning the PC off.

Ported from the WebUI's auto_shutdown.py and completion_notify.py. The shutdown is Windows' own timer
(`shutdown /s /t`), so it can be called off at any time, here or with `shutdown /a`.
"""
from __future__ import annotations

import base64
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable
from xml.sax.saxutils import escape

ASSETS = Path(__file__).parent / "assets"
AUMID = "Forgehub.TelaForgehub"
DELAYS = (60, 180, 300, 600, 1800, 3600)

TEXT = {
    "zh-CN": {"done": "队列已完成", "failed": "队列已完成（有失败）", "sum": "成功 {done} 个，失败 {failed} 个 · 用时 {t}", "off": "Tela Forgehub 的队列已跑完，电脑即将关机", "test": "测试通知", "test2": "队列跑完时会这样提醒"},
    "zh-TW": {"done": "佇列已完成", "failed": "佇列已完成（有失敗）", "sum": "成功 {done} 個，失敗 {failed} 個 · 用時 {t}", "off": "Tela Forgehub 的佇列已跑完，電腦即將關機", "test": "測試通知", "test2": "佇列跑完時會這樣提醒"},
    "en": {"done": "Queue finished", "failed": "Queue finished with failures", "sum": "{done} done, {failed} failed · {t}", "off": "Tela Forgehub has finished its queue; the PC is about to turn off", "test": "Test notice", "test2": "This is how a finished queue is announced"},
}


def _clock(sec: float) -> str:
    m, s = divmod(int(round(sec)), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _run(cmd: list[str]) -> tuple[bool, str]:
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=20, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    raw = r.stderr or r.stdout or b""
    for enc in ("utf-8", "mbcs" if os.name == "nt" else "latin-1"):
        try:
            return r.returncode == 0, raw.decode(enc).strip()
        except UnicodeDecodeError:
            continue
    return r.returncode == 0, ""


def play_chime() -> tuple[bool, str]:
    if os.name != "nt":
        return False, "sound is Windows only"
    import winsound
    try:
        winsound.PlaySound(str(ASSETS / "done.wav"), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return True, ""
    except RuntimeError as e:
        return False, str(e)


def _register_app() -> None:
    """Gives the notice our name and icon in Windows' notification centre."""
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{AUMID}", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Tela Forgehub")
        winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, str(ASSETS / "icon.png"))


def toast_script(title: str, line: str) -> str:
    xml = (f'<toast><visual><binding template="ToastGeneric"><text>{escape(title)}</text><text>{escape(line)}</text></binding></visual>'
           '<audio silent="true"/></toast>')
    data = base64.b64encode(xml.encode()).decode()
    return ("$ErrorActionPreference='Stop'\n"
            "[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]\n"
            "[void][Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime]\n"
            "$d=New-Object Windows.Data.Xml.Dom.XmlDocument\n"
            f"$d.LoadXml([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{data}')))\n"
            f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{AUMID}').Show((New-Object Windows.UI.Notifications.ToastNotification $d))\n")


def show_toast(title: str, line: str) -> tuple[bool, str]:
    if os.name != "nt":
        return False, "notices are Windows only"
    try:
        _register_app()
    except OSError:
        pass                                          # the notice still shows, without our name
    enc = base64.b64encode(toast_script(title, line).encode("utf-16-le")).decode()
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / r"System32\WindowsPowerShell\v1.0\powershell.exe"
    return _run([str(exe), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc])


class AfterQueue:
    """Listens to the queue; `settings` is a callable so changes count at once."""

    def __init__(self, settings: Callable[[], object], emit: Callable[[dict], None], *, run=_run, chime=play_chime, toast=show_toast):
        self._settings, self._emit, self._run, self._chime, self._toast = settings, emit, run, chime, toast
        self._lock = threading.RLock()
        self.armed, self.delay, self.due, self.error = False, 180, 0.0, ""       # not kept over a restart, on purpose
        self._done = self._failed = 0
        self._since = 0.0

    def state(self) -> dict:
        with self._lock:
            return {"armed": self.armed, "delay": self.delay, "due": self.due, "left": max(0, round(self.due - time.time())) if self.due else 0, "error": self.error}

    def _changed(self) -> dict:
        s = self.state()
        self._emit({"type": "shutdown", **s})
        return s

    def _call_off(self) -> bool:
        """False: Windows would not, so the PC still turns off at `due`, and the user has to know."""
        if self.due:
            ok, err = self._run(["shutdown", "/a"])
            if not ok and "1116" not in err:                         # 1116: nothing was scheduled any more
                self.error = f"cancel:{err or 'shutdown /a'}"
                return False
            self.due = 0.0
        self.error = ""
        return True

    def arm(self, on: bool, delay: int | None = None) -> dict:
        with self._lock:
            self.armed, self.error = bool(on), ""
            if delay is not None:
                self.delay = max(10, min(3600, int(delay)))
            if not on:
                self._call_off()
            elif self.due and delay is not None:                    # already counting: count from the new time
                if self._call_off():
                    self._schedule()
        return self._changed()

    def _schedule(self) -> None:
        ok, err = self._run(["shutdown", "/s", "/t", str(self.delay), "/c", self._text()["off"]])
        self.due, self.error = (time.time() + self.delay, "") if ok else (0.0, err or "shutdown failed")

    def _text(self) -> dict:
        return TEXT.get(getattr(self._settings(), "language", ""), TEXT["zh-CN"])

    # --- from the queue ---
    def on_submit(self) -> None:
        with self._lock:
            if not self._since:
                self._since = time.time()
            if not self.due:
                return
            self._call_off()                                         # new work: the PC stays on until that is done too
        self._changed()

    def on_finished(self, status: str, waiting: int) -> None:
        with self._lock:
            self._done += status == "done"
            self._failed += status == "failed"
            if waiting:
                return
            done, failed, since = self._done, self._failed, self._since
            self._done = self._failed = 0
            self._since = 0.0
            if not done + failed or status == "canceled":            # stopped by hand: the user is here
                return
            armed = self.armed
            if armed and not self.due:                               # one that could not be called off is still running
                self._schedule()
        if armed:
            self._changed()
        s, t = self._settings(), self._text()
        threading.Thread(target=self._announce, daemon=True, name="queue-notice", args=(
            getattr(s, "notify_sound", True), getattr(s, "notify_desktop", True), t["failed" if failed else "done"],
            t["sum"].format(done=done, failed=failed, t=_clock(time.time() - since) if since else "—"))).start()

    def _announce(self, sound: bool, desktop: bool, title: str, line: str) -> dict:
        out = {}
        if sound:
            ok, err = self._chime()
            out["sound"] = "" if ok else err or "failed"
        if desktop:
            ok, err = self._toast(title, line)
            out["desktop"] = "" if ok else err or "failed"
        return out

    def test(self) -> dict:
        t = self._text()
        return self._announce(True, True, t["test"], t["test2"])
