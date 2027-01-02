"""A project's material as it lies on the disk: folders, what goes into which, and moving things about.

A file is known by its place (media/<folders>/<name>) wherever it is used: in shots, versions, characters, tracks, the steps of undo, the
saved states. So a move is told to all of them, and to the other projects of this computer that use the same folder."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

from . import routes as R
from .characters import marks

MADE = ("软件生成", "Generated")                    # the folder for what the program makes, in both languages
GROUPS = {"角色": "Characters", "场景": "Places", "道具": "Props", "分镜图": "Storyboard", "首帧": "First frames", "要素提取": "Extracted", "截帧": "Stills", "蒙版": "Masks", "声音": "Sound", "超分": "Upscaled",
          "片场": "Stages", "图片": "Pictures", "视频": "Videos"}
LABELS = {"board": "分镜图", "sheet": "角色", "keyframe": "首帧", "reframe": "首帧", "element": "要素提取", "face": "要素提取", "motion": "要素提取", "upscale": "超分", "rife": "超分", "dub": "声音"}
MOST_MOVES = 200


def group_of(item: dict) -> str:
    """Which folder something the program made belongs to."""
    label, source = item.get("label") or "", item.get("source") or ""
    if source in ("mask", "frame"):
        return "蒙版" if source == "mask" else "截帧"
    if label == "set":
        return "场景"
    if source == "floor":
        return "片场"
    if label == "character":
        return item.get("bin") if item.get("bin") in GROUPS else "角色"
    return LABELS.get(label) or {"audio": "声音", "image": "图片"}.get(item.get("kind") or "", "视频")


def made_folder(group: str, english: bool) -> str:
    return f"{MADE[1]}/{GROUPS[group]}" if english else f"{MADE[0]}/{group}"


def clean(path: str) -> str:
    """A folder inside the library, "" for the library itself."""
    from .projects import ProjectError
    parts = [x.strip() for x in str(path).replace("\\", "/").split("/") if x.strip()]
    for x in parts:
        if x.startswith(".") or x.endswith(".") or re.search(r'[<>:"|?*\x00-\x1f]', x) or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", x):
            raise ProjectError(f"folder_name:{x}")
    return "/".join(parts)


def folders(base: Path) -> list[str]:
    out = []
    for at, dirs, _ in os.walk(base):
        dirs[:] = sorted(x for x in dirs if not x.startswith((".", "$")))
        out += [(Path(at) / x).relative_to(base).as_posix() for x in dirs]
    return sorted(out)


def free_name(folder: Path, name: str) -> Path:
    dest, n = folder / name, 2
    while dest.exists():
        dest = folder / f"{Path(name).stem}_{n}{Path(name).suffix}"
        n += 1
    return dest


# ---- telling everybody ---------------------------------------------------------------------------------------
def swap_paths(text: str, paths: dict[str, str]) -> str:
    """In a project as JSON. A file may be followed by how it is used: media/a.png:768, media/a.mp4#1.5+0."""
    def new(m: re.Match) -> str:
        whole = m[1]
        if whole in paths:
            return f'"{paths[whole]}"'
        for i in range(len(whole) - 1, 0, -1):
            if whole[i] in ":#@|" and whole[:i] in paths:
                return f'"{paths[whole[:i]]}{whole[i:]}"'
        return m[0]
    return re.sub(r'"((?:media|takes)/[^"\\]*)"', new, text)


def swap_marks(text: str, now: dict[str, str]) -> str:
    return re.sub(r'"([0-9a-f]{10}|[0-9a-f]{16})"', lambda m: f'"{now.get(m[1], m[1])}"', text) if now else text


def _dumps(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False)


def _marks(data: dict) -> dict[tuple, str]:
    """What versions are compared by: the settings of each shot, and how each character looks."""
    out = {("s", r["id"], x): R.signature(R.params_of(data, r, x)) for r in data["routes"] for x in r["ids"]}
    for c in data.get("characters") or []:
        for i, x in enumerate(marks(f"@{c['name']}", [c]).get(c["id"], [])):
            out["c", c["id"], i] = x
    return out


def _moved(data: dict, paths: dict[str, str]) -> dict:
    """The project with the files at their new places. Versions that were up to date by its settings still are."""
    before = _dumps(data)
    text = swap_paths(before, paths)
    if text == before:
        return data
    old, new = _marks(data), json.loads(text)
    now = {old[k]: v for k, v in _marks(new).items() if old.get(k) and old[k] != v}
    return json.loads(swap_marks(text, now))


def told(p: Any, paths: dict[str, str]) -> bool:
    """The files are somewhere else: a project that uses them says so everywhere. Steps of undo and saved states follow when they are gone back to."""
    history = p.data.pop("moved", None) or []
    data = _moved(p.data, paths)
    changed = data is not p.data or any(swap_paths(x, paths) != x for x in (*p.undo, *p.redo))
    p.data = data
    p.data["moved"] = [*history, {"time": time.time(), "paths": paths}][-MOST_MOVES:] if changed else history
    return changed


def caught_up(old: dict, history: list[dict]) -> dict:
    """An earlier state, with the files where they are now: it knows of the moves before it, so those after it are still to be told."""
    knows = max((m["time"] for m in old.pop("moved", None) or []), default=0)
    for m in history:
        if m["time"] > knows:
            old = _moved(old, m["paths"])
    if history:
        old["moved"] = history
    return old


# ---- moving ----------------------------------------------------------------------------------------------------
def _busy(p: Any, rels: list[str], busy: Any) -> None:
    from .projects import ProjectError, texts_in
    texts = "\n".join(x.replace("\\", "/").lower() for x in texts_in(busy) if len(x) < 2000)
    for rel in rels:
        if rel.lower() in texts or str(p.abs(rel)).replace("\\", "/").lower() in texts:
            raise ProjectError(f"library_busy:{rel.rsplit('/', 1)[-1]}")


def _tell(store: Any, p: Any, paths: dict[str, str]) -> None:
    others = []
    if p.library:
        home = p.library.resolve()
        for pid in store.folders():
            try:
                q = store.get(pid)
            except (ValueError, OSError):
                continue
            if q is not p and q.library and q.library.resolve() == home:
                others.append(q)
    for q in (p, *others):
        with q.lock:
            if told(q, paths):
                store._write(q)
                store._emit(q, "library")


def move_assets(store: Any, pid: str, ids: list[str], folder: str, busy: Any = ()) -> int:
    """Into a folder of the library; from there or from what the program made before that had a place there."""
    from .projects import ProjectError
    p, folder = store.get(pid), clean(folder)
    base = p.media_dir()
    rels = list(dict.fromkeys(f for i in ids if (f := p.asset(i)["file"]) and f.rpartition("/")[0] != f"media/{folder}".rstrip("/")))
    _busy(p, rels, busy)
    into, done, wrong = base / folder, {}, None
    into.mkdir(parents=True, exist_ok=True)
    for rel in rels:
        src = p.abs(rel)
        dest = free_name(into, src.name)
        try:
            shutil.move(str(src), str(dest))
        except OSError as e:
            wrong = e
            break
        done[rel] = p.rel(dest)
    if done:
        _tell(store, p, done)
    if wrong:
        raise ProjectError(f"library_busy:{Path(getattr(wrong, 'filename', '') or '').name}")
    return len(done)


def make_folder(store: Any, pid: str, path: str) -> str:
    from .projects import ProjectError
    path = clean(path)
    at = store.get(pid).media_dir() / path
    if not path or at.exists():
        raise ProjectError(f"folder_exists:{path}")
    at.mkdir(parents=True)
    return path


def move_folder(store: Any, pid: str, path: str, to: str, busy: Any = ()) -> str:
    """Another name or another place, with all that is in it."""
    from .projects import ProjectError
    p, path, to = store.get(pid), clean(path), clean(to)
    base = p.media_dir()
    src, dest = base / path, base / to
    if not path or not src.is_dir():
        raise ProjectError(f"no such folder: {path}")
    if path == to:
        return to
    same = path.lower() == to.lower()                    # only the case of the name changes
    if not to or (dest.exists() and not same) or f"{to}/".lower().startswith(f"{path}/".lower()) and not same:
        raise ProjectError(f"folder_exists:{to}")
    rels = [f"media/{f.relative_to(base).as_posix()}" for f in src.rglob("*") if f.is_file()]
    _busy(p, rels, busy)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(src, dest)
    except OSError as e:
        raise ProjectError(f"library_busy:{Path(getattr(e, 'filename', '') or path).name}") from None
    if rels:
        _tell(store, p, {x: f"media/{to}{x[len('media/') + len(path):]}" for x in rels})
    return to


def remove_folder(store: Any, pid: str, path: str) -> None:
    """An empty one only."""
    from .projects import ProjectError
    path = clean(path)
    at = store.get(pid).media_dir() / path
    if not path or not at.is_dir():
        raise ProjectError(f"no such folder: {path}")
    try:
        at.rmdir()
    except OSError:
        raise ProjectError("folder_full") from None


# ---- what the program makes ------------------------------------------------------------------------------------
def keep(store: Any, pid: str, path: Path | str, item: dict) -> Path:
    """Something finished goes into the library, into its group's folder. Where it cannot (the folder is gone) it stays with the versions."""
    src, p = Path(path), store.get(pid)
    if not src.is_file() or p.takes_dir().resolve() not in src.resolve().parents:
        return src
    try:
        into = p.media_dir() / made_folder(group_of(item), store.english())
        into.mkdir(parents=True, exist_ok=True)
        dest = free_name(into, src.name)
        shutil.move(str(src), str(dest))
        return dest
    except (OSError, ValueError):
        return src


def made_before(p: Any, english: bool) -> dict[str, str]:
    """{asset: folder it is shown in}: what was made before such things went into the library stays where it is."""
    return {a["id"]: made_folder(group_of(a), english) for a in p.data["assets"] if not a["file"].startswith("media/")}


def tidy(store: Any, pid: str) -> None:
    """Material that was only labelled with a group goes into a folder of that name, once."""
    p = store.get(pid)
    if p.library:
        return
    for name in {a["bin"] for a in p.data["assets"] if a.get("bin") and a["file"].count("/") == 1 and a["file"].startswith("media/") and a.get("source") in ("import", "")}:
        try:
            move_assets(store, pid, [a["id"] for a in p.data["assets"] if a.get("bin") == name and a["file"].count("/") == 1 and a["file"].startswith("media/")], name)
        except ValueError:                                # not a name for a folder
            continue


__all__ = ["clean", "folders", "group_of", "keep", "made_before", "make_folder", "move_assets", "move_folder", "remove_folder", "tidy", "told", "caught_up"]
