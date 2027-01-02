"""Blender, in the background and never seen: one run per job, started with scripts/blender_set.py and a job file."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Callable

from ..installed import EXE, _first, _program_dirs
from .library import load_things

SCRIPT = Path(__file__).parents[1] / "scripts" / "blender_set.py"
OLDEST = (4, 2)


def find(home: Path | None = None) -> str:
    """The one in the program's own folder, else an installed one, the newest first."""
    own = [home / "blender" / f"blender{EXE}"] if home else []
    dirs = _program_dirs("Blender")
    base = Path(os.environ.get("ProgramFiles") or "C:/Program Files") / "Blender Foundation"
    dirs += sorted((d for d in base.glob("Blender*") if d.is_dir()), key=lambda d: [int(x) for x in re.findall(r"\d+", d.name)], reverse=True) if base.is_dir() else []
    import shutil
    return _first([*own, *(d / f"blender{EXE}" for d in dirs)]) or shutil.which("blender") or ""


def version(exe: str) -> tuple[int, int] | None:
    """None: it is not Blender, or does not start."""
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"^Blender (\d+)\.(\d+)", r.stdout or "", re.M)
    return (int(m[1]), int(m[2])) if m else None


def card(index: int) -> str:
    """How Blender calls the card the program works with: by its place on the bus, for two cards can have one name."""
    try:
        r = subprocess.run(["nvidia-smi", f"--id={index}", "--query-gpu=pci.bus_id", "--format=csv,noheader"], capture_output=True, text=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.match(r"[0-9A-Fa-f]{4}([0-9A-Fa-f]{4}:[0-9A-Fa-f]{2}:[0-9A-Fa-f]{2})", r.stdout.strip())
    return m[1].lower() if m else ""


def command(exe: str, job: Path) -> list[str]:
    return [exe, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "3", "-P", str(SCRIPT), "--", str(job)]


def write_job(path: Path, **what) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"things": load_things(), **what}, ensure_ascii=False), encoding="utf-8")
    return path


class Heard:
    """What the script says while it runs."""

    def __init__(self, report: Callable[[float, str], None]):
        self.report, self.said, self.error = report, {}, ""

    def line(self, x: str) -> None:
        if x.startswith("@@ "):
            what, _, rest = x[3:].partition(" ")
            try:
                v = json.loads(rest or '""')
            except ValueError:
                return
            if what == "progress":
                self.report(float(v[0]), str(v[1]))
            else:
                self.said[what] = v
        elif re.match(r"\s*(\w*Error|\w*Exception|Error)\b", x) and not self.error:
            self.error = x.strip()[:300]

    @property
    def done(self) -> bool:
        return "done" in self.said
