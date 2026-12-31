"""Writing files so that a crash or a power cut leaves either the old or the new content, and reading them so that
a damaged one is put aside and its last good copy used, never silently replaced by an empty one."""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any


def write_text(path: Path, text: str, *, backup: bool = False) -> None:
    """`backup`: the content from before stays next to it as <name>.bak."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    if backup and path.is_file():
        try:
            shutil.copyfile(path, path.with_name(path.name + ".bak"))
        except OSError:
            pass
    for _ in range(20):
        try:
            tmp.replace(path)
            return
        except PermissionError:                 # Windows: a reader or a virus scanner holds the file for a moment
            time.sleep(0.05)
    try:
        tmp.replace(path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def write_json(path: Path, data: Any, *, indent: int | None = 1, backup: bool = True) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=indent), backup=backup)


def put_aside(path: Path) -> Path | None:
    """A damaged file is kept for the user, under a name nothing reads."""
    to = path.with_name(f"{path.name}.damaged-{time.strftime('%Y%m%d-%H%M%S')}")
    try:
        path.replace(to)
        return to
    except OSError:
        return None


def read_json(path: Path, kind: type | tuple[type, ...], default: Any) -> Any:
    """The file's content; if it is damaged, that of its .bak; `default` when there is neither."""
    for f in (path, path.with_name(path.name + ".bak")):
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            if f is path:                       # not damaged, just not there (deleted on purpose, or never written)
                return default
            continue
        except OSError:
            continue
        except ValueError:
            data = None
        if isinstance(data, kind):
            return data
        if f is path:
            put_aside(path)
    return default
